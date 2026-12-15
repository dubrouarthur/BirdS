// The conversation's modules come after the first screen (app.js: T, V, AG, PL, RS, FU are null until then).
// app.js reaches them only through those handles: a bare call to one of their exports is a ReferenceError at run
// time (syncConvFootprint called totals(convUsages(conv)) after the lazy-modules merge: « totals is not defined »).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const dir = new URL("../../birds/web/static/", import.meta.url);
const read = (f) => readFileSync(new URL(f, dir), "utf8");
const code = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/.*$/gm, "$1");

const LATE = ["turns.js", "views.js", "agents.js", "plan.js", "research.js", "followups.js"];

test("app.js never calls a late module's export by its bare name", () => {
  const app = code(read("app.js"));
  const bad = [];
  for (const mod of LATE) {
    const names = [...read(mod).matchAll(/^export (?:async )?(?:function\*? |const |let |class )(\w+)/gm)].map((m) => m[1]);
    for (const n of names) {
      // app.js's own function, binding or static import of that name is fine
      const own = new RegExp(`function\\*? ${n}\\(|(?:const|let|var) ${n}\\b|import \\{[^}]*\\b${n}\\b[^}]*\\} from`);
      if (own.test(app)) continue;
      if (new RegExp(`(?<![\\w.$'"\`])${n}\\(`).test(app)) bad.push(`${mod}:${n}`);
    }
  }
  assert.deepEqual(bad, []);
});

test("a page opened from its address (#reglages, reload) leaves no stale layer state on the chat entry under it", () => {
  // the reload keeps the entry's old {birdLayer: "view", depth: 1}; Back onto it then read as a Forward (conversation.js
  // bindLayers) and the page stayed open (lot3.spec « Back: the chat, no address left »)
  const app = read("app.js");
  const open = app.slice(app.indexOf("function openFromHash("), app.indexOf("cx.onForward("));
  assert.match(open, /setHash\("", null\)/);
  assert.match(app, /function setHash\(hash, st = history\.state\) \{\s*try \{\s*history\.replaceState\(\s*st,/);
});

test("the Studio library's idle load waits for the first health (Bird local's own page: the pairing header)", () => {
  // before the health, onLocalOrigin() is false, the request left without x-bird-pair and Bird local answered 401
  const pick = read("studio-pick.js");
  const init = pick.slice(pick.indexOf("export function initStudioPick("));
  assert.match(init, /later\(\(\) => pick\.hooks\.ready\(\)\.then\(\(\) => L\.load\(\)\)/);
  const app = read("app.js");
  assert.match(app, /ready: \(\) => healthSeen/);
  const boot = app.slice(app.indexOf("async function init()"));
  const ready = boot.indexOf("healthSeenDone();");
  const loaded = boot.indexOf("await loadHealth();");
  const account = boot.indexOf("if (state.health?.accounts) await loadAccount();");
  assert.ok(loaded >= 0 && loaded < account && account < ready,
    "Studio waits for the first health and, for accounts, the session restore");
});
