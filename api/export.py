"""Export des résultats en CSV ou Excel (T34, EF-15).

Une ligne par document, une colonne par champ extrait (format large, adapté
à un import dans un tableur ou un logiciel comptable — l'un des usages
manuels qu'EF-15 vise à alléger). La valeur corrigée (EF-13) prévaut sur la
valeur extraite quand elle existe, comme dans l'interface de relecture
(interface web) : l'export reflète le résultat relu, pas la sortie brute du LLM.
"""

from __future__ import annotations

import io
import json

import pandas as pd
from sqlalchemy.orm import Session

from extraction.schema import CHAMPS_EXTRACTION_LLM
from storage.modeles import Document, StatutDocument


def _valeur_retenue(champ) -> object:
    brut = champ.valeur_corrigee if champ.valeur_corrigee is not None else champ.valeur
    if brut is None:
        return None
    try:
        valeur = json.loads(brut)
    except (json.JSONDecodeError, TypeError):
        return brut
    # Une structure (ex. "lignes") est aplatie en texte pour rester
    # exploitable dans un tableur, qui ne gère pas les cellules imbriquées.
    return json.dumps(valeur, ensure_ascii=False) if isinstance(valeur, (list, dict)) else valeur


def construire_dataframe_export(
    session: Session,
    statut: str | None = None,
    langue: str | None = None,
    necessite_relecture: bool | None = None,
) -> pd.DataFrame:
    """Construit le tableau d'export : une ligne par document correspondant
    aux filtres, colonnes de métadonnées puis une colonne par champ extrait."""
    requete = session.query(Document)
    if statut is not None:
        requete = requete.filter(Document.statut == StatutDocument(statut))
    if langue is not None:
        requete = requete.filter(Document.langue == langue)
    if necessite_relecture is not None:
        requete = requete.filter(Document.necessite_relecture == necessite_relecture)

    lignes = []
    for document in requete.order_by(Document.cree_le.desc()).all():
        champs_par_nom = {c.nom: c for c in document.champs}
        ligne = {
            "id": document.identifiant_public,
            "nom_fichier": document.nom_fichier,
            "statut": document.statut.value,
            "langue": document.langue,
            "methode_lecture": document.methode_lecture,
            "necessite_relecture": document.necessite_relecture,
            "duree_traitement_ms": document.duree_traitement_ms,
        }
        for nom_champ in CHAMPS_EXTRACTION_LLM:
            champ = champs_par_nom.get(nom_champ)
            ligne[nom_champ] = _valeur_retenue(champ) if champ is not None else None
        lignes.append(ligne)

    colonnes = (
        ["id", "nom_fichier", "statut", "langue", "methode_lecture", "necessite_relecture", "duree_traitement_ms"]
        + list(CHAMPS_EXTRACTION_LLM)
    )
    return pd.DataFrame(lignes, columns=colonnes)


def exporter_csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")  # BOM : Excel ouvre l'UTF-8 sans le corrompre


def exporter_excel(df: pd.DataFrame) -> bytes:
    tampon = io.BytesIO()
    with pd.ExcelWriter(tampon, engine="openpyxl") as ecrivain:
        df.to_excel(ecrivain, index=False, sheet_name="documents")
    return tampon.getvalue()
