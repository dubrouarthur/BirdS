// The connector library of Bird AI Studio (docs/STUDIO.md « Bibliothèque de connecteurs »): a reviewed catalogue of
// remote MCP servers, browsed in the « Serveurs MCP » tab or from an agent, connected in a click or two. Loaded on
// first need (studio.js import()), never with the chat. A connector is a suggested address and nothing more: the
// tool list is read live through Bird's server (/api/studio/mcp/connect, the pasted-URL route: egress guard, sealed
// token, rate limit), the saved server is an ordinary one, and the server's own annotations gate every call.
// Everything from the catalogue or from a server is shown with textContent.

import { tile, styled as tileStyled } from "./connector-tile.js";
import { button, h, icon, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import * as C from "./studio-connectors-data.js";
import { CONNECTOR_STRINGS } from "./studio-connectors-i18n.js";
import * as D from "./studio-data.js";
import * as L from "./studio-lib.js";

for (const [l, strings] of Object.entries(CONNECTOR_STRINGS)) Object.assign(STRINGS[l], strings);

/** The library's own style sheet and the tiles', versioned like this module: with it, never with the chat or the
 *  Studio's page. */
export const styled = Promise.all([new Promise((done) => {
  const href = new URL("./studio-connectors.css", import.meta.url).href;
  if (document.querySelector(`link[href="${href}"]`)) return done();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  link.onload = link.onerror = () => done();
  document.head.append(link);
}), tileStyled()]);

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const tn = (key, n, vars = {}) => t(new Intl.PluralRules(locale()).select(Math.abs(Number(n) || 0)) === "one" ? `${key}.one` : key, { n, ...vars });
const num = (n) => Number(n).toLocaleString(locale());

// what the person was looking at: kept while the page lives (a redraw of the tab, a sheet closed)
const ui = { query: "", category: "", status: "all", sort: "recommended", limit: C.PAGE };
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
  listings.set(c.url, out);
  return out;
}

const badge = (code) => h("li", { class: `sd-badge sdc-badge is-${code}`, text: t(`studio.lib.badge.${code}`) });
const badges = (c) => h("ul", { class: "sdc-badges" }, C.badgesOf(c).map(badge));

/** Arrow keys move along a row of toggle buttons (categories, status): one tab stop for the row, the pressed one. */
function roving(row) {
  const items = () => [...row.querySelectorAll("button")];
  const settle = () => {
    const all = items();
    const on = all.find((b) => b.getAttribute("aria-pressed") === "true") || all[0];
    for (const b of all) b.tabIndex = b === on ? 0 : -1;
  };
  row.addEventListener("keydown", (e) => {
    const all = items();
    const i = all.indexOf(document.activeElement);
    if (i < 0) return;
    const rtl = getComputedStyle(row).direction === "rtl";
    const next = { ArrowRight: rtl ? i - 1 : i + 1, ArrowLeft: rtl ? i + 1 : i - 1, Home: 0, End: all.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    const to = all[(next + all.length) % all.length];
    for (const b of all) b.tabIndex = b === to ? 0 : -1;
    to.focus();
    to.scrollIntoView({ block: "nearest", inline: "nearest" });
  });
  return settle;
}

/** The library: search, availability, sort, categories with their counts, « À la une », cards drawn a page at a
 *  time. ``ctx``: {agent?, busy, note, errText, dialog, onChange(focusSel)?, onMine()?} from the page (studio.js).
 *  With an agent, connecting also picks the tools enabled on it. */
export function libraryView(ctx) {
  const root = h("div", { class: "sdc", id: "sdc-root" });
  const status = h("p", { class: "sr-only", role: "status", id: "sdc-status" });
  const grid = h("ul", { class: "sd-grid sdc-grid", id: "sdc-grid", "aria-labelledby": "sdc-grid-title" });
  const gridTitle = h("h3", { class: "sdc-section-title", id: "sdc-grid-title" });
  const gridCount = h("span", { class: "sdc-section-count num", id: "sdc-grid-count" });
  const featured = h("section", { class: "sdc-featured", "aria-labelledby": "sdc-featured-title" });
  const cats = h("div", { class: "sdc-cats", role: "group", "aria-label": t("studio.lib.cats") });
  const statuses = h("div", { class: "sdc-status", role: "group", "aria-label": t("studio.lib.status") });
  const search = h("input", { id: "sdc-search", class: "sd-input sdc-search", type: "search", placeholder: t("studio.lib.search"), "aria-label": t("studio.lib.search"), autocomplete: "off", spellcheck: "false", maxlength: "60" });
  search.value = ui.query;
  const sort = h("select", { id: "sdc-sort", class: "sd-input sdc-sort-select" },
    C.SORTS.map((code) => h("option", { value: code, text: t(`studio.lib.sort.${code}`) })));
  sort.value = ui.sort;
  const more = h("div", { class: "sdc-more", id: "sdc-more" });
  const foot = h("div", { class: "sdc-foot-notes" });
  const settleCats = roving(cats);
  const settleStatus = roving(statuses);
  const count = (n) => h("span", { class: "sdc-count num", "aria-hidden": "true", text: num(n) });

  const opts = () => ({ query: ui.query, category: ui.category, status: ui.status, lang: lang() });
  const paintFilters = () => {
    const f = C.facets(catalogue, opts());
    const chip = (id, label, n) => h("button", { class: "sdc-cat", type: "button", "aria-pressed": String(ui.category === id), "data-cat": id || "all",
      "aria-label": t("studio.lib.cat.aria", { label, count: tn("studio.lib.count", n) }),
      onclick: () => ((ui.category = id), changed()) }, h("span", { text: label }), count(n));
    // a chosen category stays offered even when the search empties it: the person can always step back
    const shown = C.categoriesOf(catalogue).filter((c) => f.categories[c.id] || c.id === ui.category);
    cats.replaceChildren(chip("", t("studio.lib.cat.all"), f.all), ...shown.map((c) => chip(c.id, C.text(c, lang()), f.categories[c.id] || 0)));
    settleCats();
    statuses.replaceChildren(...C.STATUSES.map((code) => h("button", { class: "sdc-pill sdc-stat", type: "button", "aria-pressed": String(ui.status === code), "data-status": code,
      "aria-label": t("studio.lib.cat.aria", { label: t(`studio.lib.status.${code}`), count: tn("studio.lib.count", f.status[code]) }),
      onclick: () => ((ui.status = code), changed()) }, h("span", { text: t(`studio.lib.status.${code}`) }), count(f.status[code]))));
    settleStatus();
  };
  const paintFeatured = () => {
    const list = C.atRest(ui) ? C.featuredOf(catalogue) : [];
    featured.hidden = !list.length;
    if (!list.length) return void featured.replaceChildren();
    featured.replaceChildren(h("h3", { class: "sdc-section-title", id: "sdc-featured-title", text: t("studio.lib.featured") }),
      h("ul", { class: "sdc-feat-list" }, list.map((c) => h("li", { class: `sdc-feat${C.isSoon(c) ? " is-soon" : ""}`, "data-connector": c.id },
        h("button", { class: "sdc-feat-btn", type: "button", id: `sdc-feat-${c.id}`, "aria-label": t("studio.lib.details.aria", { name: c.name }),
          onclick: (e) => sheet(c, ctx, e.currentTarget, () => paintGrid()) },
          tile(c, { size: "m" }),
          h("span", { class: "sdc-feat-text" }, h("span", { class: "sdc-feat-name", text: c.name }),
            h("span", { class: "sdc-feat-sub", text: C.isSoon(c) ? t("studio.lib.badge.soon") : t(`studio.lib.badge.${C.badgesOf(c)[0]}`) })))))));
  };
  // the cards: the first page, then « Voir plus » adds the next one (focus on the first card it brought)
  let listed = [];
  const paintMore = (rest) => {
    const shown = Math.min(listed.length, ui.limit);
    more.replaceChildren(...(listed.length > C.PAGE || rest ? [h("p", { class: "sd-hint sdc-shown num", text: tn("studio.lib.shown", listed.length, { shown: num(shown) }) })] : []),
      ...(rest ? [button("btn-outline sdc-more-btn", null, tn("studio.lib.more", Math.min(rest, C.PAGE)), () => {
        const from = ui.limit;
        ui.limit += C.PAGE;
        const page = C.pageOf(listed, ui.limit);
        grid.append(...page.shown.slice(from).map((c) => card(c, ctx, () => paintGrid())));
        paintMore(page.rest);
        status.textContent = tn("studio.lib.more.done", page.shown.length);
        grid.children[from]?.querySelector(".sd-card-link")?.focus();
      }, { id: "sdc-more-btn" })] : []));
  };
  const paintGrid = (announce = false) => {
    listed = C.sortConnectors(C.filterConnectors(catalogue, opts()), ui.sort, lang());
    gridTitle.textContent = C.atRest(ui) ? t("studio.lib.all") : t("studio.lib.results");
    gridCount.textContent = num(listed.length);
    if (!listed.length) {
      const reset = button("btn-outline btn-small", null, t("studio.lib.none.reset"), () => {
        Object.assign(ui, { query: "", category: "", status: "all", limit: C.PAGE });
        search.value = "";
        changed();
        search.focus();
      }, { id: "sdc-reset" });
      grid.replaceChildren(h("li", { class: "sdc-none" }, h("p", { text: t("studio.lib.none") }), reset));
      more.replaceChildren();
    } else {
      const page = C.pageOf(listed, ui.limit);
      grid.replaceChildren(...page.shown.map((c) => card(c, ctx, () => paintGrid())));
      paintMore(page.rest);
    }
    if (announce) status.textContent = listed.length ? tn("studio.lib.count", listed.length) : t("studio.lib.none");
  };
  // a filter changed: back to the first page, counts and cards again, said once
  const changed = (announce = true) => {
    // the row is drawn again (its counts changed): the focus stays on the button that was pressed, at its place
    const was = document.activeElement;
    const keep = was?.dataset?.cat ? `[data-cat="${CSS.escape(was.dataset.cat)}"]` : was?.dataset?.status ? `[data-status="${CSS.escape(was.dataset.status)}"]` : "";
    const left = cats.scrollLeft;
    ui.limit = C.PAGE;
    paintFilters();
    paintFeatured();
    paintGrid(announce);
    cats.scrollLeft = left;
    if (keep) root.querySelector(keep)?.focus({ preventScroll: true });
  };
  let timer = 0;
  search.addEventListener("input", () => {
    ui.query = search.value;
    clearTimeout(timer);
    timer = setTimeout(() => changed(), 120);
  });
  search.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !search.value) return;
    e.stopPropagation(); // Escape empties the field first; a second one leaves
    e.preventDefault();
    search.value = ui.query = "";
    changed();
  });
  sort.addEventListener("change", () => {
    ui.sort = C.SORTS.includes(sort.value) ? sort.value : "recommended";
    changed();
  });

  const ready = () => {
    if (!catalogue?.enabled || !catalogue.connectors.length) return failed({ code: "catalogue_unavailable" });
    if (ui.category && !catalogue.categories.some((c) => c.id === ui.category)) ui.category = "";
    paintFilters();
    paintFeatured();
    paintGrid();
    // the logos' credits name the sources the catalogue uses, each with its licence
    const credited = C.logoSources(catalogue).map((src) => t(`studio.lib.credit.${src}`));
    foot.replaceChildren(h("p", { class: "sd-hint sdc-reviewed", text: t("studio.lib.reviewed", { date: C.verifiedDate({ verified: { date: catalogue.reviewed } }, lang()) }) }),
      ...(credited.length ? [h("p", { class: "sd-hint sdc-credits", text: t("studio.lib.credits", { list: new Intl.ListFormat(locale(), { type: "conjunction" }).format(credited) }) })] : []));
    root.removeAttribute("aria-busy");
    root.replaceChildren(h("p", { class: "sdc-lead", text: t("studio.lib.lead") }),
      h("div", { class: "sdc-filters" },
        h("div", { class: "sdc-bar" }, h("span", { class: "sdc-search-wrap" }, icon("search"), search),
          h("label", { class: "sdc-sort", for: "sdc-sort" }, h("span", { class: "sdc-sort-label", text: t("studio.lib.sort") }), sort)),
        statuses, cats),
      status, featured,
      h("section", { class: "sdc-all", "aria-labelledby": "sdc-grid-title" }, h("div", { class: "sdc-section-head" }, gridTitle, gridCount), grid, more),
      foot);
    return undefined;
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
  const soon = C.isSoon(c);
  const open = (e) => sheet(c, ctx, e.currentTarget, repaint);
  const name = h("button", { class: "sd-card-link", type: "button", id: `sdc-open-${c.id}`, onclick: open, "aria-label": t("studio.lib.details.aria", { name: c.name }), text: c.name });
  let action;
  if (soon) action = null;
  // connected: the next step is one tap away (a new agent around it, or one of the person's)
  else if (linked && !ctx.agent) action = ctx.onAgent
    ? button("btn-outline btn-small sdc-next", "spark", t("studio.server.use"), (e) => ctx.onAgent(linked, e.currentTarget, { description: C.text(c.description, lang()) }),
      { id: `sdc-agent-${c.id}`, "aria-label": t("studio.server.use.aria", { name: c.name }) })
    : h("span", { class: "sdc-state" }, icon("check"), h("span", { text: t("studio.lib.connected") }));
  else {
    // one click when nothing is asked (no token, no tools to choose): otherwise the sheet, where it is asked
    const direct = !ctx.agent && !C.needsToken(c);
    action = button("btn-outline btn-small sdc-go", null, t("studio.lib.connect"), (e) => (direct ? quickConnect(c, ctx, e.currentTarget, repaint) : sheet(c, ctx, name, repaint)),
      { id: `sdc-go-${c.id}`, "aria-label": t("studio.lib.connect.aria", { name: c.name }) });
  }
  return h("li", { class: `sd-card sdc-card${soon ? " is-soon" : ""}`, "data-connector": c.id },
    h("div", { class: "sd-card-top" }, tile(c, { size: "m" }),
      h("div", { class: "sd-card-text" }, h("h4", { class: "sd-card-name" }, name), h("p", { class: "sdc-pub", text: t("studio.lib.by", { publisher: c.publisher }) }))),
    h("div", { class: "sdc-body" }, h("p", { class: "sd-card-desc sdc-desc", text: C.text(c.description, lang()) }), badges(c)),
    h("div", { class: "sd-card-foot sdc-foot" },
      linked && !ctx.agent && ctx.onAgent ? h("p", { class: "sdc-state" }, icon("check"), h("span", { text: t("studio.lib.connected") })) : h("p", { class: "sd-card-meta num", text: t(C.verifiedKey(c), { date: C.verifiedDate(c, lang()) }) }), action));
}

/** « Connecter » on a card that asks nothing: the tools are listed through Bird's server, the server is saved. */
function quickConnect(c, ctx, btn, repaint) {
  return ctx.busy(btn, async () => {
    try {
      const live = await liveListing(c, { force: true });
      const saved = await L.saveServer({ ...C.serverFor(c, D.newId("srv")), tools: live.tools }, null, null);
      ctx.note(t("studio.lib.connected.note", { name: saved.label }), "ok");
      repaint();
      (document.getElementById(`sdc-agent-${c.id}`) || document.getElementById(`sdc-open-${c.id}`))?.focus();
    } catch (e) {
      ctx.note(`${c.name} : ${ctx.errText(e)}`, "error");
    }
  });
}

/** Where the logo comes from, in words: « Simple Icons · CC0-1.0 », « site de l'éditeur (x.com) », or the monogram. */
function logoLine(c) {
  const credit = C.logoCredit(c);
  if (!credit) return t("studio.lib.logo.none");
  const [source, extra] = credit;
  if (source === "site") return t("studio.lib.logo.site", { host: extra });
  const lic = extra === "trademark" ? t("studio.lib.logo.trademark") : extra;
  return [t(`studio.lib.logo.${source}`), lic].filter(Boolean).join(" · ");
}

const link = (url, label) => {
  const href = C.safeLink(url);
  // a new tab, with no way back to this page (noopener) and no referrer: the catalogue's links are official pages
  return href && h("a", { class: "sdc-link", href, target: "_blank", rel: "noopener noreferrer" }, h("span", { text: label }), h("span", { class: "sr-only", text: ` ${t("studio.lib.sheet.token.newtab")}` }), h("span", { class: "sdc-ext", "aria-hidden": "true", text: "↗" }));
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
  let sealed = null;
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
    go.disabled = false;
    // nothing listed yet (a token is asked first): « Connecter », then the tools are chosen
    if (!agent || !tools) return void (label.textContent = t("studio.lib.connect"));
    const n = picked ? picked.size : 0;
    label.textContent = tn("studio.lib.sheet.add_to_agent", n);
    go.disabled = !!tools && n === 0;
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
    if (soon) return void (perms.textContent = t(C.soonReason(c) === "oauth" ? "studio.lib.perm.soon" : `studio.lib.perm.soon.${C.soonReason(c)}`, { publisher: c.publisher }));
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
    } else if (!tools.length) {
      toolsBox.replaceChildren(h("p", { class: "sd-hint", text: t("studio.lib.sheet.no_tools") }));
    } else {
      if (agent && !picked) picked = new Set(agent.mcp.find((m) => m.server === sid)?.tools?.filter((n) => tools.some((x) => x.name === n && x.supported)) || C.defaultPicks(tools, room));
      toolsBox.replaceChildren(...[
        agent && h("p", { class: "sd-hint", text: t("studio.lib.sheet.pick.hint", { max: D.LIMITS.mcpTools }) }),
        h("ul", { class: `sd-tools${agent ? "" : " sd-tools-read"} sdc-toollist`, "aria-label": t(agent ? "studio.lib.sheet.pick" : "studio.lib.sheet.can") }, tools.map(toolRow)),
        h("p", { class: "sd-hint sdc-src" }, h("span", { text: t(source === "saved" ? "studio.lib.sheet.saved" : "studio.lib.sheet.live") }), linked && !agent && testBtn)].filter(Boolean));
    }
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
      listings.set(c.url, { at: Date.now(), tools, info: {} });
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
    } catch (e) {
      tools = null;
      paintTools("error", e);
    }
  }

  async function connect() {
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
          const fresh = typed || !tools;
          if (fresh) {
            // with a token the listing is the account's own: read again through Bird's server, the token sealed there
            const got = await L.connect(rec, typed);
            tools = got.tools || [];
            sealed = got.sealed || null;
            source = "live";
          }
          server = await L.saveServer({ ...rec, tools }, typed, sealed);
          token.value = ""; // the token leaves the page: sealed on the server, never shown again
          linked = server;
          if (agent && fresh) {
            // a listing the person has not seen yet: it is shown with its read-only tools checked, then added
            const kept = picked ? [...picked].filter((n) => tools.some((x) => x.name === n && x.supported)) : [];
            picked = new Set(kept.length ? kept : C.defaultPicks(tools, room));
            tokenBox?.setAttribute("hidden", "");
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
        if (e?.code === "unauthorized" || e?.code === "token_required" || e?.code === "token_lost") {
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
  token.addEventListener("input", () => (token.removeAttribute("aria-invalid"), say("", "")));
  token.addEventListener("keydown", (e) => e.key === "Enter" && !e.isComposing && (e.preventDefault(), connect()));
  const addToken = C.optionalToken(c) && !linked && button("btn-quiet btn-small sdc-add-token", "plus", t("studio.lib.sheet.token.add"), () => {
    tokenField.hidden = false;
    addToken.hidden = true;
    token.focus();
  }, { id: "sdc-token-add", "aria-expanded": "false", "aria-controls": "sdc-token" });

  const tokenBox = !soon && !(linked && !agent) && asks ? h("div", { class: "sdc-token-box" }, addToken, tokenField) : null;
  const part = (title, ...kids) => h("section", { class: "sdc-part" }, h("h3", { class: "sdc-part-title", text: title }), ...kids);
  const permsPart = part(t("studio.lib.sheet.perms"), perms);
  const about = h("dl", { class: "sdc-about" },
    h("dt", { text: t("studio.lib.sheet.address") }), h("dd", { class: "sd-mono", text: c.url }),
    h("dt", { text: t("studio.lib.sheet.registry") }), h("dd", { class: c.registry ? "sd-mono" : "", text: c.registry || t("studio.lib.sheet.registry.none") }),
    h("dt", { text: t(C.verifiedKey(c), { date: C.verifiedDate(c, lang()) }) }), h("dd", null, C.text(c.verified.what, lang()), c.verified.server ? ` (${c.verified.server})` : ""),
    c.docs_url && h("dt", { text: t("studio.lib.sheet.docs") }), c.docs_url && h("dd", null, link(c.docs_url, C.hostOf(c.docs_url))),
    h("dt", { text: t("studio.lib.sheet.logo") }), h("dd", { text: logoLine(c) }));
  const close = button("btn-quiet sd-btn", null, t(soon || (linked && !agent) ? "studio.lib.sheet.close" : "studio.cancel"), () => dlg.close(), { id: "sdc-close" });
  const manage = linked && !agent && ctx.onMine && button("btn-outline sd-btn", null, t("studio.lib.sheet.manage"), () => ((dlg.returnFocus = null), dlg.close(), ctx.onMine(linked)), { id: "sdc-manage" });
  const useIt = linked && !agent && ctx.onAgent && button("btn-primary sd-btn sdc-main", "spark", t("studio.server.use"), () => {
    const back = document.getElementById(`sdc-agent-${c.id}`) || document.getElementById(`sdc-open-${c.id}`);
    dlg.returnFocus = back;
    dlg.close();
    ctx.onAgent(linked, back, { description: C.text(c.description, lang()) });
  }, { id: "sdc-use" });
  const done = linked && !agent;
  const dlg = ctx.dialog(c.name, trigger,
    h("div", { class: "sdc-sheet-head" }, tile(c, { size: "l" }),
      h("div", { class: "sdc-sheet-id" }, h("p", { class: "sdc-pub", text: `${t("studio.lib.by", { publisher: c.publisher })} · ${C.categoryLabel(catalogue, c.category, lang())}` }),
        h("p", { class: "sdc-sheet-desc", text: C.text(c.description, lang()) }), badges(c),
        done && h("p", { class: "sdc-state" }, icon("check"), h("span", { text: t("studio.lib.connected") })))),
    !soon && part(t(agent ? "studio.lib.sheet.pick" : "studio.lib.sheet.can"), toolsBox, cost),
    permsPart,
    tokenBox,
    !soon && part(t("studio.lib.sheet.privacy"),
      h("p", { class: "sdc-privacy", text: t("studio.lib.privacy.sends", { publisher: c.publisher, sends: C.text(c.sends, lang()) }) }),
      h("p", { class: "sdc-privacy", text: `${t("studio.lib.privacy.how", { host })}${C.needsToken(c) ? ` ${t("studio.lib.privacy.token", { host })}` : ""}` })),
    part(t("studio.lib.sheet.about"), about),
    msg,
    h("div", { class: "sdc-actions" }, close, manage, soon ? h("span", { class: "sd-badge sdc-badge is-soon", text: t("studio.lib.sheet.soon") }) : done ? useIt : go));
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
  (done && useIt ? useIt : soon || done ? close : C.needsToken(c) && !linked ? token : go).focus({ preventScroll: true });
  dlg.scrollTop = 0;
  return dlg;
}
