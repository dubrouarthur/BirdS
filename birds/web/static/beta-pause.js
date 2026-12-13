import { sheet } from "./lazy.js";
import { sitePage } from "./account-data.js";
import { button, h, icon, modelState, state } from "./core.js";
import { BETA_FILM, betaText } from "./beta-pause-data.js";

let dialog = null;

function build(active) {
  const lang = state.prefs.lang;
  const w = betaText(lang);
  const title = h("h2", { id: "bp-title", class: "bp-title" });
  const tab = { target: "_blank", rel: "noopener noreferrer", "aria-description": w.newTab };
  const about = h("a", { class: "btn btn-primary bp-about", ...tab,
    href: sitePage(state.health?.site_url, lang) || "/#a-propos" }, icon("info"), w.about);
  const academy = h("a", { class: "btn btn-outline bp-academy", ...tab,
    href: lang === "en" ? "/en/academy" : "/academie" }, icon("find_school"), w.academy);
  const minutes = Math.floor(BETA_FILM.seconds / 60);
  const duration = minutes + ":" + String(BETA_FILM.seconds % 60).padStart(2, "0");
  const poster = new URL(BETA_FILM.poster, import.meta.url).href;
  const play = h("button", { type: "button", class: "bp-play" },
    h("img", { src: poster, alt: "" }), h("span", { class: "bp-play-icon", "aria-hidden": true }),
    h("span", { class: "bp-caption" }, h("strong", { text: w.film }), w.play + " · " + duration));
  const home = h("div", { class: "bp-home" }, play, title, h("div", { class: "bp-actions" }, about, academy));
  const close = button("btn-icon bp-close", "cross", w.close, () => d.close());
  const d = h("dialog", { class: "bp-sheet", "aria-labelledby": "bp-title" }, close, home);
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
    const exit = button("btn-outline", null, w.back, () => {
      stop();
      player.remove();
      home.hidden = false;
      d.setAttribute("aria-labelledby", title.id);
      d.refresh();
      if (d.open) play.focus({ preventScroll: true });
    });
    const error = h("p", { role: "alert", hidden: true, text: w.unavailable });
    video = h("video", { class: "bp-video", lang: "fr", poster, controls: true, playsinline: true, preload: "none",
      src: new URL(BETA_FILM.src, import.meta.url).href, "aria-label": w.film });
    const player = h("div", { class: "bp-player" },
      h("h2", { id: "bp-film", class: "bp-title", text: w.film }), video, error, exit);
    home.hidden = true;
    d.setAttribute("aria-labelledby", "bp-film");
    d.append(player);
    d.scrollTop = 0;
    video.focus({ preventScroll: true });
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
    await sheet("beta-pause.css", 1500);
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
