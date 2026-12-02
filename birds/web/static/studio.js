// Bird AI Studio, the page (docs/STUDIO.md): the agents, the skills library, the MCP servers, and the agent editor in
// two panes — « Configurer » on the left, « Tester » on the right (one at a time on a phone). Loaded on first visit
// of the page (app.js showView). Everything the person types is shown with textContent; answers go through the
// app's own Markdown renderer. The server checks again whatever is saved or sent.

import { $, activeMode, button, download, h, icon, state, t, toast, toolLabel } from "./core.js";
import { renderMarkdown } from "./markdown.js";
import * as D from "./studio-data.js";
import * as L from "./studio-lib.js";
import { openChatWith, tile, useAgent } from "./studio-pick.js";

const view = { mode: "list", tab: "agents", draft: null, base: null, pane: "edit", drafts: new Map(), test: null };
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const errText = (e) => {
  const key = `studio.err.${e?.code}`;
  const s = t(key);
  return s === key ? t("studio.err.generic") : s;
};
const kb = (n) => `${(n / 1000).toLocaleString(lang() === "en" ? "en-GB" : "fr-FR", { maximumFractionDigits: 1 })} ${lang() === "en" ? "kB" : "ko"}`;

/** Draw the page. ``open``: an agent id to edit at once, or "new". */
export async function renderStudio(open) {
  const body = $("view-studio-body");
  if (!body) return;
  if (!L.lib.loaded) {
    body.replaceChildren(h("p", { class: "sd-loading", text: "…" }));
    await L.load();
  }
  if (open === "new") return edit(null);
  if (open) return edit(open);
  if (view.mode === "edit" && view.draft) return drawEditor();
  drawList();
}

// ------------------------------------------------------------------ the list

function storageNote() {
  const account = L.lib.storage === "account";
  return h(
    "p",
    { class: "sd-where", id: "sd-where" },
    icon(account ? "shield" : "folder"),
    h("span", { text: account ? t("studio.where.account", { email: L.lib.info?.email || "" }) : t("studio.where.browser") }),
  );
}

function tabs() {
  const list = h("div", { class: "sd-tabs", role: "tablist", "aria-label": t("studio.title") });
  for (const key of ["agents", "skills", "servers"]) {
    const on = view.tab === key;
    list.append(
      h("button", { class: "sd-tab", type: "button", role: "tab", id: `sd-tab-${key}`, "aria-selected": String(on), "aria-controls": "sd-panel", tabindex: on ? "0" : "-1",
        onclick: () => ((view.tab = key), drawList(), $(`sd-tab-${key}`)?.focus()) }, t(`studio.tab.${key}`),
        h("span", { class: "sd-tab-n num", text: String((key === "agents" ? L.lib.data.agents : key === "skills" ? L.lib.data.skills : L.lib.data.servers).length) })),
    );
  }
  list.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const order = ["agents", "skills", "servers"];
    const i = order.indexOf(view.tab);
    view.tab = order[(i + (e.key === "ArrowRight" ? 1 : 2)) % 3];
    drawList();
    $(`sd-tab-${view.tab}`)?.focus();
  });
  return list;
}

function drawList() {
  view.mode = "list";
  view.draft = null;
  const body = $("view-studio-body");
  const panel = h("div", { id: "sd-panel", class: "sd-panel", role: "tabpanel", "aria-labelledby": `sd-tab-${view.tab}` });
  if (view.tab === "agents") panel.append(...agentsPanel());
  else if (view.tab === "skills") panel.append(...skillsPanel());
  else panel.append(...serversPanel());
  body.replaceChildren(storageNote(), tabs(), panel);
  if (activeMode() === "demo") body.prepend(h("p", { class: "sd-demo", text: t("studio.demo") }));
}

function importButton() {
  const input = h("input", { type: "file", accept: ".json,application/json", class: "sr-only", tabindex: "-1", "aria-hidden": "true" });
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    input.value = "";
    if (!file || file.size > 400_000) return toast(t("studio.import.bad"), "error");
    try {
      const got = await L.importAgent(JSON.parse(await file.text()));
      toast(t("studio.import.done", { name: got.agent.name }), "ok");
      for (const n of got.notes.filter((x) => x.code === "server_connect")) toast(t("studio.import.connect", { name: n.name }), "info");
      drawList();
    } catch (e) {
      toast(e?.code === "bad_file" || e instanceof SyntaxError ? t("studio.import.bad") : errText(e), "error");
    }
  });
  return [button("btn-outline sd-btn", "upload", t("studio.import"), () => input.click()), input];
}

function agentsPanel() {
  const head = h("div", { class: "sd-bar" }, button("btn-primary sd-btn", "plus", t("studio.new"), () => edit(null), { id: "sd-new" }), ...importButton());
  const agents = L.lib.data.agents;
  if (!agents.length)
    return [head, h("div", { class: "sd-empty" }, h("span", { class: "sd-empty-mark", "aria-hidden": "true" }, icon("spark")),
      h("h3", { text: t("studio.empty.title") }), h("p", { text: t("studio.empty.text") }))];
  return [
    head,
    h(
      "ul",
      { class: "sd-grid", "aria-label": t("studio.tab.agents") },
      agents.map((a) => {
        const c = D.agentCounts(a);
        return h(
          "li",
          { class: "sd-card", "data-agent": a.id },
          h("div", { class: "sd-card-top" }, tile(a), h("div", { class: "sd-card-text" },
            h("h3", { class: "sd-card-name" }, h("button", { class: "sd-card-link", type: "button", onclick: () => edit(a.id), text: a.name || t("studio.untitled") })),
            a.description && h("p", { class: "sd-card-desc", text: a.description }))),
          h("p", { class: "sd-card-meta num" }, c.tools === 1 ? t("studio.card.tool") : t("studio.card.tools", { n: c.tools }),
            c.skills ? ` · ${c.skills === 1 ? t("studio.card.skill") : t("studio.card.skills", { n: c.skills })}` : ""),
          h("div", { class: "sd-card-actions" },
            button("btn-quiet btn-small", "edit", t("studio.card.edit"), () => edit(a.id)),
            button("btn-outline btn-small", "send", t("studio.card.use"), () => useIt(a.id), { "data-use": a.id })),
        );
      }),
    ),
  ];
}

const useIt = (id) => openChatWith(id);

function skillsPanel() {
  const head = h("div", { class: "sd-bar" }, button("btn-primary sd-btn", "plus", t("studio.skill.new"), () => skillDialog(null), { id: "sd-skill-new" }));
  const skills = L.lib.data.skills;
  if (!skills.length) return [head, h("div", { class: "sd-empty" }, h("p", { text: t("studio.skill.empty") }))];
  return [
    head,
    h(
      "ul",
      { class: "sd-rows" },
      skills.map((s) => {
        const used = L.lib.data.agents.filter((a) => a.skills.includes(s.id)).length;
        return h("li", { class: "sd-row" },
          h("button", { class: "sd-row-main", type: "button", onclick: () => skillDialog(s) },
            h("span", { class: "sd-row-icon", "aria-hidden": "true" }, icon("markdown")),
            h("span", { class: "sd-row-text" }, h("span", { class: "sd-row-name sd-mono", text: s.name }), h("span", { class: "sd-row-desc", text: s.description })),
            h("span", { class: "sd-row-meta num", text: t("studio.skill.used", { n: used }) })));
      }),
    ),
  ];
}

function serversPanel() {
  const head = h("div", { class: "sd-bar" }, button("btn-primary sd-btn", "plus", t("studio.server.new"), () => serverDialog(null), { id: "sd-server-new" }));
  const servers = L.lib.data.servers;
  const out = [head, h("p", { class: "sd-safety" }, icon("shield"), h("span", { text: t("studio.server.safety") }))];
  if (!servers.length) return [...out, h("div", { class: "sd-empty" }, h("p", { text: t("studio.server.empty") }))];
  out.push(h("ul", { class: "sd-rows" }, servers.map((s) => h("li", { class: "sd-row" },
    h("button", { class: "sd-row-main", type: "button", onclick: () => serverDialog(s) },
      h("span", { class: "sd-row-icon", "aria-hidden": "true" }, icon("tool")),
      h("span", { class: "sd-row-text" }, h("span", { class: "sd-row-name", text: s.label }), h("span", { class: "sd-row-desc sd-mono", text: hostOf(s.url) })),
      h("span", { class: "sd-row-meta num", text: `${(s.tools || []).length} · ${D.tokenSaved(s) ? t("studio.server.token.saved") : t("studio.server.auth.none")}` }))))));
  return out;
}

const hostOf = (url) => {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
};

// ------------------------------------------------------------------ the editor

function edit(id) {
  const saved = id ? L.findAgent(id) : null;
  if (id && !saved) return drawList();
  const key = id || "new";
  const draft = view.drafts.get(key) || (saved ? D.cleanAgent(saved) : D.emptyAgent(L.lib.info?.default_tools || D.DEFAULT_TOOLS));
  view.mode = "edit";
  view.draft = draft;
  view.base = saved;
  view.key = key;
  view.test = view.test?.agentKey === key ? view.test : { agentKey: key, turns: [], busy: false, cid: null };
  drawEditor();
  $("sd-name")?.focus();
}

const dirty = () => !view.base || !D.sameAgent(view.draft, view.base);

function touch() {
  view.drafts.set(view.key, view.draft);
  const status = $("sd-status");
  if (status) status.textContent = statusText();
  const save = $("sd-save");
  if (save) save.disabled = D.agentProblems(view.draft).length > 0 || !dirty();
  const name = $("sd-ed-name");
  if (name) name.textContent = view.draft.name || t("studio.untitled");
  const big = $("sd-ed-tile");
  if (big) big.replaceWith(Object.assign(tile(view.draft, "sd-tile-m"), { id: "sd-ed-tile" }));
}

const statusText = () => (dirty() ? t("studio.unsaved") : t("studio.uptodate", { v: view.base?.version || 1 }));

function drawEditor() {
  const body = $("view-studio-body");
  const a = view.draft;
  const head = h(
    "div",
    { class: "sd-ed-head" },
    h("button", { class: "sd-back link", type: "button", onclick: () => ((view.mode = "list"), drawList()) }, icon("back"), t("studio.back")),
    h("div", { class: "sd-ed-id" },
      Object.assign(tile(a, "sd-tile-m"), { id: "sd-ed-tile" }),
      h("div", { class: "sd-ed-titles" }, h("h3", { id: "sd-ed-name", class: "sd-ed-name", text: a.name || t("studio.untitled") }),
        h("p", { id: "sd-status", class: "sd-status", role: "status", text: statusText() }))),
    h("div", { class: "sd-ed-actions" },
      view.base && button("btn-outline sd-btn", "send", t("studio.use"), () => useIt(view.base.id), { id: "sd-use" }),
      button("btn-primary sd-btn", "check", t("studio.save"), save, { id: "sd-save", disabled: D.agentProblems(a).length > 0 || !dirty() }),
      moreMenu()),
  );
  const switcher = h("div", { class: "sd-panes-tabs", role: "tablist", "aria-label": t("studio.test.tabs") },
    ...["edit", "test"].map((p) => h("button", { class: "sd-tab", type: "button", role: "tab", "aria-selected": String(view.pane === p), "aria-controls": `sd-pane-${p}`,
      onclick: () => ((view.pane = p), drawEditor()) }, t(p === "edit" ? "studio.edit.title" : "studio.test.title"))));
  const panes = h("div", { class: `sd-panes is-${view.pane}` },
    h("section", { id: "sd-pane-edit", class: "sd-pane sd-pane-edit", "aria-label": t("studio.edit.title") }, ...form()),
    h("section", { id: "sd-pane-test", class: "sd-pane sd-pane-test", "aria-label": t("studio.test.title") }, ...tester()));
  body.replaceChildren(head, switcher, panes);
  drawTest();
}

function moreMenu() {
  const details = h("details", { class: "sd-more" },
    h("summary", { class: "btn btn-quiet btn-icon", "aria-label": t("studio.more"), title: t("studio.more") }, icon("more")));
  const item = (iconName, label, fn, extra = {}) => h("button", { class: "sd-more-item", type: "button", onclick: () => ((details.open = false), fn()), ...extra }, icon(iconName), h("span", { text: label }));
  details.append(h("div", { class: "sd-more-list", role: "menu" },
    item("download", t("studio.export"), exportIt, { disabled: !view.base }),
    item("retry", t("studio.versions"), versionsDialog, { disabled: !view.base }),
    item("trash", t("studio.delete"), deleteDialog, { disabled: !view.base, class: "sd-more-item is-danger" })));
  return details;
}

function section(title, hint, ...children) {
  if (!title) return h("section", { class: "sd-sec" }, ...children); // a section whose field names itself
  const id = `sd-s-${title.replace(/\W+/g, "").slice(0, 16)}`;
  return h("section", { class: "sd-sec", "aria-labelledby": id }, h("h4", { class: "sd-sec-title", id, text: title }), hint && h("p", { class: "sd-hint", text: hint }), ...children);
}

function textField(id, label, value, max, onInput, { multiline = false, placeholder = "", rows = 8, hint = "" } = {}) {
  const counter = h("span", { class: "sd-count num", id: `${id}-count`, "aria-live": "polite" });
  const control = h(multiline ? "textarea" : "input", { id, class: "sd-input", ...(multiline ? { rows } : { type: "text" }), maxlength: String(max), placeholder, "aria-describedby": `${id}-count${hint ? ` ${id}-hint` : ""}` });
  control.value = value || "";
  const count = () => {
    counter.textContent = t("studio.f.count", { n: control.value.length.toLocaleString(lang() === "en" ? "en-GB" : "fr-FR"), max: max.toLocaleString(lang() === "en" ? "en-GB" : "fr-FR") });
    counter.classList.toggle("is-near", control.value.length > max * 0.9);
  };
  control.addEventListener("input", () => (onInput(control.value), count(), touch()));
  count();
  return h("div", { class: "sd-field" }, h("div", { class: "sd-label-row" }, h("label", { for: id, text: label }), counter), control, hint && h("p", { class: "sd-hint", id: `${id}-hint`, text: hint }));
}

function form() {
  const a = view.draft;
  const colors = h("div", { class: "sd-colors", role: "radiogroup", "aria-label": t("studio.f.color") },
    D.COLORS.map((c) => h("button", { class: `sd-swatch sd-c-${c}`, type: "button", role: "radio", "aria-checked": String(a.color === c), "aria-label": t(`studio.color.${c}`), title: t(`studio.color.${c}`),
      onclick: (e) => { a.color = c; for (const b of e.currentTarget.parentElement.children) b.setAttribute("aria-checked", String(b === e.currentTarget)); touch(); } })));
  const starters = h("div", { class: "sd-starters" });
  const drawStarters = () => {
    starters.replaceChildren(
      ...a.starters.map((s, i) => {
        const input = h("input", { class: "sd-input", type: "text", maxlength: String(D.LIMITS.starter), placeholder: t("studio.f.starter.ph"), "aria-label": `${t("studio.f.starters")} ${i + 1}` });
        input.value = s;
        input.addEventListener("input", () => ((a.starters[i] = input.value), touch()));
        return h("div", { class: "sd-starter-row" }, input, button("btn-quiet btn-icon btn-small", "cross", t("studio.f.starter.remove", { n: i + 1 }), () => (a.starters.splice(i, 1), drawStarters(), touch())));
      }),
      a.starters.length < D.LIMITS.starters && button("btn-quiet btn-small sd-add", "plus", t("studio.f.starter.add"), () => (a.starters.push(""), drawStarters(), starters.querySelector("input:last-of-type")?.focus())),
    );
  };
  drawStarters();
  const reflexion = h("select", { id: "sd-reflexion", class: "sd-input sd-select" },
    D.REFLEXION.map((k) => h("option", { value: k, selected: a.reflexion === k, text: `${t(`rf.level.${k}`)} · ${t(`rf.level.${k}.label`)}` })));
  reflexion.addEventListener("change", () => ((a.reflexion = reflexion.value), touch()));
  return [
    section(t("studio.f.identity"), null,
      textField("sd-name", t("studio.f.name"), a.name, D.LIMITS.name, (v) => (a.name = v), { placeholder: t("studio.f.name.ph") }),
      textField("sd-description", t("studio.f.description"), a.description, D.LIMITS.description, (v) => (a.description = v), { placeholder: t("studio.f.description.ph") }),
      h("div", { class: "sd-field" }, h("span", { class: "sd-label", text: t("studio.f.color") }), colors)),
    section(null, null,
      textField("sd-instructions", t("studio.f.instructions"), a.instructions, D.LIMITS.instructions, (v) => (a.instructions = v),
        { multiline: true, rows: 9, placeholder: t("studio.f.instructions.ph"), hint: t("studio.f.instructions.hint") })),
    section(t("studio.f.starters"), t("studio.f.starters.hint"), starters),
    section(t("studio.f.reflexion"), null, h("div", { class: "sd-field" }, h("label", { class: "sr-only", for: "sd-reflexion", text: t("studio.f.reflexion") }), reflexion)),
    section(t("studio.f.tools"), t("studio.f.tools.hint"), toolsBlock()),
    section(t("studio.f.skills"), t("studio.f.skills.hint"), skillsBlock()),
    section(t("studio.f.servers"), t("studio.f.servers.hint"), serversBlock()),
  ];
}

function sw(id, on, label, onToggle, extra = {}) {
  const btn = h("button", { id, class: "switch", type: "button", role: "switch", "aria-checked": String(on), "aria-label": label, ...extra },
    h("span", { class: "switch-track" }, h("span", { class: "switch-thumb" })));
  btn.addEventListener("click", () => {
    const next = btn.getAttribute("aria-checked") !== "true";
    btn.setAttribute("aria-checked", String(next));
    onToggle(next);
  });
  return btn;
}

function toolsBlock() {
  const a = view.draft;
  const avail = L.available();
  return h("ul", { class: "sd-groups" }, D.TOOL_GROUPS.map((g) => {
    const tools = g.tools.filter((x) => avail.includes(x));
    if (!tools.length) return null;
    const on = tools.some((x) => a.tools.includes(x));
    return h("li", { class: "sd-group" },
      h("div", { class: "sd-group-text" }, h("span", { class: "sd-group-name", id: `sd-g-${g.key}`, text: t(`studio.group.${g.key}`) }),
        h("span", { class: "sd-group-tools", text: tools.map(toolLabel).join(" · ") })),
      sw(`sd-sw-${g.key}`, on, t(`studio.group.${g.key}`), (next) => {
        a.tools = next ? [...new Set([...a.tools, ...tools])] : a.tools.filter((x) => !tools.includes(x));
        touch();
      }, { "aria-labelledby": `sd-g-${g.key}` }));
  }));
}

function skillsBlock() {
  const a = view.draft;
  const skills = L.lib.data.skills;
  const wrap = h("div", { class: "sd-checks" });
  if (!skills.length) wrap.append(h("p", { class: "sd-none", text: t("studio.f.skills.none") }));
  for (const s of skills) {
    const id = `sd-k-${s.id}`;
    const box = h("input", { type: "checkbox", id, checked: a.skills.includes(s.id), disabled: !a.skills.includes(s.id) && a.skills.length >= D.LIMITS.skillsPerAgent });
    box.addEventListener("change", () => {
      a.skills = box.checked ? [...a.skills, s.id] : a.skills.filter((x) => x !== s.id);
      touch();
    });
    wrap.append(h("label", { class: "sd-check", for: id }, box, h("span", { class: "sd-check-text" }, h("span", { class: "sd-check-name sd-mono", text: s.name }), h("span", { class: "sd-check-desc", text: s.description }))));
  }
  wrap.append(button("btn-quiet btn-small sd-add", "plus", t("studio.f.skills.add"), () => skillDialog(null, { attach: true })));
  return wrap;
}

function serversBlock() {
  const a = view.draft;
  const wrap = h("div", { class: "sd-servers" });
  const count = h("p", { class: "sd-count num", id: "sd-mcp-count", "aria-live": "polite" });
  const setCount = () => {
    const n = D.enabledMcpTools(a);
    count.textContent = t("studio.f.mcp.count", { n, max: D.LIMITS.mcpTools });
    count.classList.toggle("is-near", n >= D.LIMITS.mcpTools);
  };
  if (!L.lib.data.servers.length) wrap.append(h("p", { class: "sd-none", text: t("studio.f.servers.none") }));
  for (const s of L.lib.data.servers) {
    const link = () => a.mcp.find((m) => m.server === s.id);
    const box = h("div", { class: "sd-server" },
      h("div", { class: "sd-server-head" },
        h("span", { class: "sd-row-icon", "aria-hidden": "true" }, icon("tool")),
        h("span", { class: "sd-row-text" }, h("span", { class: "sd-row-name", text: s.label }), h("span", { class: "sd-row-desc sd-mono", text: hostOf(s.url) })),
        button("btn-quiet btn-small", "gear", t("studio.card.edit"), () => serverDialog(s))));
    if (!(s.tools || []).length) box.append(h("p", { class: "sd-hint", text: t("studio.server.need_connect") }));
    const list = h("ul", { class: "sd-tools" });
    for (const tool of s.tools || []) {
      const id = `sd-t-${s.id}-${tool.name}`.replace(/[^\w-]/g, "_");
      const on = !!link()?.tools.includes(tool.name);
      const chk = h("input", { type: "checkbox", id, checked: on, disabled: !tool.supported || (!on && D.enabledMcpTools(a) >= D.LIMITS.mcpTools) });
      chk.addEventListener("change", () => {
        let m = link();
        if (!m) a.mcp.push((m = { server: s.id, tools: [] }));
        m.tools = chk.checked ? [...new Set([...m.tools, tool.name])] : m.tools.filter((x) => x !== tool.name);
        if (!m.tools.length) a.mcp = a.mcp.filter((x) => x !== m);
        setCount();
        for (const other of wrap.querySelectorAll(".sd-tools input")) if (!other.checked) other.disabled = other.dataset.unsupported === "1" || D.enabledMcpTools(a) >= D.LIMITS.mcpTools;
        touch();
      });
      if (!tool.supported) chk.dataset.unsupported = "1";
      list.append(h("li", null, h("label", { class: "sd-check", for: id }, chk, h("span", { class: "sd-check-text" },
        h("span", { class: "sd-check-name" }, tool.title || tool.name,
          h("span", { class: `sd-badge${tool.read_only ? "" : " is-write"}`, text: !tool.supported ? t("studio.server.unsupported") : tool.read_only ? t("studio.server.readonly") : t("studio.server.write") })),
        tool.description && h("span", { class: "sd-check-desc", text: tool.description })))));
    }
    box.append(list);
    wrap.append(box);
  }
  setCount();
  if (L.lib.data.servers.length) wrap.append(count, h("p", { class: "sd-hint", text: t("studio.server.limit") }));
  wrap.append(button("btn-quiet btn-small sd-add", "plus", t("studio.f.servers.add"), () => serverDialog(null)));
  return wrap;
}

async function save() {
  const problems = D.agentProblems(view.draft);
  if (problems.length) return toast(t(`studio.problem.${problems[0].code}`), "error");
  const btn = $("sd-save");
  if (btn) btn.disabled = true;
  try {
    const saved = await L.saveAgent(view.draft);
    view.drafts.delete(view.key);
    view.key = saved.id;
    view.base = saved;
    view.draft = D.cleanAgent(saved);
    toast(t("studio.saved", { v: saved.version }), "ok");
    drawEditor();
  } catch (e) {
    toast(errText(e), "error");
    touch();
  }
}

function exportIt() {
  if (!view.base) return;
  const data = D.exportAgent(L.lib.data, view.base);
  const slug = (view.base.name || "agent").normalize("NFKD").replace(/[^\w]+/g, "-").replace(/^-|-$/g, "").toLowerCase().slice(0, 40) || "agent";
  download(`${slug}.bird-agent.json`, "application/json", JSON.stringify(data, null, 2));
}

// ------------------------------------------------------------------ dialogs

function dialog(title, ...content) {
  const dlg = h("dialog", { class: "modal sd-dialog", "aria-labelledby": "sd-dlg-title" });
  const close = () => dlg.close();
  dlg.append(h("div", { class: "modal-body" },
    h("div", { class: "modal-head" }, h("h2", { id: "sd-dlg-title", text: title }), button("btn-quiet btn-icon", "cross", t("studio.close"), close)),
    ...content));
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
  return dlg;
}

async function versionsDialog() {
  let list = [];
  try {
    list = await L.versions(view.base.id);
  } catch (e) {
    return toast(errText(e), "error");
  }
  const now = Date.now();
  const dlg = dialog(t("studio.versions"),
    list.length
      ? h("ol", { class: "sd-versions" }, list.map((v) => h("li", { class: "sd-version" },
          h("span", { class: "sd-version-text" }, h("span", { class: "sd-version-n", text: t("studio.version", { v: v.version }) }),
            h("span", { class: "sd-hint num", text: `${v.name || ""} · ${D.ago(v.at, now, lang())}` })),
          v.version === view.base.version
            ? h("span", { class: "sd-badge", text: t("studio.version.current") })
            : button("btn-outline btn-small", "retry", t("studio.version.restore"), async () => {
                try {
                  const got = await L.restore(view.base.id, v.version);
                  view.drafts.delete(view.key);
                  view.base = got;
                  view.draft = D.cleanAgent(got);
                  dlg.close();
                  toast(t("studio.version.restored", { v: v.version, n: got.version }), "ok");
                  drawEditor();
                } catch (e) {
                  toast(errText(e), "error");
                }
              }))))
      : h("p", { text: t("studio.versions.none") }));
  return dlg;
}

function deleteDialog() {
  const name = view.base?.name || t("studio.untitled");
  const dlg = dialog(t("studio.delete.title", { name }), h("p", { text: t("studio.delete.text") }),
    h("div", { class: "modal-actions" },
      button("btn-outline", null, t("studio.cancel"), () => dlg.close()),
      button("btn-primary sd-danger", "trash", t("studio.delete"), async () => {
        try {
          await L.removeAgent(view.base.id);
          view.drafts.delete(view.key);
          if (state.conv?.studio === view.base.id) useAgent(null);
          dlg.close();
          toast(t("studio.delete.done"), "ok");
          drawList();
        } catch (e) {
          toast(errText(e), "error");
        }
      }, { id: "sd-delete-yes" })));
}

function skillDialog(skill, { attach = false } = {}) {
  const area = h("textarea", { id: "sd-skill-text", class: "sd-input sd-mono sd-skill-text", rows: 14, spellcheck: "false", "aria-describedby": "sd-skill-hint sd-skill-check" });
  area.value = skill ? D.skillText(skill) : D.SKILL_TEMPLATE[lang()];
  const check = h("p", { id: "sd-skill-check", class: "sd-check-line", role: "status" });
  const saveBtn = button("btn-primary", "check", t("studio.skill.save"), async () => {
    const got = await L.checkSkill(area.value);
    if (!got.ok) return paint();
    try {
      const saved = await L.saveSkill({ id: skill?.id || D.newId("skill"), ...got.skill });
      if (attach && view.draft && !view.draft.skills.includes(saved.id) && view.draft.skills.length < D.LIMITS.skillsPerAgent) view.draft.skills.push(saved.id);
      dlg.close();
      toast(t("studio.skill.saved", { name: saved.name }), "ok");
      view.mode === "edit" ? (drawEditor(), touch()) : drawList();
    } catch (e) {
      toast(t(`studio.skill.${e?.code}`) !== `studio.skill.${e?.code}` ? t(`studio.skill.${e.code}`) : errText(e), "error");
    }
  }, { id: "sd-skill-save" });
  const paint = () => {
    const got = D.parseSkill(area.value);
    check.className = `sd-check-line ${got.ok ? "is-ok" : "is-bad"}`;
    check.replaceChildren(icon(got.ok ? "check" : "alert"), h("span", { text: got.ok ? t("studio.skill.valid", { name: got.skill.name, size: kb(got.skill.size) }) : t(`studio.skill.${got.code}`) }));
    saveBtn.disabled = !got.ok;
  };
  area.addEventListener("input", paint);
  const file = h("input", { type: "file", accept: ".md,.markdown,text/markdown,text/plain", class: "sr-only", tabindex: "-1", "aria-hidden": "true" });
  file.addEventListener("change", async () => {
    const f = file.files?.[0];
    file.value = "";
    if (!f) return;
    if (f.size > D.LIMITS.skillBytes * 2) {
      area.value = "";
      check.textContent = t("studio.skill.too_large");
      return;
    }
    area.value = await f.text();
    paint();
  });
  const dlg = dialog(skill ? t("studio.skill.edit") : t("studio.skill.new"),
    h("div", { class: "sd-field" }, h("div", { class: "sd-label-row" }, h("label", { for: "sd-skill-text", text: t("studio.skill.text") }),
      button("btn-quiet btn-small", "upload", t("studio.skill.upload"), () => file.click())), area, file,
      h("p", { class: "sd-hint", id: "sd-skill-hint", text: t("studio.skill.hint") }), check),
    h("div", { class: "modal-actions" },
      skill && button("btn-quiet sd-danger-quiet", "trash", t("studio.skill.delete"), async () => {
        try {
          await L.removeSkill(skill.id);
          if (view.draft) view.draft.skills = view.draft.skills.filter((x) => x !== skill.id);
          dlg.close();
          toast(t("studio.skill.deleted"), "ok");
          view.mode === "edit" ? drawEditor() : drawList();
        } catch (e) {
          toast(errText(e), "error");
        }
      }),
      saveBtn));
  dlg.classList.add("sd-dialog-wide");
  paint();
  area.focus();
}

function serverDialog(server) {
  const s = server ? { ...server, auth: { ...(server.auth || { kind: "none" }) } } : { id: D.newId("srv"), label: "", url: "", auth: { kind: "none" }, tools: [] };
  let listed = server ? s.tools || [] : null;
  let sealed = null;
  const url = h("input", { id: "sd-srv-url", class: "sd-input sd-mono", type: "url", inputmode: "url", placeholder: t("studio.server.url.ph"), maxlength: "500", autocomplete: "off" });
  url.value = s.url;
  const label = h("input", { id: "sd-srv-label", class: "sd-input", type: "text", placeholder: t("studio.server.label.ph"), maxlength: "40" });
  label.value = s.label;
  const kind = h("select", { id: "sd-srv-auth", class: "sd-input sd-select" }, ["none", "bearer", "header"].map((k) => h("option", { value: k, selected: s.auth.kind === k, text: t(`studio.server.auth.${k}`) })));
  const header = h("input", { id: "sd-srv-header", class: "sd-input sd-mono", type: "text", placeholder: "X-Api-Key", maxlength: "40", autocomplete: "off" });
  header.value = s.auth.header || "";
  const saved = server && D.tokenSaved(server);
  const token = h("input", { id: "sd-srv-token", class: "sd-input sd-mono", type: "password", autocomplete: "off", maxlength: "4096", placeholder: saved ? t("studio.server.token.saved") : "" });
  const headerField = h("div", { class: "sd-field" }, h("label", { for: "sd-srv-header", text: t("studio.server.header") }), header);
  const tokenField = h("div", { class: "sd-field" }, h("label", { for: "sd-srv-token", text: saved ? t("studio.server.token.replace") : t("studio.server.token") }), token);
  const sync = () => {
    headerField.hidden = kind.value !== "header";
    tokenField.hidden = kind.value === "none";
  };
  kind.addEventListener("change", sync);
  const result = h("div", { class: "sd-listing", "aria-live": "polite" });
  const drawListing = (info) => {
    if (!listed) return result.replaceChildren();
    result.replaceChildren(
      info && h("p", { class: "sd-check-line is-ok" }, icon("check"), h("span", { text: t("studio.server.connected", { name: info.name || label.value || hostOf(url.value), n: listed.length }) })),
      h("h3", { class: "sd-sec-title", text: t("studio.server.tools") }),
      h("ul", { class: "sd-tools sd-tools-read" }, listed.map((x) => h("li", null, h("span", { class: "sd-check-name" }, x.title || x.name,
        h("span", { class: `sd-badge${x.read_only ? "" : " is-write"}`, text: !x.supported ? t("studio.server.unsupported") : x.read_only ? t("studio.server.readonly") : t("studio.server.write") })),
        x.description && h("span", { class: "sd-check-desc", text: x.description })))));
  };
  const current = () => ({ ...s, url: url.value.trim(), label: label.value.trim() || hostOf(url.value.trim()).slice(0, 40), auth: { kind: kind.value, ...(kind.value === "header" ? { header: header.value.trim() } : {}), ...(s.auth.sealed && !token.value ? { sealed: s.auth.sealed } : {}) } });
  const connectBtn = button("btn-outline", "retry", t("studio.server.connect"), async () => {
    connectBtn.disabled = true;
    connectBtn.querySelector(".btn-label").textContent = t("studio.server.connecting");
    try {
      const got = await L.connect(current(), token.value.trim() || null);
      listed = got.tools || [];
      sealed = got.sealed || null;
      if (!label.value.trim() && got.server?.name) label.value = got.server.name.slice(0, 40);
      drawListing(got.server);
      saveBtn.disabled = false;
    } catch (e) {
      result.replaceChildren(h("p", { class: "sd-check-line is-bad", role: "alert" }, icon("alert"), h("span", { text: errText(e) })));
    } finally {
      connectBtn.disabled = false;
      connectBtn.querySelector(".btn-label").textContent = t("studio.server.connect");
    }
  }, { id: "sd-srv-connect" });
  const saveBtn = button("btn-primary", "check", t("studio.save"), async () => {
    try {
      const typed = token.value.trim() || null;
      await L.saveServer({ ...current(), tools: listed || [] }, typed, sealed);
      token.value = ""; // the token leaves the page: only « •••• enregistré » from now on
      dlg.close();
      view.mode === "edit" ? drawEditor() : drawList();
    } catch (e) {
      toast(errText(e), "error");
    }
  }, { id: "sd-srv-save", disabled: !listed });
  const dlg = dialog(server ? s.label : t("studio.server.new"),
    h("p", { class: "sd-safety" }, icon("shield"), h("span", { text: t("studio.server.safety") })),
    h("div", { class: "sd-field" }, h("label", { for: "sd-srv-url", text: t("studio.server.url") }), url),
    h("div", { class: "sd-field" }, h("label", { for: "sd-srv-label", text: t("studio.server.label") }), label),
    h("div", { class: "sd-field" }, h("label", { for: "sd-srv-auth", text: t("studio.server.auth") }), kind),
    headerField, tokenField, connectBtn, result,
    h("div", { class: "modal-actions" },
      server && button("btn-quiet sd-danger-quiet", "trash", t("studio.server.delete"), async () => {
        try {
          await L.removeServer(server.id);
          if (view.draft) view.draft.mcp = view.draft.mcp.filter((m) => m.server !== server.id);
          dlg.close();
          toast(t("studio.server.deleted"), "ok");
          view.mode === "edit" ? drawEditor() : drawList();
        } catch (e) {
          toast(errText(e), "error");
        }
      }),
      saveBtn));
  dlg.classList.add("sd-dialog-wide");
  dlg.addEventListener("close", () => (token.value = ""));
  sync();
  drawListing(null);
  (server ? token : url).focus();
}

// ------------------------------------------------------------------ « Tester »

function tester() {
  const input = h("textarea", { id: "sd-test-input", class: "sd-test-input", rows: 1, placeholder: t("studio.test.ph"), "aria-label": t("studio.test.ph"), maxlength: "24000" });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });
  input.addEventListener("input", () => {
    input.style.blockSize = "auto";
    input.style.blockSize = `${Math.min(input.scrollHeight, 160)}px`;
  });
  return [
    h("div", { class: "sd-test-head" }, h("h4", { class: "sd-sec-title", text: t("studio.test.title") }),
      button("btn-quiet btn-small", "retry", t("studio.test.reset"), () => {
        view.test.controller?.abort();
        view.test = { agentKey: view.key, turns: [], busy: false, cid: null };
        drawTest();
      }, { id: "sd-test-reset" })),
    h("div", { id: "sd-test-log", class: "sd-test-log", "aria-live": "polite" }),
    h("form", { class: "sd-test-form", onsubmit: (e) => (e.preventDefault(), send()) }, input,
      h("button", { id: "sd-test-send", class: "btn btn-primary btn-icon sd-test-send", type: "submit", "aria-label": t("studio.test.send"), title: t("studio.test.send") }, icon("send"))),
  ];
}

function drawTest() {
  const log = $("sd-test-log");
  if (!log) return;
  const tt = view.test;
  if (!tt.turns.length) {
    log.replaceChildren(h("div", { class: "sd-test-empty" }, tile(view.draft, "sd-tile-l"), h("p", { text: t("studio.test.empty") }),
      view.draft.starters.filter(Boolean).length > 0 && h("ul", { class: "sd-hello-starters" },
        view.draft.starters.filter(Boolean).map((s) => h("li", null, h("button", { class: "sd-starter", type: "button", onclick: () => send(s) }, h("span", { text: s }), icon("send")))))));
  } else {
    log.replaceChildren(...tt.turns.map((turn) => (turn.role === "user" ? h("div", { class: "sd-msg sd-msg-user", text: turn.content }) : assistantBlock(turn))));
    log.scrollTop = log.scrollHeight;
  }
  const btn = $("sd-test-send");
  if (btn) btn.disabled = tt.busy;
}

function assistantBlock(turn) {
  const body = h("div", { class: "sd-msg-body markdown" });
  body.innerHTML = renderMarkdown(turn.text || "");
  const steps = turn.steps.length
    ? h("ul", { class: "sd-steps" }, turn.steps.map((s) => h("li", { class: `sd-step is-${s.status}` }, icon(s.status === "done" ? "check" : s.status === "error" || s.status === "denied" ? "ban" : "tool"),
        h("span", { text: s.info?.studio?.label || toolLabel(s.tool) }), (s.flags || []).includes("possible_injection") && h("span", { class: "sd-badge is-write", text: "!" }))))
    : null;
  return h("div", { class: "sd-msg sd-msg-bot" },
    h("div", { class: "sd-msg-by" }, tile(view.draft, "sd-tile-s"), h("span", { text: view.draft.name || t("studio.untitled") })),
    turn.skills?.length > 0 && h("p", { class: "sd-msg-note" }, icon("markdown"), h("span", { text: t("studio.test.skills", { names: turn.skills.join(", ") }) })),
    turn.unavailable?.length > 0 && h("p", { class: "sd-msg-note is-bad" }, icon("alert"), h("span", { text: t("studio.test.unavailable", { names: turn.unavailable.join(", ") }) })),
    steps,
    body,
    turn.confirm && h("div", { class: "sd-confirm", role: "group", "aria-label": t("studio.test.confirm", { label: turn.confirm.label }) },
      h("p", null, icon("shield"), h("span", { text: t("studio.test.confirm", { label: turn.confirm.label }) })),
      turn.confirm.reason && h("p", { class: "sd-hint", text: turn.confirm.reason }),
      h("div", { class: "sd-confirm-actions" },
        button("btn-outline btn-small", null, t("studio.test.deny"), () => decide(turn, false), { "data-sd-deny": "1" }),
        button("btn-primary btn-small", null, t("studio.test.allow"), () => decide(turn, true), { "data-sd-allow": "1" }))),
    turn.error && h("p", { class: "sd-msg-note is-bad", role: "alert" }, icon("alert"), h("span", { text: t("studio.test.error", { message: turn.error }) })),
  );
}

function history() {
  return view.test.turns
    .filter((x) => x.role === "user" || (x.role === "assistant" && x.done))
    .map((x) => ({ role: x.role, content: x.role === "user" ? x.sent || x.content : x.text }));
}

function send(text) {
  const input = $("sd-test-input");
  const words = String(text ?? input?.value ?? "").trim();
  if (!words || view.test.busy) return;
  if (input) (input.value = ""), (input.style.blockSize = "auto");
  view.test.turns.push({ role: "user", content: words });
  run(history());
}

function decide(turn, allow) {
  const token = turn.confirm?.token;
  turn.confirm = null;
  run(turn.messages, { [allow ? "approved" : "denied"]: [token] }, turn);
}

async function run(messages, extra = {}, resumeTurn = null) {
  const tt = view.test;
  tt.cid ||= crypto.randomUUID?.() || "00000000-0000-4000-8000-000000000000";
  const turn = resumeTurn || { role: "assistant", text: "", steps: [], done: false, messages };
  if (!resumeTurn) tt.turns.push(turn);
  tt.busy = true;
  drawTest();
  const controller = new AbortController();
  tt.controller = controller;
  const body = { messages, lang: lang(), conv_lang: lang(), conversation_id: tt.cid, agent: "off", studio: L.payload(view.draft), ...extra };
  try {
    const res = await fetch("/api/chat", { method: "POST", headers: { ...L.hooks.headers(), Accept: "text/event-stream" }, body: JSON.stringify(body), signal: controller.signal });
    if (!res.ok || !res.body) {
      let detail = null;
      try {
        detail = (await res.json()).detail;
      } catch {
        /* not JSON */
      }
      throw Object.assign(new Error(detail?.message || `HTTP ${res.status}`), { code: detail?.code });
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const got = D.sseFrames(buf + decoder.decode(value, { stream: true }));
      buf = got.rest;
      for (const ev of got.events) apply(turn, ev);
      drawTest();
    }
  } catch (e) {
    if (!controller.signal.aborted) turn.error = e?.message || String(e);
  } finally {
    tt.busy = false;
    if (!turn.confirm) turn.done = !turn.error;
    drawTest();
  }
}

function apply(turn, ev) {
  switch (ev.type) {
    case "user": {
      const u = [...view.test.turns].reverse().find((x) => x.role === "user");
      if (u) u.sent = String(ev.content ?? "");
      break;
    }
    case "delta":
      turn.text += String(ev.content ?? "");
      break;
    case "delta_reset":
      turn.text = "";
      break;
    case "studio":
      turn.skills = (ev.skills || []).map(String);
      turn.unavailable = (ev.unavailable || []).map(String);
      break;
    case "step": {
      const i = turn.steps.findIndex((s) => s.index === ev.index);
      if (i >= 0) turn.steps[i] = ev;
      else turn.steps.push(ev);
      break;
    }
    case "confirm":
      turn.confirm = { token: ev.token, label: ev.label || toolLabel(ev.tool), reason: ev.reason };
      break;
    case "answer":
      turn.text = String(ev.content ?? "");
      break;
    case "error":
      turn.error = String(ev.message || ev.code || "");
      break;
    default:
  }
}
