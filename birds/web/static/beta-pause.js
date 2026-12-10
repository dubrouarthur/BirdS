// « Bird est en bêta »: the dialog shown when every hosted model is switched off in the console (beta-pause-data.js
// says when and with which words). A native modal <dialog>: the page behind is inert (the focus stays inside),
// Escape and « Fermer » close it, the focus goes back where it was. The brand film plays muted and looped, from
// Bird's own origin, fetched only now (preload="none"); with « réduire les animations » it waits on its poster
// with a play button. Styles: beta-pause.css, loaded with this file.

import { h, state } from "./core.js";
import { BETA_FILM, BETA_MAIL, betaMailto, betaText, filmAutoplay } from "./beta-pause-data.js";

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

function build() {
  const w = betaText(state.prefs.lang);
  const close = h("button", { class: "btn btn-outline", type: "button", text: w.close });
  const write = h("a", { class: "btn btn-primary bp-write", href: betaMailto(state.prefs.lang), text: w.write });
  const f = film(w);
  const d = h("dialog", { class: "bp-sheet", "aria-labelledby": "bp-title", "aria-describedby": "bp-lead bp-ask" },
    h("h2", { id: "bp-title", class: "bp-title", text: w.title }),
    h("p", { id: "bp-lead", class: "bp-lead", text: w.lead }),
    f.fig,
    h("p", { id: "bp-ask", class: "bp-ask" }, `${w.ask} `,
      h("a", { class: "bp-mail", href: betaMailto(state.prefs.lang), text: BETA_MAIL })),
    h("div", { class: "bp-acts" }, close, write)); // prettier-ignore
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
