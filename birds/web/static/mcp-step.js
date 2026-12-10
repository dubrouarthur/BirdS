// The card of one MCP tool call, in the chat's steps and in the Studio's « Tester » (docs/STUDIO.md § 4 bis): which
// server answered, with which tool and under which permission, what was sent, and the answer as a person reads it
// (a few rows, a short table, a list or plain text), never the raw JSON a server returned. Everything shown comes
// from the step the harness recorded (birds/harness/extras.py: info.studio, its `view` and `failed`), never from the
// model's text, and every string is set with textContent: a server's words are data here too.

import { h, icon, t } from "./core.js";

/** A step made by a Studio agent's MCP tool (the harness says which server answered). */
export const isMcpStep = (step) => typeof step?.info?.studio?.server === "string" && !!step.info.studio.server;

const MAX = { rows: 12, cols: 4, cell: 200, text: 900 };
const DIFF_ROWS = 200; // lines of a change shown on its card (the server sends at most this many)
const cut = (v, n = MAX.cell) => String(v ?? "").slice(0, n);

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

/** The card's body. ``step``: one step event ({arguments, status, summary, preview, info: {studio}}).
 *  ``flat``: inside a box that already has its border (the Studio's « Tester »). */
export function mcpCard(step, { flat = false } = {}) {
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
