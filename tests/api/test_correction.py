"""Tests de la correction manuelle de champ (T29, EF-13 — volet API)."""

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


@pytest.fixture
def document_termine(client_api):
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    with tempfile.TemporaryDirectory() as tmp:
        chemin_pdf, _ = generer_document(facture, Path(tmp), "exemple")
        contenu = chemin_pdf.read_bytes()

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(facture.model_dump(mode="json"), default=str)
    )
    reponse = client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")})
    return reponse.json()["id"], facture


def test_corriger_champ_conserve_la_valeur_dorigine(client_api, document_termine):
    identifiant, facture = document_termine

    reponse = client_api.patch(
        f"/documents/{identifiant}/champs/fournisseur_nom", json={"valeur": "Nom Corrigé Manuellement"}
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["valeur"] == facture.fournisseur_nom  # inchangée
    assert corps["valeur_corrigee"] == "Nom Corrigé Manuellement"


def test_correction_visible_sur_consultation_du_document(client_api, document_termine):
    identifiant, _ = document_termine
    client_api.patch(f"/documents/{identifiant}/champs/numero_facture", json={"valeur": "FAC-CORRIGE"})

    resultat = client_api.get(f"/documents/{identifiant}").json()
    champ = next(c for c in resultat["champs"] if c["nom"] == "numero_facture")
    assert champ["valeur_corrigee"] == "FAC-CORRIGE"


def test_corriger_champ_document_inexistant_404(client_api):
    reponse = client_api.patch("/documents/id-inexistant/champs/numero_facture", json={"valeur": "x"})
    assert reponse.status_code == 404


def test_corriger_champ_inexistant_404(client_api, document_termine):
    identifiant, _ = document_termine
    reponse = client_api.patch(f"/documents/{identifiant}/champs/champ_qui_nexiste_pas", json={"valeur": "x"})
    assert reponse.status_code == 404


def test_corriger_champ_accepte_une_valeur_structuree(client_api, document_termine):
    identifiant, _ = document_termine
    nouvelles_lignes = [{"designation": "Nouvelle ligne", "quantite": 1, "prix_unitaire": 10, "montant": 10}]

    reponse = client_api.patch(f"/documents/{identifiant}/champs/lignes", json={"valeur": nouvelles_lignes})
    assert reponse.status_code == 200
    assert reponse.json()["valeur_corrigee"] == nouvelles_lignes
