"""Wrapper Tesseract (T11) : paramètre de langue, mode de segmentation,
confiance moyenne par page.

EF-03/EF-04 : l'appelant choisit le modèle de langue (`fra`, `ara`, ou
`fra+ara` pour une première passe de détection, cf. ocr/langue.py, T12).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import pytesseract
from PIL import Image

from extraction.schema import Langue

# Mode de segmentation de page par défaut : bloc de texte uniforme simple.
# Convient à une facture (texte dense, mise en page relativement régulière),
# contrairement au mode 3 (page complète, détection automatique de la mise
# en page) qui peut mal gérer de petits blocs isolés (lignes de tableau).
PSM_PAR_DEFAUT = 6

_LANGUE_TESSERACT: dict[Langue, str] = {
    Langue.FR: "fra",
    Langue.AR: "ara",
    Langue.MIXTE: "fra+ara",
}

# Code utilisé pour la première passe de détection de langue (EF-04),
# avant qu'on sache quelle langue dominante choisir.
LANGUE_TESSERACT_DETECTION = "fra+ara"


def langue_tesseract(langue: Langue) -> str:
    """Convertit une `Langue` du schéma d'extraction en code de modèle
    Tesseract (`fra`, `ara`, ou `fra+ara` pour un document mixte)."""
    return _LANGUE_TESSERACT[langue]


def configurer_chemin_tesseract() -> None:
    """Applique `TESSERACT_CMD` (.env) si défini, pour pointer vers un
    exécutable Tesseract non présent dans le PATH (utile sous Windows)."""
    chemin = os.environ.get("TESSERACT_CMD")
    if chemin:
        pytesseract.pytesseract.tesseract_cmd = chemin


@dataclass
class ResultatOCR:
    """Sortie d'une passe OCR : texte reconnu et confiance moyenne (0 à 1)."""

    texte: str
    confiance_moyenne: float
    langue: str


def executer_ocr(image: Image.Image, langue: str = LANGUE_TESSERACT_DETECTION, psm: int = PSM_PAR_DEFAUT) -> ResultatOCR:
    """Lance Tesseract sur `image` et retourne le texte reconnu ainsi que la
    confiance moyenne (calculée sur les seuls éléments effectivement reconnus
    comme du texte — Tesseract retourne -1 pour les éléments de mise en page
    sans texte, qu'on exclut du calcul)."""
    configurer_chemin_tesseract()
    donnees = pytesseract.image_to_data(
        image, lang=langue, config=f"--psm {psm}", output_type=pytesseract.Output.DICT
    )

    mots: list[str] = []
    confiances: list[float] = []
    for mot, conf in zip(donnees["text"], donnees["conf"], strict=True):
        mot = mot.strip()
        confiance = float(conf)
        if mot and confiance >= 0:
            mots.append(mot)
            confiances.append(confiance)

    texte = " ".join(mots)
    confiance_moyenne = (sum(confiances) / len(confiances) / 100.0) if confiances else 0.0
    return ResultatOCR(texte=texte, confiance_moyenne=confiance_moyenne, langue=langue)
