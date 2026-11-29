"""Tests du point d'entrée d'export (T34, EF-15)."""

import io
import json
import random
import tempfile
from pathlib import Path

import pandas as pd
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


def _envoyer_document(client_api):
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    with tempfile.TemporaryDirectory() as tmp:
        chemin_pdf, _ = generer_document(facture, Path(tmp), "exemple")
        contenu = chemin_pdf.read_bytes()

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(facture.model_dump(mode="json"), default=str)
    )
    client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")})
    return facture


def test_export_csv_vide(client_api):
    reponse = client_api.get("/documents/export", params={"format": "csv"})
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith("text/csv")
    df = pd.read_csv(io.BytesIO(reponse.content))
    assert len(df) == 0
    assert "numero_facture" in df.columns


def test_export_csv_avec_donnees(client_api):
    facture = _envoyer_document(client_api)

    reponse = client_api.get("/documents/export", params={"format": "csv"})
    assert reponse.status_code == 200
    df = pd.read_csv(io.BytesIO(reponse.content))
    assert len(df) == 1
    assert df.iloc[0]["numero_facture"] == facture.numero_facture


def test_export_excel_avec_donnees(client_api):
    facture = _envoyer_document(client_api)

    reponse = client_api.get("/documents/export", params={"format": "xlsx"})
    assert reponse.status_code == 200
    assert "spreadsheetml" in reponse.headers["content-type"]
    df = pd.read_excel(io.BytesIO(reponse.content))
    assert df.iloc[0]["numero_facture"] == facture.numero_facture


def test_export_format_invalide_422(client_api):
    reponse = client_api.get("/documents/export", params={"format": "pdf"})
    assert reponse.status_code == 422


def test_export_statut_invalide_422(client_api):
    reponse = client_api.get("/documents/export", params={"statut": "n_importe_quoi"})
    assert reponse.status_code == 422


def test_export_defaut_est_csv(client_api):
    reponse = client_api.get("/documents/export")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith("text/csv")


def test_route_export_ne_percute_pas_consultation_document(client_api):
    """Régression : /documents/export doit être déclarée avant
    /documents/{identifiant}, sinon FastAPI la confond avec une consultation
    de document dont l'identifiant serait "export"."""
    reponse = client_api.get("/documents/export")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith("text/csv")  # pas un 404 "document introuvable"
