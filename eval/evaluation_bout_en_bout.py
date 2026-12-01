"""Évaluation de référence de bout en bout (T20).

Génère un jeu de factures synthétiques, produit pour chacune une version PDF
(lecture directe, EF-02) et une version scannée dégradée (OCR, EF-03), fait
passer les deux par le pipeline complet (lecture, T13 → extraction LLM,
T18), puis compare le résultat à la vérité terrain (T08).

**Limitation connue, à prendre en compte dans l'interprétation des
résultats** : les PDF générés par eval/rendu_pdf.py (T06) dessinent le texte
arabe sous forme reshapée/bidi (glyphes présentatifs), nécessaire pour un
rendu visuel correct avec ReportLab. Un PDF « texte_direct » authentique
(produit par un vrai traitement de texte) embarque en général une table
ToUnicode qui fait correspondre ces glyphes à leur caractère logique
d'origine, ce que `pdfmetrics`/ReportLab ne reconstruisent pas pour un texte
dessiné à la main de cette façon. En conséquence, `extraire_texte_direct()`
(T09) sur nos PDF synthétiques arabes renvoie les glyphes présentatifs tels
quels, pas le texte logique — un texte dégradé que le LLM peine à
interpréter correctement (constaté expérimentalement : nom de fournisseur
rendu en formes isolées, champs mal délimités). Le chemin OCR (T11-T14),
qui ne dépend pas de la couche texte du PDF mais du rendu visuel
(rastérisation), n'est pas affecté. L'écart FR/AR mesuré côté
`texte_direct` dans cette évaluation est donc en partie un artefact du
générateur de données, pas uniquement une mesure de la difficulté
d'extraction sémantique en arabe — à signaler explicitement dans le rapport
de stage (S5, analyse d'erreurs).
"""

from __future__ import annotations

import random
import time
from pathlib import Path

from eval.degradation import degrader_en_image
from eval.evaluation import ResultatDocument
from eval.generateur_donnees import generer_jeu_de_donnees
from eval.rendu_pdf import generer_document
from extraction.cache import CacheLLM
from extraction.client_llm import ClientLLM, ErreurLLM, ErreurQuotaLLM, obtenir_client
from extraction.extracteur import ErreurExtractionLLM, extraire_facture
from extraction.schema import Facture
from extraction.verification import verifier_extraction
from ingestion.lecteur import lire_document
from validation.regles import executer_toutes_les_regles
from validation.score import calculer_score_confiance

DOSSIER_EVALUATION_PAR_DEFAUT = Path("data/generated/evaluation_reference")

# Les offres gratuites limitent le débit (ex. 8000 tokens/minute observés
# sur le modèle Groq par défaut, cf. extraction/client_llm.py) : une pause
# avant nouvelle tentative absorbe les pics transitoires sans faire échouer
# toute une évaluation par lots.
PAUSE_QUOTA_SECONDES = 20.0
TENTATIVES_QUOTA_MAX = 3


def evaluer_document_bout_en_bout(
    client: ClientLLM, cache: CacheLLM, chemin_document: Path, verite: Facture, identifiant: str
) -> ResultatDocument | None:
    """Fait passer un document par le pipeline complet (lecture puis
    extraction) et retourne le résultat comparable à sa vérité terrain.
    Retourne `None` si l'extraction échoue définitivement (EF-06, ou quota
    toujours dépassé après plusieurs pauses) — un document en échec compte
    comme une mesure manquante, pas une erreur silencieuse : à l'appelant
    de décider s'il doit apparaître au rapport."""
    resultat_lecture = lire_document(chemin_document)

    for tentative in range(1, TENTATIVES_QUOTA_MAX + 1):
        try:
            facture_extraite = extraire_facture(client, cache, resultat_lecture.texte)
            break
        except ErreurExtractionLLM:
            return None
        except ErreurQuotaLLM:
            if tentative == TENTATIVES_QUOTA_MAX:
                return None
            time.sleep(PAUSE_QUOTA_SECONDES)
        except ErreurLLM:
            # Erreur d'appel autre que le quota (ex. HTTP 400 "réponse
            # tronquée avant la fin du JSON" constaté en pratique, T33) :
            # un document en échec ne doit pas interrompre toute
            # l'évaluation d'un lot. Pas de nouvelle tentative : ce n'est
            # pas une erreur transitoire comme le quota.
            return None

    resultats_regles = executer_toutes_les_regles(facture_extraite)
    score = calculer_score_confiance(facture_extraite, resultats_regles, resultat_lecture.confiance_ocr)

    desaccords = verifier_extraction(client, cache, resultat_lecture.texte, facture_extraite)
    score_verifie = (
        calculer_score_confiance(
            facture_extraite, resultats_regles, resultat_lecture.confiance_ocr, champs_en_desaccord=desaccords
        )
        if desaccords is not None
        else None
    )

    return ResultatDocument(
        identifiant=identifiant,
        langue=verite.langue.value,
        methode_lecture=resultat_lecture.methode_lecture.value,
        verite=verite.model_dump(mode="json"),
        prediction=facture_extraite.model_dump(mode="json"),
        texte_source=resultat_lecture.texte,
        confiance=score.valeurs,
        confiance_verifiee=score_verifie.valeurs if score_verifie else None,
    )


def executer_evaluation_reference(
    n_documents: int,
    client: ClientLLM | None = None,
    cache: CacheLLM | None = None,
    dossier: Path = DOSSIER_EVALUATION_PAR_DEFAUT,
    seed: int = 42,
    inclure_ocr: bool = True,
) -> list[ResultatDocument]:
    """Génère `n_documents` factures et évalue chacune via `texte_direct`
    (et, si `inclure_ocr`, via `ocr` sur une version scannée dégradée).
    Retourne la liste des résultats (documents en échec d'extraction omis)."""
    client = client or obtenir_client()
    cache = cache or CacheLLM()
    factures = generer_jeu_de_donnees(n_documents, seed=seed)

    resultats: list[ResultatDocument] = []
    for i, facture in enumerate(factures):
        identifiant = f"doc_{i:03d}"
        chemin_pdf, _ = generer_document(facture, dossier, identifiant)

        resultat = evaluer_document_bout_en_bout(client, cache, chemin_pdf, facture, identifiant)
        if resultat is not None:
            resultats.append(resultat)

        if inclure_ocr:
            chemin_scan = dossier / f"{identifiant}_scan.jpg"
            degrader_en_image(chemin_pdf, chemin_scan, rng=random.Random(i))
            resultat_ocr = evaluer_document_bout_en_bout(
                client, cache, chemin_scan, facture, f"{identifiant}_scan"
            )
            if resultat_ocr is not None:
                resultats.append(resultat_ocr)

    return resultats
