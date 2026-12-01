// Tests des fonctions pures : `node --test web/js/`
import test from "node:test";
import assert from "node:assert/strict";
import {
  esc, parseDate, depuis, formatMontant, formatPourcent, valeurRetenue, estAVerifier, niveauConfiance,
  etatMetier, sens, lignesPourApi, largeursRelatives, libelleChamp, enTexte, debounce, GROUPES_CHAMPS, LIBELLES_CHAMPS,
} from "./util.js";

test("esc neutralise le HTML d'une valeur extraite", () => {
  assert.equal(esc(`<img src=x onerror="alert(1)">`), "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;");
  assert.equal(esc(null), "");
  assert.equal(esc("A & B"), "A &amp; B");
});

test("parseDate traite une date sans fuseau comme de l'UTC", () => {
  assert.equal(parseDate("2026-01-01T10:00:00").toISOString(), "2026-01-01T10:00:00.000Z");
  assert.equal(parseDate("2026-01-01T10:00:00+00:00").toISOString(), "2026-01-01T10:00:00.000Z");
  assert.equal(parseDate("2026-01-01T11:00:00+01:00").toISOString(), "2026-01-01T10:00:00.000Z");
  assert.equal(parseDate("n'importe quoi"), null);
  assert.equal(parseDate(null), null);
});

test("depuis exprime l'ancienneté", () => {
  const now = new Date("2026-01-01T12:00:00Z");
  assert.equal(depuis("2026-01-01T11:59:50Z", now), "à l'instant");
  assert.equal(depuis("2026-01-01T11:30:00Z", now), "il y a 30 min");
  assert.equal(depuis("2026-01-01T09:00:00Z", now), "il y a 3 h");
  assert.equal(depuis("2025-12-31T10:00:00Z", now), "hier");
  assert.equal(depuis(null, now), "—");
});

test("formatMontant : 3 décimales en TND, 2 ailleurs, tiret si absent", () => {
  assert.match(formatMontant("1234.5", "TND"), /1\s?234,500\sTND/);
  assert.match(formatMontant(10, "EUR"), /10,00\sEUR/);
  assert.equal(formatMontant(null, "TND"), "—");
  assert.equal(formatMontant("abc"), "—");
});

test("formatPourcent", () => {
  assert.match(formatPourcent(0.6), /60\s%/);
  assert.equal(formatPourcent(null), "—");
});

test("la valeur corrigée prime sur la valeur extraite", () => {
  assert.equal(valeurRetenue({ valeur: "a", valeur_corrigee: "b" }), "b");
  assert.equal(valeurRetenue({ valeur: "a", valeur_corrigee: null }), "a");
  assert.equal(valeurRetenue({ valeur: "a", valeur_corrigee: "" }), "");
});

test("confiance : seuil et niveaux", () => {
  assert.equal(estAVerifier({ confiance: 0.79 }), true);
  assert.equal(estAVerifier({ confiance: 0.8 }), false);
  assert.equal(estAVerifier({ confiance: null }), false);
  assert.equal(niveauConfiance(0.95), "ok");
  assert.equal(niveauConfiance(0.6), "moyen");
  assert.equal(niveauConfiance(0.2), "bas");
  assert.equal(niveauConfiance(null), "inconnu");
});

test("etatMetier résume la situation d'une facture", () => {
  assert.equal(etatMetier({ statut: "en_cours" }).cle, "en_cours");
  assert.equal(etatMetier({ statut: "echec" }).cle, "echec");
  assert.equal(etatMetier({ statut: "termine", valide: true, necessite_relecture: true }).cle, "validee");
  assert.equal(etatMetier({ statut: "termine", valide: false, necessite_relecture: true }).cle, "a_relire");
  assert.equal(etatMetier({ statut: "termine", valide: false, necessite_relecture: false }).cle, "a_valider");
});

test("sens détecte l'arabe", () => {
  assert.equal(sens("مؤسسات بن صالح"), "rtl");
  assert.equal(sens("Société Alpha"), "ltr");
  assert.equal(sens("FAC-2026 مؤسسة"), "rtl");
  assert.equal(sens(null), "ltr");
});

test("lignesPourApi ignore les lignes vides et normalise en texte", () => {
  const sortie = lignesPourApi([
    { designation: " Ciment ", quantite: 2, prix_unitaire: "50", montant: 100 },
    { designation: "", quantite: "", prix_unitaire: "", montant: "" },
    { designation: "  ", quantite: null, prix_unitaire: undefined, montant: "" },
  ]);
  assert.deepEqual(sortie, [{ designation: "Ciment", quantite: "2", prix_unitaire: "50", montant: "100" }]);
});

test("largeursRelatives", () => {
  assert.deepEqual(largeursRelatives([10, 5, 0]), [100, 50, 0]);
  assert.deepEqual(largeursRelatives([0, 0]), [0, 0]);
  assert.deepEqual(largeursRelatives([]), []);
});

test("tous les champs des groupes ont un libellé et aucun n'est affiché deux fois", () => {
  const vus = GROUPES_CHAMPS.flatMap((g) => g.champs);
  assert.equal(new Set(vus).size, vus.length);
  for (const nom of vus) assert.ok(LIBELLES_CHAMPS[nom], `libellé manquant : ${nom}`);
  assert.equal(libelleChamp("inconnu"), "inconnu");
});

test("enTexte", () => {
  assert.equal(enTexte(null), "");
  assert.equal(enTexte(12), "12");
  assert.equal(enTexte({ a: 1 }), '{"a":1}');
});

test("debounce n'exécute que le dernier appel", async () => {
  let appels = [];
  const f = debounce((x) => appels.push(x), 20);
  f(1); f(2); f(3);
  await new Promise((r) => setTimeout(r, 60));
  assert.deepEqual(appels, [3]);
});
