"""Tests de la dégradation « scan » (T07)."""

import random
from pathlib import Path

from PIL import Image

from eval.degradation import ParametresDegradation, degrader_en_image, rasteriser_premiere_page
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.schema import Langue


def _pdf_exemple(tmp_path: Path) -> Path:
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    chemin_pdf, _ = generer_document(facture, tmp_path, "exemple")
    return chemin_pdf


def test_rasteriser_premiere_page_produit_une_image(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    image = rasteriser_premiere_page(pdf, dpi=150)
    assert image.mode == "RGB"
    # A4 à 150 dpi : ~1240 x 1754 px
    assert image.width > 1000
    assert image.height > 1500


def test_degrader_en_image_cree_un_jpeg_valide(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    sortie = tmp_path / "scan.jpg"
    resultat = degrader_en_image(pdf, sortie, rng=random.Random(0))

    assert resultat == sortie
    assert sortie.exists()
    image = Image.open(sortie)
    image.verify()  # lève une exception si le JPEG est corrompu


def test_degrader_en_image_reproductible_avec_meme_graine(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    s1, s2 = tmp_path / "a.jpg", tmp_path / "b.jpg"
    degrader_en_image(pdf, s1, rng=random.Random(42))
    degrader_en_image(pdf, s2, rng=random.Random(42))
    assert s1.read_bytes() == s2.read_bytes()


def test_degrader_en_image_differente_sans_graine_fixe(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    s1, s2 = tmp_path / "a.jpg", tmp_path / "b.jpg"
    degrader_en_image(pdf, s1, rng=random.Random(1))
    degrader_en_image(pdf, s2, rng=random.Random(2))
    assert s1.read_bytes() != s2.read_bytes()


def test_parametres_degradation_personnalisables(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    sortie = tmp_path / "leger.jpg"
    parametres = ParametresDegradation(
        dpi=100, angle_max_degres=0.5, ecart_type_bruit=1.0, rayon_flou_max=0.1,
        qualite_jpeg_min=95, qualite_jpeg_max=95,
    )
    degrader_en_image(pdf, sortie, parametres=parametres, rng=random.Random(0))
    assert sortie.exists()
