"""Analyse d'erreurs (T32, section « Protocole d'évaluation » du cahier des
charges) : classe chaque erreur d'extraction détectée, pour expliquer
l'écart FR/AR plutôt que seulement le mesurer.

Catégories (cf. docs/CAHIER_DES_CHARGES.md) :
  - `generation` : artefact connu du générateur de PDF synthétique (T06),
    pas une vraie erreur d'extraction — un champ textuel arabe en lecture
    directe, dont le texte source est déformé (glyphes présentatifs, cf.
    docs/CAHIER_DES_CHARGES.md, « Limitation connue du générateur »).
  - `ocr` : la valeur attendue n'apparaît même pas, approximativement, dans
    le texte source lu par OCR — l'erreur vient de la reconnaissance
    optique, pas du LLM.
  - `llm` : catégorie par défaut — le texte source semble contenir la bonne
    information, mais l'extraction s'est trompée.

Les catégories `normalisation` et `validation` du protocole d'évaluation
(valeur correcte mais mal convertie ; règle de comparaison elle-même trop
stricte) demandent un jugement humain sur le cas précis — ce module ne les
assigne pas automatiquement, mais fournit toutes les données brutes
(vérité, prédiction, texte source) nécessaires à une relecture rapide, et
les laisse alors reclasser `llm` → `normalisation`/`validation` à la main.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from eval.evaluation import CHAMPS_EVALUES, ResultatDocument, comparer_document

CHAMPS_TEXTUELS_ARABES_SENSIBLES = frozenset({"fournisseur_nom", "client_nom", "langue"})
LONGUEUR_MIN_RECHERCHE_OCR = 3


def _valeur_presente_dans_texte(valeur: str, texte: str) -> bool:
    """Recherche grossière (sous-chaîne, insensible à la casse) de `valeur`
    dans `texte`. Volontairement simple : sert à détecter une absence nette
    (signal fort d'erreur OCR), pas à juger une correspondance partielle."""
    valeur_nettoyee = valeur.strip().lower()
    if len(valeur_nettoyee) < LONGUEUR_MIN_RECHERCHE_OCR:
        return False
    return valeur_nettoyee in texte.lower()


def classer_erreur(resultat: ResultatDocument, champ: str) -> str:
    """Classe une erreur détectée sur `champ` pour `resultat` (cf. docstring
    du module pour les catégories et leurs critères)."""
    if (
        resultat.methode_lecture == "texte_direct"
        and resultat.langue in ("ar", "mixte")
        and champ in CHAMPS_TEXTUELS_ARABES_SENSIBLES
    ):
        return "generation"

    if resultat.methode_lecture == "ocr" and resultat.texte_source is not None:
        valeur_verite = resultat.verite.get(champ)
        if valeur_verite is not None and not _valeur_presente_dans_texte(str(valeur_verite), resultat.texte_source):
            return "ocr"

    return "llm"


@dataclass
class ErreurDetectee:
    identifiant: str
    langue: str
    methode_lecture: str
    champ: str
    categorie: str
    valeur_verite: Any
    valeur_prediction: Any


def detecter_erreurs(
    resultats: list[ResultatDocument], champs: list[str] | None = None
) -> list[ErreurDetectee]:
    """Parcourt tous les résultats évalués et retourne la liste des erreurs
    détectées (une entrée par couple document/champ incorrect), classées."""
    champs = champs if champs is not None else CHAMPS_EVALUES
    erreurs: list[ErreurDetectee] = []
    for resultat in resultats:
        comparaison = comparer_document(resultat.verite, resultat.prediction, champs)
        for champ, correct in comparaison.items():
            if correct:
                continue
            erreurs.append(
                ErreurDetectee(
                    identifiant=resultat.identifiant,
                    langue=resultat.langue,
                    methode_lecture=resultat.methode_lecture,
                    champ=champ,
                    categorie=classer_erreur(resultat, champ),
                    valeur_verite=resultat.verite.get(champ),
                    valeur_prediction=resultat.prediction.get(champ),
                )
            )
    return erreurs


def rapport_erreurs_par_categorie(erreurs: list[ErreurDetectee]) -> pd.Series:
    if not erreurs:
        return pd.Series(dtype=int)
    return pd.Series([e.categorie for e in erreurs]).value_counts()


def rapport_erreurs_par_categorie_et_langue(erreurs: list[ErreurDetectee]) -> pd.DataFrame:
    if not erreurs:
        return pd.DataFrame()
    df = pd.DataFrame([{"categorie": e.categorie, "langue": e.langue} for e in erreurs])
    return df.groupby(["categorie", "langue"]).size().unstack("langue", fill_value=0)


def ecrire_rapport_erreurs_csv(erreurs: list[ErreurDetectee], chemin: Path) -> None:
    """Exporte le détail des erreurs (une ligne par couple document/champ),
    pour relecture humaine et reclassement `llm` → `normalisation`/`validation`."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(
        [
            {
                "identifiant": e.identifiant,
                "langue": e.langue,
                "methode_lecture": e.methode_lecture,
                "champ": e.champ,
                "categorie": e.categorie,
                "valeur_verite": e.valeur_verite,
                "valeur_prediction": e.valeur_prediction,
            }
            for e in erreurs
        ]
    )
    df.to_csv(chemin, index=False)
