// « Exécution » card under an answer: what Bird's remote computer (Bird Runner, deploy/runner) really ran and
// printed. Every line comes from the runner's own result (birds/harness/tools/actions.py), never from the model's
// text: the code sent, the output, the error stream, the exit status, the time and the files written.
// Built with h() only (text nodes): program output is never read as HTML.
import { button, copyText, h, icon, state } from "./core.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export const TERMINAL_STRINGS = {
  fr: {
    title: "Exécution sur l'ordinateur distant",
    ok: "Terminé",
    failed: "Erreur (code {code})",
    stopped: "Arrêté : temps dépassé",
    took: "{s} s",
    code: "Code exécuté",
    out: "Sortie",
    err: "Erreurs",
    none: "Aucune sortie.",
    files: "Fichiers écrits",
    figures: "Images produites",
    figure: "Image produite par le code : {name}",
    cut: "Début tronqué : seule la fin est affichée.",
    copyOut: "Copier la sortie",
    copyCode: "Copier le code",
    copied: "Copié",
    note: "Exécuté par Bird Runner, une machine isolée et jetable{net}. Résultat affiché tel quel.",
    net: ", sans accès au réseau",
  },
  en: {
    title: "Run on the remote computer",
    ok: "Done",
    failed: "Error (code {code})",
    stopped: "Stopped: time limit reached",
    took: "{s} s",
    code: "Code that ran",
    out: "Output",
    err: "Errors",
    none: "No output.",
    files: "Files written",
    figures: "Pictures produced",
    figure: "Picture produced by the code: {name}",
    cut: "Start cut: only the end is shown.",
    copyOut: "Copy the output",
    copyCode: "Copy the code",
    copied: "Copied",
    note: "Run by Bird Runner, an isolated, disposable machine{net}. Result shown as is.",
    net: ", with no network access",
  },
};
const tt = (k, vars = {}) =>
  TERMINAL_STRINGS[lang()][k].replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));

const seconds = (ms) =>
  new Intl.NumberFormat(lang() === "en" ? "en-GB" : "fr-FR", { maximumFractionDigits: ms < 10_000 ? 2 : 0 }).format(
    ms / 1000,
  );

/** The run as plain text (copy, export). */
export function terminalText(w) {
  if (!w || w.type !== "terminal") return "";
  return [
    tt("title"),
    w.code ? `${tt("code")} :\n${w.code}` : "",
    `${tt("out")} :\n${w.stdout || tt("none")}`,
    w.stderr ? `${tt("err")} :\n${w.stderr}` : "",
  ]
    .filter(Boolean)
    .join("\n\n");
}

const PICTURE = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);

/** A picture the run wrote (a matplotlib or seaborn figure, a converted page), from the runner's own bytes. */
function picture(image) {
  if (!image || !PICTURE.has(image.mime) || typeof image.data !== "string" || !image.data) return null;
  let url = "";
  try {
    const raw = atob(image.data);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
    url = URL.createObjectURL(new Blob([bytes], { type: image.mime }));
  } catch {
    return null;
  }
  const name = String(image.name || "");
  return h(
    "figure",
    { class: "term-figure" },
    h("img", { class: "term-img", src: url, alt: tt("figure", { name }), loading: "lazy", decoding: "async" }),
    h("figcaption", { class: "term-cap", text: name }),
  );
}

export function renderTerminal(w) {
  if (!w || w.type !== "terminal") return null;
  const failed = Number(w.exit_code) !== 0 || w.timed_out;
  const status = w.timed_out ? tt("stopped") : failed ? tt("failed", { code: w.exit_code }) : tt("ok");
  const id = `term-${Math.random().toString(36).slice(2, 8)}`;
  const files = (w.files || []).filter(Boolean);
  const pictures = (Array.isArray(w.images) ? w.images : []).map(picture).filter(Boolean);
  return h(
    "section",
    { class: "widget widget-terminal", "aria-labelledby": id, "data-widget": "terminal" },
    h(
      "div",
      { class: "term-head" },
      h("h3", { class: "eyebrow widget-title", id, text: w.job ? `${tt("title")} · ${w.job}` : tt("title") }),
      h(
        "p",
        { class: `term-status${failed ? " term-failed" : ""}`, role: "status" },
        icon(failed ? "info" : "check"),
        h("span", { text: status }),
        Number.isFinite(Number(w.ms)) && w.ms !== null
          ? h("span", { class: "term-time num", text: ` · ${tt("took", { s: seconds(Number(w.ms)) })}` })
          : null,
      ),
    ),
    w.code &&
      h(
        "details",
        { class: "term-code" },
        h("summary", { text: `${tt("code")} (${String(w.lang || "python")})` }),
        h("pre", { class: "term-pre", tabindex: "0" }, h("code", { text: w.code })),
      ),
    h(
      "div",
      { class: "term-block" },
      h("h4", { class: "term-label", text: tt("out") }),
      w.cut ? h("p", { class: "term-cut muted", text: tt("cut") }) : null,
      w.stdout
        ? h("pre", { class: "term-pre term-out", tabindex: "0" }, h("samp", { text: w.stdout }))
        : h("p", { class: "term-none muted", text: tt("none") }),
    ),
    w.stderr &&
      h(
        "div",
        { class: "term-block" },
        h("h4", { class: "term-label", text: tt("err") }),
        h("pre", { class: "term-pre term-err", tabindex: "0" }, h("samp", { text: w.stderr })),
      ),
    pictures.length
      ? h(
          "div",
          { class: "term-block" },
          h("h4", { class: "term-label", text: tt("figures") }),
          h("div", { class: "term-figures" }, pictures),
        )
      : null,
    files.length
      ? h(
          "div",
          { class: "term-block" },
          h("h4", { class: "term-label", text: tt("files") }),
          h("ul", { class: "term-files" }, files.map((f) => h("li", { text: String(f) }))),
        )
      : null,
    h(
      "div",
      { class: "mod-actions" },
      w.stdout &&
        button("btn-quiet btn-small", "copy", tt("copyOut"), () => copyText(w.stdout, tt("copied")), {
          "data-act": "term-copy-out",
        }),
      w.code &&
        button("btn-quiet btn-small", "copy", tt("copyCode"), () => copyText(w.code, tt("copied")), {
          "data-act": "term-copy-code",
        }),
    ),
    h("p", { class: "widget-source", text: tt("note", { net: w.isolated ? tt("net") : "" }) }),
  );
}

export const TERMINAL_RENDER = { terminal: renderTerminal };
