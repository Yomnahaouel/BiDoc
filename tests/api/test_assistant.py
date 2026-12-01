"""Assistant : validation stricte du plan, exécution, endpoint."""

import json
import random
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import main as module_api
from api.assistant import QuestionIncomprise, executer_plan, interroger, valider_plan
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.cache import CacheLLM
from extraction.client_llm import ErreurQuotaLLM
from extraction.schema import Langue
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base

JEUX = {
    "factures": [
        {"id": "1", "fournisseur": "ACME", "client": "X", "devise": "TND", "mois": "2026-01", "total_ttc": 100.0, "validee": True, "a_relire": False},
        {"id": "2", "fournisseur": "ACME", "client": "X", "devise": "TND", "mois": "2026-02", "total_ttc": 300.0, "validee": False, "a_relire": True},
        {"id": "3", "fournisseur": "Beta", "client": "Y", "devise": "EUR", "mois": "2026-02", "total_ttc": 50.0, "validee": False, "a_relire": False},
    ],
    "lignes": [
        {"id": "1", "produit": "Stylo", "quantite": 10.0, "montant": 20.0, "devise": "TND", "fournisseur": "ACME"},
        {"id": "2", "produit": "Stylo", "quantite": 5.0, "montant": 10.0, "devise": "TND", "fournisseur": "ACME"},
        {"id": "2", "produit": "Cahier", "quantite": 1.0, "montant": 90.0, "devise": "TND", "fournisseur": "ACME"},
    ],
}


def _plan(**kw):
    base = {"jeu": "factures", "filtres": [], "agregat": "nombre", "champ": None, "grouper_par": None}
    return valider_plan({**base, **kw})


def test_compter_les_factures_avec_filtre():
    plan = _plan(filtres=[{"champ": "fournisseur", "operateur": "contient", "valeur": "acme"}])
    resultat = executer_plan(plan, JEUX)
    assert resultat["lignes"][0]["valeur"] == 2


def test_les_devises_ne_sont_jamais_additionnees():
    resultat = executer_plan(_plan(agregat="somme", champ="total_ttc"), JEUX)
    par_devise = {r["devise"]: r["valeur"] for r in resultat["lignes"]}
    assert par_devise == {"TND": 400.0, "EUR": 50.0}


def test_regroupement_par_fournisseur_trie_decroissant():
    resultat = executer_plan(_plan(agregat="somme", champ="total_ttc", grouper_par="fournisseur"), JEUX)
    assert [r["fournisseur"] for r in resultat["lignes"]] == ["ACME", "Beta"]


def test_liste_filtree_sur_un_booleen():
    plan = _plan(agregat="liste", filtres=[{"champ": "a_relire", "operateur": "=", "valeur": True}])
    resultat = executer_plan(plan, JEUX)
    assert [x["id"] for x in resultat["lignes"]] == ["2"]


def test_produit_le_plus_vendu():
    plan = _plan(jeu="lignes", agregat="somme", champ="montant", grouper_par="produit")
    resultat = executer_plan(plan, JEUX)
    assert resultat["lignes"][0]["produit"] == "Cahier"


@pytest.mark.parametrize("plan", [
    {"jeu": "utilisateurs"},
    {"jeu": "factures", "filtres": [{"champ": "mot_de_passe", "operateur": "=", "valeur": "x"}]},
    {"jeu": "factures", "filtres": [{"champ": "fournisseur", "operateur": "; DROP TABLE", "valeur": "x"}]},
    {"jeu": "factures", "agregat": "somme", "champ": "fournisseur"},
    {"jeu": "factures", "grouper_par": "secret"},
    {"hors_sujet": True},
])
def test_un_plan_hors_cadre_est_refuse(plan):
    with pytest.raises(QuestionIncomprise):
        valider_plan(plan)


def test_la_limite_est_bornee():
    assert _plan(limite=100000)["limite"] == 50


def test_json_invalide_est_refuse():
    class Client:
        def generer(self, prompt):
            return "pas du json"

    with pytest.raises(QuestionIncomprise):
        interroger("combien ?", JEUX, Client())


def test_reponse_redigee_sans_passer_par_le_llm():
    class Client:
        def generer(self, prompt):
            return json.dumps({"jeu": "factures", "agregat": "nombre"})

    sortie = interroger("Combien de factures ?", JEUX, Client())
    assert "3" in sortie["reponse"]


# --- endpoint -----------------------------------------------------------------

@pytest.fixture
def client_api(tmp_path, monkeypatch):
    moteur = creer_moteur(f"sqlite:///{tmp_path}/test.db")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)
    module_api.app.dependency_overrides[module_api.dependance_fabrique_session] = lambda: fabrique
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: CacheLLM(tmp_path / "cache")
    monkeypatch.setattr(module_api, "DOSSIER_UPLOADS", tmp_path / "uploads")
    with TestClient(module_api.app) as c:
        yield c
    module_api.app.dependency_overrides.clear()


def _deposer(client_api, seed):
    facture = generer_facture(Langue.FR, rng=random.Random(seed))
    with tempfile.TemporaryDirectory() as tmp:
        chemin, _ = generer_document(facture, Path(tmp), "exemple")
        contenu = chemin.read_bytes()

    class Fidele:
        def generer(self, prompt):
            return json.dumps(facture.model_dump(mode="json"), default=str)

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: Fidele()
    client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")})


def test_endpoint_assistant(client_api):
    _deposer(client_api, 1)

    class Assistant:
        def generer(self, prompt):
            return json.dumps({"jeu": "factures", "agregat": "nombre"})

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: Assistant()
    reponse = client_api.post("/assistant", json={"question": "Combien de factures ?"})
    assert reponse.status_code == 200
    assert "1" in reponse.json()["reponse"]


def test_endpoint_assistant_hors_sujet_422(client_api):
    class Assistant:
        def generer(self, prompt):
            return json.dumps({"hors_sujet": True})

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: Assistant()
    assert client_api.post("/assistant", json={"question": "La météo ?"}).status_code == 422


def test_endpoint_assistant_quota_429(client_api):
    class Assistant:
        def generer(self, prompt):
            raise ErreurQuotaLLM("quota")

    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: Assistant()
    assert client_api.post("/assistant", json={"question": "Combien ?"}).status_code == 429


def test_endpoint_anomalies_detecte_un_doublon(client_api):
    _deposer(client_api, 1)
    _deposer(client_api, 1)
    corps = client_api.get("/anomalies").json()
    assert len(corps) == 1
    assert corps[0]["anomalies"][0]["type"] == "doublon"
