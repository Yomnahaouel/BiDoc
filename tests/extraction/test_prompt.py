"""Tests du prompt d'extraction (T17)."""

from extraction.prompt import construire_prompt, construire_prompt_relance
from extraction.schema import CHAMPS_EXTRACTION_LLM


def test_construire_prompt_contient_tous_les_champs_attendus():
    prompt = construire_prompt("un texte de facture quelconque")
    for champ in CHAMPS_EXTRACTION_LLM:
        assert champ in prompt


def test_construire_prompt_contient_le_texte_du_document():
    texte = "FACTURE FAC-2026-9999 texte unique de test"
    prompt = construire_prompt(texte)
    assert texte in prompt


def test_construire_prompt_contient_un_exemple_francais_et_arabe():
    prompt = construire_prompt("texte")
    assert "Atelier du Sahel" in prompt  # exemple FR
    assert "الصيدلية المركزية" in prompt  # exemple AR


def test_construire_prompt_demande_du_json_sans_texte_autour():
    prompt = construire_prompt("texte")
    assert "JSON" in prompt
    assert "markdown" in prompt.lower()


def test_construire_prompt_relance_contient_la_tentative_et_lerreur():
    prompt = construire_prompt_relance(
        texte_document="un texte",
        sortie_precedente='{"numero_facture": 123}',  # devrait être une chaîne
        erreur="numero_facture: Input should be a valid string",
    )
    assert '{"numero_facture": 123}' in prompt
    assert "Input should be a valid string" in prompt
    assert "corrige" in prompt.lower()


def test_construire_prompt_relance_contient_toujours_les_instructions_initiales():
    prompt = construire_prompt_relance("texte", "sortie invalide", "erreur X")
    for champ in CHAMPS_EXTRACTION_LLM:
        assert champ in prompt
