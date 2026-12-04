// « Lien de partage », the chat's side (docs/SHARE.md): the « Partager » button of the top bar and of a conversation's
// « ⋯ » menu, the dialog (the server's preview of what will be shared, personal data masked by default, the link's
// lifetime, then the link to copy), « Liens partagés » in Réglages (copy, remove, remove all) and « Reprendre dans
// Bird » (/?partage=<id>: the snapshot becomes the visitor's own new conversation). Loaded with the conversation's
// modules (views.js imports it), never on the first screen. share-data.js holds the pure logic, share-i18n.js the words.

import { $, announce, copyText, h, icon, state, t, toast, uid } from "./core.js";
import { STRINGS } from "./i18n.js";
import { SHARE_STRINGS, tn as tnOf } from "./share-i18n.js";
import * as D from "./share-data.js";
import { confirmDialog } from "./conversation.js";
import { accountEmail, openPanel } from "./account.js";

for (const [lang, strings] of Object.entries(SHARE_STRINGS)) Object.assign(STRINGS[lang], strings);
const tn = (key, n, vars) => tnOf(t, key, n, vars);
// app.js apiMessages: a resumed conversation's exchanges as quoted context (share-data.js)
export const { quotedContext, startsQuoted } = D;

// the look: share.css, once, beside this module (versioned like it)
try {
  const href = new URL("./share.css", import.meta.url).href;
  if (!document.querySelector(`link[href="${href}"]`))
    document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
} catch {
  /* no page (node tests): nothing to style */
}

// Icons are constants here, never model output (core.js drawing rules: 20×20, stroke 1.6).
const ICONS = {
  share: '<path d="M10 12.5V3.5M6.700 6.800L10 3.500l3.300 3.300"/><path d="M5 9.500H4.500v6.500h11V9.500H15"/>',
  link: '<path d="M8.300 11.700l3.400-3.400"/><path d="M9.200 6.300l1.300-1.300a3.100 3.100 0 0 1 4.400 4.400l-1.300 1.300M10.800 13.700l-1.300 1.300a3.100 3.100 0 0 1-4.400-4.400l1.300-1.300"/>',
  lock: '<rect x="4.500" y="9" width="11" height="7.500" rx="1.600"/><path d="M7 9V6.800a3 3 0 0 1 6 0V9"/>',
  open: '<path d="M11.500 4.500h4v4M15.500 4.500L9 11M13.500 11.500v4h-9v-9h4"/>',
};
const sicon = (name) => {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${ICONS[name]}</svg>`;
  return wrap.firstChild;
};

let hooks = {}; // { adopt(conv), loadConv(id), busy() }
export const setShareHooks = (value) => (hooks = value || {});

// ------------------------------------------------------------------ what the server offers this person

let offer = { email: undefined, available: false, asking: null };
const deployed = () => !!state.health?.share && !state.health?.bird_local;
const signedIn = () => !!accountEmail();

/** Is sharing open to the person signed in (GET /api/share/state, once per account)? Signed out: the button shows
 * where the deployment shares, and the dialog asks to sign in first. */
function available() {
  if (!deployed()) return false;
  if (!signedIn()) return true;
  const email = accountEmail();
  if (offer.email !== email && !offer.asking) {
    offer.asking = api("/api/share/state").then(({ ok, data }) => {
      offer = { email, available: ok && !!data?.available, asking: null };
      syncButton();
    });
  }
  return offer.email === email ? offer.available : false;
}
if (typeof document !== "undefined" && typeof document.addEventListener === "function") document.addEventListener("bird:account", () => ((offer.email = undefined), syncButton()));

async function api(path, { method = "GET", body } = {}) {
  try {
    const r = await fetch(path, {
      method,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      credentials: "same-origin",
    });
    let data = null;
    try {
      data = await r.json();
    } catch {
      /* an empty body: the status says enough */
    }
    return { ok: r.ok, status: r.status, data, code: data?.detail?.code || "" };
  } catch {
    return { ok: false, status: 0, data: null, code: "network" };
  }
}

// ------------------------------------------------------------------ the top bar and the « ⋯ » menu

/** The top bar's « Partager » (called by app.js updateTop): on a conversation with an answer, where sharing exists. */
export function syncButton() {
  const at = $("btn-new-top");
  if (!at) return;
  let btn = $("sh-btn");
  if (!btn) {
    btn = h(
      "button",
      { id: "sh-btn", class: "btn btn-quiet btn-chip sh-btn", type: "button", onclick: () => openShare(state.conv) },
      sicon("share"),
      h("span", { class: "sh-btn-label" }),
    );
    at.before(btn);
  }
  btn.hidden = !D.buttonShown(state.conv, { available: available(), secure: !!state.health?.bird_local, view: state.view });
  btn.querySelector(".sh-btn-label").textContent = t("sh.btn");
  btn.setAttribute("aria-label", t("sh.title"));
  btn.title = t("sh.title");
}

/** « Partager » in a conversation's « ⋯ » menu (app.js), where sharing exists. */
export function menuItems(c, close) {
  if (!available() || !(c?.n > 1)) return [];
  return [
    h(
      "button",
      {
        class: "btn btn-quiet btn-small",
        type: "button",
        role: "menuitem",
        tabindex: "-1",
        "data-conv-act": "share",
        onclick: () => {
          close?.(c.id);
          const conv = state.conv?.id === c.id ? state.conv : hooks.loadConv?.(c.id);
          if (conv) openShare(conv);
        },
      },
      sicon("share"),
      h("span", { class: "btn-label", text: t("sh.menu") }),
    ),
  ];
}

// ------------------------------------------------------------------ the dialog

function shell() {
  const dialog = h("dialog", { class: "cx-dialog sh-dialog", "aria-labelledby": "sh-dlg-title" });
  dialog.addEventListener("close", () => {
    const back = dialog.returnTo;
    dialog.remove();
    if (back?.isConnected) back.focus();
  });
  dialog.addEventListener("click", (e) => e.target === dialog && dialog.close());
  dialog.returnTo = document.activeElement;
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

const head = (dialog, title) =>
  h(
    "header",
    { class: "cx-dialog-head" },
    h("h2", { id: "sh-dlg-title", class: "cx-dialog-title", text: title }),
    h("button", { class: "btn btn-quiet btn-icon btn-small cx-dialog-x", type: "button", "aria-label": t("sh.close"), title: t("sh.close"), onclick: () => dialog.close() }, icon("cross")),
  );

/** Open « Partager la conversation » for this conversation. */
export function openShare(conv) {
  const why = D.blocked(conv, { available: available(), signedIn: signedIn(), secure: !!state.health?.bird_local, busy: hooks.busy?.(conv) });
  const dialog = shell();
  if (why) {
    const acts = h("div", { class: "cx-dialog-acts sh-acts" });
    if (why === "signin") {
      acts.append(
        h("button", { class: "btn btn-outline", type: "button", text: t("sh.cancel"), onclick: () => dialog.close() }),
        h("button", { class: "btn btn-primary", type: "button", "data-act": "sh-signin", text: t("sh.signin"), onclick: () => (dialog.close(), openPanel()) }),
      );
    } else acts.append(h("button", { class: "btn btn-primary", type: "button", text: t("sh.close"), onclick: () => dialog.close() }));
    dialog.append(head(dialog, t("sh.title")), h("p", { class: "cx-dialog-text sh-dlg-p", "data-why": why, text: t(`sh.why.${why}`) }), acts);
    acts.lastChild.focus();
    return dialog;
  }
  const opts = { expires: D.DEFAULT_EXPIRY, mask: true, files: false, title: "" };
  const payload = D.payloadOf(conv);
  const lang = conv.lang === "en" || conv.lang === "fr" ? conv.lang : state.prefs.lang === "en" ? "en" : "fr";
  const body = h("div", { class: "sh-body", "aria-live": "polite", "aria-busy": "true" }, h("p", { class: "sh-loading", text: t("sh.loading") }));
  const create = h("button", { class: "btn btn-primary", type: "button", "data-act": "sh-create", disabled: true, text: t("sh.create") });
  const cancel = h("button", { class: "btn btn-outline", type: "button", text: t("sh.cancel"), onclick: () => dialog.close() });
  const err = h("p", { class: "sh-error", role: "alert", hidden: true });
  dialog.append(
    head(dialog, t("sh.title")),
    h("p", { class: "cx-dialog-text sh-dlg-p sh-lead" }, sicon("lock"), h("span", { text: t("sh.lead") })),
    body,
    expiryPicker(opts),
    err,
    h("div", { class: "cx-dialog-acts sh-acts" }, cancel, create),
  );
  cancel.focus();
  let seq = 0;
  const preview = async () => {
    const mine = ++seq;
    body.setAttribute("aria-busy", "true");
    create.disabled = true;
    const r = await api("/api/share/preview", { method: "POST", body: { conv: payload, lang, mask: opts.mask, files: opts.files, expires: opts.expires } });
    if (mine !== seq || !dialog.open) return;
    body.removeAttribute("aria-busy");
    if (!r.ok) {
      body.replaceChildren(h("p", { class: "sh-error", text: errorText(r) }));
      return;
    }
    opts.title = r.data?.snapshot?.title || "";
    body.replaceChildren(...previewNodes(r.data, opts, preview));
    create.disabled = false;
  };
  create.onclick = async () => {
    create.disabled = true;
    create.textContent = t("sh.creating");
    err.hidden = true;
    const r = await api("/api/share", { method: "POST", body: { conv: payload, lang, mask: opts.mask, files: opts.files, expires: opts.expires } });
    if (!dialog.open) return;
    if (!r.ok) {
      create.disabled = false;
      create.textContent = t("sh.create");
      err.textContent = errorText(r);
      err.hidden = false;
      return;
    }
    dialog.dataset.title = opts.title || t("sh.untitled"); // navigator.share's title
    done(dialog, r.data);
  };
  preview();
  return dialog;
}

function errorText(r) {
  const key = `sh.err.${r.code}`;
  if (r.code === "not_shareable") return t("sh.why.temporary");
  if (r.code === "share_off") return t("sh.why.off");
  if (r.code === "signed_out") return t("sh.why.signin");
  if (r.code === "empty") return t("sh.why.empty");
  return STRINGS.fr[key] ? t(key) : t("sh.err.generic");
}

function expiryPicker(opts) {
  return h(
    "fieldset",
    { class: "sh-expiry" },
    h("legend", { text: t("sh.expiry") }),
    h(
      "div",
      { class: "sh-seg" },
      D.EXPIRY.map((v) =>
        h(
          "label",
          { class: "sh-seg-opt" },
          h("input", { type: "radio", name: "sh-exp", value: v, checked: v === opts.expires, onchange: () => (opts.expires = v) }),
          h("span", { text: t(`sh.exp.${v}`) }),
        ),
      ),
    ),
  );
}

const MASKED = /(\[(?:e-mail masqué|téléphone masqué|IBAN masqué|carte masquée|email hidden|phone hidden|IBAN hidden|card hidden)\])/;

/** A message's first words, the masked data shown as such (never HTML: text nodes only). */
function excerpt(text, max = 220) {
  const plain = String(text || "")
    .replace(/```[\s\S]*?```/g, " … ")
    .replace(/[#*_>`|]+/g, " ")
    .replace(/\[(\d+)\]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const cut = plain.length > max ? `${plain.slice(0, max - 1)}…` : plain;
  return cut.split(MASKED).map((part) => (MASKED.test(part) ? h("mark", { class: "sh-masked", text: part }) : part));
}

function previewNodes(data, opts, again) {
  const { snapshot: snap, report } = data;
  const cards = (report.cards || 0) + (report.charts || 0);
  const list = h(
    "ol",
    { class: "sh-msgs", tabindex: "0", "aria-label": t("sh.preview") },
    (snap.turns || []).map((turn) => {
      const user = turn.role === "user";
      const extra = [];
      if (user && turn.att) extra.push(h("span", { class: "sh-tag", text: tn("sh.att", turn.att) }));
      if (user && turn.img) extra.push(h("span", { class: "sh-tag", text: tn("sh.img", turn.img) }));
      const n = (turn.answer?.widgets?.length || 0) + (turn.answer?.charts?.length || 0);
      if (!user && n) extra.push(h("span", { class: "sh-tag is-card", text: tn("sh.n.cards", n) }));
      return h(
        "li",
        { class: `sh-msg ${user ? "sh-msg-user" : "sh-msg-bird"}` },
        h("span", { class: "sh-who", text: t(user ? "sh.you" : "sh.bird") }),
        h("span", { class: "sh-text" }, ...excerpt(user ? turn.content : turn.answer?.content)),
        extra.length ? h("span", { class: "sh-tags" }, extra) : null,
      );
    }),
  );
  const out = [
    h("h3", { class: "sh-sub" }, t("sh.preview"), h("span", { class: "sh-count", text: [tn("sh.n.q", report.messages), tn("sh.n.a", report.answers), cards ? tn("sh.n.cards", cards) : ""].filter(Boolean).join(" · ") })),
    h("p", { class: "sh-title-line", text: snap.title || t("sh.untitled") }),
    list,
  ];
  const found = D.foundLines(report);
  if (found.length)
    out.push(
      h(
        "div",
        { class: "sh-found", role: "group", "aria-labelledby": "sh-found-t" },
        h("p", { id: "sh-found-t", class: "sh-found-title" }, icon("shield"), h("span", { text: t("sh.found") })),
        h("p", { class: "sh-found-list", text: found.map(([k, n]) => tn(`sh.found.${k}`, n)).join(" · ") }),
        h(
          "label",
          { class: "sh-check" },
          h("input", { type: "checkbox", "data-act": "sh-mask", checked: opts.mask, onchange: (e) => ((opts.mask = e.target.checked), again()) }),
          h("span", { text: t("sh.mask") }),
        ),
      ),
    );
  const ex = D.excludedLines(report);
  const fileish = (report.excluded?.file_cards || 0) + (report.excluded?.attachments || 0) > 0 || opts.files;
  out.push(
    h(
      "details",
      { class: "sh-out" },
      h("summary", null, icon("chevron", "chev"), h("span", { text: t("sh.out") })),
      h("p", { class: "sh-out-always", text: t("sh.out.always") }),
      ex.length ? h("ul", { class: "sh-out-list" }, ex.map(([k, n]) => h("li", { "data-ex": k, text: tn(`sh.ex.${k}`, n) }))) : null,
      fileish &&
        h(
          "label",
          { class: "sh-check" },
          h("input", { type: "checkbox", "data-act": "sh-files", checked: opts.files, onchange: (e) => ((opts.files = e.target.checked), again()) }),
          h("span", { text: t("sh.files") }),
        ),
    ),
  );
  return out;
}

function done(dialog, data) {
  const url = data.url;
  const field = h("input", { class: "sh-url", type: "text", readonly: true, value: url, "aria-label": t("sh.done"), onfocus: (e) => e.target.select() });
  const copy = h(
    "button",
    {
      class: "btn btn-primary",
      type: "button",
      "data-act": "sh-copy",
      onclick: async () => {
        await copyText(url);
        copy.querySelector(".btn-label").textContent = t("sh.copied");
        announce(t("sh.copied"));
      },
    },
    sicon("link"),
    h("span", { class: "btn-label", text: t("sh.copy") }),
  );
  const acts = h("div", { class: "sh-done-acts" }, copy);
  if (navigator.share)
    acts.append(h("button", { class: "btn btn-outline", type: "button", text: t("sh.native"), onclick: () => navigator.share({ url, title: dialog.dataset.title || "Bird" }).catch(() => {}) }));
  acts.append(h("a", { class: "btn btn-outline", href: url, target: "_blank", rel: "noopener noreferrer" }, sicon("open"), h("span", { class: "btn-label", text: t("sh.open") })));
  const revoke = h("button", {
    class: "link sh-revoke",
    type: "button",
    text: t("sh.revoke"),
    onclick: async () => {
      const r = await api(`/api/share/${encodeURIComponent(data.id)}`, { method: "DELETE" });
      if (r.ok) {
        toast(t("sh.revoked"), "ok");
        dialog.close();
      } else toast(t("sh.err.generic"), "error");
    },
  });
  const [, n] = D.expiryState(data.expires);
  dialog.replaceChildren(
    head(dialog, t("sh.done")),
    h("p", { class: "cx-dialog-text sh-dlg-p", text: t("sh.done.lead") }),
    h("div", { class: "sh-done" }, field, acts),
    h("p", { class: "sh-done-meta" }, h("span", { text: data.expires ? t("sh.set.exp.days", { n }) : t("sh.set.exp.never") }), " · ", revoke),
  );
  copy.focus();
  announce(t("sh.done"));
  if (sharesOpen()) refreshPanel();
}

// ------------------------------------------------------------------ Réglages › « Liens partagés »

const sharesOpen = () => !!$("settings-shares");

/** The panel (Réglages), or null where sharing is not offered to the person signed in. Filled once its list is here. */
export function sharesPanel() {
  if (!deployed() || !signedIn()) return null;
  const section = h(
    "section",
    { class: "panel sh-panel", id: "settings-shares", "aria-labelledby": "sh-set-title", tabindex: "-1" },
    h("h3", { id: "sh-set-title" }, sicon("link"), h("span", { text: t("sh.set.title") })),
    h("p", { class: "hint", text: t("sh.set.lead") }),
    h("div", { class: "sh-list-slot", "aria-busy": "true" }),
  );
  fillPanel(section);
  return section;
}

async function fillPanel(section) {
  const slot = section.querySelector(".sh-list-slot");
  const r = await api("/api/share");
  slot.removeAttribute("aria-busy");
  if (!r.ok) {
    if (r.code === "share_off") section.remove();
    else slot.replaceChildren(h("p", { class: "hint", text: t("sh.set.failed") }));
    return;
  }
  const items = r.data?.items || [];
  if (!items.length) {
    slot.replaceChildren(h("p", { class: "sh-empty", text: t("sh.set.empty") }));
    return;
  }
  slot.replaceChildren(
    h(
      "ul",
      { class: "sh-list" },
      items.map((it) => {
        const title = it.title || t("sh.untitled");
        const [k, n] = D.expiryState(it.expires);
        const views = it.views ? tn("sh.set.views", it.views) : t("sh.set.views.none");
        const meta = [t("sh.set.made", { date: D.fmtDay(it.created, state.prefs.lang) }), t(`sh.set.exp.${k}`, { n }), views].join(" · ");
        return h(
          "li",
          { class: "sh-row", "data-share": it.id },
          h("a", { class: "sh-row-open", href: it.url, target: "_blank", rel: "noopener noreferrer" }, h("span", { class: "sh-row-name", text: title }), h("span", { class: "sh-row-meta", text: meta })),
          h(
            "button",
            {
              class: "btn btn-quiet btn-icon btn-small",
              type: "button",
              "data-sh": "copy",
              "aria-label": t("sh.set.copy.aria", { title }),
              title: t("sh.copy"),
              onclick: async () => {
                await copyText(it.url);
                toast(t("sh.copied"), "ok");
              },
            },
            sicon("link"),
          ),
          h(
            "button",
            {
              class: "btn btn-outline btn-small",
              type: "button",
              "data-sh": "revoke",
              "aria-label": t("sh.set.revoke.aria", { title }),
              onclick: async (e) => {
                e.currentTarget.disabled = true;
                const got = await api(`/api/share/${encodeURIComponent(it.id)}`, { method: "DELETE" });
                if (got.ok || got.status === 404) {
                  toast(t("sh.revoked"), "ok");
                  await refreshPanel(it.id);
                } else {
                  e.currentTarget.disabled = false;
                  toast(t("sh.err.generic"), "error");
                }
              },
            },
            h("span", { class: "btn-label", text: t("sh.revoke") }),
          ),
        );
      }),
    ),
    h(
      "button",
      {
        class: "btn btn-outline btn-danger btn-natural sh-all",
        type: "button",
        "data-sh": "revoke-all",
        onclick: async () => {
          const ok = await confirmDialog({ title: t("sh.set.all.title"), text: t("sh.set.all.text"), ok: t("sh.set.all.ok"), cancel: t("sh.cancel") });
          if (!ok) return;
          const got = await api("/api/share/revoke-all", { method: "POST", body: { confirm: true } });
          if (got.ok) toast(tn("sh.set.all.done", got.data?.revoked ?? 0), "ok");
          else toast(t("sh.err.generic"), "error");
          refreshPanel();
        },
      },
      h("span", { class: "btn-label", text: t("sh.set.all") }),
    ),
  );
}

/** Draw the list again in place; after a removal the focus goes to the next row (or the panel's title). */
async function refreshPanel(removed) {
  const section = $("settings-shares");
  if (!section) return;
  const order = [...section.querySelectorAll("[data-share]")].map((li) => li.dataset.share);
  await fillPanel(section);
  if (removed === undefined) return;
  const rows = [...section.querySelectorAll("[data-share]")];
  const at = Math.max(0, order.indexOf(removed));
  (rows[Math.min(at, rows.length - 1)]?.querySelector(".sh-row-open") || section.querySelector("h3"))?.focus?.({ preventScroll: true });
  if (!rows.length) section.focus({ preventScroll: true });
}

// ------------------------------------------------------------------ a deleted conversation's links

/** The conversations the person deleted (app.js deleteConv, after « Annuler »; clearAll, with ``all``): their public
 * links stop opening at once (POST /api/share/forget; all: every link of the account). Quiet when there were none. */
export async function forgetConvs(ids, { all = false } = {}) {
  if (!deployed() || !signedIn()) return 0;
  const list = (ids || []).filter((id) => typeof id === "string" && /^[A-Za-z0-9_-]{1,80}$/.test(id));
  if (!all && !list.length) return 0;
  const r = all
    ? await api("/api/share/revoke-all", { method: "POST", body: { confirm: true } })
    : await api("/api/share/forget", { method: "POST", body: { conv_ids: list.slice(0, 500) } });
  if (!r.ok) {
    if (r.code !== "share_off" && r.status !== 404) toast(t("sh.forgot.failed"), "error");
    return 0;
  }
  const n = Number(r.data?.revoked) || 0;
  if (n) {
    toast(tn("sh.forgot", n), "ok");
    if (sharesOpen()) refreshPanel();
  }
  return n;
}

// ------------------------------------------------------------------ « Reprendre dans Bird »

/** « Reprendre cette conversation ? »: who it comes from, what happens, how Bird reads it; true when accepted. */
function resumeDialog(snap) {
  return new Promise((resolve) => {
    const dialog = shell();
    dialog.classList.add("sh-resume-dialog");
    const users = (snap.turns || []).filter((x) => x.role === "user").length;
    const answers = (snap.turns || []).filter((x) => x.role === "assistant").length;
    let answer = false;
    const ok = h("button", { class: "btn btn-primary", type: "button", "data-act": "sh-resume-ok", text: t("sh.resume.ok"), onclick: () => ((answer = true), dialog.close()) });
    const no = h("button", { class: "btn btn-outline", type: "button", "data-act": "sh-resume-no", text: t("sh.resume.no"), onclick: () => dialog.close() });
    dialog.addEventListener("close", () => resolve(answer));
    dialog.append(
      head(dialog, t("sh.resume.title")),
      h("p", { class: "sh-resume-brand", text: t("sh.resume.brand") }),
      h(
        "div",
        { class: "sh-resume-card" },
        h("p", { class: "sh-resume-name", text: snap.title || t("sh.untitled") }),
        h("p", { class: "sh-resume-count", text: [tn("sh.n.q", users), tn("sh.n.a", answers)].join(" · ") }),
      ),
      h("p", { class: "cx-dialog-text sh-dlg-p", text: t("sh.resume.lead", { title: snap.title || t("sh.untitled") }) }),
      h("p", { class: "cx-dialog-text sh-dlg-p", text: t("sh.resume.what") }),
      h("p", { class: "sh-resume-safe" }, icon("shield"), h("span", { text: t("sh.resume.safe") })),
      h("div", { class: "cx-dialog-acts sh-acts" }, no, ok),
    );
    ok.focus();
  });
}

/** /?partage=<id>: after the visitor says yes, the snapshot becomes their own new conversation (on this device). Its
 * exchanges are marked ``shared``: shown as they were, quoted to the model as someone else's (quotedContext). */
export async function resume(search = location.search) {
  const id = D.resumeId(search);
  if (!id) return false;
  const url = new URL(location.href);
  url.searchParams.delete(D.RESUME_PARAM);
  history.replaceState(history.state, "", url.pathname + url.search + url.hash); // a reload never copies it twice
  announce(t("sh.resume.loading"));
  const r = await api(`/api/s/${encodeURIComponent(id)}`);
  if (!r.ok || !r.data?.snapshot) {
    toast(t("sh.resume.gone"), "error");
    return false;
  }
  if (!(await resumeDialog(r.data.snapshot))) return false;
  const conv = D.fromSnapshot(r.data.snapshot, id, uid("c"));
  hooks.adopt?.(conv);
  toast(t("sh.resume.done"), "ok");
  return true;
}
