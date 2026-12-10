// « Connecter un dépôt », the logic without the DOM (tests/js/repo-picker.test.mjs): the repository a conversation
// works on, chosen before its first message (like Claude Code's « Select repository »), optional. A repository is a
// Bird code project (birds/web/codegit_web.py, docs/CODE_PROJECTS.md), opened by its capability (cp_…): one made
// here (« Nouveau projet »), one of the person's earlier ones, or a copy of one of their GitHub repositories on the
// branch they pick (POST /api/code/github/attach). The page keeps the ones it knows in « bird.repos » (this browser
// only, like the conversations that use them), remembers the last choice for the next new conversation, and sends
// {repo: {id}} with each turn: the server gives the model the repository's note and its project tools (the model
// decides whether to use them). repo-picker.js draws the button and its menu.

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

/**
 * One known repository, checked: {id, name, kind: "bird" | "github", full, branch, where, at}, or null. ``where``:
 * the server that holds it, « web » (the hosted Bird) or « local » (Bird local, whose /api/* calls go to the person's
 * computer, local.js): each lists only its own.
 */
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

/** The repositories the server in use holds (« web » or « local »). */
export const visibleRepos = (list, where) => (list || []).filter((r) => r.where === (where === "local" ? "local" : "web"));

/** The list as stored (anything broken left out, one entry per project, newest first, at most REG_MAX). */
export function cleanRegistry(raw) {
  const out = [];
  for (const r of Array.isArray(raw) ? raw : []) {
    const c = cleanRepo(r);
    if (c && !out.some((x) => x.id === c.id)) out.push(c);
  }
  return out.sort((a, b) => b.at - a.at).slice(0, REG_MAX);
}

/** ``entry`` first (newest), the older copy of it removed. */
export const registryAdd = (list, entry, now = Date.now()) => {
  const c = cleanRepo({ ...entry, at: now });
  return c ? cleanRegistry([c, ...(list || []).filter((x) => x.id !== c.id)]) : cleanRegistry(list);
};
export const registryDrop = (list, id) => cleanRegistry((list || []).filter((x) => x.id !== id));

/** The entry for a project state the server answered (/api/code/project/*, /api/code/github/attach). */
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

/** The picker exists everywhere but in the secure mode (Bird local's own page: nothing leaves the computer). */
export const pickerShown = (health) => !health?.bird_local;

/** The repository may be chosen freely until the first message; afterwards only on purpose (« Changer de dépôt »). */
export const locked = (conv) => (conv?.turns || []).length > 0;

/**
 * The repository a new, empty conversation starts with: the last one chosen (prefs.repo), while it is still known
 * here; null for « Aucun dépôt » or nothing remembered. A conversation that already decided keeps its choice.
 */
export function initialRepo(conv, prefs, registry) {
  if (!conv || conv.repo !== undefined || locked(conv)) return conv?.repo ?? null;
  const want = prefs?.repo;
  if (!want || typeof want !== "object") return null;
  return (registry || []).find((r) => r.id === want.id) || null;
}

/** What each turn sends: {repo: {id}} for an attached repository, {} otherwise (an older server ignores it). */
export function repoPayload(conv) {
  const r = cleanRepo(conv?.repo);
  return r ? { repo: { id: r.id } } : {};
}

/** The button's visible words: the repository's short name, nothing at all without one (the icon alone). */
export const chipName = (repo) => {
  const r = cleanRepo(repo);
  return r ? (r.full ? r.full.split("/")[1] : r.name) : "";
};

/** The menu's second line for a repository: « GitHub · owner/name · main » or « Projet Bird · main ». */
export function repoLine(repo, t) {
  const r = cleanRepo(repo);
  if (!r) return "";
  return r.full ? `GitHub · ${r.full} · ${r.branch}` : `${t("rp.bird")} · ${r.branch}`;
}

/** GitHub repositories as listed by /api/code/github/repos, filtered by what is typed (owner/name, description). */
export function filterRepos(repos, query) {
  const q = line(query, 100).toLowerCase();
  const list = (Array.isArray(repos) ? repos : []).filter((r) => r && typeof r.full_name === "string" && GH_REPO.test(r.full_name));
  if (!q) return list;
  return list.filter((r) => r.full_name.toLowerCase().includes(q) || String(r.description || "").toLowerCase().includes(q));
}

/** The branches to offer, the repository's default first and preselected. */
export function branchRows(branches, def) {
  const names = (Array.isArray(branches) ? branches : []).filter((b) => typeof b === "string" && BRANCH.test(b));
  const first = BRANCH.test(def || "") ? def : names[0] || "main";
  return { rows: [first, ...names.filter((b) => b !== first)].slice(0, 100), selected: first };
}

/** The first file of « Nouveau projet » (a project needs one version to exist). */
export const newProjectFiles = (lang, n = 1) => [
  {
    path: "README.md",
    text: lang === "en" ? `# New project ${n}\n\nStarted with Bird.\n` : `# Nouveau projet ${n}\n\nCommencé avec Bird.\n`,
  },
];

/** The next free number for « Nouveau projet N ». */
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
    "rp.button.none": "Connecter un dépôt (facultatif)",
    "rp.button.on": "Dépôt : {name}, branche {branch}. Changer",
    "rp.button.locked": "Dépôt de cette conversation : {name}, branche {branch}",
    "rp.title": "Dépôt de la conversation",
    "rp.lead": "Bird lit et modifie le code de ce dépôt. Chaque modification est une version, sur la branche choisie.",
    "rp.none": "Aucun dépôt",
    "rp.none.hint": "Une conversation ordinaire",
    "rp.recent": "Récents",
    "rp.new": "Nouveau projet",
    "rp.new.hint": "Un dépôt vide chez Bird, versionné",
    "rp.bird": "Projet Bird",
    "rp.github": "GitHub",
    "rp.gh.connect": "Connecter GitHub",
    "rp.gh.connect.hint": "Pour travailler sur vos dépôts, privés compris",
    "rp.gh.token": "Jeton d'accès GitHub",
    "rp.gh.token.go": "Connecter",
    "rp.gh.token.help": "Un jeton à accès fin, droits « Contents » en lecture et écriture.",
    "rp.gh.token.link": "Créer un jeton sur GitHub",
    "rp.gh.as": "Connecté en tant que {login}",
    "rp.gh.search": "Chercher un dépôt",
    "rp.gh.loading": "Chargement de vos dépôts…",
    "rp.gh.empty": "Aucun dépôt trouvé.",
    "rp.gh.lost": "La connexion GitHub a expiré : connectez-vous à nouveau.",
    "rp.gh.offline": "Hors ligne : seuls vos projets Bird sont disponibles.",
    "rp.branch": "Branche",
    "rp.branch.loading": "Chargement des branches…",
    "rp.attach": "Utiliser ce dépôt",
    "rp.attaching": "Copie du dépôt chez Bird…",
    "rp.back": "Retour",
    "rp.private": "privé",
    "rp.change": "Changer de dépôt",
    "rp.change.note": "Vos prochains messages utiliseront le dépôt choisi.",
    "rp.locked.note": "Les messages de cette conversation travaillent sur ce dépôt.",
    "rp.chosen": "Dépôt connecté : {name}",
    "rp.cleared": "Aucun dépôt pour cette conversation",
    "rp.gone": "Le projet « {name} » n'est plus sur le serveur : retiré de la liste.",
    "rp.error": "Impossible de connecter le dépôt : {why}",
  },
  en: {
    "rp.button.none": "Connect a repository (optional)",
    "rp.button.on": "Repository: {name}, branch {branch}. Change",
    "rp.button.locked": "This conversation's repository: {name}, branch {branch}",
    "rp.title": "Conversation repository",
    "rp.lead": "Bird reads and changes the code of this repository. Every change is a version, on the chosen branch.",
    "rp.none": "No repository",
    "rp.none.hint": "An ordinary conversation",
    "rp.recent": "Recent",
    "rp.new": "New project",
    "rp.new.hint": "An empty, versioned repository at Bird",
    "rp.bird": "Bird project",
    "rp.github": "GitHub",
    "rp.gh.connect": "Connect GitHub",
    "rp.gh.connect.hint": "To work on your repositories, private ones included",
    "rp.gh.token": "GitHub access token",
    "rp.gh.token.go": "Connect",
    "rp.gh.token.help": "A fine-grained token, « Contents » read and write.",
    "rp.gh.token.link": "Create a token on GitHub",
    "rp.gh.as": "Connected as {login}",
    "rp.gh.search": "Search a repository",
    "rp.gh.loading": "Loading your repositories…",
    "rp.gh.empty": "No repository found.",
    "rp.gh.lost": "The GitHub connection expired: connect again.",
    "rp.gh.offline": "Offline: only your Bird projects are available.",
    "rp.branch": "Branch",
    "rp.branch.loading": "Loading the branches…",
    "rp.attach": "Use this repository",
    "rp.attaching": "Copying the repository to Bird…",
    "rp.back": "Back",
    "rp.private": "private",
    "rp.change": "Change repository",
    "rp.change.note": "Your next messages will use the chosen repository.",
    "rp.locked.note": "This conversation's messages work on this repository.",
    "rp.chosen": "Repository connected: {name}",
    "rp.cleared": "No repository for this conversation",
    "rp.gone": "The project « {name} » is no longer on the server: removed from the list.",
    "rp.error": "Could not connect the repository: {why}",
  },
};
