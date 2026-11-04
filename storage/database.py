"""Connexion à la base de données (T23).

SQLite en développement (valeur par défaut), PostgreSQL en conteneur
(`DATABASE_URL`, cf. docker-compose.yml et .env.example).
"""

from __future__ import annotations

import os
from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from storage.modeles import Base

URL_PAR_DEFAUT = "sqlite:///./data/bidoc.db"


def obtenir_url_base_donnees() -> str:
    return os.environ.get("DATABASE_URL", URL_PAR_DEFAUT)


def creer_moteur(url: str | None = None) -> Engine:
    url = url or obtenir_url_base_donnees()
    # SQLite n'autorise par défaut qu'un seul thread par connexion ; FastAPI
    # peut traiter une requête sur un thread différent de celui qui a ouvert
    # la session (cf. T25).
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


def creer_fabrique_session(moteur: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=moteur, autoflush=False, autocommit=False)


def initialiser_base(moteur: Engine) -> None:
    Base.metadata.create_all(bind=moteur)


def obtenir_session(fabrique: sessionmaker[Session]) -> Generator[Session]:
    """Générateur de session, utilisable comme dépendance FastAPI (T25) :
    ouvre une session, la ferme systématiquement après usage."""
    session = fabrique()
    try:
        yield session
    finally:
        session.close()
