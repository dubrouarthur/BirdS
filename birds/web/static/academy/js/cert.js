// The Bird Academy certificate (docs/ACADEMY.md § 6.3): the same drawing on screen, in print (A4 landscape, print
// CSS) and as a PNG drawn here by canvas from local images only (no network, no third party).

import { art, largest } from "./art.js";
import { h, s } from "./dom.js";
import { partnerLogo } from "./program.js";
import { pledgeLabel } from "../widgets/dilemma.js";

export const fmtDate = (iso, lang) => {
  const d = new Date(`${iso}T12:00:00Z`);
  return Number.isNaN(d.getTime()) ? iso : new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "fr-FR", { dateStyle: "long", timeZone: "UTC" }).format(d);
};

export const pct = (s, n) => (n ? Math.floor((s / n) * 100) : 0);

/** The signature line: a hand-drawn stroke of our own (SVG), never an image of anyone's signature. */
export const signature = () => s("svg", { class: "ac-cert-sig", viewBox: "0 0 220 50", "aria-hidden": "true" },
  s("path", { d: "M6 36 C 22 8, 34 8, 30 30 S 52 44, 62 22 S 80 10, 84 30 C 88 44, 102 40, 112 24 S 132 12, 140 30 S 170 38, 214 18" }));

const QR_PATH = /^(?:M\d{1,3} \d{1,3}h\d{1,3}v1h-\d{1,3}z){1,40000}$/;
export const qrOk = (q) => !!q && typeof q.path === "string" && QR_PATH.test(q.path) && Number.isInteger(q.size) && q.size >= 21 && q.size <= 185;

function qrSvg(q) {
  if (!qrOk(q)) return null;
  const width = Math.min(224, 2 * q.size);
  return s("svg", { class: "ac-cert-qr", width, height: width, viewBox: `0 0 ${q.size} ${q.size}`, "shape-rendering": "crispEdges", "aria-hidden": "true" },
    s("rect", { width: q.size, height: q.size, class: "ac-qr-paper" }), s("path", { d: q.path, class: "ac-qr-ink" }));
}

// A shortened signed address cannot verify anything. Keep the whole token in the
// link, never in the visible caption or a tracking query. The API can supply the
// original language's route for a certificate opened in the other language.
export function verificationLink(issued, current) {
  const page = new URL(current);
  page.hash = page.search = "";
  try {
    const url = new URL(issued, page);
    if ((url.origin === page.origin || url.origin === "https://www.askbird.io") && !url.username && !url.password &&
        /^\/(?:academie\/(?:certificat|attestation)|en\/academy\/(?:certificate|attestation))\//.test(url.pathname) &&
        url.pathname.split("/").pop() === page.pathname.replace(/\/+$/, "").split("/").pop())
      return url.origin + url.pathname;
  } catch { /* use the verified page */ }
  return page.href;
}

/** Legacy links keep the original exam label and score. New credentials use only the signed quiz results. */
export function certificateText(lang, t, data) {
  if (data.legacy_exam || !data.scope) return t;
  const single = data.scope === "course";
  return (key, ...args) => {
    if (key === "cert.heading") return t(single ? "cert.course" : "cert.final");
    if (key === "cert.sub" && single) return data.courses[0].title[lang];
    if (key === "cert.score") return `${t(single ? "cert.quizScore" : "cert.totalScore")} · ${args[0]}/${args[1]} · ${args[2]} %`;
    return t(key, ...args);
  };
}

/** Partner awards never assert an exam score, a diploma, or completion of all eight public courses. */
export function awardText(lang, t, data) {
  const fr = lang !== "en";
  const independent = data?.self_service === true;
  const words = {
    "cert.heading": fr ? "Attestation de réussite" : "Programme completion award",
    "cert.sub": data?.title,
    "cert.awarded": fr ? "décernée à" : "awarded to",
    "cert.courses": fr ? "Parcours validés" : "Courses completed",
    "cert.mention": independent
      ? (fr ? "Parcours créé par un tiers. Attestation non diplômante." : "Programme created by a third party. Not an academic degree.")
      : (fr ? "Attestation de parcours, non diplômante." : "Programme award, not an academic degree."),
    "cert.organisation": independent ? t("cert.organisation", data.partner) : data?.partner,
    "cert.valid": fr ? "Attestation vérifiée et signée par Bird" : "Award verified and signed by Bird",
    "cert.invalid": fr ? "Cette attestation n’est pas valide" : "This award is invalid",
    "cert.reason.revoked": fr ? "Cette attestation a été révoquée." : "This award has been revoked.",
    "cert.reason.other": fr ? "Vérification impossible." : "Verification failed.",
    "cert.png": fr ? "Télécharger l’attestation PNG" : "Download award PNG",
  };
  return (key, ...args) => words[key] || t(key, ...args);
}

const metadata = (c, lang, t) => [t("cert.date", fmtDate(c.date, lang)),
  c.program_id ? "" : t("cert.score", c.score, c.total, pct(c.score, c.total))].filter(Boolean).join(" · ");

export function certificateView(c, { lang, t, staticBase }) {
  const url = new URL(c.url);
  const qr = qrSvg(c.qr);
  const logo = (dark) => h("img", { class: `ac-cert-logo ${dark ? "is-dark" : "is-light"}`, src: `${staticBase}brand/logo-horizontal${dark ? "-dark" : ""}.svg`, alt: dark ? "" : "Bird", width: 150, height: 40 });
  return h("article", { class: c.program_id ? "ac-cert ac-award" : "ac-cert ac-public", "aria-label": t("cert.heading") },
    h("div", { class: "ac-cert-frame" },
      h("header", { class: "ac-cert-head" }, logo(false), logo(true),
        c.program_id ? h("div", { class: "ac-award-partner" }, h("strong", { text: t("cert.organisation") }), partnerLogo(c.logo))
          : h("p", { class: "ac-cert-made", text: t("app.made") })),
      h("div", { class: "ac-cert-body" },
        h("div", { class: "ac-cert-text" },
          h("p", { class: "ac-cert-title", text: t("cert.heading") }),
          h("p", { class: "ac-cert-sub", text: t("cert.sub") }),
          h("p", { class: "ac-cert-awarded", text: t("cert.awarded") }),
          h("p", { class: "ac-cert-name", text: c.name }),
          h("p", { class: "ac-cert-meta", text: metadata(c, lang, t) }),
          h("p", { class: "ac-cert-k", text: c.scope === "course" ? "Bird Academy" : t("cert.courses") }),
          h("ul", { class: "ac-cert-courses" }, c.courses.map((x) => h("li", {}, s("svg", { viewBox: "0 0 20 20", class: "ac-icon", "aria-hidden": "true" }, s("path", { d: "M4.5 10.5l3.5 3.5 7.5-8" })), (x.title && x.title[lang]) || x.id))),
          c.pledges && c.pledges.length ? h("div", { class: "ac-cert-pledges" }, h("p", { class: "ac-cert-k", text: t("cert.pledgesTitle") }),
            h("ul", {}, c.pledges.map((p) => h("li", { text: pledgeLabel(p, lang) })))) : null),
        h("div", { class: "ac-cert-art" }, art("oiseau-diplome", { lang, eager: true, cls: "ac-cert-bird" }), art("obj-parchemin", { lang, eager: true, cls: "ac-cert-seal" }))),
      h("footer", { class: "ac-cert-foot" },
        h("div", { class: "ac-cert-signer" }, signature(), h("p", { text: t("cert.sign") })),
        h("div", { class: "ac-cert-verify" }, qr,
          h("div", {}, h("p", {}, h("span", { class: "ac-cert-k", text: `${t("cert.id")} ` }), h("strong", { class: "ac-cert-id", text: c.id })),
          h("p", { class: "ac-cert-url" },
            h("a", { href: url.href, rel: "noreferrer", text: t("cert.verifyAt", url.host) }),
            qr ? " " + t("cert.scan") : ""),
          h("p", { text: t("cert.mention") }),
          c.self_service && h("p", { text: t("cert.independent") })))),
      h("p", { class: "ac-cert-brand", text: `${t("app.brand")} · ${t("app.made")} · ${t("foot.credit")}` })));
}

function load(src) {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

/** The certificate as a PNG (A4 landscape at 300 dpi: 3508 × 2480), drawn from local files only. */
export async function certificatePNG(c, { lang, t, staticBase }) {
  const host = new URL(c.url).host;
  const hasQr = qrOk(c.qr);
  const W = 3508;
  const H = 2480;
  const cv = document.createElement("canvas");
  cv.width = W;
  cv.height = H;
  const g = cv.getContext("2d");
  try {
    await document.fonts.ready;
  } catch {
    /* system fonts */
  }
  const ink = "#0d0d10";
  const blue = "#1d4ed8";
  const muted = "#52525b";
  g.fillStyle = c.program_id ? "#fffdf8" : "#fbf8f1";
  g.fillRect(0, 0, W, H);
  g.strokeStyle = c.program_id ? "#193e63" : "#d8cdb6";
  g.lineWidth = 10;
  g.strokeRect(110, 110, W - 220, H - 220);
  g.strokeStyle = c.program_id ? "#c39a52" : "#e9e1cf";
  g.lineWidth = 4;
  g.strokeRect(150, 150, W - 300, H - 300);
  const [logo, bird, seal] = await Promise.all([
    load(`${staticBase}brand/logo-horizontal.svg`), load((largest("oiseau-diplome") || {}).url), load((largest("obj-parchemin") || {}).url)]);
  if (logo) g.drawImage(logo, 260, 250, 600, (600 * (logo.height || 40)) / (logo.width || 150));
  g.textBaseline = "alphabetic";
  g.fillStyle = muted;
  g.font = "500 56px 'DM Sans', system-ui, sans-serif";
  g.textAlign = "right";
  if (c.program_id) {
    let partner = partnerLogo(c.logo);
    if (partner) await partner.decode().catch(() => { partner = null; });
    if (partner) {
      const scale = Math.min(256 / partner.naturalWidth, 190 / partner.naturalHeight);
      const width = partner.naturalWidth * scale, height = partner.naturalHeight * scale;
      g.drawImage(partner, W - 260 - width, 326 - height / 2, width, height);
    }
    g.font = "700 64px 'Plus Jakarta Sans', system-ui, sans-serif";
    g.fillStyle = "#193e63";
    g.fillText(t("cert.organisation"), W - (partner ? 570 : 260), 350, 1900);
    g.strokeStyle = "#e3d8c0";
    g.strokeRect(260, 460, W - 520, 1);
  } else g.fillText(t("app.made"), W - 260, 330);
  g.textAlign = "left";
  const x = 260;
  g.fillStyle = blue;
  g.font = "700 130px 'Plus Jakarta Sans', system-ui, sans-serif";
  if (c.program_id) {
    g.fillStyle = "#193e63";
    g.fillText(t("cert.heading"), x, 640, 2100);
  } else g.fillText(t("cert.heading"), x, 640, 2100);
  g.fillStyle = muted;
  g.font = "500 64px 'DM Sans', system-ui, sans-serif";
  if (c.program_id) {
    const value = c.title;
    if (g.measureText(value).width > 2070) {
      const mid = Math.floor(value.length / 2);
      const spaces = [...value.matchAll(/ /g)].map(m => m.index);
      const split = spaces.sort((a, b) => Math.abs(a - mid) - Math.abs(b - mid))[0] || mid;
      g.fillText(value.slice(0, split), x, 730, 2070);
      g.fillText(value.slice(split).trim(), x, 802, 2070);
    } else g.fillText(value, x, 750);
  } else g.fillText(t("cert.sub"), x, 740, 2100);
  g.font = "italic 400 60px 'DM Sans', system-ui, sans-serif";
  g.fillText(t("cert.awarded"), x, 900);
  g.fillStyle = ink;
  let size = 190;
  g.font = `800 ${size}px 'Plus Jakarta Sans', system-ui, sans-serif`;
  while (g.measureText(c.name).width > 2000 && size > 90) {
    size -= 10;
    g.font = `800 ${size}px 'Plus Jakarta Sans', system-ui, sans-serif`;
  }
  if (g.measureText(c.name).width > 2000 && c.name.includes(" ")) {
    // Split near the middle without breaking a surname. Reserve the right column for the illustration.
    const spaces = [...c.name.matchAll(/ /g)].map(m => m.index);
    const mid = c.name.length / 2;
    const cut = spaces.sort((a, b) => Math.abs(a - mid) - Math.abs(b - mid))[0];
    g.fillText(c.name.slice(0, cut), x, 1000, 2000);
    g.fillText(c.name.slice(cut + 1), x, 1100, 2000);
  } else g.fillText(c.name, x, 1100, 2000);
  g.fillStyle = muted;
  g.font = "500 58px 'DM Sans', system-ui, sans-serif";
  g.fillText(metadata(c, lang, t), x, 1220);
  g.fillStyle = ink;
  g.font = "700 50px 'DM Sans', system-ui, sans-serif";
  g.fillText(c.scope === "course" ? "BIRD ACADEMY" : t("cert.courses").toUpperCase(), x, 1360);
  g.font = "500 54px 'DM Sans', system-ui, sans-serif";
  c.courses.forEach((co, i) => {
    const col = i % 2;
    const row = Math.floor(i / 2);
    g.fillStyle = blue;
    g.fillText("✓", x + col * 1050, 1450 + row * 80);
    g.fillStyle = ink;
    g.fillText((co.title && co.title[lang]) || co.id, x + 70 + col * 1050, 1450 + row * 80, 930);
  });
  let y = 1450 + Math.ceil(c.courses.length / 2) * 80;
  if (c.pledges && c.pledges.length) {
    g.font = "700 46px 'DM Sans', system-ui, sans-serif";
    g.fillText(t("cert.pledgesTitle").toUpperCase(), x, y);
    g.font = "500 40px 'DM Sans', system-ui, sans-serif";
    y += 50;
    for (const p of c.pledges) {
      g.fillText(`· ${pledgeLabel(p, lang)}`, x, y, 2100);
      y += 48;
    }
  }
  if (bird) g.drawImage(bird, 2500, 520, 720, (720 * bird.height) / bird.width);
  if (seal) g.drawImage(seal, 2440, 1420, 380, (380 * seal.height) / seal.width);
  // signature
  g.strokeStyle = ink;
  g.lineWidth = 7;
  g.lineCap = "round";
  g.beginPath();
  const sx = x;
  const sy = 2080;
  g.moveTo(sx, sy);
  g.bezierCurveTo(sx + 120, sy - 160, sx + 200, sy - 160, sx + 170, sy - 30);
  g.bezierCurveTo(sx + 260, sy + 40, sx + 330, sy - 120, sx + 420, sy - 80);
  g.bezierCurveTo(sx + 520, sy - 40, sx + 600, sy - 140, sx + 860, sy - 110);
  g.stroke();
  g.lineWidth = 3;
  g.strokeStyle = "#c9bfa9";
  g.beginPath();
  g.moveTo(sx, sy + 40);
  g.lineTo(sx + 900, sy + 40);
  g.stroke();
  g.fillStyle = muted;
  g.font = "500 46px 'DM Sans', system-ui, sans-serif";
  g.fillText(t("cert.sign"), sx, sy + 110);
  if (hasQr) {
    const q = Math.floor(360 / c.qr.size) * c.qr.size;
    const k = q / c.qr.size;
    g.fillStyle = "#ffffff";
    g.fillRect(W - 260 - q, 1560, q, q);
    g.save();
    g.translate(W - 260 - q, 1560);
    g.scale(k, k);
    g.fillStyle = "#000000";
    g.fill(new Path2D(c.qr.path));
    g.restore();
  }
  g.textAlign = "right";
  g.fillStyle = ink;
  g.font = "700 60px ui-monospace, Menlo, Consolas, monospace";
  g.fillText(c.id, W - 260, 2000);
  g.fillStyle = muted;
  g.font = "500 40px 'DM Sans', system-ui, sans-serif";
  g.fillText(t(hasQr ? "cert.scanAt" : "cert.noQr", host), W - 260, 2070, 1750);
  g.fillText(t("cert.mention"), W - 260, 2130, 1750);
  if (c.self_service) g.fillText(t("cert.independent"), W - 260, 2190, 1750);
  g.textAlign = "center";
  g.font = "500 38px 'DM Sans', system-ui, sans-serif";
  g.fillText(`${t("app.brand")} · ${t("app.made")} · ${t("foot.credit")}`, W / 2, H - 190);
  return new Promise((resolve) => cv.toBlob((b) => resolve(b), "image/png"));
}
