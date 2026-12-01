// Accès à l'API REST (même origine : le site est servi par l'API elle-même).

async function appeler(url, options = {}) {
  let reponse;
  try {
    reponse = await fetch(url, options);
  } catch {
    throw new Error("Impossible de joindre le serveur. Vérifiez qu'il est démarré.");
  }
  if (!reponse.ok) {
    let detail = `Erreur ${reponse.status}`;
    try {
      const corps = await reponse.json();
      if (corps.detail) detail = typeof corps.detail === "string" ? corps.detail : JSON.stringify(corps.detail);
    } catch { /* corps non JSON : on garde le message générique */ }
    const erreur = new Error(detail);
    erreur.statut = reponse.status;
    throw erreur;
  }
  return reponse;
}

const json = async (url, options) => (await appeler(url, options)).json();

function requete(params = {}) {
  const p = new URLSearchParams();
  for (const [cle, valeur] of Object.entries(params)) {
    if (valeur !== undefined && valeur !== null && valeur !== "") p.set(cle, valeur);
  }
  const texte = p.toString();
  return texte ? `?${texte}` : "";
}

const envoiJson = (methode, corps) => ({
  method: methode,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(corps ?? {}),
});

export const api = {
  liste: (params) => json(`/documents${requete(params)}`),
  document: (id) => json(`/documents/${encodeURIComponent(id)}`),
  statistiques: () => json("/statistiques"),
  metier: () => json("/statistiques/metier"),
  anomalies: () => json("/anomalies"),
  demander: (question) => json("/assistant", envoiJson("POST", { question })),
  envoyer: (fichier) => {
    const corps = new FormData();
    corps.append("fichier", fichier, fichier.name);
    return json("/documents", { method: "POST", body: corps });
  },
  corriger: (id, nom, valeur) => json(`/documents/${encodeURIComponent(id)}/champs/${nom}`, envoiJson("PATCH", { valeur })),
  valider: (id, par) => json(`/documents/${encodeURIComponent(id)}/validation`, envoiJson("POST", { valide_par: par || "anonyme" })),
  annulerValidation: (id) => json(`/documents/${encodeURIComponent(id)}/validation`, { method: "DELETE" }),
  pages: (id) => json(`/documents/${encodeURIComponent(id)}/pages`),
  urlPage: (id, n) => `/documents/${encodeURIComponent(id)}/pages/${n}.png`,
  relancer: (id) => json(`/documents/${encodeURIComponent(id)}/relancer`, { method: "POST" }),
  supprimer: (id) => appeler(`/documents/${encodeURIComponent(id)}`, { method: "DELETE" }),
  urlFichier: (id) => `/documents/${encodeURIComponent(id)}/fichier`,
  urlExport: (format, params) => `/documents/export${requete({ format, ...params })}`,
};
