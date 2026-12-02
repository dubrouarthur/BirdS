// « Se connecter au Bird local »: the chat on the user's own machine (docs/LOCAL.md). The settings choice and its
// connect flow, the « Bird local ne répond pas » card, the pairing dialog of the page served locally, the routing of
// the page's requests. The logic without the DOM is in local-data.js.
import {
  $,
  activeMode,
  button,
  copyText,
  h,
  icon,
  localBase,
  localPair,
  onLocalOrigin,
  savePrefs,
  state,
  store,
  t,
  toast,
} from "./core.js";
import { STRINGS } from "./i18n.js";
import { LOCAL_CMDS, LOCAL_STRINGS } from "./local-i18n.js";
import * as L from "./local-data.js";
import { betaAllowed, betaClosed, installTicket, leaveBetaStrip, renderBetaStrip } from "./beta.js"; // closed beta

for (const [lang, strings] of Object.entries(LOCAL_STRINGS)) Object.assign(STRINGS[lang], strings);

const hostOf = (base) => String(base || "").replace(/^https?:\/\//, "");
export const localPort = () => state.health?.local_bird?.port || L.DEFAULT_PORT;
/** The hosted page offers Bird local (its CSP lets it reach the loopback port). */
// in the closed beta (beta.js), a browser that already used Bird local keeps it; others are offered nothing to install
export const localOffered = () =>
  !onLocalOrigin() && L.offeredBy(state.health?.local_bird, localKnown());

// ------------------------------------------------------------------ routing of the page's requests

let installed = false;
/** Every fetch of the page goes through routeRequest: in « Bird local » mode, /api/* goes to the user's machine. */
export function installRouting() {
  if (installed || typeof globalThis.fetch !== "function") return;
  installed = true;
  const original = globalThis.fetch.bind(globalThis);
  globalThis.fetch = (input, init) => {
    const ctx = { mode: activeMode(), base: localBase(), code: localPair.get(), onLocal: onLocalOrigin() };
    const routed = L.routeRequest(input, init || {}, ctx);
    return original(routed.input, routed.init);
  };
  // the hosted chat opened by the installer (#bird-local=PORT:SECRET, the pairing secret in the fragment, which no
  // server sees): connected at once, nothing to type, the person stays on this page; only the port this
  // deployment's CSP allows. The secret is kept on this device (« Oublier la clé » removes it): Bird local refuses
  // every call without it, whatever the origin
  const link = L.linkFromHash(location.hash);
  const onThatBird = link && L.isLoopback(location.hostname) && String(link.port) === location.port;
  if (link) {
    history.replaceState(null, "", location.pathname + location.search);
    if (!onThatBird && link.port === localPort()) {
      // checked before anything changes: the page switches to Bird local (and keeps the link's key) only once it
      // answered to that key; a crafted link (a mail, another page) never replaces a key that works
      if (link.code) pendingKey.set(link.code);
      state.localLinkPending = true;
    } else if (!onThatBird) {
      state.localLinkOtherPort = link.port; // this page can only reach the default port: say where Bird is
    }
  }
  // scripts/bird_local.py --open-local opens http://127.0.0.1:8765/#pair=SECRET: kept for this tab, the address bar
  // cleaned at once
  if (L.isLoopback(location.hostname)) {
    const code = L.codeFromHash(location.hash);
    if (code) {
      localPair.set(code, false);
      history.replaceState(null, "", location.pathname + location.search);
    }
  }
}

/** Pictures in an event of a local turn are served by the local Bird. */
export const localizeEvent = (event) => L.localizeAssets(event, localBase());

/** Refresh what the paired local Bird says about itself (model, measured energy). Quiet on failure. */
export async function refreshLocal() {
  if (activeMode() !== "local") return null;
  try {
    const r = await fetch(`${localBase()}/api/health`, {
      headers: { "X-Bird-Pair": localPair.get() || "" },
      mode: "cors",
      credentials: "omit",
      cache: "no-store",
      targetAddressSpace: "loopback",
    });
    const body = await r.json();
    if (body?.bird_local?.paired) {
      state.localHealth = { ...body.bird_local, energy: body.energy, base: localBase() };
      return state.localHealth;
    }
  } catch {
    /* not running: the turn's error card says what to do */
  }
  return null;
}

// ------------------------------------------------------------------ « Bird local ne répond pas »

function commandRow(cmd) {
  return h(
    "div",
    { class: "local-cmd" },
    // one unbreakable piece per word: at 360 px the command wraps between words, never inside « --port »
    h("code", null, cmd.split(" ").flatMap((w, i) => [i ? " " : "", h("span", { class: w.length > 48 ? "local-tok local-tok-long" : "local-tok", text: w })])),
    button("btn-quiet btn-icon btn-small", "copy", t("local.copy"), async () => {
      if (await copyText(cmd)) toast(t("local.copied"), "ok");
    }),
  );
}

/** The three developer steps (vLLM, then Bird local, then the code): kept behind « Installation manuelle ». */
function manualSteps(port) {
  const step = (n, title, extra) =>
    h(
      "li",
      { class: "local-step" },
      h("span", { class: "local-step-n", "aria-hidden": "true", text: String(n) }),
      h("div", { class: "local-step-body" }, h("strong", { text: title }), extra),
    );
  return h(
    "details",
    { class: "local-manual" },
    h("summary", { text: t("local.inst.manual") }),
    h(
      "ol",
      { class: "local-steps" },
      step(1, t("local.step1"), commandRow(LOCAL_CMDS.vllm)),
      step(2, t("local.step2"), commandRow(port === L.DEFAULT_PORT ? LOCAL_CMDS.bird : `${LOCAL_CMDS.bird} --port ${port}`)),
      step(3, t("local.step3")),
    ),
    h("p", { class: "local-perm", text: t("local.perm") }),
  );
}

/** One command for the visitor's system (Windows / Mac / Linux, detected, switchable), never a raw error. */
function installBlock() {
  let os = L.osOf(globalThis.navigator?.userAgent);
  const cmd = h("div");
  const where = h("p", { class: "local-where" });
  const tabs = ["windows", "mac", "linux"].map((k) =>
    h("button", { type: "button", class: "local-os", "data-os": k, text: t(`local.inst.${k}`) }),
  );
  const show = () => {
    for (const b of tabs) b.setAttribute("aria-pressed", String(b.dataset.os === os));
    if (!betaAllowed()) cmd.replaceChildren(commandRow(L.installCommand(os, globalThis.location?.origin)));
    else {
      // the closed beta: the command carries a short-lived install ticket of this person, asked for here
      cmd.replaceChildren(h("p", { class: "local-where", text: t("beta.ticket.wait") }));
      installTicket().then((tk) =>
        cmd.replaceChildren(
          tk ? commandRow(L.installCommand(os, globalThis.location?.origin, tk)) : h("p", { class: "local-where", role: "alert", text: t("beta.ticket.none") }),
        ),
      ); // prettier-ignore
    }
    where.replaceChildren(
      ...[
        h("span", { text: t(`local.inst.where.${os}`) }),
        os === "mac" && h("span", { class: "local-note", text: ` ${t("local.inst.note.mac")}` }),
      ].filter(Boolean),
    ); // replaceChildren prints false or null as text: only nodes
  };
  for (const b of tabs) b.addEventListener("click", () => ((os = b.dataset.os), show()));
  show();
  return h("div", { class: "local-install" }, h("div", { class: "local-oses", role: "group", "aria-label": t("local.inst.title") }, tabs), cmd, where);
}

/** Bird local is not there yet: install or start it with one command; the page keeps looking on its own. */
export function unreachableCard({ onRetry, onOff, port = localPort(), compact = false, waiting = false } = {}) {
  return h(
    "div",
    { class: `local-down${compact ? " local-compact" : ""}`, role: "status", "data-local": "down" },
    h(
      "div",
      { class: "local-down-head" },
      icon("monitor"),
      h(
        "div",
        null,
        h("strong", { text: t(compact ? "local.down.title" : "local.inst.title") }),
        h("p", { text: t("local.inst.p") }),
      ),
    ),
    installBlock(),
    waiting && h("p", { class: "local-searching local-waiting" }, h("span", { class: "spinner", "aria-hidden": "true" }), t("local.inst.wait")),
    // Safari never reaches the loopback from an https page: say where to go instead
    L.isSafari(globalThis.navigator?.userAgent) && h("p", { class: "local-perm", "data-local": "safari", text: t("local.safari") }),
    localActions(waiting ? null : onRetry, onOff),
    manualSteps(port),
  );
}

const localActions = (onRetry, onOff) =>
  h(
    "div",
    { class: "local-actions" },
    onRetry && button("btn-primary btn-small", "retry", t("local.retry"), onRetry, { "data-act": "local-retry" }),
    onOff && button("btn-outline btn-small", null, t("local.disconnect"), onOff, { "data-act": "local-off" }),
  );

/** Bird local answers but its model server (vLLM) does not: the one command to start it again, never a raw error. */
export function modelDownCard({ onRetry, onOff } = {}) {
  return h(
    "div",
    { class: "local-down local-compact", role: "status", "data-local": "model-down" },
    h(
      "div",
      { class: "local-down-head" },
      icon("monitor"),
      h("div", null, h("strong", { text: t("local.model.title") }), h("p", { text: t("local.model.p") })),
    ),
    commandRow(LOCAL_CMDS.vllm),
    localActions(onRetry, onOff),
  );
}

// ------------------------------------------------------------------ one-click connection, from anywhere

const KNOWN_KEY = "bird.localKnown"; // this browser has used Bird local: the page may look for it on its own
const markKnown = () => {
  try {
    store.set(KNOWN_KEY, "1");
  } catch {
    /* private window: the offer just does not come back */
  }
};
export const localKnown = () => {
  try {
    return store.get(KNOWN_KEY) === "1";
  } catch {
    return false;
  }
};

// the key of the link just opened (#bird-local=PORT:SECRET), for this tab until Bird local answered to it: kept on
// the device only once accepted, so a crafted link (a mail, another page) never replaces a key that works
const PENDING_KEY = "bird.localPairPending";
const pendingKey = {
  get() {
    try {
      return sessionStorage.getItem(PENDING_KEY);
    } catch {
      return null;
    }
  },
  set(value) {
    try {
      if (value) sessionStorage.setItem(PENDING_KEY, L.formatCode(value));
      else sessionStorage.removeItem(PENDING_KEY);
    } catch {
      /* storage blocked: the link's key is not kept, the page asks for the link */
    }
  },
};

/** Connect to the local Bird at base: the link's key first, then the one this browser keeps. The key Bird local
 *  accepts is kept on this device; a refused link key is dropped, the kept key untouched. → L.connect's result. */
export async function connectKeys(base) {
  const linkKey = pendingKey.get();
  const kept = localPair.get();
  const keys = [...new Set([linkKey, kept].filter(Boolean))];
  let r = { ok: false, status: "code" };
  for (const key of keys.length ? keys : [null]) {
    r = await L.connect(globalThis.fetch, base, { code: key });
    if (key && key === linkKey && (r.ok || r.status === "code")) pendingKey.set(null); // answered: accepted or not
    if (r.ok) {
      if (key && key !== kept) localPair.set(key, true);
      return r;
    }
    if (r.status !== "code") return r; // unreachable or an error: the link's key waits for the next look
  }
  return r;
}

/** Find the local Bird and connect to it with the secret this browser keeps. → "ok" | "code" (no secret here yet, or
 *  an old one: the page asks for the link) | "missing". */
export async function useLocal({ onPrefs, quiet = false } = {}) {
  // a phone cannot run Bird local: no look at its network (no local-network permission prompt either); the settings
  // panel says to open the page on a computer (LOC-01; the home tile and the model menu both land here)
  if (L.osOf(globalThis.navigator?.userAgent) === "mobile") return "missing";
  const got = await L.probe(globalThis.fetch, localPort());
  if (got.status !== "found") return "missing";
  const r = await connectKeys(got.base);
  if (r.status === "code") return "code";
  if (!r.ok) return "missing";
  state.prefs.mode = "local";
  state.prefs.localBase = got.base;
  state.localHealth = { ...r.info, energy: got.health?.energy, base: got.base };
  state.localPanel = false;
  markKnown();
  savePrefs();
  if (!quiet) toast(t("local.toast.paired"), "ok");
  onPrefs?.();
  return "ok";
}

/** On the hosted page, for a browser that already used Bird local: if it runs, offer it (never asks the network
 *  permission of a first-time visitor: no look without that history). */
export async function offerLocal({ onPrefs } = {}) {
  if (!localOffered() || activeMode() === "local" || !localKnown()) return;
  const got = await L.probe(globalThis.fetch, localPort(), { timeoutMs: 1500 });
  if (got.status !== "found" || activeMode() === "local") return;
  toast(t("local.offer"), "info", {
    ms: 12000,
    action: { label: t("local.offer.use"), run: () => useLocal({ onPrefs }) },
  });
}

/** The home screen's line about Bird local: « Bird peut aussi tourner sur votre ordinateur » with one-click use, or,
 *  when in use, where the answers come from and the way back. Hidden where Bird local is not offered. */
export function renderLocalStrip({ onPrefs, onSettings } = {}) {
  const el = $("local-strip");
  if (!el) return;
  // a first visit sees the offer too (one click, no code, never a probe until it is clicked): the owner's choice,
  // kept by tests/e2e/bird_local.spec.js
  if (!localOffered()) {
    // the closed beta: « Bird local · bêta fermée · Demander l'accès », never an install command
    el.hidden = !betaClosed();
    if (betaClosed()) renderBetaStrip(el);
    $("starters")?.querySelector(".local-tile")?.remove(); // never a tile that offers what is not offered
    return;
  }
  leaveBetaStrip(el);
  el.hidden = false;
  const on = activeMode() === "local";
  el.classList.toggle("is-on", on);
  const use = async (btn) => {
    btn.disabled = true;
    const r = await useLocal({ onPrefs });
    btn.disabled = false;
    if (r !== "ok") onSettings?.(); // not running yet (the install card) or a code to type: the settings panel
  };
  // on a phone, the same as a tile in the free cell beside « Plus d'outils » (app.css shows one or the other). A
  // phone cannot run Bird local (L.osOf): its tile sends the page's link to a computer instead (share sheet, or copy)
  const phone = L.osOf(globalThis.navigator?.userAgent) === "mobile" && !on;
  const sendLink = async () => {
    const url = `${globalThis.location?.origin || ""}/#reglages-modele`;
    try {
      if (globalThis.navigator?.share) return await globalThis.navigator.share({ title: t("local.share.title"), url });
    } catch (e) {
      if (e?.name === "AbortError") return; // the person closed the share sheet
    }
    if (await copyText(url)) toast(t("local.mobile.copied"), "ok");
  };
  const list = $("starters");
  if (list) {
    list.querySelector(".local-tile")?.remove();
    list.append(
      h(
        "li",
        { class: "local-tile" },
        h(
          "button",
          {
            class: `starter starter-local${on ? " is-on" : ""}${phone ? " is-phone" : ""}`,
            type: "button",
            "data-act": on ? "lt-on" : phone ? "lt-send" : "lt-use",
            ...(phone ? { "aria-label": t("local.tile.phone.aria") } : {}),
            onclick: (e) => (on ? onSettings?.() : phone ? sendLink() : use(e.currentTarget)),
          },
          h("span", { class: "starter-icon" }, icon("monitor")),
          h(
            "span",
            { class: "starter-text" },
            h("span", { class: "starter-title", text: t(phone ? "local.tile.phone.title" : "local.name") }),
            h("span", { class: "starter-desc", text: t(on ? "local.tile.on" : phone ? "local.tile.phone" : "local.tile.p") }),
          ),
        ),
      ),
    );
  }
  el.replaceChildren(
    ...(on
      ? [
          icon("monitor"),
          h("span", { class: "ls-text", text: t("local.home.on") }),
          button("btn-quiet btn-small ls-act", null, t("local.home.off"), () => disconnect(onPrefs), { "data-act": "ls-off" }),
        ]
      : [
          icon("monitor"),
          h("span", { class: "ls-text", text: t("local.home") }),
          button("btn-quiet btn-small ls-act", null, t("local.home.use"), (e) => use(e.currentTarget), { "data-act": "ls-use" }),
        ]),
  );
}

// ------------------------------------------------------------------ Settings → Modèle → Bird local

/** Leave Bird local: the hosted model again. ``forget`` also removes the pairing secret from this browser. */
export function disconnect(onPrefs, { forget = false } = {}) {
  if (forget) localPair.forget();
  state.prefs.mode = "";
  state.localHealth = null;
  state.localPanel = false;
  savePrefs();
  toast(t(forget ? "local.toast.forgot" : "local.toast.off"), "ok");
  onPrefs?.();
}

/** The panel under the « Bird local » choice: connected, or the connect flow (search, code, three steps). */
/** On a phone: one line and the page's link to open on a computer; nothing is probed (LOC-01). */
function phoneLine() {
  const link = `${globalThis.location?.origin || ""}/#reglages-modele`;
  return h(
    "div",
    { class: "local-down local-compact", "data-local": "mobile" },
    h("div", { class: "local-down-head" }, icon("monitor"), h("p", { text: t("local.mobile") })),
    h(
      "div",
      { class: "local-actions" },
      button("btn-outline btn-small", "copy", t("local.mobile.copy"), async () => {
        if (await copyText(link)) toast(t("local.mobile.copied"), "ok");
      }),
    ),
  );
}

// the page looks for Bird local while its card is on screen: 4 s, then 8 s, then 15 s apart, for 10 minutes at most,
// then a « Réessayer » (LOC-01: it used to probe every 4 s for as long as the page stayed open)
export const PROBE_DELAYS = [4000, 4000, 8000, 8000, 15000];
export const PROBE_FOR_MS = 10 * 60 * 1000;
export const probeDelay = (n) => PROBE_DELAYS[Math.min(n, PROBE_DELAYS.length - 1)];

export function localPanel({ onPrefs }) {
  const box = h("div", { class: "local-panel", id: "local-panel", "aria-live": "polite" });
  let found = null; // {base, health}
  if (L.osOf(globalThis.navigator?.userAgent) === "mobile" && activeMode() !== "local") {
    box.append(phoneLine());
    return box;
  }

  const connected = () => {
    const lh = state.localHealth;
    const host = hostOf(lh?.base || localBase());
    box.replaceChildren(
      h(
        "div",
        { class: "local-ok", "data-local": "connected" },
        h("span", { class: "local-ok-mark", "aria-hidden": "true" }, icon("check")),
        h(
          "div",
          null,
          h("strong", { text: t("local.connected") }),
          h("p", { text: lh?.model ? t("local.connected.p", { host, model: lh.model }) : t("local.connected.wait", { host }) }),
        ),
      ),
      h(
        "div",
        { class: "local-actions" },
        button("btn-outline btn-small", null, t("local.disconnect"), () => disconnect(onPrefs), { "data-act": "local-off" }),
        button("btn-quiet btn-small", "trash", t("local.forget"), () => disconnect(onPrefs, { forget: true }), {
          "data-act": "local-forget",
        }),
      ),
    );
    if (!lh?.model) refreshLocal().then((got) => got && box.isConnected && connected());
  };

  const searching = () => {
    box.replaceChildren(h("p", { class: "local-searching", role: "status" }, h("span", { class: "spinner", "aria-hidden": "true" }), t("local.searching")));
  };

  // Bird local answers but this browser has no secret for it (a first visit without the installer's link, a new
  // secret): paste the link once. The secret is never typed; the link the installer opened already did this
  const form = () => {
    const err = h("p", { class: "local-err", id: "local-code-err", role: "alert" });
    const input = h("input", {
      id: "local-code",
      type: "text",
      inputmode: "url",
      autocomplete: "off",
      autocapitalize: "off",
      spellcheck: "false",
      placeholder: `${globalThis.location?.origin || "https://www.askbird.io"}/#bird-local=${localPort()}:…`,
      "aria-describedby": "local-code-hint local-code-err",
    });
    input.addEventListener("input", () => {
      err.textContent = "";
      input.removeAttribute("aria-invalid");
    });
    const remember = h("input", { type: "checkbox", id: "local-remember", checked: true });
    const go = h(
      "button",
      { class: "btn btn-primary", type: "submit", "data-act": "local-connect" },
      icon("monitor"),
      h("span", { class: "btn-label", text: t("local.connect") }),
    );
    const f = h(
      "form",
      { class: "local-form", novalidate: true, "data-local": "pair-form" },
      h(
        "div",
        { class: "field" },
        h("label", { for: "local-code", text: t("local.code") }),
        input,
        h("p", { class: "hint", id: "local-code-hint", text: t("local.code.hint") }),
        err,
      ),
      h("label", { class: "check" }, remember, h("span", null, h("span", { class: "check-title", text: t("local.remember") }))),
      h("div", { class: "local-actions" }, go),
      h("p", { class: "tradeoff" }, icon("shield"), h("span", { text: t("local.privacy") })),
    );
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fail = (key) => {
        err.textContent = t(key);
        input.setAttribute("aria-invalid", "true");
        go.disabled = false;
        go.querySelector(".btn-label").textContent = t("local.connect");
        input.focus();
      };
      const secret = L.secretFrom(input.value);
      if (!secret) return fail("local.err.shape");
      go.disabled = true;
      go.querySelector(".btn-label").textContent = t("local.connecting");
      const out = await L.pair(globalThis.fetch, found.base, secret);
      if (!out.ok) return fail(out.status === "locked" ? "local.err.locked" : out.status === "unreachable" ? "local.err.gone" : "local.err.invalid");
      localPair.set(secret, remember.checked);
      state.prefs.mode = "local";
      state.prefs.localBase = found.base;
      state.localHealth = { ...out.info, energy: found.health?.energy, base: found.base };
      state.localPanel = false;
      markKnown();
      savePrefs();
      toast(t("local.toast.paired"), "ok");
      onPrefs?.();
    });
    const ready = h(
      "div",
      { class: "local-ready", "data-local": "found" },
      h(
        "div",
        { class: "local-ok" },
        h("span", { class: "local-ok-mark", "aria-hidden": "true" }, icon("check")),
        h("div", null, h("strong", { text: t("local.ready.title") }), h("p", { text: t("local.ready.p", { host: hostOf(found.base) }) })),
      ),
      f,
    );
    box.replaceChildren(ready);
  };

  // not there yet: show the install card once, then look again quietly, less and less often, while it is on screen
  let shown = false;
  let tries = 0;
  let since = Date.now();
  const again = () => {
    shown = false;
    tries = 0;
    since = Date.now();
    search();
  };
  const search = async () => {
    if (!shown) searching();
    const got = await L.probe(globalThis.fetch, localPort());
    if (shown && !box.isConnected) return;
    if (got.status === "found") {
      found = got;
      const r = await connectKeys(got.base);
      if (r.ok) {
        state.prefs.mode = "local";
        state.prefs.localBase = got.base;
        state.localHealth = { ...r.info, energy: got.health?.energy, base: got.base };
        state.localPanel = false;
        markKnown();
        savePrefs();
        toast(t("local.toast.paired"), "ok");
        onPrefs?.();
        return;
      }
      form(); // no secret for this Bird in this browser yet: paste the link once
      return;
    }
    if (!shown) {
      box.replaceChildren(
        ...[
          got.status === "not_bird" && h("p", { class: "local-err", role: "alert", text: t("local.notbird", { port: localPort() }) }),
          unreachableCard({ onRetry: search, waiting: true }),
        ].filter(Boolean),
      );
      shown = true;
    }
    if (Date.now() - since > PROBE_FOR_MS) {
      // still not there after 10 minutes: stop looking, a button looks again
      box.replaceChildren(unreachableCard({ onRetry: again, waiting: false }));
      return;
    }
    setTimeout(() => box.isConnected && search(), probeDelay(tries++));
  };

  if (activeMode() === "local") connected();
  else queueMicrotask(search);
  return box;
}

// ------------------------------------------------------------------ the page served by Bird local: pairing

/** On http://127.0.0.1:8765 without the secret (opened by hand): paste the link once, in a small dialog. */
export function openPairDialog(onDone) {
  if ($("local-pair")) return;
  const err = h("p", { class: "local-err", id: "local-pair-err", role: "alert" });
  const input = h("input", {
    id: "local-pair-code",
    type: "text",
    inputmode: "url",
    autocomplete: "off",
    autocapitalize: "off",
    spellcheck: "false",
    placeholder: `${location.origin}/#pair=…`,
    "aria-describedby": "local-pair-err",
  });
  const dlg = h(
    "dialog",
    { id: "local-pair", class: "local-dialog", "aria-labelledby": "local-pair-title" },
    h(
      "form",
      { method: "dialog", class: "local-form", novalidate: true },
      h("div", { class: "local-down-head" }, icon("monitor"), h("div", null,
        h("strong", { id: "local-pair-title", text: t("local.pair.title") }),
        h("p", { text: t("local.pair.p") }))),  // prettier-ignore
      h("div", { class: "field" }, h("label", { for: "local-pair-code", text: t("local.code") }), input, err),
      h("p", { class: "hint", text: t("local.pair.hint") }),
      h("div", { class: "local-actions" }, h("button", { class: "btn btn-primary", type: "submit" }, h("span", { class: "btn-label", text: t("local.pair.go") }))),
    ),
  );
  dlg.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const secret = L.secretFrom(input.value);
    if (!secret) {
      err.textContent = t("local.err.shape");
      input.setAttribute("aria-invalid", "true");
      return;
    }
    const out = await L.pair(globalThis.fetch, location.origin, secret);
    if (!out.ok) {
      err.textContent = t(out.status === "locked" ? "local.err.locked" : "local.err.invalid");
      input.setAttribute("aria-invalid", "true");
      input.focus();
      return;
    }
    localPair.set(secret, false);
    dlg.close();
    dlg.remove();
    onDone?.();
  });
  dlg.addEventListener("cancel", (e) => e.preventDefault()); // nothing works without the secret
  document.body.append(dlg);
  dlg.showModal();
  input.focus();
}

// ------------------------------------------------------------------ footprint

/** One line on the Empreinte page: in Bird local, energy is measured or estimated on the user's machine. */
export function footprintNote() {
  const local = activeMode() === "local" ? state.localHealth : onLocalOrigin() ? state.health?.bird_local : null;
  if (!local) return null;
  const measured = local.measured || state.health?.energy?.measured;
  return h("p", { class: "local-fp", "data-local": "footprint" }, icon("monitor"), h("span", { text: t(measured ? "local.fp.measured" : "local.fp.estimated") }));
}
