"""Tests de l'orchestrateur de lecture de document (T13)."""

import random
import shutil
from pathlib import Path

import pytest

from eval.degradation import degrader_en_image
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.schema import Langue, MethodeLecture
from ingestion.lecteur import lire_document

tesseract_disponible = shutil.which("tesseract") is not None
non_disponible = pytest.mark.skipif(
    not tesseract_disponible, reason="tesseract non installé sur cette machine"
)


def test_lire_document_pdf_texte_direct(tmp_path: Path):
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    pdf, _ = generer_document(facture, tmp_path, "exemple")

    resultat = lire_document(pdf)

    assert resultat.methode_lecture == MethodeLecture.TEXTE_DIRECT
    assert resultat.confiance_ocr is None
    assert resultat.langue == Langue.FR
    assert facture.numero_facture in resultat.texte
    assert resultat.nombre_pages == 1
    assert resultat.depasse_max_pages is False


def test_lire_document_pdf_texte_direct_arabe(tmp_path: Path):
    facture = generer_facture(Langue.AR, rng=random.Random(2))
    pdf, _ = generer_document(facture, tmp_path, "exemple_ar")

    resultat = lire_document(pdf)

    assert resultat.methode_lecture == MethodeLecture.TEXTE_DIRECT
    assert resultat.langue == Langue.AR


@non_disponible
def test_lire_document_image_scannee_bascule_sur_ocr(tmp_path: Path):
    facture = generer_facture(Langue.FR, rng=random.Random(3))
    pdf, _ = generer_document(facture, tmp_path, "exemple_scan")
    chemin_scan = tmp_path / "scan.jpg"
    degrader_en_image(pdf, chemin_scan, rng=random.Random(0))

    resultat = lire_document(chemin_scan)

    assert resultat.methode_lecture == MethodeLecture.OCR
    assert resultat.confiance_ocr is not None
    assert 0.0 <= resultat.confiance_ocr <= 1.0
    assert resultat.langue == Langue.FR
