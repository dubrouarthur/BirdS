// Sign-in with Google / Microsoft, page side (account-data.js, account-i18n.js, docs/SSO.md): which ways the server
// offers, the button's link (Bird's own server, a same-origin path to come back to), the way back, FR/EN parity.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as A from "../../birds/web/static/account-data.js";
import { ACCOUNT_STRINGS } from "../../birds/web/static/account-i18n.js";

test("the ways to sign in come from /api/health, in a fixed order", () => {
  assert.deepEqual(A.signInWays(null), { email: true, sso: [] }); // an older server: the emailed code only
  assert.deepEqual(A.signInWays({ auth: { email: false, sso: ["azure", "google", "facebook"] } }), {
    email: false,
    sso: ["google", "azure"],
  });
  assert.deepEqual(A.signInWays({ auth: { email: true, sso: ["google"] } }), { email: true, sso: ["google"] });
  // never a sign-in sheet with nothing in it
  assert.deepEqual(A.signInWays({ auth: { email: false, sso: [] } }), { email: true, sso: [] });
  assert.deepEqual(A.signInWays({ auth: { email: false, sso: "google" } }), { email: true, sso: [] });
});

test("the button goes to Bird's own server, never to Supabase or another site", () => {
  assert.equal(A.ssoHref("google", "/"), "/api/auth/sso/google?next=%2F");
  assert.equal(A.ssoHref("azure", "/studio?tab=a"), "/api/auth/sso/azure?next=%2Fstudio%3Ftab%3Da");
  for (const bad of ["//evil.example", "https://evil.example", "", null])
    assert.equal(A.ssoHref("google", bad), "/api/auth/sso/google?next=%2F");
  assert.ok(!A.ssoHref("google").includes("supabase"));
});

test("the way back: read once, then removed from the address", () => {
  assert.equal(A.signInReturn("?x=1", "/"), null);
  assert.deepEqual(A.signInReturn("?signin=ok", "/"), { outcome: "ok", url: "/" });
  assert.deepEqual(A.signInReturn("?tab=a&signin=cancelled", "/studio", "#top"), {
    outcome: "cancelled",
    url: "/studio?tab=a#top",
  });
  assert.deepEqual(A.signInReturn("?signin=<script>", "/"), { outcome: "failed", url: "/" });
  // a provider's error left in the fragment goes too
  assert.equal(A.signInReturn("?signin=failed", "/", "#error=server_error&error_description=x").url, "/");
});

test("calm sentences for every failure", () => {
  assert.equal(A.signInError("cancelled"), "account.sso.err.cancelled");
  assert.equal(A.signInError("expired"), "account.sso.err.expired");
  assert.equal(A.signInError("unverified"), "account.sso.err.unverified");
  assert.equal(A.signInReturn("?signin=unverified", "/").outcome, "unverified");
  assert.equal(A.signInError("busy"), "account.err.busy");
  for (const o of ["down", "failed", "whatever"]) assert.equal(A.signInError(o), "account.sso.err.down");
  for (const lang of ["fr", "en"])
    for (const key of ["account.sso.err.cancelled", "account.sso.err.expired", "account.sso.err.unverified", "account.sso.err.down"])
      assert.ok(ACCOUNT_STRINGS[lang][key], `${lang} ${key}`);
});

test("button labels and leads, French first, English parity", () => {
  const fr = ACCOUNT_STRINGS.fr;
  const en = ACCOUNT_STRINGS.en;
  assert.equal(fr["account.sso.google"], "Continuer avec Google");
  assert.equal(fr["account.sso.azure"], "Continuer avec Microsoft");
  assert.equal(en["account.sso.google"], "Continue with Google");
  assert.equal(en["account.sso.azure"], "Continue with Microsoft");
  for (const p of A.SSO_PROVIDERS) assert.ok(fr[`account.sso.${p}`] && en[`account.sso.${p}`], p);
  for (const key of ["account.wall.lead.sso", "account.wall.lead.address.sso", "account.panel.lead.sso", "account.fine.sso"])
    assert.ok(fr[key] && en[key], key);
  assert.match(fr["account.wall.lead.sso"], /crédits/); // credits, never a number of messages
  assert.match(en["account.wall.lead.sso"], /credits/);
  assert.ok(fr["account.fine.sso"].includes("adresse IP") && en["account.fine.sso"].includes("IP address"));
  assert.ok(fr["account.fine.sso"].includes("mot de passe")); // Bird never sees the password
});
