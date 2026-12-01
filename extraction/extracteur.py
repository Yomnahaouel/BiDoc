"""Boucle d'extraction : appel LLM, validation Pydantic, relance (T18, EF-06).

EF-06 : rejeter et relancer toute sortie du LLM non conforme au schéma.
Le cahier des charges fixe la limite à 2 relances maximum (docs/CAHIER_DES_CHARGES.md,
EF-18) ; au-delà, l'échec est définitif et remonté à l'appelant (T24, S4).
"""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from extraction.cache import CacheLLM, generer_avec_cache
from extraction.client_llm import ClientLLM
from extraction.prompt import construire_prompt, construire_prompt_relance
from extraction.schema import Facture

MAX_RELANCES_PAR_DEFAUT = 2

_RE_CLOTURE_MARKDOWN = re.compile(r"^```(?:json)?\s*\n?|\n?```\s*$", re.MULTILINE)


class ErreurJSONInvalide(ValueError):
    """La sortie du LLM n'est pas un JSON syntaxiquement valide."""


class ErreurExtractionLLM(Exception):
    """Échec définitif de l'extraction après épuisement des relances (EF-06)."""


def extraire_json(sortie: str) -> dict:
    """Parse la sortie du LLM en dict JSON, en tolérant un bloc de code
    markdown (```json ... ```) que le modèle ajoute parfois malgré la
    consigne de ne retourner que du JSON brut."""
    texte = _RE_CLOTURE_MARKDOWN.sub("", sortie.strip()).strip()
    try:
        return json.loads(texte)
    except json.JSONDecodeError as exc:
        raise ErreurJSONInvalide(f"JSON invalide : {exc}") from exc


def extraire_facture(
    client: ClientLLM,
    cache: CacheLLM,
    texte_document: str,
    max_relances: int = MAX_RELANCES_PAR_DEFAUT,
    verification: bool = False,
) -> Facture:
    """Extrait une `Facture` à partir du texte d'un document (T13), en
    interrogeant `client` (via `cache`) et en relançant jusqu'à
    `max_relances` fois si la sortie n'est pas conforme au schéma (EF-06).

    Lève `ErreurExtractionLLM` si, après toutes les tentatives, la sortie
    reste non conforme.
    """
    prompt_initial = construire_prompt(texte_document, verification=verification)
    derniere_sortie = ""
    derniere_erreur = ""

    for tentative in range(max_relances + 1):
        prompt_courant = (
            prompt_initial
            if tentative == 0
            else construire_prompt_relance(texte_document, derniere_sortie, derniere_erreur)
        )
        sortie = generer_avec_cache(client, cache, prompt_courant)
        derniere_sortie = sortie
        try:
            donnees = extraire_json(sortie)
            return Facture(**donnees)
        except (ErreurJSONInvalide, ValidationError) as exc:
            derniere_erreur = str(exc)
            cache.supprimer(prompt_courant)  # une sortie invalide ne doit pas être rejouée plus tard

    raise ErreurExtractionLLM(
        f"Échec de l'extraction après {max_relances} relance(s) (EF-06). "
        f"Dernière erreur : {derniere_erreur}"
    )
