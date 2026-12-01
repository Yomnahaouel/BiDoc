"""Statistiques métier : ce que la société facture, à qui, et quels produits.

Complète api/statistiques.py (qualité de l'extraction) avec les indicateurs
qu'un responsable regarde réellement : montants par mois, principaux
fournisseurs et clients, produits les plus présents dans les factures.

Les valeurs utilisées sont celles que l'utilisateur a validées ou corrigées
quand elles existent (`valeur_corrigee`), sinon la valeur extraite. Les
montants sont toujours regroupés **par devise** : additionner des TND et des
EUR n'aurait aucun sens.
"""

from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from storage.modeles import Document, StatutDocument

TOP_PAR_DEFAUT = 5


def _valeur(champ) -> object:
    brut = champ.valeur_corrigee if champ.valeur_corrigee is not None else champ.valeur
    if brut is None:
        return None
    try:
        return json.loads(brut)
    except (json.JSONDecodeError, TypeError):
        return brut


def _decimal(valeur: object) -> Decimal:
    try:
        return Decimal(str(valeur))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def _classer(cumuls: dict, cle_nom: str, top: int) -> list[dict]:
    lignes = [
        {cle_nom: nom, "devise": devise, "montant": float(v["montant"]), "nombre": v["nombre"]}
        for (nom, devise), v in cumuls.items()
    ]
    return sorted(lignes, key=lambda x: x["montant"], reverse=True)[:top]


def calculer_statistiques_metier(session: Session, top: int = TOP_PAR_DEFAUT) -> dict:
    totaux: dict[str, dict] = defaultdict(
        lambda: {"ttc": Decimal("0"), "ht": Decimal("0"), "tva": Decimal("0"), "nombre": 0}
    )
    par_mois: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    fournisseurs: dict[tuple[str, str], dict] = defaultdict(lambda: {"montant": Decimal("0"), "nombre": 0})
    clients: dict[tuple[str, str], dict] = defaultdict(lambda: {"montant": Decimal("0"), "nombre": 0})
    produits: dict[tuple[str, str], dict] = defaultdict(lambda: {"montant": Decimal("0"), "nombre": 0, "quantite": Decimal("0")})

    documents = session.query(Document).filter(Document.statut == StatutDocument.TERMINE).all()
    for document in documents:
        champs = {c.nom: _valeur(c) for c in document.champs}
        devise = str(champs.get("devise") or "—")
        ttc = _decimal(champs.get("total_ttc"))

        total = totaux[devise]
        total["ttc"] += ttc
        total["ht"] += _decimal(champs.get("sous_total_ht"))
        total["tva"] += _decimal(champs.get("montant_tva"))
        total["nombre"] += 1

        date_emission = champs.get("date_emission")
        if isinstance(date_emission, str) and len(date_emission) >= 7:
            par_mois[(date_emission[:7], devise)] += ttc

        fournisseur = champs.get("fournisseur_nom")
        if fournisseur:
            fournisseurs[(str(fournisseur), devise)]["montant"] += ttc
            fournisseurs[(str(fournisseur), devise)]["nombre"] += 1
        client = champs.get("client_nom")
        if client:
            clients[(str(client), devise)]["montant"] += ttc
            clients[(str(client), devise)]["nombre"] += 1

        for ligne in champs.get("lignes") or []:
            designation = ligne.get("designation")
            if not designation:
                continue
            cumul = produits[(str(designation), devise)]
            cumul["montant"] += _decimal(ligne.get("montant"))
            cumul["quantite"] += _decimal(ligne.get("quantite"))
            cumul["nombre"] += 1

    top_produits = [
        {
            "designation": nom,
            "devise": devise,
            "montant": float(v["montant"]),
            "quantite": float(v["quantite"]),
            "nombre": v["nombre"],
        }
        for (nom, devise), v in produits.items()
    ]
    top_produits.sort(key=lambda x: x["montant"], reverse=True)

    return {
        "nombre_factures": len(documents),
        "totaux_par_devise": {
            devise: {k: (float(v) if k != "nombre" else v) for k, v in valeurs.items()}
            for devise, valeurs in totaux.items()
        },
        "montant_par_mois": sorted(
            ({"mois": mois, "devise": devise, "montant": float(v)} for (mois, devise), v in par_mois.items()),
            key=lambda x: x["mois"],
        ),
        "top_fournisseurs": _classer(fournisseurs, "nom", top),
        "top_clients": _classer(clients, "nom", top),
        "top_produits": top_produits[:top],
    }
