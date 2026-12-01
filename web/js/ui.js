// Petits composants d'interface partagés.
import { esc, etatMetier } from "./util.js";

const CHEMINS = {
  accueil: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
  fichiers: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
  analyses: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  depot: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v4h16v-4"/>',
  recherche: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
  verifier: '<path d="M20 6L9 17l-5-5"/>',
  alerte: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.01"/>',
  euro: '<circle cx="12" cy="12" r="9"/><path d="M15 9.5a3.5 3.5 0 100 5M8 11h5M8 13h5"/>',
  telecharger: '<path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 20h16"/>',
  fermer: '<path d="M6 6l12 12M18 6L6 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  corbeille: '<path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  retour: '<path d="M15 6l-6 6 6 6"/>',
  fleche: '<path d="M9 6l6 6-6 6"/>',
  annuler: '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 010 12h-3"/>',
  enregistrer: '<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/>',
  etincelle: '<path d="M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2z"/><path d="M19 3v4M17 5h4"/>',
  horloge: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
};

export function icone(nom) {
  return `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${CHEMINS[nom] ?? ""}</svg>`;
}

export const $ = (sel, racine = document) => racine.querySelector(sel);
export const $$ = (sel, racine = document) => [...racine.querySelectorAll(sel)];

export function toast(message, type = "ok") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.innerHTML = `${icone(type === "bad" ? "alerte" : "verifier")}<span>${esc(message)}</span>`;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), type === "bad" ? 6000 : 3200);
}

export function badge(doc) {
  const e = etatMetier(doc);
  return `<span class="badge b-${e.cle}">${esc(e.texte)}</span>`;
}

export function vide(titre, texte, ico = "fichiers") {
  return `<div class="vide"><div class="rond">${icone(ico)}</div><b>${esc(titre)}</b>${esc(texte)}</div>`;
}

export function squelette(n = 3, hauteur = 64) {
  return Array.from({ length: n }, () => `<div class="squelette" style="height:${hauteur}px;margin-bottom:12px"></div>`).join("");
}

export function carteKpi({ libelle, valeur, aide = "", ton = "brand", ico = "fichiers", lien = "" }) {
  return `<div class="card kpi ${lien ? "cliquable" : ""}" ${lien ? `data-lien="${esc(lien)}"` : ""}>
    <div class="lib">${esc(libelle)}<span class="pastille t-${ton}">${icone(ico)}</span></div>
    <div class="val num">${valeur}</div>
    <div class="aide">${esc(aide)}</div>
  </div>`;
}

export function utilisateur() {
  return (localStorage.getItem("bidoc_utilisateur") || "").trim();
}

/** Liens internes : `data-lien="#/factures"` sur n'importe quel élément. */
export function brancherLiens(racine) {
  $$("[data-lien]", racine).forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.closest("button, a, input, select")) return;
      location.hash = el.dataset.lien;
    });
  });
}
