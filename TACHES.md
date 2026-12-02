# Backlog — Extraction d'informations sur factures bilingues FR/AR

Durée : 6 semaines = 30 jours ouvrés. Estimations en jours (j).
Chaque tâche référence les exigences (EF-xx) du cahier des charges.
**Définition de « terminé »** : code commité, testé (pytest), et documenté dans le README si cela change l'usage.

Légende : 🔴 bloquant pour la suite · ⚪ optionnel

---

## S1 — Fondations et jeu de données (5 j) · ✅ terminée (58 tests, ruff propre, build Docker vérifié)

| ID | Tâche | Estim. | Dépend de | Critère de fin |
|---|---|---|---|---|
| T01 🔴 ✅ | Initialiser le dépôt : Git, arborescence (`ingestion/ ocr/ extraction/ validation/ storage/ api/ ui/ eval/ data/ tests/`), `pyproject.toml`, config pytest + ruff, `.env.example` | 0,5 | — | `pytest` passe sur un test vide |
| T02 ✅ | Squelette Docker : Dockerfile avec `tesseract-ocr`, `tesseract-ocr-fra`, `tesseract-ocr-ara` ; `docker-compose.yml` api + postgres | 0,5 | T01 | Build vérifié : image construite, `tesseract --list-langs` affiche fra et ara. `docker compose up` complet (API + Postgres) pas encore testable, `api/main.py` n'existe pas avant T25 |
| T03 ✅ | Corriger le cahier des charges : champ `timbre_fiscal`, hypothèse « un seul taux de TVA », barème des pénalités, protocole d'évaluation, tolérance par devise | 0,5 | — | [docs/CAHIER_DES_CHARGES.md](docs/CAHIER_DES_CHARGES.md) |
| T04 🔴 ✅ | Schéma Pydantic : `Facture`, `LigneFacture`, énumérations, validateurs de format (pas encore de règles croisées) | 0,5 | T03 | [extraction/schema.py](extraction/schema.py) — 22 tests |
| T05 ✅ | Générateur de données métier aléatoires : fournisseurs, matricules fiscaux, lignes, TVA, timbre, en FR et AR | 0,5 | T04 | [eval/generateur_donnees.py](eval/generateur_donnees.py) — 10 tests |
| T06 🔴 ✅ | Rendu PDF avec ReportLab : 3 gabarits × 3 langues (FR, AR, mixte), arabe via arabic-reshaper + python-bidi, police système (Tahoma / Noto Naskh Arabic en conteneur) | 1,5 | T05 | [eval/rendu_pdf.py](eval/rendu_pdf.py) — 6 tests ; 3 bugs de rendu trouvés et corrigés (police incomplète, texte arabe tronqué hors page, mot latin disparu dans une ligne mixte faute de glyphes dans la police arabe) ; vérifié dans un conteneur Docker réel |
| T07 ✅ | Dégradation « scan » : rastérisation (pypdfium2), rotation, bruit, flou, compression JPEG | 0,5 | T06 | [eval/degradation.py](eval/degradation.py) — 5 tests |
| T08 🔴 ✅ | Script d'évaluation : comparer prédiction et vérité, exactitude par champ, ventilée par langue et par méthode de lecture | 1 | T04 | [eval/evaluation.py](eval/evaluation.py) — 14 tests |

**Fin S1 :** le générateur produit des factures FR/AR/mixtes valides (texte et « scan ») avec vérité terrain, et l'outil de mesure est prêt à recevoir les prédictions réelles dès S2/S3. Le jeu de données complet (150-200 documents) n'a pas encore été généré en masse — à faire en ouverture de S2, une fois l'orchestration de lecture (T13) disponible pour produire un jeu cohérent de bout en bout.

**Point ouvert :** le `docker compose up` complet (API + base de données) n'est testable qu'à partir de T25 (S4), une fois `api/main.py` écrit.

---

## S2 — Lecture des documents (5 j) — EF-01 à EF-04 · ✅ terminée (104 tests, ruff propre)

| ID | Tâche | Estim. | Dépend de | Critère de fin |
|---|---|---|---|---|
| T09 🔴 ✅ | Ingestion : détection du type (octets magiques), refus des formats non pris en charge, détection de la couche texte avec pypdf (seuil de caractères par page), pages → images avec pypdfium2 | 1 | T01 | [ingestion/detection.py](ingestion/detection.py) — 13 tests |
| T10 ✅ | Prétraitement OpenCV : redressement, binarisation, contraste | 1 | T09 | [ocr/pretraitement.py](ocr/pretraitement.py) — 9 tests ; angle détecté à ±1.5° sur rotations connues |
| T11 🔴 ✅ | Wrapper Tesseract : paramètre de langue, mode de segmentation, confiance moyenne par page | 1 | T02 | [ocr/tesseract.py](ocr/tesseract.py) — vérifié en Docker : 94.7% confiance (FR), ~60% (AR) |
| T12 ✅ | Détection de langue : passe `fra+ara`, ratio de caractères arabes → fr / ar / mixte, puis choix du modèle OCR | 0,5 | T11 | [ocr/langue.py](ocr/langue.py) — EF-04 ; seuils calibrés empiriquement, ≥80% exact sur 15 documents/catégorie |
| T13 🔴 ✅ | Orchestrateur `read_document()` → texte, `methode_lecture`, confiance OCR, langue | 1 | T09–T12 | [ingestion/lecteur.py](ingestion/lecteur.py) — vérifié en Docker sur FR et AR scannés |
| T14 ✅ | Mesure du CER (taux d'erreur de caractères) par langue et par méthode | 0,5 | T13, T08 | [eval/mesure_cer.py](eval/mesure_cer.py) — vérifié en Docker : CER FR ≈ 2.7%, AR ≈ 25.4% |

**Fin S2 :** premier chiffre de l'écart FR/AR obtenu côté OCR (CER ≈ 2.7% contre ≈ 25.4%), avant même l'étape d'extraction LLM. Tesseract n'a pas pu être installé localement sur Windows (élévation UAC bloquée en session non interactive) : tous les tests OCR réels sont sautés en local (`pytest.mark.skipif`) et vérifiés dans des conteneurs Docker reconstruits à chaque étape — l'étudiant devra installer Tesseract localement (ou travailler via Docker) pour lancer ces tests hors conteneur.

---

## S3 — Extraction par le LLM (5 j) — EF-05, EF-06 · ✅ terminée (164 tests, ruff propre)

| ID | Tâche | Estim. | Dépend de | Critère de fin |
|---|---|---|---|---|
| T15 🔴 ✅ | Client LLM abstrait (Gemini / Groq interchangeables), clé dans `.env`, délai d'attente, gestion des quotas | 1 | T01 | [extraction/client_llm.py](extraction/client_llm.py) — 10 tests, sans réseau (httpx.MockTransport) |
| T16 ✅ | Cache des réponses (clé = empreinte du prompt complet, plutôt qu'un numéro de version géré à la main) | 0,5 | T15 | [extraction/cache.py](extraction/cache.py) — 8 tests |
| T17 🔴 ✅ | Prompt d'extraction avec exemples FR et AR, sortie en mode JSON | 1 | T04, T15 | [extraction/prompt.py](extraction/prompt.py) — EF-05 ; 6 tests |
| T18 🔴 ✅ | Boucle validation Pydantic → relance avec le message d'erreur, 2 relances au maximum | 0,5 | T17 | [extraction/extracteur.py](extraction/extracteur.py) — EF-06 ; 9 tests avec un LLM simulé |
| T19 ✅ | Normalisation : chiffres arabo-indiens (٠–٩), dates → AAAA-MM-JJ (ISO et JJ/MM/AAAA tunisien), virgule décimale | 1 | T04 | [extraction/normalisation.py](extraction/normalisation.py) — 21 tests |
| T20 ✅ | Évaluation de référence de bout en bout, résultats notés | 1 | T13, T18, T19, T08 | [eval/evaluation_bout_en_bout.py](eval/evaluation_bout_en_bout.py) ; **premier résultat réel (6 documents, lecture directe, modèle Groq `openai/gpt-oss-120b`) : exactitude FR 100 %, AR 80,8 %** |

**Clé API fournie par l'utilisateur** (Groq), stockée dans `.env` (non commité). Le nom de
modèle par défaut initialement prévu (`llama-3.3-70b-versatile`) n'existait plus sur ce
compte ; remplacé par `openai/gpt-oss-120b`, disponible et fonctionnel — **à revérifier
par l'étudiant**, les offres gratuites évoluent. Quota observé : 8000 tokens/minute, ce
qui a motivé une pause/nouvelle tentative automatique sur erreur de quota (T20) et un
compactage du JSON des exemples dans le prompt (T17) pour réduire la consommation.

**Limitation découverte durant T20, à retenir pour le rapport de stage (S5)** : le
générateur de PDF (T06) ne produit pas une couche texte « logique » correcte pour
l'arabe (glyphes sous forme présentative, cf. docs/CAHIER_DES_CHARGES.md, section
« Limitation connue du générateur de données »), ce qui dégrade artificiellement les
résultats `texte_direct` en arabe. Le chemin OCR n'est pas affecté. À distinguer
clairement, dans l'analyse d'erreurs finale, de la difficulté réelle d'extraction
sémantique en arabe par le LLM.

---

## S4 — Validation, stockage, API (5 j) — EF-07 à EF-11 · **jalon MVP ✅ validé** (202 tests, ruff propre)

| ID | Tâche | Estim. | Dépend de | Critère de fin |
|---|---|---|---|---|
| T21 🔴 ✅ | Règles métier : HT = Σ lignes, TVA = HT × taux, TTC = HT + TVA + timbre (les règles de format par champ — matricule fiscal, taux de TVA, date — sont déjà dans le schéma Pydantic, T04) | 1 | T04 | [validation/regles.py](validation/regles.py) — EF-07 ; 9 tests |
| T22 🔴 ✅ | Score de confiance par champ, `regles_echouees`, `necessite_relecture` (seuil 0,80) | 0,5 | T21, T13 | [validation/score.py](validation/score.py) — EF-07, EF-08 ; 9 tests |
| T23 🔴 ✅ | Modèles SQLAlchemy (documents, champs, journal), SQLite en dev, PostgreSQL dans Docker | 1 | T01 | [storage/modeles.py](storage/modeles.py) — EF-09 ; 6 tests, vérifié avec un vrai PostgreSQL |
| T24 🔴 ✅ | Service pipeline de bout en bout : lecture → extraction → validation → enregistrement, avec `duree_traitement_ms` | 0,5 | T13, T18, T22, T23 | [api/pipeline.py](api/pipeline.py) — 4 tests |
| T25 🔴 ✅ | FastAPI : `POST /documents` (BackgroundTasks, retourne un id), `GET /documents/{id}` (statut + résultat), gestion des erreurs | 1 | T24 | [api/main.py](api/main.py) — EF-10, EF-11 ; Swagger à jour ; vérifié avec un serveur uvicorn réel et un vrai appel Groq (2.8s, score 1.0) |
| T26 ✅ | `docker compose up` complet (API + PostgreSQL), test de fumée | 0,5 | T25, T02 | Vérifié réellement : build + up, upload d'un document via l'API conteneurisée, traitement complet (vrai Groq, vrai PostgreSQL), aucune erreur en log. Bug trouvé et corrigé en cours de route (variable d'environnement vide prise pour un nom de modèle valide) |
| T27 ✅ | Test de bout en bout du MVP | 0,5 | T26 | [tests/test_mvp_e2e.py](tests/test_mvp_e2e.py) — chaque exigence EF-01 à EF-11 tracée explicitement ; chemin `texte_direct` testé localement, chemin OCR vérifié réellement en conteneur Docker (Tesseract) |

**🎯 Jalon MVP validé** : le produit minimum viable (EF-01 à EF-11) fonctionne de bout en
bout — accepter un document, détecter texte direct/scan, OCR si besoin, détecter la
langue, extraire via LLM avec relance sur sortie non conforme, valider et scorer,
enregistrer en base, exposer via API REST documentée. Vérifié avec de vraies
dépendances (Tesseract, PostgreSQL, API Groq), pas seulement des simulations.

---

## S5 — Interface et évaluation (5 j) — EF-12 à EF-14, objectif 2 · ✅ terminée (254 tests, ruff propre)

| ID | Tâche | Estim. | Dépend de | Critère de fin |
|---|---|---|---|---|
| T28 ✅ | `GET /documents` : historique paginé et filtrable | 0,5 | T25 | [api/main.py](api/main.py) — EF-12 ; 8 tests |
| T29 ✅ | `PATCH /documents/{id}/champs/{nom}` : correction manuelle, valeurs originale et corrigée conservées | 0,5 | T25 | [api/main.py](api/main.py) — EF-13 (côté API) ; 5 tests |
| T30 ✅ | Interface : envoi de documents, vue du résultat, champs sous le seuil surlignés, correction — d'abord en Streamlit, remplacée par un site web (`web/`) servi par l'API : dépôt multiple, relecture côte à côte, validation, historique filtrable, analyses | 1,5 | T28, T29 | [web/](web/) — EF-13 (côté interface) ; fonctions pures testées (`node --test`), 6 tests d'API, vérifié dans un navigateur réel (dépôt, correction, lignes, validation) |
| T31 ✅ | Tableau de bord : volume traité, taux de réussite par champ, comparaison par langue | 0,5 | T30 | [api/statistiques.py](api/statistiques.py) — EF-14 ; 16 tests, vérifié visuellement avec 3 documents réels |
| T32 🔴 ✅ | Évaluation complète + analyse d'erreurs : chaque erreur classée en OCR / LLM / normalisation / validation | 1,5 | T27 | [eval/analyse_erreurs.py](eval/analyse_erreurs.py) + [eval/executer_evaluation.py](eval/executer_evaluation.py) — **8 documents réels (Docker, vrai Groq) : exactitude 91,8 % (FR 99,0 %, AR 76,9 %) ; sur 15 erreurs, 9 « génération » (artefact connu), 5 « OCR », 1 seule « LLM »** — voir docs/CAHIER_DES_CHARGES.md |
| T33 ✅ | Calibration du seuil : précision et rappel du drapeau de relecture, ajustement de la valeur 0,80 | 0,5 | T32 | [eval/calibration_seuil.py](eval/calibration_seuil.py) — **constat réel (12 documents, 234 mesures) : au seuil 0,80, rappel de seulement 12 % ; F1 optimal à 0,90 (rappel 52 %)** — voir docs/CAHIER_DES_CHARGES.md pour l'explication et la recommandation |

---

## S6 — Finalisation (5 j)

| ID | Tâche | Estim. | Dépend de | Critère de fin |
|---|---|---|---|---|
| T34 ⚪ ✅ | Export CSV / Excel | 0,5 | T28 | [api/export.py](api/export.py) — EF-15 ; 16 tests, boutons de téléchargement dans la liste des factures |
| T35 ⚪ ✅ | Traitement par lot | 0,5 | T25 | [api/main.py](api/main.py) — EF-16 ; `POST /documents/lot` ; 4 tests, vérifié réellement (2 PDF + 1 fichier invalide, les deux PDF traités, le fichier invalide rejeté sans bloquer les autres) |
| T36 ✅ | Couverture de tests, nettoyage du code, README (installation, usage, architecture) | 1 | — | [README.md](README.md) — 278 tests, couverture 94 % (`pytest --cov`), code mort retiré (`storage/database.py`) |
| T37 | Rapport de stage | 2 | T32, T33 | Exigences tracées vers les tests et les résultats — **reporté, à faire séparément à la demande de l'utilisateur** |
| T38 | Diapositives et démonstration de soutenance | 1 | T37 | Démo répétée de bout en bout — **reporté avec T37** |

**Extensions après S6** (hors cahier des charges initial) :

| Tâche | Contenu | Réalisation |
|---|---|---|
| X1 ✅ | Interface web (remplace Streamlit) | [web/](web/) |
| X2 ✅ | Vues SQL et guide Power BI | [storage/vues_bi.py](storage/vues_bi.py), [docs/POWER_BI.md](docs/POWER_BI.md) — vues vérifiées sur PostgreSQL réel |
| X3 ✅ | Détection d'anomalies (doublons, montants, prix) | [api/anomalies.py](api/anomalies.py) — `GET /anomalies`, 8 tests |
| X4 ✅ | Assistant IA : question en langage naturel → plan JSON validé → calcul local | [api/assistant.py](api/assistant.py) — `POST /assistant`, 17 tests ; vérifié avec Groq (FR, AR, question hors sujet refusée) |
| X5 ✅ | Relancer / supprimer une facture, aperçu en images | `POST /documents/{id}/relancer`, `DELETE /documents/{id}`, `GET /documents/{id}/pages/{n}.png` — 7 tests ; correction d'un défaut du cache (une sortie LLM invalide n'est plus rejouée) |
| X6 ✅ | File d'attente (simultanéité bornée, reprise automatique après dépassement de quota) et intégration continue GitHub Actions | [api/main.py](api/main.py), [.github/workflows/ci.yml](.github/workflows/ci.yml) — 6 tests ; la recette CI a été rejouée dans un conteneur Linux vierge, ce qui a révélé et fait corriger deux défauts de copie neuve (dossier `data/` absent, clé d'API exigée trop tôt) |
| X7 ✅ | Reprise après redémarrage : les factures restées « en cours » passent en échec au démarrage (relançables) | [api/pipeline.py](api/pipeline.py) — 1 test ; vérifié sur PostgreSQL réel (insertion d'une facture bloquée, redémarrage du conteneur) |
| X8 ✅ | Corrections issues de l'audit : file d'attente respectant l'attente indiquée par Groq (6 reprises, une lecture à la fois), taille maximale et validation des fichiers à l'envoi, plafond de pagination, mot de passe d'accès optionnel, README à jour | [api/main.py](api/main.py), [extraction/client_llm.py](extraction/client_llm.py), [ingestion/detection.py](ingestion/detection.py) — 15 tests |

Marge : T34 et T35 étaient les premières tâches à sacrifier en cas de retard — finalement faites, aucun retard constaté.

**Code terminé (S1-S6 hors T37/T38)** : les 36 tâches de code du projet sont faites,
testées et, pour chacune, vérifiées en conditions réelles au moins une fois (Tesseract,
PostgreSQL, Docker, API LLM réelle). Reste T37 (rapport de stage) et T38 (soutenance),
volontairement reportés — de la rédaction, pas du code.

---

## Chemin critique

T01 → T04 → T06 → T08 → T09/T11 → T13 → T17 → T18 → T21 → T22 → T24 → T25 → T27 (MVP) → T32 → T37

## Risques et parades

| Risque | Parade |
|---|---|
| Rendu arabe incorrect dans ReportLab (T06) | Tester la police et le reshaping dès le jour 1 de S1 |
| Quotas gratuits Gemini/Groq épuisés | Cache (T16), relances limitées, deux fournisseurs possibles (T15) |
| OCR arabe très faible | Prétraitement (T10) ; c'est aussi un résultat à analyser, pas un échec |
| S4 en retard | Garder SQLite et un seul endpoint si nécessaire ; l'interface (S5) peut appeler le pipeline directement |
