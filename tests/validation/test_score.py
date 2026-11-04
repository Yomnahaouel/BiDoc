"""Tests du score de confiance par champ et du drapeau de relecture (T22)."""

from decimal import Decimal

from extraction.schema import (
    CHAMPS_EXTRACTION_LLM,
    Devise,
    Facture,
    Langue,
    LigneFacture,
    TypeDocument,
)
from validation.regles import executer_toutes_les_regles
from validation.score import (
    PENALITE_FORMAT_NON_RECONNU,
    PENALITE_OCR_FAIBLE,
    PENALITE_REGLE_ARITHMETIQUE,
    SEUIL_RELECTURE,
    calculer_score_confiance,
    necessite_relecture,
)


def _facture_coherente(**overrides) -> Facture:
    base = dict(
        type_document=TypeDocument.FACTURE,
        langue=Langue.FR,
        fournisseur_nom="Société Exemple SARL",
        fournisseur_matricule_fiscal="1234567/A/M/000",
        numero_facture="FAC-2026-0001",
        date_emission="2026-01-15",
        lignes=[
            LigneFacture(designation="Article A", quantite=Decimal("2"), prix_unitaire=Decimal("50.000"), montant=Decimal("100.000"))
        ],
        sous_total_ht=Decimal("100.000"),
        taux_tva=Decimal("19"),
        montant_tva=Decimal("19.000"),
        timbre_fiscal=Decimal("1.000"),
        total_ttc=Decimal("120.000"),
        devise=Devise.TND,
    )
    base.update(overrides)
    return Facture(**base)


def test_facture_parfaite_score_1_partout():
    facture = _facture_coherente()
    score = calculer_score_confiance(facture)
    assert set(score.valeurs) == set(CHAMPS_EXTRACTION_LLM)
    assert all(v == 1.0 for v in score.valeurs.values())
    assert necessite_relecture(score) is False


def test_matricule_fiscal_absent_penalise_uniquement_ce_champ():
    facture = _facture_coherente(fournisseur_matricule_fiscal=None)
    score = calculer_score_confiance(facture)
    assert score.valeurs["fournisseur_matricule_fiscal"] == 1.0 - PENALITE_FORMAT_NON_RECONNU
    assert score.valeurs["fournisseur_nom"] == 1.0  # non affecté


def test_regle_arithmetique_echouee_penalise_les_champs_impliques():
    facture = _facture_coherente(total_ttc=Decimal("1.000"))  # casse la cohérence TTC
    resultats = executer_toutes_les_regles(facture)
    score = calculer_score_confiance(facture, resultats_regles=resultats)
    assert score.valeurs["total_ttc"] == 1.0 - PENALITE_REGLE_ARITHMETIQUE
    assert score.valeurs["sous_total_ht"] == 1.0  # règle différente, non affecté


def test_confiance_ocr_faible_penalise_tous_les_champs():
    facture = _facture_coherente()
    score = calculer_score_confiance(facture, confiance_ocr=0.50)
    assert all(v == 1.0 - PENALITE_OCR_FAIBLE for v in score.valeurs.values())


def test_confiance_ocr_elevee_ne_penalise_pas():
    facture = _facture_coherente()
    score = calculer_score_confiance(facture, confiance_ocr=0.95)
    assert all(v == 1.0 for v in score.valeurs.values())


def test_penalites_cumulatives():
    facture = _facture_coherente(fournisseur_matricule_fiscal=None, total_ttc=Decimal("1.000"))
    resultats = executer_toutes_les_regles(facture)
    score = calculer_score_confiance(facture, resultats_regles=resultats, confiance_ocr=0.50)

    # matricule : format absent + OCR faible
    assert score.valeurs["fournisseur_matricule_fiscal"] == 1.0 - PENALITE_FORMAT_NON_RECONNU - PENALITE_OCR_FAIBLE
    # total_ttc : règle échouée + OCR faible
    assert score.valeurs["total_ttc"] == 1.0 - PENALITE_REGLE_ARITHMETIQUE - PENALITE_OCR_FAIBLE
    # fournisseur_nom : seulement OCR faible
    assert score.valeurs["fournisseur_nom"] == 1.0 - PENALITE_OCR_FAIBLE


def test_score_ne_descend_jamais_sous_zero():
    facture = _facture_coherente(fournisseur_matricule_fiscal=None, total_ttc=Decimal("1.000"), sous_total_ht=Decimal("1.000"))
    resultats = executer_toutes_les_regles(facture)
    score = calculer_score_confiance(facture, resultats_regles=resultats, confiance_ocr=0.10)
    assert all(v >= 0.0 for v in score.valeurs.values())


def test_necessite_relecture_vrai_si_un_champ_sous_le_seuil():
    facture = _facture_coherente(total_ttc=Decimal("1.000"))  # pénalité 0.30 -> 0.70, sous 0.80
    resultats = executer_toutes_les_regles(facture)
    score = calculer_score_confiance(facture, resultats_regles=resultats)
    assert score.valeurs["total_ttc"] == 0.70
    assert necessite_relecture(score, seuil=SEUIL_RELECTURE) is True


def test_necessite_relecture_faux_si_tous_au_dessus_du_seuil():
    facture = _facture_coherente(fournisseur_matricule_fiscal=None)  # pénalité 0.20 -> 0.80, à la limite
    score = calculer_score_confiance(facture)
    assert score.valeurs["fournisseur_matricule_fiscal"] == 0.80
    assert necessite_relecture(score, seuil=SEUIL_RELECTURE) is False  # 0.80 n'est pas < 0.80
