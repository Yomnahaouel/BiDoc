"""Tests du script d'évaluation (T08)."""

import random
from pathlib import Path

from eval.evaluation import (
    ResultatDocument,
    comparer_champ,
    comparer_document,
    ecrire_rapport_csv,
    evaluer,
    exactitude_globale,
    imprimer_rapport_console,
    rapport_par_champ,
    rapport_par_champ_et_langue,
    rapport_par_langue,
    rapport_par_langue_et_methode,
)
from eval.generateur_donnees import generer_facture
from extraction.schema import Langue


def test_comparer_champ_numerique_tolere_un_petit_ecart_arrondi():
    assert comparer_champ("sous_total_ht", "100.00", "100.01") is True
    assert comparer_champ("sous_total_ht", "100.00", "105.00") is False


def test_comparer_champ_texte_insensible_aux_espaces():
    assert comparer_champ("fournisseur_nom", "Société Exemple ", "Société Exemple") is True
    assert comparer_champ("fournisseur_nom", "Société Exemple", "Autre Société") is False


def test_comparer_champ_valeurs_nulles():
    assert comparer_champ("client_nom", None, None) is True
    assert comparer_champ("client_nom", None, "Quelqu'un") is False


def test_comparer_document_prediction_parfaite_est_tout_correct():
    facture = generer_facture(Langue.FR, rng=random.Random(1))
    verite = facture.model_dump(mode="json")
    comparaison = comparer_document(verite, verite)
    assert all(comparaison.values())


def _mutation(donnees: dict, **overrides) -> dict:
    copie = dict(donnees)
    copie.update(overrides)
    return copie


def test_comparer_document_detecte_une_erreur():
    facture = generer_facture(Langue.AR, rng=random.Random(2))
    verite = facture.model_dump(mode="json")
    prediction = _mutation(verite, fournisseur_nom="Nom Incorrect")
    comparaison = comparer_document(verite, prediction)
    assert comparaison["fournisseur_nom"] is False
    assert comparaison["numero_facture"] is True


def _jeu_resultats_synthetique() -> list[ResultatDocument]:
    """Simule un pipeline qui se trompe plus souvent en arabe et en OCR,
    pour vérifier que les rapports révèlent bien cet écart."""
    rng = random.Random(123)
    resultats = []
    for i in range(300):
        langue = rng.choice([Langue.FR, Langue.AR])
        methode = rng.choice(["texte_direct", "ocr"])
        facture = generer_facture(langue, rng=rng, numero_sequence=i)
        verite = facture.model_dump(mode="json")

        # Taux d'erreur simulé : plus élevé en arabe, et plus élevé en OCR.
        p_erreur = 0.05
        if langue == Langue.AR:
            p_erreur += 0.35
        if methode == "ocr":
            p_erreur += 0.20

        prediction = dict(verite)
        if rng.random() < p_erreur:
            prediction["fournisseur_nom"] = "ERREUR"

        resultats.append(
            ResultatDocument(
                identifiant=f"doc_{i}",
                langue=langue.value,
                methode_lecture=methode,
                verite=verite,
                prediction=prediction,
            )
        )
    return resultats


def test_evaluer_produit_un_dataframe_long():
    df = evaluer(_jeu_resultats_synthetique())
    assert set(df.columns) == {"identifiant", "langue", "methode_lecture", "champ", "correct"}
    assert df["correct"].dtype == bool


def test_rapport_par_langue_revele_lecart_fr_ar():
    df = evaluer(_jeu_resultats_synthetique())
    rapport = rapport_par_langue(df)
    assert rapport["fr"] > rapport["ar"]


def test_rapport_par_langue_et_methode_a_quatre_cases():
    df = evaluer(_jeu_resultats_synthetique())
    rapport = rapport_par_langue_et_methode(df)
    assert set(rapport.index) <= {"fr", "ar"}
    assert set(rapport.columns) <= {"texte_direct", "ocr"}


def test_rapport_par_champ_et_langue_structure():
    df = evaluer(_jeu_resultats_synthetique())
    rapport = rapport_par_champ_et_langue(df)
    assert "fournisseur_nom" in rapport.index


def test_exactitude_globale_entre_0_et_1():
    df = evaluer(_jeu_resultats_synthetique())
    assert 0.0 <= exactitude_globale(df) <= 1.0


def test_exactitude_globale_dataframe_vide():
    import pandas as pd

    df = pd.DataFrame(columns=["identifiant", "langue", "methode_lecture", "champ", "correct"])
    import math

    assert math.isnan(exactitude_globale(df))


def test_ecrire_rapport_csv(tmp_path: Path):
    df = evaluer(_jeu_resultats_synthetique())
    chemin = tmp_path / "rapport.csv"
    ecrire_rapport_csv(df, chemin)
    assert chemin.exists()
    contenu = chemin.read_text(encoding="utf-8")
    assert "champ" in contenu and "langue" in contenu


def test_imprimer_rapport_console_contient_les_sections_attendues():
    df = evaluer(_jeu_resultats_synthetique())
    texte = imprimer_rapport_console(df)
    assert "Exactitude globale" in texte
    assert "Par langue" in texte
    assert "Par champ" in texte


def test_rapport_par_champ_trie_du_plus_faible_au_plus_fort():
    df = evaluer(_jeu_resultats_synthetique())
    rapport = rapport_par_champ(df)
    valeurs = rapport.tolist()
    assert valeurs == sorted(valeurs)
