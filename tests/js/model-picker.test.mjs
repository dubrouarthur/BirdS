// The model selector's logic (model-picker-data.js, docs/MODELS.md): which models are listed and choosable, the one
// a message goes with, the name of the model that answered. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  DEFAULT_MODEL,
  answeredBy,
  effectiveModel,
  hostedModels,
  labelOf,
  modelForRequest,
  pickerRows,
  pickerShown,
} from "../../birds/web/static/model-picker-data.js";

const four = {
  id: "bird-s-4b",
  label: "Bird S 4B",
  description: { fr: "Rapide et léger, disponible aussi en local", en: "Fast and light, also available locally" },
  available: true,
  reason: null,
  reason_text: null,
  local: true,
  default: true,
};
const big = (available, reason = null) => ({
  id: "bird-35b",
  label: "Bird 35B",
  description: { fr: "Notre modèle le plus puissant", en: "Our most powerful model" },
  available,
  reason,
  reason_text: reason === "not_configured" ? { fr: "Bientôt disponible", en: "Coming soon" } : null,
  local: false,
  default: false,
});
const health = (b) => ({ models: [four, b] });

test("no models listed (an older server, the demo): no selector, nothing sent", () => {
  assert.deepEqual(hostedModels({}), []);
  assert.equal(pickerShown({}, "server"), false);
  assert.equal(modelForRequest("bird-35b", {}, "server"), undefined);
  assert.equal(pickerShown(health(big(true)), "demo"), false);
  assert.equal(pickerShown(health(big(true)), "user"), false);
});

test("35B not configured: listed, greyed with « Bientôt disponible », never sent", () => {
  const h = health(big(false, "not_configured"));
  assert.equal(pickerShown(h, "server"), true);
  const rows = pickerRows(h, "server", "fr");
  assert.equal(rows[1].disabled, true);
  assert.equal(rows[1].reason, "Bientôt disponible");
  assert.equal(pickerRows(h, "server", "en")[1].reason, "Coming soon");
  assert.equal(effectiveModel("bird-35b", h, "server"), DEFAULT_MODEL);
  assert.equal(modelForRequest("bird-35b", h, "server"), "bird-s-4b");
});

test("35B available: chosen and sent; the default when nothing is stored", () => {
  const h = health(big(true));
  assert.equal(effectiveModel("bird-35b", h, "server"), "bird-35b");
  assert.equal(modelForRequest("bird-35b", h, "server"), "bird-35b");
  assert.equal(modelForRequest("", h, "server"), "bird-s-4b");
  assert.equal(effectiveModel("bird-999b", h, "server"), "bird-s-4b");
});

test("Bird local: the 35B is online only, the 4B stays; nothing is sent to a Bird local", () => {
  const h = health(big(true));
  const rows = pickerRows(h, "local", "fr");
  assert.equal(rows[0].disabled, false);
  assert.equal(rows[1].disabled, true);
  assert.equal(rows[1].reason, "En ligne uniquement");
  assert.equal(rows[1].reasonCode, "online_only");
  assert.equal(effectiveModel("bird-35b", h, "local"), "bird-s-4b");
  assert.equal(modelForRequest("bird-35b", h, "local"), undefined);
});

test("unexpected shapes are left out (an id that is not a slug, no label)", () => {
  const h = { models: [four, { id: "../x", label: "X" }, { id: "ok", label: 3 }, null] };
  assert.deepEqual(hostedModels(h).map((m) => m.id), ["bird-s-4b"]);
});

test("labels: the selector's and the model that answered a turn", () => {
  const h = health(big(true));
  assert.equal(labelOf("bird-35b", h), "Bird 35B");
  assert.equal(labelOf("nope", h, "Bird S 4B"), "Bird S 4B");
  assert.equal(answeredBy({ model_id: "bird-35b", model_label: "Bird 35B" }, "x"), "Bird 35B");
  assert.equal(answeredBy({ model: "adubrou/Bird-S-4B" }, "Bird S 4B"), "Bird S 4B"); // an older turn
  assert.equal(answeredBy(null, "Bird S 4B"), "Bird S 4B");
});
