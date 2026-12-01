# Brancher Power BI sur BiDoc

BiDoc stocke les factures dans PostgreSQL. Au démarrage, l'API crée deux **vues** prêtes pour un
outil de BI (voir `storage/vues_bi.py`) :

| Vue | Une ligne par… | Colonnes principales |
|---|---|---|
| `bi_factures` | facture traitée | `fournisseur`, `client`, `numero_facture`, `date_emission` (date), `total_ht`, `montant_tva`, `total_ttc` (numériques), `devise`, `langue`, `validee`, `a_relire`, `date_depot` |
| `bi_lignes` | produit facturé | `id_facture`, `produit`, `quantite`, `prix_unitaire`, `montant` |

Elles reprennent la valeur **corrigée par l'utilisateur** quand elle existe, sinon la valeur extraite :
Power BI voit donc les mêmes chiffres que l'application. `bi_lignes.id_facture` se relie à
`bi_factures.id_facture`.

## Connexion (Power BI Desktop, gratuit, Windows)

1. Démarrer BiDoc : `docker compose up -d` (PostgreSQL écoute sur `localhost:5432`).
2. Power BI Desktop → **Obtenir les données** → **Base de données PostgreSQL**.
3. Serveur : `localhost:5432` — Base de données : `bidoc`.
4. Mode de connectivité : **Importer** (ou *DirectQuery* pour des données toujours à jour).
5. Identifiants (mode **Base de données**) : utilisateur `bidoc`, mot de passe `bidoc`
   (valeurs de développement de `docker-compose.yml` ; à changer en production).
6. Cocher `bi_factures` et `bi_lignes` → **Charger**.
7. Vue **Modèle** : relier `bi_lignes[id_facture]` à `bi_factures[id_facture]` (plusieurs → un).

> Si Power BI réclame un pilote : installer **Npgsql** (proposé par la boîte de dialogue de connexion).

## Sans base de données : l'export CSV

Si la connexion PostgreSQL pose problème : **Obtenir les données → Web** puis
`http://localhost:8000/documents/export?format=csv`. L'export contient une ligne par facture
(sans le détail des produits).

## Visuels conseillés

- **Cartes** : somme de `total_ttc`, nombre de factures, % de factures `validee`.
- **Histogramme par mois** : axe = `date_emission` (hiérarchie → mois), valeurs = somme de `total_ttc`.
- **Barres** : top 10 `fournisseur` par somme de `total_ttc` ; top 10 `produit` par somme de `montant`.
- **Anneau** : répartition par `langue` (FR / AR / mixte).
- **Segments (filtres)** : `devise` — **toujours filtrer sur une devise** : additionner des TND et des EUR n'a pas de sens.
- **Tableau** : factures `a_relire = vrai` et `validee = faux` (le travail restant).

## Remarque pour la production

Créer un utilisateur PostgreSQL **en lecture seule**, limité à ces deux vues, plutôt que d'utiliser
le compte applicatif :

```sql
CREATE ROLE bi_lecteur LOGIN PASSWORD 'à-changer';
GRANT SELECT ON bi_factures, bi_lignes TO bi_lecteur;
```
