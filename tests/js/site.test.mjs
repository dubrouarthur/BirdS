// The corporate site's script (site/assets/site.js, a classic script): the theme shared with the app (same origin,
// « bird.prefs ».theme), and the webinar block that folds away when sign-ups are closed (the site never announces
// the opening date: the owner's rule, tests/test_launch.py). Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SRC = readFileSync(new URL("../../site/assets/site.js", import.meta.url), "utf8");

function store(init = {}) {
  const m = new Map(Object.entries(init));
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    dump: () => Object.fromEntries(m),
  };
}

function el(attrs = {}) {
  return {
    attrs: { ...attrs },
    hidden: false,
    textContent: "",
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }, // prettier-ignore
    setAttribute(k, v) { this.attrs[k] = String(v); }, // prettier-ignore
    removeAttribute(k) { delete this.attrs[k]; }, // prettier-ignore
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    addEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    closest: () => null,
  };
}

/** Runs site.js against a tiny DOM: `dom` maps selectors to elements, `api` maps fetched paths to JSON (or throws). */
function run({ storage = store(), lang = "fr", dom = {}, api = {} } = {}) {
  const root = el({ lang });
  const doc = {
    documentElement: root,
    readyState: "complete",
    querySelector: (s) => (dom[s] || [])[0] || null,
    querySelectorAll: (s) => dom[s] || [],
    getElementById: () => null,
    addEventListener() {},
  };
  root.getAttribute = function (k) {
    return k === "lang" ? lang : k in this.attrs ? this.attrs[k] : null;
  };
  Object.defineProperty(doc.documentElement, "lang", { get: () => lang });
  const win = {
    BIRD_CONFIG: { TRY_URL: "#essayer", CONTACT_EMAIL: "" },
    addEventListener() {},
    matchMedia: () => ({ matches: false }),
    scrollY: 0,
    innerHeight: 800,
    fetch: (path) =>
      path in api
        ? Promise.resolve({ ok: true, json: () => Promise.resolve(api[path]) })
        : Promise.reject(new Error("offline")),
    Promise,
  };
  const ctx = { window: win, document: doc, localStorage: storage, Intl, Date, JSON, Number, Promise, Array, Object,
    String, Math, setTimeout, clearTimeout, fetch: win.fetch, matchMedia: win.matchMedia }; // prettier-ignore
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  return { root, site: win.BirdSite, storage };
}

test("the site opens in the theme chosen in the app (bird.prefs), like the app itself", () => {
  const dark = run({ storage: store({ "bird.prefs": JSON.stringify({ theme: "dark", lang: "fr" }) }) });
  assert.equal(dark.root.attrs["data-theme"], "dark");
  // « system » in the app: the site follows the system, even over an older choice made on the site
  const sys = run({ storage: store({ "bird.prefs": '{"theme":"system"}', "bird-theme": "dark" }) });
  assert.equal(sys.root.attrs["data-theme"], undefined);
  // no app preference yet: the site's own earlier choice is kept
  const own = run({ storage: store({ "bird-theme": "light" }) });
  assert.equal(own.root.attrs["data-theme"], "light");
  // unreadable prefs never break the page
  const bad = run({ storage: store({ "bird.prefs": "{oops", "bird-theme": "dark" }) });
  assert.equal(bad.root.attrs["data-theme"], "dark");
  assert.equal(run().root.attrs["data-theme"], undefined);
});

test("the site's theme button writes the choice for the app too, keeping the app's other settings", () => {
  const s = store({ "bird.prefs": JSON.stringify({ theme: "system", lang: "en", thinkingV: 2 }) });
  const { site } = run({ storage: s });
  site.saveTheme(s, "dark");
  assert.deepEqual(JSON.parse(s.dump()["bird.prefs"]), { theme: "dark", lang: "en", thinkingV: 2 });
  assert.equal(s.dump()["bird-theme"], "dark");
  assert.equal(site.savedTheme(s), "dark");
  const fresh = store({ "bird.prefs": "[1]" });
  site.saveTheme(fresh, "light");
  assert.deepEqual(JSON.parse(fresh.dump()["bird.prefs"]), { theme: "light" });
});

function webinarDom() {
  const section = el({ "data-webinar": "" });
  const form = el();
  form.querySelector = (s) => (s === ".wf-status" || s === "button[type=submit]" ? el() : null);
  form.closest = () => section;
  const link = el({ href: "#webinaire" });
  return {
    parts: { section, link },
    dom: { "[data-webinar-form]": [form], 'a[href="#webinaire"]': [link] },
  };
}

const tick = () => new Promise((r) => setTimeout(r, 20));

test("sign-ups closed: the webinar block and every link to it disappear, no « very soon » dead end", async () => {
  const { parts, dom } = webinarDom();
  run({ dom, api: { "/api/webinar": { open: false } } });
  await tick();
  assert.equal(parts.section.hidden, true);
  assert.equal(parts.link.hidden, true);
});

test("site alone (no API reachable): the webinar folds away calmly", async () => {
  const { parts, dom } = webinarDom();
  run({ lang: "en", dom, api: {} });
  await tick();
  assert.equal(parts.section.hidden, true);
  assert.equal(parts.link.hidden, true);
});

test("sign-ups open: the form stays as it is", async () => {
  const { parts, dom } = webinarDom();
  run({ dom, api: { "/api/webinar": { open: true } } });
  await tick();
  assert.equal(parts.section.hidden, false);
  assert.equal(parts.link.hidden, false);
});
