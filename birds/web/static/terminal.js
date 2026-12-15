// The console of Bird's remote computer (Bird Runner, deploy/runner), under an answer: the commands Bird launched,
// one after the other as in a console session, each with what the machine printed, how it ended, the pictures and
// the files it wrote. While a run is in progress its command is already there, with a timer, and its output
// arrives as the program prints it. Every line comes from the harness's own step events and from the runner's
// result (birds/harness/tools/actions.py), never from the model's text. The rules are in terminal-data.js (pure).
// Built with h() only (text nodes): program output is never read as HTML, escape sequences are removed.
import { button, copyText, elapsed, h, icon, state } from "./core.js";
import { bgOf, feed, fixStory, isRunStep, networkDenied, onceEach, runCardOf, runState, sessionRuns, stripAnsi, tailLines } from "./terminal-data.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export const TERMINAL_STRINGS = {
  fr: {
    title: "Console de Bird",
    by: "Bird Runner",
    private: "VM privée",
    shared: "Sandbox partagée",
    networkDenied: "Accès réseau refusé",
    networkNote: "Une connexion a été refusée. La commande a pu se terminer sans récupérer les données. Les outils de recherche de Bird ont leur propre accès au Web.",
    run: "Commande {n}",
    ok: "Terminé",
    error: "Erreur (code {code})",
    timeout: "Arrêté : temps dépassé",
    stopped: "Interrompu",
    failed: "Pas de résultat",
    running: "En cours",
    took: "{s} s",
    code: "Code exécuté",
    out: "Sortie",
    err: "Erreurs",
    none: "Aucune sortie.",
    files: "Fichiers écrits",
    figures: "Images produites",
    figure: "Image produite par le code : {name}",
    cut: "Début tronqué : seule la fin est affichée.",
    allCode: "Afficher les {n} lignes du programme",
    seeCode: "Voir le programme ({n} lignes)",
    allOut: "Afficher les {n} lignes de la sortie",
    less: "Réduire",
    copyOut: "Copier la sortie",
    copyCode: "Copier la commande",
    copied: "Copié",
    rerun: "Relancer",
    rerunTip: "Demander à Bird de relancer cette commande",
    rerunAsk: "Relance la commande `{line}` et montre-moi la sortie.",
    note: "Exécution isolée avec Bird Runner{net}.",
    net: ", sans accès au réseau",
    syntax: "Non lancé : erreur de syntaxe",
    diag: "Erreur repérée ligne {line} : {what}",
    diagNoLine: "Erreur repérée : {what}",
    tries: "Bird corrige son programme (essai {n} sur {max})",
    stopTries: "Bird s'arrête après {n} essais et explique ce qui bloque",
    fixed: "Corrige {error} ligne {line}",
    fixedNoLine: "Corrige {error}",
    changed: "Lignes modifiées : {lines}",
    seeDiff: "Voir les modifications",
    diffLabel: "Modifications par rapport à l'essai précédent",
    netPackages: ", sans accès à Internet hors registres de paquets (PyPI, npm)",
    egress: "Réseau",
    egressNote: "Seuls les registres de paquets sont joignables, par la passerelle filtrée de Bird Runner.",
    denied: "refusé",
    blocked: "Accès coupé : trafic inhabituel",
    stateBack: "Reprend {n} variables de l'exécution précédente",
    stateBackOne: "Reprend 1 variable de l'exécution précédente",
    stateKeeps: "garde : {names}",
    stateKeepsFirst: "Garde pour l'exécution suivante : {names}",
    stateReset: "État Python réinitialisé",
    bg: "En arrière-plan",
    bgstopped: "Tâche arrêtée",
    bgTag: "arrière-plan",
    bgTip: "Commande lancée en arrière-plan ({id}) : Bird continue de travailler pendant qu'elle tourne",
    figuresNote: "Produites par le code que Bird a exécuté sur Bird Runner.",
    figuresMore: "Détail dans le travail de Bird.",
  },
  en: {
    title: "Bird's console",
    by: "Bird Runner",
    private: "Private VM",
    shared: "Shared sandbox",
    networkDenied: "Network access denied",
    networkNote: "A connection was denied. The command may have finished without retrieving the data. Bird’s search tools have separate web access.",
    run: "Command {n}",
    ok: "Done",
    error: "Error (code {code})",
    timeout: "Stopped: time limit reached",
    stopped: "Interrupted",
    failed: "No result",
    running: "Running",
    took: "{s} s",
    code: "Code that ran",
    out: "Output",
    err: "Errors",
    none: "No output.",
    files: "Files written",
    figures: "Pictures produced",
    figure: "Picture produced by the code: {name}",
    cut: "Start cut: only the end is shown.",
    allCode: "Show the {n} lines of the program",
    seeCode: "See the program ({n} lines)",
    allOut: "Show the {n} lines of the output",
    less: "Collapse",
    copyOut: "Copy the output",
    copyCode: "Copy the command",
    copied: "Copied",
    rerun: "Run again",
    rerunTip: "Ask Bird to run this command again",
    rerunAsk: "Run the command `{line}` again and show me the output.",
    note: "Isolated execution with Bird Runner{net}.",
    net: ", with no network access",
    syntax: "Not run: syntax error",
    diag: "Error found on line {line}: {what}",
    diagNoLine: "Error found: {what}",
    tries: "Bird is fixing its program (attempt {n} of {max})",
    stopTries: "Bird stops after {n} attempts and explains what blocks",
    fixed: "Fixes {error} on line {line}",
    fixedNoLine: "Fixes {error}",
    changed: "Lines changed: {lines}",
    seeDiff: "See the changes",
    diffLabel: "Changes since the previous attempt",
    netPackages: ", with no Internet access beyond the package registries (PyPI, npm)",
    egress: "Network",
    egressNote: "Only the package registries can be reached, through Bird Runner's filtered gate.",
    denied: "refused",
    blocked: "Access cut: unusual traffic",
    stateBack: "Picks up {n} variables from the previous run",
    stateBackOne: "Picks up 1 variable from the previous run",
    stateKeeps: "keeps: {names}",
    stateKeepsFirst: "Keeps for the next run: {names}",
    stateReset: "Python state was reset",
    bg: "In the background",
    bgstopped: "Task stopped",
    bgTag: "background",
    bgTip: "Command started in the background ({id}): Bird keeps working while it runs",
    figuresNote: "Drawn by the code Bird ran on Bird Runner.",
    figuresMore: "Details in Bird's work.",
  },
};

// the kinds of failure the harness tells apart (pyfix.Diag.kind), as the person reads them
export const DIAG_LABELS = {
  fr: {
    syntax: "erreur de syntaxe", import: "module absent de l'ordinateur", name: "nom non défini",
    file: "fichier introuvable", key: "clé ou colonne absente", attribute: "attribut ou méthode inconnus",
    moved: "fonction retirée de la bibliothèque", type: "type de valeur incorrect", value: "valeur incorrecte",
    index: "indice hors limites", zero: "division par zéro", encoding: "encodage du fichier",
    network: "pas de réseau sur cet ordinateur", memory: "mémoire dépassée", recursion: "récursion sans fin",
    input: "saisie au clavier impossible", timeout: "temps dépassé", other: "erreur",
  },
  en: {
    syntax: "syntax error", import: "module not on this computer", name: "name not defined",
    file: "file not found", key: "missing key or column", attribute: "unknown attribute or method",
    moved: "function removed from the library", type: "wrong type of value", value: "wrong value",
    index: "index out of range", zero: "division by zero", encoding: "file encoding",
    network: "no network on this computer", memory: "memory limit reached", recursion: "endless recursion",
    input: "no keyboard input", timeout: "time limit reached", other: "error",
  },
};
const tt = (k, vars = {}) =>
  TERMINAL_STRINGS[lang()][k].replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));

/** « 3,4 Mo », « 12 ko » in the person's language (the size a run downloaded from a registry). */
const size = (bytes) => {
  const fr = lang() !== "en";
  const fmt = (v) => new Intl.NumberFormat(fr ? "fr-FR" : "en-GB", { maximumFractionDigits: v < 10 ? 1 : 0 }).format(v);
  if (bytes >= 1_000_000) return `${fmt(bytes / 1_000_000)} ${fr ? "Mo" : "MB"}`;
  return `${fmt(Math.max(1, Math.round(bytes / 1000)))} ${fr ? "ko" : "kB"}`;
};

/** What a run reached through the gate to the package registries, and what the gate refused (the runner's own
 *  count, actions._card_network): one chip per host, a refusal said in words, never by colour alone. */
function egressNode(w) {
  if (!w.packages) return null;
  const rows = (Array.isArray(w.egress) ? w.egress : []).filter((e) => e && e.host);
  if (!rows.length && !w.blocked) return null;
  return h(
    "div",
    { class: "term-written term-net", role: "group", "aria-label": `${tt("egress")} : ${tt("egressNote")}` },
    h("span", { class: "term-label", text: tt("egress") }),
    h(
      "ul",
      { class: "term-files" },
      rows.map((e) =>
        h("li", {
          class: Number(e.denied) > 0 ? "term-denied" : null,
          text: [e.host, (e.down || !e.denied) && size(Number(e.down) || 0), Number(e.denied) > 0 && tt("denied")].filter(Boolean).join(" · "),
        }),
      ),
      w.blocked ? h("li", { class: "term-denied", text: tt("blocked") }) : null,
    ),
  );
}

const seconds = (ms) =>
  new Intl.NumberFormat(lang() === "en" ? "en-GB" : "fr-FR", { maximumFractionDigits: ms < 10_000 ? 2 : 0 }).format(
    ms / 1000,
  );

/** The run as plain text (copy, export). */
export function terminalText(w) {
  if (!w || w.type !== "terminal") return "";
  const out = stripAnsi(w.stdout);
  const err = stripAnsi(w.stderr);
  return [
    tt("title"),
    w.code ? `${tt("code")} :\n${w.code}` : "",
    `${tt("out")} :\n${out || tt("none")}`,
    err ? `${tt("err")} :\n${err}` : "",
  ]
    .filter(Boolean)
    .join("\n\n");
}

const PICTURE = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);

// the address of a picture's bytes (« mime,base64 »): made once, the same at every redraw of the console
const blobUrl = onceEach(
  (key) => {
    const at = key.indexOf(",");
    try {
      const raw = atob(key.slice(at + 1));
      const bytes = new Uint8Array(raw.length);
      for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
      return URL.createObjectURL(new Blob([bytes], { type: key.slice(0, at) }));
    } catch {
      return null;
    }
  },
  (url) => URL.revokeObjectURL(url),
);

/** A picture the run wrote (a matplotlib or seaborn figure, a converted page), from the runner's own bytes. */
function picture(image) {
  if (!image || !PICTURE.has(image.mime) || typeof image.data !== "string" || !image.data) return null;
  const url = blobUrl(`${image.mime},${image.data}`);
  if (!url) return null;
  const name = String(image.name || "");
  return h(
    "figure",
    { class: "term-figure" },
    h("img", { class: "term-img", src: url, alt: tt("figure", { name }), loading: "lazy", decoding: "async" }),
    h("figcaption", { class: "term-cap", text: name }),
  );
}

export const CODE_HEAD = 6; // lines of a long program shown before « Afficher les n lignes »
export const OUT_TAIL = 12; // lines of a long output shown (its end: where the result and the error are)

/** A block of text that may be long: ``keep`` lines of it (the start of a program, the end of an output) and a
 *  button that shows it whole. ``keep`` 0: folded entirely (the program the harness wrote for a file job). */
function longText(text, cls, inner, { keep, end = false, more, slack = 3 }) {
  const { total, head, tail } = tailLines(text, keep || 1);
  const node = h(inner, { text });
  const pre = h("pre", { class: `term-pre ${cls}`, tabindex: "0" }, node);
  if (keep && total <= keep + slack) return [pre];
  const short = keep ? (end ? tail : head) : "";
  let open = false;
  const toggle = h("button", { class: "term-more", type: "button", "aria-expanded": "false" });
  const draw = () => {
    node.textContent = open ? text : short;
    pre.hidden = !open && !keep;
    toggle.textContent = open ? tt("less") : tt(more, { n: total });
    toggle.setAttribute("aria-expanded", String(open));
  };
  toggle.addEventListener("click", () => {
    open = !open;
    draw();
  });
  draw();
  return end ? [toggle, pre] : [pre, toggle];
}

const STATUS_ICON = { ok: "check", stopped: "stop", bgstopped: "stop" };
const kindLabel = (kind) => DIAG_LABELS[lang()][kind] || DIAG_LABELS[lang()].other;

/** What the harness read in a failed run (the error located in the program) and, while attempts remain, that Bird
 *  is fixing it; on a run that repaired the one before, what it fixed, the lines it changed and the diff. */
function fixNodes(w) {
  const { diag, tries, stop, fixed } = fixStory(w);
  const out = [];
  if (fixed) {
    let open = false;
    const pre = h(
      "pre",
      { class: "term-pre term-diff", tabindex: "0", "aria-label": tt("diffLabel") },
      fixed.diff.map((d) =>
        h("span", { class: d.sign === "+" ? "term-add" : d.sign === "-" ? "term-del" : "term-same" },
          `${d.sign === " " ? " " : d.sign} ${d.text}\n`),
      ),
    );
    pre.hidden = true; // folded: the changes are there on demand
    const toggle = fixed.diff.length
      ? h("button", { class: "term-more", type: "button", "aria-expanded": "false", text: tt("seeDiff") })
      : null;
    toggle?.addEventListener("click", () => {
      open = !open;
      pre.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
      toggle.textContent = open ? tt("less") : tt("seeDiff");
    });
    out.push(
      h(
        "div",
        { class: "term-fix" },
        h(
          "p",
          { class: "term-fixed" },
          icon("check"),
          h(
            "span",
            {},
            h("span", { text: fixed.line ? tt("fixed", { error: fixed.error, line: fixed.line }) : tt("fixedNoLine", { error: fixed.error }) }),
            fixed.lines.length ? h("span", { class: "term-time", text: ` · ${tt("changed", { lines: fixed.lines.join(", ") })}` }) : null,
          ),
        ),
        toggle,
        toggle ? pre : null,
      ),
    );
  }
  if (diag) {
    const what = `${diag.error} (${kindLabel(diag.kind)})`;
    out.push(
      h("p", { class: "term-diag" }, icon("info"),
        h("span", { text: diag.line ? tt("diag", { line: diag.line, what }) : tt("diagNoLine", { what }) })),
    );
    if (tries) out.push(h("p", { class: "term-tries", text: stop ? tt("stopTries", { n: tries.n }) : tt("tries", tries) }));
  }
  return out;
}

const NAME = /^[A-Za-z_][A-Za-z0-9_]{0,40}$/;

/** The Python state the run picked up and kept (actions.py, card.state from birds/harness/pystate.py): one quiet
 *  line, said in words; the names in <code>, the line cut with an ellipsis when narrow, whole in its label. */
export function stateNode(w) {
  const s = w && typeof w.state === "object" && w.state ? w.state : null;
  if (!s) return null;
  const n = Math.max(0, Math.floor(Number(s.restored) || 0));
  const names = (Array.isArray(s.kept) ? s.kept : []).filter((k) => typeof k === "string" && NAME.test(k)).slice(0, 12);
  const more = Math.max(0, Math.floor(Number(s.kept_n) || 0) - names.length);
  const list = names.join(", ") + (more ? ` +${more}` : "");
  const head = s.reset ? tt("stateReset") : n ? tt(n === 1 ? "stateBackOne" : "stateBack", { n }) : "";
  if (!head && !names.length) return null;
  const keeps = names.length ? tt(head ? "stateKeeps" : "stateKeepsFirst", { names: "\u0000" }) : "";
  const [before, after] = keeps.split("\u0000");
  const sentence = [head, keeps.replace("\u0000", list)].filter(Boolean).join(" · ");
  return h(
    "p",
    { class: "term-state", role: "note", "aria-label": sentence, title: sentence, "data-reset": s.reset ? "true" : null },
    h("span", { class: "term-state-mark", "aria-hidden": "true", text: s.reset ? "↺ " : "↳ " }),
    head ? h("span", { text: head }) : null,
    head && keeps ? h("span", { text: " · " }) : null,
    keeps
      ? [
          h("span", { text: before }),
          names.map((k, i) => [i ? ", " : "", h("code", { text: k })]),
          more ? h("span", { text: ` +${more}` }) : null,
          after ? h("span", { text: after }) : null,
        ]
      : null,
  );
}

function statusLine(w, st) {
  if (st === "running" || st === "bg")
    return h(
      "p",
      { class: `term-status term-running${st === "bg" ? " term-bg-running" : ""}` },
      h("span", { class: "term-cursor", "aria-hidden": "true" }),
      h("span", { text: tt(st) }),
      w.at
        ? h("span", { class: "term-time num", "data-since": String(w.at), "aria-hidden": "true", text: elapsed(w.at) })
        : null,
    );
  return h(
    "p",
    { class: `term-status${st === "ok" ? "" : " term-failed"}` },
    icon(STATUS_ICON[st] || "info"),
    h("span", { text: tt(st === "syntax" ? "syntax" : st, { code: w.exit_code }) }),
    Number.isFinite(Number(w.ms)) && w.ms !== null && w.ms !== undefined
      ? h("span", { class: "term-time num", text: ` · ${tt("took", { s: seconds(Number(w.ms)) })}` })
      : null,
  );
}

/** The message « Relancer » sends: a finished shell command, said whole (a program's code is never resent). */
export function rerunText(cmd, line, live) {
  if (live || !line || cmd?.bin === "python" || cmd?.code || line.length > 200 || /`/.test(line)) return "";
  return tt("rerunAsk", { line });
}

function runNode({ card, cmd, step, folded }, n, many, turn) {
  // a command started in the background (Bird Runner v8): its latest state, from the harness's « bg_task » events
  const bg = bgOf(card, turn);
  const w = bg ? { ...card, stdout: bg.out, exit_code: bg.exit ?? 0, ms: bg.ms, cut: card.cut || bg.out.length >= 3200 } : card;
  const st = runState(card, turn);
  const live = st === "running";
  const out = stripAnsi(live ? step?.out : w.stdout);
  const err = stripAnsi(live ? step?.err : w.stderr);
  const files = (w.files || []).filter(Boolean);
  const pictures = (Array.isArray(w.images) ? w.images : []).map(picture).filter(Boolean);
  const line = cmd.line || [cmd.bin, cmd.argv].filter(Boolean).join(" ");
  const copyCmd = cmd.bin === "python" ? cmd.code : cmd.full || line;
  return h(
    "li",
    { class: "term-run", "data-state": st, "data-bg": bg ? bg.status : null, "aria-label": many ? tt("run", { n }) : null },
    h(
      "div",
      { class: "term-cmd" },
      h("span", { class: "term-ps", "aria-hidden": "true", text: "$" }),
      // each word of the command stays whole when the line wraps (« --format », never « -- » then « format »)
      h("code", { class: "term-bin" }, line.split(" ").map((word, i) => [i ? " " : "", h("span", { class: "term-word", text: word })])),
      // a command started in the background: said in words (its tag), its id in the tip
      bg ? h("span", { class: "term-bgtag", title: tt("bgTip", { id: bg.id }), text: tt("bgTag") }) : null,
      copyCmd &&
        button("btn-quiet btn-small btn-icon term-copy", "copy", tt("copyCode"), () => copyText(copyCmd, tt("copied")), {
          "data-act": "term-copy-code",
        }),
    ),
    // what the file job is, in the person's language, as a console comment
    w.job ? h("p", { class: "term-job", text: `# ${String(w.job)}` }) : null,
    stateNode(w),
    cmd.code
      ? h(
          "div",
          { class: "term-prog" },
          longText(cmd.code, "term-code", "code", { keep: folded ? 0 : CODE_HEAD, more: folded ? "seeCode" : "allCode" }),
        )
      : null,
    live
      ? [
          // filled as the program prints (feedLive): there from the start, so nothing is redrawn around it
          h("pre", { class: "term-pre term-out", tabindex: "0", hidden: !out, "data-term-live": `out-${w.step}` }, h("samp", { text: out })),
          h("pre", { class: "term-pre term-err", tabindex: "0", hidden: !err, "data-term-live": `err-${w.step}` }, h("samp", { text: err })),
        ]
      : [
          w.cut && (out || err) ? h("p", { class: "term-cut", text: tt("cut") }) : null,
          out
            ? longText(out, "term-out", "samp", { keep: OUT_TAIL, end: true, more: "allOut", slack: 4 })
            : st === "ok" || st === "error" || st === "networkDenied"
              ? h("p", { class: "term-none", text: tt("none") })
              : null,
          err ? h("pre", { class: "term-pre term-err", tabindex: "0", "aria-label": tt("err") }, h("samp", { text: err })) : null,
          w.note ? h("p", { class: "term-notice", text: String(w.note) }) : null,
          fixNodes(w),
        ],
    h(
      "div",
      { class: "term-end" },
      statusLine(w, st),
      out && !live
        ? button("btn-quiet btn-small btn-icon term-copy", "copy", tt("copyOut"), () => copyText(out, tt("copied")), {
            "data-act": "term-copy-out",
          })
        : null,
      // « Relancer »: a message to Bird, which decides to run it again (never a run from the page itself); a shell
      // command only, short enough to be said in one message (a program's code is not resent)
      !networkDenied(card) && rerunText(cmd, line, live || !!bg)
        ? button("btn-quiet btn-small term-rerun", "retry", tt("rerun"), () =>
            document.dispatchEvent(new CustomEvent("bird:ask", { detail: rerunText(cmd, line, live || !!bg) })), {
            "data-act": "term-rerun",
            title: tt("rerunTip"),
          })
        : null,
    ),
    pictures.length ? h("div", { class: "term-figures", role: "group", "aria-label": tt("figures") }, pictures) : null,
    egressNode(w),
    files.length
      ? h(
          "div",
          { class: "term-written" },
          h("span", { class: "term-label", text: tt("files") }),
          h("ul", { class: "term-files" }, files.map((f) => h("li", { text: String(f) }))),
        )
      : null,
  );
}

/** The console of one answer: its runs (« terminal » cards, and the runs in progress of the turn) as the
 *  successive commands of one session. */
export function renderConsole(cards, turn) {
  const runs = sessionRuns(turn, cards);
  if (!runs.length) return null;
  const id = `term-${Math.random().toString(36).slice(2, 8)}`;
  const kind = runs[0].step?.runnerKind;
  const by = ["private", "shared"].includes(kind) && runs.every((r) => r.step?.runnerKind === kind) ? kind : "by";
  const busy = runs.some((r) => r.card.live === "running" || bgOf(r.card, turn)?.status === "running");
  return h(
    "section",
    { class: "widget widget-terminal", "aria-labelledby": id, "data-widget": "terminal", "aria-busy": busy ? "true" : null },
    h(
      "div",
      { class: "term-screen" },
      h(
        "div",
        { class: "term-bar" },
        icon("terminal"),
        h("h3", { class: "term-title", id, text: tt("title") }),
        h("span", { class: "term-by", text: tt(by) }),
      ),
      h("ol", { class: "term-runs" }, runs.map((r, i) => runNode(r, i + 1, runs.length > 1, turn))),
    ),
    h("p", {
      class: "widget-source term-note",
      text: tt("note", {
        net: runs.some((r) => r.card.packages) ? tt("netPackages") : runs.some((r) => r.card.isolated) ? tt("net") : "",
      }) + (runs.some((r) => networkDenied(r.card)) ? " " + tt("networkNote") : ""),
    }),
  );
}

/** The pictures the runs of an answer drew (« run_figures », terminal-data.js threadCards): a result the person asked
 *  for, shown in the thread on its own; the console that made them is in the turn's details. */
export function renderRunFigures(w, turn) {
  const pictures = (Array.isArray(w?.images) ? w.images : []).map(picture).filter(Boolean);
  if (!pictures.length) return null;
  // « Détail dans le travail de Bird » only where there is a run step to open (never on a shared page: no steps)
  const more = (turn?.steps || []).some(isRunStep);
  return h(
    "section",
    { class: "widget widget-run-figures", "data-widget": "run_figures", "aria-label": tt("figures") },
    h("div", { class: "term-figures run-figures" }, pictures),
    h("p", { class: "widget-source", text: more ? `${tt("figuresNote")} ${tt("figuresMore")}` : tt("figuresNote") }),
  );
}

/** The console of ONE run step, for its row in the turn's details (turns.js stepRow): its command, its output (as
 *  it prints while it runs), how it ended. Null when the step is not a run or has nothing to show. */
export function stepConsole(turn, index) {
  const card = runCardOf(turn, index);
  return card ? renderConsole([card], turn) : null;
}

export const renderTerminal = (w, turn) => (w && w.type === "terminal" ? renderConsole([w], turn) : null);

/** A running program printed something (the « step_output » event): kept on its step (the end of it) and written
 *  in the console that shows it, in place; the view follows the end unless the person scrolled up. */
export function feedLive(step, stream, text, root = document) {
  const key = stream === "stderr" ? "err" : "out";
  step[key] = feed(step[key], text);
  for (const pre of root.querySelectorAll("[data-term-live]")) {
    if (pre.getAttribute("data-term-live") !== `${key}-${step.index}`) continue;
    const away = pre.scrollHeight - pre.scrollTop - pre.clientHeight > 40;
    (pre.firstChild || pre).textContent = stripAnsi(step[key]);
    pre.hidden = false;
    if (!away) pre.scrollTop = pre.scrollHeight;
  }
}

export const TERMINAL_RENDER = { terminal: renderTerminal, run_figures: renderRunFigures };
