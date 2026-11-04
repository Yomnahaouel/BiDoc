"""Détection de la langue dominante d'un document (T12, EF-04).

EF-04 : détecter la langue dominante et choisir le modèle OCR correspondant.

Fonctionne sur un texte déjà disponible (couche texte native, ou sortie
d'une première passe OCR `fra+ara` sur un document scanné — seule langue
combinée que Tesseract sait utiliser sans connaître la langue à l'avance,
cf. ocr/tesseract.py). La décision se fait sur le ratio de lettres arabes
parmi l'ensemble des lettres du texte.

Seuils calibrés empiriquement sur le jeu de données synthétique
(eval/generateur_donnees.py) : les factures générées comportent toujours des
libellés fixes en français (« Sous-total HT », « Date: », etc.), ce qui
dilue le ratio même pour un document majoritairement arabe. Mesures sur 20
documents par catégorie : FR → 0.0 exactement ; mixte → 0.08–0.34 ; AR →
0.35–0.58. Les seuils ci-dessous se placent dans les deux zones creuses.
"""

from __future__ import annotations

from PIL import Image

from extraction.schema import Langue
from ocr.tesseract import LANGUE_TESSERACT_DETECTION, ResultatOCR, executer_ocr

SEUIL_FR_MIXTE = 0.05
SEUIL_MIXTE_AR = 0.34


def est_caractere_arabe(c: str) -> bool:
    """Teste l'appartenance aux blocs Unicode arabes, y compris les formes
    présentatives (U+FB50–FDFF, U+FE70–FEFF) : le texte issu des PDF générés
    par eval/rendu_pdf.py est dessiné sous forme reshapée (cf. preparer_texte),
    donc pypdf l'extrait sous ces codepoints plutôt que U+0600–06FF. Un texte
    OCR ou un PDF tiers normal utilise en revanche le bloc arabe de base,
    également couvert ici."""
    cp = ord(c)
    return (0x0600 <= cp <= 0x06FF) or (0x0750 <= cp <= 0x077F) or (0xFB50 <= cp <= 0xFDFF) or (0xFE70 <= cp <= 0xFEFF)


def ratio_caracteres_arabes(texte: str) -> float:
    """Proportion de lettres arabes parmi les lettres du texte (chiffres et
    ponctuation exclus). Retourne 0.0 si le texte ne contient aucune lettre."""
    lettres = [c for c in texte if c.isalpha()]
    if not lettres:
        return 0.0
    arabes = sum(1 for c in lettres if est_caractere_arabe(c))
    return arabes / len(lettres)


def detecter_langue_depuis_texte(texte: str) -> Langue:
    """Classe un texte en français, arabe ou mixte selon son ratio de
    lettres arabes (EF-04)."""
    ratio = ratio_caracteres_arabes(texte)
    if ratio < SEUIL_FR_MIXTE:
        return Langue.FR
    if ratio >= SEUIL_MIXTE_AR:
        return Langue.AR
    return Langue.MIXTE


def detecter_langue_image(image: Image.Image) -> tuple[Langue, ResultatOCR]:
    """Détecte la langue dominante d'une image scannée par une première
    passe OCR combinée (`fra+ara`), avant qu'un modèle de langue unique ne
    soit choisi pour une éventuelle seconde passe plus précise (T13)."""
    resultat = executer_ocr(image, langue=LANGUE_TESSERACT_DETECTION)
    langue = detecter_langue_depuis_texte(resultat.texte)
    return langue, resultat
