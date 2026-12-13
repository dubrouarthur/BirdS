import assert from "node:assert/strict";
import { test } from "node:test";
import { strings } from "../../birds/web/static/academy/widgets/kit.js";
import { build, goal, mail, PARTS, STR } from "../../birds/web/static/academy/widgets/work.js";

test("a new mistake gets its own hint even when other details still need attention", () => {
  const all = Object.fromEntries(PARTS.map(part => [part, true]));
  assert.equal(goal(all, true).tip, "hint_anonymous");
  assert.equal(goal(all, true, "example").tip, "hint_noOffer");
  assert.equal(goal({ ...all, format: false }, true, "format").tip, "hint_format");
});

for (const lang of ["fr", "en"]) {
  test(`prompt challenges: the score follows the actual email, including removed details (${lang})`, () => {
    const t = strings(STR, lang);
    for (let mask = 0; mask < 32; mask++) {
      const on = Object.fromEntries(PARTS.map((p, i) => [p, Boolean(mask & (1 << i))]));
      const { subject, body } = mail(on, t);
      const identified = /Martin|4521/.test(body + subject);
      const offer = body.includes(t("offer"));
      const common = [body.includes(t("sorry")), Boolean(subject), body.includes(t("warm"))].filter(Boolean).length;
      const prompt = build(on, t, true);
      assert.equal(/Martin|4521/.test(prompt), identified);
      assert.equal(prompt.includes(t("anonymous")), !identified);
      assert.equal(prompt.includes(t("noOffer")), !offer);
      for (const template of [true, false]) {
        const { score, tip } = goal(on, template);
        assert.equal(score, common + (identified !== template) + (offer !== template));
        assert.ok(STR[lang][tip]);
        assert.equal(score === 5, tip === (template ? "reusable" : "ready"));
      }
    }
  });
}
