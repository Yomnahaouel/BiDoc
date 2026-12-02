"""Tests du client LLM abstrait (T15), sans appel réseau réel : un transport
HTTP simulé (`httpx.MockTransport`) remplace l'appel au fournisseur."""

import json

import httpx
import pytest

from extraction.client_llm import (
    ClientGemini,
    ClientGroq,
    ErreurConfigurationLLM,
    ErreurLLM,
    ErreurQuotaLLM,
    ErreurReseauLLM,
    obtenir_client,
)


def _client_avec_reponse(gestionnaire) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(gestionnaire))


def test_client_gemini_extrait_le_texte_de_la_reponse():
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        assert requete.url.params["key"] == "cle-test"
        corps = json.loads(requete.content)
        assert corps["generationConfig"]["responseMimeType"] == "application/json"
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]})

    client = ClientGemini(cle_api="cle-test", client_http=_client_avec_reponse(gestionnaire))
    assert client.generer("un prompt") == '{"ok": true}'


def test_client_groq_extrait_le_texte_de_la_reponse():
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        assert requete.headers["authorization"] == "Bearer cle-test"
        corps = json.loads(requete.content)
        assert corps["response_format"] == {"type": "json_object"}
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    client = ClientGroq(cle_api="cle-test", client_http=_client_avec_reponse(gestionnaire))
    assert client.generer("un prompt") == '{"ok": true}'


def test_client_leve_erreur_quota_sur_429():
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "quota"})

    client = ClientGemini(cle_api="x", client_http=_client_avec_reponse(gestionnaire))
    with pytest.raises(ErreurQuotaLLM):
        client.generer("prompt")


def test_client_leve_erreur_generique_sur_400():
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="requête invalide")

    client = ClientGroq(cle_api="x", client_http=_client_avec_reponse(gestionnaire))
    with pytest.raises(ErreurLLM):
        client.generer("prompt")


def test_client_leve_erreur_reseau_sur_timeout():
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("trop long", request=requete)

    client = ClientGemini(cle_api="x", client_http=_client_avec_reponse(gestionnaire))
    with pytest.raises(ErreurReseauLLM):
        client.generer("prompt")


def test_client_leve_erreur_sur_reponse_inattendue():
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"surprise": "pas le bon format"})

    client = ClientGemini(cle_api="x", client_http=_client_avec_reponse(gestionnaire))
    with pytest.raises(ErreurLLM):
        client.generer("prompt")


def test_obtenir_client_gemini_sans_cle_leve_une_erreur(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    with pytest.raises(ErreurConfigurationLLM):
        obtenir_client()


def test_obtenir_client_fournisseur_inconnu_leve_une_erreur(monkeypatch):
    with pytest.raises(ErreurConfigurationLLM):
        obtenir_client("openai")


def test_obtenir_client_gemini_avec_cle(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "cle-test")
    client = obtenir_client()
    assert isinstance(client, ClientGemini)
    assert client.cle_api == "cle-test"


def test_obtenir_client_modele_vide_retombe_sur_le_defaut(monkeypatch):
    """Variable d'environnement définie mais vide (docker-compose.yml,
    ${GEMINI_MODEL:-} quand absente du .env hôte) : doit retomber sur le
    modèle par défaut, pas être prise comme un nom de modèle valide."""
    from extraction.client_llm import MODELE_GEMINI_PAR_DEFAUT

    monkeypatch.setenv("GEMINI_API_KEY", "cle-test")
    monkeypatch.setenv("GEMINI_MODEL", "")
    client = obtenir_client("gemini")
    assert client.modele == MODELE_GEMINI_PAR_DEFAUT


def test_obtenir_client_groq_avec_cle(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "cle-test")
    client = obtenir_client("groq")
    assert isinstance(client, ClientGroq)


def test_quota_groq_retient_l_attente_indiquee_par_le_fournisseur():
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "12"}, json={"error": "quota"})

    client = ClientGroq(cle_api="x", client_http=_client_avec_reponse(gestionnaire))
    with pytest.raises(ErreurQuotaLLM) as erreur:
        client.generer("prompt")
    assert erreur.value.attente_secondes == 12
    assert "dans 12 s" in str(erreur.value)


def test_quota_sans_en_tete_retry_after():
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "quota"})

    client = ClientGroq(cle_api="x", client_http=_client_avec_reponse(gestionnaire))
    with pytest.raises(ErreurQuotaLLM) as erreur:
        client.generer("prompt")
    assert erreur.value.attente_secondes is None
