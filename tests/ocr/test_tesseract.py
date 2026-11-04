"""Tests du wrapper Tesseract (T11).

Sautés si l'exécutable `tesseract` n'est pas installé sur la machine : c'est
le cas sur ce poste de développement Windows (installation bloquée par
l'UAC en environnement non interactif). Vérifiés réellement dans le
conteneur Docker, où Tesseract (fra+ara) est installé (cf. Dockerfile).
"""

from __future__ import annotations

import random
import shutil
from pathlib import Path

import pytest

from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.schema import Langue
from ingestion.detection import rasteriser_pdf
from ocr.tesseract import LANGUE_TESSERACT_DETECTION, executer_ocr, langue_tesseract

tesseract_disponible = shutil.which("tesseract") is not None
non_disponible = pytest.mark.skipif(
    not tesseract_disponible, reason="tesseract non installé sur cette machine"
)


def test_langue_tesseract_mappe_chaque_langue():
    assert langue_tesseract(Langue.FR) == "fra"
    assert langue_tesseract(Langue.AR) == "ara"
    assert langue_tesseract(Langue.MIXTE) == "fra+ara"


@non_disponible
def test_executer_ocr_reconnait_le_numero_de_facture(tmp_path: Path):
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    pdf, _ = generer_document(facture, tmp_path, "exemple")
    image = rasteriser_pdf(pdf, dpi=200)[0]

    resultat = executer_ocr(image, langue="fra")

    assert facture.numero_facture.replace("-", "") in resultat.texte.replace("-", "").replace(" ", "")
    assert 0.0 <= resultat.confiance_moyenne <= 1.0
    assert resultat.confiance_moyenne > 0.5  # texte net, non dégradé


@non_disponible
def test_executer_ocr_sur_page_blanche_confiance_nulle():
    from PIL import Image

    page_blanche = Image.new("RGB", (400, 400), (255, 255, 255))
    resultat = executer_ocr(page_blanche, langue="fra")
    assert resultat.texte == ""
    assert resultat.confiance_moyenne == 0.0


@non_disponible
def test_executer_ocr_langue_detection_fonctionne(tmp_path: Path):
    facture = generer_facture(Langue.AR, rng=random.Random(2))
    pdf, _ = generer_document(facture, tmp_path, "exemple_ar")
    image = rasteriser_pdf(pdf, dpi=200)[0]

    resultat = executer_ocr(image, langue=LANGUE_TESSERACT_DETECTION)
    assert len(resultat.texte) > 0
