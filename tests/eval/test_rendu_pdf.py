"""Tests du rendu PDF et de la vérité terrain (T06)."""

import json
import random
from decimal import Decimal
from pathlib import Path

import pypdf

from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import ecrire_verite_terrain, generer_document, preparer_texte
from extraction.schema import Devise, Facture, Langue, TypeDocument


def test_preparer_texte_latin_inchange():
    texte, est_arabe = preparer_texte("Société Exemple")
    assert texte == "Société Exemple"
    assert est_arabe is False


def test_preparer_texte_arabe_transforme():
    texte, est_arabe = preparer_texte("شركة النسيج")
    assert est_arabe is True
    assert texte != "شركة النسيج"  # reshaping + bidi a modifié la chaîne


def test_generer_document_cree_pdf_et_json(tmp_path: Path):
    facture = generer_facture(Langue.MIXTE, rng=random.Random(5))
    chemin_pdf, chemin_json = generer_document(facture, tmp_path, "doc_001")

    assert chemin_pdf.exists()
    assert chemin_pdf.stat().st_size > 500  # un PDF vide fait ~300 octets
    assert chemin_json.exists()

    donnees = json.loads(chemin_json.read_text(encoding="utf-8"))
    assert donnees["numero_facture"] == facture.numero_facture
    assert donnees["langue"] == "mixte"


def test_ecrire_verite_terrain_est_un_json_valide(tmp_path: Path):
    facture = generer_facture(Langue.AR, rng=random.Random(2))
    chemin = tmp_path / "verite.json"
    ecrire_verite_terrain(facture, chemin)
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    assert donnees["fournisseur_nom"] == facture.fournisseur_nom
    assert "confiance" in donnees


def test_decouper_en_segments_separe_latin_et_arabe():
    from eval.rendu_pdf import _decouper_en_segments

    texte_pret, _ = preparer_texte("Client: كريم البوعزيزي")
    segments = _decouper_en_segments(texte_pret)
    # Au moins un segment latin ("Client:") et un segment arabe doivent
    # apparaître séparément, pour être dessinés avec des polices différentes.
    assert any(not est_arabe and "Client" in s for s, est_arabe in segments)
    assert any(est_arabe for _, est_arabe in segments)


def test_texte_arabe_long_nest_pas_tronque(tmp_path: Path):
    """Régression : un ancrage à droite (drawRightString) sur du texte déjà mis
    en ordre visuel par python-bidi le fait déborder hors de la page pour tout
    nom un peu long. Le rendu doit utiliser un ancrage gauche (drawString)."""
    from eval.rendu_pdf import generer_document

    nom_long = "مؤسسات بن صالح وأبنائه للتجارة والصناعة"
    facture = Facture(
        type_document=TypeDocument.FACTURE,
        langue=Langue.AR,
        fournisseur_nom=nom_long,
        numero_facture="FAC-2026-0099",
        date_emission="2026-01-15",
        sous_total_ht=Decimal("100.000"),
        taux_tva=Decimal("19"),
        montant_tva=Decimal("19.000"),
        total_ttc=Decimal("119.000"),
        devise=Devise.TND,
    )
    chemin_pdf, _ = generer_document(facture, tmp_path, "test_long")

    lecteur = pypdf.PdfReader(str(chemin_pdf))
    texte_extrait = lecteur.pages[0].extract_text()

    texte_attendu, _ = preparer_texte(nom_long)
    # pypdf applique sa propre heuristique de réordonnancement RTL à
    # l'extraction, ce qui peut inverser l'ordre des caractères arabes par
    # rapport à l'ordre de dessin : on compare donc le multi-ensemble de
    # caractères (hors espaces), pas l'ordre, pour vérifier qu'aucun glyphe
    # n'a été perdu ou tronqué (le rendu visuel a été vérifié séparément).
    from collections import Counter

    attendu = Counter(texte_attendu.replace(" ", ""))
    extrait = Counter(texte_extrait.replace(" ", "").replace("\n", ""))
    for caractere, occurrences in attendu.items():
        assert extrait[caractere] >= occurrences, f"glyphe manquant : {caractere!r}"
