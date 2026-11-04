"""Tests des règles de validation métier croisées (T21, EF-07)."""

import random
from decimal import Decimal

from eval.generateur_donnees import generer_facture
from extraction.schema import Devise, Facture, Langue, LigneFacture, TypeDocument
from validation.regles import (
    RG_COHERENCE_TTC,
    RG_COHERENCE_TVA,
    RG_SOMME_LIGNES,
    executer_toutes_les_regles,
    regles_echouees,
    verifier_coherence_ttc,
    verifier_coherence_tva,
    verifier_somme_lignes,
)


def _facture_coherente(**overrides) -> Facture:
    base = dict(
        type_document=TypeDocument.FACTURE,
        langue=Langue.FR,
        fournisseur_nom="Société Exemple SARL",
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


def test_facture_coherente_passe_toutes_les_regles():
    facture = _facture_coherente()
    resultats = executer_toutes_les_regles(facture)
    assert all(r.reussie for r in resultats)
    assert regles_echouees(facture) == []


def test_facture_generee_aleatoirement_est_toujours_coherente():
    """Le générateur (T05) garantit la cohérence arithmétique par
    construction : un échantillon large ne doit jamais déclencher ces
    règles — sert de garde-fou croisé entre T05 et T21."""
    rng = random.Random(0)
    for langue in [Langue.FR, Langue.AR, Langue.MIXTE]:
        for _ in range(20):
            facture = generer_facture(langue, rng=rng)
            assert regles_echouees(facture) == [], facture.model_dump(mode="json")


def test_verifier_somme_lignes_sans_lignes_est_non_applicable():
    facture = _facture_coherente(lignes=[])
    resultat = verifier_somme_lignes(facture)
    assert resultat.reussie is True


def test_verifier_somme_lignes_echoue_si_incoherente():
    facture = _facture_coherente(sous_total_ht=Decimal("999.000"))
    resultat = verifier_somme_lignes(facture)
    assert resultat.reussie is False
    assert resultat.identifiant == RG_SOMME_LIGNES


def test_verifier_coherence_tva_echoue_si_incoherente():
    facture = _facture_coherente(montant_tva=Decimal("50.000"))
    resultat = verifier_coherence_tva(facture)
    assert resultat.reussie is False
    assert resultat.identifiant == RG_COHERENCE_TVA


def test_verifier_coherence_ttc_echoue_si_incoherente():
    facture = _facture_coherente(total_ttc=Decimal("1.000"))
    resultat = verifier_coherence_ttc(facture)
    assert resultat.reussie is False
    assert resultat.identifiant == RG_COHERENCE_TTC


def test_verifier_coherence_ttc_tient_compte_du_timbre_fiscal():
    # Même HT/TVA, mais TTC calculé sans le timbre -> doit échouer
    facture = _facture_coherente(total_ttc=Decimal("119.000"))  # 100 + 19, sans le timbre de 1
    resultat = verifier_coherence_ttc(facture)
    assert resultat.reussie is False


def test_tolerance_dans_les_limites_nechoue_pas():
    # Écart de 0.001 TND, exactement à la tolérance -> doit réussir
    facture = _facture_coherente(total_ttc=Decimal("120.001"))
    resultat = verifier_coherence_ttc(facture)
    assert resultat.reussie is True


def test_regles_echouees_retourne_tous_les_identifiants_en_echec():
    facture = _facture_coherente(
        sous_total_ht=Decimal("999.000"),
        montant_tva=Decimal("1.000"),
        total_ttc=Decimal("1.000"),
    )
    echecs = regles_echouees(facture)
    assert set(echecs) == {RG_SOMME_LIGNES, RG_COHERENCE_TVA, RG_COHERENCE_TTC}
