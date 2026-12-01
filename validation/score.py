"""Score de confiance par champ et drapeau de relecture (T22, EF-07, EF-08).

Barème défini dans docs/CAHIER_DES_CHARGES.md (« Logique du score de
confiance »). Deux des quatre pénalités du barème d'origine sont déjà
appliquées *en amont*, au niveau du contrat Pydantic plutôt qu'ici :

- « champ obligatoire absent » : un champ obligatoire manquant fait échouer
  la validation Pydantic (EF-06, relance), donc n'atteint jamais ce module
  — il n'existe pas de `Facture` à scorer dans ce cas, ce qui est un signal
  plus fort qu'une pénalité de score.
- « format non reconnu » : de même pour un format de matricule fiscal ou de
  taux de TVA invalide (rejeté et relancé par le schéma). Ce module
  l'applique cependant au cas résiduel d'un `fournisseur_matricule_fiscal`
  *absent* (`None`) — une entreprise tunisienne en a normalement un ; son
  absence est traitée comme un format non reconnu pour ce champ précis,
  sans faire échouer le reste du document (EF-08 : relecture par champ).

Ce module applique donc concrètement les deux pénalités qui ne peuvent se
calculer qu'après construction de l'objet : l'échec d'une règle arithmétique
(T21), répercuté sur les champs qu'elle met en cause, et une confiance OCR
moyenne faible, répercutée sur tous les champs (l'OCR affecte la lecture du
document entier, pas un champ en particulier).
"""

from __future__ import annotations

from extraction.schema import CHAMPS_EXTRACTION_LLM, Facture, ScoreConfiance
from validation.regles import CHAMPS_PAR_REGLE, ResultatRegle, executer_toutes_les_regles

PENALITE_CHAMP_ABSENT = 0.50  # appliquée en amont par Pydantic (EF-06), cf. docstring
PENALITE_REGLE_ARITHMETIQUE = 0.30
PENALITE_FORMAT_NON_RECONNU = 0.20
PENALITE_OCR_FAIBLE = 0.15
# Deux extractions indépendantes divergent sur ce champ (extraction/verification.py).
# Assez forte pour faire passer un champ parfait (1.0) sous le seuil de relecture.
PENALITE_DESACCORD = 0.40

SEUIL_CONFIANCE_OCR_FAIBLE = 0.70
SEUIL_RELECTURE = 0.80


def calculer_score_confiance(
    facture: Facture,
    resultats_regles: list[ResultatRegle] | None = None,
    confiance_ocr: float | None = None,
    champs_en_desaccord: set[str] | None = None,
) -> ScoreConfiance:
    """Calcule un score entre 0 et 1 pour chaque champ extrait par le LLM
    (`CHAMPS_EXTRACTION_LLM`), en partant de 1.0 et en appliquant les
    pénalités applicables (EF-07)."""
    resultats_regles = resultats_regles if resultats_regles is not None else executer_toutes_les_regles(facture)

    scores: dict[str, float] = dict.fromkeys(CHAMPS_EXTRACTION_LLM, 1.0)

    if facture.fournisseur_matricule_fiscal is None:
        scores["fournisseur_matricule_fiscal"] -= PENALITE_FORMAT_NON_RECONNU

    for resultat in resultats_regles:
        if resultat.reussie:
            continue
        for champ in CHAMPS_PAR_REGLE.get(resultat.identifiant, ()):
            scores[champ] -= PENALITE_REGLE_ARITHMETIQUE

    if confiance_ocr is not None and confiance_ocr < SEUIL_CONFIANCE_OCR_FAIBLE:
        for champ in scores:
            scores[champ] -= PENALITE_OCR_FAIBLE

    for champ in champs_en_desaccord or ():
        if champ in scores:
            scores[champ] -= PENALITE_DESACCORD

    scores = {champ: max(0.0, valeur) for champ, valeur in scores.items()}
    return ScoreConfiance(valeurs=scores)


def necessite_relecture(score: ScoreConfiance, seuil: float = SEUIL_RELECTURE) -> bool:
    """Vrai si au moins un champ passe sous le seuil de confiance (EF-08)."""
    return any(valeur < seuil for valeur in score.valeurs.values())
