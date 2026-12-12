// The pictures of a code page in the browser (canvas-code.js): the preview gets each picture file as a data: address
// (it has no network), the .zip carries the picture files and CREDITS.md, and the chips never offer the pictures the
// page already shows (followups.js). Same rules as birds/canvas/codemedia.py. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import * as cc from "../../birds/web/static/canvas-code.js";
import { chipItems, justDone, suggestions } from "../../birds/web/static/followups.js";

state.prefs.lang = "fr";

const page = {
  kind: "code",
  title: "Châteaux",
  media: {
    w1: { file: "images/chambord.jpg", alt: "Chambord", credit: "Photo : Jean Dupont — CC BY-SA 4.0", licence: "CC BY-SA 4.0", source: "https://commons.wikimedia.org/wiki/File:Chambord.jpg" },
    w2: { file: "../evil.jpg", alt: "x" },
    w3: { alt: "a deck picture, no file" },
  },
  code: {
    files: [
      {
        name: "index.html",
        lang: "html",
        text: '<html><head><link rel="stylesheet" href="style.css"></head><body><img src="images/chambord.jpg" alt="Chambord"><img src="./images/chambord.jpg"><p>images/chambord.jpg</p></body></html>',
      },
      { name: "style.css", lang: "css", text: ".hero{background:url(images/chambord.jpg)}" },
    ],
  },
};

test("only picture files of the right shape are the page's", () => {
  assert.deepEqual([...cc.assetNames(page)], [["images/chambord.jpg", "w1"]]);
});

test("the preview shows the page's pictures as data: addresses, never a network address", () => {
  const uri = "data:image/jpeg;base64,AAAA";
  const b = cc.bundle(page, { assets: new Map([["images/chambord.jpg", uri]]) });
  assert.equal(b.html.split(uri).length - 1, 3); // the two <img> and the CSS url(), inlined
  assert.ok(b.html.includes("<p>images/chambord.jpg</p>")); // a text that names the file stays text
  const none = cc.bundle(page, {});
  assert.ok(none.html.includes('src="images/chambord.jpg"')); // no bytes here: left as is (the frame's placeholder)
});

test("the .zip carries the picture files and CREDITS.md", () => {
  const credits = cc.creditsFile(page);
  assert.equal(credits.name, "CREDITS.md");
  assert.match(credits.text, /images\/chambord\.jpg/);
  assert.match(credits.text, /Jean Dupont/);
  assert.match(credits.text, /commons\.wikimedia\.org/);
  assert.equal(cc.creditsFile({ media: {} }), null);
  const bytes = cc.b64Bytes("/9j/4AAQ");
  const z = cc.zip([...cc.filesOf(page), { name: "images/chambord.jpg", bytes }, credits]);
  const text = new TextDecoder("latin1").decode(z);
  assert.ok(text.includes("images/chambord.jpg") && text.includes("CREDITS.md"));
  assert.ok(z.length > bytes.length);
});

test("the canvas ZIP never claims free-licence credits for files from an imported repository", () => {
  const imported = { ab0001: { kind: "user", file: "images/private.jpg" } };
  assert.equal(cc.creditsFile({ media: imported }), null);
  assert.deepEqual(cc.creditsFile({ media: { ...page.media, ...imported } }), cc.creditsFile(page));
});

test("a page without pictures is offered « Ajouter des images », a page with pictures never is", () => {
  const hints = { web: true, lang: "html", dark: true, mobile: true, js: true, a11y: true, motion: true };
  const without = suggestions({ canvas: { kind: "code", aid: "a1", hints: { ...hints, images: false } } });
  assert.ok(without.some((c) => c.label === "Ajouter des images"));
  const withPics = { canvas: { kind: "code", aid: "a1", hints: { ...hints, images: true } } };
  assert.ok(!suggestions(withPics).some((c) => /images/i.test(c.label)));
  // live 02/12/2026: right after « ajoute des images », Bird's own chip « Ajoute des images aux châteaux »
  const own = { label: "Ajoute des images aux châteaux", prompt: "Ajoute des images aux châteaux de la page." };
  assert.ok(justDone(withPics, own));
  const items = chipItems({ ...withPics, suggestions: [own, { label: "Thème bleu", prompt: "Change le thème en bleu." }] }, "ajoute des images");
  assert.ok(!items.some((c) => /images/i.test(c.label)));
  assert.ok(items.some((c) => c.label === "Thème bleu"));
  assert.ok(!justDone({ canvas: { kind: "code", hints: { ...hints, images: false } } }, own));
});

test("live 04/12/2026: a page's own chips lead, pictures first; a page with pictures offers the top one and a gallery", () => {
  const hints = { web: true, lang: "html", dark: true, mobile: true, js: true, a11y: false, motion: false };
  const mails = [
    { label: "Fais un brouillon de mail de lancement", prompt: "Fais un brouillon de mail de lancement." },
    { label: "Fais un brouillon de mail de relance", prompt: "Fais un brouillon de mail de relance." },
  ];
  const bare = { canvas: { kind: "code", aid: "a1", hints: { ...hints, images: false, pictures: 0 } }, suggestions: mails };
  const row = chipItems(bare, "Crée un mini-site sur biarritz avec des images");
  assert.equal(row[0].label, "Ajouter des images");
  assert.equal(row.length, 3);
  const shown = { canvas: { kind: "code", aid: "a1", hints: { ...hints, images: true, pictures: 3, gallery: false } } };
  assert.deepEqual(suggestions(shown).map((c) => c.label).slice(0, 2), ["Changer l'image du haut", "Ajouter une galerie"]);
  const gathered = { canvas: { kind: "code", aid: "a1", hints: { ...hints, images: true, pictures: 3, gallery: true } } };
  assert.ok(!suggestions(gathered).some((c) => c.label === "Ajouter une galerie"));
});

test("CREDITS.md links each licence to its deed, as the page's credit footer does (codemedia.deed)", () => {
  assert.equal(cc.licenceDeed("CC BY-SA 4.0"), "https://creativecommons.org/licenses/by-sa/4.0/deed.fr");
  assert.equal(cc.licenceDeed("CC BY 2.0", true), "https://creativecommons.org/licenses/by/2.0/deed.en");
  assert.equal(cc.licenceDeed("Domaine public"), "https://creativecommons.org/publicdomain/mark/1.0/deed.fr");
  assert.equal(cc.licenceDeed("CC0"), "https://creativecommons.org/publicdomain/zero/1.0/deed.fr");
  assert.equal(cc.licenceDeed("Tous droits réservés"), "");
  assert.match(cc.creditsFile(page).text, /creativecommons\.org\/licenses\/by-sa\/4\.0\/deed\.fr/);
});
