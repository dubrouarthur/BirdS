// « Télécharger » → Markdown (.md) and web page (.html) for a document or a deck, beside the .docx, .pptx and PDF
// the server's office engine builds. Built here, in this browser, from the document model: nothing is sent anywhere.
// Pure, no DOM: tests/js/canvas-export.test.mjs.
//
// Security: every text is escaped (esc) before it reaches the HTML string; a link is kept only for http(s) and
// mailto; the page carries no script, its stylesheet is inline and its Content-Security-Policy forbids any fetch
// but its own embedded pictures (data:).

import { markRuns } from "./canvas-marks.js";

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
const safeHref = (u) => (/^(https?:\/\/|mailto:)/i.test(String(u || "").trim()) ? String(u).trim() : "");

/** One inline text as HTML: bold, italic, underline, code, links (http, https, mailto), footnote calls numbered
 * from ``notes`` (key → n). */
export function inlineHtml(text, notes = new Map()) {
  return markRuns(text)
    .map((r) => {
      if (r.fn) {
        const n = notes.get(r.fn);
        return n ? `<sup><a href="#fn-${n}" id="ref-${n}">${n}</a></sup>` : "";
      }
      let x = esc(r.text);
      for (const m of r.marks || []) x = m === "b" ? `<strong>${x}</strong>` : m === "i" ? `<em>${x}</em>` : m === "u" ? `<u>${x}</u>` : m === "code" ? `<code>${x}</code>` : x;
      const href = safeHref(r.href);
      return href ? `<a href="${esc(href)}">${x}</a>` : x;
    })
    .join("");
}

function table(rows, head = true) {
  if (!rows?.length) return "";
  const [first, ...rest] = head ? rows : [null, ...rows];
  const th = first ? `<thead><tr>${first.map((c) => `<th scope="col">${esc(c)}</th>`).join("")}</tr></thead>` : "";
  return `<table>${th}<tbody>${rest.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}

function partHtml(p, ctx) {
  const inl = (s) => inlineHtml(s, ctx.notes);
  switch (p.t) {
    case "heading":
      return `<h3>${inl(p.text)}</h3>`;
    case "callout":
      return `<aside class="callout">${inl(p.text)}</aside>`;
    case "quote":
      return `<blockquote><p>${inl(p.text)}</p>${p.by ? `<footer>— ${esc(p.by)}</footer>` : ""}</blockquote>`;
    case "list": {
      const tag = p.ordered ? "ol" : "ul";
      return `<${tag}>${(p.items || []).map((i) => `<li${String(i).startsWith("  ") ? ' class="sub"' : ""}>${inl(String(i).trim())}</li>`).join("")}</${tag}>`;
    }
    case "kpi":
      return `<ul class="kpi">${(p.items || [])
        .map((k) => `<li><strong>${esc(k.value)}</strong> ${esc(k.label)}${k.delta ? ` <span>(${esc(k.delta)})</span>` : ""}</li>`)
        .join("")}</ul>`;
    case "timeline":
      return `<ol class="timeline">${(p.items || []).map((x) => `<li><strong>${esc(x.when)}</strong> ${inl(x.what)}</li>`).join("")}</ol>`;
    case "table":
      return `<figure>${table(p.rows)}${p.caption ? `<figcaption>${esc(p.caption)}</figcaption>` : ""}</figure>`;
    case "chart":
      return `<figure>${table([p.columns || [], ...(p.rows || [])])}<figcaption>${esc(p.title || p.caption || "")}${p.source ? ` · ${esc(ctx.sourceWord)} : ${esc(p.source)}` : ""}</figcaption></figure>`;
    case "code":
      return `<pre><code>${esc(p.text)}</code></pre>`;
    case "image": {
      const m = ctx.image?.(p.media) || null;
      if (!m?.src || !/^data:image\/(png|jpeg|webp);base64,/.test(m.src)) return "";
      const credit = m.credit ? `${esc(ctx.creditWord)} : ${esc(m.credit)}` : "";
      const cap = [p.caption ? esc(p.caption) : "", credit].filter(Boolean).join(" · ");
      return `<figure><img src="${m.src}" alt="${esc(p.alt || p.caption || "")}">${cap ? `<figcaption>${cap}</figcaption>` : ""}</figure>`;
    }
    default:
      return p.text ? `<p>${inl(p.text)}</p>` : "";
  }
}

const STYLE = `
:root{color-scheme:light dark;--ink:#16181d;--muted:#5b6170;--line:#d9dce3;--accent:#1e5bd8;--soft:#eef2fb;--bg:#fff}
@media (prefers-color-scheme:dark){:root{--ink:#e8eaf0;--muted:#a3a9b8;--line:#3a3f4b;--accent:#7fa4ee;--soft:#1d2433;--bg:#121418}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:46rem;margin:0 auto;padding:2.5rem 1.25rem 4rem}h1{font-size:2rem;line-height:1.2;margin:0 0 .4rem}
.sub-title{color:var(--muted);margin:0 0 2rem}h2{font-size:1.35rem;margin:2.2rem 0 .6rem}h3{font-size:1.1rem;margin:1.4rem 0 .4rem}
a{color:var(--accent)}aside.callout{background:var(--soft);border-left:4px solid var(--accent);padding:.75rem 1rem;border-radius:6px;margin:1rem 0}
blockquote{margin:1rem 0;padding-left:1rem;border-left:3px solid var(--line)}blockquote footer{color:var(--muted)}
li.sub{margin-left:1.5rem}ul.kpi{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:.75rem}
ul.kpi li{border:1px solid var(--line);border-radius:8px;padding:.5rem .75rem}figure{margin:1.25rem 0;overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:.95em}th,td{border:1px solid var(--line);padding:.4rem .6rem;text-align:left}
th{background:var(--soft)}figcaption{color:var(--muted);font-size:.875em;margin-top:.35rem}img{max-width:100%;height:auto;border-radius:6px}
pre{background:var(--soft);padding:.75rem 1rem;border-radius:6px;overflow-x:auto}.notes{color:var(--muted);font-size:.9em;border-top:1px solid var(--line);margin-top:.75rem;padding-top:.5rem}
footer.made{margin-top:3rem;color:var(--muted);font-size:.85em;border-top:1px solid var(--line);padding-top:1rem}
@media print{a{color:inherit}main{max-width:none}}`;

/**
 * A standalone web page of a document or a deck (one section per slide). ``opts``: lang ("fr" | "en"),
 * notes ([{key, n, text, url}]: the document's footnotes as its pages number them), image (media id → {src, credit}
 * or null), words ({credit, source, notes, sources, made}: the visible words, from the caller's dictionary).
 */
export function docHtml(doc, opts = {}) {
  const lang = opts.lang === "en" ? "en" : "fr";
  const words = { credit: "Crédit", source: "Source", notes: "Notes", sources: "Sources", made: "", speaker: "", ...(opts.words || {}) };
  const notesList = opts.notes || [];
  const ctx = {
    notes: new Map(notesList.map((x) => [x.key, x.n])),
    image: opts.image,
    creditWord: words.credit,
    sourceWord: words.source,
  };
  const deck = doc?.kind === "deck";
  const body = (doc?.blocks || [])
    .filter((b) => !(b.role === "sources" && doc?.sources?.length)) // the list of sources is written once, below
    .map((b) => {
      const parts = (b.parts || []).map((p) => partHtml(p, ctx)).join("\n");
      const notes = deck && b.notes ? `<p class="notes"><strong>${esc(words.speaker)}</strong> ${esc(b.notes)}</p>` : "";
      return `<section>${b.title ? `<h2>${inlineHtml(b.title, ctx.notes)}</h2>` : ""}\n${parts}${notes}</section>`;
    })
    .join("\n");
  const foot = notesList.length
    ? `<section class="footnotes"><h2>${esc(words.notes)}</h2><ol>${notesList
        .map((x) => {
          const href = safeHref(x.url);
          return `<li id="fn-${x.n}">${inlineHtml(x.text, new Map())}${href ? ` <a href="${esc(href)}">${esc(href)}</a>` : ""} <a href="#ref-${x.n}" aria-label="↩">↩</a></li>`;
        })
        .join("")}</ol></section>`
    : "";
  const sources = (doc?.sources || []).filter((s) => s && (s.title || s.url));
  const src = sources.length
    ? `<section class="sources"><h2>${esc(words.sources)}</h2><ol>${sources
        .map((s) => {
          const href = safeHref(s.url);
          const name = esc(s.title || s.url);
          const n = Number.isInteger(s.n) ? ` value="${s.n}"` : "";
          return `<li${n}>${href ? `<a href="${esc(href)}">${name}</a>` : name}${s.site ? ` · ${esc(s.site)}` : ""}</li>`;
        })
        .join("")}</ol></section>`
    : "";
  const csp = "default-src 'none'; img-src data:; style-src 'unsafe-inline'";
  return `<!doctype html>
<html lang="${lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<title>${esc(doc?.title || "")}</title>
<style>${STYLE}</style>
</head>
<body>
<main>
<h1>${esc(doc?.title || "")}</h1>
${doc?.subtitle ? `<p class="sub-title">${esc(doc.subtitle)}</p>` : ""}
${body}
${foot}
${src}
${words.made ? `<footer class="made">${esc(words.made)}</footer>` : ""}
</main>
</body>
</html>
`;
}
