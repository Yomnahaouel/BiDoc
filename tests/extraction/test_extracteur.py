"""Tests de la boucle d'extraction (T18, EF-06)."""

import json
from pathlib import Path

import pytest

from extraction.cache import CacheLLM
from extraction.extracteur import (
    ErreurExtractionLLM,
    ErreurJSONInvalide,
    extraire_facture,
    extraire_json,
)
from extraction.schema import Facture

FACTURE_VALIDE = {
    "type_document": "facture",
    "langue": "fr",
    "fournisseur_nom": "Société Exemple SARL",
    "fournisseur_matricule_fiscal": None,
    "numero_facture": "FAC-2026-0001",
    "date_emission": "2026-01-15",
    "client_nom": None,
    "lignes": [],
    "sous_total_ht": "100.000",
    "taux_tva": "19",
    "montant_tva": "19.000",
    "timbre_fiscal": None,
    "total_ttc": "119.000",
    "devise": "TND",
}


class ClientScripte:
    """Faux client qui retourne une séquence prédéfinie de réponses, pour
    simuler un succès immédiat, une sortie malformée suivie d'une
    correction, ou un échec persistant — sans aucun appel réseau réel."""

    def __init__(self, reponses: list[str]):
        self.reponses = reponses
        self.appels: list[str] = []

    def generer(self, prompt: str) -> str:
        self.appels.append(prompt)
        return self.reponses[len(self.appels) - 1]


def test_extraire_json_accepte_du_json_brut():
    assert extraire_json('{"a": 1}') == {"a": 1}


def test_extraire_json_retire_le_bloc_markdown():
    assert extraire_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extraire_json('```\n{"a": 1}\n```') == {"a": 1}


def test_extraire_json_leve_erreur_sur_json_invalide():
    with pytest.raises(ErreurJSONInvalide):
        extraire_json("ceci n'est pas du JSON")


def test_extraire_facture_succes_du_premier_coup(tmp_path: Path):
    client = ClientScripte([json.dumps(FACTURE_VALIDE)])
    cache = CacheLLM(tmp_path / "cache")

    facture = extraire_facture(client, cache, "texte quelconque")

    assert isinstance(facture, Facture)
    assert facture.numero_facture == "FAC-2026-0001"
    assert len(client.appels) == 1


def test_extraire_facture_relance_apres_json_invalide(tmp_path: Path):
    client = ClientScripte(["pas du json", json.dumps(FACTURE_VALIDE)])
    cache = CacheLLM(tmp_path / "cache")

    facture = extraire_facture(client, cache, "texte quelconque")

    assert facture.numero_facture == "FAC-2026-0001"
    assert len(client.appels) == 2
    # Le second prompt doit contenir la trace de l'échec précédent.
    assert "pas du json" in client.appels[1]


def test_extraire_facture_relance_apres_schema_invalide(tmp_path: Path):
    sortie_invalide = json.dumps({**FACTURE_VALIDE, "taux_tva": "25"})  # taux non autorisé
    client = ClientScripte([sortie_invalide, json.dumps(FACTURE_VALIDE)])
    cache = CacheLLM(tmp_path / "cache")

    facture = extraire_facture(client, cache, "texte quelconque")

    assert facture.taux_tva.__str__() == "19"
    assert len(client.appels) == 2


def test_extraire_facture_echoue_apres_max_relances(tmp_path: Path):
    client = ClientScripte(["invalide 1", "invalide 2", "invalide 3"])
    cache = CacheLLM(tmp_path / "cache")

    with pytest.raises(ErreurExtractionLLM):
        extraire_facture(client, cache, "texte", max_relances=2)

    assert len(client.appels) == 3  # 1 tentative initiale + 2 relances


def test_extraire_facture_respecte_max_relances_personnalise(tmp_path: Path):
    client = ClientScripte(["invalide 1", "invalide 2"])
    cache = CacheLLM(tmp_path / "cache")

    with pytest.raises(ErreurExtractionLLM):
        extraire_facture(client, cache, "texte", max_relances=1)

    assert len(client.appels) == 2  # 1 tentative initiale + 1 relance


def test_extraire_facture_utilise_le_cache_sur_appel_repete(tmp_path: Path):
    cache = CacheLLM(tmp_path / "cache")
    client1 = ClientScripte([json.dumps(FACTURE_VALIDE)])
    extraire_facture(client1, cache, "même texte")

    client2 = ClientScripte(["ne devrait jamais être appelé"])
    facture = extraire_facture(client2, cache, "même texte")

    assert facture.numero_facture == "FAC-2026-0001"
    assert len(client2.appels) == 0  # entièrement servi par le cache
