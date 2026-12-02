"""File d'attente : reprise automatique après un dépassement de quota, limite de simultanéité."""

import json
import random
import tempfile
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import main as module_api
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.cache import CacheLLM
from extraction.client_llm import ErreurQuotaLLM
from extraction.schema import Langue
from storage.database import creer_fabrique_session, creer_moteur, initialiser_base


@pytest.fixture
def client_api(tmp_path, monkeypatch):
    moteur = creer_moteur(f"sqlite:///{tmp_path}/test.db")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)
    module_api.app.dependency_overrides[module_api.dependance_fabrique_session] = lambda: fabrique
    module_api.app.dependency_overrides[module_api.dependance_cache] = lambda: CacheLLM(tmp_path / "cache")
    monkeypatch.setattr(module_api, "DOSSIER_UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(module_api, "ATTENTES_QUOTA_SECONDES", (0.0, 0.0))
    with TestClient(module_api.app) as c:
        yield c
    module_api.app.dependency_overrides.clear()


def _pdf(seed=1):
    facture = generer_facture(Langue.FR, rng=random.Random(seed))
    with tempfile.TemporaryDirectory() as tmp:
        chemin, _ = generer_document(facture, Path(tmp), "exemple")
        return chemin.read_bytes(), json.dumps(facture.model_dump(mode="json"), default=str)


class QuotaPuisOk:
    def __init__(self, json_ok, echecs):
        self.json_ok, self.echecs, self.appels = json_ok, echecs, 0

    def generer(self, prompt):
        self.appels += 1
        if self.appels <= self.echecs:
            raise ErreurQuotaLLM("Quota Groq dépassé (HTTP 429).")
        return self.json_ok


def _envoyer(client_api, client_llm):
    contenu, _ = _pdf()
    module_api.app.dependency_overrides[module_api.dependance_client] = lambda: client_llm
    return client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")}).json()["id"]


def test_un_quota_depasse_est_retente_puis_reussit(client_api):
    _, json_ok = _pdf()
    llm = QuotaPuisOk(json_ok, echecs=2)
    identifiant = _envoyer(client_api, llm)
    document = client_api.get(f"/documents/{identifiant}").json()
    assert document["statut"] == "termine"
    assert llm.appels > 2


def test_quota_toujours_depasse_finit_en_echec_explicite(client_api):
    llm = QuotaPuisOk("{}", echecs=10_000)
    identifiant = _envoyer(client_api, llm)
    document = client_api.get(f"/documents/{identifiant}").json()
    assert document["statut"] == "echec"
    assert "Quota" in document["message_erreur"]


def test_une_erreur_autre_que_le_quota_n_est_pas_retentee(client_api):
    class Faux:
        appels = 0

        def generer(self, prompt):
            Faux.appels += 1
            return "pas du json"

    identifiant = _envoyer(client_api, Faux())
    assert client_api.get(f"/documents/{identifiant}").json()["statut"] == "echec"
    assert Faux.appels <= 3 + 1  # relances de l'extraction (EF-06), sans reprise de quota


def test_le_nombre_de_traitements_simultanes_est_borne(monkeypatch):
    monkeypatch.setattr(module_api, "_PLACES_DE_TRAITEMENT", threading.BoundedSemaphore(2))
    actifs, maxi = [0], [0]
    verrou = threading.Lock()

    def travail():
        with module_api._PLACES_DE_TRAITEMENT:
            with verrou:
                actifs[0] += 1
                maxi[0] = max(maxi[0], actifs[0])
            time.sleep(0.05)
            with verrou:
                actifs[0] -= 1

    fils = [threading.Thread(target=travail) for _ in range(8)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert maxi[0] == 2


def test_sans_cle_d_api_une_facture_echoue_proprement(client_api, monkeypatch):
    for nom in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(nom, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    module_api.app.dependency_overrides.pop(module_api.dependance_client, None)
    contenu, _ = _pdf()
    reponse = client_api.post("/documents", files={"fichier": ("f.pdf", contenu, "application/pdf")})
    assert reponse.status_code == 202
    document = client_api.get(f"/documents/{reponse.json()['id']}").json()
    assert document["statut"] == "echec"


def test_la_base_sqlite_cree_son_dossier(tmp_path):
    from storage.database import creer_moteur

    creer_moteur(f"sqlite:///{tmp_path}/nouveau/sous/dossier/bidoc.db")
    assert (tmp_path / "nouveau" / "sous" / "dossier").is_dir()


def test_les_traitements_interrompus_sont_marques_en_echec_au_demarrage(tmp_path):
    from api.pipeline import (
        MESSAGE_INTERROMPU,
        creer_document_en_cours,
        marquer_traitements_interrompus,
    )

    moteur = creer_moteur(f"sqlite:///{tmp_path}/redemarrage.db")
    initialiser_base(moteur)
    fabrique = creer_fabrique_session(moteur)
    with fabrique() as session:
        en_cours = creer_document_en_cours(session, "a.pdf", "pdf")
        termine = creer_document_en_cours(session, "b.pdf", "pdf")
        termine.statut = module_api.StatutDocument.TERMINE
        session.commit()

        assert marquer_traitements_interrompus(session) == 1
        session.refresh(en_cours)
        session.refresh(termine)
        assert en_cours.statut == module_api.StatutDocument.ECHEC
        assert en_cours.message_erreur == MESSAGE_INTERROMPU
        assert termine.statut == module_api.StatutDocument.TERMINE
        assert marquer_traitements_interrompus(session) == 0


def test_l_attente_indiquee_par_le_fournisseur_l_emporte_si_elle_est_plus_longue():
    assert module_api._attente_avant_reprise("Quota Groq dépassé (HTTP 429). Nouvel essai possible dans 50 s.", 30.0) == 53.0
    assert module_api._attente_avant_reprise("Quota Groq dépassé (HTTP 429). Nouvel essai possible dans 5 s.", 30.0) == 30.0
    assert module_api._attente_avant_reprise("Quota Groq dépassé (HTTP 429).", 30.0) == 30.0
    assert module_api._attente_avant_reprise(None, 30.0) == 30.0


def test_un_quota_epuise_pour_longtemps_n_est_pas_retente(client_api, monkeypatch):
    class QuotaLong:
        appels = 0

        def generer(self, prompt):
            QuotaLong.appels += 1
            raise ErreurQuotaLLM("Quota Groq dépassé (HTTP 429). Nouvel essai possible dans 900 s.", 900)

    monkeypatch.setattr(module_api, "ATTENTES_QUOTA_SECONDES", (0.0, 0.0, 0.0))
    identifiant = _envoyer(client_api, QuotaLong())
    document = client_api.get(f"/documents/{identifiant}").json()
    assert document["statut"] == "echec"
    assert "900 s" in document["message_erreur"]
    assert QuotaLong.appels == 1


def test_une_lecture_incertaine_donne_un_message_comprehensible(client_api):
    class Vide:
        def generer(self, prompt):
            return json.dumps({"fournisseur_nom": None})

    identifiant = _envoyer(client_api, Vide())
    document = client_api.get(f"/documents/{identifiant}").json()
    assert document["statut"] == "echec"
    assert document["message_erreur"].startswith("Lecture trop incertaine")
    assert "validation error" not in document["message_erreur"]
