"""Vérification croisée : deux extractions indépendantes, comparées champ par champ.

Pourquoi : le score de confiance d'origine (validation/score.py) ne voit que
les incohérences arithmétiques et la qualité de l'OCR. Il n'a aucun moyen de
juger si un champ *textuel* (nom du fournisseur, du client) est correct —
c'est pourtant là que se concentrent les erreurs (mesuré : au seuil 0,80, le
drapeau de relecture ne détectait que 12 % des erreurs réelles).

Principe : on interroge le LLM une seconde fois avec une formulation
différente. Un champ sur lequel les deux réponses divergent est un champ
incertain, quelle que soit sa nature — c'est le signal qui manquait pour les
champs textuels. Un champ sur lequel elles concordent n'est pas pour autant
garanti correct (les deux passes peuvent se tromper pareil), mais une
divergence est un signal fort qu'un humain doit regarder.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

from extraction.cache import CacheLLM
from extraction.client_llm import ClientLLM, ErreurLLM
from extraction.extracteur import ErreurExtractionLLM, extraire_facture
from extraction.schema import CHAMPS_EXTRACTION_LLM, Facture

TOLERANCE_MONTANT = Decimal("0.01")

CHAMPS_NUMERIQUES = frozenset({"sous_total_ht", "taux_tva", "montant_tva", "timbre_fiscal", "total_ttc"})


def _normaliser_texte(valeur: object) -> str:
    """Casse, accents, espaces et ponctuation ne comptent pas comme une
    divergence : « SARL Alpha » et « sarl  alpha. » désignent le même nom."""
    texte = unicodedata.normalize("NFKC", str(valeur)).casefold()
    texte = re.sub(r"[^\w]+", " ", texte)
    return texte.strip()


def _proches(a: object, b: object) -> bool:
    try:
        return abs(Decimal(str(a)) - Decimal(str(b))) <= TOLERANCE_MONTANT
    except (InvalidOperation, ValueError):
        return False


def _lignes_concordent(a: list[dict], b: list[dict]) -> bool:
    if len(a) != len(b):
        return False
    return all(
        _normaliser_texte(x["designation"]) == _normaliser_texte(y["designation"])
        and _proches(x["montant"], y["montant"])
        for x, y in zip(a, b, strict=True)
    )


def champs_en_desaccord(premiere: Facture, seconde: Facture) -> set[str]:
    """Noms des champs sur lesquels les deux extractions divergent."""
    a = premiere.model_dump(mode="json")
    b = seconde.model_dump(mode="json")
    desaccords: set[str] = set()
    for champ in CHAMPS_EXTRACTION_LLM:
        va, vb = a.get(champ), b.get(champ)
        if va is None and vb is None:
            continue
        if va is None or vb is None:
            desaccords.add(champ)
        elif champ == "lignes":
            if not _lignes_concordent(va, vb):
                desaccords.add(champ)
        elif champ in CHAMPS_NUMERIQUES:
            if not _proches(va, vb):
                desaccords.add(champ)
        elif _normaliser_texte(va) != _normaliser_texte(vb):
            desaccords.add(champ)
    return desaccords


def verifier_extraction(
    client: ClientLLM, cache: CacheLLM, texte_document: str, premiere: Facture
) -> set[str] | None:
    """Seconde extraction indépendante, comparée à `premiere`.

    Retourne l'ensemble des champs en désaccord, ou `None` si la vérification
    n'a pas pu avoir lieu (quota, erreur réseau, sortie invalide) : l'appelant
    ne doit alors appliquer *aucune* pénalité — une vérification manquante
    n'est pas une preuve d'erreur."""
    try:
        seconde = extraire_facture(client, cache, texte_document, verification=True)
    except (ErreurLLM, ErreurExtractionLLM):
        return None
    return champs_en_desaccord(premiere, seconde)
