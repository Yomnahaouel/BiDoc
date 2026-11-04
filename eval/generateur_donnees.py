"""Générateur de données métier aléatoires pour les factures synthétiques (T05).

Produit des objets `Facture` valides (schéma de extraction/schema.py), en français,
en arabe ou mixtes, à partir de pools de données curatées (noms d'entreprises,
désignations d'articles) représentatifs du contexte tunisien décrit dans le cahier
des charges. On évite une bibliothèque de données factices générique (type Faker)
pour garder le contrôle sur le réalisme local (matricule fiscal, devise, timbre).
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from extraction.schema import (
    TIMBRE_FISCAL_TN,
    Devise,
    Facture,
    Langue,
    LigneFacture,
    TypeDocument,
)

# --- Pools de données : fournisseurs ---

FOURNISSEURS_FR = [
    "Manufacture Tunisienne de Textile SARL",
    "Société Générale de Négoce SA",
    "Ateliers du Sahel SARL",
    "Comptoir National des Matériaux SARL",
    "Établissements Ben Salah & Fils",
    "Société Industrielle de l'Emballage SA",
    "Groupe Technique du Bâtiment SARL",
    "Distribution Alimentaire du Centre SARL",
    "Papeterie Moderne de Tunis SARL",
    "Société des Boissons du Nord SA",
]

FOURNISSEURS_AR = [
    "شركة النسيج التونسية ذ.م.م",
    "الشركة العامة للتجارة",
    "ورشات الساحل ذ.م.م",
    "المكتب الوطني للمواد ذ.م.م",
    "مؤسسات بن صالح وأبنائه",
    "الشركة الصناعية للتعليب",
    "المجموعة التقنية للبناء ذ.م.م",
    "شركة التوزيع الغذائي للوسط ذ.م.م",
    "المطبعة الحديثة بتونس ذ.م.م",
    "شركة مشروبات الشمال",
]

CLIENTS_FR = [
    "Karim Bouaziz",
    "Société Hôtelière de Hammamet SARL",
    "Restaurant Le Carthage",
    "Mounir Trabelsi",
    "Épicerie Fine du Lac",
    "Garage Automobile Sousse SARL",
    "Pharmacie Centrale",
    "École Privée El Amal",
]

CLIENTS_AR = [
    "كريم البوعزيزي",
    "الشركة الفندقية بالحمامات ذ.م.م",
    "مطعم قرطاج",
    "منير الطرابلسي",
    "بقالة البحيرة",
    "كراج السيارات بسوسة ذ.م.م",
    "الصيدلية المركزية",
    "مدرسة الأمل الخاصة",
]

# --- Pools de données : lignes de facture (désignation, prix unitaire indicatif) ---

ARTICLES_FR = [
    ("Carton d'emballage", Decimal("3.500")),
    ("Panneau de bois contreplaqué", Decimal("45.000")),
    ("Sac de ciment 50kg", Decimal("12.000")),
    ("Rouleau de tissu coton", Decimal("28.000")),
    ("Pack de bouteilles d'eau", Decimal("4.200")),
    ("Caisse de légumes frais", Decimal("15.000")),
    ("Prestation de maintenance informatique", Decimal("120.000")),
    ("Service de transport de marchandises", Decimal("80.000")),
    ("Cartouche d'encre pour imprimante", Decimal("35.000")),
    ("Ramette de papier A4", Decimal("8.500")),
]

ARTICLES_AR = [
    ("كرتونة تعبيء", Decimal("3.500")),
    ("لوح خشب رقائقي", Decimal("45.000")),
    ("كيس إسمنت 50 كغ", Decimal("12.000")),
    ("لفة نسيج قطني", Decimal("28.000")),
    ("علبة قناني ماء", Decimal("4.200")),
    ("صندوق خضر طرية", Decimal("15.000")),
    ("خدمة صيانة معلوماتية", Decimal("120.000")),
    ("خدمة نقل بضائع", Decimal("80.000")),
    ("خرطوشة حبر لطابعة", Decimal("35.000")),
    ("رزمة ورق A4", Decimal("8.500")),
]

# Catégories valides pour la 3e position du matricule fiscal tunisien (simplifié).
_CATEGORIES_MATRICULE = ["A", "P", "N", "D"]

# Décimales attendues par devise (cf. CAHIER_DES_CHARGES.md).
_DECIMALES_PAR_DEVISE = {
    Devise.TND: Decimal("0.001"),
    Devise.EUR: Decimal("0.01"),
    Devise.USD: Decimal("0.01"),
}

DATE_MIN_GENERATION = date(2022, 1, 1)


def generer_matricule_fiscal(rng: random.Random) -> str:
    """Génère un matricule fiscal tunisien syntaxiquement valide (format
    1234567/A/M/000), conforme à RE_MATRICULE_FISCAL_TN."""
    chiffres = f"{rng.randint(0, 9_999_999):07d}"
    cle = rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    categorie = rng.choice(_CATEGORIES_MATRICULE)
    etablissement = f"{rng.randint(0, 999):03d}"
    return f"{chiffres}/{cle}/{categorie}/{etablissement}"


def _arrondir(valeur: Decimal, devise: Devise) -> Decimal:
    pas = _DECIMALES_PAR_DEVISE[devise]
    return valeur.quantize(pas, rounding=ROUND_HALF_UP)


def _generer_lignes(rng: random.Random, pool: list[tuple[str, Decimal]], devise: Devise) -> list[LigneFacture]:
    n = rng.randint(1, 5)
    choix = rng.sample(pool, k=min(n, len(pool)))
    lignes = []
    for designation, prix_indicatif in choix:
        quantite = Decimal(rng.randint(1, 20))
        # légère variation autour du prix indicatif pour la diversité
        variation = Decimal(rng.uniform(0.85, 1.15)).quantize(Decimal("0.01"))
        prix_unitaire = _arrondir(prix_indicatif * variation, devise)
        montant = _arrondir(prix_unitaire * quantite, devise)
        lignes.append(
            LigneFacture(
                designation=designation,
                quantite=quantite,
                prix_unitaire=prix_unitaire,
                montant=montant,
            )
        )
    return lignes


def generer_facture(
    langue: Langue,
    type_document: TypeDocument = TypeDocument.FACTURE,
    rng: random.Random | None = None,
    numero_sequence: int = 1,
) -> Facture:
    """Génère une facture synthétique valide dans la langue demandée.

    Pour `Langue.MIXTE`, le fournisseur et le client sont tirés d'une langue et les
    lignes de l'autre, afin de représenter un document bilingue réaliste (en-tête
    dans une langue, détail des articles dans l'autre).
    """
    rng = rng or random.Random()

    if langue == Langue.FR:
        pool_fournisseur, pool_client, pool_articles = FOURNISSEURS_FR, CLIENTS_FR, ARTICLES_FR
    elif langue == Langue.AR:
        pool_fournisseur, pool_client, pool_articles = FOURNISSEURS_AR, CLIENTS_AR, ARTICLES_AR
    else:  # MIXTE
        if rng.random() < 0.5:
            pool_fournisseur, pool_client = FOURNISSEURS_AR, CLIENTS_AR
            pool_articles = ARTICLES_FR
        else:
            pool_fournisseur, pool_client = FOURNISSEURS_FR, CLIENTS_FR
            pool_articles = ARTICLES_AR

    devise = rng.choices(
        [Devise.TND, Devise.EUR, Devise.USD], weights=[0.85, 0.10, 0.05], k=1
    )[0]

    lignes = _generer_lignes(rng, pool_articles, devise)
    sous_total_ht = _arrondir(sum((ligne.montant for ligne in lignes), Decimal("0")), devise)

    taux_tva = rng.choice([Decimal("0"), Decimal("7"), Decimal("13"), Decimal("19")])
    montant_tva = _arrondir(sous_total_ht * taux_tva / Decimal("100"), devise)

    timbre_fiscal = None
    if type_document == TypeDocument.FACTURE and devise == Devise.TND:
        timbre_fiscal = TIMBRE_FISCAL_TN

    total_ttc = _arrondir(sous_total_ht + montant_tva + (timbre_fiscal or Decimal("0")), devise)

    jours_ecart = (date.today() - DATE_MIN_GENERATION).days
    date_emission = DATE_MIN_GENERATION + timedelta(days=rng.randint(0, max(jours_ecart, 0)))

    prefixe = {"facture": "FAC", "devis": "DEV", "reçu": "REC"}[type_document.value]

    return Facture(
        type_document=type_document,
        langue=langue,
        fournisseur_nom=rng.choice(pool_fournisseur),
        fournisseur_matricule_fiscal=generer_matricule_fiscal(rng),
        numero_facture=f"{prefixe}-{date_emission.year}-{numero_sequence:04d}",
        date_emission=date_emission,
        client_nom=rng.choice(pool_client),
        lignes=lignes,
        sous_total_ht=sous_total_ht,
        taux_tva=taux_tva,
        montant_tva=montant_tva,
        timbre_fiscal=timbre_fiscal,
        total_ttc=total_ttc,
        devise=devise,
    )


def generer_jeu_de_donnees(n: int, seed: int = 42) -> list[Facture]:
    """Génère un jeu de `n` factures, réparties ~40% FR, ~40% AR, ~20% mixte,
    conformément au protocole d'évaluation (docs/CAHIER_DES_CHARGES.md)."""
    rng = random.Random(seed)
    langues = rng.choices(
        [Langue.FR, Langue.AR, Langue.MIXTE], weights=[0.4, 0.4, 0.2], k=n
    )
    return [
        generer_facture(langue, rng=rng, numero_sequence=i + 1)
        for i, langue in enumerate(langues)
    ]
