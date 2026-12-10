// The automatic project of the code canvas (docs/CODE_PROJECTS.md § Projet automatique): every page Bird writes
// becomes an internal git project by itself, as Claude Code would work, without a click. Its first version is the
// first commit, every later version a commit (canvas.js gitSync), « Annuler » and « Restaurer » a restore of the
// version's own commit. Where projects are not kept (a serverless instance without storage, BIRD_CODE_AUTO=0: the
// server's /api/code/project/config says « auto »: false) nothing happens and the canvas works as before; a project
// that cannot be made (quota, store down) is never asked again for that page.
//
// Pure of the page: canvas.js gives the server's config, canvas-git.js (loaded on first use) and the artifact's
// context; the git operations of one page run one at a time, in order (``queue``).

/** The commit subject and short sha the canvas shows discreetly, or null without a project. */
export function chipOf(project) {
  if (!project?.id || typeof project.head !== "string" || !/^[0-9a-f]{40}$/.test(project.head)) return null;
  const branch = String(project.branch || "main").slice(0, 40);
  const sha = project.head.slice(0, 7);
  const subject = String(project.last?.subject || "").replace(/\s+/g, " ").trim().slice(0, 120);
  // ``short``: what the chip itself says (the sha, the branch too when it is not « main »); the rest in its label.
  return { branch, sha, subject, text: `${branch} · ${sha}`, short: branch === "main" ? sha : `${branch} · ${sha}` };
}

/** The same files (name and text) in both lists. */
export function sameFiles(a, b) {
  if (a.length !== b.length) return false;
  const m = new Map(a.map((f) => [f.name, f.text]));
  return b.every((f) => m.has(f.name) && m.get(f.name) === f.text);
}

/**
 * ``config()``: the server's {auto} (a promise; asked once); ``loadGit()``: canvas-git.js; ``ctxFor(a, files)``: the
 * artifact's context for canvas-git.js, its files fixed to ``files`` when given (what was committed is what was
 * shown then, whatever the page became since); ``filesOf(doc)``: a version's files; ``save(a)``: keep the artifact.
 */
export function autoGit({ config, loadGit, ctxFor, filesOf, save }) {
  const chains = new Map(); // aid → the last git operation of that page
  const making = new Set(); // aid of the pages whose project is being made
  let conf = null;

  const enabled = () =>
    (conf ??= Promise.resolve()
      .then(config)
      .then((c) => c?.auto === true)
      .catch(() => false));

  /** ``fn`` after the page's previous git operation (whatever its outcome); its own outcome. */
  function queue(aid, fn) {
    const run = (chains.get(aid) || Promise.resolve()).then(fn, fn);
    chains.set(aid, run.catch(() => null));
    return run;
  }

  /** A new version of a page without a project: its project, made once (null when not made). */
  function onVersion(a, v, words = "") {
    if (a.project?.id || a.gitAuto === "off" || making.has(a.aid) || !v?.doc) return null;
    making.add(a.aid);
    const files = filesOf(v.doc);
    return queue(a.aid, async () => {
      try {
        if (!(await enabled()) || a.project?.id) return null;
        const m = await loadGit();
        const st = await m.create(ctxFor(a, files), { auto: true });
        if (!st) {
          a.gitAuto = "off"; // the store said no (quota, down): this page stays a page, as before
          save(a);
          return null;
        }
        v.sha = st.head;
        const last = a.versions.at(-1);
        // versions made while the project was being made: committed now, the files as the page holds them
        if (last && last !== v && !sameFiles(files, filesOf(last.doc))) {
          const got = await m.sync(ctxFor(a, filesOf(last.doc)), words, "bird");
          if (got?.state?.head) last.sha = got.state.head;
        }
        save(a);
        return st;
      } finally {
        making.delete(a.aid);
      }
    });
  }

  return { onVersion, queue, enabled, making };
}
