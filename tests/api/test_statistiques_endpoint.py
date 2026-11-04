"""Tests du point d'entrée /statistiques (T31, EF-14)."""

import json
import random
import tempfile
from pathlib import Path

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


def test_statistiques_base_vide(client_api):
    reponse = client_api.get("/statistiques")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["volume_total"] == 0


def test_statistiques_apres_traitement(client_api):
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    with tempfile.TemporaryDirectory() as tmp:
        chemin_pdf, _ = generer_document(facture, Path(tmp), "exemple")
        contenu = chemin_pdf.read_bytes()

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(facture.model_dump(mode="json"), default=str)
    )
    client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")})

    corps = client_api.get("/statistiques").json()
    assert corps["volume_total"] == 1
    assert corps["volume_par_statut"]["termine"] == 1
    assert corps["volume_par_langue"]["fr"] == 1
    assert corps["taux_reussite_par_champ"]["numero_facture"] == 1.0
