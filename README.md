# BiDoc — Extraction d'informations sur factures bilingues FR/AR

[![CI](https://github.com/Yomnahaouel/BiDoc/actions/workflows/ci.yml/badge.svg)](https://github.com/Yomnahaouel/BiDoc/actions/workflows/ci.yml)

Pipeline qui extrait des informations structurées de factures en français et en arabe,
les valide avec un score de confiance par champ, et les expose via une API REST et une
interface de relecture.

- [TACHES.md](TACHES.md) : détail des tâches, planning, résultats obtenus semaine par
  semaine.
- [docs/CAHIER_DES_CHARGES.md](docs/CAHIER_DES_CHARGES.md) : cahier des charges complet
  (objectifs, périmètre, schéma d'extraction, protocole d'évaluation, limitations
  connues et résultats chiffrés).

## Sommaire

- [Structure du projet](#structure-du-projet)
- [Prérequis](#prérequis)
- [Installation](#installation)
- [Lancer le projet](#lancer-le-projet)
- [Utiliser l'API](#utiliser-lapi)
- [Configuration (`.env`)](#configuration-env)
- [Interface web](#interface-web)
- [Assistant IA, anomalies et Power BI](#assistant-ia-anomalies-et-power-bi)
- [Générer des factures de test](#générer-des-factures-de-test)
- [Lancer l'évaluation complète](#lancer-lévaluation-complète)
- [Tests](#tests)
- [Limitations connues](#limitations-connues)

## Structure du projet

```
ingestion/    détection de format (PDF/PNG/JPEG), extraction de la couche texte,
              rastérisation pour l'OCR
ocr/          prétraitement d'image, Tesseract, détection de la langue dominante
extraction/   client LLM (Gemini/Groq), prompt, cache, boucle de validation/relance,
              schéma Pydantic, normalisation des valeurs
validation/   règles métier (cohérence arithmétique), score de confiance par champ
storage/      modèles SQLAlchemy, connexion à la base de données
api/          FastAPI : points d'entrée REST, pipeline de bout en bout, export,
              statistiques du tableau de bord
web/          site web (HTML/CSS/JS sans dépendance, servi par l'API) : dépôt de factures,
              relecture, validation, historique, analyses
eval/         génération de factures synthétiques FR/AR, dégradation « scan »,
              scripts d'évaluation et d'analyse d'erreurs
tests/        tests pytest, organisés en miroir des dossiers ci-dessus
docs/         cahier des charges
data/         jeu de données généré, cache LLM, base SQLite locale — non versionné
```

## Prérequis

- **Python 3.11+**
- **Un compte gratuit Gemini ou Groq** (clé d'API), pour l'extraction sémantique
- **Pour lancer l'OCR en local, hors Docker** : [Tesseract OCR](https://github.com/tesseract-ocr/tesseract)
  installé, avec les modèles de langue `fra` et `ara`. Sous Windows, l'installeur
  [UB-Mannheim](https://github.com/UB-Mannheim/tesseract/wiki) propose ces modèles au
  choix de l'installation.
  **Sans Tesseract installé**, le projet reste pleinement utilisable : seule la
  bascule OCR (EF-03, documents scannés) est indisponible — la lecture directe de PDF
  texte fonctionne normalement, et les tests concernés par l'OCR sont automatiquement
  sautés (`pytest.mark.skipif`).
- **Docker et Docker Compose** (optionnel mais recommandé) : fournit Tesseract,
  PostgreSQL et les polices nécessaires sans rien installer sur la machine.

## Installation

```bash
python -m venv .venv
```

```bash
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate
```

```bash
pip install -e ".[dev]"
```

```bash
cp .env.example .env
```

Puis éditer `.env` :
- `LLM_PROVIDER` : `gemini` ou `groq`.
- `GEMINI_API_KEY` ou `GROQ_API_KEY` : la clé du fournisseur choisi.
- Les autres valeurs ont des défauts raisonnables pour un usage local (SQLite, seuil
  de confiance à 0,80). `GEMINI_MODEL` / `GROQ_MODEL` : à vérifier/ajuster, les offres
  gratuites des fournisseurs évoluent.

## Lancer le projet

### Option A — Docker (recommandé, aucune installation système requise)

```bash
docker compose up --build
```

Démarre l'API (port 8000) et PostgreSQL. L'image contient déjà Tesseract (fra + ara)
et les polices nécessaires au rendu arabe.

- Application web : [http://localhost:8000](http://localhost:8000)
- API : mêmes adresse, routes `/documents`, `/statistiques`…
- Documentation Swagger générée automatiquement : [http://localhost:8000/docs](http://localhost:8000/docs)

### Option B — En local, sans Docker

```bash
uvicorn api.main:app --reload
```

Utilise SQLite par défaut (`data/bidoc.db`, créé automatiquement). Nécessite Tesseract
installé pour la lecture de documents scannés (cf. [Prérequis](#prérequis)).

## Utiliser l'API

```bash
# Envoyer un document
curl -X POST http://localhost:8000/documents \
  -F "fichier=@facture.pdf;type=application/pdf"
# -> {"id": "...", "statut": "en_cours"}

# Consulter le résultat
curl http://localhost:8000/documents/<id>

# Envoyer plusieurs documents en une seule opération
curl -X POST http://localhost:8000/documents/lot \
  -F "fichiers=@facture1.pdf;type=application/pdf" \
  -F "fichiers=@facture2.pdf;type=application/pdf"

# Historique (paginé, filtrable par statut/langue/relecture)
curl "http://localhost:8000/documents?statut=termine&langue=ar"

# Corriger un champ manuellement
curl -X PATCH http://localhost:8000/documents/<id>/champs/numero_facture \
  -H "Content-Type: application/json" -d '{"valeur": "FAC-2026-0042"}'

# Exporter les résultats
curl "http://localhost:8000/documents/export?format=csv" -o documents.csv
curl "http://localhost:8000/documents/export?format=xlsx" -o documents.xlsx

# Statistiques du tableau de bord
curl http://localhost:8000/statistiques
```

Référence complète et interactive : `/docs` (Swagger) une fois l'API démarrée.

## Configuration (`.env`)

| Variable | Rôle | Défaut |
|---|---|---|
| `LLM_PROVIDER`, `GROQ_API_KEY` / `GEMINI_API_KEY` | Service d'IA utilisé et sa clé | — |
| `CONFIDENCE_THRESHOLD` | Seuil sous lequel un champ est « à vérifier » | `0.80` |
| `VERIFICATION_CROISEE` | Seconde extraction de contrôle (double les appels à l'IA) | `true` |
| `TRAITEMENTS_SIMULTANES` | Factures lues en même temps | `1` |
| `TAILLE_MAX_ENVOI_MO` | Taille maximale d'un fichier envoyé | `15` |
| `ACCES_MOT_DE_PASSE` | Si renseigné : le site et l'API demandent ce mot de passe (fenêtre de connexion du navigateur, nom d'utilisateur libre) | vide = accès libre |

Le fichier `.env` n'est jamais versionné. Les fichiers envoyés sont vérifiés (format, taille,
fichier non corrompu) avant d'être mis en file d'attente.

## Interface web

Le site est servi par l'API elle-même : il n'y a rien d'autre à lancer. Une fois l'API démarrée
(Docker ou local), ouvrez `http://localhost:8000`. Pages : **Accueil** (indicateurs, dépôt),
**Factures** (recherche, filtres, export CSV/Excel), **détail d'une facture** (relecture),
**Analyses**. Le code est dans `web/` (JavaScript natif, aucune étape de compilation) ;
les fonctions pures sont testées avec `node --test web/js/util.test.mjs`.

## Fonctions de l'interface

- **Dépôt** : glisser-déposer de plusieurs factures à la fois, avec suivi de chaque fichier ; la page se met à jour toute seule.
- **Relecture** : la facture d'origine à côté des champs extraits, champs modifiables, lignes de
  produits en tableau éditable.
- **Gestion** : relancer la lecture d'une facture (après un échec, par exemple) ou la supprimer ; l'aperçu de la facture d'origine est rendu en images (page par page), sans dépendre du lecteur PDF du navigateur.
- **Gros lots** : au plus `TRAITEMENTS_SIMULTANES` factures sont lues en même temps ; si le quota du service d'IA est atteint, la facture reste « en cours » et sa lecture est retentée automatiquement (3 fois).
- **Validation** : « Valider cette facture » (signée du nom saisi dans la barre latérale), annulable ;
  filtre « Validées » dans la liste des factures.
- **Analyses** : onglet *Activité* (totaux par devise, montant par mois, principaux fournisseurs
  et clients, produits les plus présents) et onglet *Qualité de la lecture*.
- **Vérification croisée** : une seconde extraction signale les champs sur lesquels deux lectures
  divergent (`VERIFICATION_CROISEE`, activée par défaut ; elle double les appels au LLM).

## Assistant IA, anomalies et Power BI

- **Assistant IA** (page *Assistant IA*) : pose une question en français ou en arabe (« total facturé par
  fournisseur », « produits les plus achetés »…). Le modèle ne fait que traduire la question en un plan
  JSON strictement validé ; c'est l'application qui calcule et rédige la réponse (aucun SQL généré, lecture
  seule, devises jamais additionnées). Code : `api/assistant.py`.
- **Anomalies** (`GET /anomalies`, affichées sur l'accueil et dans la facture) : doublons (même fournisseur et
  même numéro), montant ou prix unitaire très éloignés de l'habituel chez le même fournisseur. Statistiques
  simples, sans appel au LLM. Code : `api/anomalies.py`.
- **Power BI** : vues SQL `bi_factures` et `bi_lignes` créées automatiquement sur PostgreSQL ;
  guide pas à pas dans [docs/POWER_BI.md](docs/POWER_BI.md).

## Générer des factures de test

Aucune donnée réelle n'est utilisée dans ce projet (confidentialité) : un générateur
produit des factures synthétiques FR/AR/mixtes, avec vérité terrain, en version PDF
texte et version « scannée » dégradée.

```python
from pathlib import Path
from eval.generateur_donnees import generer_facture
from eval.rendu_pdf import generer_document
from extraction.schema import Langue

facture = generer_facture(Langue.AR)
chemin_pdf, chemin_verite = generer_document(facture, Path("data/generated/demo"), "exemple")
```

## Lancer l'évaluation complète

```bash
python -m eval.executer_evaluation 20
```

Génère 20 factures, les traite (lecture directe + OCR sur scan dégradé), calcule
l'exactitude par champ/langue/méthode, classe les erreurs détectées (OCR / LLM /
artefact de génération) et calibre le seuil de relecture. Le protocole d'évaluation du
cahier des charges vise 150 à 200 documents ; le temps d'exécution dépend du débit
autorisé par l'offre LLM gratuite utilisée. Passer `--sans-ocr` pour n'évaluer que la
lecture directe (plus rapide, ne nécessite pas Tesseract).

## Tests

```bash
pytest
```

356 tests Python (plus 14 tests JavaScript : `node --test web/js/util.test.mjs`), exécutés à chaque envoi par
l'intégration continue GitHub. Ceux qui nécessitent un vrai Tesseract sont automatiquement sautés si
l'exécutable n'est pas trouvé sur le PATH (`pytest.mark.skipif`) ; tous les modules
concernés ont été vérifiés avec un Tesseract réel dans un conteneur Docker (cf.
[TACHES.md](TACHES.md)).

```bash
pytest --cov=. --cov-report=term-missing
```

Couverture globale : 96 %.

## Limitations connues

Deux constats réels, documentés en détail dans
[docs/CAHIER_DES_CHARGES.md](docs/CAHIER_DES_CHARGES.md) :

1. **Le générateur de PDF synthétique** ne reconstruit pas de table ToUnicode pour
   l'arabe reshapé : la lecture directe (`texte_direct`) d'un PDF arabe généré par ce
   projet renvoie des glyphes déformés, pas le texte logique — un artefact du jeu de
   données de test, indépendant du pipeline réel (le chemin OCR n'est pas affecté).
2. **Le drapeau « à relire » reste imparfait.** Sans vérification croisée, le seuil 0,80 ne
   signalait que 15 % des erreurs réelles ; la seconde extraction indépendante
   (`VERIFICATION_CROISEE`, activée par défaut) porte ce rappel à 40 % (F1 de 0,25 à 0,48,
   mesure réelle sur 18 documents) au prix d'un second appel au service d'IA par facture.
   60 % des erreurs restent non signalées : les deux lectures partagent le même texte source,
   donc une erreur d'OCR n'est pas détectée.
3. **L'OCR de l'arabe scanné est la partie la plus faible** : sur un scan arabe dégradé, le
   fournisseur et plusieurs champs sont lus de travers (l'application les signale alors à
   relire). Le français scanné est lu correctement.
4. **Offre gratuite du service d'IA** : le débit (8 000 tokens/min avec Groq) borne le nombre de
   factures lues par minute. La file d'attente lit une facture à la fois et retente
   automatiquement après un dépassement de quota ; un gros lot est donc lent, pas perdu.
