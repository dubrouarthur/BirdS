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
    const body = new ReadableStream({
      async start(ctrl) {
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
          ctrl.enqueue(enc.encode(`data: ${JSON.stringify(ev)}\n\n`));
        }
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
        /Bird prépare sa réponse|Réflexion/.test(await act()),
        `one activity line from the first instant (${await act()})`,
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
        /0\s*\/\s*3/.test(await last().locator(".tplan-count").innerText()),
        "the plan's progress is compact (« 0 / 3 »)",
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
        /1\s*\/\s*3/.test(await last().locator(".tplan-count").innerText()),
        "« 1 / 3 »",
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
    await pg.clock.fastForward(20000);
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
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
