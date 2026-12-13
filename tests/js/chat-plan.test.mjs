import assert from "node:assert/strict";
import { test } from "node:test";

import { errorText, planFeature } from "../../birds/web/static/errors.js";
import { STRINGS } from "../../birds/web/static/i18n.js";
import { agentSpent, leftLine, quotaBlocks, quotaState } from "../../birds/web/static/quota-data.js";
import {
  applyPlan, availableChoices, CHOICES, effectiveChoice, LEVELS, localLimits, planAccess, planLimits,
} from "../../birds/web/static/reflexion-data.js";

test("Auto and every level up to the ceiling remain available", () => {
  for (const [i, max_reflexion] of LEVELS.entries()) {
    const limits = planLimits({ max_reflexion });
    assert.deepEqual(availableChoices(limits), CHOICES.slice(0, i + 2));
    assert.equal(effectiveChoice(max_reflexion, limits), max_reflexion);
    assert.equal(effectiveChoice("albatros", limits), i === 4 ? "albatros" : "auto");
  }
  for (const access of [undefined, {}, { max_reflexion: "other" }, { max_reflexion: "albatros" }])
    assert.equal(planLimits(access), null);
  assert.deepEqual(availableChoices(planLimits({ agent: false })), CHOICES);
  assert.deepEqual(availableChoices(localLimits({levels:["chouette","colibri"]})), ["auto", "colibri", "chouette"]);
});

test("unlimited anonymous use still carries the plan, only for hosted chat", () => {
  const access = { agent: false, max_reflexion: "colibri" };
  const unlimited = { limit: 0, remaining: null, used: 61 };
  const quota = quotaState({ tier: "anon", plan: { id: "anon", tier: "anon", access }, messages: unlimited, agent: unlimited });
  assert.equal(quota.visitor, true);
  assert.equal(quotaBlocks(quota), null);
  assert.equal(agentSpent(quota), false);
  assert.equal(leftLine(quota), null);
  assert.deepEqual(planAccess("server", {quota}), access);
  for (const [mode, health] of [["user", {}], ["demo", {}], ["local", {}], ["server", {bird_local: true}]]) {
    const body = { agent: "on", reflexion: "albatros" };
    assert.equal(applyPlan(body, planAccess(mode, {quota, health})), undefined);
    assert.deepEqual(body, { agent: "on", reflexion: "albatros" });
  }
});

test("request adapts the saved agent and reasoning defaults and preserves explicit files and tools", () => {
  const body = { agent: "on", agent_flow: "run", reflexion: "chouette" };
  assert.equal(applyPlan(body, { agent: false, max_reflexion: "faucon" }), undefined);
  assert.deepEqual(body, { agent: "off", reflexion: "auto", thinking: true });
  for (const [feature, payload] of [
    ["chat", {}], ["agent", { agent_plan: "p" }], ["agent", { agent_slice: "s" }],
    ["studio", { studio: {} }], ["files", { attachments: [{}] }], ["files", { images: [{}] }],
    ["connectors", { connectors: { account: true } }],
  ]) {
    const draft = structuredClone(payload);
    assert.equal(applyPlan(payload, {}), undefined);
    assert.equal(applyPlan(payload, { [feature]: false }), feature);
    assert.deepEqual(payload, draft);
  }
  assert.equal(applyPlan({ attachments: [], images: [], connectors: {}, studio: null, reflexion: "auto" },
    { files: false, connectors: false, studio: false, max_reflexion: "colibri" }), undefined);
});

test("only known feature names can select the localized plan restriction", () => {
  for (const lang of ["fr", "en"]) {
    const t = key => STRINGS[lang][key] || key;
    for (const feature of ["chat", "agent", "files", "studio", "connectors", "reflexion"]) {
      const message = errorText("plan_restricted", t, "server", feature);
      assert.match(message, lang === "fr" ? /offre/ : /plan/);
      assert.notEqual(message, t("error.plan_restricted"));
    }
    for (const unknown of [null, "<unknown>", {}, "toString"]) {
      assert.equal(planFeature(unknown), "");
      assert.equal(errorText("plan_restricted", t, "server", unknown), t("error.plan_restricted"));
    }
  }
});
