"""Tests des statistiques métier."""

import json

import pytest

from api.statistiques_metier import calculer_statistiques_metier
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base
from storage.modeles import Champ, Document, StatutDocument


@pytest.fixture
def session():
    moteur = creer_moteur("sqlite:///:memory:")
    initialiser_base(moteur)
    s = creer_fabrique_session(moteur)()
    yield s
    s.close()


def _facture(session, ident, fournisseur, client, ttc, devise="TND", date="2026-03-10", lignes=None,
             statut=StatutDocument.TERMINE, corrections=None):
    document = Document(identifiant_public=ident, nom_fichier=f"{ident}.pdf", type_fichier="pdf", statut=statut)
    valeurs = {
        "fournisseur_nom": fournisseur, "client_nom": client, "total_ttc": str(ttc),
        "sous_total_ht": str(ttc), "montant_tva": "0", "devise": devise, "date_emission": date,
        "lignes": lignes or [],
    }
    for nom, valeur in valeurs.items():
        champ = Champ(nom=nom, valeur=json.dumps(valeur))
        if corrections and nom in corrections:
            champ.valeur_corrigee = json.dumps(corrections[nom])
        document.champs.append(champ)
    session.add(document)
    session.commit()


def test_base_vide(session):
    stats = calculer_statistiques_metier(session)
    assert stats["nombre_factures"] == 0
    assert stats["top_fournisseurs"] == []


def test_totaux_et_classement_des_fournisseurs(session):
    _facture(session, "a", "Alpha", "C1", "100.000")
    _facture(session, "b", "Alpha", "C2", "50.000")
    _facture(session, "c", "Beta", "C1", "500.000")

    stats = calculer_statistiques_metier(session)
    assert stats["totaux_par_devise"]["TND"]["ttc"] == 650.0
    assert stats["totaux_par_devise"]["TND"]["nombre"] == 3
    assert stats["top_fournisseurs"][0]["nom"] == "Beta"
    alpha = next(f for f in stats["top_fournisseurs"] if f["nom"] == "Alpha")
    assert alpha["montant"] == 150.0 and alpha["nombre"] == 2


def test_les_devises_ne_sont_jamais_additionnees(session):
    _facture(session, "a", "Alpha", "C1", "100.000", devise="TND")
    _facture(session, "b", "Alpha", "C1", "100.00", devise="EUR")

    stats = calculer_statistiques_metier(session)
    assert set(stats["totaux_par_devise"]) == {"TND", "EUR"}
    assert stats["totaux_par_devise"]["TND"]["ttc"] == 100.0


def test_montant_par_mois(session):
    _facture(session, "a", "A", "C", "10", date="2026-01-05")
    _facture(session, "b", "A", "C", "20", date="2026-01-25")
    _facture(session, "c", "A", "C", "5", date="2026-02-01")

    mois = {m["mois"]: m["montant"] for m in calculer_statistiques_metier(session)["montant_par_mois"]}
    assert mois == {"2026-01": 30.0, "2026-02": 5.0}


def test_produits_les_plus_presents(session):
    lignes1 = [{"designation": "Ciment", "quantite": "10", "prix_unitaire": "12", "montant": "120"}]
    lignes2 = [{"designation": "Ciment", "quantite": "5", "prix_unitaire": "12", "montant": "60"},
               {"designation": "Papier", "quantite": "1", "prix_unitaire": "8", "montant": "8"}]
    _facture(session, "a", "A", "C", "120", lignes=lignes1)
    _facture(session, "b", "A", "C", "68", lignes=lignes2)

    produits = calculer_statistiques_metier(session)["top_produits"]
    assert produits[0]["designation"] == "Ciment"
    assert produits[0]["quantite"] == 15.0
    assert produits[0]["montant"] == 180.0


def test_la_valeur_corrigee_prevaut(session):
    _facture(session, "a", "Fautif", "C", "100", corrections={"fournisseur_nom": "Corrige"})
    noms = [f["nom"] for f in calculer_statistiques_metier(session)["top_fournisseurs"]]
    assert noms == ["Corrige"]


def test_factures_en_echec_ignorees(session):
    _facture(session, "a", "A", "C", "100", statut=StatutDocument.ECHEC)
    assert calculer_statistiques_metier(session)["nombre_factures"] == 0


def test_valeurs_illisibles_ne_plantent_pas(session):
    _facture(session, "a", "A", "C", "pas un nombre")
    assert calculer_statistiques_metier(session)["totaux_par_devise"]["TND"]["ttc"] == 0.0
