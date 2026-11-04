"""Tests de la calibration du seuil de relecture (T33)."""

import math

from eval.calibration_seuil import balayer_seuils, meilleur_seuil, precision_rappel_seuil
from eval.evaluation import ResultatDocument


def _resultat(correct: bool, confiance: float) -> ResultatDocument:
    verite = {"numero_facture": "FAC-001"}
    prediction = {"numero_facture": "FAC-001" if correct else "AUTRE"}
    return ResultatDocument(
        identifiant="doc",
        langue="fr",
        methode_lecture="texte_direct",
        verite=verite,
        prediction=prediction,
        confiance={"numero_facture": confiance},
    )


def test_precision_rappel_cas_parfait():
    # Signalé si et seulement si incorrect : précision et rappel = 1.0
    resultats = [
        _resultat(correct=False, confiance=0.50),  # incorrect, signalé -> vrai positif
        _resultat(correct=True, confiance=0.95),  # correct, pas signalé -> vrai négatif
    ]
    precision, rappel = precision_rappel_seuil(resultats, seuil=0.80, champs=["numero_facture"])
    assert precision == 1.0
    assert rappel == 1.0


def test_precision_rappel_faux_positif():
    # Correct mais signalé (confiance basse malgré tout) -> précision dégradée
    resultats = [
        _resultat(correct=True, confiance=0.50),  # correct, signalé -> faux positif
    ]
    precision, rappel = precision_rappel_seuil(resultats, seuil=0.80, champs=["numero_facture"])
    assert precision == 0.0
    assert math.isnan(rappel)  # aucun champ réellement incorrect -> rappel non défini


def test_precision_rappel_faux_negatif():
    # Incorrect mais pas signalé (confiance haute à tort) -> rappel dégradé
    resultats = [
        _resultat(correct=False, confiance=0.95),  # incorrect, pas signalé -> faux négatif
    ]
    precision, rappel = precision_rappel_seuil(resultats, seuil=0.80, champs=["numero_facture"])
    assert math.isnan(precision)  # aucun champ signalé -> précision non définie
    assert rappel == 0.0


def test_precision_rappel_ignore_resultats_sans_confiance():
    resultat_sans_score = ResultatDocument(
        identifiant="x", langue="fr", methode_lecture="texte_direct",
        verite={"numero_facture": "A"}, prediction={"numero_facture": "B"}, confiance=None,
    )
    precision, rappel = precision_rappel_seuil([resultat_sans_score], seuil=0.80, champs=["numero_facture"])
    assert math.isnan(precision)
    assert math.isnan(rappel)


def test_balayer_seuils_colonnes_attendues():
    resultats = [_resultat(correct=False, confiance=0.50), _resultat(correct=True, confiance=0.95)]
    df = balayer_seuils(resultats, seuils=(0.5, 0.8), champs=["numero_facture"])
    assert list(df.columns) == ["seuil", "precision", "rappel", "f1"]
    assert len(df) == 2


def test_balayer_seuils_seuil_bas_rate_les_erreurs():
    # Avec un seuil très bas, même un champ à confiance 0.50 n'est pas signalé -> rappel 0
    resultats = [_resultat(correct=False, confiance=0.50)]
    df = balayer_seuils(resultats, seuils=(0.10, 0.90), champs=["numero_facture"])
    ligne_bas = df[df["seuil"] == 0.10].iloc[0]
    ligne_haut = df[df["seuil"] == 0.90].iloc[0]
    assert ligne_bas["rappel"] == 0.0
    assert ligne_haut["rappel"] == 1.0


def test_meilleur_seuil_choisit_le_f1_maximal():
    resultats = [
        _resultat(correct=False, confiance=0.50),
        _resultat(correct=False, confiance=0.60),
        _resultat(correct=True, confiance=0.95),
        _resultat(correct=True, confiance=0.85),
    ]
    df = balayer_seuils(resultats, seuils=(0.55, 0.65, 0.99), champs=["numero_facture"])
    seuil = meilleur_seuil(df)
    assert seuil is not None
    assert seuil in (0.55, 0.65, 0.99)


def test_meilleur_seuil_aucune_mesure_retourne_none():
    import pandas as pd

    df = pd.DataFrame({"seuil": [0.8], "precision": [math.nan], "rappel": [math.nan], "f1": [math.nan]})
    assert meilleur_seuil(df) is None
