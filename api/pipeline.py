"""Service pipeline de bout en bout (T24) : lecture → extraction →
validation → enregistrement, avec mesure de la durée de traitement.

Le point d'entrée unique, `traiter_document()`, orchestre tous les modules
des semaines précédentes (ingestion/lecteur.py T13, extraction/extracteur.py
T18, validation/regles.py et score.py T21-T22, storage/modeles.py T23).
Appelé par l'API (T25) en tâche de fond.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from extraction.cache import CacheLLM
from extraction.client_llm import ClientLLM
from extraction.extracteur import ErreurExtractionLLM, extraire_facture
from extraction.schema import CHAMPS_EXTRACTION_LLM
from extraction.verification import verifier_extraction
from ingestion.lecteur import lire_document
from storage.modeles import Champ, Document, EvenementJournal, NiveauJournal, StatutDocument
from validation.regles import executer_toutes_les_regles, regles_echouees
from validation.score import calculer_score_confiance, necessite_relecture

MESSAGE_LECTURE_INCERTAINE = (
    "Lecture trop incertaine : le texte de ce document est trop dégradé ou incomplet pour en "
    "extraire une facture fiable. Essayez avec une image plus nette, ou relancez la lecture."
)


class ErreurLectureIncertaine(Exception):
    """Échec d'extraction présenté à l'utilisateur sans le jargon technique."""


def verification_croisee_activee() -> bool:
    """Active la seconde extraction indépendante (extraction/verification.py).
    Activée par défaut : c'est elle qui permet de signaler les champs textuels
    douteux. Coût : un second appel LLM par document — à désactiver
    (`VERIFICATION_CROISEE=false`) sur une offre gratuite très limitée en débit."""
    return os.environ.get("VERIFICATION_CROISEE", "true").strip().lower() not in ("0", "false", "non", "no")


def _serialiser_valeur(valeur_json: object) -> str:
    """Sérialise une valeur de champ (déjà passée par `model_dump(mode="json")`,
    donc uniquement des types JSON-compatibles) en texte, pour la colonne
    `Champ.valeur`. Toujours du JSON valide, y compris pour une chaîne
    simple ou `null` : lecture ultérieure uniforme, quel que soit le type."""
    return json.dumps(valeur_json, ensure_ascii=False)


def creer_document_en_cours(session, nom_fichier: str, type_fichier: str) -> Document:
    """Crée l'enregistrement initial, avant tout traitement : permet à
    `GET /documents/{id}` (EF-11) de répondre immédiatement avec un statut
    « en_cours » pendant qu'un traitement asynchrone tourne encore (T25)."""
    document = Document(
        identifiant_public=str(uuid.uuid4()),
        nom_fichier=nom_fichier,
        type_fichier=type_fichier,
        statut=StatutDocument.EN_COURS,
    )
    session.add(document)
    session.commit()
    session.refresh(document)
    return document


def traiter_document(document: Document, chemin_fichier: Path, session, client: ClientLLM, cache: CacheLLM) -> Document:
    """Exécute le pipeline complet sur `chemin_fichier` et met à jour
    `document` (déjà créé via `creer_document_en_cours`) avec le résultat.

    Toute exception, quelle que soit son origine (lecture, extraction,
    erreur inattendue), est interceptée : le document passe au statut
    `echec` avec le message d'erreur journalisé, plutôt que de laisser
    remonter l'exception — un document mal formé ne doit jamais faire
    planter le service qui en traite d'autres en parallèle ou à la suite.
    """
    debut = time.perf_counter()

    def journaliser(etape: str, niveau: NiveauJournal, message: str) -> None:
        document.evenements.append(EvenementJournal(etape=etape, niveau=niveau, message=message))

    try:
        resultat_lecture = lire_document(chemin_fichier)
        document.langue = resultat_lecture.langue.value
        document.methode_lecture = resultat_lecture.methode_lecture.value
        document.confiance_ocr = resultat_lecture.confiance_ocr
        journaliser("lecture", NiveauJournal.INFO, f"lu via {resultat_lecture.methode_lecture.value}")

        try:
            facture = extraire_facture(client, cache, resultat_lecture.texte)
        except ErreurExtractionLLM as exc:
            journaliser("extraction", NiveauJournal.ERREUR, str(exc))  # détail technique, pour le journal
            raise ErreurLectureIncertaine(MESSAGE_LECTURE_INCERTAINE) from exc
        journaliser("extraction", NiveauJournal.INFO, "extraction LLM réussie")

        resultats_regles = executer_toutes_les_regles(facture)
        for resultat in resultats_regles:
            if not resultat.reussie:
                journaliser("validation", NiveauJournal.AVERTISSEMENT, f"règle en échec : {resultat.identifiant}")

        desaccords = None
        if verification_croisee_activee():
            desaccords = verifier_extraction(client, cache, resultat_lecture.texte, facture)
            if desaccords is None:
                journaliser("verification", NiveauJournal.AVERTISSEMENT, "vérification croisée indisponible")
            elif desaccords:
                journaliser("verification", NiveauJournal.AVERTISSEMENT, f"champs en désaccord : {', '.join(sorted(desaccords))}")
            else:
                journaliser("verification", NiveauJournal.INFO, "les deux extractions concordent")

        score = calculer_score_confiance(
            facture, resultats_regles, resultat_lecture.confiance_ocr, champs_en_desaccord=desaccords
        )
        facture.confiance = score
        facture.regles_echouees = regles_echouees(facture)
        facture.necessite_relecture = necessite_relecture(score)
        facture.methode_lecture = resultat_lecture.methode_lecture
        facture.duree_traitement_ms = int((time.perf_counter() - debut) * 1000)

        donnees_json = facture.model_dump(mode="json")
        for nom_champ in CHAMPS_EXTRACTION_LLM:
            document.champs.append(
                Champ(
                    nom=nom_champ,
                    valeur=_serialiser_valeur(donnees_json[nom_champ]),
                    confiance=score.valeurs.get(nom_champ),
                )
            )

        document.necessite_relecture = facture.necessite_relecture
        document.duree_traitement_ms = facture.duree_traitement_ms
        document.statut = StatutDocument.TERMINE
        journaliser("stockage", NiveauJournal.INFO, "document enregistré")

    except Exception as exc:  # noqa: BLE001 — isole la panne au document, cf. docstring
        document.statut = StatutDocument.ECHEC
        document.message_erreur = str(exc)
        journaliser("pipeline", NiveauJournal.ERREUR, str(exc))

    session.commit()
    session.refresh(document)
    return document


MESSAGE_INTERROMPU = "Traitement interrompu (redémarrage du serveur) : relancez la lecture de cette facture."


def marquer_traitements_interrompus(session) -> int:
    """Au démarrage, aucune lecture n'est en cours : une facture encore
    « en_cours » a donc été interrompue (redémarrage, plantage). Sans cela,
    elle le resterait pour toujours, et ne pourrait ni être relancée ni être
    supprimée. Elle passe en échec avec un message explicite.

    Hypothèse : un seul processus serveur (cas de ce projet, cf. Dockerfile).
    Avec plusieurs processus, il faudrait une file d'attente partagée."""
    documents = session.query(Document).filter(Document.statut == StatutDocument.EN_COURS).all()
    for document in documents:
        document.statut = StatutDocument.ECHEC
        document.message_erreur = MESSAGE_INTERROMPU
        document.evenements.append(
            EvenementJournal(etape="pipeline", niveau=NiveauJournal.ERREUR, message=MESSAGE_INTERROMPU)
        )
    session.commit()
    return len(documents)
