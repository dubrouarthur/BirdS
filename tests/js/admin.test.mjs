// The owner's console, page side (birds/web/admin/admin.js, admin-i18n.js): FR/EN parity and coverage of the keys the
// code uses, the pager's range, dates, key states and error messages.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as A from "../../birds/web/admin/admin.js";
import { ADMIN_STRINGS } from "../../birds/web/admin/admin-i18n.js";

test("monthly percentages use the same truncation as the chat and never round up to a full allowance", () => {
  assert.equal(A.creditShare(825, 70000, "en"), "1.17%");
  assert.equal(A.creditShare(825, 70000, "fr").replace(/\s/g,""), "1,17%");
  assert.equal(A.creditShare(1, 2000000, "en"), "< 0.01%");
  assert.equal(A.creditShare(0, 2000000, "en"), "0%");
  assert.equal(A.creditShare(1999999, 2000000, "en"), "99.99%");
  assert.equal(A.creditShare(2000000, 2000000, "en"), "100%");
  assert.equal(A.creditShare(2000001, 2000000, "en"), "100%");
});

test("French and English have the same keys, and every key the code names exists", () => {
  const fr = Object.keys(ADMIN_STRINGS.fr).sort();
  const en = Object.keys(ADMIN_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  const src = readFileSync(new URL("../../birds/web/admin/admin.js", import.meta.url), "utf8");
  const html = readFileSync(new URL("../../birds/web/admin/index.html", import.meta.url), "utf8");
  const used = new Set([...src.matchAll(/\bt\("([a-z][\w.]*)"/g)].map((m) => m[1]));
  for (const m of html.matchAll(/data-i18n="([\w.]+)"/g)) used.add(m[1]);
  for (const k of used) assert.ok(k in ADMIN_STRINGS.fr, `missing string ${k}`);
  for (const lang of ["fr", "en"]) for (const [k, v] of Object.entries(ADMIN_STRINGS[lang])) assert.ok(v.trim(), `${lang} ${k} empty`);
});

test("placeholders are the same in both languages", () => {
  for (const k of Object.keys(ADMIN_STRINGS.fr)) {
    const vars = (s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
    assert.deepEqual(vars(ADMIN_STRINGS.fr[k]), vars(ADMIN_STRINGS.en[k]), k);
  }
});

test("translate fills and falls back to French", () => {
  assert.equal(A.translate("fr", "page.range", { from: 1, to: 50, total: 63 }), "1–50 sur 63");
  assert.equal(A.translate("en", "page.range", { from: 51, to: 63, total: 63 }), "51–63 of 63");
  assert.equal(A.translate("de", "tab.users"), "Comptes");
  assert.equal(A.translate("fr", "no.such.key"), "no.such.key");
  assert.equal(A.fill("{a} {b}", { a: 1 }), "1 {b}");
});

test("the pager", () => {
  assert.deepEqual(A.pageInfo(1, 50, 0), { from: 0, to: 0, total: 0, prev: null, next: null });
  assert.deepEqual(A.pageInfo(1, 50, 63), { from: 1, to: 50, total: 63, prev: null, next: 2 });
  assert.deepEqual(A.pageInfo(2, 50, 63), { from: 51, to: 63, total: 63, prev: 1, next: null });
  assert.deepEqual(A.pageInfo(2, 50, 100), { from: 51, to: 100, total: 100, prev: 1, next: null });
});

test("dates, addresses, key states, errors", () => {
  assert.match(A.shortDate("2026-12-02", "fr"), /2 déc\.? 2026/);
  assert.match(A.shortDate("2026-12-02T23:30:00Z", "en"), /3 Dec 2026/); // Paris time
  assert.equal(A.shortDate(null, "fr"), "");
  assert.equal(A.shortDate("garbage", "fr"), "");
  assert.ok(A.looksLikeEmail(" a@b.fr ") && !A.looksLikeEmail("a@b") && !A.looksLikeEmail(""));
  assert.equal(A.keyState({ revoked_at: "2026-12-01" }), "revoked");
  assert.equal(A.keyState({ expires_at: "2026-01-01T00:00:00Z" }, Date.parse("2026-12-02")), "expired");
  assert.equal(A.keyState({ expires_at: null }), "live");
  assert.equal(A.errorKey(0), "err.offline");
  assert.equal(A.errorKey(401, "admin_signed_out"), "err.expired");
  assert.equal(A.errorKey(503, "no_database"), "err.db");
  assert.equal(A.errorKey(503, "unavailable"), "err.down");
  assert.equal(A.errorKey(400, "x"), "err.generic");
});

test("services called: latencies and service names for people", () => {
  assert.equal(A.fmtMs(250, "fr"), "250 ms");
  assert.equal(A.fmtMs(2500, "fr"), "2,5 s");
  assert.equal(A.fmtMs(2500, "en"), "2.5 s");
  assert.equal(A.fmtMs(10000, "fr"), "≥ 10 s");
  assert.equal(A.fmtMs(null, "fr"), "—");
  assert.equal(A.serviceLabel("fr", "wikipedia"), "Wikipédia");
  assert.equal(A.serviceLabel("en", "pages"), "Web pages read");
  assert.equal(A.serviceLabel("fr", "unknown_service"), "unknown_service");
  for (const cost of ["gpu", "own", "paid", "free", "web"]) assert.notEqual(A.translate("fr", `svc.cost.${cost}`), `svc.cost.${cost}`);
});

test("caches: the purge sentence and the freshness rule", () => {
  assert.equal(
    A.purgeMessage("fr", { kind: "weather", local: 12, shared: 1340 }, "Météo"),
    "« Météo » vidé : 12 entrées en mémoire ici, 1 340 dans le stockage partagé.",
  );
  assert.equal(
    A.purgeMessage("en", { kind: "all", local: 3, shared: null }, ""),
    "« every cache » emptied: 3 entries in this instance's memory (no shared store).",
  );
  assert.equal(
    A.purgeMessage("fr", { kind: "all", local: 2, shared: null, shared_store: true }, ""),
    "« tous les caches » vidé : 2 entrées en mémoire ici, et dans le stockage partagé (nombre indisponible).",
  );
  assert.equal(A.errorKey(503, "cache_store"), "err.cache_store");
  assert.notEqual(A.translate("en", "err.cache_store"), "err.cache_store");
  assert.equal(A.freshLabel("fr", { fresh: "bypass" }), "Source redemandée");
  assert.equal(A.freshLabel("en", { fresh: "capped", fresh_age: 180 }), "3 min at most");
  assert.equal(A.freshLabel("fr", { fresh: "none" }), "Inchangé");
});

test("« Modèles »: the set sent, the warning before pausing the last one, the state words", () => {
  const rows = [
    { id: "bird-35b-fast", enabled: false, configured: false },
    { id: "bird-35b", enabled: true, configured: true, reason: null },
    { id: "bird-s-4b", enabled: true, configured: true, reason: "down" },
  ];
  assert.deepEqual(A.modelsAfter(rows, "bird-s-4b", false), ["bird-35b"]);
  assert.deepEqual(A.modelsAfter(rows, "bird-35b-fast", true), ["bird-35b-fast", "bird-35b", "bird-s-4b"]);
  assert.equal(A.stopsAll(rows, "bird-s-4b", false), false);
  const one = rows.map((r) => ({ ...r, enabled: r.id === "bird-35b" }));
  assert.equal(A.stopsAll(one, "bird-35b", false), true); // asked first: the chat then says Bird is in beta
  assert.equal(A.stopsAll(one, "bird-35b", true), false);
  assert.deepEqual(rows.map(A.modelStateKey), ["models.state.notconf", "models.state.on", "models.state.down"]);
  assert.equal(A.modelStateKey({ configured: true, enabled: false }), "models.state.off");
  for (const k of ["models.state.on", "models.state.off", "models.state.down", "models.state.notconf"])
    assert.ok(ADMIN_STRINGS.fr[k] && ADMIN_STRINGS.en[k], k);
});

test("Bird35B offers exclusive providers, preserves other models and discloses HF billing", () => {
  const primary = { id:"bird-35b", enabled:true, configured:true };
  const absent = { id:"bird-s-4b", enabled:true, configured:false };
  const ignored = { id:"bird-35b-fast", enabled:false, configured:true };
  const hf = { id:"bird-35b-factory", enabled:false, configured:true, fallback_only:true };
  const rows = [primary, absent, ignored, hf];
  assert.deepEqual(A.modelsAfter(rows, hf.id, true), [absent.id, hf.id]);
  assert.equal(A.modelPrompt(rows, hf, true), "models.route.hf");
  assert.equal(A.modelPrompt(rows, primary, false), "models.ask");
  hf.enabled = true;
  assert.equal(A.modelPrompt(rows, primary, false), "models.ask");
  assert.equal(A.modelPrompt(rows, hf, false), "models.ask");
  assert.equal(A.modelPrompt(rows, absent, false), null);
  assert.equal(A.modelStateKey(hf), "models.state.on");
  assert.equal(A.modelStateKey({...hf, configured:false}), "models.state.missing");
  assert.equal(A.modelStateKey({...hf, reason:"down"}), "models.state.down");
  assert.deepEqual(A.modelsAfter(rows, hf.id, false), [absent.id]);
  assert.deepEqual(A.modelsAfter(rows, primary.id, true), [primary.id, absent.id]);
  assert.deepEqual(A.modelsAfter(rows, hf.id, true), [absent.id, hf.id]);
  for (const lang of ["fr", "en"]) {
    const dict = ADMIN_STRINGS[lang];
    for (const prompt of ["models.route.hf","models.ask"]) {
      assert.ok(dict[prompt + ".title"] && dict[prompt + ".go"]);
    }
    assert.match(dict["models.disclosure"], /Hugging Face Inference Providers/);
    assert.match(dict["models.disclosure"], lang === "en" ? /billed/ : /facturée/);
  }
});

test("« Messages »: the muted line and a reply link only to the person's own address", () => {
  const row = { created_at: "2026-12-10T09:30:00+00:00", lang: "en", email: "claire@exemple.fr", mailed_at: "2026-12-10T09:30:01+00:00" };
  const meta = A.messageMeta("fr", row);
  assert.match(meta, /EN/);
  assert.match(meta, /reçu aussi par e-mail/);
  assert.ok(!A.messageMeta("en", { ...row, mailed_at: null }).includes("e-mail"));
  assert.equal(A.replyHref(row, "fr"), "mailto:claire@exemple.fr?subject=Votre%20message%20%C3%A0%20Bird");
  assert.equal(A.replyHref({ email: null }), null);
  assert.equal(A.replyHref({ email: "x?cc=a@b.c" }), null);
  assert.equal(A.replyHref({ email: "x?cc=a@b.com" }), null);
  assert.equal(A.replyHref({ email: "x%0d%0abcc=t@example.org" }), null);
  assert.equal(A.replyHref({ ...row, kind: "reminder" }, "en"), "mailto:claire@exemple.fr?subject=Your%20Bird%20reminder%20request");
  for (const k of ["msg.read", "msg.read.aria", "msg.unread.mark", "msg.unread.aria", "msg.marked", "msg.unmarked"])
    assert.ok(ADMIN_STRINGS.fr[k] && ADMIN_STRINGS.en[k], k);
  const src = readFileSync(new URL("../../birds/web/admin/admin.js", import.meta.url), "utf8");
  assert.ok(src.includes('h("p", { class: "req-text msg-text", text: row.message'), "the message as text, never HTML");
});

test("« Contact »: a tab of its own, its badge counts the unread messages, « Demandes » only the requests", () => {
  assert.ok(A.ALL_TABS.includes("contact"));
  assert.equal(A.ALL_TABS.indexOf("contact"), A.ALL_TABS.indexOf("requests") + 1);
  assert.equal(ADMIN_STRINGS.fr["tab.contact"], "Contacts et prospects");
  assert.equal(ADMIN_STRINGS.en["tab.contact"], "Contacts and leads");
  for (const kind of ["all", "reminder", "newsletter", "message"])
    assert.ok(ADMIN_STRINGS.fr["msg." + kind] && ADMIN_STRINGS.en["msg." + kind]);
  const counts = { beta_pending: 2, api: { pending: 1 }, messages_unread: 4 };
  assert.equal(A.tabBadge("requests", counts), 3);
  assert.equal(A.tabBadge("contact", counts), 4);
  assert.equal(A.tabBadge("users", counts), 0);
  assert.equal(A.tabBadge("contact", {}), 0);
  for (const k of ["req.pending.n", "msg.unread.n"]) assert.ok(ADMIN_STRINGS.fr[k] && ADMIN_STRINGS.en[k], k);
});

test("« Réglages sécurisés »: state lines, local checks, catalog text, errors", () => {
  assert.equal(A.pick({ fr: "Secret client", en: "Client secret" }, "en"), "Client secret");
  assert.equal(A.pick({ fr: "Secret client" }, "en"), "Secret client");
  assert.equal(A.pick(null, "fr"), "");
  assert.deepEqual(A.vaultStatus("fr", { source: "none" }), { key: "vault.st.none", vars: {}, tone: "none" });
  const set = A.vaultStatus("fr", { source: "vault", set_at: "2026-12-10T09:01:00+00:00", hint: "•••• 9q" });
  assert.equal(set.tone, "ok");
  assert.equal(A.translate("fr", set.key, set.vars), "Défini le 10 déc. 2026 · •••• 9q");
  const en = A.vaultStatus("en", { source: "vault", set_at: "2026-12-10T09:01:00+00:00", hint: "•••• 9q" });
  assert.equal(A.translate("en", en.key, en.vars), "Set on 10 Dec 2026 · •••• 9q");
  assert.equal(A.vaultStatus("fr", { source: "env", hint: "Ov23li" }).tone, "env");
  assert.equal(A.vaultStatus("fr", { source: "none", unreadable: true, stored: true }).key, "vault.st.unreadable");
  assert.equal(A.vaultCheck({ max: 10 }, "   "), "vault.err.empty");
  assert.equal(A.vaultCheck({ max: 10 }, "x".repeat(11)), "vault.err.long");
  assert.equal(A.vaultCheck({ max: 10 }, " abcdef \n"), null);
  assert.equal(A.vaultId("BIRD_GITHUB_CLIENT_SECRET"), "bird-github-client-secret");
  assert.equal(A.errorKey(422, "bad_value"), "vault.err.form");
  assert.equal(A.errorKey(503, "no_data_key"), "vault.off.no_data_key");
  assert.equal(A.errorKey(429, "busy"), "vault.err.busy");
  assert.equal(A.errorKey(403, "reauth"), "vault.err.reauth");
  assert.equal(A.errorKey(403, "account_door"), "vault.err.account_door");
  assert.equal(A.errorKey(401, "bad_code"), "vault.err.bad_code");
  // sealed with the old key (rotation pending), or an older version put back: a warning, never « ok »
  const reseal = A.vaultStatus("fr", { source: "vault", reseal: true, set_at: "2026-12-10T09:01:00+00:00", hint: "•••• 9q" });
  assert.equal(reseal.key, "vault.st.reseal");
  assert.equal(reseal.tone, "warn");
  assert.equal(A.vaultStatus("en", { source: "none", stored: true, unreadable: true, rolled_back: true }).key, "vault.st.rolled_back");
  assert.equal(A.vaultCheckTone({ id: "callback_https", ok: false }), "warn");
  assert.equal(A.vaultCheckTone({ id: "id_format", ok: false }), "warn");
  assert.equal(A.vaultCheckTone({ id: "secret_set", ok: false }), "ko");
  assert.equal(A.vaultCheckTone({ id: "secret_set", ok: true }), "ok");
  for (const id of ["id_set", "id_format", "secret_set", "authorize_url", "callback_https"]) assert.ok(`vault.check.${id}` in ADMIN_STRINGS.fr, id);
  for (const r of ["no_data_key", "no_database"]) assert.ok(`vault.off.${r}` in ADMIN_STRINGS.en, r);
});

test("« Réglages sécurisés »: the pasted value is masked, never stored in the browser, cleared after sending", () => {
  const src = readFileSync(new URL("../../birds/web/admin/admin.js", import.meta.url), "utf8");
  const vault = src.slice(src.indexOf("function vaultField("), src.indexOf("// --- Bird Ads: campaigns"));
  assert.ok(vault.length > 1000);
  assert.ok(!/localStorage|sessionStorage|console\./.test(vault), "no storage, no console in the vault code");
  assert.match(vault, /type: row\.secret \? "password" : "text"/);
  // « off » is ignored on a password field by most browsers: a secret's field asks for a new password (never saved)
  assert.match(vault, /autocomplete: row\.secret \? "new-password" : "off"/);
  for (const attr of ['"data-1p-ignore": "true"', '"data-lpignore": "true"', 'spellcheck: "false"', 'autocapitalize: "off"', "maxlength:", '"aria-pressed": "false"']) assert.ok(vault.includes(attr), attr);
  assert.match(vault, /input\.value = "";/);
  assert.ok(!/innerHTML/.test(vault), "text nodes only");
});

test("« Réglages sécurisés »: a write the server wants confirmed asks for the code once, then is sent again", async () => {
  const calls = [];
  const replies = [{ ok: false, status: 403, code: "reauth" }, { ok: true, status: 200 }];
  const send = async () => (calls.push("send"), replies.shift());
  const signIn = async (code) => (calls.push(`sign-in ${code}`), { ok: true, status: 200 });
  const r = await A.withStepUp(send, async () => "the-admin-code", signIn);
  assert.equal(r.ok, true);
  assert.deepEqual(calls, ["send", "sign-in the-admin-code", "send"]);
  // cancelled: nothing more is sent
  const once = await A.withStepUp(async () => ({ ok: false, status: 403, code: "reauth" }), async () => null, signIn);
  assert.equal(once.code, "reauth");
  // a wrong code: its answer, and the write is not sent again
  let sent = 0;
  const wrong = await A.withStepUp(
    async () => (sent++, { ok: false, status: 403, code: "reauth" }),
    async () => "nope",
    async () => ({ ok: false, status: 401, code: "bad_code" }),
  );
  assert.equal(wrong.code, "bad_code");
  assert.equal(sent, 1);
  // any other answer goes straight back (the account door, a 422, a success)
  const other = await A.withStepUp(async () => ({ ok: false, status: 403, code: "account_door" }), async () => assert.fail("asked"), signIn);
  assert.equal(other.code, "account_door");
});

test("agent system per model: where the setting comes from, and the state chips", () => {
  assert.deepEqual(A.agentSourceLine({ state: { source: "admin" } }), { key: "agents.src.admin", vars: {} });
  assert.deepEqual(A.agentSourceLine({ state: { source: "env" }, env: { name: "BIRD_MODEL_35B_AGENT_SYSTEM" } }),
    { key: "agents.src.env", vars: { name: "BIRD_MODEL_35B_AGENT_SYSTEM" } });
  assert.equal(A.agentSourceLine({}).key, "agents.src.default");
  const on = A.agentStateItems({ state: { route: "chat", context_tokens: 32768, context_source: "served", agent_loop: true, work_loop: false, router: "model" } }, "en");
  assert.deepEqual(on.map((x) => x.key), ["agents.route.chat", "agents.ctx.served", "agents.loop.on", "agents.work.off", "agents.router.model"]);
  assert.equal(on[1].vars.n, "32,768");
  assert.ok(on[3].off && !on[2].off && on[0].info);
  const four = A.agentStateItems({ state: { route: "weird", context_tokens: 8192, context_source: "profile" } }, "fr");
  assert.deepEqual(four.map((x) => x.key), ["agents.route.raw", "agents.ctx.profile", "agents.loop.off", "agents.work.off", "agents.router.auto"]);
  for (const it of [...on, ...four]) assert.ok(it.key in ADMIN_STRINGS.fr && it.key in ADMIN_STRINGS.en, it.key);
});

test("Bird35B separates advertised, declared and effective request windows", () => {
  const chips = (state, lang = "en") => A.agentStateItems({state}, lang)
    .filter(x => x.key.startsWith("agents.ctx.")).map(x => [x.key, x.vars.n]);
  const hf = chips({provider_context_max:1048576, context_tokens:32768, context_source:"service"}, "fr");
  assert.deepEqual(hf, [["agents.ctx.provider", "1\u202f048\u202f576"], ["agents.ctx.request", "32\u202f768"]]);
  const dedicated = chips({endpoint_context_tokens:65536, context_tokens:16384, context_source:"served"});
  assert.deepEqual(dedicated, [["agents.ctx.endpoint", "65,536"], ["agents.ctx.request", "16,384"]]);
  const unknown = chips({endpoint_context_tokens:null, context_tokens:1048576, context_source:"profile"});
  assert.deepEqual(unknown, [["agents.ctx.undeclared", undefined], ["agents.ctx.profile", "1,048,576"]]);
  for (const [key] of [...hf, ...dedicated, ...unknown])
    assert.ok(key in ADMIN_STRINGS.fr && key in ADMIN_STRINGS.en, key);
});

test("« Incidents »: the tab's badge, the line under an incident in closed words, both languages", () => {
  assert.ok(A.ALL_TABS.includes("incidents"));
  assert.equal(A.tabBadge("incidents", { incidents_open: 3, incidents_open_grave: 1 }), 3);
  assert.equal(A.tabBadge("incidents", {}), 0);
  const row = { created_at: "2026-12-18T09:00:00Z", surface: "steer", detector: "net", has_visitor: true, hits: 3,
    mailed_at: "2026-12-18T09:00:05Z", user_id: null, api_key_id: null };
  assert.equal(A.incidentMeta("fr", row).replace(/\u202f|\u00a0/g, " "), `${A.shortDate(row.created_at, "fr")} · message à une tâche en cours · repéré par le filet · visiteur (empreinte du jour) · 3 fois en une heure · courriel envoyé`);
  assert.match(A.incidentMeta("en", { ...row, hits: 1, mailed_at: null }), /message to a running task · caught by the net · visitor \(daily fingerprint\)$/);
  assert.equal(A.incidentWho("fr", { user_id: "0a1b2c3d-1111-4222-8333-444455556666" }), "compte 0a1b2c3d");
  assert.equal(A.incidentWho("en", { api_key_id: "9f8e7d6c-1111-4222-8333-444455556666" }), "API key 9f8e7d6c");
  assert.equal(A.incidentWho("fr", {}), "auteur inconnu");
  const words = ["attack", "child_exploitation", "severe_weapons"].map((c) => `inc.cat.${c}`)
    .concat(["chat", "api", "ms365", "steer", "note"].map((s) => `inc.surface.${s}`))
    .concat(["model", "net"].map((d) => `inc.detector.${d}`))
    .concat([...A.INCIDENT_STATUSES, "all"].map((s) => `inc.${s}`))
    .concat(["reviewed", "actioned", "dismissed", "open"].map((s) => `inc.mark.${s}`));
  for (const k of words) assert.ok(ADMIN_STRINGS.fr[k] && ADMIN_STRINGS.en[k], k);
  // the console never names the request itself: no string carries an excerpt placeholder
  assert.ok(!Object.values(ADMIN_STRINGS.fr).some((v) => /\{(text|excerpt|words)\}/.test(v)));
});
