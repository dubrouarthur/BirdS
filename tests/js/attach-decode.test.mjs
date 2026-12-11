// An attached text file is decoded whatever its encoding (owner's report, 04/12/2026: a UTF-16 logbook export came
// out as « D□a□t□e » because the app read it with file.text(), UTF-8 only). The same synthetic fixtures as
// tests/test_logbook_encoding.py. Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { decodeText } = await import("../../birds/web/static/attach.js");
const { fmtValue } = await import("../../birds/web/static/charts2.js");

const DATA = new URL("../fixtures/data/", import.meta.url);
const HEADER =
  "Date;Lieu Départ;Heure Départ;Lieu Arrivée;Heure Arrivée;Type Appareil;Immatriculation;Monomoteur;Multimoteur;" +
  "Temps Total;Nom CDB;Atterrissages Jour;Atterrissages Nuit;Temps Nuit;Temps IFR;Temps CDB;Temps Copilote;" +
  "Temps Double Commande;Temps Instructeur;Simulateur Date;Simulateur Type;Simulateur Temps;Remarques";
const FILES = [
  "carnet_vol_synthetique_utf16le_bom.csv",
  "carnet_vol_synthetique_utf16le.csv",
  "carnet_vol_synthetique_utf8_bom.csv",
  "carnet_vol_synthetique_cp1252.csv",
];

test("every encoding of the logbook decodes to the same text, with its 23 column names", () => {
  const texts = FILES.map((f) => decodeText(new Uint8Array(readFileSync(new URL(f, DATA)))));
  for (const [i, text] of texts.entries()) {
    assert.equal(text.split(/\r?\n/)[0], HEADER, FILES[i]);
    assert.ok(!text.includes("\0") && !text.startsWith("﻿"), FILES[i]);
    assert.equal(text, texts[0], FILES[i]);
  }
  assert.equal(texts[0].split(/\r?\n/).filter(Boolean).length, 122); // header + 121 flights
});

function encode16(text, little) {
  const out = new Uint8Array(text.length * 2);
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    out[2 * i + (little ? 0 : 1)] = c & 0xff;
    out[2 * i + (little ? 1 : 0)] = c >> 8;
  }
  return out;
}

function encode32(text, little) {
  const cps = [...text].map((c) => c.codePointAt(0));
  const view = new DataView(new ArrayBuffer(cps.length * 4));
  cps.forEach((c, i) => view.setUint32(i * 4, c, little));
  return new Uint8Array(view.buffer);
}

const cat = (...parts) => {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) out.set(p, at), (at += p.length);
  return out;
};

test("BOM-less UTF-16 (LE and BE), UTF-32 with a BOM, decomposed accents", () => {
  const text = "Date;Lieu Départ;Temps Total\n05/03/2023;LFPN;01:25\n";
  assert.equal(decodeText(encode16(text, true)), text);
  assert.equal(decodeText(encode16(text, false)), text);
  assert.equal(decodeText(cat(Uint8Array.of(0xfe, 0xff), encode16(text, false))), text);
  assert.equal(decodeText(cat(Uint8Array.of(0xff, 0xfe, 0, 0), encode32(text, true))), text);
  assert.equal(decodeText(cat(Uint8Array.of(0, 0, 0xfe, 0xff), encode32(text, false))), text);
  assert.equal(decodeText(new TextEncoder().encode("Départ")), "Départ"); // NFC
  assert.equal(decodeText(new TextEncoder().encode("plain ascii, é")), "plain ascii, é");
});

test("hours are shown as a pilot writes them", () => {
  assert.equal(fmtValue(10625 / 60, "h", "fr"), "177 h 05");
  assert.equal(fmtValue(123.75, "h", "fr"), "123 h 45");
  assert.equal(fmtValue(12, "h", "fr"), "12 h");
  assert.equal(fmtValue(1234.25, "h", "fr"), "1 234 h 15");
  assert.equal(fmtValue(1234.25, "h", "en"), "1,234 h 15");
  assert.equal(fmtValue(-1.5, "h", "fr", true), "-1 h 30");
});

test("BOM-less UTF-16 in any script, a UTF-16 text saved again as UTF-8, a legacy 8-bit file (review 04/12/2026)", () => {
  const le = (t) => new Uint8Array(Buffer.from(t, "utf16le"));
  const be = (t) => {
    const b = Buffer.from(t, "utf16le");
    for (let i = 0; i + 1 < b.length; i += 2) [b[i], b[i + 1]] = [b[i + 1], b[i]];
    return new Uint8Array(b);
  };
  for (const t of ["Дата;Место вылета;Время\n01.02.2025;Москва;1:25\n", "日本語のテキスト;東京\n",
    "Date;Note\n01/02;✓ fait\n", "Date;Lieu Départ\n" + "αβγδεζηθ".repeat(20) + "\n"]) {
    assert.equal(decodeText(le(t)), t);
    assert.equal(decodeText(be(t)), t);
  }
  // « ÿþD\0a\0t\0e\0 » : UTF-16 read as 8-bit and saved as UTF-8, recovered whole (as clean_text on the server)
  const garbled = "ÿþ" + Array.from("Date;Lieu Départ\n", (c) => c + "\0").join("");
  assert.equal(decodeText(new Uint8Array(Buffer.from(garbled, "utf8"))), "Date;Lieu Départ\n");
  // plain Windows-1252 stays Windows-1252
  assert.equal(decodeText(new Uint8Array(Buffer.from("Pr\xe9nom;Ville\n\xc9lodie;Orl\xe9ans\n", "latin1"))),
    "Prénom;Ville\nÉlodie;Orléans\n");
});

test("a file only Bird's remote computer opens is accepted when the deployment has that computer", async () => {
  const { computerFile, readDocument, kindOf } = await import("../../birds/web/static/attach.js");
  const health = { computer_files: ["zip", "sqlite", "odt"] };
  assert.ok(computerFile("Relevés.ZIP", health) && computerFile("base.sqlite", health));
  assert.ok(!computerFile("a.zip", { computer_files: [] }) && !computerFile("a.zip", null) && !computerFile("a.exe", health));
  assert.equal(kindOf("a.zip").label, "Archive");
  const file = { name: "a.zip", size: 4, type: "application/zip", arrayBuffer: async () => new Uint8Array([80, 75, 3, 4]).buffer };
  assert.equal((await readDocument(file)).error, "att.doc.type"); // no remote computer here: refused as before
});

test("a file kind with a common name has its label in both languages (« Texte » showed on the English card)", async () => {
  const { KINDS } = await import("../../birds/web/static/attach.js");
  const { STRINGS } = await import("../../birds/web/static/i18n.js");
  const keyed = Object.values(KINDS).filter((k) => k.key);
  assert.ok(keyed.length >= 5 && KINDS.txt.key === "att.kind.text");
  for (const k of keyed) {
    assert.equal(STRINGS.fr[k.key], k.label); // the French string is the label other callers still read
    assert.ok(STRINGS.en[k.key] && STRINGS.en[k.key] !== k.label, k.key);
  }
  assert.ok(STRINGS.fr["att.chars"].includes("{n}") && STRINGS.en["att.chars"].includes("{n}"));
});
