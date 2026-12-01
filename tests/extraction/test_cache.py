"""Tests du cache des réponses LLM (T16)."""

from pathlib import Path

from extraction.cache import CacheLLM, generer_avec_cache


class ClientFactice:
    """Faux client LLM qui compte ses appels, pour vérifier que le cache
    évite bien les appels superflus (sans réseau, sans clé d'API)."""

    def __init__(self, reponse: str = '{"ok": true}'):
        self.reponse = reponse
        self.nombre_appels = 0

    def generer(self, prompt: str) -> str:
        self.nombre_appels += 1
        return self.reponse


def test_cle_est_deterministe_et_dependante_du_contenu():
    cache = CacheLLM(Path("ignoré"))
    assert cache.cle("prompt A") == cache.cle("prompt A")
    assert cache.cle("prompt A") != cache.cle("prompt B")


def test_obtenir_retourne_none_si_absent(tmp_path: Path):
    cache = CacheLLM(tmp_path / "cache")
    assert cache.obtenir("un prompt") is None


def test_enregistrer_puis_obtenir(tmp_path: Path):
    cache = CacheLLM(tmp_path / "cache")
    cache.enregistrer("un prompt", "une réponse")
    assert cache.obtenir("un prompt") == "une réponse"


def test_generer_avec_cache_premier_appel_interroge_le_client(tmp_path: Path):
    cache = CacheLLM(tmp_path / "cache")
    client = ClientFactice()

    resultat = generer_avec_cache(client, cache, "prompt")

    assert resultat == '{"ok": true}'
    assert client.nombre_appels == 1


def test_generer_avec_cache_second_appel_evite_le_client(tmp_path: Path):
    cache = CacheLLM(tmp_path / "cache")
    client = ClientFactice()

    generer_avec_cache(client, cache, "prompt")
    resultat = generer_avec_cache(client, cache, "prompt")

    assert resultat == '{"ok": true}'
    assert client.nombre_appels == 1  # pas de second appel réseau


def test_generer_avec_cache_prompts_differents_appellent_deux_fois(tmp_path: Path):
    cache = CacheLLM(tmp_path / "cache")
    client = ClientFactice()

    generer_avec_cache(client, cache, "prompt A")
    generer_avec_cache(client, cache, "prompt B")

    assert client.nombre_appels == 2


def test_un_changement_de_prompt_invalide_automatiquement_le_cache(tmp_path: Path):
    """Un changement du gabarit de prompt (T17) change le prompt final :
    la clé change donc automatiquement, sans version à gérer à la main."""
    cache = CacheLLM(tmp_path / "cache")
    client = ClientFactice()

    gabarit_v1 = "Extrait les champs de : texte source"
    gabarit_v2 = "Extrait soigneusement les champs de : texte source"  # prompt modifié

    generer_avec_cache(client, cache, gabarit_v1)
    generer_avec_cache(client, cache, gabarit_v2)

    assert client.nombre_appels == 2


def test_taille_et_vider(tmp_path: Path):
    cache = CacheLLM(tmp_path / "cache")
    assert cache.taille() == 0
    cache.enregistrer("a", "1")
    cache.enregistrer("b", "2")
    assert cache.taille() == 2
    cache.vider()
    assert cache.taille() == 0


def test_supprimer_oublie_la_reponse(tmp_path):
    cache = CacheLLM(tmp_path)
    cache.enregistrer("p", "r")
    cache.supprimer("p")
    assert cache.obtenir("p") is None
    cache.supprimer("p")  # idempotent
