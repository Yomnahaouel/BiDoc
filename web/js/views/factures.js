import { api } from "../api.js";
import { esc, formatMontant, depuis, debounce, LIBELLES_METHODE } from "../util.js";
import { icone, badge, vide, squelette, brancherLiens, $ } from "../ui.js";

const TAILLE = 12;

function lireFiltres(requete) {
  const p = new URLSearchParams(requete);
  return {
    q: p.get("q") || "",
    statut: p.get("statut") || "",
    langue: p.get("langue") || "",
    relecture: p.get("relecture") || "",
    valide: p.get("valide") || "",
    page: Math.max(1, Number(p.get("page")) || 1),
  };
}

function versHash(f) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v && !(k === "page" && v === 1)) p.set(k, v);
  const t = p.toString();
  return `#/factures${t ? `?${t}` : ""}`;
}

const paramsApi = (f) => ({
  q: f.q, statut: f.statut, langue: f.langue, necessite_relecture: f.relecture, valide: f.valide,
  page: f.page, taille_page: TAILLE,
});

function options(liste, courant) {
  return liste.map(([v, l]) => `<option value="${esc(v)}" ${v === courant ? "selected" : ""}>${esc(l)}</option>`).join("");
}

function ligne(d) {
  return `<tr class="lien" data-lien="#/factures/${esc(d.id)}">
    <td><div class="cellule-nom"><span class="ico">${icone("fichiers")}</span>
      <div><b dir="auto">${esc(d.fournisseur || d.nom_fichier)}</b><small>${esc(d.nom_fichier)} · ${esc(depuis(d.cree_le))}</small></div></div></td>
    <td class="droite num">${d.total_ttc ? formatMontant(d.total_ttc, d.devise || "") : "—"}</td>
    <td><span class="tag">${esc((d.langue || "—").toUpperCase())}</span> <span class="muted">${esc(LIBELLES_METHODE[d.methode_lecture] ?? "")}</span></td>
    <td>${badge(d)}${d.nb_champs_a_verifier ? `<div class="mini">${d.nb_champs_a_verifier} champ(s) à vérifier</div>` : ""}</td>
    <td class="droite muted">${icone("fleche")}</td>
  </tr>`;
}

export async function factures(racine, ctx, requete = "") {
  let f = lireFiltres(requete);
  ctx.entete("Factures", "Toutes les factures reçues, avec leur état.", `
    <a class="btn" id="exp-csv">${icone("telecharger")} CSV</a>
    <a class="btn" id="exp-xlsx">${icone("telecharger")} Excel</a>`);

  racine.innerHTML = `
    <div class="card">
      <div class="filtres">
        <div class="champ-recherche">${icone("recherche")}<input id="f-q" placeholder="Rechercher un nom de fichier…" value="${esc(f.q)}"></div>
        <select id="f-valide">${options([["", "Toutes les validations"], ["false", "À valider"], ["true", "Validées"]], f.valide)}</select>
        <select id="f-relecture">${options([["", "Relecture : toutes"], ["true", "À relire"], ["false", "Sans alerte"]], f.relecture)}</select>
        <select id="f-langue">${options([["", "Toutes les langues"], ["fr", "Français"], ["ar", "Arabe"], ["mixte", "Mixte"]], f.langue)}</select>
        <select id="f-statut">${options([["", "Tous les états"], ["termine", "Traitées"], ["en_cours", "En cours"], ["echec", "En échec"]], f.statut)}</select>
      </div>
      <div id="liste">${squelette(5, 56)}</div>
    </div>`;

  const conteneur = $("#liste", racine);

  async function charger() {
    // Met l'URL à jour sans déclencher de navigation : la page (et surtout le
    // champ de recherche, qui garde le focus) n'est pas reconstruite.
    history.replaceState(null, "", versHash(f));
    const filtresExport = { statut: f.statut, langue: f.langue, necessite_relecture: f.relecture, valide: f.valide };
    $("#exp-csv").href = api.urlExport("csv", filtresExport);
    $("#exp-xlsx").href = api.urlExport("xlsx", filtresExport);

    const reponse = await api.liste(paramsApi(f));
    const pages = Math.max(1, Math.ceil(reponse.total / TAILLE));

    if (!reponse.documents.length) {
      const filtre = f.q || f.statut || f.langue || f.relecture || f.valide;
      conteneur.innerHTML = vide(
        filtre ? "Aucun résultat" : "Aucune facture",
        filtre ? "Essayez d'élargir vos filtres." : "Déposez votre première facture avec le bouton en haut à droite.",
        filtre ? "recherche" : "depot",
      );
      return;
    }
    conteneur.innerHTML = `
      <table class="tableau">
        <thead><tr><th>Facture</th><th class="droite">Montant TTC</th><th>Langue · lecture</th><th>État</th><th></th></tr></thead>
        <tbody>${reponse.documents.map(ligne).join("")}</tbody>
      </table>
      <div class="pagination">
        <span>${reponse.total} facture(s) · page ${f.page} / ${pages}</span>
        <span class="actions">
          <button class="btn petit" id="prec" ${f.page <= 1 ? "disabled" : ""}>${icone("retour")} Précédente</button>
          <button class="btn petit" id="suiv" ${f.page >= pages ? "disabled" : ""}>Suivante ${icone("fleche")}</button>
        </span>
      </div>`;
    brancherLiens(conteneur);
    $("#prec", conteneur)?.addEventListener("click", () => aller({ page: f.page - 1 }));
    $("#suiv", conteneur)?.addEventListener("click", () => aller({ page: f.page + 1 }));
  }

  const aller = (patch) => { f = { ...f, page: 1, ...patch }; return charger(); };
  $("#f-q", racine).addEventListener("input", debounce((e) => aller({ q: e.target.value.trim() }), 300));
  for (const [id, cle] of [["f-valide", "valide"], ["f-relecture", "relecture"], ["f-langue", "langue"], ["f-statut", "statut"]]) {
    $(`#${id}`, racine).addEventListener("change", (e) => aller({ [cle]: e.target.value }));
  }

  await charger();
}
