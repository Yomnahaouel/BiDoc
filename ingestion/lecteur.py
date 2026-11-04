"""Orchestrateur de lecture de document (T13).

Combine la détection de format (T09, EF-01), le prétraitement (T10), l'OCR
(T11) et la détection de langue (T12, EF-04) en une seule fonction d'entrée :
`lire_document()`. C'est le point d'entrée que la suite du pipeline
(extraction LLM, S3) appelle pour obtenir le texte d'un document, quelle que
soit sa nature (PDF texte, PDF scanné, PNG, JPEG).

Stratégie pour un document sans couche texte (EF-03) :
  1. une première passe OCR combinée (`fra+ara`) sur la première page sert
     uniquement à détecter la langue dominante (EF-04) ;
  2. une seconde passe, avec le modèle de langue ciblé (`fra` ou `ara`,
     plus précis qu'une combinaison), relit chaque page pour le texte final.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from extraction.schema import Langue, MethodeLecture
from ingestion.detection import (
    NOMBRE_MAX_PAGES,
    TypeFichier,
    charger_image,
    contient_couche_texte,
    detecter_type_fichier,
    extraire_texte_direct,
    nombre_de_pages,
    rasteriser_pdf,
)
from ocr.langue import detecter_langue_depuis_texte, detecter_langue_image
from ocr.pretraitement import pretraiter
from ocr.tesseract import executer_ocr, langue_tesseract


@dataclass
class ResultatLecture:
    """Sortie de `lire_document()` : le texte et les métadonnées nécessaires
    à l'étape d'extraction (S3) et à l'évaluation (T08)."""

    texte: str
    methode_lecture: MethodeLecture
    langue: Langue
    confiance_ocr: float | None  # None si lecture directe (pas d'OCR)
    nombre_pages: int
    depasse_max_pages: bool


def lire_document(chemin: Path) -> ResultatLecture:
    """Lit un document (PDF, PNG ou JPEG) et retourne son texte, la méthode
    de lecture utilisée, la langue détectée et, le cas échéant, la confiance
    OCR moyenne (EF-01 à EF-04)."""
    type_fichier = detecter_type_fichier(chemin.read_bytes())

    if type_fichier == TypeFichier.PDF and contient_couche_texte(chemin):
        texte = extraire_texte_direct(chemin)
        return ResultatLecture(
            texte=texte,
            methode_lecture=MethodeLecture.TEXTE_DIRECT,
            langue=detecter_langue_depuis_texte(texte),
            confiance_ocr=None,
            nombre_pages=nombre_de_pages(chemin),
            depasse_max_pages=depasse_max_pages(nombre_de_pages(chemin)),
        )

    images = rasteriser_pdf(chemin) if type_fichier == TypeFichier.PDF else [charger_image(chemin)]
    return _lire_par_ocr(images)


def depasse_max_pages(n: int, maximum: int = NOMBRE_MAX_PAGES) -> bool:
    return n > maximum


def _lire_par_ocr(images: list) -> ResultatLecture:
    premiere_page_pretraitee = pretraiter(images[0])
    langue, _ = detecter_langue_image(premiere_page_pretraitee)
    modele = langue_tesseract(langue)

    textes_pages: list[str] = []
    confiances: list[float] = []
    for image in images:
        pretraitee = pretraiter(image)
        resultat = executer_ocr(pretraitee, langue=modele)
        textes_pages.append(resultat.texte)
        confiances.append(resultat.confiance_moyenne)

    confiance_moyenne = sum(confiances) / len(confiances) if confiances else 0.0
    return ResultatLecture(
        texte="\n".join(textes_pages),
        methode_lecture=MethodeLecture.OCR,
        langue=langue,
        confiance_ocr=confiance_moyenne,
        nombre_pages=len(images),
        depasse_max_pages=depasse_max_pages(len(images)),
    )
