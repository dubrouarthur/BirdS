// Word-like documents in the canvas: A4 pages drawn in the document's template (birds/canvas/templates.py), the
// same plan as the .docx (birds/canvas/docx_out.py): a cover page (template name, title, subtitle, date, author),
// a table of contents with page numbers, numbered headings « 1. », « 1.1 », callouts by tone, tables with their
// header row, figures numbered with caption and credit, footnotes as numbered notes, a running header and « n / N »
// on every page. Or a letter. Text stays editable in place: the pages are laid out again after each change.
//
// Security: every model or user text reaches the page as text nodes (h(..., {text}) or the escaped Markdown of
// markdown.js); footnote calls are turned into <sup> elements built here, never parsed HTML.
import { h, smooth, state, t } from "./core.js";

// Same table as birds/canvas/templates.py (tests/test_canvas_docs.py checks the flags match).
export const TEMPLATES = {
  cadrage: { fr: "Note de cadrage", en: "Project brief", cover: true, toc: true, numbered: true, letter: false },
  "compte-rendu": { fr: "Compte rendu", en: "Meeting minutes", cover: false, toc: false, numbered: false, letter: false },
  rapport: { fr: "Rapport", en: "Report", cover: true, toc: true, numbered: true, letter: false },
  proposition: { fr: "Proposition commerciale", en: "Business proposal", cover: true, toc: true, numbered: true, letter: false },
  procedure: { fr: "Procédure", en: "Procedure", cover: false, toc: true, numbered: true, letter: false },
  lettre: { fr: "Lettre", en: "Letter", cover: false, toc: false, numbered: false, letter: true },
};
const DEFAULT = "rapport";
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const FOOT = /\[\^([\w-]{1,8})\]/g;

// a table of contents only where it helps (owner's report 11/12/2026: a « Sommaire » of 4 entries all on page 2,
// over 93 words): 5 sections and 900 words at least, the same rule as the .docx (docx_out.TOC_SECTIONS, words)
export const TOC_SECTIONS = 5;
export const TOC_WORDS = 900;

/** The words of a document's body (every part's text, every list item): docx_out.words counts the same. */
export function docWords(doc) {
  const count = (x) => (String(x).match(/\S+/g) || []).length;
  let n = 0;
  for (const b of doc?.blocks || [])
    for (const p of b?.parts || []) {
      if (!p || typeof p !== "object") continue;
      if (typeof p.text === "string") n += count(p.text);
      if (p.t === "list") for (const x of p.items || []) if (typeof x === "string") n += count(x);
    }
  return n;
}

/** The page look of a document (docx_out.look). */
export function look(doc) {
  const tpl = TEMPLATES[doc?.template] || TEMPLATES[DEFAULT];
  const n = (doc?.blocks || []).length;
  // a Word file opened in Bird (docx_round): its own plain page, saved back into the file
  if (doc?.source?.kind === "docx")
    return {
      template: TEMPLATES[doc?.template] ? doc.template : DEFAULT,
      name: doc?.lang === "en" ? "Word document" : "Document Word",
      cover: false,
      toc: false,
      numbered: false,
      letter: false,
    };
  const out = {
    template: TEMPLATES[doc?.template] ? doc.template : DEFAULT,
    name: doc?.lang === "en" ? tpl.en : tpl.fr,
    cover: tpl.cover,
    toc: tpl.toc && n >= TOC_SECTIONS && docWords(doc) >= TOC_WORDS && !tpl.letter,
    numbered: tpl.numbered,
    letter: tpl.letter,
  };
  // the free canvas: the pages the model chose (free.apply_pages), never on a letter (docx_out.look, same rule)
  const pages = doc?.pages && typeof doc.pages === "object" ? doc.pages : null;
  if (pages && !tpl.letter) {
    for (const k of ["cover", "numbered"]) if (typeof pages[k] === "boolean") out[k] = pages[k];
    if (typeof pages.toc === "boolean") out.toc = pages.toc && n >= 3;
  }
  return out;
}

/** The footnotes as numbered on the page (dsl.footnote_order): by first call, then the ones never called. */
export function footnotes(doc) {
  const defs = new Map((doc?.footnotes || []).map((x) => [String(x.n), x.text || ""]));
  const urls = new Map((doc?.footnotes || []).map((x) => [String(x.n), x.url || ""]));
  const order = [];
  const scan = (s) => {
    for (const m of String(s || "").matchAll(FOOT))
      if (defs.has(m[1]) && !order.includes(m[1])) order.push(m[1]);
  };
  for (const b of doc?.blocks || [])
    for (const p of b.parts || []) {
      scan(p.text);
      for (const i of p.items || []) if (typeof i === "string") scan(i);
      for (const r of p.rows || []) for (const c of r) if (typeof c === "string") scan(c);
    }
  for (const k of defs.keys()) if (!order.includes(k)) order.push(k);
  return order.map((key, i) => ({ key, n: i + 1, text: defs.get(key), url: urls.get(key) || "" }));
}

/** Heading numbers and figure numbers, as docx_out.outline gives them: {heads: {bid: "2."}, subs: Map, figs: Map}. */
export function numbering(doc) {
  const lk = look(doc);
  const heads = {};
  const subs = new Map();
  const figs = new Map();
  let fig = 0;
  (doc?.blocks || []).forEach((b, i) => {
    heads[b.id] = lk.numbered && !lk.letter ? `${i + 1}.` : "";
    let sub = 0;
    for (const p of b.parts || []) {
      if (p.t === "heading" && (p.level || 2) <= 2) {
        sub += 1;
        if (lk.numbered && !lk.letter) subs.set(p, `${i + 1}.${sub}`);
      } else if ((p.t === "image" && p.media) || p.t === "chart") figs.set(p, ++fig);
    }
  });
  return { heads, subs, figs };
}

/** Text with its footnote calls as superscript numbers (text nodes and <sup>, nothing parsed). Each <sup> keeps its
 * note's key (data-fn): the editor turns it back into « [^key] » (sourceOf). */
export function withMarks(text, marks) {
  return refRuns(text, marks, { keepUnknown: false }).map((r) =>
    r[0] === "fn" ? h("sup", { class: "cv-fn", "data-fn": r[1], text: String(r[2]) }) : r[1],
  );
}

/** Text split around its footnote calls: [["text", s] | ["fn", key, n]]. A call to a note the document does not
 * have is dropped on the page (keepUnknown false) but stays text in the editor: a typed « [^9] » is never lost. */
export function refRuns(text, marks, { keepUnknown = true } = {}) {
  const out = [];
  let pos = 0;
  const s = String(text ?? "");
  const push = (x) => {
    if (!x) return;
    const last = out.at(-1);
    if (last?.[0] === "text") last[1] += x;
    else out.push(["text", x]);
  };
  for (const m of s.matchAll(FOOT)) {
    push(s.slice(pos, m.index));
    const n = marks?.get(m[1]);
    if (n) out.push(["fn", m[1], n]);
    else if (keepUnknown) push(m[0]);
    pos = m.index + m[0].length;
  }
  push(s.slice(pos));
  return out;
}

/** The source text of a field being edited: its text, each footnote call (a <sup data-fn>) back to « [^key] », a
 * line break as « \n ». Any node tree (the field, a copied DocumentFragment, a test double). */
export function sourceOf(node) {
  let out = "";
  for (const c of node?.childNodes || []) {
    if (c.nodeType === 3) out += c.nodeValue;
    else if (c.nodeType !== 1) continue;
    else if (c.getAttribute?.("data-fn")) out += `[^${c.getAttribute("data-fn")}]`;
    else if (c.tagName === "BR") out += "\n";
    else {
      // a line the browser wrapped in its own <div> (contenteditable="true" where plaintext-only is missing)
      if (/^(DIV|P)$/.test(c.tagName) && out && !out.endsWith("\n")) out += "\n";
      out += sourceOf(c);
    }
  }
  return out;
}

/** A passage copied from ANOTHER document, pasted in a field: its footnote calls (the keys its copy carried, see
 * canvas.js onCopy) dropped, since keys are per document and « [^1] » there is another source here. Any other text is
 * left as it is, « [^a-z] » or a typed « [^9] » included, exactly as typing it would. */
export function pastedRefs(text, keys) {
  const drop = new Set(keys || []);
  return String(text ?? "").replace(FOOT, (m, k) => (drop.has(k) ? "" : m));
}

/** The notes among ``keys`` that nothing in the document calls any more (an edit removed their last call): the
 * editor drops them in the same version, so the page and the .docx never list a note nothing points to. */
export function orphanNotes(doc, keys) {
  const all = JSON.stringify(doc?.blocks || []);
  const defs = new Set((doc?.footnotes || []).map((x) => String(x.n)));
  return [...new Set(keys || [])].filter((k) => defs.has(k) && !all.includes(`[^${k}]`));
}

/** The keys of the footnote calls in a text. */
export function refKeys(text) {
  return [...String(text ?? "").matchAll(FOOT)].map((m) => m[1]);
}

/** Footnote calls inside rendered Markdown: walk its text nodes and split them around « [^x] ». */
export function markTextNodes(root, marks) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const hits = [];
  while (walker.nextNode()) if (/\[\^[\w-]{1,8}\]/.test(walker.currentNode.nodeValue)) hits.push(walker.currentNode);
  for (const node of hits) node.replaceWith(...withMarks(node.nodeValue, marks));
}

// a Word file opened in Bird shows the date it carries, never today's (the file has none: nothing is added to it)
const dateText = (doc) =>
  doc.date ||
  (doc.source?.kind === "docx"
    ? ""
    : new Date().toLocaleDateString(lang() === "en" ? "en-GB" : "fr-FR", { day: "numeric", month: "long", year: "numeric" }));

/**
 * The document view: pages of paper. ``api`` gives the canvas's own pieces (editable text, the section tools, the
 * picture, chart and table views, the variants chooser) so this file only lays out.
 */
export function docView(a, doc, api) {
  const lk = look(doc);
  const num = numbering(doc);
  const notes = footnotes(doc);
  const marks = new Map(notes.map((x) => [x.key, x.n]));
  const flow = []; // the elements of the body, in order: laid out on pages by paginate()
  const tocRows = [];
  if (lk.letter) flow.push(...letterHead(doc, api));
  doc.blocks.forEach((b, i) => {
    const pending = api.pendingFor(a, b.id);
    // the text before a Word file's first heading: a section with no heading, as in the file
    const untitled = !b.title && doc.source?.kind === "docx" && doc.source.pre === b.id;
    const head = h(
      "div",
      { class: `cv-sec-head${untitled ? " is-untitled" : ""}`, "data-bid": b.id, "data-keep": "1" },
      api.sectionTools(a, doc, b, i),
      !lk.letter &&
        !untitled &&
        h(
          "h3",
          { class: "cv-h1", id: `cv-h-${b.id}` },
          num.heads[b.id] && h("span", { class: "cv-num", text: num.heads[b.id] }),
          api.editable("span", "cv-h1-text", b.title, `${b.id}:title`, { label: t("cv.edit.title") }),
        ),
    );
    flow.push(head);
    if (!lk.letter && !untitled) tocRows.push({ level: 1, num: num.heads[b.id], text: b.title, anchor: `cv-h-${b.id}` });
    if (pending) {
      flow.push(api.variantsBox(a, doc, b, pending));
      return;
    }
    // a section « en deux colonnes » (layout: columns, a design edit): its parts in one two-column box, as the .docx
    // lays it out (a continuous section with w:cols num=2); one column under 600 px of page
    const cols = columnsOf(b, lk) ? h("div", { class: "cv-cols", "data-layout": "columns" }) : null;
    b.parts.forEach((p, k) => {
      const el = part(doc, b, p, k, { api, num, marks, lk });
      if (!el) return;
      // the rich editor finds a section's parts by it (canvas-editor.js: shown in place, hidden while it edits)
      for (const x of [el].flat()) if (x instanceof Element) x.setAttribute("data-part", `${b.id}:${k}`);
      if (p.t === "heading" && (p.level || 2) <= 2 && !lk.letter)
        tocRows.push({ level: 2, num: num.subs.get(p) || "", text: String(p.text || "").replace(FOOT, ""), anchor: el.id });
      if (cols) cols.append(el);
      else flow.push(el);
    });
    if (cols?.childNodes.length) flow.push(cols);
  });
  if (notes.length)
    flow.push(
      h("h4", { class: "cv-h2 cv-notes-title", "data-keep": "1", text: t("cv.doc.notes") }),
      h(
        "ol",
        { class: "cv-notes" },
        notes.map((x) =>
          h(
            "li",
            { value: String(x.n) },
            h("sup", { class: "cv-fn", text: String(x.n) }),
            " ",
            x.text,
            /^https:\/\//.test(x.url || "")
              ? [" — ", h("a", { class: "cv-note-link", href: x.url, target: "_blank", rel: "noopener noreferrer", text: shortLink(x.url) })]
              : null,
          ),
        ),
      ),
    );
  const front = [];
  // the header picture (doc.cover): above the title on the cover page or the compact head; a letter has none
  const hero = lk.letter ? null : api.headerPicture?.(a, doc) || null;
  if (lk.cover) front.push(coverPage(doc, lk, api, hero));
  const head = !lk.cover && !lk.letter ? compactHead(doc, lk, api, hero) : null;
  const toc = lk.toc ? tocBox(tocRows) : null;
  const root = h("div", {
    class: `cv-doc cv-tpl-${lk.template}${lk.letter ? " is-letter" : ""}`,
    "data-template": lk.template,
  });
  root._layout = { front, head, toc, flow, cover: lk.cover, letter: lk.letter, title: doc.title || "" };
  paginate(root);
  return root;
}

/** Does this section run in two columns (docx_out: w:cols num=2)? Never in a letter. */
export function columnsOf(b, lk) {
  return b?.layout === "columns" && !lk?.letter;
}

function part(doc, b, p, k, { api, num, marks, lk }) {
  const path = `${b.id}:p${k}`;
  if (p.t === "text") {
    const el = api.mdBlock(p.text, `${path}:text`);
    markTextNodes(el, marks);
    return el;
  }
  if (p.t === "heading") {
    const level = (p.level || 2) <= 2 ? 2 : 3;
    const n = level === 2 ? num.subs.get(p) : "";
    const el = h(
      level === 2 ? "h4" : "h5",
      { class: `cv-h${level}`, id: `cv-h-${b.id}-${k}`, "data-keep": "1" },
      n && h("span", { class: "cv-num", text: n }),
      api.editable("span", "", p.text, `${path}:text`),
    );
    markTextNodes(el, marks);
    return el;
  }
  if (p.t === "callout") {
    const tone = p.tone === "ok" ? "key" : p.tone || "info";
    const el = h(
      "aside",
      { class: `cv-callout cv-tone-${tone}`, role: "note", "aria-label": t(`cv.doc.tone.${tone}`) },
      h("span", { class: "cv-callout-label", text: t(`cv.doc.tone.${tone}`) }),
      api.editable("p", "", p.text, `${path}:text`, { multiline: true }),
    );
    markTextNodes(el, marks);
    return el;
  }
  if (p.t === "list") {
    const el = api.textParts(b, [p])[0];
    markTextNodes(el, marks);
    return el;
  }
  if (p.t === "table") {
    const el = api.tableOf(b, p, k);
    markTextNodes(el, marks);
    return el;
  }
  if (p.t === "image") {
    const n = num.figs.get(p);
    const m = api.mediaMeta(doc, p.media);
    const fig = api.picture(doc, b, p, { cls: "cv-figure", eager: true });
    // a size chosen for it (dsl « width »: a share of the text column), centred as in the .docx
    if (p.width >= 20 && p.width < 100) fig.style.cssText = `max-inline-size: ${p.width}%; margin-inline: auto`;
    if (n) fig.append(caption(n, p.caption || (m?.kind === "web" ? m?.alt : "") || "", m));
    return fig;
  }
  if (p.t === "chart") {
    const n = num.figs.get(p);
    return h(
      "figure",
      { class: "cv-figure cv-figure-chart" },
      api.chartBox(p, doc.theme),
      // the source line already names the licence (« Banque mondiale (…) · CC BY 4.0 »); its page when there is one
      caption(n, p.title || b.title || "", p.source ? { credit: p.source, source: p.src?.url || "" } : null),
    );
  }
  // a quote, key figures, steps, comparison, cards, timeline: their calls are numbered and listed under « Notes »
  // like any text's (footnotes(), docx_out), as superscript numbers, never « [^1] »; a code block stays as written
  const el = api.docPart(doc, b, p, k);
  if (el && p.t !== "code") markTextNodes(el, marks);
  return el;
}

/** « fr.wikipedia.org/wiki/Boulogne_(rivière) »: decoded, no scheme, cut in the middle. */
export function shortLink(url, limit = 48) {
  let s = "";
  try {
    const u = new URL(url);
    s = (u.hostname + decodeURIComponent(u.pathname)).replace(/\/$/, "");
  } catch {
    return "";
  }
  s = s.replace(/^www\./, "");
  const c = [...s];
  return c.length <= limit ? s : `${c.slice(0, limit - 12).join("")}…${c.slice(-11).join("")}`;
}

function caption(n, text, meta) {
  const raw = String(meta?.credit || "").split(" — ").map((x) => x.trim()).filter(Boolean);
  if (meta?.licence && !raw.includes(meta.licence)) raw.push(meta.licence);
  const credit = raw.join(" · ");
  return h(
    "figcaption",
    { class: "cv-caption" },
    h("strong", { text: `${t("cv.doc.figure")} ${n}` }),
    text ? ` – ${text}` : "",
    credit
      ? h(
          "span",
          { class: "cv-caption-src" },
          ` · ${t("cv.source")} : ${credit}`,
          meta?.source && /^https:\/\//.test(meta.source)
            ? [" — ", h("a", { href: meta.source, target: "_blank", rel: "noopener noreferrer", text: t("cv.doc.see") })]
            : null,
        )
      : null,
  );
}

function coverPage(doc, lk, api, hero = null) {
  return h(
    "section",
    { class: `cv-a4 cv-a4-cover${hero ? " has-hero" : ""}`, "aria-label": t("cv.cover") },
    hero,
    h(
      "div",
      { class: "cv-cover-in" },
      h("p", { class: "cv-kicker", text: lk.name }),
      api.editable("h3", "cv-doc-title", doc.title, "title", { label: t("cv.edit.title") }),
      api.editable("p", `cv-doc-sub${doc.subtitle ? "" : " cv-faint"}`, doc.subtitle || "", "subtitle"),
      h("p", { class: "cv-doc-meta", text: [dateText(doc), doc.author].filter(Boolean).join(" · ") }),
    ),
    h("div", { class: "cv-a4-foot", text: "1" }),
  );
}

function compactHead(doc, lk, api, hero = null) {
  return h(
    "header",
    { class: "cv-doc-head" },
    hero,
    h("p", { class: "cv-kicker", text: lk.name }),
    api.editable("h3", "cv-doc-title", doc.title, "title", { label: t("cv.edit.title") }),
    doc.subtitle ? api.editable("p", "cv-doc-sub", doc.subtitle, "subtitle") : null,
    [dateText(doc), doc.author].some(Boolean) &&
      h("p", { class: "cv-doc-meta", text: [dateText(doc), doc.author].filter(Boolean).join(" · ") }),
  );
}

function letterHead(doc, api) {
  const en = lang() === "en";
  return [
    h(
      "div",
      { class: "cv-letter-top", "data-keep": "1" },
      h("p", { class: "cv-letter-from", text: doc.author || "" }),
      h("p", { class: "cv-letter-date", text: `${en ? "" : "Le "}${dateText(doc)}` }),
    ),
    doc.recipient
      ? h(
          "p",
          { class: "cv-letter-to" },
          String(doc.recipient)
            .split(/\s*[\n,;]\s*/)
            .slice(0, 5)
            .flatMap((x, i) => (i ? [h("br"), x] : [x])),
        )
      : null,
    h(
      "p",
      { class: "cv-letter-obj" },
      h("strong", { text: `${t("cv.doc.object")} ` }),
      api.editable("strong", "cv-doc-title", doc.title, "title", { label: t("cv.edit.title") }),
    ),
  ].filter(Boolean);
}

function tocBox(rows) {
  return h(
    "nav",
    { class: "cv-toc", "aria-label": t("cv.doc.toc") },
    h("p", { class: "cv-toc-title", text: t("cv.doc.toc") }),
    h(
      "ol",
      null,
      rows.map((r) =>
        h(
          "li",
          { class: `cv-toc-${r.level}` },
          h(
            "a",
            {
              href: `#${r.anchor}`,
              "data-anchor": r.anchor,
              onclick: (e) => {
                e.preventDefault();
                document.getElementById(r.anchor)?.scrollIntoView({ behavior: smooth(), block: "start" });
              },
            },
            r.num ? h("span", { class: "cv-num", text: r.num }) : null,
            h("span", { class: "cv-toc-text", text: r.text || "" }),
            h("span", { class: "cv-toc-page", text: "" }),
          ),
        ),
      ),
    ),
  );
}

// ------------------------------------------------------------------ pages

const NARROW = 520; // below this width the document reads as one continuous sheet (a phone)

/**
 * Lay the body out on A4 pages (aspect 210 x 297, margins and type in container units, like a page at zoom): fill a
 * page, move on when the next element does not fit, never leave a heading alone at the bottom. Again on resize.
 */
export function paginate(root) {
  const L = root._layout;
  if (!L) return;
  const pages = [...L.front];
  const width = root.clientWidth || root.parentElement?.clientWidth || 0;
  const narrow = width > 0 && width < NARROW;
  root.classList.toggle("is-narrow", narrow);
  const start = pages.length + 1;
  const body = [L.head, L.toc, ...L.flow].filter(Boolean);
  const page = (n) =>
    h(
      "section",
      { class: "cv-a4", "aria-label": t("cv.doc.page", { n }) },
      n > 1 && !L.letter ? h("div", { class: "cv-a4-head", text: L.title }) : null,
      h("div", { class: "cv-a4-body" }),
      h("div", { class: "cv-a4-foot" }),
    );
  root.replaceChildren(...pages);
  if (!root.isConnected || narrow || !width) {
    const one = page(start);
    one.querySelector(".cv-a4-body").append(...body);
    root.append(one);
    finish(root);
    return;
  }
  // a first page to measure in: every element at its final width
  let cur = page(start);
  root.append(cur);
  let box = cur.querySelector(".cv-a4-body");
  const limit = box.clientHeight;
  let n = start;
  // after a cover page a long table of contents (7 entries or more) has a page of its own; a short one shares the
  // page of section 1, so the first page after the cover already reads as content
  const breakAfter = L.cover && L.toc && L.toc.querySelectorAll("li").length > 6 ? L.toc : null;
  for (let i = 0; i < body.length; i++) {
    const el = body[i];
    if (i > 0 && body[i - 1] === breakAfter) {
      n += 1;
      cur = page(n);
      root.append(cur);
      box = cur.querySelector(".cv-a4-body");
    }
    box.append(el);
    if (box.scrollHeight <= limit + 1 || box.children.length === 1) continue;
    // over the page: this element (and the heading right before it) starts the next page
    const moved = [el];
    const prev = el.previousElementSibling;
    if (prev?.dataset.keep && box.children.length > 2) moved.unshift(prev);
    n += 1;
    cur = page(n);
    root.append(cur);
    box = cur.querySelector(".cv-a4-body");
    box.append(...moved);
  }
  finish(root);
  relayoutOnPictures(root);
}

/** A picture that arrives after the measure changes the heights: lay the pages out again (debounced). */
function relayoutOnPictures(root) {
  for (const img of root.querySelectorAll(".cv-a4 img")) {
    if (img._cvWatch || (img.complete && img.naturalWidth)) continue;
    img._cvWatch = true;
    const again = () => {
      clearTimeout(root._imgTimer);
      root._imgTimer = setTimeout(() => paginate(root), 60);
    };
    img.addEventListener("load", again, { once: true });
    img.addEventListener("error", again, { once: true });
  }
}

function finish(root) {
  const all = [...root.querySelectorAll(".cv-a4")];
  all.forEach((p, i) => {
    const f = p.querySelector(".cv-a4-foot");
    if (f) f.textContent = `${i + 1} / ${all.length}`;
  });
  // the table of contents gets the page of each heading, like Word's « Update field »; no number at all when every
  // entry would read the same page (a column of « 2 » says nothing) or on a phone (no pages there)
  const links = [...root.querySelectorAll(".cv-toc a[data-anchor]")];
  const pages = links.map((a) => all.indexOf(root.querySelector(`#${CSS.escape(a.dataset.anchor)}`)?.closest(".cv-a4")));
  const shown = !root.classList.contains("is-narrow") && new Set(pages.filter((x) => x >= 0)).size > 1;
  links.forEach((a, i) => {
    a.querySelector(".cv-toc-page").textContent = shown && pages[i] >= 0 ? String(pages[i] + 1) : "";
  });
}

/** Watch the width: a new layout when the panel is resized (debounced). */
export function watch(root) {
  if (!("ResizeObserver" in window) || root._ro) return;
  let w = root.clientWidth;
  let timer = null;
  root._ro = new ResizeObserver(() => {
    const now = root.clientWidth;
    if (Math.abs(now - w) < 2) return;
    w = now;
    clearTimeout(timer);
    timer = setTimeout(() => paginate(root), 120);
  });
  root._ro.observe(root);
}

// ------------------------------------------------------------------ the card in the chat

/** A small first page for the chat card: the template name, the title, the subtitle, a few grey lines. */
export function thumb(doc) {
  const lk = look(doc);
  return h(
    "div",
    { class: `cv-thumb cvt-${doc.theme || "corporate"}${lk.letter ? " is-letter" : ""}`, "aria-hidden": "true" },
    h("span", { class: "cv-thumb-kicker", text: lk.name }),
    h("span", { class: "cv-thumb-title", text: doc.title || "" }),
    doc.subtitle && !lk.letter ? h("span", { class: "cv-thumb-sub", text: doc.subtitle }) : null,
    h("span", { class: "cv-thumb-lines" }, h("i"), h("i"), h("i")),
  );
}
