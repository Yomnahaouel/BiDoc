"""Rendu PDF des factures synthétiques, avec vérité terrain (T06).

Produit, pour chaque `Facture` générée (eval/generateur_donnees.py) :
  - un PDF texte (`<id>.pdf`) avec mise en page facture ;
  - un fichier JSON de vérité terrain (`<id>.json`), le `model_dump()` de la
    facture, utilisé par le script d'évaluation (T08).

Le texte arabe est transformé en deux étapes avant le dessin, car ReportLab ne
sait pas afficher l'arabe nativement :
  1. `arabic_reshaper` joint les lettres en leurs formes contextuelles
     (isolée / initiale / médiane / finale) ;
  2. `python-bidi` réordonne visuellement la chaîne de droite à gauche en une
     chaîne logique de gauche à droite, consommable par un moteur de rendu LTR.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from eval.polices import trouver_police_arabe, trouver_police_latine
from extraction.schema import Facture

NOM_POLICE_ARABE = "ArabeBiDoc"
NOM_POLICE_LATINE = "LatinBiDoc"

_polices_enregistrees = False


def _enregistrer_polices() -> tuple[str, str]:
    """Enregistre les polices auprès de ReportLab (une seule fois par
    processus) et retourne (nom_police_arabe, nom_police_latine)."""
    global _polices_enregistrees
    if not _polices_enregistrees:
        pdfmetrics.registerFont(TTFont(NOM_POLICE_ARABE, trouver_police_arabe()))
        chemin_latin = trouver_police_latine()
        if chemin_latin:
            pdfmetrics.registerFont(TTFont(NOM_POLICE_LATINE, chemin_latin))
        _polices_enregistrees = True
    chemin_latin = trouver_police_latine()
    police_latine = NOM_POLICE_LATINE if chemin_latin else "Helvetica"
    return NOM_POLICE_ARABE, police_latine


def _contient_arabe(texte: str) -> bool:
    return any("؀" <= c <= "ۿ" for c in texte)


def _est_caractere_arabe(c: str) -> bool:
    """Teste l'appartenance aux blocs Unicode arabes, *y compris* les formes
    présentatives (U+FB50–FDFF, U+FE70–FEFF) produites par `arabic_reshaper` :
    après reshaping, les lettres ne sont plus dans le bloc arabe de base."""
    cp = ord(c)
    return (0x0600 <= cp <= 0x06FF) or (0x0750 <= cp <= 0x077F) or (0xFB50 <= cp <= 0xFDFF) or (0xFE70 <= cp <= 0xFEFF)


def preparer_texte(texte: str) -> tuple[str, bool]:
    """Prépare une chaîne pour le dessin : reshape + bidi si elle contient de
    l'arabe. Retourne (texte_pret_a_dessiner, est_arabe)."""
    if _contient_arabe(texte):
        return get_display(arabic_reshaper.reshape(texte)), True
    return texte, False


def _decouper_en_segments(texte: str) -> list[tuple[str, bool]]:
    """Découpe une chaîne déjà préparée (reshape + bidi) en segments
    contigus (texte, est_arabe), pour pouvoir dessiner chaque segment avec
    la police qui possède ses glyphes.

    Nécessaire car une police arabe (ex. Noto Naskh Arabic) ne couvre
    généralement pas les lettres latines : dessiner une chaîne mixte
    « Client: اسم » entièrement avec la police arabe fait disparaître
    silencieusement le mot « Client » (glyphes absents). Les espaces sont
    rattachés au segment en cours pour éviter des coupures artificielles au
    milieu d'un groupe de mots de même script.
    """
    segments: list[tuple[str, bool]] = []
    courant: list[str] = []
    courant_arabe: bool | None = None
    for c in texte:
        arabe = _est_caractere_arabe(c) if not c.isspace() else courant_arabe
        if courant_arabe is None:
            courant_arabe = bool(arabe)
        if arabe is not None and arabe != courant_arabe and courant:
            segments.append(("".join(courant), courant_arabe))
            courant = []
            courant_arabe = arabe
        courant.append(c)
    if courant:
        segments.append(("".join(courant), bool(courant_arabe)))
    return segments


def _dessiner_texte(cnv: canvas.Canvas, x: float, y: float, texte: str, taille: int, *, police_arabe: str, police_latine: str, ancrage_droite: bool = False) -> None:
    texte_pret, _ = preparer_texte(texte)
    segments = _decouper_en_segments(texte_pret)

    def police_de(est_arabe: bool) -> str:
        return police_arabe if est_arabe else police_latine

    largeurs = [pdfmetrics.stringWidth(t, police_de(a), taille) for t, a in segments]
    # `python-bidi` a déjà réordonné la chaîne en ordre visuel gauche→droite :
    # on ancre donc toujours le dessin via drawString, en calculant le point
    # de départ à partir de `x` (ancrage gauche) ou de `x` moins la largeur
    # totale (ancrage droite), jamais via drawRightString sur du texte arabe.
    cx = x - sum(largeurs) if ancrage_droite else x
    for (segment, est_arabe), largeur in zip(segments, largeurs, strict=True):
        cnv.setFont(police_de(est_arabe), taille)
        cnv.drawString(cx, y, segment)
        cx += largeur


def rendre_facture_pdf(facture: Facture, chemin_pdf: Path) -> None:
    """Dessine une mise en page de facture simple dans `chemin_pdf`."""
    police_arabe, police_latine = _enregistrer_polices()
    largeur, hauteur = A4
    marge = 20 * mm
    cnv = canvas.Canvas(str(chemin_pdf), pagesize=A4)

    y = hauteur - marge

    def texte(x: float, y: float, s: str, taille: int = 10, droite: bool = False) -> None:
        _dessiner_texte(cnv, x, y, s, taille, police_arabe=police_arabe, police_latine=police_latine, ancrage_droite=droite)

    # En-tête
    texte(marge, y, facture.type_document.value.upper(), taille=16)
    texte(largeur - marge, y, facture.numero_facture, taille=12, droite=True)
    y -= 10 * mm

    texte(marge, y, f"Date: {facture.date_emission.isoformat()}", taille=10)
    y -= 8 * mm

    texte(marge, y, facture.fournisseur_nom, taille=12)
    y -= 6 * mm
    if facture.fournisseur_matricule_fiscal:
        texte(marge, y, f"MF: {facture.fournisseur_matricule_fiscal}", taille=9)
        y -= 8 * mm
    else:
        y -= 2 * mm

    if facture.client_nom:
        texte(marge, y, f"Client: {facture.client_nom}", taille=10)
        y -= 10 * mm

    # Tableau des lignes
    if facture.lignes:
        cnv.setStrokeColor(colors.grey)
        cnv.line(marge, y, largeur - marge, y)
        y -= 6 * mm
        for ligne in facture.lignes:
            texte(marge, y, ligne.designation, taille=9)
            texte(largeur - marge, y, f"{ligne.quantite} x {ligne.prix_unitaire} = {ligne.montant}", taille=9, droite=True)
            y -= 6 * mm
        cnv.line(marge, y, largeur - marge, y)
        y -= 8 * mm

    # Totaux
    for libelle, valeur in [
        ("Sous-total HT", facture.sous_total_ht),
        (f"TVA ({facture.taux_tva}%)", facture.montant_tva),
    ]:
        texte(largeur - marge, y, f"{libelle}: {valeur} {facture.devise.value}", taille=10, droite=True)
        y -= 6 * mm
    if facture.timbre_fiscal:
        texte(largeur - marge, y, f"Timbre fiscal: {facture.timbre_fiscal} {facture.devise.value}", taille=10, droite=True)
        y -= 6 * mm

    texte(largeur - marge, y, f"Total TTC: {facture.total_ttc} {facture.devise.value}", taille=12, droite=True)

    cnv.showPage()
    cnv.save()


def _json_defaut(valeur):
    if isinstance(valeur, Decimal):
        return str(valeur)
    raise TypeError(f"Type non sérialisable : {type(valeur)}")


def ecrire_verite_terrain(facture: Facture, chemin_json: Path) -> None:
    """Écrit la vérité terrain au format JSON (dict Pydantic, Decimal en str)."""
    donnees = facture.model_dump(mode="json")
    chemin_json.write_text(
        json.dumps(donnees, ensure_ascii=False, indent=2, default=_json_defaut),
        encoding="utf-8",
    )


def generer_document(facture: Facture, dossier_sortie: Path, identifiant: str) -> tuple[Path, Path]:
    """Génère le PDF et la vérité terrain pour une facture, sous `identifiant`.

    Retourne (chemin_pdf, chemin_json).
    """
    dossier_sortie.mkdir(parents=True, exist_ok=True)
    chemin_pdf = dossier_sortie / f"{identifiant}.pdf"
    chemin_json = dossier_sortie / f"{identifiant}.json"
    rendre_facture_pdf(facture, chemin_pdf)
    ecrire_verite_terrain(facture, chemin_json)
    return chemin_pdf, chemin_json
