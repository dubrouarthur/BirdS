// Several pictures in one answer (generate_image, docs/IMAGES.md): ONE carousel card instead of a stack of cards.
// The group comes from the answer's own tool results (the image widgets the server checked, birds/web/images_web.py),
// never from its text. One large picture at a time with its name and caption (« BirdImage v1 · licence … »), and the
// actions of a card of its own (image-card.js imageParts, acting on that picture); previous / next over the picture,
// a strip of thumbnails under it (dots when the card is very narrow), swipe on touch, the arrow keys; no autoplay.
// Every slide is drawn, stacked in one grid cell, in one shared frame: the card never changes height (no jump).
import { h, icon } from "./core.js";
import { checkImage, imageParts, it, useSheet, zoom } from "./image-card.js";

/** The answer's widgets with its ready pictures, when there are two or more, as one entry at the place of the first. */
export function groupImages(list) {
  const ok = list.filter((w) => w?.type === "image" && w.state === "ok" && checkImage(w));
  if (ok.length < 2) return list;
  const set = { type: "image_set", items: ok };
  return list.flatMap((w) => (w === ok[0] ? [set] : ok.includes(w) ? [] : [w]));
}

/** The slide shown after a move: never before the first nor after the last (the counter reads « 3 / 3 », no wrap). */
export const stepTo = (at, delta, n) => Math.max(0, Math.min(n - 1, at + delta));

/** The frame every slide shares, as tall as the tallest picture and as wide as the widest (width / height of each):
 *  changing slide never moves the page, and a landscape picture is not shrunk to a portrait one's width. */
export function frameOf(items) {
  const r = items.map((w) => Math.round((w.width / w.height) * 1000) / 1000);
  return { tall: Math.min(...r), wide: Math.max(...r) };
}

const shownOf = new WeakMap(); // answer -> the picture on show (id and version), kept when the answer is drawn again
const keyOf = (w) => `${w.id}-v${w.version}`;
const still = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
let seq = 0;

// Pinch-zoomed in: a sideways move pans the page as anywhere else, never a swipe. The carousels say it (data-zoomed),
// the stylesheet then gives the picture back the browser's own panning (touch-action).
const zoomedIn = () => (globalThis.visualViewport?.scale ?? 1) > 1.01;
const markZoom = (set) => (zoomedIn() ? set.setAttribute("data-zoomed", "") : set.removeAttribute("data-zoomed"));
let watching = false;
function watchZoom() {
  const vv = globalThis.visualViewport;
  if (watching || !vv?.addEventListener) return;
  watching = true;
  vv.addEventListener("resize", () => document.querySelectorAll(".image-set").forEach(markZoom));
}

/** The control of `slide` with this data-act or, when it is folded away there (in a closed « Description », in the
 *  hidden list of versions: it cannot take the focus), the one that unfolds it. */
function twin(slide, act) {
  const el = act && [...slide.querySelectorAll("[data-act]")].find((b) => b.getAttribute("data-act") === act);
  for (let p = el?.parentNode; p && p !== slide; p = p.parentNode) {
    if (p.tagName === "DETAILS" && !p.open) return p.querySelector("summary");
    if (p.hidden) return [...slide.querySelectorAll("[aria-controls]")].find((b) => b.getAttribute("aria-controls") === p.id) || null;
  }
  return el || null;
}

export function renderImageSet(set, turn) {
  const items = set.items;
  const n = items.length;
  useSheet();
  const uid = `image-set-${++seq}`;
  const made = [];
  let at = Math.max(0, items.findIndex((w) => keyOf(w) === shownOf.get(turn)));

  const count = h("span", { class: "image-set-count" });
  const live = h("p", { class: "sr-only", "aria-live": "polite", "aria-atomic": "true" });
  const arrow = (d) =>
    h(
      "button",
      { type: "button", class: `image-set-arrow image-set-${d}`, "data-act": `image-${d}`, "aria-label": it(`set.${d}`), title: it(`set.${d}`), "aria-controls": `${uid}-track`, onclick: () => go(stepTo(at, d === "next" ? 1 : -1, n), "arrow") },
      icon("chevron"),
    );
  const [prev, next] = [arrow("prev"), arrow("next")];
  const thumbs = items.map((w, i) =>
    h(
      "button",
      { type: "button", class: "image-set-thumb", "data-act": "image-pick", "aria-label": it("set.thumb", { i: i + 1, title: w.title || it("title") }), "aria-controls": `${uid}-track`, onclick: () => go(i, "pick") },
      h("span", { class: "image-set-dot", "aria-hidden": "true" }),
    ),
  );
  const strip = h("div", { class: "image-set-thumbs", role: "group", "aria-label": it("set.pick") }, thumbs);
  const slides = items.map((w, i) => {
    const slide = h("div", {
      class: "image-slide widget-image", role: "group", "aria-roledescription": it("set.slide"),
      "aria-label": it("set.label", { i: i + 1, n, title: w.title || it("title") }), "data-state": "ok", "data-version": String(w.version),
    }); // prettier-ignore
    imageParts(w, turn, slide, {
      slide: true,
      gap: h("div", { class: "image-set-gap", "aria-hidden": "true" }),
      zoom: () => open(i),
      shown: (m) => {
        made[i] = m;
        if (!thumbs[i].querySelector("img")) thumbs[i].append(h("img", { src: m.url, alt: "", width: 44, height: 44, decoding: "async" }));
      },
    });
    slide._reveal = () => go(i, "pick"); // « Livrables » shows this picture: its slide comes forward first
    return slide;
  });
  const track = h("div", { class: "image-set-track", id: `${uid}-track` }, slides);
  const view = h("div", { class: "image-set-view" }, h("div", { class: "image-set-arrows" }, prev, next), strip, track);
  const section = h(
    "section",
    { class: "widget widget-image image-set od-card", role: "region", "aria-roledescription": it("set.role"), "aria-labelledby": `${uid}-title`, "data-widget": "image-set", "data-count": String(n) },
    h("div", { class: "image-set-head" }, h("h3", { class: "eyebrow widget-title", id: `${uid}-title`, text: it("set") }), count),
    view,
    live,
  );
  const { tall, wide } = frameOf(items);
  section.style.setProperty("--image-w", String(tall)); // CSSOM (CSP: no style attribute)
  section.style.setProperty("--image-wide", String(wide));
  watchZoom();
  markZoom(section);

  /** The current thumbnail in the strip's view (the strip scrolls when the pictures outnumber its width). */
  function thumbInView() {
    const t = thumbs[at];
    if (t.offsetLeft < strip.scrollLeft || t.offsetLeft + t.offsetWidth > strip.scrollLeft + strip.clientWidth)
      strip.scrollLeft = t.offsetLeft - (strip.clientWidth - t.offsetWidth) / 2;
  }

  function paint() {
    slides.forEach((s, k) => {
      s.classList.toggle("is-current", k === at);
      for (const a of ["aria-hidden", "inert"]) k === at ? s.removeAttribute(a) : s.setAttribute(a, a === "inert" ? "" : "true");
    });
    thumbs.forEach((b, k) => (k === at ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current")));
    count.textContent = it("set.count", { i: at + 1, n });
    prev.setAttribute("aria-disabled", String(at === 0));
    next.setAttribute("aria-disabled", String(at === n - 1));
  }

  /** Show slide i; `how` (arrow, pick, key, swipe) announces it, "" follows the viewer silently. */
  function go(i, how) {
    if (i === at || i < 0 || i >= n) return;
    const from = at;
    const focus = document.activeElement;
    at = i;
    if (turn) shownOf.set(turn, keyOf(items[i]));
    paint();
    thumbInView();
    if (!how) return;
    live.textContent = it("set.live", { i: at + 1, n, title: items[at].title || it("title") });
    const slide = slides[at];
    if (!still()) {
      slide.removeAttribute("data-enter");
      void slide.offsetWidth; // the same direction twice still plays
      slide.setAttribute("data-enter", at > from ? "next" : "prev");
    }
    // the focus never stays in a slide that hides, nor drops to the page: the same control of the new slide, or what
    // unfolds it there (a closed « Description », hidden versions), else the arrow
    if (thumbs.includes(focus) && how === "key") thumbs[at].focus();
    else if (focus && slides[from].contains(focus)) {
      const to = twin(slide, focus.getAttribute?.("data-act"));
      to?.focus();
      if (!to || document.activeElement !== to) (at === n - 1 ? prev : next).focus();
    }
  }

  function open(i) {
    const list = items.map((w, k) => made[k] && { made: made[k], w, k }).filter(Boolean);
    const start = list.findIndex((x) => x.k === i);
    if (start < 0) return;
    zoom(list, start, (j) => go(list[j].k, ""), () => {
      const back = [...slides[at].querySelectorAll("[data-act]")].find((b) => b.getAttribute("data-act") === "image-zoom");
      if (back && !section.contains(document.activeElement)) back.focus({ preventScroll: true });
    });
  }

  section.addEventListener("keydown", (e) => {
    const target = e.target;
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || target?.closest?.("input, textarea, select, [contenteditable]")) return;
    const onThumb = thumbs.includes(target);
    const i = e.key === "ArrowRight" ? stepTo(at, 1, n) : e.key === "ArrowLeft" ? stepTo(at, -1, n)
      : onThumb && e.key === "Home" ? 0 : onThumb && e.key === "End" ? n - 1 : null; // prettier-ignore
    if (i === null) return;
    e.preventDefault();
    go(i, "key");
  });

  // swipe on touch (pointer events, no library), from anywhere on the picture, the arrows over its edges included:
  // the picture follows the finger, a long enough move changes slide (a moved touch is no tap: no click follows).
  // Pinch-zoom stays the browser's (touch-action): a second finger drops the swipe, and so does the browser taking the
  // touch over (pointercancel: a pinch, a scroll); zoomed in, no swipe at all
  let drag = null;
  const drop = () => {
    drag?.fig?.style.removeProperty?.("translate");
    drag = null;
  };
  view.addEventListener("pointerdown", (e) => {
    drop(); // a new touch starts afresh; a second finger (not primary) is a pinch
    if (e.pointerType === "mouse" || !e.isPrimary || zoomedIn() || !e.target?.closest?.(".image-figure, .image-set-arrow")) return;
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY, dx: 0, on: false, fig: slides[at].querySelector(".image-figure") };
  });
  view.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    if (!drag.on) {
      if (Math.abs(dx) < 10 && Math.abs(dy) < 10) return;
      if (Math.abs(dy) >= Math.abs(dx)) return void (drag = null); // the page scrolls
      drag.on = true;
    }
    drag.dx = dx;
    const edge = (dx > 0 && at === 0) || (dx < 0 && at === n - 1);
    if (!still()) drag.fig?.style.setProperty("translate", `${Math.round(dx * (edge ? 0.25 : 0.6))}px 0`);
  });
  view.addEventListener("pointerup", (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const { dx, on } = drag;
    drop();
    if (on && Math.abs(dx) > 40) go(stepTo(at, dx < 0 ? 1 : -1, n), "swipe");
  });
  view.addEventListener("pointercancel", drop);
  track.addEventListener("animationend", (e) => e.target?.closest?.(".image-slide")?.removeAttribute("data-enter"));
  // drawn again (an answer redrawn re-attaches the carousel or builds it on the picture on show: a scroller does not
  // keep its position): the stylesheet gives the strip a no-op animation, whose start says so
  strip.addEventListener("animationstart", (e) => {
    if (e.target !== strip) return;
    thumbInView();
    markZoom(section);
  });

  paint();
  return section;
}

export const IMAGE_SET_RENDER = { image_set: renderImageSet };
