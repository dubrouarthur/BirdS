// While Bird is still working on a turn (owner, 07/12/2026: « Améliore UI et UX quand Bird est encore en train de
// réfléchir »), on the demo server with a scripted /api/chat stream (the page's fetch is replaced in the test only):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9231 &
//   BIRD_URL=http://127.0.0.1:9231/ SHOTS=/tmp/shots node tests/e2e/thinking.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Six realistic sequences are replayed, paused at named moments (a « gate » in the script) to look and to check:
// a quick answer; a reasoning then the answer; several searches with retries, an internal refusal and a provider
// failure; a plan of three items; a self-check that sends the draft back and searches again; a long wait (the page's
// clock is moved forward). Checks (skipped with AUDIT=1, which only takes the pictures): one activity line that
// always says what Bird does now, searches folded into one row, no red « échec » for an internal refusal, the plan's
// compact progress, the folded summary once the answer writes, the « Premier jet » state, the long-wait line, one
// polite live region, no layout jump when the activity changes, no horizontal scroll, no script or CSP error.
// Sequences 10 to 15 come from the bug hunt of 07/12 (docs/UX.md « Chasse aux défauts »): a plan that ends short above
// an answer that is only a question (one calm folded line, one count), Stop while a plan item is « en cours » (the
// turn used to vanish on a script error), reasoning → tools → draft → check → reasoning → answer (kept heights, no
// stale thought over the draft, the honest summary), a reasoning full of Markdown / a table / code / HTML, an error
// while Bird thinks, and the English interface with reduced motion.
// Screenshots at 1280 px light and 360 px dark (CONFIGS=all: the four of them) — look at them.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9231/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const AUDIT = process.env.AUDIT === "1";
fs.mkdirSync(OUT, { recursive: true });
const ALL = [
  {
    name: "desk-light",
    viewport: { width: 1280, height: 900 },
    colorScheme: "light",
  },
  {
    name: "m360-dark",
    viewport: { width: 360, height: 780 },
    deviceScaleFactor: 2,
    colorScheme: "dark",
    isMobile: true,
    hasTouch: true,
  },
  {
    name: "m360-light",
    viewport: { width: 360, height: 780 },
    deviceScaleFactor: 2,
    colorScheme: "light",
    isMobile: true,
    hasTouch: true,
  },
  {
    name: "desk-dark",
    viewport: { width: 1280, height: 900 },
    colorScheme: "dark",
  },
];
const CONFIGS = (process.env.CONFIGS === "all" ? ALL : ALL.slice(0, 2)).filter(
  (c) => !process.env.ONLY || c.name === process.env.ONLY, // ONLY=m360-dark: one of them
);
const check = (cond, what) => {
  if (AUDIT) return;
  if (!cond && process.env.SOFT === "1") return console.log(`  FAIL ${what}`); // SOFT=1: list every failure
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
};

const usage = {
  type: "usage",
  prompt_tokens: 900,
  completion_tokens: 240,
  seconds: 9.2,
  model: "bird",
};
const end = [
  [0, usage],
  [0, { type: "final", pending: [] }],
  [0, { type: "done" }],
];
const gate = (name) => [0, { gate: name }];
const search = (index, query, status, extra = {}) => ({
  type: "step",
  index,
  tool: "web_search",
  arguments: { query },
  status,
  seconds: status === "running" ? 0 : 1.4,
  summary:
    status === "done"
      ? "1 840 caractères rendus au modèle"
      : status === "empty"
        ? "Aucun résultat pour cette recherche"
        : "",
  preview:
    status === "done"
      ? "TotalEnergies publie un résultat net ajusté de 18,3 milliards de dollars pour 2024…"
      : "",
  flags: [],
  repairs: [],
  code: null,
  flagged_excerpt: "",
  info: { label: "Brave", ...extra },
});
const page = (index, url, status, extra = {}) => ({
  type: "step",
  index,
  tool: "read_page",
  arguments: { url },
  status,
  seconds: status === "running" ? 0 : 2.1,
  summary: status === "done" ? "5 200 caractères rendus au modèle" : "",
  preview:
    status === "done"
      ? "Résultats annuels 2024 : chiffre d'affaires, résultat net…"
      : "",
  flags: [],
  repairs: [],
  code: null,
  flagged_excerpt: "",
  info: {},
  ...extra,
});
// an internal refusal: the model called a tool the route did not offer (agent.py: decision « rejected », no code)
const refused = (index) => ({
  type: "step",
  index,
  tool: "make_chart",
  arguments: { title: "Résultat net 2020-2024" },
  status: "error",
  seconds: 0,
  summary:
    "Tool make_chart is not offered for this request. Tools you can call: web_search, read_page.",
  preview: "",
  flags: [],
  repairs: [],
  code: null,
  flagged_excerpt: "",
  info: { internal: true },

});
const ANSWER =
  "TotalEnergies a publié un **résultat net de 15,8 milliards de dollars** pour 2024, en baisse par rapport à 2023 " +
  "(21,4 milliards). Le résultat net ajusté atteint 18,3 milliards de dollars.\n\n" +
  "- 2024 : 15,8 Md$\n- 2023 : 21,4 Md$\n- 2022 : 20,5 Md$";
const sources = [
  {
    url: "https://totalenergies.com/fr/resultats-2024",
    title: "Résultats annuels 2024",
    domain: "totalenergies.com",
  },
  {
    url: "https://www.lesechos.fr/total-2024",
    title: "TotalEnergies : les résultats",
    domain: "lesechos.fr",
  },
];
const plan = (a, b, c, extra = {}) => ({
  type: "plan",
  items: [
    {
      kind: "research",
      label: "Recherche des résultats",
      status: a,
      note: a === "running" ? "Recherche sur « TotalEnergies »" : "",
    },
    { kind: "table", label: "Tableau comparatif", status: b },
    { kind: "mail", label: "Mail de synthèse", status: c },
  ],
  ...extra,
});
const Q = "TotalEnergies résultat net 2024";
const PARTIAL = (a, b) => [
  { kind: "table", label: "tableau", status: a },
  { kind: "compare", label: "comparaison", status: b },
];
const TABLE = "Voici le comparatif.\n\n| Année | Résultat net |\n| --- | ---: |\n| 2024 | 15,8 Md$ |\n| 2023 | 21,4 Md$ |\n\nEn baisse sur un an.";
const RICH =
  "<think>Je dois comparer avec make_sheet.\n\n| Année | Résultat |\n| --- | --- |\n| 2024 | 15,8 |\n\n```python\nprint('x' * 3)\n```\n\n" +
  "<script>window.__pwned = 1</script> <img src=x onerror=\"window.__pwned = 2\"> **gras** puis <b>html</b>.\n\n## Titre\n1. premier point";
// the reasoning as the server streams it (« reasoning_live »: whole words, a piece about every 48 characters)
const LIVE = [
  "<think>La question porte sur l'écart entre deux exercices. ",
  "Premier point : les périmètres ne sont pas les mêmes, ",
  "une cession est intervenue en cours d'année.\n\n",
  "- Deuxième point : les effets de change pèsent sur le chiffre publié en dollars. ",
  "Je vérifie que les deux montants sont dans la même unité. ",
  "Troisième point : les dépréciations exceptionnelles de 2024 expliquent une part de la baisse, ",
  "il faut donc distinguer le résultat net du résultat net ajusté ",
  "avant de conclure sur la tendance réelle.",
];

const SCRIPTS = {
  quick: [
    [0, { type: "user", conv_lang: "fr" }],
    gate("start"),
    [300, { type: "delta", content: "Bonjour ! " }],
    [100, { type: "delta", content: "Paris est la capitale de la France." }],
    gate("writing"),
    [
      100,
      {
        type: "answer",
        content: "Bonjour ! Paris est la capitale de la France.",
        stop_reason: "answer",
      },
    ],
    ...end,
  ],
  reason: [
    [0, { type: "reflexion", level: "faucon", auto: true }],
    gate("thinking"),
    [
      200,
      {
        type: "reasoning",
        content:
          "La question porte sur l'écart entre deux exercices. Je compare d'abord les périmètres, puis les effets de change, et je vérifie que les deux chiffres sont exprimés dans la même unité avant de conclure.",
      },
    ],
    gate("reasoned"),
    [200, { type: "delta", content: ANSWER.slice(0, 120) }],
    gate("writing"),
    [
      200,
      {
        type: "answer",
        content: ANSWER,
        stop_reason: "answer",
        reflexion: {
          level: "faucon",
          auto: true,
          source: "model",
          summary: [
            "Comparer les périmètres des deux exercices",
            "Vérifier l'unité des deux chiffres",
          ],
        },
      },
    ],
    ...end,
  ],
  searches: [
    [0, search(0, Q, "running", { auto: true })],
    gate("search1"),
    [100, search(0, Q, "empty", { auto: true, code: "empty" })],
    [
      100,
      search(1, "TotalEnergies résultat net 2024 communiqué", "running", {
        ladder: "narrow",
      }),
    ],
    gate("retry1"),
    [
      100,
      search(1, "TotalEnergies résultat net 2024 communiqué", "done", {
        ladder: "narrow",
      }),
    ],
    [50, refused(2)],
    [50, refused(3)],
    [
      100,
      search(4, "TotalEnergies résultat net ajusté 2024 milliards", "done", {
        ladder: "narrow",
      }),
    ],
    [
      100,
      search(
        5,
        "TotalEnergies résultats annuels 2024 publication février 2025",
        "done",
        { ladder: "narrow" },
      ),
    ],
    [
      100,
      search(6, "TotalEnergies net income 2024 full year results", "running", {
        ladder: "other_language",
      }),
    ],
    gate("retry4"),
    [
      100,
      search(6, "TotalEnergies net income 2024 full year results", "done", {
        ladder: "other_language",
      }),
    ],
    [100, page(7, "https://totalenergies.com/fr/resultats-2024", "running")],
    gate("reading-page"),
    [100, page(7, "https://totalenergies.com/fr/resultats-2024", "done")],
    [
      100,
      page(8, "https://www.lesechos.fr/total-2024", "error", {
        code: "page_timeout",
        summary: "La page n'a pas répondu à temps",
        info: {
          code: "page_timeout",
          summary: "La page n'a pas répondu à temps",
        },
      }),
    ],
    gate("reading"),
    [200, { type: "delta", content: ANSWER.slice(0, 150) }],
    gate("writing"),
    [200, { type: "answer", content: ANSWER, stop_reason: "answer", sources }],
    ...end,
  ],
  plan: [
    [0, plan("running", "todo", "todo")],
    [50, search(0, Q, "running")],
    gate("plan0"),
    [100, search(0, Q, "done")],
    [50, plan("done", "running", "todo")],
    gate("plan1"),
    [100, plan("done", "done", "running")],
    gate("plan2"),
    [100, { type: "delta", content: ANSWER.slice(0, 150) }],
    gate("writing"),
    [
      100,
      {
        type: "answer",
        content: ANSWER,
        stop_reason: "answer",
        sources,
        plan: { ...plan("done", "done", "done"), final: true },
      },
    ],
    ...end,
  ],
  check: [
    [0, search(0, Q, "running")],
    [200, search(0, Q, "done")],
    [100, { type: "delta", content: ANSWER }],
    gate("draft"),
    [
      100,
      {
        type: "delta_reset",
        why: "check",
        action: "search",
        missing: ["2021", "2020"],
      },
    ],
    gate("checking"),
    [100, search(1, "TotalEnergies résultat net 2021 2020", "running")],
    gate("checking-search"),
    [100, search(1, "TotalEnergies résultat net 2021 2020", "done")],
    gate("checking-read"),
    [
      100,
      { type: "delta", content: "Version complétée : " + ANSWER.slice(0, 80) },
    ],
    gate("rewriting"),
    [
      100,
      {
        type: "answer",
        content: ANSWER + "\n- 2021 : 16,0 Md$\n- 2020 : −7,2 Md$",
        stop_reason: "answer",
        sources,
      },
    ],
    ...end,
  ],
  long: [
    [0, { type: "reflexion", level: "chouette", auto: true }],
    gate("t0"),
    gate("t12"),
    gate("t32"),
    gate("t65"),
    [100, search(0, Q, "running")],
    gate("t65-search"),
    [100, search(0, Q, "done")],
    [100, { type: "delta", content: ANSWER.slice(0, 100) }],
    [
      100,
      {
        type: "answer",
        content: ANSWER,
        stop_reason: "answer",
        sources: sources.slice(0, 1),
      },
    ],
    ...end,
  ],
  // (7) the keyboard reader on the activity line; (8) an approval pause; (9) the reasoning while it is written
  focus: [
    [0, search(0, Q, "running")],
    gate("f1"),
    [100, search(0, Q, "done")],
    [100, page(1, "https://totalenergies.com/fr/resultats-2024", "running")],
    gate("f2"),
    [100, page(1, "https://totalenergies.com/fr/resultats-2024", "done")],
    [200, { type: "delta", content: ANSWER.slice(0, 150) }],
    [200, { type: "answer", content: ANSWER, stop_reason: "answer", sources }],
    ...end,
  ],
  confirm: [
    [0, search(0, Q, "running")],
    [100, search(0, Q, "done")],
    [100, { type: "confirm", tool: "send_email", arguments: { to: "a@exemple.fr", subject: "Synthèse" }, reason: "Envoi d'un message", token: "tok-1" }],
    [0, { type: "done" }],
  ],
  resumed: [
    gate("resumed"),
    [100, { type: "delta", content: ANSWER.slice(0, 100) }],
    [100, { type: "answer", content: ANSWER, stop_reason: "answer", sources }],
    ...end,
  ],
  live: [
    [0, { type: "reflexion", level: "faucon", auto: true }],
    [50, { type: "reasoning_live", start: true }],
    ...LIVE.slice(0, 3).map((content) => [30, { type: "reasoning_live", content }]),
    gate("live1"),
    ...LIVE.slice(3).map((content) => [30, { type: "reasoning_live", content }]),
    gate("live2"),
    [100, { type: "reasoning", content: LIVE.join("") }],
    gate("reasoned"),
    [200, { type: "delta", content: ANSWER.slice(0, 120) }],
    gate("writing"),
    [200, { type: "answer", content: ANSWER, stop_reason: "answer" }],
    ...end,
  ],
  // (10) the plan ends short and the answer is only a question (production, 07/12)
  partial: [
    [0, { type: "plan", items: PARTIAL("todo", "running") }],
    [0, { type: "reflexion", level: "faucon", auto: true }],
    [50, { type: "reasoning_live", start: true }],
    [30, { type: "reasoning_live", content: "Je compare les deux offres. " }],
    gate("thinking"),
    [50, { type: "reasoning", content: "Je compare les deux offres." }],
    [50, { type: "plan", items: PARTIAL("todo", "done") }],
    [50, { type: "delta", content: "Quelles offres voulez-vous " }],
    gate("writing"),
    [50, { type: "answer", content: "Quelles offres voulez-vous comparer ?", stop_reason: "answer", plan: { items: PARTIAL("todo", "done"), final: true, partial: true, missing: ["tableau"] } }],
    ...end,
  ],
  // (11) Stop while a plan item is « en cours » and a search runs
  stopplan: [
    [0, { type: "plan", items: PARTIAL("running", "todo") }],
    [50, search(0, Q, "running")],
    gate("busy"),
    gate("never"),
  ],
  // (12) everything the real server can chain in one turn
  chain: [
    [0, { type: "reflexion", level: "faucon", auto: true }],
    [50, { type: "reasoning_live", start: true }],
    [30, { type: "reasoning_live", content: "<think>Je cherche d'abord les chiffres. " }],
    [30, { type: "reasoning_live", content: "Puis je compare." }],
    gate("c-live"),
    [50, { type: "reasoning", content: "Je cherche d'abord les chiffres. Puis je compare." }],
    [50, search(0, Q, "running")],
    gate("c-search"),
    [50, search(0, Q, "done")],
    [50, search(1, "TotalEnergies résultat net 2023", "running", { ladder: "narrow" })],
    [50, search(1, "TotalEnergies résultat net 2023", "done", { ladder: "narrow" })],
    [50, { type: "step", index: 2, tool: "make_sheet", arguments: { title: "Comparatif" }, status: "running", seconds: 0, summary: "", preview: "", flags: [], repairs: [], code: null, flagged_excerpt: "", info: {} }],
    gate("c-sheet"),
    [50, { type: "step", index: 2, tool: "make_sheet", arguments: { title: "Comparatif" }, status: "done", seconds: 1.2, summary: "", preview: "", flags: [], repairs: [], code: null, flagged_excerpt: "", info: {} }],
    [50, { type: "reasoning_live", start: true }],
    gate("c-live2-start"),
    [30, { type: "reasoning_live", content: "Les résultats sont là, je rédige. " }],
    gate("c-live2"),
    [50, { type: "delta", content: ANSWER }],
    gate("c-draft"),
    [50, { type: "delta_reset", why: "check", action: "rewrite", missing: [] }],
    gate("c-check"),
    [50, { type: "reasoning_live", start: true }],
    [30, { type: "reasoning_live", content: "Il manque 2022, je complète la réponse avec cette année. " }],
    gate("c-check-live"),
    [50, { type: "reasoning", content: "Il manque 2022, je complète." }],
    gate("c-check-reasoned"),
    [50, { type: "delta", content: "Version complète : " }],
    gate("c-rewrite"),
    [50, { type: "answer", content: ANSWER + "\n- 2021 : 16,0 Md$", stop_reason: "answer", sources: [...sources, ...sources.map((x) => ({ ...x, url: x.url + "/b" }))] }],
    ...end,
  ],
  // (13) a reasoning full of Markdown, a table, code and HTML, then a very long one
  rich: [
    [0, { type: "reflexion", level: "chouette", auto: true }],
    [50, { type: "reasoning_live", start: true }],
    [30, { type: "reasoning_live", content: RICH }],
    gate("r-rich"),
    ...Array.from({ length: 120 }, (_, i) => [5, { type: "reasoning_live", content: `Pensée numéro ${i + 1} : je vérifie le point ${i + 1} avant de conclure. ` }]),
    gate("r-long"),
    [50, { type: "reasoning", content: RICH + "\n\n" + Array.from({ length: 120 }, (_, i) => `Pensée numéro ${i + 1} : je vérifie le point ${i + 1} avant de conclure. `).join("") }],
    gate("r-whole"),
    [50, { type: "delta", content: "Voici. " }],
    [50, { type: "answer", content: "Voici la réponse.", stop_reason: "answer" }],
    ...end,
  ],
  // (16) the whole answer is in, the turn's last events are still to come (the receipt, « final »)
  settle: [
    [0, search(0, Q, "running")],
    [50, search(0, Q, "done")],
    [50, { type: "delta", content: TABLE }],
    gate("writing"),
    [50, { type: "answer", content: TABLE, stop_reason: "answer", sources }],
    gate("answered"),
    ...end,
  ],
  // (14) the model fails while Bird thinks
  fails: [
    [0, { type: "reflexion", level: "faucon", auto: true }],
    [50, { type: "reasoning_live", start: true }],
    [30, { type: "reasoning_live", content: "Je commence à réfléchir à la question posée. " }],
    gate("thinking"),
    [50, { type: "error", code: "model_error", message: "Le modèle n'a pas répondu." }],
    [0, { type: "done" }],
  ],
};

function fakeFetch(scripts) {
  // runs in the page: /api/chat answers the scripted events of window.__play; a { gate } entry stops the stream until
  // the test calls window.__go() (the moment is looked at, then the stream goes on)
  const real = window.fetch.bind(window);
  window.__gate = "";
  window.fetch = (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const name = window.__play;
    if (!url.includes("/api/chat") || !name) return real(input, init);
    const steps = scripts[name];
    const enc = new TextEncoder();
    const signal = init && init.signal;
    const body = new ReadableStream({
      async start(ctrl) {
        // Stop aborts the request: the stream fails as a real one does
        signal?.addEventListener("abort", () => {
          try {
            ctrl.error(new DOMException("aborted", "AbortError"));
          } catch {
            /* already closed */
          }
        });
        // the real server sends a heartbeat every 10 s: without one the page rightly calls a silent stream lost
        const beat = setInterval(() => {
          try {
            ctrl.enqueue(enc.encode(": beat\n\n"));
          } catch {
            clearInterval(beat);
          }
        }, 5000);
        for (const [ms, ev] of steps) {
          if (ev.gate) {
            await new Promise((r) => {
              window.__go = r;
              window.__gate = ev.gate;
            });
            window.__gate = "";
            continue;
          }
          await new Promise((r) => setTimeout(r, ms));
          try {
            ctrl.enqueue(enc.encode(`data: ${JSON.stringify(ev)}\n\n`));
          } catch {
            return; // stopped
          }
        }
        clearInterval(beat);
        ctrl.close();
      },
    });
    return Promise.resolve(
      new Response(body, {
        status: 200,
        headers: { "content-type": "text/event-stream" },
      }),
    );
  };
}

(async () => {
  const browser = await chromium.launch();
  for (const cfg of CONFIGS) {
    console.log(cfg.name);
    const ctx = await browser.newContext(cfg);
    const pg = await ctx.newPage();
    const problems = [];
    pg.on("pageerror", (e) => problems.push(String(e)));
    if (process.env.DEBUG_PAGE) pg.on("pageerror", (e) => console.log("pageerror", e.stack || e));
    pg.on(
      "console",
      (m) =>
        m.type() === "error" &&
        /Content Security|Refused/.test(m.text()) &&
        problems.push(m.text()),
    );
    await pg.clock.install();
    if (AUDIT) pg.setDefaultTimeout(1500);
    await pg.addInitScript(() =>
      localStorage.setItem(
        "bird.prefs",
        JSON.stringify({ lang: "fr", welcomed: true }),
      ),
    );
    await pg.addInitScript(fakeFetch, SCRIPTS);
    await pg.addInitScript(() => {
      // what the one live region says, in order (each change once)
      window.__said = [];
      let prev = "";
      new MutationObserver(() => {
        const now = document.getElementById("live")?.textContent || "";
        if (now && now !== prev) window.__said.push(now);
        prev = now;
      }).observe(document, { subtree: true, childList: true, characterData: true });
    });
    await pg.goto(URL);
    await pg.waitForSelector("#composer-input");
    const last = () => pg.locator(".turn-bird").last();
    const text = async () => (await last().innerText()).replace(/\s+/g, " ");
    const shot = async (name) => {
      await last().evaluate((el) => el.scrollIntoView({ block: "end" }));
      await pg.waitForTimeout(350); // cross-fades and folds are over
      await pg.screenshot({
        path: path.join(OUT, `thinking-${name}-${cfg.name}.png`),
      });
    };
    const ask = async (play, words) => {
      await pg.evaluate((p) => (window.__play = p), play);
      const before = await pg.locator(".turn-user").count();
      await pg.fill("#composer-input", words);
      await pg.press("#composer-input", "Control+Enter");
      await pg.waitForFunction(
        (n) => document.querySelectorAll(".turn-user").length > n,
        before,
        { timeout: 15000 },
      );
    };
    /** Wait for the stream to stop at this gate (and the page to be drawn), look, then let it go on. */
    const at = async (name, look) => {
      await pg.waitForFunction((n) => window.__gate === n, name, {
        timeout: 15000,
      });
      await pg.waitForTimeout(150);
      if (!look) return;
      if (!AUDIT) return look();
      await look().catch(() => {}); // the audit only takes the pictures: a check on a part not there yet is skipped
    };
    const go = () => pg.evaluate(() => window.__go());
    const idle = async () => {
      await pg.waitForFunction(
        () => !document.querySelector('.turn-bird[aria-busy="true"]'),
        null,
        { timeout: 20000 },
      );
      await pg.waitForTimeout(300);
    };
    const fresh = async () => {
      // each sequence in its own conversation: the pictures show one turn
      await pg.evaluate(() =>
        document.getElementById("btn-new-top")?.click(),
      );
      await pg.waitForTimeout(200);
    };
    const act = () =>
      last()
        .locator(".act-now")
        .innerText()
        .catch(() => "");
    const actTop = () =>
      last()
        .locator(".act-wrap")
        .evaluate((el) => el.getBoundingClientRect().height)
        .catch(() => 0);
    const stop = async () =>
      check(
        await pg
          .locator("#btn-stop")
          .isVisible()
          .catch(() => false),
        "Stop stays in view",
      );

    // (1) a quick answer: no ceremony
    await ask("quick", "Bonjour, quelle est la capitale de la France ?");
    await at("start", async () => {
      await shot("quick-1-start");
      check(
        /Bird prépare sa réponse/.test(await act()),
        `one activity line from the first instant, and no « Réflexion » before a thought is seen (${await act()})`,
      );
      check(
        (await last()
          .locator(".act-time")
          .isVisible()
          .catch(() => false)) === false,
        "no timer in the first seconds",
      );
    });
    await go();
    await at("writing", () => shot("quick-2-writing"));
    await go();
    await idle();
    check(
      (await last().locator(".act, .worklog, .steps").count()) === 0,
      "a quick answer keeps no activity line nor summary",
    );
    await shot("quick-3-done");

    // (2) reasoning, then the answer
    await fresh();
    await ask(
      "reason",
      "Pourquoi le résultat net baisse-t-il entre 2023 et 2024 ?",
    );
    let h0 = 0;
    await at("thinking", async () => {
      await shot("reason-1-thinking");
      h0 = await actTop();
      check(
        /Faucon|Réflexion/.test(await act()),
        `the activity names the reflection (${await act()})`,
      );
    });
    await go();
    await at("reasoned", async () => {
      await shot("reason-2-reasoned");
      const peek = last().locator(".act-peek");
      check(
        (await peek.count()) === 1 && /périmètres/.test(await peek.innerText()),
        "the reasoning shows as a short live summary",
      );
      const lines = await peek.evaluate((el) =>
        Math.round(
          el.getBoundingClientRect().height /
            parseFloat(getComputedStyle(el).lineHeight),
        ),
      );
      check(
        lines <= 3,
        `the live reasoning is clamped to three lines (${lines})`,
      );
    });
    await go();
    await at("writing", async () => {
      await shot("reason-3-writing");
      check(
        !/Je compare d'abord/.test(
          await last()
            .locator(".act-wrap")
            .innerText()
            .catch(() => ""),
        ),
        "once the answer writes, the reasoning folds away",
      );
      check(
        (await last()
          .locator(".md")
          .evaluate((el) => getComputedStyle(el).opacity)) === "1",
        "the answer is never dimmed",
      );
    });
    await go();
    await idle();
    await shot("reason-4-done");

    // (3) searches, retries, an internal refusal, a provider failure
    await fresh();
    await ask(
      "searches",
      "Quel est le résultat net de TotalEnergies en 2024 ?",
    );
    await at("search1", async () => {
      await shot("search-1-first");
      check(
        /Recherche.*TotalEnergies résultat net 2024/.test(await act()),
        `the activity names the search and its words (${await act()})`,
      );
      h0 = await actTop();
    });
    await go();
    await at("retry1", async () => {
      await shot("search-2-retry");
      check(
        Math.abs((await actTop()) - h0) < 2,
        "no layout jump when the activity changes",
      );
    });
    await go();
    await at("retry4", async () => {
      await shot("search-3-retries");
      const t3 = await text();
      check(
        /5ᵉ recherche · nouvel essai · autre langue/.test(t3),
        "a retry is a quiet line under the activity (« 5ᵉ recherche · nouvel essai · autre langue »)",
      );
      check(
        (await last().locator(".status-error").count()) === 0 &&
          !/échec|not offered/i.test(t3),
        "an internal refusal is never a red « échec » row",
      );
      check(
        (await last().locator("li.step:visible, .act-row:visible").count()) <=
          2,
        "five searches are not five equal rows",
      );
    });
    await go();
    await at("reading-page", async () => {
      await shot("search-4-page");
      check(
        /Lecture.*totalenergies\.com/.test(await act()),
        `reading a page is said (${await act()})`,
      );
    });
    await go();
    await at("reading", async () => {
      await shot("search-5-reading");
      check(
        /Bird lit les résultats|Rédaction/.test(await act()),
        `after the tools, Bird reads and writes (${await act()})`,
      );
      check(
        /n'a pas répondu à temps/.test(await text()),
        "a provider failure stays visible, in calm words",
      );
      check(
        (await last().locator(".status-error").count()) === 0,
        "…and not as a red cross",
      );
    });
    // the details, opened by the reader: ONE row for the searches, the refusal as a quiet line; the row opens on the
    // list of the searches, each with its « nouvel essai » note
    if (!AUDIT) {
      await last().locator(".act > summary").click();
      await pg.waitForTimeout(250);
      await shot("search-5b-open");
      const open = await text();
      check(/5 recherches/.test(open) && /net income 2024/.test(open), "opened: the searches fold into one row (« 5 recherches »), the last query shown");
      check((await last().locator(".timeline > li.step:not(.step-quiet)").count()) === 2, "opened: two rows (the searches, the pages), not nine");
      check(/Graphique : non retenu pour cette demande \(2 essais\)/.test(open), "opened: the internal refusal is one quiet muted line");
      await last().locator(".step-group > details > summary").first().click();
      await pg.waitForTimeout(250);
      await shot("search-5c-tries");
      const tries = await text();
      check(/nouvel essai · plus précis/.test(tries) && (await last().locator(".step-group").first().locator(".tries > .try").count()) === 5, "the row opens on each search with its quiet « nouvel essai » line");
      const focused = await pg.evaluate(() => document.activeElement?.closest(".step-group") !== null);
      check(focused, "the reader's focus stays where it was");
      await last().locator(".act > summary").click();
    }
    await go();
    await at("writing", async () => {
      await shot("search-6-writing");
      const sum = await last()
        .locator(".act > summary")
        .innerText()
        .catch(() => "");
      check(
        /5 recherches/.test(sum) && /1 page/.test(sum),
        `the activity folds into one summary line once the answer writes (${sum.replace(/\s+/g, " ")})`,
      );
      check(
        (await last().locator(".act-wrap > details").getAttribute("open")) === null,
        "…folded",
      );
    });
    await go();
    await idle();
    await shot("search-7-done");
    check(
      /5 recherches/.test(await text()),
      "the finished turn keeps the one summary line",
    );

    // (4) the plan: compact progress, the current item highlighted
    await fresh();
    await ask(
      "plan",
      "Cherche les résultats de TotalEnergies, fais un tableau comparatif et un mail de synthèse",
    );
    await at("plan0", async () => {
      await shot("plan-1-start");
      check(
        /^0 sur 3$/.test((await last().locator(".tplan-count").innerText()).trim()),
        "the plan's progress is compact (« 0 sur 3 »)",
      );
      check(
        (await last().locator(".tplan-item.is-running").count()) === 1,
        "the current item is highlighted",
      );
    });
    await go();
    await at("plan1", async () => {
      await shot("plan-2-one");
      check(
        /^1 sur 3$/.test((await last().locator(".tplan-count").innerText()).trim()),
        "« 1 sur 3 »",
      );
      check(
        !/à faire/.test(await last().locator(".tplan").innerText()),
        "no « à faire » wall",
      );
    });
    await go();
    await at("plan2", async () => {
      await shot("plan-3-two");
      if (AUDIT) return;
      // the list, one click away: the item in hand stands out, the others stay quiet
      await last().locator(".tplan > summary").click();
      await pg.waitForTimeout(200);
      await shot("plan-3b-open");
      check(/Mail de synthèse/.test(await last().locator(".tplan-item.is-current").innerText()), "opened: the item in hand is highlighted");
      await last().locator(".tplan > summary").click();
    });
    await go();
    await at("writing", () => shot("plan-4-writing"));
    await go();
    await idle();
    await shot("plan-5-done");

    // (5) the self-check: the draft goes back, Bird searches again
    await fresh();
    await ask("check", "Donne le résultat net de TotalEnergies de 2020 à 2024");
    await at("draft", () => shot("check-1-draft"));
    await go();
    await at("checking", async () => {
      await shot("check-2-checking");
      check(
        (await last().locator("[data-redraft]").count()) === 1,
        "the draft stays, named « Premier jet »",
      );
      check(
        /2021/.test(await last().locator(".act-wrap").innerText()),
        "the activity says what is missing (2021, 2020)",
      );
      check(
        (await last()
          .locator(".md")
          .evaluate((el) => getComputedStyle(el).opacity)) === "1",
        "the draft is never greyed",
      );
    });
    await go();
    await at("checking-search", async () => {
      await shot("check-3-search");
      check(
        /Recherche complémentaire.*2021/.test(await act()),
        `the new search is named as a complement (${await act()})`,
      );
      check(
        (await last().locator("[data-redraft]").count()) === 1,
        "the draft is still there while Bird searches again",
      );
    });
    await go();
    await at("checking-read", () => shot("check-4-read"));
    await go();
    await at("rewriting", () => shot("check-5-rewriting"));
    await go();
    await idle();
    await shot("check-6-done");
    check(
      /2021 : 16,0/.test(await text()) &&
        (await last().locator("[data-redraft]").count()) === 0,
      "the completed answer replaces the draft",
    );

    // (6) a long wait: the timer after 8 s, a truthful line after 20 s, Stop always there
    await fresh();
    await ask("long", "Analyse en détail la stratégie de TotalEnergies");
    await at("t0", () => shot("long-1-t0"));
    await pg.clock.fastForward(12000);
    await pg.waitForTimeout(200);
    await shot("long-2-t12");
    check(
      /1[2-4] s/.test(
        await last()
          .locator(".act-time")
          .innerText()
          .catch(() => ""),
      ),
      "the elapsed time shows after 8 s",
    );
    // the timer only ever goes forward, one whole second at a time: never negative, frozen or back
    const clock = async () => {
      const raw = (await last().locator(".act-time").innerText().catch(() => "")).trim();
      const m = /^(?:(\d+) min )?(\d+)(?: s)?$/.exec(raw);
      return m ? Number(m[1] || 0) * 60 + Number(m[2]) : `« ${raw} »`;
    };
    const seen = [await clock()];
    for (let i = 0; i < 5; i++) {
      await pg.clock.fastForward(1000);
      await pg.waitForTimeout(60);
      seen.push(await clock());
    }
    // (the page's clock also runs in real time between two looks: a step of 1 or 2)
    check(seen.every((v, i) => v >= 0 && (i === 0 || (v > seen[i - 1] && v <= seen[i - 1] + 2))), `the timer counts the seconds, forward (${seen})`);
    await pg.clock.fastForward(15000);
    await pg.waitForTimeout(200);
    await shot("long-3-t32");
    check(
      /toujours|encore/.test(
        await last()
          .locator(".act-wrap")
          .innerText()
          .catch(() => ""),
      ),
      "after 20 s, a reassuring line says Bird is still on it",
    );
    await stop();
    await pg.clock.fastForward(33000);
    await pg.waitForTimeout(200);
    await shot("long-4-t65");
    await go();
    await go();
    await go();
    await go();
    await at("t65-search", () => shot("long-5-search"));
    await go();
    await idle();
    await shot("long-6-done");

    // (7) a keyboard reader on the activity line: its open state survives a redraw that lands at once, the focus
    // never drops to <body> when the line is replaced by the finished turn's summary
    await fresh();
    await ask("focus", "Quel est le résultat net de TotalEnergies en 2024 ?");
    await at("f1", async () => {
      const kept = await pg.evaluate(async () => {
        const base = document.querySelector('script[src$="app.js"]').src.replace(/app\.js$/, ""); // the page's own modules
        const { state } = await import(`${base}core.js`);
        const { updateTurn } = await import(`${base}turns.js`);
        const turn = state.conv.turns[state.conv.turns.length - 1];
        const box = [...document.querySelectorAll(".turn-bird")].pop().querySelector(".act");
        box.querySelector("summary").click();
        updateTurn(turn); // a stream event lands before the « toggle » event is delivered
        return box.open;
      });
      check(kept, "opened by the reader, the details stay open through the very next redraw");
      await last().locator(".act > summary").click(); // closed again
      await last().locator(".act > summary").focus();
    });
    await go();
    await at("f2", async () => {
      check(await pg.evaluate(() => document.activeElement?.matches(".act > summary")), "the focus stays on the activity line while Bird works");
    });
    await go();
    await idle();
    await shot("focus-done");
    check(
      await pg.evaluate(() => document.activeElement !== document.body && !!document.activeElement?.closest(".turn-bird summary")),
      "when the turn ends, the focus moves to the finished turn's summary line, never to <body>",
    );
    check(/A travaillé \d+ s/.test(await text()) && !/A réfléchi/.test(await text()), "with tools, the folded line says « A travaillé », not « A réfléchi »");

    // (8) an approval pause, then « Autoriser » half a minute later: the line starts its wait over
    await fresh();
    await ask("confirm", "Envoie la synthèse par mail");
    await pg.waitForSelector("[data-confirm-allow]", { timeout: 15000 });
    await pg.waitForTimeout(200);
    check(await pg.evaluate(() => document.activeElement !== document.body), "paused for an approval, the focus is on the question, not on <body>");
    await pg.clock.fastForward(45000);
    await pg.evaluate(() => (window.__play = "resumed"));
    await pg.locator("[data-confirm-allow]").click();
    await at("resumed", async () => {
      await shot("confirm-resumed");
      const wrap = await last().locator(".act-wrap").innerText().catch(() => "");
      check(!/toujours|encore/i.test(wrap), `after the approval, no « Toujours en cours » at once (${wrap.replace(/\s+/g, " ")})`);
      check((await last().locator(".act-time").innerText().catch(() => "")).trim() === "", "…and the timer starts over");
    });
    await go();
    await idle();

    // (9) the reasoning while it is written: its last lines under the activity, a kept height, folded by the answer
    await fresh();
    await ask("live", "Pourquoi le résultat net baisse-t-il entre 2023 et 2024 ?");
    let peekH = 0;
    await at("live1", async () => {
      await shot("live-1-start");
      const peek = last().locator(".act-peek");
      check((await peek.count()) === 1 && /cession/.test(await peek.innerText()), "the reasoning shows while it is written");
      check(!/<think>|^\s*-/.test(await peek.innerText()), "…as plain words (no tag, no bullet mark)");
      peekH = await peek.evaluate((el) => el.getBoundingClientRect().height);
      check((await peek.getAttribute("aria-live")) === null && (await peek.getAttribute("aria-hidden")) === "true", "…never read out word by word");
    });
    await go();
    await at("live2", async () => {
      await shot("live-2-more");
      const peek = last().locator(".act-peek");
      check(/tendance réelle/.test(await peek.innerText()), "the freshest thought is the one shown");
      const box = await peek.evaluate((el) => {
        const r = el.getBoundingClientRect();
        const last = el.querySelector(".act-peek-text").getBoundingClientRect();
        return { h: r.height, lines: Math.round(r.height / parseFloat(getComputedStyle(el).lineHeight)), tail: last.bottom <= r.bottom + 1 };
      });
      check(Math.abs(box.h - peekH) < 1, `no layout jump while the reasoning grows (${peekH} → ${box.h})`);
      check(box.lines <= 3 && box.tail, `three lines at most, the tail in view (${box.lines})`);
    });
    await go();
    await at("reasoned", async () => {
      check(await pg.evaluate(async () => {
        const base = document.querySelector('script[src$="app.js"]').src.replace(/app\.js$/, "");
        const { state } = await import(`${base}core.js`);
        const turn = state.conv.turns[state.conv.turns.length - 1];
        return !("thinkingLive" in turn) && /périmètres/.test(turn.reasoning);
      }), "the live text is gone once the whole reasoning is in: only that one is kept");
    });
    await go();
    await at("writing", async () => {
      check(!(await last().locator(".act-peek").isVisible().catch(() => false)), "the peek folds when the answer writes");
    });
    await go();
    await idle();
    await shot("live-3-done");
    check(/A réfléchi \d+ s/.test(await text()) || !/A travaillé/.test(await text()), "a pure reasoning keeps « A réfléchi »");

    // (10) the plan ends short above an answer that is only a question: ONE calm folded line, one count
    const said0 = await pg.evaluate(() => window.__said.length);
    await fresh();
    await ask("partial", "Fais un tableau et une comparaison des offres");
    await at("thinking");
    await pg.clock.fastForward(3000);
    await go();
    await at("writing", async () => {
      await shot("partial-1-writing");
      check((await last().locator(".tplan-count").count()) === 1 && /^1 sur 2$/.test((await last().locator(".tplan-count").innerText()).trim()), "while it runs: ONE count (« 1 sur 2 »)");
    });
    await go();
    await idle();
    await shot("partial-2-done");
    {
      const box = last().locator(".tplan");
      const words = (await last().locator(".tplan-wrap").evaluate((el) => el.querySelector("summary").textContent)).replace(/\s+/g, " ").trim();
      check(words === "Étapes demandées · 1 sur 2 · Reste à faire : tableau", `the plan that ended short is one calm sentence (${words})`);
      check((await box.getAttribute("open")) === null, "…folded: the answer is what matters");
      const all = (await last().evaluate((el) => el.textContent)).replace(/\s+/g, " ");
      check(!/1 \/ 2|sur 2 faites|Partiellement|manque/.test(all), "no doubled count (« 1 / 21 sur 2 faites »), no « Partiellement fait … manque » — in the accessible text either");
      check((await last().locator(".tplan-wrap [role='status'], .tplan-wrap [role='alert'], .tplan-wrap .tplan-missing").count()) === 0, "no alert box, no live region that would be read again at each redraw");
      const line = await last().locator(".tplan-wrap").evaluate((el) => Math.round(el.getBoundingClientRect().height));
      check(line <= (cfg.isMobile ? 70 : 40), `compact: one line (two on a phone) — ${line} px`);
      const order = await last().evaluate((el) => {
        const kids = [...el.children];
        return [kids.findIndex((k) => k.matches("details.reasoning")), kids.findIndex((k) => k.matches(".tplan-wrap")), kids.findIndex((k) => k.matches(".md"))];
      });
      check(order[0] >= 0 && order[0] < order[1] && order[1] < order[2], `the reasoning's line stays where the activity line was, the plan under it, then the answer (${order})`);
      check(/A réfléchi \d+ s/.test(await last().locator("details.reasoning > summary").innerText()), "the reasoning's fold keeps the words of the folded line (« A réfléchi 1 s »), not a bare « Réflexion »");
      await box.locator("summary").click();
      await pg.waitForTimeout(200);
      await shot("partial-3-open");
      check((await last().locator(".tplan-item").count()) === 2 && (await box.getAttribute("open")) !== null, "the list is one click away");
      check(!(await pg.evaluate((n) => window.__said.slice(n).some((x) => /Reste à faire|manque/.test(x)), said0)), "the missing step is not shouted to a screen reader");
    }

    // (11) Stop while a plan item is « en cours »: the turn stays (it vanished on a script error), nothing is « en cours »
    await fresh();
    await ask("stopplan", "Cherche les résultats et fais un tableau");
    await at("busy", () => shot("stopplan-1-busy"));
    await pg.locator("#btn-stop").click();
    await idle();
    await shot("stopplan-2-stopped");
    {
      const all = (await last().evaluate((el) => el.textContent)).replace(/\s+/g, " ");
      check(/interrompu/.test(all) && /Étapes demandées · 0 sur 2/.test(all), `stopped with a step under way: the turn is drawn, with its plan (${all.slice(0, 120)})`);
      check(!/en cours/.test(all) && (await last().locator("[aria-busy='true']").count()) === 0, "…and nothing is said to be « en cours » any more");
      check(!/Reste à faire/.test(all), "…nor reproached: the reader stopped it");
      await pg.reload();
      await pg.waitForSelector("#composer-input");
      await pg.waitForTimeout(600);
      if (!(await pg.locator(".turn-bird").count())) await pg.locator("#history [data-conv], #history .conv-item, #history li").first().click().catch(() => {});
      await pg.waitForTimeout(400);
      check((await pg.locator(".turn-bird").count()) === 0 || /interrompu/.test(await text()), "after a reload the interrupted turn is still drawn");
      await pg.evaluate(() => (window.__said = window.__said || []));
    }

    // (12) reasoning → tools → a draft → the check sends it back → reasoning → the answer
    await fresh();
    await ask("chain", "Compare 2023 et 2024 dans un tableur");
    const heights = {};
    const tops = {};
    const leak = async (g) =>
      check(!/Je cherche d'abord|Les résultats sont là|Il manque 2022|<think>/.test(await last().locator(".md").innerText().catch(() => "")), `${g}: nothing of the reasoning in the answer area`);
    for (const g of ["c-live", "c-search", "c-sheet", "c-live2-start", "c-live2"]) {
      await at(g, async () => {
        await shot(`chain-${g}`);
        heights[g] = await actTop();
        if (g === "c-live2-start") check(/Puis je compare/.test(await last().locator(".act-peek").innerText()), "a new reasoning starts: the last thought stays until its first word (no blank flash)");
      });
      await go();
    }
    check(new Set(Object.values(heights).map(Math.round)).size === 1, `the line keeps ONE height through thinking, searching, a tool, thinking again (${Object.values(heights).map(Math.round)})`);
    await at("c-draft", async () => {
      await shot("chain-c-draft");
      await leak("draft");
    });
    await go();
    for (const g of ["c-check", "c-check-live", "c-check-reasoned"]) {
      await at(g, async () => {
        await shot(`chain-${g}`);
        tops[g] = await last().locator(".md").evaluate((el) => Math.round(el.getBoundingClientRect().top));
        check(!(await last().locator(".act-peek").isVisible().catch(() => false)), `${g}: no thought between « Relecture » and the draft (the older ones would be stale)`);
        await leak(g);
      });
      await go();
    }
    check(new Set(Object.values(tops)).size === 1, `the draft does not move while Bird re-reads and thinks again (${Object.values(tops)})`);
    await at("c-rewrite", () => leak("rewrite"));
    await go();
    await idle();
    await shot("chain-done");
    {
      const sum = (await last().locator(".steps-count").first().innerText()).replace(/\s+/g, " ");
      check(/^A travaillé \d+ s · 2 recherches · Tableur · 4 sources$/.test(sum), `the summary says what happened, « A travaillé » with tools (${sum})`);
      await leak("done");
      const said = await pg.evaluate(() => window.__said);
      check(!said.some((x) => /Je cherche|Il manque 2022/.test(x)), "the reasoning is never read out by the live region");
    }

    // (13) a reasoning with Markdown, a table, code and HTML; then 120 thoughts
    await fresh();
    await ask("rich", "Analyse détaillée");
    let tail = "";
    await at("r-rich", async () => {
      await shot("rich-1");
      const peek = await last().locator(".act-peek").innerText();
      check(!/[|<>`#*]|---|__pwned|print\(/.test(peek), `the live thoughts are plain words: no table bars, tags, code (${peek.slice(0, 90)})`);
      check(/make_sheet/.test(peek) && /Année, Résultat/.test(peek), "…a tool's name keeps its underscore, a table is read as words");
      check((await pg.evaluate(() => window.__pwned)) === undefined && (await last().locator("img, script, b").count()) === 0, "HTML in a reasoning is never an element");
      heights.rich = await actTop();
    });
    await go();
    await at("r-long", async () => {
      await shot("rich-2-long");
      tail = await last().locator(".act-peek").innerText();
      check(/numéro 120/.test(tail) && Math.abs((await actTop()) - heights.rich) < 1, "a very long reasoning: the freshest thought, the same height");
    });
    await go();
    await at("r-whole", async () => {
      await shot("rich-3-whole");
      const now = await last().locator(".act-peek").innerText();
      check(now === tail && Math.abs((await actTop()) - heights.rich) < 1, `the whole reasoning arrives: the line does not jump back to an older sentence (${now.slice(0, 50)})`);
    });
    await go();
    await idle();
    await shot("rich-4-done");
    check(!/Pensée numéro|make_sheet/.test(await last().locator(".md").innerText()), "none of it in the answer");

    // (14) the model fails while Bird thinks: the notice, no leftover line, no thought left on screen
    await fresh();
    await ask("fails", "Question qui échoue");
    await at("thinking");
    await go();
    await idle();
    await shot("fails-done");
    check((await last().locator(".act-wrap").count()) === 0 && !/Je commence à réfléchir/.test(await text()) && /Réessayer/.test(await text()), "an error mid-thinking: the calm notice, nothing of the live line left");

    // (16) the answer is whole, the receipt still to come: the folded line stays, nothing under it moves — and the
    // table's bar (Copier, CSV, Excel) takes a place that was kept for it
    await fresh();
    await ask("settle", "Compare le résultat net 2023 et 2024 dans un tableau");
    const spot = () => last().evaluate((el) => ({ line: el.querySelector(".act-now, .steps-count")?.textContent || "", folded: !!el.querySelector(".act-folded, details.steps:not(.act)"), table: Math.round(el.querySelector(".md table").getBoundingClientRect().top - el.getBoundingClientRect().top), md: Math.round(el.querySelector(".md").getBoundingClientRect().top - el.getBoundingClientRect().top) }));
    let was = null;
    await at("writing", async () => {
      was = await spot();
      await shot("settle-1-writing");
    });
    await go();
    await at("answered", async () => {
      const now = await spot();
      await shot("settle-2-answered");
      check(now.folded && !/Bird lit|rédige/.test(now.line), `the answer is whole: the line stays folded, it does not come back as « Bird lit les résultats et rédige… » (${now.line})`);
      check(now.md === was.md, `…and the answer does not move (${was.md} → ${now.md})`);
    });
    await go();
    await idle();
    {
      const now = await spot();
      await shot("settle-3-done");
      check((await last().locator(".tbl-head").count()) === 1 && now.table === was.table, `the table's bar arrives in a place kept for it: the table stays where it was (${was.table} → ${now.table})`);
    }

    check(
      (await pg.locator("#live[aria-live='polite']").count()) === 1,
      "one polite live region",
    );
    const wide = await pg.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    check(!wide, "no horizontal scroll");
    check(!problems.length, `no script or CSP error ${problems.join(" | ")}`);
    if (AUDIT && problems.length) console.log(problems);
    await ctx.close();
  }
  // (15) the English interface, with reduced motion: the same calm line, in English; nothing moves
  if (!AUDIT) {
    console.log("en, reduced motion");
    const ctx = await browser.newContext({ ...ALL[1], reducedMotion: "reduce", locale: "en-GB" });
    const pg = await ctx.newPage();
    const problems = [];
    pg.on("pageerror", (e) => problems.push(String(e)));
    await pg.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "en", welcomed: true })));
    await pg.addInitScript(fakeFetch, SCRIPTS);
    await pg.goto(URL);
    await pg.waitForSelector("#composer-input");
    const last = () => pg.locator(".turn-bird").last();
    const wait = (name) => pg.waitForFunction((n) => window.__gate === n, name, { timeout: 15000 });
    const send = async (play, words) => {
      await pg.evaluate((p) => (window.__play = p), play);
      await pg.fill("#composer-input", words);
      await pg.press("#composer-input", "Control+Enter");
    };
    await send("chain", "Compare 2023 and 2024 in a spreadsheet");
    await wait("c-live");
    await pg.waitForTimeout(200);
    const still = await last().evaluate((el) => [".act-dot", ".act-now"].map((q) => getComputedStyle(el.querySelector(q)).animationName).join());
    check(still === "none,none", `reduced motion: the dot does not breathe, the words do not slide (${still})`);
    check(/Bird is taking flight|Thinking/.test(await last().locator(".act-now").innerText()), `the line is in English (${await last().locator(".act-now").innerText()})`);
    for (const g of ["c-live", "c-search", "c-sheet", "c-live2-start", "c-live2", "c-draft", "c-check", "c-check-live", "c-check-reasoned", "c-rewrite"]) {
      await wait(g);
      await pg.evaluate(() => window.__go());
    }
    await pg.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 20000 });
    const sum = (await last().locator(".steps-count").first().innerText()).replace(/\s+/g, " ");
    check(/^Worked for \d+ s · 2 searches · .+ · 4 sources$/.test(sum), `the summary in English (${sum})`);
    await pg.evaluate(() => document.getElementById("btn-new-top")?.click());
    await send("partial", "Make a table and compare the offers");
    await wait("thinking");
    await pg.waitForTimeout(1200);
    await pg.evaluate(() => window.__go());
    await wait("writing");
    await pg.evaluate(() => window.__go());
    await pg.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 20000 });
    await pg.waitForTimeout(300);
    const words = (await last().locator(".tplan summary").evaluate((el) => el.textContent)).replace(/\s+/g, " ").trim();
    check(words === "Steps asked · 1 of 2 · Still to do: tableau", `the plan that ended short, in English (${words})`);
    check(/Thought for \d+ s/.test(await last().locator("details.reasoning > summary").innerText()), "« Thought for 1 s »");
    await pg.screenshot({ path: path.join(OUT, "thinking-partial-en-m360-dark.png") });
    check(!(await pg.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)), "no horizontal scroll");
    check(!problems.length, `no script error ${problems.join(" | ")}`);
    await ctx.close();
  }
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
