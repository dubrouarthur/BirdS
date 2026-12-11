// The card of one extra tool call: an MCP server's tool, or one of Bird's own code-project tools (its own card at
// the end of this file: the file, the change as a diff, the real reason of a failure — never a server's wording).
// The card of one MCP tool call, in the chat's steps and in the Studio's « Tester » (docs/STUDIO.md § 4 bis): which
// server answered, with which tool and under which permission, what was sent, and the answer as a person reads it
// (a few rows, a short table, a list or plain text), never the raw JSON a server returned. Everything shown comes
// from the step the harness recorded (birds/harness/extras.py: info.studio, its `view` and `failed`), never from the
// model's text, and every string is set with textContent: a server's words are data here too.

import { h, icon, t } from "./core.js";

/** A step made by an extra tool (the harness says who answered): a Studio agent's MCP tool, or one of Bird's own
 *  project tools (`isProjectStep`), each with its card (`mcpCard` chooses). */
export const isMcpStep = (step) => typeof step?.info?.studio?.server === "string" && !!step.info.studio.server;

/** A step of Bird's own code project (birds/web/codegit_tools.py: `info.studio.project`): not a remote server. */
export const isProjectStep = (step) => isMcpStep(step) && step.info.studio.project === true;

const MAX = { rows: 12, cols: 4, cell: 200, text: 900 };
const DIFF_ROWS = 200; // lines of a change shown on its card (the server sends at most this many)
const cut = (v, n = MAX.cell) => String(v ?? "").slice(0, n);
const count = (key, n) => t(n === 1 ? `${key}.one` : key, { n }); // « 1 ligne » / « 4 lignes »

/** One argument's value as text: a string as it is, anything else as short JSON. */
export function argText(value) {
  if (typeof value === "string") return cut(value, 400);
  if (value === null || value === undefined) return "—";
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  try {
    return cut(JSON.stringify(value), 400);
  } catch {
    return "…";
  }
}

/** The view the harness built, checked again (a stored conversation, an older server): null when it is not one. */
export function cleanView(view) {
  if (!view || typeof view !== "object") return null;
  const more = Math.max(0, Number(view.more) || 0);
  const title = typeof view.title === "string" ? cut(view.title, 60) : "";
  if (view.kind === "text" && typeof view.text === "string" && view.text.trim()) return { kind: "text", text: cut(view.text, MAX.text), more };
  if (view.kind === "list" && Array.isArray(view.items) && view.items.length) return { kind: "list", title, items: view.items.slice(0, MAX.rows).map((x) => cut(x)), more };
  if (view.kind === "kv" && Array.isArray(view.rows) && view.rows.length)
    return { kind: "kv", rows: view.rows.slice(0, MAX.rows).filter((r) => Array.isArray(r) && r.length === 2).map(([k, v]) => [cut(k, 60), cut(v)]), more };
  if (view.kind === "github" && Array.isArray(view.rows) && view.rows.length) {
    // GitHub's MCP server (birds/harness/mcp_github.py): rows with a link to github.com only
    const what = ["repos", "issues", "pulls", "file", "commits"].includes(view.what) ? view.what : "repos";
    const link = (u) => (typeof u === "string" && /^https:\/\/github\.com\/[^\s"<>]*$/.test(u) ? u : "");
    const rows = view.rows.slice(0, MAX.rows).filter((r) => r && typeof r === "object").map((r) => ({
      title: cut(r.title, 140), sub: cut(r.sub, 200), url: link(r.url), state: cut(r.state, 20),
      n: Number.isInteger(r.n) ? r.n : null,
    })).filter((r) => r.title);
    return rows.length ? { kind: "github", what, rows, more } : null;
  }
  if (view.kind === "diff" && Array.isArray(view.rows)) {
    // a change Bird saved in the open code project (birds/web/codegit_tools.py, the work loop): its version's own diff
    const files = (Array.isArray(view.files) ? view.files : []).slice(0, MAX.rows)
      .filter((f) => f && typeof f.path === "string")
      .map((f) => ({ path: cut(f.path, 240), plus: Math.max(0, Number(f.plus) || 0), minus: Math.max(0, Number(f.minus) || 0) }));
    const rows = view.rows.slice(0, DIFF_ROWS).filter((r) => Array.isArray(r) && r.length === 2)
      .map(([m, line]) => [["+", "-", "@"].includes(m) ? m : " ", cut(line, 300)]);
    return files.length || rows.length ? { kind: "diff", files, rows, more: Math.max(more, view.rows.length - rows.length) } : null;
  }
  if (view.kind === "table" && Array.isArray(view.columns) && view.columns.length && Array.isArray(view.rows) && view.rows.length) {
    const columns = view.columns.slice(0, MAX.cols).map((c) => cut(c, 40));
    const rows = view.rows.slice(0, MAX.rows).filter(Array.isArray).map((r) => columns.map((_, i) => cut(r[i])));
    return rows.length ? { kind: "table", title, columns, rows, more } : null;
  }
  return null;
}

function githubEl(view) {
  const title = (r) => `${r.n !== null && view.what !== "repos" ? `#${r.n} ` : ""}${r.title}`;
  return h("ul", { class: "mcp-list mcp-gh" }, view.rows.map((r) =>
    h("li", null,
      r.url ? h("a", { href: r.url, target: "_blank", rel: "noopener noreferrer", text: title(r) }) : h("span", { text: title(r) }),
      r.state && h("span", { class: "mcp-gh-state", text: r.state === "private" ? t("studio.mcp.gh.private") : r.state }),
      r.sub && h("span", { class: "mcp-gh-sub", text: r.sub }))),
    h("li", { class: "mcp-gh-source", text: t("studio.mcp.gh.source") }));
}

/** A saved change: the files with their +/− (in words for a screen reader), then the diff, folded. */
export function diffEl(view) {
  const sign = { "+": "mcp-diff-add", "-": "mcp-diff-del", "@": "mcp-diff-hunk", " ": "mcp-diff-ctx" };
  return h("div", { class: "mcp-diff" },
    h("ul", { class: "mcp-list mcp-diff-files" }, view.files.map((f) =>
      h("li", null, h("code", { text: f.path }),
        h("span", { class: "mcp-diff-n", "aria-label": t("studio.mcp.diff.counts", { plus: f.plus, minus: f.minus }), text: ` +${f.plus} −${f.minus}` })))),
    view.rows.length > 0 && h("details", { class: "mcp-diff-box" },
      h("summary", { text: t("studio.mcp.diff.show") }),
      h("pre", { class: "mcp-diff-pre", tabindex: "0" }, view.rows.map(([m, line]) =>
        h("span", { class: `mcp-diff-line ${sign[m]}`, text: `${m === "@" ? "" : m === " " ? "  " : `${m} `}${line}\n` })))));
}

function viewEl(view, caption) {
  if (view.kind === "diff") return diffEl(view);
  if (view.kind === "github") return githubEl(view);
  if (view.kind === "text") return h("p", { class: "mcp-text", text: view.text });
  if (view.kind === "list") return h("ul", { class: "mcp-list" }, view.items.map((x) => h("li", { text: x })));
  if (view.kind === "kv") return h("dl", { class: "mcp-kv" }, view.rows.flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: v })]));
  // a table scrolls inside its own box on a phone (the page never does), reachable with the keyboard
  return h("div", { class: "mcp-table-box", tabindex: "0", role: "group", "aria-label": caption },
    h("table", { class: "mcp-table" },
      h("caption", { class: "sr-only", text: caption }),
      h("thead", null, h("tr", null, view.columns.map((c) => h("th", { scope: "col", text: c })))),
      h("tbody", null, view.rows.map((r) => h("tr", null, r.map((c) => h("td", { text: c })))))));
}

const EDITS_MAX = 6; // replacements drawn on one card
const EDIT_LINES = 12; // lines of each side of one replacement
const PROJECT_ARGS = ["path", "to", "paths", "message", "command", "text", "glob"]; // shown in this order, in words
const PROJECT_WRITES = /^project_(edit|write|delete|move|undo)$/;

/**
 * The replacements a `project_edit` call asked for, as diff rows: `{blocks: [{rows: [[mark, line]], all}], more}`.
 * mark: "-" a line of the text to replace, "+" a line of the new text, "…" lines left out (their number).
 * Read from the call's own arguments (`edits: [{old, new, replace_all}]`, or the older `search` / `replace`).
 */
export function editBlocks(args) {
  const a = args && typeof args === "object" ? args : {};
  const list = Array.isArray(a.edits) ? a.edits : typeof a.search === "string" || typeof a.replace === "string" ? [{ old: a.search, new: a.replace }] : [];
  const edits = list.filter((e) => e && typeof e === "object" && (typeof e.old === "string" || typeof e.new === "string"));
  const side = (mark, text) => {
    if (typeof text !== "string" || !text) return [];
    const lines = text.replace(/\r\n?/g, "\n").replace(/\n$/, "").split("\n");
    const rows = lines.slice(0, EDIT_LINES).map((line) => [mark, cut(line, 300)]);
    if (lines.length > EDIT_LINES) rows.push(["…", String(lines.length - EDIT_LINES)]);
    return rows;
  };
  return {
    blocks: edits.slice(0, EDITS_MAX).map((e) => ({ rows: [...side("-", e.old), ...side("+", e.new)], all: e.replace_all === true })),
    more: Math.max(0, edits.length - EDITS_MAX),
  };
}

/** The asked replacements as a small diff: the removed lines in red with « − », the new ones in green with « + ». */
export function editsEl(args) {
  const { blocks, more } = editBlocks(args);
  if (!blocks.length) return null;
  const sign = { "+": "mcp-diff-add", "-": "mcp-diff-del", "…": "mcp-diff-hunk" };
  const said = { "+": "studio.proj.edit.added", "-": "studio.proj.edit.removed" };
  return h("div", { class: "mcp-edits" },
    blocks.map((b, i) => h("figure", { class: "mcp-edit" },
      (blocks.length > 1 || b.all) && h("figcaption", { class: "mcp-edit-cap" },
        blocks.length > 1 && h("span", { text: t("studio.proj.edit.n", { i: i + 1, total: blocks.length + more }) }),
        b.all && h("span", { class: "mcp-edit-all", text: t("studio.proj.edit.all") })),
      h("pre", { class: "mcp-diff-pre mcp-edit-pre", tabindex: "0", role: "group", "aria-label": t("studio.proj.edit.aria") }, b.rows.map(([m, line], j) =>
        h("span", { class: `mcp-diff-line ${sign[m]}` },
          // the first line of each side says what it is to a screen reader (the colour and the sign are for the eye)
          said[m] && (j === 0 || b.rows[j - 1][0] !== m) && h("span", { class: "sr-only", text: `${t(said[m])} : ` }),
          m === "…" ? count("studio.proj.edit.cut", Number(line)) : `${m === "-" ? "−" : "+"} ${line}`, "\n"))))),
    more > 0 && h("p", { class: "mcp-more", text: count("studio.proj.edit.more", more) }));
}

/** Why a project step failed, in the person's words: the server's sentence built from the harness's own code
 *  (birds/web/project_errors.py). A step stored before that carried a remote server's sentence: a plain one then. */
export function projectWhy(step) {
  const failed = step?.info?.studio?.failed;
  const known = failed && typeof failed === "object" && typeof failed.code === "string" && failed.code && failed.code !== "tool_error";
  if (known && typeof step.summary === "string" && step.summary.trim()) return cut(step.summary, 300);
  return t(PROJECT_WRITES.test(step?.tool || "") ? "studio.proj.failed.write" : "studio.proj.failed");
}

/** « 12, 40, 77, … »: the lines the harness named for a failed replacement; "" when it named none. */
export function failedLines(step) {
  const failed = step?.info?.studio?.failed;
  const lines = (Array.isArray(failed?.lines) ? failed.lines : []).filter((n) => Number.isInteger(n) && n > 0).slice(0, 8);
  return lines.length ? lines.join(", ") + (Number(failed.n) > lines.length ? ", …" : "") : "";
}

function projectArg(key, value) {
  if (key === "paths" && Array.isArray(value)) return value.slice(0, 8).map((x) => cut(x, 120)).join(", ");
  return argText(value);
}

/** The card of one of Bird's own project tools: what was asked of which file, the change as a diff, and when it
 *  failed the real reason. Nothing here speaks of a server: the project is Bird's own. */
function projectCard(step, { flat = false } = {}) {
  const s = step.info.studio;
  const a = step.arguments && typeof step.arguments === "object" ? step.arguments : {};
  const tool = cut(s.tool || step.tool, 64);
  const kind = t(`tool.${tool}`) === `tool.${tool}` ? cut(s.title || s.label || tool, 80) : t(`tool.${tool}`);
  const failed = step.status === "error";
  const view = step.status === "done" ? cleanView(s.view) : null;
  const saved = view?.kind === "diff" ? view : null;
  const write = PROJECT_WRITES.test(tool);
  const rows = PROJECT_ARGS.filter((k) => a[k] !== undefined && a[k] !== null && a[k] !== "").map((k) => [t(`studio.proj.arg.${k}`), projectArg(k, a[k]), k]);
  if (typeof a.content === "string") rows.push([t("studio.proj.arg.content"), count("studio.proj.lines", a.content.replace(/\n$/, "").split("\n").length), "content"]);
  const where = failed ? failedLines(step) : "";
  return h("div", { class: `mcp-card mcp-project${flat ? " mcp-flat" : ""}${failed ? " mcp-failed" : ""}`, "data-project-tool": tool },
    h("p", { class: "mcp-head" },
      h("span", { class: "mcp-server" }, icon(write ? "edit" : "file"), h("span", { class: "mcp-server-name", text: cut(s.server, 60) }), h("span", { class: "mcp-kind", text: kind })),
      // only when the person was really asked before this call (the step's decision, set by the server)
      s.asked === true && h("span", { class: "mcp-perm mcp-perm-write", text: t("studio.proj.asked") })),
    rows.length > 0 && h("dl", { class: "mcp-kv mcp-asked" },
      rows.flatMap(([k, v, key]) => [h("dt", { text: k }), h("dd", { class: key === "message" ? null : "mcp-arg-code", text: v })])),
    // the change as asked (while it runs, when it was refused or failed); once saved, the version's own diff
    !saved && editsEl(a),
    saved && diffEl(saved),
    view && !saved && viewEl(view, kind),
    view && !saved && view.more > 0 && h("p", { class: "mcp-more", text: view.kind === "text" ? t("studio.mcp.card.cut") : t(view.more === 1 ? "studio.mcp.card.more.one" : "studio.mcp.card.more", { n: view.more }) }),
    failed && h("p", { class: "mcp-error mcp-project-why", role: "note" }, icon("alert"),
      h("span", null,
        h("span", { class: "mcp-why-text", text: projectWhy(step) }),
        where && h("span", { class: "mcp-why-more", text: ` ${t("studio.proj.where", { lines: where })}` }),
        write && h("span", { class: "mcp-why-more", text: ` ${t("studio.proj.kept")}` }))),
    !failed && step.status !== "done" && step.status !== "running" && step.summary && h("p", { class: "mcp-text", text: cut(step.summary, 300) }));
}

/** The card's body. ``step``: one step event ({arguments, status, summary, preview, info: {studio}}).
 *  ``flat``: inside a box that already has its border (the Studio's « Tester »). */
export function mcpCard(step, { flat = false } = {}) {
  if (isProjectStep(step)) return projectCard(step, { flat }); // Bird's own project: never the words of a server
  const s = step.info.studio;
  const server = cut(s.server, 60);
  const args = Object.entries(step.arguments && typeof step.arguments === "object" ? step.arguments : {}).slice(0, 8);
  const view = step.status === "done" ? cleanView(s.view) : null;
  const failed = step.status === "error" && s.failed && typeof s.failed === "object" ? s.failed : null;
  const detail = failed ? cut(failed.detail, 300) : "";
  const caption = t("studio.mcp.card.answer", { server });
  const perm = s.suspicious ? "suspicious" : s.read_only ? "read" : "write";
  return h("div", { class: `mcp-card${flat ? " mcp-flat" : ""}${failed ? " mcp-failed" : ""}`, "data-mcp-server": server },
    h("p", { class: "mcp-head" },
      h("span", { class: "mcp-server" }, icon("tool"), h("span", { class: "mcp-server-name", text: server }), h("span", { class: "mcp-kind", text: t("studio.mcp.card.kind") })),
      h("span", { class: `mcp-perm mcp-perm-${perm}`, text: t(`studio.mcp.card.perm.${perm}`) })),
    h("dl", { class: "mcp-kv mcp-asked" },
      h("dt", { text: t("studio.mcp.card.tool") }), h("dd", null, s.title && s.title !== s.tool && h("span", { text: `${cut(s.title, 80)} ` }), h("code", { class: "mcp-tool", text: cut(s.tool || step.tool, 128) })),
      ...(args.length ? args.flatMap(([k, v]) => [h("dt", { text: cut(k, 40) }), h("dd", { text: argText(v) })]) : [h("dt", { text: t("studio.mcp.card.sent") }), h("dd", { class: "mcp-none", text: t("studio.mcp.card.noargs") })])),
    view && h("p", { class: "eyebrow mcp-eyebrow", text: view.kind === "github" ? `${caption} · ${t(`studio.mcp.gh.${view.what}`)}` : view.title ? `${caption} · ${view.title}` : caption }),
    view && viewEl(view, caption),
    view && view.more > 0 && h("p", { class: "mcp-more", text: view.kind === "text" ? t("studio.mcp.card.cut") : t(view.more === 1 ? "studio.mcp.card.more.one" : "studio.mcp.card.more", { n: view.more }) }),
    // done with nothing readable (an older turn): the short preview the step already carried
    step.status === "done" && !view && step.preview && h("p", { class: "mcp-text", text: cut(step.preview, 300) }),
    failed && h("p", { class: "mcp-error", role: "note" }, icon("alert"), h("span", { text: step.summary || t("studio.mcp.card.failed") })),
    failed?.hint && h("p", { class: "mcp-text mcp-hint" }, h("strong", { text: `${t("studio.mcp.card.todo")} : ` }), h("span", { text: cut(failed.hint, 300) })),
    detail && h("p", { class: "eyebrow mcp-eyebrow", text: t("studio.mcp.card.said", { server }) }),
    detail && h("p", { class: "mcp-text mcp-said", text: detail }),
    !failed && step.status !== "done" && step.status !== "running" && step.summary && h("p", { class: "mcp-text", text: step.summary }),
    h("p", { class: "mcp-note" }, icon("shield"), h("span", { text: t("studio.mcp.card.note") })));
}
