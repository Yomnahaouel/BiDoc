"""Détection de format et de couche texte (T09).

EF-01 : accepter un document en PDF, PNG ou JPEG.
EF-02 : extraire le texte directement si le PDF contient une couche texte.
EF-03 : basculer automatiquement sur la reconnaissance optique sinon.

La détection de format se fait sur les octets magiques du fichier, pas sur
l'extension (plus robuste : un fichier mal nommé reste détecté correctement).
"""

from __future__ import annotations

import io
from enum import Enum
from pathlib import Path

import pypdf
import pypdfium2 as pdfium
from PIL import Image

# Nombre maximal de pages pris en charge (hypothèse de travail du cahier des
# charges : un document contient une seule facture, sur au plus 3 pages).
NOMBRE_MAX_PAGES = 3

SEUIL_CARACTERES_PAR_PAGE_PAR_DEFAUT = 20


class TypeFichier(str, Enum):
    PDF = "pdf"
    PNG = "png"
    JPEG = "jpeg"


class FormatNonSupporte(ValueError):
    """Levée quand le fichier n'est ni un PDF, ni un PNG, ni un JPEG (EF-01)."""


# Signatures d'octets ("magic bytes"), testées dans l'ordre.
_SIGNATURES: tuple[tuple[bytes, TypeFichier], ...] = (
    (b"%PDF-", TypeFichier.PDF),
    (b"\x89PNG\r\n\x1a\n", TypeFichier.PNG),
    (b"\xff\xd8\xff", TypeFichier.JPEG),
)


def detecter_type_fichier(contenu: bytes) -> TypeFichier:
    """Identifie le format d'un fichier à partir de ses octets magiques.

    Lève `FormatNonSupporte` si le format n'est pas pris en charge (EF-01).
    """
    for signature, type_fichier in _SIGNATURES:
        if contenu.startswith(signature):
            return type_fichier
    raise FormatNonSupporte(
        "Format de fichier non reconnu : seuls PDF, PNG et JPEG sont acceptés (EF-01)."
    )


def verifier_lisible(contenu: bytes, type_fichier: TypeFichier) -> None:
    """Refuse un fichier dont les octets annoncent le bon format mais qui est
    corrompu ou vide (inutile de le traiter : il échouerait plus tard, après
    avoir occupé la file d'attente). Lève `FormatNonSupporte`."""
    try:
        if type_fichier == TypeFichier.PDF:
            pdf = pdfium.PdfDocument(contenu)
            try:
                if len(pdf) < 1:
                    raise ValueError("aucune page")
            finally:
                pdf.close()
        else:
            with Image.open(io.BytesIO(contenu)) as image:
                image.verify()
    except Exception as exc:  # noqa: BLE001 — toute lecture impossible = fichier inutilisable
        raise FormatNonSupporte("Fichier corrompu ou illisible : impossible de l'ouvrir.") from exc


def compter_caracteres_par_page(chemin_pdf: Path) -> list[int]:
    """Nombre de caractères de texte extrait par page (couche texte native)."""
    lecteur = pypdf.PdfReader(str(chemin_pdf))
    return [len((page.extract_text() or "").strip()) for page in lecteur.pages]


def contient_couche_texte(
    chemin_pdf: Path, seuil: int = SEUIL_CARACTERES_PAR_PAGE_PAR_DEFAUT
) -> bool:
    """Vrai si au moins une page du PDF contient une couche texte exploitable
    (EF-02). Un PDF scanné sans OCR préalable n'a aucun caractère extractible
    et retourne donc False, ce qui doit déclencher le basculement OCR (EF-03)."""
    return any(compte >= seuil for compte in compter_caracteres_par_page(chemin_pdf))


def extraire_texte_direct(chemin_pdf: Path) -> str:
    """Concatène le texte de la couche texte native, page par page (EF-02)."""
    lecteur = pypdf.PdfReader(str(chemin_pdf))
    return "\n".join((page.extract_text() or "") for page in lecteur.pages)


def nombre_de_pages(chemin_pdf: Path) -> int:
    return len(pypdf.PdfReader(str(chemin_pdf)).pages)


def depasse_nombre_max_pages(chemin_pdf: Path, maximum: int = NOMBRE_MAX_PAGES) -> bool:
    """Signale un dépassement de l'hypothèse de travail (document ≤ 3 pages),
    sans empêcher le traitement — à charge du niveau supérieur d'en tenir
    compte (avertissement, score de confiance réduit, etc.)."""
    return nombre_de_pages(chemin_pdf) > maximum


def rasteriser_pdf(chemin_pdf: Path, dpi: int = 200) -> list[Image.Image]:
    """Convertit chaque page du PDF en image PIL RGB, pour l'OCR (EF-03)."""
    document = pdfium.PdfDocument(str(chemin_pdf))
    try:
        echelle = dpi / 72  # pypdfium2 travaille en points (72 dpi de base)
        return [page.render(scale=echelle).to_pil().convert("RGB") for page in document]
    finally:
        document.close()


def charger_image(chemin: Path) -> Image.Image:
    """Charge un fichier PNG ou JPEG en image PIL RGB (EF-01, EF-03)."""
    return Image.open(chemin).convert("RGB")
