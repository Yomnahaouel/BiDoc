"""Tests de l'analyse d'erreurs (T32)."""

from pathlib import Path

from eval.analyse_erreurs import (
    classer_erreur,
    detecter_erreurs,
    ecrire_rapport_erreurs_csv,
    rapport_erreurs_par_categorie,
    rapport_erreurs_par_categorie_et_langue,
)
from eval.evaluation import ResultatDocument


def _resultat(langue, methode, verite_overrides=None, prediction_overrides=None, texte_source=None):
    verite = {
        "fournisseur_nom": "Société Exemple",
        "client_nom": "Client X",
        "numero_facture": "FAC-2026-0001",
        "total_ttc": "120.000",
        "langue": langue,
    }
    verite.update(verite_overrides or {})
    prediction = dict(verite)
    prediction.update(prediction_overrides or {})
    return ResultatDocument(
        identifiant="doc1",
        langue=langue,
        methode_lecture=methode,
        verite=verite,
        prediction=prediction,
        texte_source=texte_source,
    )


def test_classer_erreur_generation_arabe_texte_direct():
    resultat = _resultat("ar", "texte_direct")
    assert classer_erreur(resultat, "fournisseur_nom") == "generation"
    assert classer_erreur(resultat, "client_nom") == "generation"


def test_classer_erreur_generation_ne_sapplique_pas_en_francais():
    resultat = _resultat("fr", "texte_direct")
    assert classer_erreur(resultat, "fournisseur_nom") == "llm"


def test_classer_erreur_generation_ne_sapplique_pas_aux_champs_numeriques():
    resultat = _resultat("ar", "texte_direct")
    assert classer_erreur(resultat, "total_ttc") == "llm"


def test_classer_erreur_ocr_valeur_absente_du_texte_source():
    resultat = _resultat("fr", "ocr", texte_source="un texte qui ne contient pas le bon numéro")
    assert classer_erreur(resultat, "numero_facture") == "ocr"


def test_classer_erreur_llm_valeur_presente_dans_le_texte_source():
    resultat = _resultat("fr", "ocr", texte_source="Facture FAC-2026-0001 du jour")
    assert classer_erreur(resultat, "numero_facture") == "llm"


def test_classer_erreur_llm_par_defaut_sans_texte_source():
    resultat = _resultat("fr", "ocr", texte_source=None)
    assert classer_erreur(resultat, "numero_facture") == "llm"


def test_detecter_erreurs_ne_retourne_que_les_champs_incorrects():
    resultat = _resultat("fr", "texte_direct", prediction_overrides={"numero_facture": "AUTRE"})
    erreurs = detecter_erreurs([resultat], champs=["numero_facture", "total_ttc"])
    assert len(erreurs) == 1
    assert erreurs[0].champ == "numero_facture"
    assert erreurs[0].valeur_verite == "FAC-2026-0001"
    assert erreurs[0].valeur_prediction == "AUTRE"


def test_detecter_erreurs_aucune_erreur_si_tout_correct():
    resultat = _resultat("fr", "texte_direct")
    erreurs = detecter_erreurs([resultat], champs=["numero_facture"])
    assert erreurs == []


def test_rapport_erreurs_par_categorie():
    resultats = [
        _resultat("ar", "texte_direct", prediction_overrides={"fournisseur_nom": "X"}),
        _resultat(
            "fr",
            "ocr",
            texte_source="Facture de Client X, bien lisible",
            prediction_overrides={"client_nom": "Y"},
        ),
    ]
    erreurs = detecter_erreurs(resultats, champs=["fournisseur_nom", "client_nom"])
    rapport = rapport_erreurs_par_categorie(erreurs)
    assert rapport["generation"] == 1
    assert rapport["llm"] == 1


def test_rapport_erreurs_par_categorie_vide():
    rapport = rapport_erreurs_par_categorie([])
    assert len(rapport) == 0


def test_rapport_erreurs_par_categorie_et_langue():
    resultats = [
        _resultat("ar", "texte_direct", prediction_overrides={"fournisseur_nom": "X"}),
        _resultat("fr", "texte_direct", prediction_overrides={"numero_facture": "Y"}),
    ]
    erreurs = detecter_erreurs(resultats, champs=["fournisseur_nom", "numero_facture"])
    rapport = rapport_erreurs_par_categorie_et_langue(erreurs)
    assert rapport.loc["generation", "ar"] == 1
    assert rapport.loc["llm", "fr"] == 1


def test_ecrire_rapport_erreurs_csv(tmp_path: Path):
    resultat = _resultat("ar", "texte_direct", prediction_overrides={"fournisseur_nom": "X"})
    erreurs = detecter_erreurs([resultat], champs=["fournisseur_nom"])
    chemin = tmp_path / "erreurs.csv"
    ecrire_rapport_erreurs_csv(erreurs, chemin)
    assert chemin.exists()
    contenu = chemin.read_text(encoding="utf-8")
    assert "categorie" in contenu
    assert "generation" in contenu
