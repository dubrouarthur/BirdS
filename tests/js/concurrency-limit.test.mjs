// A 429 « concurrency_limit » (answers already running from this network: another tab, a shared office line) is not
// « too many requests in a short time »: the card says what happened, then the Retry-After countdown unlocks manual retry.
// Seen in the e2e pass of 03/12/2026 (three specs on one server). Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { STRINGS } from "../../birds/web/static/i18n.js";

const APP = readFileSync(new URL("../../birds/web/static/app.js", import.meta.url), "utf8");

test("a concurrency_limit 429 reads its own sentence, before the generic 429 words", () => {
  const body = APP.slice(APP.indexOf("function httpMessage("));
  const own = body.indexOf('code === "concurrency_limit") return t("error.concurrency_limit")');
  const generic = body.indexOf('status === 429) return t("error.rate_limited")');
  assert.ok(own > 0 && generic > own, "the concurrency sentence comes first");
  // the turn keeps « rate_limited » (countdown, manual retry) and carries the cause for the card's words
  assert.match(APP, /cause: detail\?\.code === "concurrency_limit" \? "concurrency_limit" : undefined/);
  const TURNS = readFileSync(new URL("../../birds/web/static/turns.js", import.meta.url), "utf8");
  assert.match(TURNS, /code === "rate_limited" && turn\.error\.cause === "concurrency_limit"\s*\? t\("error\.concurrency_limit"\)/);
});

test("the sentence exists in French and English (parity), without a countdown of its own", () => {
  for (const lang of ["fr", "en"]) {
    const s = STRINGS[lang]["error.concurrency_limit"];
    assert.ok(s && s.length > 10, lang);
    assert.doesNotMatch(s, /\d/, "the countdown is the card's own line");
  }
  assert.notEqual(STRINGS.fr["error.concurrency_limit"], STRINGS.fr["error.rate_limited"]);
});
