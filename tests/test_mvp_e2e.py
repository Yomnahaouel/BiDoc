"""Test de bout en bout du MVP (T27) — jalon de fin de semaine 4.

Vérifie, via l'API réelle (TestClient), l'ensemble des exigences de
priorité haute du cahier des charges (EF-01 à EF-11), sur un document texte
(sans Tesseract requis, donc exécutable sur toute machine) et un document
scanné (EF-03, nécessite Tesseract — sauté localement, vérifié en Docker,
cf. tests/ocr/, tests/ingestion/test_lecteur.py et le test de fumée manuel
de T26, consigné dans TACHES.md).

Ce test utilise un faux client LLM scripté (fidèle à la vérité terrain),
cohérent avec le reste de la suite automatisée : la validation avec un
*vrai* LLM a été faite manuellement (T20, T25, T26) et n'est pas répétée
ici à chaque exécution de la suite, pour rester rapide et sans dépendance
réseau.
"""

from __future__ import annotations

import json
import random
import shutil

import pytest
from fastapi.testclient import TestClient

from api import main as module_api
from eval.degradation import degrader_en_image
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.cache import CacheLLM
from extraction.schema import Langue
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base

tesseract_disponible = shutil.which("tesseract") is not None


class ClientFidele:
    def __init__(self, reponse_json: str):
        self.reponse_json = reponse_json

    def generer(self, prompt: str) -> str:
        return self.reponse_json


class ClientFormatInvalide:
    """Simule un LLM qui ne respecte jamais le schéma, pour vérifier EF-06
    au niveau MVP : le document doit échouer proprement, pas planter l'API."""

    def generer(self, prompt: str) -> str:
        return "texte libre, jamais du JSON valide"


@pytest.fixture
def client_api(tmp_path, monkeypatch):
    moteur = creer_moteur(f"sqlite:///{tmp_path}/mvp.db")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)

    module_api.app.dependency_overrides[module_api.dependance_fabrique_session] = lambda: fabrique
    monkeypatch.setattr(module_api, "DOSSIER_UPLOADS", tmp_path / "uploads")

    with TestClient(module_api.app) as c:
        yield c

    module_api.app.dependency_overrides.clear()


def _attendre_fin_traitement(client_api, identifiant: str, tentatives: int = 20):
    """Avec TestClient (contexte `with`), la tâche de fond s'exécute avant
    le retour du POST : une seule lecture suffit en pratique. On boucle
    quand même par robustesse (ex. environnement plus lent)."""
    import time

    for _ in range(tentatives):
        reponse = client_api.get(f"/documents/{identifiant}")
        if reponse.json()["statut"] != "en_cours":
            return reponse
        time.sleep(0.2)
    return reponse


def test_mvp_document_texte_fr_bout_en_bout(client_api, tmp_path):
    """EF-01, EF-02, EF-05, EF-07, EF-08, EF-09, EF-10, EF-11 sur un
    document FR avec couche texte native."""
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    chemin_pdf, _ = generer_document(facture, tmp_path, "mvp_fr")

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(facture.model_dump(mode="json"), default=str)
    )
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: CacheLLM(tmp_path / "cache")

    # EF-01 : accepter un PDF. EF-10 : retourner un identifiant de traitement.
    reponse_envoi = client_api.post(
        "/documents", files={"fichier": ("facture.pdf", chemin_pdf.read_bytes(), "application/pdf")}
    )
    assert reponse_envoi.status_code == 202
    identifiant = reponse_envoi.json()["id"]
    assert identifiant

    # EF-11 : consultation d'un résultat par identifiant.
    reponse = _attendre_fin_traitement(client_api, identifiant)
    resultat = reponse.json()
    assert resultat["statut"] == "termine"

    # EF-02 : lecture directe de la couche texte (pas d'OCR pour un PDF texte).
    assert resultat["methode_lecture"] == "texte_direct"
    assert resultat["confiance_ocr"] is None

    # EF-05 : champs extraits conformes au schéma.
    champs = {c["nom"]: c["valeur"] for c in resultat["champs"]}
    assert champs["numero_facture"] == facture.numero_facture
    assert champs["fournisseur_nom"] == facture.fournisseur_nom

    # EF-07 : score de confiance par champ.
    confiances = {c["nom"]: c["confiance"] for c in resultat["champs"]}
    assert all(0.0 <= v <= 1.0 for v in confiances.values())

    # EF-08 : drapeau de relecture (document cohérent -> pas de relecture).
    assert resultat["necessite_relecture"] is False

    # EF-09 : document et champs bien enregistrés (relecture via l'API déjà
    # prouvée par les assertions ci-dessus — persistance en base vérifiée).
    assert len(resultat["champs"]) > 0


def test_mvp_format_non_supporte_rejete(client_api):
    """EF-01 : un format hors PDF/PNG/JPEG est explicitement rejeté."""
    reponse = client_api.post("/documents", files={"fichier": ("doc.txt", b"contenu", "text/plain")})
    assert reponse.status_code == 422


def test_mvp_echec_extraction_ne_fait_pas_planter_lapi(client_api, tmp_path):
    """EF-06 au niveau MVP : un LLM qui ne respecte jamais le schéma
    produit un document en échec proprement journalisé, pas une panne de
    l'API ni une réponse silencieusement incorrecte."""
    facture = generer_facture(Langue.FR, rng=random.Random(2))
    chemin_pdf, _ = generer_document(facture, tmp_path, "mvp_echec")

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFormatInvalide()
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: CacheLLM(tmp_path / "cache")

    reponse_envoi = client_api.post(
        "/documents", files={"fichier": ("facture.pdf", chemin_pdf.read_bytes(), "application/pdf")}
    )
    identifiant = reponse_envoi.json()["id"]

    reponse = _attendre_fin_traitement(client_api, identifiant)
    resultat = reponse.json()
    assert resultat["statut"] == "echec"
    assert resultat["message_erreur"] is not None
    assert resultat["champs"] == []


@pytest.mark.skipif(not tesseract_disponible, reason="tesseract non installé sur cette machine")
def test_mvp_document_scanne_bascule_sur_ocr(client_api, tmp_path):
    """EF-03, EF-04 au niveau MVP : un document scanné (sans couche texte)
    bascule sur l'OCR et détecte correctement la langue dominante."""
    facture = generer_facture(Langue.FR, rng=random.Random(3))
    chemin_pdf, _ = generer_document(facture, tmp_path, "mvp_scan")
    chemin_scan = tmp_path / "scan.jpg"
    degrader_en_image(chemin_pdf, chemin_scan, rng=random.Random(0))

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: ClientFidele(
        json.dumps(facture.model_dump(mode="json"), default=str)
    )
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: CacheLLM(tmp_path / "cache")

    reponse_envoi = client_api.post(
        "/documents", files={"fichier": ("scan.jpg", chemin_scan.read_bytes(), "image/jpeg")}
    )
    identifiant = reponse_envoi.json()["id"]

    reponse = _attendre_fin_traitement(client_api, identifiant)
    resultat = reponse.json()
    assert resultat["statut"] == "termine"
    assert resultat["methode_lecture"] == "ocr"
    assert resultat["langue"] == "fr"
    assert resultat["confiance_ocr"] is not None
