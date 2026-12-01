"""Script d'évaluation : exactitude par champ, par langue et par méthode de
lecture (T08), conformément au protocole d'évaluation du cahier des charges.

Ce module ne dépend d'aucune étape du pipeline d'extraction : il compare deux
dictionnaires (vérité terrain, prédiction) champ par champ. Il peut donc être
testé et utilisé dès S1, avant que l'OCR (S2) ou le LLM (S3) n'existent, et
sera réutilisé tel quel pour l'évaluation de bout en bout en S3 et S5.

Les deux dictionnaires sont attendus au format JSON de `Facture.model_dump
(mode="json")` : les décimaux sont des chaînes, les dates des chaînes
AAAA-MM-JJ. La comparaison numérique reconvertit en Decimal avant de
comparer, pour rester robuste à de petits écarts d'arrondi.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

# Champs comparés pour l'exactitude (on exclut les champs calculés par le
# système lui-même — confiance, necessite_relecture, etc. — qui ne sont pas
# des champs « extraits » au sens de l'objectif de mesure, et `lignes`, une
# structure composite traitée séparément si besoin).
CHAMPS_NUMERIQUES = frozenset(
    {"sous_total_ht", "montant_tva", "total_ttc", "taux_tva", "timbre_fiscal"}
)
CHAMPS_TEXTE = frozenset(
    {"fournisseur_nom", "numero_facture", "client_nom", "fournisseur_matricule_fiscal"}
)
CHAMPS_ENUM = frozenset({"type_document", "langue", "devise"})
CHAMPS_DATE = frozenset({"date_emission"})

CHAMPS_EVALUES = sorted(CHAMPS_NUMERIQUES | CHAMPS_TEXTE | CHAMPS_ENUM | CHAMPS_DATE)

TOLERANCE_NUMERIQUE_PAR_DEFAUT = Decimal("0.02")


def _egal_numerique(a, b, tolerance: Decimal = TOLERANCE_NUMERIQUE_PAR_DEFAUT) -> bool:
    try:
        return abs(Decimal(str(a)) - Decimal(str(b))) <= tolerance
    except (InvalidOperation, TypeError, ValueError):
        return False


def _egal_texte(a, b) -> bool:
    if a is None or b is None:
        return a == b
    return str(a).strip() == str(b).strip()


def comparer_champ(nom_champ: str, valeur_verite, valeur_prediction) -> bool:
    """Compare une valeur de vérité terrain à une valeur prédite pour un
    champ donné, avec la règle d'égalité adaptée à son type."""
    if valeur_verite is None and valeur_prediction is None:
        return True
    if nom_champ in CHAMPS_NUMERIQUES:
        if valeur_verite is None or valeur_prediction is None:
            return valeur_verite == valeur_prediction
        return _egal_numerique(valeur_verite, valeur_prediction)
    return _egal_texte(valeur_verite, valeur_prediction)


def comparer_document(verite: dict, prediction: dict, champs: list[str] | None = None) -> dict[str, bool]:
    """Compare un document prédit à sa vérité terrain, champ par champ."""
    champs = champs if champs is not None else CHAMPS_EVALUES
    return {champ: comparer_champ(champ, verite.get(champ), prediction.get(champ)) for champ in champs}


@dataclass
class ResultatDocument:
    """Un document évalué : son identifiant, ses métadonnées d'évaluation
    (langue, méthode de lecture) et ses deux versions (vérité, prédiction).

    `texte_source` (optionnel) : le texte lu par le pipeline (T13), avant
    extraction LLM — non nécessaire au calcul de l'exactitude (T08), mais
    utilisé par l'analyse d'erreurs (T32, eval/analyse_erreurs.py) pour
    distinguer une erreur d'OCR d'une erreur d'extraction sémantique.

    `confiance` (optionnel) : le score de confiance par champ calculé par
    validation/score.py (T22), pour calibrer le seuil de relecture (T33,
    eval/calibration_seuil.py) en le comparant à l'exactitude réelle."""

    identifiant: str
    langue: str
    methode_lecture: str
    verite: dict
    prediction: dict
    texte_source: str | None = None
    confiance: dict[str, float] | None = None
    # Même chose, avec la vérification croisée (seconde extraction) en plus :
    # permet de comparer, sur les mêmes prédictions, le score avant et après.
    confiance_verifiee: dict[str, float] | None = None


def evaluer(resultats: list[ResultatDocument], champs: list[str] | None = None) -> pd.DataFrame:
    """Construit un DataFrame long : une ligne par (document, champ), avec
    une colonne booléenne `correct`. Base de tous les rapports ci-dessous."""
    champs = champs if champs is not None else CHAMPS_EVALUES
    lignes = []
    for resultat in resultats:
        comparaison = comparer_document(resultat.verite, resultat.prediction, champs)
        for champ, correct in comparaison.items():
            lignes.append(
                {
                    "identifiant": resultat.identifiant,
                    "langue": resultat.langue,
                    "methode_lecture": resultat.methode_lecture,
                    "champ": champ,
                    "correct": correct,
                }
            )
    return pd.DataFrame(lignes, columns=["identifiant", "langue", "methode_lecture", "champ", "correct"])


def exactitude_globale(df: pd.DataFrame) -> float:
    if df.empty:
        return float("nan")
    return float(df["correct"].mean())


def rapport_par_champ(df: pd.DataFrame) -> pd.Series:
    """Exactitude par champ, toutes langues et méthodes confondues."""
    return df.groupby("champ")["correct"].mean().sort_values()


def rapport_par_langue(df: pd.DataFrame) -> pd.Series:
    """Exactitude par langue — répond directement à l'objectif de mesure
    (écart de performance entre le français et l'arabe)."""
    return df.groupby("langue")["correct"].mean()


def rapport_par_langue_et_methode(df: pd.DataFrame) -> pd.DataFrame:
    """Exactitude croisée langue × méthode de lecture (texte_direct / ocr),
    pour distinguer l'écart imputable à l'OCR de l'écart imputable au LLM."""
    return df.groupby(["langue", "methode_lecture"])["correct"].mean().unstack("methode_lecture")


def rapport_par_champ_et_langue(df: pd.DataFrame) -> pd.DataFrame:
    """Exactitude croisée champ × langue, pour l'analyse d'erreurs : identifie
    quels champs précis souffrent le plus en arabe."""
    return df.groupby(["champ", "langue"])["correct"].mean().unstack("langue")


def ecrire_rapport_csv(df: pd.DataFrame, chemin: Path) -> None:
    """Écrit le détail champ × langue × méthode en CSV, pour archivage et
    reprise dans le rapport de stage."""
    detail = df.groupby(["champ", "langue", "methode_lecture"])["correct"].mean().reset_index()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    detail.to_csv(chemin, index=False)


def imprimer_rapport_console(df: pd.DataFrame) -> str:
    """Formate un résumé lisible en console (et retourne le texte, pour les
    tests). Trois tableaux : exactitude globale, par langue, par champ."""
    morceaux = [
        f"Exactitude globale : {exactitude_globale(df):.1%} ({len(df)} mesures)",
        "",
        "Par langue :",
        rapport_par_langue(df).apply(lambda v: f"{v:.1%}").to_string(),
        "",
        "Par langue et méthode de lecture :",
        rapport_par_langue_et_methode(df).map(lambda v: f"{v:.1%}" if pd.notna(v) else "—").to_string(),
        "",
        "Par champ (du plus faible au plus fort) :",
        rapport_par_champ(df).apply(lambda v: f"{v:.1%}").to_string(),
    ]
    return "\n".join(morceaux)
