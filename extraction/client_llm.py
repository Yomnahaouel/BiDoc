"""Client LLM abstrait, interchangeable entre Gemini et Groq (T15).

Les deux fournisseurs offrent une API gratuite sans carte bancaire (cf.
docs/CAHIER_DES_CHARGES.md, « Technologies retenues »). Le choix se fait par
la variable d'environnement `LLM_PROVIDER` (.env) ; le reste du pipeline
(extraction/extracteur.py, T18) ne dépend que de l'interface `ClientLLM`, pas
d'un fournisseur en particulier.

Aucun appel réseau réel n'est fait dans les tests de ce module : la
construction de la requête et l'analyse de la réponse sont testées via un
transport HTTP simulé (`httpx.MockTransport`), sans clé d'API.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

TIMEOUT_SECONDES_PAR_DEFAUT = 30.0

MODELE_GEMINI_PAR_DEFAUT = "gemini-2.0-flash"
MODELE_GROQ_PAR_DEFAUT = "openai/gpt-oss-120b"

# Certains modèles (ex. les modèles "raisonneurs" comme openai/gpt-oss-*)
# consomment une partie du budget de tokens de sortie en raisonnement caché
# avant de produire le JSON final : un budget par défaut trop bas tronque
# la réponse avant la fin du document JSON (erreur HTTP 400
# "json_validate_failed" constatée en pratique, T33). 4096 laisse de la
# marge pour une facture avec plusieurs lignes de détail.
MAX_TOKENS_SORTIE_PAR_DEFAUT = 4096


class ErreurLLM(Exception):
    """Erreur générique d'appel au LLM."""


class ErreurQuotaLLM(ErreurLLM):
    """Quota de l'offre gratuite dépassé (HTTP 429). `attente_secondes` : durée
    d'attente indiquée par le fournisseur (en-tête Retry-After), si elle l'est."""

    def __init__(self, message: str, attente_secondes: float | None = None):
        super().__init__(message)
        self.attente_secondes = attente_secondes


def _attente_indiquee(reponse: httpx.Response) -> float | None:
    try:
        return max(0.0, float(reponse.headers.get("retry-after", "")))
    except ValueError:
        return None


def _message_quota(fournisseur: str, attente: float | None) -> str:
    suite = f" Nouvel essai possible dans {attente:.0f} s." if attente is not None else ""
    return f"Quota {fournisseur} dépassé (HTTP 429).{suite}"


class ErreurReseauLLM(ErreurLLM):
    """Erreur réseau ou délai d'attente dépassé."""


class ErreurConfigurationLLM(ErreurLLM):
    """Clé d'API manquante ou fournisseur inconnu."""


class ClientLLM(ABC):
    """Interface commune : un fournisseur reçoit un prompt, retourne du texte
    brut (censé être du JSON — la validation est à la charge de l'appelant,
    cf. extraction/extracteur.py, T18)."""

    @abstractmethod
    def generer(self, prompt: str) -> str: ...


@dataclass
class ClientGemini(ClientLLM):
    """Appelle l'API Gemini (`generateContent`), en mode sortie JSON forcée."""

    cle_api: str
    modele: str = MODELE_GEMINI_PAR_DEFAUT
    timeout: float = TIMEOUT_SECONDES_PAR_DEFAUT
    max_tokens: int = MAX_TOKENS_SORTIE_PAR_DEFAUT
    client_http: httpx.Client | None = None

    def generer(self, prompt: str) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.modele}:generateContent"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": self.max_tokens},
        }
        client = self.client_http or httpx.Client(timeout=self.timeout)
        try:
            reponse = client.post(url, params={"key": self.cle_api}, json=payload)
        except httpx.TimeoutException as exc:
            raise ErreurReseauLLM(f"Délai d'attente dépassé (Gemini) : {exc}") from exc
        except httpx.RequestError as exc:
            raise ErreurReseauLLM(f"Erreur réseau (Gemini) : {exc}") from exc
        finally:
            if self.client_http is None:
                client.close()

        if reponse.status_code == 429:
            attente = _attente_indiquee(reponse)
            raise ErreurQuotaLLM(_message_quota("Gemini", attente), attente)
        if reponse.status_code >= 400:
            raise ErreurLLM(f"Erreur Gemini HTTP {reponse.status_code} : {reponse.text[:500]}")

        donnees = reponse.json()
        try:
            return donnees["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as exc:
            raise ErreurLLM(f"Réponse Gemini inattendue : {donnees!r}") from exc


@dataclass
class ClientGroq(ClientLLM):
    """Appelle l'API Groq (compatible OpenAI, `/chat/completions`), en mode
    sortie JSON forcée (`response_format: json_object`)."""

    cle_api: str
    modele: str = MODELE_GROQ_PAR_DEFAUT
    timeout: float = TIMEOUT_SECONDES_PAR_DEFAUT
    max_tokens: int = MAX_TOKENS_SORTIE_PAR_DEFAUT
    client_http: httpx.Client | None = None

    def generer(self, prompt: str) -> str:
        url = "https://api.groq.com/openai/v1/chat/completions"
        payload = {
            "model": self.modele,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "max_completion_tokens": self.max_tokens,
        }
        en_tete = {"Authorization": f"Bearer {self.cle_api}"}
        client = self.client_http or httpx.Client(timeout=self.timeout)
        try:
            reponse = client.post(url, headers=en_tete, json=payload)
        except httpx.TimeoutException as exc:
            raise ErreurReseauLLM(f"Délai d'attente dépassé (Groq) : {exc}") from exc
        except httpx.RequestError as exc:
            raise ErreurReseauLLM(f"Erreur réseau (Groq) : {exc}") from exc
        finally:
            if self.client_http is None:
                client.close()

        if reponse.status_code == 429:
            attente = _attente_indiquee(reponse)
            raise ErreurQuotaLLM(_message_quota("Groq", attente), attente)
        if reponse.status_code >= 400:
            raise ErreurLLM(f"Erreur Groq HTTP {reponse.status_code} : {reponse.text[:500]}")

        donnees = reponse.json()
        try:
            return donnees["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise ErreurLLM(f"Réponse Groq inattendue : {donnees!r}") from exc


def obtenir_client(fournisseur: str | None = None) -> ClientLLM:
    """Construit le client LLM à partir des variables d'environnement
    (`.env`) : `LLM_PROVIDER` (gemini ou groq), `GEMINI_API_KEY` /
    `GROQ_API_KEY`, et optionnellement `GEMINI_MODEL` / `GROQ_MODEL`.

    C'est le seul point du code qui choisit un fournisseur concret : changer
    de fournisseur se fait en modifiant `.env`, pas le code appelant.
    """
    fournisseur = (fournisseur or os.environ.get("LLM_PROVIDER", "gemini")).strip().lower()
    timeout = float(os.environ.get("LLM_TIMEOUT_SECONDS", TIMEOUT_SECONDES_PAR_DEFAUT))

    if fournisseur == "gemini":
        cle = os.environ.get("GEMINI_API_KEY")
        if not cle:
            raise ErreurConfigurationLLM("GEMINI_API_KEY manquante dans l'environnement (.env).")
        # `or` plutôt que `.get(clé, défaut)` : une variable d'environnement
        # définie mais vide (cas de docker-compose.yml, ${GEMINI_MODEL:-}
        # quand elle est absente du .env hôte) doit aussi retomber sur le
        # modèle par défaut, pas être prise comme un nom de modèle valide.
        return ClientGemini(cle_api=cle, modele=os.environ.get("GEMINI_MODEL") or MODELE_GEMINI_PAR_DEFAUT, timeout=timeout)

    if fournisseur == "groq":
        cle = os.environ.get("GROQ_API_KEY")
        if not cle:
            raise ErreurConfigurationLLM("GROQ_API_KEY manquante dans l'environnement (.env).")
        return ClientGroq(cle_api=cle, modele=os.environ.get("GROQ_MODEL") or MODELE_GROQ_PAR_DEFAUT, timeout=timeout)

    raise ErreurConfigurationLLM(f"Fournisseur LLM inconnu : {fournisseur!r} (attendu : gemini ou groq).")
