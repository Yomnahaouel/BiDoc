"""Tests de l'évaluation de référence bout en bout (T20).

Utilise un faux client LLM scripté (sans réseau) et des documents FR/AR en
lecture directe (sans OCR, donc sans dépendance à Tesseract) pour vérifier
l'orchestration de bout en bout, indépendamment de la disponibilité d'une
vraie API ou d'un vrai Tesseract local."""

import json
from pathlib import Path

from eval.evaluation import evaluer, exactitude_globale
from eval.evaluation_bout_en_bout import (
    evaluer_document_bout_en_bout,
    executer_evaluation_reference,
)
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.cache import CacheLLM
from extraction.client_llm import ErreurLLM, ErreurQuotaLLM
from extraction.extracteur import ErreurExtractionLLM
from extraction.schema import Langue


class ClientFidele:
    """Faux client qui renvoie fidèlement, en JSON, la vérité terrain
    attendue (extraite du prompt n'est pas nécessaire ici : ce test vérifie
    le câblage de l'orchestration, pas la qualité réelle d'un LLM)."""

    def __init__(self, verite_json: str):
        self.verite_json = verite_json
        self.nombre_appels = 0

    def generer(self, prompt: str) -> str:
        self.nombre_appels += 1
        return self.verite_json


class ClientDefaillant:
    def generer(self, prompt: str) -> str:
        return "ceci n'est pas du JSON, et le restera après chaque relance"


class ClientErreurHttp:
    """Simule une erreur d'appel autre que le quota (ex. HTTP 400, réponse
    tronquée avant la fin du JSON — constaté en pratique avec Groq, T33)."""

    def generer(self, prompt: str) -> str:
        raise ErreurLLM("Erreur HTTP 400 : réponse tronquée (simulée)")


class ClientQuotaPuisSucces:
    """Simule un dépassement de quota transitoire : échoue `n_echecs` fois,
    puis répond normalement."""

    def __init__(self, verite_json: str, n_echecs: int):
        self.verite_json = verite_json
        self.n_echecs = n_echecs
        self.nombre_appels = 0

    def generer(self, prompt: str) -> str:
        self.nombre_appels += 1
        if self.nombre_appels <= self.n_echecs:
            raise ErreurQuotaLLM("quota dépassé (simulé)")
        return self.verite_json


def test_evaluer_document_bout_en_bout_avec_extraction_parfaite(tmp_path: Path):
    facture = generer_facture(Langue.FR, rng=__import__("random").Random(1))
    chemin_pdf, _ = generer_document(facture, tmp_path, "doc_000")

    client = ClientFidele(json.dumps(facture.model_dump(mode="json"), default=str))
    cache = CacheLLM(tmp_path / "cache")

    resultat = evaluer_document_bout_en_bout(client, cache, chemin_pdf, facture, "doc_000")

    assert resultat is not None
    assert resultat.identifiant == "doc_000"
    assert resultat.langue == "fr"
    assert resultat.methode_lecture == "texte_direct"

    df = evaluer([resultat])
    assert exactitude_globale(df) == 1.0


def test_evaluer_document_bout_en_bout_retourne_none_si_extraction_echoue(tmp_path: Path):
    facture = generer_facture(Langue.FR, rng=__import__("random").Random(1))
    chemin_pdf, _ = generer_document(facture, tmp_path, "doc_000")

    client = ClientDefaillant()
    cache = CacheLLM(tmp_path / "cache")

    resultat = evaluer_document_bout_en_bout(client, cache, chemin_pdf, facture, "doc_000")
    assert resultat is None


def test_executer_evaluation_reference_sans_ocr(tmp_path: Path):
    """`inclure_ocr=False` : seul le chemin texte_direct est testé, donc
    aucune dépendance à Tesseract — exécutable sur n'importe quelle machine."""
    import random

    facture_unique = generer_facture(Langue.FR, rng=random.Random(1))
    client = ClientFidele(json.dumps(facture_unique.model_dump(mode="json"), default=str))
    cache = CacheLLM(tmp_path / "cache")

    # On ne peut pas garantir que les n documents générés par la graine
    # produisent tous le même JSON que `client` renvoie systématiquement :
    # ce test vérifie seulement le câblage (résultats produits, pas leur
    # exactitude), pas la précision d'extraction.
    resultats = executer_evaluation_reference(
        n_documents=3, client=client, cache=cache, dossier=tmp_path / "jeu", inclure_ocr=False
    )

    assert len(resultats) == 3
    assert all(r.methode_lecture == "texte_direct" for r in resultats)


def test_evaluer_document_bout_en_bout_reessaie_apres_quota_depasse(tmp_path: Path, monkeypatch):
    import eval.evaluation_bout_en_bout as module

    monkeypatch.setattr(module, "PAUSE_QUOTA_SECONDES", 0.0)  # pas d'attente réelle en test

    import random

    facture = generer_facture(Langue.FR, rng=random.Random(1))
    chemin_pdf, _ = generer_document(facture, tmp_path, "doc_000")

    client = ClientQuotaPuisSucces(
        json.dumps(facture.model_dump(mode="json"), default=str), n_echecs=2
    )
    cache = CacheLLM(tmp_path / "cache")

    resultat = evaluer_document_bout_en_bout(client, cache, chemin_pdf, facture, "doc_000")

    assert resultat is not None
    # 2 échecs puis succès (3 appels), + 1 appel pour la seconde extraction de vérification.
    assert client.nombre_appels == 4


def test_evaluer_document_bout_en_bout_abandonne_si_quota_toujours_depasse(tmp_path: Path, monkeypatch):
    import eval.evaluation_bout_en_bout as module

    monkeypatch.setattr(module, "PAUSE_QUOTA_SECONDES", 0.0)

    import random

    facture = generer_facture(Langue.FR, rng=random.Random(1))
    chemin_pdf, _ = generer_document(facture, tmp_path, "doc_000")

    # Échoue plus de fois que la limite de tentatives : jamais de succès.
    client = ClientQuotaPuisSucces(
        json.dumps(facture.model_dump(mode="json"), default=str), n_echecs=10
    )
    cache = CacheLLM(tmp_path / "cache")

    resultat = evaluer_document_bout_en_bout(client, cache, chemin_pdf, facture, "doc_000")
    assert resultat is None


def test_evaluer_document_bout_en_bout_erreur_http_nest_pas_relancee(tmp_path: Path):
    """Régression (T33) : une ErreurLLM qui n'est pas un dépassement de
    quota (ex. HTTP 400) doit faire échouer seulement ce document, pas
    interrompre toute l'évaluation d'un lot."""
    facture = generer_facture(Langue.FR, rng=__import__("random").Random(1))
    chemin_pdf, _ = generer_document(facture, tmp_path, "doc_000")

    client = ClientErreurHttp()
    cache = CacheLLM(tmp_path / "cache")

    resultat = evaluer_document_bout_en_bout(client, cache, chemin_pdf, facture, "doc_000")
    assert resultat is None  # pas d'exception levée : échec traité comme une mesure manquante


def test_erreur_extraction_llm_est_bien_la_bonne_exception():
    # Garantit que le nom importé dans ce module de test reste valide même
    # si le module change ; sert de garde-fou de régression léger.
    assert issubclass(ErreurExtractionLLM, Exception)
