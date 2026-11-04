"""Tests du générateur de données métier aléatoires (T05)."""

import random
from decimal import Decimal

import pytest

from eval.generateur_donnees import (
    generer_facture,
    generer_jeu_de_donnees,
    generer_matricule_fiscal,
)
from extraction.schema import RE_MATRICULE_FISCAL_TN, Langue


@pytest.mark.parametrize("langue", [Langue.FR, Langue.AR, Langue.MIXTE])
def test_generer_facture_est_valide(langue):
    facture = generer_facture(langue, rng=random.Random(1))
    assert facture.langue == langue


def test_matricule_fiscal_genere_respecte_le_format():
    rng = random.Random(0)
    for _ in range(50):
        matricule = generer_matricule_fiscal(rng)
        assert RE_MATRICULE_FISCAL_TN.match(matricule), matricule


def test_coherence_arithmetique_sous_total_ht():
    rng = random.Random(7)
    for _ in range(30):
        facture = generer_facture(Langue.FR, rng=rng)
        if facture.lignes:
            attendu = sum((ligne.montant for ligne in facture.lignes), Decimal("0"))
            assert abs(facture.sous_total_ht - attendu) <= facture.tolerance()


def test_coherence_arithmetique_tva_et_ttc():
    rng = random.Random(11)
    for _ in range(30):
        facture = generer_facture(Langue.AR, rng=rng)
        tva_attendue = facture.sous_total_ht * facture.taux_tva / Decimal("100")
        assert abs(facture.montant_tva - tva_attendue) <= Decimal("0.02")
        ttc_attendu = facture.sous_total_ht + facture.montant_tva + (facture.timbre_fiscal or Decimal("0"))
        assert abs(facture.total_ttc - ttc_attendu) <= facture.tolerance()


def test_facture_mixte_melange_les_langues():
    """Une facture mixte doit combiner des éléments d'origine FR et AR."""
    rng = random.Random(3)
    a_du_fr = False
    a_du_ar = False
    for _ in range(20):
        facture = generer_facture(Langue.MIXTE, rng=rng)
        designations = " ".join(ligne.designation for ligne in facture.lignes)
        texte = facture.fournisseur_nom + designations
        if any("a" <= c.lower() <= "z" for c in texte):
            a_du_fr = True
        if any("؀" <= c <= "ۿ" for c in texte):
            a_du_ar = True
    assert a_du_fr and a_du_ar


def test_timbre_fiscal_absent_pour_devise_etrangere():
    rng = random.Random(0)
    for _ in range(50):
        facture = generer_facture(Langue.FR, rng=rng)
        if facture.devise.value != "TND":
            assert facture.timbre_fiscal is None


def test_generer_jeu_de_donnees_repartition_approximative():
    jeu = generer_jeu_de_donnees(200, seed=42)
    assert len(jeu) == 200
    compte = {Langue.FR: 0, Langue.AR: 0, Langue.MIXTE: 0}
    for facture in jeu:
        compte[facture.langue] += 1
    # tolérance large car tirage aléatoire pondéré, pas une répartition exacte
    assert 50 <= compte[Langue.FR] <= 130
    assert 50 <= compte[Langue.AR] <= 130
    assert 10 <= compte[Langue.MIXTE] <= 70


def test_generer_jeu_de_donnees_reproductible():
    jeu1 = generer_jeu_de_donnees(10, seed=42)
    jeu2 = generer_jeu_de_donnees(10, seed=42)
    assert [f.numero_facture for f in jeu1] == [f.numero_facture for f in jeu2]
    assert [f.sous_total_ht for f in jeu1] == [f.sous_total_ht for f in jeu2]
