"""Tests de la vérification croisée (deux extractions indépendantes)."""

import json
from decimal import Decimal

from extraction.cache import CacheLLM
from extraction.client_llm import ErreurQuotaLLM
from extraction.prompt import construire_prompt
from extraction.schema import Devise, Facture, Langue, LigneFacture, TypeDocument
from extraction.verification import champs_en_desaccord, verifier_extraction
from validation.score import (
    PENALITE_DESACCORD,
    SEUIL_RELECTURE,
    calculer_score_confiance,
    necessite_relecture,
)


def _facture(**overrides) -> Facture:
    base = dict(
        type_document=TypeDocument.FACTURE, langue=Langue.FR, fournisseur_nom="Société Alpha SARL",
        numero_facture="FAC-1", date_emission="2026-01-15", client_nom="Client X",
        lignes=[LigneFacture(designation="Ciment", quantite=Decimal("2"), prix_unitaire=Decimal("50"), montant=Decimal("100"))],
        sous_total_ht=Decimal("100"), taux_tva=Decimal("19"), montant_tva=Decimal("19"),
        timbre_fiscal=Decimal("1"), total_ttc=Decimal("120"), devise=Devise.TND,
    )
    base.update(overrides)
    return Facture(**base)


def test_extractions_identiques_aucun_desaccord():
    assert champs_en_desaccord(_facture(), _facture()) == set()


def test_difference_de_casse_et_ponctuation_nest_pas_un_desaccord():
    a = _facture(fournisseur_nom="Société Alpha SARL")
    b = _facture(fournisseur_nom="  société  alpha, sarl. ")
    assert champs_en_desaccord(a, b) == set()


def test_nom_different_est_un_desaccord():
    a = _facture(fournisseur_nom="Société Alpha SARL")
    b = _facture(fournisseur_nom="Société Alpha et Fils SARL")
    assert champs_en_desaccord(a, b) == {"fournisseur_nom"}


def test_montant_different_est_un_desaccord_mais_pas_un_ecart_darrondi():
    assert champs_en_desaccord(_facture(), _facture(total_ttc=Decimal("120.005"))) == set()
    assert "total_ttc" in champs_en_desaccord(_facture(), _facture(total_ttc=Decimal("125")))


def test_champ_present_dun_cote_seulement_est_un_desaccord():
    assert champs_en_desaccord(_facture(client_nom="Client X"), _facture(client_nom=None)) == {"client_nom"}


def test_lignes_differentes_sont_un_desaccord():
    autres = [LigneFacture(designation="Sable", quantite=Decimal("2"), prix_unitaire=Decimal("50"), montant=Decimal("100"))]
    assert champs_en_desaccord(_facture(), _facture(lignes=autres)) == {"lignes"}
    assert champs_en_desaccord(_facture(), _facture(lignes=[])) == {"lignes"}


def test_le_prompt_de_verification_differe_du_prompt_normal():
    # Condition pour que le cache ne rende pas simplement la première réponse.
    assert construire_prompt("texte") != construire_prompt("texte", verification=True)
    assert "texte" in construire_prompt("texte", verification=True)


class _Client:
    def __init__(self, facture: Facture | None = None, erreur: Exception | None = None):
        self.facture, self.erreur, self.appels = facture, erreur, 0

    def generer(self, prompt: str) -> str:
        self.appels += 1
        if self.erreur:
            raise self.erreur
        return json.dumps(self.facture.model_dump(mode="json"), default=str)


def test_verifier_extraction_retourne_les_desaccords(tmp_path):
    client = _Client(_facture(fournisseur_nom="Autre Nom"))
    assert verifier_extraction(client, CacheLLM(tmp_path), "texte", _facture()) == {"fournisseur_nom"}


def test_verifier_extraction_indisponible_retourne_none(tmp_path):
    client = _Client(erreur=ErreurQuotaLLM("quota"))
    assert verifier_extraction(client, CacheLLM(tmp_path), "texte", _facture()) is None


def test_un_desaccord_fait_passer_un_champ_parfait_sous_le_seuil():
    score = calculer_score_confiance(_facture(), champs_en_desaccord={"fournisseur_nom"})
    assert score.valeurs["fournisseur_nom"] == 1.0 - PENALITE_DESACCORD
    assert score.valeurs["fournisseur_nom"] < SEUIL_RELECTURE
    assert score.valeurs["numero_facture"] == 1.0
    assert necessite_relecture(score) is True


def test_sans_desaccord_le_score_nest_pas_modifie():
    assert calculer_score_confiance(_facture(), champs_en_desaccord=set()).valeurs == calculer_score_confiance(_facture()).valeurs
