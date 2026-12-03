// Bird local in closed beta, page side (local-data.js): what /api/health « local_bird » offers, and the install
// command with this person's short-lived ticket. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { ACCOUNT_STRINGS } from "../../birds/web/static/account-i18n.js";
import * as L from "../../birds/web/static/local-data.js";

test("offered: the open beta, an allowed person, or a browser that already used Bird local", () => {
  assert.equal(L.offeredBy(null), false); // Bird local's own page, or no Bird local here
  assert.equal(L.offeredBy({ offered: true }), true); // the open beta (as before)
  assert.equal(L.offeredBy({ offered: true, beta: "allowed" }), true);
  assert.equal(L.offeredBy({ offered: false, beta: "closed" }), false);
  assert.equal(L.offeredBy({ offered: false, beta: "closed" }, true), true); // already paired: never cut off
});

test("the install command carries the ticket, and nothing else", () => {
  const tk = "eJyrVkrOTi0qUrJSMDIwMTA0sTI1MzE1NDMzNTI3NTU0sTRQqgUA.abcDEF_-123";
  assert.equal(L.installCommand("linux", "https://www.askbird.io"), "curl -fsSL https://www.askbird.io/install.sh | sh");
  assert.equal(L.installCommand("mac", "https://www.askbird.io", tk), `curl -fsSL https://www.askbird.io/install.sh?t=${tk} | sh`);
  assert.equal(L.installCommand("windows", "https://www.askbird.io", tk), `irm https://www.askbird.io/install.ps1?t=${tk} | iex`);
  for (const bad of ["a b", "x;rm -rf ~", "$(id)", "short", "'quote'"])
    assert.ok(!L.installCommand("linux", "https://www.askbird.io", bad).includes("?t="), bad);
  assert.equal(L.installCommand("linux", "http://evil.example", tk), `curl -fsSL https://www.askbird.io/install.sh?t=${tk} | sh`);
});

test("closed-beta strings: French first, English parity, never an install command", () => {
  const keys = (lang) => Object.keys(ACCOUNT_STRINGS[lang]).filter((k) => k.startsWith("beta."));
  assert.deepEqual(keys("fr").sort(), keys("en").sort());
  assert.ok(keys("fr").length >= 10);
  for (const lang of ["fr", "en"])
    for (const k of keys(lang)) assert.ok(!/install\.(sh|ps1)|curl|irm /.test(ACCOUNT_STRINGS[lang][k]), k);
});

test("closed beta without accounts: no « demandez votre place », no inert line on the home (audit 4)", () => {
  assert.deepEqual(L.betaView({ accounts: false }, {}), { canAsk: false, body: "beta.body.invite", line: false });
  assert.deepEqual(L.betaView({ accounts: true }, {}), { canAsk: true, body: "beta.body", line: true });
  assert.deepEqual(L.betaView({ accounts: false }, { signed_in: true }), { canAsk: true, body: "beta.body", line: true });
  assert.equal(L.betaView({ accounts: false }, { requested: true }).line, true);
  for (const l of ["fr", "en"]) assert.ok(!/demandez|ask for/i.test(ACCOUNT_STRINGS[l]["beta.body.invite"]));
});
