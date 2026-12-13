// Code projects in the canvas, without the DOM (docs/CODE_PROJECTS.md): the file tree from the server's list, a
// unified diff read into lines to paint, the « Bird / Vous / Import » source of a commit, a relative time, and the
// strings FR/EN. Pure functions: tests/js/canvas-git.test.mjs runs them under Node.

// A late /state or /files response cannot replace a newer turn, a local edit or history.
const reads = new WeakMap();
export function refreshGuard(ctx) {
  const { a } = ctx, project = a.project, doc = ctx.doc();
  const current = () => reads.get(a) === current && a.project === project && !a.draft &&
    ctx.doc() === doc && doc === a.versions.at(-1)?.doc && !ctx.committing();
  reads.set(a, current);
  return current;
}

/** The files of a project ({path, size, kind}) as a tree: folders first, then files, each sorted by name. */
export function buildTree(files) {
  const root = { name: "", path: "", dirs: new Map(), files: [] };
  for (const f of files || []) {
    const parts = String(f.path || "").split("/").filter(Boolean);
    if (!parts.length) continue;
    let node = root;
    for (let i = 0; i < parts.length - 1; i++) {
      const name = parts[i];
      if (!node.dirs.has(name))
        node.dirs.set(name, { name, path: parts.slice(0, i + 1).join("/"), dirs: new Map(), files: [] });
      node = node.dirs.get(name);
    }
    node.files.push({ ...f, name: parts.at(-1) });
  }
  const sort = (n) => ({
    name: n.name,
    path: n.path,
    dirs: [...n.dirs.values()].sort((a, b) => a.name.localeCompare(b.name)).map(sort),
    files: n.files.sort((a, b) => a.name.localeCompare(b.name)),
  });
  return sort(root);
}

/** How many files a folder holds, sub-folders included. */
export const countFiles = (node) => node.files.length + node.dirs.reduce((n, d) => n + countFiles(d), 0);

/** A unified diff (git's) as files of lines: [{path, binary, lines: [{kind: add|del|ctx|hunk|note, text, a, b}]}]
 *  with the old (a) and new (b) line numbers, for a view that colours each line and says it in words. */
export function parseDiff(patch) {
  const out = [];
  let cur = null;
  let a = 0;
  let b = 0;
  for (const line of String(patch || "").split("\n")) {
    if (line.startsWith("diff --git ")) {
      const m = / b\/(.+)$/.exec(line);
      cur = { path: m ? m[1] : line.slice(11), binary: false, lines: [] };
      out.push(cur);
      continue;
    }
    if (!cur) continue;
    if (line.startsWith("Binary files ")) {
      cur.binary = true;
      continue;
    }
    if (line.startsWith("--- ") || line.startsWith("+++ ")) continue;
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$/.exec(line);
    if (hunk) {
      a = Number(hunk[1]);
      b = Number(hunk[2]);
      cur.lines.push({ kind: "hunk", text: line });
      continue;
    }
    if (line.startsWith("\\ ")) {
      cur.lines.push({ kind: "note", text: line.slice(2) });
      continue;
    }
    const c = line[0];
    if (c === "+") cur.lines.push({ kind: "add", text: line.slice(1), b: b++ });
    else if (c === "-") cur.lines.push({ kind: "del", text: line.slice(1), a: a++ });
    else if (c === " ") cur.lines.push({ kind: "ctx", text: line.slice(1), a: a++, b: b++ });
  }
  return out;
}

/** Who made a version: Bird (the model wrote it or its message), the person, an import, a restore. */
export function sourceOf(c) {
  const s = c?.source || "";
  if (s === "model" || s === "fallback" || s === "first") return "bird";
  if (s === "person") return "you";
  if (s === "import") return "import";
  if (s === "restore") return "restore";
  return "bird";
}

/** « à l'instant », « il y a 5 min », « il y a 3 h », « hier », a date. */
export function ago(ts, now = Date.now() / 1000, lang = "fr") {
  const d = Math.max(0, now - Number(ts || 0));
  const fr = lang !== "en";
  if (d < 60) return fr ? "à l'instant" : "just now";
  if (d < 3600) return fr ? `il y a ${Math.floor(d / 60)} min` : `${Math.floor(d / 60)} min ago`;
  if (d < 86400) return fr ? `il y a ${Math.floor(d / 3600)} h` : `${Math.floor(d / 3600)} h ago`;
  if (d < 172800) return fr ? "hier" : "yesterday";
  return new Date(Number(ts) * 1000).toLocaleDateString(fr ? "fr-FR" : "en-GB", { day: "numeric", month: "short" });
}

/** The files a project opens in the canvas first (at most 4): README, then the entry page, then the first sources. */
export function firstFiles(files, max = 4) {
  const text = (files || []).filter((f) => f.kind === "file" && (f.size ?? 0) <= 60000);
  const rank = (p) => {
    const low = p.toLowerCase();
    if (/^readme(\.md|\.txt)?$/.test(low)) return 0;
    if (low === "index.html") return 1;
    if (/^(src\/)?(main|app|index)\.(py|js|ts|tsx|jsx)$/.test(low)) return 2;
    if (/\.(html|css|js|ts|py|md)$/.test(low) && !low.includes("/")) return 3;
    return 9;
  };
  const paths = text.map((f) => f.path).sort((x, y) => rank(x) - rank(y) || x.localeCompare(y));
  const ranked = paths.filter((p) => rank(p) < 9);
  return (ranked.length ? ranked : paths).slice(0, max); // nothing well known: the first text files
}

/** The repository name proposed for a project (GitHub's rules: letters, digits, « . _ - »). */
export const repoName = (title) =>
  String(title || "")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^A-Za-z0-9._-]+/g, "-")
    .replace(/^[-.]+|[-.]+$/g, "")
    .slice(0, 90)
    .toLowerCase() || "bird-project";

/** A branch proposed for a pull request: « bird/<subject> ». */
export const branchFor = (subject) => `bird/${repoName(subject).slice(0, 40) || "update"}`;

/** Total lines added / removed of a change list. */
export const sums = (changes) =>
  (changes || []).reduce((s, c) => ({ plus: s.plus + (c.plus || 0), minus: s.minus + (c.minus || 0) }), {
    plus: 0,
    minus: 0,
  });

/** Match by file AND bytes. A new picture at the same path must not alter an older version's
 * preview. Git uploads have no implied licence. Keep the existing attribution for unchanged files. */
export function projectMedia(old = {}, entries, read, repair = false) {
  const media = {}, add = [];
  const names = new Map();
  for (const [id, m] of Object.entries(old)) {
    if (m.file) names.set(m.file, id);
    if (!m.file || repair || m.kind !== "user") media[id] = m;
  }
  for (const { id, data, ...meta } of entries) {
    if (!/^[a-z]{2}\d{4}$/.test(id) || !data || !meta.file) continue;
    const prior = names.get(meta.file);
    if (!media[prior] && Object.keys(media).length >= 24) continue; // includes any canvas-only assets
    const source = prior && read(prior);
    if (prior && (data === source?.data || (repair && old[prior].kind === "user" && (!source?.data || source.lite)))) {
      media[prior] = old[prior];
      if (data !== source?.data) add.push({ ...meta, ...old[prior], id: prior, data });
      continue;
    }
    if (prior) delete media[prior];
    for (let n = 0; n < 10000; n++) {
      const key = id.slice(0, 2) + String((Number(id.slice(2)) + n) % 10000).padStart(4, "0");
      const taken = read(key);
      if (taken ? taken.data !== data || taken.file !== meta.file : media[key] || old[key]) continue;
      if (!taken) add.push({ ...meta, id: key, data });
      media[key] = meta;
      break;
    }
  }
  return { media, add, changed: Object.keys(media).length !== Object.keys(old).length ||
    Object.keys(media).some(id => media[id].file !== old[id]?.file) };
}

export const GIT_STRINGS = {
  fr: {
    "git.tab": "Projet",
    "git.imp.label": "Projet importé",
    "git.images.omitted": "Certaines images sont trop lourdes ou illisibles pour l’aperçu. Le ZIP du projet conserve les originaux.",
    "git.files": "Fichiers",
    "git.history": "Historique",
    "git.empty.title": "Versionner ce code avec git",
    "git.empty.text":
      "Chaque version devient un commit avec un message écrit par Bird. Vous retrouvez l'historique, les différences, et vous publiez sur GitHub quand vous voulez.",
    "git.empty.create": "Créer le dépôt",
    "git.import": "Importer un projet",
    "git.publish": "Publier sur GitHub",
    "git.more": "Autres actions du projet",
    "git.export.zip": "Télécharger le .zip",
    "git.export.bundle": "Télécharger le dépôt git (.bundle)",
    "git.branch.new": "Nouvelle branche",
    "git.branch.label": "Branche",
    "git.branch.name": "Nom de la nouvelle branche",
    "git.branch.made": "Branche « {name} » créée",
    "git.branch.switched": "Sur la branche « {name} »",
    "git.loading": "Chargement du projet…",
    "git.read.failed": "Impossible d’actualiser le projet. L’aperçu reste disponible.",
    "git.read.retry": "Actualiser le projet",
    "git.lost":
      "Ce projet n'est plus sur le serveur (stockage temporaire). Recréez-le à partir des fichiers du canevas, ou importez le .bundle exporté.",
    "git.lost.recreate": "Recréer à partir du canevas",
    "git.temp": "Stockage temporaire : exportez le .bundle pour garder l'historique.",
    "git.open": "Ouvrir {path} dans l'éditeur",
    "git.opened": "{path} ouvert dans l'éditeur",
    "git.open.binary": "{path} est un fichier binaire : il n'est pas affiché.",
    "git.open.large": "{path} est trop long pour l'éditeur (plus de 60 000 caractères).",
    "git.open.full": "8 fichiers au plus dans l'éditeur : fermez-en un d'abord.",
    "git.in.editor": "dans l'éditeur",
    "git.submodule": "sous-module (non téléchargé)",
    "git.link": "lien symbolique",
    "git.n.files": "{n} fichiers",
    "git.n.files.one": "1 fichier",
    "git.n.commits": "{n} versions",
    "git.n.commits.one": "1 version",
    "git.src.bird": "Bird",
    "git.src.you": "Vous",
    "git.src.import": "Import",
    "git.src.restore": "Restauration",
    "git.msg.model": "Message écrit par Bird",
    "git.msg.fallback": "Message tiré des fichiers modifiés",
    "git.diff.title": "Changements de {sha}",
    "git.diff.back": "Retour à l'historique",
    "git.diff.none": "Aucun fichier modifié.",
    "git.diff.binary": "Fichier binaire modifié",
    "git.diff.cut": "Différences coupées : téléchargez le projet pour tout voir.",
    "git.diff.add": "ajoutée",
    "git.diff.del": "retirée",
    "git.restore": "Restaurer cette version",
    "git.restored": "Version {sha} restaurée : un nouveau commit, rien n'est perdu.",
    "git.current": "Version actuelle",
    "git.shallow": "Importé avec la dernière version seulement : l'historique commence ici.",
    "git.committed": "Version enregistrée : « {subject} »",
    "git.commit.failed": "La version n'a pas pu être enregistrée dans le dépôt ({why}).",
    "git.created": "Dépôt créé : chaque nouvelle version sera un commit.",
    "git.auto.made": "Projet créé sur la branche {branch} : chaque nouvelle version sera un commit.",
    "git.chip": "Projet, branche {branch}, dernier commit {sha} : {subject}. Ouvrir l'onglet Projet",
    "git.error": "Opération impossible : {why}",
    "git.gh.published": "Publié sur GitHub",
    "git.imp.title": "Importer un projet",
    "git.imp.url": "Adresse d'un dépôt Git public",
    "git.imp.url.ph": "https://github.com/propriétaire/dépôt",
    "git.imp.branch": "Branche (facultatif)",
    "git.imp.file": "Ou un fichier .zip ou .bundle",
    "git.imp.file.btn": "Choisir un fichier",
    "git.imp.go": "Importer",
    "git.imp.cancel": "Annuler",
    "git.imp.note":
      "Bird télécharge la dernière version par son garde de sécurité (dépôts publics, 25 Mo au plus). Rien n'est exécuté : le code ne tourne que sur l'ordinateur distant isolé de Bird, si vous le demandez.",
    "git.imp.working": "Import en cours…",
    "git.imp.done": "Projet « {name} » importé : {n} fichiers.",
    "git.imp.skipped": "{n} éléments laissés de côté (.git, node_modules, liens).",
    "git.imp.submodules": "Sous-modules non téléchargés : {list}.",
    "git.imp.lfs": "Fichiers Git LFS gardés comme pointeurs : {list}.",
    "git.imp.need": "Indiquez une adresse ou choisissez un fichier.",
    "git.imp.toolarge": "Fichier trop lourd (3 Mo au plus).",
    "git.pub.title": "Publier sur GitHub",
    "git.pub.connect.oauth": "Se connecter avec GitHub",
    "git.pub.connect.help": "Après la connexion, vous pourrez choisir le dépôt et vérifier les fichiers avant de publier.",
    "git.pub.connect.off": "La connexion à GitHub est indisponible pour le moment.",
    "git.pub.connect.failed": "Impossible de joindre GitHub pour le moment. Réessayez dans quelques instants.",
    "git.pub.connect.lost": "Votre autorisation GitHub a expiré. Reconnectez-vous pour vérifier les fichiers avant de publier.",
    "git.pub.connect.waiting": "Terminez la connexion dans le nouvel onglet. Si rien ne s’ouvre, autorisez les fenêtres contextuelles et réessayez.",
    "git.pub.connect.checking": "Vérification de la connexion à GitHub…",
    "git.pub.retry": "Réessayer",
    "git.pub.as": "Connecté à GitHub : {login}",
    "git.pub.new": "Nouveau dépôt",
    "git.pub.existing": "Dépôt existant",
    "git.pub.name": "Nom du dépôt",
    "git.pub.private": "Dépôt privé",
    "git.pub.repo": "Dépôt",
    "git.pub.repo.loading": "Chargement de vos dépôts…",
    "git.pub.branch": "Branche",
    "git.pub.pr": "Ouvrir une pull request vers",
    "git.pub.check": "Vérifier avant de publier",
    "git.pub.card": "Ce qui sera publié",
    "git.pub.card.repo": "Dépôt",
    "git.pub.card.branch": "Branche",
    "git.pub.card.msg": "Message",
    "git.pub.card.files": "Fichiers",
    "git.pub.card.pr": "Pull request",
    "git.pub.card.pr.to": "vers {base}",
    "git.pub.card.new": "nouveau, {vis}",
    "git.pub.vis.private": "privé",
    "git.pub.vis.public": "public",
    "git.pub.card.changes": "Dernière version : {n} fichiers, +{plus} −{minus}",
    "git.pub.card.changes.one": "Dernière version : 1 fichier, +{plus} −{minus}",
    "git.pub.card.changes.other": "Dernière version : {n} fichiers, +{plus} −{minus}",
    "git.pub.secrets": "Fichiers qui semblent secrets",
    "git.pub.secrets.ack": "Je publie quand même ces fichiers en connaissance de cause",
    "git.pub.execs": "Programmes exécutables",
    "git.pub.execs.ack": "Je publie ces exécutables en connaissance de cause",
    "git.pub.binary": "Fichiers binaires non publiés (le connecteur GitHub ne transporte que du texte) : {list}.",
    "git.pub.removed": "Un fichier retiré ici n'est pas supprimé sur GitHub.",
    "git.pub.go": "Publier",
    "git.pub.back": "Modifier",
    "git.pub.working": "Publication…",
    "git.pub.done": "Publié sur GitHub : {repo} ({branch})",
    "git.pub.open": "Ouvrir sur GitHub",
    "git.pub.pr.open": "Voir la pull request",
    "git.pub.why.name": "nom de fichier sensible",
    "git.pub.why.private_key": "clé privée",
    "git.pub.why.aws_key": "clé AWS",
    "git.pub.why.github_token": "jeton GitHub",
    "git.pub.why.api_key": "clé d'API",
    "git.pub.why.password": "mot de passe ou jeton",
    "git.pub.why.mode": "bit exécutable",
    "git.pub.why.magic": "programme compilé",
    "git.pub.why.extension": "extension d'exécutable",
    "git.pub.source": "Source : GitHub, par votre connexion",
    "git.pub.expired": "La vérification a expiré ou le projet a changé : vérifiez de nouveau.",
  },
  en: {
    "git.tab": "Project",
    "git.imp.label": "Imported project",
    "git.images.omitted": "Some images are too large or unreadable in the preview. The project ZIP keeps the originals.",
    "git.files": "Files",
    "git.history": "History",
    "git.empty.title": "Version this code with git",
    "git.empty.text":
      "Each version becomes a commit with a message written by Bird. You get the history and the differences, and you publish on GitHub whenever you like.",
    "git.empty.create": "Create the repository",
    "git.import": "Import a project",
    "git.publish": "Publish on GitHub",
    "git.more": "More project actions",
    "git.export.zip": "Download the .zip",
    "git.export.bundle": "Download the git repository (.bundle)",
    "git.branch.new": "New branch",
    "git.branch.label": "Branch",
    "git.branch.name": "Name of the new branch",
    "git.branch.made": "Branch “{name}” created",
    "git.branch.switched": "On branch “{name}”",
    "git.loading": "Loading the project…",
    "git.read.failed": "Couldn’t refresh the project. The preview is still available.",
    "git.read.retry": "Refresh project",
    "git.lost":
      "This project is no longer on the server (temporary storage). Create it again from the canvas's files, or import the .bundle you exported.",
    "git.lost.recreate": "Create again from the canvas",
    "git.temp": "Temporary storage: export the .bundle to keep the history.",
    "git.open": "Open {path} in the editor",
    "git.opened": "{path} opened in the editor",
    "git.open.binary": "{path} is a binary file: it is not shown.",
    "git.open.large": "{path} is too long for the editor (over 60,000 characters).",
    "git.open.full": "8 files at most in the editor: close one first.",
    "git.in.editor": "in the editor",
    "git.submodule": "submodule (not downloaded)",
    "git.link": "symbolic link",
    "git.n.files": "{n} files",
    "git.n.files.one": "1 file",
    "git.n.commits": "{n} versions",
    "git.n.commits.one": "1 version",
    "git.src.bird": "Bird",
    "git.src.you": "You",
    "git.src.import": "Import",
    "git.src.restore": "Restore",
    "git.msg.model": "Message written by Bird",
    "git.msg.fallback": "Message drawn from the changed files",
    "git.diff.title": "Changes of {sha}",
    "git.diff.back": "Back to the history",
    "git.diff.none": "No file changed.",
    "git.diff.binary": "Binary file changed",
    "git.diff.cut": "Differences cut: download the project to see everything.",
    "git.diff.add": "added",
    "git.diff.del": "removed",
    "git.restore": "Restore this version",
    "git.restored": "Version {sha} restored: a new commit, nothing is lost.",
    "git.current": "Current version",
    "git.shallow": "Imported with the latest version only: the history starts here.",
    "git.committed": "Version saved: “{subject}”",
    "git.commit.failed": "The version could not be saved in the repository ({why}).",
    "git.created": "Repository created: each new version will be a commit.",
    "git.auto.made": "Project created on branch {branch}: each new version will be a commit.",
    "git.chip": "Project, branch {branch}, last commit {sha}: {subject}. Open the Project tab",
    "git.error": "Not possible: {why}",
    "git.gh.published": "Published on GitHub",
    "git.imp.title": "Import a project",
    "git.imp.url": "Address of a public Git repository",
    "git.imp.url.ph": "https://github.com/owner/repository",
    "git.imp.branch": "Branch (optional)",
    "git.imp.file": "Or a .zip or .bundle file",
    "git.imp.file.btn": "Choose a file",
    "git.imp.go": "Import",
    "git.imp.cancel": "Cancel",
    "git.imp.note":
      "Bird downloads the latest version through its security guard (public repositories, 25 MB at most). Nothing is run: the code only runs on Bird's isolated remote computer, if you ask.",
    "git.imp.working": "Importing…",
    "git.imp.done": "Project “{name}” imported: {n} files.",
    "git.imp.skipped": "{n} items left out (.git, node_modules, links).",
    "git.imp.submodules": "Submodules not downloaded: {list}.",
    "git.imp.lfs": "Git LFS files kept as pointers: {list}.",
    "git.imp.need": "Give an address or choose a file.",
    "git.imp.toolarge": "File too large (3 MB at most).",
    "git.pub.title": "Publish on GitHub",
    "git.pub.connect.oauth": "Sign in with GitHub",
    "git.pub.connect.help": "After signing in, choose a repository and review the files before publishing.",
    "git.pub.connect.off": "GitHub sign-in is currently unavailable.",
    "git.pub.connect.failed": "Bird couldn’t reach GitHub. Please try again in a moment.",
    "git.pub.connect.lost": "Your GitHub authorization expired. Sign in again to review your files before publishing.",
    "git.pub.connect.waiting": "Complete sign-in in the new tab. If it didn’t open, allow pop-ups and try again.",
    "git.pub.connect.checking": "Checking your GitHub connection…",
    "git.pub.retry": "Try again",
    "git.pub.as": "Connected to GitHub: {login}",
    "git.pub.new": "New repository",
    "git.pub.existing": "Existing repository",
    "git.pub.name": "Repository name",
    "git.pub.private": "Private repository",
    "git.pub.repo": "Repository",
    "git.pub.repo.loading": "Loading your repositories…",
    "git.pub.branch": "Branch",
    "git.pub.pr": "Open a pull request into",
    "git.pub.check": "Review before publishing",
    "git.pub.card": "What will be published",
    "git.pub.card.repo": "Repository",
    "git.pub.card.branch": "Branch",
    "git.pub.card.msg": "Message",
    "git.pub.card.files": "Files",
    "git.pub.card.pr": "Pull request",
    "git.pub.card.pr.to": "into {base}",
    "git.pub.card.new": "new, {vis}",
    "git.pub.vis.private": "private",
    "git.pub.vis.public": "public",
    "git.pub.card.changes": "Latest version: {n} files, +{plus} −{minus}",
    "git.pub.card.changes.one": "Latest version: 1 file, +{plus} −{minus}",
    "git.pub.card.changes.other": "Latest version: {n} files, +{plus} −{minus}",
    "git.pub.secrets": "Files that look secret",
    "git.pub.secrets.ack": "I publish these files anyway, knowingly",
    "git.pub.execs": "Executable programs",
    "git.pub.execs.ack": "I publish these executables knowingly",
    "git.pub.binary": "Binary files not published (the GitHub connector carries text only): {list}.",
    "git.pub.removed": "A file removed here is not deleted on GitHub.",
    "git.pub.go": "Publish",
    "git.pub.back": "Edit",
    "git.pub.working": "Publishing…",
    "git.pub.done": "Published on GitHub: {repo} ({branch})",
    "git.pub.open": "Open on GitHub",
    "git.pub.pr.open": "See the pull request",
    "git.pub.why.name": "sensitive file name",
    "git.pub.why.private_key": "private key",
    "git.pub.why.aws_key": "AWS key",
    "git.pub.why.github_token": "GitHub token",
    "git.pub.why.api_key": "API key",
    "git.pub.why.password": "password or token",
    "git.pub.why.mode": "executable bit",
    "git.pub.why.magic": "compiled program",
    "git.pub.why.extension": "executable extension",
    "git.pub.source": "Source: GitHub, through your connection",
    "git.pub.expired": "The review expired or the project changed: review again.",
  },
};
