"""Tests du traitement par lot (T35, EF-16)."""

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


def _pdf_bytes(langue: Langue, seed: int) -> tuple[bytes, dict]:
    facture = generer_facture(langue, rng=random.Random(seed))
    with tempfile.TemporaryDirectory() as tmp:
        chemin_pdf, _ = generer_document(facture, Path(tmp), "exemple")
        return chemin_pdf.read_bytes(), facture.model_dump(mode="json")


def test_envoyer_lot_deux_documents_valides(client_api):
    contenu1, verite1 = _pdf_bytes(Langue.FR, 1)
    contenu2, verite2 = _pdf_bytes(Langue.FR, 2)

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(verite1, default=str)
    )

    reponse = client_api.post(
        "/documents/lot",
        files=[
            ("fichiers", ("f1.pdf", contenu1, "application/pdf")),
            ("fichiers", ("f2.pdf", contenu2, "application/pdf")),
        ],
    )
    assert reponse.status_code == 202
    corps = reponse.json()
    assert len(corps["documents"]) == 2
    assert all(d["statut"] == "en_cours" for d in corps["documents"])
    assert all(d["id"] for d in corps["documents"])

    # Les deux sont bien traités (tâches de fond exécutées avant le retour,
    # cf. test_main.py pour la même remarque sur TestClient).
    for element in corps["documents"]:
        resultat = client_api.get(f"/documents/{element['id']}").json()
        assert resultat["statut"] == "termine"


def test_envoyer_lot_fichier_invalide_nempeche_pas_les_autres(client_api):
    contenu_valide, verite = _pdf_bytes(Langue.FR, 1)
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(verite, default=str)
    )

    reponse = client_api.post(
        "/documents/lot",
        files=[
            ("fichiers", ("invalide.txt", b"contenu quelconque", "text/plain")),
            ("fichiers", ("valide.pdf", contenu_valide, "application/pdf")),
        ],
    )
    assert reponse.status_code == 202
    corps = reponse.json()
    assert len(corps["documents"]) == 2

    rejete = next(d for d in corps["documents"] if d["nom_fichier"] == "invalide.txt")
    assert rejete["statut"] == "rejete"
    assert rejete["id"] is None
    assert rejete["erreur"] is not None

    accepte = next(d for d in corps["documents"] if d["nom_fichier"] == "valide.pdf")
    assert accepte["statut"] == "en_cours"
    assert accepte["id"] is not None


def test_envoyer_lot_vide(client_api):
    reponse = client_api.post("/documents/lot", files=[])
    assert reponse.status_code in (200, 202, 422)  # selon la gestion FastAPI d'une liste vide


def test_lot_apparait_dans_lhistorique(client_api):
    contenu, verite = _pdf_bytes(Langue.FR, 1)
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(verite, default=str)
    )

    client_api.post("/documents/lot", files=[("fichiers", ("f.pdf", contenu, "application/pdf"))])

    historique = client_api.get("/documents").json()
    assert historique["total"] == 1
