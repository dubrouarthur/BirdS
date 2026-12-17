// « Publier » (canvas-publish-data.js): the chip, the checklist, the name, the steps fed by the server's stream,
// when the button may be pressed, French/English parity, and the price sentences. Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as P from "../../birds/web/static/canvas-publish-data.js";

test("the chip says what is online, from the server's status only", () => {
  assert.equal(P.chipOf(null).kind, "publish");
  assert.equal(P.chipOf({ publication: { state: "offline" } }).kind, "publish");
  assert.equal(P.chipOf({ publication: { state: "unverified" } }).kind, "unverified");
  assert.equal(P.chipOf({ publication: { state: "live" }, behind: 0 }).kind, "live");
  assert.deepEqual(P.chipOf({ publication: { state: "live" }, behind: 1 }), { kind: "behind", key: "pub.chip.behind.one", n: 1 });
  assert.equal(P.chipOf({ publication: { state: "live" }, behind: 3 }).key, "pub.chip.behind");
});

test("up to three lines; GitHub only when offered or connected, a data plan adds the middle one", () => {
  const one = P.linesOf({ vercel: { connected: false }, github: { offered: false } });
  assert.deepEqual(one.map((l) => l.id), ["vercel"]);
  assert.equal(P.ready(one), false);
  const two = P.linesOf({ vercel: { connected: true, team: "ines" }, github: { offered: true } });
  assert.deepEqual(two.map((l) => [l.id, l.n, !!l.optional, l.done]), [["vercel", 1, false, true], ["github", 2, true, false]]);
  assert.equal(P.ready(two), true); // the optional line never blocks
  const three = P.linesOf({ vercel: { connected: false }, github: { connected: true, login: "ines" }, dataPlan: true });
  assert.deepEqual(three.map((l) => l.id), ["vercel", "supabase", "github"]);
  assert.equal(three[1].locked, true);
  assert.equal(P.linesOf({ vercel: {}, github: {}, waiting: "vercel" })[0].waiting, true);
});

test("the name is tidied as typed and checked as the server checks it", () => {
  assert.equal(P.tidyName("Invités de la Fête !"), "invites-de-la-fete-");
  assert.equal(P.tidyName("  --Été  2026"), "ete-2026");
  assert.ok(P.validName("invites-ines"));
  for (const bad of ["", "-a", "a-", "a--b", "A", "a.b", "x".repeat(53)]) assert.equal(P.validName(bad), false, bad);
});

test("sizes in the person's language", () => {
  assert.equal(P.sizeText(1600, "fr"), "1,6 Ko");
  assert.equal(P.sizeText(1600, "en"), "1.6 KB");
  assert.equal(P.sizeText(12, "fr"), "12 o");
  assert.equal(P.sizeText(2_500_000, "en"), "2.5 MB");
});

test("the steps follow the server's events, never a timer", () => {
  let steps = P.stepsFor(false);
  assert.deepEqual(steps.map((s) => s.id), ["project", "upload", "deploy", "verify"]);
  assert.equal(P.stepsFor(true).at(-1).id, "code"); // a new repository is filled once the app is online
  steps = P.applyEvent(steps, { step: "upload", state: "run", done: 1, total: 3 });
  assert.deepEqual(steps.map((s) => s.state), ["ok", "run", "wait", "wait"]);
  assert.deepEqual([steps[1].done, steps[1].total], [1, 3]);
  steps = P.applyEvent(steps, { step: "deploy", state: "failed" });
  assert.deepEqual(steps.map((s) => s.state), ["ok", "run", "failed", "wait"]); // a failure does not turn earlier steps green
  assert.equal(P.applyEvent(steps, { step: "nope", state: "run" }), steps);
  assert.equal(P.applyEvent(steps, { step: "verify", state: "what" }), steps);
  assert.equal(P.applyEvent(steps, null), steps);
});

test("the stream is read line by line, across chunks; a broken line is dropped", () => {
  const read = P.lineReader();
  assert.deepEqual(read('{"step":"project","state":"run"}\n{"step":"pro'), [{ step: "project", state: "run" }]);
  assert.deepEqual(read('ject","state":"done"}\nnot json\n\n'), [{ step: "project", state: "done" }]);
});

test("« Publier » needs a signed card, no found key, and every acknowledgement ticked", () => {
  assert.equal(P.canPublish(null, []), false);
  assert.equal(P.canPublish({ confirm: "" }, []), false);
  assert.equal(P.canPublish({ confirm: "tok", blocked: [{ path: "config.js" }] }, []), false);
  assert.equal(P.canPublish({ confirm: "tok", ack: ["exec"] }, []), false);
  assert.equal(P.canPublish({ confirm: "tok", ack: ["exec"] }, ["exec"]), true);
  assert.equal(P.canPublish({ confirm: "tok" }, []), true);
});

test("line 3 reuses the repository the project already goes to, else a new private one", () => {
  assert.deepEqual(P.githubTarget({ github: { full_name: "ines/fete", branch: "dev" } }, "ines", "fete"),
    { mode: "existing", repo: "ines/fete", branch: "dev", base: "dev", pr: false, private: true, existing: true });
  const fresh = P.githubTarget({}, "ines", "invites");
  assert.equal(fresh.mode, "new");
  assert.equal(fresh.private, true);
  assert.equal(fresh.full, "ines/invites");
});

test("French first, English parity: the same keys, none empty", () => {
  const fr = Object.keys(P.PUB_STRINGS.fr).sort(), en = Object.keys(P.PUB_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  for (const lang of ["fr", "en"]) for (const [k, v] of Object.entries(P.PUB_STRINGS[lang])) assert.ok(typeof v === "string" && v.trim(), `${lang} ${k}`);
});

test("no figure about Vercel's plan is stated: no price, no quota, only their terms and a link", () => {
  assert.equal(P.TERMS, "https://vercel.com/pricing");
  for (const lang of ["fr", "en"])
    for (const [k, v] of Object.entries(P.PUB_STRINGS[lang])) {
      assert.ok(!/[€$]|\b\d+\s?(Go|GB|Mo|MB|%)/.test(v), `${lang} ${k}: ${v}`);
      assert.ok(!/\b(GPU|carte graphique|graphics card)\b/i.test(v), `${lang} ${k}`);
    }
  assert.match(P.PUB_STRINGS.fr["pub.l1.what"], /selon leurs conditions/);
  assert.match(P.PUB_STRINGS.en["pub.l1.what"], /under their terms/);
});

test("the dialog and Réglages only use strings that exist", () => {
  for (const file of ["canvas-publish.js", "publish-settings.js", "canvas-publish-chip.js", "canvas-publish-manage.js"]) {
    const src = readFileSync(new URL(`../../birds/web/static/${file}`, import.meta.url), "utf8");
    for (const [, key] of src.matchAll(/\b(?:t|say)\("(pub\.[a-z0-9_.]+)"/g)) assert.ok(key in P.PUB_STRINGS.fr, `${file}: ${key}`);
  }
});

test("« il y a 2 min »", () => {
  assert.equal(P.ago(100, 130, "fr"), "à l'instant");
  assert.equal(P.ago(0, 150, "fr"), "il y a 2 min");
  assert.equal(P.ago(0, 7300, "en"), "2 h ago");
  assert.equal(P.ago(0, 200000, "fr"), "il y a 2 j");
});

test("review: a publication that never went online still says « Publier »; one word for the count", () => {
  assert.equal(P.chipOf({ publication: { state: "pending" }, behind: 2 }).kind, "publish");
  for (const lang of ["fr", "en"]) {
    const s = P.PUB_STRINGS[lang];
    for (const k of ["pub.chip.behind", "pub.chip.behind.one", "pub.c.behind", "pub.m.behind"]) assert.match(s[k], /version/);
    assert.ok(!Object.values(s).some((v) => /modification|\bchanges? to publish/.test(v)));
  }
});

test("review: « Ce que Bird voit » says the access really given, and no read Bird does not do", () => {
  const { fr, en } = P.PUB_STRINGS;
  assert.match(fr["pub.fact.sees.v"], /créer et modifier des projets et des mises en ligne/);
  assert.match(en["pub.fact.sees.v"], /create and change projects and deployments/);
  assert.ok(!/La liste de vos projets|list of your projects/.test(fr["pub.fact.sees.v"] + en["pub.fact.sees.v"]));
  assert.ok(!/depuis « Publier »|from “Publish”/.test(fr["pub.m.dis.gone"] + en["pub.m.dis.gone"])); // no button that is not there
});

test("review: the tab's answer is cancelled, expired, or simply not finished; cut lists say how many are left", () => {
  assert.deepEqual(["declined", "state", "exchange", "store", "account", "rate"].map(P.noteOf), ["declined", "lost", "failed", "failed", "failed", "failed"]);
  assert.deepEqual(P.cut(["a", "b", "c"], 2), { shown: ["a", "b"], rest: 1 });
  assert.deepEqual(P.cut(undefined, 4), { shown: [], rest: 0 });
  const page = readFileSync(new URL("../../birds/web/static/publish-done.js", import.meta.url), "utf8");
  for (const word of ["declined", "state", "account", "origin", "rate", "failed"]) assert.match(page, new RegExp(`\\b${word}: fr \\?`));
  assert.match(page, /bird\.prefs/);
});

test("the route: through the repository or a direct upload, as the card says; a fallback brings the upload back", () => {
  const git = P.routeOf({ route: { kind: "git", repo: "ines/invites", branch: "main", push: true, also: ["README.md"] } });
  assert.deepEqual([git.kind, git.title, git.sub, git.also], ["git", "pub.route.git", "pub.route.git.sub", ["README.md"]]);
  assert.deepEqual(git.names, { repo: "ines/invites", branch: "main" });
  assert.deepEqual([P.routeOf({}).kind, P.routeOf({}).sub], ["direct", "pub.route.direct.sub"]); // a card made before the route existed
  assert.equal(P.routeOf({ route: { kind: "direct", push: false } }).sub, "pub.route.direct.sub");
  const why = P.routeOf({ route: { kind: "direct", repo: "a/b", branch: "main", push: false, why: "git_diverged", message: "Le dépôt a/b…" } });
  assert.deepEqual([why.kind, why.sub, why.message], ["direct", null, "Le dépôt a/b…"]); // the server's sentence, nothing beside it
  assert.equal(P.routeOf({ route: { kind: "push", repo: "a/b", branch: "main", push: true } }).sub, "pub.route.push.sub");
  // the steps are the card's; an unknown list falls back to the four of an upload
  assert.deepEqual(P.stepsFor(false, ["github", "project", "deploy", "verify"]).map((s) => s.id), ["github", "project", "deploy", "verify"]);
  assert.deepEqual(P.stepsFor(false, ["x"]).map((s) => s.id), ["project", "upload", "deploy", "verify"]);
  // the push is skipped: said on its line, and it stays said while the rest goes on
  let steps = P.stepsFor(false, ["github", "project", "deploy", "verify"]);
  steps = P.applyEvent(steps, { step: "github", state: "skipped" });
  steps = P.applyEvent(steps, { reroute: "direct" });
  assert.deepEqual(steps.map((s) => s.id), ["github", "project", "upload", "deploy", "verify"]);
  steps = P.applyEvent(steps, { step: "upload", state: "run", done: 0, total: 2 });
  assert.deepEqual(steps.map((s) => s.state), ["warn", "ok", "run", "wait", "wait"]);
  // Vercel refuses the deployment from the repository while « Mise en ligne » runs: back to waiting, upload first
  let late = P.stepsFor(false, ["github", "project", "deploy", "verify"]);
  late = P.applyEvent(late, { step: "deploy", state: "run" });
  late = P.applyEvent(late, { reroute: "direct" });
  assert.deepEqual(late.map((s) => [s.id, s.state]), [["github", "ok"], ["project", "ok"], ["upload", "wait"], ["deploy", "wait"], ["verify", "wait"]]);
  assert.equal(P.applyEvent(late, { reroute: "direct" }).filter((s) => s.id === "upload").length, 1);
  for (const lang of ["fr", "en"]) {
    const s = P.PUB_STRINGS[lang];
    for (const id of ["github", "code", "project", "upload", "deploy", "verify"]) assert.ok(s[`pub.step.${id}`], id);
    for (const k of ["pub.card.route", git.title, git.sub, why.title, "pub.route.direct.sub", "pub.route.push.sub", "pub.route.also", "pub.done.git", "pub.step.skipped"]) assert.ok(s[k], k);
    assert.match(s["pub.route.git"], /\{repo\}.*\{branch\}/);
  }
  assert.equal(P.PUB_STRINGS.fr["pub.route.direct"], "Envoi direct");
  assert.equal(P.PUB_STRINGS.fr["pub.route.git"], "Via votre dépôt {repo}, branche {branch}");
});

test("the last event names the route taken without touching the steps", () => {
  let steps = P.stepsFor(false, ["github", "project", "deploy", "verify"]);
  steps = P.applyEvent(steps, { step: "verify", state: "done" });
  assert.equal(P.applyEvent(steps, { done: true, route: "direct" }), steps);
});
