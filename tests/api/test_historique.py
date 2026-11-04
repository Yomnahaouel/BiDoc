"""Tests de l'historique des traitements (T28, EF-12)."""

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
        return "jamais du json valide"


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


def _envoyer(client_api, langue: Langue, seed: int, client_llm=None, tmp_path=None):
    import json
    import tempfile
    from pathlib import Path

    facture = generer_facture(langue, rng=random.Random(seed))
    with tempfile.TemporaryDirectory() as tmp:
        chemin_pdf, _ = generer_document(facture, Path(tmp), "exemple")
        contenu = chemin_pdf.read_bytes()

    if client_llm is not None:
        module_api.app.dependency_overrides[module_api.dependance_client] = lambda: client_llm
    else:
        module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
            json.dumps(facture.model_dump(mode="json"), default=str)
        )

    reponse = client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")})
    return reponse.json()["id"], facture


def test_lister_documents_vide(client_api):
    reponse = client_api.get("/documents")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["total"] == 0
    assert corps["documents"] == []


def test_lister_documents_apres_envois(client_api):
    _envoyer(client_api, Langue.FR, 1)
    _envoyer(client_api, Langue.AR, 2)
    _envoyer(client_api, Langue.FR, 3)

    reponse = client_api.get("/documents")
    corps = reponse.json()
    assert corps["total"] == 3
    assert len(corps["documents"]) == 3


def test_lister_documents_trie_du_plus_recent(client_api):
    id1, _ = _envoyer(client_api, Langue.FR, 1)
    id2, _ = _envoyer(client_api, Langue.FR, 2)

    documents = client_api.get("/documents").json()["documents"]
    assert documents[0]["id"] == id2  # le plus récent en premier
    assert documents[1]["id"] == id1


def test_lister_documents_filtre_par_langue(client_api):
    _envoyer(client_api, Langue.FR, 1)
    _envoyer(client_api, Langue.AR, 2)

    documents = client_api.get("/documents", params={"langue": "ar"}).json()["documents"]
    assert len(documents) == 1
    assert documents[0]["langue"] == "ar"


def test_lister_documents_filtre_par_statut(client_api):
    _envoyer(client_api, Langue.FR, 1)
    _envoyer(client_api, Langue.FR, 2, client_llm=ClientDefaillant())

    documents_echec = client_api.get("/documents", params={"statut": "echec"}).json()["documents"]
    assert len(documents_echec) == 1
    assert documents_echec[0]["statut"] == "echec"

    documents_termines = client_api.get("/documents", params={"statut": "termine"}).json()["documents"]
    assert len(documents_termines) == 1


def test_lister_documents_statut_invalide_422(client_api):
    reponse = client_api.get("/documents", params={"statut": "n_importe_quoi"})
    assert reponse.status_code == 422


def test_lister_documents_pagination(client_api):
    for i in range(5):
        _envoyer(client_api, Langue.FR, i)

    page1 = client_api.get("/documents", params={"page": 1, "taille_page": 2}).json()
    assert page1["total"] == 5
    assert len(page1["documents"]) == 2

    page3 = client_api.get("/documents", params={"page": 3, "taille_page": 2}).json()
    assert len(page3["documents"]) == 1  # dernier document, page partielle


def test_lister_documents_page_invalide_422(client_api):
    reponse = client_api.get("/documents", params={"page": 0})
    assert reponse.status_code == 422
