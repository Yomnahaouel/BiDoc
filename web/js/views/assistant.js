import { api } from "../api.js";
import { esc, formatMontant } from "../util.js";
import { icone, toast, brancherLiens, $ } from "../ui.js";

const EXEMPLES = [
  "Combien de factures ai-je reçues ?",
  "Quel est le total facturé par fournisseur ?",
  "Quels sont les produits les plus achetés ?",
  "Quelles factures sont encore à relire ?",
  "كم عدد الفواتير؟",
];

const LIBELLES_COLONNES = {
  fournisseur: "Fournisseur", client: "Client", produit: "Produit", devise: "Devise", mois: "Mois",
  langue: "Langue", numero_facture: "N° de facture", nom_fichier: "Fichier",
};

function nombre(valeur, devise, montant) {
  if (valeur === null || valeur === undefined) return "—";
  return montant ? formatMontant(valeur, devise || "") : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(valeur);
}

function tableauListe(resultat) {
  const factures = resultat.jeu === "factures";
  const entetes = factures ? ["Facture", "N°", "Mois", "Montant TTC"] : ["Produit", "Fournisseur", "Quantité", "Montant"];
  const lignes = resultat.lignes.map((l) => factures
    ? `<tr class="lien" data-lien="#/factures/${esc(l.id)}"><td dir="auto"><b>${esc(l.fournisseur || l.nom_fichier)}</b></td><td>${esc(l.numero_facture || "—")}</td>
        <td>${esc(l.mois || "—")}</td><td class="droite num">${nombre(l.total_ttc, l.devise, true)}</td></tr>`
    : `<tr class="lien" data-lien="#/factures/${esc(l.id)}"><td dir="auto"><b>${esc(l.produit)}</b></td><td dir="auto">${esc(l.fournisseur || "—")}</td>
        <td class="num">${nombre(l.quantite, "", false)}</td><td class="droite num">${nombre(l.montant, l.devise, true)}</td></tr>`).join("");
  return resultat.lignes.length
    ? `<table class="tableau"><thead><tr>${entetes.map((e, i) => `<th class="${i === 3 ? "droite" : ""}">${e}</th>`).join("")}</tr></thead><tbody>${lignes}</tbody></table>` : "";
}

function tableauAgregat(plan, resultat) {
  const montant = ["total_ht", "montant_tva", "total_ttc", "montant", "prix_unitaire"].includes(plan.champ);
  const [premier] = resultat.lignes;
  if (resultat.lignes.length === 1 && resultat.groupes.length === 0) {
    return `<div class="corps"><div class="kpi"><div class="val num">${nombre(premier.valeur, premier.devise, montant)}</div></div></div>`;
  }
  const max = Math.max(...resultat.lignes.map((r) => Math.abs(r.valeur)), 0) || 1;
  const etiquette = (r) => resultat.groupes.map((g) => r[g] ?? "—").join(" · ");
  return `<div class="corps"><div class="barres">${resultat.lignes.map((r) => `<div class="barre">
      <span class="lib" dir="auto" title="${esc(etiquette(r))}">${esc(etiquette(r))}</span>
      <div class="rail"><div class="rempli" style="width:${Math.max(2, (Math.abs(r.valeur) / max) * 100)}%"></div></div>
      <span class="v num">${esc(nombre(r.valeur, r.devise, montant))}</span></div>`).join("")}</div></div>`;
}

function carteReponse(r) {
  const corps = r.resultat.mode === "liste" ? tableauListe(r.resultat) : tableauAgregat(r.plan, r.resultat);
  const filtres = r.plan.filtres.map((f) => `${LIBELLES_COLONNES[f.champ] || f.champ} ${f.operateur} ${f.valeur}`).join(" ; ");
  return `<div class="card" style="margin-bottom:16px">
    <header><h3 dir="auto">${esc(r.question)}</h3></header>
    <div class="corps" style="padding-bottom:6px"><p style="font-weight:600" dir="auto">${esc(r.reponse)}</p></div>
    ${corps}
    <div class="corps" style="padding-top:6px"><details class="muted" style="font-size:13px"><summary style="cursor:pointer">Comment j'ai compris la question</summary>
      Données : ${r.plan.jeu === "factures" ? "factures" : "lignes de produits"} · calcul : ${esc(r.plan.agregat)}${r.plan.champ ? ` sur ${esc(r.plan.champ)}` : ""}${r.plan.grouper_par ? ` · par ${esc(r.plan.grouper_par)}` : ""}${filtres ? ` · filtres : ${esc(filtres)}` : ""}
    </details></div></div>`;
}

export async function assistant(racine, ctx) {
  ctx.entete("Assistant IA", "Posez une question sur vos factures, en français ou en arabe.", "");
  const reponses = [];

  racine.innerHTML = `<div class="card" style="margin-bottom:18px"><div class="corps">
      <form id="form" class="filtres" style="padding:0;border:0">
        <div class="champ-recherche" style="flex:1">${icone("etincelle")}<input id="question" dir="auto" maxlength="400" autocomplete="off"
          placeholder="Ex. : combien avons-nous payé à tel fournisseur en octobre ?"></div>
        <button class="btn primaire" id="envoyer" type="submit">Demander</button>
      </form>
      <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">${EXEMPLES.map((e) => `<button type="button" class="btn petit" data-exemple="${esc(e)}" dir="auto">${esc(e)}</button>`).join("")}</div>
      <p class="muted" style="margin:12px 0 0;font-size:13px">L'assistant lit vos données sans jamais les modifier. Les chiffres sont calculés par l'application, pas inventés par l'IA.</p>
    </div></div><div id="reponses"></div>`;

  const champ = $("#question", racine);
  const bouton = $("#envoyer", racine);

  async function poser(texte) {
    const question = texte.trim();
    if (!question) return;
    bouton.disabled = true;
    bouton.textContent = "Réflexion…";
    try {
      reponses.unshift(await api.demander(question));
      $("#reponses", racine).innerHTML = reponses.map(carteReponse).join("");
      brancherLiens($("#reponses", racine));
      champ.value = "";
    } catch (e) {
      toast(e.message, "bad");
    } finally {
      bouton.disabled = false;
      bouton.textContent = "Demander";
    }
  }

  $("#form", racine).addEventListener("submit", (e) => { e.preventDefault(); poser(champ.value); });
  racine.querySelectorAll("[data-exemple]").forEach((b) => b.addEventListener("click", () => { champ.value = b.dataset.exemple; poser(b.dataset.exemple); }));
  champ.focus();
}
