// Unit tests of the rich answer renderer (markdown.js + richcode.js). Run: node --test tests/js/
// pytest runs them too (tests/test_web.py::test_rich_renderer_node_unit_tests).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { renderBlocks, renderMarkdown, stabilize, stripPlaceholders } from "../../birds/web/static/markdown.js";
import { highlight, langInfo, sniff } from "../../birds/web/static/richcode.js";

const FENCE = "```";
const R = { rich: true, final: true, lang: "fr" };
const md = (s, o = {}) => renderMarkdown(s, { ...R, ...o });
const answers = JSON.parse(readFileSync(new URL("../fixtures/answers_fr.json", import.meta.url), "utf8"));
const answer = (id) => answers.find((a) => a.id === id).answer;
const text = (html) => html.replace(/<[^>]+>/g, "");

// ------------------------------------------------------------------ typography

test("French spacing: no-break spaces before : ; ! ? and inside numbers, never in code or links", () => {
  const out = md("Prix : 185 000 € ; soit +12 % ! Vraiment ? `a : b` https://e.org/x?a=1 et l'été... 3e rang - fin");
  assert.match(out, /Prix\u00a0: 185\u202f000\u202f€\u202f; soit \+12\u202f%\u202f! Vraiment\u202f\?/);
  assert.match(out, /<code>a : b<\/code>/);
  assert.match(out, /href="https:\/\/e\.org\/x\?a=1"/);
  assert.match(out, /l’été…/);
  assert.match(out, /3<sup class="md-ord">e<\/sup> rang – fin/);
  assert.equal(md(text(md("Prix : 1 000 €"))), md("Prix : 1 000 €").replace(/ /g, " ")); // idempotent on its output
});

test("typography leaves glued punctuation, times and English alone", () => {
  assert.match(md("à 10:30, http: ok"), /10:30, http: ok/);
  const en = md("It's 1 000 : fine...", { lang: "en" });
  assert.match(en, /It’s 1 000 : fine…/);
  assert.doesNotMatch(md("Prix : 3", { rich: false, lang: undefined }), /\u00a0/);
});

// ------------------------------------------------------------------ headings

test("pseudo-headings: a short bare line or a bold-only line before a list, table or code", () => {
  const out = md("Intro.\n\nSécurité\n- a\n- b\n\n**Avantages** :\n- c\n\nLancer le script :\n```bash\nls\n```");
  assert.match(out, /<h4 class="md-ph">Sécurité<\/h4>/);
  assert.match(out, /<h4 class="md-ph">Avantages<\/h4>/);
  assert.match(out, /<h4 class="md-ph">Lancer le script<\/h4>/);
});

test("pseudo-headings: near misses stay paragraphs", () => {
  for (const s of [
    "Sécurité\n\nUn paragraphe qui suit.", // not followed by a list
    "Voici un tableau récapitulatif :\n\n| a | b |\n|---|---|\n| 1 | 2 |", // a caption, not a heading
    "Voilà ce que je propose de faire maintenant :\n- a", // a sentence ending with ":"
    "C'est fini.\n- a", // final punctuation
    "1) Étape\n- a",
  ])
    assert.doesNotMatch(md(s), /<h4/, s);
  assert.equal((md("## Sécurité\n\n**Sécurité** :\n- a").match(/<h[34]/g) || []).length, 1); // duplicate kept once
});

// ------------------------------------------------------------------ callouts, pairs

test("callouts: warning, note, decision, GitHub admonitions; the keyword stays in the text", () => {
  const warn = md(answer("definition"));
  assert.match(warn, /md-callout--warn[\s\S]*<strong class="md-callout-label">Attention<\/strong>, cette formule/);
  assert.match(md("Note : à relire."), /md-callout--note/);
  assert.match(md("**Conseil :** testez d'abord."), /md-callout--tip/);
  assert.match(md("> [!WARNING]\n> Sauvegardez."), /md-callout--warn[\s\S]*Attention[\s\S]*Sauvegardez/);
  assert.doesNotMatch(md("> [!WARNING]\n> x"), /\[!WARNING\]/);
});

test("callouts: near misses", () => {
  assert.doesNotMatch(md("Il faut faire attention : le délai court."), /md-callout/);
  assert.doesNotMatch(md("Note, ce n'est pas grave."), /md-callout/);
  assert.doesNotMatch(md(`${FENCE}\nNote : dans le code\n${FENCE}`), /md-callout/);
  assert.doesNotMatch(md("- Attention : dans une liste"), /md-callout/);
  assert.doesNotMatch(md(`Attention : ${"x ".repeat(400)}`), /md-callout/); // too long for a callout
});

test("label/value rows, framed when they start with Décision", () => {
  const out = md(answer("summary"));
  assert.match(out, /md-callout--decision[\s\S]*<dl class="md-pairs"><div><dt>Décision<\/dt><dd>valider/);
  assert.match(out, /<dt>Actions<\/dt>/);
  assert.doesNotMatch(md("Contexte : un.\nEt ensuite une phrase normale sans deux-points."), /md-pairs/);
  assert.doesNotMatch(md("Label : 3 pommes"), /md-pairs/); // a single line is not a block of pairs
  assert.doesNotMatch(md(`A : b\nC : ${"long ".repeat(60)}`), /md-pairs/); // a real sentence
});

// ------------------------------------------------------------------ lists

test("step lists: numbered procedures with bold labels get badges; prose does not", () => {
  const out = md(answer("procedure+hint"));
  assert.match(out, /<ol class="md-steps[^"]*"><li><span class="md-step-n" aria-hidden="true">1<\/span>/);
  assert.match(out, /<span class="md-step-t">Signaler l’accident<\/span><span class="md-step-b">Informez/);
  assert.doesNotMatch(md("1. a\n2. b\n3. c"), /md-steps/);
  assert.doesNotMatch(md(answer("procedure_v1")), /md-steps|<ol/); // "; …" prose is never split
  assert.match(md("4. **a** x\n5. **b** y\n6. **c** z"), /<ol start="4" class="md-steps"><li><span class="md-step-n" aria-hidden="true">4/);
});

test("key numbers: 3 to 6 label : figure items, only once the answer is final", () => {
  const out = md(answer("figures"));
  assert.match(out, /<figure class="md-kpis"><figcaption>Résultats du 3<sup class="md-ord">e<\/sup> trimestre<\/figcaption>/);
  assert.equal((out.match(/class="md-kpi"/g) || []).length, 5);
  assert.match(out, /<dt>Marge brute<\/dt><dd><span class="md-kpi-v">38\u202f%<\/span>/);
  assert.doesNotMatch(md(answer("figures"), { final: false }), /md-kpis/);
  assert.doesNotMatch(md(answer("figures"), { suppress: ["kpis"] }), /md-kpis/); // a widget owns them
  assert.doesNotMatch(md("- CA : 4 €\n- Marge : 3 %"), /md-kpis/); // two items
  assert.doesNotMatch(md("- CA : 4 €\n- Marge : 3 %\n- Avis : très bon"), /md-kpis/); // one is not a figure
});

test("pros and cons: two labelled lists become one two-column block", () => {
  const out = md(answer("proscons"));
  assert.match(out, /<div class="md-proscons"><section class="md-pc md-pc--pro"><h4 class="md-pc-t">Avantages<\/h4><ul>/);
  assert.match(out, /md-pc--con"><h4 class="md-pc-t">Inconvénients/);
  assert.doesNotMatch(md(answer("proscons"), { final: false }), /md-proscons/);
  assert.doesNotMatch(md("Avantages :\n- a\n\nRemarques :\n- b"), /md-proscons/);
});

test("keyed lists and long-list folding keep every item", () => {
  assert.match(md(answer("comparison")), /<li><span class="md-li-k">Microsoft Teams<\/span>\u00a0: inclus/);
  const items = Array.from({ length: 20 }, (_, k) => `- étape ${k}`).join("\n");
  const out = md(items);
  assert.equal((out.match(/<li hidden>/g) || []).length, 12);
  assert.equal((out.match(/<li/g) || []).length, 20);
  assert.match(out, /data-md-more[\s\S]*Afficher les 12 autres/);
  assert.doesNotMatch(md(items, { final: false }), /hidden/);
});

test("hard line breaks inside a list item, formula chips, file names, formula lines", () => {
  const out = md(answer("excel"));
  assert.match(out, /fin de mois\u00a0:<br><span class="md-chip"><code class="md-chip-code"><span class="tk-op">=<\/span><span class="tk-fn">EOMONTH<\/span>/);
  assert.match(out, /data-copy-inline/);
  assert.match(md("Ouvrez `rapport.xlsx`."), /<code class="md-file">rapport\.xlsx<\/code>/);
  const formula = md(answer("definition")).match(/<span class="md-formula">[^]*?<\/span><\/span>/)[0];
  assert.equal(
    formula,
    '<span class="md-formula"><code><span class="md-fseg">BFR =</span> <span class="md-fseg">(stocks + clients) -</span> ' +
      '<span class="md-fseg">(fournisseurs + charges sociales)</span></code><span class="md-formula-p">.</span></span>',
  ); // breaks only after a top-level operator; the text is the formula as written
  assert.doesNotMatch(md("`a = b` et `c = d + e`"), /md-formula/); // two codes: not a definition
});

test("quotes with a source", () => {
  const out = md("> Le temps, c'est de l'argent.\n> — Benjamin Franklin");
  assert.match(out, /<figure class="md-quote"><blockquote><p>Le temps, c’est de l’argent\.<\/p><\/blockquote><figcaption><cite>Benjamin Franklin<\/cite>/);
  assert.match(md("> juste une citation"), /^<blockquote>/);
});

// ------------------------------------------------------------------ tables

test("tables: wide tables wrap, numeric columns align, best only when marked", () => {
  const wide = md(answer("comparison+hint"));
  assert.match(wide, /<table class="md-table md-table--wide">/);
  const t = md("| Offre | Prix | Note |\n|---|---|---|\n| A | 1 200 € | **top** |\n| B | 900 € | ok ✅ |");
  assert.match(t, /<td class="md-num">1\u202f200\u202f€<\/td>/);
  assert.match(t, /<td class="md-best"><strong>top<\/strong><\/td>/);
  assert.match(t, /<td class="md-best">ok ✅<\/td>/);
  assert.doesNotMatch(md("| a | b |\n|---|---|\n| x | 1 |\n| y | 2 |"), /md-best/);
  assert.match(md("| a | b |\n|---|---:|\n| x | 1 |"), /<td class="al-right">1<\/td>/); // explicit alignment wins
});

// ------------------------------------------------------------------ code blocks

test("code blocks: language label, file name from the line above, download, copy, line numbers, collapse", () => {
  const out = md(answer("json_bash"));
  assert.match(out, /<span class="code-lang">JSON<\/span><span class="code-file">backup-config\.json<\/span>/);
  assert.match(out, /<span class="code-lang">Bash<\/span><span class="code-file">backup\.sh<\/span>/);
  assert.doesNotMatch(out, /Fichier\u00a0:/); // the line moved into the head
  assert.match(out, /data-code-download data-file="backup\.sh"/);
  assert.match(out, /code-check--ok[\s\S]*Syntaxe JSON valide/);
  assert.match(out, /data-lang="bash" data-i="1" data-lines="36" data-long data-collapsed/);
  assert.match(out, /Afficher les 36 lignes/);
  assert.match(out, /data-lang="bash" data-i="2" data-lines="2">/); // short: no numbers, no collapse
});

test("unlabelled fences: the server's guessed verdict and language are shown, only for that block", () => {
  const py = `${FENCE}\ndef f(x):\n    return x +\n${FENCE}`;
  const bad = [{ i: 0, n: 2, lang: "python", sniffed: true, ok: false, kind: "error", line: 2, msg: "invalid syntax" }];
  const out = md(py, { codeChecks: bad });
  assert.match(out, /code-check--err[\s\S]*Syntaxe à vérifier, ligne 2/);
  assert.match(out, /Python/);
  assert.doesNotMatch(md(py, { codeChecks: [{ ...bad[0], i: 1 }] }), /code-check/);
  assert.doesNotMatch(md(py, { codeChecks: bad, final: false }), /code-check/);
  const js = `${FENCE}\n{"a": 1}\n${FENCE}`;
  const ok = [{ i: 0, n: 1, lang: "json", sniffed: true, ok: true, kind: "ok" }];
  assert.match(md(js, { codeChecks: ok }), /code-check--ok/);
  assert.doesNotMatch(md(js), /code-check/); // no server verdict: no badge for a guess
});

test("code text content is exactly the source: copy and download never see numbers or markup", () => {
  const src = 'x = "<b>&"  # c\n\n  y = 1';
  const out = md(`${FENCE}python\n${src}\n${FENCE}`);
  const code = out.match(/<code>([\s\S]*)<\/code><\/pre>/)[1];
  const decoded = code.replace(/<[^>]+>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
  assert.equal(decoded, src);
  assert.equal((code.match(/<span class="ln/g) || []).length, 3);
});

test("syntax badges: server verdicts by index and line count, JSON checked locally, never while streaming", () => {
  const py = `${FENCE}python\ndef f(:\n    pass\n${FENCE}`;
  const bad = [{ i: 0, n: 2, lang: "python", ok: false, kind: "error", line: 1, msg: "invalid syntax" }];
  const out = md(py, { codeChecks: bad });
  assert.match(out, /code-check--err[^>]*title="Syntaxe analysée[^"]*invalid syntax"[\s\S]*Syntaxe à vérifier, ligne 1/);
  assert.match(out, /<span class="ln ln--err">/);
  assert.doesNotMatch(md(py, { codeChecks: [{ ...bad[0], n: 5 }] }), /code-check/); // another block's verdict
  assert.doesNotMatch(md(py, { codeChecks: bad, final: false }), /code-check/);
  assert.match(md(`${FENCE}json\n{\n  "a": 1,\n}\n${FENCE}`), /code-check--err[\s\S]*Syntaxe à vérifier, ligne 3/);
  assert.match(md(`${FENCE}json\n{"a": 1, ...}\n${FENCE}`), /code-check--excerpt"[^>]*>Extrait/);
  assert.doesNotMatch(md(`${FENCE}sql\nSELECT 1;\n${FENCE}`), /code-check/); // no claim for other languages
  for (const word of ["testé", "correct", ">Code vérifié"]) assert.doesNotMatch(md(answer("json_bash")), new RegExp(word));
});

test("an open fence renders plain while streaming, highlighted once closed", () => {
  const open = renderBlocks(stabilize(`Voici :\n${FENCE}python\ndef f():\n    return 1`), { rich: true, lang: "fr" });
  assert.doesNotMatch(open.join(""), /tk-/);
  assert.match(open.join(""), /<span class="ln">def f\(\):\n<\/span><span class="ln">    return 1<\/span>/); // lines from the start
  const closed = renderBlocks(`Voici :\n${FENCE}python\ndef f():\n    return 1\n${FENCE}`, { rich: true, lang: "fr" });
  assert.match(closed.join(""), /<span class="tk-kw">def<\/span> <span class="tk-fn">f<\/span>/);
});

test("languages: aliases, sniffing, unknown names", () => {
  assert.equal(langInfo("py").label, "Python");
  assert.equal(langInfo("sh").ext, "sh");
  assert.equal(langInfo("postgresql").key, "sql");
  assert.equal(langInfo("brainfuck").key, null);
  assert.equal(sniff("#!/bin/bash\nls"), "bash");
  assert.equal(sniff("select * from t"), "sql");
  assert.equal(sniff('{"a": 1}'), "json");
  assert.equal(sniff("def f():\n  pass"), "python");
  assert.equal(sniff("=SOMME(A1:A3)"), "excel");
  assert.equal(sniff("hello"), "text");
  assert.match(md(`${FENCE}brainfuck\n+[]\n${FENCE}`), /<span class="code-lang">brainfuck<\/span>/);
});

test("highlighter: every language, every line self-contained", () => {
  const samples = {
    python: '@dataclass\nclass A:\n    """doc\n    string"""\n    x: int = 0x1F  # c\n    def f(self): return f"{self.x}"',
    javascript: "const a = `t ${b}\nline`; /* multi\nline */ fn(1e3) // c",
    typescript: "interface A { readonly x: number }\nexport type B = A;",
    sql: "SELECT nom, SUM(montant) AS ca -- total\nFROM ventes WHERE d = :d AND n = 'l''a'\nGROUP BY nom;",
    json: '{"a": [1, true, null], "b": "c"}',
    bash: 'readonly X="$HOME/a"\nfor f in *.txt; do echo "$f" --flag; done # c\ncat <<EOF\nbody $X\nEOF',
    html: '<!-- c\nd --><a href="x" disabled>t &amp; u</a>',
    css: "@media (max-width: 4px) {\n  .a > b { color: #fff; margin: 0 2px !important; }\n}",
    excel: "=SI(Feuil1!A1>0;RECHERCHEV(B2;'Ma feuille'!$A$1:$C$9;2;FAUX);\"non\")",
    yaml: "a: 1 # c\nb:\n  - 'x'\n  - true",
  };
  for (const [lang, src] of Object.entries(samples)) {
    const lines = highlight(src, lang);
    assert.equal(lines.length, src.split("\n").length, lang);
    for (const l of lines) {
      assert.equal((l.match(/<span/g) || []).length, (l.match(/<\/span>/g) || []).length, `${lang}: ${l}`);
    }
    const back = lines.join("\n").replace(/<[^>]+>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
    assert.equal(back, src, lang);
    assert.match(lines.join(""), /tk-/, lang);
  }
  assert.match(highlight(samples.excel, "excel").join(""), /<span class="tk-ref">&#39;Ma feuille&#39;!\$A\$1:\$C\$9<\/span>/);
});

test("the final line, blank lines and quoted variables survive the highlighter's line boundary", () => {
  const snippet = 'echo "a<&$HOME\n$USER > b"';
  const code = "\n".repeat(1998) + snippet;
  const painted = highlight(code, "bash");
  assert.equal(painted.length, 2000);
  assert.equal(painted[0], "");
  assert.match(painted[1998], /&lt;&amp;.*tk-var.*\$HOME/);
  assert.match(painted[1999], /tk-var.*\$USER.*&gt; b&quot;<\/span>$/);
  const plain = highlight(code + "\n", "bash");
  assert.equal(plain.length, 2001);
  assert.equal(plain[2000], "");
  assert.equal(plain[1999], "$USER &gt; b&quot;");
  assert.deepEqual(highlight("", "python"), [""]);
});

test("highlighter fuzz: hostile and broken input stays escaped text", () => {
  const nasty = ["</span><script>alert(1)</script>", '"unterminated', "'''open", "/* never closed", "<<EOF\nno end", "x".repeat(10_000), "\u0000\u0001"];
  for (const lang of ["python", "javascript", "sql", "json", "bash", "html", "css", "excel", "yaml"])
    for (const s of nasty) {
      const html = highlight(s, lang).join("\n");
      assert.doesNotMatch(html.replace(/<\/?span( class="tk-\w+")?>/g, ""), /[<>]/, `${lang}: ${s.slice(0, 20)}`);
    }
});

test("performance: all saved answers plus a 2 000-line block render in under 30 ms", async () => {
  const big = `${FENCE}python\n${Array.from({ length: 2000 }, (_, k) => `x${k} = f(${k}, "s")  # c`).join("\n")}\n${FENCE}`;
  const run = () => {
    const t0 = performance.now();
    for (const a of answers) md(a.answer);
    md(big);
    return performance.now() - t0;
  };
  run(); // warm-up (JIT)
  run();
  // the best of seven runs spread over ~0.5 s: a burst of another process (a browser test, a test worker) never fails
  // the budget, a renderer that got slower does, on every run
  // on a machine busier than its cores (CI, the full suite with -n auto, other jobs), the budget is the CI one
  const { availableParallelism, loadavg } = await import("node:os");
  const busy = process.env.CI || loadavg()[0] > availableParallelism();
  let ms = Infinity;
  for (let k = 0; k < 7; k++) {
    ms = Math.min(ms, run());
    if (ms < 30) break;
    await new Promise((r) => setTimeout(r, 80));
  }
  assert.ok(ms < 30 * (busy ? 4 : 1), `${ms.toFixed(1)} ms (load ${loadavg()[0].toFixed(1)})`);
});

test("streaming a rich answer: only the last two blocks ever change, and the final render upgrades once", () => {
  for (const id of ["comparison", "json_bash", "proscons", "summary", "figures"]) {
    const src = answer(id);
    let prev = [];
    for (let i = 1; i <= src.length; i += 3) {
      const blocks = renderBlocks(stabilize(src.slice(0, i)), { rich: true, lang: "fr" });
      let common = 0;
      while (common < Math.min(prev.length, blocks.length) && prev[common] === blocks[common]) common++;
      assert.ok(common >= prev.length - 2, `${id} at ${i}`);
      prev = blocks;
    }
  }
});

test("the plain renderer (tool steps) is unchanged: no detectors without options.rich", () => {
  const out = renderMarkdown("Sécurité\n- a\n\nAttention, x.\n\nDécision : a\nActions : b");
  assert.doesNotMatch(out, /md-ph|md-callout|md-pairs/);
});

// A live answer collected after the first round (2026-11-22): bare "Avantages courants" labels and a
// "Recommandation" line glued to its paragraph.
const LEASING =
  "Je peux cependant résumer ce que l'on sait généralement.\n\nAvantages courants\n" +
  "- flux de trésorerie régulier : une mensualité unique plutôt qu'un achat à la fois.\n" +
  "- assurance et entretien inclus : souvent simplifiés dans le contrat.\n\nInconvénients courants\n" +
  "- coût total souvent supérieur à l'achat : intérêts et frais de gestion ajoutés.\n" +
  "- flexibilité limitée : changer de véhicule avant la fin du contrat est possible mais coûteux.\n\n" +
  "Recommandation\nPour une PME de 15 salariés, le leasing convient si vous voulez lisser vos charges ; " +
  "vérifiez cependant le coût total sur 4 à 5 ans.";

test("labels with a qualifier still pair up, and a title glued to its paragraph becomes a heading", () => {
  const out = md(LEASING);
  assert.match(out, /md-pc--pro"><h4 class="md-pc-t">Avantages courants/);
  assert.match(out, /<li><span class="md-li-k">assurance et entretien inclus<\/span>\u00a0: souvent/);
  assert.match(out, /<h4 class="md-ph">Recommandation<\/h4>\n<p>Pour une PME/);
  for (const s of [
    "Décision : valider le budget\nActions : Hugo envoie le calendrier avant le 1er décembre, Sophie lance l'appel.",
    "Plan de déménagement des bureaux — 35 personnes\nemménagement le 15 mars 2027",
    "Bonjour Camille,\nmerci pour votre message, je reviens vers vous dès que possible avec le devis.",
  ])
    assert.doesNotMatch(md(s), /md-ph/, s);
  assert.doesNotMatch(md("Avantages fiscaux du leasing pour les petites entreprises\n- a\n\nInconvénients\n- b"), /md-proscons/);
});

test("salutations and closings are never headings", () => {
  for (const s of [
    "Bonjour Madame Martin\nJe me permets de revenir vers vous au sujet de votre commande du 3 mars, livrée hier.",
    "Madame, Monsieur\nNous avons bien reçu votre dossier et nous vous en remercions vivement par avance.",
    "Merci pour votre retour.\n\nCordialement\n- Paul Durand\n- Service client",
    "**Bonjour Camille**\n- point 1\n- point 2",
    "Chère cliente\n- a\n- b",
    "Dear Mr Smith\nThank you for your letter of 3 March, which we received yesterday morning.",
    "Point d'étape, semaine 12\nLe projet avance bien et les équipes ont livré les deux premiers lots prévus.",
  ])
    assert.doesNotMatch(md(s), /<h4/, s);
  assert.match(md("Sécurité\n- a\n- b"), /<h4 class="md-ph">Sécurité/); // still a heading
});

test("Attention, …: a warning, but not inside a letter, and the closing offer stays outside the box", () => {
  const def = md(answer("definition"));
  assert.match(def, /<\/div><\/div>\n<p>Je peux vous aider à construire un tableau de bord/);
  assert.doesNotMatch(def, /md-callout-body[^]*Je peux vous aider[^]*<\/div><\/div>/);
  const mail =
    "Bonjour M. Dupont,\n\nAttention, nous avons le regret de vous informer que la livraison est reportée au 12 mars.\n\nCordialement,\nPaul";
  assert.doesNotMatch(md(mail), /md-callout/);
  assert.doesNotMatch(md("Attention, nous avons le regret de vous informer du report."), /md-callout/);
  assert.doesNotMatch(md("Bonjour,\n\nAttention : le bureau sera fermé lundi."), /md-callout/);
  assert.match(md("Attention, vous devez sauvegarder avant la mise à jour."), /md-callout--warn/);
  const offer = md("Attention : sauvegardez avant. Souhaitez-vous la procédure complète ?");
  assert.match(offer, /md-callout--warn[^]*sauvegardez avant\.<\/p><\/div><\/div>\n<p>Souhaitez-vous la procédure complète \?<\/p>/);
  assert.match(md("**Conseil :** testez d'abord."), /<strong class="md-callout-label">Conseil<\/strong> : testez/);
});

test("dialogues and transcripts stay text lines, not label/value rows", () => {
  for (const s of [
    "Client : Bonjour\nMoi : Bonjour, que puis-je faire ?\nClient : Rien",
    "Agent : Que puis-je faire pour vous ?\nClient : Je voudrais un devis.",
    "Marie : On lance quand ?\nPaul : Lundi !",
  ]) {
    const out = md(s);
    assert.doesNotMatch(out, /md-pairs/, s);
    assert.match(out, /^<p>[^]*<br>/, s);
  }
  assert.match(md("Date : 12 mars\nLieu : Paris\nDurée : 2 h"), /md-pairs/);
});

test("pros/cons need real pros and cons labels", () => {
  for (const s of [
    "Pour vos salariés\n- a\n- b\n\nRisques juridiques\n- c\n- d",
    "Pour l'entreprise\n- a\n\nContre-indications\n- b",
    "Atouts du site\n- a\n\nRisques\n- b",
  ])
    assert.doesNotMatch(md(s), /md-proscons/, s);
  for (const s of ["Pour\n- a\n\nContre\n- b", "Avantages\n- a\n\nRisques\n- b", "Points forts\n- a\n\nLimites\n- b"])
    assert.match(md(s), /md-proscons/, s);
});

test("key numbers: dates, phone numbers and years are not figures", () => {
  for (const s of [
    "- Dépôt du dossier : 15 mars 2025\n- Instruction : 2 avril 2025\n- Décision : 30 juin 2025",
    "- Téléphone : 01 23 45 67 89\n- Fax : 01 23 45 67 90\n- Poste : 0612345678",
    "- Création : 1998\n- Rachat : 2012\n- Introduction en bourse : 2021",
    "- Salles : 3\n- Étages : 2\n- Bureaux : 14",
  ])
    assert.doesNotMatch(md(s), /md-kpis/, s);
  assert.match(md("- CA : 412 000 €\n- Marge : 38 %\n- Clients : 14"), /md-kpis/);
  assert.match(md("- Visiteurs : 12 400\n- Inscrits : 860\n- Abonnés : 95"), /md-kpis/);
});

test("an indented paragraph under a list item stays in that item", () => {
  const out = md("* x\n\n  suite de x\n* y");
  assert.doesNotMatch(out, /<h4/);
  assert.equal((out.match(/<ul/g) || []).length, 1);
  assert.match(out, /<li>x<br><br>suite de x<\/li><li>y<\/li>/);
  assert.match(md("- a\n\n    détail du point a\n\n- b"), /<li>a<br><br>détail du point a<\/li><li>b/);
  assert.match(md("- a\n\n```\ncode\n```"), /<\/ul>\n<figure class="code-block/); // a fence is not a continuation
  assert.match(md("- a\n\nSuite du texte."), /<\/ul>\n<p>Suite du texte/); // not indented: a new paragraph
  assert.doesNotMatch(md("  Sécurité\n- a"), /<h4/); // an indented line is never a heading
});

test("numbered noun labels over nested lists are sections, not steps", () => {
  const out = md(answer("comparison+hint"));
  assert.doesNotMatch(out, /md-steps/);
  assert.match(out, /<div class="md-sections"><section class="md-sec"><h4 class="md-ph"><span class="md-ph-n">1\.<\/span> Prix<\/h4><ul>/);
  assert.match(out, /<span class="md-ph-n">4\.<\/span> Facilité d’usage<\/h4>/);
  assert.match(md(answer("procedure+hint")), /md-steps/); // a procedure keeps its rail
  const steps = md("1. Ouvrez le fichier\n   - a\n2. Créer un compte\n   - b\n3. Valider\n   - c");
  assert.doesNotMatch(steps, /md-sections/);
  assert.doesNotMatch(md("1. Prix\n2. Délais"), /md-sections/); // no nested lists: a plain list
});

/** The opening tag of each block while an answer streams character by character: how often each one changes. */
function flips(src, sig = (h) => h.match(/^<[^>]*>/)[0].replace(/ data-lines="\d+"/, "")) {
  const hist = [];
  for (let i = 1; i <= src.length; i++) {
    renderBlocks(stabilize(src.slice(0, i)), { rich: true, lang: "fr" }).forEach((h, k) => {
      const s = sig(h) + (/class="md-li-k"/.test(h) ? "+keyed" : "");
      hist[k] ||= [];
      if (hist[k].at(-1) !== s) hist[k].push(s);
    });
  }
  return hist;
}

test("streaming: no block changes its look more than once (keyed, airy, steps, sections, pairs, titles, numbers)", () => {
  const extra = [
    LEASING,
    "Décision : valider le budget\nActions : Hugo envoie le calendrier\nÉchéance : 1er décembre\n\nSuite.",
    "| Offre | Prix |\n|---|---|\n| A | 1 200 € |\n| B | sur devis |\n| C | 900 € |\n\nFin.",
    "Recommandation\nPour une PME de 15 salariés, le leasing convient. Vérifiez le coût total. Comparez trois offres.\n\nFin.",
  ];
  const noCode = (h) => h.match(/^<[^>]*>/)[0].replace(/ data-(lines="\d+"|long|collapsed)/g, "");
  for (const [id, src] of [...answers.map((a) => [a.id, a.answer]), ...extra.map((s, k) => [`extra${k}`, s])]) {
    flips(src, noCode).forEach((h, k) => assert.ok(h.length <= 2, `${id} block ${k}: ${h.join(" -> ")}`));
  }
});

test("code blocks keep their layout from the first streamed line to the final render", () => {
  const src = answer("json_bash");
  const sig = (h) => (h.startsWith("<figure") ? h.match(/^<[^>]*>/)[0].replace(/ data-lines="\d+"/, "") : "");
  flips(src, sig).forEach((h, k) => assert.ok(h.filter(Boolean).length <= 2, `block ${k}: ${h.join(" -> ")}`));
  // the head's tools are there from the start, disabled until the fence closes
  const open = renderBlocks(stabilize(`${FENCE}bash\nls`), { rich: true, lang: "fr" }).join("");
  assert.match(open, /data-code-wrap[^>]*disabled/);
  assert.match(open, /data-code-download[^>]*disabled/);
  assert.match(open, /data-copy-code/);
  const long = `${FENCE}bash\n${Array.from({ length: 30 }, (_, k) => `echo ${k}`).join("\n")}`;
  const streaming = renderBlocks(stabilize(long), { rich: true, lang: "fr" }).join("");
  assert.match(streaming, /data-lines="30" data-long>/); // numbered while streaming, never folded
  const closed = `${long}\n${FENCE}`;
  assert.doesNotMatch(renderBlocks(closed, { rich: true, lang: "fr" }).join(""), /data-collapsed/);
  // final render: folded when it arrives whole, open when the reader saw it open
  assert.match(md(closed), /data-collapsed>[^]*aria-expanded="false"/);
  assert.doesNotMatch(md(closed, { expanded: [0] }), /data-collapsed/);
  assert.match(md(closed, { expanded: [0] }), /aria-expanded="true"[^]*Réduire/);
});

// ------------------------------------------------------------------ answer-format pass (02/12/2026)

test("a fenced block under a numbered step is a code block, and the numbering carries on after it", () => {
  const out = md(
    `1. Installez le paquet :\n   ${FENCE}bash\n   pip install requests\n   ${FENCE}\n2. Lancez le script :\n\n` +
      `   ${FENCE}python\n   import requests\n   ${FENCE}\n\n3. C'est prêt.`,
  );
  assert.equal((out.match(/<figure class="code-block"/g) || []).length, 2);
  assert.match(out, /data-lang="bash"/);
  assert.match(out, /<span class="tk-bi">pip<\/span> install requests<\/span><\/code>/); // dedented, one line
  assert.match(out, /<ol start="2"><li>Lancez le script/);
  assert.match(out, /<ol start="3"><li>C’est prêt/);
  assert.doesNotMatch(out, /``|<li>[^<]*pip install/);
});

test("a fence under a 10. item (four spaces) is still a code block", () => {
  const out = md(`10. Copiez :\n    ${FENCE}\n    x = 1\n    ${FENCE}\n11. Fin.`);
  assert.match(out, /<figure class="code-block"/);
  assert.match(out, /<ol start="11">/);
});

test("a table indented under a bullet is a table, not pipes in the item text", () => {
  const out = md("- Option A :\n  | a | b |\n  |---|---|\n  | 1 | 2 |\n- Option B");
  assert.match(out, /<table class="md-table">/);
  assert.doesNotMatch(out, /\|---\|/);
  assert.match(out, /<li>Option B<\/li>/);
});

test("a one-word direct reply on the first line is never a section title", () => {
  for (const s of [
    "Oui\nC'est exactement ce que dit l'article 3 du contrat, qui prévoit un préavis de trois mois.",
    "Paris\nLa capitale de la France compte un peu plus de deux millions d'habitants intra-muros.",
    "Feuilles mortes\nLe vent les emporte au loin, et l'automne chante doucement sous la pluie.",
    "Exactement\nLe délai court à partir de la réception de la lettre recommandée par le salarié.",
  ])
    assert.doesNotMatch(md(s), /md-ph/, s);
  // an outlined answer keeps its titles (two titled paragraphs)
  const two =
    "Contexte\nLe projet a démarré en janvier avec une équipe de cinq personnes et un budget serré.\n\n" +
    "Recommandation\nPoursuivre la phase 2 en recrutant un développeur supplémentaire dès le mois prochain.";
  assert.match(md(two), /<h4 class="md-ph">Contexte<\/h4>/);
  assert.match(md(two), /<h4 class="md-ph">Recommandation<\/h4>/);
  // « Oui » never, even in an outlined answer
  const oui = "Oui\nC'est exactement ce que dit l'article 3 du contrat, qui prévoit un préavis.\n\n- a\n- b";
  assert.doesNotMatch(md(oui), /md-ph">Oui/);
  // a title that only starts like a reply word (« No|ël », « Si|ècle ») stays a title
  const titles =
    "Noël en Alsace\nLes marchés ouvrent fin novembre et attirent des visiteurs de toute l'Europe chaque année.\n\n" +
    "Siècle des Lumières\nLes philosophes y défendent la raison, la tolérance et la liberté contre l'arbitraire.";
  assert.match(md(titles), /<h4 class="md-ph">Noël en Alsace<\/h4>/);
  assert.match(md(titles), /<h4 class="md-ph">Siècle des Lumières<\/h4>/);
});

test("<br> in a table cell is a line break, never the text « <br> »; in code it stays literal", () => {
  const out = md("| Point | Détail |\n|---|---|\n| Avantages<br>- rapide<br/>- peu cher | x<br />y |");
  assert.match(out, /<td>Avantages<br>- rapide<br>- peu cher<\/td>/);
  assert.match(out, /x<br>y/);
  assert.doesNotMatch(out, /&lt;br/);
  assert.match(md("Écrivez `<br>` dans la cellule."), /<code>&lt;br&gt;<\/code>/);
  assert.doesNotMatch(renderMarkdown("a <br> b"), /<br>/); // plain mode: escaped as before
});

test("while the answer streams, [n] is a plain superscript; once final, a link or the text", () => {
  const streaming = md("Le taux est de 1,0957 USD [1].", { final: false, citesPending: true });
  assert.match(streaming, /<sup class="cite cite-pending">1<\/sup>/);
  assert.doesNotMatch(streaming, /\[1\]/);
  const final = md("Le taux est de 1,0957 USD [1].", { cites: [1] });
  assert.match(final, /<sup class="cite"><a href="#src-1"/);
  assert.match(md("Le tableau [3] reste."), /\[3\]/); // final, no such source: the text as written
});

test("a citation badge never ends a line alone: no-break space before it, word joiner after it", () => {
  const out = md("De la pluie est prévue [1]. Prévoyez un parapluie.", { cites: [1] });
  assert.match(out, /prévue <sup class="cite"><a [^>]+>1<\/a><\/sup>⁠\./);
  const glued = md("En tête[2], puis le reste.", { cites: [2] });
  assert.match(glued, /tête⁠<sup class="cite">.*<\/sup>⁠,/);
  const pending = md("Il pleut [1] ; demain aussi.", { final: false, citesPending: true });
  assert.match(pending, /pleut <sup class="cite cite-pending">1<\/sup>⁠/);
});

test("code languages: Rust, Go, Java, C, C++, C#, PHP, Ruby, Kotlin, Swift, R, Dockerfile get a name and an extension", () => {
  const want = {
    rust: ["Rust", "rs"], rs: ["Rust", "rs"], go: ["Go", "go"], golang: ["Go", "go"], java: ["Java", "java"],
    c: ["C", "c"], h: ["C", "c"], cpp: ["C++", "cpp"], "c++": ["C++", "cpp"], cc: ["C++", "cpp"],
    csharp: ["C#", "cs"], cs: ["C#", "cs"], "c#": ["C#", "cs"], php: ["PHP", "php"], ruby: ["Ruby", "rb"],
    rb: ["Ruby", "rb"], kotlin: ["Kotlin", "kt"], kt: ["Kotlin", "kt"], swift: ["Swift", "swift"], r: ["R", "r"],
    dockerfile: ["Dockerfile", "dockerfile"], docker: ["Dockerfile", "dockerfile"],
  };
  for (const [name, [label, ext]] of Object.entries(want)) {
    const info = langInfo(name);
    assert.equal(info.label, label, name);
    assert.equal(info.ext, ext, name);
    assert.ok(info.key, name);
  }
});

test("code languages: the C family is highlighted (keywords, strings, comments, numbers), a Rust lifetime is not a string", () => {
  const rust = highlight('fn main() {\n    let x: i32 = 42; // la réponse\n    println!("{}", x);\n}\nfn f<\'a>(s: &\'a str) -> char { \'c\' }', "rust");
  assert.match(rust[0], /<span class="tk-kw">fn<\/span> <span class="tk-fn">main<\/span>/);
  assert.match(rust[1], /<span class="tk-num">42<\/span>; <span class="tk-com">\/\/ la réponse<\/span>/);
  assert.match(rust[2], /<span class="tk-fn">println!<\/span>\(<span class="tk-str">&quot;\{\}&quot;<\/span>/);
  assert.match(rust[4], /<span class="tk-var">&#39;a<\/span>/);
  assert.match(rust[4], /<span class="tk-str">&#39;c&#39;<\/span>/);
  const go = highlight("package main\nfunc add(a int) int { return a + `raw` }", "go");
  assert.match(go.join("\n"), /<span class="tk-kw">func<\/span> <span class="tk-fn">add<\/span>/);
  assert.match(go.join("\n"), /<span class="tk-str">`raw`<\/span>/);
  const c = highlight('#include <stdio.h>\nint main(void) { return 0; } /* fin */', "c");
  assert.match(c[0], /<span class="tk-kw">#include<\/span>/);
  assert.match(c[1], /<span class="tk-com">\/\* fin \*\/<\/span>/);
  const php = highlight("$nom = 'Bird'; # note", "php").join("");
  assert.match(php, /<span class="tk-var">\$nom<\/span>/);
  assert.match(php, /<span class="tk-com"># note<\/span>/);
  const docker = highlight("FROM python:3.12 AS base\nRUN pip install -r req.txt", "dockerfile");
  assert.match(docker[0], /<span class="tk-kw">FROM<\/span>/);
  assert.match(docker[1], /<span class="tk-kw">RUN<\/span>/);
  for (const key of ["java", "cpp", "csharp", "ruby", "kotlin", "swift", "r"])
    assert.ok(highlight("x = 1", key).join("").includes("tk-num"), key);
});

test("code languages: a « c# » fence is a code block, its download a .cs file", () => {
  const html = renderMarkdown("```c#\nvar x = 1;\nConsole.WriteLine(x);\nreturn;\n```", { rich: true, final: true });
  assert.match(html, /data-lang="csharp"/);
  assert.match(html, /data-file="bird-csharp\.cs"/);
});

test("a citation template's token is hidden while an answer streams; a document is shown as written", () => {
  // live 04/12/2026: « Je n'ai rien trouvé de fiable sur « george brassen » [n]. » (the server strips the final text)
  const o = { cites: [], citesPending: true, final: false };
  const out = text(md("Rien de fiable sur « george brassen » [n]. Un fait [ ]. Un autre [source].", o));
  assert.doesNotMatch(out, /\[(?:n| |source)\]/);
  // review of 04/12/2026: real bracket text stays, streaming or not (maths, a form, a cut quotation)
  for (const [keep, mark] of [["Le signal x[n] vaut 0.", "x[n]"], ["Oui [x] Non [ ] fin", "Non [ ]"],
    ["je suis venu […] et vu", "[…]"], ["Concentration [X] en mol/L", "[X]"]]) {
    assert.ok(text(md(keep, o)).replace(/[\u00a0\u202f\u2060]/g, " ").includes(mark), keep);
  }
  // a canvas, a studio page, a user's document (no citesPending): nothing is taken out
  assert.match(text(md("Nom : [n] à remplir. Voir [source].")), /\[n\][\s\S]*\[source\]/);
  assert.match(md("Paris est grand [1].", { cites: [1] }), /<sup class="cite">/);
  assert.match(text(md("Le code `a[n] = 0` reste.", o)), /a\[n\] = 0/);
  assert.match(md("Voir [x](https://exemple.fr).", o), /href="https:\/\/exemple\.fr\/?"/);
  assert.match(text(md("- [ ] relire\n- [x] envoyer", o)), /\[ \] relire[\s\S]*\[x\] envoyer/);
});

test("stripPlaceholders and the server's strip_placeholders agree on every eval case", () => {
  const cases = JSON.parse(readFileSync(new URL("./fixtures/placeholder_pairs.json", import.meta.url), "utf8"));
  assert.ok(cases.length >= 30);
  for (const [input, want] of cases) assert.equal(stripPlaceholders(input), want, input);
});
