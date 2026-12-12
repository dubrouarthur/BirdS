// Follow-up chips under the last answer and one-click transforms of the answer. Bird writes its own next steps
// (the ``suggestions`` event, birds/harness/nextsteps.py: the user's voice, validated server side); the widget
// chips below (weather, map, draft, table) are deterministic and fill in. A chip only sends a request the user
// could have typed; the harness reads it like any other.
import { h, state, t } from "./core.js";
import { mods } from "./lazy.js"; // the canvas is loaded on first need: before it, there is no deck to suggest for
import { siteMore } from "./followups-data.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const L = (fr, en) => (lang() === "en" ? en : fr);

/** Is there a Markdown table with figures in the answer (two rows or more)? */
export function hasNumericTable(text) {
  const rows = String(text || "")
    .split("\n")
    .filter((l) => /^\s*\|.+\|\s*$/.test(l) && !/^\s*\|?\s*:?-{2,}/.test(l));
  return (
    rows.length >= 3 && rows.slice(1).filter((r) => /\d/.test(r)).length >= 2
  );
}

const FR_WORDS = new Set(("le la les des du un une et en au aux pour avec sur dans ce cette ces vous nous votre vos " +
  "notre nos est sont je bonjour merci cordialement bien à de que qui pas").split(" "));
const EN_WORDS = new Set(("the a an and for with on in this that these you we your our is are i hello hi thanks " +
  "regards best to of not will be").split(" "));

/** The language a text is written in ("fr" | "en"), from its function words: a mail's own language, not the UI's. */
export function textLang(text) {
  const words = String(text || "").toLowerCase().match(/[a-zà-öø-ÿœæ']+/g) || [];
  let fr = /[éèêàùçôîœ]/.test(String(text || "")) ? 2 : 0;
  let en = 0;
  for (const w of words) {
    if (FR_WORDS.has(w)) fr++;
    if (EN_WORDS.has(w)) en++;
  }
  return en > fr ? "en" : "fr";
}

const SHORT_TEXT = 600; // nextsteps.SHORT_ANSWER: a text this short is not offered « shorter »
const dayAt = (s) => new Date(`${s}T12:00:00Z`);

/** The first point of a numbered list in an answer (« 1. **Énergie solaire** : … » → « Énergie solaire »), or "". */
export function firstPoint(text) {
  const m = String(text || "").match(/^\s*1[.)]\s+(.+)$/m);
  if (!m || !/^\s*2[.)]\s+\S/m.test(String(text))) return "";
  const head = m[1].replace(/\[\d+\]/g, "").replace(/[*_`#]/g, "").split(/\s[:—–-]\s|:\s|\.\s/)[0].trim();
  return head.length >= 3 && head.length <= 80 ? head.replace(/[.:;,]$/, "") : "";
}

const TIME_X = /^(?:\d{4}-\d{2}(?:-\d{2})?|(?:1[89]|20|21)\d{2}|(?:t|q)[1-4]\s+\d{4}|\d{4}\s*(?:t|q)[1-4])$/i;
// a month's name, whole or cut (« janv. », « Sept », "Aug"), with its year or not: never a word that only starts
// like one (« Marseille », « Mayotte », « Decathlon » are categories)
const MONTHS = new RegExp(
  "^(?:janv(?:ier)?|f[ée]vr?(?:ier)?|mars|avr(?:il)?|mai|juin|juil(?:let)?|ao[uû]t|sept(?:embre)?|oct(?:obre)?|" +
    "nov(?:embre)?|d[ée]c(?:embre)?|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|" +
    "sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\\.?(?:\\s+\\d{4})?$",
  "i",
);

/** Is a chart's x column time (ISO dates, months, years, quarters, month names)? Such a series keeps its order. */
export function timeLike(xs) {
  const vals = (xs || []).map((x) => String(x ?? "").trim()).filter(Boolean);
  return vals.length >= 2 && vals.every((x) => TIME_X.test(x) || MONTHS.test(x));
}

/** A chart of a public source the harness fetched (open data, markets, statistics), not the user's own rows. */
export function chartOfSource(chart) {
  return !!(chart && (chart.data_source || chart.source === "data"));
}

// countries a statistics chart compares (the names get_statistics writes as its columns, FR and EN), and the one to
// add next with its label: « Ajoute l'Allemagne » (articles written out, never « Ajoute Allemagne »)
const COUNTRIES = [
  ["Allemagne", "Germany", "Ajoute l'Allemagne"],
  ["France", "France", "Ajoute la France"],
  ["Royaume-Uni", "United Kingdom", "Ajoute le Royaume-Uni"],
  ["Italie", "Italy", "Ajoute l'Italie"],
  ["Espagne", "Spain", "Ajoute l'Espagne"],
  ["États-Unis", "United States", "Ajoute les États-Unis"],
  ["Japon", "Japan", "Ajoute le Japon"],
  ["Chine", "China", "Ajoute la Chine"],
];
const KNOWN_PLACES = new Set(
  ["Belgique", "Belgium", "Pays-Bas", "Netherlands", "Suisse", "Switzerland", "Canada", "Inde", "India", "Brésil",
    "Brazil", "Union européenne", "European Union", "Zone euro", "Euro area", "Monde", "World"].concat(
    COUNTRIES.flatMap((c) => [c[0], c[1]]),
  ),
);

/** The next steps of a public series with no card (get_statistics): add a country (when it compares countries),
 * start earlier (yearly series that start after 2000), the other form of a timeline (bars ⇄ line, an edit of its own
 * rows). Each prompt is a request get_statistics reads (« PIB : France, Japon, Allemagne depuis 2010 »);
 * nothing generic, nothing when the title or the columns do not say what the series is. */
export function statsAsks(chart) {
  const out = [];
  const indicator = String(chart?.title || "").split(/[,(]/)[0].trim();
  const places = (chart?.columns || []).slice(1).map((c) => String(c || "").trim()).filter(Boolean);
  if (!indicator || indicator.length > 40 || !places.length) return out;
  const xs = (chart.rows || []).map((r) => String(r?.[0] ?? "").trim());
  const y0 = /^(?:19|20)\d\d$/.test(xs[0] || "") ? Number(xs[0]) : null;
  const since = y0 ? L(` depuis ${y0}`, ` since ${y0}`) : "";
  const ask = (list, tail) => L(`${indicator} : ${list.join(", ")}${tail}`, `${indicator}: ${list.join(", ")}${tail}`);
  if (places.length < 5 && places.every((p) => KNOWN_PLACES.has(p))) {
    const add = COUNTRIES.find((c) => !places.includes(c[0]) && !places.includes(c[1]));
    if (add)
      out.push({ label: L(add[2], `Add ${add[1]}`), prompt: ask([...places, L(add[0], add[1])], since), kind: "follow",
        covers: [add[0], add[1]] });
  }
  if (y0 && y0 > 2000 && xs.every((x) => /^(?:19|20)\d\d$/.test(x))) {
    const from = y0 - 10 - (y0 % 5);
    out.push({ label: L(`Depuis ${from}`, `Since ${from}`), prompt: ask(places, L(` depuis ${from}`, ` since ${from}`)),
      kind: "follow", covers: [String(from)] });
  }
  if (chart.type === "line" && (chart.rows || []).length <= 30)
    out.push({ label: L("En barres", "As bars"), prompt: L("Mets ce graphique en barres.", "Show this chart as bars."),
      kind: "follow", covers: ["barres", "bars", "histogramme"] });
  return out.slice(0, 3);
}

/** The next asks a card carries (widgets.widgetAsks, once the cards' module is loaded: the card is drawn by it). */
function widgetAsksOf(w) {
  try {
    return mods.widgets?.widgetAsks?.(w) || [];
  } catch {
    return [];
  }
}

/** The cards' own next asks, first in the chip row: [{label, prompt, kind}], built from the tool results. */
export function cardItems(answer) {
  const out = [];
  for (const w of answer?.widgets || [])
    for (const a of widgetAsksOf(w)) {
      if (!a || typeof a.label !== "string" || typeof a.prompt !== "string") continue;
      const label = a.label.replace(/\s+/g, " ").trim();
      if (!label || label.length >= LABEL_MAX || out.some((x) => fold(x.prompt) === fold(a.prompt))) continue;
      out.push({ label, prompt: a.prompt, kind: a.kind === "fill" ? "fill" : "card", ...(a.repeat ? { repeat: true } : {}) });
    }
  return out;
}

/** The 2-3 follow-up suggestions of an answer: [{label, prompt, kind, covers?}]. Each one is built from the element
 * shown (its day, its place, its language, its rows), never a passe-partout (« Plus formel », « Compare avec une
 * autre source »): fewer chips rather than generic ones. ``covers``: the words of the same next step, so a chip
 * Bird already wrote in its own words is not offered twice (chipItems). */
export function suggestions(answer) {
  if (!answer) return [];
  const out = [];
  // ``about``: Bird's chip must also be on that subject (« tenue pour demain » is not « la météo de demain »)
  const add = (label, prompt, kind = "follow", covers = [], about = []) => {
    if (out.length < 3 && !out.some((x) => x.prompt === prompt))
      out.push({ label, prompt, kind, ...(covers.length ? { covers } : {}), ...(about.length ? { about } : {}) });
  };
  const WX = ["meteo", "weather", "temps", "prevision", "forecast", "pluie", "rain", "temperature"];
  // a document that evolves in the canvas: the next steps the harness read in its structure (a missing section…)
  for (const c of answer.canvas?.next || []) add(c.label, c.prompt, c.kind === "fill" ? "fill" : "canvas");
  const code = answer.canvas?.kind === "code" ? answer.canvas.hints : null;
  if (code?.web) {
    // the next steps of a page, from what its files already have (canvas_web.ref: code.hints). Its pictures first
    // (live 04/12/2026: « Ajouter des images » came fifth and fell behind two mail chips): Bird searches
    // free-licence ones and credits them (codemedia), changes the top one, or gathers them in a gallery
    if (code.images === false) add(
      L("Ajouter des images", "Add pictures"),
      L("Ajoute des images libres de droits à la page.", "Add free-licence pictures to the page."),
      "canvas",
    );
    if (code.pictures >= 1) add(
      L("Changer l'image du haut", "Change the top picture"),
      L("Change l'image du haut de la page.", "Change the top picture of the page."),
      "canvas",
    );
    if (code.pictures >= 2 && !code.gallery) add(
      L("Ajouter une galerie", "Add a gallery"),
      L("Regroupe les images de la page dans une galerie.", "Gather the page's pictures in a gallery."),
      "canvas",
    );
    if (!code.mobile)
      add(
        L("Version mobile", "Mobile layout"),
        L("Améliore l'affichage de la page sur mobile.", "Improve the page's layout on mobile."),
        "canvas",
      );
    if (!code.dark)
      add(
        L("Mode sombre", "Dark mode"),
        L("Ajoute un mode sombre automatique à la page.", "Add an automatic dark mode to the page."),
        "canvas",
      );
    if (!(code.js && code.a11y)) add(
      code.js ? L("Accessible au clavier", "Keyboard accessible") : L("Un peu d'interaction", "Some interaction"),
      code.js
        ? L("Rends la page accessible au clavier et aux lecteurs d'écran.",
            "Improve the page's keyboard and screen reader access.")
        : L("Ajoute un peu d'interaction en JavaScript à la page.", "Add some JavaScript interaction to the page."),
      "canvas",
    );
    if (!code.motion) add(
      L("Animations douces", "Subtle animations"),
      L("Ajoute des animations douces à la page.", "Add subtle animations to the page."),
      "canvas",
    );
    // once those are spent, a section the page lacks or another colour: always two next steps (audit 4)
    for (const c of siteMore(code, lang())) if (out.length < 2) add(c.label, c.prompt, "canvas");
  } else if (code && code.lang === "python") {
    add(
      L("Gérer les erreurs", "Handle errors"),
      L("Ajoute la gestion des erreurs au script.", "Add error handling to the script."),
      "canvas",
    );
    add(
      L("Ajouter des tests", "Add tests"),
      L("Ajoute des tests unitaires au script.", "Add unit tests to the script."),
      "canvas",
    );
  }
  if (answer.canvas?.aid)
    for (const c of mods.canvas?.canvasSuggestions(answer.canvas) || []) add(c.label, c.prompt, c.kind);
  const widgets = answer.widgets || [];
  for (const w of widgets) {
    if (w.type === "weather") {
      // the day after the one the card shows, read from its relative-day field (w.day is the ISO date)
      const kind = w.day_kind || (/demain|tomorrow/i.test(String(w.day || "")) ? "tomorrow" : "today");
      const place = w.place?.name ? String(w.place.name) : "";
      const where = place ? L(` à ${place}`, ` in ${place}`) : "";
      const dated = /^\d{4}-\d{2}-\d{2}$/.test(String(w.day || ""));
      // the day after the card's, by its date: Bird's own chip naming that day (« la météo de dimanche ») covers it
      const next = dated ? dayAt(w.day) : null;
      if (next) next.setUTCDate(next.getUTCDate() + 1);
      const names = (d) => ["fr-FR", "en-GB"].map((loc) =>
        d.toLocaleDateString(loc, { weekday: "long", timeZone: "UTC" }).toLowerCase());
      const nextWords = next ? names(next) : [];
      if (kind === "today")
        add(L("Et demain ?", "What about tomorrow?"), L(`et demain${where} ?`, `what about tomorrow${where}?`),
          "follow", ["(?<!apres )demain", "tomorrow", "lendemain", "next day", ...nextWords], WX);
      else if (kind === "tomorrow")
        add(
          L("Et après-demain ?", "And the day after?"),
          L(`et après-demain${where} ?`, `what about the day after tomorrow${where}?`),
          "follow", ["apres demain", "day after", "lendemain", "next day", ...nextWords], WX,
        );
      else if (next) {
        const day = next.toLocaleDateString(lang() === "en" ? "en-GB" : "fr-FR", {
          weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
        add(L("Et le lendemain ?", "And the next day?"), L(`et le ${day}${where} ?`, `what about ${day}${where}?`),
          "follow", ["lendemain", "next day", ...nextWords], WX);
      }
      // « Ce week-end » only when it is another day than the card's and the next one: a card on a Saturday or a
      // Sunday, or on a Friday (its next day is the Saturday « ce week-end » resolves to, weather.resolve_day)
      // would only redraw itself
      const wd = dated ? dayAt(w.day).getUTCDay() : -1;
      if (wd >= 1 && wd <= 4)
        add(L("Ce week-end", "This weekend"), L(`et ce week-end${where} ?`, `what about this weekend${where}?`),
          "follow", ["week end", "weekend", "samedi", "dimanche", "saturday", "sunday"], WX);
      // no « Restaurants autour » under a forecast: Bird's own next steps fill the row
    } else if (w.type === "places" && (w.places || []).length && w.asks !== false) {
      // no « Itinéraire » chip: Bird gives no directions (nextsteps._CANT_DO) and the card already links to a
      // routing site. The weather of the place the card is about, named in the request (« là-bas » alone has no
      // place to resolve after a route, a list or « autour de moi »)
      const spot =
        w.mode === "near" ? String(w.center?.name || w.near || "")
        : w.mode === "where" && w.places.length === 1 ? String(w.places[0].name || "")
        : w.mode === "route" ? String(w.places[w.places.length - 1].name || "")
        : "";
      if (spot)
        add(
          L("La météo là-bas", "Weather there"),
          L(`et la météo à ${spot} ?`, `what's the weather in ${spot}?`),
          "follow", ["meteo", "weather"],
        );
    } else if (w.type === "fx" && w.from && w.to) {
      add(
        L(`De ${w.to} en ${w.from}`, `From ${w.to} to ${w.from}`),
        L(
          `convertis ${w.amount ?? 1} ${w.to} en ${w.from}`,
          `convert ${w.amount ?? 1} ${w.to} to ${w.from}`,
        ),
      );
      const other = w.to === "GBP" || w.from === "GBP" ? "CHF" : "GBP";
      add(
        L(`En ${other}`, `In ${other}`),
        L(`convertis ${w.amount ?? 1} ${w.from} en ${other}`, `convert ${w.amount ?? 1} ${w.from} to ${other}`),
      );
    } else if (w.type === "calc" && w.kind === "date") {
      // a sum on dates: the same dates asked another way (each chip is a question the harness computes itself)
      const v = Object.fromEntries((w.inputs || []).map((i) => [i.key, i.value]));
      const say = (iso) => (lang() === "en" ? iso : String(iso || "").split("-").reverse().join("/"));
      if (w.op === "span" && !w.countdown && !w.business)
        add(
          L("En jours ouvrés", "In working days"),
          L(
            `combien de jours ouvrés entre le ${say(v.a)} et le ${say(v.b)} ?`,
            `how many working days between ${say(v.a)} and ${say(v.b)}?`,
          ),
        );
      if (w.op === "span" && w.countdown)
        add(
          L("Quel jour de la semaine ?", "Which day of the week?"),
          L(`quel jour de la semaine tombe le ${say(v.b)} ?`, `what day of the week is ${say(v.b)}?`),
        );
      if (w.op === "day")
        add(
          L("Dans combien de jours ?", "How many days away?"),
          L(`combien de jours jusqu'au ${say(v.date)} ?`, `how many days until ${say(v.date)}?`),
        );
      add(L("Avec d'autres dates", "With other dates"), L("Refais le calcul avec ", "Redo the calculation with "), "fill");
    } else if (w.type === "calc" && w.kind === "algebra") {
      // the same expression, taken further: its curve, the next operation, the steps
      const e = w.expr;
      const oneVar = e && w.var && !w.var.includes(",") && !/[=<>≤≥]/.test(e);
      if (oneVar && w.var === "x")
        add(L("Tracer la courbe", "Plot the curve"), L(`trace la courbe de ${e}`, `plot ${e}`));
      if (oneVar && w.op !== "derive") add(L("Dériver", "Differentiate"), L(`dérive ${e}`, `differentiate ${e}`));
      if (oneVar && w.op === "derive")
        add(L("Dérivée seconde", "Second derivative"), L(`dérivée seconde de ${e}`, `second derivative of ${e}`));
      if (oneVar && !["integrate", "solve"].includes(w.op))
        add(L("Primitive", "Antiderivative"), L(`primitive de ${e}`, `antiderivative of ${e}`));
      if (w.op === "solve" && oneVar === false && !w.var.includes(",") && /=/.test(e) && !/[<>≤≥]/.test(e)) {
        const [l, r] = e.split("=");
        add(L("Factoriser", "Factor"), L(`factorise ${l.trim()} - (${r.trim()})`, `factor ${l.trim()} - (${r.trim()})`));
      }
      add(L("Explique pas à pas", "Explain step by step"), L("Explique ce calcul pas à pas.", "Explain this calculation step by step."));
    } else if (w.type === "calc") {
      if (w.kind === "loan") {
        const v = Object.fromEntries(
          (w.inputs || []).map((i) => [i.key, i.value]),
        );
        const years = Number(v.years) + 5;
        if (years <= 30)
          add(
            L(`Sur ${years} ans`, `Over ${years} years`),
            L(
              `mensualité d'un prêt de ${v.principal} € sur ${years} ans à ${v.rate} %`,
              `monthly payment of a loan of ${v.principal} € over ${years} years at ${v.rate} %`,
            ),
          );
      }
      add(
        L("Explique le calcul", "Explain the maths"),
        L("Explique ce calcul pas à pas.", "Explain this calculation step by step."),
      );
      add(
        L("Avec d'autres valeurs", "With other values"),
        L("Refais le calcul avec ", "Redo the calculation with "),
        "fill",
      );
    } else if (w.type === "research") {
      const graph = widgets.find((x) => x.type === "graph");
      const deg = new Map();
      for (const e of graph?.edges || []) {
        deg.set(e.s, (deg.get(e.s) || 0) + 1);
        deg.set(e.t, (deg.get(e.t) || 0) + 1);
      }
      const top = (graph?.nodes || [])
        .filter((n) => n.type !== "lieu")
        .sort((a, b) => (deg.get(b.id) || 0) - (deg.get(a.id) || 0))
        .slice(0, 2);
      for (const n of top)
        add(
          L(`Approfondir ${n.label}`, `Dig into ${n.label}`),
          L(
            `Fais une recherche approfondie sur ${n.label}`,
            `Deep research on ${n.label}`,
          ),
          "research",
        );
      if (!graph)
        add(
          L("Carte des acteurs", "Map of players"),
          L(
            `Fais la carte des acteurs de ${w.topic}`,
            `Make a map of the players in ${w.topic}`,
          ),
          "research",
        );
    } else if (w.type === "matrix") {
      add(
        L("En graphique", "As a chart"),
        L("mets ça sous forme de graphique", "show that as a chart"),
      );
    }
  }
  // a program Bird ran on its computer (the « Exécution » card, birds/harness/pyfix.py): the next steps of THAT run,
  // read from its card (its error, its fix, its figures, its files), never from the model's text
  const run = [...widgets].reverse().find((w) => w.type === "terminal" && w.lang === "python" && !w.job);
  if (run) {
    const err = run.diag && typeof run.diag.error === "string" ? run.diag.error.slice(0, 40) : "";
    const fixed = run.fix && run.fix.after && typeof run.fix.after.error === "string" ? run.fix.after : null;
    const pics = (Array.isArray(run.images) ? run.images : []).length > 0;
    const table = (Array.isArray(run.downloads) ? run.downloads : []).find((n) => /\.(csv|tsv)$/i.test(String(n)));
    if (err && Number(run.exit_code) !== 0)
      add(L("Essaie autrement", "Try another way"),
        L(`Reprends le programme autrement pour éviter l'erreur ${err}, puis relance-le.`,
          `Rewrite the program another way to avoid the ${err}, then run it again.`),
        "follow", ["autrement", "corrige", "relance", "another way", "fix", "retry"]);
    if (fixed)
      add(L("Explique la correction", "Explain the fix"),
        Number.isInteger(fixed.line)
          ? L(`Explique l'erreur ${fixed.error} de la ligne ${fixed.line} et ta correction.`,
            `Explain the ${fixed.error} on line ${fixed.line} and your fix.`)
          : L(`Explique l'erreur ${fixed.error} et ta correction.`, `Explain the ${fixed.error} and your fix.`),
        "follow", ["explique", "correction", "explain", "fix"]);
    if (pics && Number(run.exit_code) === 0)
      add(L("Figure en PDF", "Figure as PDF"),
        L("Enregistre la figure en PDF et en PNG haute résolution.", "Save the figure as a PDF and a high-resolution PNG."),
        "follow", ["pdf", "export", "haute resolution", "high resolution"]);
    if (table)
      add(L("En fichier Excel", "As an Excel file"),
        L(`Convertis ${String(table).slice(0, 60)} en fichier Excel.`, `Convert ${String(table).slice(0, 60)} to an Excel file.`),
        "follow", ["excel", "xlsx"]);
    if (Number(run.exit_code) === 0 && !pics && (String(run.stdout || "").match(/-?\d+(?:[.,]\d+)?/g) || []).length >= 3)
      add(L("En graphique", "As a chart"),
        L("Trace ces résultats en graphique avec Python.", "Plot these results as a chart with Python."),
        "follow", ["graphique", "courbe", "chart", "plot"]);
    if (Number(run.exit_code) === 0)
      add(L("Code commenté", "Commented code"),
        L("Montre le programme exécuté, commenté ligne par ligne.", "Show the program that ran, commented line by line."),
        "follow", ["commente", "ligne par ligne", "commented", "line by line"]);
  }
  // a chart the turn drew (answer.charts): another form, more data, another order. Only for a chart of the user's
  // own categories (« ventes : janvier 120… »): a series over time (dates, months, years) is never a pie nor sorted
  // by value (the timeline would break), and a chart of a public source (open data, markets, statistics) gets the
  // asks of its card instead (cardItems)
  const chart = (answer.charts || [])[0];
  if (chart && !chartOfSource(chart) && !widgets.some((w) => widgetAsksOf(w).length)) {
    const overTime = timeLike((chart.rows || []).map((r) => r?.[0]));
    if (chart.type !== "pie" && !overTime)
      add(L("En camembert", "As a pie chart"), L("Mets ce graphique en camembert.", "Show this chart as a pie chart."),
        "follow", ["camembert", "pie", "secteurs"]);
    else if (chart.type === "pie")
      add(L("En courbe", "As a line chart"), L("Mets ce graphique en courbe.", "Show this chart as a line chart."),
        "follow", ["courbe", "line"]);
    // a series over time keeps its order: the other form that reads a timeline (bars ⇄ line), never a pie
    else if (chart.type === "line")
      add(L("En barres", "As bars"), L("Mets ce graphique en barres.", "Show this chart as bars."), "follow",
        ["barres", "bars", "histogramme"]);
    else
      add(L("En courbe", "As a line chart"), L("Mets ce graphique en courbe.", "Show this chart as a line chart."),
        "follow", ["courbe", "line"]);
    // both are edits of the chart's own rows by the harness (followup.chart_edit), never rows copied by the model
    add(L("Ajoute une série", "Add a series"), L("Ajoute une série au graphique : ", "Add a series to the chart: "), "fill",
      ["serie", "series"]);
    if ((chart.rows || []).length > 2 && !overTime)
      add(L("Trie par valeur", "Sort by value"),
        L("Trie le graphique par valeur décroissante.", "Sort the chart by value, highest first."), "follow",
        ["trie", "sort", "classe", "order"]);
  }
  // a public series with no card of its own (get_statistics: « PIB de la France et du Japon depuis 2010 »): the next
  // steps of that series, built from its own title, columns and years (audit 4: it ended with no chip)
  else if (chart && chartOfSource(chart) && !widgets.some((w) => widgetAsksOf(w).length))
    for (const a of statsAsks(chart)) add(a.label, a.prompt, a.kind, a.covers);
  // free-licence pictures of a subject (answer.web_images, the harness's picture_subject): more of them, its card
  const subject = String(answer.picture_subject || "").trim();
  if (subject && subject.length <= 40 && (answer.web_images || []).length && !widgets.length) {
    add(L("Plus de photos", "More pictures"), L(`Montre-moi d'autres photos de ${subject}`,
      `Show me more pictures of ${subject}`), "follow", ["photo", "picture", "image"]);
    add(L(`Fiche : ${subject}`, `About ${subject}`), L(`C'est quoi ${subject} ?`, `What is ${subject}?`));
  }
  // an answer built on web sources (no card): its first numbered point, named, when it has one; no passe-partout
  // (« Compare avec une autre source » names none, « Fais-en une note » fits any answer)
  const web = (answer.sources || []).filter((x) => x.kind === "web" || x.url);
  if (web.length && !widgets.length && !chart && !answer.canvas && !answer.draft_email) {
    const first = firstPoint(answer.content);
    if (first)
      add(
        first.length <= 28 ? L(`Approfondis « ${first} »`, `Dig into “${first}”`)
          : L("Approfondis le point 1", "Dig into point 1"),
        L(`Approfondis le point 1 de ta réponse : ${first}.`, `Dig into point 1 of your answer: ${first}.`),
        "follow", ["approfondi", "detaille", "developpe", "dig", "expand"],
      );
  }
  // a mail: one step read in the mail itself, never « Plus formel » for any mail: shorter when it is long, else
  // the other language than the one it is written in (an English mail is never offered « En anglais »)
  if (answer.draft_email) {
    const body = String(answer.draft_email.body || "");
    const fr = textLang(`${answer.draft_email.subject || ""} ${body}`) !== "en";
    // a French mail that says « tu » (« Je te propose… »): the formal version is a real next step; a mail already
    // in « vous » gets none (owner's report 04/12/2026: chips that had nothing to do with the mail)
    if (fr && /(?:^|[\s,.;:!?(«"])(?:tu|te|toi|ton|ta|tes|t['’])(?=[\s,.;:!?)»"]|$)/i.test(body))
      add(L("Plus formel", "More formal"), L("Rends ce mail plus formel, au vouvoiement.",
        "Make this e-mail more formal."), "mail", ["formel", "vouvoi", "formal"]);
    // a day named without an hour (« décaler la réunion de lundi à mardi »): the time slot to add, typed by the user
    const day = /\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|monday|tuesday|wednesday|thursday|friday|saturday|sunday|demain|tomorrow)\b/i;
    const hour = /\b\d{1,2}\s?(?:h\s?\d{0,2}|heures?|:\d{2}|am|pm)\b|\b(?:midi|minuit|noon|matin|après-midi|morning|afternoon)\b/i;
    if (day.test(body) && !hour.test(body))
      add(L("Ajoute un créneau horaire", "Add a time slot"), L("Ajoute au mail un créneau horaire : ",
        "Add a time slot to the e-mail: "), "fill", ["creneau", "horaire", "heure", "slot", "time"]);
    if (body.length >= SHORT_TEXT)
      add(L("Plus court", "Shorter"), L("Rends ce mail plus court.", "Make this e-mail shorter."), "mail",
        ["court", "raccourci", "abrege", "concis", "short", "condense"]);
    else if (body.trim()) {
      const en = textLang(`${answer.draft_email.subject || ""} ${body}`) === "en";
      add(
        en ? L("En français", "In French") : L("En anglais", "In English"),
        en ? L("Traduis ce mail en français.", "Translate this e-mail into French.")
          : L("Traduis ce mail en anglais.", "Translate this e-mail into English."),
        "mail", ["tradui", "translat", en ? "francais" : "anglais", en ? "french" : "english"],
      );
    }
  }
  if (!(answer.charts || []).length && hasNumericTable(answer.content))
    add(
      L("En graphique", "As a chart"),
      L("mets ça sous forme de graphique", "show that as a chart"),
    );
  return out;
}

const LABEL_MAX = 60; // nextsteps.LABEL_HARD: a longer label was cut, its chip is dropped (never trimmed)
const PROMPT_MAX = 200;
const fold = (x) =>
  String(x || "")
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();

/** The next steps Bird wrote for this answer (the ``suggestions`` event, validated by the server in
 * birds/harness/nextsteps.py), checked again here: strings only, lengths (a too long label drops its chip: a
 * trimmed label would promise another request than the one sent), at most 3, no duplicates. */
export function cleanSuggestions(items) {
  const out = [];
  for (const it of Array.isArray(items) ? items : []) {
    if (!it || typeof it.label !== "string" || typeof it.prompt !== "string") continue;
    const prompt = String(it.prompt ?? "").replace(/\s+/g, " ").trim().slice(0, PROMPT_MAX);
    let label = String(it.label ?? "").replace(/\s+/g, " ").trim();
    if (!prompt || !label || label.length >= LABEL_MAX) continue;
    if (out.some((x) => fold(x.prompt) === fold(prompt) || fold(x.label) === fold(label))) continue;
    // « fill »: a chip that writes the start of a message the person completes (their colours, prices, figures)
    out.push(it.kind === "fill" ? { label, prompt: `${prompt} `, kind: "fill" } : { label, prompt });
    if (out.length === 3) break;
  }
  return out;
}

const RESHAPE = /\b(?:camembert|secteurs?|donut|pie)\b|\b(?:trie|trier|tri|sort|classe)\b.*\b(?:valeur|value|decroissant|highest)\b/;

/** A next step that would break a series over time (a pie, a sort by value) under a chart whose x column is time:
 * the known false step (written by the model or the demo script), never offered: a guard, not a choice. */
export function breaksTimeline(item, answer) {
  const chart = (answer?.charts || [])[0];
  if (!chart || !timeLike((chart.rows || []).map((r) => r?.[0]))) return false;
  return RESHAPE.test(` ${fold(item?.label)} ${fold(item?.prompt)} `);
}

// What a chip does again when an earlier turn of the conversation already did it (owner report 02/12/2026: « Montre-moi
// des photos de Maine Coon » under the card, right after the photos of Maine Coon): the same act on the same
// subject. Mirrors nextsteps.done_before (server side, for Bird's own steps); a guard, never a choice.
const ACTS = [
  /\b(?:photos?|images?|pictures?|pics?)\b/,
  /\b(?:actualites?|news|nouvelles)\b/,
  /\b(?:fiche|c est quoi|cest quoi|qu est ce|what is|whats|tell me about)\b/,
];
const ACT_WORDS = new Set(("photo image picture pic actualite new nouvelle recente recent fiche montre moi donne " +
  "trouve cherche affiche voir internet web sur show find search look get some more autre other est quoi cest what " +
  "tell about wikipedia les des une un du de la le au aux et en pour par avec dans the and for with of").split(" "));
const words = (s) => new Set((fold(s).match(/[a-z]+/g) || []).filter((w) => w.length > 2 && !ACT_WORDS.has(w))
  .map((w) => (w.length > 3 && /[sx]$/.test(w) ? w.slice(0, -1) : w)));

/** What the earlier turns of a conversation did, as requests: their user messages, and the pictures and cards their
 * answers showed (« photos Maine Coon », « fiche Maine Coon »). ``turns``: [{ask, answer}] before this one. */
export function earlierAsks(turns) {
  const out = [];
  for (const t of turns || []) {
    if (t?.ask) out.push(String(t.ask));
    const a = t?.answer || {};
    if (a.picture_subject && (a.web_images || []).length) out.push(`photos ${a.picture_subject}`);
    for (const w of a.widgets || []) if (w?.type === "entity" && (w.name || w.title)) out.push(`fiche ${w.name || w.title}`);
  }
  return out;
}

/** Does this chip ask again for what an earlier request (``earlier``: earlierAsks) already got? */
export function doneBefore(chip, earlier) {
  const step = fold(`${chip?.label || ""} ${chip?.prompt || ""}`);
  for (const e of earlier || []) {
    const fe = fold(e);
    if (!fe) continue;
    if (fold(chip?.prompt) === fe) return true; // never a near twin: « … sur 15 ans » after « … sur 20 ans » is new
    for (const act of ACTS) {
      if (!act.test(step) || !act.test(fe)) continue;
      const subject = words(step.replace(new RegExp(act.source, "g"), " "));
      const have = words(fe);
      if (subject.size && [...subject].every((w) => have.has(w))) return true;
    }
  }
  return false;
}

/** A next step that asks for pictures (« Ajoute des images aux châteaux »). */
const PICTURE_ASK = /\b(?:ajout\w*|met[st]?|ins[eè]r\w*|illustr\w*|add|put|insert)\b[^.?!]{0,40}\b(?:images?|photos?|illustrations?|pictures?|visuels?)\b/i;

/** The step this answer just did, offered again: a page that already shows pictures is never offered « Ajoute des
 * images… » (live 02/12/2026, right after « ajoute des images »). The generic guard is nextsteps.already_asked. */
export function justDone(answer, x) {
  const code = answer?.canvas?.kind === "code" ? answer.canvas.hints : null;
  return !!(code?.images && PICTURE_ASK.test(`${x?.label || ""} ${x?.prompt || ""}`));
}

/** The chips of an answer: Bird's own next steps first, then the widget chips (weather, map, draft…) to fill up
 * to three, without repeating a request. No regex cuts Bird's question into pieces any more. ``played``: the
 * request this answer replies to (a chip just clicked is never offered again under its own result); ``earlier``:
 * what the earlier turns asked and showed (earlierAsks): a chip already done there is not offered again. */
export function chipItems(answer, played = "", earlier = []) {
  if (!answer) return [];
  const done = fold(played);
  const before = [...(earlier || []), ...(played ? [played] : [])];
  const own = cleanSuggestions(answer.suggestions)
    .filter((x) => !done || fold(x.prompt) !== done)
    .filter((x) => !justDone(answer, x))
    .filter((x) => !breaksTimeline(x, answer))
    .filter((x) => !doneBefore(x, before))
    .map((x) => ({ ...x, kind: x.kind === "fill" ? "fill" : "next" }));
  // ---- doc-turn (owner's report 11/12/2026, review 12/12/2026): a document or a deck made or changed this turn
  // leads with its own next steps (the model's for this document, then those read in its structure); a card's asks
  // (« Météo à Saint-Cloud demain » under « crée un document sur Saint-Cloud ») never push them out
  const lead = [];
  if (answer.canvas && answer.canvas.kind !== "code")
    for (const c of Array.isArray(answer.canvas.next) ? answer.canvas.next : []) {
      if (lead.length >= 3 || !c || typeof c.label !== "string" || typeof c.prompt !== "string") continue;
      if ((done && fold(c.prompt) === done) || doneBefore(c, before)) continue;
      if (lead.some((x) => fold(x.prompt) === fold(c.prompt))) continue;
      lead.push({ label: c.label, prompt: c.prompt, kind: c.kind === "fill" ? "fill" : "canvas" });
    }
  // ---- end doc-turn
  // the card's own asks come first (2 when Bird wrote next steps too, so its voice keeps a place), then Bird's
  const items = [...lead, ...cardItems(answer)
    .filter((x) => x.repeat || !done || fold(x.prompt) !== done)
    .filter((x) => x.repeat || !doneBefore(x, before))]
    .slice(0, own.length ? 2 : 3);
  // a web page in the canvas: its own next steps lead (pictures, gallery, section, palette: built from its files),
  // Bird's words fill up (live 04/12/2026: two mail chips stood before « Ajouter des images » under a minisite)
  if (answer.canvas?.kind === "code" && answer.canvas?.hints?.web) {
    for (const w of suggestions(answer)) {
      if (items.length >= (own.length ? 2 : 3)) break;
      if ((done && fold(w.prompt) === done) || doneBefore(w, before)) continue;
      if (items.some((x) => fold(x.prompt) === fold(w.prompt) || fold(x.label) === fold(w.label))) continue;
      items.push(w);
    }
  }
  for (const x of own) {
    if (items.length >= 3) break;
    if (items.some((c) => fold(c.prompt) === fold(x.prompt) || fold(c.label) === fold(x.label) ||
      nearTwin(c.prompt, x.prompt))) continue;
    items.push(x);
  }
  const bird = items.map((x) => ` ${fold(x.label)} ${fold(x.prompt)}`);
  const mine = suggestions(answer);
  for (const w of mine) {
    if (items.length >= 3) break;
    const k = fold(w.prompt);
    if (done && k === done) continue;
    if (doneBefore(w, before)) continue;
    if (items.some((x) => fold(x.prompt) === k || fold(x.label) === fold(w.label))) continue;
    // the same next step in Bird's words (« Donne la météo de dimanche » / « Et demain ? » on a Saturday card,
    // « Write the short version » / « Shorter »): one chip is enough. Two of these chips are never twins of each
    // other: each was built for its own step (« Ajoute l'Allemagne » / « Depuis 2000 » share most of their words)
    const twin = (x) => !mine.includes(x) && (nearTwin(x.prompt, w.prompt) || nearTwin(x.label, w.label));
    if (covered(w, bird) || items.some(twin)) continue;
    items.push(w);
  }
  return items;
}

/** Does one of Bird's chips (folded, with a leading space) already take this widget chip's step (its ``covers``)? */
export function covered(chip, bird) {
  const has = (b, keys) => keys.some((key) => new RegExp(` ${key}`).test(b));
  // a comparison (« Compare avec Nice samedi ») is another step
  return bird.some((b) => !/ compar/.test(b) && has(b, chip.covers || []) && (!chip.about || has(b, chip.about)));
}

/** nextsteps._near_twin: word sets (3 letters and more, figures ignored), Jaccard ≥ 0.7. */
export function nearTwin(a, b) {
  const words = (s) => new Set((fold(s).match(/[a-z]+/g) || []).filter((w) => w.length > 2));
  const wa = words(a);
  const wb = words(b);
  if (!wa.size || !wb.size) return false;
  let both = 0;
  for (const w of wa) if (wb.has(w)) both++;
  return both / (wa.size + wb.size - both) >= 0.7;
}

/** The turns before the user message a Bird turn answers: [{ask, answer}] (earlierAsks reads them). */
function turnsBefore(turn) {
  const turns = state.conv?.turns || [];
  const i = turns.indexOf(turn);
  const out = [];
  let ask = "";
  for (let k = 0; k < i; k++) {
    if (turns[k].role === "user") ask = String(turns[k].content || "");
    else if (turns[k].answer) out.push({ ask, answer: turns[k].answer });
  }
  // the last user message is the request of this very turn (``played``), not an earlier one
  return out;
}

/** The request a Bird turn answers: the user message just before it in the conversation. */
function askedBefore(turn) {
  const turns = state.conv?.turns || [];
  const i = turns.indexOf(turn);
  for (let k = i - 1; k >= 0; k--) if (turns[k].role === "user") return String(turns[k].content || "");
  return "";
}

/** The transforms of the « Plus » menu: [label, prompt]. */
export function transforms() {
  return [
    [
      t("mod.tf.shorter"),
      L(
        "Raccourcis ta réponse précédente.",
        "Make your previous answer shorter.",
      ),
    ],
    [
      t("mod.tf.longer"),
      L(
        "Développe ta réponse précédente avec plus de détails.",
        "Expand your previous answer with more detail.",
      ),
    ],
    [
      t("mod.tf.formal"),
      L(
        "Reformule ta réponse précédente sur un ton plus formel.",
        "Rewrite your previous answer in a more formal tone.",
      ),
    ],
    [
      t("mod.tf.translate"),
      L(
        "Traduis ta réponse précédente en anglais.",
        "Translate your previous answer into French.",
      ),
    ],
    [
      t("mod.tf.table"),
      L(
        "Présente ta réponse précédente sous forme de tableau.",
        "Present your previous answer as a table.",
      ),
    ],
    [
      t("mod.tf.list"),
      L(
        "Présente ta réponse précédente sous forme de liste à puces.",
        "Present your previous answer as a bulleted list.",
      ),
    ],
  ];
}

function fillComposer(text) {
  const box = document.getElementById("composer-input");
  if (!box) return;
  box.value = text;
  box.dispatchEvent(new Event("input", { bubbles: true }));
  box.focus();
  box.setSelectionRange(text.length, text.length);
}

/** The answers whose next steps are still coming (the late ``suggestions`` event after « final »): their chip row
 * waits for them, so the row appears once, in its final order. In memory only: a reloaded turn never waits. */
export const chipsWaiting = new WeakSet();
/** The answers written in this page (app.js marks them when their stream ends): only their chips fade in. */
export const chipsLive = new WeakSet();
const chipsShown = new WeakSet(); // the answers whose chips were drawn once already (their fade-in played)

/** The chip row of the last answer, or null: each chip sends a request the user could have typed. */
export function renderChips(turn, onSuggest, busy = false) {
  if (!turn?.answer || turn.status === "running" || busy) return null;
  const items = chipItems(
    turn.canvasLive?.phase === "final" && !turn.answer.canvas
      ? { ...turn.answer, canvas: turn.canvasLive } // a deck made this turn (its card is above the chips)
      : turn.answer,
    askedBefore(turn),
    earlierAsks(turnsBefore(turn)),
  );
  // the next steps are on their way and fewer than two are known: nothing is drawn yet (no grey placeholder pills,
  // C5); the row fades in once they land, under the receipt line, so nothing above it moves. Two or more known
  // already (a document's own next steps): they show at once, Bird's join them
  if (chipsWaiting.has(turn) && items.length < 2) return null;
  if (!items.length) return null;
  // the row fades in the first time it is drawn for this answer, never again at a redraw (a late receipt, a reload)
  const fresh = chipsLive.has(turn) && !chipsShown.has(turn);
  chipsShown.add(turn);
  return h(
    "div",
    { class: `chips-row${fresh ? " chips-in" : ""}`, role: "group", "aria-label": t("mod.chips") },
    items.map((it) =>
      h(
        "button",
        {
          class: `mchip mchip-${it.kind}`,
          type: "button",
          "data-act": `chip-${it.kind}`,
          title: it.prompt,
          // « fill »: the chip writes the start of a message the user completes (their own figures)
          onclick: () => (it.kind === "fill" ? fillComposer(it.prompt) : onSuggest(it.prompt)),
        },
        h("span", { class: "mchip-arrow", "aria-hidden": "true" }, "↳"),
        h("span", { class: "mchip-text" }, it.label),
      ),
    ),
  );
}
