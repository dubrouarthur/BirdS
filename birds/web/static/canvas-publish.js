// « Publier » (docs/PUBLISH.md): the one dialog behind the canvas button. A checklist whose lines are connected at
// the moment they are needed (1 « Mettre en ligne » with Vercel, 3 « Garder le code » with GitHub, optional, on the
// GitHub connection Bird already has), then the signed card « Ce qui sera publié », the real steps of the
// publication and Bird's own check before « Votre app est en ligne ».
// Loaded on first use. Every third-party page opens in a tab the person asked for; this page only talks to Bird.
// Nothing here comes from the model: every value shown is a server answer, set as text.

import { announce, copyText, h, icon, state, t, toast } from "./core.js";
import { dialogShell } from "./conversation.js";
import { githubAccess, startGithub } from "./github-access.js";
import * as pd from "./canvas-publish-data.js";
import { STRINGS } from "./i18n.js";
import { sheet } from "./lazy.js";

for (const [lang, strings] of Object.entries(pd.PUB_STRINGS)) Object.assign(STRINGS[lang], strings);
sheet("canvas-publish.css");

const lang = () => (state.prefs?.lang === "en" ? "en" : "fr");
const VERCEL_KEY = "bird.publish.vercel"; // written by the landing page of the tab that connected (publish-done.js)
const listeners = new Set(); // (project, status) after anything changed online
let origin = null; // the chip or the chat card the dialog was opened from

export const onPublished = (fn) => (listeners.add(fn), () => listeners.delete(fn));
const tell = (project, status) => listeners.forEach((fn) => { try { fn(project, status); } catch { /* a listener never breaks the dialog */ } });

async function api(ctx, path, body, { raw = false, method = "POST" } = {}) {
  const r = await fetch(path, {
    method,
    headers: { ...ctx.headers(), ...(body ? { "Content-Type": "application/json" } : {}) },
    ...(body ? { body: JSON.stringify({ lang: lang(), ...body }) } : {}),
    cache: "no-store",
  });
  if (!r.ok) {
    let detail = {};
    try { detail = (await r.json()).detail || {}; } catch { /* not JSON */ }
    // only a sentence the server wrote for this person is shown (a code and its message); anything else is ours
    if (typeof detail.code !== "string" || typeof detail.message !== "string") detail = {};
    const err = new Error(detail.message || t("pub.err"));
    Object.assign(err, { code: detail.code || `http_${r.status}`, status: r.status, detail });
    throw err;
  }
  return raw ? r : r.json();
}

export const statusOf = (ctx) => api(ctx, "/api/publish/status", { project: ctx.project });

const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter(Boolean)); // (a null child would be written as text)
const link = (text, onclick, k) => h("button", { type: "button", class: "pb-link", "data-k": k, text, onclick });
const ext = (text, href, cls = "pb-link") => h("a", { class: cls, href, target: "_blank", rel: "noopener noreferrer", text });
const closeBtn = (dialog) =>
  h("button", { type: "button", class: "btn btn-quiet btn-icon btn-small cx-dialog-x", "aria-label": t("pub.close"), title: t("pub.close"), "data-k": "pub-close", onclick: () => dialog.close() }, icon("cross"));

function shell(title) {
  const dialog = dialogShell("pb-dialog", title);
  const heading = h("h2", { class: "cx-dialog-title", id: "pb-title", text: title });
  const body = h("div", { class: "pb-body" });
  dialog.setAttribute("aria-labelledby", "pb-title");
  dialog.removeAttribute("aria-label");
  dialog.append(h("header", { class: "cx-dialog-head" }, heading, closeBtn(dialog)), body);
  const from = document.activeElement;
  origin = from?.closest?.(".cv-pubslot, .cv-pubstrip") || origin;
  dialog.returnTo = from;
  // a publication redraws the chip that opened the dialog: the focus goes back to the button that replaced it
  dialog.addEventListener("close", () => {
    if ((from?.isConnected && from !== document.body) || document.querySelector("dialog[open]")) return;
    ((origin?.isConnected ? origin : document.querySelector(".cv-pubslot"))?.querySelector("button, a"))?.focus();
  });
  document.body.append(dialog);
  dialog.showModal();
  return { dialog, body, title: (text) => (heading.textContent = text) };
}

/**
 * ``ctx``: {project, headers(), name?}. ``head``: a version already published, to put back online
 * (« Revenir à cette version »). ``card``: go straight to the card when everything needed is connected.
 */
/** « Gérer »: what is online for this app, its versions and its settings (canvas-publish-manage.js, on first use). */
export const openManage = async (ctx, opts) =>
  (await import("./canvas-publish-manage.js")).openManage(ctx, { api, tell, shell, openPublish }, opts);

export async function openPublish(ctx, { head = "", card = false } = {}) {
  const ui = shell(t("pub.title"));
  const { dialog, body } = ui;
  const flow = { waiting: "", note: null, keep: null, name: "", st: null, status: null, github: null, fromHere: false };

  function storage(e) {
    if (!dialog.open) return;
    if (e.key === VERCEL_KEY && e.newValue) {
      let got = {};
      try { got = JSON.parse(e.newValue); } catch { /* ignore */ }
      flow.waiting = "";
      flow.note = got.error ? { line: "vercel", kind: pd.noteOf(got.error) } : null;
      refresh();
    }
    if (e.key === "bird.github.connected" && e.newValue) {
      flow.waiting = "";
      flow.fromHere = true;
      refresh();
    }
  }
  window.addEventListener("storage", storage);
  dialog.addEventListener("close", () => window.removeEventListener("storage", storage), { once: true });

  const busy = () => put(body, h("p", { class: "pb-note", role: "status", text: t("pub.loading") }));

  async function github() {
    try {
      const access = await githubAccess(ctx.headers());
      if (!access.connection) return { offered: access.oauth, connected: false };
      const me = await api(ctx, "/api/code/github/connect", { sealed: access.connection.sealed });
      return { offered: true, connected: !!me.login, login: me.login || "", sealed: access.connection.sealed };
    } catch {
      return { offered: false, connected: false };
    }
  }

  async function refresh() {
    busy();
    try {
      const [status, gh] = await Promise.all([statusOf(ctx), github()]);
      if (!dialog.open) return;
      flow.status = status;
      flow.github = gh;
      if (gh.connected && !flow.st) {
        try { flow.st = await api(ctx, "/api/code/project/state", { project: ctx.project }); } catch { flow.st = null; }
      }
      if (!status.signed) return account();
      const live = status.publication && status.publication.state !== "offline";
      if (status.vercel?.connected && (card || head || live) && !flow.note) return prepare();
      lines();
    } catch (e) {
      if (!dialog.open) return;
      failure(e.detail?.message || t("pub.err"), refresh);
    }
  }

  function failure(text, again) {
    const retry = h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-retry", text: t("pub.retry"), onclick: again });
    put(body, h("p", { class: "pb-note", role: "alert", text }), h("div", { class: "pb-acts" }, retry));
    retry.focus();
  }

  function account() {
    const go = h("button", {
      type: "button", class: "btn btn-primary", "data-k": "pub-account", text: t("pub.account.go"),
      onclick: () => {
        dialog.close();
        document.getElementById("btn-signin-top")?.click();
      },
    });
    put(body, h("p", { class: "pb-sub", text: t("pub.account") }), h("div", { class: "pb-acts" }, go));
    go.focus();
  }

  function connectVercel() {
    flow.waiting = "vercel";
    flow.note = null;
    try { localStorage.removeItem(VERCEL_KEY); } catch { /* storage off: « Réessayer » re-reads the server */ }
    window.open("/api/publish/vercel/oauth/start", "_blank", "noopener");
    lines();
  }

  function connectGithub() {
    flow.waiting = "github";
    try { startGithub("publish"); } catch { flow.waiting = ""; }
    lines();
  }

  function target() {
    const name = flow.name || flow.status?.publication?.name || pd.tidyName(flow.status?.name || ctx.name || "") || "app-bird";
    return pd.githubTarget(flow.st, flow.github?.login, name);
  }

  function lines() {
    ui.title(t("pub.title"));
    const { status, github: gh } = flow;
    const tg = gh?.connected ? target() : null;
    if (flow.keep === null) flow.keep = !!(gh?.connected && (flow.st?.github?.full_name || flow.fromHere));
    const list = pd.linesOf({ vercel: status.vercel, waiting: flow.waiting,
      github: { ...gh, repo: tg ? tg.full || tg.repo : "", existing: !!tg?.existing } });
    let first = null;
    const rows = list.map((l) => {
      const step = h("span", { class: "pb-step", "aria-hidden": "true" }, l.done ? icon("check") : String(l.n));
      const name = h("span", { class: "pb-name" }, t(l.id === "vercel" ? "pub.l1" : "pub.l3"), l.optional && !l.done && h("span", { class: "pb-tag", text: t("pub.optional") }));
      const text = h("div", { class: "pb-text" }, name);
      const li = h("li", { class: `pb-line${l.done ? " is-done" : ""}`, "data-line": l.id }, step, text);
      if (l.id === "vercel") {
        if (l.done) {
          text.append(h("span", { class: "pb-state" }, h("span", { class: "pb-ok", text: t("pub.connected") }),
            l.team ? ` · ${t("pub.team", { team: l.team })}` : "", " · ", link(t("pub.change"), connectVercel, "pub-vercel-change")));
        } else {
          text.append(h("span", { class: "pb-what" }, t("pub.l1.what"), " ", ext(t("pub.terms"), pd.TERMS)));
          const btn = h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-vercel", text: t(flow.note?.kind === "lost" ? "pub.reconnect" : flow.note ? "pub.retry" : "pub.l1.connect"), onclick: connectVercel });
          li.append(btn);
          first ||= btn;
        }
        if (l.waiting) li.append(h("p", { class: "pb-wait", role: "status", text: t("pub.l1.wait") }));
        if (flow.note?.line === "vercel" && !l.waiting) li.append(h("p", { class: "pb-wait is-bad", role: "alert", text: t({ declined: "pub.declined", lost: "pub.lost" }[flow.note.kind] || "pub.unlinked") }));
      } else if (l.done) {
        const box = h("input", { type: "checkbox", checked: flow.keep, "data-k": "pub-github-keep", onchange: (e) => (flow.keep = e.target.checked) });
        text.append(h("span", { class: "pb-state" }, h("span", { class: "pb-ok", text: t("pub.connected") }), l.login ? ` · ${l.login}` : ""),
          h("label", { class: "pb-check" }, box, h("span", { text: t("pub.l3.keep", { repo: l.existing ? l.repo : t("pub.l3.new", { repo: l.repo }) }) })));
      } else {
        text.append(h("span", { class: "pb-what", text: t("pub.l3.what") }));
        li.append(h("button", { type: "button", class: "btn btn-outline", "data-k": "pub-github", text: t("pub.l3.connect"), onclick: connectGithub }));
        if (l.waiting) li.append(h("p", { class: "pb-wait", role: "status", text: t("pub.l1.wait") }));
      }
      return li;
    });
    const facts = h("dl", { class: "pb-facts", id: "pb-facts", hidden: true },
      ...["free", "cost", "sees"].flatMap((k) => [h("dt", { text: t(`pub.fact.${k}`) }), h("dd", { text: t(`pub.fact.${k}.v`) })]),
      h("dd", { class: "pb-facts-link" }, ext(t("pub.terms"), pd.TERMS)));
    const more = h("button", { type: "button", class: "pb-link", "aria-expanded": "false", "aria-controls": "pb-facts", "data-k": "pub-facts", text: t("pub.foot.what"),
      onclick: () => {
        facts.hidden = !facts.hidden;
        more.setAttribute("aria-expanded", String(!facts.hidden));
      } });
    const go = h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-continue", text: t("pub.continue"), disabled: !pd.ready(list), onclick: prepare });
    const cancel = h("button", { type: "button", class: "btn btn-outline", "data-k": "pub-cancel", text: t("pub.cancel"), onclick: () => dialog.close() });
    put(body, 
      h("p", { class: "pb-sub", text: t("pub.sub") }),
      h("ol", { class: "pb-lines" }, rows),
      h("div", { class: "pb-foot" }, more),
      facts,
      pd.ready(list) && h("div", { class: "pb-acts" }, cancel, go),
    );
    (pd.ready(list) ? go : first || more).focus();
  }

  async function prepare() {
    busy();
    // « code: false » only when the person unticked the box: a linked repository gets each published version
    const want = { project: ctx.project, ...(flow.name ? { name: flow.name } : {}), ...(head ? { head } : {}), ...(flow.keep === false ? { code: false } : {}) };
    try {
      const got = await api(ctx, "/api/publish/prepare", want);
      if (!dialog.open) return;
      let code = null;
      // a repository the server took in charge (``route.repo``: the project is linked and the account's GitHub
      // connection answers) is pushed by the server, which knows the commits it may build on; from here only
      // what it left alone, as before: a new repository, once the app is online
      if (flow.keep && flow.github?.connected && !head && !got.route?.repo) {
        const tg = pd.githubTarget(flow.st, flow.github.login, got.name);
        const ask = { project: ctx.project, sealed: flow.github.sealed, mode: tg.mode, repo: tg.repo, private: true, branch: tg.branch, base: tg.base, pr: false };
        try {
          code = { ask, card: await api(ctx, "/api/code/github/prepare", ask) };
        } catch (e) {
          code = { ask, error: e.detail?.message || t("pub.err") };
        }
        if (!dialog.open) return;
      }
      cardStep(want, got, code);
    } catch (e) {
      if (!dialog.open) return;
      if (e.code === "vercel_required" || e.code === "vercel_lost") {
        flow.note = e.code === "vercel_lost" ? { line: "vercel", kind: "lost" } : null;
        flow.status = { ...flow.status, vercel: { connected: false } };
        return lines();
      }
      failure(e.detail?.message || t("pub.err"), prepare);
    }
  }

  function cardStep(want, card, code) {
    ui.title(t("pub.card"));
    const ticks = [];
    const acks = () => ticks.filter((b) => b.checked).map((b) => b.value);
    const publish = h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-go" }, icon("upload"),
      h("span", { text: t(card.rollback ? "pub.go.back" : card.mode === "update" ? "pub.go.next" : "pub.go") }));
    const sync = () => (publish.disabled = !pd.canPublish(card, acks()));
    const row = (k, ...dd) => h("div", { class: "pb-row" }, h("dt", { text: t(k) }), h("dd", null, ...dd));
    const addr = h("code", { class: "pb-mono", text: card.address });
    const addrRow = row("pub.card.address", addr,
      card.mode === "new" && [" · ", link(t("pub.card.edit"), () => rename(), "pub-name-edit")],
      h("small", { text: t("pub.card.visible") }), !card.address_final && h("small", { text: t("pub.card.address.soon") }));
    function rename() {
      const input = h("input", { class: "pb-input", type: "text", maxlength: "52", value: card.name, "aria-label": t("pub.card.name"), autocapitalize: "none", spellcheck: "false", "data-k": "pub-name",
        oninput: () => {
          input.value = pd.tidyName(input.value);
          ok.disabled = !pd.validName(input.value);
        } });
      const ok = h("button", { type: "submit", class: "btn btn-outline btn-small", "data-k": "pub-name-ok", text: t("pub.card.name.ok") });
      const form = h("form", { class: "pb-name-form", onsubmit: (e) => {
        e.preventDefault();
        if (!pd.validName(input.value)) return;
        flow.name = input.value;
        prepare();
      } }, input, h("span", { class: "pb-mono", text: ".vercel.app" }), ok);
      addrRow.querySelector("dd").replaceChildren(form);
      input.focus();
      input.select();
    }
    const n = card.count;
    const rows = [
      addrRow,
      row("pub.card.files", t(n === 1 ? "pub.card.files.one" : "pub.card.files.n", { n, size: pd.sizeText(card.bytes, lang()) }),
        card.changed > 0 && card.mode === "update" && h("small", { text: t(card.changed === 1 ? "pub.card.changes.one" : "pub.card.changes", { n: card.changed }) }),
        h("details", { class: "pb-files" }, h("summary", { text: t("pub.card.files.list") }), h("ul", null, card.files.map((p) => h("li", null, h("code", { text: p })))))),
      row("pub.card.version", t("pub.card.version.v", { n: card.version, message: card.message || "—" }),
        card.rollback && h("small", { text: t("pub.card.rollback", { n: card.rollback }) })),
    ];
    if (code?.card) {
      const c = code.card;
      rows.push(row("pub.card.code", t("pub.card.code.v", { vis: t(c.target.mode === "new" ? "pub.vis.private" : "pub.vis.existing"), repo: c.full_name }), h("small", { text: t("pub.card.code.sub") })));
    } else if (code?.error) {
      rows.push(row("pub.card.code", h("span", { class: "pb-bad", text: code.error })));
    }
    const route = pd.routeOf(card);
    rows.push(row("pub.card.route", h("span", { "data-k": "pub-route", "data-route": route.kind, text: t(route.title, route.names) }),
      h("small", { text: route.sub ? t(route.sub, route.names) : route.message }),
      route.also.length > 0 && h("small", { text: t("pub.route.also", { list: route.also.join(", ") }) })));
    rows.push(row("pub.m.where", card.team ? t("pub.card.where.v", { team: card.team }) : t("pub.card.where.plain"), card.other && h("small", { class: "pb-bad", text: t("pub.card.other") })));
    rows.push(row("pub.card.cost", t("pub.card.cost.v"), " ", ext(t("pub.terms"), pd.TERMS), h("small", { text: t("pub.card.cost.sub") })));
    const tick = (value, label) => {
      const box = h("input", { type: "checkbox", value, "data-k": `pub-ack-${value}`, onchange: sync });
      ticks.push(box);
      return h("label", { class: "pb-check" }, box, h("span", { text: label }));
    };
    const more = (n) => (n > 0 ? t(n === 1 ? "pub.more.one" : "pub.more", { n }) : "");
    const fileList = (items) => {
      const { shown, rest } = pd.cut(items, 8);
      return h("ul", { class: "pb-warn-list" }, shown.map((x) => h("li", null, h("code", { text: x.path }))), rest > 0 && h("li", { text: more(rest) }));
    };
    const hid = pd.cut(card.hidden, 4);
    const warns = [];
    if (card.blocked?.length) {
      const supa = card.blocked.some((b) => b.why === "supabase_secret");
      warns.push(h("div", { class: "pb-warn is-block", role: "alert" }, h("p", { class: "pb-warn-title" }, icon("alert"), h("span", { text: t(supa ? "pub.blocked.supabase" : card.blocked.length > 1 ? "pub.blocked.n" : "pub.blocked") })), fileList(card.blocked)));
    }
    const execs = t(card.report?.executables?.length === 1 ? "pub.execs.one" : "pub.execs");
    if (card.report?.executables?.length)
      warns.push(h("div", { class: "pb-warn", role: "group", "aria-label": execs }, h("p", { class: "pb-warn-title" }, icon("alert"), h("span", { text: execs })), fileList(card.report.executables), tick("executables", t("pub.execs.ack"))));
    const status = h("p", { class: "pb-note", role: "status" });
    const cancel = h("button", { type: "button", class: "btn btn-outline", "data-k": "pub-cancel", text: t("pub.cancel"), onclick: () => dialog.close() });
    publish.addEventListener("click", () => !publish.disabled && run(want, card, code?.card ? code : null, acks()));
    sync();
    put(body, 
      h("dl", { class: "pb-card" }, rows),
      card.hidden?.length > 0 && h("p", { class: "pb-valid", text: t("pub.card.hidden", { list: [...hid.shown, more(hid.rest)].filter(Boolean).join(", ") }) }),
      ...warns,
      h("p", { class: "pb-valid", text: t("pub.card.valid") }),
      status,
      h("div", { class: "pb-acts" }, cancel, publish),
    );
    (ticks[0] || (publish.disabled ? cancel : publish)).focus();
  }

  async function run(want, card, code, ack) {
    ui.title(t("pub.working"));
    let steps = pd.stepsFor(!!code, card.steps);
    const notes = []; // what did not go as the card said, in the server's own sentences
    const list = h("ol", { class: "pb-steps", "aria-label": t("pub.working") });
    const live = h("p", { class: "sr-only", role: "status", "aria-live": "polite" });
    let said = "";
    const draw = () => {
      list.replaceChildren(...steps.map((s) => h("li", { class: `is-${s.state}`, "data-step": s.id },
        h("span", { class: "pb-dot", "aria-hidden": "true" }, s.state === "ok" ? icon("check") : s.state === "failed" ? icon("cross") : s.state === "skip" ? icon("alert") : null),
        h("span", { text: t(`pub.step.${s.id}`) }),
        h("small", { class: "num", text: s.state === "failed" ? t("pub.step.failed") : s.state === "skip" ? t("pub.step.skipped") : s.state !== "wait" && s.total ? t("pub.step.of", { done: s.done, total: s.total }) : "" }))));
      const now = steps.find((s) => s.state === "run");
      if (now && now.id !== said) live.textContent = t(`pub.step.${(said = now.id)}`);
    };
    draw();
    put(body, list, live);
    let end = null;
    try {
      const res = await api(ctx, "/api/publish/run", { ...want, confirm: card.confirm, ack }, { raw: true });
      const read = pd.lineReader();
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      for (;;) {
        const { value, done } = await reader.read();
        for (const ev of read(done ? "\n" : dec.decode(value, { stream: true }))) {
          if (ev.done || ev.error) end = ev;
          if (typeof ev.note?.message === "string") notes.push(ev.note.message);
          steps = pd.applyEvent(steps, ev);
        }
        draw();
        if (done) break;
      }
    } catch (e) {
      if (!dialog.open) return toast(e.detail?.message || t("pub.err"), "error"); // closed meanwhile: said on the page
      if (e.code === "confirm_stale" || e.code === "confirm_invalid") return stale(e.detail?.message || t("pub.stale"));
      if (e.code === "vercel_lost") {
        flow.note = { line: "vercel", kind: "lost" };
        flow.status = { ...flow.status, vercel: { connected: false } };
        return lines();
      }
      end = { error: { message: e.detail?.message || t("pub.err"), code: e.code } };
    }
    if (end?.publication) tell(ctx.project, { publication: end.publication, behind: 0 });
    if (!end?.done) {
      const error = typeof end?.error?.message === "string" ? end.error : { message: t("pub.err") };
      return dialog.open ? failed(error, end?.publication, list, notes) : toast(error.message, "error");
    }
    let saved = null;
    if (code) {
      steps = pd.applyEvent(steps, { step: "code", state: "run" });
      draw();
      try {
        const got = await api(ctx, "/api/code/github/publish", { ...code.ask, confirm: code.card.confirm, ack: code.card.ack });
        saved = { repo: got.full_name, url: got.url };
        steps = pd.applyEvent(steps, { step: "code", state: "done" });
      } catch (e) {
        saved = { error: e.detail?.message || t("pub.err") };
        steps = pd.applyEvent(steps, { step: "code", state: "failed" });
      }
      draw();
    }
    const pushed = end.publication.github;
    if (!saved && pushed?.repo) saved = { repo: pushed.repo, git: end.route === "git" };
    if (dialog.open) return done(end.publication, saved, list, notes);
    // the dialog was closed while publishing: the outcome is said on the page, with the address
    toast(t("pub.toast.done", { host: end.publication.host }), "info", { action: { label: t("pub.manage"), run: () => openManage(ctx) } });
    if (saved?.error) toast(t("pub.code.failed", { why: saved.error }), "error");
    notes.forEach((text) => toast(text, "info"));
  }

  function stale(text) {
    ui.title(t("pub.card"));
    const again = h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-refresh", text: t("pub.refresh"), onclick: prepare });
    put(body, h("p", { class: "pb-note", role: "alert", text }), h("div", { class: "pb-acts" }, again));
    again.focus();
  }

  const noteList = (notes) => (notes || []).map((text) => h("p", { class: "pb-note pb-aside", "data-k": "pub-note", text }));

  function failed(error, pub, list, notes) {
    ui.title(t("pub.failed"));
    const acts = [];
    const prev = pub?.versions?.find((v) => v.verified && v.n !== pub.current);
    if (error.code === "verify_failed" && prev)
      acts.push(h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-prev", text: t("pub.back.prev"), onclick: () => { head = prev.head; prepare(); } }));
    else if (error.code === "vercel_scope")
      acts.push(ext(t("pub.scope.open"), "https://vercel.com/dashboard/integrations", "btn btn-primary"));
    else if (error.code === "vercel_name_taken")
      acts.push(h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-name-next", text: t("pub.retry"), onclick: () => { flow.name = error.hint || ""; prepare(); } }));
    else acts.push(h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-retry", text: t("pub.retry"), onclick: prepare }));
    put(body, list, noteList(notes), h("p", { class: "pb-note is-bad", role: "alert", text: error.message }), h("div", { class: "pb-acts" }, ...acts));
    announce(error.message);
    acts[0].focus();
  }

  function done(pub, saved, list, notes) {
    ui.title(t("pub.done"));
    const open = h("a", { class: "btn btn-primary", href: pub.url, target: "_blank", rel: "noopener noreferrer", "data-k": "pub-open" }, h("span", { text: t("pub.open") }));
    const copy = h("button", { type: "button", class: "btn btn-outline", "data-k": "pub-copy", onclick: (e) => copyText(pub.url, t("pub.copied"), { button: e.currentTarget }) }, icon("copy"), h("span", { text: t("pub.copy") }));
    put(body, 
      h("p", { class: "pb-done", role: "status" }, h("span", { class: "pb-step", "aria-hidden": "true" }, icon("check")), h("span", null, h("a", { class: "pb-url", href: pub.url, target: "_blank", rel: "noopener noreferrer", text: pub.host }), h("small", { text: t("pub.done.sub") }))),
      list,
      saved?.repo && h("p", { class: "pb-note", "data-k": "pub-done-code", text: t(saved.git ? "pub.done.git" : "pub.done.code", { repo: saved.repo }) }),
      noteList(notes),
      saved?.error && h("p", { class: "pb-note is-bad", role: "alert", text: t("pub.code.failed", { why: saved.error }) }),
      h("div", { class: "pb-acts pb-lead" }, open, copy,
        h("button", { type: "button", class: "btn btn-outline", "data-k": "pub-manage", text: t("pub.manage"), onclick: () => { dialog.close(); openManage(ctx); } })),
    );
    announce(t("pub.done"));
    open.focus();
  }

  await refresh();
  return dialog;
}
