// Code projects in this browser. Only the chosen capability (cp_…) travels with a chat turn.
export const REG_KEY = "bird.repos";
export const REG_MAX = 20;
const TOKEN = /^cp_[0-9a-f]{32}$/;
const GH_REPO = /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/;
const BRANCH = /^[A-Za-z0-9._\/-]{1,100}$/;

const line = (v, max) =>
  String(v ?? "")
    .replace(/[\u0000-\u001f<>]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, max);

export function cleanRepo(raw) {
  if (!raw || typeof raw !== "object" || typeof raw.id !== "string" || !TOKEN.test(raw.id)) return null;
  const full = typeof raw.full === "string" && GH_REPO.test(raw.full) ? raw.full : "";
  const branch = typeof raw.branch === "string" && BRANCH.test(raw.branch) ? raw.branch : "main";
  return {
    id: raw.id,
    name: line(raw.name, 80) || (full ? full.split("/")[1] : "Projet"),
    kind: full ? "github" : "bird",
    full,
    branch,
    where: raw.where === "local" ? "local" : "web",
    at: Number.isFinite(raw.at) ? raw.at : 0,
  };
}

export const visibleRepos = (list, where) => (list || []).filter((r) => r.where === (where === "local" ? "local" : "web"));

// Only inspect conversations attributed to this account. Never trust a shared browser's old repository index.
export function ownedRepos({wsOwner, convs, conv}, read, removed) {
  if (!wsOwner) return [];
  const found = [];
  for (const row of (convs || []).filter(r => r?.own === wsOwner).slice(0,40)) {
    let c = conv;
    if (row.id !== conv?.id) {
      const raw = read("bird.conv."+row.id);
      if (!raw || raw.length > 500000 || !raw.includes("cp_")) continue;
      try { c = JSON.parse(raw); } catch { continue; }
    }
    if (!c || c.repo?.where === "local") continue;
    found.push(c.repo);
    for (const a of Object.values(c.canvas?.list || {})) if (a?.project) found.push(a.project);
  }
  return visibleRepos(cleanRegistry(found.filter(r=>!removed?.has(r?.id))), "web");
}

// Newest first, one entry per project.
export function cleanRegistry(raw) {
  const out = [];
  for (const r of Array.isArray(raw) ? raw : []) {
    const c = cleanRepo(r);
    if (c && !out.some((x) => x.id === c.id)) out.push(c);
  }
  return out.sort((a, b) => b.at - a.at).slice(0, REG_MAX);
}

export const registryAdd = (list, entry, now = Date.now()) => {
  const c = cleanRepo({ ...entry, at: now });
  return c ? cleanRegistry([c, ...(list || []).filter((x) => x.id !== c.id)]) : cleanRegistry(list);
};
export const registryDrop = (list, id) => cleanRegistry((list || []).filter((x) => x.id !== id));

export function fromState(st, where = "web") {
  const src = st?.source || {};
  return cleanRepo({
    id: st?.project,
    name: st?.name,
    full: src.kind === "github" ? src.full_name : "",
    branch: st?.branch,
    where,
  });
}

// Hide on Bird local's own page.
export const pickerShown = (health) => !health?.bird_local;

// Require an explicit switch after the first message.
export const locked = (conv) => (conv?.turns || []).length > 0;

// A new chat inherits the most recent explicit choice, including no repository.
export function initialRepo(conv, prefs, registry) {
  if (!conv || conv.repo !== undefined || locked(conv)) return conv?.repo ?? null;
  const want = prefs?.repo;
  if (!want || typeof want !== "object") return null;
  return (registry || []).find((r) => r.id === want.id) || null;
}

export function repoPayload(conv) {
  const r = cleanRepo(conv?.repo);
  return r ? { repo: { id: r.id } } : {};
}

export const chipName = (repo) => {
  const r = cleanRepo(repo);
  return r ? (r.full ? r.full.split("/")[1] : r.name) : "";
};

export function repoLine(repo, t) {
  const r = cleanRepo(repo);
  if (!r) return "";
  return r.full ? `GitHub · ${r.full} · ${r.branch}` : `${t("rp.bird")} · ${r.branch}`;
}

export function filterRepos(repos, query) {
  const q = line(query, 100).toLowerCase();
  const list = (Array.isArray(repos) ? repos : []).filter((r) => r && typeof r.full_name === "string" && GH_REPO.test(r.full_name));
  if (!q) return list;
  return list.filter((r) => r.full_name.toLowerCase().includes(q) || String(r.description || "").toLowerCase().includes(q));
}

export function branchRows(branches, def) {
  const names = (Array.isArray(branches) ? branches : []).filter((b) => typeof b === "string" && BRANCH.test(b));
  const first = BRANCH.test(def || "") ? def : names[0] || "main";
  return { rows: [first, ...names.filter((b) => b !== first)].slice(0, 100), selected: first };
}

// Creating a project requires one version.
export const newProjectFiles = (lang, n = 1) => [
  {
    path: "README.md",
    text: lang === "en" ? `# New project ${n}\n\nStarted with Bird.\n` : `# Nouveau projet ${n}\n\nCommencé avec Bird.\n`,
  },
];

export const nextProjectNumber = (registry) =>
  1 + (registry || []).reduce((n, r) => Math.max(n, Number(/^(?:Nouveau projet|New project) (\d{1,4})$/.exec(r.name)?.[1] || 0)), 0);

/** The GitHub connection kept by the code canvas (« bird.github »: the server's sealed value, never the token). */
export function githubOf(raw) {
  try {
    const v = typeof raw === "string" ? JSON.parse(raw) : raw;
    return v && typeof v.sealed === "string" && /^[A-Za-z0-9_.~-]{20,10000}$/.test(v.sealed)
      ? { sealed: v.sealed, login: typeof v.login === "string" ? v.login.slice(0, 60) : "" }
      : null;
  } catch {
    return null;
  }
}

export const RP_STRINGS = {
  fr: {
    "rp.button.none": "Dépôts Git de Bird et GitHub",
    "rp.button.on": "Dépôt : {name}, branche {branch}. Changer",
    "rp.button.locked": "Dépôt de cette conversation : {name}, branche {branch}",
    "rp.title": "Dépôts Git",
    "rp.env": "Environnement",
    "rp.none": "Aucun dépôt",
    "rp.recent": "Dépôts récents",
    "rp.new": "Nouveau dépôt",
    "rp.bird": "Projet Bird",
    "rp.github": "GitHub",
    "rp.gh.connect": "Connecter GitHub",
    "rp.gh.unavailable": "La connexion à GitHub n’est pas configurée sur ce serveur.",
    "rp.gh.retry": "Connexion à GitHub indisponible. Réessayez dans un instant.",
    "rp.gh.as": "GitHub · @{login}",
    "rp.gh.search": "Chercher un dépôt",
    "rp.gh.loading": "Chargement de vos dépôts…",
    "rp.gh.empty": "Aucun dépôt trouvé.",
    "rp.gh.lost": "Reconnectez GitHub.",
    "rp.gh.offline": "GitHub est hors ligne.",
    "rp.branch": "Branche",
    "rp.branch.loading": "Chargement des branches…",
    "rp.attach": "Utiliser ce dépôt",
    "rp.attaching": "Copie du dépôt chez Bird…",
    "rp.back": "Retour",
    "rp.private": "privé",
    "rp.change": "Changer de dépôt",
    "rp.change.note": "Vos prochains messages utiliseront le dépôt choisi.",
    "rp.locked.note": "Ce dépôt est lié à la conversation.",
    "rp.chosen": "Dépôt connecté : {name}",
    "rp.cleared": "Aucun dépôt pour cette conversation",
    "rp.gone": "Le projet « {name} » n'est plus sur le serveur : retiré de la liste.",
    "rp.error": "Impossible de connecter le dépôt : {why}",
  },
  en: {
    "rp.button.none": "Bird and GitHub repositories",
    "rp.button.on": "Repository: {name}, branch {branch}. Change",
    "rp.button.locked": "This conversation's repository: {name}, branch {branch}",
    "rp.title": "Git repositories",
    "rp.env": "Environment",
    "rp.none": "No repository",
    "rp.recent": "Recent repositories",
    "rp.new": "New repository",
    "rp.bird": "Bird project",
    "rp.github": "GitHub",
    "rp.gh.connect": "Connect GitHub",
    "rp.gh.unavailable": "GitHub sign-in is not configured on this server.",
    "rp.gh.retry": "GitHub sign-in is unavailable. Try again shortly.",
    "rp.gh.as": "GitHub · @{login}",
    "rp.gh.search": "Search repositories",
    "rp.gh.loading": "Loading your repositories…",
    "rp.gh.empty": "No repository found.",
    "rp.gh.lost": "Reconnect GitHub.",
    "rp.gh.offline": "GitHub is offline.",
    "rp.branch": "Branch",
    "rp.branch.loading": "Loading the branches…",
    "rp.attach": "Use this repository",
    "rp.attaching": "Copying the repository to Bird…",
    "rp.back": "Back",
    "rp.private": "private",
    "rp.change": "Change repository",
    "rp.change.note": "Your next messages will use the chosen repository.",
    "rp.locked.note": "This repository is linked to the chat.",
    "rp.chosen": "Repository connected: {name}",
    "rp.cleared": "No repository for this conversation",
    "rp.gone": "The project « {name} » is no longer on the server: removed from the list.",
    "rp.error": "Could not connect the repository: {why}",
  },
};
