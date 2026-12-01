"""Interface de relecture Streamlit (T30, EF-13 — volet interface).

Pensée pour un usage métier (pas pour un développeur) : navigation latérale,
libellés en français courant plutôt que les noms techniques des champs,
statuts en couleur. Consomme l'API REST (T25-T29) par HTTP, sans accès
direct à la base de données : l'interface et l'API peuvent tourner sur des
machines séparées, et toute la logique métier reste dans l'API (pas
dupliquée ici).

Les fonctions utilitaires (sans appel `st.*`) sont séparées du flux de page
pour rester testables sans navigateur, via `streamlit.testing.v1.AppTest`.
"""

from __future__ import annotations

import os
from typing import Any

import pandas as pd
import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

SEUIL_RELECTURE_AFFICHAGE = float(os.environ.get("CONFIDENCE_THRESHOLD", "0.80"))

PAGE_DOCUMENT = "📤 Nouveau document"
PAGE_HISTORIQUE = "📋 Historique"
PAGE_TABLEAU_DE_BORD = "📊 Tableau de bord"
PAGES = [PAGE_DOCUMENT, PAGE_HISTORIQUE, PAGE_TABLEAU_DE_BORD]

# Libellés métier : un employé n'a pas à connaître les noms de champs du
# schéma Pydantic (extraction/schema.py) — seulement leur sens pour lui.
LIBELLES_CHAMPS = {
    "type_document": "Type de document",
    "langue": "Langue détectée",
    "fournisseur_nom": "Fournisseur",
    "fournisseur_matricule_fiscal": "Matricule fiscal",
    "numero_facture": "N° de facture",
    "date_emission": "Date d'émission",
    "client_nom": "Client",
    "lignes": "Lignes de détail",
    "sous_total_ht": "Sous-total HT",
    "taux_tva": "Taux de TVA (%)",
    "montant_tva": "Montant de la TVA",
    "timbre_fiscal": "Timbre fiscal",
    "total_ttc": "Total TTC",
    "devise": "Devise",
}

LIBELLES_STATUT = {"en_cours": "⏳ En cours de traitement", "termine": "✅ Traitement terminé", "echec": "❌ Échec"}
LIBELLES_STATUT_COURT = {"en_cours": "⏳ En cours", "termine": "✅ Terminé", "echec": "❌ Échec"}
# Libellés courts : affichés dans une colonne st.metric étroite, qui ne
# fait pas retour à la ligne et tronque tout texte trop long.
LIBELLES_METHODE = {"texte_direct": "PDF texte", "ocr": "Scan (OCR)"}


def libelle_champ(nom: str) -> str:
    return LIBELLES_CHAMPS.get(nom, nom)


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


def envoyer_lot_documents(url_api: str, fichiers: list[tuple[str, bytes]]) -> list[dict[str, Any]]:
    """Envoie plusieurs factures en une seule opération (EF-16,
    `POST /documents/lot`). Chaque fichier est accepté ou rejeté
    indépendamment des autres (format non supporté par exemple)."""
    reponse = requests.post(
        f"{url_api}/documents/lot",
        files=[("fichiers", (nom, contenu)) for nom, contenu in fichiers],
    )
    reponse.raise_for_status()
    return reponse.json()["documents"]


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


def _ouvrir_document(identifiant: str) -> None:
    """Bascule sur la page « Nouveau document » (qui sert aussi à la
    consultation) avec cet identifiant pré-rempli — utilisé par
    l'historique pour « ouvrir » un document d'un clic.

    Ne modifie jamais directement `st.session_state["page"]` ici : cette clé
    est déjà liée au widget `st.radio` de la barre latérale, instancié plus
    tôt dans la même exécution (Streamlit l'interdit et lève
    `StreamlitWidgetAlreadyInstantiatedError`). On dépose la page demandée
    dans une clé d'attente, appliquée par `principal()` juste avant de
    recréer le widget, lors du prochain run déclenché par `st.rerun()`."""
    st.session_state["identifiant_courant"] = identifiant
    st.session_state["page_demandee"] = PAGE_DOCUMENT
    st.rerun()


def _afficher_document(url_api: str, identifiant: str) -> None:
    document = consulter_document(url_api, identifiant)
    if document is None:
        st.error("Document introuvable. Vérifiez l'identifiant.")
        return

    statut = document["statut"]
    st.subheader(LIBELLES_STATUT.get(statut, statut))

    if statut == "echec":
        st.error(f"Détail de l'erreur : {document.get('message_erreur') or 'inconnue'}")
        return
    if statut == "en_cours":
        st.info("Le document est en cours de traitement (quelques secondes). Cliquez sur « Actualiser ».")
        if st.button("🔄 Actualiser le statut"):
            st.rerun()
        return

    colonne_langue, colonne_methode, colonne_duree = st.columns(3)
    colonne_langue.metric("Langue", (document["langue"] or "—").upper())
    colonne_methode.metric("Méthode de lecture", LIBELLES_METHODE.get(document["methode_lecture"], "—"))
    duree = document["duree_traitement_ms"]
    colonne_duree.metric("Temps de traitement", f"{duree / 1000:.1f} s" if duree else "—")

    if document["necessite_relecture"]:
        st.warning(
            "⚠️ **Ce document nécessite une relecture.** Au moins un champ ci-dessous a une confiance "
            "trop faible — vérifiez-le et corrigez-le si besoin."
        )
    else:
        st.success("Tous les champs ont une confiance suffisante : aucune relecture requise.")

    st.markdown("#### Champs extraits")
    for champ in document["champs"]:
        confiance = champ["confiance"]
        sous_seuil = est_sous_le_seuil(confiance)
        pastille = "🔴" if sous_seuil else "🟢"
        libelle_confiance = f"{confiance:.0%}" if confiance is not None else "—"
        statut_champ = "à vérifier" if sous_seuil else "OK"
        with st.expander(f"{pastille} {libelle_champ(champ['nom'])} — {statut_champ} ({libelle_confiance})"):
            st.write("**Valeur extraite :**", champ["valeur"])
            if champ["valeur_corrigee"] is not None:
                st.write("**Valeur corrigée :**", champ["valeur_corrigee"])
            cle_saisie = f"correction_{identifiant}_{champ['nom']}"
            nouvelle_valeur = st.text_input(
                "Corriger cette valeur si elle est fausse", value=str(valeur_a_afficher(champ)), key=cle_saisie
            )
            if st.button("Enregistrer la correction", key=f"bouton_{cle_saisie}"):
                corriger_champ(url_api, identifiant, champ["nom"], nouvelle_valeur)
                st.success("Correction enregistrée.")
                st.rerun()


def _page_document(url_api: str) -> None:
    st.header("Envoyer une ou plusieurs factures")
    with st.container(border=True):
        st.markdown(
            "Déposez un ou plusieurs fichiers **PDF, PNG ou JPEG** — factures d'achat ou de vente. "
            "Pour plusieurs fichiers à la fois, sélectionnez-les tous (glisser-déposer ou `Ctrl`/`Cmd` + clic)."
        )
        fichiers = st.file_uploader(
            "Factures",
            type=["pdf", "png", "jpg", "jpeg"],
            accept_multiple_files=True,
            label_visibility="collapsed",
        )
        if fichiers and st.button(f"📤 Envoyer ({len(fichiers)} fichier(s))", type="primary"):
            if len(fichiers) == 1:
                with st.spinner("Envoi en cours…"):
                    resultat = envoyer_document(url_api, fichiers[0].name, fichiers[0].getvalue())
                st.session_state["identifiant_courant"] = resultat["id"]
                st.success("Facture envoyée. Le traitement démarre — le résultat s'affiche ci-dessous.")
            else:
                with st.spinner(f"Envoi de {len(fichiers)} factures…"):
                    resultats = envoyer_lot_documents(
                        url_api, [(f.name, f.getvalue()) for f in fichiers]
                    )
                nb_acceptes = sum(1 for r in resultats if r["statut"] != "rejete")
                st.success(f"{nb_acceptes}/{len(resultats)} facture(s) acceptée(s) et en cours de traitement.")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Fichier": r["nom_fichier"],
                                "Résultat": "✅ Acceptée" if r["statut"] != "rejete" else f"❌ Rejetée : {r['erreur']}",
                            }
                            for r in resultats
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
                st.caption(
                    "Retrouvez chaque facture dans l'onglet **Historique** une fois le traitement terminé "
                    "(quelques secondes par facture)."
                )

    st.divider()
    st.header("Résultat")
    identifiant = st.text_input(
        "Identifiant du document à consulter", value=st.session_state.get("identifiant_courant", "")
    )
    if identifiant:
        _afficher_document(url_api, identifiant)
    else:
        st.caption("Envoyez une facture ci-dessus, ou choisissez-en une dans l'historique.")


def _tableau_historique(documents: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Fichier": r["nom_fichier"],
                "Statut": LIBELLES_STATUT_COURT.get(r["statut"], r["statut"]),
                "Langue": (r["langue"] or "—").upper(),
                "À relire": "⚠️ Oui" if r["necessite_relecture"] else "Non",
                "Reçu le": r["cree_le"][:16].replace("T", " "),
            }
            for r in documents
        ]
    )


def _page_historique(url_api: str) -> None:
    st.header("Historique des factures")

    colonne_statut, colonne_relecture = st.columns(2)
    filtre_statut = colonne_statut.selectbox("Filtrer par statut", ["(tous)", "en_cours", "termine", "echec"])
    filtre_relecture = colonne_relecture.selectbox("Filtrer par relecture", ["(tous)", "oui", "non"])

    filtres: dict[str, Any] = {}
    if filtre_statut != "(tous)":
        filtres["statut"] = filtre_statut
    if filtre_relecture != "(tous)":
        filtres["necessite_relecture"] = filtre_relecture == "oui"

    historique = lister_historique(url_api, **filtres)
    documents = historique["documents"]
    st.caption(f"{historique['total']} document(s)")

    if not documents:
        st.info("Aucune facture ne correspond à ces filtres pour le moment.")
    else:
        st.dataframe(_tableau_historique(documents), hide_index=True, width="stretch")

        # Les identifiants (uniques) sont les valeurs de l'option, pas son
        # libellé affiché : deux factures peuvent légitimement porter le
        # même nom de fichier (ex. tout le monde reçoit "facture.pdf" par
        # email), et un libellé utilisé comme clé les ferait fusionner à
        # tort dans la liste déroulante.
        libelles = {
            r["id"]: f"{r['nom_fichier']} — {r['cree_le'][:16].replace('T', ' ')} "
            f"({LIBELLES_STATUT_COURT.get(r['statut'], r['statut'])})"
            for r in documents
        }
        choix = st.selectbox(
            "Ouvrir une facture",
            ["—", *libelles.keys()],
            format_func=lambda identifiant: libelles.get(identifiant, identifiant),
        )
        if choix != "—" and st.button("Ouvrir cette facture"):
            _ouvrir_document(choix)

    st.divider()
    st.subheader("Export")
    colonne_csv, colonne_xlsx = st.columns(2)
    colonne_csv.download_button(
        "⬇️ Exporter en CSV",
        data=telecharger_export(url_api, "csv", **filtres),
        file_name="factures.csv",
        mime="text/csv",
    )
    colonne_xlsx.download_button(
        "⬇️ Exporter en Excel",
        data=telecharger_export(url_api, "xlsx", **filtres),
        file_name="factures.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def _page_tableau_de_bord(url_api: str) -> None:
    st.header("Tableau de bord qualité")
    stats = obtenir_statistiques(url_api)

    if stats["volume_total"] == 0:
        st.info("Aucune facture traitée pour le moment : le tableau de bord se remplira automatiquement.")
        return

    colonne_volume, colonne_termine, colonne_echec = st.columns(3)
    colonne_volume.metric("Factures reçues", stats["volume_total"])
    colonne_termine.metric("Traitées", stats["volume_par_statut"].get("termine", 0))
    colonne_echec.metric("En échec", stats["volume_par_statut"].get("echec", 0))

    st.divider()
    st.subheader("Comparaison par langue")
    if stats["volume_par_langue"]:
        colonne_volume_langue, colonne_relecture_langue = st.columns(2)
        with colonne_volume_langue:
            st.caption("Volume par langue")
            st.bar_chart(stats["volume_par_langue"])
        with colonne_relecture_langue:
            st.caption("Part des factures nécessitant une relecture, par langue")
            st.bar_chart(stats["taux_relecture_par_langue"])
    else:
        st.caption("Aucune facture traitée avec succès pour le moment.")

    st.divider()
    st.subheader("Qualité par type de champ")
    st.caption(
        "Proportion d'extractions dont la confiance est jugée suffisante — l'indicateur le plus "
        "fiable disponible au quotidien, sans correction manuelle systématique."
    )
    if stats["taux_reussite_par_champ"]:
        donnees = {libelle_champ(nom): valeur for nom, valeur in stats["taux_reussite_par_champ"].items()}
        st.bar_chart(donnees)
    else:
        st.caption("Aucun champ extrait pour le moment.")


def principal() -> None:
    st.set_page_config(page_title="BiDoc — Factures", page_icon="🧾", layout="wide")

    # Applique une navigation demandée (ex. « Ouvrir cette facture » depuis
    # l'historique) avant de créer le widget lié à "page" : c'est le seul
    # moment où cette clé peut être modifiée sans erreur.
    if "page_demandee" in st.session_state:
        st.session_state["page"] = st.session_state.pop("page_demandee")

    with st.sidebar:
        st.markdown("## 🧾 BiDoc")
        st.caption("Extraction automatique de factures — français & arabe")
        st.divider()
        page = st.radio("Navigation", PAGES, key="page", label_visibility="collapsed")

    url_api = construire_url_api()

    if page == PAGE_DOCUMENT:
        _page_document(url_api)
    elif page == PAGE_HISTORIQUE:
        _page_historique(url_api)
    else:
        _page_tableau_de_bord(url_api)


if __name__ == "__main__":
    principal()
