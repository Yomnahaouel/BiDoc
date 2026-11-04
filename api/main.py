"""API REST (T25, EF-10, EF-11).

Point d'entrée FastAPI. La session de base de données et son fabricant de
session sont exposés via des dépendances (`Depends`), jamais importés
directement par les fonctions de route : ceci permet de les substituer
intégralement dans les tests (`app.dependency_overrides`), y compris pour
la tâche de fond qui exécute le pipeline (T24) après la réponse HTTP.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from api.pipeline import creer_document_en_cours, traiter_document
from extraction.cache import CacheLLM
from extraction.client_llm import ClientLLM, obtenir_client
from ingestion.detection import FormatNonSupporte, detecter_type_fichier
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base
from storage.modeles import Document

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


def dependance_client() -> ClientLLM:
    return obtenir_client()


def dependance_cache() -> CacheLLM:
    return CacheLLM()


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
    champs: list[ChampReponse]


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
        champs=[_champ_vers_reponse(c) for c in document.champs],
    )


def _traiter_en_arriere_plan(
    fabrique: sessionmaker[Session], identifiant_public: str, chemin: Path, client: ClientLLM, cache: CacheLLM
) -> None:
    session = fabrique()
    try:
        document = session.query(Document).filter_by(identifiant_public=identifiant_public).one()
        traiter_document(document, chemin, session, client, cache)
    finally:
        session.close()


# --- Routes ---


@app.get("/sante")
def sante() -> dict[str, str]:
    return {"statut": "ok"}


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
    contenu = await fichier.read()
    try:
        type_fichier = detecter_type_fichier(contenu)
    except FormatNonSupporte as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    document = creer_document_en_cours(session, fichier.filename or "document", type_fichier.value)

    DOSSIER_UPLOADS.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_UPLOADS / f"{document.identifiant_public}.{type_fichier.value}"
    chemin.write_bytes(contenu)

    taches_de_fond.add_task(_traiter_en_arriere_plan, fabrique, document.identifiant_public, chemin, client, cache)

    return DocumentEnvoyeReponse(id=document.identifiant_public, statut=document.statut.value)


@app.get("/documents/{identifiant}", response_model=DocumentReponse)
def consulter_document(
    identifiant: str, session: Session = Depends(dependance_session)
) -> DocumentReponse:
    """EF-11 : consultation d'un résultat de traitement par identifiant."""
    document = session.query(Document).filter_by(identifiant_public=identifiant).first()
    if document is None:
        raise HTTPException(status_code=404, detail="document introuvable")
    return _document_vers_reponse(document)
