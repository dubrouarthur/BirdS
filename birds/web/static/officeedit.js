// The « Fichier modifié » card of an office file Bird edited in place (birds/harness/officetools.py): the person's
// own Word, PowerPoint or Excel file, changed by typed operations or by a script, then opened again by the harness
// and compared with the version it came from. The card says what the comparison found: each change (before → after),
// what was refused and why, what was preserved (tables, pictures, masters, formulas…), and the versions kept, with
// one tap to go back to an earlier one. Every word comes from the harness's report (``widgets``, type
// « officeedit »), never from the model's text. Built with h() only (text nodes), no style attribute (CSP).
import { h, icon, t } from "./core.js";
import { STRINGS } from "./i18n.js";

const FR = {
  "oe.title": "Fichier modifié et vérifié",
  "oe.title.restore": "Version rétablie",
  "oe.version": "version {n}",
  "oe.kind.docx": "Document Word",
  "oe.kind.pptx": "Présentation PowerPoint",
  "oe.kind.xlsx": "Classeur Excel",
  "oe.count.changed": "{n} modification(s)",
  "oe.count.added": "{n} ajout(s)",
  "oe.count.removed": "{n} suppression(s)",
  "oe.changes": "Changements constatés",
  "oe.changed": "Modification :",
  "oe.added": "Ajout :",
  "oe.removed": "Suppression :",
  "oe.before": "Avant :",
  "oe.after": "Après :",
  "oe.none": "Aucun changement constaté dans le fichier.",
  "oe.restored": "La version {from} est rétablie comme version {n}.",
  "oe.refused": "Non fait",
  "oe.kept": "Conservé : {list}",
  "oe.lost": "Perdu ou modifié : {list}",
  "oe.how.operations": "Modifié sur place, élément par élément",
  "oe.how.script": "Modifié par un script exécuté sur l'ordinateur distant de Bird, sans réseau",
  "oe.how.restore": "Copie exacte de la version choisie",
  "oe.script": "script conservé : {name}",
  "oe.versions": "Versions conservées",
  "oe.back": "Revenir à la version {n}",
  "oe.back.original": "Revenir à l'original",
  "oe.back.ask": "Rétablis la version {n} de {name}",
  "oe.source": "Vérifié par Bird en rouvrant le fichier · {how}",
  "oe.open": "Ouvrir dans le tableur",
  "tool.edit_office_file": "Modification du fichier",
  "tool.run_office_script": "Script sur le fichier",
  "live.edit_office_file": "Bird modifie votre fichier",
  "live.run_office_script": "Bird exécute un script sur votre fichier",
};
const EN = {
  "oe.title": "File edited and verified",
  "oe.title.restore": "Version restored",
  "oe.version": "version {n}",
  "oe.kind.docx": "Word document",
  "oe.kind.pptx": "PowerPoint deck",
  "oe.kind.xlsx": "Excel workbook",
  "oe.count.changed": "{n} changed",
  "oe.count.added": "{n} added",
  "oe.count.removed": "{n} removed",
  "oe.changes": "Changes found",
  "oe.changed": "Changed:",
  "oe.added": "Added:",
  "oe.removed": "Removed:",
  "oe.before": "Before:",
  "oe.after": "After:",
  "oe.none": "No change found in the file.",
  "oe.restored": "Version {from} is restored as version {n}.",
  "oe.refused": "Not done",
  "oe.kept": "Preserved: {list}",
  "oe.lost": "Lost or changed: {list}",
  "oe.how.operations": "Edited in place, item by item",
  "oe.how.script": "Edited by a script run on Bird's remote computer, without network",
  "oe.how.restore": "Exact copy of the chosen version",
  "oe.script": "script kept: {name}",
  "oe.versions": "Versions kept",
  "oe.back": "Go back to version {n}",
  "oe.back.original": "Go back to the original",
  "oe.back.ask": "Restore version {n} of {name}",
  "oe.source": "Verified by Bird by opening the file again · {how}",
  "oe.open": "Open in the spreadsheet",
  "tool.edit_office_file": "File edit",
  "tool.run_office_script": "Script on the file",
  "live.edit_office_file": "Bird is editing your file",
  "live.run_office_script": "Bird is running a script on your file",
};
for (const [k, v] of Object.entries(FR)) STRINGS.fr[k] ??= v;
for (const [k, v] of Object.entries(EN)) STRINGS.en[k] ??= v;

const KINDS = new Set(["docx", "pptx", "xlsx"]);
const HOWS = new Set(["operations", "script", "restore"]);
const WHATS = new Set(["changed", "added", "removed", "note", "more"]);
const fmt = (s, vars) => String(s).replace(/\{(\w+)\}/g, (_, k) => (k in vars ? String(vars[k]) : ""));
const num = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);
const str = (v, n) => (typeof v === "string" ? v : "").slice(0, n);

/** The card's own style sheet, versioned like this file (birds/web/assets.py), loaded with the first card. */
function sheet() {
  if (typeof document === "undefined" || !document.head || !document.querySelector) return;
  const href = new URL("./officeedit.css", import.meta.url).href;
  if (document.querySelector(`link[href="${href}"]`)) return;
  document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
}

/**
 * The card's content from the harness's report, as data: {title, file, kind, version, counts: [text], changes:
 * [{what, lead, before, after}], none, refused: [text], kept, lost, back: [{n, label, ask}], source}. Pure: tested on
 * its own.
 */
export function officeEditView(w) {
  const how = HOWS.has(w?.how) ? w.how : "operations";
  const version = num(w?.version) || 1;
  const file = str(w?.file, 160);
  const name = str(w?.name, 160) || file;
  const view = {
    title: t(how === "restore" ? "oe.title.restore" : "oe.title"),
    file,
    kind: KINDS.has(w?.kind) ? t(`oe.kind.${w.kind}`) : "",
    version: fmt(t("oe.version"), { n: version }),
    counts: [],
    changes: [],
    none: "",
    refused: [],
    kept: "",
    lost: "",
    back: [],
    source: "",
    // a workbook version: one tap opens it in the grid beside the chat (workbook.js openDelivered)
    open: w?.kind === "xlsx" && version >= 2 && file ? t("oe.open") : "",
  };
  if (how === "restore") view.none = fmt(t("oe.restored"), { from: num(w?.from), n: version });
  else {
    for (const k of ["changed", "added", "removed"]) {
      const n = num(w?.counts?.[k]);
      if (n) view.counts.push(fmt(t(`oe.count.${k}`), { n }));
    }
    for (const c of (Array.isArray(w?.changes) ? w.changes : []).slice(0, 12)) {
      const what = WHATS.has(c?.what) ? c.what : "note";
      const item = { what, lead: str(c?.lead, 80), before: str(c?.before, 200), after: str(c?.after, 200) };
      if (item.before || item.after) view.changes.push(item);
    }
    if (!view.changes.length) view.none = t("oe.none");
  }
  view.refused = (Array.isArray(w?.refused) ? w.refused : []).map((x) => str(x, 260)).filter(Boolean).slice(0, 6);
  if (how !== "restore") {
    if (str(w?.kept, 300)) view.kept = fmt(t("oe.kept"), { list: str(w.kept, 300) });
    if (str(w?.lost, 300)) view.lost = fmt(t("oe.lost"), { list: str(w.lost, 300) });
  }
  const versions = (Array.isArray(w?.versions) ? w.versions : []).map(num).filter((n) => n && n < version);
  for (const n of [...new Set(versions)].sort((a, b) => b - a).slice(0, 3)) {
    view.back.push({
      n,
      label: n === 1 ? t("oe.back.original") : fmt(t("oe.back"), { n }),
      ask: fmt(t("oe.back.ask"), { n, name }),
    });
  }
  const script = str(w?.script, 160);
  view.source = fmt(t("oe.source"), { how: t(`oe.how.${how}`) }) + (script ? ` · ${fmt(t("oe.script"), { name: script })}` : "");
  return view;
}

/** One tap on « Revenir à la version N »: the request is sent as the next message (app.js « bird:send »), or put in
 * the composer when a turn is running. The harness restores the version (edit_office_file with no operation). */
function ask(text) {
  const ev = new CustomEvent("bird:send", { cancelable: true, detail: { text } });
  if (window.dispatchEvent(ev)) {
    const input = document.getElementById("composer-input");
    if (input) {
      input.value = [input.value, text].filter(Boolean).join("\n\n");
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
    }
  }
}

const LABEL = { changed: "oe.changed", added: "oe.added", removed: "oe.removed" };

function change(c) {
  const head = h(
    "p",
    { class: "oe-lead" },
    LABEL[c.what] && h("span", { class: `oe-tag oe-${c.what}`, text: t(LABEL[c.what]).replace(/\s*:$/, "") }),
    c.lead && h("span", { class: "oe-where", text: c.lead }),
  );
  if (c.what === "changed")
    return h(
      "li",
      { class: "oe-change" },
      head,
      h("p", { class: "oe-before" }, h("span", { class: "sr-only", text: `${t("oe.before")} ` }), h("del", { text: c.before })),
      h("p", { class: "oe-after" }, h("span", { class: "sr-only", text: `${t("oe.after")} ` }), h("ins", { text: c.after })),
    );
  if (c.what === "removed") return h("li", { class: "oe-change" }, head, h("p", { class: "oe-before" }, h("del", { text: c.before })));
  if (c.what === "added") return h("li", { class: "oe-change" }, head, h("p", { class: "oe-after" }, h("ins", { text: c.after })));
  return h("li", { class: `oe-change oe-is-${c.what}` }, c.lead && head, h("p", { class: "oe-text", text: c.after }));
}

/** The card (modules.js MODULES.officeedit). */
export function renderOfficeEdit(w) {
  sheet();
  const v = officeEditView(w);
  const label = `${v.title} : ${v.file}, ${v.version}`;
  return h(
    "section",
    { class: "widget mod mod-officeedit", "aria-label": label },
    h("h3", { class: "widget-title mod-title" }, icon("check"), h("span", { text: v.title })),
    h(
      "p",
      { class: "oe-file" },
      icon("file"),
      h("span", { class: "oe-name", text: v.file }),
      h("span", { class: "oe-version num", text: v.version }),
    ),
    (v.kind || v.counts.length) && h("p", { class: "oe-counts", text: [v.kind, ...v.counts].filter(Boolean).join(" · ") }),
    v.changes.length ? h("ul", { class: "oe-changes", "aria-label": t("oe.changes") }, v.changes.map(change)) : null,
    v.none && h("p", { class: "oe-none", text: v.none }),
    v.refused.length
      ? h(
          "div",
          { class: "oe-refused", role: "group", "aria-label": t("oe.refused") },
          h("p", { class: "oe-refused-h" }, icon("alert"), h("span", { text: t("oe.refused") })),
          h("ul", {}, v.refused.map((x) => h("li", { text: x }))),
        )
      : null,
    v.kept && h("p", { class: "oe-kept" }, icon("shield"), h("span", { text: v.kept })),
    v.lost && h("p", { class: "oe-lost" }, icon("alert"), h("span", { text: v.lost })),
    v.back.length
      ? h(
          "div",
          { class: "oe-back", role: "group", "aria-label": t("oe.versions") },
          v.back.map((b) =>
            h("button", { type: "button", class: "oe-chip", onclick: () => ask(b.ask) }, icon("retry"), h("span", { text: b.label })),
          ),
        )
      : null,
    v.open
      ? h(
          "div",
          { class: "oe-back" },
          h("button", { type: "button", class: "oe-chip", onclick: () => openGrid(v.file, w?.lang) }, icon("make_sheet"), h("span", { text: v.open })),
        )
      : null,
    h("p", { class: "widget-source", text: v.source }),
  );
}

/** The delivered workbook in the grid (loaded on first need: never a static import of the first screen). */
function openGrid(file, lang) {
  import("./workbook.js").then((m) => m.openDelivered(file, { lang: lang === "en" ? "en" : "fr" })).catch(() => {});
}

/** The card as plain text (copy, export). */
export function officeEditText(w) {
  const v = officeEditView(w);
  const line = (c) =>
    c.what === "changed"
      ? `- ${c.lead} : « ${c.before} » → « ${c.after} »`
      : c.what === "added"
        ? `- ${t("oe.added")} ${c.lead} « ${c.after} »`
        : c.what === "removed"
          ? `- ${t("oe.removed")} ${c.lead} « ${c.before} »`
          : `- ${c.lead ? `${c.lead} : ` : ""}${c.after}`;
  return [
    `${v.title} : ${v.file}, ${v.version}`,
    [v.kind, ...v.counts].filter(Boolean).join(" · "),
    ...v.changes.map(line),
    v.none,
    ...(v.refused.length ? [`${t("oe.refused")} :`, ...v.refused.map((x) => `- ${x}`)] : []),
    v.kept,
    v.lost,
    v.source,
  ]
    .filter(Boolean)
    .join("\n");
}
