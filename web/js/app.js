// Point d'entrée : navigation, plateau d'envoi des factures, nom de l'utilisateur.
import { api } from "./api.js";
import { esc } from "./util.js";
import { icone, toast, utilisateur, $, $$ } from "./ui.js";
import { accueil } from "./views/accueil.js";
import { factures } from "./views/factures.js";
import { detail } from "./views/detail.js";
import { analyses } from "./views/analyses.js";
import { assistant } from "./views/assistant.js";

const SUIVI_MS = 2000;
const ENVOIS_SIMULTANES = 3;
const EXTENSIONS = /\.(pdf|png|jpe?g)$/i;

const racine = $("#vue");
let nettoyage = null;
let jeton = 0;

// ---------------------------------------------------------------- navigation

const MENU = [
  { cle: "accueil", lien: "#/", libelle: "Accueil", ico: "accueil" },
  { cle: "factures", lien: "#/factures", libelle: "Factures", ico: "fichiers" },
  { cle: "analyses", lien: "#/analyses", libelle: "Analyses", ico: "analyses" },
  { cle: "assistant", lien: "#/assistant", libelle: "Assistant IA", ico: "etincelle" },
];
let aRelire = 0;

function dessinerMenu(actif) {
  $("#nav").innerHTML = MENU.map((m) => `<a href="${m.lien}" class="${m.cle === actif ? "actif" : ""}">${icone(m.ico)}${m.libelle}${
    m.cle === "factures" && aRelire ? `<span class="compte" title="Factures à relire">${aRelire}</span>` : ""}</a>`).join("");
}

async function rafraichirCompteur() {
  try {
    const r = await api.liste({ statut: "termine", necessite_relecture: true, valide: false, taille_page: 1 });
    aRelire = r.total;
  } catch { aRelire = 0; }
  dessinerMenu(routeCourante().cle);
}

function routeCourante() {
  const brut = location.hash.replace(/^#/, "") || "/";
  const [chemin, requete = ""] = brut.split("?");
  const morceaux = chemin.split("/").filter(Boolean);
  if (!morceaux.length) return { cle: "accueil", requete };
  if (morceaux[0] === "factures" && morceaux[1]) return { cle: "factures", id: decodeURIComponent(morceaux[1]), requete };
  if (morceaux[0] === "factures") return { cle: "factures", requete };
  if (morceaux[0] === "analyses") return { cle: "analyses", requete };
  if (morceaux[0] === "assistant") return { cle: "assistant", requete };
  return { cle: "accueil", requete };
}

const ctx = {
  entete(titre, sous = "", actionsHtml = "", options = {}) {
    $("#titre").textContent = titre;
    $("#titre").removeAttribute("dir");
    const fil = options.retour
      ? `<div class="fil-ariane"><a href="${esc(options.retour.lien)}">${icone("retour")} ${esc(options.retour.texte)}</a></div>` : "";
    $("#sous-titre").innerHTML = `${fil}${sous ? `<span dir="auto">${esc(sous)}</span>` : ""}`;
    const deposer = options.retour ? "" : `<button class="btn primaire" id="deposer">${icone("depot")} Déposer des factures</button>`;
    $("#actions").innerHTML = `${actionsHtml}${deposer}`;
    document.title = `${titre} — BiDoc`;
  },
  deposer: () => $("#selecteur").click(),
  envoyer: (fichiers) => envoyer(fichiers),
  rafraichirCompteur,
};

async function afficher() {
  const moi = ++jeton;
  if (nettoyage) { try { nettoyage(); } catch { /* vue déjà détruite */ } nettoyage = null; }
  const route = routeCourante();
  dessinerMenu(route.cle);
  window.scrollTo(0, 0);
  const vues = {
    accueil: () => accueil(racine, ctx),
    factures: () => (route.id ? detail(racine, ctx, route.id) : factures(racine, ctx, route.requete)),
    analyses: () => analyses(racine, ctx, route.requete),
    assistant: () => assistant(racine, ctx),
  };
  try {
    const retour = await vues[route.cle]();
    if (moi !== jeton) { if (typeof retour === "function") retour(); return; }
    nettoyage = typeof retour === "function" ? retour : null;
  } catch (e) {
    if (moi !== jeton) return;
    racine.innerHTML = `<div class="card"><div class="vide"><div class="rond">${icone("alerte")}</div><b>Impossible d'afficher cette page</b>${esc(e.message)}
      <div style="margin-top:14px"><button class="btn" id="reessayer">Réessayer</button></div></div></div>`;
    $("#reessayer").addEventListener("click", afficher);
  }
}

// ----------------------------------------------------------- plateau d'envoi

const envois = [];
let enAttente = [];
let actifs = 0;
let reaffichage = null;

const TEXTES = {
  envoi: ["Envoi…", "spin"],
  en_cours: ["Lecture en cours…", "spin"],
  termine: ["Terminée", "ok"],
  echec: ["Échec de la lecture", "bad"],
  rejete: ["Refusée", "bad"],
};

function dessinerPlateau() {
  const plateau = $("#plateau");
  if (!envois.length) { plateau.classList.add("invisible"); return; }
  plateau.classList.remove("invisible");
  const finis = envois.filter((e) => ["termine", "echec", "rejete"].includes(e.etat)).length;
  plateau.innerHTML = `<header><span>${finis === envois.length ? "Envois terminés" : `Traitement ${finis}/${envois.length}`}</span>
      <button class="btn petit discret" id="fermer-plateau" style="margin-left:auto" aria-label="Fermer">${icone("fermer")}</button></header>
    <ul>${envois.map((e) => {
      const [texte, ton] = TEXTES[e.etat];
      const marque = ton === "spin" ? `<div class="spinner"></div>`
        : `<span style="color:var(--${ton === "ok" ? "ok" : "bad"})">${icone(ton === "ok" ? "verifier" : "alerte")}</span>`;
      return `<li class="${e.docId ? "lien" : ""}" ${e.docId ? `data-doc="${esc(e.docId)}"` : ""} title="${esc(e.message || "")}">${marque}
        <span class="nom" dir="auto">${esc(e.nom)}</span><small class="muted">${esc(e.message || texte)}</small></li>`;
    }).join("")}</ul>`;
  $("#fermer-plateau").addEventListener("click", () => {
    if (actifs || enAttente.length) { toast("Des envois sont encore en cours.", "bad"); return; }
    envois.length = 0;
    dessinerPlateau();
  });
  $$("li[data-doc]", plateau).forEach((li) => li.addEventListener("click", () => { location.hash = `#/factures/${li.dataset.doc}`; }));
}

function planifierReaffichage() {
  clearTimeout(reaffichage);
  reaffichage = setTimeout(() => {
    rafraichirCompteur();
    const cle = routeCourante();
    // On ne recharge que les pages « liste », jamais une facture en cours de relecture.
    if (!cle.id && (cle.cle === "accueil" || cle.cle === "factures")) afficher();
  }, 800);
}

async function suivre(envoi) {
  for (;;) {
    await new Promise((r) => setTimeout(r, SUIVI_MS));
    try {
      const doc = await api.document(envoi.docId);
      if (doc.statut === "en_cours") continue;
      envoi.etat = doc.statut === "termine" ? "termine" : "echec";
      envoi.message = doc.statut === "termine" ? "" : (doc.message_erreur || "");
      break;
    } catch (e) {
      envoi.etat = "echec";
      envoi.message = e.message;
      break;
    }
  }
  dessinerPlateau();
  planifierReaffichage();
}

async function traiter(envoi) {
  actifs++;
  try {
    const r = await api.envoyer(envoi.fichier);
    envoi.docId = r.id;
    envoi.etat = "en_cours";
    dessinerPlateau();
    planifierReaffichage();
    suivre(envoi);
  } catch (e) {
    envoi.etat = "rejete";
    envoi.message = e.message;
    dessinerPlateau();
  } finally {
    actifs--;
    pomper();
  }
}

function pomper() {
  while (actifs < ENVOIS_SIMULTANES && enAttente.length) traiter(enAttente.shift());
}

function envoyer(fichiers) {
  const liste = [...fichiers];
  if (!liste.length) return;
  const valides = liste.filter((f) => EXTENSIONS.test(f.name));
  const refuses = liste.length - valides.length;
  if (refuses) toast(`${refuses} fichier(s) ignoré(s) : seuls les PDF, PNG et JPEG sont acceptés.`, "bad");
  for (const fichier of valides) {
    const envoi = { nom: fichier.name, fichier, etat: "envoi", docId: null, message: "" };
    envois.push(envoi);
    enAttente.push(envoi);
  }
  if (valides.length) { dessinerPlateau(); pomper(); }
}

// ------------------------------------------------------------------ démarrage

$("#selecteur").addEventListener("change", (e) => { envoyer(e.target.files); e.target.value = ""; });
$("#actions").addEventListener("click", (e) => { if (e.target.closest("#deposer")) ctx.deposer(); });

// Glisser-déposer n'importe où dans la page (le navigateur ouvrirait sinon le fichier).
for (const ev of ["dragover", "drop"]) window.addEventListener(ev, (e) => e.preventDefault());
window.addEventListener("drop", (e) => {
  if (e.target.closest?.("#depot")) return; // la zone de dépôt de l'accueil gère déjà son propre dépôt
  if (e.dataTransfer?.files?.length) envoyer(e.dataTransfer.files);
});

const champNom = $("#utilisateur");
champNom.value = utilisateur();
champNom.addEventListener("input", () => localStorage.setItem("bidoc_utilisateur", champNom.value.trim()));

window.addEventListener("hashchange", afficher);
rafraichirCompteur();
afficher();
