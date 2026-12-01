import { api } from "../api.js";
import {
  esc, formatDate, formatMontant, formatPourcent, GROUPES_CHAMPS, libelleChamp, valeurRetenue, enTexte,
  niveauConfiance, estAVerifier, lignesPourApi, LIBELLES_METHODE, sens,
} from "../util.js";
import { icone, badge, vide, squelette, toast, utilisateur, $, $$ } from "../ui.js";

const SUIVI_MS = 1500;

function champHtml(champ, id) {
  const corrige = champ.valeur_corrigee !== null && champ.valeur_corrigee !== undefined;
  const niveau = corrige ? "ok" : niveauConfiance(champ.confiance);
  const etiquette = corrige
    ? `<span class="conf inconnu">Corrigé</span>`
    : `<span class="conf ${niveau}">${formatPourcent(champ.confiance)}${estAVerifier(champ) ? " · à vérifier" : ""}</span>`;
  const courante = enTexte(valeurRetenue(champ));
  return `<div class="champ ${niveau}" data-champ="${esc(champ.nom)}">
    <div class="tete"><label for="c-${esc(champ.nom)}">${esc(libelleChamp(champ.nom))}</label>${etiquette}</div>
    <input id="c-${esc(champ.nom)}" data-nom="${esc(champ.nom)}" data-initial="${esc(courante)}" dir="auto" value="${esc(courante)}" autocomplete="off">
    ${corrige ? `<div class="origine">Extrait : <span dir="auto">${esc(enTexte(champ.valeur)) || "(vide)"}</span></div>` : ""}
  </div>`;
}

function groupesHtml(doc) {
  const parNom = new Map(doc.champs.map((c) => [c.nom, c]));
  const affiches = new Set(["lignes"]);
  let html = "";
  for (const g of GROUPES_CHAMPS) {
    const champs = g.champs.map((n) => parNom.get(n)).filter(Boolean);
    champs.forEach((c) => affiches.add(c.nom));
    if (!champs.length) continue;
    html += `<div class="groupe"><h4>${esc(g.titre)}</h4><div class="corps">${champs.map((c) => champHtml(c, doc.id)).join("")}</div></div>`;
  }
  const autres = doc.champs.filter((c) => !affiches.has(c.nom));
  if (autres.length) html += `<div class="groupe"><h4>Autres</h4><div class="corps">${autres.map((c) => champHtml(c, doc.id)).join("")}</div></div>`;
  return html;
}

function apercuHtml(doc) {
  const url = api.urlFichier(doc.id);
  const contenu = `<div class="pages" id="pages-apercu"><div class="chargement">Chargement de l'aperçu…</div></div>`;
  return `<div class="card apercu">
    <header><h3>Facture d'origine</h3><a class="btn petit discret" href="${url}" target="_blank" rel="noopener">${icone("telecharger")} Ouvrir</a></header>
    <div class="cadre">${contenu}</div>
  </div>`;
}

function bandeau(doc) {
  const aVerifier = doc.champs.filter((c) => estAVerifier(c) && c.valeur_corrigee == null);
  if (doc.valide) {
    return `<div class="bandeau ok">${icone("verifier")}<span>Validée par <b>${esc(doc.valide_par || "anonyme")}</b> le ${esc(formatDate(doc.valide_le))}.</span></div>`;
  }
  if (aVerifier.length) {
    const noms = aVerifier.map((c) => `<span class="tag">${esc(libelleChamp(c.nom))}</span>`).join(" ");
    return `<div class="bandeau warn">${icone("alerte")}<span><b>${aVerifier.length} champ(s) à vérifier</b> — repérés en couleur ci-dessous : ${noms}</span></div>`;
  }
  return `<div class="bandeau ok">${icone("verifier")}<span>Aucune alerte de confiance. Comparez avec la facture, puis validez.</span></div>`;
}

function anomaliesHtml(liste) {
  if (!liste.length) return "";
  return liste.map((a) => `<div class="bandeau ${a.gravite === "haute" ? "bad" : "warn"}">${icone("alerte")}<span><b>${a.type === "doublon" ? "Doublon" : "Anomalie"}</b> — ${esc(a.message)}</span></div>`).join("");
}

function lignesCarte(lignes) {
  return `<div class="card lignes" style="margin-top:20px">
    <header><h3>Lignes de détail</h3>
      <div class="actions"><span class="muted" id="somme"></span>
        <button class="btn petit" id="ajouter">${icone("plus")} Ajouter une ligne</button>
        <button class="btn petit primaire invisible" id="enregistrer-lignes">${icone("enregistrer")} Enregistrer les lignes</button></div></header>
    <div id="lignes-corps"></div></div>`;
}

export async function detail(racine, ctx, id) {
  let doc;
  let minuteur = null;
  let lignes = [];
  let lignesInitiales = "";
  let anomalies = [];
  const arreter = () => { clearTimeout(minuteur); minuteur = null; };

  ctx.entete("Facture", "", "");
  racine.innerHTML = squelette(3, 120);

  try {
    doc = await api.document(id);
  } catch (e) {
    racine.innerHTML = `<div class="card">${vide("Facture introuvable", e.message, "recherche")}</div>`;
    return;
  }

  const surFrappe = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); enregistrerChamps(); }
  };
  document.addEventListener("keydown", surFrappe);

  async function chargerAnomalies() {
    try { anomalies = ((await api.anomalies()).find((a) => a.id === id) || {}).anomalies || []; } catch { anomalies = []; }
  }

  async function recharger() {
    doc = await api.document(id);
    await chargerAnomalies();
    rendre();
    ctx.rafraichirCompteur();
  }

  function suivre() {
    arreter();
    if (doc.statut !== "en_cours") return;
    minuteur = setTimeout(async () => {
      try { doc = await api.document(id); } catch { /* on réessaiera */ }
      if (doc.statut === "en_cours") { suivre(); } else { rendre(); ctx.rafraichirCompteur(); }
    }, SUIVI_MS);
  }

  function entete() {
    const fournisseur = doc.champs.find((c) => c.nom === "fournisseur_nom");
    const titre = (fournisseur && enTexte(valeurRetenue(fournisseur))) || doc.nom_fichier;
    const meta = [doc.nom_fichier, doc.langue ? doc.langue.toUpperCase() : null, LIBELLES_METHODE[doc.methode_lecture],
      doc.duree_traitement_ms ? `${(doc.duree_traitement_ms / 1000).toFixed(1)} s` : null].filter(Boolean).join(" · ");
    let actions = badge(doc);
    if (doc.statut !== "en_cours") {
      actions += `<button class="btn discret" id="relancer" title="Relire la facture avec l'IA (remplace les corrections)">${icone("annuler")} Relancer</button>
        <button class="btn discret" id="supprimer">${icone("corbeille")} Supprimer</button>`;
    }
    if (doc.statut === "termine") {
      actions += doc.valide
        ? `<button class="btn" id="annuler-validation">${icone("annuler")} Annuler la validation</button>`
        : `<button class="btn succes" id="valider">${icone("verifier")} Valider la facture</button>`;
    }
    ctx.entete(titre, meta, actions, { retour: { texte: "Factures", lien: "#/factures" } });
    const h1 = $("#titre");
    if (h1) h1.setAttribute("dir", "auto");
  }

  function rendreLignes() {
    const corps = $("#lignes-corps", racine);
    if (!corps) return;
    corps.innerHTML = lignes.length
      ? `<table class="tableau"><thead><tr><th>Désignation</th><th style="width:110px">Quantité</th><th style="width:140px">Prix unitaire</th><th style="width:140px">Montant</th><th style="width:50px"></th></tr></thead>
        <tbody>${lignes.map((l, i) => `<tr data-i="${i}">
          <td><input data-k="designation" dir="auto" value="${esc(l.designation)}"></td>
          <td><input data-k="quantite" inputmode="decimal" value="${esc(l.quantite)}"></td>
          <td><input data-k="prix_unitaire" inputmode="decimal" value="${esc(l.prix_unitaire)}"></td>
          <td><input data-k="montant" inputmode="decimal" value="${esc(l.montant)}"></td>
          <td><button class="btn petit discret" data-supprimer="${i}" aria-label="Supprimer la ligne">${icone("corbeille")}</button></td></tr>`).join("")}</tbody></table>`
      : vide("Aucune ligne détectée", "Ajoutez les lignes manuellement si la facture en comporte.", "fichiers");
    majSomme();
  }

  function majSomme() {
    const somme = lignes.reduce((t, l) => t + (Number(String(l.montant).replace(",", ".")) || 0), 0);
    const ht = doc.champs.find((c) => c.nom === "sous_total_ht");
    const attendu = ht ? Number(enTexte(valeurRetenue(ht)).replace(",", ".")) : NaN;
    const el = $("#somme", racine);
    if (el) {
      if (!lignes.length || Number.isNaN(attendu)) { el.textContent = ""; }
      else {
        const ok = Math.abs(somme - attendu) < 0.011;
        el.innerHTML = ok
          ? `<span style="color:var(--ok);font-weight:600">Somme ${formatMontant(somme)} — cohérente avec le sous-total</span>`
          : `<span style="color:var(--warn);font-weight:600">Somme ${formatMontant(somme)} ≠ sous-total ${formatMontant(attendu)}</span>`;
      }
    }
    const modifie = JSON.stringify(lignesPourApi(lignes)) !== lignesInitiales;
    $("#enregistrer-lignes", racine)?.classList.toggle("invisible", !modifie);
  }

  function majBarre() {
    const modifies = $$("input[data-nom]", racine).filter((i) => i.value !== i.dataset.initial);
    $$("input[data-nom]", racine).forEach((i) => i.classList.toggle("modifie", i.value !== i.dataset.initial));
    const barre = $("#barre-save", racine);
    barre.classList.toggle("invisible", modifies.length === 0);
    $("#nb-modifs", racine).textContent = `${modifies.length} modification(s) non enregistrée(s)`;
  }

  async function enregistrerChamps() {
    const modifies = $$("input[data-nom]", racine).filter((i) => i.value !== i.dataset.initial);
    if (!modifies.length) return;
    try {
      for (const i of modifies) await api.corriger(id, i.dataset.nom, i.value.trim() === "" ? null : i.value.trim());
      toast(`${modifies.length} correction(s) enregistrée(s)`);
      await recharger();
    } catch (e) { toast(e.message, "bad"); }
  }

  async function chargerApercu() {
    const zone = $("#pages-apercu", racine);
    if (!zone) return;
    try {
      const { nombre } = await api.pages(id);
      zone.innerHTML = Array.from({ length: nombre }, (_, i) => `<img alt="Page ${i + 1}" loading="lazy" src="${api.urlPage(id, i + 1)}">`).join("");
    } catch (e) {
      zone.innerHTML = `<div class="chargement">Aperçu indisponible. <a href="${api.urlFichier(id)}" target="_blank" rel="noopener" style="color:#fff;text-decoration:underline">Ouvrir le fichier</a></div>`;
    }
  }

  function rendre() {
    entete();
    queueMicrotask(chargerApercu);
    if (doc.statut === "en_cours") {
      racine.innerHTML = `<div class="bandeau info"><div class="spinner"></div><span><b>Traitement en cours…</b> lecture, extraction puis vérification. Cette page se met à jour toute seule.</span></div>
        <div class="relecture">${apercuHtml(doc)}<div class="card"><div class="corps">${squelette(6, 52)}</div></div></div>`;
      suivre();
      return;
    }
    if (doc.statut === "echec") {
      racine.innerHTML = `<div class="bandeau bad">${icone("alerte")}<span><b>Le traitement a échoué.</b> ${esc(doc.message_erreur || "Cause inconnue.")}</span></div>
        <div class="relecture">${apercuHtml(doc)}<div class="card">${vide("Aucun champ extrait", "Vous pouvez renvoyer la facture, ou la saisir manuellement.", "alerte")}</div></div>`;
      return;
    }

    const champLignes = doc.champs.find((c) => c.nom === "lignes");
    const sourceLignes = champLignes ? valeurRetenue(champLignes) : [];
    lignes = (Array.isArray(sourceLignes) ? sourceLignes : []).map((l) => ({
      designation: l.designation ?? "", quantite: l.quantite ?? "", prix_unitaire: l.prix_unitaire ?? "", montant: l.montant ?? "",
    }));
    lignesInitiales = JSON.stringify(lignesPourApi(lignes));

    racine.innerHTML = `${bandeau(doc)}${anomaliesHtml(anomalies)}
      <div class="relecture">
        ${apercuHtml(doc)}
        <div>
          <div class="card"><div class="corps">${groupesHtml(doc)}</div></div>
          <div class="barre-save invisible" id="barre-save"><span id="nb-modifs"></span>
            <span class="sp actions"><button class="btn petit discret" id="annuler-modifs" style="color:#cbd5e1">Annuler</button>
            <button class="btn petit primaire" id="enregistrer">${icone("enregistrer")} Enregistrer (Ctrl+S)</button></span></div>
        </div>
      </div>
      ${lignesCarte(lignes)}`;

    $$("input[data-nom]", racine).forEach((i) => i.addEventListener("input", majBarre));
    $("#enregistrer", racine).addEventListener("click", enregistrerChamps);
    $("#annuler-modifs", racine).addEventListener("click", () => {
      $$("input[data-nom]", racine).forEach((i) => { i.value = i.dataset.initial; });
      majBarre();
    });

    rendreLignes();
    $("#lignes-corps", racine).addEventListener("input", (e) => {
      const tr = e.target.closest("tr[data-i]");
      if (tr && e.target.dataset.k) { lignes[Number(tr.dataset.i)][e.target.dataset.k] = e.target.value; majSomme(); }
    });
    $("#lignes-corps", racine).addEventListener("click", (e) => {
      const b = e.target.closest("[data-supprimer]");
      if (b) { lignes.splice(Number(b.dataset.supprimer), 1); rendreLignes(); }
    });
    $("#ajouter", racine).addEventListener("click", () => {
      lignes.push({ designation: "", quantite: "", prix_unitaire: "", montant: "" });
      rendreLignes();
      $$("#lignes-corps tr:last-child input", racine)[0]?.focus();
    });
    $("#enregistrer-lignes", racine).addEventListener("click", async () => {
      try { await api.corriger(id, "lignes", lignesPourApi(lignes)); toast("Lignes enregistrées"); await recharger(); }
      catch (e) { toast(e.message, "bad"); }
    });
  }

  // Les boutons de validation vivent dans l'en-tête de la page (hors `racine`).
  const surClicEntete = async (e) => {
    const valider = e.target.closest("#valider");
    const annuler = e.target.closest("#annuler-validation");
    const relancer = e.target.closest("#relancer");
    const supprimer = e.target.closest("#supprimer");
    if (relancer) {
      if (!confirm("Relancer la lecture ? Les corrections et la validation de cette facture seront remplacées.")) return;
      try { await api.relancer(id); toast("Lecture relancée"); await recharger(); } catch (err) { toast(err.message, "bad"); }
      return;
    }
    if (supprimer) {
      if (!confirm("Supprimer définitivement cette facture ? Cette action est irréversible.")) return;
      try { await api.supprimer(id); toast("Facture supprimée"); location.hash = "#/factures"; } catch (err) { toast(err.message, "bad"); }
      return;
    }
    if (!valider && !annuler) return;
    try {
      if (valider) {
        const modifs = $$("input[data-nom]", racine).some((i) => i.value !== i.dataset.initial);
        if (modifs) { toast("Enregistrez d'abord vos modifications (Ctrl+S).", "bad"); return; }
        await api.valider(id, utilisateur());
        toast("Facture validée");
      } else {
        await api.annulerValidation(id);
        toast("Validation annulée");
      }
      await recharger();
    } catch (err) { toast(err.message, "bad"); }
  };
  $("#actions").addEventListener("click", surClicEntete);

  await chargerAnomalies();
  rendre();

  return () => {
    arreter();
    document.removeEventListener("keydown", surFrappe);
    $("#actions").removeEventListener("click", surClicEntete);
  };
}
