"""Tests de ce que l'API fournit au site web : pages statiques, résumé enrichi, recherche."""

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


def _envoyer(client_api, seed: int, nom: str = "f.pdf"):
    facture = generer_facture(Langue.FR, rng=random.Random(seed))
    with tempfile.TemporaryDirectory() as tmp:
        chemin_pdf, _ = generer_document(facture, Path(tmp), "exemple")
        contenu = chemin_pdf.read_bytes()
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(facture.model_dump(mode="json"), default=str)
    )
    reponse = client_api.post("/documents", files={"fichier": (nom, contenu, "application/pdf")})
    return reponse.json()["id"], facture


def test_la_page_d_accueil_est_servie_a_la_racine(client_api):
    reponse = client_api.get("/")
    assert reponse.status_code == 200
    assert "text/html" in reponse.headers["content-type"]
    assert "BiDoc" in reponse.text


def test_les_scripts_du_site_sont_servis(client_api):
    for chemin in ("/js/app.js", "/js/util.js", "/css/app.css"):
        assert client_api.get(chemin).status_code == 200, chemin


def test_les_routes_de_l_api_ne_sont_pas_masquees_par_le_site(client_api):
    assert client_api.get("/sante").json()["statut"] == "ok"
    assert client_api.get("/documents").status_code == 200
    assert client_api.get("/statistiques/metier").status_code == 200


def test_le_resume_contient_les_informations_metier(client_api):
    _, facture = _envoyer(client_api, 1)
    resume = client_api.get("/documents").json()["documents"][0]
    assert resume["fournisseur"] == facture.fournisseur_nom
    assert resume["devise"] == facture.devise
    assert float(resume["total_ttc"]) == pytest.approx(float(facture.total_ttc))
    assert resume["valide"] is False
    assert isinstance(resume["nb_champs_a_verifier"], int)


def test_le_resume_indique_la_validation(client_api):
    identifiant, _ = _envoyer(client_api, 2)
    client_api.post(f"/documents/{identifiant}/validation", json={"valide_par": "Salma"})
    resume = client_api.get("/documents").json()["documents"][0]
    assert resume["valide"] is True


def test_recherche_par_nom_de_fichier(client_api):
    _envoyer(client_api, 1, "facture_alpha.pdf")
    _envoyer(client_api, 2, "devis_beta.pdf")
    trouves = client_api.get("/documents", params={"q": "ALPHA"}).json()
    assert trouves["total"] == 1
    assert trouves["documents"][0]["nom_fichier"] == "facture_alpha.pdf"
    assert client_api.get("/documents", params={"q": "inexistant"}).json()["total"] == 0
