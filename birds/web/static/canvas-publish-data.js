// « Publier » (docs/PUBLISH.md): the sentences (FR/EN) and the logic of the dialog, free of the page so it is tested
// alone (tests/js/canvas-publish.test.mjs). Everything shown comes from the server's answers; nothing is guessed.

export const TERMS = "https://vercel.com/pricing"; // opened in a new tab by a click, never fetched by the page

export const PUB_STRINGS = {
  fr: {
    "pub.title": "Publier votre app",
    "pub.sub": "Elle aura une adresse à partager. Tout reste à vous, sur vos comptes.",
    "pub.close": "Fermer",
    "pub.loading": "Un instant…",
    "pub.m.title": "Gérer la publication",
    "pub.m.tab.versions": "Versions",
    "pub.m.tab.settings": "Réglages",
    "pub.m.version": "Version {n}",
    "pub.m.copyof": "reprise de la version {n}",
    "pub.m.back": "Revenir à cette version",
    "pub.m.new": "Publier la nouvelle version",
    "pub.m.again": "Remettre en ligne",
    "pub.m.behind": "Bird a {n} versions de plus que ce qui est en ligne.",
    "pub.m.behind.one": "Bird a 1 version de plus que ce qui est en ligne.",
    "pub.m.offline": "Retirée du web",
    "pub.m.none": "Cette app n'est pas en ligne.",
    "pub.m.where": "Hébergement",
    "pub.m.code": "Code",
    "pub.m.off": "Retirer du web",
    "pub.m.off.what": "L'adresse ne répondra plus. Votre app et ses versions restent dans Bird.",
    "pub.m.off.ask": "Retirer {host} du web ? L'adresse cessera de répondre tout de suite. Vous pourrez republier, l'adresse peut alors changer.",
    "pub.m.off.done": "L'app est retirée du web.",
    "pub.m.account": "Connexion à Vercel",
    "pub.m.dis": "Déconnecter Vercel",
    "pub.m.dis.what": "Bird perd l'accès à votre compte Vercel. Ce qui est en ligne le reste.",
    "pub.m.dis.gone": "Vercel est déconnecté. Ce qui est en ligne le reste. Reconnectez Vercel pour mettre à jour ou retirer cette app.",
    "pub.m.reconnect": "Reconnecter Vercel",
    "pub.c.live": "En ligne",
    "pub.c.behind": "En ligne · {n} versions de retard",
    "pub.c.behind.one": "En ligne · 1 version de retard",
    "pub.c.open": "Ouvrir",
    "pub.c.manage": "Gérer",
    "pub.c.new": "Publier la nouvelle version",
    "pub.c.diff": "Voir ce qui change",
    "pub.c.label": "Publication de {name}",
    "pub.set.title": "Publication",
    "pub.set.for": "À quoi ça sert",
    "pub.set.for.text": "Mettre en ligne les apps créées avec Bird, à une adresse à partager, sur votre compte Vercel.",
    "pub.set.account": "Connectez-vous à votre compte Bird pour publier.",
    "pub.set.off": "Non connecté",
    "pub.set.disconnect": "Déconnecter",
    "pub.set.disconnect.ask": "Vos apps restent en ligne sur votre compte Vercel. Bird ne pourra plus les mettre à jour ni les retirer.",
    "pub.set.disconnected": "Vercel est déconnecté.",
    "pub.set.made": "Créé par Bird",
    "pub.set.none": "Aucune app en ligne pour l'instant.",
    "pub.set.offline": "retirée du web",
    "pub.set.err": "L'action n'a pas abouti. Rien n'a été modifié.",
    "pub.account": "Créez un compte Bird pour publier : vos accès y sont gardés chiffrés.",
    "pub.account.go": "Créer un compte ou se connecter",
    "pub.l1": "Mettre en ligne",
    "pub.l1.what": "avec Vercel, un hébergeur. Gratuit sur l'offre gratuite de Vercel, selon leurs conditions.",
    "pub.l1.connect": "Connecter Vercel",
    "pub.l1.wait": "Terminez dans l'onglet qui vient de s'ouvrir. Cette page se met à jour toute seule.",
    "pub.l3": "Garder le code",
    "pub.optional": "Facultatif",
    "pub.l3.what": "avec GitHub, pour l'historique et pour le reprendre ailleurs.",
    "pub.l3.connect": "Connecter GitHub",
    "pub.l3.keep": "Enregistrer chaque version publiée dans {repo}",
    "pub.l3.new": "le dépôt privé {repo}",
    "pub.l3.off": "GitHub n'est pas proposé sur ce Bird.",
    "pub.connected": "Connecté",
    "pub.team": "espace {team}",
    "pub.change": "Changer",
    "pub.declined": "Connexion annulée. Rien n'a été modifié.",
    "pub.retry": "Réessayer",
    "pub.lost": "La connexion a expiré.",
    "pub.unlinked": "La connexion à Vercel n'a pas abouti. Rien n'a été modifié.",
    "pub.reconnect": "Reconnecter",
    "pub.scope.open": "Ouvrir Vercel",
    "pub.foot.what": "Ce que Bird voit, ce qui peut coûter",
    "pub.terms": "Voir les conditions de Vercel",
    "pub.fact.free": "Gratuit",
    "pub.fact.free.v": "L'offre gratuite de Vercel, selon leurs conditions.",
    "pub.fact.cost": "Peut coûter",
    "pub.fact.cost.v": "Sur votre compte, jamais via Bird : ce qui dépasse l'offre gratuite de Vercel, selon leurs conditions.",
    "pub.fact.sees": "Ce que Bird voit",
    "pub.fact.sees.v": "Vous autorisez Bird à créer et modifier des projets et des mises en ligne dans le compte ou l'espace Vercel que vous choisissez. Bird ne touche qu'aux apps qu'il a publiées, et seulement quand vous cliquez sur Publier, Revenir ou Retirer. Vos clés ne sont jamais montrées, ni à vous ni au modèle.",
    "pub.continue": "Continuer",
    "pub.cancel": "Annuler",
    "pub.card": "Ce qui sera publié",
    "pub.card.address": "Adresse",
    "pub.card.visible": "Visible par toute personne qui a le lien",
    "pub.card.address.soon": "Vercel confirme l'adresse définitive à la publication.",
    "pub.card.edit": "Modifier",
    "pub.card.name": "Nom dans l'adresse",
    "pub.card.name.ok": "Valider",
    "pub.card.files": "Fichiers",
    "pub.card.files.n": "{n} fichiers · {size}",
    "pub.card.files.one": "1 fichier · {size}",
    "pub.card.files.list": "Voir la liste",
    "pub.card.version": "Version",
    "pub.card.version.v": "Version {n} · {message}",
    "pub.card.rollback": "Remet en ligne la version {n}. L'adresse ne change pas.",
    "pub.card.changes": "{n} fichiers modifiés depuis la version en ligne",
    "pub.card.changes.one": "1 fichier modifié depuis la version en ligne",
    "pub.card.code": "Code",
    "pub.card.code.v": "Dépôt {vis} {repo} sur GitHub.",
    "pub.card.code.sub": "Chaque version publiée y est enregistrée.",
    "pub.vis.private": "privé",
    "pub.vis.public": "public",
    "pub.vis.existing": "existant",
    "pub.card.route": "Trajet",
    "pub.route.git": "Via votre dépôt {repo}, branche {branch}",
    "pub.route.git.sub": "Bird y enregistre cette version, puis Vercel la met en ligne depuis le dépôt.",
    "pub.route.direct": "Envoi direct",
    "pub.route.direct.sub": "Bird envoie les fichiers à Vercel.",
    "pub.route.push.sub": "Cette version est aussi enregistrée dans {repo}, branche {branch}.",
    "pub.route.also": "Aussi dans le dépôt, donc en ligne : {list}",
    "pub.card.where.v": "Votre compte Vercel · espace {team}",
    "pub.card.where.plain": "Votre compte Vercel",
    "pub.card.other": "Cette app a été publiée avec une autre connexion Vercel. Elle sera publiée ici comme une nouvelle app ; l'ancienne adresse reste en ligne sur l'autre compte.",
    "pub.card.cost": "Coût",
    "pub.card.cost.v": "Gratuit sur l'offre gratuite de Vercel, selon leurs conditions.",
    "pub.card.cost.sub": "Rien n'est facturé par Bird.",
    "pub.card.valid": "Carte valable 10 minutes.",
    "pub.card.hidden": "Restent chez vous, non publiés : {list}",
    "pub.blocked": "Ce fichier semble contenir une clé. Publier la rendrait lisible par tous : retirez-la pour publier.",
    "pub.blocked.n": "Ces fichiers semblent contenir une clé. Publier les rendrait lisibles par tous : retirez-les pour publier.",
    "pub.blocked.supabase": "Une clé secrète Supabase se trouve dans ces fichiers. Retirez-la pour publier.",
    "pub.more": "et {n} autres",
    "pub.more.one": "et 1 autre",
    "pub.execs": "Ces fichiers sont des programmes. Vos visiteurs pourraient les télécharger.",
    "pub.execs.one": "Ce fichier est un programme. Vos visiteurs pourraient le télécharger.",
    "pub.toast.done": "{host} est en ligne.",
    "pub.execs.ack": "J'ai vérifié, publier quand même",
    "pub.go": "Publier",
    "pub.go.next": "Publier la nouvelle version",
    "pub.go.back": "Remettre en ligne",
    "pub.stale": "Le projet a changé depuis cette carte.",
    "pub.refresh": "Actualiser",
    "pub.working": "Publication en cours…",
    "pub.step.project": "Préparation du projet",
    "pub.step.upload": "Envoi des fichiers",
    "pub.step.deploy": "Mise en ligne",
    "pub.step.verify": "Vérification",
    "pub.step.github": "Enregistrement du code",
    "pub.step.code": "Enregistrement du code",
    "pub.step.of": "{done} sur {total}",
    "pub.step.failed": "Interrompu",
    "pub.step.skipped": "Non envoyé",
    "pub.done.git": "Mise en ligne depuis votre dépôt {repo}.",
    "pub.done": "Votre app est en ligne.",
    "pub.done.sub": "Vérifiée par Bird : la page répond à son adresse.",
    "pub.done.code": "Le code est enregistré dans {repo}.",
    "pub.code.failed": "Votre app est en ligne. Le code n'a pas été enregistré sur GitHub : {why}",
    "pub.open": "Ouvrir",
    "pub.copy": "Copier le lien",
    "pub.copied": "Lien copié.",
    "pub.manage": "Gérer",
    "pub.failed": "Publication interrompue",
    "pub.back.prev": "Revenir à la version précédente",
    "pub.err": "La publication n'a pas abouti. Rien n'a été modifié.",
    "pub.chip": "Publier",
    "pub.chip.tip": "Mettre cette app en ligne, à une adresse à partager.",
    "pub.chip.live": "En ligne",
    "pub.chip.behind": "{n} versions à publier",
    "pub.chip.behind.one": "1 version à publier",
    "pub.chip.unverified": "Publication à vérifier",
    "pub.chip.offline": "Publier",
  },
  en: {
    "pub.title": "Publish your app",
    "pub.sub": "It gets an address you can share. Everything stays yours, on your accounts.",
    "pub.close": "Close",
    "pub.loading": "One moment…",
    "pub.m.title": "Manage publishing",
    "pub.m.tab.versions": "Versions",
    "pub.m.tab.settings": "Settings",
    "pub.m.version": "Version {n}",
    "pub.m.copyof": "version {n} put back",
    "pub.m.back": "Go back to this version",
    "pub.m.new": "Publish the new version",
    "pub.m.again": "Put back online",
    "pub.m.behind": "Bird has {n} more versions than what is online.",
    "pub.m.behind.one": "Bird has 1 more version than what is online.",
    "pub.m.offline": "Taken offline",
    "pub.m.none": "This app is not online.",
    "pub.m.where": "Hosting",
    "pub.m.code": "Code",
    "pub.m.off": "Take offline",
    "pub.m.off.what": "The address will stop answering. Your app and its versions stay in Bird.",
    "pub.m.off.ask": "Take {host} offline? The address stops answering at once. You can publish again; the address may then change.",
    "pub.m.off.done": "The app is offline.",
    "pub.m.account": "Vercel connection",
    "pub.m.dis": "Disconnect Vercel",
    "pub.m.dis.what": "Bird loses access to your Vercel account. What is online stays online.",
    "pub.m.dis.gone": "Vercel is disconnected. What is online stays online. Reconnect Vercel to update this app or take it offline.",
    "pub.m.reconnect": "Reconnect Vercel",
    "pub.c.live": "Online",
    "pub.c.behind": "Online · {n} versions behind",
    "pub.c.behind.one": "Online · 1 version behind",
    "pub.c.open": "Open",
    "pub.c.manage": "Manage",
    "pub.c.new": "Publish the new version",
    "pub.c.diff": "See what changes",
    "pub.c.label": "Publishing of {name}",
    "pub.set.title": "Publishing",
    "pub.set.for": "What it is for",
    "pub.set.for.text": "Putting the apps made with Bird online, at an address to share, on your Vercel account.",
    "pub.set.account": "Sign in to your Bird account to publish.",
    "pub.set.off": "Not connected",
    "pub.set.disconnect": "Disconnect",
    "pub.set.disconnect.ask": "Your apps stay online on your Vercel account. Bird will no longer be able to update or remove them.",
    "pub.set.disconnected": "Vercel is disconnected.",
    "pub.set.made": "Created by Bird",
    "pub.set.none": "No app online yet.",
    "pub.set.offline": "taken offline",
    "pub.set.err": "The action did not finish. Nothing was changed.",
    "pub.account": "Create a Bird account to publish: your access is kept encrypted there.",
    "pub.account.go": "Create an account or sign in",
    "pub.l1": "Put it online",
    "pub.l1.what": "with Vercel, a hosting service. Free on Vercel's free plan, under their terms.",
    "pub.l1.connect": "Connect Vercel",
    "pub.l1.wait": "Finish in the tab that just opened. This page updates by itself.",
    "pub.l3": "Keep the code",
    "pub.optional": "Optional",
    "pub.l3.what": "with GitHub, for the history and to pick it up elsewhere.",
    "pub.l3.connect": "Connect GitHub",
    "pub.l3.keep": "Save every published version to {repo}",
    "pub.l3.new": "the private repository {repo}",
    "pub.l3.off": "GitHub is not offered on this Bird.",
    "pub.connected": "Connected",
    "pub.team": "team {team}",
    "pub.change": "Change",
    "pub.declined": "Connection cancelled. Nothing was changed.",
    "pub.retry": "Try again",
    "pub.lost": "The connection has expired.",
    "pub.unlinked": "The connection to Vercel did not finish. Nothing was changed.",
    "pub.reconnect": "Reconnect",
    "pub.scope.open": "Open Vercel",
    "pub.foot.what": "What Bird sees, what can cost",
    "pub.terms": "See Vercel's terms",
    "pub.fact.free": "Free",
    "pub.fact.free.v": "Vercel's free plan, under their terms.",
    "pub.fact.cost": "May cost",
    "pub.fact.cost.v": "On your account, never through Bird: whatever goes beyond Vercel's free plan, under their terms.",
    "pub.fact.sees": "What Bird sees",
    "pub.fact.sees.v": "You allow Bird to create and change projects and deployments in the Vercel account or team you choose. Bird only touches the apps it published, and only when you click Publish, Go back or Take offline. Your keys are never shown, to you or to the model.",
    "pub.continue": "Continue",
    "pub.cancel": "Cancel",
    "pub.card": "What will be published",
    "pub.card.address": "Address",
    "pub.card.visible": "Visible to anyone with the link",
    "pub.card.address.soon": "Vercel confirms the final address when publishing.",
    "pub.card.edit": "Edit",
    "pub.card.name": "Name in the address",
    "pub.card.name.ok": "Apply",
    "pub.card.files": "Files",
    "pub.card.files.n": "{n} files · {size}",
    "pub.card.files.one": "1 file · {size}",
    "pub.card.files.list": "See the list",
    "pub.card.version": "Version",
    "pub.card.version.v": "Version {n} · {message}",
    "pub.card.rollback": "Puts version {n} back online. The address does not change.",
    "pub.card.changes": "{n} files changed since the live version",
    "pub.card.changes.one": "1 file changed since the live version",
    "pub.card.code": "Code",
    "pub.card.code.v": "{vis} repository {repo} on GitHub.",
    "pub.card.code.sub": "Every published version is saved there.",
    "pub.vis.private": "Private",
    "pub.vis.public": "Public",
    "pub.vis.existing": "Existing",
    "pub.card.route": "Route",
    "pub.route.git": "Through your repository {repo}, branch {branch}",
    "pub.route.git.sub": "Bird saves this version there, then Vercel puts it online from the repository.",
    "pub.route.direct": "Direct upload",
    "pub.route.direct.sub": "Bird sends the files to Vercel.",
    "pub.route.push.sub": "This version is also saved to {repo}, branch {branch}.",
    "pub.route.also": "Also in the repository, so online: {list}",
    "pub.card.where.v": "Your Vercel account · team {team}",
    "pub.card.where.plain": "Your Vercel account",
    "pub.card.other": "This app was published with another Vercel connection. It will be published here as a new app; the previous address stays online on the other account.",
    "pub.card.cost": "Cost",
    "pub.card.cost.v": "Free on Vercel's free plan, under their terms.",
    "pub.card.cost.sub": "Bird bills nothing.",
    "pub.card.valid": "Card valid for 10 minutes.",
    "pub.card.hidden": "Stay with you, not published: {list}",
    "pub.blocked": "This file seems to contain a key. Publishing would make it readable by anyone: remove it to publish.",
    "pub.blocked.n": "These files seem to contain a key. Publishing would make them readable by anyone: remove them to publish.",
    "pub.blocked.supabase": "A Supabase secret key is in these files. Remove it to publish.",
    "pub.more": "and {n} more",
    "pub.more.one": "and 1 more",
    "pub.execs": "These files are programs. Your visitors could download them.",
    "pub.execs.one": "This file is a program. Your visitors could download it.",
    "pub.toast.done": "{host} is live.",
    "pub.execs.ack": "I checked, publish anyway",
    "pub.go": "Publish",
    "pub.go.next": "Publish the new version",
    "pub.go.back": "Put back online",
    "pub.stale": "The project changed since this card.",
    "pub.refresh": "Refresh",
    "pub.working": "Publishing…",
    "pub.step.project": "Preparing the project",
    "pub.step.upload": "Sending the files",
    "pub.step.deploy": "Going online",
    "pub.step.verify": "Checking",
    "pub.step.github": "Saving the code",
    "pub.step.code": "Saving the code",
    "pub.step.of": "{done} of {total}",
    "pub.step.failed": "Stopped",
    "pub.step.skipped": "Not sent",
    "pub.done.git": "Put online from your repository {repo}.",
    "pub.done": "Your app is live.",
    "pub.done.sub": "Checked by Bird: the page answers at its address.",
    "pub.done.code": "The code is saved in {repo}.",
    "pub.code.failed": "Your app is live. The code was not saved to GitHub: {why}",
    "pub.open": "Open",
    "pub.copy": "Copy link",
    "pub.copied": "Link copied.",
    "pub.manage": "Manage",
    "pub.failed": "Publishing stopped",
    "pub.back.prev": "Go back to the previous version",
    "pub.err": "Publishing did not finish. Nothing was changed.",
    "pub.chip": "Publish",
    "pub.chip.tip": "Put this app online, at an address you can share.",
    "pub.chip.live": "Live",
    "pub.chip.behind": "{n} versions to publish",
    "pub.chip.behind.one": "1 version to publish",
    "pub.chip.unverified": "Publication to check",
    "pub.chip.offline": "Publish",
  },
};

/** The canvas chip from a project's status (POST /api/publish/status): what it says and whether it calls to act. */
export function chipOf(status) {
  const pub = status?.publication;
  // « pending »: a first publication that did not finish (nothing is online yet), so the button still says « Publier »
  if (!pub || pub.state === "offline" || pub.state === "pending") return { kind: "publish", key: "pub.chip", n: 0 };
  if (pub.state === "unverified") return { kind: "unverified", key: "pub.chip.unverified", n: 0 };
  const n = Number(status.behind) || 0;
  if (n > 0) return { kind: "behind", key: n === 1 ? "pub.chip.behind.one" : "pub.chip.behind", n };
  return { kind: "live", key: "pub.chip.live", n: 0 };
}

/** What the tab that connected said (publish-done.js): cancelled, a link that expired, or anything else. */
export const noteOf = (error) => (error === "declined" ? "declined" : error === "state" ? "lost" : "failed");

/** A list cut for display: what is shown and how many are not (so the card says « et 5 autres », never less). */
export function cut(items, max) {
  const all = Array.isArray(items) ? items : [];
  return { shown: all.slice(0, max), rest: Math.max(0, all.length - max) };
}

/** A project name Vercel accepts, as the server checks it (publish_vercel.valid_slug). */
export const validName = (name) => /^[a-z0-9](?:[a-z0-9-]{0,50}[a-z0-9])?$/.test(name) && !name.includes("--");

/** What the person types, brought to an acceptable name as they type (accents dropped, spaces to hyphens). */
export function tidyName(raw) {
  return String(raw || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/-{2,}/g, "-").replace(/^-+/, "").slice(0, 52);
}

export function sizeText(bytes, lang) {
  const n = Number(bytes) || 0;
  const units = lang === "en" ? ["B", "KB", "MB"] : ["o", "Ko", "Mo"];
  const nf = (v, d) => new Intl.NumberFormat(lang === "en" ? "en" : "fr", { maximumFractionDigits: d }).format(v);
  if (n < 1000) return `${nf(n, 0)} ${units[0]}`;
  if (n < 1e6) return `${nf(n / 1000, n < 1e4 ? 1 : 0)} ${units[1]}`;
  return `${nf(n / 1e6, 1)} ${units[2]}`;
}

/** The lines of the checklist. ``github``: {offered, connected, login, repo, existing}; a data plan adds line 2 (lot 3). */
export function linesOf({ vercel, github, dataPlan = false, waiting = "" }) {
  const lines = [{ id: "vercel", n: 1, done: !!vercel?.connected, team: vercel?.team || "", waiting: waiting === "vercel" }];
  if (dataPlan) lines.push({ id: "supabase", n: 2, done: false, locked: !vercel?.connected });
  if (github?.offered || github?.connected)
    lines.push({ id: "github", n: lines.length + 1, optional: true, done: !!github.connected, login: github.login || "",
      repo: github.repo || "", existing: !!github.existing, waiting: waiting === "github" });
  return lines;
}

/** Every visible required line is green: the dialog may go on to the card. */
export const ready = (lines) => lines.every((l) => l.done || l.optional);

const STEPS = ["github", "project", "upload", "deploy", "verify"];

/**
 * The steps shown while publishing, in order: the ones the card gave for its route (``card.steps``: the repository
 * first when the version goes there, no upload when Vercel deploys from it), else the four of a direct upload.
 * ``after`` adds the last one: the code saved to a new repository once the app is online.
 */
export function stepsFor(after, list) {
  const ids = Array.isArray(list) && list.length && list.every((id) => STEPS.includes(id)) ? list : STEPS.slice(1);
  return [...ids, ...(after ? ["code"] : [])].map((id) => ({ id, state: "wait" }));
}

/** What the card says of the route: through the repository, or a direct upload (and whether the code is saved too). */
export function routeOf(card) {
  const r = card?.route || {};
  const names = { repo: r.repo || "", branch: r.branch || "" };
  if (r.kind === "git" && r.repo) return { kind: "git", title: "pub.route.git", sub: "pub.route.git.sub", names, also: Array.isArray(r.also) ? r.also : [] };
  return { kind: "direct", title: "pub.route.direct", names, also: [],
    sub: typeof r.message === "string" && r.message ? null : r.push && r.repo ? "pub.route.push.sub" : "pub.route.direct.sub",
    message: typeof r.message === "string" ? r.message : "" };
}

/** One event of the server's stream applied to the steps (a new list; unknown steps are ignored). */
export function applyEvent(steps, ev) {
  if (ev?.reroute === "direct") {
    // Vercel does not deploy from the repository after all: the files are sent, so that step comes back
    const at = steps.findIndex((s) => s.id === "deploy");
    const next = steps.map((s) => (s.id === "deploy" ? { id: "deploy", state: "wait" } : s));
    if (at >= 0 && !steps.some((s) => s.id === "upload")) next.splice(at, 0, { id: "upload", state: "wait" });
    return next;
  }
  if (!ev || typeof ev.step !== "string") return steps;
  const state = { run: "run", done: "ok", failed: "failed", skipped: "warn" }[ev.state];
  if (!state) return steps;
  const at = steps.findIndex((s) => s.id === ev.step);
  if (at < 0) return steps;
  return steps.map((s, i) => {
    if (i < at && s.state !== "ok" && s.state !== "warn" && state !== "failed") return { ...s, state: "ok" };
    if (i !== at) return s;
    const next = { ...s, state };
    if (Number.isFinite(ev.done) && Number.isFinite(ev.total)) Object.assign(next, { done: ev.done, total: ev.total });
    return next;
  });
}

/** JSON lines out of a text stream: ``push(chunk)`` returns the complete events, keeping a partial line for later. */
export function lineReader() {
  let rest = "";
  return (chunk) => {
    rest += chunk;
    const parts = rest.split("\n");
    rest = parts.pop();
    const out = [];
    for (const p of parts) {
      if (!p.trim()) continue;
      try { out.push(JSON.parse(p)); } catch { /* a broken line is dropped, never shown */ }
    }
    return out;
  };
}

/** « Publier » stays greyed until every warning is ticked; a blocking file leaves it greyed whatever is ticked. */
export function canPublish(card, ticked) {
  if (!card?.confirm || card.blocked?.length) return false;
  return (card.ack || []).every((k) => ticked.includes(k));
}

/** The GitHub target of line 3: the repository the project already goes to, else a new private one. */
export function githubTarget(st, login, name) {
  if (st?.github?.full_name) return { mode: "existing", repo: st.github.full_name, branch: st.github.branch || "main", base: st.github.branch || "main", pr: false, private: true, existing: true };
  return { mode: "new", repo: name, private: true, branch: "main", base: "main", pr: false, existing: false, full: login ? `${login}/${name}` : name };
}

/** « il y a 2 min » / “2 min ago”, from seconds. */
export function ago(at, now, lang) {
  const s = Math.max(0, Math.round(now - at));
  const en = lang === "en";
  if (s < 60) return en ? "just now" : "à l'instant";
  if (s < 3600) return en ? `${Math.floor(s / 60)} min ago` : `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return en ? `${Math.floor(s / 3600)} h ago` : `il y a ${Math.floor(s / 3600)} h`;
  const d = Math.floor(s / 86400);
  return en ? `${d} d ago` : `il y a ${d} j`;
}
