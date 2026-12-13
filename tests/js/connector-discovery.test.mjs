import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { rank, popular } from "../../birds/web/static/connector-discovery.js";

const { categories, connectors } = JSON.parse(readFileSync(new URL("../../birds/web/studio/connectors.json", import.meta.url), "utf8"));

function matching(query, lang = "fr") {
  return connectors.map((c) => {
    const category = categories.find((cat) => cat.id === c.category)[lang];
    const search = [c.name, c.publisher, c.description[lang], c.example[lang], category].join(" ");
    return { id: c.id, score: rank({ name: c.name, url: c.url, search }, query) };
  }).filter((c) => c.score >= 0).sort((a, b) => b.score - a.score).map((c) => c.id);
}

test("only the six editorial picks have a weight and matching requires their exact address", () => {
  const featured = connectors.filter((c) => popular(c.url)).sort((a, b) => popular(b.url) - popular(a.url));
  assert.deepEqual(featured.map((c) => c.id), ["notion", "canva", "github", "dropbox", "calendly", "miro"]);
  for (const { url } of featured) {
    assert.equal(popular(url + "?from=other"), 0);
    assert.equal(popular(url + "/other"), 0);
  }
  assert.equal(popular(undefined), 0);
});

test("service names come before mentions, abbreviations are handled without crossing sites", () => {
  for (const { id, name } of connectors) assert.equal(matching(name)[0], id, name);
  assert.equal(matching("Wix")[0], "wix");
  assert.equal(matching("Wixel")[0], "wixel");
  assert.equal(matching("calcom")[0], "calcom");
  assert.equal(matching("git hub")[0], "github");
  assert.deepEqual(matching("fichier sur Dropbox"), ["dropbox"]);
  assert.deepEqual(matching("fichier sur Gmail"), []);
  assert.equal(rank({ name: "Test", url: "https://mcp.canva.com/mcp/other" }, "diaporama"), -1);
});

test("the new catalogue services are discoverable by task", () => {
  for (const [q, id] of [
    ["base de données Notion", "notion-docs"], ["automatisation webhook", "zapier-docs"],
    ["publishing MDX", "mintlify-docs"], ["dataset schema", "wikimedia-docs"],
    ["livres d’art", "artbook-society"], ["photography", "artbook-society"],
    ["liste de lecture", "most-recommended-books"], ["reading lists", "most-recommended-books"],
    ["tableau blanc", "mural"], ["organigramme", "lucid"], ["tâches", "basecamp"],
    ["réseaux sociaux", "buffer"], ["motion design", "lottiefiles"], ["website", "framer"],
    ["cms", "contentful"], ["database", "prisma"], ["frontend", "svelte"],
    ["CRM", "attio"],
  ]) assert.ok(matching(q).includes(id), id);
});

test("short requests in French and English match the tool's purpose", () => {
  assert.deepEqual(matching("trouver un fichier sur Dropbox"), ["dropbox"]);
  assert.deepEqual(matching("prendre un rendez-vous").sort(), ["calcom", "calendly"]);
  assert.deepEqual(matching("RDV").sort(), ["calcom", "calendly"]);
  assert.deepEqual(matching("Book an appointment", "en").sort(), ["calcom", "calendly"]);
  for (const query of ["faire une présentation", "Créer un DIAPORAMA", "diapositives", "make a presentation"]) {
    assert.deepEqual(matching(query).slice(0, 3).sort(), ["canva", "gamma", "wixel"], query);
  }
  assert.ok(matching("retrouver mes notes de réunion").includes("granola"));
  assert.equal(matching("faire un calcul")[0], "wolfram");
  assert.equal(matching("search my files", "en")[0], "dropbox");
  assert.equal(matching("file", "en")[0], "dropbox");
  assert.equal(matching("LottieFiles", "en")[0], "lottiefiles");
  assert.equal(matching("e-mail transactionnel")[0], "resend");
  assert.equal(matching("formulaire d’inscription Jotform")[0], "jotform");
});

test("empty, repeated and irrelevant terms do not distort the initial order or widen results", () => {
  const names = connectors.map((c) => c.id);
  for (const q of ["", "  ", "…", "une", "je veux trouver"]) assert.deepEqual(matching(q), names);
  assert.deepEqual(matching("formulaire formulaire"), matching("formulaire"));
  assert.deepEqual(matching("impossible123"), []);
  assert.deepEqual(matching("documentation cloudflare"), ["cloudflare-docs"]);
});
