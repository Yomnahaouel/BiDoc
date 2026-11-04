"""Tests de la mesure du taux d'erreur de caractères (T14)."""

import random
import shutil
from pathlib import Path

import pytest

from eval.degradation import degrader_en_image
from eval.generateur_donnees import generer_facture
from eval.mesure_cer import (
    ResultatCER,
    distance_levenshtein,
    mesurer_cer_document,
    rapport_cer_par_langue,
    taux_erreur_caracteres,
)
from eval.rendu_pdf import generer_document
from extraction.schema import Langue

tesseract_disponible = shutil.which("tesseract") is not None
non_disponible = pytest.mark.skipif(
    not tesseract_disponible, reason="tesseract non installé sur cette machine"
)


def test_distance_levenshtein_chaines_identiques():
    assert distance_levenshtein("facture", "facture") == 0


def test_distance_levenshtein_substitution():
    assert distance_levenshtein("chat", "chit") == 1


def test_distance_levenshtein_insertion():
    assert distance_levenshtein("chat", "chats") == 1


def test_distance_levenshtein_suppression():
    assert distance_levenshtein("chats", "chat") == 1


def test_distance_levenshtein_chaine_vide():
    assert distance_levenshtein("", "abc") == 3
    assert distance_levenshtein("abc", "") == 3
    assert distance_levenshtein("", "") == 0


def test_taux_erreur_caracteres_parfait():
    assert taux_erreur_caracteres("bonjour", "bonjour") == 0.0


def test_taux_erreur_caracteres_proportionnel_a_la_reference():
    # 2 substitutions sur une référence de 10 caractères -> CER 0.2
    assert taux_erreur_caracteres("abcdefghij", "abXdefgXij") == pytest.approx(0.2)


def test_taux_erreur_caracteres_reference_vide():
    assert taux_erreur_caracteres("", "") == 0.0
    assert taux_erreur_caracteres("", "quelque chose") == 1.0


def test_taux_erreur_caracteres_peut_depasser_1():
    # hypothèse beaucoup plus longue que la référence : CER > 1.0 (convention standard)
    assert taux_erreur_caracteres("a", "abcdefghij") > 1.0


def test_rapport_cer_par_langue():
    resultats = [
        ResultatCER("doc1", "fr", 0.05),
        ResultatCER("doc2", "fr", 0.07),
        ResultatCER("doc3", "ar", 0.30),
        ResultatCER("doc4", "ar", 0.40),
    ]
    rapport = rapport_cer_par_langue(resultats)
    assert rapport["fr"] == pytest.approx(0.06)
    assert rapport["ar"] == pytest.approx(0.35)
    assert rapport["ar"] > rapport["fr"]


@non_disponible
def test_mesurer_cer_document_faible_pour_legere_degradation(tmp_path: Path):
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    pdf, _ = generer_document(facture, tmp_path, "exemple")
    scan = tmp_path / "scan.jpg"
    degrader_en_image(pdf, scan, rng=random.Random(0))

    cer = mesurer_cer_document(pdf, scan, Langue.FR)
    assert 0.0 <= cer < 0.5  # dégradation modérée, texte doit rester largement lisible
