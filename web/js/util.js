// Fonctions pures (sans DOM, sans réseau) : testables avec `node --test`.

export const SEUIL_RELECTURE = 0.8;

/** Échappe le texte avant de l'insérer dans du HTML : les valeurs extraites
 *  viennent d'un document externe, elles ne doivent jamais être interprétées. */
export function esc(valeur) {
  return String(valeur ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** L'API renvoie parfois une date sans fuseau (SQLite) : c'est de l'UTC. Sans
 *  ce rattrapage, le navigateur la lirait comme une heure locale et décalerait
 *  l'affichage d'une heure (ou plus). */
export function parseDate(iso) {
  if (!iso) return null;
  const aFuseau = /(Z|[+-]\d{2}:?\d{2})$/.test(iso);
  const d = new Date(aFuseau ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatDate(iso) {
  const d = parseDate(iso);
  return d
    ? d.toLocaleString("fr-FR", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })
    : "—";
}

/** « il y a 3 min », « hier »… pour les listes récentes. */
export function depuis(iso, maintenant = new Date()) {
  const d = parseDate(iso);
  if (!d) return "—";
  const s = Math.max(0, Math.round((maintenant - d) / 1000));
  if (s < 45) return "à l'instant";
  if (s < 3600) return `il y a ${Math.round(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.round(s / 3600)} h`;
  if (s < 172800) return "hier";
  return formatDate(iso);
}

const DECIMALES = { TND: 3 };

export function formatMontant(valeur, devise = "", afficherDevise = true) {
  const n = Number(valeur);
  if (valeur === null || valeur === undefined || valeur === "" || Number.isNaN(n)) return "—";
  const dec = DECIMALES[devise] ?? 2;
  const texte = n.toLocaleString("fr-FR", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  return devise && afficherDevise ? `${texte} ${devise}` : texte;
}

export function formatPourcent(x) {
  return x === null || x === undefined ? "—" : `${Math.round(x * 100)} %`;
}

export const LIBELLES_CHAMPS = {
  type_document: "Type de document",
  langue: "Langue détectée",
  fournisseur_nom: "Raison sociale",
  fournisseur_matricule_fiscal: "Matricule fiscal",
  numero_facture: "N° de facture",
  date_emission: "Date d'émission",
  client_nom: "Client",
  lignes: "Lignes de détail",
  sous_total_ht: "Sous-total HT",
  taux_tva: "Taux de TVA (%)",
  montant_tva: "Montant de la TVA",
  timbre_fiscal: "Timbre fiscal",
  total_ttc: "Total TTC",
  devise: "Devise",
};

/** Les champs sont présentés par blocs métier, pas dans l'ordre technique. */
export const GROUPES_CHAMPS = [
  { titre: "Fournisseur", champs: ["fournisseur_nom", "fournisseur_matricule_fiscal"] },
  { titre: "Facture", champs: ["numero_facture", "date_emission", "type_document", "langue"] },
  { titre: "Client", champs: ["client_nom"] },
  { titre: "Montants", champs: ["sous_total_ht", "taux_tva", "montant_tva", "timbre_fiscal", "total_ttc", "devise"] },
];

export function libelleChamp(nom) {
  return LIBELLES_CHAMPS[nom] ?? nom;
}

/** La valeur corrigée par un humain prime sur la valeur extraite. */
export function valeurRetenue(champ) {
  return champ.valeur_corrigee ?? champ.valeur;
}

export function enTexte(valeur) {
  if (valeur === null || valeur === undefined) return "";
  return typeof valeur === "object" ? JSON.stringify(valeur) : String(valeur);
}

export function estAVerifier(champ, seuil = SEUIL_RELECTURE) {
  return champ.confiance !== null && champ.confiance !== undefined && champ.confiance < seuil;
}

/** Classe visuelle d'une confiance : ok / moyen / bas. */
export function niveauConfiance(c, seuil = SEUIL_RELECTURE) {
  if (c === null || c === undefined) return "inconnu";
  if (c >= seuil) return "ok";
  return c >= 0.5 ? "moyen" : "bas";
}

export const LIBELLES_STATUT = { en_cours: "En cours", termine: "Traitée", echec: "Échec" };
export const LIBELLES_METHODE = { texte_direct: "PDF texte", ocr: "Scan (OCR)" };

/** État « métier » d'une facture, plus parlant que le statut technique. */
export function etatMetier(doc) {
  if (doc.statut === "en_cours") return { cle: "en_cours", texte: "En cours" };
  if (doc.statut === "echec") return { cle: "echec", texte: "Échec" };
  if (doc.valide) return { cle: "validee", texte: "Validée" };
  if (doc.necessite_relecture) return { cle: "a_relire", texte: "À relire" };
  return { cle: "a_valider", texte: "À valider" };
}

/** Détecte le sens d'écriture pour un texte (l'arabe s'écrit de droite à gauche). */
export function sens(texte) {
  return /[֐-ࣿ]/.test(String(texte ?? "")) ? "rtl" : "ltr";
}

/** Lignes de détail : normalise une saisie de tableau en lignes pour l'API,
 *  en ignorant les lignes entièrement vides. */
export function lignesPourApi(lignes) {
  return lignes
    .map((l) => ({
      designation: (l.designation ?? "").trim(),
      quantite: String(l.quantite ?? "").trim(),
      prix_unitaire: String(l.prix_unitaire ?? "").trim(),
      montant: String(l.montant ?? "").trim(),
    }))
    .filter((l) => l.designation || l.quantite || l.prix_unitaire || l.montant);
}

/** Pour un graphique à barres : largeur relative (0-100) de chaque valeur. */
export function largeursRelatives(valeurs) {
  const max = Math.max(0, ...valeurs);
  return valeurs.map((v) => (max > 0 ? Math.round((v / max) * 100) : 0));
}

export function debounce(fn, delai = 250) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), delai);
  };
}
