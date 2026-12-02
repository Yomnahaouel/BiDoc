"""Limite de taille, fichiers illisibles, plafond de pagination et mot de passe d'accès."""

import base64
import io
import random
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from api import main as module_api
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.cache import CacheLLM
from extraction.schema import Langue
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base


class Muet:
    def generer(self, prompt):
        return "pas du json"


@pytest.fixture
def client_api(tmp_path, monkeypatch):
    moteur = creer_moteur(f"sqlite:///{tmp_path}/test.db")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)
    module_api.app.dependency_overrides[module_api.dependance_fabrique_session] = lambda: fabrique
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: CacheLLM(tmp_path / "cache")
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: Muet()
    monkeypatch.setattr(module_api, "DOSSIER_UPLOADS", tmp_path / "uploads")
    with TestClient(module_api.app) as c:
        yield c
    module_api.app.dependency_overrides.clear()


def _pdf():
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    with tempfile.TemporaryDirectory() as tmp:
        chemin, _ = generer_document(facture, Path(tmp), "exemple")
        return chemin.read_bytes()


def _envoyer(client_api, contenu, nom="f.pdf", mime="application/pdf"):
    return client_api.post("/documents", files={"fichier": (nom, contenu, mime)})


def test_un_fichier_trop_volumineux_est_refuse_en_413(client_api, monkeypatch):
    monkeypatch.setenv("TAILLE_MAX_ENVOI_MO", "0.01")
    reponse = _envoyer(client_api, b"%PDF-1.4\n" + b"0" * 50_000)
    assert reponse.status_code == 413
    assert "volumineux" in reponse.json()["detail"]
    assert client_api.get("/documents").json()["total"] == 0


def test_un_pdf_valide_reste_accepte(client_api):
    assert _envoyer(client_api, _pdf()).status_code == 202


def test_un_faux_pdf_est_refuse_a_l_envoi(client_api):
    reponse = _envoyer(client_api, b"%PDF-1.4 ceci n'est pas un vrai pdf")
    assert reponse.status_code == 422
    assert "illisible" in reponse.json()["detail"]
    assert client_api.get("/documents").json()["total"] == 0


def test_une_fausse_image_est_refusee(client_api):
    reponse = _envoyer(client_api, b"\x89PNG\r\n\x1a\n" + b"nimportequoi", "a.png", "image/png")
    assert reponse.status_code == 422


def test_une_vraie_image_est_acceptee(client_api):
    tampon = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(tampon, format="PNG")
    assert _envoyer(client_api, tampon.getvalue(), "a.png", "image/png").status_code == 202


def test_dans_un_lot_le_fichier_invalide_ne_bloque_pas_les_autres(client_api):
    reponse = client_api.post("/documents/lot", files=[
        ("fichiers", ("ok.pdf", _pdf(), "application/pdf")),
        ("fichiers", ("faux.pdf", b"%PDF-1.4 faux", "application/pdf")),
    ])
    statuts = [d["statut"] for d in reponse.json()["documents"]]
    assert "rejete" in statuts and any(s != "rejete" for s in statuts)


def test_la_taille_de_page_est_plafonnee(client_api):
    assert client_api.get("/documents", params={"taille_page": 100000}).json()["taille_page"] == 100


# --- mot de passe d'accès ---

def _basic(mot_de_passe, utilisateur="salma"):
    return {"Authorization": "Basic " + base64.b64encode(f"{utilisateur}:{mot_de_passe}".encode()).decode()}


def test_sans_mot_de_passe_configure_l_acces_est_libre(client_api, monkeypatch):
    monkeypatch.delenv("ACCES_MOT_DE_PASSE", raising=False)
    assert client_api.get("/documents").status_code == 200


def test_avec_mot_de_passe_l_acces_sans_identifiants_est_refuse(client_api, monkeypatch):
    monkeypatch.setenv("ACCES_MOT_DE_PASSE", "secret")
    reponse = client_api.get("/documents")
    assert reponse.status_code == 401
    assert "Basic" in reponse.headers["www-authenticate"]
    assert client_api.get("/").status_code == 401  # le site aussi


def test_mauvais_mot_de_passe_refuse_bon_mot_de_passe_accepte(client_api, monkeypatch):
    monkeypatch.setenv("ACCES_MOT_DE_PASSE", "secret")
    assert client_api.get("/documents", headers=_basic("faux")).status_code == 401
    assert client_api.get("/documents", headers=_basic("secret")).status_code == 200
    assert client_api.get("/documents", headers=_basic("secret", "n'importe qui")).status_code == 200
    assert client_api.get("/", headers=_basic("secret")).status_code == 200


def test_un_en_tete_d_authentification_mal_forme_est_refuse(client_api, monkeypatch):
    monkeypatch.setenv("ACCES_MOT_DE_PASSE", "secret")
    assert client_api.get("/documents", headers={"Authorization": "Basic !!!pas-du-base64"}).status_code == 401
    assert client_api.get("/documents", headers={"Authorization": "Bearer secret"}).status_code == 401


def test_la_sante_reste_publique(client_api, monkeypatch):
    monkeypatch.setenv("ACCES_MOT_DE_PASSE", "secret")
    assert client_api.get("/sante").status_code == 200
