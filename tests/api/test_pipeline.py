"""Tests du service pipeline de bout en bout (T24)."""

import json
import random
from pathlib import Path

import pytest

from api.pipeline import creer_document_en_cours, traiter_document
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.cache import CacheLLM
from extraction.schema import Langue
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base
from storage.modeles import StatutDocument


class ClientFidele:
    def __init__(self, reponse_json: str):
        self.reponse_json = reponse_json

    def generer(self, prompt: str) -> str:
        return self.reponse_json


class ClientDefaillant:
    def generer(self, prompt: str) -> str:
        return "pas du json valide"


@pytest.fixture
def session():
    moteur = creer_moteur("sqlite:///:memory:")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)
    s = fabrique()
    try:
        yield s
    finally:
        s.close()


def test_traiter_document_succes_complet(tmp_path: Path, session):
    facture_source = generer_facture(Langue.FR, rng=random.Random(1))
    chemin_pdf, _ = generer_document(facture_source, tmp_path, "exemple")

    client = ClientFidele(json.dumps(facture_source.model_dump(mode="json"), default=str))
    cache = CacheLLM(tmp_path / "cache")

    document = creer_document_en_cours(session, "exemple.pdf", "pdf")
    assert document.statut == StatutDocument.EN_COURS
    assert document.identifiant_public  # un UUID a été attribué

    resultat = traiter_document(document, chemin_pdf, session, client, cache)

    assert resultat.statut == StatutDocument.TERMINE
    assert resultat.langue == "fr"
    assert resultat.methode_lecture == "texte_direct"
    assert resultat.duree_traitement_ms is not None
    assert resultat.duree_traitement_ms >= 0
    assert resultat.necessite_relecture is False

    noms_champs = {c.nom for c in resultat.champs}
    assert "numero_facture" in noms_champs
    champ_numero = next(c for c in resultat.champs if c.nom == "numero_facture")
    assert json.loads(champ_numero.valeur) == facture_source.numero_facture
    assert champ_numero.confiance == 1.0

    etapes = {e.etape for e in resultat.evenements}
    assert "lecture" in etapes
    assert "extraction" in etapes
    assert "stockage" in etapes


def test_traiter_document_echec_extraction_marque_le_document_en_echec(tmp_path: Path, session):
    facture_source = generer_facture(Langue.FR, rng=random.Random(1))
    chemin_pdf, _ = generer_document(facture_source, tmp_path, "exemple")

    client = ClientDefaillant()
    cache = CacheLLM(tmp_path / "cache")

    document = creer_document_en_cours(session, "exemple.pdf", "pdf")
    resultat = traiter_document(document, chemin_pdf, session, client, cache)

    assert resultat.statut == StatutDocument.ECHEC
    assert resultat.message_erreur is not None
    assert resultat.champs == []  # aucun champ enregistré en cas d'échec
    assert any(e.niveau.value == "erreur" for e in resultat.evenements)


def test_traiter_document_fichier_introuvable_ne_fait_pas_planter(tmp_path: Path, session):
    client = ClientFidele("{}")
    cache = CacheLLM(tmp_path / "cache")

    document = creer_document_en_cours(session, "inexistant.pdf", "pdf")
    resultat = traiter_document(document, tmp_path / "inexistant.pdf", session, client, cache)

    assert resultat.statut == StatutDocument.ECHEC
    assert resultat.message_erreur is not None


def test_traiter_document_marque_necessite_relecture_si_regle_echoue(tmp_path: Path, session):
    facture_source = generer_facture(Langue.FR, rng=random.Random(1))
    donnees = facture_source.model_dump(mode="json")
    donnees["total_ttc"] = "1.000"  # casse la cohérence arithmétique

    chemin_pdf, _ = generer_document(facture_source, tmp_path, "exemple")
    client = ClientFidele(json.dumps(donnees, default=str))
    cache = CacheLLM(tmp_path / "cache")

    document = creer_document_en_cours(session, "exemple.pdf", "pdf")
    resultat = traiter_document(document, chemin_pdf, session, client, cache)

    assert resultat.statut == StatutDocument.TERMINE
    assert resultat.necessite_relecture is True
    etapes_avertissement = [e for e in resultat.evenements if e.niveau.value == "avertissement"]
    assert len(etapes_avertissement) >= 1
