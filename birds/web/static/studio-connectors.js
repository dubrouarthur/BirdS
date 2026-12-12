// The connector library of Bird AI Studio (docs/STUDIO.md « Bibliothèque de connecteurs »): a reviewed catalogue of
// remote MCP servers, browsed in the « Serveurs MCP » tab or from an agent, connected in a click or two. Loaded on
// first need (studio.js import()), never with the chat. A connector is a suggested address and nothing more: the
// tool list is read live through Bird's server (/api/studio/mcp/connect, the pasted-URL route: egress guard, sealed
// token, rate limit), the saved server is an ordinary one, and the server's own annotations gate every call.
// Everything from the catalogue or from a server is shown with textContent.

import { connectorMark } from "./connector-marks.js";
import { button, h, icon, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import * as C from "./studio-connectors-data.js";
import { CONNECTOR_STRINGS } from "./studio-connectors-i18n.js";
import * as D from "./studio-data.js";
import * as L from "./studio-lib.js";

for (const [l, strings] of Object.entries(CONNECTOR_STRINGS)) Object.assign(STRINGS[l], strings);

/** The library's own style sheet, versioned like this module: with it, never with the chat or the Studio's page. */
export const styled = new Promise((done) => {
  const href = new URL("./studio-connectors.css", import.meta.url).href;
  if (document.querySelector(`link[href="${href}"]`)) return done();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  link.onload = link.onerror = () => done();
  document.head.append(link);
});

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const tn = (key, n, vars = {}) => t(new Intl.PluralRules(locale()).select(Math.abs(Number(n) || 0)) === "one" ? `${key}.one` : key, { n, ...vars });
const num = (n) => Number(n).toLocaleString(locale());

// what the person was looking at: kept while the page lives (a redraw of the tab, a sheet closed)
const ui = { query: "", category: "", access: "" };
let catalogue = null; // the catalogue as the server gave it
let loading = null;
const listings = new Map(); // url → {at, tools, info}: a sheet opened twice does not connect twice (10 min)
const LISTING_TTL = 600_000;

/** The catalogue, fetched once. */
export function loadCatalogue({ force = false } = {}) {
  if (catalogue && !force) return Promise.resolve(catalogue);
  if (!loading || force)
    loading = L.connectors().then((got) => (catalogue = got)).finally(() => {
      if (!catalogue) loading = null;
    });
  return loading;
}

async function liveListing(c, { force = false } = {}) {
  const kept = listings.get(c.url);
  if (kept && !force && Date.now() - kept.at < LISTING_TTL) return kept;
  const got = await L.connect(C.serverFor(c, D.newId("srv")), null);
  const out = { at: Date.now(), tools: got.tools || [], info: got.server || {} };
  if (out.tools.some((x) => x.supported)) listings.set(c.url, out);
  else listings.delete(c.url);
  return out;
}

const badge = (code) => h("li", { class: `sd-badge sdc-badge is-${code}`, text: t(`studio.lib.badge.${code}`) });
const badges = (c, tools) => h("ul", { class: "sdc-badges" }, C.badgesOf(c, tools).map(badge));

/** The library: search, categories, cards. ``ctx``: {agent?, busy, note, errText, dialog, onChange(focusSel)?,
 *  onMine()?} from the page (studio.js). With an agent, connecting also picks the tools enabled on it. */
export function libraryView(ctx) {
  const root = h("div", { class: "sdc", id: "sdc-root" });
  const status = h("span", { class: "sd-hint", role: "status", id: "sdc-status" });
  const grid = h("ul", { class: "sd-grid sdc-grid", id: "sdc-grid" });
  const search = h("input", { id: "sdc-search", class: "sd-input sdc-search", type: "search", placeholder: t("studio.lib.search"), "aria-label": t("studio.lib.search"), autocomplete: "off", spellcheck: "false", maxlength: "60" });
  const category = h("select", { id: "sdc-category", class: "sd-input", "aria-label": t("studio.lib.cats") });
  const access = h("div", { class: "sdc-cats", role: "group", "aria-label": t("studio.lib.access") },
    ["", "studio", "free"].map((id) => h("button", { class: "sdc-cat", type: "button", "data-access": id,
      onclick: () => { ui.access = id; paintGrid(); } }, t(`studio.lib.cat.${id || "all"}`))), status);

  const paintGrid = () => {
    for (const btn of access.querySelectorAll("button")) btn.setAttribute("aria-pressed", String(btn.dataset.access === ui.access));
    const shown = C.filterConnectors(catalogue, { ...ui, lang: lang() });
    if (!ui.query?.trim()) shown.sort((a, b) => C.isSoon(a) - C.isSoon(b));
    if (!shown.length) {
      const reset = button("btn-outline btn-small", null, t("studio.lib.none.reset"), () => {
        search.value = category.value = ui.query = ui.category = ui.access = "";
        paintGrid();
        search.focus();
      }, { id: "sdc-reset" });
      grid.replaceChildren(h("li", { class: "sdc-none" }, h("p", { text: t("studio.lib.none") }), reset));
    } else grid.replaceChildren(...shown.map((c) => card(c, ctx, paintGrid)));
    status.textContent = tn("studio.lib.count", shown.length);
  };
  category.addEventListener("change", () => { ui.category = category.value; paintGrid(); });
  let timer = 0;
  search.addEventListener("input", () => {
    ui.query = search.value;
    clearTimeout(timer);
    timer = setTimeout(paintGrid, 120);
  });
  search.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !search.value) return;
    e.stopPropagation();
    e.preventDefault();
    clearTimeout(timer);
    search.value = ui.query = "";
    paintGrid();
  });

  const ready = () => {
    if (!catalogue?.enabled || !catalogue.connectors.length) return failed({ code: "catalogue_unavailable" });
    if (ui.category && !catalogue.categories.some((c) => c.id === ui.category)) ui.category = "";
    category.replaceChildren(h("option", { value: "", text: t("studio.lib.cats") }),
      ...C.categoriesOf(catalogue).map((c) => h("option", { value: c.id, text: C.text(c, lang()) })));
    category.value = ui.category;
    search.value = ui.query;
    paintGrid();
    root.removeAttribute("aria-busy");
    root.replaceChildren(h("div", { class: "sdc-filters" }, h("span", { class: "sdc-search-wrap" }, icon("search"), search), category),
      access, grid, h("p", { class: "sd-hint sdc-reviewed", text: t("studio.lib.reviewed", { date: C.verifiedDate({ verified: { date: catalogue.reviewed } }, lang()) }) }));
  };
  const failed = (e) => {
    root.removeAttribute("aria-busy");
    const retry = button("btn-outline btn-small", "retry", t("studio.lib.retry"), () => ctx.busy(retry, start(true)), { id: "sdc-retry" });
    root.replaceChildren(h("div", { class: "sd-banner is-bad", role: "alert" }, icon("alert"),
      h("span", { text: e?.code === "catalogue_unavailable" ? t("studio.err.catalogue_unavailable") : `${t("studio.lib.failed")} ${ctx.errText(e)}` }), retry));
  };
  const start = (force = false) => {
    if (catalogue && !force) return ready();
    root.setAttribute("aria-busy", "true");
    root.replaceChildren(h("p", { class: "sr-only", role: "status", text: t("studio.lib.loading") }),
      h("ul", { class: "sd-grid sd-skeleton", "aria-hidden": "true" }, Array.from({ length: 6 }, () => h("li", { class: "sd-card is-ghost" }, h("span", { class: "sd-ghost-line" }), h("span", { class: "sd-ghost-line is-short" })))));
    return loadCatalogue({ force }).then(ready, failed);
  };
  start();
  return root;
}

function card(c, ctx, repaint) {
  const linked = C.connectedAs(L.lib.data.servers, c);
  const added = linked && ctx.agent?.mcp.find((m) => m.server === linked.id)?.tools?.length;
  const soon = C.isSoon(c);
  const open = (e) => sheet(c, ctx, e.currentTarget, repaint);
  const name = h("button", { class: "sd-card-link", type: "button", id: `sdc-open-${c.id}`, onclick: open, "aria-haspopup": "dialog", "aria-label": t("studio.lib.details.aria", { name: c.name }), text: c.name });
  const stateLabel = linked && h("p", { class: "sdc-state" }, icon("check"), added ? t("studio.lib.added") : t("studio.lib.connected"));
  let action;
  if (soon) action = h("span", { class: "sdc-detail", "aria-hidden": "true" }, t("studio.lib.details"), " ›");
  else if (linked && !ctx.agent) action = ctx.onAgent && button("btn-outline btn-small sdc-next", "spark", t("studio.server.use"),
    (e) => ctx.onAgent(linked, e.currentTarget, { description: C.text(c.description, lang()) }),
    { id: `sdc-agent-${c.id}`, "aria-label": t("studio.server.use.aria", { name: c.name }) });
  else {
    const direct = !ctx.agent && !C.needsToken(c);
    const label = t(added ? "studio.lib.edit" : ctx.agent && (linked || !C.needsToken(c)) ? "studio.lib.choose" : "studio.lib.connect");
    action = button("btn-outline btn-small sdc-go", null, label, direct ? (e) => quickConnect(c, ctx, e.currentTarget, repaint) : open,
      { id: `sdc-go-${c.id}`, "aria-label": `${label} · ${c.name}`, "aria-haspopup": direct ? null : "dialog" });
  }
  return h("li", { class: `sd-card sdc-card${soon ? " is-soon" : ""}`, "data-connector": c.id },
    h("div", { class: "sd-card-top" }, connectorMark(c, "sdc-mono"),
      h("div", { class: "sd-card-text" }, h("h4", { class: "sd-card-name" }, name), h("p", { class: "sdc-pub", text: C.categoryLabel(catalogue, c.category, lang()) }))),
    h("p", { class: "sd-card-desc sdc-desc", text: C.text(c.description, lang()) }),
    h("div", { class: "sd-card-foot sdc-foot" }, stateLabel || badges(c), action));
}

/** A direct, anonymous connection still needs a usable listing. Failures stay visible on the card. */
function quickConnect(c, ctx, btn, repaint) {
  return ctx.busy(btn, async () => {
    const card = btn.closest(".sdc-card");
    card.querySelector(".sdc-msg")?.remove();
    try {
      const live = await liveListing(c, { force: true });
      if (!live.tools.some((x) => x.supported)) {
        card.append(h("p", { class: "sd-check-line sdc-msg is-bad", role: "alert", text: t("studio.lib.sheet.no_tools") }));
        return;
      }
      const focus = document.activeElement === btn || document.activeElement === document.body;
      const saved = await L.saveServer({ ...C.serverFor(c, D.newId("srv")), tools: live.tools }, null, null);
      ctx.note(t("studio.lib.connected.note", { name: saved.label }), "ok");
      repaint();
      if (focus) (document.getElementById(`sdc-agent-${c.id}`) || document.getElementById(`sdc-open-${c.id}`))?.focus();
    } catch (e) {
      card.append(h("p", { class: "sd-check-line sdc-msg is-bad", role: "alert", text: ctx.errText(e) }));
    }
  });
}

const link = (url, label) => {
  const href = C.safeLink(url);
  // a new tab, with no way back to this page (noopener) and no referrer: the catalogue's links are official pages
  return href && h("a", { class: "sdc-link", href, target: "_blank", rel: "noopener noreferrer" }, h("span", { text: label }), h("span", { class: "sr-only", text: ` ${t("studio.lib.sheet.token.newtab")}` }), icon("expand", "sdc-ext"));
};

/** The detail sheet of one connector: what it can do (the live tool list), what it is allowed, the token if one is
 *  asked, what leaves Bird, and « Connecter » (or « Ajouter à l'agent » with the tools chosen). */
function sheet(c, ctx, trigger, repaint) {
  const agent = ctx.agent || null;
  const soon = C.isSoon(c);
  let linked = C.connectedAs(L.lib.data.servers, c);
  const sid = linked?.id || D.newId("srv");
  let tools = linked ? linked.tools || [] : null;
  let source = linked ? "saved" : "live";
  const current = agent?.mcp.find((m) => m.server === sid);
  const marks = badges(c, tools);
  let picked = null; // agent only: the names checked
  const room = agent ? C.roomFor(agent, sid) : D.LIMITS.mcpTools;
  const host = C.hostOf(c.url);

  const toolsBox = h("div", { class: "sdc-tools", id: "sdc-tools" });
  const perms = h("p", { class: "sdc-perm", id: "sdc-perm" });
  const cost = h("p", { class: "sd-hint sdc-cost num", id: "sdc-cost", role: agent ? "status" : null });
  const msg = h("p", { class: "sd-check-line sdc-msg", id: "sdc-msg", role: "status" });
  const token = h("input", { id: "sdc-token", class: "sd-input sd-mono", type: "password", autocomplete: "off", maxlength: "4096", spellcheck: "false", "aria-describedby": "sdc-token-hint sdc-msg" });
  const go = button("btn-primary sd-btn sdc-main", "check", "", () => connect(), { id: "sdc-connect" });
  const say = (kind, text) => {
    msg.className = `sd-check-line sdc-msg${kind ? ` is-${kind}` : ""}`;
    msg.replaceChildren(...(text ? [icon(kind === "ok" ? "check" : kind === "bad" ? "alert" : "info"), h("span", { text })] : []));
  };
  const goLabel = () => {
    const label = go.querySelector(".btn-label");
    const refresh = !linked && (C.needsToken(c) || !!token.value.trim());
    const n = picked?.size || 0;
    label.textContent = !agent || refresh ? t("studio.lib.connect") : current ? t("studio.lib.edit") : tn("studio.lib.sheet.add_to_agent", n);
    go.disabled = toolsBox.hasAttribute("aria-busy") || (!refresh && (!tools?.some((x) => x.supported) || (agent && !n))) || !room;
  };
  const paintCost = () => {
    if (!tools || !tools.length) return void (cost.textContent = "");
    if (agent) {
      const n = picked?.size || 0;
      cost.textContent = !room ? t("studio.lib.sheet.room", { max: D.LIMITS.mcpTools }) : n ? tn("studio.lib.sheet.cost", n, { tokens: num(C.tokensFor(tools, [...picked])) }) : t("studio.lib.sheet.cost.none");
      cost.classList.toggle("sdc-near", !room || n >= room);
      return;
    }
    const names = C.defaultPicks(tools);
    cost.textContent = names.length ? tn("studio.lib.sheet.cost.agent", names.length, { tokens: num(C.tokensFor(tools, names)) }) : t("studio.lib.sheet.cost.agent.none");
  };
  const paintPerms = () => {
    permsPart.hidden = !soon && !(tools && tools.length);
    if (soon) return void (perms.textContent = t("studio.lib.perm.soon", { publisher: c.publisher }));
    if (!tools) return void (perms.textContent = "");
    const p = C.permissionsOf(tools);
    const said = p.kind === "all_read" ? tn("studio.lib.perm.all_read", p.total) : p.kind === "mixed" ? tn("studio.lib.perm.mixed", p.write, { read: num(p.read) }) : p.kind === "no_read" ? t("studio.lib.perm.no_read") : "";
    perms.replaceChildren(...(said ? [h("span", { text: said }), " ", h("span", { class: "sdc-perm-src", text: t("studio.lib.perm.source") })] : []));
  };
  const toolBadge = (x) => h("span", { class: `sd-badge${D.toolState(x) === "readonly" ? "" : " is-write"}`, text: t(`studio.server.${D.toolState(x)}`) });
  const toolRow = (x) => {
    const words = [h("span", { class: "sd-check-name" }, x.title || x.name, toolBadge(x)), x.description && h("span", { class: "sd-check-desc sdc-tool-desc", text: x.description }),
      D.toolState(x) === "suspicious" && h("span", { class: "sd-check-desc sd-tool-warn", text: t("studio.server.suspicious.hint") })];
    if (!agent) return h("li", null, ...words);
    const id = `sdc-t-${x.name}`.replace(/[^\w-]/g, "_");
    const chk = h("input", { type: "checkbox", id, checked: picked.has(x.name), "data-tool": x.name, disabled: !x.supported || (!picked.has(x.name) && picked.size >= room) });
    if (!x.supported) chk.dataset.unsupported = "1";
    chk.addEventListener("change", () => {
      if (chk.checked) picked.add(x.name);
      else picked.delete(x.name);
      for (const other of toolsBox.querySelectorAll("input[type=checkbox]")) if (!other.checked) other.disabled = other.dataset.unsupported === "1" || picked.size >= room;
      paintCost();
      goLabel();
    });
    return h("li", null, h("label", { class: "sd-check", for: id }, chk, h("span", { class: "sd-check-text" }, ...words)));
  };
  const paintTools = (stateName = "ok", err = null) => {
    toolsBox.removeAttribute("aria-busy");
    if (stateName === "loading") {
      toolsBox.setAttribute("aria-busy", "true");
      toolsBox.replaceChildren(h("p", { class: "sd-hint", role: "status", text: t("studio.lib.sheet.listing") }),
        h("div", { class: "sd-skeleton sdc-tools-ghost", "aria-hidden": "true" }, h("span", { class: "sd-ghost-line" }), h("span", { class: "sd-ghost-line is-short" }), h("span", { class: "sd-ghost-line" })));
    } else if (stateName === "error") {
      const retry = button("btn-outline btn-small", "retry", t("studio.lib.retry"), () => ctx.busy(retry, list(true)), { id: "sdc-list-retry" });
      toolsBox.replaceChildren(h("div", { class: "sd-banner is-bad", role: "alert" }, icon("alert"), h("span", { text: `${t("studio.lib.sheet.list_failed")} ${ctx.errText(err)}` }), retry));
    } else if (!tools) {
      toolsBox.replaceChildren(h("p", { class: "sd-hint", text: t("studio.lib.sheet.after_token") }));
    } else if (!tools.some((x) => x.supported)) {
      toolsBox.replaceChildren(h("p", { class: "sd-hint", role: "alert", text: t("studio.lib.sheet.no_tools") }),
        ...(!linked && !C.needsToken(c) ? [button("btn-outline btn-small", "retry", t("studio.lib.retry"), () => list(true))] : []));
    } else {
      if (agent && !picked) picked = new Set(current?.tools?.filter((n) => tools.some((x) => x.name === n && x.supported)) || C.defaultPicks(tools, room));
      toolsBox.replaceChildren(...[
        agent && h("p", { class: "sd-hint", text: t("studio.lib.sheet.pick.hint", { max: D.LIMITS.mcpTools }) }),
        h("ul", { class: `sd-tools${agent ? "" : " sd-tools-read"} sdc-toollist`, "aria-label": t(agent ? "studio.lib.sheet.pick" : "studio.lib.sheet.can") }, tools.map(toolRow)),
        h("p", { class: "sd-hint sdc-src" }, h("span", { text: t(source === "saved" ? "studio.lib.sheet.saved" : "studio.lib.sheet.live") }), linked && !agent && testBtn)].filter(Boolean));
    }
    marks.replaceChildren(...C.badgesOf(c, tools).map(badge));
    paintPerms();
    paintCost();
    goLabel();
  };
  // a connected connector: a real handshake and listing with the saved token, said in plain words
  const testBtn = button("btn-quiet btn-small sdc-test", "retry", t("studio.lib.sheet.test"), () => ctx.busy(testBtn, async () => {
    say("", t("studio.server.test.running", { name: c.name }));
    try {
      const got = await L.testServer(linked);
      linked = got.server;
      tools = got.tools;
      source = "live";
      // A test can use a saved token. Only liveListing() populates the anonymous cache.
      listings.delete(c.url);
      paintTools();
      say("ok", `${tn("studio.server.test.ok", tools.length, { time: D.testTime(got.ms, locale()) })}${got.changed ? ` ${t("studio.server.test.changed")}` : ""}`);
      testBtn.focus();
    } catch (e) {
      say("bad", `${t("studio.server.test.fail")} ${ctx.errText(e)}`);
    }
  }), { id: "sdc-test" });
  async function list(force = false) {
    paintTools("loading");
    try {
      const live = await liveListing(c, { force });
      tools = live.tools;
      source = "live";
      paintTools();
      if (force && dlg.open) (toolsBox.querySelector("input:not(:disabled),button") || go).focus();
    } catch (e) {
      tools = null;
      paintTools("error", e);
    }
  }

  async function connect() {
    if (go.disabled || !dlg.open) return;
    const typed = token.value.trim() || null;
    if (C.needsToken(c) && !typed && !linked) {
      token.setAttribute("aria-invalid", "true");
      say("bad", t("studio.lib.sheet.token.missing"));
      return void token.focus();
    }
    await ctx.busy(go, async () => {
      try {
        say("", t("studio.lib.connecting", { name: c.name }));
        let server = linked;
        if (!server || typed) {
          const rec = linked ? { ...linked, auth: { ...linked.auth, kind: C.needsToken(c) ? c.auth.kind : "bearer" } } : C.serverFor(c, sid, !!typed);
          if (typed) {
            // with a token the listing is the account's own: read again through Bird's server, the token sealed there
            const got = await L.connect(rec, typed);
            if (!dlg.open || token.value.trim() !== typed) return;
            if (!got.tools?.some((x) => x.supported)) return say("bad", t("studio.lib.sheet.no_tools"));
            server = await L.saveServer({ ...rec, tools: got.tools }, typed, got.sealed || null);
            tools = got.tools;
            source = "live";
          } else server = await L.saveServer({ ...rec, tools }, null, null);
          token.value = ""; // the token leaves the page: sealed on the server, never shown again
          linked = server;
          if (!dlg.open) return repaint?.();
          if (agent && typed) {
            // a listing the person has not seen yet: it is shown with its read-only tools checked, then added
            const kept = picked ? [...picked].filter((n) => tools.some((x) => x.name === n && x.supported)) : [];
            picked = new Set(kept.length ? kept : C.defaultPicks(tools, room));
            tokenBox.hidden = true;
            paintTools();
            say("ok", t("studio.server.connected", { name: server.label, n: tools.length }));
            return void toolsBox.querySelector("input:not(:disabled)")?.focus();
          }
        }
        if (agent) {
          const names = [...picked].filter((n) => tools.some((x) => x.name === n && x.supported)).slice(0, room);
          agent.mcp = agent.mcp.filter((m) => m.server !== server.id);
          if (names.length) agent.mcp.push({ server: server.id, tools: names });
          dlg.returnFocus = null;
          dlg.close(); // this sheet first, then the page: it redraws the agent's servers and places the focus there
          ctx.onChange?.(server);
        } else {
          ctx.note(t("studio.lib.connected.note", { name: server.label }), "ok");
          repaint?.();
          dlg.returnFocus = document.getElementById(`sdc-open-${c.id}`);
          dlg.close();
        }
      } catch (e) {
        if (!dlg.open) return;
        if (tokenBox && ["unauthorized", "token_required", "token_lost"].includes(e?.code)) {
          tokenField.hidden = false;
          token.setAttribute("aria-invalid", "true");
          say("bad", typed ? t("studio.lib.sheet.token.refused") : t("studio.lib.sheet.token.missing"));
          token.focus();
        } else say("bad", ctx.errText(e));
      }
    });
    return undefined;
  }

  const asks = C.needsToken(c) || C.optionalToken(c);
  const tokenField = h("div", { class: "sd-field sdc-token", hidden: !C.needsToken(c) || (!!linked && D.tokenSaved(linked)) },
    h("label", { for: "sdc-token", class: "sd-label", text: t(C.optionalToken(c) ? "studio.lib.sheet.token.optional" : "studio.lib.sheet.token") }), token,
    h("p", { class: "sd-hint", id: "sdc-token-hint" }, asks && h("span", { text: `${C.text(c.auth.token_note, lang())} ` }), asks && link(c.auth.token_url, t("studio.lib.sheet.token.get"))),
    h("p", { class: "sd-hint", text: t("studio.server.token.hint") }));
  token.addEventListener("input", () => (token.removeAttribute("aria-invalid"), say("", ""), goLabel()));
  token.addEventListener("keydown", (e) => e.key === "Enter" && !e.isComposing && (e.preventDefault(), connect()));
  const addToken = C.optionalToken(c) && !linked && button("btn-quiet btn-small sdc-add-token", "plus", t("studio.lib.sheet.token.add"), () => {
    tokenField.hidden = false;
    addToken.setAttribute("aria-expanded", "true");
    addToken.hidden = true;
    token.focus();
  }, { id: "sdc-token-add", "aria-expanded": "false", "aria-controls": "sdc-token" });

  const tokenBox = !soon && !(linked && !agent) && asks ? h("div", { class: "sdc-token-box" }, addToken, tokenField) : null;
  const part = (title, ...kids) => h("section", { class: "sdc-part" }, h("h3", { class: "sdc-part-title", text: title }), ...kids);
  const permsPart = part(t("studio.lib.sheet.perms"), perms);
  const about = h("dl", { class: "sdc-about" },
    h("dt", { text: t("studio.lib.sheet.address") }), h("dd", { class: "sd-mono", text: c.url }),
    h("dt", { text: t("studio.lib.sheet.registry") }), h("dd", { class: c.registry ? "sd-mono" : "", text: c.registry || t("studio.lib.sheet.registry.none") }),
    h("dt", { text: t("studio.lib.verified", { date: C.verifiedDate(c, lang()) }) }), h("dd", null, C.text(c.verified.what, lang()), c.verified.server ? ` (${c.verified.server})` : ""),
    c.docs_url && h("dt", { text: t("studio.lib.sheet.docs") }), c.docs_url && h("dd", null, link(c.docs_url, C.hostOf(c.docs_url))));
  const close = button("btn-quiet sd-btn", null, t(soon || (linked && !agent) ? "studio.lib.sheet.close" : "studio.cancel"), () => dlg.close(), { id: "sdc-close" });
  const manage = linked && !agent && ctx.onMine && button("btn-outline sd-btn", null, t("studio.lib.sheet.manage"), () => ((dlg.returnFocus = null), dlg.close(), ctx.onMine(linked)), { id: "sdc-manage" });
  const useIt = linked && !agent && ctx.onAgent && button("btn-primary sd-btn sdc-main", "spark", t("studio.server.use"), () => {
    const back = document.getElementById(`sdc-agent-${c.id}`) || document.getElementById(`sdc-open-${c.id}`);
    dlg.returnFocus = back;
    dlg.close();
    ctx.onAgent(linked, back, { description: C.text(c.description, lang()) });
  }, { id: "sdc-use" });
  const chat = soon && button("btn-primary sd-btn sdc-main", null, t("studio.lib.sheet.chat"), () => ctx.busy(chat, async () => {
    try {
      const { openConnectorCatalog } = await import("./connectors.js");
      if (dlg.open) await openConnectorCatalog(chat, c.url);
    } catch {
      say("bad", t("studio.err.generic"));
    }
  }), { id: "sdc-chat", "aria-haspopup": "dialog" });
  const done = linked && !agent;
  const dlg = ctx.dialog(c.name, trigger,
    h("div", { class: "sdc-sheet-head" }, connectorMark(c, "sdc-mono sdc-large"),
      h("div", { class: "sdc-sheet-id" }, h("p", { class: "sdc-pub", text: `${t("studio.lib.by", { publisher: c.publisher })} · ${C.categoryLabel(catalogue, c.category, lang())}` }),
        h("p", { class: "sdc-sheet-desc", text: C.text(c.description, lang()) }), marks,
        done && h("p", { class: "sdc-state" }, icon("check"), h("span", { text: t("studio.lib.connected") })))),
    c.example && h("div", { class: "sdc-example" }, h("strong", { text: t("studio.lib.example") }), h("span", { text: C.text(c.example, lang()) })),
    tokenBox,
    permsPart,
    !soon && part(t(agent ? "studio.lib.sheet.pick" : "studio.lib.sheet.can"), toolsBox, cost),
    !soon && part(t("studio.lib.sheet.privacy"),
      h("p", { class: "sdc-privacy", text: t("studio.lib.privacy.sends", { publisher: c.publisher, sends: C.text(c.sends, lang()) }) }),
      h("p", { class: "sdc-privacy", text: `${t("studio.lib.privacy.how", { host })}${C.needsToken(c) ? ` ${t("studio.lib.privacy.token", { host })}` : ""}` })),
    h("details", { class: "sdc-more" }, h("summary", { text: t("studio.lib.sheet.about") }), about),
    h("div", { class: "sdc-actions" }, msg, close, manage, soon ? chat : done ? useIt : go));
  dlg.addEventListener("close", () => { token.value = ""; });
  dlg.classList.add("sd-dialog-wide", "sdc-sheet");
  dlg.querySelector(".modal-body").classList.add("sdc-body");
  // its own title id: the sheet can open over the library's dialog (from an agent), which has the shared one
  dlg.querySelector("h2").id = "sdc-sheet-title";
  dlg.setAttribute("aria-labelledby", "sdc-sheet-title");
  dlg.dataset.connector = c.id;
  goLabel();
  if (tools || soon || C.needsToken(c)) paintTools();
  else list();
  // the sheet opens at its top (the actions stay in view at its foot): the focus does not scroll it
  const initial = soon ? chat : done ? useIt : C.needsToken(c) && !linked ? token : null;
  (initial || dlg.querySelector(".modal-head button")).focus({ preventScroll: true });
  dlg.scrollTop = 0;
  return dlg;
}
