// Project tree, history, media and bilingual labels. See docs/CODE_PROJECTS.md.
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

// Keep both translations of a project action together.
export const GIT_STRINGS = { fr: {}, en: {} };
const add = (id, fr, en) => {
  GIT_STRINGS.fr["git." + id] = fr;
  GIT_STRINGS.en["git." + id] = en;
};
add("tab", "Projet", "Project");
add("imp.label", "Projet importé", "Imported project");
add("images.omitted", "Certaines images sont trop lourdes ou illisibles pour l’aperçu. Le ZIP du projet conserve les originaux.", "Some images are too large or unreadable in the preview. The project ZIP keeps the originals.");
add("files", "Fichiers", "Files");
add("history", "Historique", "History");
add("empty.title", "Versionner ce code avec git", "Version this code with git");
add("empty.text", "Chaque version devient un commit avec un message écrit par Bird. Vous retrouvez l'historique, les différences, et vous publiez sur GitHub quand vous voulez.", "Each version becomes a commit with a message written by Bird. You get the history and the differences, and you publish on GitHub whenever you like.");
add("empty.create", "Créer le dépôt", "Create the repository");
add("import", "Importer un projet", "Import a project");
add("publish", "Publier sur GitHub", "Publish on GitHub");
add("more", "Autres actions du projet", "More project actions");
add("export.zip", "Télécharger le .zip", "Download the .zip");
add("export.bundle", "Télécharger le dépôt git (.bundle)", "Download the git repository (.bundle)");
add("branch.new", "Nouvelle branche", "New branch");
add("branch.label", "Branche", "Branch");
add("branch.name", "Nom de la nouvelle branche", "Name of the new branch");
add("branch.made", "Branche « {name} » créée", "Branch “{name}” created");
add("branch.switched", "Sur la branche « {name} »", "On branch “{name}”");
add("loading", "Chargement du projet…", "Loading the project…");
add("read.failed", "Impossible d’actualiser le projet. L’aperçu reste disponible.", "Couldn’t refresh the project. The preview is still available.");
add("read.retry", "Actualiser le projet", "Refresh project");
add("lost", "Ce projet n'est plus sur le serveur (stockage temporaire). Recréez-le à partir des fichiers du canevas, ou importez le .bundle exporté.", "This project is no longer on the server (temporary storage). Create it again from the canvas's files, or import the .bundle you exported.");
add("lost.recreate", "Recréer à partir du canevas", "Create again from the canvas");
add("temp", "Stockage temporaire : exportez le .bundle pour garder l'historique.", "Temporary storage: export the .bundle to keep the history.");
add("open", "Ouvrir {path} dans l'éditeur", "Open {path} in the editor");
add("opened", "{path} ouvert dans l'éditeur", "{path} opened in the editor");
add("open.binary", "{path} est un fichier binaire : il n'est pas affiché.", "{path} is a binary file: it is not shown.");
add("open.large", "{path} est trop long pour l'éditeur (plus de 60 000 caractères).", "{path} is too long for the editor (over 60,000 characters).");
add("open.full", "8 fichiers au plus dans l'éditeur : fermez-en un d'abord.", "8 files at most in the editor: close one first.");
add("in.editor", "dans l'éditeur", "in the editor");
add("submodule", "sous-module (non téléchargé)", "submodule (not downloaded)");
add("link", "lien symbolique", "symbolic link");
add("n.files", "{n} fichiers", "{n} files");
add("n.files.one", "1 fichier", "1 file");
add("n.commits", "{n} versions", "{n} versions");
add("n.commits.one", "1 version", "1 version");
add("src.bird", "Bird", "Bird");
add("src.you", "Vous", "You");
add("src.import", "Import", "Import");
add("src.restore", "Restauration", "Restore");
add("msg.model", "Message écrit par Bird", "Message written by Bird");
add("msg.fallback", "Message tiré des fichiers modifiés", "Message drawn from the changed files");
add("diff.title", "Changements de {sha}", "Changes of {sha}");
add("diff.back", "Retour à l'historique", "Back to the history");
add("diff.none", "Aucun fichier modifié.", "No file changed.");
add("diff.binary", "Fichier binaire modifié", "Binary file changed");
add("diff.cut", "Différences coupées : téléchargez le projet pour tout voir.", "Differences cut: download the project to see everything.");
add("diff.add", "ajoutée", "added");
add("diff.del", "retirée", "removed");
add("restore", "Restaurer cette version", "Restore this version");
add("restored", "Version {sha} restaurée : un nouveau commit, rien n'est perdu.", "Version {sha} restored: a new commit, nothing is lost.");
add("current", "Version actuelle", "Current version");
add("shallow", "Importé avec la dernière version seulement : l'historique commence ici.", "Imported with the latest version only: the history starts here.");
add("committed", "Version enregistrée : « {subject} »", "Version saved: “{subject}”");
add("commit.failed", "La version n'a pas pu être enregistrée dans le dépôt ({why}).", "The version could not be saved in the repository ({why}).");
add("created", "Dépôt créé : chaque nouvelle version sera un commit.", "Repository created: each new version will be a commit.");
add("auto.made", "Projet créé sur la branche {branch} : chaque nouvelle version sera un commit.", "Project created on branch {branch}: each new version will be a commit.");
add("chip", "Projet, branche {branch}, dernier commit {sha} : {subject}. Ouvrir l'onglet Projet", "Project, branch {branch}, last commit {sha}: {subject}. Open the Project tab");
add("error", "Opération impossible : {why}", "Not possible: {why}");
add("gh.published", "Publié sur GitHub", "Published on GitHub");
add("imp.title", "Importer un projet", "Import a project");
add("imp.url", "Adresse d'un dépôt Git public", "Address of a public Git repository");
add("imp.url.ph", "https://github.com/propriétaire/dépôt", "https://github.com/owner/repository");
add("imp.branch", "Branche (facultatif)", "Branch (optional)");
add("imp.file", "Ou un fichier .zip ou .bundle", "Or a .zip or .bundle file");
add("imp.file.btn", "Choisir un fichier", "Choose a file");
add("imp.go", "Importer", "Import");
add("imp.cancel", "Annuler", "Cancel");
add("imp.note", "Bird télécharge la dernière version par son garde de sécurité (dépôts publics, 25 Mo au plus). Rien n'est exécuté : le code ne tourne que sur l'ordinateur distant isolé de Bird, si vous le demandez.", "Bird downloads the latest version through its security guard (public repositories, 25 MB at most). Nothing is run: the code only runs on Bird's isolated remote computer, if you ask.");
add("imp.working", "Import en cours…", "Importing…");
add("imp.done", "Projet « {name} » importé : {n} fichiers.", "Project “{name}” imported: {n} files.");
add("imp.skipped", "{n} éléments laissés de côté (.git, node_modules, liens).", "{n} items left out (.git, node_modules, links).");
add("imp.submodules", "Sous-modules non téléchargés : {list}.", "Submodules not downloaded: {list}.");
add("imp.lfs", "Fichiers Git LFS gardés comme pointeurs : {list}.", "Git LFS files kept as pointers: {list}.");
add("imp.need", "Indiquez une adresse ou choisissez un fichier.", "Give an address or choose a file.");
add("imp.toolarge", "Fichier trop lourd (3 Mo au plus).", "File too large (3 MB at most).");
add("pub.title", "Publier sur GitHub", "Publish on GitHub");
add("pub.connect.oauth", "Se connecter avec GitHub", "Sign in with GitHub");
add("pub.connect.help", "Après la connexion, vous pourrez choisir le dépôt et vérifier les fichiers avant de publier.", "After signing in, choose a repository and review the files before publishing.");
add("pub.connect.off", "La connexion à GitHub est indisponible pour le moment.", "GitHub sign-in is currently unavailable.");
add("pub.connect.failed", "Impossible de joindre GitHub pour le moment. Réessayez dans quelques instants.", "Bird couldn’t reach GitHub. Please try again in a moment.");
add("pub.connect.lost", "Votre autorisation GitHub a expiré. Reconnectez-vous pour vérifier les fichiers avant de publier.", "Your GitHub authorization expired. Sign in again to review your files before publishing.");
add("pub.connect.waiting", "Terminez la connexion dans le nouvel onglet. Si rien ne s’ouvre, autorisez les fenêtres contextuelles et réessayez.", "Complete sign-in in the new tab. If it didn’t open, allow pop-ups and try again.");
add("pub.connect.checking", "Vérification de la connexion à GitHub…", "Checking your GitHub connection…");
add("pub.retry", "Réessayer", "Try again");
add("pub.as", "Connecté à GitHub : {login}", "Connected to GitHub: {login}");
add("pub.new", "Nouveau dépôt", "New repository");
add("pub.existing", "Dépôt existant", "Existing repository");
add("pub.name", "Nom du dépôt", "Repository name");
add("pub.private", "Dépôt privé", "Private repository");
add("pub.repo", "Dépôt", "Repository");
add("pub.repo.loading", "Chargement de vos dépôts…", "Loading your repositories…");
add("pub.branch", "Branche", "Branch");
add("pub.pr", "Ouvrir une pull request vers", "Open a pull request into");
add("pub.check", "Vérifier avant de publier", "Review before publishing");
add("pub.card", "Ce qui sera publié", "What will be published");
add("pub.card.repo", "Dépôt", "Repository");
add("pub.card.branch", "Branche", "Branch");
add("pub.card.msg", "Message", "Message");
add("pub.card.files", "Fichiers", "Files");
add("pub.card.pr", "Pull request", "Pull request");
add("pub.card.pr.to", "vers {base}", "into {base}");
add("pub.card.new", "nouveau, {vis}", "new, {vis}");
add("pub.vis.private", "privé", "private");
add("pub.vis.public", "public", "public");
add("pub.card.changes", "Dernière version : {n} fichiers, +{plus} −{minus}", "Latest version: {n} files, +{plus} −{minus}");
add("pub.card.changes.one", "Dernière version : 1 fichier, +{plus} −{minus}", "Latest version: 1 file, +{plus} −{minus}");
add("pub.card.changes.other", "Dernière version : {n} fichiers, +{plus} −{minus}", "Latest version: {n} files, +{plus} −{minus}");
add("pub.secrets", "Fichiers qui semblent secrets", "Files that look secret");
add("pub.secrets.ack", "Je publie quand même ces fichiers en connaissance de cause", "I publish these files anyway, knowingly");
add("pub.execs", "Programmes exécutables", "Executable programs");
add("pub.execs.ack", "Je publie ces exécutables en connaissance de cause", "I publish these executables knowingly");
add("pub.binary", "Fichiers binaires non publiés (le connecteur GitHub ne transporte que du texte) : {list}.", "Binary files not published (the GitHub connector carries text only): {list}.");
add("pub.removed", "Un fichier retiré ici n'est pas supprimé sur GitHub.", "A file removed here is not deleted on GitHub.");
add("pub.go", "Publier", "Publish");
add("pub.back", "Modifier", "Edit");
add("pub.working", "Publication…", "Publishing…");
add("pub.done", "Publié sur GitHub : {repo} ({branch})", "Published on GitHub: {repo} ({branch})");
add("pub.open", "Ouvrir sur GitHub", "Open on GitHub");
add("pub.pr.open", "Voir la pull request", "See the pull request");
add("pub.why.name", "nom de fichier sensible", "sensitive file name");
add("pub.why.private_key", "clé privée", "private key");
add("pub.why.aws_key", "clé AWS", "AWS key");
add("pub.why.github_token", "jeton GitHub", "GitHub token");
add("pub.why.api_key", "clé d'API", "API key");
add("pub.why.password", "mot de passe ou jeton", "password or token");
add("pub.why.mode", "bit exécutable", "executable bit");
add("pub.why.magic", "programme compilé", "compiled program");
add("pub.why.extension", "extension d'exécutable", "executable extension");
add("pub.source", "Source : GitHub, par votre connexion", "Source: GitHub, through your connection");
add("pub.expired", "La vérification a expiré ou le projet a changé : vérifiez de nouveau.", "The review expired or the project changed: review again.");
add("pub.pr.uncertain", "Commit publié. La pull request reste à confirmer sur GitHub. Vérifiez les branches avant de la créer.", "Commit published. Pull request unconfirmed. Compare the branches on GitHub before creating one.");
add("pub.compare", "Comparer sur GitHub", "Compare on GitHub");
