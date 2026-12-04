// Unit tests of the small modules (modules.js) and the follow-up chips (followups.js): pure functions only.
// Run: node --test tests/js/*.mjs  (pytest runs it too: tests/test_modules_web.py).
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import { calcCompute, checklistMarkdown, layoutGraph, parseCell, sortRows } from "../../birds/web/static/modules.js";
import * as followups from "../../birds/web/static/followups.js";
import { chipItems, cleanSuggestions, hasNumericTable, suggestions, transforms } from "../../birds/web/static/followups.js";

state.prefs.lang = "fr";

test("graph layout: deterministic, inside the box, linked nodes closer than unlinked ones", () => {
  const nodes = ["a", "b", "c", "d", "e", "f"].map((id) => ({ id }));
  const edges = [{ s: "a", t: "b" }, { s: "b", t: "c" }, { s: "d", t: "e" }];
  const p1 = layoutGraph(nodes, edges, { width: 640, height: 400 });
  const p2 = layoutGraph(nodes, edges, { width: 640, height: 400 });
  assert.deepEqual(p1, p2);
  for (const [x, y] of Object.values(p1)) assert.ok(x >= 40 && x <= 600 && y >= 24 && y <= 376);
  const d = (u, v) => Math.hypot(p1[u][0] - p1[v][0], p1[u][1] - p1[v][1]);
  assert.ok(d("a", "b") < d("a", "f") && d("d", "e") < d("d", "f"));
  assert.deepEqual(Object.keys(layoutGraph([{ id: "x" }], [])), ["x"]);
  // a connected graph stays spread once the forces cool (the centre pull used to fold it onto the centre)
  const ring = ["e0", "e1", "e2", "e3", "e4", "e5", "e6"].map((id) => ({ id }));
  const links = [["e1", "e0"], ["e2", "e3"], ["e4", "e5"], ["e3", "e6"], ["e6", "e5"], ["e2", "e6"]].map(([s, t]) => ({ s, t }));
  const p = layoutGraph(ring, links, { width: 640, height: 360 });
  const ids = Object.keys(p);
  let near = Infinity;
  for (let i = 0; i < ids.length; i++)
    for (let j = i + 1; j < ids.length; j++)
      near = Math.min(near, Math.hypot(p[ids[i]][0] - p[ids[j]][0], p[ids[i]][1] - p[ids[j]][1]));
  assert.ok(near > 45, `nodes too close: ${near}`);
  // a graph that grows: the nodes already placed start where they were and stay near
  const seed = new Map([["e0", [100, 100]], ["e1", [180, 100]]]);
  const q = layoutGraph(ring, links, { width: 640, height: 360, iterations: 140, seed });
  assert.ok(Math.hypot(q.e0[0] - 100, q.e0[1] - 100) < 160);
});

test("matrix sort: numbers when every row has one, French formats read", () => {
  assert.equal(parseCell("1 450 €"), 1450);
  assert.equal(parseCell("4,5"), 4.5);
  assert.equal(parseCell("—"), null);
  const rows = [["A", "120 €"], ["B", "1 095 €"], ["C", "95 €"]];
  assert.deepEqual(sortRows(rows, 1, "asc"), [2, 0, 1]);
  assert.deepEqual(sortRows(rows, 1, "desc"), [1, 0, 2]);
  assert.deepEqual(sortRows([["b"], ["a"], ["c"]], 0), [1, 0, 2]);
});

test("calculator: the browser recomputes with the harness's formulas", () => {
  const loan = calcCompute({ kind: "loan" }, { principal: 200000, years: 20, rate: 3.5 });
  assert.equal(loan.payment.toFixed(2), "1159.92");
  assert.equal(loan.interest.toFixed(2), "78380.66");
  const vat = calcCompute({ kind: "vat", base: "ttc" }, { amount: 1440, rate: 20 });
  assert.equal(vat.ht.toFixed(2), "1200.00");
  assert.equal(calcCompute({ kind: "unit", dim: "temp", from: "°C", to: "°F" }, { value: 30 }).result, 86);
  assert.equal(calcCompute({ kind: "unit", dim: "len", factor: "1.609344" }, { value: 5 }).result.toFixed(4), "8.0467");
  assert.equal(calcCompute({ kind: "margin" }, { cost: 80, price: 120 }).rate.toFixed(2), "33.33");
  assert.equal(calcCompute({ kind: "change", down: true }, { base: 89.9, pct: 15 }).result.toFixed(3), "76.415");
});

test("checklist export keeps ticks, owners and due dates", () => {
  const w = { items: [{ text: "Planning", owner: "Thomas", due: "21/10" }, { text: "Devis" }] };
  assert.equal(checklistMarkdown(w, [true, false]), "- [x] Planning — Thomas (21/10)\n- [ ] Devis");
});

test("follow-up chips depend on what the answer is", () => {
  const weather = suggestions({ widgets: [{ type: "weather", day: "demain" }] });
  assert.deepEqual(weather.map((s) => s.prompt), ["et après-demain ?"]); // no « Restaurants autour » under a forecast
  // the card's own relative day (w.day is the ISO date): a forecast for tomorrow offers the day after, never « demain »
  const card = (day, day_kind) => suggestions({ widgets: [{ type: "weather", day, day_kind, place: { name: "Lyon" } }] });
  // Tuesday 24/11/2026: the day after, then the weekend (another day than both)
  assert.deepEqual(card("2026-11-24", "tomorrow").map((s) => [s.label, s.prompt]), [["Et après-demain ?", "et après-demain à Lyon ?"], ["Ce week-end", "et ce week-end à Lyon ?"]]);
  assert.deepEqual(card("2026-11-23", "today").map((s) => s.label), ["Et demain ?", "Ce week-end"]);
  // Friday 27/11: its next day IS the Saturday « ce week-end » resolves to (weather.resolve_day): one chip, no twins
  assert.deepEqual(card("2026-11-27", "date").map((s) => [s.label, s.prompt]), [["Et le lendemain ?", "et le samedi 28 novembre à Lyon ?"]]);
  // a card on a Saturday or a Sunday (« météo à Lyon » on a weekend day, or « Ce week-end » just clicked): never
  // « Ce week-end » again, it would redraw the same card
  assert.deepEqual(card("2026-11-28", "today").map((s) => s.label), ["Et demain ?"]);
  assert.deepEqual(card("2026-11-29", "date").map((s) => s.label), ["Et le lendemain ?"]);
  // the map: no « Itinéraire » (Bird gives no directions, the card links to a routing site); the weather of the
  // place the card is about, named in the request (« là-bas » alone resolves nowhere after a route or a list)
  const places = (w) => suggestions({ widgets: [{ type: "places", ...w }] });
  assert.ok(!places({ mode: "where", places: [{ name: "Gare de Lyon", address: "Paris" }] }).some((s) => /itin/i.test(s.prompt)));
  assert.deepEqual(places({ mode: "where", places: [{ name: "Tour Eiffel", address: "Paris" }] }).map((s) => s.prompt),
    ["et la météo à Tour Eiffel ?"]);
  assert.deepEqual(places({ mode: "near", near: "place Bellecour", center: { name: "Place Bellecour" },
    places: [{ name: "Boulangerie Maison MH", address: "Lyon" }] }).map((s) => s.prompt), ["et la météo à Place Bellecour ?"]);
  assert.deepEqual(places({ mode: "route", places: [{ name: "Gare de Lyon" }, { name: "Louvre" }] }).map((s) => s.prompt),
    ["et la météo à Louvre ?"]);
  assert.deepEqual(places({ mode: "list", places: [{ name: "Tour Eiffel", address: "x" }, { name: "Louvre", address: "y" }] }), []);
  // a mail: one step read in the mail itself, never the « Plus court · Plus formel · En anglais » passe-partout
  const mail = (body, subject = "") => suggestions({ draft_email: { to: "a@b.fr", subject, body } }).map((s) => s.label);
  assert.deepEqual(mail("Bonjour à tous, je vous invite à mon pot de départ vendredi à 18 h. À bientôt !"), ["En anglais"]);
  assert.deepEqual(mail("Hi Sam, thank you so much for your help with the launch. Best regards, Lea", "Thanks"), ["En français"]);
  assert.deepEqual(mail("Bonjour, ".repeat(80)), ["Plus court"]);
  assert.deepEqual(mail(""), []);
  // the owner's mail (04/12/2026): it says « tu » and names a day without an hour, so the formal version and the time
  // slot are real next steps, then the other language
  assert.deepEqual(mail("Bonjour,\n\nJe te propose de décaler notre réunion de lundi à mardi. Dis-moi si ce créneau te "
    + "convient.\n\nMerci,", "Report de notre réunion"), ["Plus formel", "Ajoute un créneau horaire", "En anglais"]);
  assert.deepEqual(mail("Bonjour à tous,\n\nJe vous propose de décaler la réunion à mardi 14 h.\n\nBien cordialement,"),
    ["En anglais"]);
  const table = suggestions({ content: "| Mois | CA |\n|---|---|\n| Janvier | 120 |\n| Février | 135 |" });
  assert.equal(table[0].prompt, "mets ça sous forme de graphique");
  // a table already drawn as a chart: the chart's own chips, never « En graphique »
  assert.ok(!suggestions({ content: "| Mois | CA |\n|---|---|\n| a | 1 |\n| b | 2 |", charts: [{}] })
    .some((x) => x.prompt === "mets ça sous forme de graphique"));
  const research = suggestions({ widgets: [
    { type: "research", topic: "hydrogène" },
    { type: "graph", nodes: [{ id: "a", label: "Air Liquide", type: "organisation" }, { id: "b", label: "Paris", type: "lieu" },
      { id: "c", label: "Hysetco", type: "organisation" }], edges: [{ s: "a", t: "c" }, { s: "c", t: "b" }] },
  ] });
  assert.deepEqual(research.map((s) => s.label), ["Approfondir Hysetco", "Approfondir Air Liquide"]);
  assert.equal(research[0].prompt, "Fais une recherche approfondie sur Hysetco");
  assert.deepEqual(suggestions({ content: "Bonjour, voici la réponse." }), []);
  // every element a turn shows gets at least two next steps (docs/UX.md, lot 2)
  const chart = suggestions({ content: "Voici le graphique.", charts: [{ type: "bar", rows: [["a", 1], ["b", 2], ["c", 3]] }] });
  assert.deepEqual(chart.map((s) => s.label), ["En camembert", "Ajoute une série", "Trie par valeur"]);
  assert.equal(chart[1].kind, "fill"); // the user gives the figures: a chip never makes them up
  assert.equal(suggestions({ charts: [{ type: "pie" }] })[0].label, "En courbe");
  // web sources: no « Compare avec une autre source » (names none), « Approfondis » only on a numbered point, named
  const web = [{ n: 1, kind: "web", url: "https://example.org" }];
  assert.deepEqual(suggestions({ content: "En bref [1].", sources: web }), []);
  const listed = suggestions({ content: "Trois pistes :\n1. **Énergie solaire** : en hausse [1]\n2. Éolien : stable", sources: web });
  assert.deepEqual(listed.map((s) => [s.label, s.prompt]), [["Approfondis « Énergie solaire »",
    "Approfondis le point 1 de ta réponse : Énergie solaire."]]);
  const fx = suggestions({ widgets: [{ type: "fx", amount: 100, from: "EUR", to: "USD" }] });
  assert.deepEqual(fx.map((s) => s.prompt), ["convertis 100 USD en EUR", "convertis 100 EUR en GBP"]);
  assert.ok(suggestions({ widgets: [{ type: "calc", kind: "percent_of" }] }).length >= 2);
  assert.ok(!hasNumericTable("| a | b |\n|---|---|\n| x | y |"));
});

test("Bird's question is never cut into chips any more (the bug of « Vous aide à intégrer… »)", () => {
  assert.equal(followups.clarifyOptions, undefined);
  const answer = { content: "Voici la diapositive.\n\nSouhaitez-vous que je vous aide à intégrer des images spécifiques ou à structurer la diapositive visuellement ?" };
  assert.deepEqual(chipItems(answer), []); // without Bird's own next steps: nothing, rather than fragments
  const withNext = { ...answer, suggestions: [
    { label: "Ajoute des images à la diapositive", prompt: "Ajoute des images libres de droits à la diapositive." },
    { label: "Structure la diapo en 3 blocs", prompt: "Structure la diapositive en trois blocs visuels." },
  ] };
  assert.deepEqual(chipItems(withNext).map((c) => [c.label, c.kind]), [
    ["Ajoute des images à la diapositive", "next"], ["Structure la diapo en 3 blocs", "next"]]);
});

test("Bird's next steps: cleaned (strings, lengths, three at most, no duplicate), widget chips fill in", () => {
  const long = "Compare les trois offres sur le prix et la durée d'engagement annuel";
  const got = cleanSuggestions([
    { label: long, prompt: "Compare les trois offres." },
    { label: "compare les trois offres", prompt: "Compare les trois offres !" },
    { label: "", prompt: "x" }, null, "texte", { label: 3, prompt: {} },
    { label: "Rédige le mail", prompt: "Rédige le mail d'annonce." },
    { label: "Fais un tableau", prompt: "Fais un tableau." }, { label: "Quatrième", prompt: "Quatrième." },
  ]);
  assert.equal(got.length, 3);
  assert.deepEqual(got.map((x) => x.label), ["compare les trois offres", "Rédige le mail", "Fais un tableau"]); // the long one dropped, not trimmed
  assert.deepEqual(cleanSuggestions("nope"), []);
  const weather = { widgets: [{ type: "weather", day: "2026-11-26", day_kind: "today" }], suggestions: [
    { label: "Prévois une tenue adaptée", prompt: "Que faut-il prévoir comme tenue pour demain à Lyon ?" }] };
  assert.deepEqual(chipItems(weather).map((c) => c.kind), ["next", "follow", "follow"]);
  // the chip just played is never offered again under its own result
  assert.deepEqual(chipItems(weather, "Et demain ?").map((c) => c.label), ["Prévois une tenue adaptée", "Ce week-end"]);
  const dup = { widgets: [{ type: "weather", day: "2026-11-26", day_kind: "today" }], suggestions: [{ label: "Et demain ?", prompt: "et demain ?" }] };
  assert.deepEqual(chipItems(dup).map((c) => c.label), ["Et demain ?", "Ce week-end"]);
});

test("Bird's chips and the widget chips never offer the same next step twice", () => {
  // recorded run of 28/11 (docs/measures/followups-2026-11-28-verify.json), v_wx_mrs: a Saturday card, Bird asks
  // for Sunday, the widget's « Et demain ? » is Sunday too
  const wx = { widgets: [{ type: "weather", day: "2026-11-28", day_kind: "today", place: { name: "Marseille" } }],
    suggestions: [{ label: "Donne la météo de dimanche à Marseille", prompt: "Donne la météo de dimanche à Marseille." },
      { label: "Compare avec Nice samedi", prompt: "Compare la météo de samedi à Marseille et à Nice." }] };
  assert.deepEqual(chipItems(wx).map((c) => c.label), ["Donne la météo de dimanche à Marseille", "Compare avec Nice samedi"]);
  // a comparison is another step: it never hides the next day
  const cmp = { ...wx, suggestions: [wx.suggestions[1]] };
  assert.deepEqual(chipItems(cmp).map((c) => c.label), ["Compare avec Nice samedi", "Et demain ?"]);
  // v_thanks_en: Bird's « Write the short version » and the widget's « Shorter » are one step
  const long = "Hi Sam, thank you so much for your help with the launch. ".repeat(12);
  const en = { draft_email: { to: "", subject: "Thanks", body: long },
    suggestions: [{ label: "Write the short version", prompt: "Write the short thank-you note." }] };
  assert.deepEqual(chipItems(en).map((c) => c.label), ["Write the short version"]);
  // a French mail: Bird's « Traduis-le en anglais » and the widget's « En anglais »
  const fr = { draft_email: { to: "", subject: "Pot", body: "Bonjour à tous, je vous invite à mon pot de départ." },
    suggestions: [{ label: "Traduis-le en anglais", prompt: "Traduis ce mail en anglais." }] };
  assert.deepEqual(chipItems(fr).map((c) => c.label), ["Traduis-le en anglais"]);
  // the word-set twin check of nextsteps._near_twin, in the browser
  assert.ok(followups.nearTwin("Mets ce graphique en camembert.", "Mets le graphique en camembert"));
  assert.ok(!followups.nearTwin("Trie le graphique par valeur décroissante.", "Mets ce graphique en camembert."));
  const chart = { charts: [{ type: "bar", rows: [["a", 1], ["b", 2], ["c", 3]] }],
    suggestions: [{ label: "Trie les barres par valeur", prompt: "Trie les barres du graphique de la plus haute à la plus basse." }] };
  assert.ok(!chipItems(chart).some((c) => c.label === "Trie par valeur"));
});

test("transforms: six one-click requests", () => {
  const tf = transforms();
  assert.equal(tf.length, 6);
  assert.equal(tf[0][1], "Raccourcis ta réponse précédente.");
});

test("a design chip that asks for the person's own values fills the composer, never sends an example", () => {
  // « Indique tes tarifs » once sent « Mes tarifs : Essentiel 9 €, Pro 29 €, Équipe 79 € » as the person's prices
  const got = cleanSuggestions([
    { label: "Indique tes tarifs", prompt: "Mes tarifs : ", kind: "fill" },
    { label: "Annuler", prompt: "Annule la dernière modification", kind: "send" },
  ]);
  assert.deepEqual(got, [
    { label: "Indique tes tarifs", prompt: "Mes tarifs : ", kind: "fill" },
    { label: "Annuler", prompt: "Annule la dernière modification" },
  ]);
  const items = chipItems({ content: "x", suggestions: got });
  assert.equal(items[0].kind, "fill");
  assert.equal(items[1].kind, "next");
  const canvas = suggestions({ canvas: { next: [{ label: "Indique les chiffres", prompt: "Les chiffres : ", kind: "fill" }] } });
  assert.equal(canvas[0].kind, "fill");
});
