import { legalLinks } from "./account-data.js";
import { button, h, modelState, state } from "./core.js";
import { BETA_FILM, betaText, reminderBody, contactErrorKey } from "./beta-pause-data.js";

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

function reminder(w, lang) {
  const email = h("input", { id: "bp-email", name: "email", type: "email", required: true,
    spellcheck: "false", inputmode: "email", autocomplete: "email", maxlength: "254",
    placeholder: w.email, "aria-label": w.email, "aria-describedby": "bp-consent bp-error" });
  const trap = h("input", { type: "text", name: "website", tabindex: "-1", autocomplete: "off" });
  const newsletter = h("input", { type: "checkbox", name: "newsletter", autocomplete: "off" });
  const optIn = h("div", { class: "bp-reveal", inert: true },
    h("div", {}, h("label", { class: "bp-opt-in" }, newsletter, w.newsletter)));
  const submit = h("button", { class: "btn btn-primary", type: "submit", text: w.submit });
  const error = h("p", { id: "bp-error", role: "alert", class: "bp-err" });
  const links = legalLinks(state.health?.site_url, lang);
  const consent = h("p", { id: "bp-consent", class: "bp-consent" }, w.consent,
    links && [" ", h("a", { href: links.privacy, target: "_blank", rel: "noopener", text: w.privacy })]);
  const form = h("form", { class: "bp-form", novalidate: true, "aria-labelledby": "bp-lead" },
    h("div", { class: "bp-hp", "aria-hidden": true }, h("label", {}, "Website", trap)),
    email, error, optIn, submit, consent);
  const invalid = () => {
    error.textContent = w.errEmail;
    email.setAttribute("aria-invalid", "true");
    email.focus();
  };
  email.oninput = email.onchange = () => {
    error.textContent = "";
    email.removeAttribute("aria-invalid");
    optIn.inert = !email.value.trim();
    if (optIn.inert) newsletter.checked = false;
  };
  form.onsubmit = async e => {
    e.preventDefault();
    if (submit.disabled) return;
    const body = reminderBody(email.value, lang, !optIn.inert && newsletter.checked, trap.value);
    if (!body || !email.validity.valid) return invalid();
    error.textContent = "";
    newsletter.disabled = submit.disabled = email.readOnly = true;
    submit.textContent = w.sending;
    const result = await post(body);
    if (!form.isConnected) return;
    if (result.ok) {
      email.value = "";
      const lead = form.parentElement.querySelector("#bp-lead");
      lead.textContent = w.sent;
      lead.classList.add("bp-sent");
      form.remove();
      lead.focus({ preventScroll: true });
      return;
    }
    newsletter.disabled = submit.disabled = email.readOnly = false;
    submit.textContent = w.submit;
    const key = contactErrorKey(result.status, result.code);
    if (key === "errEmail") invalid();
    else error.textContent = w[key];
  };
  return form;
}

function build(active) {
  const lang = state.prefs.lang;
  const w = betaText(lang);
  const title = h("h2", { id: "bp-title", class: "bp-title" });
  const lead = h("p", { id: "bp-lead", class: "bp-lead", role: "status", tabindex: "-1", text: w.lead });
  const minutes = Math.floor(BETA_FILM.seconds / 60);
  const duration = minutes + ":" + String(BETA_FILM.seconds % 60).padStart(2, "0");
  const poster = new URL(BETA_FILM.poster, import.meta.url).href;
  const play = h("button", { type: "button", class: "bp-play" },
    h("img", { src: poster, alt: "" }), h("span", { class: "bp-play-icon", "aria-hidden": true }),
    h("span", { class: "bp-caption" }, h("strong", { text: w.film }), w.play + " · " + duration));
  const home = h("div", { class: "bp-home" }, play, title, lead, reminder(w, lang));
  const close = button("btn-icon bp-close", "cross", w.close, () => d.close());
  const d = h("dialog", { class: "bp-sheet", "aria-labelledby": "bp-title", "aria-describedby": "bp-lead" }, close, home);
  let video;
  const stop = () => {
    if (!video) return;
    video.pause();
    video.removeAttribute("src");
    video.load();
    video = null;
  };
  d.refresh = () => {
    if (!active()) {
      if (!video) d.close();
      return;
    }
    const label = modelState() === "off" || state.health?.models_paused ? w.title : w.down;
    if (title.textContent !== label) title.textContent = label;
  };
  play.onclick = () => {
    const back = h("button", { class: "btn btn-outline", type: "button", text: w.back });
    const error = h("p", { role: "alert", hidden: true, text: w.unavailable });
    video = h("video", { class: "bp-video", poster, controls: true, playsinline: true, preload: "none",
      src: new URL(BETA_FILM.src, import.meta.url).href, "aria-label": w.film });
    const player = h("div", { class: "bp-player" },
      h("h2", { id: "bp-film", class: "bp-title", text: w.film }), video, error, back);
    home.hidden = true;
    d.setAttribute("aria-labelledby", "bp-film");
    d.removeAttribute("aria-describedby");
    d.append(player);
    d.scrollTop = 0;
    video.focus({ preventScroll: true });
    const failed = () => { error.hidden = false; };
    video.onerror = failed;
    video.play().catch(failed);
    back.onclick = () => {
      stop();
      player.remove();
      d.setAttribute("aria-labelledby", "bp-title");
      d.setAttribute("aria-describedby", "bp-lead");
      home.hidden = false;
      d.refresh();
      if (d.open) play.focus({ preventScroll: true });
    };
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
