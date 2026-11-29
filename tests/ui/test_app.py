"""Tests de l'interface Streamlit (T30-T31, EF-13, EF-14).

Les fonctions utilitaires (sans appel `st.*`) sont testées directement.
Le rendu de page est testé via `streamlit.testing.v1.AppTest`, qui exécute
le script dans un espace de noms isolé (pas le module importé par ce
fichier de test) : les appels réseau sont donc simulés en patchant
directement `requests.get` / `requests.post` / `requests.patch`, pas les
fonctions de `ui.app`, qui ne seraient pas vues par le script sandboxé.

Les trois onglets (`st.tabs`) exécutent tous leur contenu à chaque script
run, qu'ils soient visuellement actifs ou non : toute simulation de
`requests.get` doit donc répondre à `/documents` (historique) et à
`/statistiques` (tableau de bord), pas seulement à l'URL testée.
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

HISTORIQUE_VIDE = {"total": 0, "documents": []}
STATISTIQUES_VIDES = {
    "volume_total": 0,
    "volume_par_statut": {},
    "volume_par_langue": {},
    "taux_relecture_par_langue": {},
    "confiance_moyenne_par_champ": {},
    "taux_reussite_par_champ": {},
}


def _reponse_factice(donnees, statut_code: int = 200):
    reponse = SimpleNamespace()
    reponse.status_code = statut_code
    reponse.json = lambda: donnees
    reponse.content = donnees if isinstance(donnees, bytes) else b""
    reponse.raise_for_status = lambda: None
    return reponse


def _routeur_get(reponses_par_suffixe: dict[str, object]):
    """Construit un faux `requests.get` : répond selon le suffixe de l'URL
    demandée, avec l'historique, les statistiques et un export vides par
    défaut (tous appelés, un onglet par onglet, à chaque run — l'export est
    un bouton de téléchargement, qui prépare ses données à chaque run)."""
    base: dict[str, object] = {
        "/documents": HISTORIQUE_VIDE,
        "/statistiques": STATISTIQUES_VIDES,
        "/documents/export": b"id,nom_fichier\n",
    }
    base.update(reponses_par_suffixe)

    def faux_get(url, **kwargs):
        for suffixe, donnees in base.items():
            if url.endswith(suffixe):
                if isinstance(donnees, tuple):
                    return _reponse_factice(donnees[0], statut_code=donnees[1])
                return _reponse_factice(donnees)
        raise AssertionError(f"URL inattendue : {url}")

    return faux_get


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
    monkeypatch.setattr(requests, "get", _routeur_get({}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()

    assert not at.exception
    assert at.title[0].value == "BiDoc — Extraction de factures bilingues FR/AR"


def test_onglet_historique_affiche_le_total(monkeypatch):
    historique = {
        "total": 2,
        "documents": [
            {"id": "a", "nom_fichier": "f1.pdf", "statut": "termine", "langue": "fr", "necessite_relecture": False},
            {"id": "b", "nom_fichier": "f2.pdf", "statut": "termine", "langue": "ar", "necessite_relecture": True},
        ],
    }
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents": historique}))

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
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents/doc-1": document}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("doc-1").run()

    assert not at.exception
    titres_expander = [e.label for e in at.expander]
    assert any("numero_facture" in t for t in titres_expander)
    assert any("fournisseur_nom" in t for t in titres_expander)


def test_document_introuvable_affiche_une_erreur(monkeypatch):
    monkeypatch.setattr(
        requests, "get", _routeur_get({"/documents/id-inexistant": ({"detail": "introuvable"}, 404)})
    )

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("id-inexistant").run()

    assert not at.exception
    assert any("introuvable" in e.value.lower() for e in at.error)


def test_tableau_de_bord_affiche_les_metriques(monkeypatch):
    stats = {
        "volume_total": 10,
        "volume_par_statut": {"termine": 8, "echec": 2},
        "volume_par_langue": {"fr": 5, "ar": 3},
        "taux_relecture_par_langue": {"fr": 0.1, "ar": 0.4},
        "confiance_moyenne_par_champ": {"numero_facture": 0.9},
        "taux_reussite_par_champ": {"numero_facture": 0.9},
    }
    monkeypatch.setattr(requests, "get", _routeur_get({"/statistiques": stats}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()

    assert not at.exception
    valeurs_metriques = [m.value for m in at.metric]
    assert "10" in valeurs_metriques


def test_onglet_historique_a_les_boutons_dexport(monkeypatch):
    monkeypatch.setattr(requests, "get", _routeur_get({}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()

    assert not at.exception
    labels_boutons = [b.label for b in at.button if hasattr(b, "label")]
    download_labels = [d.label for d in at.get("download_button")] if at.get("download_button") else []
    tous_labels = labels_boutons + download_labels
    assert any("CSV" in label for label in tous_labels)
    assert any("Excel" in label for label in tous_labels)


def test_tableau_de_bord_vide_sans_erreur(monkeypatch):
    monkeypatch.setattr(requests, "get", _routeur_get({}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()

    assert not at.exception
