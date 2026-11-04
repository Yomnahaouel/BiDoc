"""Statistiques agrégées pour le tableau de bord de qualité (T31, EF-14).

« Taux de réussite » en production (sans vérité terrain disponible, à la
différence de eval/evaluation.py, T08, qui mesure une exactitude réelle sur
le jeu de données synthétique annoté) est défini comme la proportion
d'extractions dont la confiance est au moins égale au seuil de relecture —
le meilleur indicateur disponible sans intervention humaine systématique.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from storage.modeles import Champ, Document, StatutDocument
from validation.score import SEUIL_RELECTURE


@dataclass
class Statistiques:
    volume_total: int
    volume_par_statut: dict[str, int]
    volume_par_langue: dict[str, int]
    taux_relecture_par_langue: dict[str, float]
    confiance_moyenne_par_champ: dict[str, float]
    taux_reussite_par_champ: dict[str, float] = field(default_factory=dict)


def calculer_statistiques(session: Session, seuil: float = SEUIL_RELECTURE) -> Statistiques:
    """Calcule les agrégats du tableau de bord à partir de la base. Lit
    deux colonnes légères (Document, Champ) plutôt que les objets ORM
    complets — suffisant au volume de ce projet, sans requête par document."""
    lignes_documents = session.query(
        Document.statut, Document.langue, Document.necessite_relecture
    ).all()

    volume_par_statut: Counter[str] = Counter()
    volume_par_langue: Counter[str] = Counter()
    relectures_par_langue: Counter[str] = Counter()

    for statut, langue, necessite_relecture in lignes_documents:
        volume_par_statut[statut.value if hasattr(statut, "value") else statut] += 1
        if langue is not None:
            volume_par_langue[langue] += 1
            if necessite_relecture:
                relectures_par_langue[langue] += 1

    taux_relecture_par_langue = {
        langue: relectures_par_langue[langue] / volume_par_langue[langue] for langue in volume_par_langue
    }

    lignes_champs = (
        session.query(Champ.nom, Champ.confiance)
        .join(Document)
        .filter(Document.statut == StatutDocument.TERMINE, Champ.confiance.isnot(None))
        .all()
    )

    confiances_par_champ: dict[str, list[float]] = defaultdict(list)
    for nom, confiance in lignes_champs:
        confiances_par_champ[nom].append(confiance)

    confiance_moyenne_par_champ = {
        nom: sum(valeurs) / len(valeurs) for nom, valeurs in confiances_par_champ.items()
    }
    taux_reussite_par_champ = {
        nom: sum(1 for v in valeurs if v >= seuil) / len(valeurs)
        for nom, valeurs in confiances_par_champ.items()
    }

    return Statistiques(
        volume_total=len(lignes_documents),
        volume_par_statut=dict(volume_par_statut),
        volume_par_langue=dict(volume_par_langue),
        taux_relecture_par_langue=taux_relecture_par_langue,
        confiance_moyenne_par_champ=confiance_moyenne_par_champ,
        taux_reussite_par_champ=taux_reussite_par_champ,
    )
