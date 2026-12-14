// The model selector's logic (model-picker-data.js, docs/MODELS.md): which models are listed and choosable, the one
// a message goes with. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  DEFAULT_MODEL,
  acceptsImages,
  autoPicked,
  capabilityHints,
  cloudOffer,
  catalogVersion,
  explicitModel,
  cloudUsage,
  effectiveModel,
  factoryRoute,
  offersThinking,
  reasoningControl,
  shortTokens,
  shortName,
  hostedModels,
  labelOf,
  modelForRequest,
  monthlyUse,
  pickerRows,
  pickerShown,
  receiptModel,
  publicLabel,
  publicModels,
} from "../../birds/web/static/model-picker-data.js";

const month = { month: "2026-12", percent: 42, simulation: true, version: 2 };
const cloud = (...models) => ({ model_choice: true, model_state: "ready", cloud_usage: month, models });
const factory = { id: "bird-35b-factory", label: "Bird Factory", local: false, available: true };
const full = { id: "bird-35b", label: "Bird Full", available: true, default: true };

test("hosted harness controls survive provider switches without advertising native reasoning", () => {
  const capabilities = { thinking: false, tools: true };
  const auto = { model_choice: false, models: [{ ...factory, default: true, capabilities }, full] };
  assert.equal(offersThinking(full.id, auto, "server"), false);
  assert.equal(reasoningControl(full.id, auto, "server"), "agent");
  assert.equal(reasoningControl(full.id, { ...auto, bird_local: true }, "server"), null);
  assert.notEqual(reasoningControl(factory.id, auto, "local"), "agent");
  for (const id of ["ext-qwen35-397b", "qwen3-coder"]) {
    const external = { id, label: "Qwen", available: true, local: false, capabilities };
    assert.equal(reasoningControl(id, cloud(full, external), "server"), "agent");
    const unsupported = { ...external, capabilities: { ...capabilities, tools: false } };
    assert.equal(reasoningControl(id, cloud(full, unsupported), "server"), null);
    const native = { ...external, capabilities: { ...capabilities, thinking: true } };
    assert.equal(reasoningControl(id, cloud(full, native), "server"), "model");
  }
});

test("Cloud shows the monthly percentage, including zero and the limit, without any price data", () => {
  for (const percent of [0, 42, 100]) {
    const value = { ...month, percent };
    const u = cloudUsage({ cloud_usage: { ...value, amount_micros: 999 } });
    assert.deepEqual(u, value);
    assert.equal(monthlyUse(u, "en").percent, percent + "%");
    assert.equal(monthlyUse(u, "fr").percent.replace(/\s/, ""), percent + "%");
    assert.equal(monthlyUse(u, "fr").note, "Estimation");
  }
  for (const percent of [null, -1, 101, Infinity, "33"]) {
    assert.equal(cloudUsage({ cloud_usage: { ...month, percent } }), null);
  }
  assert.equal(cloudUsage({ cloud_usage: { ...month, month: "2026-13" } }), null);
  assert.equal(cloudUsage({ cloud_usage: { ...month, version: "2\r\n" } }).version, null);
  const h = cloud({ ...full, rate: { input_micros: 300000 }, intensity: "higher" }, { ...factory, id: "qwen3-vl", label: "Qwen3 VL", intensity: "high" });
  assert.equal(pickerRows(h, "server", "fr")[0].intensity, "Consommation plus rapide");
  assert.equal(pickerRows(h, "server", "en")[1].intensity, "High usage");
  assert.doesNotMatch(JSON.stringify(pickerRows(h, "server")), /micros|price|€/);
});

test("a single Cloud choice stays visible and a withdrawn model requires a fresh decision", () => {
  const h = cloud(factory);
  assert.equal(pickerShown(h, "server"), true);
  assert.equal(pickerShown(h, "local"), false);
  assert.equal(effectiveModel(full.id, h, "server"), "");
  assert.equal(factoryRoute(full.id, h, "server"), "");
  assert.equal(factoryRoute("", h, "server"), factory.id);
  assert.equal(factoryRoute(factory.id, h, "server"), factory.id);
  assert.equal(modelForRequest(factory.id, h, "server"), undefined);
  assert.equal(modelForRequest("", cloud(full), "server"), full.id);
  assert.equal(modelForRequest(factory.id, cloud(full, factory), "server"), undefined);
  const a = cloudOffer("", h, "server");
  assert.equal(a.version, 2);
  for (const mode of ["demo", "local", "user"]) assert.equal(cloudOffer("", h, mode), null);
  assert.equal(cloudOffer("", { ...h, cloud_usage: { ...month, percent: 55 } }, "server").key, a.key);
  assert.notEqual(cloudOffer("", { ...h, cloud_usage: { ...month, version: 3 } }, "server").key, a.key);
  assert.notEqual(cloudOffer("", cloud(full), "server").key, a.key);
  for (const { id, label } of [full, factory]) {
    assert.equal(receiptModel({ model_id: id, model_label: label, model: "private-name" }), "Bird35B");
  }
});

test("none of the explicit models can take over, even as the only available option", () => {
  for (const [id, label] of [["gpt-oss-120b", "GPT-OSS 120B"], ["deepseek-v41-flash", "DeepSeek V4.1 Flash"],
    ["qwen3-coder", "Qwen3 Coder"], ["qwen3-vl", "Qwen3 VL"], ["deepseek-v4-pro", "DeepSeek V4 Pro"],
    ["mimo-v26-pro", "MiMo V2.6 Pro"]]) {
    const h = cloud({ id, label, local: false, available: true, default: true });
    assert.equal(effectiveModel("", h, "server"), "");
    assert.equal(modelForRequest("", h, "server"), undefined);
    assert.equal(modelForRequest(id, h, "server"), id);
    assert.equal(factoryRoute(id, h, "server"), id);
    assert.equal(receiptModel({ model_id: id, model_label: factory.label }), label);
    assert.equal(pickerRows({ ...h, model_choice: false }, "server").length, 0);
    assert.equal(pickerRows(h, "local").length, 0);
  }
});

test("one Bird35B choice follows the available preferred route without changing consent or accounting", () => {
  const hf = { ...factory, default: true, energy: { wh_per_1k_out: 4 } };
  const endpoint = { ...full, default: false, energy: { wh_per_1k_out: 8 } };
  for (const [first, second, selected] of [
    [factory, full, full], [endpoint, hf, hf],
    [{ ...hf, available: false }, endpoint, endpoint],
    [{ ...full, available: false }, factory, factory],
    [hf, hf, hf],
  ]) {
    const h = cloud(first, second);
    assert.deepEqual(publicModels(h), [{ ...selected, label: "Bird35B" }]);
    assert.deepEqual(pickerRows(h, "server").map(row => row.label), ["Bird35B"]);
    assert.equal(effectiveModel("", h, "server"), selected.id);
    assert.equal(modelForRequest("", h, "server"), selected.id);
    assert.equal(factoryRoute("", h, "server"), selected.id === factory.id ? factory.id : "");
    assert.notEqual(selected.label, "Bird35B");
  }
  assert.notEqual(cloudOffer("", cloud(hf), "server").key, cloudOffer("", cloud(full), "server").key);
  assert.equal(effectiveModel(factory.id, cloud(full, factory), "server"), "");
  assert.equal(factoryRoute(factory.id, cloud(full, factory), "server"), "");
  assert.equal(publicLabel("Bird 35B Fast"), "Bird 35B Fast");
});

test("saved receipts use the product name for either route, never private provider metadata", () => {
  for (const model_label of ["Bird35B", "Bird 35B", "Bird Full", "Bird Factory", "Bird 35 factory", "Bird35 Factory"]) {
    assert.equal(receiptModel({ model_label }), "Bird35B");
    assert.equal(publicLabel(model_label), "Bird35B");
    assert.equal(receiptModel({ model_label, model_id: "unrelated" }), "");
  }
  const old = { model_label: "Bird35 Factory", model: "Qwen/Qwen4-35B-A3B" };
  assert.equal(receiptModel(old), "Bird35B");
  assert.equal(receiptModel({ ...old, model_id: "bird-35b-factory", model_label: "internal" }), "Bird35B");
  assert.equal(receiptModel({ ...old, model_id: "bird-35b" }), "Bird35B");
  assert.equal(receiptModel({ model: old.model }), "");
  assert.equal(receiptModel({ model_label: "Bird35 Factory · " + old.model }), "");
  assert.equal(receiptModel(null), "");
});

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

test("Factory disclosure follows the actual hosted request, including automatic and single-model routing", () => {
  const id = "bird-35b-factory", factory = { ...big(true), id, label: "Bird35 Factory", default: true };
  const auto = { model_choice: false, model_state: "ready", models: [{ ...four, default: false }, factory] };
  assert.equal(factoryRoute(four.id, auto, "server"), id);
  assert.equal(modelForRequest(four.id, auto, "server"), undefined);
  const manual = { ...auto, model_choice: true };
  assert.equal(factoryRoute(four.id, manual, "server"), "");
  for (const chosen of ["", id, "unlisted"]) {
    assert.equal(factoryRoute(chosen, manual, "server"), id);
    assert.equal(modelForRequest(chosen, manual, "server"), id);
  }
  const one = { ...manual, models: [factory] };
  assert.equal(factoryRoute("", one, "server"), id);
  assert.equal(modelForRequest("", one, "server"), undefined);
  for (const mode of ["demo", "local", "user"]) assert.equal(factoryRoute(id, manual, mode), "");
  for (const update of [{ models_off: true }, { bird_local: {} }, { model_state: "off" },
    { models: [{ ...factory, available: false }] }, { models: [four] }, { models: null }])
    assert.equal(factoryRoute(id, { ...manual, ...update }, "server"), "");
});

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

test("the selector uses the catalog label or its fallback", () => {
  const h = health(big(true));
  assert.equal(labelOf("bird-35b", h), "Bird35B");
  assert.equal(labelOf("nope", h, "Bird S 4B"), "Bird S 4B");
});

// ---- capabilities (birds/harness/models.py ``capabilities``): hints in the menu, images and reasoning per model
const withCaps = (m, c) => ({ ...m, capabilities: c });
const capsHealth = {
  models: [
    withCaps(four, { images: "read", thinking: true, effort: false, tools: true, context_tokens: 8192 }),
    withCaps(big(true), { images: "native", thinking: true, effort: true, tools: true, context_tokens: 1048576 }),
  ],
};

test("each row says what the model can do, FR and EN", () => {
  const fr = pickerRows(capsHealth, "server", "fr");
  assert.deepEqual(fr[0].hints, ["Lit les images", "Réflexion", "Outils", "Contexte 8 k"]);
  assert.deepEqual(fr[1].hints, ["Voit les images", "Réflexion approfondie", "Outils", "Contexte 1 M"]);
  const en = pickerRows(capsHealth, "server", "en");
  assert.deepEqual(en[1].hints, ["Sees images", "Deep reasoning", "Tools", "1M context"]);
  assert.equal(shortTokens(131072), "128 k");
});

test("an older server without capabilities: no hints, images and reasoning as before", () => {
  assert.deepEqual(pickerRows(health(big(true)), "server", "fr")[0].hints, []);
  assert.equal(acceptsImages("bird-35b", health(big(true)), "server"), true);
  assert.equal(offersThinking("bird-35b", health(big(true)), "server"), true);
});

test("a model that reads no images refuses them, one that cannot reason hides Mode Réflexion", () => {
  const blind = { models: [withCaps(four, { images: null, thinking: false, tools: true, context_tokens: 8192 }), big(false)] };
  assert.equal(acceptsImages("bird-s-4b", blind, "server"), false);
  assert.equal(offersThinking("bird-s-4b", blind, "server"), false);
  assert.equal(acceptsImages("bird-35b", capsHealth, "server"), true);
  assert.deepEqual(capabilityHints({ caps: null }), []);
});

test("both up, the server starts on the 35B (its « default »): sent when nothing is stored; a stored 4B is kept", () => {
  const h = { models: [{ ...four, default: false }, { ...big(true), default: true }] };
  assert.equal(modelForRequest("", h, "server"), "bird-35b");
  assert.equal(modelForRequest("bird-s-4b", h, "server"), "bird-s-4b");
  const down = { models: [{ ...four, default: false, available: false, reason: "down" }, { ...big(true), default: true }] };
  assert.equal(modelForRequest("bird-s-4b", down, "server"), "bird-35b"); // only the 35B answers
});

test("Bird chooses (model_choice false): the model in use is on, the others on standby or say why; nothing sent", () => {
  const fast = { ...big(false, "down"), id: "bird-35b-fast", label: "Bird 35B Fast", reason_text: null };
  const h = { model_choice: false, models: [{ ...four, default: false }, { ...big(true), default: true }, fast] };
  assert.equal(autoPicked(h, "server"), true);
  assert.equal(autoPicked(h, "local"), false);
  assert.equal(pickerShown(h, "server"), true); // the pill still says which model answers, and opens the list
  const rows = pickerRows(h, "server", "fr");
  assert.deepEqual(rows.map((r) => [r.id, r.disabled, r.reason, r.reasonCode]), [
    ["bird-s-4b", true, "En réserve", "standby"],
    ["bird-35b", false, "", null],
    ["bird-35b-fast", true, "Bientôt disponible", "down"],
  ]);
  assert.equal(pickerRows(h, "server", "en")[0].reason, "On standby");
  // a stored choice from before is not followed, and nothing is sent: the server's priority decides
  assert.equal(effectiveModel("bird-s-4b", h, "server"), "bird-35b");
  assert.equal(modelForRequest("bird-s-4b", h, "server"), undefined);
  // with the choice open again (BIRD_MODEL_CHOICE), as before
  assert.equal(modelForRequest("bird-s-4b", { ...h, model_choice: true }, "server"), "bird-s-4b");
});

test("a model the owner switched off (reason « disabled »): listed « En réserve », never used, never sent", () => {
  const off = { ...four, default: false, available: false, reason: "disabled",
    reason_text: { fr: "En réserve", en: "On standby" } };
  // the 35B waking is the one in use: its own « se réveille », the 4B never takes over
  const h = { model_choice: false, models: [off, { ...big(true), default: true }] };
  const rows = pickerRows(h, "server", "fr");
  assert.deepEqual(rows.map((r) => [r.id, r.disabled, r.reason, r.reasonCode, r.isDefault]), [
    ["bird-s-4b", true, "En réserve", "disabled", false],
    ["bird-35b", false, "", null, true],
  ]);
  assert.equal(pickerRows(h, "server", "en")[0].reason, "On standby");
  assert.equal(effectiveModel("bird-s-4b", h, "server"), "bird-35b");
  // with the choice open, a model switched off still cannot be picked
  assert.equal(effectiveModel("bird-s-4b", { ...h, model_choice: true }, "server"), "bird-35b");
  assert.equal(modelForRequest("bird-s-4b", { ...h, model_choice: true }, "server"), "bird-35b");
  // every model switched off: every row « En réserve », none in use
  const none = { model_choice: false, models: [off, { ...big(false, "disabled"), reason_text: off.reason_text }] };
  assert.ok(pickerRows(none, "server", "fr").every((r) => r.disabled && r.reason === "En réserve"));
});

test("a paused Fast endpoint keeps its label without selecting a disabled 4B or sending an id", () => {
  const h = { model_choice: false, models: [
    { ...four, default: false, available: false, reason: "disabled" },
    { ...big(false, "down"), default: true, id: "bird-35b-fast", label: "Bird 35B Fast" },
  ] };
  assert.equal(effectiveModel("bird-s-4b", h, "server"), "bird-35b-fast");
  assert.equal(modelForRequest("", h, "server"), undefined);
  assert.ok(pickerRows(h, "server").every(r => r.disabled));
  assert.equal(effectiveModel("", h, "local"), DEFAULT_MODEL);
  h.models[0].available = true;
  assert.equal(effectiveModel("", h, "server"), DEFAULT_MODEL);
});

test("Inkling retains mandatory minimal reasoning without becoming the automatic choice", () => {
  const id = "ext-inkling-2-small";
  const caps = { effort: true, effort_levels: { colibri: "minimal", albatros: "max" } };
  const row = { id, label: "Inkling-2-Small", available: true, local: false, capabilities: caps };
  const health = { model_choice: true, model_state: "ready", models: [four, row] };
  assert.notEqual(modelForRequest("", health, "server"), id);
  assert.equal(modelForRequest(id, health, "server"), id);
  assert.deepEqual(hostedModels(health)[1].caps.effortLevels, caps.effort_levels);
});

test("the higher-priced hosted model requires a deliberate visible choice", () => {
  const id = "gpt-oss-120b";
  const gpt = { id, label: "GPT-OSS 120B", available: true, local: false,
    capabilities: { effort: true, effort_levels: { faucon: "medium" } } };
  const health = { model_choice: true, model_state: "ready", models: [{ ...four, available: false }, gpt] };
  assert.notEqual(modelForRequest("", health, "server"), id);
  assert.equal(modelForRequest(id, health, "server"), id);
  assert.equal(factoryRoute(id, health, "server"), id);
  assert.equal(hostedModels(health)[1].caps.effortLevels.faucon, "medium");
  assert.equal(receiptModel({ model_id: id, model: "private-name" }), gpt.label);
  for (const patch of [{ model_choice: false }, { bird_local: true }, { models_off: true }, { model_state: "off" }]) {
    assert.equal(factoryRoute(id, { ...health, ...patch }, "server"), "");
  }
  assert.equal(factoryRoute(id, health, "local"), "");
});


test("admin models require a deliberate choice in both monthly modes, with no silent substitution", () => {
  const item = { id: "ext-atlas", label: "Atlas 8B", available: true, default: true,
    description: { fr: "Code via Hugging Face", en: "Coding via Hugging Face" },
    capabilities: { context_tokens: 65536, thinking: false, tools: true, images: "native" } };
  const id = item.id;
  const h = { model_choice: true, model_state: "ready", monthly_tracking: true,
    catalog_version: 4, models: [item, item, { ...full, default: false }] };
  assert.equal(explicitModel(id), true);
  assert.equal(pickerShown({ ...h, models: [item] }, "server"), true);
  assert.equal(cloudUsage(h), null);
  assert.equal(catalogVersion(h), 4);
  assert.equal(cloudOffer(full.id, h, "server"), null);
  assert.equal(effectiveModel("", h, "server"), full.id);
  assert.equal(cloudOffer("", { ...h, models: [item] }, "server").id, "");
  for (const health of [h, cloud(...h.models)]) {
    const offer = cloudOffer(id, health, "server");
    assert.equal(offer.version, health === h ? 4 : 2);
    assert.equal(offer.id, id);
    assert.equal(modelForRequest(id, health, "server"), id);
    assert.equal(factoryRoute(id, health, "server"), id);
    assert.equal(offersThinking(id, health, "server"), false);
    assert.equal(acceptsImages(id, health, "server"), true);
    for (const lang of ["fr", "en"]) {
      const rows = pickerRows(health, "server", lang);
      assert.deepEqual(rows.map(r => r.label), [item.label, "Bird35B"]);
      assert.equal(rows[0].line, lang === "fr" ? "Voit les images · Outils" : "Sees images · Tools");
    }
    assert.ok(!pickerRows(health, "local").some(r => r.id === id));
    for (const change of [{ models: [full] }, { models: [full, { ...item, available: false }] }, { model_choice: false }]) {
      const gone = { ...health, ...change };
      assert.equal(cloudOffer(id, gone, "server").id, "");
      assert.equal(factoryRoute(id, gone, "server"), "");
      assert.equal(modelForRequest(id, gone, "server"), undefined);
    }
  }
  for (const catalog_version of [null, 0, "4", 2.5, -1, 1e28])
    assert.equal(cloudOffer(id, { ...h, catalog_version }, "server").id, "");
  assert.notEqual(cloudOffer(id, { ...h, catalog_version: 5 }, "server").key, cloudOffer(id, h, "server").key);
});

test("extension receipts use the historical display label, never an id, raw backend or credential", () => {
  const data = { model_id: "ext-office-3", model_label: "Bureau Plus (8B)", model: "owner/private:provider" };
  assert.equal(receiptModel(data), data.model_label);
  for (const model_label of [undefined, data.model, "a".repeat(49), "sk-" + "0".repeat(31), "hf_" + "Z".repeat(30)]) {
    assert.equal(receiptModel({ ...data, model_label }), "");
    assert.deepEqual(hostedModels({ models: [{ id: data.model_id, label: model_label }] }), []);
  }
  for (const id of ["ext-", "ext-A", "ext-" + "a".repeat(37), "ext-a/remote", "ext-a\n"]) {
    assert.equal(explicitModel(id), false);
    assert.deepEqual(hostedModels({ models: [{ id, label: "Not available" }] }), []);
  }
});


test("the selector separates legacy host descriptions from names and verified capabilities", () => {
  const id = "ext-mistral";
  for (const host of ["Hugging Face Inference Providers", "OVHcloud AI Endpoints", "Hugging Face"]) {
    const label = "Mistral 7B via " + host;
    const source = { id, label, available: true, description: { fr: "Modèle via " + host },
      capabilities: { context_tokens: 65536, tools: true } };
    for (const h of [cloud(source), { monthly_tracking: true, catalog_version: 4, models: [source] }]) {
      const row = pickerRows(h, "server")[0];
      assert.equal(row.line, "Outils · Contexte 64 k");
      assert.equal(row.label, "Mistral 7B");
      assert.equal(labelOf(id, h), row.label);
      assert.equal(receiptModel({ model_id: id, model_label: label }), row.label);
      assert.equal(factoryRoute(id, h, "server"), id);
      assert.equal(h.models[0].description.fr, "Modèle via " + host);
    }
  }
  const model = { id, label: "Mistral", available: false, description: { fr: "Pour la rédaction" },
    reason_text: { fr: "OVHcloud inaccessible" } };
  const row = pickerRows(cloud(model), "server")[0];
  assert.equal(row.line, "Pour la rédaction");
  assert.equal(row.reason, "Indisponible");
  assert.equal(row.disabled, true);
});

test("mobile names keep family and model size", () => {
  for (const [label, expected] of [["GPT-OSS-20B", "OSS 20B"], ["Mistral Small 3.2 24B", "Mistral24B"],
    ["Qwen3-Coder-30B-A3B-Instruct", "Qwen 30B"], ["Inkling-2-Small", "Inkling"], ["Atlas", "Atlas"]]) {
    assert.equal(shortName(label), expected);
  }
});
