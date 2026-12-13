import { legalLinks } from "./account-data.js";
import { button, h, icon, modelState, state } from "./core.js";
import { BETA_FILM, betaText, contactBody, contactErrorKey } from "./beta-pause-data.js";

let dialog = null;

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
    return { ok: r.ok && data?.ok === true, status: r.status, code: data?.detail?.code };
  } catch {
    return { ok: false, status: 0, code: null };
  }
}

function contactForm(w, lang, back) {
  const title = h("h2", { id: "bp-contact", class: "bp-title", tabindex: "-1", text: w.contact });
  const message = h("textarea", { id: "bp-msg", name: "message", rows: 4, required: true, minlength: 10,
    maxlength: 4000, placeholder: w.hint, "aria-describedby": "bp-error" });
  const email = h("input", { id: "bp-email", name: "email", type: "email", required: true,
    spellcheck: "false", inputmode: "email", autocomplete: "email", maxlength: 254,
    "aria-describedby": "bp-consent bp-error" });
  const trap = h("input", { type: "text", name: "website", tabindex: "-1", autocomplete: "off" });
  const newsletter = h("input", { type: "checkbox", name: "newsletter", autocomplete: "off" });
  const optIn = h("div", { class: "bp-reveal", inert: true },
    h("div", {}, h("label", { class: "bp-opt-in" }, newsletter, w.newsletter)));
  const submit = h("button", { class: "btn btn-primary", type: "submit", text: w.submit });
  const error = h("p", { id: "bp-error", role: "alert", class: "bp-err" });
  const links = legalLinks(state.health?.site_url, lang);
  const consent = h("p", { id: "bp-consent", class: "bp-consent" }, w.consent,
    links && [" ", h("a", { href: links.privacy, target: "_blank", rel: "noopener", text: w.privacy })]);
  const prev = button("btn-icon btn-quiet bp-back", "back", w.back, back);
  const form = h("form", { class: "bp-form", novalidate: true, "aria-labelledby": title.id },
    prev, title, h("div", { class: "bp-hp", "aria-hidden": "true" }, h("label", {}, "Website", trap)),
    h("label", { for: message.id, text: w.message }), message,
    h("label", { for: email.id, text: w.email }), email, optIn, error, submit, consent);
  const report = key => {
    error.textContent = w[key];
    const field = key === "errEmail" ? email : key === "errMessage" ? message : null;
    if (field) {
      field.setAttribute("aria-invalid", "true");
      field.focus();
    }
  };
  form.oninput = () => {
    error.textContent = "";
    for (const el of [message, email]) el.removeAttribute("aria-invalid");
    optIn.inert = !email.value.trim();
    if (optIn.inert) newsletter.checked = false;
  };
  email.oninput = () => { newsletter.checked = false; };
  email.onchange = form.oninput;
  form.onsubmit = async e => {
    e.preventDefault();
    if (submit.disabled) return;
    const payload = contactBody(message.value, email.value, lang, !optIn.inert && newsletter.checked, trap.value);
    if (payload.error) return report(payload.error);
    if (!email.validity.valid) return report("errEmail");
    error.textContent = "";
    newsletter.disabled = submit.disabled = prev.disabled = email.readOnly = message.readOnly = true;
    submit.textContent = w.sending;
    const result = await post(payload.body);
    if (!form.isConnected) return;
    prev.disabled = false;
    if (result.ok) {
      const sent = h("p", { class: "bp-sent", role: "status", tabindex: "-1", text: w.sent });
      form.replaceChildren(title, sent, button("btn-outline", null, w.back, back));
      sent.focus();
      return;
    }
    newsletter.disabled = submit.disabled = email.readOnly = message.readOnly = false;
    submit.textContent = w.submit;
    report(contactErrorKey(result.status, result.code));
  };
  return form;
}

function build(active) {
  const lang = state.prefs.lang;
  const w = betaText(lang);
  const title = h("h2", { id: "bp-title", class: "bp-title" });
  const write = button("btn-primary bp-write", "draft_email", w.contact, () => {
    if (!form || form.querySelector(".bp-sent")) form = contactForm(w, lang, () => back(write));
    // A touch user should see the whole form before the keyboard opens.
    show(form, "bp-contact", form.querySelector(matchMedia("(pointer: coarse)").matches ? "#bp-contact" : "#bp-msg"));
  });
  const academy = h("a", { class: "btn btn-outline bp-academy", target: "_blank", rel: "noopener", "aria-description": w.newTab,
    href: lang === "en" ? "/en/academy" : "/academie" }, icon("find_school"), w.academy);
  const minutes = Math.floor(BETA_FILM.seconds / 60);
  const duration = minutes + ":" + String(BETA_FILM.seconds % 60).padStart(2, "0");
  const poster = new URL(BETA_FILM.poster, import.meta.url).href;
  const play = h("button", { type: "button", class: "bp-play" },
    h("img", { src: poster, alt: "" }), h("span", { class: "bp-play-icon", "aria-hidden": true }),
    h("span", { class: "bp-caption" }, h("strong", { text: w.film }), w.play + " · " + duration));
  const home = h("div", { class: "bp-home" }, play, title, h("div", { class: "bp-actions" }, write, academy));
  const close = button("btn-icon bp-close", "cross", w.close, () => d.close());
  const d = h("dialog", { class: "bp-sheet", "aria-labelledby": "bp-title" }, close, home);
  let video, form, panel;
  const show = (view, label, target) => {
    panel = view;
    home.hidden = true;
    d.setAttribute("aria-labelledby", label);
    d.append(view);
    d.scrollTop = 0;
    target.focus({ preventScroll: true });
  };
  const back = opener => {
    panel.remove();
    panel = null;
    home.hidden = false;
    d.setAttribute("aria-labelledby", title.id);
    d.refresh();
    if (d.open) opener.focus({ preventScroll: true });
  };
  const stop = () => {
    if (!video) return;
    video.pause();
    video.removeAttribute("src");
    video.load();
    video = null;
  };
  d.refresh = () => {
    if (!active()) {
      if (!panel) d.close();
      return;
    }
    const label = modelState() === "off" || state.health?.models_paused ? w.title : w.down;
    if (title.textContent !== label) title.textContent = label;
  };
  play.onclick = () => {
    const exit = button("btn-outline", null, w.back, () => { stop(); back(play); });
    const error = h("p", { role: "alert", hidden: true, text: w.unavailable });
    video = h("video", { class: "bp-video", lang: "fr", poster, controls: true, playsinline: true, preload: "none",
      src: new URL(BETA_FILM.src, import.meta.url).href, "aria-label": w.film });
    const player = h("div", { class: "bp-player" },
      h("h2", { id: "bp-film", class: "bp-title", text: w.film }), video, error, exit);
    show(player, "bp-film", video);
    const failed = () => { error.hidden = false; };
    video.onerror = failed;
    video.play().catch(failed);
  };
  d.addEventListener("close", () => {
    stop();
    d.remove();
    if (dialog === d) dialog = null;
  });
  d.refresh();
  return d;
}

export async function openBetaPause(active) {
  if (dialog) return;
  dialog = {};
  try {
    await sheet();
    while (active()) {
      const other = document.querySelector("dialog:modal");
      if (!other) {
        const d = build(active);
        document.body.append(d);
        d.showModal();
        dialog = d;
        return;
      }
      await new Promise(resolve => other.addEventListener("close", resolve, { once: true }));
    }
  } finally {
    if (!dialog?.open) dialog = null;
  }
}
export const refreshPause = () => dialog?.refresh?.();
