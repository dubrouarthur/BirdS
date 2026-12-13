// Check the worked examples against each source. Google and OpenAI do not report the same water/Wh ratio.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { total, yearly } from "../../birds/web/static/academy/widgets/energy.js";
import { GRIDS, REFERENCES } from "../../birds/web/static/footprint-data.js";

test("the first full day above 1,287 MWh depends on the reference chosen", () => {
  for (const { key, wh } of REFERENCES) {
    const dailyMWh = total(wh, 1_000_000_000) / 1e6;
    assert.equal(dailyMWh, key === "published" ? 240 : 340);
    assert.equal(Math.floor(1287 / dailyMWh) + 1, key === "published" ? 6 : 4);
  }
  assert.equal(total(0.24, 10, 1000, 365), 876_000);
});

test("yearly totals use the matching service's water and the learner's electricity grid", () => {
  for (const { wh, ml } of REFERENCES) {
    for (const [grid, { g_per_kwh }] of Object.entries(GRIDS)) {
      const result = yearly(wh, 20, grid);
      assert.equal(result.wh, wh * 20 * 365);
      assert.equal(result.ml, ml * 20 * 365);
      assert.ok(Math.abs(result.g - result.wh / 1000 * g_per_kwh) < 1e-9);
      assert.deepEqual(yearly(wh, 0, grid), { wh: 0, ml: 0, g: 0 });
    }
  }
});

test("the world grid in the course and the certificate refers to generation CO₂", () => {
  const read = path => JSON.parse(readFileSync(new URL("../../birds/web/" + path, import.meta.url), "utf8"));
  const lesson = read("static/academy/courses/consomme.json").lessons.find(x => x.id === "carbone");
  const question = read("academy_bank/consomme.json").questions.find(x => x.id === "consomme-q11");
  for (const lang of ["fr", "en"]) {
    assert.match(lesson.tryIt[lang], /29 g CO₂e\/kWh.*473 g CO₂\/kWh/);
    assert.match(question.choices[question.answer][lang], /0[.,]11 g .*CO₂(?!e)/);
  }
});
