"""Assistant : répond en français ou en arabe à une question sur les factures.

Principe de sécurité : le modèle de langage **n'écrit jamais de SQL ni de code**.
Il traduit la question en un « plan » JSON très contraint (filtres, regroupement,
agrégat), que ce module valide champ par champ avant de l'exécuter lui-même sur
les données en lecture seule. Un plan hors du cadre est refusé.

Le texte de la réponse est composé ici, pas par le LLM : les chiffres affichés
sont donc exactement ceux calculés, sans risque d'invention.
"""

from __future__ import annotations

import datetime
import json
from collections import defaultdict
from typing import Any

from extraction.client_llm import ClientLLM

LIMITE_MAX = 50
LIMITE_PAR_DEFAUT = 10

COLONNES = {
    "factures": {
        "fournisseur": "texte", "client": "texte", "numero_facture": "texte", "devise": "texte",
        "langue": "texte", "mois": "texte (AAAA-MM)", "date_emission": "texte (AAAA-MM-JJ)",
        "total_ht": "nombre", "montant_tva": "nombre", "total_ttc": "nombre",
        "validee": "booléen", "a_relire": "booléen", "nom_fichier": "texte",
    },
    "lignes": {
        "produit": "texte", "quantite": "nombre", "prix_unitaire": "nombre", "montant": "nombre",
        "fournisseur": "texte", "client": "texte", "devise": "texte", "mois": "texte (AAAA-MM)",
    },
}
OPERATEURS = {"=", "!=", ">", ">=", "<", "<=", "contient"}
AGREGATS = {"nombre", "somme", "moyenne", "min", "max", "liste"}
MONTANTS = {"total_ht", "montant_tva", "total_ttc", "montant", "prix_unitaire"}


class QuestionIncomprise(Exception):
    pass


def construire_prompt(question: str, aujourdhui: datetime.date | None = None) -> str:
    aujourdhui = aujourdhui or datetime.date.today()
    decrit = "\n".join(
        f"- jeu « {jeu} » ({'une ligne par facture' if jeu == 'factures' else 'une ligne par produit facturé'}) : "
        + ", ".join(f"{c} ({t})" for c, t in cols.items())
        for jeu, cols in COLONNES.items()
    )
    return f"""Tu traduis une question sur des factures (en français ou en arabe) en un plan de requête JSON.
Date du jour : {aujourdhui.isoformat()}.

Données disponibles :
{decrit}

Réponds UNIQUEMENT par un objet JSON de la forme :
{{"jeu": "factures" ou "lignes",
  "filtres": [{{"champ": ..., "operateur": "=" | "!=" | ">" | ">=" | "<" | "<=" | "contient", "valeur": ...}}],
  "agregat": "nombre" | "somme" | "moyenne" | "min" | "max" | "liste",
  "champ": colonne numérique pour somme/moyenne/min/max (sinon null),
  "grouper_par": colonne ou null,
  "trier_par": colonne ou null, "ordre": "desc" | "asc",
  "limite": entier}}

Règles :
- « combien de factures » → jeu factures, agregat nombre. « liste / quelles factures » → agregat liste.
- Les produits (« produit le plus acheté ») utilisent le jeu lignes ; classer par somme de montant ou de quantite.
- Un mois se filtre sur « mois » au format AAAA-MM (ex. octobre 2026 → "2026-10"). Une année : operateur "contient" sur « mois » avec "2026".
- Pour un nom de fournisseur ou de client, utilise l'opérateur "contient".
- Si la question n'a aucun rapport avec les factures, réponds {{"hors_sujet": true}}.

Question : {question}"""


def _extraire_json(texte: str) -> dict[str, Any]:
    texte = texte.strip()
    if texte.startswith("```"):
        texte = texte.strip("`").removeprefix("json").strip()
    try:
        plan = json.loads(texte)
    except json.JSONDecodeError as exc:
        raise QuestionIncomprise("La réponse du modèle n'est pas exploitable.") from exc
    if not isinstance(plan, dict):
        raise QuestionIncomprise("La réponse du modèle n'est pas exploitable.")
    return plan


def valider_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """Vérifie que le plan reste dans le cadre autorisé ; retourne un plan normalisé."""
    if plan.get("hors_sujet"):
        raise QuestionIncomprise("Je ne peux répondre qu'à des questions sur vos factures.")
    jeu = plan.get("jeu")
    if jeu not in COLONNES:
        raise QuestionIncomprise("Je n'ai pas compris sur quoi porte la question.")
    colonnes = COLONNES[jeu]

    filtres = []
    for f in plan.get("filtres") or []:
        if not isinstance(f, dict) or f.get("champ") not in colonnes or f.get("operateur") not in OPERATEURS:
            raise QuestionIncomprise("Un filtre demandé n'est pas possible.")
        if isinstance(f.get("valeur"), (dict, list)):
            raise QuestionIncomprise("Un filtre demandé n'est pas possible.")
        filtres.append({"champ": f["champ"], "operateur": f["operateur"], "valeur": f.get("valeur")})

    agregat = plan.get("agregat") or "liste"
    if agregat not in AGREGATS:
        raise QuestionIncomprise("Le calcul demandé n'est pas possible.")
    champ = plan.get("champ")
    if agregat in {"somme", "moyenne", "min", "max"} and (champ not in colonnes or not colonnes[champ].startswith("nombre")):
        raise QuestionIncomprise("Le calcul demandé porte sur un champ non numérique.")
    grouper = plan.get("grouper_par")
    if grouper is not None and grouper not in colonnes:
        raise QuestionIncomprise("Le regroupement demandé n'est pas possible.")
    trier = plan.get("trier_par")
    if trier is not None and trier not in colonnes and trier not in {"valeur", "nombre"}:
        raise QuestionIncomprise("Le tri demandé n'est pas possible.")
    try:
        limite = int(plan.get("limite") or LIMITE_PAR_DEFAUT)
    except (TypeError, ValueError):
        limite = LIMITE_PAR_DEFAUT
    return {
        "jeu": jeu, "filtres": filtres, "agregat": agregat, "champ": champ, "grouper_par": grouper,
        "trier_par": trier, "ordre": "asc" if plan.get("ordre") == "asc" else "desc",
        "limite": max(1, min(limite, LIMITE_MAX)),
    }


def _comparer(valeur_ligne: Any, operateur: str, attendu: Any) -> bool:
    if valeur_ligne is None:
        return False
    if operateur == "contient":
        return str(attendu).lower() in str(valeur_ligne).lower()
    if isinstance(valeur_ligne, bool):
        attendu = attendu if isinstance(attendu, bool) else str(attendu).lower() in {"true", "vrai", "oui", "1"}
    elif isinstance(valeur_ligne, (int, float)):
        try:
            attendu = float(attendu)
        except (TypeError, ValueError):
            return False
    else:
        valeur_ligne, attendu = str(valeur_ligne).lower(), str(attendu).lower()
    return {
        "=": valeur_ligne == attendu, "!=": valeur_ligne != attendu,
        ">": valeur_ligne > attendu, ">=": valeur_ligne >= attendu,
        "<": valeur_ligne < attendu, "<=": valeur_ligne <= attendu,
    }[operateur]


def _agreger(lignes: list[dict], agregat: str, champ: str | None) -> float | int:
    if agregat == "nombre":
        return len(lignes)
    valeurs = [x[champ] for x in lignes if x.get(champ) is not None]
    if not valeurs:
        return 0
    return {"somme": sum, "moyenne": lambda v: sum(v) / len(v), "min": min, "max": max}[agregat](valeurs)


def executer_plan(plan: dict[str, Any], jeux: dict[str, list[dict]]) -> dict[str, Any]:
    """Exécute un plan **déjà validé** ; retourne `{colonnes, lignes, ...}`."""
    donnees = [
        ligne for ligne in jeux[plan["jeu"]]
        if all(_comparer(ligne.get(f["champ"]), f["operateur"], f["valeur"]) for f in plan["filtres"])
    ]
    agregat, champ, grouper = plan["agregat"], plan["champ"], plan["grouper_par"]
    montant = champ in MONTANTS

    if agregat == "liste":
        cle = plan["trier_par"] or ("total_ttc" if plan["jeu"] == "factures" else "montant")
        presentes = [x for x in donnees if x.get(cle) is not None]
        absentes = [x for x in donnees if x.get(cle) is None]
        classees = sorted(presentes, key=lambda x: x[cle], reverse=plan["ordre"] == "desc")
        tri = classees + absentes
        return {"mode": "liste", "total": len(donnees), "lignes": tri[: plan["limite"]], "jeu": plan["jeu"]}

    # Les montants de devises différentes ne s'additionnent pas : regroupement automatique.
    cles = [c for c in (grouper, "devise" if montant else None) if c]
    groupes: dict[tuple, list[dict]] = defaultdict(list)
    for ligne in donnees:
        groupes[tuple(ligne.get(c) for c in cles)].append(ligne)
    resultats = [
        {**dict(zip(cles, k, strict=True)), "valeur": _agreger(v, agregat, champ), "nombre": len(v)}
        for k, v in groupes.items()
    ]
    cle_tri = plan["trier_par"] if plan["trier_par"] in {"valeur", "nombre"} else "valeur"
    resultats.sort(key=lambda r: r[cle_tri], reverse=plan["ordre"] == "desc")
    return {
        "mode": "agregat", "agregat": agregat, "champ": champ, "groupes": cles,
        "lignes": resultats[: plan["limite"]], "total": len(resultats), "analysees": len(donnees),
    }


def _format_nombre(valeur: float, montant: bool, devise: str | None = None) -> str:
    decimales = 3 if devise == "TND" else 2
    texte = f"{valeur:,.{decimales}f}" if montant else f"{valeur:,.0f}" if float(valeur).is_integer() else f"{valeur:,.2f}"
    texte = texte.replace(",", " ")
    return f"{texte} {devise}" if montant and devise else texte


def rediger_reponse(plan: dict[str, Any], resultat: dict[str, Any]) -> str:
    if resultat["mode"] == "liste":
        n = resultat["total"]
        if not n:
            return "Aucune facture ne correspond à votre question." if plan["jeu"] == "factures" else "Aucun produit ne correspond à votre question."
        unite = "facture(s)" if plan["jeu"] == "factures" else "ligne(s) de produit"
        suite = f", les {len(resultat['lignes'])} premières sont affichées" if n > len(resultat["lignes"]) else ""
        return f"{n} {unite} trouvée(s){suite}."
    lignes = resultat["lignes"]
    if not resultat["analysees"]:
        return "Aucune donnée ne correspond à votre question."
    verbe = {"nombre": "Nombre", "somme": "Total", "moyenne": "Moyenne", "min": "Minimum", "max": "Maximum"}[plan["agregat"]]
    montant = plan["champ"] in MONTANTS
    if not plan["grouper_par"] and len(lignes) == 1:
        r = lignes[0]
        return f"{verbe} : {_format_nombre(r['valeur'], montant, r.get('devise'))} (sur {r['nombre']} élément(s))."
    if not plan["grouper_par"]:
        return f"{verbe} par devise (les devises ne sont pas additionnées) :"
    return f"{verbe} par {plan['grouper_par'].replace('_', ' ')} :"


def interroger(question: str, jeux: dict[str, list[dict]], client: ClientLLM) -> dict[str, Any]:
    question = question.strip()
    if not question:
        raise QuestionIncomprise("Posez votre question.")
    plan = valider_plan(_extraire_json(client.generer(construire_prompt(question[:500]))))
    resultat = executer_plan(plan, jeux)
    return {"question": question, "reponse": rediger_reponse(plan, resultat), "plan": plan, "resultat": resultat}
