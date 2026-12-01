"""Prompt d'extraction (T17, EF-05) : construit la requête envoyée au LLM à
partir du texte lu (T13), avec des exemples en français et en arabe.

La liste des champs attendus (`CHAMPS_EXTRACTION_LLM`) est dérivée du schéma
Pydantic (extraction/schema.py) : le prompt reste synchronisé avec le
contrat de données sans duplication manuelle.
"""

from __future__ import annotations

import json

from extraction.schema import CHAMPS_EXTRACTION_LLM, Facture

INSTRUCTIONS = """Tu es un système d'extraction d'informations à partir de factures, \
en français ou en arabe. Analyse le texte ci-dessous, issu d'un document source, et \
réponds UNIQUEMENT avec un objet JSON contenant exactement les champs suivants (aucun \
champ supplémentaire, aucun texte avant ou après le JSON, aucun bloc de code markdown).

Champs attendus :
{description_champs}

Règles :
- Si un champ optionnel n'est pas présent dans le document, mets sa valeur à null.
- Les montants sont des nombres (pas de chaîne), avec un point comme séparateur décimal.
- Les dates sont au format AAAA-MM-JJ.
- "lignes" est une liste d'objets {{designation, quantite, prix_unitaire, montant}}, \
vide si aucune ligne de détail n'est identifiable.
- "taux_tva" est un nombre parmi 0, 7, 13 ou 19.
- Le texte source peut contenir des erreurs de reconnaissance optique (OCR) : utilise le \
contexte pour corriger les évidences, mais n'invente pas de valeur absente du texte.
"""

EXEMPLE_FR_TEXTE = (
    "FACTURE FAC-2024-0120\nDate: 2024-03-10\nAtelier du Sahel SARL\n"
    "MF: 1234567/A/M/000\nClient: Garage Automobile Sousse SARL\n"
    "Pack de bouteilles d'eau 3 x 4.200 = 12.600\n"
    "Sous-total HT: 12.600 TND\nTVA (19%): 2.394 TND\nTimbre fiscal: 1.000 TND\n"
    "Total TTC: 15.994 TND"
)
EXEMPLE_FR_JSON = {
    "type_document": "facture",
    "langue": "fr",
    "fournisseur_nom": "Atelier du Sahel SARL",
    "fournisseur_matricule_fiscal": "1234567/A/M/000",
    "numero_facture": "FAC-2024-0120",
    "date_emission": "2024-03-10",
    "client_nom": "Garage Automobile Sousse SARL",
    "lignes": [{"designation": "Pack de bouteilles d'eau", "quantite": 3, "prix_unitaire": 4.2, "montant": 12.6}],
    "sous_total_ht": 12.6,
    "taux_tva": 19,
    "montant_tva": 2.394,
    "timbre_fiscal": 1.0,
    "total_ttc": 15.994,
    "devise": "TND",
}

EXEMPLE_AR_TEXTE = (
    "فاتورة FAC-2024-0088\nالتاريخ: 2024-05-02\nشركة النسيج التونسية ذ.م.م\n"
    "MF: 7654321/B/P/010\nالعميل: الصيدلية المركزية\n"
    "كرتونة تعبئة 5 x 3.500 = 17.500\n"
    "المجموع الخاضع للضريبة: 17.500 د.ت\nالضريبة (7%): 1.225 د.ت\nالمعلوم الجبائي: 1.000 د.ت\n"
    "المجموع الكلي: 19.725 د.ت"
)
EXEMPLE_AR_JSON = {
    "type_document": "facture",
    "langue": "ar",
    "fournisseur_nom": "شركة النسيج التونسية ذ.م.م",
    "fournisseur_matricule_fiscal": "7654321/B/P/010",
    "numero_facture": "FAC-2024-0088",
    "date_emission": "2024-05-02",
    "client_nom": "الصيدلية المركزية",
    "lignes": [{"designation": "كرتونة تعبئة", "quantite": 5, "prix_unitaire": 3.5, "montant": 17.5}],
    "sous_total_ht": 17.5,
    "taux_tva": 7,
    "montant_tva": 1.225,
    "timbre_fiscal": 1.0,
    "total_ttc": 19.725,
    "devise": "TND",
}


def _description_champs() -> str:
    lignes = []
    for nom in CHAMPS_EXTRACTION_LLM:
        description = Facture.model_fields[nom].description or ""
        lignes.append(f"- {nom} : {description}")
    return "\n".join(lignes)


def _bloc_exemple(texte: str, resultat_json: dict) -> str:
    # JSON compact (sans indentation) : réduit la consommation de tokens,
    # un paramètre contraignant sur les offres gratuites (cf. EF-18,
    # x-ratelimit-limit-tokens observé à 8000/min sur le modèle Groq retenu).
    return f"Texte source :\n{texte}\n\nJSON attendu :\n{json.dumps(resultat_json, ensure_ascii=False)}"


CONSIGNE_VERIFICATION = (
    "Vérification indépendante : relis le texte source avec attention et extrais chaque champ "
    "uniquement d'après ce qui y est écrit. Recopie les noms propres (fournisseur, client) "
    "exactement tels qu'ils apparaissent, sans les reformuler ni les compléter."
)


def construire_prompt(texte_document: str, verification: bool = False) -> str:
    """Assemble le prompt complet : instructions, schéma, deux exemples
    (français puis arabe), et le texte du document à traiter.

    `verification=True` produit une formulation volontairement différente
    (exemples dans l'ordre inverse, consigne de recopie stricte) : elle sert
    à la seconde extraction indépendante (extraction/verification.py). Un
    prompt différent est aussi une autre clé de cache, donc un vrai second
    appel plutôt que la même réponse relue."""
    instructions = INSTRUCTIONS.format(description_champs=_description_champs())
    exemple_fr = _bloc_exemple(EXEMPLE_FR_TEXTE, EXEMPLE_FR_JSON)
    exemple_ar = _bloc_exemple(EXEMPLE_AR_TEXTE, EXEMPLE_AR_JSON)
    if verification:
        return (
            f"{instructions}\n{CONSIGNE_VERIFICATION}\n\n"
            f"--- Exemple 1 (arabe) ---\n{exemple_ar}\n\n"
            f"--- Exemple 2 (français) ---\n{exemple_fr}\n\n"
            f"--- Document à traiter ---\n"
            f"Texte source :\n{texte_document}\n\n"
            f"JSON attendu :"
        )
    return (
        f"{instructions}\n\n"
        f"--- Exemple 1 (français) ---\n{exemple_fr}\n\n"
        f"--- Exemple 2 (arabe) ---\n{exemple_ar}\n\n"
        f"--- Document à traiter ---\n"
        f"Texte source :\n{texte_document}\n\n"
        f"JSON attendu :"
    )


def construire_prompt_relance(texte_document: str, sortie_precedente: str, erreur: str) -> str:
    """Prompt de relance (T18) après une sortie non conforme au schéma :
    inclut la sortie fautive et le message d'erreur Pydantic, pour que le
    LLM corrige sans repartir de zéro."""
    prompt_initial = construire_prompt(texte_document)
    return (
        f"{prompt_initial}\n\n"
        f"--- Tentative précédente (invalide) ---\n{sortie_precedente}\n\n"
        f"--- Erreur de validation ---\n{erreur}\n\n"
        f"Corrige ta réponse pour qu'elle soit un JSON strictement conforme au schéma "
        f"décrit ci-dessus, en tenant compte de l'erreur. Réponds uniquement avec le "
        f"JSON corrigé."
    )
