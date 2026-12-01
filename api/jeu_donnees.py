"""Remet les factures « à plat » (une ligne par facture, une ligne par produit).

Source commune de l'assistant (api/assistant.py) et de la détection
d'anomalies (api/anomalies.py). Les valeurs lues sont celles corrigées par
l'utilisateur quand elles existent, sinon celles extraites.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session, selectinload

from storage.modeles import Document, StatutDocument


def _valeur(champ) -> object:
    brut = champ.valeur_corrigee if champ.valeur_corrigee is not None else champ.valeur
    if brut is None:
        return None
    try:
        return json.loads(brut)
    except (json.JSONDecodeError, TypeError):
        return brut


def nombre(valeur: object) -> float | None:
    try:
        return float(Decimal(str(valeur)))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _texte(valeur: object) -> str | None:
    return str(valeur).strip() if valeur not in (None, "") else None


def charger_jeux(session: Session) -> dict[str, list[dict]]:
    """Retourne `{"factures": [...], "lignes": [...]}` pour les documents traités."""
    documents = (
        session.query(Document)
        .options(selectinload(Document.champs))
        .filter(Document.statut == StatutDocument.TERMINE)
        .order_by(Document.cree_le)
        .all()
    )
    factures: list[dict] = []
    lignes: list[dict] = []
    for document in documents:
        champs = {c.nom: _valeur(c) for c in document.champs}
        date = _texte(champs.get("date_emission"))
        base = {
            "id": document.identifiant_public,
            "nom_fichier": document.nom_fichier,
            "fournisseur": _texte(champs.get("fournisseur_nom")),
            "client": _texte(champs.get("client_nom")),
            "devise": _texte(champs.get("devise")) or "—",
        }
        factures.append({
            **base,
            "numero_facture": _texte(champs.get("numero_facture")),
            "date_emission": date,
            "mois": date[:7] if date and len(date) >= 7 else None,
            "total_ht": nombre(champs.get("sous_total_ht")),
            "montant_tva": nombre(champs.get("montant_tva")),
            "total_ttc": nombre(champs.get("total_ttc")),
            "langue": document.langue,
            "validee": document.valide_le is not None,
            "a_relire": bool(document.necessite_relecture),
        })
        for ligne in champs.get("lignes") or []:
            if not isinstance(ligne, dict) or not ligne.get("designation"):
                continue
            lignes.append({
                **base,
                "produit": str(ligne["designation"]).strip(),
                "quantite": nombre(ligne.get("quantite")),
                "prix_unitaire": nombre(ligne.get("prix_unitaire")),
                "montant": nombre(ligne.get("montant")),
                "mois": factures[-1]["mois"],
            })
    return {"factures": factures, "lignes": lignes}
