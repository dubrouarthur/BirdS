// « Voir Bird agir » (editor-actions E1): Bird's own cursor in the Classeur and in documents, as on Claude. When Bird
// applies a change, each step of it (built by the harness from the op's facts: birds/harness/workbook/steps.py,
// birds/canvas/docsteps.steps, never from the model's text) is replayed where it happened: a small pointer with the Bird
// mark and its name glides to the target (cells, a section, its first new words), the target gets a selection, the
// change appears, then the next step: about 250 ms a step, 3 s at most for a batch. A live line says what Bird does
// (« Bird modifie B2:B14… », aria-live polite) with a Stop button; at the end a summary card lists the steps with
// « Annuler ce tour ». Reduced motion: no glide, every target highlighted at once.
//
// Loaded lazily (import()) by workbook.js and canvas.js the first time there are steps to show: never on the first
// screen. The pointer and the selection are decoration (aria-hidden); the line is what a screen reader hears.
// Same-origin only (strict CSP): the styles are bird-cursor.css next to this file, the mark is inline SVG.

export const STEP_MS = 250;
export const BATCH_MS = 3000;
export const SUMMARY_ITEMS = 4;

const WORDS = {
  fr: {
    region: "Bird en direct",
    doing: "Bird {what}…",
    say: "Bird : étape {n} sur {of}, {what}",
    stop: "Arrêter",
    stopLong: "Arrêter l'animation et afficher le résultat",
    done1: "Bird a fait 1 modification",
    doneN: "Bird a fait {n} modifications",
    more: "et {n} autre(s)",
    undo: "Annuler ce tour",
    undone: "Tour annulé : la version précédente est revenue.",
    close: "Fermer le récapitulatif",
  },
  en: {
    region: "Bird live",
    doing: "Bird {what}…",
    say: "Bird: step {n} of {of}, {what}",
    stop: "Stop",
    stopLong: "Stop the animation and show the result",
    done1: "Bird made 1 change",
    doneN: "Bird made {n} changes",
    more: "and {n} more",
    undo: "Undo this turn",
    undone: "Turn undone: the previous version is back.",
    close: "Close the summary",
  },
};

const fill = (tpl, vars) => String(tpl).replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ""));
export const words = (lang) => WORDS[lang === "en" ? "en" : "fr"];

/** Milliseconds a step takes: 250, less when the batch is long (3 s at most in all), 0 with reduced motion. */
export function pace(n, still = false) {
  if (still || !(n > 0)) return 0;
  return Math.max(60, Math.min(STEP_MS, Math.floor(BATCH_MS / n)));
}

/** The visible live line of a step: « Bird met en gras A1:F1… ». */
export function lineOf(step, lang) {
  return fill(words(lang).doing, { what: String(step?.label || "").trim() });
}

/** What a screen reader hears for a step: « Bird : étape 3 sur 7, met en gras A1:F1 ». */
export function sayOf(step, lang) {
  return fill(words(lang).say, { n: step?.n ?? 1, of: step?.of ?? 1, what: String(step?.label || "").trim() });
}

/** The summary card's words: its title and its first items (« et 2 autres » after SUMMARY_ITEMS). */
export function summaryOf(steps, lang) {
  const w = words(lang);
  const list = (steps || []).filter((s) => s && s.label);
  const n = list.length;
  return {
    title: n === 1 ? w.done1 : fill(w.doneN, { n }),
    items: list.slice(0, SUMMARY_ITEMS).map((s) => String(s.label)),
    more: n > SUMMARY_ITEMS ? fill(w.more, { n: n - SUMMARY_ITEMS }) : "",
  };
}

/** The steps a page can replay: an array of {label}, at most 24, in their order. */
export function usable(steps) {
  return Array.isArray(steps) ? steps.filter((s) => s && typeof s.label === "string" && s.label).slice(0, 24) : [];
}

export function reducedMotion() {
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
}

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

// the Bird mark (brand/mark.svg), inline: no request, the CSP stays strict
const MARK = '<path d="M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 49.5 5 49z"/><path d="M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z"/><path d="M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z"/>';
const ARROW = '<path d="M2 1.5v15.2l4.1-3.9 2.9 6.4 2.6-1.1-2.9-6.3h5.7z"/>';

function el(tag, cls, attrs = {}) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

function svg(cls, box, inner) {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="${cls}" viewBox="${box}" aria-hidden="true" focusable="false">${inner}</svg>`;
  return wrap.children[0];
}

let cssReady = null;
/** bird-cursor.css, once, next to this module (same origin). */
export function ensureCss() {
  if (cssReady || typeof document === "undefined" || !document.head || typeof URL !== "function") return cssReady;
  const href = new URL("./bird-cursor.css", import.meta.url).href;
  if (document.querySelector?.(`link[href="${href}"]`)) return (cssReady = Promise.resolve());
  cssReady = new Promise((done) => {
    const link = el("link", "", { rel: "stylesheet", href });
    link.onload = link.onerror = () => done();
    document.head.append(link);
  });
  return cssReady;
}

/**
 * Bird's cursor on one surface (the grid, a document's page).
 * `layer`: a positioned element that scrolls with the content: the pointer and the selections are placed in it, in its
 * own pixels. `bar`: where the live line, Stop and the summary card go (a positioned overlay of the surface).
 * `lang`: "fr" | "en". `onUndo`: « Annuler ce tour » (async, true when undone); none: no undo button.
 * `wait`: the timer (tests pass a fake one). `still`: reduced motion (default: the system's setting).
 */
export class Actor {
  constructor({ layer, bar, lang = "fr", onUndo = null, wait = sleep, still = reducedMotion() } = {}) {
    this.layer = layer;
    this.bar = bar;
    this.lang = lang === "en" ? "en" : "fr";
    this.w = words(this.lang);
    this.onUndo = onUndo;
    this.wait = wait;
    this.still = !!still;
    this.stopped = false;
    this.playing = false;
    this.marks = [];
    this.cursor = el("div", "bird-cursor", { "aria-hidden": "true" });
    const tag = el("span", "bird-cursor-tag");
    tag.append(svg("bird-cursor-mark", "0 0 64 56", MARK), document.createTextNode("Bird"));
    this.cursor.append(svg("bird-cursor-arrow", "0 0 18 20", ARROW), tag);
    this.line = el("p", "bird-act-line", { "aria-live": "polite" });
    this.stopBtn = el("button", "btn btn-quiet bird-act-stop", { type: "button", "aria-label": this.w.stopLong, title: this.w.stopLong });
    this.stopBtn.textContent = this.w.stop;
    this.stopBtn.addEventListener("click", () => this.stop());
    this.box = el("div", "bird-act", { role: "region", "aria-label": this.w.region });
    this.box.setAttribute("data-state", "idle");
  }

  /** The pointer's tip at (x, y) of the layer (no glide when still). */
  moveTo(x, y) {
    this.cursor.style.setProperty("--bx", `${Math.round(x)}px`);
    this.cursor.style.setProperty("--by", `${Math.round(y)}px`);
    this.cursor.classList.add("is-on");
  }

  /** A selection drawn over a box of the layer ({x, y, w, h}); `keep`: several at once (reduced motion). */
  select(r, keep = false) {
    if (!keep) this.clearMarks();
    const m = el("div", `bird-sel${this.still ? " is-still" : ""}`, { "aria-hidden": "true" });
    m.style.setProperty("--sx", `${Math.round(r.x)}px`);
    m.style.setProperty("--sy", `${Math.round(r.y)}px`);
    m.style.setProperty("--sw", `${Math.max(4, Math.round(r.w))}px`);
    m.style.setProperty("--sh", `${Math.max(4, Math.round(r.h))}px`);
    this.layer.append(m);
    this.marks.push(m);
    return m;
  }

  clearMarks() {
    for (const m of this.marks) m.remove();
    this.marks = [];
  }

  /**
   * Replay `steps` ({n, of, label, …}). `locate(step)`: the target's box in the layer (it may scroll the surface
   * first; async allowed), or null. `reveal(step)`: the change of this step appears. `reveal` is called for every step
   * exactly once, even when stopped (what is left appears at once). Resolves {stopped} once the summary is shown.
   */
  async play(steps, { locate = () => null, reveal = () => {} } = {}) {
    const list = usable(steps);
    this.stopped = false;
    this.playing = true;
    this.steps = list;
    this.box.setAttribute("data-state", "live");
    this.line.classList.remove("sr-only");
    this.box.replaceChildren(this.mark(), this.line, this.stopBtn);
    this.stopBtn.hidden = false;
    if (!this.box.isConnected) this.bar.append(this.box);
    if (!this.cursor.isConnected) this.layer.append(this.cursor);
    this.cursor.classList.toggle("is-still", this.still);
    const ms = pace(list.length, this.still);
    let i = 0;
    try {
      if (this.still) {
        // reduced motion: no glide; every target highlighted at once, the change shown at once
        this.line.textContent = list.length ? lineOf(list[list.length - 1], this.lang) : "";
        for (const s of list) {
          const r = await locate(s);
          if (r) {
            this.select(r, true);
            this.moveTo(r.x + Math.min(r.w / 2, 24), r.y + Math.min(r.h / 2, 14));
          }
          reveal(s);
          i++;
        }
      } else {
        for (; i < list.length && !this.stopped; i++) {
          const s = list[i];
          this.line.textContent = lineOf(s, this.lang);
          this.line.setAttribute("data-say", sayOf(s, this.lang));
          const r = await locate(s);
          if (r) {
            this.moveTo(r.x + Math.min(r.w / 2, 24), r.y + Math.min(r.h / 2, 14));
            await this.wait(Math.round(ms * 0.55)); // the glide
            if (!this.stopped) this.select(r);
          }
          reveal(s);
          await this.wait(Math.round(ms * (r ? 0.45 : 1)));
        }
      }
    } finally {
      for (; i < list.length; i++) reveal(list[i]); // stopped: the rest appears at once, nothing is lost
      this.playing = false;
    }
    this.summary(list);
    return { stopped: this.stopped };
  }

  /** Stop the replay: the remaining changes appear at once, then the summary. */
  stop() {
    if (!this.playing) return;
    this.stopped = true;
  }

  mark() {
    return svg("bird-act-mark", "0 0 64 56", MARK);
  }

  /** The summary card: what Bird did, « Annuler ce tour », close. The selections fade, the pointer leaves. */
  summary(list) {
    const w = this.w;
    const s = summaryOf(list, this.lang);
    this.cursor.classList.remove("is-on");
    for (const m of this.marks) m.classList.add("is-fading");
    const fade = this.marks.slice();
    this.wait(this.still ? 1500 : 900).then(() => fade.forEach((m) => m.remove()));
    this.marks = [];
    const title = el("p", "bird-act-title");
    title.append(this.mark(), document.createTextNode(s.title));
    const ul = el("ul", "bird-act-list");
    for (const x of s.items) {
      const li = el("li");
      li.textContent = x;
      ul.append(li);
    }
    if (s.more) {
      const li = el("li", "bird-act-more");
      li.textContent = s.more;
      ul.append(li);
    }
    const close = el("button", "btn btn-quiet btn-icon bird-act-close", { type: "button", "aria-label": w.close, title: w.close });
    close.textContent = "×";
    close.addEventListener("click", () => this.dispose());
    const row = el("div", "bird-act-row");
    if (this.onUndo) {
      const undo = el("button", "btn btn-quiet bird-act-undo", { type: "button", "data-act": "undo-turn" });
      undo.textContent = w.undo;
      undo.addEventListener("click", async () => {
        undo.disabled = true;
        let ok = false;
        try {
          ok = await this.onUndo();
        } catch {
          ok = false;
        }
        if (ok) {
          this.line.textContent = w.undone;
          this.line.classList.remove("sr-only");
          this.box.replaceChildren(this.mark(), this.line, close);
          this.box.setAttribute("data-state", "undone");
          close.focus?.(); // the pressed button is gone: the card's own close
        } else undo.disabled = false;
      });
      row.append(undo);
    }
    this.line.textContent = `${s.title}.`; // said once by the live line
    this.box.setAttribute("data-state", "done");
    // one compact card: the title, « Annuler ce tour » and close on a line, the steps on the next one
    this.box.replaceChildren(title, row, close, ul, this.line);
    this.line.classList.add("sr-only");
  }

  /** Everything removed (closed, a new surface, the viewer closed). */
  dispose() {
    this.stopped = true;
    this.clearMarks();
    this.cursor.remove();
    this.box.remove();
  }
}

// ------------------------------------------------------------------ documents (canvas.js, canvas-doc.js)

/** The elements of a document's section (its head and parts: canvas-doc.js data-bid / data-part), in page order. */
export function sectionEls(root, id) {
  if (!root || !id) return [];
  const key = String(id).replace(/["\\]/g, "");
  return [...root.querySelectorAll(`[data-bid="${key}"], [data-part^="${key}:"]`)];
}

/** The first place `find` (« 12 % en 2026 ») is written in `els`, as a DOM Range, trying its first 4, 3, 2 then 1
 * words (the text may run across a bold or a link); null when it is not there. Case and spaces are not compared. */
export function findRange(els, find) {
  const words = String(find || "").trim().split(/\s+/).filter(Boolean).slice(0, 4);
  if (!words.length || typeof document?.createTreeWalker !== "function") return null;
  for (let n = words.length; n >= 1; n--) {
    const want = words.slice(0, n).join(" ").toLowerCase();
    for (const el of els) {
      const walk = document.createTreeWalker(el, 4 /* NodeFilter.SHOW_TEXT */);
      for (let t = walk.nextNode(); t; t = walk.nextNode()) {
        const text = t.data.replace(/\s+/g, " ").toLowerCase();
        const at = text.indexOf(want);
        if (at < 0 || t.data.length !== text.length) continue;
        const r = document.createRange();
        r.setStart(t, at);
        r.setEnd(t, at + want.length);
        return r;
      }
    }
  }
  return null;
}

/** A box of `target` (an element or a Range) in `root`'s own pixels. */
function boxIn(root, target) {
  const o = root.getBoundingClientRect();
  const b = target.getBoundingClientRect();
  return { x: b.left - o.left, y: b.top - o.top, w: b.width, h: b.height };
}

/** The union box of the section's elements on the page of its first one (a section may run over two pages). */
function sectionBox(root, els) {
  const first = els[0];
  const page = first?.closest?.(".cv-a4") || null;
  const same = els.filter((e) => (e.closest?.(".cv-a4") || null) === page);
  const boxes = same.map((e) => boxIn(root, e)).filter((b) => b.w > 0 || b.h > 0);
  if (!boxes.length) return null;
  const x0 = Math.min(...boxes.map((b) => b.x)) - 6;
  const y0 = Math.min(...boxes.map((b) => b.y)) - 4;
  const x1 = Math.max(...boxes.map((b) => b.x + b.w)) + 6;
  const y1 = Math.max(...boxes.map((b) => b.y + b.h)) + 4;
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

/**
 * Replay a document's new version (canvas.js, the ``canvas`` final event's steps, docsteps.steps): the « Bird » cursor
 * goes to each section changed, selects its first new words (or the whole section), the section appears, then the
 * next one. `doc`: the drawn .cv-doc; `host`: a non-scrolling box over which the live line and the summary sit.
 * Returns the Actor (its `play` promise in `.done`).
 */
export function playOnDoc(doc, host, steps, { lang = "fr", onUndo = null, still = reducedMotion() } = {}) {
  ensureCss();
  doc.classList.add("is-bird-acting");
  if (typeof getComputedStyle === "function" && getComputedStyle(host).position === "static") host.classList.add("is-bird-host");
  const layer = el("div", "bird-layer", { "aria-hidden": "true" });
  doc.append(layer);
  const actor = new Actor({ layer, bar: host, lang, onUndo, still });
  const list = usable(steps);
  const touched = new Map(list.map((s) => [s, s.status === "removed" ? [] : sectionEls(doc, s.id)]));
  for (const els of touched.values()) for (const e of els) e.classList.add("is-bird-pending");
  const dispose = actor.dispose.bind(actor);
  actor.dispose = () => {
    dispose();
    layer.remove();
    doc.classList.remove("is-bird-acting");
    for (const els of touched.values()) for (const e of els) e.classList.remove("is-bird-pending", "is-bird-now");
  };
  actor.done = actor.play(list, {
    locate: async (s) => {
      const els = touched.get(s) || [];
      if (!els.length || !doc.isConnected) return null;
      // the page glides to the section first, then the cursor goes there (a section already in view: no wait)
      const top = els[0].getBoundingClientRect?.().top ?? 0;
      const away = top < 0 || top > (globalThis.innerHeight || 800) * 0.8;
      els[0].scrollIntoView?.({ behavior: still ? "auto" : "smooth", block: "center" });
      if (away && !still) await sleep(360);
      const range = s.find ? findRange(els, s.find) : null;
      const r = range ? boxIn(doc, range) : null;
      return r && r.w > 0 ? { x: r.x - 2, y: r.y - 2, w: r.w + 4, h: r.h + 4 } : sectionBox(doc, els);
    },
    reveal: (s) => {
      for (const e of touched.get(s) || []) {
        e.classList.remove("is-bird-pending");
        e.classList.add("is-bird-now");
      }
    },
  });
  actor.done.then(() => {
    for (const els of touched.values()) for (const e of els) e.classList.remove("is-bird-pending", "is-bird-now");
  });
  return actor;
}
