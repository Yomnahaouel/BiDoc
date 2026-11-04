# BiDoc — Extraction d'informations sur factures bilingues FR/AR

Pipeline qui extrait des informations structurées de factures en français et en arabe,
les valide avec un score de confiance par champ, et les expose via une API REST.

Voir [TACHES.md](TACHES.md) pour le détail des tâches et le planning.

## Structure du projet

```
ingestion/    détection de format, extraction de la couche texte, rasterisation
ocr/          prétraitement d'image et reconnaissance optique (Tesseract)
extraction/   appel au LLM, prompt, validation Pydantic, normalisation
validation/   règles métier, score de confiance
storage/      modèles SQLAlchemy, accès base de données
api/          FastAPI (points d'entrée REST)
ui/           interface Streamlit (relecture, tableau de bord)
eval/         génération du jeu de données synthétique, scripts d'évaluation
tests/        tests pytest, un sous-dossier par module
data/         jeu de données généré et base SQLite locale (non versionnés)
```

## Installation

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env
```

Renseigner les clés d'API dans `.env` (Gemini ou Groq).

## Tests

```bash
pytest
```

## Lancer en local avec Docker

```bash
docker compose up --build
```

L'API est alors disponible sur `http://localhost:8000` (documentation Swagger sur
`/docs`).

## Interface de relecture (Streamlit)

L'API doit tourner au préalable (localement ou via Docker). Dans un second terminal :

```bash
streamlit run ui/app.py
```

L'interface se connecte à l'API via `API_BASE_URL` (`.env`, par défaut
`http://localhost:8000`).

## État du projet

En cours — voir [TACHES.md](TACHES.md) pour l'avancement par semaine (S1 à S6).
