"""Tests du prétraitement d'image avant OCR (T10)."""

import random
from pathlib import Path

import numpy as np
import pytest

from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.schema import Langue
from ingestion.detection import rasteriser_pdf
from ocr.pretraitement import (
    binariser,
    corriger_contraste,
    detecter_angle_inclinaison,
    pretraiter,
    redresser,
)


@pytest.fixture
def image_facture(tmp_path: Path):
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    pdf, _ = generer_document(facture, tmp_path, "exemple")
    return rasteriser_pdf(pdf, dpi=150)[0]


def test_detecter_angle_inclinaison_page_blanche_retourne_zero():
    page_blanche = np.full((200, 200), 255, dtype=np.uint8)
    assert detecter_angle_inclinaison(page_blanche) == 0.0


@pytest.mark.parametrize("angle_applique", [3.0, -3.0, 5.0, -5.0])
def test_detecter_angle_inclinaison_est_proche_de_la_rotation_appliquee(image_facture, angle_applique):
    tourne = image_facture.rotate(angle_applique, expand=False, fillcolor=(255, 255, 255))
    gris = np.array(tourne.convert("L"))
    angle_estime = detecter_angle_inclinaison(gris)
    # L'estimation doit corriger la rotation appliquée (signe opposé),
    # avec une tolérance de 1.5° (technique heuristique, pas exacte).
    assert abs(angle_estime - (-angle_applique)) <= 1.5


def test_redresser_conserve_les_dimensions(image_facture):
    gris = np.array(image_facture.convert("L"))
    redresse = redresser(gris, 3.0)
    assert redresse.shape == gris.shape


def test_corriger_contraste_conserve_les_dimensions(image_facture):
    gris = np.array(image_facture.convert("L"))
    resultat = corriger_contraste(gris)
    assert resultat.shape == gris.shape
    assert resultat.dtype == gris.dtype


def test_binariser_ne_produit_que_deux_valeurs(image_facture):
    gris = np.array(image_facture.convert("L"))
    binaire = binariser(gris)
    valeurs = set(np.unique(binaire).tolist())
    assert valeurs <= {0, 255}


def test_pretraiter_corrige_une_image_inclinee(image_facture):
    tourne = image_facture.rotate(4.0, expand=False, fillcolor=(255, 255, 255))
    pretraitee = pretraiter(tourne)
    assert pretraitee.mode == "L"
    assert pretraitee.size == image_facture.size

    angle_residuel = detecter_angle_inclinaison(np.array(pretraitee))
    assert abs(angle_residuel) <= 1.0
