// The Session panel's data (session-panel-data.js, session-panel-i18n.js): the chip, the six blocks, what is absent
// when empty, the merge of the server's snapshot with what the page holds. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/session-panel-data.js";
import { WORDS, tr } from "../../birds/web/static/session-panel-i18n.js";

const NOW = Date.parse("2026-12-11T15:00:00Z");
const PID = "cp_" + "a".repeat(32);
const HEALTH = { models: [{ id: "bird-35b-fast", default: true, capabilities: { context_tokens: 32768 } }] };

const usage = (over = {}) => ({ type: "usage", prompt_tokens: 12451, completion_tokens: 300, tool_calls: 0, tokens_kind: "counted", ...over });
const bgCard = (id, code, over = {}) => ({ type: "terminal", v: 2, lang: "sh", code, bg: { id, status: "running" }, step: 1, ...over });

function codeConv({ running = true } = {}) {
  return {
    id: "c1",
    attachments: [{ name: "cahier-des-charges.pdf" }],
    canvas: { active: "a1", list: { a1: { aid: "a1", kind: "code", cur: 1, project: { id: PID, name: "Mon café", branch: "main", head: "c85a0fa" },
      versions: [{ at: NOW - 600_000, doc: { title: "Mon café" } }, { at: NOW - 120_000, doc: { title: "Mon café" } }] } } }, // prettier-ignore
    turns: [
      { id: "u1", role: "user", attachments: [{ name: "menu.xlsx" }] },
      { id: "t1", role: "assistant", status: running ? "running" : "done", ts: NOW - 300_000, model: "bird-35b-fast", usage: usage(),
        steps: [
          { index: 0, tool: "project_read", status: "done", arguments: { path: "src/components/navigation/MenuDuJour.tsx" }, info: { runner: false } },
          { index: 1, tool: "project_run", status: "done", at: NOW - 95_000, arguments: { command: "npm run dev" }, info: { runner: true, widget: bgCard("b3fa91c2e", "npm run dev") } },
          { index: 2, tool: "project_read", status: "done", arguments: { path: "src/components/navigation/MenuDuJour.tsx" }, info: {} },
          { index: 3, tool: "project_read", status: "done", arguments: { path: "package.json" }, info: {} },
        ],
        bg: {}, files: [{ name: "rapport.docx", size: 48211 }], answer: { draft_email: { subject: "Ouverture du café", to: ["a@b.fr"] } } }, // prettier-ignore
    ],
  };
}
const fix = (conv) => conv; // the id of a real background task is « b » + 8 hex

const SNAP = {
  v: 1,
  generated_at: "2026-12-11T15:00:00Z",
  environment: { etag: "e1", id: "calcul", name: "Calcul", kind: "shared", place: "Ordinateur partagé, sans réseau", mode: "online", state: "ready",
    fallback: null, network: { level: "none", hosts: [], declared: "none" }, tools: ["python", "commands", "background", "browser"], variables: [], secrets: [],
    limits: { idle_min: 30 }, project: { name: "Mon café", github: "ada/cafe", branch: "main", unpublished_versions: 2 } }, // prettier-ignore
  changes: { etag: "c1", versions: 7, more: false, head: "c85a0fa",
    units: [{ kind: "unpublished", versions: 2, add: 40, del: 2, files: 3 }, { kind: "last", short: "c85a0fa", subject: "Ajoute la page Menu", at: "2026-12-11T14:58:00Z", add: 12, del: 1, files: 1 },
      { kind: "project", versions: 7, more: false, add: 212, del: 14, files: 9 }],
    published: { repo: "ada/cafe", branch: "main", url: "https://github.com/ada/cafe/tree/main", at: "2026-12-11T13:00:00Z", in_sync: false } }, // prettier-ignore
};

test("a plain chat has no chip and no block", () => {
  for (const conv of [null, { turns: [] }, { turns: [{ id: "u", role: "user" }, { id: "t", role: "assistant", status: "done", usage: usage(), steps: [] }] }]) {
    const v = D.view(SNAP, D.pageOf(conv, { health: HEALTH, now: NOW }));
    assert.equal(v.show, false);
    assert.deepEqual(v.blocks, []);
  }
});

test("an ordinary answer being written is not a run: the chip stays absent", () => {
  const conv = { turns: [{ id: "u", role: "user" }, { id: "t", role: "assistant", status: "running", steps: [{ index: 0, tool: "web_search", status: "running", info: {} }] }] };
  assert.equal(D.runOf(conv), null);
  assert.equal(D.view(SNAP, D.pageOf(conv, { health: HEALTH, now: NOW })).show, false);
  conv.turns[1].steps.push({ index: 1, tool: "project_read", status: "running", info: { project: true } });
  assert.deepEqual(D.runOf(conv), { turn: "t", step: 2 });
  assert.equal(D.view(SNAP, D.pageOf(conv, { health: HEALTH, now: NOW })).show, true);
});

test("the summary puts outputs and work before technical details", () => {
  const page = D.pageOf(fix(codeConv()), { health: HEALTH, now: NOW, connectors: [{ id: "x", label: "Notion", sealed: "s" }, { id: "y", name: "Drive", state: "signin" }] });
  const v = D.view(SNAP, page);
  assert.equal(v.show, true);
  assert.deepEqual(v.blocks.map((b) => b.id), ["outputs", "agents", "tasks", "environment", "changes", "context", "connectors"]);
  const by = Object.fromEntries(v.blocks.map((b) => [b.id, b]));
  assert.equal(by.environment.summary, "Sandbox publique prête");
  assert.equal(by.context.summary, "38 %");
  assert.equal(by.connectors.summary, "1 connecté");
  assert.equal(by.outputs.summary, "3 fichiers");
  assert.equal(by.changes.summary, "+40 −2");
  assert.equal(by.tasks.summary, "1 en cours");
  assert.equal(by.agents.summary, "4 étapes terminées");
});

test("only web citations, latest title first, no credentials or private document links", () => {
  const url = "https://example.org/a";
  const answer = (...sources) => ({role:"assistant", answer:{ sources }});
  const conv = {turns:[
    answer({url,title:"A"}, {url:"https://site.test"}),
    answer({url,title:"A révisé"}, {url:"javascript:alert(1)"}, {url:"https://user:pass@example.org/"},
      {kind:"kb",url:"https://private.example/"}, null, {url:"/a"}),
    {...answer({url:"https://hidden.example/"}),hidden:true},
    {role:"user",answer:{sources:[{url:"https://absent.example/"}]}},
  ]};
  const v = D.view(null,D.pageOf(conv));
  assert.ok(v.show && !v.machine);
  assert.deepEqual(v.blocks.map(b=>b.id),["sources"]);
  assert.deepEqual(v.blocks[0].rows,[
    {url, host:"example.org", title:"A révisé"},
    {url:"https://site.test/", host:"site.test", title:"site.test"},
  ]);
});

test("the latest agent events distinguish completed agents from tool calls", () => {
  const t = {role:"assistant",status:"done",steps:[{tool:"run_command",status:"done"}]};
  const page = (lang="en") => D.pageOf({turns:[t]}, {lang});
  assert.equal(page().agents.summary,"1 completed step");
  t.steps[0].info={internal:true};
  assert.equal(page().agents,null);
  t.crew={lanes:["done","error","skipped","running","cancelled"].map(status=>({status,label:"Recherche"}))};
  assert.equal(page("fr").agents.summary,"1 agent a terminé");
  t.crew.lanes.push({status:"done",role:"assembleur",label:"Assemblage"});
  assert.deepEqual(page().agents.rows,[{name:"Recherche",role:""}]);
  t.copied=true;
  assert.equal(page().agents,null);
});

test("the chip shows tasks or changes, without repeating the separate folder count", () => {
  const live = D.view(SNAP, D.pageOf(fix(codeConv()), { health: HEALTH, now: NOW }));
  assert.deepEqual([live.chip.fact, live.chip.short, live.chip.dot], ["1 tâche", "1", "running"]);
  assert.match(live.chip.name, /^Ouvrir le panneau Session · 1 tâche · Sandbox publique prête$/);
  const done = D.view(SNAP, D.pageOf(fix(codeConv({ running: false })), { health: HEALTH, now: NOW }));
  assert.deepEqual([done.chip.fact, done.chip.short, done.chip.dot], ["+40 −2", "+40 −2", "idle"]);
  const noChanges = D.view({ environment: SNAP.environment }, D.pageOf(fix(codeConv({ running: false })), { health: HEALTH, now: NOW }));
  assert.equal(noChanges.chip.fact, "");
  assert.equal(noChanges.chip.short, "");
  assert.equal(noChanges.blocks.find(b => b.id === "outputs").summary, "3 fichiers");
  const en = D.view(SNAP, D.pageOf(fix(codeConv()), { health: HEALTH, now: NOW, lang: "en" }));
  assert.equal(en.chip.fact, "1 task");
});

test("environment: the place, the project, the network actually applied, honest states", () => {
  const page = D.pageOf(fix(codeConv()), { health: HEALTH, now: NOW });
  const env = (over) => D.view({ environment: { ...SNAP.environment, ...over } }, page).blocks.find((b) => b.id === "environment");
  const ready = env({});
  assert.equal(ready.rows[0].text, "Ordinateur partagé, sans réseau");
  assert.deepEqual(ready.rows.filter((r) => r.kind === "pair").map((r) => [r.label, r.value]),
    [["Projet", "ada/cafe"], ["Branche", "main"], ["Réseau", "Sans réseau"], ["Outils", "Python, commandes, tâches de fond, navigateur de vérification"]]); // prettier-ignore
  assert.equal(ready.rows.find((r) => r.label === "Branche").extra, "2 versions non publiées");
  assert.equal(ready.rows.find(r => r.icon === "key").text, "Aucune clé dans l'environnement : vos accès restent chez Bird.");
  const none = env({ state: "not_configured", tools: [] });
  assert.equal(none.summary, "Calcul · Non configuré");
  assert.equal(none.tone, "warn");
  assert.ok(none.rows.some((r) => r.kind === "warn" && /ne l'exécute pas/.test(r.text)));
  assert.ok(!none.rows.some((r) => r.label === "Outils"));
  assert.ok(!none.rows.some((r) => r.kind === "place"));
  const down = env({ state: "unavailable" });
  assert.ok(down.rows.some((r) => r.kind === "warn" && r.retry));
  // the runner itself says its programs reach the network: never « sans réseau » over that
  assert.equal(env({ network: { level: "none", hosts: [], declared: "open" } }).rows.find((r) => r.label === "Réseau").value, "Réseau ouvert sur cet ordinateur");
  assert.equal(env({ network: { level: "hosts", hosts: ["api.example.com", "data.gouv.fr"] } }).rows.find((r) => r.label === "Réseau").value, "Paquets + 2 sites autorisés");
  assert.ok(env({ fallback: "atelier_off" }).rows.some((r) => /Atelier n'est pas disponible/.test(r.text)));
  assert.equal(env({ state: "weird" }).summary, "Calcul · État inconnu");
  // no snapshot yet: the block is not invented
  assert.ok(!D.view(null, page).blocks.some((b) => b.id === "environment"));
});

test("Atelier: no promise of web tools unless the server actually offers them", () => {
  const net = (over = {}, lang = "fr") => {
    const environment = { ...SNAP.environment, id: "atelier", name: "Atelier", kind: "dedicated", ...over };
    const page = D.pageOf(codeConv(), { health: HEALTH, now: NOW, lang });
    return D.view({ environment }, page).blocks.find((b) => b.id === "environment").rows.find((r) => r.icon === "nonet" || r.icon === "net");
  };
  assert.deepEqual([net().icon, net().wrap], ["nonet", true]);
  assert.equal(net().value, "Aucun accès direct depuis le terminal.");
  assert.equal(net({}, "en").value, "No direct access from the terminal.");
  for (const over of [{ fallback: "atelier_off" }, { state: "unavailable" }, { mode: "local" }, { mode: "secure" }])
    assert.equal(net(over).value, "Sans réseau");
  assert.equal(net({ network: { level: "none", declared: "open" } }).value, "Réseau ouvert sur cet ordinateur");
  assert.equal(net({ network: { level: "packages" } }).value, "Accès réseau non confirmé");
});

test("context: share of the window, estimated when the turn used tools, files read with their count", () => {
  const c = D.contextOf(fix(codeConv()), HEALTH);
  assert.deepEqual([c.used_pct, c.estimated, c.summarised], [38, false, false]);
  assert.deepEqual(c.reads, [{ path: "src/components/navigation/MenuDuJour.tsx", count: 2 }, { path: "package.json", count: 1 }]);
  assert.deepEqual(c.documents, ["cahier-des-charges.pdf", "menu.xlsx"]);
  const tools = fix(codeConv());
  tools.turns[1].usage = usage({ prompt_tokens: 60000, tool_calls: 5, history: { dropped_turns: 2 } });
  const t = D.contextOf(tools, HEALTH);
  assert.deepEqual([t.used_pct, t.estimated, t.summarised], [31, true, true]); // 60 000 over 6 generations
  const b = D.view(SNAP, D.pageOf(tools, { health: HEALTH, now: NOW })).blocks.find((x) => x.id === "context");
  assert.equal(b.summary, "≈ 31 %");
  assert.equal(b.head, "Environ 31 % de la fenêtre utilisée");
  // the loop's exact figure wins when it is sent
  tools.turns[1].usage.context = { used: 16384, window: 32768 };
  assert.deepEqual([D.contextOf(tools, HEALTH).used_pct, D.contextOf(tools, HEALTH).estimated], [50, false]);
  // a window that is not known is said, never guessed
  const unknown = D.view(SNAP, D.pageOf(fix(codeConv()), { health: {}, now: NOW })).blocks.find((x) => x.id === "context");
  assert.deepEqual([unknown.pct, unknown.summary, unknown.head], [null, "", "Utilisation du contexte non mesurée"]);
  assert.equal(D.contextOf({ turns: [{ role: "user" }] }, HEALTH), null);
  const over = fix(codeConv());
  over.turns[1].usage = usage({ prompt_tokens: 99999 });
  assert.equal(D.contextOf(over, HEALTH).used_pct, 100);
});

test("context: missing counters never imply zero or hide the files read", () => {
  const conv = codeConv();
  const context = (over, lang = "fr") => {
    conv.turns[1].usage = usage({ tokens_kind: "unknown", ...over });
    return D.view(SNAP, D.pageOf(conv, { health: HEALTH, now: NOW, lang })).blocks.find((b) => b.id === "context");
  };
  for (const prompt_tokens of [undefined, null, 0, -1, "invalid"]) {
    const b = context({ prompt_tokens, tool_calls: 4 });
    assert.deepEqual([b.pct, b.estimated, b.summary, b.bar], [null, false, "", ""]);
    assert.match(b.head, /non mesurée/);
    assert.deepEqual([b.reads.length, b.documents.length], [2, 2]);
  }
  assert.equal(context({ prompt_tokens: 0, context: { used: 0, window: 32768 } }).pct, null);
  assert.equal(context({ prompt_tokens: 1, tool_calls: 5 }).summary, "< 1 %");
  assert.equal(context({ context: { used: 10, window: 32768 } }, "en").summary, "< 1%");
});

test("Session identifies the selected presentation, including fallback when the latest bytes are lost", () => {
  const first = {name:"tour.pptx", preview:{title:"Tour"}, data:"first"};
  const last = {...first, name:"tour-2.pptx", data:"last"};
  const turn = {role:"assistant", id:"a", status:"done", files:[first,last]};
  const row = () => D.view(null, D.pageOf({turns:[turn]})).blocks.find(b => b.id === "outputs").rows[0];
  assert.match(row().meta, /^v2\/2\b/);
  turn.ui = {deckPicks:new WeakMap([[last,first]])};
  assert.equal(row().index, 0);
  assert.equal(row().version, 2);
  assert.match(row().meta, /^v1\/2\b/);
  delete turn.ui;
  last.data = null;
  assert.equal(row().index, 0);
  assert.match(row().meta, /^v1\/2\b/);
});

test("outputs: newest first, five rows then « earlier », a canvas file listed once", () => {
  const conv = fix(codeConv());
  const out = D.outputsOf(conv);
  assert.deepEqual(out.map((o) => [o.type, o.name]), [["canvas", "Mon café"], ["mail", "Ouverture du café"], ["file", "rapport.docx"]]);
  assert.equal(out[0].version, 2);
  conv.turns[1].answer.canvas = { files: ["rapport.docx"] };
  assert.equal(D.outputsOf(conv).length, 2);
  conv.turns[1].files = Array.from({ length: 9 }, (_, i) => ({ name: `f${i}.csv` }));
  const b = D.view(SNAP, D.pageOf(conv, { health: HEALTH, now: NOW })).blocks.find((x) => x.id === "outputs");
  assert.equal(b.rows.length, 5);
  assert.equal(b.earlier.length, 6);
  assert.equal(b.earlierLabel, "Afficher les fichiers précédents (6)");
  assert.equal(b.rows[0].meta, "v2 · il y a 2 min · sur cet appareil");
  assert.equal(b.rows[2].label, "Tableau");
});

test("changes: what is not published first, +N −M with words for a screen reader, a GitHub link only", () => {
  const page = D.pageOf(fix(codeConv({ running: false })), { health: HEALTH, now: NOW });
  const b = D.view(SNAP, page).blocks.find((x) => x.id === "changes");
  assert.deepEqual(b.rows.map((r) => [r.kind, r.title, r.stat?.text]), [["unpublished", "Non publié", "+40 −2"], ["last", "Dernière version", "+12 −1"], ["project", "Depuis le début du projet", "+212 −14"]]);
  assert.equal(b.rows[0].meta, "2 versions · 3 fichiers");
  assert.equal(b.rows[0].stat.said, "40 lignes ajoutées, 2 lignes retirées");
  assert.equal(b.rows[1].meta, "Ajoute la page Menu · il y a 2 min");
  assert.deepEqual([b.published.repo, b.published.word, b.published.url], ["ada/cafe", "en retard sur Bird", "https://github.com/ada/cafe/tree/main"]);
  const evil = D.view({ ...SNAP, changes: { ...SNAP.changes, published: { ...SNAP.changes.published, url: "javascript:alert(1)" } } }, page).blocks.find((x) => x.id === "changes");
  assert.equal(evil.published.url, "");
  const unknown = D.view({ ...SNAP, changes: { ...SNAP.changes, units: [{ kind: "unpublished", versions: null, add: null, del: null, files: null }, SNAP.changes.units[1]] } }, page).blocks.find((x) => x.id === "changes");
  assert.deepEqual([unknown.rows[0].title, unknown.rows[0].stat, unknown.summary], ["Non publié · écart inconnu avec GitHub", null, "+12 −1"]);
  const local = D.view({ ...SNAP, changes: { ...SNAP.changes, published: null, units: SNAP.changes.units.slice(1) } }, page).blocks.find((x) => x.id === "changes");
  assert.equal(local.summary, "+212 −14");
  assert.match(local.local, /non relié à GitHub/);
  assert.ok(!D.view({ environment: SNAP.environment }, page).blocks.some((x) => x.id === "changes"));
});

test("tasks: name, elapsed time, state in words; a task of a turn that ended is stopped", () => {
  const conv = fix(codeConv());
  const [t] = D.tasksOf(conv, NOW);
  assert.deepEqual([t.id, t.name, t.command, t.status, t.ms], ["b3fa91c2e", "npm run dev", "npm run dev", "running", 95_000]);
  assert.ok(D.isRunning(t));
  const b = D.view(SNAP, D.pageOf(conv, { health: HEALTH, now: NOW })).blocks.find((x) => x.id === "tasks");
  assert.deepEqual([b.running[0].word, b.running[0].elapsed, b.running[0].stopLabel], ["en cours", "1 min", "Arrêter la tâche npm run dev"]);
  assert.equal(b.run.text, "Bird travaille · étape 4");
  assert.ok(b.live);
  // the harness's later state wins over the card's
  conv.turns[1].bg = { b3fa91c2e: { status: "done", exit_code: 1, ms: 4200, out: "boom" } };
  const failed = D.view(SNAP, D.pageOf(conv, { health: HEALTH, now: NOW })).blocks.find((x) => x.id === "tasks");
  assert.deepEqual([failed.finished[0].status, failed.finished[0].word, failed.finished[0].elapsed], ["failed", "échec · code 1", "4 s"]);
  conv.turns[1].bg = { b3fa91c2e: { status: "done", exit_code: 0, ms: 61_000 } };
  assert.equal(D.view(SNAP, D.pageOf(conv, { health: HEALTH, now: NOW })).blocks.find((x) => x.id === "tasks").finished[0].word, "terminée · code 0");
  const ended = fix(codeConv({ running: false }));
  const after = D.view(SNAP, D.pageOf(ended, { health: HEALTH, now: NOW })).blocks.find((x) => x.id === "tasks");
  assert.deepEqual([after.running.length, after.finished[0].word, after.summary, after.run], [0, "arrêtée", "1 terminée", null]);
  // a card whose id is not a task's is not a task
  const odd = codeConv();
  odd.turns[1].steps[1].info.widget.bg.id = "b3fa91c2";
  assert.deepEqual(D.tasksOf(odd, NOW), []);
});

test("small formats", () => {
  assert.equal(D.fmtElapsed(42_000, "fr"), "42 s");
  assert.equal(D.fmtElapsed(12 * 60_000, "fr"), "12 min");
  assert.equal(D.fmtElapsed(3_900_000, "en"), "1 h 05 min");
  assert.equal(D.fmtDiff(40, 2), "+40 −2");
  assert.equal(D.fmtAgo(NOW - 30_000, NOW, "fr"), "à l'instant");
  assert.equal(D.fmtAgo(NOW - 3 * 3600_000, NOW, "en"), "3 h ago");
  assert.equal(D.fmtAgo(3, NOW, "fr"), ""); // a rank, not a date
  const long = "src/components/navigation/MenuDuJour.tsx";
  const cut = D.midTruncate(long, 24);
  assert.equal(cut.length, 24);
  assert.ok(cut.includes("…") && cut.endsWith("DuJour.tsx") && cut.startsWith("src/"));
  assert.equal(D.midTruncate("court.txt", 24), "court.txt");
});

test("the project of a conversation: the open artefact's, else the connected repository", () => {
  assert.deepEqual(D.projectOf(fix(codeConv())), { id: PID, name: "Mon café", branch: "main", github: "", head: "c85a0fa" });
  assert.deepEqual(D.projectOf({ repo: { id: PID, name: "site", full: "ada/site", branch: "dev" } }), { id: PID, name: "site", branch: "dev", github: "ada/site", head: "" });
  assert.equal(D.projectOf({ repo: { id: "../etc" } }), null);
  assert.equal(D.projectOf({ canvas: { list: { a: { aid: "a", project: { id: "nope" } } } } }), null);
});

test("a snapshot merges over the one held; « same » keeps the block already here", () => {
  const first = D.mergeSnapshot(null, SNAP);
  assert.deepEqual(D.haveOf(first), { environment: "e1", changes: "c1" });
  const next = D.mergeSnapshot(first, { v: 1, generated_at: "x", environment: { etag: "e1", same: true }, changes: { ...SNAP.changes, etag: "c2", versions: 8 } });
  assert.equal(next.environment, first.environment);
  assert.equal(next.changes.versions, 8);
  // « same » for a block the page does not hold (another conversation) is dropped, never trusted
  assert.equal(D.mergeSnapshot(null, { v: 1, environment: { etag: "e1", same: true } }).environment, undefined);
  // a block the server no longer sends (the project is gone) leaves
  assert.equal(D.mergeSnapshot(first, { v: 1, environment: SNAP.environment }).changes, undefined);
  assert.equal(D.mergeSnapshot(first, null), first);
});

test("French and English say the same things", () => {
  assert.deepEqual(Object.keys(WORDS.fr).sort(), Object.keys(WORDS.en).sort());
  for (const [k, v] of Object.entries(WORDS.fr)) {
    const vars = (s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join();
    assert.equal(vars(v.split(" | ").at(-1)), vars(WORDS.en[k].split(" | ").at(-1)), k);
  }
  assert.equal(tr("fr", "chip.tasks", { n: 1 }), "1 tâche");
  assert.equal(tr("fr", "chip.tasks", { n: 0 }), "0 tâche");
  assert.equal(tr("en", "chip.tasks", { n: 0 }), "0 tasks");
  assert.equal(tr("en", "out.n", { n: 1 }), "1 file");
  assert.equal(tr("de", "b.outputs"), "Livrables");
  const page = D.pageOf(fix(codeConv()), { health: HEALTH, now: NOW, lang: "en", connectors: [{ id: "x", name: "Notion" }] });
  assert.deepEqual(D.view(SNAP, page).blocks.map((b) => b.title), ["Outputs", "Bird activity", "Background tasks", "Environment", "Changes", "Context", "Connectors"]);
});

test("nothing the panel says names a provider, a size or a place", () => {
  const all = JSON.stringify(WORDS).toLowerCase();
  for (const word of ["railway", "vercel", "supabase", "gpu", "us-east", "docker", "cpu"])
    assert.ok(!all.includes(word), word);
  assert.doesNotMatch(all, /\bram\b/); // « paramètres » contains the same letters
});

// ---- the canvas open: the panel never covers the preview (production, 11/12/2026: a 340 px drawer over the canvas)
test("beside an open canvas the panel shares the width or stands over the chat", () => {
  assert.equal(D.panelMode({ phone: true, wide: false, canvas: true, room: 390 }), "sheet");
  assert.equal(D.panelMode({ wide: false, canvas: true, room: 1024 }), "drawer"); // 1024 px: over the chat (CSS data-cv)
  assert.equal(D.panelMode({ wide: true, canvas: false, room: 1160 }), "rail"); // no canvas: the rail, as before
  assert.equal(D.panelMode({ wide: true, canvas: true, room: 1440 }), "rail"); // 1440 px, sidebar folded: three columns
  assert.equal(D.panelMode({ wide: true, canvas: true, room: 1160 }), "drawer"); // 1440 px with the sidebar: no room
  assert.equal(D.panelMode({ wide: true, canvas: true, room: D.SHARE_MIN }), "rail");
  assert.equal(D.SHARE_MIN, 420 + 480 + 320);
});

test("closed by default with the canvas open; a panel that opened by itself steps aside for it", () => {
  const work = { run: true, mode: "rail", canvasOpen: false, already: false, quiet: false };
  assert.equal(D.opensByItself(work), true);
  assert.equal(D.opensByItself({ ...work, canvasOpen: true }), false); // the preview is what the person looks at
  assert.equal(D.opensByItself({ ...work, mode: "drawer" }), false);
  assert.equal(D.opensByItself({ ...work, already: true }), false);
  assert.equal(D.opensByItself({ ...work, quiet: true }), false);
  assert.equal(D.opensByItself({ ...work, run: false }), false);
  assert.equal(D.closesForCanvas({ open: true, byAuto: true, canvasWas: false, canvasNow: true }), true);
  assert.equal(D.closesForCanvas({ open: true, byAuto: false, canvasWas: false, canvasNow: true }), false); // opened by the person: it stays
  assert.equal(D.closesForCanvas({ open: true, byAuto: true, canvasWas: true, canvasNow: true }), false); // already open: nothing new
  assert.equal(D.closesForCanvas({ open: false, byAuto: true, canvasWas: false, canvasNow: true }), false);
});

test("the Workshop policy is scoped to a project, independent of the terminal and never inferred from the VM", () => {
  const page = D.pageOf(codeConv(), { health: HEALTH, now: NOW, lang: "fr" });
  const policy = { mode: "hosts", hosts: ["fr.wikipedia.org", "docs.python.org"], max_hosts: 8 };
  const rows = (patch, local = page) => D.view({ environment: {
    ...SNAP.environment, public_web: policy, kind: "dedicated", ...patch,
  } }, local).blocks.find((b) => b.id === "environment").rows;
  const web = (...args) => rows(...args).find((r) => r.kind === "web");
  assert.equal(web().value, "2 domaines autorisés");
  assert.equal(web({}, { ...page, lang: "en" }).value, "2 allowed domains");
  assert.equal(rows().find((r) => r.label === "Terminal").value, "Sans accès direct au Web");
  assert.equal(web({ public_web: { mode: "off", max_hosts: 8, hosts: [] } }).value, "Désactivé");
  const auto = { public_web: { mode: "auto", max_hosts: 8, hosts: [] } };
  assert.equal(web(auto).value, "Automatique");
  assert.equal(web(auto, { ...page, lang: "en" }).value, "Automatic");
  assert.equal(web({ public_web: { ...policy, mode: "auto" } }), undefined);
  assert.equal(web(auto).terminal, "Sans accès direct au Web");
  const network = { level: "none", registries: ["pypi", "npm", "npm", "other"] };
  assert.equal(web({ network }).terminal, "Téléchargements via npm et PyPI");
  assert.equal(web({ network, ...auto }, { ...page, lang: "en" }).terminal, "Downloads via npm and PyPI");
  assert.equal(web({ network: {registries:["pypi"]} }).terminal, "Téléchargements via PyPI");
  for (const patch of [{ fallback: "atelier_off" }, { state: "unavailable" }, { kind: "shared" }])
    assert.doesNotMatch(web({ network, ...patch }).terminal, /npm|PyPI/);
  assert.equal(web({ state: "unavailable", fallback: "atelier_off" }).value, "2 domaines autorisés");
  assert.match(web({ state: "unavailable", fallback: "atelier_off" }).pending, /prochain lancement/);
  assert.equal(web().pending, "");
  assert.equal(web({ public_web: null }), undefined);
  assert.equal(web({ public_web: { ...policy, hosts: "example.org" } }), undefined);
  assert.equal(web({ public_web: { ...policy, mode: "open" } }), undefined);
  assert.equal(web({ mode: "local" }), undefined);
  assert.equal(web({}, { ...page, project: null }), undefined);
});

test("domain names are exact, normalized and bounded without silently widening a URL", () => {
  assert.deepEqual(D.webHosts(" Example.org, docs.python.org\nexample.ORG  "), { hosts: ["example.org", "docs.python.org"] });
  for (const s of ["*.example.org", "https://example.org", "example.org/path", "example.org:443", "127.0.0.1",
    "[::1]", "0x7f.1", "localhost", "a.internal", "a.home.arpa", "api.example.org.", "a..org", "ex ample.org", "a".repeat(64) + ".org"])
    assert.equal(D.webHosts(s).error, "invalid", s);
  assert.equal(D.webHosts("     ").error, "empty");
  assert.equal(D.webHosts("a.org\nb.org", 1).error, "limit");
});

test("machine availability and the latest agent are distinct facts", () => {
  const conv = codeConv({ running: false });
  const reply = conv.turns.at(-1);
  const environment = { ...SNAP.environment, kind: "dedicated", name: "Atelier" };
  const view = (lang = "fr", over = {}) => D.view({ environment: { ...environment, ...over } }, D.pageOf(conv, { lang })).blocks.find(b=>b.id==="environment");
  const last = (lang) => view(lang).rows.find((r) => /Dernière réponse|Latest reply/.test(r.text))?.text;
  assert.equal(view().summary, "Sandbox privée prête");
  assert.equal(last(), undefined);
  reply.steps = [{ info: { engine: true } }];
  assert.equal(last(), "Dernière réponse · Agent de l’Atelier");
  assert.equal(last("en"), "Latest reply · Workshop agent");
  for (const prop of ["copied", "shared"]) {
    reply[prop] = true;
    assert.equal(last(), undefined);
    delete reply[prop];
  }
  for (const reason of ["confirmation", "untrusted", "unavailable", "studio", "other"]) {
    reply.steps = [{ info: { studio: { project: true, atelier_fallback: reason } } }];
    assert.match(last(), /Agent classique/);
    assert.match(last("en"), /Classic agent/);
    if (reason === "confirmation") assert.match(last(), /confirmation/);
    if (reason === "unavailable") assert.match(last(), /pas pu démarrer/);
    assert.doesNotMatch(last(), /other/);
  }
  for (const [reason, limit, fr, en] of [
    ["cap", 2, /compte atteinte \(2\)/, /Account Workshop limit reached \(2\)/],
    ["cap", 4, /compte atteinte \(4\)/, /Account Workshop limit reached \(4\)/],
    ["fleet", 2, /Tous les Ateliers étaient occupés\./, /All Workshops were busy\./],
    ["cap", "private token", /compte atteinte\./, /Account Workshop limit reached\./],
  ]) {
    reply.steps = [{ info: { studio: { project: true, atelier_fallback: reason, atelier_limit: limit } } }];
    assert.match(last(), fr);
    assert.match(last("en"), en);
    assert.match(last(), /agent classique a pris le relais/);
    assert.match(last("en"), /classic agent took over/);
    assert.doesNotMatch(last() + last("en"), /private|queue|attente/i);
  }
  const bad = view("fr", { state: "unavailable", issue: "no_store" });
  assert.match(bad.rows.find((r) => r.retry).text, /ne peut pas démarrer/);
  conv.turns.push({ role: "assistant", steps: [], status: "done" });
  assert.equal(last(), undefined);
});

test("a running Workshop before the first save never reports a shared machine", () => {
  const conv = { turns: [{ id: "a1", role: "assistant", status: "running", steps: [{ info: { engine: true } }] }] };
  const page = D.pageOf(conv);
  assert.equal(page.run.turn, "a1");
  const block = D.view(SNAP, page).blocks.find(b=>b.id==="environment");
  assert.equal(block.id, "environment");
  assert.doesNotMatch(JSON.stringify(block), /Calcul|partagé/);
  conv.turns[0].status = "done";
  assert.equal(D.view(SNAP, D.pageOf(conv)).show, true);
});

test("a browser check without a project needs a live signal before identifying its machine", () => {
  const page = D.pageOf({turns:[{id:"t",role:"assistant",status:"running",steps:[{tool:"check_page",status:"running"}]}]},
    {health:HEALTH,now:NOW});
  const env = { ...SNAP.environment, mode:"online", project:null };
  const block = () => D.view({environment:env},page).blocks.find(b=>b.id==="environment");
  assert.equal(block().state,"unknown");
  assert.doesNotMatch(JSON.stringify(block()), /partagé|sans réseau/i);
  Object.assign(env, {kind:"dedicated", id:"atelier", name:"Atelier", state:"ready", fallback:null});
  assert.equal(block().summary, "Sandbox privée prête");
  page.execution = "atelier";
  assert.equal(block().state, "ready");
  for (const patch of [{state:"unavailable"}, {fallback:"atelier_off"}, {mode:"local"}]) {
    const environment = {...env, ...patch};
    assert.equal(D.view({environment},page).blocks.find(b=>b.id==="environment").state,"unknown");
  }
  Object.assign(page,{vm:"ready",vmLabel:"Sandbox privée active",signal:{packages:true,webMode:"off"}});
  assert.equal(block().summary,"Sandbox privée active");
  Object.assign(page,{vm:"fallback",vmLabel:"Sandbox publique active"});
  assert.equal(block().summary,"Sandbox publique active");
});

test("a Loire website research step has no VM claim and can lead to project settings", () => {
  const turn = {role:"assistant", status:"running", workStep:{n:11}, steps:[{tool:"lookup_entity",status:"done"}]};
  const account = {mode:"online", kind:"shared", state:"ready", can_configure_project:true};
  const block = (patch = {}, other = {}) => D.view({environment:{...account,...patch}},
    {...D.pageOf({turns:[turn]}),...other}).blocks.find(b=>b.id==="environment");
  assert.equal(block().summary, "À la demande");
  assert.doesNotMatch(JSON.stringify(block()), /partagé|actif|inconnu/i);
  assert.equal(block().rows.at(-1).kind, "setup");
  for (const patch of [{can_configure_project:false},{can_configure_project:"true"},{mode:"local"}])
    assert.ok(!block(patch).rows.some(r=>r.setup));
  const pending = {kind:"dedicated",state:"unavailable"};
  assert.equal(block({...pending,issue:"idle"}).tone, "idle");
  assert.equal(block({...pending,issue:"starting"},{lang:"en"}).summary, "Starting");
  const full = block({...pending,issue:"cap"});
  assert.match(full.rows[0].text, /Limite/);
  assert.equal(full.tone, "warn");
  assert.equal(full.rows.at(-1).kind, "setup");
  const project = block({...pending,issue:"idle",package_access:false},{project:{id:PID,name:"Loire"}});
  assert.ok(project.rows.some(r=>r.kind==="web"));
  assert.ok(!project.rows.some(r=>r.setup));
  const live = block({}, {vm:"ready",vmLabel:"Sandbox privée active"});
  assert.equal(live.summary, "Sandbox privée active");
  assert.equal(live.rows.at(-1).kind, "setup");
});

test("a streamed index.html is still a draft before the first VM or project event", () => {
  const conv = {
    canvas:{active:"v1",list:{v1:{aid:"v1",kind:"code",versions:[],
      draft:{kind:"code",code:{files:[{name:"index.html",text:"<main>\n".repeat(127)}]}}}}},
    turns:[{role:"assistant",id:"castle",status:"running",canvasLive:{phase:"stream",aid:"v1"},
      steps:[{tool:"search"},{tool:"read_page"},{tool:"create_in_canvas"}]}]
  };
  const env = {mode:"online",kind:"shared",state:"ready",can_configure_project:true};
  const page = D.pageOf(conv);
  assert.equal(page.run.turn, "castle");
  const view = D.view({environment:env},page);
  const block = view.blocks.find(b=>b.id==="environment");
  assert.match(block.rows[0].text,/rédige le code/);
  assert.doesNotMatch(JSON.stringify(block), /partagé|prête|inconnu/i);
  assert.ok(block.rows.some(r=>r.setup));
  conv.turns[0].steps.push({tool:"check_page",status:"running"});
  const checking = D.view({environment:env},D.pageOf(conv)).blocks.find(b=>b.id==="environment");
  assert.equal(checking.summary,"En attente de confirmation");
});

test("Session separates the latest command from available and active sandboxes in both languages", () => {
  for (const [lang, vm, shared, unknown] of [
    ["fr", "Sandbox privée", "Sandbox publique", "Sandbox non confirmée"],
    ["en", "Private sandbox", "Public sandbox", "Sandbox unconfirmed"],
  ]) {
    const conv = codeConv({ running: false });
    const turn = conv.turns.at(-1), step = turn.steps[1];
    const block = (patch, signal) => D.view({ environment: { ...SNAP.environment, ...patch } },
      { ...D.pageOf(conv, { lang }), ...signal }).blocks.find(b => b.id === "environment");
    const command = b => b.rows.find(r => r.icon === "terminal" && r.kind === "note")?.text;
    assert.ok(block().summary.startsWith(shared));
    assert.ok(command(block()).endsWith(unknown));
    const machine = { kind:"dedicated", network:{} };
    assert.ok(block(machine).summary.startsWith(vm));
    assert.ok(block(machine).rows.some(r => r.value === tr(lang, "env.net.unconfirmed")));
    assert.ok(block(machine).rows.some(r => /\(VM\)/.test(r.text)));
    assert.ok(block().rows.some(r => /exécution isolée|isolated execution/.test(r.text)));
    step.info.widget.runner_kind = "private";
    assert.ok(command(block()).endsWith(vm));
    step.info.widget.runner_kind = "shared";
    assert.ok(command(block(machine)).endsWith(shared));
    const live = block({}, {vm:"ready", vmLabel:vm, signal:{packages:false}});
    assert.equal(live.summary, vm);
    assert.ok(command(live).endsWith(shared));
    step.info.widget.runner_kind = "mystery";
    assert.ok(command(block()).endsWith(unknown));
    for (const key of ["shared", "copied"]) {
      turn[key] = true;
      assert.equal(command(block()), undefined);
      delete turn[key];
    }
    assert.ok(!block({ mode:"local" }).summary.includes(shared));
    assert.ok(!block({ ...machine, fallback:"atelier_off" }).summary.includes(vm));
    assert.equal(tr(lang, "web.manage"), lang === "fr" ? "Paramètres de la sandbox" : "Sandbox settings");
    assert.match(tr(lang, "env.choose.note"), /proje.*API.*GitHub/);
  }
});

test("« Paramètres de la sandbox » always has somewhere to go: the project's VM, the account's VM, or a wait", () => {
  const PROJECT = { id: PID, name: "Loire", branch: "main" };
  const run = { role: "assistant", id: "t1", status: "done", steps: [{ tool: "run_python", status: "done", info: { runner: true } }] };
  const target = (env, state, project = null) => {
    const page = { ...D.pageOf({ turns: [run] }), project };
    return D.settingsTarget(D.view(env ? { environment: env } : null, page), state, !!project);
  };
  // A chat without a project, on the private VM: the account's settings (Réglages › Sandbox), never the Git menu.
  const vm = { kind: "dedicated", mode: "online", state: "unavailable", issue: "idle", can_configure_project: true };
  const chat = target(vm, "ok");
  assert.equal(chat.kind, "account");
  assert.equal(chat.row.setup, true);
  // A project whose policy is known: its own controls, with the terminal's network line for the dialog.
  const project = { ...vm, state: "ready", network: { level: "none", declared: "none" }, public_web: { mode: "ask", hosts: [], max_hosts: 8 }, package_access: true };
  const own = target(project, "ok", PROJECT);
  assert.equal(own.kind, "project");
  assert.equal(own.row.kind, "web");
  assert.ok(own.row.terminal);
  // Clicked while the snapshot is (re)loading: the dialog waits; a failure is said, not swallowed.
  for (const state of ["idle", "loading"]) assert.equal(target(null, state, PROJECT).kind, "wait");
  assert.equal(target(null, "error", PROJECT).kind, "error");
  // A refresh in flight does not hide a policy already known, and a chat never waits for the snapshot.
  assert.equal(target(project, "loading", PROJECT).kind, "project");
  for (const state of ["idle", "loading", "error"]) assert.equal(target(null, state).kind, "account");
  // A project the snapshot gives no policy for (no private VM behind it): the account's page says what to do.
  assert.equal(target({ kind: "shared", mode: "online", state: "ready" }, "ok", PROJECT).kind, "account");
});
