// What Bird Browser reads from a rendered page, run INSIDE the page (page.evaluate): the visible main text, the
// title, the language, the links of the content, the publication date the page declares, and the rendered document
// (for Bird's own extractor, trafilatura, which reads it the way it reads a fetched page). Nothing here writes to the
// page or sends anything. Kept in its own file so the tests can load it into a plain DOM.
"use strict";

/* eslint-disable no-undef */
function readPage(limits) {
  const L = Object.assign({ text: 200000, html: 2000000, links: 60 }, limits || {});
  const clean = (s) => String(s || "").replace(/[ \t\f\v ]+/g, " ").replace(/\n\s*\n\s*\n+/g, "\n\n").trim();
  // the part of the page that holds its content: <article>, <main>, [role=main], else the body
  const pick = () => {
    const cands = [...document.querySelectorAll("article, main, [role=main], #content, .content, #main")];
    let best = null;
    let bestLen = 0;
    for (const el of cands) {
      const len = (el.innerText || "").length;
      if (len > bestLen) {
        best = el;
        bestLen = len;
      }
    }
    const body = document.body;
    const bodyLen = body ? (body.innerText || "").length : 0;
    return best && bestLen >= Math.min(400, bodyLen * 0.25) ? best : body;
  };
  const main = pick();
  const text = clean(main ? main.innerText : "").slice(0, L.text);
  const meta = (sel) => {
    const el = document.querySelector(sel);
    return el ? String(el.getAttribute("content") || el.getAttribute("datetime") || "").trim() : "";
  };
  let date =
    meta('meta[property="article:published_time"]') ||
    meta('meta[name="article:published_time"]') ||
    meta('meta[itemprop="datePublished"]') ||
    meta('meta[name="date"]') ||
    meta('meta[name="DC.date.issued"]') ||
    meta('meta[property="og:published_time"]');
  if (!date) {
    for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
      const m = String(s.textContent || "").match(/"datePublished"\s*:\s*"([^"]{8,40})"/);
      if (m) {
        date = m[1];
        break;
      }
    }
  }
  if (!date && main) {
    const t = main.querySelector("time[datetime]");
    if (t) date = String(t.getAttribute("datetime") || "");
  }
  const links = [];
  const seen = new Set();
  for (const a of (main || document).querySelectorAll("a[href]")) {
    if (links.length >= L.links) break;
    let href;
    try {
      href = new URL(a.getAttribute("href"), document.baseURI).href;
    } catch {
      continue;
    }
    if (!/^https?:/i.test(href) || seen.has(href)) continue;
    const label = clean(a.innerText || a.getAttribute("aria-label") || a.title || "").slice(0, 120);
    if (!label) continue;
    seen.add(href);
    links.push({ url: href.slice(0, 500), text: label });
  }
  const html = document.documentElement ? document.documentElement.outerHTML : "";
  return {
    title: clean(document.title).slice(0, 300),
    lang: String((document.documentElement && document.documentElement.lang) || "").slice(0, 20),
    text,
    date: String(date || "").slice(0, 40),
    links,
    html: html.length > L.html ? "" : html,
    html_cut: html.length > L.html,
  };
}

// Consent banners: the button that REFUSES (never « accept »), when the page offers one. Refusing sends the least
// to the site and keeps nothing (the browser context is thrown away after the read). Returns what was clicked.
function refuseConsent() {
  const WORDS =
    /^(tout refuser|refuser tout|refuser|je refuse|continuer sans accepter|reject all|reject|decline|decline all|only necessary|necessary only|use necessary cookies only|alle ablehnen|ablehnen|rechazar todo|rifiuta tutto)$/i;
  const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().replace(/[×✕]$/, "").trim();
  const nodes = document.querySelectorAll("button, [role=button], a[href='#'], input[type=button], input[type=submit]");
  for (const el of nodes) {
    const label = norm(el.innerText || el.value || el.getAttribute("aria-label"));
    if (label.length > 60 || !WORDS.test(label)) continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    el.click();
    return label.slice(0, 60);
  }
  return "";
}

module.exports = { readPage, refuseConsent };
