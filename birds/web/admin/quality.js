// The only input is the aggregate produced by scripts/atelier_report.py. Keep
// it in this view, never upload, persist or echo file contents or custom labels.
const modes = ["agent", "work-code", "work-docs", "studio", "atelier", "chat", "other"];
const outcomes = ["completed", "partial", "failed", "fallback", "cancelled"];
const timings = ["waited", "after_slot", "first_content", "tool_assembly", "total"];
const stages = {
  office_init: "office", office_machine: "machine", office_session: "session", office_cli: "engine",
  office_collect: "collect", policy: "policy", owner: "policy", budget: "policy", relay: "relay",
  configuration: "policy", machine: "machine", health: "machine", isolation: "machine", runner: "machine",
  engine: "engine", session: "session", prepare: "session", upload: "session", launch: "engine",
  poll: "engine", finish: "collect", recover: "collect", page: "page", finished: "finished", unknown: "unknown",
};

function requireValue(ok) {
  if (!ok) throw new Error("invalid aggregate");
}

function count(n, max = Number.MAX_SAFE_INTEGER) {
  requireValue(Number.isSafeInteger(n) && n >= 0 && n <= max);
  return n;
}

function timing(data, max) {
  const n = count(data.n, max);
  const duration = v => Number.isFinite(v) && v >= 0 && v < 86400000;
  requireValue(n ? duration(data.median) : data.median === null);
  requireValue(n >= 20 ? duration(data.p95) && data.p95 >= data.median : data.p95 === null);
  return { n, median: data.median, p95: data.p95 };
}

function entries(data) {
  requireValue(data && typeof data === "object" && !Array.isArray(data));
  return Object.entries(data);
}

export function readQuality(data) {
  const events = count(data.events), requests = count(data.relay.events);
  requireValue(events + requests > 0);
  const turns = {};
  let total = 0;
  for (const key of outcomes) {
    turns[key] = timing(data.outcomes_ms[key], events);
    total += turns[key].n;
  }
  requireValue(total === events);
  const repairs = data.draft_repairs;
  entries(repairs);
  const pending = count(repairs.pending ?? 0, events);
  const rechecked = count(repairs.rechecked ?? 0, events - pending);
  const published = count(repairs.rechecked_and_published ?? 0, Math.min(rechecked, turns.completed.n));
  const issues = {};
  let interrupted = 0;
  for (const [stage, value] of entries(data.partial_or_failed_by_stage)) {
    requireValue(Object.hasOwn(stages, stage));
    const key = stages[stage];
    interrupted += count(value, events);
    issues[key] = (issues[key] || 0) + value;
  }
  requireValue(interrupted === turns.partial.n + turns.failed.n);
  const relay = [];
  let seen = 0;
  for (const [mode, group] of entries(data.relay.by_mode)) {
    requireValue(modes.includes(mode));
    const calls = count(group.requests, requests);
    const ok = count(group.ok, calls);
    const times = timings.map(key => ({ key, ...timing(group.success_ms[key], ok) }));
    requireValue(calls && group.success_ms.total.n === ok);
    relay.push({ mode, calls, ok, times });
    seen += calls;
  }
  requireValue(seen === requests);
  return { events, requests, turns, pending, rechecked, published, issues, relay, ignored: count(data.ignored_lines) };
}

const labels = {
  title: ["Qualité de l’agent", "Agent quality"],
  open: ["Ouvrir un bilan", "Open report"], clear: ["Effacer", "Clear"],
  help: ["Choisissez le bilan JSON produit par atelier_report.py. Il reste sur cet appareil.",
    "Choose the JSON report from atelier_report.py. It stays on this device."],
  invalid: ["Bilan illisible ou incomplet. Générez un nouveau bilan avec atelier_report.py.",
    "Invalid or incomplete report. Generate a fresh report with atelier_report.py."],
  loaded: ["Bilan ouvert", "Report loaded"], cleared: ["Bilan effacé", "Report cleared"],
  ignored: ["Lignes ignorées", "Skipped lines"], turns: ["Tours de l’Atelier", "Workshop turns"],
  completed: ["Terminés", "Completed"], failed: ["En échec", "Failed"], partial: ["Partiels", "Partial"],
  cancelled: ["Annulés", "Cancelled"], fallback: ["Mode de repli", "Fallback"],
  fixes: ["Corrections des aperçus", "Preview repairs"], pending: ["À revérifier", "Awaiting recheck"],
  rechecked: ["Revérifiées", "Rechecked"], published: ["Dont publiées après succès", "Of which published after success"],
  stages: ["Dernière étape des tours partiels ou en échec", "Last step of partial or failed turns"],
  page: ["Vérification de la page", "Page checks"], session: ["Préparation", "Preparation"],
  engine: ["Exécution", "Execution"], finished: ["Fin du tour", "End of turn"],
  office: ["Ouverture du document", "Opening document"], machine: ["Machine", "Machine"],
  policy: ["Accès et configuration", "Access and setup"], collect: ["Récupération", "Recovery"],
  unknown: ["Étape inconnue", "Unknown step"], relay: ["Relais", "Relay"],
  model: ["Requêtes au modèle", "Model requests"], errors: ["Erreurs", "Errors"],
  hint: ["Médianes des requêtes réussies, réseau compris. Un tour peut appeler le modèle plusieurs fois.",
    "Medians for successful requests, including network time. One turn can call the model several times."],
  n: ["Nb", "Count"], median: ["Médiane", "Median"], p95: ["P95", "P95"],
  stage: ["Délai", "Timing"], waited: ["Avant attribution", "Before slot"],
  after_slot: ["Du créneau au premier jeton", "Slot to first token"],
  first_content: ["Premier texte depuis le début", "First text from start"],
  tool_assembly: ["Assemblage des appels d’outils", "Tool call assembly"],
  total: ["Durée totale", "Total time"], agent: ["Agent", "Agent"], atelier: ["Atelier", "Workshop"],
  chat: ["Chat", "Chat"], studio: ["Studio", "Studio"], other: ["Autres", "Other"],
  "work-code": ["Code", "Code"], "work-docs": ["Documents", "Documents"],
};

export function qualityView(h, lang) {
  const t = key => labels[key][lang === "en" ? 1 : 0];
  const format = new Intl.NumberFormat(lang);
  const time = ms => ms == null ? "—" : format.format(ms) + " ms";
  const line = (k, v) => h("div", {}, [h("dt", {text: t(k)}), h("dd", {text: format.format(v)})]);
  const group = (key, rows) => h("div", {}, [
    h("h3", {text: t(key)}), h("dl", {}, rows.map(([k, v]) => line(k, v))),
  ]);

  function render(report) {
    const {events, turns, issues, pending, rechecked, published, relay, requests} = report;
    const counts = Object.entries(issues).sort((a, b) => b[1] - a[1]);
    return [
      report.ignored ? h("p", {class: "note", text: t("ignored") + " · " + format.format(report.ignored)}) : null,
      events ? h("div", {class: "quality-grid"}, [
        group("turns", outcomes.map(key => [key, turns[key].n])),
        group("fixes", [["pending", pending], ["rechecked", rechecked], ["published", published]]),
        counts.length ? group("stages", counts) : null,
      ]) : null,
      requests ? h("h3", {text: t("model") + " · " + format.format(requests)}) : null,
      requests ? h("p", {class: "muted", text: t("hint")}) : null,
      ...relay.map(({mode, calls, ok, times}) => h("details", {open: relay.length === 1}, [
        h("summary", {text: t(mode) + " · " + format.format(calls) + " · " + t("errors") + " " + format.format(calls - ok)}),
        ok ? h("div", {class: "quality-times", role: "table", "aria-label": t(mode)}, [
          h("div", {role: "row"}, ["stage", "median", "n", "p95"].map(key => h("span", {role: "columnheader", text: t(key)}))),
          ...times.filter(row => row.n).map(({key, median, n, p95}) => h("div", {role: "row"},
            [t(key), time(median), format.format(n), time(p95)].map((text, i) => h("span", {role: i ? "cell" : "rowheader", text})))),
        ]) : null,
      ])),
    ].filter(Boolean);
  }

  const body = h("div", {class: "quality-body"});
  const status = h("span", {role: "status", class: "muted"});
  let revision = 0;
  const clear = h("button", {type: "button", class: "btn btn-quiet", hidden: true, text: t("clear"),
    onclick: () => {
      revision++;
      body.replaceChildren();
      status.textContent = t("cleared");
      clear.hidden = true;
      open.focus();
    }});
  const file = h("input", {type: "file", accept: ".json,application/json", hidden: true, onchange: async () => {
    const chosen = file.files[0];
    file.value = "";
    if (!chosen) return;
    const id = ++revision;
    try {
      requireValue(chosen.size <= 256 * 1024);
      const content = await chosen.text();
      if (revision !== id || !body.isConnected) return;
      body.replaceChildren(...render(readQuality(JSON.parse(content))));
      clear.hidden = false;
      status.textContent = t("loaded");
    } catch {
      if (revision !== id) return;
      body.replaceChildren();
      clear.hidden = true;
      status.textContent = t("invalid");
    }
  }});
  const open = h("button", {type: "button", class: "btn btn-outline", text: t("open"), onclick: () => file.click()});
  return h("section", {class: "block quality", "aria-labelledby": "quality-heading"}, [
    h("div", {class: "msg-heading"}, [h("h2", {id: "quality-heading", text: t("title")}),
      h("div", {class: "msg-meta"}, [file, open, clear])]),
    h("p", {class: "muted", text: t("help")}), status, body,
  ]);
}
