// The corporate site's script (site/assets/site.js, a classic script): the theme shared with the app (same origin,
// « bird.prefs ».theme), and the contact form. Run with node --test tests/js/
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
function run({ storage = store(), lang = "fr", dom = {}, api = {}, send } = {}) {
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
    fetch: (path, options) =>
      options?.method === "POST" ? send(path, options) : path in api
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

function contactForm(lang = "fr", answer = { open: true }, send) {
  const section = el(), link = el(), form = el(), fieldset = el(), status = el();
  section.hidden = link.hidden = form.hidden = true;
  const events = {};
  const elements = {};
  for (const id of ["message", "email", "name", "website"]) elements[id] = { ...el(), value: "", focus() {} };
  form.elements = elements;
  form.reset = () => Object.values(elements).forEach((input) => (input.value = ""));
  form.addEventListener = (name, fn) => (events[name] = fn);
  form.querySelector = (s) => (s === ".wf-status" ? status : s === "fieldset" ? fieldset : el());
  const dom = { "[data-message-form]": [form], "[data-contact-only], [data-reply-hint]": [section, link] };
  run({ lang, dom, api: answer ? { "/api/contact": answer } : {}, send });
  return { section, link, form, fieldset, status, ...elements, submit: () => events.submit({ preventDefault() {} }) };
}

const tick = () => new Promise((resolve) => setImmediate(resolve));

test("an offline or closed contact endpoint never exposes a dead link", async () => {
  for (const data of [null, { open: false }, { open: "false" }]) {
    const { form, section, link } = contactForm("fr", data);
    await tick();
    assert.ok(form.hidden && section.hidden && link.hidden);
  }
});

test("contact requires only a message and sends precisely the expected fields, without double submission", async () => {
  const sent = [];
  const c = contactForm("en", undefined, async (path, options) => {
    sent.push([path, JSON.parse(options.body)]);
    return { ok: true, json: async () => ({ ok: true }) };
  });
  await tick();
  assert.ok(!c.form.hidden && !c.section.hidden && !c.link.hidden);
  c.message.value = " short      ";
  await c.submit();
  assert.match(c.status.textContent, /10 characters/);
  c.message.value = " Where can I install Bird? ";
  c.email.value = "oops";
  await c.submit();
  assert.match(c.status.textContent, /email/);
  assert.equal(sent.length, 0);
  c.email.value = "";
  await Promise.all([c.submit(), c.submit()]);
  assert.deepEqual(sent, [["/api/contact", { message: "Where can I install Bird?", email: "", name: "", website: "", lang: "en" }]]);
  assert.equal(c.status.attrs["data-kind"], "ok");
  assert.equal(c.message.value, "");
});

test("the draft survives network failures, rate limits and responses that do not confirm receipt", async () => {
  for (const result of [null, { status: 429 }, { status: 503 }, { ok: true, json: () => ({ ok: false }) }]) {
    const c = contactForm("fr", undefined, async () => {
      if (!result) throw new Error("offline");
      return result;
    });
    await tick();
    c.message.value = "Où installer Bird ?";
    c.email.value = "test@bird.invalid";
    await c.submit();
    assert.equal(c.status.attrs["data-kind"], "error");
    assert.equal(c.message.value, "Où installer Bird ?");
    assert.equal(c.email.value, "test@bird.invalid");
    assert.equal(c.fieldset.disabled, false);
    if (result?.status === 429) assert.match(c.status.textContent, /minute/);
  }
});
