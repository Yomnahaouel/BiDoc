"""Relancer, supprimer et prévisualiser une facture."""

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


class Fidele:
    def __init__(self, facture):
        self.json = json.dumps(facture.model_dump(mode="json"), default=str)

    def generer(self, prompt):
        return self.json


class Defaillant:
    def generer(self, prompt):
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


def _deposer(client_api, llm=None):
    facture = generer_facture(Langue.FR, rng=random.Random(5))
    with tempfile.TemporaryDirectory() as tmp:
        chemin, _ = generer_document(facture, Path(tmp), "exemple")
        contenu = chemin.read_bytes()
    llm = llm or Fidele(facture)
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: llm
    reponse = client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")})
    return reponse.json()["id"], facture


def test_relancer_une_facture_en_echec_la_retraite(client_api):
    identifiant, facture = _deposer(client_api, Defaillant())
    assert client_api.get(f"/documents/{identifiant}").json()["statut"] == "echec"

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: Fidele(facture)
    assert client_api.post(f"/documents/{identifiant}/relancer").status_code == 202
    document = client_api.get(f"/documents/{identifiant}").json()
    assert document["statut"] == "termine"
    assert document["message_erreur"] is None
    assert len(document["champs"]) > 5


def test_relancer_remplace_les_corrections_et_la_validation(client_api):
    identifiant, _ = _deposer(client_api)
    client_api.patch(f"/documents/{identifiant}/champs/client_nom", json={"valeur": "Autre"})
    client_api.post(f"/documents/{identifiant}/validation", json={"valide_par": "Salma"})
    client_api.post(f"/documents/{identifiant}/relancer")
    document = client_api.get(f"/documents/{identifiant}").json()
    assert document["valide"] is False
    assert all(c["valeur_corrigee"] is None for c in document["champs"])


def test_relancer_un_document_inconnu_404(client_api):
    assert client_api.post("/documents/inconnu/relancer").status_code == 404


def test_supprimer_retire_la_facture_et_le_fichier(client_api, tmp_path):
    identifiant, _ = _deposer(client_api)
    assert list((tmp_path / "uploads").glob("*.pdf"))
    assert client_api.delete(f"/documents/{identifiant}").status_code == 204
    assert client_api.get(f"/documents/{identifiant}").status_code == 404
    assert client_api.get("/documents").json()["total"] == 0
    assert not list((tmp_path / "uploads").glob("*.pdf"))


def test_supprimer_un_document_inconnu_404(client_api):
    assert client_api.delete("/documents/inconnu").status_code == 404


def test_apercu_en_image_d_un_pdf(client_api):
    identifiant, _ = _deposer(client_api)
    assert client_api.get(f"/documents/{identifiant}/pages").json()["nombre"] >= 1
    reponse = client_api.get(f"/documents/{identifiant}/pages/1.png")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "image/png"
    assert reponse.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_apercu_page_inexistante_404(client_api):
    identifiant, _ = _deposer(client_api)
    assert client_api.get(f"/documents/{identifiant}/pages/99.png").status_code == 404
