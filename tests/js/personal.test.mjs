// ChatGPT-level basics, page side (personal-data.js, personal-i18n.js): custom instructions payload and caps, the
// temporary chat switch, pin / archive on the sidebar index, read aloud (text, chunks, language, ON-DEVICE voices
// only), FR/EN parity. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/personal-data.js";
import { PERSONAL_STRINGS } from "../../birds/web/static/personal-i18n.js";

test("strings: French and English have the same keys, all pz.*, none empty, same placeholders", () => {
  const fr = Object.keys(PERSONAL_STRINGS.fr).sort();
  const en = Object.keys(PERSONAL_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  for (const k of fr) {
    assert.match(k, /^pz\./);
    for (const lang of ["fr", "en"]) assert.ok(PERSONAL_STRINGS[lang][k].trim(), `${lang} ${k}`);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(PERSONAL_STRINGS.fr[k]), vars(PERSONAL_STRINGS.en[k]), k);
  }
});

test("custom instructions: on by default, capped, sent only when on and not empty", () => {
  assert.deepEqual(D.readCustom({}), { on: true, about: "", style: "" });
  assert.deepEqual(D.readCustom({ custom: { on: false, about: 3, style: null } }), { on: false, about: "", style: "" });
  assert.equal(D.readCustom({ custom: { about: "x".repeat(2000) } }).about.length, D.MAX_CHARS);
  assert.deepEqual(D.customPayload({}), {});
  assert.deepEqual(D.customPayload({ custom: { about: "  ", style: "\n" } }), {});
  assert.deepEqual(D.customPayload({ custom: { on: false, about: "Léa" } }), {});
  assert.deepEqual(D.customPayload({ custom: { about: " Léa, infirmière ", style: "" } }), {
    personal: { about: "Léa, infirmière", style: "" },
  });
  const big = D.customPayload({ custom: { about: "a".repeat(1600), style: "b".repeat(1600) } }).personal;
  assert.ok(big.about.length <= D.MAX_CHARS && big.style.length <= D.MAX_CHARS); // the API's cap (PersonalIn)
});

test("counter: « n / 1 500 », warns in the last 10 %", () => {
  const plain = (c) => ({ ...c, text: c.text.replace(/\s/g, " ") }); // Intl's narrow no-break space in French
  assert.deepEqual(plain(D.counter("abc", "fr")), { text: "3 / 1 500", near: false, n: 3 });
  assert.equal(D.counter("x".repeat(1400), "en").text, "1,400 / 1,500");
  assert.equal(D.counter("x".repeat(1350)).near, true);
});

test("temporary chat: the switch on an empty chat and all along a temporary one, never elsewhere", () => {
  assert.equal(D.tempSwitchShown({ turns: [] }, "chat"), true);
  assert.equal(D.tempSwitchShown({ turns: [{}] }, "chat"), false);
  assert.equal(D.tempSwitchShown({ temp: true, turns: [{}] }, "chat"), true);
  assert.equal(D.tempSwitchShown({ turns: [] }, "settings"), false);
  assert.equal(D.tempSwitchShown(null, "chat"), false);
  assert.equal(D.isTemp({ temp: true }), true);
  assert.equal(D.isTemp({}), false);
});

test("a save keeps the synced workspace's marks: owner, revision, this-device-only (never sent after a no)", () => {
  const entry = { id: "a", n: 5, updated: 9 };
  const prev = { id: "a", n: 4, own: "abc", rev: 42, device: true, flagsAt: 7, remote: true };
  assert.deepEqual(D.keepFlags(prev, entry), { ...entry, own: "abc", rev: 42, device: true, flagsAt: 7 });
  assert.deepEqual(D.keepFlags({ id: "a", n: 4, own: null }, entry), entry);
});

test("pin and archive: flags survive a save, a new message unarchives, archiving unpins", () => {
  const entry = { id: "a", n: 4, updated: 5 };
  assert.deepEqual(D.keepFlags(undefined, entry), entry);
  assert.deepEqual(D.keepFlags({ id: "a", n: 4, pin: 9, arch: 7 }, entry), { ...entry, pin: 9, arch: 7 });
  assert.deepEqual(D.keepFlags({ id: "a", n: 2, arch: 7 }, entry), entry); // two more turns: back in the list
  let convs = [{ id: "a" }, { id: "b" }];
  convs = D.setFlag(convs, "a", "pin", true, 100);
  assert.equal(convs[0].pin, 100);
  convs = D.setFlag(convs, "a", "arch", true, 200);
  assert.deepEqual(convs[0], { id: "a", arch: 200 });
  convs = D.setFlag(convs, "a", "arch", false);
  assert.deepEqual(convs[0], { id: "a" });
  assert.deepEqual(convs[1], { id: "b" });
});

test("sidebar: « Épinglées » first (last pinned on top), then by date, archived ones apart", () => {
  const day = 86_400_000;
  const start = 10 * day;
  const convs = [
    { id: "today", updated: start + 5 },
    { id: "old", updated: start - 30 * day },
    { id: "week", updated: start - 2 * day },
    { id: "p1", updated: start - 40 * day, pin: 1 },
    { id: "p2", updated: start + 1, pin: 2 },
    { id: "gone", updated: start + 9, arch: 3 },
    { id: "gone2", updated: start + 9, arch: 4, pin: 9 },
  ];
  const groups = D.sideGroups(convs, start);
  assert.deepEqual(
    groups.map(([k, g]) => [k, g.map((c) => c.id)]),
    [
      ["pz.side.pinned", ["p2", "p1"]],
      ["side.today", ["today"]],
      ["side.week", ["week"]],
      ["side.older", ["old"]],
    ],
  );
  assert.deepEqual(D.sideGroups([{ id: "x", updated: start }], start).map(([k]) => k), ["side.today"]);
  assert.deepEqual(D.archived(convs).map((c) => c.id), ["gone2", "gone"]);
});

test("read aloud: the words only, no code, no markup, no link, no citation mark", () => {
  const md = [
    "## Résumé",
    "",
    "Voici **trois points** importants [1] et un [lien](https://e.org/a_(b)).",
    "",
    "- premier point",
    "- second `point`",
    "",
    "```python",
    "print('ne pas lire')",
    "```",
    "",
    "| Ville | Prix |",
    "|---|---|",
    "| Lyon | 3 € |",
    "",
    "> Une citation.",
    "Voir https://example.org/x.",
    "$$x^2$$",
  ].join("\n");
  const s = D.speechText(md);
  assert.ok(!/print|```|\*\*|\[1\]|https?:|\||#|\$\$/.test(s), s);
  for (const w of ["Résumé.", "trois points", "lien", "premier point", "second point", "Ville, Prix", "Lyon, 3 €", "Une citation."])
    assert.ok(s.includes(w), `${w} in ${s}`);
  assert.equal(D.speechText(""), "");
  assert.equal(D.speechText("```js\nx()\n```"), "");
});

test("read aloud: short sentence chunks a speech engine reads to the end", () => {
  const text = `${"Une phrase courte. ".repeat(30)}${"mot ".repeat(120)}fin.`;
  const parts = D.speechChunks(text, 120);
  assert.ok(parts.length > 5 && parts.every((p) => p.length <= 120), parts.map((p) => p.length).join());
  assert.equal(parts.join(" ").replace(/\s+/g, " "), text.trim().replace(/\s+/g, " "));
  assert.deepEqual(D.speechChunks(""), []);
});

test("read aloud: the answer's language, then an ON-DEVICE voice for it, never a network one", () => {
  assert.equal(D.textLang("Voici la réponse : les prix sont en hausse dans la ville."), "fr");
  assert.equal(D.textLang("Here is the answer: the prices are going up in the city.", "fr"), "en");
  assert.equal(D.textLang("12 345", "en"), "en");
  const voices = [
    { name: "Google français", lang: "fr-FR", localService: false, default: true },
    { name: "Amélie", lang: "fr-CA", localService: true },
    { name: "Thomas", lang: "fr_FR", localService: true },
    { name: "Daniel", lang: "en-GB", localService: true },
    { name: "Google UK", lang: "en-GB", localService: false },
  ];
  assert.equal(D.pickVoice(voices, "fr").name, "Thomas"); // fr-FR preferred, the network voice never
  assert.equal(D.pickVoice(voices, "en").name, "Daniel");
  assert.equal(D.pickVoice(voices.filter((v) => !v.localService), "fr"), null);
  assert.equal(D.pickVoice([{ name: "x", lang: "de-DE", localService: true }], "fr"), null);
  assert.equal(D.pickVoice([], "fr"), null);
  assert.equal(D.pickVoice(undefined, "en"), null);
});
