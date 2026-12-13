// The hosted pause dialog and the contact request with an optional newsletter.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { test } from "node:test";

import {
  BETA_FILM,
  BETA_STRINGS,
  betaText,
  contactBody,
  contactErrorKey,
} from "../../birds/web/static/beta-pause-data.js";
import { errorText } from "../../birds/web/static/errors.js";
import { STRINGS } from "../../birds/web/static/i18n.js";

const static_ = (p) => new URL(`../../birds/web/static/${p}`, import.meta.url);

test("French and English say the same things", () => {
  assert.deepEqual(Object.keys(BETA_STRINGS.fr).sort(), Object.keys(BETA_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) for (const v of Object.values(BETA_STRINGS[lang])) assert.ok(v.trim());
  assert.match(betaText("fr").title, /serveurs de Bird sont éteints pour préserver l’environnement/);
  assert.equal(betaText("de").title, betaText("fr").title);
  assert.match(betaText("en").title, /protect the environment/);
  for (const lang of ["fr", "en"]) assert.doesNotMatch(betaText(lang).down, /environ|maintenance/);
  assert.equal(betaText("fr").film, "Une journée avec Bird");
  assert.equal(BETA_FILM.seconds, 104);
});

test("no owner address or login required, and no draft storage", () => {
  for (const f of ["beta-pause-data.js", "beta-pause.js", "beta-pause.css", "i18n.js"]) {
    const src = readFileSync(static_(f), "utf8");
    assert.ok(!/[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}/.test(src.replace(/\/\/ .*$/gm, "")), f);
    assert.ok(!src.includes("mailto:"), f);
  }
  const src = readFileSync(static_("beta-pause.js"), "utf8");
  assert.doesNotMatch(src, /innerHTML|name: "name"|localStorage|sessionStorage|kind: "reminder"/);
  assert.match(src, /h\("textarea"/);
  assert.match(src, /"\/en\/academy" : "\/academie"/);
  for (const a of ['fetch("/api/contact"', 'autocomplete: "email"', 'name: "website"', 'tabindex: "-1"',
    'role: "alert"', 'role: "status"', '"aria-invalid"', "aria-describedby", "novalidate"])
    assert.ok(src.includes(a), a);
});

test("a contact message can be sent without newsletter consent and without the conversation", () => {
  const msg = "Hello Bird";
  const valid = "USER@exemple.fr ";
  for (const address of ["", " ", "xx", "a@b", "a@b@c.fr", "a b@exemple.fr", "a@"+"x".repeat(252)+".fr"])
    assert.deepEqual(contactBody(msg, address, "fr"), { error: "errEmail" });
  assert.deepEqual(contactBody(" " + msg + "  ", valid, "fr"),
    { body: { message: msg, email:"user@exemple.fr", lang:"fr", newsletter:false } });
  assert.deepEqual(contactBody(msg, valid, "en", true, "trap"),
    { body: { message: msg, email:"user@exemple.fr", lang:"en", newsletter:true, website:"trap" } });
  for (const other of [null, 1, "true", "on", false])
    assert.equal(contactBody(msg, valid, "en", other).body.newsletter, false);
  for (const invalid of ["", "  ", " 123456789 ", "🐦".repeat(9), "a".repeat(4001)])
    assert.deepEqual(contactBody(invalid, valid, "fr"), { error: "errMessage" });
  assert.equal(contactBody("a".repeat(4000), valid, "en").body.message.length, 4000);
});

test("failed sends have actionable messages", () => {
  assert.equal(contactErrorKey(0, null), "errFailed");
  assert.equal(contactErrorKey(429, "rate_limited"), "errRate");
  assert.equal(contactErrorKey(422, "bad_email"), "errEmail");
  for (const code of ["message_long", "message_short"]) assert.equal(contactErrorKey(422, code), "errMessage");
  assert.equal(contactErrorKey(503, "closed"), "errClosed");
  assert.equal(contactErrorKey(503, "unavailable"), "errFailed");
  assert.equal(contactErrorKey(403, "cross_origin"), "errFailed");
  for (const k of ["errRate", "errClosed", "errFailed", "errEmail"]) {
    assert.ok(betaText("fr")[k] && betaText("en")[k]);
  }
});

test("the film plays on request with inline controls and stops on close", () => {
  const src = readFileSync(static_("beta-pause.js"), "utf8");
  for (const attr of ['preload: "none"', "controls: true", "playsinline: true", "video.pause()", 'video.removeAttribute("src")'])
    assert.ok(src.includes(attr), attr);
  assert.doesNotMatch(src, /autoplay|loop: true|muted: true/i);
  assert.ok(src.includes("play.onclick") && src.indexOf("play.onclick") < src.indexOf("video.play()"));
  assert.ok(src.includes("showModal()")); // a native modal: focus kept inside, Escape closes
  assert.ok(!/https?:\/\//.test(src.replace(/\/\/ .*$/gm, ""))); // never a third party (strict CSP)
});

test("the film and its poster are served from Bird's own origin, loaded only with the dialog", () => {
  assert.ok(existsSync(static_(BETA_FILM.poster)));
  assert.match(BETA_FILM.src, /^\/films\/une-journee-avec-bird-v\d+\.mp4$/);
  const film = new URL("../../public" + BETA_FILM.src, import.meta.url);
  assert.ok(statSync(film).size < 40_000_000);
  const app = readFileSync(static_("app.js"), "utf8");
  assert.ok(app.includes('import("./beta-pause.js")') && !app.includes('from "./beta-pause.js"'));
  assert.ok(!app.includes(BETA_FILM.src));
});

test("the page's own strings exist in both languages, and a refused turn reads calmly", () => {
  for (const k of ["composer.send.off", "model.state.off", "status.off", "status.off.more", "mm.beta",
    "error.models_disabled", "set.mode.server.off"]) {
    assert.ok(STRINGS.fr[k] && STRINGS.en[k], k);
  }
  const t = (k) => STRINGS.fr[k] || k;
  assert.equal(errorText("models_disabled", t, "server"), STRINGS.fr["error.models_disabled"]);
  assert.match(STRINGS.fr["error.models_disabled"], /Aucun modèle/);
});
