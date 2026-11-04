"""Tests des statistiques du tableau de bord (T31, EF-14)."""

import pytest

from api.statistiques import calculer_statistiques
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


def _document(identifiant, langue, statut=StatutDocument.TERMINE, necessite_relecture=False):
    return Document(
        identifiant_public=identifiant,
        nom_fichier=f"{identifiant}.pdf",
        type_fichier="pdf",
        langue=langue,
        statut=statut,
        necessite_relecture=necessite_relecture,
    )


def test_statistiques_base_vide(session):
    stats = calculer_statistiques(session)
    assert stats.volume_total == 0
    assert stats.volume_par_statut == {}
    assert stats.taux_reussite_par_champ == {}


def test_volume_par_statut(session):
    session.add(_document("a", "fr", statut=StatutDocument.TERMINE))
    session.add(_document("b", "fr", statut=StatutDocument.ECHEC))
    session.add(_document("c", "fr", statut=StatutDocument.EN_COURS))
    session.commit()

    stats = calculer_statistiques(session)
    assert stats.volume_total == 3
    assert stats.volume_par_statut == {"termine": 1, "echec": 1, "en_cours": 1}


def test_volume_par_langue_ignore_les_documents_sans_langue(session):
    session.add(_document("a", "fr"))
    session.add(_document("b", "ar"))
    session.add(_document("c", None, statut=StatutDocument.EN_COURS))  # pas encore de langue détectée
    session.commit()

    stats = calculer_statistiques(session)
    assert stats.volume_par_langue == {"fr": 1, "ar": 1}


def test_taux_relecture_par_langue(session):
    session.add(_document("a", "ar", necessite_relecture=True))
    session.add(_document("b", "ar", necessite_relecture=False))
    session.add(_document("c", "fr", necessite_relecture=False))
    session.commit()

    stats = calculer_statistiques(session)
    assert stats.taux_relecture_par_langue["ar"] == 0.5
    assert stats.taux_relecture_par_langue["fr"] == 0.0


def test_confiance_et_reussite_par_champ(session):
    doc = _document("a", "fr")
    doc.champs.append(Champ(nom="numero_facture", valeur="x", confiance=0.95))
    doc.champs.append(Champ(nom="numero_facture", valeur="y", confiance=0.50))
    doc.champs.append(Champ(nom="fournisseur_nom", valeur="z", confiance=0.90))
    session.add(doc)
    session.commit()

    stats = calculer_statistiques(session, seuil=0.80)
    assert stats.confiance_moyenne_par_champ["numero_facture"] == pytest.approx(0.725)
    assert stats.taux_reussite_par_champ["numero_facture"] == 0.5  # 1 sur 2 >= seuil
    assert stats.taux_reussite_par_champ["fournisseur_nom"] == 1.0


def test_champs_de_documents_en_echec_ignores(session):
    """Un document en échec n'a (en principe) aucun champ enregistré
    (cf. api/pipeline.py, T24), mais le filtre explicite protège contre
    toute incohérence future des données."""
    doc_echec = _document("a", "fr", statut=StatutDocument.ECHEC)
    doc_echec.champs.append(Champ(nom="numero_facture", valeur="x", confiance=0.10))
    session.add(doc_echec)
    session.commit()

    stats = calculer_statistiques(session)
    assert stats.confiance_moyenne_par_champ == {}


def test_champs_sans_confiance_ignores(session):
    doc = _document("a", "fr")
    doc.champs.append(Champ(nom="client_nom", valeur=None, confiance=None))
    session.add(doc)
    session.commit()

    stats = calculer_statistiques(session)
    assert "client_nom" not in stats.confiance_moyenne_par_champ
