import { api } from "../api.js";
import { esc, formatMontant, depuis } from "../util.js";
import { icone, badge, carteKpi, vide, squelette, brancherLiens, utilisateur, $ } from "../ui.js";

function ligneFacture(d) {
  return `<tr class="lien" data-lien="#/factures/${esc(d.id)}">
    <td><div class="cellule-nom"><span class="ico">${icone("fichiers")}</span>
      <div><b dir="auto">${esc(d.fournisseur || d.nom_fichier)}</b><small>${esc(d.nom_fichier)} · ${esc(depuis(d.cree_le))}</small></div></div></td>
    <td class="droite num">${d.total_ttc ? formatMontant(d.total_ttc, d.devise || "") : "—"}</td>
    <td>${badge(d)}${d.nb_champs_a_verifier ? `<div class="mini">${d.nb_champs_a_verifier} à vérifier</div>` : ""}</td>
  </tr>`;
}

function tableau(documents, videMsg) {
  if (!documents.length) return vide(videMsg.titre, videMsg.texte, videMsg.ico);
  return `<table class="tableau"><tbody>${documents.map(ligneFacture).join("")}</tbody></table>`;
}

export async function accueil(racine, ctx) {
  const nom = utilisateur();
  ctx.entete(nom ? `Bonjour ${nom}` : "Bonjour", "Voici où en sont vos factures.", "");
  racine.innerHTML = `<div class="grille g4">${squelette(4, 110)}</div>`;

  const [stats, metier, aRelire, validees, recentes, anomalies] = await Promise.all([
    api.statistiques(),
    api.metier(),
    api.liste({ statut: "termine", necessite_relecture: true, valide: false, taille_page: 5 }),
    api.liste({ valide: true, taille_page: 1 }),
    api.liste({ taille_page: 6 }),
    api.anomalies().catch(() => []),
  ]);

  const devises = Object.entries(metier.totaux_par_devise);
  const [devPrincipale, tot] = devises[0] ?? [null, null];
  const autres = devises.slice(1).map(([d, t]) => formatMontant(t.ttc, d)).join(" · ");

  racine.innerHTML = `
    <div class="grille g4">
      ${carteKpi({ libelle: "Factures reçues", valeur: stats.volume_total, aide: `${stats.volume_par_statut.termine ?? 0} traitées`, ico: "fichiers", ton: "brand", lien: "#/factures" })}
      ${carteKpi({ libelle: "À relire", valeur: aRelire.total, aide: aRelire.total ? "Cliquez pour les traiter" : "Rien en attente", ico: "alerte", ton: "warn", lien: "#/factures?relecture=true&valide=false" })}
      ${carteKpi({ libelle: "Validées", valeur: validees.total, aide: "Relues par un humain", ico: "verifier", ton: "ok", lien: "#/factures?valide=true" })}
      ${carteKpi({
        libelle: devPrincipale ? `Total TTC (${devPrincipale})` : "Total TTC",
        valeur: tot ? formatMontant(tot.ttc, devPrincipale, false) : "—",
        aide: autres || (tot ? `${tot.nombre} facture(s)` : "Aucune facture traitée"),
        ico: "euro", ton: "info", lien: "#/analyses",
      })}
    </div>
    <div class="grille g-main" style="margin-top:18px">
      <div class="grille">
        <div class="depot" id="depot" tabindex="0" role="button" aria-label="Déposer des factures">
          <div class="rond">${icone("depot")}</div>
          <b>Déposez vos factures ici</b>
          <span>ou cliquez pour parcourir · PDF, PNG, JPEG · plusieurs fichiers possibles</span>
        </div>
        ${anomalies.length ? `<div class="card">
          <header><h3>Anomalies détectées</h3><span class="tag">${anomalies.length}</span></header>
          <table class="tableau"><tbody>${anomalies.slice(0, 4).map((a) => `<tr class="lien" data-lien="#/factures/${esc(a.id)}">
            <td><div class="cellule-nom"><span class="ico">${icone("alerte")}</span><div><b dir="auto">${esc(a.fournisseur || a.nom_fichier)}</b>
            <small>${esc(a.anomalies[0].message)}</small></div></div></td></tr>`).join("")}</tbody></table></div>` : ""}
        <div class="card">
          <header><h3>À relire en priorité</h3><a href="#/factures?relecture=true&valide=false" class="btn petit discret">Tout voir ${icone("fleche")}</a></header>
          ${tableau(aRelire.documents, { titre: "Tout est à jour", texte: "Aucune facture ne demande de relecture.", ico: "verifier" })}
        </div>
      </div>
      <div class="card">
        <header><h3>Dernières factures</h3><a href="#/factures" class="btn petit discret">Historique ${icone("fleche")}</a></header>
        ${tableau(recentes.documents, { titre: "Aucune facture", texte: "Déposez votre première facture pour commencer.", ico: "depot" })}
      </div>
    </div>`;

  brancherLiens(racine);
  const depot = $("#depot", racine);
  depot.addEventListener("click", () => ctx.deposer());
  depot.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") ctx.deposer(); });
  ["dragenter", "dragover"].forEach((ev) => depot.addEventListener(ev, (e) => { e.preventDefault(); depot.classList.add("survol"); }));
  ["dragleave", "drop"].forEach((ev) => depot.addEventListener(ev, (e) => { e.preventDefault(); depot.classList.remove("survol"); }));
  depot.addEventListener("drop", (e) => ctx.envoyer([...e.dataTransfer.files]));
}
