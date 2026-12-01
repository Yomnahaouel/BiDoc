"""Modèles SQLAlchemy (T23, EF-09) : documents, champs extraits, journal.

Trois tables, conformément à EF-09 (« enregistrer en base le document, les
champs extraits et le journal du traitement ») :

- `Document` : métadonnées d'un traitement (fichier, langue, méthode de
  lecture, confiance OCR, statut).
- `Champ` : une ligne par champ extrait d'un document (plutôt qu'un seul
  blob JSON), pour permettre directement la correction manuelle par champ
  (EF-13, S5) et le tableau de bord de qualité par champ (EF-14, S5) sans
  reconception ultérieure.
- `EvenementJournal` : trace des étapes du traitement (ingestion, OCR,
  extraction, validation), avec niveau et message — le « journal » d'EF-09.
"""

from __future__ import annotations

import datetime
import enum

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _maintenant() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


class StatutDocument(str, enum.Enum):
    EN_COURS = "en_cours"
    TERMINE = "termine"
    ECHEC = "echec"


class NiveauJournal(str, enum.Enum):
    INFO = "info"
    AVERTISSEMENT = "avertissement"
    ERREUR = "erreur"


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Identifiant exposé par l'API (EF-10, EF-11) : découplé de la clé
    # primaire interne, pour ne jamais exposer un identifiant séquentiel.
    identifiant_public: Mapped[str] = mapped_column(unique=True, index=True)

    nom_fichier: Mapped[str]
    type_fichier: Mapped[str]
    langue: Mapped[str | None] = mapped_column(default=None)
    methode_lecture: Mapped[str | None] = mapped_column(default=None)
    confiance_ocr: Mapped[float | None] = mapped_column(default=None)
    necessite_relecture: Mapped[bool] = mapped_column(default=False)
    duree_traitement_ms: Mapped[int | None] = mapped_column(default=None)
    statut: Mapped[StatutDocument] = mapped_column(SAEnum(StatutDocument), default=StatutDocument.EN_COURS)
    message_erreur: Mapped[str | None] = mapped_column(default=None)
    cree_le: Mapped[datetime.datetime] = mapped_column(default=_maintenant)
    # Validation humaine : une facture relue et approuvée par un employé.
    # Distinct du statut technique (termine/echec) : une facture "terminée"
    # par le pipeline n'est pas pour autant vérifiée par quelqu'un.
    valide_le: Mapped[datetime.datetime | None] = mapped_column(default=None)
    valide_par: Mapped[str | None] = mapped_column(default=None)

    champs: Mapped[list[Champ]] = relationship(back_populates="document", cascade="all, delete-orphan")
    evenements: Mapped[list[EvenementJournal]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Champ(Base):
    __tablename__ = "champs"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    nom: Mapped[str]
    # Valeur sérialisée en texte (JSON pour les structures comme "lignes").
    valeur: Mapped[str | None] = mapped_column(default=None)
    confiance: Mapped[float | None] = mapped_column(default=None)
    # Correction manuelle (EF-13, S5) : la valeur d'origine est conservée
    # dans `valeur`, la correction dans `valeur_corrigee`, jamais écrasée.
    valeur_corrigee: Mapped[str | None] = mapped_column(default=None)

    document: Mapped[Document] = relationship(back_populates="champs")


class EvenementJournal(Base):
    __tablename__ = "evenements_journal"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    horodatage: Mapped[datetime.datetime] = mapped_column(default=_maintenant)
    etape: Mapped[str]
    niveau: Mapped[NiveauJournal] = mapped_column(SAEnum(NiveauJournal), default=NiveauJournal.INFO)
    message: Mapped[str]

    document: Mapped[Document] = relationship(back_populates="evenements")
