// Free accounts, page side (account-data.js, account-i18n.js): who is signed in, when the soft wall shows, the
// approach line, the benefits (the server's offer only), the code field, the panel's meters, FR/EN parity.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as A from "../../birds/web/static/account-data.js";
import { ACCOUNT_STRINGS } from "../../birds/web/static/account-i18n.js";
import { QUOTA_STRINGS } from "../../birds/web/static/quota-i18n.js";

test("local greetings respect language, preferred name, privacy and time boundaries", () => {
  const a = {name:"Léa-Marie Martin"};
  assert.equal(A.greeting(a,"fr",5), "Bonjour Léa-Marie");
  assert.equal(A.greeting(a,"fr",17), "Bonjour Léa-Marie");
  assert.equal(A.greeting(a,"fr",18,"Anne Claire"), "Bonsoir Anne Claire");
  assert.equal(A.greeting(a,"fr",2), "Bonsoir Léa-Marie");
  assert.equal(A.greeting(a,"en",11), "Good morning, Léa-Marie");
  assert.equal(A.greeting(a,"en",12), "Good afternoon, Léa-Marie");
  assert.equal(A.greeting(a,"en",22), "Good evening, Léa-Marie");
  assert.equal(A.greeting(null,"en",12,"Alex"), "");
  for (const name of ["", "a@b", "x".repeat(90), "<img>", "A\u202eb"]) {
    assert.equal(A.greeting({name,email:"a@b"},"fr",6), "Bonjour");
  }
});

test("GET /api/auth/me becomes the page's state, whatever comes back", () => {
  assert.deepEqual(A.accountState(null), { enabled: false, account: null, offer: null });
  assert.deepEqual(A.accountState({ enabled: false, account: { email: "x@y.fr" } }), { enabled: false, account: null, offer: null });
  const anon = A.accountState({ enabled: true, account: null, offer: { messages: 100, agent: 10 } });
  assert.deepEqual(anon, { enabled: true, account: null, offer: { messages: 100, agent: 10 } });
  const member = A.accountState({ enabled: true, account: { email: "camille@example.org", tier: "free" }, offer: {} });
  assert.deepEqual(member.account, { email: "camille@example.org", tier: "free", name: "", provider: "" });
  const sso = A.accountState({ enabled: true, account: { email: "c@x.org", name: "  Camille \n Dupont ", provider: "google" } });
  assert.equal(sso.account.name, "Camille Dupont");
  assert.equal(A.providerName(sso.account), "Google");
  assert.equal(A.accountState({ enabled: true, account: { email: "c@x.org", provider: "evil" } }).account.provider, "");
  assert.equal(A.accountState({ enabled: true, account: { email: "c@x.org", name: 42 } }).account.name, "");
  assert.deepEqual(member.offer, { messages: null, agent: null });
  assert.equal(A.accountState({ enabled: true, account: { email: "" } }).account, null);
  assert.equal(A.accountState({ enabled: true, account: { email: "a@b.fr", tier: 3 } }).account.tier, "free");
});

test("the soft wall: only without an account, only when the day's credits are used up", () => {
  const anon = { enabled: true, account: null };
  const member = { enabled: true, account: { email: "a@b.fr", tier: "free" } };
  assert.equal(A.walls(anon), true);
  assert.equal(A.walls(member), false);
  assert.equal(A.walls({ enabled: false, account: null }), false); // no accounts offered: the usual limit card
  assert.equal(A.wallShown(anon, "credits"), true);
  assert.equal(A.wallShown(anon, "messages"), true);
  assert.equal(A.wallShown(anon, "address"), true);
  assert.equal(A.wallShown(anon, "agent"), false); // Bird answers in simple mode: no wall for a mission
  assert.equal(A.wallShown(anon, null), false);
  assert.equal(A.wallShown(member, "messages"), false);
  assert.equal(A.wallShown(member, "credits"), false);
});

test("the approach line: a share of the day's credits, never a number of messages, nothing at 0", () => {
  assert.deepEqual(A.wallLine({ key: "quota.left.credits", n: 40, credits: true }), { key: "account.line", n: 40 });
  assert.deepEqual(A.wallLine({ key: "quota.left.credits", n: 1, credits: true }), { key: "account.line", n: 1 });
  assert.equal(ACCOUNT_STRINGS.fr["account.line"].replace("{n}", 40), "Encore 40 % de vos crédits sans compte");
  assert.equal(ACCOUNT_STRINGS.en["account.line"].replace("{n}", 40), "40% of your credits left without an account");
  assert.equal(A.wallLine(null), null);
  assert.equal(A.wallLine({ n: 0 }), null);
});

test("the benefits are the server's offer, never more", () => {
  assert.deepEqual(A.benefits({ messages: 100, agent: 10 }), [
    { key: "account.benefit.messages", n: 100 },
    { key: "account.benefit.agent", n: 10 },
    { key: "account.benefit.device" },
  ]);
  assert.deepEqual(A.benefits({ messages: null, agent: null }), [{ key: "account.benefit.device" }]);
  // monthly credits: the server says so, the page never turns them into messages or missions a day
  assert.deepEqual(A.benefits({ messages: null, agent: null, credits: true }), [
    { key: "account.benefit.credits" },
    { key: "account.benefit.device" },
  ]);
  assert.deepEqual(A.benefits({ messages: 100, agent: 10, credits: true })[0], { key: "account.benefit.credits" });
  assert.equal(A.benefits({ messages: 100, agent: 10, credits: true }).length, 2);
  assert.deepEqual(A.shortOffer({ credits: true }), { key: "account.wall.short.credits" });
  assert.equal(A.shortOffer({ messages: null, agent: null }), null);
  assert.deepEqual(A.benefits(null), [{ key: "account.benefit.device" }]);
  // sync offered here: never « they stay on this device » next to Réglages' « on all your devices » (audit 4)
  assert.deepEqual(A.benefits({ messages: 100 }, { sync: true }), [
    { key: "account.benefit.messages", n: 100 },
    { key: "account.benefit.sync" },
  ]);
  assert.deepEqual(A.benefits(null, { sync: false }), [{ key: "account.benefit.device" }]);
});

test("email and code fields", () => {
  for (const ok of ["camille@example.org", " a.b+c@sub.example.fr "]) assert.ok(A.looksLikeEmail(ok), ok);
  for (const bad of ["", "camille", "a@b", "a b@c.fr", "@x.fr", "a@b@c.fr", `${"a".repeat(250)}@x.fr`])
    assert.ok(!A.looksLikeEmail(bad), bad);
  assert.equal(A.codeDigits("123 456"), "123456");
  assert.equal(A.codeDigits("123-456-789"), "123456"); // six at most
  assert.equal(A.codeDigits("Votre code : 042 917"), "042917"); // a pasted sentence keeps its digits
  assert.equal(A.codeDigits(null), "");
});

test("refusals map to strings, never to the server's text", () => {
  assert.equal(A.authError(422, "invalid_email"), "account.err.email");
  assert.equal(A.authError(400, "invalid_code"), "account.err.code");
  assert.equal(A.authError(429, "busy"), "account.err.busy");
  assert.equal(A.authError(429, undefined), "account.err.busy");
  assert.equal(A.authError(0, undefined), "account.err.offline");
  assert.equal(A.authError(503, "unavailable"), "account.err.down");
  assert.equal(A.authError(500, "whatever"), "account.err.down");
});

test("the meters show real consumption above a reduced cap and without a cap", () => {
  assert.deepEqual(A.usageRows({ messages: { limit: 6, remaining: 0, used: 12 },
    agent: { limit: 0, remaining: null, used: 3 } }), [
    { key: "account.use.messages", used: 12, limit: 6, ratio: 1 },
    { key: "account.use.agent", used: 3, limit: 0, ratio: null },
  ]);
  assert.deepEqual(A.usageRows({ messages: { limit: 0, remaining: null }, agent: { limit: 0, used: -1 } }), []);
});

test("the panel's meters", () => {
  const rows = A.usageRows({ messages: { limit: 100, remaining: 88 }, agent: { limit: 10, remaining: 10 } });
  assert.deepEqual(rows, [
    { key: "account.use.messages", used: 12, limit: 100, ratio: 0.12 },
    { key: "account.use.agent", used: 0, limit: 10, ratio: 0 },
  ]);
  assert.deepEqual(A.usageRows({ messages: { limit: 5, remaining: 9 }, agent: null }), [
    { key: "account.use.messages", used: 0, limit: 5, ratio: 0 },
  ]);
  assert.deepEqual(A.usageRows(null), []);
  assert.equal(A.tierKey("pro"), "account.tier.pro");
  assert.equal(A.tierKey("anon"), "account.tier.anon");
  for (const lang of ["fr", "en"]) {
    const labels = ["anon", "free", "pro"].map(tier => ACCOUNT_STRINGS[lang][A.tierKey(tier)]);
    assert.deepEqual(labels, [lang === "fr" ? "Non connecté" : "Signed out", "Free", "Premium"]);
  }
  assert.equal(A.tierKey("free"), "account.tier.free");
  assert.equal(A.tierKey("mystery"), "account.tier.free");
});

test("« Renvoyer le code » waits 30 seconds", () => {
  const t0 = 1_000_000;
  assert.equal(A.resendIn(t0, t0), 30);
  assert.equal(A.resendIn(t0, t0 + 29_100), 1);
  assert.equal(A.resendIn(t0, t0 + 30_000), 0);
  assert.equal(A.resendIn(0, t0), 0);
});

test("French first, English parity, true and warm words", () => {
  assert.deepEqual(Object.keys(ACCOUNT_STRINGS.fr).sort(), Object.keys(ACCOUNT_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) {
    const S = ACCOUNT_STRINGS[lang];
    for (const [key, text] of Object.entries(S)) {
      assert.ok(text.trim(), `${lang} ${key}`);
      const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
      assert.equal(vars(text), vars(ACCOUNT_STRINGS[lang === "fr" ? "en" : "fr"][key]), `${key}: same placeholders`);
      assert.ok(!/sync|synchronis/i.test(text), `${key}: never promise a sync that does not exist`);
      assert.ok(!/désolé|sorry|malheureusement|unfortunately/i.test(text), `${key}: never apologetic`);
    }
    // the members' wording of the limit card answers the anonymous keys quota.js picks from
    for (const key of ["quota.body", "quota.agent.body", "quota.agent.body.one"]) {
      assert.ok(QUOTA_STRINGS[lang][key], key);
      assert.ok(S[`${key}.user`], `${key}.user`);
    }
    // what a visitor reads is in credits, never a number of messages
    for (const key of ["account.line", "account.wall.lead", "account.wall.lead.sso", "account.wall.lead.address",
      "account.wall.lead.address.sso", "account.later", "account.benefit.credits", "account.wall.short.credits"]) {
      assert.match(S[key], /crédits|credits/, `${lang} ${key}`);
      assert.doesNotMatch(S[key], /messages?\b/i, `${lang} ${key}`);
    }
    for (const [key, text] of Object.entries(S)) // a limit or an offer is never said as a number of messages
      assert.doesNotMatch(text, /\{n\} messages|\d+ messages?\b|messages (par jour|a day)/i, `${lang} ${key}`);
    assert.ok(S["account.fine"].includes(lang === "fr" ? "adresse IP" : "IP address"), "the fine print says no IP");
    assert.ok(!S["account.wall.lead"].includes("{n}") && S["account.code.lead"].includes("{email}"));
  }
});

test("the signed-in person: initials, provider, an address that breaks only after its local part", () => {
  assert.equal(A.initials({ name: "Camille Dupont", email: "x@y.fr" }), "CD");
  assert.equal(A.initials({ name: "Jean-Pierre de la Tour", email: "x@y.fr" }), "JT");
  assert.equal(A.initials({ name: "Élodie", email: "x@y.fr" }), "ÉL");
  assert.equal(A.initials({ name: "", email: "camille.dupont@example.org" }), "CD");
  assert.equal(A.initials({ email: "camille@example.org" }), "CA");
  assert.equal(A.initials({ name: "  ", email: "m360-dark@example.org" }), "MD");
  assert.equal(A.initials({ email: "" }), "?");
  assert.equal(A.providerName({ provider: "azure" }), "Microsoft");
  assert.equal(A.providerName({ provider: "" }), "");
  assert.deepEqual(A.emailParts("camille.dupont@example.org"), ["camille.dupont", "@example.org"]);
  assert.deepEqual(A.emailParts("plain"), ["plain"]);
  assert.deepEqual(A.shortOffer({ messages: 100, agent: 10 }), { key: "account.wall.short", n: 100, m: 10 });
  assert.deepEqual(A.shortOffer({ messages: 100, agent: null }), { key: "account.wall.short.m", n: 100 });
  assert.equal(A.shortOffer({ messages: null }), null);
  for (const lang of ["fr", "en"]) {
    const S = ACCOUNT_STRINGS[lang];
    // returning members find their door: « Se connecter » in the sidebar, « … ou créez un compte » on the panel
    assert.match(S["account.side.join"], lang === "fr" ? /Se connecter/ : /Sign in/);
    assert.match(S["account.panel.title.anon"], lang === "fr" ? /Connectez-vous ou créez un compte/ : /Sign in or/);
    assert.ok(S["account.with"].includes("{provider}"));
  }
});

test("the sign-in sheet links the terms of use and the privacy policy, in the page's language", () => {
  assert.deepEqual(A.legalLinks("/a-propos/", "fr"), { privacy: "/a-propos/confidentialite", terms: "/a-propos/conditions" });
  assert.deepEqual(A.legalLinks("/a-propos/", "en"), { privacy: "/a-propos/en/privacy", terms: "/a-propos/en/terms" });
  assert.deepEqual(A.legalLinks("/a-propos", "de"), { privacy: "/a-propos/confidentialite", terms: "/a-propos/conditions" });
  // no site on this deployment, or anything but a same-origin path: no link at all
  for (const bad of [null, undefined, "", "https://evil.example/", "//evil.example/", 3]) assert.equal(A.legalLinks(bad, "fr"), null);
  for (const lang of ["fr", "en"]) {
    const parts = A.slotParts(ACCOUNT_STRINGS[lang]["account.legal"]);
    assert.deepEqual(parts.filter((p) => typeof p !== "string").map((p) => p.slot).sort(), ["privacy", "terms"]);
    assert.ok(ACCOUNT_STRINGS[lang]["account.legal.terms"] && ACCOUNT_STRINGS[lang]["account.legal.privacy"]);
  }
  assert.deepEqual(A.slotParts("a {x} b"), ["a ", { slot: "x" }, " b"]);
});
