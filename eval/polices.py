"""Localisation des polices utilisées pour le rendu PDF (T06).

Le texte arabe exige une police TrueType enregistrée explicitement auprès de
ReportLab (les polices de base du PDF ne couvrent pas les glyphes arabes). On
recherche une police déjà présente sur la machine plutôt que d'en télécharger
une : les polices système Windows en développement, un paquet apt dans
l'image Docker en production (voir Dockerfile, `fonts-noto-naskh-arabic`).
"""

from __future__ import annotations

import glob
import os

# Chemins candidats, du plus spécifiquement arabe au plus généraliste,
# testés dans l'ordre. Le premier existant est utilisé.
CANDIDATS_POLICE_ARABE = [
    # Linux (conteneur Docker, paquet fonts-noto-naskh-arabic)
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoNaskhArabic-Regular.ttf",
    # Windows (développement) : Tahoma couvre l'ensemble des formes
    # présentatives produites par arabic_reshaper ; Arabic Typesetting (police
    # calligraphique) en manque plusieurs (ﺃ, ﻭ, ﺕ) et affiche des glyphes
    # manquants sur certains mots — testé et écarté pour cette raison.
    "C:/Windows/Fonts/tahoma.ttf",
    "C:/Windows/Fonts/arabtype.ttf",
]

# Motifs de recherche élargie si aucun chemin exact ne correspond.
MOTIFS_RECHERCHE_ARABE = [
    "/usr/share/fonts/**/*Naskh*Arabic*.ttf",
    "/usr/share/fonts/**/*Amiri*.ttf",
    "/usr/share/fonts/**/*arabtype*.ttf",
]

CANDIDATS_POLICE_LATINE = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/tahoma.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def _premier_existant(chemins: list[str]) -> str | None:
    for chemin in chemins:
        if os.path.isfile(chemin):
            return chemin
    return None


def trouver_police_arabe() -> str:
    """Retourne le chemin d'une police TTF capable d'afficher l'arabe.

    Lève `RuntimeError` avec une instruction actionnable si aucune n'est trouvée
    (installer `fonts-noto-naskh-arabic` sous Debian/Ubuntu, ou s'assurer que
    Windows Fonts est accessible).
    """
    trouve = _premier_existant(CANDIDATS_POLICE_ARABE)
    if trouve:
        return trouve
    for motif in MOTIFS_RECHERCHE_ARABE:
        resultats = glob.glob(motif, recursive=True)
        if resultats:
            return resultats[0]
    raise RuntimeError(
        "Aucune police arabe trouvée. Sous Linux/Docker : "
        "`apt-get install fonts-noto-naskh-arabic`. Sous Windows : vérifier "
        "la présence de C:/Windows/Fonts/arabtype.ttf ou tahoma.ttf."
    )


def trouver_police_latine() -> str | None:
    """Retourne une police TTF pour le latin, ou None (Helvetica, intégrée au
    PDF, suffit pour le français si aucune police TTF n'est trouvée)."""
    return _premier_existant(CANDIDATS_POLICE_LATINE)
