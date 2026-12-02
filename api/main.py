"""API REST (T25, EF-10, EF-11).

Point d'entrée FastAPI. La session de base de données et son fabricant de
session sont exposés via des dépendances (`Depends`), jamais importés
directement par les fonctions de route : ceci permet de les substituer
intégralement dans les tests (`app.dependency_overrides`), y compris pour
la tâche de fond qui exécute le pipeline (T24) après la réponse HTTP.
"""

from __future__ import annotations

import base64
import datetime
import hmac
import io
import json
import os
import re
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from api.anomalies import lister_anomalies
from api.assistant import QuestionIncomprise, interroger
from api.export import construire_dataframe_export, exporter_csv, exporter_excel
from api.jeu_donnees import charger_jeux
from api.pipeline import creer_document_en_cours, marquer_traitements_interrompus, traiter_document
from api.statistiques import calculer_statistiques
from api.statistiques_metier import calculer_statistiques_metier
from extraction.cache import CacheLLM
from extraction.client_llm import ClientLLM, ErreurLLM, ErreurQuotaLLM, obtenir_client
from ingestion.detection import FormatNonSupporte, detecter_type_fichier, verifier_lisible
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base
from storage.modeles import Document, StatutDocument
from validation.score import SEUIL_RELECTURE

load_dotenv()

DOSSIER_UPLOADS = Path("data/uploads")

app = FastAPI(
    title="BiDoc — Extraction d'informations sur factures bilingues FR/AR",
    description="Pipeline d'extraction, validation et score de confiance pour des factures en français et en arabe.",
    version="0.1.0",
)

_FABRIQUE_SESSION: sessionmaker[Session] | None = None


def initialiser_application(url: str | None = None) -> None:
    """(Ré)initialise la connexion à la base de données de l'application.
    Appelé une fois à l'import (DATABASE_URL de l'environnement), et par les
    tests pour pointer vers une base isolée."""
    global _FABRIQUE_SESSION
    moteur = creer_moteur(url)
    initialiser_base(moteur)
    _FABRIQUE_SESSION = creer_fabrique_session(moteur)
    with _FABRIQUE_SESSION() as session:
        marquer_traitements_interrompus(session)


initialiser_application()


def dependance_fabrique_session() -> sessionmaker[Session]:
    assert _FABRIQUE_SESSION is not None
    return _FABRIQUE_SESSION


def dependance_session(
    fabrique: sessionmaker[Session] = Depends(dependance_fabrique_session),
) -> Generator[Session]:
    session = fabrique()
    try:
        yield session
    finally:
        session.close()


class _ClientParesseux(ClientLLM):
    """Ne construit le vrai client LLM qu'au premier appel : une requête qui
    n'a pas besoin de l'IA (lot vide, format refusé…) ne dépend pas de la
    clé d'API, et une clé absente donne un échec explicite sur la facture
    concernée plutôt qu'une erreur serveur."""

    def generer(self, prompt: str) -> str:
        return obtenir_client().generer(prompt)


def dependance_client() -> ClientLLM:
    return _ClientParesseux()


def dependance_cache() -> CacheLLM:
    return CacheLLM()


TAILLE_PAGE_MAX = 100


# --- Accès protégé (optionnel) ---


@app.middleware("http")
async def exiger_mot_de_passe(request: Request, appel_suivant):
    """Si ACCES_MOT_DE_PASSE est défini, tout (site et API) exige ce mot de passe
    (authentification HTTP « Basic » : le navigateur affiche sa propre fenêtre
    de connexion ; le nom d'utilisateur est libre). Sans variable, l'accès est
    libre (développement). `/sante` reste public (supervision Docker)."""
    attendu = os.environ.get("ACCES_MOT_DE_PASSE", "")
    if not attendu or request.url.path == "/sante":
        return await appel_suivant(request)
    try:
        schema, _, encode = request.headers.get("authorization", "").partition(" ")
        fourni = base64.b64decode(encode).decode("utf-8").partition(":")[2] if schema.lower() == "basic" else ""
    except (ValueError, UnicodeDecodeError):
        fourni = ""
    if not hmac.compare_digest(fourni.encode("utf-8"), attendu.encode("utf-8")):
        return Response(
            "Authentification requise.", status_code=401, headers={"WWW-Authenticate": 'Basic realm="BiDoc"'}
        )
    return await appel_suivant(request)


# --- Schémas de réponse ---


class DocumentEnvoyeReponse(BaseModel):
    id: str
    statut: str


class ChampReponse(BaseModel):
    nom: str
    valeur: Any
    confiance: float | None
    valeur_corrigee: Any | None


class DocumentReponse(BaseModel):
    id: str
    nom_fichier: str
    statut: str
    langue: str | None
    methode_lecture: str | None
    confiance_ocr: float | None
    necessite_relecture: bool
    duree_traitement_ms: int | None
    message_erreur: str | None
    type_fichier: str
    valide: bool
    valide_le: str | None
    valide_par: str | None
    champs: list[ChampReponse]


class DocumentResumeReponse(BaseModel):
    """Version allégée (sans le détail des champs) pour l'historique (EF-12) :
    évite de charger tous les champs de tous les documents pour une simple
    liste, potentiellement longue."""

    id: str
    nom_fichier: str
    statut: str
    langue: str | None
    methode_lecture: str | None
    necessite_relecture: bool
    duree_traitement_ms: int | None
    cree_le: str
    valide: bool
    nb_champs_a_verifier: int
    fournisseur: str | None = None
    total_ttc: str | None = None
    devise: str | None = None


class CorrectionChampRequete(BaseModel):
    valeur: Any


class ValidationRequete(BaseModel):
    valide_par: str = "anonyme"


class ElementLotReponse(BaseModel):
    nom_fichier: str
    id: str | None
    statut: str
    erreur: str | None = None


class LotEnvoyeReponse(BaseModel):
    documents: list[ElementLotReponse]


class HistoriqueReponse(BaseModel):
    total: int
    page: int
    taille_page: int
    documents: list[DocumentResumeReponse]


class StatistiquesReponse(BaseModel):
    volume_total: int
    volume_par_statut: dict[str, int]
    volume_par_langue: dict[str, int]
    taux_relecture_par_langue: dict[str, float]
    confiance_moyenne_par_champ: dict[str, float]
    taux_reussite_par_champ: dict[str, float]


def _champ_vers_reponse(champ) -> ChampReponse:
    return ChampReponse(
        nom=champ.nom,
        valeur=json.loads(champ.valeur) if champ.valeur is not None else None,
        confiance=champ.confiance,
        valeur_corrigee=json.loads(champ.valeur_corrigee) if champ.valeur_corrigee is not None else None,
    )


def _document_vers_reponse(document: Document) -> DocumentReponse:
    return DocumentReponse(
        id=document.identifiant_public,
        nom_fichier=document.nom_fichier,
        statut=document.statut.value,
        langue=document.langue,
        methode_lecture=document.methode_lecture,
        confiance_ocr=document.confiance_ocr,
        necessite_relecture=document.necessite_relecture,
        duree_traitement_ms=document.duree_traitement_ms,
        message_erreur=document.message_erreur,
        type_fichier=document.type_fichier,
        valide=document.valide_le is not None,
        valide_le=document.valide_le.isoformat() if document.valide_le else None,
        valide_par=document.valide_par,
        champs=[_champ_vers_reponse(c) for c in document.champs],
    )


def _valeur_champ(document: Document, nom: str) -> str | None:
    """Valeur retenue (corrigée si elle existe) d'un champ, en texte."""
    champ = next((c for c in document.champs if c.nom == nom), None)
    if champ is None:
        return None
    brut = champ.valeur_corrigee if champ.valeur_corrigee is not None else champ.valeur
    if brut is None:
        return None
    try:
        valeur = json.loads(brut)
    except json.JSONDecodeError:
        return brut
    return None if valeur is None else str(valeur)


def _document_vers_resume(document: Document) -> DocumentResumeReponse:
    return DocumentResumeReponse(
        id=document.identifiant_public,
        nom_fichier=document.nom_fichier,
        statut=document.statut.value,
        langue=document.langue,
        methode_lecture=document.methode_lecture,
        necessite_relecture=document.necessite_relecture,
        duree_traitement_ms=document.duree_traitement_ms,
        cree_le=document.cree_le.isoformat(),
        valide=document.valide_le is not None,
        nb_champs_a_verifier=sum(
            1 for c in document.champs if c.confiance is not None and c.confiance < SEUIL_RELECTURE
        ),
        fournisseur=_valeur_champ(document, "fournisseur_nom"),
        total_ttc=_valeur_champ(document, "total_ttc"),
        devise=_valeur_champ(document, "devise"),
    )


# File d'attente : au plus N factures sont traitées en même temps (les autres
# attendent leur tour) et un échec dû au quota du service d'IA est retenté
# automatiquement après une pause, au lieu de laisser la facture en échec.
# Par défaut une seule lecture à la fois : chaque facture coûte 2 appels au service
# d'IA (extraction + vérification croisée) et l'offre gratuite est limitée en débit.
TRAITEMENTS_SIMULTANES = max(1, int(os.environ.get("TRAITEMENTS_SIMULTANES", "1")))
# Pauses minimales entre deux tentatives ; si le fournisseur indique une attente
# plus longue (Retry-After), c'est elle qui s'applique.
ATTENTES_QUOTA_SECONDES = (30.0, 60.0, 60.0, 90.0, 90.0, 120.0)
# Au-delà de cette attente, inutile de laisser la facture « en cours » : on la
# marque en échec (le message indique quand réessayer ; « Relancer » la reprendra).
ATTENTE_QUOTA_MAX_SECONDES = 300.0
_RE_ATTENTE = re.compile(r"dans (\d+) s")
_PLACES_DE_TRAITEMENT = threading.BoundedSemaphore(TRAITEMENTS_SIMULTANES)


def _attente_avant_reprise(document_message: str | None, minimum: float) -> float:
    trouve = _RE_ATTENTE.search(document_message or "")
    return max(minimum, float(trouve.group(1)) + 3.0) if trouve else minimum


def _echec_de_quota(document: Document) -> bool:
    return document.statut == StatutDocument.ECHEC and (document.message_erreur or "").startswith("Quota")


def _traiter_en_arriere_plan(
    fabrique: sessionmaker[Session], identifiant_public: str, chemin: Path, client: ClientLLM, cache: CacheLLM
) -> None:
    for tentative in range(len(ATTENTES_QUOTA_SECONDES) + 1):
        with _PLACES_DE_TRAITEMENT:
            session = fabrique()
            try:
                document = session.query(Document).filter_by(identifiant_public=identifiant_public).first()
                if document is None:  # supprimée entre-temps
                    return
                traiter_document(document, chemin, session, client, cache)
                if not _echec_de_quota(document) or tentative == len(ATTENTES_QUOTA_SECONDES):
                    return
                # Quota atteint : la facture reste « en cours » pendant la pause.
                attente = _attente_avant_reprise(document.message_erreur, ATTENTES_QUOTA_SECONDES[tentative])
                if attente > ATTENTE_QUOTA_MAX_SECONDES:
                    return  # quota (souvent journalier) épuisé pour longtemps : l'échec, avec sa durée, est explicite
                document.champs.clear()
                document.evenements.clear()
                document.statut = StatutDocument.EN_COURS
                document.message_erreur = None
                session.commit()
            finally:
                session.close()
        time.sleep(attente)


# --- Routes ---


@app.get("/sante")
def sante() -> dict[str, str]:
    return {"statut": "ok"}


def taille_max_octets() -> int:
    """Taille maximale d'un fichier envoyé (TAILLE_MAX_ENVOI_MO, 15 Mo par défaut)."""
    try:
        return int(float(os.environ.get("TAILLE_MAX_ENVOI_MO", "15")) * 1024 * 1024)
    except ValueError:
        return 15 * 1024 * 1024


def _accepter_document(
    contenu: bytes,
    nom_fichier: str,
    taches_de_fond: BackgroundTasks,
    fabrique: sessionmaker[Session],
    session: Session,
    client: ClientLLM,
    cache: CacheLLM,
) -> ElementLotReponse:
    """Logique commune à l'envoi d'un document seul (EF-10) et par lot
    (EF-16) : détecte le format, crée l'enregistrement, écrit le fichier et
    programme le traitement en tâche de fond. Un format non supporté est
    rapporté dans la réponse (statut "rejete"), pas levé en exception : un
    lot ne doit pas échouer en bloc à cause d'un seul fichier invalide."""
    if len(contenu) > taille_max_octets():
        return ElementLotReponse(
            nom_fichier=nom_fichier, id=None, statut="rejete",
            erreur=f"Fichier trop volumineux (maximum {taille_max_octets() // (1024 * 1024)} Mo).",
        )
    try:
        type_fichier = detecter_type_fichier(contenu)
        verifier_lisible(contenu, type_fichier)
    except FormatNonSupporte as exc:
        return ElementLotReponse(nom_fichier=nom_fichier, id=None, statut="rejete", erreur=str(exc))

    document = creer_document_en_cours(session, nom_fichier, type_fichier.value)

    DOSSIER_UPLOADS.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_UPLOADS / f"{document.identifiant_public}.{type_fichier.value}"
    chemin.write_bytes(contenu)

    taches_de_fond.add_task(_traiter_en_arriere_plan, fabrique, document.identifiant_public, chemin, client, cache)

    return ElementLotReponse(nom_fichier=nom_fichier, id=document.identifiant_public, statut=document.statut.value)


@app.post("/documents", response_model=DocumentEnvoyeReponse, status_code=202)
async def envoyer_document(
    fichier: UploadFile,
    taches_de_fond: BackgroundTasks,
    fabrique: sessionmaker[Session] = Depends(dependance_fabrique_session),
    session: Session = Depends(dependance_session),
    client: ClientLLM = Depends(dependance_client),
    cache: CacheLLM = Depends(dependance_cache),
) -> DocumentEnvoyeReponse:
    """EF-10 : accepte un document (PDF, PNG, JPEG) et retourne un
    identifiant de traitement. Le pipeline (T24) s'exécute en tâche de
    fond ; l'état d'avancement se consulte via `GET /documents/{id}`."""
    contenu = await fichier.read(taille_max_octets() + 1)
    resultat = _accepter_document(
        contenu, fichier.filename or "document", taches_de_fond, fabrique, session, client, cache
    )
    if resultat.statut == "rejete":
        trop_gros = (resultat.erreur or "").startswith("Fichier trop volumineux")
        raise HTTPException(status_code=413 if trop_gros else 422, detail=resultat.erreur)
    return DocumentEnvoyeReponse(id=resultat.id, statut=resultat.statut)


@app.post("/documents/lot", response_model=LotEnvoyeReponse, status_code=202)
async def envoyer_lot_documents(
    fichiers: list[UploadFile],
    taches_de_fond: BackgroundTasks,
    fabrique: sessionmaker[Session] = Depends(dependance_fabrique_session),
    session: Session = Depends(dependance_session),
    client: ClientLLM = Depends(dependance_client),
    cache: CacheLLM = Depends(dependance_cache),
) -> LotEnvoyeReponse:
    """EF-16 : traite un lot de documents en une seule opération. Chaque
    fichier est accepté ou rejeté indépendamment (un format non supporté
    dans le lot n'empêche pas le traitement des autres) ; chacun suit
    ensuite le pipeline (T24) en tâche de fond, comme à l'envoi unitaire."""
    elements = []
    for fichier in fichiers:
        contenu = await fichier.read(taille_max_octets() + 1)
        elements.append(
            _accepter_document(
                contenu, fichier.filename or "document", taches_de_fond, fabrique, session, client, cache
            )
        )
    return LotEnvoyeReponse(documents=elements)


@app.get("/statistiques", response_model=StatistiquesReponse)
def statistiques(session: Session = Depends(dependance_session)) -> StatistiquesReponse:
    """EF-14 : volume traité, taux de réussite par champ, comparaison par
    langue — alimente le tableau de bord de qualité (T30/T31)."""
    stats = calculer_statistiques(session)
    return StatistiquesReponse(
        volume_total=stats.volume_total,
        volume_par_statut=stats.volume_par_statut,
        volume_par_langue=stats.volume_par_langue,
        taux_relecture_par_langue=stats.taux_relecture_par_langue,
        confiance_moyenne_par_champ=stats.confiance_moyenne_par_champ,
        taux_reussite_par_champ=stats.taux_reussite_par_champ,
    )


@app.get("/statistiques/metier")
def statistiques_metier(session: Session = Depends(dependance_session)) -> dict[str, Any]:
    """Indicateurs d'activité : montants facturés, principaux fournisseurs et
    clients, produits les plus présents (calculés sur les valeurs corrigées
    quand elles existent)."""
    return calculer_statistiques_metier(session)


@app.get("/anomalies")
def anomalies(session: Session = Depends(dependance_session)) -> list[dict[str, Any]]:
    """Factures présentant une anomalie : doublon, montant ou prix inhabituel."""
    return lister_anomalies(session)


class QuestionRequete(BaseModel):
    question: str


@app.post("/assistant")
def assistant(
    requete: QuestionRequete,
    session: Session = Depends(dependance_session),
    client: ClientLLM = Depends(dependance_client),
) -> dict[str, Any]:
    """Répond à une question en langage naturel sur les factures (lecture seule)."""
    try:
        return interroger(requete.question, charger_jeux(session), client)
    except QuestionIncomprise as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ErreurQuotaLLM as exc:
        raise HTTPException(status_code=429, detail="Quota du service d'IA atteint : réessayez dans une minute.") from exc
    except ErreurLLM as exc:
        raise HTTPException(status_code=502, detail="Le service d'IA est indisponible pour le moment.") from exc


@app.get("/documents", response_model=HistoriqueReponse)
def lister_documents(
    page: int = 1,
    taille_page: int = 20,
    statut: str | None = None,
    langue: str | None = None,
    necessite_relecture: bool | None = None,
    valide: bool | None = None,
    q: str | None = None,
    session: Session = Depends(dependance_session),
) -> HistoriqueReponse:
    """EF-12 : historique des traitements, paginé et filtrable par statut,
    langue et drapeau de relecture. Trié du plus récent au plus ancien."""
    if page < 1 or taille_page < 1:
        raise HTTPException(status_code=422, detail="page et taille_page doivent être ≥ 1")
    taille_page = min(taille_page, TAILLE_PAGE_MAX)

    requete = session.query(Document)
    if statut is not None:
        try:
            requete = requete.filter(Document.statut == StatutDocument(statut))
        except ValueError as exc:
            valeurs = ", ".join(s.value for s in StatutDocument)
            raise HTTPException(status_code=422, detail=f"statut invalide ({valeurs} attendus)") from exc
    if langue is not None:
        requete = requete.filter(Document.langue == langue)
    if necessite_relecture is not None:
        requete = requete.filter(Document.necessite_relecture == necessite_relecture)
    if valide is not None:
        requete = requete.filter(Document.valide_le.isnot(None) if valide else Document.valide_le.is_(None))
    if q:
        requete = requete.filter(Document.nom_fichier.ilike(f"%{q}%"))

    total = requete.count()
    documents = (
        requete.order_by(Document.cree_le.desc()).offset((page - 1) * taille_page).limit(taille_page).all()
    )

    return HistoriqueReponse(
        total=total,
        page=page,
        taille_page=taille_page,
        documents=[_document_vers_resume(d) for d in documents],
    )


@app.get("/documents/export")
def exporter_documents(
    format: str = "csv",
    statut: str | None = None,
    langue: str | None = None,
    necessite_relecture: bool | None = None,
    session: Session = Depends(dependance_session),
) -> Response:
    """EF-15 : export des résultats en CSV ou Excel, mêmes filtres que
    l'historique (EF-12). Déclarée avant `/documents/{identifiant}` : sinon
    FastAPI matcherait "export" comme un identifiant de document."""
    if format not in ("csv", "xlsx"):
        raise HTTPException(status_code=422, detail="format invalide (csv ou xlsx attendu)")
    if statut is not None and statut not in {s.value for s in StatutDocument}:
        valeurs = ", ".join(s.value for s in StatutDocument)
        raise HTTPException(status_code=422, detail=f"statut invalide ({valeurs} attendus)")

    df = construire_dataframe_export(session, statut=statut, langue=langue, necessite_relecture=necessite_relecture)

    if format == "csv":
        contenu = exporter_csv(df)
        media_type = "text/csv"
        nom_fichier = "documents.csv"
    else:
        contenu = exporter_excel(df)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        nom_fichier = "documents.xlsx"

    return Response(
        content=contenu,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{nom_fichier}"'},
    )


@app.get("/documents/{identifiant}", response_model=DocumentReponse)
def consulter_document(
    identifiant: str, session: Session = Depends(dependance_session)
) -> DocumentReponse:
    """EF-11 : consultation d'un résultat de traitement par identifiant."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    return _document_vers_reponse(document)


@app.patch("/documents/{identifiant}/champs/{nom_champ}", response_model=ChampReponse)
def corriger_champ(
    identifiant: str,
    nom_champ: str,
    requete: CorrectionChampRequete,
    session: Session = Depends(dependance_session),
) -> ChampReponse:
    """EF-13 (volet API) : correction manuelle d'un champ. La valeur
    d'origine (`valeur`, issue du LLM) n'est jamais écrasée : la correction
    est stockée à part (`valeur_corrigee`), pour l'historique et l'analyse
    d'erreurs (S5, T32)."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")

    champ = next((c for c in document.champs if c.nom == nom_champ), None)
    if champ is None:
        raise HTTPException(status_code=404, detail=f"champ '{nom_champ}' introuvable pour ce document")

    champ.valeur_corrigee = json.dumps(requete.valeur, ensure_ascii=False)
    session.commit()
    session.refresh(champ)
    return _champ_vers_reponse(champ)


TYPES_MIME = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg"}


@app.get("/documents/{identifiant}/fichier")
def telecharger_fichier(identifiant: str, session: Session = Depends(dependance_session)) -> FileResponse:
    """Retourne le fichier d'origine tel qu'il a été envoyé — pour l'afficher
    à côté des champs extraits pendant la relecture."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    chemin = DOSSIER_UPLOADS / f"{document.identifiant_public}.{document.type_fichier}"
    if not chemin.exists():
        raise HTTPException(status_code=404, detail="fichier d'origine introuvable")
    return FileResponse(
        chemin,
        media_type=TYPES_MIME.get(document.type_fichier, "application/octet-stream"),
        headers={"Content-Disposition": "inline"},
    )


@app.post("/documents/{identifiant}/validation", response_model=DocumentReponse)
def valider_document(
    identifiant: str, requete: ValidationRequete, session: Session = Depends(dependance_session)
) -> DocumentReponse:
    """Marque une facture comme relue et validée par un employé. Seule une
    facture dont le traitement est terminé peut être validée."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    if document.statut != StatutDocument.TERMINE:
        raise HTTPException(status_code=409, detail="seule une facture au traitement terminé peut être validée")
    document.valide_le = datetime.datetime.now(datetime.UTC)
    document.valide_par = requete.valide_par
    session.commit()
    session.refresh(document)
    return _document_vers_reponse(document)


@app.delete("/documents/{identifiant}/validation", response_model=DocumentReponse)
def annuler_validation(identifiant: str, session: Session = Depends(dependance_session)) -> DocumentReponse:
    """Annule la validation (par exemple pour reprendre une correction)."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    document.valide_le = None
    document.valide_par = None
    session.commit()
    session.refresh(document)
    return _document_vers_reponse(document)


@app.post("/documents/{identifiant}/relancer", response_model=DocumentEnvoyeReponse, status_code=202)
def relancer_document(
    identifiant: str,
    taches_de_fond: BackgroundTasks,
    fabrique: sessionmaker[Session] = Depends(dependance_fabrique_session),
    session: Session = Depends(dependance_session),
    client: ClientLLM = Depends(dependance_client),
    cache: CacheLLM = Depends(dependance_cache),
) -> DocumentEnvoyeReponse:
    """Relance le traitement d'une facture (par exemple après un échec dû au
    quota du service d'IA). Les champs extraits et les corrections de la
    facture sont remplacés par le nouveau résultat."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    if document.statut == StatutDocument.EN_COURS:
        raise HTTPException(status_code=409, detail="le traitement de cette facture est déjà en cours")
    chemin = DOSSIER_UPLOADS / f"{document.identifiant_public}.{document.type_fichier}"
    if not chemin.exists():
        raise HTTPException(status_code=404, detail="fichier d'origine introuvable")
    document.champs.clear()
    document.evenements.clear()
    document.statut = StatutDocument.EN_COURS
    document.message_erreur = None
    document.valide_le = None
    document.valide_par = None
    session.commit()
    taches_de_fond.add_task(_traiter_en_arriere_plan, fabrique, document.identifiant_public, chemin, client, cache)
    return DocumentEnvoyeReponse(id=document.identifiant_public, statut=StatutDocument.EN_COURS.value)


@app.delete("/documents/{identifiant}", status_code=204)
def supprimer_document(identifiant: str, session: Session = Depends(dependance_session)) -> Response:
    """Supprime définitivement une facture (données et fichier d'origine)."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    if document.statut == StatutDocument.EN_COURS:
        raise HTTPException(status_code=409, detail="le traitement de cette facture est en cours : réessayez dans un instant")
    chemin = DOSSIER_UPLOADS / f"{document.identifiant_public}.{document.type_fichier}"
    session.delete(document)
    session.commit()
    chemin.unlink(missing_ok=True)
    return Response(status_code=204)


@app.get("/documents/{identifiant}/pages")
def nombre_de_pages(identifiant: str, session: Session = Depends(dependance_session)) -> dict[str, int]:
    """Nombre de pages affichables en image (1 pour une image, n pour un PDF)."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    if document.type_fichier != "pdf":
        return {"nombre": 1}
    chemin = DOSSIER_UPLOADS / f"{document.identifiant_public}.pdf"
    if not chemin.exists():
        raise HTTPException(status_code=404, detail="fichier d'origine introuvable")
    pdf = pdfium.PdfDocument(str(chemin))
    try:
        return {"nombre": len(pdf)}
    finally:
        pdf.close()


@app.get("/documents/{identifiant}/pages/{numero}.png")
def page_en_image(identifiant: str, numero: int, session: Session = Depends(dependance_session)) -> Response:
    """Une page de la facture d'origine en PNG : l'aperçu ne dépend ainsi pas
    du lecteur PDF du navigateur."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    chemin = DOSSIER_UPLOADS / f"{document.identifiant_public}.{document.type_fichier}"
    if not chemin.exists():
        raise HTTPException(status_code=404, detail="fichier d'origine introuvable")
    if document.type_fichier != "pdf":
        return FileResponse(chemin, media_type=TYPES_MIME.get(document.type_fichier, "image/png"))
    pdf = pdfium.PdfDocument(str(chemin))
    try:
        if not 1 <= numero <= len(pdf):
            raise HTTPException(status_code=404, detail="page introuvable")
        image = pdf[numero - 1].render(scale=150 / 72).to_pil()
    finally:
        pdf.close()
    tampon = io.BytesIO()
    image.save(tampon, format="PNG")
    return Response(tampon.getvalue(), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


# --- Site web (interface utilisateur) ---
# Monté en dernier : un montage sur "/" capte tout chemin non reconnu, il ne
# doit donc jamais passer avant les routes de l'API (/documents, /statistiques…).

DOSSIER_SITE = Path(__file__).resolve().parent.parent / "web"
if DOSSIER_SITE.is_dir():
    app.mount("/", StaticFiles(directory=DOSSIER_SITE, html=True), name="site")
