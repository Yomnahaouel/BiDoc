"""Prétraitement d'image avant OCR (T10) : redressement, binarisation,
correction de contraste.

Améliore la qualité du texte fourni à Tesseract pour un document dégradé
(scan légèrement incliné, bruité, de contraste inégal — cf. eval/degradation.py).
"""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def detecter_angle_inclinaison(image_gris: np.ndarray) -> float:
    """Estime l'angle d'inclinaison (en degrés) du texte dans une image en
    niveaux de gris, par la technique classique du rectangle englobant
    minimal sur les pixels de premier plan (texte binarisé).

    Retourne 0.0 si aucun pixel de premier plan n'est détecté (page blanche).
    """
    _, binaire = cv2.threshold(image_gris, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(binaire > 0))
    if coords.size == 0:
        return 0.0
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle
    return float(angle)


def redresser(image_gris: np.ndarray, angle: float) -> np.ndarray:
    """Applique une rotation de `-angle` (compense l'inclinaison détectée),
    en complétant les bords par réplication pour éviter des bandes noires."""
    hauteur, largeur = image_gris.shape[:2]
    centre = (largeur // 2, hauteur // 2)
    matrice = cv2.getRotationMatrix2D(centre, angle, 1.0)
    return cv2.warpAffine(
        image_gris, matrice, (largeur, hauteur), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def corriger_contraste(image_gris: np.ndarray) -> np.ndarray:
    """Égalisation d'histogramme adaptative à contraste limité (CLAHE) :
    corrige un contraste inégal (ex. ombre portée lors d'un scan) sans
    saturer les zones déjà bien exposées, contrairement à une égalisation
    globale."""
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(image_gris)


def binariser(image_gris: np.ndarray) -> np.ndarray:
    """Seuillage binaire par la méthode d'Otsu (seuil optimal automatique)."""
    _, binaire = cv2.threshold(image_gris, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    return binaire


def pretraiter(image: Image.Image) -> Image.Image:
    """Chaîne complète de prétraitement avant OCR : niveaux de gris →
    redressement → contraste → binarisation. Retourne une image PIL en
    niveaux de gris (mode "L"), directement consommable par pytesseract."""
    tableau = np.array(image.convert("L"))
    angle = detecter_angle_inclinaison(tableau)
    redresse = redresser(tableau, angle)
    contraste = corriger_contraste(redresse)
    binaire = binariser(contraste)
    return Image.fromarray(binaire)
