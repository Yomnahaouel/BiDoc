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

import io
import os
from typing import Any

import pandas as pd
import pypdfium2 as pdfium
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


def telecharger_fichier(url_api: str, identifiant: str) -> bytes | None:
    """Fichier d'origine d'une facture (pour l'aperçu pendant la relecture)."""
    reponse = requests.get(f"{url_api}/documents/{identifiant}/fichier")
    if reponse.status_code == 404:
        return None
    reponse.raise_for_status()
    return reponse.content


def valider_document(url_api: str, identifiant: str, valide_par: str) -> dict[str, Any]:
    reponse = requests.post(f"{url_api}/documents/{identifiant}/validation", json={"valide_par": valide_par})
    reponse.raise_for_status()
    return reponse.json()


def annuler_validation(url_api: str, identifiant: str) -> dict[str, Any]:
    reponse = requests.delete(f"{url_api}/documents/{identifiant}/validation")
    reponse.raise_for_status()
    return reponse.json()


def obtenir_statistiques_metier(url_api: str) -> dict[str, Any]:
    reponse = requests.get(f"{url_api}/statistiques/metier")
    reponse.raise_for_status()
    return reponse.json()


def recadrer_sur_le_contenu(image: Any, marge: int = 24) -> Any:
    """Supprime les grandes marges blanches : une facture occupe souvent le
    haut d'une page A4 et serait sinon affichée toute petite."""
    from PIL import Image, ImageChops

    rgb = image.convert("RGB")
    boite = ImageChops.difference(rgb, Image.new("RGB", rgb.size, (255, 255, 255))).getbbox()
    if boite is None:
        return image
    gauche, haut, droite, bas = boite
    return image.crop(
        (max(gauche - marge, 0), max(haut - marge, 0), min(droite + marge, image.width), min(bas + marge, image.height))
    )


def rendre_apercu(contenu: bytes, type_fichier: str, pages_max: int = 3) -> list[Any]:
    """Images à afficher pour un fichier d'origine : les pages d'un PDF
    (rastérisées, `pages_max` au plus — hypothèse de travail du projet) ou
    l'image elle-même. Retourne une liste vide si le fichier est illisible :
    l'aperçu est un confort, il ne doit jamais empêcher la relecture."""
    try:
        if type_fichier == "pdf":
            document = pdfium.PdfDocument(contenu)
            try:
                return [
                    recadrer_sur_le_contenu(document[i].render(scale=2.2).to_pil())
                    for i in range(min(len(document), pages_max))
                ]
            finally:
                document.close()
        from PIL import Image

        return [recadrer_sur_le_contenu(Image.open(io.BytesIO(contenu)))]
    except Exception:  # noqa: BLE001 — aperçu facultatif, cf. docstring
        return []


COLONNES_LIGNES = {
    "designation": "Désignation",
    "quantite": "Quantité",
    "prix_unitaire": "Prix unitaire",
    "montant": "Montant",
}


def lignes_vers_tableau(lignes: Any) -> pd.DataFrame:
    """Lignes de détail (liste de dictionnaires) → tableau éditable."""
    if not isinstance(lignes, list) or not lignes:
        return pd.DataFrame(columns=list(COLONNES_LIGNES.values()))
    return pd.DataFrame(
        [{libelle: ligne.get(cle) for cle, libelle in COLONNES_LIGNES.items()} for ligne in lignes]
    )


def _nombre_en_texte(valeur: Any) -> str:
    """pandas fait passer 3 à 3.0 dès qu'une colonne contient un décimal :
    on rétablit « 3 » pour ne pas écrire de fausses décimales dans la base."""
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur))
    return str(valeur)


def tableau_vers_lignes(tableau: pd.DataFrame) -> list[dict[str, Any]]:
    """Tableau édité → lignes de détail, au format attendu par l'API. Les
    lignes entièrement vides (ajoutées puis laissées blanches) sont ignorées."""
    inverse = {libelle: cle for cle, libelle in COLONNES_LIGNES.items()}
    lignes = []
    for _, rangee in tableau.iterrows():
        ligne = {inverse[c]: (None if pd.isna(v) else v) for c, v in rangee.items() if c in inverse}
        if all(v is None or v == "" for v in ligne.values()):
            continue
        for cle in ("quantite", "prix_unitaire", "montant"):
            if ligne.get(cle) is not None:
                ligne[cle] = _nombre_en_texte(ligne[cle])
        lignes.append(ligne)
    return lignes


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

    _afficher_validation(url_api, identifiant, document)

    colonne_apercu, colonne_champs = st.columns([5, 6], gap="large")
    with colonne_apercu:
        st.markdown("#### Facture d'origine")
        contenu = telecharger_fichier(url_api, identifiant)
        pages = rendre_apercu(contenu, document["type_fichier"]) if contenu else []
        if pages:
            for page in pages:
                st.image(page, width="stretch")
        else:
            st.caption("Aperçu indisponible pour ce fichier.")
    with colonne_champs:
        _afficher_champs(url_api, identifiant, document)

    # Pleine largeur sous l'aperçu et les champs : un tableau à 4 colonnes
    # est illisible dans la moitié de l'écran.
    champ_lignes = next((c for c in document["champs"] if c["nom"] == "lignes"), None)
    if champ_lignes is not None:
        st.divider()
        _afficher_lignes(url_api, identifiant, champ_lignes)


def _afficher_validation(url_api: str, identifiant: str, document: dict[str, Any]) -> None:
    if document["valide"]:
        st.success(
            f"✅ Facture validée par **{document['valide_par'] or 'anonyme'}** "
            f"le {document['valide_le'][:16].replace('T', ' ')}."
        )
        if st.button("↩️ Annuler la validation", key=f"annuler_{identifiant}"):
            annuler_validation(url_api, identifiant)
            st.rerun()
        return
    utilisateur = st.session_state.get("utilisateur", "").strip()
    if st.button("✅ Valider cette facture", type="primary", key=f"valider_{identifiant}"):
        valider_document(url_api, identifiant, utilisateur or "anonyme")
        st.rerun()
    if not utilisateur:
        st.caption("Astuce : renseignez « Votre nom » dans la barre latérale pour signer vos validations.")


def _afficher_champs(url_api: str, identifiant: str, document: dict[str, Any]) -> None:
    st.markdown("#### Champs extraits")
    st.caption("🔴 à vérifier · 🟢 confiance suffisante. Modifiez ce qui est faux, puis enregistrez.")

    champs = {c["nom"]: c for c in document["champs"] if c["nom"] != "lignes"}

    with st.form(key=f"formulaire_{identifiant}"):
        saisies: dict[str, str] = {}
        for nom, champ in champs.items():
            confiance = champ["confiance"]
            pastille = "🔴" if est_sous_le_seuil(confiance) else "🟢"
            courante = valeur_a_afficher(champ)
            saisies[nom] = st.text_input(
                f"{pastille} {libelle_champ(nom)}" + (f" — {confiance:.0%}" if confiance is not None else ""),
                value="" if courante is None else str(courante),
                key=f"saisie_{identifiant}_{nom}",
            )
        enregistrer = st.form_submit_button("💾 Enregistrer les corrections")

    if enregistrer:
        modifies = 0
        for nom, nouvelle in saisies.items():
            courante = valeur_a_afficher(champs[nom])
            if nouvelle != ("" if courante is None else str(courante)):
                corriger_champ(url_api, identifiant, nom, nouvelle if nouvelle != "" else None)
                modifies += 1
        if modifies:
            st.success(f"{modifies} correction(s) enregistrée(s).")
            st.rerun()
        else:
            st.info("Aucune modification à enregistrer.")


def _afficher_lignes(url_api: str, identifiant: str, champ: dict[str, Any]) -> None:
    st.markdown("#### Lignes de détail")
    st.caption("Produits ou services facturés. Vous pouvez corriger une cellule, ajouter ou supprimer une ligne.")
    tableau = st.data_editor(
        lignes_vers_tableau(valeur_a_afficher(champ)),
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        key=f"lignes_{identifiant}",
    )
    if st.button("💾 Enregistrer les lignes", key=f"bouton_lignes_{identifiant}"):
        corriger_champ(url_api, identifiant, "lignes", tableau_vers_lignes(tableau))
        st.success("Lignes enregistrées.")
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
                "Validée": "✅ Oui" if r.get("valide") else "—",
                "Reçu le": r["cree_le"][:16].replace("T", " "),
            }
            for r in documents
        ]
    )


def _page_historique(url_api: str) -> None:
    st.header("Historique des factures")

    colonne_statut, colonne_relecture, colonne_validation = st.columns(3)
    filtre_statut = colonne_statut.selectbox("Filtrer par statut", ["(tous)", "en_cours", "termine", "echec"])
    filtre_relecture = colonne_relecture.selectbox("Filtrer par relecture", ["(tous)", "oui", "non"])
    filtre_validation = colonne_validation.selectbox("Filtrer par validation", ["(toutes)", "validées", "à valider"])

    filtres: dict[str, Any] = {}
    if filtre_statut != "(tous)":
        filtres["statut"] = filtre_statut
    if filtre_relecture != "(tous)":
        filtres["necessite_relecture"] = filtre_relecture == "oui"
    if filtre_validation != "(toutes)":
        filtres["valide"] = filtre_validation == "validées"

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


def _afficher_activite(url_api: str) -> None:
    """Indicateurs d'activité : ce que la société facture, à qui, quels produits."""
    stats = obtenir_statistiques_metier(url_api)
    if stats["nombre_factures"] == 0:
        st.info("Aucune facture traitée pour le moment : l'activité s'affichera ici.")
        return

    st.caption(
        "Calculé sur les factures traitées, avec vos corrections quand il y en a. "
        "Les montants sont séparés par devise : on n'additionne jamais des TND et des EUR."
    )
    for devise, totaux in stats["totaux_par_devise"].items():
        st.markdown(f"##### Devise : {devise}")
        # 2 × 2 : un st.metric tronque (« 1 369.… ») les grands nombres dès
        # que la colonne est étroite, ce qui rendrait le chiffre inutilisable.
        c1, c2 = st.columns(2)
        c1.metric("Factures", totaux["nombre"])
        c2.metric("Total TTC", f"{totaux['ttc']:,.3f}".replace(",", " "))
        c3, c4 = st.columns(2)
        c3.metric("Total HT", f"{totaux['ht']:,.3f}".replace(",", " "))
        c4.metric("TVA", f"{totaux['tva']:,.3f}".replace(",", " "))

    st.divider()
    st.subheader("Montant facturé par mois")
    if stats["montant_par_mois"]:
        mois = pd.DataFrame(stats["montant_par_mois"]).pivot_table(
            index="mois", columns="devise", values="montant", aggfunc="sum"
        )
        st.bar_chart(mois)

    st.divider()
    st.subheader("Principaux fournisseurs")
    _tableau_classement(stats["top_fournisseurs"], "nom", "Fournisseur")
    st.subheader("Principaux clients")
    _tableau_classement(stats["top_clients"], "nom", "Client")

    st.subheader("Produits les plus présents")
    if stats["top_produits"]:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Produit": p["designation"],
                        "Quantité": p["quantite"],
                        "Montant": p["montant"],
                        "Devise": p["devise"],
                        "Factures": p["nombre"],
                    }
                    for p in stats["top_produits"]
                ]
            ),
            hide_index=True,
            width="stretch",
        )
    else:
        st.caption("Aucune ligne de produit détectée pour le moment.")


def _tableau_classement(lignes: list[dict[str, Any]], cle: str, libelle: str) -> None:
    if not lignes:
        st.caption("Aucune donnée pour le moment.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {libelle: x[cle], "Montant TTC": x["montant"], "Devise": x["devise"], "Factures": x["nombre"]}
                for x in lignes
            ]
        ),
        hide_index=True,
        width="stretch",
    )


def _page_tableau_de_bord(url_api: str) -> None:
    st.header("Tableau de bord")
    onglet_activite, onglet_qualite = st.tabs(["💼 Activité", "🎯 Qualité de l'extraction"])
    with onglet_activite:
        _afficher_activite(url_api)
    with onglet_qualite:
        _afficher_qualite(url_api)


def _afficher_qualite(url_api: str) -> None:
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
        st.divider()
        st.text_input("Votre nom", key="utilisateur", placeholder="ex. Salma", help="Signe vos validations de factures.")

    url_api = construire_url_api()

    if page == PAGE_DOCUMENT:
        _page_document(url_api)
    elif page == PAGE_HISTORIQUE:
        _page_historique(url_api)
    else:
        _page_tableau_de_bord(url_api)


if __name__ == "__main__":
    principal()
