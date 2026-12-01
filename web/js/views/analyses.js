import { api } from "../api.js";
import { esc, formatMontant, formatPourcent, libelleChamp } from "../util.js";
import { vide, squelette, carteKpi } from "../ui.js";

const MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];

function libelleMois(aaaamm) {
  const [a, m] = aaaamm.split("-");
  return `${MOIS[Number(m) - 1] ?? m} ${a.slice(2)}`;
}

function barres(lignes, { valeur, libelle, texte, alerte = false }) {
  if (!lignes.length) return `<div class="vide" style="padding:24px">Pas encore de données.</div>`;
  const max = Math.max(...lignes.map(valeur), 0) || 1;
  return `<div class="barres">${lignes.map((l) => `<div class="barre">
      <span class="lib" dir="auto" title="${esc(libelle(l))}">${esc(libelle(l))}</span>
      <div class="rail"><div class="rempli ${alerte ? "alerte" : ""}" style="width:${Math.max(2, (valeur(l) / max) * 100)}%"></div></div>
      <span class="v num">${esc(texte(l))}</span></div>`).join("")}</div>`;
}

function histogramme(points) {
  if (!points.length) return `<div class="vide" style="padding:24px">Aucune date d'émission exploitable.</div>`;
  const max = Math.max(...points.map((p) => p.montant)) || 1;
  return `<div class="histo">${points.map((p) => `<div class="col" title="${esc(formatMontant(p.montant, p.devise))}">
      <span class="m num">${esc(formatMontant(p.montant, p.devise, false))}</span>
      <div class="tige" style="height:${Math.max(2, (p.montant / max) * 120)}px"></div>
      <small>${esc(libelleMois(p.mois))}</small></div>`).join("")}</div>`;
}

function activite(m) {
  const devises = Object.entries(m.totaux_par_devise);
  if (!m.nombre_factures) {
    return `<div class="card">${vide("Rien à analyser pour l'instant", "Les chiffres apparaissent dès que des factures sont traitées.", "analyses")}</div>`;
  }
  const kpis = devises.map(([d, t]) => carteKpi({
    libelle: `Total TTC (${d})`, valeur: formatMontant(t.ttc, d, false), ton: "brand", ico: "euro",
    aide: `${t.nombre} facture(s) · HT ${formatMontant(t.ht, d)} · TVA ${formatMontant(t.tva, d)}`,
  })).join("");

  // Un histogramme par devise : additionner des devises différentes n'aurait pas de sens.
  const parDevise = devises.map(([d]) => {
    const pts = m.montant_par_mois.filter((p) => p.devise === d);
    return `<div class="card"><header><h3>Montant facturé par mois (${esc(d)})</h3></header><div class="corps">${histogramme(pts)}</div></div>`;
  }).join("");

  const top = (titre, liste) => `<div class="card"><header><h3>${titre}</h3></header><div class="corps">${barres(liste, {
    valeur: (x) => x.montant, libelle: (x) => x.nom, texte: (x) => formatMontant(x.montant, x.devise),
  })}</div></div>`;

  const produits = m.top_produits.length
    ? `<table class="tableau"><thead><tr><th>Produit</th><th class="droite">Quantité</th><th class="droite">Montant</th><th class="droite">Factures</th></tr></thead>
        <tbody>${m.top_produits.map((p) => `<tr><td dir="auto"><b>${esc(p.designation)}</b></td>
          <td class="droite num">${esc(p.quantite)}</td><td class="droite num">${esc(formatMontant(p.montant, p.devise))}</td>
          <td class="droite num">${p.nombre}</td></tr>`).join("")}</tbody></table>`
    : `<div class="vide" style="padding:24px">Aucune ligne de produit détectée.</div>`;

  return `<div class="grille g4">${kpis}</div>
    <div class="grille" style="margin-top:18px">${parDevise}
      <div class="grille g2">${top("Principaux fournisseurs", m.top_fournisseurs)}${top("Principaux clients", m.top_clients)}</div>
      <div class="card"><header><h3>Produits les plus présents</h3></header>${produits}</div></div>`;
}

function qualite(s) {
  const total = s.volume_total;
  if (!total) return `<div class="card">${vide("Aucune donnée", "Déposez des factures pour mesurer la qualité de la lecture.", "analyses")}</div>`;
  const parStatut = s.volume_par_statut;
  const langues = Object.entries(s.volume_par_langue);
  const champs = Object.entries(s.taux_reussite_par_champ).sort((a, b) => a[1] - b[1]);

  return `<div class="grille g4">
      ${carteKpi({ libelle: "Factures", valeur: total, ico: "fichiers", ton: "brand", aide: `${parStatut.termine ?? 0} traitées` })}
      ${carteKpi({ libelle: "En cours", valeur: parStatut.en_cours ?? 0, ico: "horloge", ton: "info", aide: "Traitement automatique" })}
      ${carteKpi({ libelle: "En échec", valeur: parStatut.echec ?? 0, ico: "alerte", ton: "warn", aide: "À renvoyer ou saisir à la main" })}
    </div>
    <div class="grille g2" style="margin-top:18px">
      <div class="card"><header><h3>Factures à relire, par langue</h3></header><div class="corps">${langues.length
        ? barres(langues, { valeur: ([, n]) => n, libelle: ([l]) => l.toUpperCase(), texte: ([l, n]) => `${n} · ${formatPourcent(s.taux_relecture_par_langue[l] ?? 0)}`, alerte: true })
        : `<div class="vide" style="padding:24px">Pas encore de données.</div>`}
        <p class="muted" style="margin-top:12px;font-size:13px">Le pourcentage indique la part des factures de la langue qui demandent une relecture humaine.</p></div></div>
      <div class="card"><header><h3>Fiabilité de la lecture, par champ</h3></header><div class="corps">${barres(champs, {
        valeur: ([, t]) => t, libelle: ([n]) => libelleChamp(n), texte: ([, t]) => formatPourcent(t),
      })}
        <p class="muted" style="margin-top:12px;font-size:13px">Part des lectures dont la confiance dépasse le seuil de relecture. Les champs les plus fragiles sont en haut.</p></div></div>
    </div>`;
}

export async function analyses(racine, ctx, requete = "") {
  ctx.entete("Analyses", "Ce que vous facturez, et la fiabilité de la lecture automatique.", "");
  racine.innerHTML = squelette(3, 120);
  const [m, s] = await Promise.all([api.metier(), api.statistiques()]);

  let onglet = new URLSearchParams(requete).get("onglet") === "qualite" ? "qualite" : "activite";

  function rendre() {
    racine.innerHTML = `<div class="onglets" role="tablist">
        <button role="tab" data-onglet="activite" class="${onglet === "activite" ? "actif" : ""}">Activité</button>
        <button role="tab" data-onglet="qualite" class="${onglet === "qualite" ? "actif" : ""}">Qualité de la lecture</button>
      </div>
      <div>${onglet === "activite" ? activite(m) : qualite(s)}</div>`;
    racine.querySelectorAll("[data-onglet]").forEach((b) => b.addEventListener("click", () => {
      onglet = b.dataset.onglet;
      history.replaceState(null, "", `#/analyses?onglet=${onglet}`);
      rendre();
    }));
  }
  rendre();
}
