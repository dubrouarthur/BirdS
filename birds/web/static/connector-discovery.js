// Shared by chat and Studio. A fixed editorial selection, with no usage tracking.
// markKey looks up exact, reviewed URLs. A custom server cannot opt in by changing its name.
import { markKey } from "./connector-marks.js";

const picks = new Map(["notion", "canva", "github", "dropbox", "calendly", "miro"].map((id, i) => [id, 6 - i]));
export const popular = (url) => picks.get(markKey({ url })) || 0;

const stop = new Set((
  "a au aux avec ce cet cette ces cherche chercher dans de des du en et la le les l d j " +
  "ma mes mon nos notre ou pour par sur un une vos votre je veux voudrais peux tu moi " +
  "trouver trouve retrouver faire fais creer cree prendre organiser planifier ajouter " +
  "the an my our your and or on in for with to please i want need find search get book create schedule"
).split(" "));

// Keep common task names and abbreviations searchable even when a short description
// uses other words. No inferred equivalence between products (e.g. email != Gmail).
const tasks = [
  ["calendly calcom", "agenda calendrier rendezvous rdv creneau disponibilite reservation calendar booking slot appointment availability"],
  ["granola fathom fireflies", "reunion compte rendu transcription meeting transcript notes"],
  ["canva gamma wixel", "presentation diaporama diapo diapositive slides slide deck"],
  ["canva wixel", "graphisme affiche logo visuel poster design"],
  ["wix webflow framer", "site web website"],
  ["dropbox", "fichier dossier partage stockage file folder storage shared"],
  ["cloudinary", "photo image video media"],
  ["todoist clickup linear monday basecamp", "tache todo task checklist"],
  ["notion", "notes wiki"],
  ["notion-docs", "documentation integration api page base donnees database block bloc"],
  ["zapier-docs", "automatisation workflow automation webhook declencheur trigger zap"],
  ["mintlify-docs", "guide redaction publishing publication navigation mdx writing"],
  ["wikimedia-docs", "api schema endpoint export article donnees dataset"],
  ["artbook-society", "art artiste edition photographe photo photographie evenement artbook artist photography publisher event"],
  ["most-recommended-books", "recommandation bibliographie lecture livre resume saga ordre serie book reading list recommendation series summary"],
  ["miro padlet mural", "tableau blanc whiteboard brainstorming"],
  ["lucid", "diagramme organigramme schema diagram flowchart"],
  ["lottiefiles", "animation motion design"],
  ["prisma planetscale-insights", "bdd base sql database"],
  ["sanity contentful", "cms contenu editorial content"],
  ["attio", "crm contact prospect client opportunity customer sales"],
  ["nuxt-ui svelte astro-docs", "documentation frontend composant component"],
  ["jotform typeform", "formulaire sondage questionnaire enquete form survey poll"],
  ["resend", "mail email courriel transactionnel transactional"],
  ["beehiiv", "newsletter infolettre"],
  ["typefully buffer", "reseaux sociaux social publication post linkedin"],
  ["pandadoc", "devis contrat signature signer quote contract sign"],
  ["stripe paypal", "paiement transaction payment"],
  ["ahrefs", "referencement seo"],
  ["openalex", "etude article recherche scientifique science research paper journal"],
  ["wolfram", "calcul maths mathematique conversion math calculation"],
  ["make", "automatisation automatiser workflow automation"],
  ["github gitlab", "git code ticket issue pull request"],
];
const aliases = new Map();
for (const [ids, words] of tasks) {
  for (const id of ids.split(" ")) aliases.set(id, new Set([...(aliases.get(id) || []), ...words.split(" ")]));
}

function fold(value) {
  return String(value ?? "").toLowerCase().normalize("NFD").replace(/\p{M}/gu, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ").trim()
    .replace(/\brendez vous\b/g, "rendezvous").replace(/\be mails?\b/g, "email");
}

/** Higher scores come first, -1 excludes an entry. Empty searches preserve the caller's ordering. */
export function rank({ name, url, search }, query) {
  const q = fold(query);
  if (!q) return 0;
  const title = fold(name);
  if (title === q || title.replaceAll(" ", "") === q.replaceAll(" ", "")) return 100;
  const terms = new Set(q.replace(/^make (a|an) /, "").split(" ").filter((word) => !stop.has(word)));
  if (!terms.size) return 0;
  const body = fold(search);
  const words = new Set(body.split(" "));
  const tags = aliases.get(markKey({ url }));
  let score = 0;
  for (const word of terms) {
    const stem = word.length > 3 && word.endsWith("s") ? word.slice(0, -1) : word;
    if (title === word) score += 60;
    else if (title.startsWith(word)) score += 35;
    else if (tags?.has(word) || tags?.has(stem)) score += 10;
    else if (title.includes(word)) score += 8;
    else if (words.has(word)) score += 6;
    else if (word.length >= 2 && body.includes(stem)) score += 2;
    else return -1;
  }
  return score / terms.size;
}
