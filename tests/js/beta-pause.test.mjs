// « Bird est en bêta » (beta-pause-data.js, beta-pause.js): every hosted model switched off in the console.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { test } from "node:test";

import {
  BETA_FILM,
  BETA_MAIL,
  BETA_STRINGS,
  betaMailto,
  betaText,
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

test("the address is the owner's, the link carries no person and no conversation", () => {
  assert.equal(BETA_MAIL, "dubrou.arthur@gmail.com");
  assert.equal(betaMailto("fr"), "mailto:dubrou.arthur@gmail.com?subject=Bird%20b%C3%AAta");
  assert.equal(betaMailto("en"), "mailto:dubrou.arthur@gmail.com?subject=Bird%20beta");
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
