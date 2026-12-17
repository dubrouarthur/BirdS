// Chat, Settings and authorization sheets. Only a signed card can initiate a connection.
import { connectorMark } from "./connector-marks.js";
import { announce, button, h, icon, state, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import { CONNECTORS_STRINGS } from "./connectors-i18n.js";
import { confirmDialog, dialogShell } from "./conversation.js";
import * as D from "./connectors-data.js";
import { GITHUB, GH_ID, startGithub } from "./github-access.js";

for (const [lang, strings] of Object.entries(CONNECTORS_STRINGS)) Object.assign(STRINGS[lang], strings);

const hooks = D.hooks; // set by app.js: the request headers, who is signed in

const lang = () => (state.prefs?.lang === "en" ? "en" : "fr");
const storage = () => {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
};

let sheetDone = false;
function sheet() {
  if (sheetDone || typeof document === "undefined") return;
  sheetDone = true;
  const href = new URL("./connectors.css", import.meta.url).href; // versioned like this file (birds/web/assets.py)
  if (!document.querySelector(`link[href="${href}"]`))
    document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
}

async function api(path, { method = "GET", body } = {}) {
  let res;
  try {
    res = await fetch(path, { method, headers: { ...hooks.headers(), "Content-Type": "application/json" }, ...(body ? { body: JSON.stringify(body) } : {}) });
  } catch {
    throw new Error(t("cn.error"));
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* an empty or HTML answer */
  }
  if (!res.ok || !data || typeof data !== "object") {
    const err = new Error(data?.detail?.message || t("cn.error"));
    err.code = data?.detail?.code || "error";
    throw err;
  }
  return data;
}

// — keeping what was connected

/** After a connection: this browser keeps the record and its sealed value (signed out), or counts the account's. */
function keep(got, renew) {
  const st = storage();
  const owner = hooks.owner();
  if (got.storage === "account" && owner) D.setAccountCount(st, owner, D.accountCount(st, owner) + (renew ? 0 : 1));
  else {
    const record = D.cleanRecord(got.record);
    if (!record) throw new Error(t("cn.error"));
    if (!D.writeLocal(st, D.upsert(D.readLocal(st), record))) throw new Error(t("cn.storage.error"));
  }
  document.dispatchEvent(new CustomEvent("bird:connectors"));
}

async function forget(c) {
  const st = storage();
  const got = await api(`/api/connectors/${encodeURIComponent(c.id)}`, { method: "DELETE" });
  if (got.storage === "account") D.setAccountCount(st, hooks.owner(), D.accountCount(st, hooks.owner()) - 1);
  if (c.id === GH_ID) {
    st?.removeItem("bird.github");
    st?.removeItem("bird.github.connected");
  }
  const saved = D.writeLocal(st, D.without(D.readLocal(st), c.id)); // also from this browser, whichever it was
  if (!saved && got.storage === "browser") throw new Error(t("cn.storage.error"));
  document.dispatchEvent(new CustomEvent("bird:connectors"));
}

/** « Retirer » with its question; resolves true once removed. */
async function removeAsk(c, at) {
  const ok = await confirmDialog({
    title: t("cn.remove.title", { name: c.label }),
    text: t("cn.remove.text"),
    ok: t("cn.remove.ok"),
    cancel: t("cn.sheet.cancel"),
  });
  if (!ok) return false;
  try {
    if (at) at.disabled = true;
    await forget(c);
    toast(t("cn.removed", { name: c.label }), "ok");
    return true;
  } catch (err) {
    toast(err.message || t("cn.error"), "error");
    if (at) at.disabled = false;
    return false;
  }
}

// — the card

const ext = (href, text, cls = "widget-link") =>
  h("a", { class: cls, href, target: "_blank", rel: "noopener noreferrer" }, text, icon("expand", "ext"));

function facts(c, connected = null) {
  const tools = connected?.tools;
  const [tk, tv] = Array.isArray(tools)
    ? D.toolsKey({ tools: tools.length, readOnly: tools.filter((tool) => tool.read_only === true).length }, true)
    : D.toolsKey(c);
  const row = (k, v, cls = "") => h("div", { class: `cn-fact ${cls}` }, h("dt", { class: "muted", text: t(k) }), h("dd", { text: v }));
  return h("dl", { class: "cn-facts" },
    row("cn.access", t(D.authKey(connected && c.url !== GITHUB ? { auth: connected.auth.kind } : c))),
    row("cn.tools", t(tk, tv)),
    c.sends && row("cn.sends", c.sends, "cn-fact-wide"));
}

function connectedLine(tools) {
  const names = (tools || []).map((x) => String(x.title || x.name || "")).filter(Boolean).slice(0, 6);
  const n = (tools || []).length;
  return h("p", { class: "cn-done", role: "status" },
    icon("check"),
    h("span", { text: `${t("cn.connected")} · ${t(n === 1 ? "cn.tools.one" : "cn.tools.n", { n })}` }),
    names.length > 0 && h("span", { class: "cn-done-tools muted", text: names.join(" · ") + (n > names.length ? " …" : "") }));
}

function candidateEl(c, { saved, onConnected, refresh } = {}) {
  const label = t(saved ? "cn.reconnect" : "cn.connect");
  const status = h("div", { class: "cn-status", "aria-live": "polite" });
  const details = facts(c, saved);
  let act = null;
  const showConnected = (got) => {
    const card = act.closest(".widget-connector");
    act.remove();
    if (!card?.querySelector(".cn-connect")) card?.querySelector(".cn-lead")?.remove();
    // The live listing may differ from the last catalogue check, especially its read-only count.
    details.replaceWith(facts(c, got.connected));
    status.replaceChildren(connectedLine(got.tools || got.connected.tools));
    announce(t("cn.connected.toast", { name: got.connected?.label || c.name }));
    onConnected?.(got.connected);
  };
  const fail = (err) => {
    if (err.code === "card_expired" && c.source !== "bird") act.remove();
    else if (err.code === "card_expired") {
      const reload = button("btn-primary", "retry", t("cn.refresh"), () =>
        refresh ? refresh(c.url) : openConnectorCatalog(reload, c.url), { "data-act": "cn-refresh" });
      act.replaceWith(reload);
      reload.focus();
      err.message = t("cn.expired");
    }
    status.replaceChildren(h("p", { class: "cn-error", role: "alert" }, icon("alert"), h("span", { text: err.message || t("cn.error") })));
    if (onConnected) status.focus(); // the catalogue action stays visible even when the error is below the fold
  };
  const start = async () => {
    act.setAttribute("aria-busy", "true");
    act.disabled = true;
    act.lastChild.textContent = t("cn.connecting");
    status.replaceChildren();
    try {
      const got = await api("/api/connectors/connect", { method: "POST", body: { token: c.token, lang: lang() } });
      if (got.connected) {
        keep(got, saved);
        showConnected(got);
        toast(t("cn.connected.toast", { name: got.connected.label }), "ok");
      } else if (!act.isConnected) return; // the person already left the catalogue detail
      else if (c.url === GITHUB) {
        if (got.needs !== "github" || got.start !== "/api/code/github/oauth/start")
          throw new Error(t("cn.github.unavailable"));
        startGithub("catalog");
      } else if (got.needs === "token") openTokenSheet(c, got, act, showConnected, fail, saved);
      else if (got.needs === "oauth") openOAuthSheet(c, got, act, showConnected);
      else throw new Error(t("cn.error"));
    } catch (err) {
      fail(err);
    } finally {
      act.removeAttribute("aria-busy");
      act.disabled = false;
      act.lastChild.textContent = label;
      if (act.isConnected && document.activeElement === document.body) act.focus({ preventScroll: true });
    }
  };
  if (c.state === "ready") act = button("btn-primary btn-small cn-connect", saved ? null : "connect_mcp", label, start,
    { "aria-label": saved ? label : t("cn.connect.aria", { name: c.name }), "data-act": "cn-connect" });
  const by = [c.publisher, c.host].filter((x, i, a) => x && a.indexOf(x) === i).join(" · ");
  const [sk, sv] = D.sourceKey(c);
  if (Number.isFinite(Date.parse(sv.date)))
    sv.date = new Date(sv.date).toLocaleDateString(lang(), { dateStyle: "medium", timeZone: "UTC" }).replaceAll(" ", "\u00a0");
  if (c.state === "refused")
    return h("li", { class: "cn-item cn-refused", "data-state": "refused" },
      h("p", { class: "cn-error", role: "alert" }, icon("ban"), h("span", { text: `${t("cn.refused")} · ${c.host}` })),
      c.why && h("p", { class: "cn-desc", text: c.why }));
  return h("li", { class: `cn-item cn-${c.state}`, "data-state": c.state, "data-host": c.host },
    h("div", { class: "cn-head" },
      connectorMark(c),
      h("div", { class: "cn-id" },
        h("p", { class: "cn-name", text: c.name }),
        h("p", { class: "cn-by muted", text: by })),
      act || (c.state === "linked" && h("span", { class: "tag cn-linked" }, icon("check"), h("span", { text: t(saved ? "cn.catalog.added" : "cn.linked") })))),
    status,
    c.description && h("p", { class: "cn-desc", text: c.description }),
    details,
    h("p", { class: "cn-src muted" },
      c.source === "bird" && !c.verified ? null : h("span", { text: `${t("cn.source")}${lang() === "en" ? ":" : " :"} ${t(sk, sv)}` }),
      c.docs && " · ", c.docs && ext(c.docs, t("cn.docs")),
      c.repo && " · ", c.repo && ext(c.repo, t("cn.repo"))));
}

function mineEl(list, { onGone } = {}) {
  return h("ul", { class: "cn-mine" }, list.map((c) => {
    const li = h("li", { class: "cn-row", "data-id": c.id },
      connectorMark(c, "cn-mono cn-mono-s"),
      h("span", { class: "cn-row-text" },
        h("span", { class: "cn-row-name", text: c.label }),
        h("span", { class: "cn-row-sub muted", text: [c.host, t(D.authKey(c)), Array.isArray(c.tools) && c.tools.length ? t(c.tools.length === 1 ? "cn.tools.one" : "cn.tools.n", { n: c.tools.length }) : ""].filter(Boolean).join(" · ") })));
    const rm = button("btn-outline btn-small btn-danger cn-remove", "trash", t("cn.remove"), async () => {
      if (await removeAsk(c, rm)) {
        li.remove();
        onGone?.(c);
      }
    }, { "aria-label": t("cn.remove.aria", { name: c.label }), "data-act": "cn-remove" });
    li.append(rm);
    return li;
  }));
}

export function renderConnector(w) {
  if (!w || w.type !== "connector") return null;
  sheet();
  const mode = D.modeOf(w);
  const id = `w-cn-${Math.random().toString(36).slice(2, 8)}`;
  const title = mode === "remove" ? "cn.title.remove" : mode === "list" ? "cn.title.list" : D.candidates(w).length > 1 ? "cn.title.many" : "cn.title";
  const el = h("section", { class: "widget widget-connector od-card", "aria-labelledby": id, "data-widget": "connector", "data-mode": mode },
    h("h3", { class: "eyebrow widget-title", id, text: t(title) }));
  if (mode === "remove" || mode === "list") {
    const list = mode === "remove" ? D.mineOf({ mine: w.match }) : D.mineOf(w);
    const empty = h("p", { class: "widget-note", text: mode === "remove" ? t("cn.remove.none", { q: String(w.query || "").slice(0, 60) }) : `${t("cn.mine.none")} ${t("cn.mine.try")}` });
    if (!list.length) el.append(empty);
    const rows = list.length ? list : D.mineOf(w);
    if (mode === "list" || !rows.length) el.append(catalogButton());
    if (rows.length) el.append(mineEl(rows, { onGone: () => el.querySelector(".cn-mine li") || el.querySelector(".cn-mine").replaceWith(h("p", { class: "widget-note", text: t("cn.mine.none") })) }));
    return el;
  }
  const cands = D.candidates(w);
  if (!cands.length) {
    const why = w.registry_down ? t("cn.registry.down") : t("cn.none", { q: String(w.query || "").slice(0, 60) });
    el.append(h("p", { class: "widget-note", role: w.registry_down ? "status" : null, text: why }), catalogButton());
    return el;
  }
  el.append(
    h("p", { class: "cn-lead muted", text: t(mode === "suggest" ? "cn.lead.suggest" : "cn.lead.add") }),
    h("ul", { class: "cn-list" }, cands.map((c) => candidateEl(c))),
    h("footer", { class: "widget-source cn-foot" }, icon("shield"), h("span", { text: `${t("cn.write.note")} ${t("cn.rights")}` })),
  );
  return el;
}

// — the sheets

function sheetShell(title, trigger, onClose) {
  const dialog = dialogShell("cn-sheet", title);
  const close = h("button", { class: "btn btn-quiet btn-icon btn-small cx-dialog-x", type: "button", "aria-label": t("cn.sheet.close"), title: t("cn.sheet.close"), onclick: () => dialog.close() }, icon("cross"));
  dialog.append(h("header", { class: "cx-dialog-head" }, h("h2", { class: "cx-dialog-title", text: title }), close));
  dialog.addEventListener("close", () => onClose?.());
  dialog.returnTo = trigger;
  document.body.append(dialog);
  return dialog;
}

/** A token, typed in a password field: sent once to Bird's server, which seals it; the field is emptied at once. */
function openTokenSheet(c, got, act, onDone, fail, renew) {
  const header = got.auth === "header" ? c.header : "";
  const fid = `cn-secret-${Math.random().toString(36).slice(2, 8)}`;
  const input = h("input", { id: fid, type: "password", autocomplete: "off", spellcheck: "false", autocapitalize: "off", "aria-describedby": `${fid}-lead`, "data-sealed": "1" });
  const err = h("p", { class: "cn-error", id: `${fid}-error`, role: "alert", hidden: true });
  const go = h("button", { class: "btn btn-primary", type: "submit", "data-act": "cn-token-go", text: t("cn.sheet.token.go") });
  const dialog = sheetShell(t("cn.sheet.token.title", { name: c.name }), act, () => (input.value = ""));
  const showError = (text) => {
    err.hidden = false;
    err.textContent = text;
    input.setAttribute("aria-invalid", "true");
    input.setAttribute("aria-describedby", `${fid}-lead ${err.id}`);
    input.focus();
  };
  input.addEventListener("input", () => {
    input.removeAttribute("aria-invalid");
    input.setAttribute("aria-describedby", `${fid}-lead`);
    err.hidden = true;
  });
  const form = h("form", { class: "cn-sheet-form", novalidate: true },
    h("p", { class: "cx-dialog-text", id: `${fid}-lead`, text: t("cn.sheet.token.lead", { host: c.host }) }),
    h("div", { class: "field cn-field" }, h("label", { for: fid, text: header ? t("cn.sheet.key.label", { header }) : t("cn.sheet.token.label") }), input),
    c.tokenNote && h("p", { class: "cn-sheet-note muted", text: c.tokenNote }),
    c.tokenUrl && h("p", { class: "cn-sheet-note" }, ext(c.tokenUrl, t("cn.sheet.token.where"))),
    err,
    h("div", { class: "cx-dialog-acts cn-sheet-acts" }, h("button", { class: "btn btn-outline", type: "button", text: t("cn.sheet.cancel"), onclick: () => dialog.close() }), go));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const secret = input.value.trim();
    input.value = ""; // never kept in the page, whatever happens next
    if (!secret) return showError(t("cn.sheet.empty"));
    go.disabled = true;
    go.textContent = t("cn.connecting");
    err.hidden = true;
    try {
      const res = await api("/api/connectors/connect", { method: "POST", body: { token: c.token, secret, lang: lang() } });
      if (!res.connected) throw new Error(t("cn.error"));
      keep(res, renew);
      dialog.close();
      onDone(res);
      toast(t("cn.connected.toast", { name: res.connected.label }), "ok");
    } catch (ex) {
      if (ex.code === "card_expired") {
        dialog.close();
        fail(ex);
      } else showError(["bad_header", "unauthorized"].includes(ex.code) ? t("cn.invalid") : ex.message);
    } finally {
      go.disabled = false;
      go.textContent = t("cn.sheet.token.go");
    }
  });
  dialog.append(form);
  dialog.showModal();
  input.focus();
  act && (act.disabled = false);
}

/** OAuth: the service's own page in a new tab (Bird's /start sends there); the tab that comes back tells this one. */
function openOAuthSheet(c, got, act, onDone) {
  const host = String(got.as_host || c.host).slice(0, 80);
  const start = /^\/api\/connectors\/oauth\/start\?p=[A-Za-z0-9_.~=-]+$/.test(String(got.start || "")) ? got.start : "";
  const wait = h("p", { class: "cn-sheet-note muted", role: "status", hidden: true, text: t("cn.sheet.oauth.wait") });
  let listen = null;
  if (!start) throw new Error(t("cn.error"));
  const dialog = sheetShell(t("cn.sheet.oauth.title", { name: c.name }), act, () => listen && window.removeEventListener("storage", listen));
  const link = h("a", { class: "btn btn-primary cn-oauth-go", href: start, target: "_blank", rel: "noopener", "data-act": "cn-oauth-go" }, h("span", { text: t("cn.sheet.oauth.go", { host }) }), icon("expand", "ext"));
  link.addEventListener("click", () => {
    wait.hidden = false;
    link.classList.add("cn-waiting");
  });
  listen = async (e) => {
    if (!dialog.open || wait.hidden || e.key !== D.DONE_KEY || !e.newValue) return;
    let connected;
    try {
      const done = JSON.parse(e.newValue);
      if (!done?.id) return;
      const st = storage();
      const owner = hooks.owner();
      const records = done.account ? (await api("/api/connectors")).connectors : D.readLocal(st);
      connected = records.find((r) => r.id === done.id);
      // Another tab can authorize a different service while this sheet is open.
      if (!dialog.open || !connected || new URL(connected.url).href !== new URL(c.url).href) return;
      if (done.account && owner) D.setAccountCount(st, owner, records.length);
    } catch {
      return;
    }
    document.dispatchEvent(new CustomEvent("bird:connectors"));
    dialog.close();
    onDone({ connected });
    toast(t("cn.connected.toast", { name: connected.label || c.name }), "ok");
  };
  window.addEventListener("storage", listen);
  dialog.append(
    h("p", { class: "cx-dialog-text", text: t("cn.sheet.oauth.lead", { host }) }),
    h("p", { class: "cn-sheet-note muted", text: t("cn.sheet.oauth.back") }),
    wait,
    h("div", { class: "cx-dialog-acts cn-sheet-acts" }, h("button", { class: "btn btn-outline", type: "button", text: t("cn.sheet.cancel"), onclick: () => dialog.close() }), link));
  dialog.showModal();
  link.focus();
  act && (act.disabled = false);
}

// — « Connecteurs » in Réglages

async function savedList() {
  const owner = hooks.owner();
  const st = storage();
  if (owner) {
    const got = await api("/api/connectors");
    if (got.storage === "account") {
      const list = got.connectors.map(D.cleanRecord).filter(Boolean);
      D.setAccountCount(st, owner, list.length);
      return { list, where: "cn.set.account" };
    }
  }
  return { list: D.readLocal(st), where: "cn.set.browser" };
}

// Shared by Settings and the chat's tools menu. Browsing never contacts a third-party service.
export async function openConnectorCatalog(trigger = document.activeElement, url) {
  sheet();
  try {
    const { openCatalog } = await import("./connectors-catalog.js");
    return openCatalog(trigger, { url, load: () => api(`/api/connectors/catalog?lang=${lang()}`), savedList, candidateEl, removeAsk, headers: () => hooks.headers() });
  } catch {
    toast(t("cn.set.down"), "error");
  }
}

function catalogButton() {
  return button("btn-outline cn-browse", "plus", t("cn.catalog.browse"), (e) => openConnectorCatalog(e.currentTarget),
    { "data-act": "cn-catalog", "aria-haspopup": "dialog" });
}

export function connectorsPanel() {
  sheet();
  const section = h("section", { class: "panel cn-panel", id: "reglages-connecteurs", "aria-labelledby": "cn-set-title" });
  const body = h("div", { class: "cn-panel-body" });
  section.append(h("h3", { id: "cn-set-title", text: t("cn.set.title") }), h("p", { class: "hint", text: t("cn.set.lead") }),
    catalogButton(), body);
  const draw = async () => {
    body.replaceChildren(h("p", { class: "hint", role: "status", text: t("cn.set.loading") }));
    try {
      const { list, where } = await savedList();
      const rows = list.map((r) => ({ id: r.id, label: r.label, host: D.hostOf(r.url), auth: r.auth.kind, tools: r.tools }));
      if (rows.length) body.replaceChildren(mineEl(rows),
        h("p", { class: "hint cn-where" }, icon("shield"), h("span", { text: t(where) })));
      else body.replaceChildren(h("p", { class: "hint", text: t("cn.mine.none") }));
    } catch {
      const retry = button("btn-outline btn-small", null, t("cn.retry"), draw);
      body.replaceChildren(h("p", { class: "hint", role: "alert", text: t("cn.set.down") }), retry);
    }
  };
  draw();
  const refresh = () => section.isConnected ? draw() : document.removeEventListener("bird:connectors", refresh);
  document.addEventListener("bird:connectors", refresh);
  return section;
}

export function connectorAsks(w) {
  return Array.isArray(w?.asks) ? w.asks.filter((x) => typeof x === "string").slice(0, 3) : [];
}

export const connectorsText = (w, markdown) => D.connectorText(w, t, markdown);

export const CONNECTOR_RENDER = { connector: renderConnector };
