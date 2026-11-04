"""Schéma d'extraction — le contrat du système (T04).

Ce module définit uniquement la structure et les règles de validation *par champ*
(format, type, non-vacuité). Les règles *croisées* entre champs (somme des lignes,
cohérence TVA/TTC/timbre) sont implémentées séparément dans `validation/` (T21),
car elles relèvent de la logique métier plutôt que du contrat de données.

Voir docs/CAHIER_DES_CHARGES.md, section « Schéma d'extraction ».
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import ClassVar

from pydantic import BaseModel, Field, field_validator

from extraction.normalisation import normaliser_chiffres, normaliser_date, normaliser_decimal

ANNEE_MIN_EMISSION = 2015

# Format tunisien : 7 chiffres, puis lettre de clé, puis catégorie (A/B/...),
# puis 3 chiffres d'établissement. Ex. : 1234567/A/M/000
RE_MATRICULE_FISCAL_TN = re.compile(r"^\d{7}/[A-Z]/[A-Z]/\d{3}$")

# `normaliser_chiffres` est ré-exporté ici depuis extraction.normalisation
# (T19) : conservé pour compatibilité, des tests et imports existants y
# faisant référence via `extraction.schema.normaliser_chiffres`.


class TypeDocument(str, Enum):
    FACTURE = "facture"
    DEVIS = "devis"
    RECU = "reçu"


class Langue(str, Enum):
    FR = "fr"
    AR = "ar"
    MIXTE = "mixte"


class Devise(str, Enum):
    TND = "TND"
    EUR = "EUR"
    USD = "USD"


class MethodeLecture(str, Enum):
    TEXTE_DIRECT = "texte_direct"
    OCR = "ocr"


# Taux de TVA tunisiens en vigueur, en pourcentage.
TAUX_TVA_AUTORISES: frozenset[Decimal] = frozenset(
    Decimal(t) for t in ("0", "7", "13", "19")
)

# Tolérance des règles arithmétiques, par devise (cf. CAHIER_DES_CHARGES.md).
TOLERANCE_PAR_DEVISE: dict[Devise, Decimal] = {
    Devise.TND: Decimal("0.001"),
    Devise.EUR: Decimal("0.01"),
    Devise.USD: Decimal("0.01"),
}

# Timbre fiscal tunisien standard (0 ou cette valeur).
TIMBRE_FISCAL_TN: Decimal = Decimal("1.000")


class LigneFacture(BaseModel):
    """Une ligne de détail de la facture."""

    designation: str = Field(min_length=1, max_length=200)
    quantite: Decimal = Field(gt=0)
    prix_unitaire: Decimal = Field(ge=0)
    montant: Decimal = Field(ge=0)


class ScoreConfiance(BaseModel):
    """Score de confiance par champ extrait (champ calculé, cf. EF-07/EF-08)."""

    # Clé = nom du champ du schéma Facture, valeur = score entre 0 et 1.
    valeurs: dict[str, float] = Field(default_factory=dict)

    @field_validator("valeurs")
    @classmethod
    def _bornes(cls, v: dict[str, float]) -> dict[str, float]:
        for champ, score in v.items():
            if not 0.0 <= score <= 1.0:
                raise ValueError(f"score hors bornes [0,1] pour le champ '{champ}': {score}")
        return v


class Facture(BaseModel):
    """Le schéma d'extraction complet d'une facture (contrat Pydantic).

    Les champs sans valeur par défaut sont obligatoires au sens du cahier des
    charges ; `client_nom`, `lignes`, `fournisseur_matricule_fiscal` et
    `timbre_fiscal` sont facultatifs.
    """

    model_config = {"extra": "forbid"}

    # --- Identification du document ---
    type_document: TypeDocument = Field(description="Nature du document : facture, devis ou reçu.")
    langue: Langue = Field(description="Langue dominante du document : fr, ar ou mixte.")

    # --- Fournisseur ---
    fournisseur_nom: str = Field(
        min_length=2, max_length=120, description="Raison sociale ou nom du fournisseur émetteur."
    )
    fournisseur_matricule_fiscal: str | None = Field(
        default=None,
        description="Matricule fiscal tunisien du fournisseur, format 1234567/A/M/000 (absent si non lisible).",
    )

    # --- Facture ---
    numero_facture: str = Field(min_length=1, description="Numéro ou référence du document.")
    date_emission: date = Field(description="Date d'émission, au format AAAA-MM-JJ.")
    client_nom: str | None = Field(default=None, description="Nom du client destinataire, si indiqué.")
    lignes: list[LigneFacture] = Field(
        default_factory=list,
        description="Lignes de détail (désignation, quantité, prix unitaire, montant), si présentes.",
    )

    # --- Montants ---
    sous_total_ht: Decimal = Field(ge=0, description="Montant hors taxes, avant TVA.")
    taux_tva: Decimal = Field(description="Taux de TVA appliqué, en pourcentage (0, 7, 13 ou 19).")
    montant_tva: Decimal = Field(ge=0, description="Montant de la TVA.")
    timbre_fiscal: Decimal | None = Field(
        default=None, description="Timbre fiscal tunisien, généralement 1.000 TND (absent si non applicable)."
    )
    total_ttc: Decimal = Field(ge=0, description="Montant total toutes taxes comprises.")
    devise: Devise = Field(description="Devise des montants : TND, EUR ou USD.")

    # --- Champs calculés par le système (non fournis par le LLM) ---
    confiance: ScoreConfiance = Field(default_factory=ScoreConfiance)
    necessite_relecture: bool = False
    regles_echouees: list[str] = Field(default_factory=list)
    duree_traitement_ms: int | None = Field(default=None, ge=0)
    methode_lecture: MethodeLecture | None = Field(default=None)

    # --- Champs calculés par le système, non attendus du LLM (T17, T18) ---
    CHAMPS_CALCULES: ClassVar[frozenset[str]] = frozenset(
        {"confiance", "necessite_relecture", "regles_echouees", "duree_traitement_ms", "methode_lecture"}
    )

    # --- Validateurs par champ (format uniquement ; pas de règles croisées) ---

    @field_validator("fournisseur_nom", "numero_facture", mode="before")
    @classmethod
    def _non_vide_apres_normalisation(cls, v: str) -> str:
        if isinstance(v, str):
            v = normaliser_chiffres(v).strip()
        return v

    @field_validator("fournisseur_matricule_fiscal")
    @classmethod
    def _valider_matricule_fiscal(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = normaliser_chiffres(v).strip().upper()
        if not RE_MATRICULE_FISCAL_TN.match(v):
            raise ValueError(
                f"matricule fiscal non conforme au format tunisien attendu "
                f"(ex. 1234567/A/M/000) : {v!r}"
            )
        return v

    @field_validator("date_emission", mode="before")
    @classmethod
    def _normaliser_date_emission(cls, v: object) -> object:
        """Accepte le format ISO comme le format tunisien JJ/MM/AAAA (EF-17),
        chiffres arabo-indiens compris (T19)."""
        if isinstance(v, str):
            return normaliser_date(v)
        return v

    @field_validator(
        "sous_total_ht", "taux_tva", "montant_tva", "timbre_fiscal", "total_ttc", mode="before"
    )
    @classmethod
    def _normaliser_valeur_decimale(cls, v: object) -> object:
        """Accepte le séparateur décimal par virgule et les chiffres
        arabo-indiens (EF-17, T19). `None` passe inchangé (champs optionnels)."""
        if v is None:
            return v
        if isinstance(v, (str, int, float, Decimal)):
            return normaliser_decimal(v)
        return v

    @field_validator("date_emission")
    @classmethod
    def _valider_plage_date(cls, v: date) -> date:
        if not (ANNEE_MIN_EMISSION <= v.year <= date.today().year):
            raise ValueError(
                f"date d'émission hors plage autorisée "
                f"({ANNEE_MIN_EMISSION}-{date.today().year}) : {v}"
            )
        return v

    @field_validator("taux_tva")
    @classmethod
    def _valider_taux_tva(cls, v: Decimal) -> Decimal:
        if v not in TAUX_TVA_AUTORISES:
            valeurs = ", ".join(str(t) for t in sorted(TAUX_TVA_AUTORISES))
            raise ValueError(f"taux de TVA non autorisé ({valeurs} attendus) : {v}")
        return v

    @field_validator("timbre_fiscal")
    @classmethod
    def _valider_timbre_fiscal(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return v
        if v not in (Decimal("0"), Decimal("0.000"), TIMBRE_FISCAL_TN):
            raise ValueError(f"timbre fiscal doit être 0 ou {TIMBRE_FISCAL_TN} : {v}")
        return v

    def tolerance(self) -> Decimal:
        """Tolérance arithmétique applicable, selon la devise de la facture."""
        return TOLERANCE_PAR_DEVISE[self.devise]


# Champs que le LLM doit produire (tous les champs du schéma, moins les
# champs calculés par le système). Dérivé dynamiquement de `Facture` plutôt
# que recopié à la main, pour qu'un ajout de champ au schéma (T04) se
# répercute automatiquement dans le prompt d'extraction (T17) et la boucle
# de validation (T18), sans modification à faire à deux endroits.
CHAMPS_EXTRACTION_LLM: tuple[str, ...] = tuple(
    nom for nom in Facture.model_fields if nom not in Facture.CHAMPS_CALCULES
)
