// « Bird est en bêta »: the dialog shown when every hosted model is switched off in the console (beta-pause-data.js
// says when and with which words). A native modal <dialog>: the page behind is inert (the focus stays inside),
// Escape and « Fermer » close it, the focus goes back where it was. The brand film plays muted and looped, from
// Bird's own origin, fetched only now (preload="none"); with « réduire les animations » it waits on its poster
// with a play button. « Nous écrire » turns the same dialog into a contact form (never a second dialog on top):
// message, optional reply address and name, a hidden field for bots; POST /api/contact (birds/web/contact.py), which
// stores the message for the owner's console and e-mails it to him. His address is never in this page. Styles:
// beta-pause.css, loaded with this file.

import { legalLinks } from "./account-data.js";
import { h, state } from "./core.js";
import { BETA_FILM, CONTACT, betaText, checkContact, contactCount, contactErrorKey, filmAutoplay } from "./beta-pause-data.js";

let dialog = null;
// what the person typed, kept while the page lives: closing the dialog (Escape) never loses a message
const draft = { message: "", email: "", name: "" };

function sheet() {
  const href = new URL("./beta-pause.css", import.meta.url).href; // versioned like this file (birds/web/assets.py)
  if (document.querySelector(`link[href="${href}"]`)) return Promise.resolve();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  const done = new Promise((resolve) => {
    link.addEventListener("load", resolve, { once: true });
    link.addEventListener("error", resolve, { once: true });
    setTimeout(resolve, 1500);
  });
  document.head.append(link);
  return done;
}

const reduced = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function film(w) {
  const auto = filmAutoplay(reduced());
  const video = h("video", {
    class: "bp-video",
    src: new URL(`./${BETA_FILM.src}`, import.meta.url).href,
    poster: new URL(`./${BETA_FILM.poster}`, import.meta.url).href,
    muted: true,
    playsinline: true,
    loop: true,
    autoplay: auto,
    controls: auto, // waiting on its poster: only the big « Lire le film », the controls come with the first play
    preload: "none",
    width: "960",
    height: "540",
    "aria-label": w.film,
    "aria-describedby": "bp-film-desc",
  });
  video.muted = true; // the attribute alone is not enough for every browser's autoplay rule
  const play = h("button", { class: "bp-play", type: "button", "aria-label": w.play },
    h("span", { class: "bp-play-icon", "aria-hidden": "true" }),
    h("span", { class: "bp-play-label", text: w.play })); // prettier-ignore
  play.addEventListener("click", () => {
    video.play().catch(() => {});
    video.focus({ preventScroll: true });
  });
  const sync = () => {
    play.hidden = !video.paused || video.controls;
    if (!video.paused) video.controls = true;
  };
  video.addEventListener("play", sync);
  video.addEventListener("pause", sync);
  play.hidden = auto;
  const fig = h("figure", { class: "bp-film" },
    h("div", { class: "bp-frame" }, video, play),
    h("p", { id: "bp-film-desc", class: "sr-only", text: w.filmDesc }),
    h("figcaption", { class: "bp-credit", text: w.credit })); // prettier-ignore
  return { fig, video, auto };
}

function field(id, label, control, { hint, optional } = {}) {
  const err = h("p", { id: `${id}-err`, class: "bp-err", hidden: true });
  const describe = [hint ? `${id}-hint` : null, `${id}-err`].filter(Boolean).join(" ");
  control.setAttribute("aria-describedby", describe);
  const wrap = h("div", { class: "bp-field" },
    h("label", { class: "bp-label", for: id }, label, optional ? h("span", { class: "bp-opt", text: ` (${optional})` }) : null),
    control,
    err, // right under the field it is about
    hint ? h("p", { id: `${id}-hint`, class: "bp-hint", text: hint }) : null); // prettier-ignore
  return { wrap, err, control };
}

function setError(f, text) {
  f.err.textContent = text || "";
  f.err.hidden = !text;
  if (text) f.control.setAttribute("aria-invalid", "true");
  else f.control.removeAttribute("aria-invalid");
}

async function post(body) {
  try {
    const r = await fetch("/api/contact", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
      credentials: "same-origin",
      cache: "no-store",
    });
    let data = null;
    try {
      data = await r.json();
    } catch {
      /* no body */
    }
    return { ok: r.ok, status: r.status, code: data?.detail?.code };
  } catch {
    return { ok: false, status: 0, code: null };
  }
}

function contactForm(w, title, { back, done }) {
  const lang = state.prefs.lang;
  const msg = field("bp-msg", w.message,
    h("textarea", { id: "bp-msg", name: "message", class: "bp-input bp-textarea", rows: "5", maxlength: String(CONTACT.max), required: true, spellcheck: "true" }),
    { hint: w.messageHint }); // prettier-ignore
  const mail = field("bp-email", w.email,
    h("input", { id: "bp-email", name: "email", class: "bp-input", type: "email", inputmode: "email", autocomplete: "email", maxlength: String(CONTACT.email), spellcheck: "false" }),
    { hint: w.emailHint, optional: w.optional }); // prettier-ignore
  const who = field("bp-name", w.name,
    h("input", { id: "bp-name", name: "name", class: "bp-input", type: "text", autocomplete: "name", maxlength: String(CONTACT.name) }),
    { optional: w.optional }); // prettier-ignore
  msg.control.value = draft.message;
  mail.control.value = draft.email;
  who.control.value = draft.name;
  const count = h("span", { class: "bp-count", "aria-hidden": "true" });
  const tally = () => {
    count.textContent = contactCount(lang, msg.control.value.length);
    count.classList.toggle("bp-count-near", msg.control.value.length > CONTACT.max - 200);
  };
  tally();
  msg.wrap.querySelector(".bp-hint").append(count);
  // the hidden « website » field: off screen, out of the tab order and of the accessibility tree; a bot fills it
  const trap = h("input", { name: "website", type: "text", tabindex: "-1", autocomplete: "off" });
  const hp = h("div", { class: "bp-hp", "aria-hidden": "true" }, h("label", {}, "Website", trap));
  const links = legalLinks(state.health?.site_url, lang);
  const consent = h("p", { class: "bp-consent", id: "bp-consent" }, w.consent,
    links ? [" ", h("a", { href: links.privacy, target: "_blank", rel: "noopener", text: w.privacy })] : null); // prettier-ignore
  const status = h("p", { class: "bp-status", role: "alert", hidden: true });
  const send = h("button", { class: "btn btn-primary bp-send", type: "submit", text: w.send });
  const backBtn = h("button", { class: "btn btn-outline", type: "button", text: w.back });
  backBtn.addEventListener("click", back);
  const form = h("form", { class: "bp-form", novalidate: true, "aria-labelledby": "bp-title", "aria-describedby": "bp-form-lead" },
    h("p", { id: "bp-form-lead", class: "bp-lead", text: w.formLead }),
    msg.wrap,
    h("div", { class: "bp-pair" }, mail.wrap, who.wrap),
    hp,
    consent,
    status,
    h("div", { class: "bp-acts" }, backBtn, send)); // prettier-ignore
  const keep = () => {
    draft.message = msg.control.value;
    draft.email = mail.control.value;
    draft.name = who.control.value;
  };
  // an error shown goes away as soon as the field is right (never a new error while typing)
  msg.control.addEventListener("input", () => {
    tally();
    keep();
    if (!msg.err.hidden && !checkContact({ message: msg.control.value }).errors.message) setError(msg, "");
  });
  for (const f of [mail, who]) f.control.addEventListener("input", keep);
  mail.control.addEventListener("input", () => {
    if (!mail.err.hidden && !checkContact({ email: mail.control.value }).errors.email) setError(mail, "");
  });
  let busy = false;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (busy) return;
    status.hidden = true;
    const { errors, body } = checkContact({ message: msg.control.value, email: mail.control.value, name: who.control.value, website: trap.value }, lang);
    setError(msg, errors.message ? w[errors.message] : "");
    setError(mail, errors.email ? w[errors.email] : "");
    const first = errors.message ? msg : errors.email ? mail : null;
    if (first) {
      first.control.focus();
      return;
    }
    busy = true;
    send.disabled = backBtn.disabled = true;
    send.textContent = w.sending;
    form.setAttribute("aria-busy", "true");
    const r = await post(body);
    busy = false;
    send.disabled = backBtn.disabled = false;
    send.textContent = w.send;
    form.removeAttribute("aria-busy");
    if (r.ok) {
      draft.message = draft.email = draft.name = "";
      return done(body.email);
    }
    const key = contactErrorKey(r.status, r.code);
    if (key === "errShort" || key === "errLong") return setError(msg, w[key]), msg.control.focus();
    if (key === "errEmail") return setError(mail, w[key]), mail.control.focus();
    status.textContent = w[key];
    status.hidden = false;
  });
  title.textContent = w.formTitle;
  return { form, first: msg.control };
}

function build() {
  const w = betaText(state.prefs.lang);
  const close = h("button", { class: "btn btn-outline", type: "button", text: w.close });
  const write = h("button", { class: "btn btn-primary bp-write", type: "button", text: w.write });
  const f = film(w);
  const title = h("h2", { id: "bp-title", class: "bp-title", text: w.title, tabindex: "-1" });
  const home = h("div", { class: "bp-home" },
    h("p", { id: "bp-lead", class: "bp-lead", text: w.lead }),
    f.fig,
    h("p", { id: "bp-ask", class: "bp-ask", text: w.ask }),
    h("div", { class: "bp-acts" }, close, write)); // prettier-ignore
  const d = h("dialog", { class: "bp-sheet", "aria-labelledby": "bp-title", "aria-describedby": "bp-lead bp-ask" }, title, home);
  let pane = null;
  const showHome = () => {
    pane?.remove();
    pane = null;
    title.textContent = w.title;
    d.setAttribute("aria-describedby", "bp-lead bp-ask");
    home.hidden = false;
    if (f.auto) f.video.play().catch(() => {});
    write.focus({ preventScroll: true });
  };
  const showDone = (email) => {
    pane?.remove();
    title.textContent = w.doneTitle;
    const ok = h("button", { class: "btn btn-primary", type: "button", text: w.close });
    ok.addEventListener("click", () => d.close());
    pane = h("div", { class: "bp-done", role: "status" },
      h("span", { class: "bp-done-mark", "aria-hidden": "true" }),
      h("p", { id: "bp-done-lead", class: "bp-lead", text: `${w.doneLead} ${email ? w.doneReply.replace("{email}", email) : w.doneNoReply}` }),
      h("div", { class: "bp-acts" }, ok)); // prettier-ignore
    d.setAttribute("aria-describedby", "bp-done-lead");
    d.append(pane);
    ok.focus({ preventScroll: true });
  };
  write.addEventListener("click", () => {
    f.video.pause();
    home.hidden = true;
    const c = contactForm(w, title, { back: showHome, done: showDone });
    pane = c.form;
    d.setAttribute("aria-describedby", "bp-form-lead");
    d.append(pane);
    d.scrollTop = 0;
    c.first.focus({ preventScroll: true });
  });
  close.addEventListener("click", () => d.close());
  d.addEventListener("close", () => {
    f.video.pause();
    d.remove();
    if (dialog === d) dialog = null;
    if (d.returnTo?.isConnected) d.returnTo.focus({ preventScroll: true });
  });
  return { d, f, close };
}

/** Open the dialog (once: an open one is kept). */
export async function openBetaPause() {
  if (dialog) return;
  dialog = {}; // reserved while the styles load: a second call builds nothing
  await sheet();
  // another modal already open (a sheet, Settings' dialogs): this one waits for it, never two stacked
  for (let other = document.querySelector("dialog[open]"); other; other = document.querySelector("dialog[open]"))
    await new Promise((resolve) => other.addEventListener("close", resolve, { once: true }));
  const { d, f, close } = build();
  dialog = d;
  d.returnTo = document.activeElement;
  document.body.append(d);
  d.showModal();
  close.focus({ preventScroll: true }); // the calm choice first; the film never takes the focus
  if (f.auto) f.video.play().catch(() => {});
}

export const betaPauseOpen = () => !!dialog;
