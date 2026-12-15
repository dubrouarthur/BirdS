// The hosted pause dialog and its public links.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { test } from "node:test";

import {
  BETA_FILM,
  BETA_STRINGS,
  betaText,
} from "../../birds/web/static/beta-pause-data.js";
import { sitePage } from "../../birds/web/static/account-data.js";
import { errorText } from "../../birds/web/static/errors.js";
import { confirmedPause } from "../../birds/web/static/core.js";
import { STRINGS } from "../../birds/web/static/i18n.js";

const static_ = (p) => new URL(`../../birds/web/static/${p}`, import.meta.url);

test("French and English say the same things", () => {
  assert.deepEqual(Object.keys(BETA_STRINGS.fr).sort(), Object.keys(BETA_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) for (const v of Object.values(BETA_STRINGS[lang])) assert.ok(v.trim());
  assert.match(betaText("fr").title, /modèles de Bird sont en pause/);
  assert.equal(betaText("de").title, betaText("fr").title);
  assert.match(betaText("en").title, /models are paused/);
  for (const lang of ["fr", "en"]) assert.doesNotMatch(betaText(lang).title, /environ|éteints|switched off/);
  for (const lang of ["fr", "en"]) assert.doesNotMatch(betaText(lang).down, /environ|maintenance/);
  assert.equal(betaText("fr").film, "Une journée avec Bird");
  assert.equal(BETA_FILM.seconds, 104);
});

test("a confirmed pause requires a consistent hosted catalogue", () => {
  const off = {modes:{server:true}, model_state:"off", models_off:true, models_paused:true, models:[]};
  const down = {...off, model_state:"down", models_off:false, models:[{reason:"down"}]};
  assert.equal(confirmedPause(off), true);
  assert.equal(confirmedPause(down), true);
  for (const state of [off, down]) {
    for (const patch of [{models_paused:undefined}, {models_paused:false}, {model_selection_pending:true},
      {models:[{available:true}]}, {modes:{}}, {bird_local:{}}, {model_state:"ready"},
      {model_state:"probing"}, {cloud_usage:{unavailable:true}}, {models_off:!state.models_off}])
      assert.equal(confirmedPause({...state,...patch}), false, JSON.stringify(patch));
  }
});

test("no owner address or login required, and no draft storage", () => {
  for (const f of ["beta-pause-data.js", "beta-pause.js", "beta-pause.css", "i18n.js"]) {
    const src = readFileSync(static_(f), "utf8");
    assert.ok(!/[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}/.test(src.replace(/\/\/ .*$/gm, "")), f);
    assert.ok(!src.includes("mailto:"), f);
  }
  const src = readFileSync(static_("beta-pause.js"), "utf8");
  assert.doesNotMatch(src, /innerHTML|name: "name"|localStorage|sessionStorage|kind: "reminder"/);
  assert.doesNotMatch(src, /textarea|\/api\/contact|draft_email/);
  assert.match(src, /"\/en\/academy" : "\/academie"/);
});

test("the public About link and the action to reopen the sheet use the same label", () => {
  for (const [lang, text, path] of [["fr", "À propos", "/a-propos/"], ["en", "About", "/a-propos/en/"]]) {
    assert.equal(betaText(lang).about, text);
    assert.ok(STRINGS[lang]["status.off.more"].includes(text));
    assert.equal(sitePage("/a-propos/", lang), path);
  }
  assert.equal(sitePage(null, "fr"), null);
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
