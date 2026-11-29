"""Tests de l'export CSV/Excel (T34, EF-15)."""

import io

import pandas as pd
import pytest

from api.export import construire_dataframe_export, exporter_csv, exporter_excel
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base
from storage.modeles import Champ, Document, StatutDocument


@pytest.fixture
def session():
    moteur = creer_moteur("sqlite:///:memory:")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)
    s = fabrique()
    try:
        yield s
    finally:
        s.close()


def _document_avec_champs(identifiant: str, langue: str = "fr") -> Document:
    document = Document(
        identifiant_public=identifiant,
        nom_fichier=f"{identifiant}.pdf",
        type_fichier="pdf",
        langue=langue,
        statut=StatutDocument.TERMINE,
    )
    document.champs.append(Champ(nom="numero_facture", valeur='"FAC-001"', confiance=0.9))
    document.champs.append(Champ(nom="fournisseur_nom", valeur='"Société X"', confiance=0.5))
    return document


def test_dataframe_export_vide(session):
    df = construire_dataframe_export(session)
    assert len(df) == 0
    assert "numero_facture" in df.columns


def test_dataframe_export_une_ligne_par_document(session):
    session.add(_document_avec_champs("a"))
    session.add(_document_avec_champs("b"))
    session.commit()

    df = construire_dataframe_export(session)
    assert len(df) == 2
    assert set(df["id"]) == {"a", "b"}


def test_dataframe_export_valeur_deserialisee(session):
    session.add(_document_avec_champs("a"))
    session.commit()

    df = construire_dataframe_export(session)
    assert df.iloc[0]["numero_facture"] == "FAC-001"


def test_dataframe_export_valeur_corrigee_prevaut(session):
    document = _document_avec_champs("a")
    champ = next(c for c in document.champs if c.nom == "numero_facture")
    champ.valeur_corrigee = '"FAC-CORRIGE"'
    session.add(document)
    session.commit()

    df = construire_dataframe_export(session)
    assert df.iloc[0]["numero_facture"] == "FAC-CORRIGE"


def test_dataframe_export_champ_absent_est_none(session):
    session.add(_document_avec_champs("a"))  # pas de champ "taux_tva"
    session.commit()

    df = construire_dataframe_export(session)
    assert pd.isna(df.iloc[0]["taux_tva"])


def test_dataframe_export_filtre_par_langue(session):
    session.add(_document_avec_champs("a", langue="fr"))
    session.add(_document_avec_champs("b", langue="ar"))
    session.commit()

    df = construire_dataframe_export(session, langue="ar")
    assert len(df) == 1
    assert df.iloc[0]["id"] == "b"


def test_exporter_csv_est_lisible(session):
    session.add(_document_avec_champs("a"))
    session.commit()
    df = construire_dataframe_export(session)

    contenu = exporter_csv(df)
    relu = pd.read_csv(io.BytesIO(contenu))
    assert relu.iloc[0]["numero_facture"] == "FAC-001"


def test_exporter_excel_est_lisible(session):
    session.add(_document_avec_champs("a"))
    session.commit()
    df = construire_dataframe_export(session)

    contenu = exporter_excel(df)
    relu = pd.read_excel(io.BytesIO(contenu))
    assert relu.iloc[0]["numero_facture"] == "FAC-001"
