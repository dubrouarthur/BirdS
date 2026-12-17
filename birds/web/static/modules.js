// Small modules under an answer: research card, relation graph, timeline, comparison matrix, calculator, checklist.
// Their data come from the server's `widgets` (verified tool results, the harness's own computations, the user's own
// data), never from model prose. Built with h() only (text nodes); SVG through setAttribute; no style attribute
// (CSP): positions through SVG attributes and CSSOM custom properties.
import {
  activeMode,
  button,
  copyText,
  download,
  h,
  icon,
  smooth,
  state,
  t,
  toast,
} from "./core.js";
import { STRINGS } from "./i18n.js";
import { safeUrl } from "./markdown.js";
import { pageCheckText, renderPageCheck } from "./pagecheck.js";
import { projectSpaceText, renderProjectSpace } from "./projectspace.js";
import { renderSiteLook, siteLookText } from "./sitelook.js";
import { fileBase, tableMatrix, toCsv, toHtml, toTsv, workbookFile } from "./tablekit.js";

// ------------------------------------------------------------------ strings (FR first, EN parity)

const FR = {
  "mod.research.title": "Recherche approfondie",
  "mod.research.plan": "Plan de recherche",
  "mod.research.sources": "Sources lues",
  "mod.research.claims": "{n} affirmation(s) vérifiée(s)",
  "mod.research.none": "aucune affirmation retenue",
  "mod.research.counts":
    "{queries} recherche(s) · {kept} source(s) retenue(s) sur {read} lue(s) · {claims} affirmation(s) vérifiée(s)",
  "mod.research.own": "Vos documents",
  "mod.research.resolved": "Sous-question résolue",
  "mod.research.crossed": "{n} recoupée(s) par un autre site",
  "mod.research.note":
    "Chaque affirmation a été retrouvée mot pour mot dans sa source par Bird.",
  "mod.graph.title": "Carte des relations",
  "mod.graph.hint":
    "Touchez un nœud pour voir ses sources. Glissez pour déplacer, boutons pour zoomer.",
  "mod.graph.zoomIn": "Zoomer",
  "mod.graph.zoomOut": "Dézoomer",
  "mod.graph.reset": "Recentrer",
  "mod.graph.filter": "Filtrer par type",
  "mod.graph.list": "Voir sous forme de liste",
  "mod.graph.node": "{label}, {type}, {n} lien(s)",
  "mod.graph.claims": "Ce que disent les sources",
  "mod.graph.links": "Liens",
  "mod.graph.pick":
    "Sélectionnez un nœud pour afficher ses liens et ses sources.",
  "mod.graph.note":
    "Seules les relations retrouvées dans le texte des sources sont dessinées.",
  "mod.type.organisation": "Organisation",
  "mod.type.personne": "Personne",
  "mod.type.lieu": "Lieu",
  "mod.type.produit": "Produit",
  "mod.type.texte": "Texte, loi",
  "mod.type.concept": "Concept",
  "mod.timeline.title": "Chronologie",
  "mod.timeline.user": "D'après vos dates.",
  "mod.timeline.sources": "Dates relevées dans les sources.",
  "mod.matrix.title": "Comparaison",
  "mod.matrix.sort": "Trier par {col}",
  "mod.table.tools": "Tableau",
  "mod.table.copy": "Copier",
  "mod.table.copy.aria": "Copier le tableau (colle en colonnes dans un tableur)",
  "mod.table.copied": "Tableau copié",
  "mod.table.csv.aria": "Télécharger le tableau en CSV",
  "mod.table.xlsx.aria": "Télécharger le tableau en Excel (.xlsx)",
  "mod.table.open": "Ouvrir dans le tableur",
  "mod.table.open.short": "Tableur",
  "mod.table.open.aria": "Ouvrir ce tableau dans le tableur de Bird",
  "mod.table.download": "Télécharger",
  "mod.table.download.aria": "Télécharger le tableau",
  "mod.table.csv": "CSV (.csv)",
  "mod.table.xlsx": "Excel (.xlsx)",
  "mod.matrix.best": "meilleure valeur",
  "mod.matrix.verdict": "Recommandé",
  "mod.matrix.copy": "Copier le tableau",
  "mod.matrix.csv": "Exporter en CSV",
  "mod.matrix.user":
    "D'après votre tableau ; la meilleure valeur est marquée quand le sens est certain (prix, délai, note).",
  "mod.calc.title": "Calcul",
  "mod.alg.op": "Opération",
  "mod.alg.expr": "Expression",
  "mod.alg.at": "En",
  "mod.alg.lo": "De",
  "mod.alg.hi": "à",
  "mod.alg.go": "Calculer",
  "mod.alg.copy": "Copier le résultat",
  "mod.alg.tex": "Copier en LaTeX",
  "mod.alg.busy": "Calcul en cours…",
  "mod.alg.bad": "Bird ne sait pas lire cette expression. Exemple : x^2 - 5x + 6",
  "mod.alg.none": "Pas de résultat exact trouvé pour cette expression.",
  "mod.alg.offline": "Le calcul n'a pas pu être relancé. Réessayez dans un instant.",
  "mod.alg.derive": "Dériver",
  "mod.alg.integrate": "Intégrer",
  "mod.alg.solve": "Résoudre",
  "mod.alg.factor": "Factoriser",
  "mod.alg.expand": "Développer",
  "mod.alg.simplify": "Simplifier",
  "mod.alg.limit": "Limite",
  "mod.alg.series": "Développement limité",
  "mod.calc.note":
    "Calcul exact fait par Bird, pas par le modèle. Modifiez une valeur pour recalculer.",
  "mod.calc.copy": "Copier le résultat",
  "mod.calc.formula": "Formule",
  "mod.check.title": "Liste de tâches",
  "mod.check.progress": "{done} sur {n} faites",
  "mod.check.copy": "Copier la liste",
  "mod.check.export": "Exporter (.md)",
  "mod.check.minutes":
    "Actions relevées dans vos notes (responsable et échéance vérifiés).",
  "mod.check.user": "D'après votre liste.",
  "mod.check.due": "échéance {due}",
  "mod.copied": "Copié",
  "mod.chips": "Suites proposées",
  "mod.tf.title": "Transformer la réponse",
  "mod.tf.shorter": "Raccourcir",
  "mod.tf.longer": "Développer",
  "mod.tf.formal": "Plus formel",
  "mod.tf.translate": "Traduire en anglais",
  "mod.tf.table": "En tableau",
  "mod.tf.list": "En liste",
  "mod.gloss": "Définition",
  "mod.pc.pros": "Avantages",
  "mod.pc.cons": "Inconvénients",
  "mod.pc.user": "D'après vos points.",
  "mod.fig.user": "D'après vos chiffres, tels que vous les avez écrits.",
  "mod.gl.user": "D'après vos définitions.",
  "mod.gl.filter": "Filtrer les termes",
  "mod.gl.none": "Aucun terme ne correspond.",
  "mod.sc.note": "Pages lues par Bird pour cette réponse.",
  "mod.sc.open": "Ouvrir",
  "mod.sc.cite": "Copier la référence",
  "mod.sc.public": "Source publique",
};
const EN = {
  "mod.research.title": "Deep research",
  "mod.research.plan": "Research plan",
  "mod.research.sources": "Sources read",
  "mod.research.claims": "{n} claim(s) checked",
  "mod.research.none": "no claim kept",
  "mod.research.counts":
    "{queries} search(es) · {kept} source(s) kept of {read} read · {claims} claim(s) checked",
  "mod.research.own": "Your documents",
  "mod.research.resolved": "Sub-question resolved",
  "mod.research.crossed": "{n} corroborated by another site",
  "mod.research.note": "Bird found each claim word for word in its source.",
  "mod.graph.title": "Relation map",
  "mod.graph.hint":
    "Tap a node to see its sources. Drag to move, buttons to zoom.",
  "mod.graph.zoomIn": "Zoom in",
  "mod.graph.zoomOut": "Zoom out",
  "mod.graph.reset": "Re-centre",
  "mod.graph.filter": "Filter by type",
  "mod.graph.list": "Show as a list",
  "mod.graph.node": "{label}, {type}, {n} link(s)",
  "mod.graph.claims": "What the sources say",
  "mod.graph.links": "Links",
  "mod.graph.pick": "Select a node to show its links and sources.",
  "mod.graph.note":
    "Only relations found in the text of the sources are drawn.",
  "mod.type.organisation": "Organisation",
  "mod.type.personne": "Person",
  "mod.type.lieu": "Place",
  "mod.type.produit": "Product",
  "mod.type.texte": "Law, text",
  "mod.type.concept": "Concept",
  "mod.timeline.title": "Timeline",
  "mod.timeline.user": "From your dates.",
  "mod.timeline.sources": "Dates found in the sources.",
  "mod.matrix.title": "Comparison",
  "mod.matrix.sort": "Sort by {col}",
  "mod.table.tools": "Table",
  "mod.table.copy": "Copy",
  "mod.table.copy.aria": "Copy the table (pastes as columns in a spreadsheet)",
  "mod.table.copied": "Table copied",
  "mod.table.csv.aria": "Download the table as CSV",
  "mod.table.xlsx.aria": "Download the table as Excel (.xlsx)",
  "mod.table.open": "Open in the spreadsheet",
  "mod.table.open.short": "Spreadsheet",
  "mod.table.open.aria": "Open this table in Bird's spreadsheet",
  "mod.table.download": "Download",
  "mod.table.download.aria": "Download the table",
  "mod.table.csv": "CSV (.csv)",
  "mod.table.xlsx": "Excel (.xlsx)",
  "mod.matrix.best": "best value",
  "mod.matrix.verdict": "Recommended",
  "mod.matrix.copy": "Copy the table",
  "mod.matrix.csv": "Export as CSV",
  "mod.matrix.user":
    "From your table; the best value is marked when the direction is certain (price, delay, rating).",
  "mod.calc.title": "Calculation",
  "mod.alg.op": "Operation",
  "mod.alg.expr": "Expression",
  "mod.alg.at": "At",
  "mod.alg.lo": "From",
  "mod.alg.hi": "to",
  "mod.alg.go": "Compute",
  "mod.alg.copy": "Copy the result",
  "mod.alg.tex": "Copy as LaTeX",
  "mod.alg.busy": "Computing…",
  "mod.alg.bad": "Bird cannot read this expression. Example: x^2 - 5x + 6",
  "mod.alg.none": "No exact result found for this expression.",
  "mod.alg.offline": "The computation could not be run again. Try again in a moment.",
  "mod.alg.derive": "Differentiate",
  "mod.alg.integrate": "Integrate",
  "mod.alg.solve": "Solve",
  "mod.alg.factor": "Factor",
  "mod.alg.expand": "Expand",
  "mod.alg.simplify": "Simplify",
  "mod.alg.limit": "Limit",
  "mod.alg.series": "Taylor expansion",
  "mod.calc.note":
    "Exact calculation by Bird, not by the model. Change a value to recompute.",
  "mod.calc.copy": "Copy the result",
  "mod.calc.formula": "Formula",
  "mod.check.title": "Task list",
  "mod.check.progress": "{done} of {n} done",
  "mod.check.copy": "Copy the list",
  "mod.check.export": "Export (.md)",
  "mod.check.minutes":
    "Action items found in your notes (owner and due date checked).",
  "mod.check.user": "From your list.",
  "mod.check.due": "due {due}",
  "mod.copied": "Copied",
  "mod.chips": "Suggestions",
  "mod.tf.title": "Transform the answer",
  "mod.tf.shorter": "Shorter",
  "mod.tf.longer": "Expand",
  "mod.tf.formal": "More formal",
  "mod.tf.translate": "Translate into French",
  "mod.tf.table": "As a table",
  "mod.tf.list": "As a list",
  "mod.gloss": "Definition",
  "mod.pc.pros": "Pros",
  "mod.pc.cons": "Cons",
  "mod.pc.user": "From your points.",
  "mod.fig.user": "From your figures, as you wrote them.",
  "mod.gl.user": "From your definitions.",
  "mod.gl.filter": "Filter the terms",
  "mod.gl.none": "No term matches.",
  "mod.sc.note": "Pages Bird read for this answer.",
  "mod.sc.open": "Open",
  "mod.sc.cite": "Copy the reference",
  "mod.sc.public": "Public source",
};
for (const [k, v] of Object.entries(FR)) STRINGS.fr[k] ??= v;
for (const [k, v] of Object.entries(EN)) STRINGS.en[k] ??= v;

let hooks = { onChange: () => {}, onSuggest: () => {}, headers: () => ({ "Content-Type": "application/json" }) };
/** app.js: how a module saves the conversation (ticks), sends a suggestion and builds API headers. */
export const setModuleHooks = (value) => (hooks = { ...hooks, ...value });
export const moduleHooks = () => hooks;

const SVG = "http://www.w3.org/2000/svg";
const svg = (tag, attrs = {}, ...kids) => {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs))
    if (v !== null && v !== undefined && v !== false)
      el.setAttribute(k, String(v));
  for (const c of kids.flat())
    if (c) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  return el;
};
const locale = () => (state.prefs.lang === "en" ? "en-GB" : "fr-FR");
const TYPES = [
  "organisation",
  "personne",
  "lieu",
  "produit",
  "texte",
  "concept",
];
const typeOf = (x) => (TYPES.includes(x) ? x : "concept");

function monoHue(domain) {
  let x = 0;
  for (const ch of String(domain)) x = (x * 31 + ch.charCodeAt(0)) >>> 0;
  return x % 8;
}

/** A citation chip [n] that jumps to source n of the answer. */
function cite(turn, n) {
  const k = Number(n);
  if (!k) return null;
  return h(
    "a",
    {
      class: "mod-cite num",
      href: `#src-${turn.id}-${k}`,
      "aria-label": `${t("sources.title")} ${k}`,
      onclick: (e) => {
        const target = document.getElementById(`src-${turn.id}-${k}`);
        if (target) {
          e.preventDefault();
          target.scrollIntoView({ block: "nearest", behavior: smooth() });
          target.focus({ preventScroll: true });
        }
      },
    },
    `[${k}]`,
  );
}

function card(cls, title, iconName, ...body) {
  return h(
    "section",
    { class: `widget mod ${cls}`, "aria-label": title },
    h(
      "h3",
      { class: "widget-title mod-title" },
      iconName && icon(iconName),
      h("span", { text: title }),
    ),
    ...body,
  );
}

// ------------------------------------------------------------------ research card

function renderResearch(w, turn) {
  const c = w.counts || {};
  const plan = (w.questions || []).length
    ? h(
        "div",
        { class: "mod-block" },
        h("h4", { class: "eyebrow mod-eyebrow", text: t("mod.research.plan") }),
        h(
          "ol",
          { class: "rs-plan" },
          (w.questions || []).map((q, i) =>
            h(
              "li",
              { class: w.resolved?.[i] ? "rs-plan-done" : null },
              String(q),
              w.resolved?.[i] &&
                h("span", { class: "rs-plan-mark", title: t("mod.research.resolved") }, icon("check")),
            ),
          ),
        ),
      )
    : null;
  const sources = h(
    "ol",
    { class: "rs-sources" },
    (w.sources || []).map((s) => {
      const url = safeUrl(s.url);
      const domain = String(s.domain || "");
      return h(
        "li",
        { class: "rs-source" },
        h(
          "div",
          { class: "rs-head" },
          h("span", { class: "source-n num", text: String(s.n || "") }),
          h(
            "span",
            { class: "rs-domain" },
            h("span", {
              class: `source-mono mono-${monoHue(domain || s.title)}`,
              "aria-hidden": "true",
              text: (domain || s.title || "?")[0].toUpperCase(),
            }),
            h("span", { text: domain || t("mod.research.own") }),
          ),
          h("span", {
            class: "rs-count muted",
            text: s.claims
              ? t("mod.research.claims", { n: s.claims })
              : t("mod.research.none"),
          }),
        ),
        url
          ? h("a", {
              class: "rs-link",
              href: url,
              target: "_blank",
              rel: "noopener noreferrer",
              referrerpolicy: "no-referrer",
              text: String(s.title || url),
            })
          : h("span", { class: "rs-link", text: String(s.title || "") }),
        s.quote &&
          h("blockquote", { class: "rs-quote", text: `« ${s.quote} »` }),
      );
    }),
  );
  return card(
    "mod-research",
    t("mod.research.title"),
    "web_search",
    w.topic && h("p", { class: "rs-topic", text: String(w.topic) }),
    plan,
    h(
      "div",
      { class: "mod-block" },
      h("h4", { class: "eyebrow mod-eyebrow", text: t("mod.research.sources") }),
      sources,
    ),
    h(
      "p",
      { class: "widget-source" },
      t("mod.research.counts", {
        queries: c.queries ?? 0,
        kept: c.kept ?? 0,
        read: c.read ?? 0,
        claims: c.claims ?? 0,
      }),
      c.crossed ? ` · ${t("mod.research.crossed", { n: c.crossed })}` : "",
      " · ",
      t("mod.research.note"),
    ),
  );
}

// ------------------------------------------------------------------ relation graph (in-house force layout)

/** Deterministic force layout (Fruchterman-Reingold, fixed start on a circle, cooling): {id: [x, y]} in a w×h box. */
export function layoutGraph(
  nodes,
  edges,
  { width = 640, height = 400, iterations = 300, seed = null } = {},
) {
  const n = nodes.length;
  const pos = new Map();
  const deg = new Map(nodes.map((d) => [d.id, 0]));
  for (const e of edges) {
    deg.set(e.s, (deg.get(e.s) || 0) + 1);
    deg.set(e.t, (deg.get(e.t) || 0) + 1);
  }
  const order = [...nodes].sort(
    (a, b) =>
      (deg.get(b.id) || 0) - (deg.get(a.id) || 0) ||
      String(a.id).localeCompare(String(b.id)),
  );
  order.forEach((d, i) => {
    const a = (2 * Math.PI * i) / Math.max(1, n);
    const r = i === 0 && n > 3 ? 0 : Math.min(width, height) * 0.35;
    // a graph that grows (live research): the nodes already drawn start where they were
    const was = seed?.get?.(d.id);
    pos.set(d.id, was ? [...was] : [width / 2 + r * Math.cos(a), height / 2 + r * Math.sin(a)]);
  });
  if (n < 2) return Object.fromEntries(pos);
  const k = Math.sqrt((width * height) / n) * 0.75;
  let temp = seed?.size ? width / 16 : width / 8;
  const ids = order.map((d) => d.id);
  for (let it = 0; it < iterations; it++) {
    const disp = new Map(ids.map((id) => [id, [0, 0]]));
    for (let i = 0; i < n; i++)
      for (let j = i + 1; j < n; j++) {
        const [ax, ay] = pos.get(ids[i]);
        const [bx, by] = pos.get(ids[j]);
        let dx = ax - bx;
        let dy = ay - by;
        let d = Math.hypot(dx, dy);
        if (d < 0.01) {
          dx = 0.01 * (i + 1);
          dy = 0.01 * (j + 1);
          d = Math.hypot(dx, dy);
        }
        const f = (k * k) / d;
        const a = disp.get(ids[i]);
        const b = disp.get(ids[j]);
        a[0] += (dx / d) * f;
        a[1] += (dy / d) * f;
        b[0] -= (dx / d) * f;
        b[1] -= (dy / d) * f;
      }
    for (const e of edges) {
      if (!pos.has(e.s) || !pos.has(e.t) || e.s === e.t) continue;
      const [ax, ay] = pos.get(e.s);
      const [bx, by] = pos.get(e.t);
      const dx = ax - bx;
      const dy = ay - by;
      const d = Math.max(0.01, Math.hypot(dx, dy));
      const f = (d * d) / k;
      const a = disp.get(e.s);
      const b = disp.get(e.t);
      a[0] -= (dx / d) * f;
      a[1] -= (dy / d) * f;
      b[0] += (dx / d) * f;
      b[1] += (dy / d) * f;
    }
    for (const id of ids) {
      const [dx, dy] = disp.get(id);
      // a light pull to the centre keeps unlinked nodes in view; it cools with the forces (else, once they are
      // cold, it alone pulls every node onto the centre)
      const p = pos.get(id);
      const pull = 0.02 * Math.min(1, temp / 10);
      const cx = (width / 2 - p[0]) * pull;
      const cy = (height / 2 - p[1]) * pull;
      const d = Math.max(0.01, Math.hypot(dx, dy));
      const step = Math.min(d, temp);
      p[0] = Math.min(width - 40, Math.max(40, p[0] + (dx / d) * step + cx));
      p[1] = Math.min(height - 24, Math.max(24, p[1] + (dy / d) * step + cy));
    }
    temp = Math.max(0.5, temp * 0.97);
  }
  return Object.fromEntries(
    ids.map((id) => [id, pos.get(id).map((v) => Math.round(v * 10) / 10)]),
  );
}

function renderGraph(w, turn) {
  const nodes = (w.nodes || []).filter((d) => d && d.id);
  const ids = new Set(nodes.map((d) => d.id));
  const edges = (w.edges || []).filter((e) => ids.has(e.s) && ids.has(e.t));
  if (nodes.length < 2 || !edges.length) return null;
  const W = 640;
  const H = nodes.length > 10 ? 440 : 360;
  const pos = layoutGraph(nodes, edges, { width: W, height: H });
  const claims = new Map((w.claims || []).map((c) => [c.i, c]));
  const byId = new Map(nodes.map((d) => [d.id, d]));
  const degree = new Map(nodes.map((d) => [d.id, 0]));
  for (const e of edges) {
    degree.set(e.s, degree.get(e.s) + 1);
    degree.set(e.t, degree.get(e.t) + 1);
  }
  const hidden = new Set();
  let selected = null;
  let view = { x: 0, y: 0, k: 1 };

  const world = svg("g", { class: "gr-world" });
  const edgeEls = edges.map((e) => {
    const [x1, y1] = pos[e.s];
    const [x2, y2] = pos[e.t];
    const line = svg("line", {
      class: "gr-edge",
      x1,
      y1,
      x2,
      y2,
      "marker-end": "url(#gr-arrow)",
    });
    const label = svg(
      "text",
      {
        class: "gr-elabel",
        x: (x1 + x2) / 2,
        y: (y1 + y2) / 2 - 4,
        "text-anchor": "middle",
      },
      e.label,
    );
    world.append(line);
    return { e, line, label };
  });
  for (const x of edgeEls) world.append(x.label);
  const nodeEls = nodes.map((d) => {
    const [x, y] = pos[d.id];
    const r = 7 + Math.min(9, degree.get(d.id) * 2);
    const typeLabel = t(`mod.type.${typeOf(d.type)}`);
    const g = svg(
      "g",
      {
        class: `gr-node gr-t-${typeOf(d.type)}`,
        transform: `translate(${x} ${y})`,
        tabindex: "0",
        role: "button",
        "aria-pressed": "false",
        "aria-label": t("mod.graph.node", {
          label: d.label,
          type: typeLabel,
          n: degree.get(d.id),
        }),
      },
      svg("circle", { r }),
      svg(
        "text",
        { class: "gr-label", y: r + 13, "text-anchor": "middle" },
        String(d.label).slice(0, 28),
      ),
    );
    g.addEventListener("click", (ev) => {
      ev.stopPropagation();
      select(selected === d.id ? null : d.id);
    });
    g.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        select(selected === d.id ? null : d.id);
      } else if (["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp"].includes(ev.key)) {
        // arrows go from node to node (by degree order), skipping the hidden types
        ev.preventDefault();
        const shown = nodeEls.filter((x) => !x.g.classList.contains("is-hidden"));
        const i = shown.findIndex((x) => x.g === g);
        const step = ev.key === "ArrowRight" || ev.key === "ArrowDown" ? 1 : -1;
        shown[(i + step + shown.length) % shown.length]?.g.focus();
      }
    });
    world.append(g);
    return { d, g };
  });

  const defs = svg(
    "defs",
    {},
    svg(
      "marker",
      {
        id: "gr-arrow",
        viewBox: "0 0 10 10",
        refX: "18",
        refY: "5",
        markerWidth: "7",
        markerHeight: "7",
        orient: "auto-start-reverse",
      },
      svg("path", { d: "M0 0L10 5L0 10z", class: "gr-arrowhead" }),
    ),
  );
  const canvas = svg(
    "svg",
    {
      class: "gr-svg",
      viewBox: `0 0 ${W} ${H}`,
      role: "group",
      "aria-label": w.title || t("mod.graph.title"),
    },
    defs,
    world,
  );

  const apply = () =>
    world.setAttribute(
      "transform",
      `translate(${view.x} ${view.y}) scale(${view.k})`,
    );
  const zoom = (f) => {
    const k = Math.min(3, Math.max(0.5, view.k * f));
    view.x = W / 2 - ((W / 2 - view.x) * k) / view.k;
    view.y = H / 2 - ((H / 2 - view.y) * k) / view.k;
    view.k = k;
    apply();
  };
  // pan: drag the background (pointer events, so touch and pen work too)
  let drag = null;
  canvas.addEventListener("pointerdown", (ev) => {
    if (ev.target.closest(".gr-node")) return;
    drag = {
      x: ev.clientX,
      y: ev.clientY,
      vx: view.x,
      vy: view.y,
      moved: false,
    };
    canvas.setPointerCapture?.(ev.pointerId);
  });
  canvas.addEventListener("pointermove", (ev) => {
    if (!drag) return;
    const box = canvas.getBoundingClientRect();
    const s = W / Math.max(1, box.width);
    view.x = drag.vx + (ev.clientX - drag.x) * s;
    view.y = drag.vy + (ev.clientY - drag.y) * s;
    drag.moved =
      drag.moved ||
      Math.abs(ev.clientX - drag.x) + Math.abs(ev.clientY - drag.y) > 4;
    apply();
  });
  const end = () => {
    if (drag && !drag.moved) select(null);
    drag = null;
  };
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", () => (drag = null));
  canvas.addEventListener(
    "wheel",
    (ev) => {
      if (!ev.ctrlKey && !ev.metaKey) return; // a plain wheel scrolls the conversation
      ev.preventDefault();
      zoom(ev.deltaY < 0 ? 1.15 : 1 / 1.15);
    },
    { passive: false },
  );

  const panel = h(
    "div",
    { class: "gr-panel", "aria-live": "polite" },
    h("p", { class: "muted", text: t("mod.graph.pick") }),
  );

  function select(id) {
    selected = id;
    const near = new Set(id ? [id] : []);
    for (const { e, line, label } of edgeEls) {
      const on = id && (e.s === id || e.t === id);
      if (on) {
        near.add(e.s);
        near.add(e.t);
      }
      line.classList.toggle("is-on", !!on);
      label.classList.toggle("is-on", !!on);
    }
    for (const { d, g } of nodeEls) {
      g.classList.toggle("is-dim", !!id && !near.has(d.id));
      g.classList.toggle("is-on", d.id === id);
      g.setAttribute("aria-pressed", String(d.id === id));
    }
    canvas.classList.toggle("has-pick", !!id);
    if (!id) {
      panel.replaceChildren(
        h("p", { class: "muted", text: t("mod.graph.pick") }),
      );
      return;
    }
    const d = byId.get(id);
    const links = edges.filter((e) => e.s === id || e.t === id);
    const said = [
      ...new Set([
        ...(d.claims || []),
        ...links.flatMap((e) => e.claims || []),
      ]),
    ]
      .map((i) => claims.get(i))
      .filter(Boolean);
    panel.replaceChildren(
      h(
        "h4",
        { class: "gr-pick" },
        h("span", {
          class: `gr-dot gr-t-${typeOf(d.type)}`,
          "aria-hidden": "true",
        }),
        h("span", { text: d.label }),
        h("span", { class: "pill", text: t(`mod.type.${typeOf(d.type)}`) }),
      ),
      links.length
        ? h(
            "div",
            { class: "mod-block" },
            h("h5", { class: "eyebrow mod-eyebrow", text: t("mod.graph.links") }),
            h(
              "ul",
              { class: "gr-links" },
              links.map((e) =>
                h(
                  "li",
                  null,
                  byId.get(e.s).label,
                  h("span", { class: "gr-rel", text: ` ${e.label} ` }),
                  byId.get(e.t).label,
                  " ",
                  ...(e.sources || []).map((n) => cite(turn, n)),
                ),
              ),
            ),
          )
        : null,
      said.length
        ? h(
            "div",
            { class: "mod-block" },
            h("h5", { class: "eyebrow mod-eyebrow", text: t("mod.graph.claims") }),
            h(
              "ul",
              { class: "gr-claims" },
              said.map((c) => h("li", null, c.text, " ", cite(turn, c.n))),
            ),
          )
        : null,
    );
  }

  const presentTypes = TYPES.filter((ty) =>
    nodes.some((d) => typeOf(d.type) === ty),
  );
  const filters =
    presentTypes.length > 1
      ? h(
          "div",
          {
            class: "gr-filters",
            role: "group",
            "aria-label": t("mod.graph.filter"),
          },
          presentTypes.map((ty) => {
            const b = h(
              "button",
              {
                class: `mchip gr-filter gr-t-${ty}`,
                type: "button",
                "aria-pressed": "true",
              },
              h("span", { class: `gr-dot gr-t-${ty}`, "aria-hidden": "true" }),
              t(`mod.type.${ty}`),
            );
            b.addEventListener("click", () => {
              if (hidden.has(ty)) hidden.delete(ty);
              else hidden.add(ty);
              b.setAttribute("aria-pressed", String(!hidden.has(ty)));
              for (const { d, g } of nodeEls)
                g.classList.toggle("is-hidden", hidden.has(typeOf(d.type)));
              for (const { e, line, label } of edgeEls) {
                const off =
                  hidden.has(typeOf(byId.get(e.s).type)) ||
                  hidden.has(typeOf(byId.get(e.t).type));
                line.classList.toggle("is-hidden", off);
                label.classList.toggle("is-hidden", off);
              }
            });
            return b;
          }),
        )
      : null;

  const tools = h(
    "div",
    { class: "gr-tools" },
    button(
      "btn-quiet btn-icon btn-small",
      "plus",
      t("mod.graph.zoomIn"),
      () => zoom(1.25),
      { "data-act": "gr-zoom-in" },
    ),
    button(
      "btn-quiet btn-icon btn-small",
      "minus",
      t("mod.graph.zoomOut"),
      () => zoom(0.8),
      { "data-act": "gr-zoom-out" },
    ),
    button(
      "btn-quiet btn-small",
      "retry",
      t("mod.graph.reset"),
      () => {
        view = { x: 0, y: 0, k: 1 };
        apply();
        select(null);
      },
      { "data-act": "gr-reset" },
    ),
  );

  const list = h(
    "details",
    { class: "gr-list" },
    h("summary", { text: t("mod.graph.list") }),
    h(
      "ul",
      null,
      edges.map((e) =>
        h(
          "li",
          null,
          h("strong", { text: byId.get(e.s).label }),
          ` ${e.label} `,
          h("strong", { text: byId.get(e.t).label }),
          " ",
          ...(e.sources || []).map((n) => cite(turn, n)),
        ),
      ),
    ),
  );

  return card(
    "mod-graph",
    w.title || t("mod.graph.title"),
    "spark",
    h("p", { class: "widget-note muted", text: t("mod.graph.hint") }),
    filters,
    h("div", { class: "gr-stage" }, canvas, tools),
    panel,
    list,
    h("p", { class: "widget-source", text: t("mod.graph.note") }),
  );
}

/** The relation graph while the research runs: compact, no controls, the nodes already drawn keep their place and
 * the new ones fade in; a list of the relations under it (keyboard and screen readers). */
export function liveGraph(w, turn) {
  const nodes = (w.nodes || []).filter((d) => d && d.id);
  const ids = new Set(nodes.map((d) => d.id));
  const edges = (w.edges || []).filter((e) => ids.has(e.s) && ids.has(e.t));
  if (nodes.length < 2) return null;
  turn.ui ||= {};
  const memo = (turn.ui.grLive ||= {}); // label -> [x, y], across redraws of the board
  const W = 560;
  const H = 300;
  const key = (d) => String(d.label).toLowerCase();
  const seed = new Map(nodes.filter((d) => memo[key(d)]).map((d) => [d.id, memo[key(d)]]));
  const pos = layoutGraph(nodes, edges, { width: W, height: H, iterations: seed.size ? 140 : 240, seed });
  const world = svg("g", {});
  for (const e of edges) {
    const [x1, y1] = pos[e.s];
    const [x2, y2] = pos[e.t];
    world.append(svg("line", { class: "gr-edge", x1, y1, x2, y2 }));
  }
  const byId = new Map(nodes.map((d) => [d.id, d]));
  for (const d of nodes) {
    const [x, y] = pos[d.id];
    const fresh = !memo[key(d)];
    world.append(
      svg(
        "g",
        { class: `gr-node gr-t-${typeOf(d.type)}${fresh ? " is-new" : ""}`, transform: `translate(${x} ${y})` },
        svg("circle", { r: 7 }),
        svg("text", { class: "gr-label", y: 20, "text-anchor": "middle" }, String(d.label).slice(0, 24)),
      ),
    );
    memo[key(d)] = [x, y];
  }
  return h(
    "div",
    { class: "gr-live" },
    svg("svg", { class: "gr-svg is-live", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("mod.graph.title") }, world),
    h(
      "details",
      { class: "gr-list" },
      h("summary", { text: t("mod.graph.list") }),
      h(
        "ul",
        null,
        edges.map((e) =>
          h("li", null, h("strong", { text: byId.get(e.s).label }), ` ${e.label} `, h("strong", { text: byId.get(e.t).label })),
        ),
      ),
    ),
  );
}

// ------------------------------------------------------------------ timeline

function renderTimeline(w, turn) {
  const ev = (w.events || []).filter((e) => e && e.label);
  if (ev.length < 2) return null;
  return card(
    "mod-timeline",
    w.title || t("mod.timeline.title"),
    "make_chart",
    h(
      "ol",
      { class: "tl-list" },
      ev.map((e) =>
        h(
          "li",
          { class: "tl-item" },
          h("span", { class: "tl-date num", text: String(e.date || e.key) }),
          h("span", { class: "tl-dot", "aria-hidden": "true" }),
          h(
            "span",
            { class: "tl-label" },
            String(e.label),
            e.n ? " " : "",
            e.n ? cite(turn, e.n) : null,
          ),
        ),
      ),
    ),
    h("p", {
      class: "widget-source",
      text:
        w.origin === "user"
          ? t("mod.timeline.user")
          : t("mod.timeline.sources"),
    }),
  );
}

// ------------------------------------------------------------------ comparison matrix

export function parseCell(text) {
  const m = String(text ?? "")
    .replace(/[\s  ](?=\d{3}\b)/g, "")
    .match(/-?\d+(?:[.,]\d+)?/);
  return m ? Number(m[0].replace(",", ".")) : null;
}

/** Row order for a sort on column j: numbers when every row has one, else text (locale order). */
export function sortRows(rows, j, dir = "asc") {
  const nums = rows.map((r) => parseCell(r[j]));
  const numeric = nums.every((v) => v !== null);
  const idx = rows.map((_, i) => i);
  idx.sort((a, b) => {
    const c = numeric
      ? nums[a] - nums[b]
      : String(rows[a][j]).localeCompare(String(rows[b][j]), undefined, {
          numeric: true,
        });
    return dir === "asc" ? c || a - b : -c || a - b;
  });
  return idx;
}

function renderMatrix(w) {
  const cols = w.columns || [];
  const rows = w.rows || [];
  if (cols.length < 2 || rows.length < 2) return null;
  const best = w.best || {};
  let order = rows.map((_, i) => i);
  let sortBy = null;
  let dir = "asc";
  const body = h("tbody");
  const heads = cols.map((c, j) => {
    const b = h(
      "button",
      {
        class: "mx-sort",
        type: "button",
        "aria-label": t("mod.matrix.sort", { col: c }),
      },
      h("span", { text: c }),
      h("span", { class: "mx-arrow", "aria-hidden": "true" }),
    );
    const th = h("th", { scope: "col" }, b);
    b.addEventListener("click", () => {
      dir = sortBy === j && dir === "asc" ? "desc" : "asc";
      sortBy = j;
      order = sortRows(rows, j, dir);
      for (const [k, x] of heads.entries())
        x.th.setAttribute(
          "aria-sort",
          k === j ? (dir === "asc" ? "ascending" : "descending") : "none",
        );
      paint();
    });
    th.setAttribute("aria-sort", "none");
    return { th, b };
  });
  function paint() {
    body.replaceChildren(
      ...order.map((i) => {
        const r = rows[i];
        const verdict = w.verdict === i;
        return h(
          "tr",
          { class: verdict ? "is-verdict" : "" },
          r.map((cell, j) => {
            const isBest = (best[String(j)] || []).includes(i);
            const tag = j === 0 ? "th" : "td";
            return h(
              tag,
              {
                class: isBest ? "is-best" : "",
                ...(j === 0 ? { scope: "row" } : {}),
              },
              h("span", { text: cell || "—" }),
              isBest &&
                h("span", {
                  class: "sr-only",
                  text: ` (${t("mod.matrix.best")})`,
                }),
              j === 0 &&
                verdict &&
                h("span", {
                  class: "pill mx-verdict",
                  text: t("mod.matrix.verdict"),
                }),
            );
          }),
        );
      }),
    );
  }
  paint();
  const md = () =>
    [
      `| ${cols.join(" | ")} |`,
      `|${cols.map(() => "---").join("|")}|`,
      ...rows.map((r) => `| ${r.join(" | ")} |`),
    ].join("\n");
  const csv = () =>
    [cols, ...rows]
      .map((r) =>
        r.map((c) => `"${String(c).replaceAll('"', '""')}"`).join(";"),
      )
      .join("\r\n");
  return card(
    "mod-matrix",
    w.title || t("mod.matrix.title"),
    "make_sheet",
    h(
      "div",
      { class: "table-wrap mx-wrap", tabindex: "0" },
      h(
        "table",
        { class: "md-table mx-table" },
        h(
          "thead",
          null,
          h(
            "tr",
            null,
            heads.map((x) => x.th),
          ),
        ),
        body,
      ),
    ),
    h(
      "div",
      { class: "mod-actions" },
      button(
        "btn-quiet btn-small",
        "copy",
        t("mod.matrix.copy"),
        () => copyText(md(), t("mod.copied")),
        { "data-act": "mx-copy" },
      ),
      button(
        "btn-quiet btn-small",
        "download",
        t("mod.matrix.csv"),
        () =>
          download(
            `${(w.title || "comparaison").replace(/[^\p{L}\d]+/gu, "-")}.csv`,
            "text/csv;charset=utf-8",
            `﻿${csv()}`,
          ),
        { "data-act": "mx-csv" },
      ),
    ),
    h("p", {
      class: "widget-source",
      text:
        (w.notes || []).join(" ") ||
        (w.origin === "user" ? t("mod.matrix.user") : ""),
    }),
  );
}

// ------------------------------------------------------------------ calculator (same formulas as birds/harness/calc.py)

const UNIT = {
  len: {
    km: 1000,
    m: 1,
    cm: 0.01,
    mm: 0.001,
    mi: 1609.344,
    ft: 0.3048,
    in: 0.0254,
    yd: 0.9144,
    NM: 1852,
  },
};

/** The results of a calculator card for the given inputs (numbers): {name: value}. */
export function calcCompute(w, v) {
  const k = w.kind;
  if (k === "unit") {
    if (w.dim === "temp") {
      const c =
        w.from === "°C"
          ? v.value
          : w.from === "°F"
            ? ((v.value - 32) * 5) / 9
            : v.value - 273.15;
      return {
        result:
          w.to === "°C" ? c : w.to === "°F" ? (c * 9) / 5 + 32 : c + 273.15,
      };
    }
    return { result: v.value * Number(w.factor) };
  }
  if (k === "loan") {
    const n = Math.round(v.years * 12);
    const r = v.rate / 100 / 12;
    const pay =
      r === 0 ? v.principal / n : (v.principal * r) / (1 - (1 + r) ** -n);
    return { payment: pay, interest: pay * n - v.principal, total: pay * n };
  }
  if (k === "margin")
    return {
      margin: v.price - v.cost,
      markup: ((v.price - v.cost) / v.cost) * 100,
      rate: ((v.price - v.cost) / v.price) * 100,
      coef: v.price / v.cost,
    };
  if (k === "vat") {
    const r = v.rate / 100;
    const ht = w.base === "ht" ? v.amount : v.amount / (1 + r);
    return { ht, vat: ht * r, ttc: ht * (1 + r) };
  }
  if (k === "change") {
    const delta = (v.base * v.pct) / 100;
    return { delta, result: w.down ? v.base - delta : v.base + delta };
  }
  if (k === "variation")
    return { pct: ((v.b - v.a) / Math.abs(v.a)) * 100, delta: v.b - v.a };
  if (k === "percent_of") return { result: (v.base * v.pct) / 100 };
  if (k === "ratio") return { pct: (v.a / v.b) * 100 };
  return {};
}
// body mass index (same rule and classes as birds/harness/calc.py, WHO adults)
const BMI_CLASSES = [
  [18.5, "Insuffisance pondérale", "Underweight"],
  [25, "Corpulence normale", "Normal weight"],
  [30, "Surpoids", "Overweight"],
  [35, "Obésité (classe I)", "Obesity (class I)"],
  [40, "Obésité (classe II)", "Obesity (class II)"],
  [1000, "Obésité (classe III)", "Obesity (class III)"],
];
const half = (x) => Math.round((x + Number.EPSILON) * 10) / 10;
export function bmiRows(w, v) {
  const kg = Number(String(v.kg).replace(",", "."));
  const cm = Number(String(v.cm).replace(",", "."));
  if (!(kg >= 20 && kg <= 400 && cm >= 100 && cm <= 250)) return null;
  const en = w.lang === "en";
  const nf = new Intl.NumberFormat(en ? "en-GB" : "fr-FR", { maximumFractionDigits: 1 });
  const m2 = (cm / 100) ** 2;
  const bmi = half(kg / m2);
  const cls = BMI_CLASSES.find(([top]) => bmi < top);
  return [nf.format(bmi), cls[en ? 2 : 1], `${nf.format(half(18.5 * m2))} – ${nf.format(half(25 * m2))} kg`];
}

// ------------------------------------------------------------------ sums on dates (same rules as birds/harness/datecalc.py)

const DAY_MS = 86400000;
const DATE_WORDS = {
  fr: {
    days: ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
    months: ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
    unit: { day: ["jour", "jours"], bday: ["jour ouvré", "jours ouvrés"], week: ["semaine", "semaines"], month: ["mois", "mois"], year: ["an", "ans"] },
    and: " et ",
    left: "Jours restants",
    elapsed: "Jours écoulés",
    duration: "Durée",
    weeks: "En semaines",
    monthsIn: "En mois",
    work: "Jours ouvrés (lun.–ven.)",
    date: "Date",
    week: "Semaine ISO",
    fromToday: "Par rapport à aujourd'hui",
    age: "Âge",
    exactly: "Précisément",
    birthday: "Prochain anniversaire",
    lived: "Jours vécus",
    day: "Jour",
    yearDay: "Jour de l'année",
  },
  en: {
    days: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    months: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    unit: { day: ["day", "days"], bday: ["working day", "working days"], week: ["week", "weeks"], month: ["month", "months"], year: ["year", "years"] },
    and: " and ",
    left: "Days left",
    elapsed: "Days elapsed",
    duration: "Duration",
    weeks: "In weeks",
    monthsIn: "In months",
    work: "Working days (Mon–Fri)",
    date: "Date",
    week: "ISO week",
    fromToday: "From today",
    age: "Age",
    exactly: "Exactly",
    birthday: "Next birthday",
    lived: "Days lived",
    day: "Day",
    yearDay: "Day of the year",
  },
};
const utc = (y, m, d) => {
  const x = new Date(Date.UTC(y, m, d));
  return x.getUTCFullYear() === y && x.getUTCMonth() === m && x.getUTCDate() === d && y >= 1600 && y <= 2999 ? x : null;
};
const isoDate = (s) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || ""));
  return m ? utc(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null;
};
const plusDays = (d, n) => new Date(d.getTime() + n * DAY_MS);
const daysBetween = (a, b) => Math.round((b - a) / DAY_MS);
const weekday = (d) => (d.getUTCDay() + 6) % 7; // Monday = 0
const monthLength = (y, m) => new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
function plusMonths(d, n) {
  const k = d.getUTCFullYear() * 12 + d.getUTCMonth() + n;
  const y = Math.floor(k / 12);
  const m = k - y * 12;
  return utc(y, m, Math.min(d.getUTCDate(), monthLength(y, m)));
}
function plusBusiness(d, n) {
  const step = n >= 0 ? 1 : -1;
  let rest = Math.abs(n) % 5;
  let x = d;
  while (n && weekday(x) >= 5) x = plusDays(x, -step);
  x = plusDays(x, Math.floor(Math.abs(n) / 5) * 7 * step);
  while (rest) {
    x = plusDays(x, step);
    if (weekday(x) < 5) rest -= 1;
  }
  return x;
}
function businessBetween(a, b) {
  const days = daysBetween(a, b);
  const weeks = Math.floor(days / 7);
  let n = weeks * 5;
  for (let i = 1; i <= days - weeks * 7; i++) if (weekday(plusDays(a, weeks * 7 + i)) < 5) n += 1;
  return n;
}
function ymdBetween(a, b) {
  const months =
    (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + b.getUTCMonth() - a.getUTCMonth() - (b.getUTCDate() < a.getUTCDate() ? 1 : 0);
  return [Math.floor(months / 12), months % 12, daysBetween(plusMonths(a, months), b)];
}
function isoWeek(d) {
  const thursday = plusDays(d, 3 - weekday(d));
  const jan4 = new Date(Date.UTC(thursday.getUTCFullYear(), 0, 4));
  return 1 + Math.round(daysBetween(plusDays(jan4, 3 - weekday(jan4)), thursday) / 7);
}

/** The caption and rows of a date card for the given inputs ({key: "YYYY-MM-DD" | number}), or null when one is
 * not a date: {caption, rows: [{label, value, main}]}, written as the harness writes them. */
export function dateRows(w, v) {
  const lang = w.lang === "en" ? "en" : "fr";
  const fr = lang === "fr";
  const W = DATE_WORDS[lang];
  const today = isoDate(w.today);
  if (!today) return null;
  const num = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, fr ? " " : ",");
  const count = (n, unit) => `${num(n)} ${W.unit[unit][Math.abs(n) <= 1 ? 0 : 1]}`;
  const join = (parts) => (parts.length === 1 ? parts[0] : parts.slice(0, -1).join(", ") + W.and + parts.at(-1));
  const short = (d, year = true) =>
    `${fr && d.getUTCDate() === 1 ? "1er" : d.getUTCDate()} ${W.months[d.getUTCMonth()]}${year ? ` ${d.getUTCFullYear()}` : ""}`;
  const long = (d) => `${W.days[weekday(d)]} ${short(d)}`;
  const relative = (d) => {
    const n = daysBetween(today, d);
    if (n === 0) return fr ? "aujourd'hui" : "today";
    if (fr) return n > 0 ? `dans ${count(n, "day")}` : `il y a ${count(-n, "day")}`;
    return n > 0 ? `in ${count(n, "day")}` : `${count(-n, "day")} ago`;
  };
  const weeksText = (days) => {
    const wk = Math.floor(days / 7);
    const d = days % 7;
    return join([...(wk ? [count(wk, "week")] : []), ...(d || !wk ? [count(d, "day")] : [])]);
  };
  const ymdText = (a, b) => {
    const [y, m, d] = ymdBetween(a, b);
    const parts = [[y, "year"], [m, "month"], [d, "day"]].filter(([n]) => n).map(([n, u]) => count(n, u));
    return join(parts.length ? parts : [count(0, "day")]);
  };
  const weekText = (d) => {
    const monday = plusDays(d, -weekday(d));
    const sunday = plusDays(monday, 6);
    let first = short(monday, monday.getUTCFullYear() !== sunday.getUTCFullYear());
    if (monday.getUTCMonth() === sunday.getUTCMonth())
      first = fr && monday.getUTCDate() === 1 ? "1er" : String(monday.getUTCDate());
    return `${isoWeek(d)} (${fr ? `du ${first} au ${short(sunday)}` : `${first} to ${short(sunday)}`})`;
  };
  const yearDayText = (d) => {
    const n = daysBetween(new Date(Date.UTC(d.getUTCFullYear(), 0, 1)), d) + 1;
    const total = monthLength(d.getUTCFullYear(), 1) === 29 ? 366 : 365;
    if (fr) return `${n}${n === 1 ? "er" : "e"} sur ${total}`;
    const suffix = n % 100 >= 10 && n % 100 <= 20 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
    return `${n}${suffix} of ${total}`;
  };
  const row = (label, value, main = false) => ({ label, value, main });

  if (w.op === "span") {
    const b = isoDate(v.b);
    const a = w.countdown ? today : isoDate(v.a);
    if (!a || !b) return null;
    const [lo, hi] = a <= b ? [a, b] : [b, a];
    const days = daysBetween(lo, hi);
    const past = w.countdown && b < today;
    const caption = w.countdown
      ? (past ? (fr ? "Depuis le " : "Since ") : fr ? "Jusqu'au " : "Until ") + long(b)
      : fr
        ? `Du ${long(a)} au ${long(b)}`
        : `From ${long(a)} to ${long(b)}`;
    return {
      caption,
      rows: [
        row(w.countdown ? (past ? W.elapsed : W.left) : W.duration, count(days, "day"), !w.business),
        row(W.weeks, weeksText(days)),
        row(W.monthsIn, ymdText(lo, hi)),
        row(W.work, count(businessBetween(lo, hi), "bday"), Boolean(w.business)),
      ],
    };
  }
  if (w.op === "add") {
    const start = isoDate(v.start);
    const n = Number(v.n);
    if (!start || !Number.isInteger(n) || n <= 0 || n > 100000) return null;
    const k = w.back ? -n : n;
    const res =
      w.unit === "bday"
        ? n <= 40000
          ? plusBusiness(start, k)
          : null
        : w.unit === "day" || w.unit === "week"
          ? plusDays(start, k * (w.unit === "week" ? 7 : 1))
          : plusMonths(start, k * (w.unit === "year" ? 12 : 1));
    if (!res || !utc(res.getUTCFullYear(), res.getUTCMonth(), res.getUTCDate())) return null;
    const side = w.back ? (fr ? "avant" : "before") : fr ? "après" : "after";
    return {
      caption: `${count(n, w.unit)} ${side} ${fr ? "le " : ""}${long(start)}`,
      rows: [row(W.date, long(res), true), row(W.week, weekText(res)), row(W.fromToday, relative(res))],
    };
  }
  if (w.op === "age") {
    const born = isoDate(v.born);
    if (!born || born > today) return null;
    let next = null;
    for (const y of [today.getUTCFullYear(), today.getUTCFullYear() + 1]) {
      next = utc(y, born.getUTCMonth(), born.getUTCDate()) || utc(y, 2, 1);
      if (next >= today) break;
    }
    return {
      caption: (fr ? "Naissance le " : "Born ") + long(born),
      rows: [
        row(W.age, count(ymdBetween(born, today)[0], "year"), true),
        row(W.exactly, ymdText(born, today)),
        row(W.birthday, `${long(next)}, ${relative(next)}`),
        row(W.lived, count(daysBetween(born, today), "day")),
      ],
    };
  }
  const d = isoDate(v.date);
  if (!d) return null;
  const week = w.main === "week";
  return {
    caption: long(d),
    rows: [
      row(W.day, W.days[weekday(d)], !week),
      row(W.week, weekText(d), week),
      row(W.yearDay, yearDayText(d)),
      row(W.fromToday, relative(d)),
    ],
  };
}

// result order of each kind, as the server's rows
const ROWS = {
  unit: ["result"],
  loan: ["payment", "interest", "total"],
  margin: ["margin", "markup", "rate", "coef"],
  vat: ["ht", "vat", "ttc"],
  change: ["delta", "result"],
  variation: ["pct", "delta"],
  percent_of: ["result"],
  ratio: ["pct"],
};
void UNIT;

// Computer algebra (birds/harness/algebra.py): every line is the harness's exact result, typeset here with KaTeX
// (the plain writing stays underneath for screen readers and when KaTeX cannot load). The expression and the
// operation can be changed in the card: the server works the new one out with the same engine (POST /api/algebra).
const ALG_OPS = ["derive", "integrate", "solve", "factor", "expand", "simplify", "limit", "series"];

function renderAlgebra(first) {
  let w = first;
  const body = h("dl", { class: "alg-lines" });
  const check = h("p", { class: "alg-check" });
  const note = h("p", { class: "alg-note muted" });
  const sub = h("span", { class: "alg-sub" });
  const live = h("span", { class: "sr-only", "aria-live": "polite" });
  const error = h("p", { class: "alg-error", role: "alert", hidden: true });
  const paint = () => {
    sub.textContent = w.subtitle || "";
    body.replaceChildren(
      ...(w.lines || []).map((ln) =>
        h(
          "div",
          { class: `alg-line${ln.main ? " is-main" : ""}` },
          h("dt", { text: ln.label }),
          h(
            "dd",
            null,
            h(
              "span",
              { class: "md-math md-math--display alg-math", "data-tex": ln.tex, "data-display": "" },
              h("span", { class: "md-math-src", text: ln.text }),
            ),
          ),
        ),
      ),
    );
    check.replaceChildren(...(w.check ? [icon("check"), h("span", { text: w.check })] : []));
    check.hidden = !w.check;
    note.textContent = w.note || "";
    note.hidden = !w.note;
    // KaTeX and its loader live with the answers (a browser module): fetched when a card needs them
    import("./answers.js").then((m) => m.typeset(body)).catch(() => {});
  };
  const op = h(
    "select",
    { class: "alg-op", "aria-label": t("mod.alg.op") },
    ALG_OPS.map((k) => h("option", { value: k, text: t(`mod.alg.${k}`), selected: k === w.op ? "" : null })),
  );
  const field = (cls, label, value) =>
    h("input", {
      class: `alg-in ${cls}`,
      type: "text",
      value: value || "",
      "aria-label": label,
      placeholder: label,
      autocomplete: "off",
      autocapitalize: "off",
      spellcheck: "false",
      maxlength: cls === "alg-expr" ? "200" : "24",
    });
  const expr = field("alg-expr", t("mod.alg.expr"), w.expr);
  const at = field("alg-at", t("mod.alg.at"), w.at);
  const lo = field("alg-lo", t("mod.alg.lo"), w.bounds?.[0]);
  const hi = field("alg-hi", t("mod.alg.hi"), w.bounds?.[1]);
  const atBox = h("label", { class: "alg-opt" }, h("span", { text: t("mod.alg.at") }), at);
  const boundsBox = h(
    "span",
    { class: "alg-opt" },
    h("span", { text: t("mod.alg.lo") }),
    lo,
    h("span", { text: t("mod.alg.hi") }),
    hi,
  );
  const options = () => {
    atBox.hidden = !["limit", "series"].includes(op.value);
    boundsBox.hidden = op.value !== "integrate";
  };
  const go = button("btn-primary btn-small alg-go", null, t("mod.alg.go"), null, { type: "submit" });
  const form = h(
    "form",
    { class: "alg-form", novalidate: "" },
    h("div", { class: "alg-main" }, op, expr, go),
    h("div", { class: "alg-opts" }, atBox, boundsBox),
  );
  op.addEventListener("change", options);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (!expr.value.trim() || go.disabled) return;
    error.hidden = true;
    go.disabled = true;
    live.textContent = t("mod.alg.busy");
    const headers = { "Content-Type": "application/json" };
    if (activeMode() !== "demo" && state.prefs?.access) headers["X-Bird-Access"] = state.prefs.access;
    let message = "";
    try {
      const res = await fetch("/api/algebra", {
        method: "POST",
        headers,
        body: JSON.stringify({
          op: op.value,
          expr: expr.value.trim(),
          at: atBox.hidden ? "" : at.value.trim(),
          lo: boundsBox.hidden ? "" : lo.value.trim(),
          hi: boundsBox.hidden ? "" : hi.value.trim(),
          order: op.value === "series" ? w.order || 5 : 0,
          lang: w.lang || "fr",
        }),
      });
      const data = await res.json().catch(() => null);
      if (res.ok && data?.card?.lines?.length) {
        w = data.card;
        paint();
        live.textContent = (w.rows || []).map((r) => `${r.label} ${r.value}`).join(", ");
      } else if (res.status === 422) {
        message = t(data?.detail?.code === "algebra_no_result" ? "mod.alg.none" : "mod.alg.bad");
      } else message = t("mod.alg.offline");
    } catch {
      message = t("mod.alg.offline");
    }
    if (message) {
      error.textContent = message;
      error.hidden = false;
      live.textContent = "";
    }
    go.disabled = false;
  });
  const main = () => (w.lines || []).filter((ln) => ln.main);
  paint();
  options();
  return card(
    "mod-calc mod-alg",
    w.title || t("mod.calc.title"),
    "tool",
    sub,
    body,
    check,
    note,
    form,
    error,
    live,
    h(
      "div",
      { class: "mod-actions" },
      button("btn-quiet btn-small", "copy", t("mod.alg.copy"), () =>
        copyText(main().map((ln) => ln.text).join("\n"), t("mod.copied")), { "data-act": "alg-copy" }),
      button("btn-quiet btn-small", "copy", t("mod.alg.tex"), () =>
        copyText(main().map((ln) => ln.tex).join("\n"), t("mod.copied")), { "data-act": "alg-tex" }),
    ),
    h("p", { class: "widget-source", text: w.source || "" }),
  );
}

function renderCalc(w) {
  if (w.kind === "algebra") return (w.lines || []).length ? renderAlgebra(w) : null;
  const inputs = w.inputs || [];
  const rows = w.rows || [];
  const names = ROWS[w.kind] || [];
  if (!rows.length) return null;
  const nf = (places, unit) =>
    new Intl.NumberFormat(locale(), {
      maximumFractionDigits: unit === "€" ? 2 : places,
      minimumFractionDigits: unit === "€" ? 2 : 0,
    });
  const unitOf = (row) =>
    (String(row.value).match(/(?:\s| )([^\d\s ,.-][^\s]*)$/) || [])[1] || "";
  const outs = rows.map((r) =>
    h("output", {
      class: `calc-v num${r.main ? " is-main" : ""}`,
      text: r.value,
    }),
  );
  const dates = w.kind === "date";
  const fields = inputs.map((inp) =>
    inp.type === "date"
      ? h("input", {
          class: "calc-in calc-date num",
          type: "date",
          min: "1600-01-01",
          max: "2999-12-31",
          value: inp.value,
          "aria-label": inp.label,
          "data-key": inp.key,
        })
      : inp.type === "select"
        ? h(
            "select",
            { class: "calc-in calc-select", "aria-label": inp.label, "data-key": inp.key },
            (inp.options || []).map((o) =>
              h("option", { value: o.value, text: o.label, ...(o.value === inp.value ? { selected: "" } : {}) }),
            ),
          )
        : h("input", {
          class: "calc-in num",
          type: "number",
          step: dates ? "1" : "any",
          ...(dates ? { min: "1" } : {}),
          inputmode: dates ? "numeric" : "decimal",
          value: inp.value,
          "aria-label": inp.label,
          "data-key": inp.key,
        }),
  );
  const live = h("span", { class: "sr-only", "aria-live": "polite" });
  const labels = rows.map((r) => h("dt", { text: r.label }));
  const caption = w.caption ? h("p", { class: "calc-caption", text: w.caption }) : null;
  // an everyday card (birds/harness/daily.py): the harness computes the new values again (POST /api/calc)
  let pending = 0;
  let seq = 0;
  const remote = () => {
    clearTimeout(pending);
    pending = setTimeout(async () => {
      const mine = ++seq;
      const headers = { "Content-Type": "application/json" };
      if (activeMode() !== "demo" && state.prefs?.access) headers["X-Bird-Access"] = state.prefs.access;
      let got = null;
      try {
        const res = await fetch("/api/calc", {
          method: "POST",
          headers,
          body: JSON.stringify({
            kind: w.kind,
            lang: w.lang || "fr",
            values: {
              ...(w.cur ? { cur: w.cur } : {}),
              ...Object.fromEntries(fields.map((f, i) => [inputs[i].key, String(f.value).replace(",", ".")])),
            },
          }),
        });
        if (res.ok) got = (await res.json().catch(() => null))?.card || null;
      } catch {
        got = null;
      }
      if (mine !== seq) return;
      rows.forEach((_, i) => {
        outs[i].textContent = got?.rows?.[i]?.value ?? "—";
        if (got?.rows?.[i]) labels[i].textContent = got.rows[i].label;
      });
      live.textContent = got ? got.rows.map((r) => `${r.label} ${r.value}`).join(", ") : "";
    }, 220);
  };
  const recompute = () => {
    if (w.remote) return remote();
    if (dates) {
      // a sum on dates: the rows are written again whole (a countdown becomes time elapsed, a weekday changes)
      const got = dateRows(w, Object.fromEntries(fields.map((f, i) => [inputs[i].key, f.value])));
      rows.forEach((_, i) => {
        outs[i].textContent = got?.rows[i]?.value ?? "—";
        if (got?.rows[i]) labels[i].textContent = got.rows[i].label;
      });
      if (caption && got) caption.textContent = got.caption;
      live.textContent = got
        ? [got.caption, ...got.rows.map((r) => `${r.label} ${r.value}`)].join(", ")
        : "";
      return;
    }
    if (w.kind === "bmi") {
      const got = bmiRows(w, Object.fromEntries(fields.map((f, i) => [inputs[i].key, f.value])));
      rows.forEach((_, i) => {
        outs[i].textContent = got?.[i] ?? "—";
      });
      live.textContent = got ? rows.map((r, i) => `${r.label} ${got[i]}`).join(", ") : "";
      return;
    }
    const v = {};
    for (const [i, f] of fields.entries())
      v[inputs[i].key] = Number(String(f.value).replace(",", "."));
    if (
      Object.values(v).some((x) => !Number.isFinite(x)) ||
      (w.kind === "loan" && !(v.years > 0))
    ) {
      for (const o of outs) o.textContent = "—";
      return;
    }
    const res = calcCompute(w, v);
    names.forEach((name, i) => {
      const unit = unitOf(rows[i]);
      const x = res[name];
      outs[i].textContent = Number.isFinite(x)
        ? `${nf(name === "coef" ? 4 : w.kind === "unit" ? 4 : 2, unit).format(x)}${unit ? (unit === "%" || unit === "€" ? " " : " ") + unit : ""}`
        : "—";
    });
    live.textContent = rows
      .map((r, i) => `${r.label} ${outs[i].textContent}`)
      .join(", ");
  };
  for (const f of fields) f.addEventListener("input", recompute);
  const footer = [
    w.note,
    w.source ? `${w.lang === "en" ? "Source:" : "Source :"} ${w.source}.` : "",
    inputs.length ? t("mod.calc.note") : "",
  ].filter(Boolean).join(" ");
  return card(
    dates ? "mod-calc is-dates" : "mod-calc",
    w.title || t("mod.calc.title"),
    dates ? "calendar" : "tool",
    caption,
    inputs.length
      ? h(
          "div",
          { class: "calc-inputs" },
          inputs.map((inp, i) =>
            h(
              "label",
              { class: "calc-field" },
              h("span", { class: "calc-label", text: inp.label }),
              h(
                "span",
                { class: "calc-box" },
                fields[i],
                inp.unit && h("span", { class: "calc-unit", text: inp.unit }),
              ),
            ),
          ),
        )
      : null,
    h(
      "dl",
      { class: "calc-rows" },
      rows.map((r, i) =>
        h(
          "div",
          { class: `calc-row${r.main ? " is-main" : ""}` },
          labels[i],
          h("dd", null, outs[i]),
        ),
      ),
    ),
    live,
    w.formula &&
      h(
        "p",
        { class: "calc-formula muted" },
        h("span", { text: `${t("mod.calc.formula")} : ` }),
        h("code", { text: w.formula }),
      ),
    h(
      "div",
      { class: "mod-actions" },
      button(
        "btn-quiet btn-small",
        "copy",
        t("mod.calc.copy"),
        () =>
          copyText(
            [
              ...(caption ? [caption.textContent] : []),
              ...rows.map((_, i) => `${labels[i].textContent} ${outs[i].textContent}`),
            ].join("\n"),
            t("mod.copied"),
          ),
        { "data-act": "calc-copy" },
      ),
    ),
    footer ? h("p", { class: "widget-source", text: footer }) : null,
  );
}

// ------------------------------------------------------------------ checklist (ticks saved with the conversation)

export function checklistMarkdown(w, done) {
  return (w.items || [])
    .map(
      (it, i) =>
        `- [${done[i] ? "x" : " "}] ${it.text}${it.owner ? ` — ${it.owner}` : ""}${it.due ? ` (${it.due})` : ""}`,
    )
    .join("\n");
}

function renderChecklist(w, turn) {
  const items = w.items || [];
  if (items.length < 2) return null;
  turn.ui ||= {};
  turn.ui.checks ||= {};
  const key = `${w.type}:${w.title}`;
  const done = (turn.ui.checks[key] ||= items.map((it) => !!it.done));
  const progress = h("p", {
    class: "ck-progress muted",
    "aria-live": "polite",
  });
  const bar = h("span", { class: "ck-bar-fill" });
  const paint = () => {
    const n = done.filter(Boolean).length;
    progress.textContent = t("mod.check.progress", {
      done: n,
      n: items.length,
    });
    bar.style.setProperty("--p", `${Math.round((n / items.length) * 100)}%`);
  };
  const list = h(
    "ul",
    { class: "chk-list" },
    items.map((it, i) => {
      const box = h("input", {
        type: "checkbox",
        class: "chk-box",
        checked: done[i] || null,
      });
      box.addEventListener("change", () => {
        done[i] = box.checked;
        li.classList.toggle("is-done", box.checked);
        paint();
        hooks.onChange(turn);
      });
      const li = h(
        "li",
        { class: `chk-item${done[i] ? " is-done" : ""}` },
        h(
          "label",
          { class: "chk-label" },
          box,
          h("span", { class: "chk-text", text: it.text }),
        ),
        (it.owner || it.due) &&
          h("span", {
            class: "chk-meta muted",
            text: [it.owner, it.due && t("mod.check.due", { due: it.due })]
              .filter(Boolean)
              .join(" · "),
          }),
      );
      return li;
    }),
  );
  paint();
  return card(
    "mod-check",
    w.title || t("mod.check.title"),
    "check",
    h(
      "div",
      { class: "ck-head" },
      progress,
      h("span", { class: "ck-bar", "aria-hidden": "true" }, bar),
    ),
    list,
    h(
      "div",
      { class: "mod-actions" },
      button(
        "btn-quiet btn-small",
        "copy",
        t("mod.check.copy"),
        () => copyText(checklistMarkdown(w, done), t("mod.copied")),
        { "data-act": "chk-copy" },
      ),
      button(
        "btn-quiet btn-small",
        "download",
        t("mod.check.export"),
        () =>
          download(
            "taches.md",
            "text/markdown;charset=utf-8",
            `# ${w.title}\n\n${checklistMarkdown(w, done)}\n`,
          ),
        { "data-act": "chk-export" },
      ),
    ),
    h("p", {
      class: "widget-source",
      text:
        w.origin === "minutes" ? t("mod.check.minutes") : t("mod.check.user"),
    }),
  );
}

// ------------------------------------------------------------------ registry

// ------------------------------------------------------------------ pros and cons, key figures, glossary, sources

function renderProsCons(w) {
  const col = (cls, label, items, mark) =>
    h(
      "div",
      { class: `pc-col ${cls}` },
      h("h4", { class: "pc-h" }, h("span", { class: "pc-mark", "aria-hidden": "true", text: mark }), label),
      h("ul", { class: "pc-list" }, (items || []).map((x) => h("li", { text: String(x) }))),
    );
  if (!(w.pros || []).length || !(w.cons || []).length) return null;
  return card(
    "mod-proscons",
    w.title || t("mod.pc.pros"),
    "swap",
    h("div", { class: "pc-grid" }, col("is-pro", t("mod.pc.pros"), w.pros, "+"), col("is-con", t("mod.pc.cons"), w.cons, "−")),
    h("p", { class: "widget-source", text: t("mod.pc.user") }),
  );
}

function renderFigures(w) {
  const items = (w.items || []).filter((x) => x?.label && x?.value);
  if (items.length < 2) return null;
  return card(
    "mod-figures",
    w.title || "",
    "make_chart",
    h(
      "ul",
      { class: "fg-grid" },
      items.map((x) =>
        h("li", { class: "fg-tile" }, h("span", { class: "fg-v num", text: String(x.value) }), h("span", { class: "fg-l", text: String(x.label) })),
      ),
    ),
    h("p", { class: "widget-source", text: t("mod.fig.user") }),
  );
}

function renderGlossary(w) {
  const items = (w.items || []).filter((x) => x?.term && x?.def);
  if (items.length < 2) return null;
  const rows = items.map((x) =>
    h("div", { class: "gl-row", "data-term": String(x.term).toLowerCase() }, h("dt", { text: String(x.term) }), h("dd", { text: String(x.def) })),
  );
  const none = h("p", { class: "muted gl-none", hidden: true, text: t("mod.gl.none") });
  const filter =
    items.length > 6 &&
    h("input", {
      class: "gl-filter",
      type: "search",
      placeholder: t("mod.gl.filter"),
      "aria-label": t("mod.gl.filter"),
      oninput: (e) => {
        const q = e.target.value.trim().toLowerCase();
        let shown = 0;
        for (const r of rows) {
          const on = !q || r.dataset.term.includes(q) || r.textContent.toLowerCase().includes(q);
          r.hidden = !on;
          shown += on ? 1 : 0;
        }
        none.hidden = shown > 0;
      },
    });
  return card("mod-glossary", w.title || t("mod.gloss"), "read_file", filter, h("dl", { class: "gl-list" }, rows), none, h("p", { class: "widget-source", text: t("mod.gl.user") }));
}

function renderSourceCards(w, turn) {
  const sources = (turn?.answer?.sources || []).filter((s) => s?.url);
  if (!sources.length) return null;
  return card(
    "mod-sourcecards",
    w.title || t("sources.title"),
    "read_page",
    h(
      "ol",
      { class: "sc-grid" },
      sources.slice(0, 12).map((s) => {
        const url = safeUrl(s.url);
        const domain = String(s.domain || "");
        const n = Number(s.n) || 0;
        return h(
          "li",
          { class: "sc-card", id: `src-${turn.id}-${n}`, tabindex: "-1" },
          h(
            "div",
            { class: "sc-head" },
            h("span", { class: "source-n num", text: String(n || "") }),
            h("span", { class: `source-mono mono-${monoHue(domain || s.title)}`, "aria-hidden": "true", text: (domain || "?")[0].toUpperCase() }),
            h("span", { class: "sc-d", text: domain }),
            s.kind === "gov" && h("span", { class: "badge badge-gov", text: t("mod.sc.public") }),
          ),
          url
            ? h("a", { class: "sc-t", href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer", text: String(s.title || url) })
            : h("span", { class: "sc-t", text: String(s.title || "") }),
          s.snippet && h("p", { class: "sc-snip", text: String(s.snippet) }),
          h(
            "div",
            { class: "sc-foot" },
            s.date && h("span", { class: "muted num", text: String(s.date) }),
            button("btn-quiet btn-small", "copy", t("mod.sc.cite"), () => copyText(`${s.title || domain} — ${s.url}`, t("mod.copied")), { "data-act": "sc-cite" }),
          ),
        );
      }),
    ),
    h("p", { class: "widget-source", text: t("mod.sc.note") }),
  );
}

export const MODULES = {
  proscons: renderProsCons,
  figures: renderFigures,
  glossary: renderGlossary,
  sourcecards: renderSourceCards,
  research: renderResearch,
  graph: renderGraph,
  timeline: renderTimeline,
  matrix: renderMatrix,
  calc: renderCalc,
  checklist: renderChecklist,
  pagecheck: renderPageCheck, // the page check of the code canvas (pagecheck.js)
  sitelook: renderSiteLook, // a site Bird looked at for inspiration (sitelook.js, look_at_site)
  // a full project space, said before Bird codes (projectspace.js, birds/web/project_space.py): the button that opens
  // « Gérer mes dépôts Bird » goes through the hooks app.js sets
  projectspace: (w) => renderProjectSpace(w, hooks),
};

/** The module as plain text (copy) or Markdown (export). */
export function moduleText(w, turn, markdown = false) {
  if (w.type === "pagecheck") return pageCheckText(w);
  if (w.type === "sitelook") return siteLookText(w);
  if (w.type === "projectspace") return projectSpaceText(w);
  if (w.type === "proscons")
    return [`${t("mod.pc.pros")} :`, ...(w.pros || []).map((x) => `+ ${x}`), `${t("mod.pc.cons")} :`, ...(w.cons || []).map((x) => `- ${x}`)].join("\n");
  if (w.type === "figures") return (w.items || []).map((x) => `${x.label} : ${x.value}`).join("\n");
  if (w.type === "glossary") return (w.items || []).map((x) => `${x.term} : ${x.def}`).join("\n");
  if (w.type === "sourcecards")
    return (turn?.answer?.sources || []).map((s) => `[${s.n}] ${s.title || ""} — ${s.url}`).join("\n");
  if (w.type === "calc")
    return [
      w.title,
      ...(w.rows || []).map((r) => `${r.label} ${r.value}`),
    ].join("\n");
  if (w.type === "matrix")
    return markdown
      ? [
          `| ${w.columns.join(" | ")} |`,
          `|${w.columns.map(() => "---").join("|")}|`,
          ...w.rows.map((r) => `| ${r.join(" | ")} |`),
        ].join("\n")
      : w.rows.map((r) => r.join(" · ")).join("\n");
  if (w.type === "timeline")
    return (w.events || [])
      .map((e) => `${e.date} — ${e.label}${e.n ? ` [${e.n}]` : ""}`)
      .join("\n");
  if (w.type === "checklist")
    return checklistMarkdown(
      w,
      turn?.ui?.checks?.[`${w.type}:${w.title}`] || [],
    );
  if (w.type === "graph") {
    const byId = new Map((w.nodes || []).map((d) => [d.id, d.label]));
    return (w.edges || [])
      .map(
        (e) =>
          `${byId.get(e.s)} — ${e.label} → ${byId.get(e.t)}${e.sources?.length ? ` [${e.sources.join("][")}]` : ""}`,
      )
      .join("\n");
  }
  if (w.type === "research")
    return [w.topic, ...(w.questions || []).map((q, i) => `${i + 1}. ${q}`)]
      .filter(Boolean)
      .join("\n");
  return "";
}

// ------------------------------------------------------------------ answer enhancements (presentation only)

const TASK = /^\s*\[( |x|X)\]\s+/;

/** Task items (« - [ ] … ») become checkboxes, long tables get sortable headers, acronyms defined in the answer
 * (« Règlement général sur la protection des données (RGPD) ») get their definition on later uses. Idempotent:
 * already enhanced nodes are skipped. Pure presentation of the answer's own text: nothing is added to it. */
/** The small bar over a table in an answer: « Copier » (HTML + tab-separated text), CSV, Excel (.xlsx made on the
 * server by the same generator as the agent's spreadsheets, through hooks.onTableXlsx). */
function tableBar(table, turn) {
  const title = () => {
    const prev = table.closest(".table-wrap")?.previousElementSibling;
    const heading = prev && /^H[1-6]$/.test(prev.tagName) ? prev.textContent : "";
    return (heading || state.conv?.title || t("mod.table.tools")).trim().slice(0, 120);
  };
  const copy = async () => {
    const rows = tableMatrix(table);
    const text = toTsv(rows);
    try {
      if (globalThis.ClipboardItem && navigator.clipboard?.write) {
        await navigator.clipboard.write([
          new ClipboardItem({
            "text/html": new Blob([`<meta charset="utf-8">${toHtml(rows)}`], { type: "text/html" }),
            "text/plain": new Blob([text], { type: "text/plain" }),
          }),
        ]);
        return toast(t("mod.table.copied"), "ok");
      }
    } catch {
      /* refused: the plain text way */
    }
    copyText(text, t("mod.table.copied"));
  };
  const csv = () => {
    const sep = state.prefs?.lang === "en" ? "," : ";"; // a French Excel splits on « ; »
    const body = toCsv(tableMatrix(table), sep);
    download(`${fileBase(title(), "tableau")}.csv`, "text/csv", new Blob(["\ufeff", body], { type: "text/csv;charset=utf-8" }));
  };
  const xlsx = () => {
    const [columns, ...rows] = tableMatrix(table);
    hooks.onTableXlsx?.(turn, { title: title(), columns, rows });
  };
  // « Ouvrir dans le tableur »: the table as shown becomes a workbook in the grid beside the chat, in one click
  // (app.js keeps it with the conversation and opens workbook.js)
  const open = () => {
    const file = workbookFile(title(), tableMatrix(table), state.prefs?.lang === "en" ? "table" : "tableau");
    if (file) document.dispatchEvent(new CustomEvent("bird:table-workbook", { detail: file }));
  };
  const btn = (iconName, label, aria, onclick) =>
    h(
      "button",
      { class: "code-copy tbl-btn", type: "button", "aria-label": aria, title: aria, onclick },
      icon(iconName),
      h("span", { class: "code-btn-t", text: label }),
    );
  const openBtn = h(
    "button",
    { class: "code-copy tbl-btn tbl-open", type: "button", "aria-label": t("mod.table.open.aria"), title: t("mod.table.open.aria"), onclick: open },
    icon("make_sheet"),
    h("span", { class: "code-btn-t tbl-long", text: t("mod.table.open") }),
    h("span", { class: "code-btn-t tbl-short", "aria-hidden": "true", text: t("mod.table.open.short") }),
  );
  return h(
    "div",
    { class: "code-head tbl-head", role: "group", "aria-label": t("mod.table.tools") },
    h("span", { class: "code-lang", text: t("mod.table.tools") }),
    h(
      "span",
      { class: "tbl-actions" },
      openBtn,
      btn("copy", t("mod.table.copy"), t("mod.table.copy.aria"), copy),
      // CSV and Excel under one « Télécharger ▾ » (C7)
      downloadMenu([
        { label: t("mod.table.csv"), aria: t("mod.table.csv.aria"), run: csv },
        hooks.onTableXlsx && { label: t("mod.table.xlsx"), aria: t("mod.table.xlsx.aria"), run: xlsx },
      ].filter(Boolean)),
    ),
  );
}

/** « Télécharger ▾ » over a table: a button and its small menu of formats (fixed under the button: the table's
 *  scrolling frame would clip it). Escape or a click outside closes it; the arrows move between formats. */
function downloadMenu(items) {
  const button = h(
    "button",
    {
      class: "code-copy tbl-btn tbl-dl",
      type: "button",
      "aria-haspopup": "menu",
      "aria-expanded": "false",
      "aria-label": t("mod.table.download.aria"),
      title: t("mod.table.download.aria"),
    },
    icon("download"),
    h("span", { class: "code-btn-t", text: t("mod.table.download") }),
    icon("chevron", "tbl-caret"),
  );
  const menu = h(
    "div",
    { class: "tbl-menu", role: "menu", "aria-label": t("mod.table.download.aria"), hidden: true },
    items.map((it) =>
      h(
        "button",
        {
          class: "tbl-menu-item",
          type: "button",
          role: "menuitem",
          tabindex: "-1",
          title: it.aria,
          onclick: () => {
            close(true);
            it.run();
          },
        },
        icon("download"),
        h("span", { text: it.label }),
      ),
    ),
  );
  const outside = (e) => !menu.contains(e.target) && !button.contains(e.target) && close(false);
  // a scroll moves the menu with its button (a scroll right after the tap, the page settling); out of view, it closes
  const onScroll = () => {
    const r = button.getBoundingClientRect();
    if (r.bottom < 0 || r.top > globalThis.innerHeight) close(false);
    else place(r);
  };
  const place = (r) => {
    menu.style.insetBlockStart = `${Math.round(r.bottom + 4)}px`;
    menu.style.insetInlineEnd = `${Math.max(8, Math.round(globalThis.innerWidth - r.right))}px`;
  };
  function close(focus) {
    if (menu.hidden) return;
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", outside, true);
    document.removeEventListener("scroll", onScroll, true);
    if (focus) button.focus({ preventScroll: true });
  }
  function openMenu() {
    place(button.getBoundingClientRect());
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("scroll", onScroll, true);
    menu.querySelector(".tbl-menu-item")?.focus({ preventScroll: true });
  }
  button.addEventListener("click", () => (menu.hidden ? openMenu() : close(true)));
  menu.addEventListener("keydown", (e) => {
    const all = [...menu.querySelectorAll(".tbl-menu-item")];
    const i = all.indexOf(document.activeElement);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation(); // the answer being written keeps going: Escape only closes this menu
      close(true);
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      all[(i + (e.key === "ArrowDown" ? 1 : -1) + all.length) % all.length]?.focus();
    } else if (e.key === "Tab") close(false);
  });
  return h("span", { class: "tbl-dl-wrap" }, button, menu);
}

export function enhanceAnswer(md, turn) {
  if (!md || !turn?.answer) return;
  turn.ui ||= {};
  const ticks = (turn.ui.mdChecks ||= {});
  let changed = false;
  md.querySelectorAll("li:not([data-enh])").forEach((li, i) => {
    li.dataset.enh = "1";
    const first = li.firstChild;
    if (!first || first.nodeType !== 3 || !TASK.test(first.textContent)) return;
    const k = `${i}:${li.textContent.slice(0, 40)}`;
    const checked =
      k in ticks ? ticks[k] : /x/i.test(first.textContent.match(TASK)[1]);
    first.textContent = first.textContent.replace(TASK, "");
    const box = h("input", {
      type: "checkbox",
      class: "md-task-box",
      checked: checked || null,
      "aria-label": li.textContent.trim().slice(0, 80),
    });
    box.addEventListener("change", () => {
      ticks[k] = box.checked;
      li.classList.toggle("is-done", box.checked);
      hooks.onChange(turn);
    });
    li.classList.add("md-task");
    li.classList.toggle("is-done", !!checked);
    li.prepend(box);
    li.closest("ul,ol")?.classList.add("md-tasks");
    changed = true;
  });
  md.querySelectorAll("table:not([data-enh])").forEach((table) => {
    table.dataset.enh = "1";
    const body = table.tBodies[0];
    if (!body || body.rows.length < 3) return;
    const ths = [...(table.tHead?.rows[0]?.cells || [])];
    ths.forEach((th, j) => {
      const label = th.textContent.trim();
      const b = h("button", {
        class: "mx-sort",
        type: "button",
        "aria-label": t("mod.matrix.sort", { col: label }),
      });
      b.append(
        ...th.childNodes,
        h("span", { class: "mx-arrow", "aria-hidden": "true" }),
      );
      th.replaceChildren(b);
      th.setAttribute("aria-sort", "none");
      b.addEventListener("click", () => {
        const rows = [...body.rows];
        const cells = rows.map((r) =>
          [...r.cells].map((c) => c.textContent.trim()),
        );
        const dir =
          th.getAttribute("aria-sort") === "ascending" ? "desc" : "asc";
        const order = sortRows(cells, j, dir);
        for (const x of ths) x.setAttribute("aria-sort", "none");
        th.setAttribute(
          "aria-sort",
          dir === "asc" ? "ascending" : "descending",
        );
        body.append(...order.map((i) => rows[i]));
      });
    });
    table.classList.add("md-sortable");
  });
  // a table of two rows or more: copy (columns kept on paste) and download, read at click time (a sorted table is
  // taken as shown). Not while the answer is still being written: the table may grow.
  if (!md.classList.contains("streaming"))
    md.querySelectorAll(".table-wrap > table:not([data-bar])").forEach((table) => {
      table.dataset.bar = "1";
      if ((table.tBodies[0]?.rows.length || 0) < 1) return;
      // inside the wrap (one element per Markdown block: turns.js redraws by position), held at its left edge
      table.before(tableBar(table, turn));
    });
  if (!md.dataset.gloss) {
    md.dataset.gloss = "1";
    const text = md.textContent;
    const defs = new Map();
    for (const m of text.matchAll(
      /([A-ZÀ-Ý][\p{L}'’-]+(?:\s+(?:[\p{L}'’-]+)){1,8})\s+\(([A-Z][A-Z0-9]{1,7})\)/gu,
    )) {
      const words = m[1].split(/\s+/);
      const initials = m[2].length;
      const long = words.slice(-Math.min(words.length, initials + 4)).join(" ");
      if (!defs.has(m[2])) defs.set(m[2], long);
    }
    if (defs.size) glossary(md, defs);
  }
  void changed;
}

function glossary(md, defs) {
  const rx = new RegExp(`\\b(${[...defs.keys()].join("|")})\\b`, "g");
  const seen = new Set();
  const walker = document.createTreeWalker(md, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) =>
      n.parentElement?.closest("code,pre,a,abbr,button,h1,h2,h3,h4,.code-block")
        ? NodeFilter.FILTER_REJECT
        : NodeFilter.FILTER_ACCEPT,
  });
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const s = node.textContent;
    if (!rx.test(s)) continue;
    rx.lastIndex = 0;
    const frag = document.createDocumentFragment();
    let last = 0;
    for (const m of s.matchAll(rx)) {
      const acr = m[1];
      const defined =
        s.slice(m.index - 2, m.index) === " (" || s[m.index - 1] === "(";
      if (!seen.has(acr) || defined) {
        seen.add(acr); // the definition itself, and the first use, stay plain
        continue;
      }
      frag.append(
        s.slice(last, m.index),
        h(
          "abbr",
          {
            class: "md-gloss",
            title: defs.get(acr),
            tabindex: "0",
            "aria-label": `${acr} : ${defs.get(acr)}`,
          },
          acr,
        ),
      );
      last = m.index + acr.length;
    }
    if (last) {
      frag.append(s.slice(last));
      node.replaceWith(frag);
    }
  }
}
