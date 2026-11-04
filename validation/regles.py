"""Règles de validation métier croisées (T21, EF-07).

Les règles de *format par champ* (matricule fiscal tunisien, taux de TVA
autorisé, plage de date plausible) sont déjà appliquées par le schéma
Pydantic lui-même (extraction/schema.py, T04) : une sortie LLM qui les viole
est rejetée et relancée (EF-06) avant même qu'un objet `Facture` existe,
donc avant d'atteindre ce module.

Ce module couvre les règles qui ne peuvent se vérifier qu'une fois tous les
champs réunis — la cohérence arithmétique entre `sous_total_ht`,
`montant_tva` et `total_ttc` — et qui, elles, doivent produire un résultat
*souple* : une facture bien typée mais arithmétiquement incohérente reste un
objet `Facture` valide, simplement marqué pour relecture (EF-08), plutôt que
rejetée. C'est le mécanisme de contrôle le plus fiable du système : il
détecte une erreur d'extraction sans intervention humaine (cf.
docs/CAHIER_DES_CHARGES.md, « Logique du score de confiance »).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from extraction.schema import Facture

RG_SOMME_LIGNES = "somme_lignes_ht"
RG_COHERENCE_TVA = "coherence_tva"
RG_COHERENCE_TTC = "coherence_ttc"

# Association règle -> champs qu'elle met en cause (utilisée par T22 pour
# répercuter la pénalité sur le score de confiance des bons champs).
CHAMPS_PAR_REGLE: dict[str, tuple[str, ...]] = {
    RG_SOMME_LIGNES: ("sous_total_ht",),
    RG_COHERENCE_TVA: ("montant_tva", "taux_tva"),
    RG_COHERENCE_TTC: ("total_ttc",),
}


@dataclass
class ResultatRegle:
    identifiant: str
    description: str
    reussie: bool


def verifier_somme_lignes(facture: Facture) -> ResultatRegle:
    """`sous_total_ht` doit être égal à la somme des montants de lignes, si
    des lignes sont présentes. Sans ligne, la règle est jugée non
    applicable (donc réussie) — rien à contredire."""
    if not facture.lignes:
        return ResultatRegle(RG_SOMME_LIGNES, "sous_total_ht = somme des lignes (non applicable)", True)
    attendu = sum((ligne.montant for ligne in facture.lignes), Decimal("0"))
    reussie = abs(facture.sous_total_ht - attendu) <= facture.tolerance()
    return ResultatRegle(RG_SOMME_LIGNES, "sous_total_ht = somme des lignes", reussie)


def verifier_coherence_tva(facture: Facture) -> ResultatRegle:
    """`montant_tva` doit être égal à `sous_total_ht` × `taux_tva` / 100."""
    attendu = facture.sous_total_ht * facture.taux_tva / Decimal("100")
    reussie = abs(facture.montant_tva - attendu) <= facture.tolerance()
    return ResultatRegle(RG_COHERENCE_TVA, "montant_tva = sous_total_ht × taux_tva", reussie)


def verifier_coherence_ttc(facture: Facture) -> ResultatRegle:
    """`total_ttc` doit être égal à `sous_total_ht` + `montant_tva` +
    `timbre_fiscal` (0 si absent)."""
    attendu = facture.sous_total_ht + facture.montant_tva + (facture.timbre_fiscal or Decimal("0"))
    reussie = abs(facture.total_ttc - attendu) <= facture.tolerance()
    return ResultatRegle(RG_COHERENCE_TTC, "total_ttc = sous_total_ht + montant_tva + timbre_fiscal", reussie)


def executer_toutes_les_regles(facture: Facture) -> list[ResultatRegle]:
    return [
        verifier_somme_lignes(facture),
        verifier_coherence_tva(facture),
        verifier_coherence_ttc(facture),
    ]


def regles_echouees(facture: Facture) -> list[str]:
    """Identifiants des règles non satisfaites — alimente le champ calculé
    `Facture.regles_echouees` (EF-09)."""
    return [r.identifiant for r in executer_toutes_les_regles(facture) if not r.reussie]
