"""Détection d'anomalies : doublons, montants et prix inhabituels."""

from api.anomalies import MIN_HISTORIQUE, detecter_anomalies


def _facture(identifiant, fournisseur="ACME", numero="F1", ttc=100.0, devise="TND"):
    return {"id": identifiant, "nom_fichier": f"{identifiant}.pdf", "fournisseur": fournisseur,
            "numero_facture": numero, "total_ttc": ttc, "devise": devise}


def _ligne(identifiant, produit="Stylo", prix=2.0, fournisseur="ACME", devise="TND"):
    return {"id": identifiant, "produit": produit, "prix_unitaire": prix, "fournisseur": fournisseur, "devise": devise}


def test_un_doublon_est_signale_sur_la_seconde_facture_seulement():
    jeux = {"factures": [_facture("a", numero="F1"), _facture("b", numero=" f1 ")], "lignes": []}
    resultat = detecter_anomalies(jeux)
    assert "a" not in resultat
    assert resultat["b"][0]["type"] == "doublon"
    assert resultat["b"][0]["gravite"] == "haute"


def test_deux_fournisseurs_differents_ne_font_pas_de_doublon():
    jeux = {"factures": [_facture("a", "ACME"), _facture("b", "Autre")], "lignes": []}
    assert detecter_anomalies(jeux) == {}


def test_montant_inhabituel_apres_historique_suffisant():
    factures = [_facture(f"f{i}", numero=f"N{i}", ttc=100 + i) for i in range(MIN_HISTORIQUE)]
    factures.append(_facture("gros", numero="NX", ttc=5000))
    resultat = detecter_anomalies({"factures": factures, "lignes": []})
    assert list(resultat) == ["gros"]
    assert resultat["gros"][0]["type"] == "montant"


def test_pas_de_montant_suspect_sans_historique():
    factures = [_facture("a", numero="N1", ttc=100), _facture("b", numero="N2", ttc=5000)]
    assert detecter_anomalies({"factures": factures, "lignes": []}) == {}


def test_les_devises_ne_se_melangent_pas():
    factures = [_facture(f"f{i}", numero=f"N{i}", ttc=100, devise="TND") for i in range(MIN_HISTORIQUE)]
    factures.append(_facture("usd", numero="NU", ttc=5000, devise="USD"))
    assert detecter_anomalies({"factures": factures, "lignes": []}) == {}


def test_prix_unitaire_inhabituel():
    lignes = [_ligne(f"f{i}") for i in range(MIN_HISTORIQUE)] + [_ligne("cher", prix=9.0)]
    resultat = detecter_anomalies({"factures": [], "lignes": lignes})
    assert list(resultat) == ["cher"]
    assert resultat["cher"][0]["type"] == "prix"


def test_prix_stable_pas_d_anomalie():
    lignes = [_ligne(f"f{i}", prix=2.0 + i * 0.1) for i in range(MIN_HISTORIQUE + 1)]
    assert detecter_anomalies({"factures": [], "lignes": lignes}) == {}


def test_les_vues_bi_ne_font_rien_hors_postgresql(tmp_path):
    from storage.database import creer_moteur, initialiser_base
    from storage.vues_bi import creer_vues_bi

    moteur = creer_moteur(f"sqlite:///{tmp_path}/t.db")
    initialiser_base(moteur)
    creer_vues_bi(moteur)  # ne doit pas lever d'erreur sur SQLite
