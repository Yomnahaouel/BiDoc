"""Script exécutable : évaluation complète + analyse d'erreurs (T32).

Usage :
    python -m eval.executer_evaluation [n_documents] [--sans-ocr]

Génère `n_documents` factures synthétiques (par défaut 20), les fait passer
par le pipeline complet (lecture directe + OCR sur une version scannée,
sauf `--sans-ocr`), évalue l'exactitude par champ/langue/méthode (T08) et
classe les erreurs détectées (T32). Écrit deux CSV dans
`data/generated/evaluation_reference/` (rapport.csv, erreurs.csv) et
affiche un résumé en console.

Le protocole d'évaluation du cahier des charges vise 150 à 200 documents ;
ce script s'exécute tel quel sur ce volume, mais le temps d'exécution
dépend du débit autorisé par l'offre LLM gratuite utilisée (cf.
extraction/client_llm.py, EF-18) — prévoir un temps d'exécution long pour
un grand volume avec une offre à faible débit.
"""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv

from eval.analyse_erreurs import (
    detecter_erreurs,
    ecrire_rapport_erreurs_csv,
    rapport_erreurs_par_categorie,
    rapport_erreurs_par_categorie_et_langue,
)
from eval.calibration_seuil import balayer_seuils, meilleur_seuil
from eval.evaluation import ecrire_rapport_csv, evaluer, imprimer_rapport_console
from eval.evaluation_bout_en_bout import (
    DOSSIER_EVALUATION_PAR_DEFAUT,
    executer_evaluation_reference,
)
from extraction.cache import CacheLLM
from extraction.client_llm import obtenir_client


def executer(n_documents: int, inclure_ocr: bool, dossier: Path = DOSSIER_EVALUATION_PAR_DEFAUT) -> None:
    load_dotenv()
    client = obtenir_client()
    cache = CacheLLM()

    print(f"Génération et évaluation de {n_documents} document(s)" + (" (texte direct + OCR)" if inclure_ocr else " (texte direct seul)") + "...")
    resultats = executer_evaluation_reference(
        n_documents=n_documents, client=client, cache=cache, dossier=dossier, inclure_ocr=inclure_ocr
    )
    print(f"{len(resultats)} mesures obtenues (sur {n_documents * (2 if inclure_ocr else 1)} tentatives).")

    df = evaluer(resultats)
    print()
    print(imprimer_rapport_console(df))

    chemin_rapport = dossier / "rapport.csv"
    ecrire_rapport_csv(df, chemin_rapport)
    print(f"\nRapport détaillé : {chemin_rapport}")

    erreurs = detecter_erreurs(resultats)
    print(f"\n{len(erreurs)} erreur(s) détectée(s), par catégorie :")
    print(rapport_erreurs_par_categorie(erreurs).to_string())
    print("\nPar catégorie et langue :")
    print(rapport_erreurs_par_categorie_et_langue(erreurs).to_string())

    chemin_erreurs = dossier / "erreurs.csv"
    ecrire_rapport_erreurs_csv(erreurs, chemin_erreurs)
    print(f"\nDétail des erreurs (pour relecture et reclassement manuel) : {chemin_erreurs}")

    # Même jeu de documents, mêmes prédictions : seule la source du score change.
    # On ne compare que les documents dont la vérification a pu avoir lieu.
    verifies = [r for r in resultats if r.confiance_verifiee is not None]
    print(f"\n{len(verifies)} document(s) sur {len(resultats)} ont pu être vérifiés (seconde extraction).")
    for source, titre in (
        ("confiance", "SANS vérification croisée (score d'origine)"),
        ("confiance_verifiee", "AVEC vérification croisée (deux extractions)"),
    ):
        print(f"\nCalibration du seuil de relecture — {titre} :")
        df_seuils = balayer_seuils(verifies, source=source)
        print(df_seuils.to_string(index=False))
        seuil_recommande = meilleur_seuil(df_seuils)
        if seuil_recommande is not None:
            print(f"Seuil recommandé (F1 maximal) : {seuil_recommande}")
        else:
            print("Pas assez de mesures pour recommander un seuil.")


if __name__ == "__main__":
    arguments = sys.argv[1:]
    inclure_ocr = "--sans-ocr" not in arguments
    arguments_numeriques = [a for a in arguments if a != "--sans-ocr"]
    n = int(arguments_numeriques[0]) if arguments_numeriques else 20
    executer(n, inclure_ocr)
