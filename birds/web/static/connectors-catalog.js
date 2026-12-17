// Loaded on demand. Personal brief sources are separate from signed MCP cards.
import { popular, rank } from "./connector-discovery.js";
import { connectorMark } from "./connector-marks.js";
import { button, copyText, h, icon, t } from "./core.js";
import { dialogShell } from "./conversation.js";
import { candidates, authKey } from "./connectors-data.js";
import { briefCatalog } from "./personal-connectors.js";

const fold = (s) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/[-’']/g, " ").trim();
const keyOf = (url) => {
  try {
    return new URL(url).href;
  } catch {
    return "";
  }
};

function services(catalog, saved) {
  const labels = new Map(catalog.categories.map((cat) => [cat.id, cat.label]));
  const known = new Set();
  const items = [];
  function add(raw, custom = false) {
    // Sanitize each card as in chat, without the four-card limit of a chat answer.
    const [c] = candidates({ candidates: [raw] });
    const key = c && keyOf(c.url);
    if (!key || known.has(key) || c.state === "refused") return;
    known.add(key);
    const category = labels.get(raw.category) || "";
    const uses = Array.isArray(raw.uses) ? raw.uses.filter((s) => typeof s === "string" && s.trim()) : [];
    const disabled = !custom && (raw.disabled || !c.token);
    if (disabled) c.state = "shown";
    const reason = disabled ? raw.reason || t("cn.catalog.disabled") : "";
    const search = fold([c.name, c.host, c.publisher, c.description, category, ...uses].join(" "));
    items.push({ c, key, custom, reason, category, id: raw.category, example: uses[0], search,
      pick: disabled || custom ? 0 : popular(c.url), group: [...labels.keys()].indexOf(raw.category) });
  }
  for (const raw of catalog.candidates) add(raw);
  for (const rec of saved.values()) add({ name: rec.label, url: rec.url, auth: rec.auth.kind, source: "address" }, true);
  return items;
}

export function openCatalog(trigger, { url, load, savedList, candidateEl, removeAsk, headers }) {
  const active = document.querySelector(".cn-catalog[open]");
  if (active) return active;
  const href = new URL("./connectors-catalog.css", import.meta.url).href;
  if (!document.querySelector(`link[href="${href}"]`))
    document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
  const title = t("cn.catalog.title");
  const dialog = dialogShell("cn-catalog", title);
  dialog.classList.add("cn-browser");
  dialog.returnTo = trigger;
  const close = button("btn-icon btn-quiet", "cross", t("cn.sheet.close"), () => dialog.close());
  const back = button("btn-quiet", "back", t("cn.catalog.back"), () => browse(), { hidden: true });
  const heading = h("h2", { text: title, tabindex: "-1" });
  const header = h("header", { class: "cn-top" }, back, heading, close);
  const main = h("div", { class: "cn-content" });
  dialog.append(header, main);
  document.body.append(dialog);
  dialog.showModal();
  heading.focus();

  const search = h("input", { type: "search", placeholder: t("cn.catalog.search"), "aria-label": t("cn.catalog.search"), autocomplete: "off" });
  const category = h("select", { "aria-label": t("cn.catalog.usage") });
  const all = button("", null, t("cn.catalog.all"), () => filter(false));
  const mine = button("", null, t("cn.catalog.mine"), () => filter(true));
  const count = h("span", { class: "cn-count muted", role: "status" });
  const controls = h("div", { class: "cn-controls" },
    h("label", { class: "cn-query" }, icon("search"), search), category,
    h("div", { class: "cn-filters" }, all, mine, count));
  const results = h("div", { class: "cn-results" });
  let items, saved, onlyMine = false, previous, scrollTop = 0, unavailable;
  let publishing = null;
  const personal = briefCatalog(dialog, main, () => {
    if (results.isConnected) render();
  });

  function filter(added) {
    onlyMine = added;
    render();
  }

  function access(item) {
    const rec = saved.get(item.key);
    const { c } = item;
    const auth = rec?.auth.kind || c.auth;
    const ro = rec ? rec.tools?.length && rec.tools.every((t) => t.read_only === true) : c.tools && c.readOnly === c.tools;
    return { auth, read: ro ? t("cn.read") : "" };
  }

  function render() {
    const q = search.value.trim();
    const grouped = !onlyMine && !q && !category.value;
    const scores = new Map();
    const shown = items.filter((item) => {
      if ((onlyMine || item.custom) && !saved.has(item.key)) return false;
      const { auth, read } = access(item);
      const f = category.value;
      if (f && !(f === "@popular" && item.pick) && f !== item.id && f !== "@" + auth && !(f === "@read" && read)) return false;
      const index = item.search + " " + fold([auth, t(authKey({ auth })), read].join(" "));
      const score = rank({ name: item.c.name, url: item.c.url, search: index }, q);
      scores.set(item, score);
      return score >= 0;
    });
    const section = (item) => saved.has(item.key) ? -3 : item.pick ? -2 : item.reason ? 1000 : item.group;
    shown.sort((a, b) => scores.get(b) - scores.get(a) ||
      (grouped ? section(a) - section(b) : Number(!!a.reason) - Number(!!b.reason)) ||
      Number(saved.has(b.key)) - Number(saved.has(a.key)) ||
      (!onlyMine && !q && (!category.value || category.value === "@popular") ? b.pick - a.pick : 0) ||
      a.c.name.localeCompare(b.c.name));
    const groups = new Map();
    if (grouped) for (const item of shown) groups.set(section(item), (groups.get(section(item)) || 0) + 1);
    all.setAttribute("aria-pressed", String(!onlyMine));
    mine.setAttribute("aria-pressed", String(onlyMine));
    const sources = personal.filter(q, category.value, onlyMine);
    const n = shown.length + sources.length, added = saved.size + personal.count();
    mine.lastChild.textContent = `${t("cn.catalog.mine")} (${added})`;
    count.textContent = t(n === 1 ? "cn.catalog.one" : "cn.catalog.n", { n });
    results.scrollTop = 0;
    const footer = unavailable ?
      h("div", { class: "cn-blank" }, h("p", { role: "alert", text: t("cn.catalog.down") }),
        button("btn-outline", "retry", t("cn.retry"), () => start())) :
      h("p", { class: "cn-other muted", text: t("cn.catalog.other") });
    if (!n) {
      if (unavailable) return results.replaceChildren(footer);
      const empty = onlyMine && !added ? "cn.mine.none" : "cn.catalog.empty";
      results.replaceChildren(h("div", { class: "cn-blank" },
        h("p", { text: t(empty) }), h("p", { class: "muted", text: t("cn.catalog.other") }),
        button("btn-outline", null, t("cn.catalog.reset"), () => {
          search.value = category.value = "";
          filter(false);
          search.focus();
        })));
      return;
    }
    const grid = h("ul", { class: "cn-grid" });
    if (sources.length) personal.append(grid, sources, previous, item => {
      previous = item;
      scrollTop = results.scrollTop;
      detail(item);
    });
    let last;
    for (const item of shown) {
      if (grouped && section(item) !== last) {
        last = section(item);
        const label = last === -3 ? t("cn.catalog.mine") : last === -2 ? t("cn.catalog.popular") :
          last === 1000 ? t("cn.catalog.disabled") : item.category;
        grid.append(h("li", { class: "cn-group", role: "presentation" },
          h("h3", null, label, h("span", { class: "muted", text: String(groups.get(last)) }))));
      }
      const { c, key, reason } = item;
      const record = saved.get(key);
      const badge = record ? "cn.catalog.added" : reason ? "cn.catalog.disabled" : authKey(c);
      const symbol = { oauth: "shield", none: "read_page", bearer: "keyboard", header: "keyboard" }[c.auth];
      const tile = h("button", {
        type: "button", class: "cn-tile", "data-host": c.host, "data-access": record ? "saved" : reason ? "disabled" : c.auth,
        onclick: () => { previous = item; scrollTop = results.scrollTop; detail(item); },
      },
      connectorMark(c),
      h("span", { class: "cn-id" }, h("strong", { text: c.name }), h("span", { class: "cn-category muted", text: item.category || c.host })),
      icon("chevron"),
      c.description && h("span", { class: "cn-summary", text: c.description }),
      h("span", { class: "cn-access" }, icon(record ? "check" : reason ? "info" : symbol || "connect_mcp"), [t(badge), !reason && access(item).read].filter(Boolean).join(" · ")));
      if (item === previous) tile.dataset.previous = "1";
      grid.append(h("li", null, tile));
    }
    results.replaceChildren(...(publishing && !q && !category.value ? [publishing] : []), grid, footer);
  }

  function browse() {
    personal.leave();
    heading.hidden = false;
    back.hidden = true;
    main.replaceChildren(controls, results);
    render();
    results.scrollTop = scrollTop;
    if (previous) (results.querySelector("[data-previous]") || all).focus();
  }

  function detail(item) {
    heading.hidden = true;
    back.hidden = false;
    if (personal.has(item)) return personal.detail(item);
    const { c, key, reason, example } = item;
    const record = saved.get(key);
    const actions = h("div", { class: "cn-actions" });
    const remove = (rec) => {
      const rm = button("btn-outline btn-danger", "trash", t("cn.remove"), async () => {
        if (await removeAsk(rec, rm)) {
          saved.delete(key);
          browse();
        }
      }, { "data-act": "cn-remove", "aria-label": t("cn.remove.aria", { name: rec.label }) });
      actions.replaceChildren(rm);
    };
    const linked = record && (c.state !== "ready" || record.auth.kind === "none");
    const card = candidateEl(linked ? { ...c, state: "linked" } : c, { saved: record, refresh: start, onConnected: (rec) => {
      saved.set(key, rec);
      if (results.isConnected) return render(); // Returned to the list during the handshake.
      remove(rec);
      status.focus();
    } });
    const status = card.querySelector(".cn-status");
    status.tabIndex = -1;
    const connect = card.querySelector(".cn-connect");
    if (record) remove(record);
    if (connect) actions.append(connect);
    const pane = h("div", { class: "cn-detail" }, h("ul", { class: "cn-list" }, card));
    if (example) {
      const copy = button("btn-icon btn-quiet", "copy", t("cn.catalog.copy"), () => copyText(example, null, { button: copy }));
      pane.append(h("div", { class: "cn-example" },
        h("div", null, h("strong", { text: t("cn.catalog.example") }), h("p", { text: example })), copy));
    }
    if (reason) pane.append(h("p", { class: "cn-unavailable" }, icon("info"), h("span", { text: reason })));
    if (connect) pane.append(h("p", { class: "cn-policy muted" }, icon("shield"), h("span", { text: t("cn.write.note") })));
    pane.append(status);
    main.replaceChildren(pane, actions);
    const name = card.querySelector(".cn-name");
    name.tabIndex = -1;
    name.focus({ preventScroll: true });
  }

  async function start(target = url) {
    heading.hidden = false;
    back.hidden = true;
    main.replaceChildren(h("p", { class: "cn-blank", role: "status", text: t("cn.set.loading") }));
    try {
      const [mcp] = await Promise.all([Promise.all([load(), savedList()]).catch(() => null), personal.load()]);
      if (!dialog.open) return;
      unavailable = !Array.isArray(mcp?.[0]?.candidates) || !Array.isArray(mcp?.[0]?.categories);
      const [catalog, mine] = unavailable ? [{categories: [], candidates: []}, {list: []}] : mcp;
      // « Publication » (publish-settings.js): only when the server says the feature is on, else nothing is loaded
      if (catalog.publish === true && !publishing)
        publishing = await import("./publish-settings.js").then((m) => m.publishSettings(headers || (() => ({}))), () => null);
      saved = new Map(mine.list.map((rec) => [keyOf(rec.url), rec]));
      items = services(catalog, saved);
      const selected = category.value;
      const brief = personal.filter("", "", false).length > 0;
      category.replaceChildren(h("option", { value: "", text: t("cn.catalog.categories") }),
        ...(brief ? [h("option", { value: "@brief", text: personal.title })] : []),
        ...(items.some((item) => item.pick) ? [h("option", { value: "@popular", text: t("cn.catalog.popular") })] : []),
        ...catalog.categories.filter((cat) => items.some((it) => it.id === cat.id))
          .map((cat) => h("option", { value: cat.id, text: cat.label + " (" + items.filter((it) => it.id === cat.id).length + ")" })),
        h("optgroup", { label: t("cn.access") },
          [...new Set([...items.map((item) => access(item).auth), ...(brief ? ["oauth"] : [])]), "read"].map((kind) =>
            h("option", { value: "@" + kind, text: t(kind === "read" ? "cn.read" : authKey({ auth: kind })) }))));
      category.value = target === "brief" && brief ? "@brief" : selected;
      if (category.selectedIndex < 0) category.value = "";
      previous = personal.has(target) ? target : items.find((it) => it.c.url === target);
      if (previous) detail(previous);
      else browse();
    } catch {
      main.replaceChildren(h("div", { class: "cn-blank" }, h("p", { role: "alert", text: t("cn.catalog.down") }),
        button("btn-outline", "retry", t("cn.retry"), () => start(target))));
    }
  }
  search.addEventListener("input", render);
  category.addEventListener("change", render);
  start();
  return dialog;
}
