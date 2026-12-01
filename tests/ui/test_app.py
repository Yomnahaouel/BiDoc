"""Tests de l'interface Streamlit (T30-T31, EF-13, EF-14).

Les fonctions utilitaires (sans appel `st.*`) sont testées directement.
Le rendu de page est testé via `streamlit.testing.v1.AppTest`, qui exécute
le script dans un espace de noms isolé (pas le module importé par ce
fichier de test) : les appels réseau sont donc simulés en patchant
directement `requests.get` / `requests.post` / `requests.patch`, pas les
fonctions de `ui.app`, qui ne seraient pas vues par le script sandboxé.

Navigation par page unique (barre latérale, `st.radio`) : contrairement à
`st.tabs` (où tout le contenu des onglets s'exécute à chaque run), seule la
page sélectionnée s'exécute ici. `_aller_a_la_page()` bascule la page avant
de vérifier son contenu.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import requests
from streamlit.testing.v1 import AppTest

from ui.app import (
    PAGE_HISTORIQUE,
    PAGE_TABLEAU_DE_BORD,
    est_sous_le_seuil,
    lignes_vers_tableau,
    rendre_apercu,
    tableau_vers_lignes,
    valeur_a_afficher,
)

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


STATISTIQUES_METIER_VIDES = {
    "nombre_factures": 0,
    "totaux_par_devise": {},
    "montant_par_mois": [],
    "top_fournisseurs": [],
    "top_clients": [],
    "top_produits": [],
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
    demandée, avec l'historique et les statistiques vides par défaut."""
    base: dict[str, object] = {
        "/documents": HISTORIQUE_VIDE,
        "/statistiques": STATISTIQUES_VIDES,
        "/documents/export": b"id,nom_fichier\n",
        "/statistiques/metier": STATISTIQUES_METIER_VIDES,
        "/fichier": b"",  # aperçu indisponible : n'empêche pas la relecture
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


def _aller_a_la_page(at: AppTest, page: str) -> AppTest:
    at.sidebar.radio[0].set_value(page).run()
    return at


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


def test_envoyer_lot_documents_appelle_lendpoint_de_lot(monkeypatch):
    """Vérifie que l'envoi groupé construit bien une requête multipart avec
    une entrée "fichiers" par fichier (le format attendu par l'API,
    POST /documents/lot, EF-16) et retourne la liste des résultats."""
    from ui.app import envoyer_lot_documents

    requetes_capturees = {}

    def faux_post(url, files=None, **kwargs):
        requetes_capturees["url"] = url
        requetes_capturees["files"] = files
        reponse = SimpleNamespace()
        reponse.raise_for_status = lambda: None
        reponse.json = lambda: {
            "documents": [
                {"nom_fichier": "a.pdf", "id": "id-a", "statut": "en_cours", "erreur": None},
                {"nom_fichier": "b.pdf", "id": None, "statut": "rejete", "erreur": "format non supporté"},
            ]
        }
        return reponse

    monkeypatch.setattr(requests, "post", faux_post)

    resultats = envoyer_lot_documents(
        "http://api.test", [("a.pdf", b"contenu-a"), ("b.pdf", b"contenu-b")]
    )

    assert requetes_capturees["url"] == "http://api.test/documents/lot"
    assert [champ for champ, _ in requetes_capturees["files"]] == ["fichiers", "fichiers"]
    assert len(resultats) == 2
    assert resultats[0]["statut"] == "en_cours"
    assert resultats[1]["statut"] == "rejete"


def test_page_se_charge_sans_erreur(monkeypatch):
    monkeypatch.setattr(requests, "get", _routeur_get({}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()

    assert not at.exception
    # Page par défaut : « Nouveau document ».
    titres = [h.value for h in at.header]
    assert "Envoyer une ou plusieurs factures" in titres


def test_navigation_sidebar_propose_les_trois_pages(monkeypatch):
    monkeypatch.setattr(requests, "get", _routeur_get({}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()

    assert not at.exception
    options = at.sidebar.radio[0].options
    assert len(options) == 3


def test_historique_affiche_le_total(monkeypatch):
    historique = {
        "total": 2,
        "documents": [
            {
                "id": "a",
                "nom_fichier": "f1.pdf",
                "statut": "termine",
                "langue": "fr",
                "necessite_relecture": False,
                "cree_le": "2026-01-01T10:00:00",
                "methode_lecture": "texte_direct",
                "duree_traitement_ms": 1000,
            },
            {
                "id": "b",
                "nom_fichier": "f2.pdf",
                "statut": "termine",
                "langue": "ar",
                "necessite_relecture": True,
                "cree_le": "2026-01-02T11:00:00",
                "methode_lecture": "ocr",
                "duree_traitement_ms": 2000,
            },
        ],
    }
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents": historique}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    _aller_a_la_page(at, PAGE_HISTORIQUE)

    assert not at.exception
    textes_caption = [c.value for c in at.caption]
    assert any("2 document" in t for t in textes_caption)
    # Le tableau affiche bien les deux factures (une ligne par document).
    assert len(at.dataframe) == 1
    assert len(at.dataframe[0].value) == 2


def test_historique_distingue_deux_factures_de_meme_nom(monkeypatch):
    """Régression : deux factures portant le même nom de fichier (fréquent
    en pratique — tout le monde reçoit "facture.pdf" par email) doivent
    apparaître comme deux choix distincts dans le menu « Ouvrir une
    facture », pas fusionner en un seul (la clé du menu doit être
    l'identifiant, pas un libellé qui peut coïncider)."""
    historique = {
        "total": 2,
        "documents": [
            {
                "id": "id-ancienne",
                "nom_fichier": "facture.pdf",
                "statut": "termine",
                "langue": "fr",
                "necessite_relecture": False,
                "cree_le": "2026-01-01T10:00:00",
                "methode_lecture": "texte_direct",
                "duree_traitement_ms": 1000,
            },
            {
                "id": "id-recente",
                "nom_fichier": "facture.pdf",
                "statut": "termine",
                "langue": "fr",
                "necessite_relecture": False,
                "cree_le": "2026-01-02T11:00:00",
                "methode_lecture": "texte_direct",
                "duree_traitement_ms": 1000,
            },
        ],
    }
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents": historique}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    _aller_a_la_page(at, PAGE_HISTORIQUE)

    assert not at.exception
    selection_ouverture = next(s for s in at.selectbox if s.label == "Ouvrir une facture")
    options = selection_ouverture.options
    assert len(options) == 3  # "—" + les deux factures, bien distinctes
    assert len(set(options)) == 3


def test_ouvrir_une_facture_depuis_lhistorique_ne_plante_pas(monkeypatch):
    """Régression : cliquer sur « Ouvrir cette facture » levait
    StreamlitWidgetAlreadyInstantiatedError (la clé "page", liée au widget
    de navigation déjà instancié plus tôt dans le run, était modifiée
    directement au lieu de passer par une clé d'attente)."""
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
        "type_fichier": "pdf",
        "valide": False,
        "valide_le": None,
        "valide_par": None,
        "champs": [],
    }
    historique = {
        "total": 1,
        "documents": [
            {
                "id": "doc-1",
                "nom_fichier": "f.pdf",
                "statut": "termine",
                "langue": "fr",
                "necessite_relecture": False,
                "cree_le": "2026-01-01T10:00:00",
                "methode_lecture": "texte_direct",
                "duree_traitement_ms": 1000,
            }
        ],
    }
    monkeypatch.setattr(
        requests, "get", _routeur_get({"/documents": historique, "/documents/doc-1": document})
    )

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    _aller_a_la_page(at, PAGE_HISTORIQUE)
    assert not at.exception

    selection_ouverture = next(s for s in at.selectbox if s.label == "Ouvrir une facture")
    selection_ouverture.set_value("doc-1").run()
    assert not at.exception

    bouton_ouvrir = next(b for b in at.button if b.label == "Ouvrir cette facture")
    bouton_ouvrir.click().run()

    assert not at.exception  # avant le correctif : StreamlitWidgetAlreadyInstantiatedError
    # Bascule effectivement sur la page « Nouveau document », document chargé.
    assert any(h.value == "Envoyer une ou plusieurs factures" for h in at.header)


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
        "type_fichier": "pdf",
        "valide": False,
        "valide_le": None,
        "valide_par": None,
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
    libelles = [t.label for t in at.text_input]
    # Libellés métier, pas les noms techniques des champs.
    assert any("N° de facture" in t for t in libelles)
    assert any("Fournisseur" in t for t in libelles)
    assert not any("numero_facture" in t for t in libelles)


def test_document_introuvable_affiche_une_erreur(monkeypatch):
    monkeypatch.setattr(
        requests, "get", _routeur_get({"/documents/id-inexistant": ({"detail": "introuvable"}, 404)})
    )

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("id-inexistant").run()

    assert not at.exception
    assert any("introuvable" in e.value.lower() for e in at.error)


def test_document_en_cours_propose_dactualiser(monkeypatch):
    document = {
        "id": "doc-2",
        "nom_fichier": "f.pdf",
        "statut": "en_cours",
        "langue": None,
        "methode_lecture": None,
        "confiance_ocr": None,
        "necessite_relecture": False,
        "duree_traitement_ms": None,
        "message_erreur": None,
        "type_fichier": "pdf",
        "valide": False,
        "valide_le": None,
        "valide_par": None,
        "champs": [],
    }
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents/doc-2": document}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("doc-2").run()

    assert not at.exception
    labels_boutons = [b.label for b in at.button]
    assert any("Actualiser" in label for label in labels_boutons)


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
    _aller_a_la_page(at, PAGE_TABLEAU_DE_BORD)

    assert not at.exception
    valeurs_metriques = [m.value for m in at.metric]
    assert "10" in valeurs_metriques


def test_historique_a_les_boutons_dexport(monkeypatch):
    monkeypatch.setattr(requests, "get", _routeur_get({}))

    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    _aller_a_la_page(at, PAGE_HISTORIQUE)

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
    _aller_a_la_page(at, PAGE_TABLEAU_DE_BORD)

    assert not at.exception


def _document_termine(**overrides):
    document = {
        "id": "doc-9", "nom_fichier": "f.pdf", "statut": "termine", "langue": "fr",
        "methode_lecture": "texte_direct", "confiance_ocr": None, "necessite_relecture": False,
        "duree_traitement_ms": 1000, "message_erreur": None, "type_fichier": "pdf",
        "valide": False, "valide_le": None, "valide_par": None,
        "champs": [
            {"nom": "numero_facture", "valeur": "FAC-9", "confiance": 1.0, "valeur_corrigee": None},
            {"nom": "fournisseur_nom", "valeur": "Alpha", "confiance": 0.6, "valeur_corrigee": None},
            {"nom": "lignes", "valeur": [
                {"designation": "Ciment", "quantite": "2", "prix_unitaire": "50", "montant": "100"}],
             "confiance": 1.0, "valeur_corrigee": None},
        ],
    }
    document.update(overrides)
    return document


def test_facture_non_validee_propose_de_valider(monkeypatch):
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents/doc-9": _document_termine()}))
    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("doc-9").run()

    assert not at.exception
    assert any("Valider cette facture" in b.label for b in at.button)


def test_facture_validee_affiche_qui_et_quand(monkeypatch):
    doc = _document_termine(valide=True, valide_le="2026-02-03T10:30:00+00:00", valide_par="Salma")
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents/doc-9": doc}))
    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("doc-9").run()

    assert not at.exception
    assert any("Salma" in s.value for s in at.success)
    assert any("Annuler la validation" in b.label for b in at.button)


def test_les_champs_sont_modifiables_et_les_lignes_en_tableau(monkeypatch):
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents/doc-9": _document_termine()}))
    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    at.text_input[0].input("doc-9").run()

    assert not at.exception
    libelles = [t.label for t in at.text_input]
    assert any("N° de facture" in label for label in libelles)
    assert any(label.startswith("🔴") and "Fournisseur" in label for label in libelles)  # 0.6 < seuil
    assert any(label.startswith("🟢") and "N° de facture" in label for label in libelles)
    assert any("Enregistrer les lignes" in b.label for b in at.button)


def test_lignes_vers_tableau_et_retour():
    lignes = [{"designation": "Ciment", "quantite": "2", "prix_unitaire": "50", "montant": "100"}]
    tableau = lignes_vers_tableau(lignes)
    assert list(tableau.columns) == ["Désignation", "Quantité", "Prix unitaire", "Montant"]
    assert tableau_vers_lignes(tableau) == lignes


def test_tableau_vers_lignes_ignore_les_lignes_vides_et_convertit_en_texte():
    import pandas as pd

    tableau = pd.DataFrame(
        [
            {"Désignation": "Sable", "Quantité": 3, "Prix unitaire": 10.5, "Montant": 31.5},
            {"Désignation": None, "Quantité": None, "Prix unitaire": None, "Montant": None},
        ]
    )
    assert tableau_vers_lignes(tableau) == [
        {"designation": "Sable", "quantite": "3", "prix_unitaire": "10.5", "montant": "31.5"}
    ]


def test_lignes_vers_tableau_sans_lignes():
    assert len(lignes_vers_tableau([])) == 0
    assert len(lignes_vers_tableau(None)) == 0


def test_rendre_apercu_pdf_et_fichier_illisible():
    import random
    import tempfile

    from eval.generateur_donnees import generer_facture
    from eval.rendu_pdf import generer_document
    from extraction.schema import Langue

    with tempfile.TemporaryDirectory() as tmp:
        pdf, _ = generer_document(generer_facture(Langue.FR, rng=random.Random(1)), Path(tmp), "x")
        pages = rendre_apercu(pdf.read_bytes(), "pdf")
    assert len(pages) == 1
    assert rendre_apercu(b"pas un pdf", "pdf") == []
    assert rendre_apercu(b"pas une image", "png") == []


def test_tableau_de_bord_activite_affiche_les_totaux_par_devise(monkeypatch):
    metier = {
        "nombre_factures": 3,
        "totaux_par_devise": {"TND": {"ttc": 1500.5, "ht": 1200.0, "tva": 300.5, "nombre": 3}},
        "montant_par_mois": [{"mois": "2026-01", "devise": "TND", "montant": 1500.5}],
        "top_fournisseurs": [{"nom": "Alpha", "devise": "TND", "montant": 900.0, "nombre": 2}],
        "top_clients": [{"nom": "Client X", "devise": "TND", "montant": 900.0, "nombre": 2}],
        "top_produits": [{"designation": "Ciment", "devise": "TND", "montant": 500.0, "quantite": 10.0, "nombre": 2}],
    }
    monkeypatch.setattr(requests, "get", _routeur_get({"/statistiques/metier": metier}))
    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    _aller_a_la_page(at, PAGE_TABLEAU_DE_BORD)

    assert not at.exception
    valeurs = [m.value for m in at.metric]
    assert "3" in valeurs
    assert any("1 500" in v for v in valeurs)  # Total TTC formaté avec espace
    assert len(at.dataframe) >= 3  # fournisseurs, clients, produits


def test_historique_filtre_et_colonne_validation(monkeypatch):
    historique = {
        "total": 1,
        "documents": [{
            "id": "a", "nom_fichier": "f.pdf", "statut": "termine", "langue": "fr",
            "necessite_relecture": False, "cree_le": "2026-01-01T10:00:00", "valide": True,
            "methode_lecture": "texte_direct", "duree_traitement_ms": 1,
        }],
    }
    monkeypatch.setattr(requests, "get", _routeur_get({"/documents": historique}))
    at = AppTest.from_file(CHEMIN_APP)
    at.run()
    _aller_a_la_page(at, PAGE_HISTORIQUE)

    assert not at.exception
    assert any(s.label == "Filtrer par validation" for s in at.selectbox)
    assert "Validée" in at.dataframe[0].value.columns


def test_recadrer_sur_le_contenu_supprime_les_marges_blanches():
    from PIL import Image, ImageDraw

    from ui.app import recadrer_sur_le_contenu

    image = Image.new("RGB", (1000, 1400), (255, 255, 255))
    ImageDraw.Draw(image).rectangle((100, 100, 300, 200), fill=(0, 0, 0))
    recadree = recadrer_sur_le_contenu(image, marge=10)
    assert recadree.size == (221, 121)  # rectangle 201x101 (bornes incluses) + marge de 10 de chaque côté


def test_recadrer_une_page_blanche_ne_plante_pas():
    from PIL import Image

    from ui.app import recadrer_sur_le_contenu

    blanche = Image.new("RGB", (100, 100), (255, 255, 255))
    assert recadrer_sur_le_contenu(blanche).size == (100, 100)
