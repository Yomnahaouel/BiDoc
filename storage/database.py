"""Connexion à la base de données (T23).

SQLite en développement (valeur par défaut), PostgreSQL en conteneur
(`DATABASE_URL`, cf. docker-compose.yml et .env.example).
"""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from storage.modeles import Base
from storage.vues_bi import creer_vues_bi

URL_PAR_DEFAUT = "sqlite:///./data/bidoc.db"


def obtenir_url_base_donnees() -> str:
    return os.environ.get("DATABASE_URL", URL_PAR_DEFAUT)


def creer_moteur(url: str | None = None) -> Engine:
    url = url or obtenir_url_base_donnees()
    # SQLite n'autorise par défaut qu'un seul thread par connexion ; FastAPI
    # peut traiter une requête sur un thread différent de celui qui a ouvert
    # la session (cf. T25).
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    if url.startswith("sqlite:///") and ":memory:" not in url:
        # Une copie neuve du dépôt n'a pas le dossier data/ (non versionné) :
        # sans lui, SQLite ne peut pas créer son fichier.
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, connect_args=connect_args)


def creer_fabrique_session(moteur: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=moteur, autoflush=False, autocommit=False)


def _ajouter_colonnes_manquantes(moteur: Engine) -> None:
    """Mini-migration : `create_all` crée les tables absentes mais n'ajoute
    jamais une colonne à une table déjà existante. Une base créée par une
    version antérieure (ex. le volume PostgreSQL d'un utilisateur) n'aurait
    donc pas les colonnes ajoutées depuis, et chaque requête échouerait.
    Compare le modèle à la base et ajoute (nullable) ce qui manque."""
    inspecteur = inspect(moteur)
    with moteur.begin() as connexion:
        for table in Base.metadata.sorted_tables:
            if not inspecteur.has_table(table.name):
                continue
            existantes = {c["name"] for c in inspecteur.get_columns(table.name)}
            for colonne in table.columns:
                if colonne.name in existantes:
                    continue
                type_sql = colonne.type.compile(dialect=moteur.dialect)
                connexion.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {colonne.name} {type_sql}'))


def initialiser_base(moteur: Engine) -> None:
    Base.metadata.create_all(bind=moteur)
    _ajouter_colonnes_manquantes(moteur)
    creer_vues_bi(moteur)
