"""Tests de la détection de langue dominante (T12, EF-04)."""

import random
import shutil
from pathlib import Path

import pytest

from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.schema import Langue
from ingestion.detection import extraire_texte_direct, rasteriser_pdf
from ocr.langue import (
    SEUIL_FR_MIXTE,
    SEUIL_MIXTE_AR,
    detecter_langue_depuis_texte,
    detecter_langue_image,
    est_caractere_arabe,
    ratio_caracteres_arabes,
)

tesseract_disponible = shutil.which("tesseract") is not None
non_disponible = pytest.mark.skipif(
    not tesseract_disponible, reason="tesseract non installé sur cette machine"
)


def test_est_caractere_arabe_bloc_de_base():
    assert est_caractere_arabe("ا") is True  # alif, U+0627
    assert est_caractere_arabe("a") is False


def test_est_caractere_arabe_formes_presentatives():
    # Lam final isolé, U+FEE0 (forme produite par arabic_reshaper)
    assert est_caractere_arabe("ﻠ") is True


def test_ratio_caracteres_arabes_texte_vide():
    assert ratio_caracteres_arabes("") == 0.0
    assert ratio_caracteres_arabes("123 456") == 0.0  # aucune lettre


def test_ratio_caracteres_arabes_texte_pur_francais():
    assert ratio_caracteres_arabes("Facture Societe Exemple Date") == 0.0


def test_ratio_caracteres_arabes_texte_pur_arabe():
    assert ratio_caracteres_arabes("شركة النسيج التونسية") == 1.0


def test_detecter_langue_depuis_texte_francais():
    assert detecter_langue_depuis_texte("Facture Societe Exemple Date Total") == Langue.FR


def test_detecter_langue_depuis_texte_arabe():
    assert detecter_langue_depuis_texte("شركة النسيج التونسية ذمم") == Langue.AR


def test_detecter_langue_depuis_texte_mixte():
    texte = "Societe Generale de Negoce Exemple Facture Document Commercial " + "شركة النسيج "
    assert SEUIL_FR_MIXTE <= ratio_caracteres_arabes(texte) < SEUIL_MIXTE_AR
    assert detecter_langue_depuis_texte(texte) == Langue.MIXTE


_GRAINES_PAR_LANGUE = {Langue.FR: 101, Langue.AR: 102, Langue.MIXTE: 103}


@pytest.mark.parametrize("langue_cible", [Langue.FR, Langue.AR, Langue.MIXTE])
def test_detection_correcte_sur_jeu_de_documents_generes(tmp_path: Path, langue_cible):
    """Validation de bout en bout sur 15 documents générés par catégorie,
    à partir de la couche texte native (sans OCR) : la calibration des
    seuils doit classer correctement la quasi-totalité des documents.

    Graine fixe par langue (pas `hash(str)`, randomisé par processus Python
    depuis PEP 456 — rendait ce test instable d'une exécution à l'autre)."""
    rng = random.Random(_GRAINES_PAR_LANGUE[langue_cible])
    erreurs = 0
    n = 15
    for i in range(n):
        facture = generer_facture(langue_cible, rng=rng, numero_sequence=i)
        pdf, _ = generer_document(facture, tmp_path, f"{langue_cible.value}_{i}")
        texte = extraire_texte_direct(pdf)
        detectee = detecter_langue_depuis_texte(texte)
        if detectee != langue_cible:
            erreurs += 1
    # Tolérance large : la calibration est heuristique, pas garantie à 100%,
    # mais doit rester très majoritairement correcte.
    assert erreurs / n <= 0.2, f"{erreurs}/{n} documents {langue_cible.value} mal classés"


@non_disponible
def test_detecter_langue_image_sur_document_arabe_scanne(tmp_path: Path):
    facture = generer_facture(Langue.AR, rng=random.Random(3))
    pdf, _ = generer_document(facture, tmp_path, "scan_ar")
    image = rasteriser_pdf(pdf, dpi=200)[0]

    langue, resultat = detecter_langue_image(image)
    assert langue == Langue.AR
    assert len(resultat.texte) > 0
