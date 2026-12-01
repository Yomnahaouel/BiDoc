"""Tests de la validation humaine et de l'accès au fichier d'origine."""

import json
import random
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from api import main as module_api
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.cache import CacheLLM
from extraction.schema import Langue
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base


class ClientFidele:
    def __init__(self, reponse_json: str):
        self.reponse_json = reponse_json

    def generer(self, prompt: str) -> str:
        return self.reponse_json


class ClientDefaillant:
    def generer(self, prompt: str) -> str:
        return "pas du json"


@pytest.fixture
def client_api(tmp_path, monkeypatch):
    moteur = creer_moteur(f"sqlite:///{tmp_path}/test.db")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)
    module_api.app.dependency_overrides[module_api.dependance_fabrique_session] = lambda: fabrique
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: CacheLLM(tmp_path / "cache")
    monkeypatch.setattr(module_api, "DOSSIER_UPLOADS", tmp_path / "uploads")
    with TestClient(module_api.app) as c:
        yield c
    module_api.app.dependency_overrides.clear()


def _envoyer(client_api, client_llm=None):
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    with tempfile.TemporaryDirectory() as tmp:
        pdf, _ = generer_document(facture, Path(tmp), "x")
        contenu = pdf.read_bytes()
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: (
        client_llm or ClientFidele(json.dumps(facture.model_dump(mode="json"), default=str))
    )
    reponse = client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")})
    return reponse.json()["id"], contenu


def test_valider_puis_annuler(client_api):
    identifiant, _ = _envoyer(client_api)
    avant = client_api.get(f"/documents/{identifiant}").json()
    assert avant["valide"] is False

    r = client_api.post(f"/documents/{identifiant}/validation", json={"valide_par": "Salma"})
    assert r.status_code == 200
    assert r.json()["valide"] is True
    assert r.json()["valide_par"] == "Salma"
    assert r.json()["valide_le"] is not None

    r = client_api.delete(f"/documents/{identifiant}/validation")
    assert r.json()["valide"] is False
    assert r.json()["valide_par"] is None


def test_valider_une_facture_en_echec_est_refuse(client_api):
    identifiant, _ = _envoyer(client_api, client_llm=ClientDefaillant())
    r = client_api.post(f"/documents/{identifiant}/validation", json={})
    assert r.status_code == 409


def test_valider_document_inexistant_404(client_api):
    assert client_api.post("/documents/nope/validation", json={}).status_code == 404


def test_historique_filtre_par_validation(client_api):
    id_a, _ = _envoyer(client_api)
    _envoyer(client_api)
    client_api.post(f"/documents/{id_a}/validation", json={})

    valides = client_api.get("/documents", params={"valide": True}).json()
    non_valides = client_api.get("/documents", params={"valide": False}).json()
    assert valides["total"] == 1
    assert valides["documents"][0]["id"] == id_a
    assert non_valides["total"] == 1


def test_fichier_original_est_servi_a_lidentique(client_api):
    identifiant, contenu = _envoyer(client_api)
    r = client_api.get(f"/documents/{identifiant}/fichier")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content == contenu


def test_fichier_document_inexistant_404(client_api):
    assert client_api.get("/documents/nope/fichier").status_code == 404


def test_migration_ajoute_les_colonnes_manquantes(tmp_path):
    """Une base créée avant l'ajout de valide_le/valide_par doit rester
    utilisable : les colonnes sont ajoutées automatiquement."""
    url = f"sqlite:///{tmp_path}/ancienne.db"
    moteur_ancien = create_engine(url)
    with moteur_ancien.begin() as c:
        c.execute(text(
            "CREATE TABLE documents (id INTEGER PRIMARY KEY, identifiant_public VARCHAR, nom_fichier VARCHAR,"
            " type_fichier VARCHAR, langue VARCHAR, methode_lecture VARCHAR, confiance_ocr FLOAT,"
            " necessite_relecture BOOLEAN, duree_traitement_ms INTEGER, statut VARCHAR(8),"
            " message_erreur VARCHAR, cree_le DATETIME)"
        ))
        c.execute(text(
            "INSERT INTO documents (identifiant_public, nom_fichier, type_fichier, necessite_relecture,"
            " statut, cree_le) VALUES ('ancien', 'a.pdf', 'pdf', 0, 'TERMINE', '2026-01-01 00:00:00')"
        ))

    moteur = creer_moteur(url)
    initialiser_base(moteur)

    colonnes = {c["name"] for c in inspect(moteur).get_columns("documents")}
    assert {"valide_le", "valide_par"} <= colonnes
    # Les données existantes sont conservées.
    with moteur.connect() as c:
        assert c.execute(text("SELECT count(*) FROM documents")).scalar() == 1
