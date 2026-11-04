"""Tests de la normalisation des valeurs extraites (T19, EF-17)."""

from datetime import date
from decimal import Decimal

import pytest

from extraction.normalisation import normaliser_chiffres, normaliser_date, normaliser_decimal


def test_normaliser_chiffres_arabo_indiens():
    assert normaliser_chiffres("١٢٣٤٥٦٧") == "1234567"
    assert normaliser_chiffres("FAC-٢٠٢٦-٠٠١") == "FAC-2026-001"


def test_normaliser_chiffres_texte_sans_chiffres_arabes_inchange():
    assert normaliser_chiffres("Société Exemple") == "Société Exemple"


def test_normaliser_date_deja_un_objet_date():
    d = date(2026, 3, 15)
    assert normaliser_date(d) is d


def test_normaliser_date_format_iso():
    assert normaliser_date("2026-03-15") == date(2026, 3, 15)


def test_normaliser_date_format_tunisien_jj_mm_aaaa():
    assert normaliser_date("15/03/2026") == date(2026, 3, 15)


def test_normaliser_date_format_tunisien_avec_tirets():
    assert normaliser_date("15-03-2026") == date(2026, 3, 15)


def test_normaliser_date_chiffres_arabo_indiens():
    assert normaliser_date("١٥/٠٣/٢٠٢٦") == date(2026, 3, 15)


def test_normaliser_date_format_non_reconnu_leve_une_erreur():
    with pytest.raises(ValueError):
        normaliser_date("15 mars 2026")


def test_normaliser_date_type_non_supporte_leve_une_erreur():
    with pytest.raises(ValueError):
        normaliser_date(12345)


def test_normaliser_decimal_deja_decimal():
    assert normaliser_decimal(Decimal("12.600")) == Decimal("12.600")


def test_normaliser_decimal_int_et_float():
    assert normaliser_decimal(19) == Decimal("19")
    assert normaliser_decimal(12.6) == Decimal("12.6")


def test_normaliser_decimal_point_standard():
    assert normaliser_decimal("12.600") == Decimal("12.600")


def test_normaliser_decimal_virgule_tunisienne():
    assert normaliser_decimal("12,600") == Decimal("12.600")


def test_normaliser_decimal_milliers_point_et_decimal_virgule():
    # Convention française : "1.234,56" -> 1234.56
    assert normaliser_decimal("1.234,56") == Decimal("1234.56")


def test_normaliser_decimal_chiffres_arabo_indiens():
    assert normaliser_decimal("١٢,٦٠٠") == Decimal("12.600")


def test_normaliser_decimal_avec_symbole_devise_et_espaces():
    assert normaliser_decimal("12,600 TND") == Decimal("12.600")
    assert normaliser_decimal(" 19 ") == Decimal("19")


def test_normaliser_decimal_valeur_non_reconnue_leve_une_erreur():
    with pytest.raises(ValueError):
        normaliser_decimal("pas un nombre")


def test_normaliser_decimal_type_non_supporte_leve_une_erreur():
    with pytest.raises(ValueError):
        normaliser_decimal(["12.600"])
