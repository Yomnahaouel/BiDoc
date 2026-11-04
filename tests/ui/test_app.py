"""Tests de l'interface Streamlit (T30, EF-13 — volet interface).

Les fonctions utilitaires (sans appel `st.*`) sont testées directement.
Le rendu de page est testé via `streamlit.testing.v1.AppTest`, qui exécute
le script dans un espace de noms isolé (pas le module importé par ce
fichier de test) : les appels réseau sont donc simulés en patchant
directement `requests.get` / `requests.post` / `requests.patch`, pas les
fonctions de `ui.app`, qui ne seraient pas vues par le script sandboxé.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import requests
from streamlit.testing.v1 import AppTest

from ui.app import est_sous_le_seuil, valeur_a_afficher

# Chemin absolu : AppTest.from_file() résout un chemin relatif par rapport
# au fichier appelant, pas à la racine du projet / au répertoire courant.
CHEMIN_APP = str(Path(__file__).resolve().parents[2] / "ui" / "app.py")


def _reponse_factice(donnees, statut_code: int = 200):
    reponse = SimpleNamespace()
    reponse.status_code = statut_code
    reponse.json = lambda: donnees
    reponse.raise_for_status = lambda: None
    return reponse


def test_est_sous_le_seuil():
    assert est_sous_le_seuil(0.5, seuil=0.80) is True
    assert est_sous_le_seuil(0.90, seuil=0.80) is False
    assert est_sous_le_seuil(None, seuil=0.80) is False  # pas de confiance connue -> pas signalé


def test_valeur_a_afficher_sans_correction():
    champ = {"valeur": "original", "valeur_corrigee": None}
    assert valeur_a_afficher(champ) == "original"


def test_valeur_a_afficher_avec_correction():
    champ = {"valeur": "original", "valeur_corrigee": "corrige"}
    assert valeur_a_afficher(champ) == "corrige"


def test_page_se_charge_sans_erreur(monkeypatch):
    monkeypatch.setattr(requests, "get", lambda *a, **k: _reponse_factice({"total": 0, "documents": []}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()

    assert not at.exception
    assert at.title[0].value == "BiDoc — Extraction de factures bilingues FR/AR"


def test_onglet_historique_affiche_le_total(monkeypatch):
    def faux_get(url, **kwargs):
        if url.endswith("/documents"):
            return _reponse_factice(
                {
                    "total": 2,
                    "documents": [
                        {
                            "id": "a",
                            "nom_fichier": "f1.pdf",
                            "statut": "termine",
                            "langue": "fr",
                            "necessite_relecture": False,
                        },
                        {
                            "id": "b",
                            "nom_fichier": "f2.pdf",
                            "statut": "termine",
                            "langue": "ar",
                            "necessite_relecture": True,
                        },
                    ],
                }
            )
        raise AssertionError(f"URL inattendue : {url}")

    monkeypatch.setattr(requests, "get", faux_get)

    at = AppTest.from_file(CHEMIN_APP)
    at.run()

    assert not at.exception
    textes_caption = [c.value for c in at.caption]
    assert any("2 document" in t for t in textes_caption)


def test_consulter_document_affiche_les_champs(monkeypatch):
    document = {
        "id": "doc-1",
        "nom_fichier": "f.pdf",
        "statut": "termine",
        "langue": "fr",
        "methode_lecture": "texte_direct",
        "confiance_ocr": None,
        "necessite_relecture": False,
        "duree_traitement_ms": 1200,
        "message_erreur": None,
        "champs": [
            {"nom": "numero_facture", "valeur": "FAC-001", "confiance": 0.95, "valeur_corrigee": None},
            {"nom": "fournisseur_nom", "valeur": "Société X", "confiance": 0.50, "valeur_corrigee": None},
        ],
    }

    def faux_get(url, **kwargs):
        if url.endswith("/documents"):
            return _reponse_factice({"total": 0, "documents": []})
        if url.endswith("/documents/doc-1"):
            return _reponse_factice(document)
        raise AssertionError(f"URL inattendue : {url}")

    monkeypatch.setattr(requests, "get", faux_get)

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("doc-1").run()

    assert not at.exception
    titres_expander = [e.label for e in at.expander]
    assert any("numero_facture" in t for t in titres_expander)
    assert any("fournisseur_nom" in t for t in titres_expander)


def test_document_introuvable_affiche_une_erreur(monkeypatch):
    def faux_get(url, **kwargs):
        if url.endswith("/documents"):
            return _reponse_factice({"total": 0, "documents": []})
        return _reponse_factice({"detail": "introuvable"}, statut_code=404)

    monkeypatch.setattr(requests, "get", faux_get)

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("id-inexistant").run()

    assert not at.exception
    assert any("introuvable" in e.value.lower() for e in at.error)
