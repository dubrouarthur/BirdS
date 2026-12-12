import assert from "node:assert/strict";
import { test } from "node:test";

import { awardText } from "../../birds/web/static/academy/js/cert.js";
import { translator } from "../../birds/web/static/academy/js/i18n.js";
import { invitationCode, logoURL, programmeSteps } from "../../birds/web/static/academy/js/program.js";
import * as P from "../../birds/web/static/academy/js/progress.js";

const token = fields => Buffer.from(JSON.stringify(fields)).toString("base64url") + "." + "s".repeat(22);

test("a self-service award identifies its third-party origin and does not imply official endorsement", () => {
  for (const lang of ["fr", "en"]) {
    const data = { partner: "Exemple", self_service: true };
    const words = awardText(lang, translator(lang), data);
    assert.match(words("cert.mention"), /tiers|third party/);
    assert.match(words("cert.independent"), /validation officielle|official endorsement/);
    assert.match(words("cert.organisation"), /citée · Exemple|organisation · Exemple/);
    const managed = awardText(lang, translator(lang), { ...data, self_service:false });
    assert.equal(managed("cert.organisation"), data.partner);
    assert.doesNotMatch(managed("cert.mention"), /tiers|third party/);
  }
});

test("programme codes are case- and presentation-insensitive, with no ambiguous letters", () => {
  assert.equal(invitationCode("abcd 12EF-34gh-5678"), "ABCD-12EF-34GH-5678");
  for (const raw of ["", "ABCD", "ABCD-12EF-34GH-56789", "ABCD-12EF-34GH-567O", "ACDE-1234-IUL0-0123"])
    assert.equal(invitationCode(raw), "");
});

test("partner logos accept only bounded PNG data, never third-party URLs or active content", () => {
  const valid = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
  assert.equal(logoURL(valid), valid);
  for (const raw of ["blob:test", "https://example.org/logo.png", "data:image/svg+xml,<svg/>", valid + '"', valid + "a".repeat(90000)])
    assert.equal(logoURL(raw), "");
});

test("programme order, own signed receipts and retakes are distinct from public completion", () => {
  const company = { courses: ["usage", "decouvrir"] };
  const catalog = { courses: ["decouvrir", "usage"].map(id => ({
    id, published: true, lessons: [{ id: "first" }, { id: "next" }],
  })) };
  const progress = P.empty();
  P.markSeen(progress, "usage", "first", 10);
  let rows = programmeSteps(company, catalog, progress, "alice");
  assert.deepEqual(rows.map(row => row.course.id), company.courses);
  assert.equal(rows[0].suffix, "/first");
  progress.receipts.usage = token({ c: "usage", s: 8, n: 10 });
  progress.receipts.decouvrir = token({ c: "decouvrir", s: 8, n: 10, u: "bob" });
  rows = programmeSteps(company, catalog, progress, "alice");
  assert(rows.every(row => row.retake && row.status.passed && row.suffix === "#quiz"));
  progress.receipts.usage = token({ c: "usage", s: 9, n: 10, u: "alice" });
  rows = programmeSteps(company, catalog, progress, "alice");
  assert(rows[0].passed && !rows[1].passed);
  assert(!P.eligible(progress, catalog), "a shorter company programme does not unlock the full certificate");
});

test("a later anonymous pass cannot evict an account-bound receipt and no named award syncs", () => {
  const signed = P.empty(), guest = P.empty();
  signed.receipts.usage = token({ u: "alice", iat: 10, c: "usage" });
  signed.award = token({ p: "program", n: "Lou Marin" });
  guest.receipts.usage = token({ iat: 50, c: "usage" });
  const result = P.reconcile(signed, guest, true, "alice");
  assert.equal(result.receipts.usage, signed.receipts.usage);
  assert.equal(P.parse(P.serialize(result)).award, signed.award);
  assert(!("award" in P.shared(result)));
  for (const lang of ["fr", "en"]) {
    const forAward = awardText(lang, key => key, { title: "Test" });
    assert.equal(forAward("cert.sub"), "Test");
    assert(!/examen|exam|certificat/i.test(forAward("cert.heading")));
  }
});

test("shared courses accept anonymous passes and the current member's passes, never someone else's", () => {
  const company = { self_service: true, courses: ["usage", "decouvrir", "consomme"] };
  const catalog = { courses: company.courses.map(id => ({ id, published: true, lessons: [{ id: "intro" }] })) };
  const progress = P.empty();
  for (const [i, id] of company.courses.entries())
    progress.receipts[id] = token({ k: "course", c: id, s: 8, n: 10, u: [undefined, "alice", "bob"][i] });
  const passes = (programme, account, byLink = true) => programmeSteps(programme, catalog, progress, account, byLink).map(s => s.passed);
  assert.deepEqual(passes(company), [true, false, false]);
  assert.deepEqual(passes(company, "alice"), [true, true, false]);
  assert.deepEqual(passes(company, "alice", false), [false, true, false]);
  assert.deepEqual(passes({ ...company, self_service: false }, "alice"), [false, true, false]);
  progress.receipts.usage = token({ k: "course", c: "wrong", s: 10, n: 10 });
  assert.deepEqual(passes(company), [false, false, false]);
});
