# Cahier des charges — Extraction d'informations sur documents bilingues FR/AR

> Version de travail du projet, dérivée du document d'origine (`Cahier des charges —
> Extraction d'informations sur documents bilingues FR AR.pdf`, 4 nov. 2026, @yamoon).
> Les sections marquées **[Ajout]** ou **[Modifié]** corrigent les points identifiés lors
> de l'analyse initiale. Le reste reprend le document d'origine sans changement de fond.

## Résumé

Le projet livre un pipeline qui extrait des informations structurées de factures en
français et en arabe, les valide avec un score de confiance par champ, et les expose via
une API REST, avec une évaluation chiffrée de l'écart de performance entre les deux
langues.

## Contexte et objectifs

La saisie manuelle des documents commerciaux reste une tâche non outillée dans la plupart
des PME tunisiennes. Les solutions d'extraction documentaire existantes sont conçues pour
des documents anglophones et traitent mal les documents tunisiens pour trois raisons :
l'écriture arabe (droite à gauche, formes contextuelles des lettres), les formats locaux
(date JJ/MM/AAAA, séparateur décimal par virgule, dinar à trois décimales, matricule
fiscal tunisien), et l'absence de jeu de données annoté public bilingue.

### Objectifs

1. **Objectif principal** — concevoir, évaluer et déployer un pipeline qui extrait des
   informations structurées de factures en français et en arabe, avec un score de
   confiance par champ.
2. **Objectif de mesure** — quantifier l'écart de performance entre le français et
   l'arabe, et en identifier les causes par analyse d'erreurs.
3. **Objectif de livraison** — exposer le système via une API REST documentée et une
   interface de relecture, conteneurisés et reproductibles.
4. **Objectif secondaire** — produire un jeu de données annoté de documents bilingues,
   réutilisable pour des travaux ultérieurs.

## Cadre

Projet de stage d'été réalisé en autonomie, soutenu devant un jury universitaire.
Entreprise d'accueil : Codisia. Durée de réalisation : six semaines. Aucune donnée réelle
de l'entreprise n'est utilisée, pour des raisons de confidentialité.

## Périmètre

Le périmètre est volontairement resserré sur un seul type de document.

### Hypothèses de travail

- Un document contient une seule facture.
- Les documents ne dépassent pas trois pages.
- Le texte est imprimé, non manuscrit.
- Une connexion internet est disponible pour les appels au LLM.
- **[Ajout]** Une facture n'applique qu'un seul taux de TVA. Une facture multi-taux est
  hors périmètre et sera signalée comme non conforme plutôt que mal validée.

| | Inclus | Exclu |
|---|---|---|
| Types de documents | Factures d'achat et de vente | Contrats, bulletins de paie, documents manuscrits |
| Langues | Français, arabe, documents mixtes | Anglais, autres langues |
| Formats d'entrée | PDF texte, PDF scanné, PNG, JPEG | Formats bureautiques, courriels, photos très dégradées |
| Traitement | Extraction, validation, score de confiance | Rapprochement comptable, génération d'écritures |
| Interface | API REST, interface de relecture | Application mobile, intégration ERP |
| Déploiement | Conteneur Docker en local | Hébergement cloud en production, haute disponibilité |
| Modèles | Appel à un LLM par API, OCR pré-entraîné | Entraînement ou affinage d'un modèle propre |

### Évolutions possibles, hors périmètre

L'affinage d'un modèle de reconnaissance optique sur l'arabe, l'extension à d'autres
types de documents et le rapprochement automatique avec une base de commandes, pour un
projet de fin d'études.

## Exigences fonctionnelles

Chaque exigence porte un identifiant pour être tracée dans les tests et le rapport.

| Code | Exigence | Priorité |
|---|---|---|
| EF-01 | Accepter un document en PDF, PNG ou JPEG | Haute |
| EF-02 | Extraire le texte directement si le PDF contient une couche texte | Haute |
| EF-03 | Basculer automatiquement sur la reconnaissance optique si le document est une image | Haute |
| EF-04 | Détecter la langue dominante du document et choisir le modèle OCR correspondant | Haute |
| EF-05 | Extraire les champs définis au schéma d'extraction, dans un objet JSON conforme | Haute |
| EF-06 | Rejeter et relancer toute sortie du LLM non conforme au schéma | Haute |
| EF-07 | Appliquer les règles de validation métier et calculer un score de confiance par champ | Haute |
| EF-08 | Marquer pour relecture humaine tout champ sous le seuil de confiance | Haute |
| EF-09 | Enregistrer en base le document, les champs extraits et le journal du traitement | Haute |
| EF-10 | Exposer un point d'entrée d'envoi de document retournant un identifiant de traitement | Haute |
| EF-11 | Exposer un point d'entrée de consultation d'un résultat par identifiant | Haute |
| EF-12 | Exposer un point d'entrée de listage de l'historique des traitements | Moyenne |
| EF-13 | Permettre la correction manuelle d'un champ via l'interface, et la conserver | Moyenne |
| EF-14 | Afficher un tableau de bord de qualité : volume traité, taux de réussite par champ, comparaison par langue | Moyenne |
| EF-15 | Exporter les résultats en CSV ou Excel | Basse |
| EF-16 | Traiter un lot de documents en une seule opération | Basse |

Les exigences de priorité haute constituent le produit minimum viable et doivent être
livrées avant la semaine 5 (fin de la semaine 4 du planning interne). Les exigences
basses ne sont tentées que si le planning le permet.

**[Ajout] EF-17** (Moyenne) — Normaliser les chiffres arabo-indiens (٠-٩) en chiffres
latins avant toute validation de montant ou de date.

**[Ajout] EF-18** (Haute) — Mettre en cache les réponses du LLM par empreinte du texte
d'entrée, pour limiter la consommation des quotas gratuits pendant l'évaluation.

## Technologies retenues

Le critère de sélection est double : reproductibilité sur une machine d'étudiant, et
valeur du choix sur le marché de l'emploi.

| Couche | Technologie | Justification |
|---|---|---|
| Langage | Python 3.11+ | Exigé dans toutes les offres data et IA |
| Lecture PDF | pypdf | Léger, suffisant pour l'extraction de couche texte |
| Rasterisation PDF → image | **[Ajout]** pypdfium2 | Installation pip pure, sans dépendance système externe (contrairement à poppler) |
| Reconnaissance optique | Tesseract via pytesseract, modèles fra et ara | Gratuit, hors ligne, seul moteur libre avec un modèle arabe exploitable |
| Prétraitement image | OpenCV, Pillow | Redressement, binarisation, correction de contraste avant OCR |
| Génération de documents | ReportLab, arabic-reshaper, python-bidi | Rendu correct de l'arabe en PDF |
| Contrat de sortie | Pydantic v2 | Valide et contraint la sortie du LLM |
| Extraction sémantique | API LLM (Gemini ou Groq, offres gratuites) | Pas de carte bancaire requise ; résiste à la variabilité des mises en page |
| Base de données | PostgreSQL, SQLAlchemy | SQLite accepté en développement |
| API | FastAPI, Uvicorn | Documentation Swagger automatique |
| Interface | Site web (HTML/CSS/JS) servi par l'API | Remplace une première version Streamlit, jugée peu adaptée à un usage métier |
| Tests | pytest | Tests unitaires par couche |
| Conteneurisation | Docker, Docker Compose | Reproductibilité |
| Versionnement | Git, GitHub | Livrable consultable par un recruteur |

### Choix écartés, et pourquoi

- **LangChain** — écarté au profit d'appels directs ; nuit à la compréhension et à la
  défense du projet en soutenance.
- **LayoutLM, Donut** — écartés car ils exigent un affinage sur des milliers de documents
  annotés, hors périmètre de six semaines.
- **Azure Document Intelligence, AWS Textract** — écartés pour coût, support limité de
  l'arabe, et absence de valeur pédagogique.
- **Expressions régulières seules** — écartées car elles échouent au changement de mise
  en page ; conservées dans la couche de validation pour contrôler des formats connus.
- **[Ajout] poppler-utils / pdf2image** — écarté au profit de pypdfium2, pour éviter une
  dépendance système absente par défaut sous Windows.

## Schéma d'extraction

Le schéma est le contrat du système. Implémenté en Pydantic v2.

| Champ | Type | Obligatoire | Règle de validation |
|---|---|---|---|
| type_document | énumération | oui | facture, devis ou reçu |
| langue | énumération | oui | fr, ar ou mixte |
| fournisseur_nom | texte | oui | non vide, 2 à 120 caractères |
| fournisseur_matricule_fiscal | texte | non | format tunisien, contrôlable par expression régulière |
| numero_facture | texte | oui | non vide |
| date_emission | date | oui | normalisée en AAAA-MM-JJ ; comprise entre 2015 et l'année en cours |
| client_nom | texte | non | — |
| lignes | liste d'objets | non | chaque ligne : désignation, quantité, prix unitaire, montant |
| sous_total_ht | décimal | oui | positif ; égal à la somme des montants de lignes si les lignes sont présentes |
| taux_tva | décimal | oui | appartient à l'ensemble {0, 7, 13, 19} |
| montant_tva | décimal | oui | égal à sous_total_ht × taux_tva, à la tolérance près (voir ci-dessous) |
| **[Ajout]** timbre_fiscal | décimal | non | 0 ou 1,000 TND ; absent ou nul pour les devis |
| total_ttc | décimal | oui | égal à sous_total_ht + montant_tva + timbre_fiscal, à la tolérance près |
| devise | énumération | oui | TND, EUR ou USD |

**[Modifié] Tolérance des règles arithmétiques, par devise :**

| Devise | Décimales | Tolérance |
|---|---|---|
| TND | 3 | 0,001 |
| EUR | 2 | 0,01 |
| USD | 2 | 0,01 |

### Champs calculés par le système

| Champ | Type | Rôle |
|---|---|---|
| confiance | objet | un score entre 0 et 1 par champ extrait |
| necessite_relecture | booléen | vrai si au moins un champ passe sous le seuil |
| regles_echouees | liste de texte | identifiants des règles de validation non satisfaites |
| duree_traitement_ms | entier | mesure de performance, alimentée dans le journal |
| methode_lecture | énumération | texte_direct ou ocr ; sert à l'analyse d'erreurs |

### Logique du score de confiance

Le score part de 1,0 et subit des pénalités cumulatives, plancher à 0.

**[Ajout] Barème de départ** (ajustable après l'évaluation, section ci-dessous) :

| Pénalité | Valeur |
|---|---|
| Champ obligatoire absent | −0,50 |
| Échec d'une règle de cohérence arithmétique | −0,30 |
| Format non reconnu (ex. matricule fiscal, date) | −0,20 |
| Valeur issue d'une page lue par OCR dont la confiance moyenne est faible (< 0,70) | −0,15 |

Le seuil de déclenchement de la relecture est fixé à 0,80 et sera ajusté d'après les
résultats de l'évaluation (précision/rappel du drapeau de relecture, voir ci-dessous).

Les trois règles arithmétiques sur `sous_total_ht`, `montant_tva` et `total_ttc`
constituent le mécanisme de contrôle le plus fiable du système.

## [Ajout] Protocole d'évaluation

Répond à l'objectif de mesure (objectif 2).

### Jeu de test

- Environ 150 à 200 factures synthétiques, générées avec vérité terrain connue
  (objectif secondaire 4).
- Répartition équilibrée : ~40 % français, ~40 % arabe, ~20 % mixte.
- Pour chaque facture, deux versions : lecture directe (PDF texte) et lecture par OCR
  (version « scannée » dégradée : rotation, bruit, flou, compression).

### Métriques

1. **Exactitude par champ** (`exact match` après normalisation) — calculée séparément
   pour le français, l'arabe et le mixte, et pour chaque méthode de lecture
   (`texte_direct` vs `ocr`).
2. **Taux d'erreur de caractères (CER)** en sortie d'OCR, par langue.
3. **Précision et rappel du drapeau `necessite_relecture`** par rapport à un jugement de
   référence (champ réellement correct ou non), pour calibrer le seuil de 0,80.
4. **Taux de détection des erreurs par les règles arithmétiques** (combien d'erreurs
   d'extraction injectées sont effectivement détectées sans intervention humaine).

### Analyse d'erreurs

Chaque erreur observée est classée dans une seule des quatre catégories : OCR (texte
source mal reconnu), LLM (texte source correct, extraction erronée), normalisation
(valeur extraite correcte mais mal convertie), validation (règle de validation elle-même
incorrecte ou trop stricte). Cette classification sert à expliquer l'écart FR/AR, pas
seulement à le mesurer.

### [Ajout] Limitation connue du générateur de données (catégorie « génération »)

Une cinquième catégorie d'erreur, propre au jeu de données synthétique, doit être
distinguée des quatre précédentes lors de l'analyse : les PDF générés par
`eval/rendu_pdf.py` dessinent le texte arabe sous forme reshapée/bidi (glyphes
présentatifs), nécessaire à un rendu visuel correct avec ReportLab, qui ne fournit
pas de moteur de mise en forme complexe (text shaping) pour l'arabe. Un vrai PDF
« texte_direct » (produit par un traitement de texte) embarque normalement une table
ToUnicode qui fait correspondre ces glyphes à leur caractère logique d'origine ; notre
générateur ne la reconstruit pas. En conséquence, `extraire_texte_direct()` (EF-02) sur
un PDF arabe synthétique renvoie les glyphes présentatifs tels quels, pas le texte
logique — une entrée dégradée pour le LLM, indépendante de sa capacité réelle
d'extraction sémantique en arabe.

Constaté expérimentalement (T20, évaluation de référence sur 6 documents, lecture
directe uniquement) : exactitude globale FR 100 %, AR 80,8 %, avec les champs
`client_nom`, `langue` et `fournisseur_nom` les plus touchés — précisément les champs
textuels arabes les plus longs, donc les plus affectés par la déformation des glyphes.
Le chemin OCR (T11-T14), qui ne dépend pas de la couche texte du PDF mais du rendu
visuel rastérisé, n'est pas affecté par cette limitation.

À mentionner explicitement dans le rapport de stage (S5) : l'écart FR/AR mesuré côté
`texte_direct` sur le jeu synthétique majore donc artificiellement la difficulté
d'extraction sémantique arabe par rapport à un vrai document texte arabe bien formé.

**[Ajout T32] Confirmation sur une évaluation complète (texte direct + OCR), avec
classification automatique des erreurs** (eval/analyse_erreurs.py) : 8 documents, 14
mesures obtenues sur 16 tentatives, exactitude globale 91,8 % (FR 99,0 %, mixte 92,3 %,
AR 76,9 %). Sur les 15 erreurs détectées, la classification automatique répartit : **9
« génération »** (l'artefact ci-dessus, uniquement sur des champs textuels arabes en
lecture directe), **5 « OCR »** (valeur absente du texte reconnu — une vraie difficulté
de reconnaissance, cohérente avec le CER mesuré en S2, T14), et **1 seule « LLM »**
(une erreur d'extraction au sens strict, le texte source contenait la bonne valeur).

Conclusion pour le rapport : une fois les artefacts de génération et les erreurs
d'OCR mis de côté, le LLM extrait correctement la quasi-totalité des champs, y compris
en arabe. L'essentiel de l'écart FR/AR mesuré ne vient donc pas d'une difficulté
d'extraction sémantique du LLM, mais de deux facteurs en amont : la qualité de l'OCR
sur l'arabe, et une limitation du générateur de données synthétiques (pas du pipeline
réel). Champs les plus touchés, tous champs textuels confondus :
`fournisseur_nom` (64,3 %), `client_nom` et `fournisseur_matricule_fiscal` (78,6 %
chacun), `langue` (78,6 %) — tous les champs numériques/structurés (montants, dates,
taux) sont à 100 %, grâce au contrôle arithmétique (T21) et à la validation stricte du
schéma (T04).

**[Ajout T33] Calibration du seuil de relecture, sur un second échantillon (12
documents, 234 mesures, texte direct + OCR)** : exactitude globale 85,9 % (FR 99,0 %,
mixte 80,8 %, AR 74,0 %), cohérent avec le premier échantillon (T32). Précision et
rappel du drapeau `necessite_relecture` par rapport à l'exactitude réelle, pour
plusieurs seuils candidats :

| Seuil | Précision | Rappel | F1 |
|---|---|---|---|
| 0,70 – 0,85 | 0,80 | **0,12** | 0,21 |
| 0,90 | 0,33 | 0,52 | **0,40** |

**Constat important** : au seuil actuel de 0,80, le rappel n'est que de 12 % — la
quasi-totalité des erreurs réelles ne sont *pas* signalées pour relecture. Le F1
optimal sur cet échantillon est atteint à 0,90 (meilleur compromis précision/rappel),
mais au prix d'une précision plus faible (plus de champs corrects signalés à tort).

**Explication** : le barème de score (EF-07) pénalise l'échec d'une règle arithmétique
et une confiance OCR faible, mais n'a aucun signal direct pour juger si un champ
*textuel* (nom de fournisseur, de client) a été correctement extrait — ce sont
justement les champs les plus sujets à erreur (cf. T32). Un champ textuel peut donc
être faux tout en gardant un score de 1,0, d'où le faible rappel observé.

**Recommandation** : relever le seuil par défaut à 0,90 une fois confirmé sur le jeu
complet (150-200 documents, cf. `eval/executer_evaluation.py`) ; la valeur `0.80`
(validation/score.py, `SEUIL_RELECTURE`) n'a pas été modifiée dans le code à partir de
ce seul échantillon de 12 documents — trop petit pour une décision définitive, mais
assez clair pour orienter la suite. Une piste d'amélioration plus structurelle, hors
périmètre des six semaines : un second signal de confiance sur les champs textuels
(ex. un second appel LLM de vérification croisée), que le score actuel ne peut pas
fournir par construction.

**[Ajout] Vérification croisée du score de confiance (mesure avant/après).** Pour
répondre au constat de T33 (le drapeau de relecture manquait la plupart des erreurs sur
les champs textuels), une seconde extraction indépendante est lancée avec un prompt
formulé différemment (`extraction/verification.py`) ; un champ sur lequel les deux
réponses divergent reçoit une pénalité de 0,40 et passe sous le seuil de relecture.
Mesure réelle (Docker, Groq, 18 documents vérifiés, mêmes prédictions dans les deux
cas, seul le score change), seuil 0,80 :

| Score | Précision | Rappel | F1 |
|---|---|---|---|
| Sans vérification croisée | 0,75 | 0,15 | 0,25 |
| Avec vérification croisée | 0,62 | **0,40** | **0,48** |

Le rappel est multiplié par environ 2,7 et le F1 par 1,9, au prix d'une précision plus
faible (davantage de champs corrects signalés à tort). **Ce n'est pas résolu pour
autant** : 60 % des erreurs restent non signalées. Raison structurelle : les deux
extractions lisent le *même texte source*. Quand l'erreur vient de la lecture (OCR
défaillant, texte arabe déformé du générateur synthétique), les deux passes se
trompent de la même façon et concordent, donc rien n'est signalé. La vérification
croisée détecte les erreurs du LLM, pas celles du texte qu'on lui donne. Échantillon
petit (18 documents, 20 erreurs) : à confirmer sur le jeu complet. Coût : un second
appel LLM par document, désactivable (`VERIFICATION_CROISEE=false`). Au passage, 5 documents
sur 23 n'ont pas pu être vérifiés (quota de l'offre gratuite) : aucune pénalité n'est
alors appliquée, une vérification manquante n'étant pas une preuve d'erreur.

## Suivi

Le détail opérationnel (tâches, estimations, dépendances, planning par semaine) est
tenu dans [`TACHES.md`](../TACHES.md), à la racine du projet.
