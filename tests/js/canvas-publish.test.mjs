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
  const plan = { tables: [{ name: "guests", access: "public-read", columns: [{ name: "name", type: "text" }] }] };
  const three = P.linesOf({ vercel: { connected: false }, github: { connected: true, login: "ines" }, data: plan, supabase: { offered: true, connected: false } });
  assert.deepEqual(three.map((l) => [l.id, l.n]), [["vercel", 1], ["supabase", 2], ["github", 3]]);
  assert.equal(three[1].done, false);
  assert.equal(P.linesOf({ vercel: {}, github: {}, waiting: "vercel" })[0].waiting, true);
});

test("line 2 exists only for a validated plan on a Bird that offers Supabase, and is done once a project is chosen", () => {
  const plan = { tables: [{ name: "guests", access: "public-read", columns: [] }, { name: "notes", access: "owner-only", columns: [] }] };
  const ids = (o) => P.linesOf({ vercel: { connected: true }, github: {}, ...o }).map((l) => l.id);
  assert.deepEqual(ids({ data: plan }), ["vercel"]); // the Supabase OAuth app is not set: no data line at all
  assert.deepEqual(ids({ data: null, supabase: { offered: true } }), ["vercel"]); // no plan (absent or invalid): none
  assert.deepEqual(ids({ data: { tables: [] }, supabase: { offered: true } }), ["vercel"]);
  assert.deepEqual(ids({ data: plan, supabase: { offered: true } }), ["vercel", "supabase"]);
  const line = (supabase, choice) => P.linesOf({ vercel: { connected: true }, github: {}, data: plan, supabase, choice })[1];
  assert.equal(line({ offered: true, connected: false }, { ref: "abcdefghijklmnopqrst" }).done, false); // chosen, not connected
  assert.equal(line({ offered: true, connected: true }, { ref: "" }).done, false); // connected, nothing chosen
  assert.equal(line({ offered: true, connected: true }, { ref: "new", org: "ines" }).done, false); // a new project needs a region
  assert.equal(line({ offered: true, connected: true }, { ref: "abcdefghijklmnopqrst" }).done, true);
  assert.equal(line({ offered: true, connected: true, org: "Ines" }, { ref: "new", org: "ines", region: "emea" }).org, "Ines");
  assert.equal(P.ready(P.linesOf({ vercel: { connected: true }, github: {}, data: plan, supabase: { offered: true, connected: true }, choice: { ref: "" } })), false);
  assert.equal(line({ offered: true }, null).waiting, false);
  assert.equal(P.linesOf({ vercel: {}, github: {}, data: plan, supabase: { offered: true }, waiting: "supabase" })[1].waiting, true);
  assert.deepEqual(P.tablesText(plan.tables), { key: "pub.l2.tables", vars: { n: 2, list: "guests, notes" } });
  assert.equal(P.tablesText(plan.tables.slice(0, 1)).key, "pub.l2.tables.one");
});

test("where the data goes: a project ref as the server checks it, or an organization and a region", () => {
  assert.deepEqual(P.dataTarget({ ref: "abcdefghijklmnopqrst" }), { ref: "abcdefghijklmnopqrst" });
  assert.deepEqual(P.dataTarget({ ref: "new", org: "ines", region: "emea" }), { org: "ines", region: "emea" });
  for (const bad of [null, {}, { ref: "" }, { ref: "new" }, { ref: "new", org: "ines" }, { ref: "ABCDEFGHIJKLMNOPQRST" }, { ref: "abc" }, { ref: "abcdefghijklmnopqrst'" }])
    assert.equal(P.dataTarget(bad), null, JSON.stringify(bad));
  // the first choice: the project this app already uses, else « choose », else a new one when nothing is usable
  const projects = [{ ref: "aaaaaaaaaaaaaaaaaaaa", usable: true }, { ref: "bbbbbbbbbbbbbbbbbbbb", usable: false }];
  assert.deepEqual(P.firstChoice(projects, "aaaaaaaaaaaaaaaaaaaa"), { ref: "aaaaaaaaaaaaaaaaaaaa" });
  assert.deepEqual(P.firstChoice(projects, "bbbbbbbbbbbbbbbbbbbb"), { ref: "" }); // paused: never chosen for the person
  assert.deepEqual(P.firstChoice(projects, ""), { ref: "" });
  assert.deepEqual(P.firstChoice([], ""), { ref: "new" });
  assert.deepEqual(P.firstChoice(null, ""), { ref: "new" });
  // straight to the card only with the project this app already uses
  const pub = { data: { ref: "aaaaaaaaaaaaaaaaaaaa" } };
  assert.equal(P.sameProject({ ref: "aaaaaaaaaaaaaaaaaaaa" }, pub), true);
  assert.equal(P.sameProject({ ref: "new", org: "ines", region: "emea" }, pub), false);
  assert.equal(P.sameProject({ ref: "aaaaaaaaaaaaaaaaaaaa" }, { data: null }), false);
  assert.equal(P.sameProject(null, pub), false);
});

test("the card's « Données » row: what is done to each table, who reads it; a conflict blocks « Publier »", () => {
  const x = P.tableLine({ name: "guests", access: "public-read", action: "extend", add: ["plus_one"], columns: [{ name: "name" }, { name: "plus_one" }] });
  assert.deepEqual(x, { name: "guests", act: "pub.data.act.extend", vars: { list: "plus_one" }, bad: false, also: "", access: "pub.data.access.public-read", columns: ["name", "plus_one"] });
  assert.equal(P.tableLine({ name: "n", access: "anything", action: "drop" }).act, "pub.data.act.create"); // unknown: never a made-up action
  assert.equal(P.tableLine({ name: "n", access: "anything" }).access, "pub.data.access.owner-only"); // the stricter reading
  assert.equal(P.tableLine({ name: "n", action: "conflict" }).bad, true);
  for (const lang of ["fr", "en"])
    for (const k of ["create", "extend", "access", "keep", "conflict"]) assert.ok(P.PUB_STRINGS[lang][`pub.data.act.${k}`], k);
  assert.equal(P.canPublish({ confirm: "tok", data: { blocked: [] } }, []), true);
  assert.equal(P.canPublish({ confirm: "tok", data: { blocked: ["guests"] } }, []), false);
  // the data step comes first, with its own label
  assert.deepEqual(P.stepsFor(false, ["data", "project", "upload", "deploy", "verify"]).map((s) => s.id), ["data", "project", "upload", "deploy", "verify"]);
  let steps = P.stepsFor(false, ["data", "project", "upload", "deploy", "verify"]);
  steps = P.applyEvent(steps, { step: "data", state: "run", done: 1, total: 2 });
  assert.deepEqual([steps[0].state, steps[0].done, steps[0].total], ["run", 1, 2]);
  steps = P.applyEvent(steps, { step: "data", state: "failed" });
  assert.deepEqual(steps.map((s) => s.state), ["failed", "wait", "wait", "wait", "wait"]); // nothing after it ran
  for (const lang of ["fr", "en"]) assert.ok(P.PUB_STRINGS[lang]["pub.step.data"]);
});

test("the data sentences: their terms and a link, no figure; never the secret key or the password shown", () => {
  assert.equal(P.TERMS_DATA, "https://supabase.com/pricing");
  const { fr, en } = P.PUB_STRINGS;
  assert.match(fr["pub.l2.what"], /selon leurs conditions/);
  assert.match(en["pub.l2.what"], /under their terms/);
  assert.match(fr["pub.data.file"], /jamais la clé secrète/);
  assert.match(en["pub.data.file"], /never the secret key/);
  assert.match(fr["pub.data.new.pass"], /ne le garde nulle part/);
  assert.match(fr["pub.data.rls"], /Rien de ce qui existe n'est supprimé/);
  assert.match(en["pub.data.rls"], /Nothing that exists is deleted/);
});

test("the tab that connected Supabase tells the Bird tab that asked, under its own key", () => {
  const page = readFileSync(new URL("../../birds/web/static/publish-done.js", import.meta.url), "utf8");
  assert.match(page, /bird\.publish\.supabase/);
  assert.match(page, /meta\?\.content === "supabase"/);
  for (const file of ["canvas-publish.js", "publish-settings.js"]) {
    const src = readFileSync(new URL(`../../birds/web/static/${file}`, import.meta.url), "utf8");
    assert.match(src, /"bird\.publish\.supabase"/, file);
    assert.match(src, /\/api\/publish\/supabase\/oauth\/start/, file); // a tab the person opens, never a fetch from this page
    assert.ok(!/supabase\.co\b/.test(src), file); // Bird's pages never call a person's project
  }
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
  assert.deepEqual(steps.map((s) => s.state), ["skip", "ok", "run", "wait", "wait"]);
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

test("review: the « Trajet » row only when a repository is concerned, its box, the hidden files the repository receives", () => {
  // no repository: no row (the card is as it was before the route existed)
  for (const card of [{}, { route: { kind: "direct", push: false } }]) assert.deepEqual([P.routeOf(card).shown, P.routeOf(card).keep], [false, null]);
  const git = P.routeOf({ route: { kind: "git", repo: "ines/invites", branch: "main", push: true, also: [".github/x.yml"] } });
  assert.deepEqual([git.shown, git.keep, git.hidden, git.also], [true, { on: true }, [], [".github/x.yml"]]);
  // « push »: the hidden files go to the repository, named there with how many more
  const push = P.routeOf({ route: { kind: "push", repo: "a/b", branch: "main", push: true, why: "git_inexact", message: "…", hidden: [".env.example", ".notes/a.md", 3], hidden_more: 4 } });
  assert.deepEqual([push.kind, push.shown, push.keep, push.hidden, push.more], ["direct", true, { on: true }, [".env.example", ".notes/a.md"], 4]);
  // the person unticked the box: a direct upload, the box offered again, unticked
  const off = P.routeOf({ route: { kind: "direct", repo: "a/b", branch: "main", off: true, push: false } });
  assert.deepEqual([off.shown, off.keep, off.sub], [true, { on: false }, "pub.route.direct.sub"]);
  // nothing goes to the repository for a reason of its own (it moved, a key…): no box to tick
  assert.equal(P.routeOf({ route: { kind: "direct", repo: "a/b", branch: "main", why: "git_diverged", message: "…", push: false } }).keep, null);
  assert.equal(P.routeOf({ route: { kind: "direct", repo: "a/b", hidden: ["x"] } }).hidden.length, 0); // only on « push »
  for (const lang of ["fr", "en"]) {
    assert.match(P.PUB_STRINGS[lang]["pub.route.keep"], /\{repo\}/);
    assert.match(P.PUB_STRINGS[lang]["pub.route.hidden"], /\{list\}/);
    assert.ok(P.PUB_STRINGS[lang]["pub.l2.regionfail"]);
  }
  assert.equal(P.PUB_STRINGS.fr["pub.route.hidden"], "Aussi dans votre dépôt, non publiés : {list}");
  assert.equal(P.PUB_STRINGS.en["pub.route.keep"], "Save this version to {repo}");
});

test("review: a table whose readers change says so on the card", () => {
  assert.equal(P.tableLine({ name: "notes", access: "owner-only", action: "access" }).act, "pub.data.act.access");
  const x = P.tableLine({ name: "notes", access: "owner-only", action: "extend", add: ["seen"], reaccess: true });
  assert.deepEqual([x.act, x.also, x.vars.list], ["pub.data.act.extend", "pub.data.act.access", "seen"]);
  assert.equal(P.tableLine({ name: "n", action: "keep", reaccess: true }).also, ""); // only with new columns
  // the sentence under the tables never says « nothing is changed » when a read rule is
  assert.equal(P.rlsKey([{ action: "keep" }, { action: "create" }]), "pub.data.rls");
  assert.equal(P.rlsKey([{ action: "keep" }, { action: "access" }]), "pub.data.rls.access");
  assert.equal(P.rlsKey([{ action: "extend", reaccess: true }]), "pub.data.rls.access");
  assert.doesNotMatch(P.PUB_STRINGS.fr["pub.data.rls.access"], /ni modifié/);
  assert.doesNotMatch(P.PUB_STRINGS.en["pub.data.rls.access"], /or changed/);
  assert.equal(P.PUB_STRINGS.fr["pub.data.act.access"], "règle de lecture mise à jour");
  assert.equal(P.PUB_STRINGS.en["pub.data.act.access"], "read rule updated");
});

test("review: the dialog keeps the version it is about, reads its status, never loops, and says data only when used", () => {
  const src = readFileSync(new URL("../../birds/web/static/canvas-publish.js", import.meta.url), "utf8");
  const other = src.slice(src.indexOf("function otherProject()"), src.indexOf("async function run("));
  assert.ok(other.length > 0 && !/head\s*=/.test(other), "« Changer » keeps the version (« Revenir à cette version »)");
  assert.match(src, /statusOf\(ctx, head\)/);
  assert.match(src, /if \(flow\.reread\) return failure\(/); // a second unknown plan is said, not read again forever
  assert.match(src, /pub\.data\?\.used && pub\.data\.tables/);
  assert.doesNotMatch(src, /flow\.regions\[c\.org\] = \{ regions: \[\]/); // a failure is never kept as « no region »
  const manage = readFileSync(new URL("../../birds/web/static/canvas-publish-manage.js", import.meta.url), "utf8");
  assert.doesNotMatch(manage, /pub\.data &&/);
  const settings = readFileSync(new URL("../../birds/web/static/publish-settings.js", import.meta.url), "utf8");
  assert.doesNotMatch(settings, /draw(?:Data)?\(\{ \.\.\.cfg|draw(?:Data)?\(cfg, err\.message/); // both blocks redraw from the last state
});
