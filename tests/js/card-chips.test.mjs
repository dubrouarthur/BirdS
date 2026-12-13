// One chip row for every card (followups.js + widgets.widgetAsks): the card's own asks first, with a short
// capitalised label apart from the prompt it sends, at most three chips; no pie or sort on a series over time, no
// generic chart chips under a chart of a public source; chips for the company, places, pictures and a source down.
// Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { state } = await import("../../birds/web/static/core.js");
const { mods } = await import("../../birds/web/static/lazy.js");
const widgets = await import("../../birds/web/static/widgets.js");
const { breaksTimeline, cardItems, chartOfSource, chipItems, doneBefore, earlierAsks, renderChips, statsAsks, suggestions, timeLike } =
  await import("../../birds/web/static/followups.js");
mods.widgets = widgets; // the cards' module, as lazy.js loads it before any card is drawn
state.prefs.lang = "fr";

const labels = (items) => items.map((c) => c.label);

test("only displayed encyclopedia cards suggest related searches, preserving the original answer", () => {
  const parent = state.conv;
  const widgets = Object.freeze(["Hermès", "Hermès International"].map(name => Object.freeze({ type: "entity", name })));
  const ask = { role: "user", content: "Fais une présentation sur les produits de luxe Hermès." };
  const turn = { role: "assistant", status: "done", answer: Object.freeze({ content: "Voici les diapositives.", widgets }) };
  state.conv = { turns: [ask, turn] };
  try {
    assert.equal(renderChips(turn, () => {}), null);
    ask.content = "Affiche la fiche encyclopédique d’Hermès International.";
    const chips = renderChips(turn, () => {}).querySelectorAll(".mchip");
    assert.ok(chips.length);
    assert.ok(chips.every(el => el.textContent.includes("Hermès International")));
    assert.equal(turn.answer.widgets, widgets);
  } finally { state.conv = parent; }
});

test("a series over time is never offered a pie nor a sort by value; categories keep them", () => {
  assert.ok(timeLike(["2010", "2011", "2025"]));
  assert.ok(timeLike(["2026-06-02", "2026-11-24"]));
  assert.ok(timeLike(["janvier", "février", "mars"]));
  assert.ok(!timeLike(["Paris", "Lyon"]));
  assert.ok(timeLike(["janv. 2026", "Sept 2026", "Aug", "décembre"]));
  // categories that only start like a month are categories (they keep their pie and their sort)
  assert.ok(!timeLike(["Marseille", "Mayotte"]));
  assert.ok(!timeLike(["Decathlon", "Octave", "Mardi"]));
  const years = suggestions({ charts: [{ type: "line", rows: [["2010", 1], ["2011", 2], ["2012", 3]] }] });
  assert.ok(!labels(years).includes("En camembert"));
  assert.ok(!labels(years).includes("Trie par valeur"));
  // UX audit 03/12/2026: still 2 chips over time (CLAUDE.md: 2-3 next steps), the other timeline form
  assert.deepEqual(labels(years), ["En barres", "Ajoute une série"]);
  const months = suggestions({ charts: [{ type: "bar", rows: [["janvier", 120], ["février", 135], ["mars", 160]] }] });
  assert.deepEqual(labels(months), ["En courbe", "Ajoute une série"]);
  const sales = suggestions({ charts: [{ type: "bar", rows: [["Nord", 120], ["Sud", 90], ["Est", 70]] }] });
  assert.deepEqual(labels(sales), ["En camembert", "Ajoute une série", "Trie par valeur"]);
});

test("Bird's own pie or sort under a series over time is dropped (model or demo script); categories keep it", () => {
  const pie = { label: "En camembert", prompt: "Mets ce graphique en camembert." };
  const sort = { label: "Trie par valeur", prompt: "Trie le graphique par valeur décroissante." };
  const other = { label: "Ajoute l'Allemagne", prompt: "Ajoute l'Allemagne au graphique." };
  const gdp = { type: "line", source: "data", data_source: { label: "Banque mondiale" },
    rows: [["2010", 1], ["2011", 2], ["2025", 3]] };
  assert.ok(breaksTimeline(pie, { charts: [gdp] }) && breaksTimeline(sort, { charts: [gdp] }));
  assert.ok(!breaksTimeline(other, { charts: [gdp] }));
  assert.deepEqual(labels(chipItems({ charts: [gdp], suggestions: [pie, sort, other] })), ["Ajoute l'Allemagne"]);
  const en = { label: "As a pie chart", prompt: "Show this chart as a pie chart." };
  const enSort = { label: "Sort by value", prompt: "Sort the chart by value, highest first." };
  assert.deepEqual(chipItems({ charts: [gdp], suggestions: [en, enSort] }), []);
  const sales = { type: "bar", rows: [["Nord", 120], ["Sud", 90], ["Est", 70]] };
  assert.deepEqual(labels(chipItems({ charts: [sales], suggestions: [pie, sort] })), ["En camembert", "Trie par valeur", "Ajoute une série"]);
});

test("a chart of a public source (open data, markets, statistics) gets no generic chart chips", () => {
  const gdp = { type: "line", source: "data", data_source: { label: "Banque mondiale" }, rows: [["2010", 1], ["2025", 2]] };
  assert.ok(chartOfSource(gdp));
  assert.deepEqual(suggestions({ charts: [gdp] }), []);
});

test("a public statistics chart with no card ends with its own next steps (audit 4: it had none)", () => {
  const years = Array.from({ length: 16 }, (_, i) => [String(2010 + i), 2600 + i, 5800 - i]);
  const gdp = { type: "line", title: "PIB, France, Japon (2010 – 2025)", columns: ["Année", "France", "Japon"],
    rows: years, source: "data", data_source: { label: "Banque mondiale" } };
  const row = suggestions({ charts: [gdp] });
  assert.deepEqual(labels(row), ["Ajoute l'Allemagne", "Depuis 2000", "En barres"]);
  assert.equal(row[0].prompt, "PIB : France, Japon, Allemagne depuis 2010"); // a request get_statistics reads
  assert.equal(row[1].prompt, "PIB : France, Japon depuis 2000");
  // under the cards' chip row too (chipItems), and never a pie nor a sort of the timeline
  assert.ok(!labels(chipItems({ charts: [gdp] })).some((l) => /camembert|Trie/.test(l)));
  assert.equal(labels(chipItems({ charts: [gdp] })).length, 3);
  // a town's population (INSEE): no country to add, no earlier start before 2000; the other form only
  const pop = { type: "line", title: "Population, Roubaix (1968 – 2021)", columns: ["Année", "Roubaix"],
    rows: [["1968", 114547], ["1990", 97746], ["2021", 98089]], source: "data" };
  assert.deepEqual(labels(statsAsks(pop)), ["En barres"]);
  state.prefs.lang = "en";
  const en = statsAsks({ ...gdp, title: "GDP, France, Japan (2010 – 2025)", columns: ["Year", "France", "Japan"] });
  state.prefs.lang = "fr";
  assert.deepEqual(en.map((a) => a.prompt), ["GDP: France, Japan, Germany since 2010", "GDP: France, Japan since 2000",
    "Show this chart as bars."]);
});

test("the quote card's asks are the chips, labelled short and capitalised, and the chart chips go", () => {
  const quote = { type: "quote", items: [{ name: "Bitcoin" }], asks: ["Bitcoin sur 1 an", "compare Bitcoin avec Ethereum"] };
  const chart = { type: "line", rows: [["2026-06-02", 1], ["2026-11-24", 2]] };
  const row = chipItems({ widgets: [quote], charts: [chart] });
  assert.deepEqual(labels(row), ["Bitcoin sur 1 an", "Comparer avec Ethereum"]);
  assert.equal(row[1].prompt, "compare Bitcoin avec Ethereum"); // the prompt sent is the tool's, unchanged
  assert.ok(!labels(row).some((l) => /camembert|Trie|série/.test(l)));
});

test("the card's asks come first, at most two beside Bird's own next steps, three chips in all", () => {
  const cal = { type: "calendar", mode: "month", year: 2027, month: 5, zone: { code: "metropole", label: "Métropole" },
    holidays: [{ d: "2027-05-01", name: "1er mai" }] };
  const own = cardItems({ widgets: [cal] });
  assert.ok(own.length >= 2 && own.every((c) => c.kind === "card"));
  const row = chipItems({ widgets: [cal], suggestions: [{ label: "Ponts de mai", prompt: "Quels ponts poser en mai 2027 ?" }] });
  assert.equal(row.length, 3);
  assert.deepEqual(labels(row).slice(0, 2), labels(own).slice(0, 2));
  assert.equal(row[2].label, "Ponts de mai");
  // the request just played is never offered again under its own result
  assert.ok(!chipItems({ widgets: [cal] }, own[0].prompt).some((c) => c.prompt === own[0].prompt));
});

test("company, places, a source down and pictures get their own chips", () => {
  const company = chipItems({ widgets: [{ type: "company", name: "AIRBUS", siren: "383474814", public: true }] });
  assert.deepEqual(labels(company), ["Comparer avec…", "Actualités"]);
  assert.equal(company[0].kind, "fill"); // the user names the other company
  assert.equal(company[0].prompt, "Compare AIRBUS avec ");
  const places = chipItems({ widgets: [{ type: "places", mode: "near", center: { name: "Gare de Lyon" },
    places: [{ n: 1, name: "Le Train Bleu", address: "Place Louis-Armand", distance_m: 120 }] }] });
  assert.equal(places[0].label, "Itinéraire vers le plus proche");
  assert.equal(places[0].prompt, "Trajet à pied de Gare de Lyon au Train Bleu (Place Louis-Armand)");
  assert.ok(labels(places).includes("La météo là-bas"));
  // « du Havre », « des Halles », « aux Deux Magots »: never « de Le … », « à Les … »
  const around = (from, name, d = 300) => chipItems({ widgets: [{ type: "places", mode: "near", center: { name: from },
    places: [{ n: 1, name, distance_m: d }] }] })[0].prompt;
  assert.equal(around("Le Havre", "Les Deux Magots"), "Trajet à pied du Havre aux Deux Magots");
  assert.equal(around("Les Halles", "La Coupole", 4000), "Trajet en voiture des Halles à La Coupole");
  const down = chipItems({ widgets: [{ type: "unavailable", tool: "get_weather", ask: "météo à Lyon demain", summary: "x" }] });
  assert.deepEqual(down.map((c) => [c.label, c.prompt.replace(/\s/g, " ")]), [["Chercher sur le web", "Cherche sur le web : météo à Lyon demain"]]);
  assert.deepEqual(chipItems({ widgets: [{ type: "unavailable", tool: "web_search", ask: "x", summary: "y" }] }), []);
  const pics = chipItems({ picture_subject: "Mont-Saint-Michel", web_images: [{ src: "/static/demo/msm-1.webp" }] });
  assert.deepEqual(labels(pics), ["Plus de photos", "Fiche : Mont-Saint-Michel"]);
});

test("a long search keeps its chips: a short label of its own, the whole request as the prompt", () => {
  const tenders = cardItems({ widgets: [{ type: "tenders", query: "maintenance informatique", days: 30, where: "" }] });
  assert.deepEqual(labels(tenders), ["Publiés cette semaine", "Publiés aujourd'hui"]);
  assert.equal(tenders[0].prompt, "Appels d'offres maintenance informatique publiés cette semaine");
  const papers = cardItems({ widgets: [{ type: "papers", query: "batteries sodium-ion", order: "relevance" }] });
  assert.deepEqual(labels(papers), ["Les plus cités", "Les plus récents"]);
});

test("English parity", () => {
  state.prefs.lang = "en";
  try {
    const company = chipItems({ widgets: [{ type: "company", name: "AIRBUS", siren: "383474814" }] });
    assert.deepEqual(labels(company), ["Compare with…", "News"]);
    const quote = chipItems({ widgets: [{ type: "quote", asks: ["compare Bitcoin with Ethereum"] }] });
    assert.deepEqual(labels(quote), ["Compare with Ethereum"]);
  } finally {
    state.prefs.lang = "fr";
  }
});

test("the full-screen map's focus trap counts a place's « ⋯ » menu (a <summary>) as a tab stop", () => {
  // without it, Tab from the last place's menu left the modal map for <body> on a phone (maps.spec)
  assert.match(widgets.FOCUSABLE, /details > summary/);
  // a tiny tree: a link, then a place's menu (closed: its summary is the last stop, never the links it hides)
  const node = (tag, parent, extra = {}) => {
    const el = {
      tag, parentElement: parent, open: false, rects: 1, ...extra,
      matches: (sel) => sel === tag,
      getClientRects: () => ({ length: el.rects }),
      closest(sel) {
        if (sel === "[hidden],[inert]") return null;
        for (let n = el; n; n = n.parentElement) if (n.tag === sel) return n;
        return null;
      },
    };
    return el;
  };
  const root = node("section", null);
  const link = node("a", root);
  const menu = node("details", root);
  const summary = node("summary", menu);
  const copy = node("button", menu); // Chromium gives it boxes even while the menu is closed
  root.querySelectorAll = () => [link, summary, copy];
  assert.deepEqual(widgets.focusables(root), [link, summary]);
  menu.open = true;
  assert.deepEqual(widgets.focusables(root), [link, summary, copy]);
});

// owner report 02/12/2026: « cest quoi un maine coon », « Trouve des photos de Maine Coon sur internet. », then
// « C'est quoi Maine Coon ? »: the card's chips offered the photos again
test("a chip already done earlier in the conversation is not offered again (photos, card, news)", () => {
  const card = { type: "entity", name: "Maine Coon", kind: "other" };
  const turns = [
    { ask: "cest quoi un maine coon", answer: { content: "Un chat." } },
    { ask: "Trouve des photos de Maine Coon sur internet.", answer: { picture_subject: "Maine Coon", web_images: [{}] } },
  ];
  const earlier = earlierAsks(turns);
  const row = labels(chipItems({ widgets: [card] }, "C'est quoi Maine Coon ?", earlier));
  assert.ok(!row.some((l) => /photos/i.test(l)), row.join(" | "));
  assert.ok(row.some((l) => /Actualités/.test(l)));
  // without the photos turn, the card keeps its photos chip
  assert.ok(labels(chipItems({ widgets: [card] }, "C'est quoi Maine Coon ?", earlierAsks(turns.slice(0, 1))))
    .some((l) => /photos/i.test(l)));
  // pictures shown earlier by the harness itself (no photo word typed: « une image » after a topic)
  const shown = earlierAsks([{ ask: "une image", answer: { picture_subject: "Maine Coon", web_images: [{}] } }]);
  assert.ok(doneBefore({ label: "Photos", prompt: "Montre-moi des photos de Maine Coon" }, shown));
  // another subject's photos stay
  assert.ok(!doneBefore({ label: "Photos", prompt: "Montre-moi des photos de Sacré de Birmanie" }, earlier));
  // the card shown earlier: « Fiche : X » under later photos of X is not offered
  const cardShown = earlierAsks([{ ask: "C'est quoi Maine Coon ?", answer: { widgets: [card] } }]);
  assert.ok(doneBefore({ label: "Fiche : Maine Coon", prompt: "C'est quoi Maine Coon ?" }, cardShown));
});

test("a drawing's « Une autre version » is offered again under its own result; its other asks are not", () => {
  const w = { type: "draw", nodes: ["svg", {}], asks: ["Une autre version", "Passe en style crayon", "Fais-le dormir"] };
  const got = labels(chipItems({ widgets: [w] }, "Une autre version", ["dessine un chat", "Passe en style crayon"]));
  assert.ok(got.includes("Une autre version"), got.join(" | "));
  assert.ok(!got.includes("Passe en style crayon"), got.join(" | "));
});
