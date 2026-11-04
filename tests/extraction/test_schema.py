"""Tests du schéma d'extraction Pydantic (T04)."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from extraction.schema import (
    Devise,
    Facture,
    Langue,
    LigneFacture,
    TypeDocument,
    normaliser_chiffres,
)


def _facture_valide(**overrides) -> dict:
    base = dict(
        type_document=TypeDocument.FACTURE,
        langue=Langue.FR,
        fournisseur_nom="Société Exemple SARL",
        fournisseur_matricule_fiscal="1234567/A/M/000",
        numero_facture="FAC-2026-001",
        date_emission=date(2026, 3, 15),
        sous_total_ht=Decimal("100.000"),
        taux_tva=Decimal("19"),
        montant_tva=Decimal("19.000"),
        timbre_fiscal=Decimal("1.000"),
        total_ttc=Decimal("120.000"),
        devise=Devise.TND,
    )
    base.update(overrides)
    return base


def test_facture_minimale_valide():
    facture = Facture(**_facture_valide())
    assert facture.fournisseur_nom == "Société Exemple SARL"
    assert facture.necessite_relecture is False
    assert facture.confiance.valeurs == {}


def test_lignes_optionnelles():
    facture = Facture(
        **_facture_valide(
            lignes=[
                LigneFacture(
                    designation="Prestation A",
                    quantite=Decimal("2"),
                    prix_unitaire=Decimal("50.000"),
                    montant=Decimal("100.000"),
                )
            ]
        )
    )
    assert len(facture.lignes) == 1


def test_matricule_fiscal_invalide_rejete():
    with pytest.raises(ValidationError):
        Facture(**_facture_valide(fournisseur_matricule_fiscal="ABC123"))


def test_matricule_fiscal_absent_accepte():
    facture = Facture(**_facture_valide(fournisseur_matricule_fiscal=None))
    assert facture.fournisseur_matricule_fiscal is None


@pytest.mark.parametrize("taux", ["1", "20", "-7"])
def test_taux_tva_non_autorise_rejete(taux):
    with pytest.raises(ValidationError):
        Facture(**_facture_valide(taux_tva=Decimal(taux)))


@pytest.mark.parametrize("taux", ["0", "7", "13", "19"])
def test_taux_tva_autorise_accepte(taux):
    facture = Facture(**_facture_valide(taux_tva=Decimal(taux)))
    assert facture.taux_tva == Decimal(taux)


def test_timbre_fiscal_valeur_invalide_rejetee():
    with pytest.raises(ValidationError):
        Facture(**_facture_valide(timbre_fiscal=Decimal("0.500")))


def test_timbre_fiscal_absent_accepte():
    facture = Facture(**_facture_valide(timbre_fiscal=None))
    assert facture.timbre_fiscal is None


def test_date_emission_trop_ancienne_rejetee():
    with pytest.raises(ValidationError):
        Facture(**_facture_valide(date_emission=date(2010, 1, 1)))


def test_date_emission_future_rejetee():
    with pytest.raises(ValidationError):
        Facture(**_facture_valide(date_emission=date(2099, 1, 1)))


def test_nom_fournisseur_trop_court_rejete():
    with pytest.raises(ValidationError):
        Facture(**_facture_valide(fournisseur_nom="A"))


def test_numero_facture_vide_rejete():
    with pytest.raises(ValidationError):
        Facture(**_facture_valide(numero_facture=""))


def test_champ_extra_refuse():
    with pytest.raises(ValidationError):
        Facture(**_facture_valide(champ_inconnu="valeur"))


def test_normaliser_chiffres_arabo_indiens():
    assert normaliser_chiffres("١٢٣٤٥٦٧") == "1234567"
    assert normaliser_chiffres("FAC-٢٠٢٦-٠٠١") == "FAC-2026-001"


def test_numero_facture_normalise_chiffres_arabo_indiens():
    facture = Facture(**_facture_valide(numero_facture="FAC-٢٠٢٦-٠٠١"))
    assert facture.numero_facture == "FAC-2026-001"


def test_score_confiance_hors_bornes_rejete():
    from extraction.schema import ScoreConfiance

    with pytest.raises(ValidationError):
        ScoreConfiance(valeurs={"numero_facture": 1.5})


def test_facture_accepte_date_au_format_tunisien():
    facture = Facture(**_facture_valide(date_emission="15/03/2026"))
    assert facture.date_emission == date(2026, 3, 15)


def test_facture_accepte_montants_avec_virgule_decimale():
    facture = Facture(
        **_facture_valide(
            sous_total_ht="100,000",
            montant_tva="19,000",
            total_ttc="120,000",
        )
    )
    assert facture.sous_total_ht == Decimal("100.000")


def test_facture_accepte_taux_tva_en_chiffres_arabo_indiens():
    facture = Facture(**_facture_valide(taux_tva="١٩"))
    assert facture.taux_tva == Decimal("19")


def test_tolerance_depend_de_la_devise():
    facture_tnd = Facture(**_facture_valide(devise=Devise.TND))
    facture_eur = Facture(
        **_facture_valide(
            devise=Devise.EUR,
            sous_total_ht=Decimal("100.00"),
            montant_tva=Decimal("19.00"),
            timbre_fiscal=None,
            total_ttc=Decimal("119.00"),
        )
    )
    assert facture_tnd.tolerance() == Decimal("0.001")
    assert facture_eur.tolerance() == Decimal("0.01")
