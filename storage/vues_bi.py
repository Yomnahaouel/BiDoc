"""Vues SQL destinées à Power BI (et à tout outil de BI branché sur PostgreSQL).

Les champs d'une facture sont stockés « en hauteur » (une ligne par champ,
valeur en JSON), ce qui est pratique pour la correction mais inexploitable
tel quel dans un outil de BI. Ces deux vues les remettent « à plat » :

- `bi_factures` : une ligne par facture traitée (montants numériques, dates) ;
- `bi_lignes`   : une ligne par produit facturé.

Elles lisent la valeur corrigée par l'utilisateur quand elle existe, sinon la
valeur extraite. Les valeurs non numériques ou non datées donnent NULL au lieu
de faire échouer toute la vue. Créées uniquement sur PostgreSQL (SQLite sert
au développement et n'est pas branché à un outil de BI).
"""

from __future__ import annotations

from sqlalchemy import Engine, text

_VALEUR = "(COALESCE(c.valeur_corrigee, c.valeur))::jsonb #>> '{}'"


def _champ(nom: str) -> str:
    return f"MAX(CASE WHEN c.nom = '{nom}' THEN {_VALEUR} END)"


def _nombre(nom: str) -> str:
    brut = _champ(nom)
    return f"CASE WHEN {brut} ~ '^-?[0-9]+(\\.[0-9]+)?$' THEN ({brut})::numeric END"


VUE_FACTURES = f"""
CREATE OR REPLACE VIEW bi_factures AS
SELECT
    d.identifiant_public                         AS id_facture,
    d.nom_fichier,
    d.langue,
    d.methode_lecture,
    d.cree_le                                    AS date_depot,
    d.necessite_relecture                        AS a_relire,
    (d.valide_le IS NOT NULL)                    AS validee,
    d.valide_par,
    d.valide_le                                  AS date_validation,
    {_champ("fournisseur_nom")}                  AS fournisseur,
    {_champ("fournisseur_matricule_fiscal")}     AS matricule_fiscal,
    {_champ("numero_facture")}                   AS numero_facture,
    CASE WHEN {_champ("date_emission")} ~ '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$'
         THEN ({_champ("date_emission")})::date END AS date_emission,
    {_champ("client_nom")}                       AS client,
    {_nombre("sous_total_ht")}                   AS total_ht,
    {_nombre("taux_tva")}                        AS taux_tva,
    {_nombre("montant_tva")}                     AS montant_tva,
    {_nombre("timbre_fiscal")}                   AS timbre_fiscal,
    {_nombre("total_ttc")}                       AS total_ttc,
    {_champ("devise")}                           AS devise
FROM documents d
JOIN champs c ON c.document_id = d.id
WHERE d.statut = 'TERMINE'
GROUP BY d.id
"""

VUE_LIGNES = """
CREATE OR REPLACE VIEW bi_lignes AS
SELECT
    d.identifiant_public                         AS id_facture,
    l.ligne ->> 'designation'                    AS produit,
    CASE WHEN l.ligne ->> 'quantite' ~ '^-?[0-9]+(\\.[0-9]+)?$'
         THEN (l.ligne ->> 'quantite')::numeric END       AS quantite,
    CASE WHEN l.ligne ->> 'prix_unitaire' ~ '^-?[0-9]+(\\.[0-9]+)?$'
         THEN (l.ligne ->> 'prix_unitaire')::numeric END  AS prix_unitaire,
    CASE WHEN l.ligne ->> 'montant' ~ '^-?[0-9]+(\\.[0-9]+)?$'
         THEN (l.ligne ->> 'montant')::numeric END        AS montant
FROM documents d
JOIN champs c ON c.document_id = d.id AND c.nom = 'lignes'
CROSS JOIN LATERAL jsonb_array_elements(
    CASE WHEN jsonb_typeof((COALESCE(c.valeur_corrigee, c.valeur))::jsonb) = 'array'
         THEN (COALESCE(c.valeur_corrigee, c.valeur))::jsonb ELSE '[]'::jsonb END
) AS l(ligne)
WHERE d.statut = 'TERMINE'
"""


def creer_vues_bi(moteur: Engine) -> None:
    if moteur.dialect.name != "postgresql":
        return
    with moteur.begin() as connexion:
        connexion.execute(text(VUE_FACTURES))
        connexion.execute(text(VUE_LIGNES))
