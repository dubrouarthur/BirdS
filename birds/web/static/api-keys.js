// « Clés API » in Réglages: the signed-in person's access to the Bird API (paid beta on invitation), credits and keys
// (docs/API.md). Shown only when the deployment opens the API (/api/health « api.enabled »); a deployment without
// accounts answers 404 and nothing is drawn. Three states: signed out (the pitch and « Se connecter »), beta not open
// (the request card), open (balance, keys, last movements). No price and no payment here: credits are granted by Bird.
// The kept answer belongs to the address it was asked for: a sign-in, a sign-out or a deletion asks again
// (api-keys-data.js keepView), so a shared computer never shows the previous person's balance.
//
// A new key is shown once, in a dialog, with « Copier » and the warning never to put it in a web page. Dialogs are
// native <dialog> (focus kept inside, Escape closes, focus back where it was). Logic: api-keys-data.js.
import { accountEmail, openPanel } from "./account.js";
import { confirmDialog } from "./conversation.js";
import { announce, button, copyText, fmtInt, h, state, t, toast } from "./core.js";
import { API_KEYS_STRINGS } from "./api-keys-i18n.js";
import * as D from "./api-keys-data.js";
import { STRINGS } from "./i18n.js";

for (const [lang, strings] of Object.entries(API_KEYS_STRINGS)) Object.assign(STRINGS[lang], strings);

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const URL_STATUS = "/api/account/api";

function sheet() {
  const href = new URL("./api-keys.css", import.meta.url).href; // versioned like this file (birds/web/assets.py)
  if (document.querySelector(`link[href="${href}"]`)) return;
  document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
}

// the last answer, kept across renders of Réglages: {view, ...} or null (not asked yet), and whose it is
let cache = null;
let owner = null;
let asking = null;
let gen = 0; // forgetApiKeys() bumps it: an answer still on its way for the previous person is dropped

async function load() {
  if (asking) return asking;
  const mine = gen;
  const who = accountEmail();
  asking = (async () => {
    let view;
    try {
      const r = await fetch(URL_STATUS, { cache: "no-store", credentials: "same-origin" });
      const body = r.status === 200 ? await r.json() : null;
      view = D.panelView(r.status, body);
    } catch {
      view = { view: "down" };
    }
    if (mine !== gen) return cache; // dropped: the request for the next person (its own ``asking``) is left alone
    [cache, owner, asking] = [view, who, null];
    return cache;
  })();
  return asking;
}

/** The person changed (sign-in, sign-out, deletion): what was loaded is forgotten, Réglages asks again. */
export function forgetApiKeys() {
  cache = null;
  owner = null;
  asking = null;
  gen += 1;
}

// the section on screen, if any: a change of person redraws it in place (Réglages may stay open behind the panel)
let live = null;
document.addEventListener("bird:account", (e) => {
  const who = e.detail?.email || null;
  if (D.keepView(cache, owner, who)) return;
  forgetApiKeys();
  if (!live?.section.isConnected) return;
  live.section.replaceChildren(h("h3", { id: "apikeys-title", text: t("apikeys.title") }),
    h("p", { class: "hint", text: t("apikeys.loading") }));  // prettier-ignore
  load().then(live.draw);
});

async function send(method, path, body) {
  const r = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let out = null;
  try {
    out = r.status === 204 ? null : await r.json();
  } catch {
    out = null;
  }
  return { ok: r.ok, status: r.status, body: out };
}

const failText = (res) => t(D.errorCode(res.body) ? `apikeys.error.${D.errorCode(res.body)}` : "apikeys.error");
const credits = (n) => t(n === 1 ? "apikeys.credit" : "apikeys.credits", { n: fmtInt(n) });
const day = (iso) => {
  try {
    const at = typeof iso === "number" && iso < 1e12 ? iso * 1000 : iso; // an instant in seconds (a local store)
    return new Intl.DateTimeFormat(lang() === "en" ? "en-GB" : "fr-FR", { dateStyle: "medium" }).format(new Date(at));
  } catch {
    return "";
  }
};

/** The section of Réglages, or null when the API is not open on this deployment. */
export function apiKeysPanel() {
  if (!state.health?.api?.enabled) return null;
  sheet();
  const section = h("section", { class: "panel apikeys", id: "reglages-api", "aria-labelledby": "apikeys-title" });
  const status = h("p", { class: "sr-only", role: "status", "aria-live": "polite" });
  const draw = () => {
    if (cache === null) return; // an answer dropped for the previous person: the next one draws
    if (cache.view === "hidden") {
      section.hidden = true;
      return;
    }
    section.hidden = false;
    section.replaceChildren(...content(draw), status);
  };
  live = { section, draw };
  if (!D.keepView(cache, owner, accountEmail())) {
    if (cache !== null) forgetApiKeys(); // another person, or signed out last time: never drawn again
    section.replaceChildren(h("h3", { id: "apikeys-title", text: t("apikeys.title") }),
      h("p", { class: "hint", text: t("apikeys.loading") }));  // prettier-ignore
    load().then(draw);
  } else draw();
  return section;
}

function content(redraw) {
  const v = cache || { view: "down" };
  const title = h("h3", { id: "apikeys-title", text: t("apikeys.title") });
  if (v.view === "signed_out")
    return [title, h("p", { class: "apikeys-pitch", text: t("apikeys.pitch") }),
      h("p", { class: "apikeys-line", text: t("apikeys.signedout") }),
      h("div", { class: "apikeys-acts" },
        button("btn-primary btn-natural", null, t("apikeys.signin"), () => openPanel(), { "data-act": "apikeys-signin", "aria-haspopup": "dialog" }))];  // prettier-ignore
  if (v.view === "down")
    return [title, h("p", { class: "hint", text: t("apikeys.down") }),
      button("btn-outline btn-small btn-natural", "retry", t("apikeys.retry"), () => ((cache = null), load().then(redraw)))];  // prettier-ignore
  if (v.view === "requested")
    return [title, h("p", { class: "apikeys-pitch", text: t("apikeys.pitch") }),
      h("p", { class: "apikeys-done", role: "status" }, t("apikeys.requested"))];  // prettier-ignore
  if (v.view === "none") return requestCard(title, redraw);
  return enabledView(title, v, redraw);
}

function requestCard(title, redraw) {
  const area = h("textarea", { id: "apikeys-usecase", rows: "3", maxlength: "500", "aria-describedby": "apikeys-usecase-hint" });
  const consent = h("input", { type: "checkbox", id: "apikeys-consent" });
  const msg = h("p", { class: "apikeys-msg", role: "status", "aria-live": "polite" });
  const go = button("btn-primary btn-natural", null, t("apikeys.request"), async () => {
    if (!consent.checked) {
      msg.textContent = t("apikeys.consent.needed");
      consent.focus();
      return;
    }
    go.disabled = true;
    go.querySelector(".btn-label").textContent = t("apikeys.requesting");
    const res = await send("POST", `${URL_STATUS}/request-access`, { use_case: area.value.trim() || null, consent: true, lang: lang() });
    if (res.ok) {
      cache = { view: "requested" };
      announce(t("apikeys.requested"));
      redraw();
      return;
    }
    go.disabled = false;
    go.querySelector(".btn-label").textContent = t("apikeys.request");
    msg.textContent = failText(res);
  });
  return [
    title,
    h("p", { class: "apikeys-pitch", text: t("apikeys.pitch") }),
    h("div", { class: "field" },
      h("label", { for: "apikeys-usecase", text: t("apikeys.usecase") }),
      area,
      h("p", { class: "hint", id: "apikeys-usecase-hint", text: t("apikeys.usecase.hint") })),
    h("label", { class: "check", for: "apikeys-consent" }, consent, h("span", { text: t("apikeys.consent") })),
    h("div", { class: "apikeys-acts" }, go),
    msg,
  ];  // prettier-ignore
}

function enabledView(title, v, redraw) {
  const keys = D.sortKeys(v.keys);
  const balance = h("div", { class: "apikeys-balance" },
    h("span", { class: "apikeys-k", text: t("apikeys.balance") }),
    h("strong", { class: "apikeys-n", text: credits(v.balance) }),
    h("span", { class: "apikeys-note" }, t("apikeys.pricing"),
      v.docs && [" · ", h("a", { href: v.docs, target: "_blank", rel: "noopener", text: t("apikeys.docs") })]));  // prettier-ignore
  const list = keys.length
    ? h("ul", { class: "apikeys-keys" }, keys.map((k) => keyRow(k, redraw)))
    : h("p", { class: "hint", text: t("apikeys.keys.none") });
  const ledger = v.ledger.length
    ? h("ul", { class: "apikeys-ledger" }, v.ledger.map((x) =>
        h("li", {},
          h("span", { class: "apikeys-when", text: day(x.at) }),
          h("span", { class: "apikeys-why", text: t(`apikeys.reason.${x.reason}`) + (x.key_prefix ? ` · ${x.key_prefix}…` : "") }),
          h("span", { class: `apikeys-delta${x.delta > 0 ? " is-in" : ""}`, text: D.fmtDelta(x.delta, lang()) }))))
    : h("p", { class: "hint", text: t("apikeys.ledger.none") });  // prettier-ignore
  return [
    title,
    balance,
    h("div", { class: "apikeys-head" },
      h("h4", { text: t("apikeys.keys") }),
      button("btn-outline btn-small btn-natural", "plus", t("apikeys.create"), (e) => createDialog(e.currentTarget, redraw))),
    list,
    h("h4", { text: t("apikeys.ledger") }),
    ledger,
  ];  // prettier-ignore
}

function keyRow(k, redraw) {
  const st = D.keyState(k);
  const meta = [
    t(`apikeys.mode.${k.mode === "test" ? "test" : "live"}`),
    k.last_used_on ? t("apikeys.used", { date: day(k.last_used_on) }) : t("apikeys.unused"),
    k.expires_at && st === "active" ? t("apikeys.expires", { date: day(k.expires_at) }) : null,
  ].filter(Boolean);
  return h("li", { class: `apikeys-key is-${st}` },
    h("div", { class: "apikeys-id" },
      h("code", { text: `${k.prefix}…` }),
      k.label && h("span", { class: "apikeys-label", text: k.label }),
      st !== "active" && h("span", { class: "tag", text: t(`apikeys.${st}`) })),
    h("span", { class: "apikeys-meta", text: meta.join(" · ") }),
    st === "active" &&
      button("btn-quiet btn-small btn-danger btn-natural", null, t("apikeys.revoke"), async () => {
        const ok = await confirmDialog({ title: t("apikeys.revoke.title"), text: t("apikeys.revoke.text", { prefix: k.prefix }),
          ok: t("apikeys.revoke.ok"), cancel: t("apikeys.cancel") });  // prettier-ignore
        if (!ok) return;
        const res = await send("DELETE", `${URL_STATUS}/keys/${encodeURIComponent(k.id)}`);
        if (!res.ok) return toast(failText(res), "error");
        toast(t("apikeys.revoke.done"), "ok");
        cache = null;
        await load();
        redraw();
      }, { "aria-label": `${t("apikeys.revoke")} ${k.prefix}…` }));  // prettier-ignore
}

function dialogShell(label) {
  const dialog = h("dialog", { class: "cx-dialog apikeys-dialog", "aria-label": label });
  dialog.addEventListener("close", () => {
    const back = dialog.returnTo;
    dialog.remove();
    if (back?.isConnected) back.focus();
  });
  return dialog;
}

function createDialog(opener, redraw) {
  const dialog = dialogShell(t("apikeys.new.title"));
  dialog.returnTo = opener;
  const label = h("input", { id: "apikeys-new-label", type: "text", maxlength: "60", autocomplete: "off", "aria-describedby": "apikeys-new-label-hint" });
  const radio = (value) =>
    h("label", { class: "check" },
      h("input", { type: "radio", name: "apikeys-mode", value, checked: value === "live" }),
      h("span", { text: t(`apikeys.new.mode.${value}`) }));  // prettier-ignore
  const expiry = h("select", { id: "apikeys-new-exp" },
    h("option", { value: "", text: t("apikeys.new.expiry.none") }),
    [30, 90, 365].map((n) => h("option", { value: String(n), text: t("apikeys.new.expiry.days", { n }), selected: n === 90 })));  // prettier-ignore
  const msg = h("p", { class: "apikeys-msg", role: "status", "aria-live": "polite" });
  const cancel = h("button", { class: "btn btn-outline", type: "button", text: t("apikeys.cancel"), onclick: () => dialog.close() });
  const create = h("button", { class: "btn btn-primary", type: "submit", text: t("apikeys.new.create") });
  const form = h("form", { class: "apikeys-form", method: "dialog" },
    h("h2", { class: "cx-dialog-title", text: t("apikeys.new.title") }),
    h("div", { class: "field" }, h("label", { for: "apikeys-new-label", text: t("apikeys.new.label") }), label,
      h("p", { class: "hint", id: "apikeys-new-label-hint", text: t("apikeys.new.label.hint") })),
    h("fieldset", { class: "apikeys-modes" }, h("legend", { text: t("apikeys.new.mode") }), radio("live"), radio("test")),
    h("div", { class: "field" }, h("label", { for: "apikeys-new-exp", text: t("apikeys.new.expiry") }), expiry),
    msg,
    h("div", { class: "cx-dialog-acts" }, cancel, create));  // prettier-ignore
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    create.disabled = true;
    create.textContent = t("apikeys.new.creating");
    const mode = form.querySelector('input[name="apikeys-mode"]:checked')?.value || "live";
    const res = await send("POST", `${URL_STATUS}/keys`, {
      label: label.value.trim() || null,
      mode,
      ...(expiry.value ? { expires_in_days: Number(expiry.value) } : {}),
    });
    if (!res.ok || !res.body?.key) {
      create.disabled = false;
      create.textContent = t("apikeys.new.create");
      msg.textContent = failText(res);
      return;
    }
    showKey(dialog, res.body.key);
    cache = null;
    load().then(redraw);
  });
  dialog.append(form);
  document.body.append(dialog);
  dialog.showModal();
  label.focus();
}

/** The key, once: replaces the form in the same dialog. Escape or « J'ai copié la clé » closes it. */
function showKey(dialog, key) {
  const copy = button("btn-outline btn-small btn-natural", "copy", t("apikeys.copy"), () => copyText(key, t("apikeys.copied")));
  const done = h("button", { class: "btn btn-primary", type: "button", text: t("apikeys.done"), onclick: () => dialog.close() });
  dialog.setAttribute("aria-label", t("apikeys.shown.title"));
  dialog.replaceChildren(
    h("h2", { class: "cx-dialog-title", text: t("apikeys.shown.title") }),
    h("div", { class: "apikeys-secret" }, h("code", { class: "apikeys-key-text", text: key, tabindex: "0" }), copy),
    h("p", { class: "apikeys-warn", role: "alert", text: t("apikeys.shown.warn") }),
    h("div", { class: "cx-dialog-acts" }, done),
  );  // prettier-ignore
  copy.focus();
}

/** Tests and the screenshot script: forget what was loaded. */
export function _reset() {
  forgetApiKeys();
}
