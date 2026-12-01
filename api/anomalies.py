"""Détection d'anomalies sur les factures (sans appel à un LLM : statistiques simples).

Trois contrôles, volontairement lisibles et explicables à un utilisateur :

- **doublon** : même fournisseur et même numéro de facture déjà reçus ;
- **montant inhabituel** : total TTC très éloigné de la médiane des autres
  factures du même fournisseur (dans la même devise) ;
- **prix inhabituel** : prix unitaire d'un produit très éloigné de celui payé
  ailleurs pour le même produit chez le même fournisseur.

Les contrôles statistiques exigent un minimum d'historique (`MIN_HISTORIQUE`)
pour ne pas crier à l'anomalie dès la deuxième facture.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from sqlalchemy.orm import Session

from api.jeu_donnees import charger_jeux

MIN_HISTORIQUE = 3
# Un montant est suspect s'il dépasse ce multiple de la médiane, ou en est
# inférieur à son inverse.
RATIO_MONTANT = 3.0
# Un prix unitaire est suspect s'il s'écarte de plus de cette part de la médiane.
ECART_PRIX = 0.5


def _cle(texte: str | None) -> str:
    return " ".join((texte or "").lower().split())


def _anomalie(type_: str, gravite: str, message: str) -> dict:
    return {"type": type_, "gravite": gravite, "message": message}


def detecter_anomalies(jeux: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """Retourne `{id_facture: [anomalies]}` (uniquement les factures concernées)."""
    resultat: dict[str, list[dict]] = defaultdict(list)
    factures = jeux["factures"]

    # --- Doublons -------------------------------------------------------
    vues: dict[tuple[str, str], dict] = {}
    for f in factures:  # triées de la plus ancienne à la plus récente
        if not f["numero_facture"] or not f["fournisseur"]:
            continue
        cle = (_cle(f["fournisseur"]), _cle(f["numero_facture"]))
        premiere = vues.get(cle)
        if premiere is None:
            vues[cle] = f
            continue
        resultat[f["id"]].append(_anomalie(
            "doublon", "haute",
            f"Doublon possible : la facture {f['numero_facture']} de ce fournisseur a déjà été reçue ({premiere['nom_fichier']}).",
        ))

    # --- Montant inhabituel --------------------------------------------
    par_fournisseur: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for f in factures:
        if f["fournisseur"] and f["total_ttc"]:
            par_fournisseur[(_cle(f["fournisseur"]), f["devise"])].append(f)
    for groupe in par_fournisseur.values():
        for f in groupe:
            autres = [x["total_ttc"] for x in groupe if x["id"] != f["id"]]
            if len(autres) < MIN_HISTORIQUE:
                continue
            ref = median(autres)
            if ref > 0 and (f["total_ttc"] > ref * RATIO_MONTANT or f["total_ttc"] < ref / RATIO_MONTANT):
                resultat[f["id"]].append(_anomalie(
                    "montant", "moyenne",
                    f"Montant inhabituel : {f['total_ttc']:.2f} {f['devise']}, alors que ce fournisseur "
                    f"facture habituellement autour de {ref:.2f} {f['devise']}.",
                ))

    # --- Prix inhabituel ------------------------------------------------
    par_produit: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for ligne in jeux["lignes"]:
        if ligne["fournisseur"] and ligne["prix_unitaire"]:
            par_produit[(_cle(ligne["fournisseur"]), _cle(ligne["produit"]), ligne["devise"])].append(ligne)
    for groupe in par_produit.values():
        for ligne in groupe:
            autres = [x["prix_unitaire"] for x in groupe if x["id"] != ligne["id"]]
            if len(autres) < MIN_HISTORIQUE:
                continue
            ref = median(autres)
            if ref > 0 and abs(ligne["prix_unitaire"] - ref) / ref > ECART_PRIX:
                resultat[ligne["id"]].append(_anomalie(
                    "prix", "moyenne",
                    f"Prix inhabituel pour « {ligne['produit']} » : {ligne['prix_unitaire']:.3f} {ligne['devise']} "
                    f"contre {ref:.3f} {ligne['devise']} en général chez ce fournisseur.",
                ))
    return dict(resultat)


def lister_anomalies(session: Session) -> list[dict]:
    """Anomalies de toutes les factures, avec de quoi les afficher (une entrée par facture)."""
    jeux = charger_jeux(session)
    anomalies = detecter_anomalies(jeux)
    parent = {f["id"]: f for f in jeux["factures"]}
    ordre = {"haute": 0, "moyenne": 1}
    sortie = [
        {
            "id": identifiant,
            "nom_fichier": parent[identifiant]["nom_fichier"],
            "fournisseur": parent[identifiant]["fournisseur"],
            "total_ttc": parent[identifiant]["total_ttc"],
            "devise": parent[identifiant]["devise"],
            "anomalies": sorted(liste, key=lambda a: ordre[a["gravite"]]),
        }
        for identifiant, liste in anomalies.items()
    ]
    sortie.sort(key=lambda x: ordre[x["anomalies"][0]["gravite"]])
    return sortie
