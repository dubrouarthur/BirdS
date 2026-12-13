// Bird Academy (docs/ACADEMY.md): interface strings FR/EN with the same keys and the same arguments, every key the
// pages use exists, each widget module's own strings in both languages, the widget registry and the certificate's
// pure helpers. Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { certificateText, pct, qrOk, verificationLink } from "../../birds/web/static/academy/js/cert.js";
import { BRAND, STRINGS, translator } from "../../birds/web/static/academy/js/i18n.js";
import { REGISTRY } from "../../birds/web/static/academy/widgets/index.js";
import { workshops } from "../../birds/web/static/academy/js/explore.js";
import { experiments, simulations } from "../../birds/web/static/academy/js/experiments.js";

const ROOT = new URL("../../birds/web/static/academy/", import.meta.url);
const read = (p) => readFileSync(new URL(p, ROOT), "utf8");

test("each published lesson starts with one bilingual experiment, independently of the graded quiz", () => {
  const lessons = JSON.parse(read("catalog.json")).courses.filter(c => c.published)
    .flatMap(c => JSON.parse(read("courses/" + c.id + ".json")).lessons.map(l => c.id + "/" + l.id));
  assert.deepEqual([...workshops, ...Object.keys(experiments), ...Object.keys(simulations)].sort(), lessons.sort());
  for (const [id, pair] of Object.entries(experiments)) {
    assert.ok(pair.answer === 0 || pair.answer === 1, id);
    for (const variant of [pair.fr, pair.en]) {
      assert.equal(variant.length, 5, id);
      assert.ok(variant.every(s => typeof s === "string" && s.trim()), id);
      assert.match(variant[0], /\?$/, id);
      assert.notEqual(variant[1], variant[3], id);
      assert.notEqual(variant[2], variant[4], id);
    }
  }
});

test("the selected answer still means the same thing after translating the choices", () => {
  for (const [id, fr, en] of [
    ["decouvrir/apprendre", /inédites/, /new listings/i],
    ["langage/contexte", /trois/, /three/],
    ["consomme/eau-chaleur", /20 L/, /20 L/],
    ["usage/verifier", /84/, /84/],
    ["limites/desinformation", /mésinformation/i, /misinformation/i],
    ["ethique/creation", /40/, /40/],
    ["travail/atelier", /10/, /10/],
    ["societe/environnement", /14 h/, /2 pm/],
  ]) {
    const pair = experiments[id];
    const index = 1 + 2 * pair.answer;
    assert.match(pair.fr[index], fr, id);
    assert.match(pair.en[index], en, id);
  }
});

test("every numerical experiment responds to each step in both languages", () => {
  for (const [id, configure] of Object.entries(simulations)) {
    for (const fr of [true, false]) {
      const {title, label, min, max, initial, step, compute, target} = configure(fr);
      assert.ok(title && label && step > 0 && min < initial && initial < max, id);
      assert.match(title, /\?$/, id);
      assert.equal(target, configure(!fr).target, id);
      assert.ok(min <= target && target <= max && target !== initial, id);
      assert.equal((target - min) % step, 0, id);
      assert.equal((max - min) % step, 0, id);
      assert.equal((initial - min) % step, 0, id);
      let last;
      for (let n = min; n <= max; n += step) {
        const values = compute(n);
        assert.equal(values.length, 3, id);
        assert.ok(values.every(s => typeof s === "string" && s.trim() && !/NaN|undefined|Infinity/.test(s)), id);
        assert.notEqual(values[1], last, id);
        last = values[1];
      }
    }
  }
  assert.equal(simulations["travail/tableaux"](true).compute(4)[1], "112 €");
  assert.equal(simulations["langage/raisonner"](true).compute(10)[1], "17 h 00");
  assert.equal(simulations["consomme/une-reponse"](false).compute(60)[1], "10 Wh");
  assert.equal(simulations["societe/inclusion"](true).compute(5)[1], "75 % admis");
});

test("interface strings: same keys, same arguments, nothing empty, French first", () => {
  const fr = STRINGS.fr;
  const en = STRINGS.en;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.equal(typeof fr[k], typeof en[k], k);
    if (typeof fr[k] === "function") {
      assert.equal(fr[k].length, en[k].length, k);
      const args = Array.from({ length: fr[k].length }, (_, i) => i + 7);
      assert.ok(fr[k](...args).length > 0 && en[k](...args).length > 0, k);
    } else assert.ok(fr[k].trim() && en[k].trim(), k);
  }
  assert.equal(fr["app.brand"], BRAND.fr);
  assert.equal(BRAND.fr, "Rapprocher les besoins de l'énergie disponible");
  assert.equal(BRAND.en, "Bringing needs closer to available energy");
  assert.equal(translator("en")("nav.cert"), "Certificates");
  assert.equal(translator("en")("course.n", 3), "Course 3");
  assert.equal(translator("de")("nav.cert"), "Certificats"); // an unknown language falls back to French
});

test("every key the pages ask for exists", () => {
  const used = new Set();
  for (const f of ["js/app.js", "js/quiz.js", "js/cert.js", "js/guide.js"])
    for (const m of read(f).matchAll(/\bt\("([a-zA-Z0-9.]+)"/g)) used.add(m[1]);
  // keys built at run time
  for (const r of ["signature", "revoked", "format", "unavailable", "other"]) used.add(`cert.reason.${r}`);
  for (const l of [1, 2, 3]) used.add(`course.level${l}`);
  for (const k of used) assert.ok(k in STRINGS.fr, `missing string ${k}`);
  assert.ok(used.size > 100);
});

test("each widget module carries its own strings in both languages", async () => {
  const modules = new Set(Object.values(REGISTRY).map((load) => load.toString()));
  assert.ok(modules.size === 8);
  for (const load of Object.values(REGISTRY)) {
    const mod = await load();
    assert.equal(typeof mod.mount, "function");
    assert.ok(mod.STR && mod.STR.fr && mod.STR.en);
    assert.deepEqual(Object.keys(mod.STR.fr).sort(), Object.keys(mod.STR.en).sort());
    for (const [k, v] of Object.entries(mod.STR.fr)) {
      assert.equal(typeof v, typeof mod.STR.en[k], k);
      if (typeof v === "function") assert.equal(v.length, mod.STR.en[k].length, k);
    }
  }
});

test("the registry file lists the keys the content validator reads", () => {
  const text = read("widgets/index.js");
  const keys = [...text.matchAll(/^\s*"([a-z-]+)": \(\) =>/gm)].map((m) => m[1]);
  assert.deepEqual(keys.sort(), Object.keys(REGISTRY).sort());
  assert.equal(keys.length, 41);
});

test("course files only name widgets of the registry", () => {
  const plan = JSON.parse(read("plan.json"));
  for (const { id } of plan.courses) {
    let course;
    try {
      course = JSON.parse(read(`courses/${id}.json`));
    } catch {
      continue; // not written yet
    }
    for (const les of course.lessons)
      for (const sec of les.sections)
        for (const b of sec.blocks) if (b.kind === "widget") assert.ok(b.key in REGISTRY, `${id}.${les.id}: ${b.key}`);
  }
});

test("the verification link keeps the complete signed address and drops unrelated data", () => {
  const token = "a".repeat(200) + ".bbbbbbbb";
  for (const [fr, en] of [["certificat", "certificate"], ["attestation", "attestation"]]) {
    const url = "https://askbird.example/academie/" + fr + "/" + token;
    const alt = "https://askbird.example/en/academy/" + en + "/" + token;
    assert.equal(verificationLink(url, alt), url);
    const canonical = url.replace("askbird.example", "www.askbird.io");
    assert.equal(verificationLink(canonical, alt), canonical);
    assert.equal(verificationLink(url + "?campaign=1#fragment", url), url);
    for (const invalid of ["", null, "..", "javascript:void(0)", "https://other.invalid/" + token, url + "x", "https://%"]) {
      assert.equal(verificationLink(invalid, url + "?campaign=1#fragment"), url);
    }
  }
});

test("certificate helpers: percentage rounded down, QR path checked", () => {
  assert.equal(pct(24, 30), 80);
  assert.equal(pct(239, 300), 79); // never 80 % shown for 79.7 %
  assert.equal(pct(1, 0), 0);
  assert.ok(qrOk({ path: "M4 4h1v1h-1z", size: 25 }));
  for (const bad of [null, {}, { path: "M4 4h1v1h-1z", size: 3 }, { path: "M0 0L9 9z", size: 25 }, { path: "M4 4h1v1h-1z<script>", size: 25 }])
    assert.equal(qrOk(bad), false);
});

test("only legacy certificates show a separate exam score", () => {
  for (const lang of ["fr", "en"]) {
    const t = translator(lang);
    const legacy = certificateText(lang, t, { scope: "final", legacy_exam: true });
    assert.match(legacy("cert.score", 28, 30, 93), /exam/i);
    assert.match(legacy("cert.score", 28, 30, 93), /28\/30/);
    const single = certificateText(lang, t, { scope: "course", courses: [{ title: { fr: "Cours", en: "Course" } }] });
    const final = certificateText(lang, t, { scope: "final" });
    assert.doesNotMatch(single("cert.score", 9, 10, 90), /exam/i);
    assert.doesNotMatch(final("cert.score", 77, 80, 96), /exam/i);
    assert.notEqual(single("cert.heading"), final("cert.heading"));
  }
});
