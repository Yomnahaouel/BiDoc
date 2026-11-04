"""Tests de l'API REST (T25, EF-10, EF-11)."""

import json
import random

import pytest
from fastapi.testclient import TestClient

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
        return "pas du json valide"


@pytest.fixture
def client_api(tmp_path, monkeypatch):
    """Un TestClient avec une base SQLite temporaire isolée (pas de
    partage d'état entre tests) et un dossier d'upload temporaire."""
    moteur = creer_moteur(f"sqlite:///{tmp_path}/test.db")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)

    module_api.app.dependency_overrides[module_api.dependance_fabrique_session] = lambda: fabrique
    # Valeurs par défaut : évite toute dépendance à un vrai .env pour les
    # tests qui n'ont pas besoin d'un comportement LLM spécifique ; les
    # tests qui en ont besoin ré-affectent ces overrides eux-mêmes.
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele("{}")
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: CacheLLM(tmp_path / "cache_defaut")
    monkeypatch.setattr(module_api, "DOSSIER_UPLOADS", tmp_path / "uploads")

    with TestClient(module_api.app) as c:
        yield c

    module_api.app.dependency_overrides.clear()


def _pdf_bytes(langue: Langue, seed: int) -> tuple[bytes, dict]:
    import tempfile
    from pathlib import Path

    facture = generer_facture(langue, rng=random.Random(seed))
    with tempfile.TemporaryDirectory() as tmp:
        chemin_pdf, _ = generer_document(facture, Path(tmp), "exemple")
        return chemin_pdf.read_bytes(), facture.model_dump(mode="json")


def test_sante():
    with TestClient(module_api.app) as c:
        reponse = c.get("/sante")
    assert reponse.status_code == 200
    assert reponse.json() == {"statut": "ok"}


def test_envoyer_document_refuse_format_non_supporte(client_api):
    reponse = client_api.post("/documents", files={"fichier": ("test.txt", b"contenu quelconque", "text/plain")})
    assert reponse.status_code == 422


def test_envoyer_document_puis_consulter_succes(client_api, tmp_path):
    contenu_pdf, donnees_verite = _pdf_bytes(Langue.FR, 1)

    client_llm = ClientFidele(json.dumps(donnees_verite, default=str))
    cache = CacheLLM(tmp_path / "cache")
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: client_llm
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: cache

    reponse_envoi = client_api.post("/documents", files={"fichier": ("facture.pdf", contenu_pdf, "application/pdf")})
    assert reponse_envoi.status_code == 202
    corps = reponse_envoi.json()
    assert corps["statut"] == "en_cours"
    identifiant = corps["id"]

    # Avec TestClient (contexte `with`), la tâche de fond s'exécute avant
    # que la requête POST ne retourne : le résultat est donc déjà disponible.
    reponse_lecture = client_api.get(f"/documents/{identifiant}")
    assert reponse_lecture.status_code == 200
    resultat = reponse_lecture.json()
    assert resultat["statut"] == "termine"
    assert resultat["langue"] == "fr"
    assert resultat["methode_lecture"] == "texte_direct"

    champ_numero = next(c for c in resultat["champs"] if c["nom"] == "numero_facture")
    assert champ_numero["valeur"] == donnees_verite["numero_facture"]


def test_envoyer_document_echec_extraction(client_api, tmp_path):
    contenu_pdf, _ = _pdf_bytes(Langue.FR, 1)

    cache = CacheLLM(tmp_path / "cache")
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientDefaillant()
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: cache

    reponse_envoi = client_api.post("/documents", files={"fichier": ("facture.pdf", contenu_pdf, "application/pdf")})
    identifiant = reponse_envoi.json()["id"]

    reponse_lecture = client_api.get(f"/documents/{identifiant}")
    resultat = reponse_lecture.json()
    assert resultat["statut"] == "echec"
    assert resultat["message_erreur"] is not None


def test_consulter_document_inexistant_404(client_api):
    reponse = client_api.get("/documents/id-inexistant")
    assert reponse.status_code == 404
