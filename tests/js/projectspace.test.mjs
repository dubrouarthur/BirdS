// Unit tests of the « Espace de projets plein » card (projectspace.js, birds/web/project_space.py): strings in both
// languages, the store's numbers as the page writes them (fmtInt, fmtBytes), which meter is full, the bars' lengths as
// CSSOM custom properties (no style attribute: strict CSP), each bar said in words for a screen reader, the button
// « Gérer mes dépôts Bird » on online Bird with the account read at the click (a reload draws the card before the
// account answers) and the note after a deletion, which promises a relaunch only when the card's numbers allow one.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { STRINGS } = await import("../../birds/web/static/i18n.js");
const ps = await import("../../birds/web/static/projectspace.js");
const sp = (x) => (typeof x === "string" ? x.replace(/[\u202f\u00a0]/g, " ") : x);

// the card as birds/web/project_space.py card() builds it
const CARD = { type: "projectspace", v: 1, lang: "fr", projects: 500, max_projects: 500, bytes: 12_400_000,
  max_bytes: 200_000_000, full: "projects" };
const BYTES = { ...CARD, projects: 37, bytes: 198_500_000, full: "bytes" };
const ONLINE = { canManageRepos: () => true, manageRepos: async () => {} };

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const keys = (lang) => Object.keys(STRINGS[lang]).filter((k) => k.startsWith("ps."));
  assert.deepEqual(keys("fr").sort(), keys("en").sort());
  assert.ok(keys("fr").length >= 16);
  for (const k of keys("fr")) {
    assert.ok(STRINGS.fr[k] && STRINGS.en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(STRINGS.fr[k]), vars(STRINGS.en[k]), k);
  }
  // the button says what the repository picker and the session panel say (repo-picker.js, cloud-center.js)
  assert.equal(STRINGS.fr["ps.manage"], "Gérer mes dépôts Bird");
  assert.equal(STRINGS.en["ps.manage"], "Manage Bird repositories");
});

test("the numbers as the page writes them, the full meter named in words", () => {
  state.prefs.lang = "fr";
  const v = ps.projectSpaceView(CARD, ONLINE);
  assert.equal(v.title, "Espace de projets plein");
  assert.deepEqual(v.rows.map((r) => [r.kind, sp(r.value), r.pct, r.full]), [
    ["projects", "500 / 500", 100, true],
    ["bytes", "12,4 Mo / 200 Mo", 6.2, false],
  ]);
  assert.equal(sp(v.rows[0].sr), "Projets : 500 sur 500, limite atteinte.");
  assert.equal(sp(v.rows[1].sr), "Stockage : 12,4 Mo utilisés sur 200 Mo.");
  assert.equal(v.manage, true);
  const b = ps.projectSpaceView(BYTES, ONLINE);
  assert.deepEqual(b.rows.map((r) => r.full), [false, true]);
  assert.equal(sp(b.rows[1].sr), "Stockage : 198,5 Mo utilisés sur 200 Mo, plus de place pour un nouveau projet.");
  state.prefs.lang = "en";
  const e = ps.projectSpaceView({ ...CARD, projects: 1200, max_projects: 1200 }, ONLINE);
  assert.equal(e.title, "Project space full");
  assert.equal(e.rows[0].value, "1,200 / 1,200");
  assert.equal(e.rows[0].sr, "Projects: 1,200 of 1,200, limit reached.");
  assert.equal(e.rows[1].sr, "Storage: 12.4 MB of 200 MB used.");
  state.prefs.lang = "fr";
});

test("a bar is never empty when something is used, never past full, full at a zero ceiling", () => {
  const rows = (w) => ps.projectSpaceView({ ...CARD, ...w }).rows;
  assert.equal(rows({ bytes: 1000 })[1].pct, 2); // 0.0005 % used: a sliver stays visible
  assert.equal(rows({ bytes: 0 })[1].pct, 0);
  assert.equal(rows({ bytes: 300_000_000 })[1].pct, 100);
  assert.equal(rows({ projects: 0, max_projects: 0 })[0].pct, 100);
  // no « full » sent: the count decides, then the bytes
  assert.equal(ps.projectSpaceView({ ...CARD, full: undefined }).rows[0].full, true);
  assert.equal(ps.projectSpaceView({ ...BYTES, full: "x" }).rows[1].full, true);
});

test("the card: two meters, bars as custom properties, said in words, no style attribute", () => {
  state.prefs.lang = "fr";
  const el = ps.renderProjectSpace(CARD, ONLINE);
  assert.ok(el.className.includes("widget") && el.className.includes("mod-projectspace"));
  assert.equal(el.tagName, "SECTION");
  assert.equal(el.getAttribute("aria-label"), "Espace de projets plein");
  assert.equal(el.querySelector("h3").textContent, "Espace de projets plein");
  const meters = el.querySelectorAll(".ps-meter");
  assert.deepEqual(meters.map((m) => m.getAttribute("data-kind")), ["projects", "bytes"]);
  assert.ok(meters[0].classList.contains("is-full") && !meters[1].classList.contains("is-full"));
  assert.deepEqual(el.querySelectorAll(".ps-fill").map((f) => f.style.props["--ps-fill"]), ["100%", "6.2%"]);
  for (const cls of [".ps-bar", ".ps-row"])
    for (const n of el.querySelectorAll(cls)) assert.equal(n.getAttribute("aria-hidden"), "true", cls);
  assert.deepEqual(el.querySelectorAll(".sr-only").map((n) => sp(n.textContent)),
    ["Projets : 500 sur 500, limite atteinte.", "Stockage : 12,4 Mo utilisés sur 200 Mo."]);
  assert.equal(el.querySelector("ul").children.length, 2); // a list: « 2 items » for a screen reader
  assert.match(el.querySelector(".widget-source").textContent, /lus au moment de la demande/);
  for (const n of el._all()) assert.equal(n.getAttribute?.("style") ?? null, null); // strict CSP
  assert.equal(el.querySelectorAll("a").length, 0); // nothing to fetch, no address: the browser asks no one
});

test("« Gérer mes dépôts Bird »: a real button for a signed-in account online, the place named otherwise", async () => {
  state.prefs.lang = "fr";
  const calls = [];
  const el = ps.renderProjectSpace({ ...CARD, need: 2_000_000 },
    { canManageRepos: () => true, manageRepos: async (extra) => calls.push(extra) });
  const btn = el.querySelector("button");
  assert.equal(btn.getAttribute("type"), "button");
  assert.equal(btn.getAttribute("data-act"), "ps-manage");
  assert.equal(btn.getAttribute("aria-haspopup"), "dialog");
  assert.ok(btn.className.includes("btn-primary"));
  assert.equal(btn.textContent, "Gérer mes dépôts Bird");
  assert.equal(el.querySelector(".ps-elsewhere"), null);
  btn.click();
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(calls.length, 1);
  assert.deepEqual(Object.keys(calls[0]), ["freed"]); // repo-manager.js: each deletion the server confirmed
  // the manager deleted projects: said once, politely, in the card (role status), from the card's own numbers
  const note = el.querySelector(".ps-note");
  assert.equal(note.getAttribute("role"), "status");
  assert.equal(note.textContent, "");
  calls[0].freed(735);
  assert.equal(sp(note.textContent), "1 projet supprimé : vous pouvez relancer la demande.");
  calls[0].freed(undefined); // a legacy repository without a size: counted, its bytes unknown
  assert.equal(sp(note.textContent), "2 projets supprimés : vous pouvez relancer la demande.");
  // a visitor, another mode, a shared page: no button, the place said in words
  for (const hooks of [{}, { canManageRepos: () => false, manageRepos: async () => {} },
    { reposHere: () => false, canManageRepos: () => false, manageRepos: async () => {} },
    { reposHere: () => true, canManageRepos: () => true },
    { reposHere: () => { throw Error("no state"); }, manageRepos: async () => {} },
    { canManageRepos: () => { throw Error("no account module"); }, manageRepos: async () => {} }]) {
    const quiet = ps.renderProjectSpace(CARD, hooks);
    assert.equal(quiet.querySelector("button"), null);
    assert.match(sp(quiet.querySelector(".ps-elsewhere").textContent), /« Gérer mes dépôts Bird »/);
  }
});

test("a reload draws the card before the account answers: the button is there, the account read at the click",
  async () => {
    state.prefs.lang = "fr";
    const tick = () => new Promise((r) => setTimeout(r, 0));
    // online Bird, /api/auth/me not answered yet (app.js: the conversation is drawn first)
    let signedIn = false;
    let known = () => {};
    const calls = [], panels = [], waits = [];
    const hooks = { reposHere: () => true, canManageRepos: () => signedIn,
      accountReady: () => { waits.push(1); return new Promise((r) => { known = r; }); },
      manageRepos: async (extra) => calls.push(extra), signIn: () => panels.push(1) };
    const el = ps.renderProjectSpace({ ...CARD, need: 2_000_000 }, hooks);
    assert.equal(el.querySelector(".ps-elsewhere"), null);
    const btn = el.querySelector("button");
    assert.equal(btn.textContent, "Gérer mes dépôts Bird");
    btn.click();
    assert.equal(btn.getAttribute("aria-busy"), "true"); // waits for the account, said to a screen reader
    btn.click(); // a second click while waiting: nothing more
    assert.deepEqual([waits.length, calls.length, panels.length], [1, 0, 0]);
    signedIn = true; // the account answered: signed in
    known();
    await tick();
    assert.deepEqual([calls.length, panels.length], [1, 0]);
    assert.equal(typeof calls[0].freed, "function");
    assert.equal(btn.getAttribute("aria-busy"), null);
    // signed in now: the manager opens at once, nothing awaited
    btn.click();
    await tick();
    assert.deepEqual([waits.length, calls.length], [1, 2]);
    // signed out since (another tab): the account panel, never the manager of nobody's projects
    signedIn = false;
    btn.click();
    known();
    await tick();
    assert.deepEqual([waits.length, calls.length, panels.length], [2, 2, 1]);
    assert.equal(el.querySelector(".ps-note").textContent, "");
    // no account panel to open (an older page's hooks): the place said in words, at the click
    const bare = ps.renderProjectSpace(CARD, { reposHere: () => true, canManageRepos: () => false,
      manageRepos: async () => calls.push("never") });
    bare.querySelector("button").click();
    await tick();
    assert.match(sp(bare.querySelector(".ps-note").textContent), /depuis votre compte Bird en ligne/);
    assert.equal(calls.length, 2);
  });

test("after a deletion the note promises a relaunch only when the numbers allow one", () => {
  state.prefs.lang = "fr";
  const need = 2_000_000; // project_space.py reserve(): a first version's room
  const note = (w, removed, freed) => sp(ps.freedNote(w, removed, freed));
  assert.equal(ps.freedNote({ ...CARD, need }, 0, 0), "");
  // full by the count: one deletion makes room
  assert.equal(note({ ...CARD, need }, 1, 735), "1 projet supprimé : vous pouvez relancer la demande.");
  assert.deepEqual(ps.stillMissing({ ...CARD, need }, 1, 735), { projects: 0, bytes: 0 });
  // more projects than the limit (the limit was lowered): what is still missing, counted
  assert.equal(note({ ...CARD, projects: 502, need }, 1, 735),
    "1 projet supprimé : supprimez-en encore 2 pour un nouveau projet.");
  // full by its bytes (198,5 Mo of 200 Mo, 2 Mo needed): a small project frees too little, said rounded up
  const heavy = { ...BYTES, need };
  assert.deepEqual(ps.stillMissing(heavy, 1, 735), { projects: 0, bytes: 499_265 });
  assert.equal(note(heavy, 1, 735), "1 projet supprimé : libérez encore 500 ko pour un nouveau projet.");
  assert.equal(note(heavy, 2, 1_200), "2 projets supprimés : libérez encore 499 ko pour un nouveau projet.");
  assert.equal(note(heavy, 1, 500_000), "1 projet supprimé : vous pouvez relancer la demande.");
  // a first version the store refused, larger than the reserve: its own size is the need
  assert.equal(note({ ...BYTES, need: 12_300_000 }, 3, 8_000_000),
    "3 projets supprimés : libérez encore 2,8 Mo pour un nouveau projet.");
  // no need on the card (an older card, a race): the deletion said, nothing promised
  for (const w of [CARD, BYTES, { ...CARD, need: -1 }, { ...CARD, need: "2" }, { ...BYTES, need: 250_000_000 }]) {
    assert.equal(ps.stillMissing(w, 1, 735), null);
    assert.equal(note(w, 1, 735), "1 projet supprimé.");
  }
  assert.equal(note(BYTES, 2, 0), "2 projets supprimés.");
  state.prefs.lang = "en";
  assert.equal(ps.freedNote({ ...CARD, need }, 1, 735), "1 project deleted: you can send the request again.");
  assert.equal(ps.freedNote(heavy, 1, 735), "1 project deleted: free up 500 kB more for a new project.");
  assert.equal(ps.freedNote({ ...CARD, projects: 1_502, max_projects: 1_500, need }, 2, 0),
    "2 projects deleted: delete 1 more for a new project.");
  assert.equal(ps.freedNote(BYTES, 1, 0), "1 project deleted.");
  state.prefs.lang = "fr";
});

test("a failing manager never breaks the card, a second click waits for the first", async () => {
  let n = 0;
  let release;
  const el = ps.renderProjectSpace(CARD, { canManageRepos: () => true,
    manageRepos: () => { n += 1; return new Promise((_, reject) => { release = reject; }); } });
  const btn = el.querySelector("button");
  btn.click();
  btn.click();
  assert.equal(n, 1);
  release(Error("offline"));
  await new Promise((r) => setTimeout(r, 0));
  btn.click();
  assert.equal(n, 2);
});

test("broken numbers: no card, no text (never a made-up figure)", () => {
  for (const w of [{}, { ...CARD, projects: -1 }, { ...CARD, bytes: "12" }, { ...CARD, max_bytes: 1.5 },
    { ...CARD, max_projects: null }, { ...CARD, projects: Number.MAX_VALUE }]) {
    assert.equal(ps.renderProjectSpace(w, ONLINE), null);
    assert.equal(ps.projectSpaceText(w), "");
  }
});

test("plain text (copy, export) in both languages", () => {
  state.prefs.lang = "fr";
  assert.equal(sp(ps.projectSpaceText(BYTES)), [
    "Espace de projets plein",
    "Projets : 37 sur 500.",
    "Stockage : 198,5 Mo utilisés sur 200 Mo, plus de place pour un nouveau projet.",
    "Chiffres de votre espace de projets Bird, lus au moment de la demande.",
  ].join("\n"));
  state.prefs.lang = "en";
  assert.match(ps.projectSpaceText(CARD), /^Project space full\nProjects: 500 of 500, limit reached\.\n/);
  state.prefs.lang = "fr";
});

test("« Relancer la demande »: the card's own ask, offered under the very request it answers, once", async () => {
  const widgets = await import("../../birds/web/static/widgets.js");
  const { mods } = await import("../../birds/web/static/lazy.js");
  const { chipItems, renderChips } = await import("../../birds/web/static/followups.js");
  mods.widgets = widgets; // the cards' module, as lazy.js loads it before any card is drawn
  state.prefs.lang = "fr";
  const ask = "Crée un site pour ma boulangerie à Nantes";
  const chip = { label: "Relancer la demande", prompt: ask };
  const w = { ...CARD, asks: [chip] };
  // the card's ask (it can be asked again) and the turn's suggestion (every client): one chip in the page
  const items = chipItems({ widgets: [w], suggestions: [chip] }, ask, [ask]);
  assert.deepEqual(items.map((c) => [c.label, c.prompt]), [["Relancer la demande", ask]]);
  // without it, the page drops a chip that sends the very request it answers (followups.js): why the card carries it
  assert.deepEqual(chipItems({ widgets: [CARD], suggestions: [chip] }, ask), []);
  assert.deepEqual(widgets.widgetAsks({ ...CARD, asks: [chip, { label: "Autre", prompt: "Autre chose" }] }).length, 1);
  assert.deepEqual(widgets.widgetAsks({ ...CARD, asks: [{ label: 3, prompt: ask }, "x".repeat(0)] }), []);
  const parent = state.conv;
  const turn = { role: "assistant", status: "done",
    answer: { content: "Votre espace de projets est plein (500 projets sur 500).", widgets: [w], suggestions: [chip] } };
  state.conv = { turns: [{ role: "user", content: ask }, turn] };
  try {
    const sent = [];
    const buttons = renderChips(turn, (p) => sent.push(p)).querySelectorAll(".mchip");
    assert.equal(buttons.length, 1);
    assert.match(buttons[0].textContent, /Relancer la demande/);
    buttons[0].click();
    assert.deepEqual(sent, [ask]);
  } finally {
    state.conv = parent;
  }
});

test("the card is a harness module, its sheet loads with the other cards', it asks no third party", () => {
  const read = (name) => readFileSync(new URL(`../../birds/web/static/${name}`, import.meta.url), "utf8");
  const modules = read("modules.js");
  assert.match(modules, /projectspace: \(w\) => renderProjectSpace\(w, hooks\)/);
  assert.match(modules, /w\.type === "projectspace"\) return projectSpaceText/);
  assert.match(read("lazy.js"), /sheet\("projectspace\.css"\)/);
  const app = read("app.js");
  assert.match(app, /reposHere: \(\) => activeMode\(\) === "server" && \(!state\.health \|\| !!state\.health\.accounts/);
  assert.match(app, /canManageRepos: \(\) => activeMode\(\) === "server" && !!accountEmail\(\)/);
  assert.match(app, /accountReady: \(\) => Promise\.race\(\[healthSeen, /); // the account known, or 8 s at most
  assert.match(app, /signIn: \(\) => openAccountPanel\(\)/);
  // the manager tells the card each deletion the server confirmed, a failing card never undoing it
  assert.match(read("repo-manager.js"), /try\{freed\?\.\(r\.bytes\);\}catch\{\}/);
  const src = read("projectspace.js");
  assert.doesNotMatch(src, /fetch\(|https?:\/\/|innerHTML|setAttribute\("style"/);
  assert.doesNotMatch(read("projectspace.css"), /url\(|@import/);
});
