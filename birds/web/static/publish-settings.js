// Réglages › Connecteurs, the « Publication » block (docs/PUBLISH.md): the Vercel connection, in three sentences
// what it is for, what Bird sees and what it can cost, the list « Créé par Bird », and « Déconnecter » behind an
// inline confirmation; next to it, the Supabase connection (the data of the apps) when this Bird offers it. Loaded only when the catalogue answer says the feature is on (dormant otherwise).
// Nothing secret is ever here: the server answers with a team name and the apps' addresses.
import { announce, h, icon, state, t } from "./core.js";
import * as pd from "./canvas-publish-data.js";
import { STRINGS } from "./i18n.js";
import { sheet } from "./lazy.js";

for (const [lang, strings] of Object.entries(pd.PUB_STRINGS)) Object.assign(STRINGS[lang], strings);
const lang = () => (state.prefs?.lang === "en" ? "en" : "fr");
const KEY = "bird.publish.vercel"; // written by the tab that connected (publish-done.js)
const KEY_DATA = "bird.publish.supabase";

/** ``headers``: () => the request headers every same-origin call carries. Returns the block, filled when read. */
export function publishSettings(headers) {
  sheet("canvas-publish.css");
  const body = h("div", { class: "pb-set-body" });
  const data = h("div", { class: "pb-set-body pb-set-more", "data-k": "pub-set-supabase", hidden: true });
  const live = h("p", { class: "sr-only", role: "status", "aria-live": "polite" });
  const box = h("section", { class: "pb-set", "data-k": "pub-settings", "aria-labelledby": "pb-set-title" },
    h("h3", { class: "pb-set-title", id: "pb-set-title", text: t("pub.set.title") }), body, data, live);
  const call = async (path, payload) => {
    const r = await fetch(path, {
      method: payload ? "POST" : "GET", cache: "no-store",
      headers: { ...headers(), ...(payload ? { "Content-Type": "application/json" } : {}) },
      ...(payload ? { body: JSON.stringify({ lang: lang(), ...payload }) } : {}),
    });
    if (!r.ok) {
      const d = (await r.json().catch(() => ({}))).detail;
      throw new Error(typeof d?.code === "string" && typeof d.message === "string" ? d.message : t("pub.set.err"));
    }
    return r.json();
  };
  const say = (text) => { live.textContent = text; announce(text); };
  const facts = () => h("dl", { class: "pb-facts pb-set-facts" },
    ...[["pub.set.for", "pub.set.for.text"], ["pub.fact.sees", "pub.fact.sees.v"], ["pub.fact.cost", "pub.fact.cost.v"]].flatMap(([k, v]) =>
      [h("dt", { text: t(k) }), h("dd", { text: t(v) })]),
    h("dt", { class: "sr-only", text: t("pub.terms") }),
    h("dd", { class: "pb-facts-link" }, h("a", { class: "pb-link", href: pd.TERMS, target: "_blank", rel: "noopener noreferrer", text: t("pub.terms") })));
  let current = {}; // the last configuration drawn: both blocks redraw from it, so neither brings back a stale state
  const head = (stateEl, action, name = "Vercel") => h("div", { class: "pb-set-head" },
    h("div", { class: "pb-set-id" }, h("p", { class: "pb-set-name", text: name }), stateEl), action);

  /** The Supabase connection, next to Vercel: connected or not, what it is for, « Déconnecter » behind a confirmation. */
  function drawData(cfg, error = "") {
    const s = cfg.supabase;
    data.hidden = !(cfg.signed && s?.offered);
    if (data.hidden) return data.replaceChildren();
    const what = h("p", { class: "pb-set-what", text: t("pub.set.sb.for") });
    const terms = h("p", { class: "pb-set-what" }, h("a", { class: "pb-link", href: pd.TERMS_DATA, target: "_blank", rel: "noopener noreferrer", text: t("pub.terms.data") }));
    const note = error && h("p", { class: "pb-set-err pb-bad", role: "alert" }, icon("alert"), h("span", { text: error }));
    if (!s.connected) {
      const wait = h("p", { class: "pb-wait muted", role: "status", hidden: true, text: t("pub.l1.wait") });
      const btn = h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": "pub-set-sb-connect", text: t("pub.l2.connect"),
        onclick: () => {
          try { localStorage.removeItem(KEY_DATA); } catch { /* storage off: the person reopens Réglages */ }
          window.open("/api/publish/supabase/oauth/start", "_blank", "noopener");
          wait.hidden = false;
        } });
      data.replaceChildren(...[head(h("p", { class: "pb-set-state muted", text: t("pub.set.off") }), btn, "Supabase"), wait, note, what, terms].filter(Boolean));
      return;
    }
    const stateEl = h("p", { class: "pb-set-state" }, h("span", { class: "pb-ok", text: t("pub.connected") }), s.org ? ` · ${t("pub.l2.org", { org: s.org })}` : "");
    const confirm = h("div", { class: "pb-confirm", hidden: true });
    const off = h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": "pub-set-sb-off", text: t("pub.set.disconnect"),
      onclick: () => {
        const yes = h("button", { type: "button", class: "btn btn-primary btn-small", "data-k": "pub-set-sb-off-yes", text: t("pub.set.disconnect"),
          onclick: async () => {
            yes.disabled = true;
            try {
              await call("/api/publish/supabase/disconnect", { confirm: true });
              say(t("pub.set.sb.disconnected"));
              current = { ...current, supabase: { offered: true, connected: false } };
              drawData(current);
              box.querySelector('[data-k="pub-set-sb-connect"]')?.focus();
            } catch (err) {
              drawData(current, err.message);
              box.querySelector('[data-k="pub-set-sb-off"]')?.focus();
            }
          } });
        const no = h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": "pub-set-sb-off-no", text: t("pub.cancel"),
          onclick: () => { confirm.hidden = true; off.hidden = false; off.focus(); } });
        confirm.replaceChildren(h("p", { class: "pb-confirm-text", text: t("pub.set.sb.disconnect.ask") }), h("div", { class: "pb-confirm-acts" }, no, yes));
        confirm.hidden = false;
        off.hidden = true;
        no.focus();
      } });
    data.replaceChildren(...[head(stateEl, off, "Supabase"), confirm, note, what, terms].filter(Boolean));
  }

  function draw(cfg, error = "") {
    current = cfg;
    drawData(cfg);
    const v = cfg.vercel || {};
    const note = error && h("p", { class: "pb-set-err pb-bad", role: "alert" }, icon("alert"), h("span", { text: error }));
    if (!cfg.signed) {
      body.replaceChildren(head(h("p", { class: "pb-set-state muted", text: t("pub.set.account") })), facts());
      return;
    }
    if (!v.connected) {
      const btn = h("button", { type: "button", class: "btn btn-primary btn-small", "data-k": "pub-set-connect", text: t("pub.l1.connect"),
        onclick: () => {
          try { localStorage.removeItem(KEY); } catch { /* storage off: the person reopens Réglages */ }
          window.open("/api/publish/vercel/oauth/start", "_blank", "noopener");
          wait.hidden = false;
        } });
      const wait = h("p", { class: "pb-wait muted", role: "status", hidden: true, text: t("pub.l1.wait") });
      body.replaceChildren(...[head(h("p", { class: "pb-set-state muted", text: t("pub.set.off") }), btn), wait, note, facts()].filter(Boolean));
      return;
    }
    const stateEl = h("p", { class: "pb-set-state" }, h("span", { class: "pb-ok", text: t("pub.connected") }),
      v.team ? ` · ${t("pub.team", { team: v.team })}` : "");
    const off = h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": "pub-set-off", text: t("pub.set.disconnect"), onclick: () => ask() });
    const apps = (v.apps || []).filter((a) => a && a.host);
    const made = h("div", { class: "pb-made" },
      h("p", { class: "pb-made-title", text: t("pub.set.made") }),
      apps.length
        ? h("ul", { class: "pb-made-list" }, ...apps.map((a) => h("li", null,
            h("span", { class: "pb-made-name", text: String(a.title || a.name || a.host) }),
            a.state !== "offline" && /^[a-z0-9-]{1,63}\.vercel\.app$/.test(a.host)
              ? h("a", { class: "pb-link", href: `https://${a.host}`, target: "_blank", rel: "noopener noreferrer", text: a.host })
              : h("span", { class: "muted", text: `${a.host} · ${t("pub.set.offline")}` }))))
        : h("p", { class: "muted", text: t("pub.set.none") }));
    const confirm = h("div", { class: "pb-confirm", hidden: true });
    function ask() {
      const yes = h("button", { type: "button", class: "btn btn-primary btn-small", "data-k": "pub-set-off-yes", text: t("pub.set.disconnect"),
        onclick: async () => {
          yes.disabled = true;
          try {
            await call("/api/publish/vercel/disconnect", { confirm: true });
            say(t("pub.set.disconnected"));
            draw({ ...current, vercel: { connected: false } });
            box.querySelector('[data-k="pub-set-connect"]')?.focus();
          } catch (err) {
            draw(current, err.message);
            box.querySelector('[data-k="pub-set-off"]')?.focus();
          }
        } });
      const no = h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": "pub-set-off-no", text: t("pub.cancel"),
        onclick: () => { confirm.hidden = true; off.hidden = false; off.focus(); } });
      confirm.replaceChildren(h("p", { class: "pb-confirm-text", text: t("pub.set.disconnect.ask") }), h("div", { class: "pb-confirm-acts" }, no, yes));
      confirm.hidden = false;
      off.hidden = true;
      no.focus();
    }
    body.replaceChildren(...[head(stateEl, off), confirm, note, made, facts()].filter(Boolean));
  }

  async function load() {
    try {
      draw(await call("/api/publish/config"));
    } catch {
      box.hidden = true; // away or switched off meanwhile: the block is simply not shown
    }
  }
  const storage = (e) => {
    if (!box.isConnected) return window.removeEventListener("storage", storage);
    if ((e.key === KEY || e.key === KEY_DATA) && e.newValue) load();
  };
  window.addEventListener("storage", storage);
  body.replaceChildren(h("p", { class: "muted", role: "status", text: t("pub.loading") }));
  load();
  return box;
}
