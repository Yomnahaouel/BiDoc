"""Dégradation « scan » des PDF texte générés (T07).

Transforme un PDF texte propre en image dégradée représentative d'un scan de
mauvaise qualité (EF-03 doit basculer sur l'OCR pour ce type d'entrée) :
rastérisation, légère rotation (biais de numérisation), bruit, flou, et
compression JPEG avec perte.

Chaque facture générée (T06) produit ainsi deux versions pour l'évaluation :
  - `<id>.pdf`           : lecture directe de la couche texte (EF-02)
  - `<id>_scan.jpg`       : lecture par OCR (EF-03), méthode `ocr`
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter


@dataclass
class ParametresDegradation:
    """Bornes aléatoires de chaque effet (valeurs par défaut raisonnables
    pour simuler un scan de bureau de qualité moyenne)."""

    dpi: int = 200
    angle_max_degres: float = 4.0
    ecart_type_bruit: float = 14.0
    rayon_flou_max: float = 1.3
    qualite_jpeg_min: int = 35
    qualite_jpeg_max: int = 60


def rasteriser_premiere_page(chemin_pdf: Path, dpi: int) -> Image.Image:
    """Convertit la première page du PDF en image PIL RGB, à la résolution
    `dpi` (par défaut 200, typique d'un scanner de bureau)."""
    document = pdfium.PdfDocument(str(chemin_pdf))
    try:
        page = document[0]
        echelle = dpi / 72  # pypdfium2 travaille en points (72 dpi de base)
        bitmap = page.render(scale=echelle)
        return bitmap.to_pil().convert("RGB")
    finally:
        document.close()


def _appliquer_rotation(image: Image.Image, angle_max: float, rng: random.Random) -> Image.Image:
    angle = rng.uniform(-angle_max, angle_max)
    return image.rotate(angle, expand=False, fillcolor=(255, 255, 255), resample=Image.BICUBIC)


def _appliquer_bruit(image: Image.Image, ecart_type: float, rng: random.Random) -> Image.Image:
    tableau = np.asarray(image).astype(np.float64)
    graine_numpy = np.random.default_rng(rng.randint(0, 2**31 - 1))
    bruit = graine_numpy.normal(0, ecart_type, tableau.shape)
    bruite = np.clip(tableau + bruit, 0, 255).astype(np.uint8)
    return Image.fromarray(bruite, mode="RGB")


def _appliquer_flou(image: Image.Image, rayon_max: float, rng: random.Random) -> Image.Image:
    rayon = rng.uniform(0.2, rayon_max)
    return image.filter(ImageFilter.GaussianBlur(radius=rayon))


def degrader_en_image(
    chemin_pdf: Path,
    chemin_sortie: Path,
    *,
    parametres: ParametresDegradation | None = None,
    rng: random.Random | None = None,
) -> Path:
    """Produit, à partir du PDF texte `chemin_pdf`, une image JPEG dégradée
    simulant un scan, écrite dans `chemin_sortie`. Retourne `chemin_sortie`."""
    parametres = parametres or ParametresDegradation()
    rng = rng or random.Random()

    image = rasteriser_premiere_page(chemin_pdf, parametres.dpi)
    image = _appliquer_rotation(image, parametres.angle_max_degres, rng)
    image = _appliquer_bruit(image, parametres.ecart_type_bruit, rng)
    image = _appliquer_flou(image, parametres.rayon_flou_max, rng)

    chemin_sortie.parent.mkdir(parents=True, exist_ok=True)
    qualite = rng.randint(parametres.qualite_jpeg_min, parametres.qualite_jpeg_max)
    image.save(chemin_sortie, format="JPEG", quality=qualite)
    return chemin_sortie
