// « Bird est en bêta » (beta-pause-data.js, beta-pause.js): every hosted model switched off in the console.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { test } from "node:test";

import {
  BETA_FILM,
  BETA_STRINGS,
  CONTACT,
  betaText,
  checkContact,
  cleanMessage,
  contactCount,
  contactErrorKey,
  filmAutoplay,
} from "../../birds/web/static/beta-pause-data.js";
import { errorText } from "../../birds/web/static/errors.js";
import { STRINGS } from "../../birds/web/static/i18n.js";

const static_ = (p) => new URL(`../../birds/web/static/${p}`, import.meta.url);

test("French and English say the same things", () => {
  assert.deepEqual(Object.keys(BETA_STRINGS.fr).sort(), Object.keys(BETA_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) for (const v of Object.values(BETA_STRINGS[lang])) assert.ok(v.trim());
  assert.equal(betaText("fr").title, "Bird est en bêta");
  assert.equal(betaText("de").title, "Bird est en bêta"); // French first
  assert.equal(betaText("en").title, "Bird is in beta");
  assert.match(betaText("fr").credit, /© Bird/);
});

test("no address in clear anywhere in the dialog: « Nous écrire » opens a form", () => {
  for (const f of ["beta-pause-data.js", "beta-pause.js", "beta-pause.css", "i18n.js"]) {
    const src = readFileSync(static_(f), "utf8");
    assert.ok(!/[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}/.test(src.replace(/\/\/ .*$/gm, "")), f);
    assert.ok(!src.includes("mailto:"), f);
  }
  assert.equal(betaText("fr").write, "Nous écrire");
  assert.equal(betaText("en").write, "Write to us");
  assert.ok(!/ à$/.test(betaText("fr").ask) && !/ at$/.test(betaText("en").ask)); // no dangling « à » + address
  const src = readFileSync(static_("beta-pause.js"), "utf8");
  assert.ok(src.includes('fetch("/api/contact"')); // same origin only (strict CSP)
  for (const a of ['autocomplete: "email"', 'autocomplete: "name"', 'name: "website"', 'tabindex: "-1"', 'role: "alert"',
    'role: "status"', '"aria-invalid"', "aria-describedby", "for: id", "novalidate"]) assert.ok(src.includes(a), a);
  assert.ok(!src.includes("innerHTML"));
});

test("the message is checked and cleaned like the server does", () => {
  const { errors, body } = checkContact({ message: "  Bonjour\r\n\r\n\r\n\r\nune idée‮ !\u0007 ", email: " A@Exemple.FR ", name: " Jo\n  Lo " }, "fr");
  assert.deepEqual(errors, {});
  assert.deepEqual(body, { message: "Bonjour\n\nune idée !", lang: "fr", email: "a@exemple.fr", name: "Jo Lo" });
  assert.deepEqual(checkContact({ message: "court" }).errors, { message: "errShort" });
  assert.deepEqual(checkContact({ message: "​".repeat(20) + "abc" }).errors, { message: "errShort" });
  assert.deepEqual(checkContact({ message: "x".repeat(CONTACT.max + 1) }).errors, { message: "errLong" });
  assert.deepEqual(checkContact({ message: "x".repeat(CONTACT.max) }).errors, {});
  assert.deepEqual(checkContact({ message: "Un message correct.", email: "a@b" }).errors, { email: "errEmail" });
  assert.deepEqual(checkContact({ message: "Un message correct.", email: "" }).body, { message: "Un message correct.", lang: "fr" });
  assert.equal(checkContact({ message: "Un message correct.", website: "x" }).body.website, "x"); // the bot's field, sent
  assert.equal(checkContact({ message: "Un message correct." }, "en").body.lang, "en");
  assert.equal(cleanMessage("a\n\n\n\nb\t c  "), "a\n\nb  c");
  for (const k of ["errShort", "errLong", "errEmail"]) assert.ok(betaText("fr")[k] && betaText("en")[k]);
});

test("each failed send has calm words, and the text is said to be kept", () => {
  assert.equal(contactErrorKey(0, null), "errNetwork");
  assert.equal(contactErrorKey(429, "rate_limited"), "errRate");
  assert.equal(contactErrorKey(422, "message_short"), "errShort");
  assert.equal(contactErrorKey(422, "message_long"), "errLong");
  assert.equal(contactErrorKey(422, "bad_email"), "errEmail");
  assert.equal(contactErrorKey(503, "closed"), "errClosed");
  assert.equal(contactErrorKey(503, "unavailable"), "errFailed");
  assert.equal(contactErrorKey(403, "cross_origin"), "errFailed");
  for (const k of ["errNetwork", "errRate", "errFailed"]) {
    assert.match(betaText("fr")[k], /conservé/);
    assert.match(betaText("en")[k], /kept/);
  }
  assert.equal(contactCount("fr", 1234), "1 234 / 4 000");
  assert.equal(contactCount("en", 12), "12 / 4,000");
});

test("the film plays muted on its own, never under « réduire les animations »", () => {
  assert.equal(filmAutoplay(false), true);
  assert.equal(filmAutoplay(true), false);
  const src = readFileSync(static_("beta-pause.js"), "utf8");
  for (const attr of ['preload: "none"', "muted: true", "playsinline: true", "controls: auto", "loop: true"])
    assert.ok(src.includes(attr), attr);
  assert.ok(src.includes("prefers-reduced-motion: reduce"));
  assert.ok(src.includes("showModal()")); // a native modal: focus kept inside, Escape closes
  assert.ok(!/https?:\/\//.test(src.replace(/\/\/ .*$/gm, ""))); // never a third party (strict CSP)
});

test("the film and its poster are served from Bird's own origin, loaded only with the dialog", () => {
  for (const f of [BETA_FILM.src, BETA_FILM.poster]) assert.ok(existsSync(static_(f)), f);
  assert.ok(statSync(static_(BETA_FILM.src)).size < 2_300_000);
  const app = readFileSync(static_("app.js"), "utf8");
  assert.ok(app.includes('import("./beta-pause.js")') && !app.includes('from "./beta-pause.js"'));
  assert.ok(!app.includes("bird-beta.mp4"));
});

test("the page's own strings exist in both languages, and a refused turn reads calmly", () => {
  for (const k of ["composer.send.off", "model.state.off", "status.off", "status.off.more", "mm.beta",
    "error.models_disabled", "set.mode.server.off"]) {
    assert.ok(STRINGS.fr[k] && STRINGS.en[k], k);
  }
  const t = (k) => STRINGS.fr[k] || k;
  assert.equal(errorText("models_disabled", t, "server"), STRINGS.fr["error.models_disabled"]);
  assert.match(STRINGS.fr["error.models_disabled"], /bêta/);
});
