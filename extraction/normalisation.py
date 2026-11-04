"""Normalisation des valeurs extraites (T19, EF-17).

Couvre les trois difficultés locales identifiées au cahier des charges :
chiffres arabo-indiens, date au format tunisien JJ/MM/AAAA, séparateur
décimal par virgule. Utilisé par extraction/schema.py comme validateurs
Pydantic `mode="before"`, donc appliqué systématiquement avant tout contrôle
de type ou de valeur — que la source soit le LLM (sortie généralement déjà
propre, cf. extraction/prompt.py) ou un appel direct au schéma avec des
données moins contrôlées.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# Chiffres arabo-indiens (٠-٩) → latins (0-9).
_CHIFFRES_ARABO_INDIENS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# Formats de date essayés dans l'ordre, du plus standard au plus local.
_FORMATS_DATE = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y")

_RE_NON_NUMERIQUE = re.compile(r"[^\d,.\-]")


def normaliser_chiffres(valeur: str) -> str:
    """Convertit les chiffres arabo-indiens d'une chaîne en chiffres latins."""
    return valeur.translate(_CHIFFRES_ARABO_INDIENS)


def normaliser_date(valeur: object) -> date:
    """Convertit une date en objet `date`, quel que soit son format d'entrée
    (ISO, JJ/MM/AAAA tunisien, JJ-MM-AAAA, JJ.MM.AAAA), chiffres arabo-indiens
    compris. Une valeur déjà de type `date` est retournée telle quelle."""
    if isinstance(valeur, date):
        return valeur
    if not isinstance(valeur, str):
        raise ValueError(f"type non pris en charge pour une date : {type(valeur).__name__}")

    texte = normaliser_chiffres(valeur).strip()
    for fmt in _FORMATS_DATE:
        try:
            return datetime.strptime(texte, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"format de date non reconnu : {valeur!r}")


def normaliser_decimal(valeur: object) -> Decimal:
    """Convertit une valeur numérique en `Decimal`, en tolérant : les
    chiffres arabo-indiens, un symbole de devise ou des espaces accolés, et
    le séparateur décimal par virgule (convention tunisienne/française).

    Règle pour une chaîne contenant à la fois virgule et point (ex.
    "1.234,56") : le point est traité comme séparateur de milliers et la
    virgule comme séparateur décimal (convention française), pas l'inverse.
    """
    if isinstance(valeur, Decimal):
        return valeur
    if isinstance(valeur, (int, float)):
        return Decimal(str(valeur))
    if not isinstance(valeur, str):
        raise ValueError(f"type non pris en charge pour une valeur décimale : {type(valeur).__name__}")

    texte = normaliser_chiffres(valeur).strip()
    texte = _RE_NON_NUMERIQUE.sub("", texte)

    if "," in texte and "." in texte:
        texte = texte.replace(".", "").replace(",", ".")
    elif "," in texte:
        texte = texte.replace(",", ".")

    try:
        return Decimal(texte)
    except InvalidOperation as exc:
        raise ValueError(f"valeur décimale non reconnue : {valeur!r}") from exc
