"""Mesure du taux d'erreur de caractères (CER) par langue (T14).

Objectif de mesure du cahier des charges : « Taux d'erreur de caractères
(CER) en sortie d'OCR, par langue ». Le CER isole l'effet de la dégradation
« scan » (T07) sur la qualité de l'OCR (T11), indépendamment du pipeline
d'extraction sémantique (LLM, S3).

Choix de référence : on compare l'OCR du scan dégradé à l'OCR du même
document **non dégradé** (et non à la couche texte native du PDF). Les deux
textes proviennent ainsi du même procédé (Tesseract), avec la même
convention d'écriture — en particulier pour l'arabe, où le texte extrait
d'un PDF généré par eval/rendu_pdf.py est sous forme reshapée/bidi (glyphes
présentatifs, ordre visuel), alors que la sortie de Tesseract est en
caractères logiques normaux : comparer les deux donnerait un CER artificiel,
sans rapport avec la dégradation réelle.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from extraction.schema import Langue
from ingestion.detection import charger_image, rasteriser_pdf
from ocr.pretraitement import pretraiter
from ocr.tesseract import executer_ocr, langue_tesseract


def distance_levenshtein(a: str, b: str) -> int:
    """Distance d'édition (insertions, suppressions, substitutions) entre
    deux chaînes, par programmation dynamique (une ligne de mémoire)."""
    precedente = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        courante = [i] + [0] * len(b)
        for j, cb in enumerate(b, start=1):
            cout_substitution = precedente[j - 1] + (ca != cb)
            cout_insertion = courante[j - 1] + 1
            cout_suppression = precedente[j] + 1
            courante[j] = min(cout_substitution, cout_insertion, cout_suppression)
        precedente = courante
    return precedente[-1]


def taux_erreur_caracteres(reference: str, hypothese: str) -> float:
    """CER = distance d'édition / longueur de la référence. Peut dépasser 1.0
    si l'hypothèse contient beaucoup d'insertions superflues (convention
    standard, cf. outils comme `jiwer`). Par convention, une référence vide
    donne un CER de 0.0 si l'hypothèse est vide aussi, sinon 1.0."""
    if not reference:
        return 0.0 if not hypothese else 1.0
    return distance_levenshtein(reference, hypothese) / len(reference)


@dataclass
class ResultatCER:
    identifiant: str
    langue: str
    cer: float


def mesurer_cer_document(pdf_propre: Path, scan_degrade: Path, langue_connue: Langue) -> float:
    """CER de l'OCR sur `scan_degrade`, par rapport à l'OCR du même document
    non dégradé (`pdf_propre`, rastérisé et lu par OCR sans dégradation)."""
    modele = langue_tesseract(langue_connue)

    image_propre = pretraiter(rasteriser_pdf(pdf_propre)[0])
    reference = executer_ocr(image_propre, langue=modele).texte

    image_degradee = pretraiter(charger_image(scan_degrade))
    hypothese = executer_ocr(image_degradee, langue=modele).texte

    return taux_erreur_caracteres(reference, hypothese)


def rapport_cer_par_langue(resultats: list[ResultatCER]) -> pd.Series:
    """CER moyen par langue — répond directement à l'objectif de mesure."""
    df = pd.DataFrame([{"langue": r.langue, "cer": r.cer} for r in resultats])
    return df.groupby("langue")["cer"].mean()
