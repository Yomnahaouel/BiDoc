"""Tests de la détection de format et de couche texte (T09)."""

import random
from pathlib import Path

import pytest

from eval.degradation import degrader_en_image
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.schema import Langue
from ingestion.detection import (
    FormatNonSupporte,
    TypeFichier,
    charger_image,
    compter_caracteres_par_page,
    contient_couche_texte,
    depasse_nombre_max_pages,
    detecter_type_fichier,
    extraire_texte_direct,
    nombre_de_pages,
    rasteriser_pdf,
)


def _pdf_exemple(tmp_path: Path) -> Path:
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    chemin_pdf, _ = generer_document(facture, tmp_path, "exemple")
    return chemin_pdf


def test_detecter_type_fichier_pdf():
    assert detecter_type_fichier(b"%PDF-1.7\n...") == TypeFichier.PDF


def test_detecter_type_fichier_png():
    assert detecter_type_fichier(b"\x89PNG\r\n\x1a\n...") == TypeFichier.PNG


def test_detecter_type_fichier_jpeg():
    assert detecter_type_fichier(b"\xff\xd8\xff\xe0...") == TypeFichier.JPEG


def test_detecter_type_fichier_inconnu_leve_une_erreur():
    with pytest.raises(FormatNonSupporte):
        detecter_type_fichier(b"PK\x03\x04...")  # signature d'un .docx/.zip


def test_contient_couche_texte_vrai_pour_pdf_genere(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    assert contient_couche_texte(pdf) is True


def test_contient_couche_texte_faux_pour_pdf_vide(tmp_path: Path):
    """Un PDF créé sans aucun texte dessiné (page blanche) ne doit avoir
    aucune couche texte exploitable — simule un PDF issu d'un scan brut."""
    from reportlab.pdfgen import canvas

    chemin = tmp_path / "vide.pdf"
    cnv = canvas.Canvas(str(chemin))
    cnv.showPage()
    cnv.save()
    assert contient_couche_texte(chemin) is False


def test_compter_caracteres_par_page(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    comptes = compter_caracteres_par_page(pdf)
    assert len(comptes) == 1
    assert comptes[0] > 50


def test_extraire_texte_direct_contient_le_numero_de_facture(tmp_path: Path):
    facture = generer_facture(Langue.FR, rng=random.Random(9))
    pdf, _ = generer_document(facture, tmp_path, "exemple2")
    texte = extraire_texte_direct(pdf)
    assert facture.numero_facture in texte


def test_nombre_de_pages(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    assert nombre_de_pages(pdf) == 1


def test_depasse_nombre_max_pages_faux_pour_une_page(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    assert depasse_nombre_max_pages(pdf) is False


def test_rasteriser_pdf_produit_une_image_par_page(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    images = rasteriser_pdf(pdf, dpi=100)
    assert len(images) == 1
    assert images[0].mode == "RGB"


def test_charger_image_depuis_un_scan_degrade(tmp_path: Path):
    pdf = _pdf_exemple(tmp_path)
    chemin_scan = tmp_path / "scan.jpg"
    degrader_en_image(pdf, chemin_scan, rng=random.Random(0))
    image = charger_image(chemin_scan)
    assert image.mode == "RGB"


def test_image_scannee_na_pas_de_couche_texte(tmp_path: Path):
    """Vérifie le scénario EF-03 de bout en bout : un PDF texte dégradé en
    image JPEG n'est plus un PDF du tout, donc n'a par construction aucune
    couche texte — c'est la détection de type (PNG/JPEG vs PDF) qui doit
    orienter vers l'OCR, pas `contient_couche_texte` (réservé aux PDF)."""
    pdf = _pdf_exemple(tmp_path)
    chemin_scan = tmp_path / "scan.jpg"
    degrader_en_image(pdf, chemin_scan, rng=random.Random(0))
    type_fichier = detecter_type_fichier(chemin_scan.read_bytes())
    assert type_fichier == TypeFichier.JPEG
