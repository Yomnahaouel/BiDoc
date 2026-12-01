"""Interface de relecture Streamlit (T30, EF-13 — volet interface).

Consomme l'API REST (T25-T29) par HTTP, sans accès direct à la base de
données : l'interface et l'API peuvent tourner sur des machines séparées,
et toute la logique métier reste dans l'API (pas dupliquée ici).

Les fonctions utilitaires (sans appel `st.*`) sont séparées du flux de page
pour rester testables sans navigateur, via `streamlit.testing.v1.AppTest`.
"""

from __future__ import annotations

import os
from typing import Any

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

SEUIL_RELECTURE_AFFICHAGE = float(os.environ.get("CONFIDENCE_THRESHOLD", "0.80"))


def construire_url_api() -> str:
    """URL de base de l'API. Volontairement distincte de `API_HOST` (qui
    sert à *lier* le serveur FastAPI, souvent `0.0.0.0`, non joignable en
    tant que cible côté client) : `API_BASE_URL` est l'adresse à laquelle
    l'interface, elle, doit se connecter."""
    return os.environ.get("API_BASE_URL", "http://localhost:8000")


def est_sous_le_seuil(confiance: float | None, seuil: float = SEUIL_RELECTURE_AFFICHAGE) -> bool:
    return confiance is not None and confiance < seuil


def valeur_a_afficher(champ: dict[str, Any]) -> Any:
    """La valeur corrigée prévaut sur la valeur extraite, si elle existe."""
    return champ["valeur_corrigee"] if champ.get("valeur_corrigee") is not None else champ.get("valeur")


def envoyer_document(url_api: str, nom_fichier: str, contenu: bytes) -> dict[str, Any]:
    reponse = requests.post(f"{url_api}/documents", files={"fichier": (nom_fichier, contenu)})
    reponse.raise_for_status()
    return reponse.json()


def consulter_document(url_api: str, identifiant: str) -> dict[str, Any] | None:
    reponse = requests.get(f"{url_api}/documents/{identifiant}")
    if reponse.status_code == 404:
        return None
    reponse.raise_for_status()
    return reponse.json()


def lister_historique(url_api: str, **filtres: Any) -> dict[str, Any]:
    reponse = requests.get(f"{url_api}/documents", params=filtres)
    reponse.raise_for_status()
    return reponse.json()


def obtenir_statistiques(url_api: str) -> dict[str, Any]:
    reponse = requests.get(f"{url_api}/statistiques")
    reponse.raise_for_status()
    return reponse.json()


def telecharger_export(url_api: str, format_export: str, **filtres: Any) -> bytes:
    reponse = requests.get(f"{url_api}/documents/export", params={"format": format_export, **filtres})
    reponse.raise_for_status()
    return reponse.content


def corriger_champ(url_api: str, identifiant: str, nom_champ: str, valeur: Any) -> dict[str, Any]:
    reponse = requests.patch(f"{url_api}/documents/{identifiant}/champs/{nom_champ}", json={"valeur": valeur})
    reponse.raise_for_status()
    return reponse.json()


def _afficher_document(url_api: str, identifiant: str) -> None:
    document = consulter_document(url_api, identifiant)
    if document is None:
        st.error("Document introuvable.")
        return

    st.subheader(f"Statut : {document['statut']}")
    if document["statut"] == "echec":
        st.error(f"Échec du traitement : {document.get('message_erreur')}")
        return
    if document["statut"] == "en_cours":
        st.info("Traitement en cours — relancer la consultation dans quelques instants.")
        return

    colonne_langue, colonne_methode, colonne_duree = st.columns(3)
    colonne_langue.metric("Langue", document["langue"] or "—")
    colonne_methode.metric("Méthode de lecture", document["methode_lecture"] or "—")
    colonne_duree.metric("Durée (ms)", document["duree_traitement_ms"] or "—")

    if document["necessite_relecture"]:
        st.warning("⚠️ Ce document nécessite une relecture humaine : au moins un champ est sous le seuil de confiance.")

    for champ in document["champs"]:
        confiance = champ["confiance"]
        pastille = "🔴" if est_sous_le_seuil(confiance) else "🟢"
        libelle_confiance = f"{confiance:.0%}" if confiance is not None else "—"
        with st.expander(f"{pastille} {champ['nom']} — confiance {libelle_confiance}"):
            st.write("Valeur extraite :", champ["valeur"])
            if champ["valeur_corrigee"] is not None:
                st.write("Valeur corrigée :", champ["valeur_corrigee"])
            cle_saisie = f"correction_{identifiant}_{champ['nom']}"
            nouvelle_valeur = st.text_input("Corriger cette valeur", value=str(valeur_a_afficher(champ)), key=cle_saisie)
            if st.button("Enregistrer la correction", key=f"bouton_{cle_saisie}"):
                corriger_champ(url_api, identifiant, champ["nom"], nouvelle_valeur)
                st.success("Correction enregistrée.")
                st.rerun()


def _afficher_historique(url_api: str) -> None:
    filtre_statut = st.selectbox("Filtrer par statut", ["(tous)", "en_cours", "termine", "echec"])
    filtre_relecture = st.selectbox("Filtrer par relecture", ["(tous)", "oui", "non"])

    filtres: dict[str, Any] = {}
    if filtre_statut != "(tous)":
        filtres["statut"] = filtre_statut
    if filtre_relecture != "(tous)":
        filtres["necessite_relecture"] = filtre_relecture == "oui"

    historique = lister_historique(url_api, **filtres)
    st.caption(f"{historique['total']} document(s)")

    colonne_csv, colonne_xlsx = st.columns(2)
    colonne_csv.download_button(
        "Exporter en CSV",
        data=telecharger_export(url_api, "csv", **filtres),
        file_name="documents.csv",
        mime="text/csv",
    )
    colonne_xlsx.download_button(
        "Exporter en Excel",
        data=telecharger_export(url_api, "xlsx", **filtres),
        file_name="documents.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    for resume in historique["documents"]:
        etiquette = "⚠️ " if resume["necessite_relecture"] else ""
        if st.button(
            f"{etiquette}{resume['nom_fichier']} — {resume['statut']} — {resume['langue'] or '—'}",
            key=f"ouvrir_{resume['id']}",
        ):
            st.session_state["identifiant_courant"] = resume["id"]
            st.rerun()


def _afficher_tableau_de_bord(url_api: str) -> None:
    stats = obtenir_statistiques(url_api)

    if stats["volume_total"] == 0:
        st.info("Aucun document traité pour le moment.")
        return

    colonne_volume, colonne_statuts = st.columns(2)
    colonne_volume.metric("Documents traités", stats["volume_total"])
    with colonne_statuts:
        st.write("Par statut :")
        st.write(stats["volume_par_statut"])

    st.subheader("Comparaison par langue")
    if stats["volume_par_langue"]:
        colonne_volume_langue, colonne_relecture_langue = st.columns(2)
        with colonne_volume_langue:
            st.write("Volume par langue")
            st.bar_chart(stats["volume_par_langue"])
        with colonne_relecture_langue:
            st.write("Taux de relecture par langue")
            st.bar_chart(stats["taux_relecture_par_langue"])
    else:
        st.caption("Aucun document traité avec succès pour le moment.")

    st.subheader("Taux de réussite par champ")
    st.caption(
        "Proportion d'extractions dont la confiance est au moins égale au seuil "
        "de relecture — meilleur indicateur disponible en production, sans "
        "vérité terrain (cf. l'évaluation sur jeu annoté, T08/T32, pour une "
        "exactitude réelle)."
    )
    if stats["taux_reussite_par_champ"]:
        st.bar_chart(stats["taux_reussite_par_champ"])
    else:
        st.caption("Aucun champ extrait pour le moment.")


def principal() -> None:
    st.set_page_config(page_title="BiDoc — Relecture de factures", layout="wide")
    st.title("BiDoc — Extraction de factures bilingues FR/AR")

    url_api = construire_url_api()
    onglet_envoi, onglet_historique, onglet_tableau_de_bord = st.tabs(
        ["Envoyer un document", "Historique", "Tableau de bord"]
    )

    with onglet_envoi:
        fichier = st.file_uploader("Facture (PDF, PNG, JPEG)", type=["pdf", "png", "jpg", "jpeg"])
        if fichier is not None and st.button("Envoyer"):
            resultat = envoyer_document(url_api, fichier.name, fichier.getvalue())
            st.session_state["identifiant_courant"] = resultat["id"]
            st.success(f"Document envoyé — identifiant : {resultat['id']}")

        identifiant = st.text_input(
            "Identifiant à consulter", value=st.session_state.get("identifiant_courant", "")
        )
        if identifiant:
            _afficher_document(url_api, identifiant)

    with onglet_historique:
        _afficher_historique(url_api)

    with onglet_tableau_de_bord:
        _afficher_tableau_de_bord(url_api)


if __name__ == "__main__":
    principal()
