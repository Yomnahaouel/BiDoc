"""Tests des modèles SQLAlchemy (T23, EF-09)."""

import pytest
from sqlalchemy.exc import SQLAlchemyError

from storage.database import creer_fabrique_session, creer_moteur, initialiser_base
from storage.modeles import Champ, Document, EvenementJournal, NiveauJournal, StatutDocument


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


def test_creer_un_document(session):
    document = Document(
        identifiant_public="doc-abc123",
        nom_fichier="facture.pdf",
        type_fichier="pdf",
        langue="fr",
        methode_lecture="texte_direct",
        confiance_ocr=None,
        statut=StatutDocument.TERMINE,
    )
    session.add(document)
    session.commit()

    recupere = session.query(Document).filter_by(identifiant_public="doc-abc123").one()
    assert recupere.nom_fichier == "facture.pdf"
    assert recupere.statut == StatutDocument.TERMINE
    assert recupere.necessite_relecture is False  # valeur par défaut


def test_identifiant_public_est_unique(session):
    session.add(Document(identifiant_public="doc-1", nom_fichier="a.pdf", type_fichier="pdf"))
    session.commit()

    session.add(Document(identifiant_public="doc-1", nom_fichier="b.pdf", type_fichier="pdf"))
    with pytest.raises(SQLAlchemyError):  # IntegrityError, dépend du backend
        session.commit()


def test_champs_lies_a_un_document(session):
    document = Document(identifiant_public="doc-2", nom_fichier="a.pdf", type_fichier="pdf")
    document.champs.append(Champ(nom="numero_facture", valeur="FAC-2026-0001", confiance=0.95))
    document.champs.append(Champ(nom="fournisseur_nom", valeur="Société Exemple", confiance=0.60))
    session.add(document)
    session.commit()

    recupere = session.query(Document).filter_by(identifiant_public="doc-2").one()
    assert len(recupere.champs) == 2
    noms = {c.nom for c in recupere.champs}
    assert noms == {"numero_facture", "fournisseur_nom"}


def test_correction_manuelle_conserve_la_valeur_dorigine(session):
    champ = Champ(nom="total_ttc", valeur="100.000", confiance=0.5)
    document = Document(identifiant_public="doc-3", nom_fichier="a.pdf", type_fichier="pdf")
    document.champs.append(champ)
    session.add(document)
    session.commit()

    champ.valeur_corrigee = "120.000"
    session.commit()

    recupere = session.query(Champ).filter_by(nom="total_ttc").one()
    assert recupere.valeur == "100.000"  # inchangée
    assert recupere.valeur_corrigee == "120.000"


def test_suppression_document_supprime_ses_champs_en_cascade(session):
    document = Document(identifiant_public="doc-4", nom_fichier="a.pdf", type_fichier="pdf")
    document.champs.append(Champ(nom="numero_facture", valeur="X"))
    session.add(document)
    session.commit()

    session.delete(document)
    session.commit()

    assert session.query(Champ).count() == 0


def test_evenements_journal_lies_a_un_document(session):
    document = Document(identifiant_public="doc-5", nom_fichier="a.pdf", type_fichier="pdf")
    document.evenements.append(EvenementJournal(etape="ocr", niveau=NiveauJournal.INFO, message="lecture OK"))
    document.evenements.append(
        EvenementJournal(etape="validation", niveau=NiveauJournal.AVERTISSEMENT, message="règle TVA en échec")
    )
    session.add(document)
    session.commit()

    recupere = session.query(Document).filter_by(identifiant_public="doc-5").one()
    assert len(recupere.evenements) == 2
    niveaux = {e.niveau for e in recupere.evenements}
    assert niveaux == {NiveauJournal.INFO, NiveauJournal.AVERTISSEMENT}
