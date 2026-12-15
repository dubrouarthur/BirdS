// Hosted pauses are different from waking and a disconnected personal server.
// Run: node --test tests/js/maintenance.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { makeT } from "../../birds/web/static/i18n.js";
import { errorText } from "../../birds/web/static/errors.js";
import { downKey, modelState, state } from "../../birds/web/static/core.js";

// French typography: makeT puts a no-break space before « : »; compared here with plain spaces
const plain = (t) => (k, v) => t(k, v).replace(/[\u00a0\u202f]/g, " ");
const T = { fr: plain(makeT(() => "fr")), en: plain(makeT(() => "en")) };
const BANNED = /maintenance|break|relan|restart|GPU|carte graphique|Hugging|minutes?\b/i;

test("unavailable: explain a service interruption without promising a deadline (FR and EN)", () => {
  const fr = T.fr;
  assert.equal(fr("error.pause.title"), "Bird est momentanément indisponible");
  assert.equal(fr("error.pause"), "Votre message est conservé. Réessayez quand un modèle sera disponible.");
  assert.equal(fr("status.down"), "Le modèle est momentanément indisponible.");
  assert.equal(fr("model.state.asleep", { model: "Bird" }), "Bird indisponible");
  assert.equal(fr("mm.down"), "Indisponible");
  assert.equal(fr("title.maintenance"), "Bird indisponible");
  const en = T.en;
  assert.equal(en("error.pause.title"), "Bird is temporarily unavailable");
  assert.equal(en("error.pause"), "Your message is saved. Try again when a model is available.");
  assert.equal(en("status.down"), "The model is temporarily unavailable.");
  assert.equal(en("model.state.asleep", { model: "Bird" }), "Bird unavailable");
  assert.equal(en("mm.down"), "Unavailable");
  assert.equal(en("title.maintenance"), "Bird is unavailable");
  for (const t of [fr, en])
    for (const k of ["error.pause.title", "error.pause", "status.down", "mm.down", "title.maintenance"]) {
      assert.ok(!BANNED.test(t(k)), `${k}: ${t(k)}`); // no delay promised, no machine, no blame
    }
  // the code's own sentence (errorText) says the same
  assert.match(errorText("endpoint_down", T.fr, "server"), /^Bird est momentanément indisponible.*conservé/);
  assert.match(errorText("endpoint_down", T.en, "server"), /^Bird is temporarily unavailable.*saved/);
});

test("waking keeps its own words: never « maintenance » for a model that is starting", () => {
  for (const [lang, word] of [["fr", /réveill/], ["en", /wak/]]) {
    const t = T[lang];
    for (const k of ["error.waking.title", "status.waking", "title.waking", "mm.waking"]) {
      assert.ok(!/maintenance/i.test(t(k)), `${lang} ${k}: ${t(k)}`);
    }
    assert.match(t("title.waking") + t("model.state.waking", { model: "Bird" }), word);
  }
});

test("the card: pause for the hosted model, « Me prévenir » first and primary; waking unchanged", async () => {
  const src = await import("node:fs").then((fs) => fs.readFileSync(new URL("../../birds/web/static/turns.js", import.meta.url), "utf8"));
  assert.match(src, /t\(ownDown \? "error\.pause\.own\.title" : "error\.pause\.title"\)/);
  assert.match(src, /calm\s*\?\s*t\("error\.waking\.title"\)/);
  const actions = src.slice(src.indexOf("down && notifyWay") - 200);
  assert.ok(actions.indexOf("down && notifyWay") < actions.indexOf("demoWay &&"), "« Me prévenir » leads");
  assert.match(src, /button\(down \? "btn-primary btn-small" : "btn-outline btn-small", "moon", t\("error\.notify"\)/);
});

test("one's own server down: neutral words, never « maintenance » nor « come back later »", () => {
  const health = { modes: { server: true, user: true }, default_mode: "server", model_state: "ready" };
  const keys = ["status", "pill", "menu", "title"];
  // the hosted model paused: the hosted message
  Object.assign(state, { health, modelTrouble: "down" });
  state.prefs.mode = "server";
  assert.equal(modelState(), "down");
  assert.deepEqual(keys.map(downKey), ["status.down", "model.state.asleep", "mm.down", "title.maintenance"]);
  // one's own server (mode « user ») that failed: its own words, the line and the pill agree with its card
  state.prefs.mode = "user";
  state.prefs.endpoint = "https://my.example/v1";
  assert.equal(modelState(), "down");
  assert.deepEqual(keys.slice(0, 3).map(downKey), ["status.own_down", "model.state.own_down", "mm.own_down"]);
  assert.equal(T.fr(downKey("status")), "Votre serveur de modèle ne répond pas. Vérifiez qu'il tourne, puis réessayez.");
  assert.equal(T.fr(downKey("pill")), "Votre serveur de modèle ne répond pas");
  assert.equal(T.fr(downKey("menu")), "Ne répond pas");
  assert.equal(T.en(downKey("status")), "Your model server is not answering. Check that it is running, then try again.");
  assert.equal(T.en(downKey("pill")), "Your model server is not answering");
  assert.equal(T.en(downKey("menu")), "Not answering");
  for (const lang of ["fr", "en"])
    for (const k of keys) assert.ok(!/maintenance|revenez|come back/i.test(T[lang](downKey(k))), `${lang} ${k}`);
  Object.assign(state, { health: null, modelTrouble: null });
  state.prefs.mode = undefined;
  state.prefs.endpoint = undefined;
});
