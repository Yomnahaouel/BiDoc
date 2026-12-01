"""Calibration du seuil de relecture (T33, EF-08).

Mesure la précision et le rappel du drapeau de relecture — « ce champ est
sous le seuil de confiance » — par rapport à l'exactitude réelle (vérité
terrain). Un bon seuil maximise le rappel (peu d'erreurs manquées) sans
faire s'effondrer la précision (trop de champs corrects signalés à tort,
ce qui noierait le relecteur humain sous de faux positifs).
"""

from __future__ import annotations

import math

import pandas as pd

from eval.evaluation import CHAMPS_EVALUES, ResultatDocument, comparer_document

SEUILS_PAR_DEFAUT = (0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95)


def precision_rappel_seuil(
    resultats: list[ResultatDocument],
    seuil: float,
    champs: list[str] | None = None,
    source: str = "confiance",
) -> tuple[float, float]:
    """Précision et rappel du drapeau « confiance < seuil » pour détecter un
    champ réellement incorrect, sur l'ensemble des mesures disponibles
    (documents sans score de confiance ignorés). Retourne `nan` pour une
    précision ou un rappel sans dénominateur (aucun champ signalé, ou aucun
    champ réellement incorrect)."""
    champs = champs if champs is not None else CHAMPS_EVALUES
    vrais_positifs = faux_positifs = faux_negatifs = 0

    for resultat in resultats:
        confiances = getattr(resultat, source)
        if confiances is None:
            continue
        comparaison = comparer_document(resultat.verite, resultat.prediction, champs)
        for champ in champs:
            confiance = confiances.get(champ)
            if confiance is None:
                continue
            est_signale = confiance < seuil
            est_incorrect = not comparaison.get(champ, True)
            if est_signale and est_incorrect:
                vrais_positifs += 1
            elif est_signale and not est_incorrect:
                faux_positifs += 1
            elif not est_signale and est_incorrect:
                faux_negatifs += 1

    precision = vrais_positifs / (vrais_positifs + faux_positifs) if (vrais_positifs + faux_positifs) else math.nan
    rappel = vrais_positifs / (vrais_positifs + faux_negatifs) if (vrais_positifs + faux_negatifs) else math.nan
    return precision, rappel


def balayer_seuils(
    resultats: list[ResultatDocument],
    seuils: tuple[float, ...] = SEUILS_PAR_DEFAUT,
    champs: list[str] | None = None,
    source: str = "confiance",
) -> pd.DataFrame:
    """Précision, rappel et F1 pour chaque seuil candidat — une ligne par
    seuil, pour choisir celui qui convient le mieux au compromis souhaité."""
    lignes = []
    for seuil in seuils:
        precision, rappel = precision_rappel_seuil(resultats, seuil, champs, source)
        f1 = (
            2 * precision * rappel / (precision + rappel)
            if not (math.isnan(precision) or math.isnan(rappel)) and (precision + rappel) > 0
            else math.nan
        )
        lignes.append({"seuil": seuil, "precision": precision, "rappel": rappel, "f1": f1})
    return pd.DataFrame(lignes)


def meilleur_seuil(df: pd.DataFrame) -> float | None:
    """Le seuil qui maximise le F1, parmi ceux dont le F1 est calculable.
    Retourne `None` si aucun seuil n'a de F1 défini (pas assez de mesures)."""
    df_valide = df.dropna(subset=["f1"])
    if df_valide.empty:
        return None
    return float(df_valide.loc[df_valide["f1"].idxmax(), "seuil"])
