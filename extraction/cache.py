"""Cache des réponses LLM (T16), pour limiter la consommation des quotas
gratuits pendant l'évaluation (EF-18 du cahier des charges corrigé).

Choix de conception : la clé de cache est l'empreinte du **prompt complet**
envoyé au LLM, pas du texte source avec un numéro de version géré à la main.
Tout changement du gabarit de prompt (extraction/prompt.py, T17) modifie
donc mécaniquement le prompt final, change son empreinte, et invalide le
cache automatiquement — pas de version à incrémenter manuellement, pas de
risque d'oublier de le faire après une modification du prompt.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

DOSSIER_CACHE_PAR_DEFAUT = Path("data/cache/llm")


class CacheLLM:
    """Cache sur disque, un fichier texte par entrée (clé = empreinte
    SHA-256 du prompt). Suffisant au volume du projet (quelques centaines de
    documents) ; pas de dépendance supplémentaire (pas de SQLite dédié)."""

    def __init__(self, dossier: Path = DOSSIER_CACHE_PAR_DEFAUT):
        self.dossier = dossier

    def cle(self, prompt: str) -> str:
        return hashlib.sha256(prompt.encode("utf-8")).hexdigest()

    def _chemin(self, cle: str) -> Path:
        return self.dossier / f"{cle}.txt"

    def obtenir(self, prompt: str) -> str | None:
        chemin = self._chemin(self.cle(prompt))
        if chemin.exists():
            return chemin.read_text(encoding="utf-8")
        return None

    def enregistrer(self, prompt: str, reponse: str) -> None:
        self.dossier.mkdir(parents=True, exist_ok=True)
        self._chemin(self.cle(prompt)).write_text(reponse, encoding="utf-8")

    def supprimer(self, prompt: str) -> None:
        """Oublie la réponse d'un prompt (utile quand elle s'est révélée inexploitable :
        la garder rendrait toute nouvelle tentative inutile, elle rejouerait la même erreur)."""
        self._chemin(self.cle(prompt)).unlink(missing_ok=True)

    def taille(self) -> int:
        if not self.dossier.exists():
            return 0
        return sum(1 for _ in self.dossier.glob("*.txt"))

    def vider(self) -> None:
        if self.dossier.exists():
            for fichier in self.dossier.glob("*.txt"):
                fichier.unlink()


def generer_avec_cache(client, cache: CacheLLM, prompt: str) -> str:
    """Retourne la réponse en cache si elle existe, sinon appelle
    `client.generer(prompt)` et met le résultat en cache avant de le
    retourner. `client` typé en `ClientLLM` (import différé pour éviter un
    cycle extraction.client_llm <-> extraction.cache, les deux modules
    restant indépendants l'un de l'autre)."""
    reponse_en_cache = cache.obtenir(prompt)
    if reponse_en_cache is not None:
        return reponse_en_cache
    reponse = client.generer(prompt)
    cache.enregistrer(prompt, reponse)
    return reponse
