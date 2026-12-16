// Secondary views: the footprint ("Empreinte"), settings, about, welcome, keyboard help.
import { saveAgentMode } from "./agent-mode.js";
import { publicModels } from "./model-picker-data.js";
import { exportData, exportName, importData } from "./backup.js"; // Données: export / import (SYS-11)
import { confirmDialog } from "./conversation.js"; // the app's own confirmation, never window.confirm
import {
  $,
  activeMode,
  activeModel,
  announce,
  button,
  download,
  fmtBytes,
  fmtCo2,
  fmtEnergy,
  fmtInt,
  fmtSeconds,
  fmtSig,
  h,
  hasEnergy,
  icon,
  isDemo,
  resetPrefs,
  savePrefs,
  state,
  store,
  t,
  toast,
  toolLabel,
  modelLabel,
  modelState,
} from "./core.js";
import { mountFootprintPage, recordFootprint } from "./footprint.js";
import { fmtDay } from "./footprint-data.js"; // « 10/12/2026 » / « 10 Dec 2026 »: a measurement's date
import { footprintNote, localOffered, localPanel } from "./local.js";
import { localPending as localWantedShown } from "./local-data.js";
import { betaCard, betaClosed } from "./beta.js"; // Bird local in closed beta: « Demander l'accès »
import { startersFor, template } from "./quick-actions.js"; // the one catalogue of quick actions
import { requestsPanel } from "./answer-menu.js"; // « Mes demandes »: the kept requests, editable
import { availableChoices, isLimited } from "./reflexion-data.js"; // the composer's reasoning levels, the default chosen in Settings
import { energyLink, legalLinks, sitePage } from "./account-data.js"; // the « À propos » site: legal pages, energy page
import { accountEmail, openPanel as openAccountPanel, profile } from "./account.js"; // « Compte »: who is signed in, the panel
import { companyBlock, companyEntry, showCompany } from "./company.js"; // « À propos » › « Bird dans mon entreprise »
import { archivedPanel, personalPanel } from "./personal.js"; // « Personnalisation », « Conversations archivées »
import { sharesPanel } from "./share.js"; // « Liens partagés »
export * as share from "./share.js"; // « Lien de partage »: app.js reaches it once the conversation's modules are here
import { forgetPersonal, historyOn, memoryPanel, perso, syncPanel } from "./workspace.js"; // « Mémoire », « Synchronisation » (signed in)
import { dataPanel, habitsPanel, voicePanel } from "./personal-ui.js"; // « Votre ton », « Vos habitudes », « Vos données »

import { STRINGS } from "./i18n.js";

import { HISTORY_IMPORT_STRINGS } from "./history-import-i18n.js"; // « Importer depuis ChatGPT ou Claude » (Données)

for (const [lang, strings] of Object.entries(HISTORY_IMPORT_STRINGS)) Object.assign(STRINGS[lang], strings);

let hooks = {};
// replaceChildren would print null/false as text: drop them first
const put = (el, ...children) =>
  el.replaceChildren(
    ...children
      .flat()
      .filter((c) => c !== null && c !== undefined && c !== false),
  );
export const setViewHooks = (value) => (hooks = value);

// ------------------------------------------------------------------ footprint ledger (all-time, local)

const LEDGER_KEY = "bird.ledger";
const LEDGER_MAX = 400;

export function ledgerAdd(usage, convId) {
  const entries = store.json(LEDGER_KEY, []);
  entries.push({ ...usage, type: undefined, ts: Date.now(), conv: convId });
  store.set(LEDGER_KEY, JSON.stringify(entries.slice(-LEDGER_MAX)));
  recordFootprint(usage); // ---- footprint.js hook: device totals, kept beyond the ledger's last answers
}
export const ledgerAll = () =>
  store
    .json(LEDGER_KEY, [])
    .filter((u) => u && typeof u.prompt_tokens === "number");
export const ledgerReset = () => store.set(LEDGER_KEY, null);

export function convUsages(conv) {
  return (conv?.turns || [])
    // « Ramifier ici »: copied answers cost 0 Wh here; a shared copy: the sharer's energy, not this one's
    .filter((x) => x.role === "assistant" && x.usage && !x.copied && !x.shared)
    .map((x) => x.usage);
}

export function totals(usages) {
  const sum = (key) =>
    usages.reduce((total, u) => total + (Number(u[key]) || 0), 0);
  const withEnergy = usages.filter(hasEnergy);
  const withCo2 = withEnergy.filter((u) => typeof u.co2_g === "number");
  return {
    n: usages.length,
    prompt: sum("prompt_tokens"),
    completion: sum("completion_tokens"),
    seconds: sum("seconds"),
    tools: sum("tool_calls"),
    bytes: sum("bytes_fetched"),
    energyN: withEnergy.length,
    energy: withEnergy.reduce((total, u) => total + u.energy_wh, 0),
    energyKind: withEnergy.some((u) => u.energy_kind === "estimated")
      ? "estimated"
      : "measured",
    co2N: withCo2.length,
    co2: withCo2.reduce((total, u) => total + u.co2_g, 0),
  };
}

const SVG_NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {}))
    el.setAttribute(key, value);
  el.append(...children);
  return el;
}
function topRounded(x, y, w, hgt, r) {
  const rr = Math.min(r, hgt, w / 2);
  return `M${x} ${y + hgt}V${y + rr}a${rr} ${rr} 0 0 1 ${rr}-${rr}h${w - 2 * rr}a${rr} ${rr} 0 0 1 ${rr} ${rr}V${y + hgt}z`;
}

function chart(all) {
  const usages = all.slice(-40);
  const offset = all.length - usages.length;
  const height = 132;
  const top = 16; // room for the scale label
  const plot = height - top - 2;
  const max = Math.max(
    1,
    ...usages.map((u) => u.prompt_tokens + u.completion_tokens),
  );
  const readout = h("p", {
    class: "chart-readout num",
    "aria-live": "polite",
    text: t("fp.chart.hint"),
  });
  const scroller = h("div", { class: "chart-scroll" });
  let current = usages.length - 1; // roving tabindex: one tab stop, the arrows move between answers
  const labelOf = (u, i) =>
    t("fp.bar", {
      i: offset + i + 1,
      in: fmtInt(u.prompt_tokens),
      out: fmtInt(u.completion_tokens),
      extra:
        (u.thinking ? t("fp.bar.thinking") : "") +
        (u.tool_calls ? t("fp.bar.tools", { n: u.tool_calls }) : ""),
    });
  function draw() {
    const W = Math.max(160, Math.floor(scroller.clientWidth || 640) - 4);
    const n = Math.max(1, usages.length);
    // the chart takes the card's width: each answer has an equal slot, its bar (40 px at most) centred in it, so two
    // answers no longer sit in the left quarter of an empty card
    const gap = Math.min(8, Math.max(2, Math.round(W / n / 4)));
    const slot = (W - gap) / n;
    const barW = Math.min(40, Math.max(3, Math.floor(slot - gap)));
    const width = W;
    const hadFocus = scroller.contains(document.activeElement);
    const el = svg("svg", {
      class: "chart",
      viewBox: `0 0 ${width} ${height}`,
      width,
      height,
      role: "group",
      "aria-label": t("fp.chart"),
    });
    el.append(
      svg("line", {
        class: "chart-grid",
        x1: 0,
        x2: width,
        y1: top + 0.5,
        y2: top + 0.5,
      }),
      svg(
        "text",
        { class: "chart-scale", x: 0, y: top - 5 },
        document.createTextNode(t("fp.chart.tokens", { n: fmtInt(max) })),
      ),
      svg("line", {
        class: "chart-axis",
        x1: 0,
        x2: width,
        y1: height - 0.5,
        y2: height - 0.5,
      }),
    );
    const bars = usages.map((u, i) => {
      const x = Math.round(gap + i * slot + (slot - gap - barW) / 2);
      const hIn = Math.max(
        u.prompt_tokens > 0 ? 2 : 0,
        (u.prompt_tokens / max) * (plot - 2),
      );
      const hOut = Math.max(
        u.completion_tokens > 0 ? 2 : 0,
        (u.completion_tokens / max) * (plot - 2),
      );
      const label = labelOf(u, i);
      const group = svg("g", {
        class: "chart-bar",
        tabindex: i === current ? "0" : "-1",
        role: "img",
        "aria-label": label,
        "data-i": String(i),
      });
      group.append(
        svg("rect", {
          class: "chart-hit",
          x: x - gap / 2,
          y: 0,
          width: barW + gap,
          height,
        }),
        svg("rect", {
          class: "series-in",
          x,
          y: height - 1 - hIn,
          width: barW,
          height: hIn,
        }),
        svg("path", {
          class: "series-out",
          d: topRounded(
            x,
            height - 1 - hIn - 2 - hOut,
            barW,
            hOut,
            Math.min(4, barW / 2),
          ),
        }),
      );
      if (u.thinking)
        group.append(
          svg("circle", {
            class: "chart-dot",
            cx: x + barW / 2,
            cy: Math.max(top + 4, height - 1 - hIn - 2 - hOut - 6),
            r: Math.min(2.2, barW / 2),
          }),
        );
      const show = () => {
        current = i;
        readout.textContent = label;
      };
      group.addEventListener("mouseenter", show);
      group.addEventListener("focus", show);
      group.addEventListener("pointerdown", show); // touch: a tap shows the details
      el.append(group);
      return group;
    });
    el.addEventListener("keydown", (e) => {
      const go = {
        ArrowRight: current + 1,
        ArrowLeft: current - 1,
        Home: 0,
        End: bars.length - 1,
      }[e.key];
      if (go === undefined) return;
      e.preventDefault();
      const next = Math.max(0, Math.min(bars.length - 1, go));
      bars[current]?.setAttribute("tabindex", "-1");
      bars[next].setAttribute("tabindex", "0");
      current = next;
      bars[next].focus();
    });
    scroller.replaceChildren(el);
    if (hadFocus) bars[current]?.focus();
  }
  draw();
  let lastW = 0;
  let timer = 0;
  if (typeof ResizeObserver === "function")
    new ResizeObserver(() => {
      const w = scroller.clientWidth;
      if (!w || w === lastW) return;
      const first = !lastW;
      lastW = w;
      window.clearTimeout(timer);
      if (first)
        draw(); // now in the page: its real width
      else timer = window.setTimeout(draw, 80); // debounced: a window drag redraws once
    }).observe(scroller);
  return h(
    "figure",
    { class: "panel chart-figure" },
    h(
      "figcaption",
      null,
      h("span", {
        class: "eyebrow",
        text:
          all.length > usages.length
            ? `${t("fp.chart")} · ${t("fp.chart.last", { n: usages.length })}`
            : t("fp.chart"),
      }),
      h(
        "span",
        { class: "legend" },
        h(
          "span",
          { class: "legend-item" },
          h("span", { class: "swatch swatch-in" }),
          t("fp.legend.in"),
        ),
        h(
          "span",
          { class: "legend-item" },
          h("span", { class: "swatch swatch-out" }),
          t("fp.legend.out"),
        ),
        h(
          "span",
          { class: "legend-item" },
          h("span", { class: "swatch swatch-dot" }),
          t("composer.thinking").toLowerCase(),
        ),
      ),
    ),
    scroller,
    readout,
    h(
      "details",
      { class: "chart-table" },
      h("summary", null, icon("chevron", "chev"), t("fp.table")),
      h(
        "table",
        null,
        h(
          "thead",
          null,
          h(
            "tr",
            null,
            h("th", { scope: "col", text: t("fp.col.answer") }),
            h("th", { scope: "col", text: t("row.prompt") }),
            h("th", { scope: "col", text: t("row.completion") }),
            h("th", { scope: "col", text: t("row.seconds") }),
          ),
        ),
        h(
          "tbody",
          null,
          usages.map((u, i) =>
            h(
              "tr",
              null,
              h("th", {
                scope: "row",
                class: "num",
                text: String(offset + i + 1),
              }),
              h("td", { class: "num", text: fmtInt(u.prompt_tokens) }),
              h("td", { class: "num", text: fmtInt(u.completion_tokens) }),
              h("td", { class: "num", text: fmtSeconds(u.seconds) }),
            ),
          ),
        ),
      ),
    ),
  );
}

const totalTokens = (u) => u.prompt_tokens + u.completion_tokens;
const writtenTokens = (u) => u.completion_tokens;
const avgBy = (list, f) =>
  list.length ? list.reduce((s, u) => s + f(u), 0) / list.length : 0;

/**
 * The one thinking comparison of the page (the panel and the lever line both use it): tokens the model WROTE,
 * on answers without tools only (a tool turn re-reads pages and would swamp the effect), and at least two
 * answers on each side, else no figure at all.
 */
function thinkingCompare(usages) {
  const plain = usages.filter((u) => !(u.tool_calls > 0));
  const on = plain.filter((u) => u.thinking);
  const off = plain.filter((u) => !u.thinking);
  return {
    asked: usages.some((u) => u.thinking),
    enough: on.length >= 2 && off.length >= 2,
    on: on.length,
    off: off.length,
    avgOn: avgBy(on, writtenTokens),
    avgOff: avgBy(off, writtenTokens),
  };
}

function splitRow(label, usages, max, f, unitKey) {
  const n = usages.length;
  const avg = Math.round(avgBy(usages, f));
  const bar = h(
    "span",
    { class: "split-bar" },
    h("span", { class: "split-fill" }),
  );
  bar.firstChild.style.inlineSize = `${max ? Math.max(n ? 2 : 0, (avg / max) * 100) : 0}%`; // CSSOM, allowed by the CSP
  return h(
    "div",
    { class: "split-row" },
    h("span", { class: "split-label", text: label }),
    bar,
    h("span", {
      class: "split-value num",
      text: n ? t(unitKey, {
            n: fmtInt(n),
            s: (state.prefs.lang === "en" ? n !== 1 : n > 1) ? "s" : "",
            avg: fmtInt(avg),
          }) : "—",
    }),
  );
}

function splits(usages) {
  // thinking rows: tokens written; tool rows: all tokens (a tool turn's cost is mostly what it reads)
  const on = usages.filter((u) => u.thinking);
  const off = usages.filter((u) => !u.thinking);
  const withTools = usages.filter((u) => u.tool_calls > 0);
  const without = usages.filter((u) => !u.tool_calls);
  const maxThink = Math.max(
    avgBy(on, writtenTokens),
    avgBy(off, writtenTokens),
    1,
  );
  const maxTools = Math.max(
    avgBy(withTools, totalTokens),
    avgBy(without, totalTokens),
    1,
  );
  return h(
    "section",
    { class: "panel" },
    h("h3", { class: "eyebrow", text: t("fp.split") }),
    h("p", { class: "split-title", text: t("fp.split.thinking") }),
    splitRow(
      t("fp.split.off"),
      off,
      maxThink,
      writtenTokens,
      "fp.split.avg.out",
    ),
    splitRow(t("fp.split.on"), on, maxThink, writtenTokens, "fp.split.avg.out"),
    h("p", { class: "split-title", text: t("fp.split.tools") }),
    splitRow(
      t("fp.split.without"),
      without,
      maxTools,
      totalTokens,
      "fp.split.avg",
    ),
    splitRow(
      t("fp.split.with"),
      withTools,
      maxTools,
      totalTokens,
      "fp.split.avg",
    ),
  );
}

/** "1,9 fois plus": the ratio as the page words it, shared by the panel and the lever line. */
function thinkRatio(c) {
  const a = c.avgOn;
  const b = c.avgOff;
  const x = a >= b ? a / Math.max(b, 1) : b / Math.max(a, 1);
  return x < 1.15
    ? t("fp.compare.same")
    : t(a >= b ? "fp.compare.more" : "fp.compare.less", {
        x: fmtSig(Math.round(x * 10) / 10),
      });
}

function comparison(usages) {
  const c = thinkingCompare(usages);
  if (!c.asked) return null;
  if (!c.enough)
    return h(
      "section",
      { class: "panel panel-accent", "data-compare": "1" },
      h("h3", { class: "eyebrow", text: t("fp.compare.title") }),
      h("p", { text: t("fp.compare.few", { a: c.on, b: c.off }) }),
    );
  const a = c.avgOn;
  const b = c.avgOff;
  const ratio = thinkRatio(c);
  return h(
    "section",
    { class: "panel panel-accent", "data-compare": "1" },
    h("h3", { class: "eyebrow", text: t("fp.compare.title") }),
    h("p", {
      text: t("fp.compare.text", {
        on: fmtInt(Math.round(a)),
        off: fmtInt(Math.round(b)),
        ratio,
      }),
    }),
    h("p", {
      class: "hint",
      text: t("fp.compare.note", { a: c.on, b: c.off }),
    }),
  );
}

// ------------------------------------------------------------------ what Bird saves (defensible comparisons only)

function bar(label, value, max, text, cls = "") {
  const pct = Math.max(1.5, Math.min(100, (value / max) * 100));
  const fill = h("span", { class: "sbar-fill" });
  fill.style.setProperty("--w", `${pct.toFixed(1)}%`); // CSSOM, allowed by the CSP (no inline style attribute)
  return h(
    "div",
    { class: `sbar ${cls}` },
    h("span", { class: "sbar-label", text: label }),
    h("span", { class: "sbar-track", "aria-hidden": "true" }, fill),
    h("span", { class: "sbar-value num", text }),
  );
}

function savings(usages, s, scripted = false) {
  const cmp = state.health?.compare;
  if (!cmp) return null;
  const lang = state.prefs.lang === "en" ? "en" : "fr";
  const bird = Number(cmp.active_params_b) || 4;
  const tokens = s.prompt + s.completion;
  const gflop = (params, n) => 2 * params * n; // GFLOP: 2 x active parameters (in billions) per token
  const fmtFlop = (g) =>
    g >= 1000 ? `${fmtSig(g / 1000)} TFLOP` : `${fmtSig(g)} GFLOP`;
  const classes = (cmp.classes || []).filter((c) => c.active_params_b > 0);
  const max = Math.max(bird, ...classes.map((c) => c.active_params_b));
  const theory = h(
    "div",
    { class: "save-block", "data-save": "compute" },
    h("p", { class: "save-title", text: t("save.compute.title") }),
    h("p", { class: "hint", text: t("save.compute.label") }),
    bar(
      t("save.bird", { b: fmtSig(bird) }),
      bird,
      max,
      `${fmtSig(2 * bird)} GFLOP/token`,
      "sbar-bird",
    ),
    classes.map((c) =>
      bar(
        `${c[lang] || c.fr} (~${fmtSig(c.active_params_b)} Md)`,
        c.active_params_b,
        max,
        t("save.times", { x: fmtSig(c.active_params_b / bird) }),
      ),
    ),
    tokens > 0 &&
      !scripted && // no FLOP figure computed from scripted token counts
      h("p", {
        class: "save-line",
        text: t("save.compute.here", {
          n: fmtInt(tokens),
          bird: fmtFlop(gflop(bird, tokens)),
          big: fmtFlop(gflop(classes[0]?.active_params_b || bird, tokens)),
          label: classes[0]?.[lang] || "",
        }),
      }),
  );
  const ref = cmp.reference;
  const withE = usages.filter(hasEnergy);
  const avg = withE.length
    ? withE.reduce((a, u) => a + u.energy_wh, 0) / withE.length
    : null;
  // the label says what the entries are: all measured, all an upper bound (power x time), all estimated from
  // tokens (whole-service boundary, like the reference), else an estimate
  const allPower =
    withE.length > 0 && withE.every((u) => u.energy_method === "power_time");
  const allTokens =
    withE.length > 0 && withE.every((u) => u.energy_method === "tokens");
  const overhead = withE.find((u) => u.energy_basis?.serving_overhead)?.energy_basis?.serving_overhead;
  const energyKind =
    withE.length && withE.every((u) => u.energy_kind === "measured")
      ? "measured"
      : allPower
        ? "upper"
        : allTokens
          ? "tokens"
          : "estimated";
  const birdLabel = t("save.energy.bird", {
    kind: t(`save.energy.kind.${energyKind}`),
    k: fmtInt(withE.length),
    n: fmtInt(usages.length),
  });
  const energy =
    ref && ref.wh > 0 && ref.source
      ? h(
          "div",
          { class: "save-block", "data-save": "energy" },
          h("p", { class: "save-title", text: t("save.energy.title") }),
          avg === null
            ? h("p", { class: "hint", text: t("save.energy.none") })
            : [
                bar(
                  birdLabel,
                  avg,
                  Math.max(avg, ref.wh),
                  fmtEnergy(avg, energyKind === "measured" ? "measured" : "estimated"),
                  "sbar-bird",
                ),
                bar(
                  ref[`label_${lang}`] || ref.label_fr || "",
                  ref.wh,
                  Math.max(avg, ref.wh),
                  `${fmtSig(ref.wh)} Wh`,
                ),
                h("p", {
                  class: "save-line",
                  text:
                    avg < ref.wh
                      ? t("save.energy.less", { x: fmtSig(ref.wh / avg) })
                      : t("save.energy.more", { x: fmtSig(avg / ref.wh) }),
                }),
              ],
          h(
            "p",
            { class: "hint" },
            allTokens && overhead
              ? t("save.energy.scope.tokens", { k: fmtSig(overhead) })
              : t(allPower ? "save.energy.scope.max" : "save.energy.scope"),
            " ",
            h("a", {
              href: ref.source,
              target: "_blank",
              rel: "noopener noreferrer",
              text: t("save.source"),
            }),
          ),
        )
      : h("p", { class: "hint", text: t("save.energy.unset") });
  const off = usages.filter((u) => !u.thinking);
  const think = thinkingCompare(usages);
  const levers = h(
    "ul",
    { class: "levers" },
    h(
      "li",
      null,
      h("strong", { text: t("save.lever.small") }),
      " ",
      t("save.lever.small.p", { b: fmtSig(bird) }),
    ),
    h(
      "li",
      null,
      h("strong", { text: t("save.lever.zero") }),
      " ",
      t("save.lever.zero.p"),
    ),
    h(
      "li",
      null,
      h("strong", { text: t("save.lever.short") }),
      " ",
      off.length
        ? t("save.lever.short.p", {
            n: fmtInt(Math.round(avgBy(off, writtenTokens))),
          })
        : t("save.lever.short.none"),
    ),
    h(
      "li",
      null,
      h("strong", { text: t("save.lever.think") }),
      " ",
      think.enough
        ? t("save.lever.think.p", {
            on: fmtInt(Math.round(think.avgOn)),
            off: fmtInt(Math.round(think.avgOff)),
            ratio: thinkRatio(think),
          })
        : think.asked
          ? t("fp.compare.few", { a: think.on, b: think.off })
          : t("save.lever.think.none"),
    ),
  );
  return h(
    "section",
    {
      class: "panel panel-save",
      "aria-labelledby": "save-title",
      "data-savings": "1",
    },
    h("h3", { id: "save-title", class: "save-head", text: t("save.title") }),
    theory,
    energy,
    h(
      "p",
      { class: "save-candid" },
      icon("info"),
      h("span", { text: t("save.candid") }),
    ),
    h("p", { class: "save-title", text: t("save.levers") }),
    levers,
  );
}

let scope = "conv";
/** Bird local: under the scope switch, one line on where the energy of these answers is measured or estimated. */
function localNote(body) {
  const note = footprintNote();
  if (note) (body.querySelector(".segs") || body.firstChild)?.after(note);
}

/** « Par modèle »: the energy figures of each hosted model, from the registry (birds/harness/models.py via
 *  /api/health), with their sources; a model with no sourced figure yet says so, never a made-up number. */
function modelsPanel() {
  const list = publicModels(state.health);
  if (list.length < 2) return null;
  const row = (m) => {
    const e = m.energy || {};
    const known = e.status === "estimated" && Number(e.wh_per_1k_out) > 0;
    return h(
      "li",
      { "data-model": String(m.id || "") },
      h("b", { text: String(m.label || "") }),
      h("span", {
        class: "fp-model-figure",
        text: known
          ? t("fp.models.figure", { out: fmtSig(e.wh_per_1k_out), in: fmtSig(e.wh_per_1k_in) })
          : t("fp.models.pending"),
      }),
      known &&
        Array.isArray(e.wh_per_1k_out_range) &&
        h("span", {
          class: "fp-model-range",
          text: t("fp.models.range", {
            lo: fmtSig(e.wh_per_1k_out_range[0]),
            hi: fmtSig(e.wh_per_1k_out_range[1]),
          }),
        }),
      known &&
        e.measured &&
        h("span", {
          class: "fp-model-measured",
          text: t("fp.models.measured", {
            date: fmtDay(e.measured, state.prefs.lang),
            gpu: String(e.gpu || ""),
            k: fmtSig(e.serving_overhead || 1),
          }),
        }),
      known && Array.isArray(e.sources) && e.sources.length
        ? h(
            "span",
            { class: "fp-model-sources" },
            `${t("why.energy.sources")} `,
            e.sources.slice(0, 5).map((x, i) => [
              i ? ", " : "",
              h("a", { href: String(x.url || ""), target: "_blank", rel: "noopener noreferrer", text: String(x.label || "") }),
            ]),
          )
        : null,
    );
  };
  return h(
    "section",
    { class: "panel fp-models", "data-fp": "models" },
    h("h3", { class: "eyebrow", text: t("fp.models") }),
    h("ul", { class: "fp-model-list" }, list.map(row)),
  );
}

export function renderFootprint() {
  const body = $("view-footprint-body");
  // no conversation open (or nothing answered in it yet): « Cette conversation » would only show zeros, so the
  // whole history is shown and that choice is disabled until a conversation has answers
  const hasConv = convUsages(state.conv).length > 0;
  const eff = hasConv ? scope : "all";
  const usages = eff === "all" ? ledgerAll() : convUsages(state.conv);
  // scripted (demo) answers never count in the totals when real ones exist; if all are scripted, they are shown
  // but tagged as such
  const real = usages.filter((u) => u.tokens_kind !== "scripted");
  const demoN = usages.length - real.length;
  const allScripted = usages.length > 0 && !real.length;
  const counted = allScripted ? usages : real;
  const s = totals(counted);
  const demo = activeMode() === "demo" || allScripted;
  const scriptedTag = allScripted
    ? h("span", { class: "tag tag-scripted", text: t("kind.scripted") })
    : null;
  const gi = state.health?.grid_intensity_g_per_kwh;
  const eq = state.health?.equivalent;
  const partial = (k) => (k < s.n ? t("fp.partial", { k, n: s.n }) : "");
  const stat = (label, value, sub, cls = "") =>
    h(
      "div",
      { class: `stat ${cls}` },
      h("dt", { text: label }),
      h(
        "dd",
        null,
        h("span", { class: "stat-value num", text: value }),
        cls.includes("stat-scripted") && scriptedTag?.cloneNode(true),
        sub && h("span", { class: "stat-sub", text: sub }),
      ),
    );
  const seg = (value, label) =>
    h("button", {
      class: `seg${eff === value ? " is-on" : ""}`,
      type: "button",
      role: "radio",
      "aria-checked": String(eff === value),
      tabindex: eff === value ? "0" : "-1", // one tab stop for the group; the arrows move inside it (radiogroup)
      "data-scope": value,
      disabled: value === "conv" && !hasConv,
      title: value === "conv" && !hasConv ? t("fp.scope.conv.none") : undefined,
      onclick: () => ((scope = value), renderFootprint()),
      text: label,
    });
  const head = h(
    "div",
    {
      class: "segs",
      role: "radiogroup",
      "aria-label": t("fp.scope"),
      onkeydown: (e) => {
        if (!["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp"].includes(e.key) || !hasConv) return;
        e.preventDefault();
        scope = eff === "conv" ? "all" : "conv";
        renderFootprint();
        document.querySelector(`#view-footprint .segs [data-scope="${scope}"]`)?.focus();
      },
    },
    seg("conv", t("fp.scope.conv")),
    seg("all", t("fp.scope.all")),
  );
  const how = h(
    "section",
    { class: "panel" },
    h("h3", { class: "eyebrow", text: t("fp.how") }),
    h(
      "ul",
      { class: "how" },
      ["counted", "measured", "estimated", "unavailable"].map((k) =>
        h(
          "li",
          null,
          h("span", { class: `tag tag-${k}`, text: t(`kind.${k}`) }),
          h("span", { text: t(`fp.how.${k}`).replace(/^[^:]+:\s*/, "") }),
        ),
      ),
    ),
    typeof gi === "number" &&
      h("p", { class: "hint", text: t("fp.method", { gi: fmtSig(gi) }) }),
  );
  const perModel = modelsPanel(); // each hosted model's own figures (docs/MODELS.md), « estimation à venir » without
  if (!s.n) {
    put(
      body,
      head,
      h("p", { class: "panel panel-empty", text: t("fp.empty") }),
      demo && h("p", { class: "demo-note", text: t("demo.note") }),
      how,
      perModel,
      h("p", { class: "hint", text: t("fp.note") }),
    );
    mountFootprintPage(body, { scope: eff, usages, rerender: renderFootprint }); // ---- footprint.js hook
  localNote(body);
    return;
  }
  const energyStat = s.energyN
    ? stat(
        t("fp.energy"),
        fmtEnergy(s.energy, s.energyKind),
        [t(`kind.${s.energyKind}`), partial(s.energyN)]
          .filter(Boolean)
          .join(" · "),
        "stat-wide",
      )
    : stat(
        t("fp.energy"),
        t("meter.energy.none.long"),
        t(
          usages.some((u) => u.tokens_kind === "scripted") &&
            !real.some(hasEnergy)
            ? "why.energy.demo"
            : "why.energy.none",
        ),
        "stat-wide stat-none",
      );
  const co2Stat = s.co2N
    ? stat(
        t("fp.co2"),
        fmtCo2(s.co2),
        [t("kind.estimated"), partial(s.co2N)].filter(Boolean).join(" · "),
        "stat-wide",
      )
    : stat(
        t("fp.co2"),
        t("co2.none"),
        t(s.energyN ? "why.co2.nogrid" : "why.co2.noenergy"),
        "stat-wide stat-none",
      );
  // An everyday comparison only when the operator configured a factor AND its source; never a built-in guess.
  const equivalent =
    s.energyN && eq && eq.wh > 0 && eq.label && eq.source
      ? h(
          "section",
          { class: "panel", "data-equivalent": "1" },
          h("p", {
            text: t("fp.equiv", {
              n: fmtSig(s.energy / eq.wh),
              label: eq.label,
            }),
          }),
          h("p", {
            class: "hint",
            text: t("fp.equiv.source", {
              wh: fmtSig(eq.wh),
              source: eq.source,
            }),
          }),
        )
      : null;
  put(
    body,
    head,
    allScripted && h("p", { class: "demo-note", text: t("demo.note") }),
    h(
      "dl",
      { class: "stats" },
      stat(
        t("fp.tokens"),
        fmtInt(s.prompt + s.completion),
        t("meter.tokens.split", {
          in: fmtInt(s.prompt),
          out: fmtInt(s.completion),
        }),
        `stat-hero${allScripted ? " stat-scripted" : ""}`,
      ),
      stat(t("fp.answers"), fmtInt(s.n)),
      stat(
        t("fp.time"),
        fmtSeconds(s.seconds),
        null,
        allScripted ? "stat-scripted" : "",
      ),
      stat(t("fp.tools"), fmtInt(s.tools)),
      stat(t("fp.fetched"), fmtBytes(s.bytes)),
      energyStat,
      co2Stat,
    ),
    equivalent,
    demoN > 0 &&
      !allScripted &&
      h("p", {
        class: "hint fp-demo-excluded",
        text: t(demoN === 1 ? "fp.demo.excluded.one" : "fp.demo.excluded", {
          n: demoN,
        }),
      }),
    chart(usages),
    savings(counted, s, allScripted),
    eff === "conv" ? comparison(counted) : null,
    splits(counted),
    how,
    perModel,
    demo &&
      !allScripted &&
      h("p", { class: "demo-note", text: t("demo.note") }),
    h("p", { class: "hint", text: t("fp.note") }),
    eff === "all" &&
      button("btn-outline btn-danger btn-small btn-natural", "trash", t("fp.reset"), async () => {
        const ok = await confirmDialog({ title: t("fp.reset.title"), text: t("fp.reset.confirm"), ok: t("fp.reset.ok"), cancel: t("cx.clear.cancel") });
        if (!ok) return;
        ledgerReset();
        renderFootprint();
      }),
  );
  mountFootprintPage(body, { scope: eff, usages, rerender: renderFootprint }); // ---- footprint.js hook
  localNote(body);
}

// ------------------------------------------------------------------ settings

/** « Enregistré ✓ » beside the control just changed, for 2 s, read out once (SYS-12: the toast hid the control). */
export function savedNear(id) {
  window.setTimeout(() => {
    const at = document.getElementById(id);
    const host = at?.closest(".field, .check, .panel")?.querySelector("label, .check-title, h3");
    if (!host) return;
    host.querySelector(".saved-mark")?.remove();
    const mark = h("span", { class: "saved-mark", "aria-hidden": "true" }, icon("check"), h("span", { text: t("set.saved") }));
    host.append(mark);
    window.setTimeout(() => mark.remove(), 2000);
    announce(t("set.saved"));
  }, 0); // after the redraw a language or theme change makes
}

function field(id, label, hint, control) {
  return h(
    "div",
    { class: "field" },
    h("label", { for: id, text: label }),
    control,
    hint && h("p", { class: "hint", id: `${id}-hint`, text: hint }),
  );
}

/** Which tools Bird may use on this deployment, and why the others are off. */
export function toolsPanel() {
  const info = state.health?.tools_info;
  if (!info) return null;
  const lang = state.prefs.lang === "en" ? "en" : "fr";
  const demo = activeMode() === "demo";
  const label = {
    on: t("tools.on"),
    off: t("tools.off"),
    attach: t("tools.attach"),
  };
  return h(
    "details",
    { class: "panel tools-panel", id: "settings-tools" },
    h(
      "summary",
      null,
      icon("chevron", "chev"),
      h(
        "span",
        { class: "tools-sum" },
        h("span", {
          id: "set-tools-title",
          class: "tools-sum-title",
          text: t("tools.title"),
        }),
        h("span", {
          class: "hint",
          text: demo ? t("tools.demo") : t("tools.lead"),
        }),
      ),
    ),
    h(
      "ul",
      { class: "tools-list" },
      info.tools.map((x) =>
        h(
          "li",
          { class: `tool-row tool-${x.state}`, "data-tool": x.name },
          h("span", { class: "card-icon" }, icon(x.name)),
          h(
            "span",
            { class: "tool-text" },
            h("span", { class: "tool-name", text: toolLabel(x.name) }),
            h("span", { class: "tool-why", text: x[lang] || "" }),
          ),
          h("span", {
            class: `tag tag-tool-${x.state}`,
            text: label[x.state] || x.state,
          }),
        ),
      ),
    ),
    info.search?.fallback &&
      h("p", {
        class: "hint",
        text: t("tools.fallback", {
          label: info.search.label,
          fallback: info.search.fallback,
        }),
      }),
  );
}

// A plan can change while Settings is open. Leave other controls (including endpoint drafts) untouched.
export function syncPlanSettings() {
  const agent = $("agent-mode"), slider = $("set-reflexion");
  if (!agent || !slider) return;
  const limits = state.reflexionLimits?.plan ? state.reflexionLimits : null;
  const choices = availableChoices(limits);
  if (slider.options.length !== choices.length)
    slider.replaceChildren(...choices.map(k => h("option", { value: k }, `${t(`rf.level.${k}`)} · ${t(`rf.level.${k}.label`)}`)));
  slider.value = state.reflexion;
  $("set-reflexion-hint").textContent = isLimited(limits)
    ? t("rf.plan.limit", { name: t(`rf.level.${limits.levels.at(-1)}.label`) }) : t("set.reflexion.hint");
  agent.disabled = limits?.agent === false;
  agent.value = agent.disabled ? "off" : state.agent;
  $("agent-mode-hint").textContent = agent.disabled
    ? t("error.plan_restricted.agent") : t(`composer.agent.hint.${agent.value}`);
}

export function renderSettings() {
  const body = $("view-settings-body");
  const p = state.prefs;
  const hl = state.health || {};
  const modes = hl.modes || { demo: true };
  const mode = activeMode();
  // the choice shown: « Bird local » opens its connect flow before it becomes the mode (once paired); « Mon propre
  // serveur » is a draft the same way: the mode changes after a successful test or « Utiliser ce serveur », never on
  // the click that only opens the form (a click there used to break the chat: SET-01)
  const shown =
    state.localPanel && localOffered() ? "local" : state.userPanel && modes.user ? "user" : mode;
  // the radio says the model in use, never a wish: while Bird local is being set up, the hosted model (or the mode in
  // use) stays checked and answers; the install flow shows as a pending block under the choices
  // (the mode in use stays checked on a phone too: there the panel says Bird local installs on a computer)
  const localWanted = shown === "local" && mode !== "local";
  const localPending = localWantedShown(shown, mode, globalThis.navigator?.userAgent);
  const checkedMode = localWanted ? mode : shown;
  const select = (id, value, options, onchange) =>
    h(
      "select",
      { id, onchange: (e) => onchange(e.target.value) },
      options.map(([v, label]) =>
        h("option", { value: v, selected: v === value }, label),
      ),
    );

  const modeCard = (value, title, hint, enabled) =>
    h(
      "label",
      {
        class: `mode${checkedMode === value ? " is-on" : ""}${enabled ? "" : " is-off"}${value === "local" ? " mode-local" : ""}${value === "local" && localPending ? " is-pending" : ""}`,
      },
      h("input", {
        type: "radio",
        name: "mode",
        value,
        checked: checkedMode === value,
        disabled: !enabled,
        onchange: () => {
          if (value === "local") {
            state.localPanel = true; // the connect flow; the mode changes once the code is accepted
            state.userPanel = false;
            renderSettings();
            document.querySelector('input[name="mode"][value="local"]')?.focus();
            return;
          }
          if (value === "user" && mode !== "user") {
            state.userPanel = true; // the form, as a draft: the mode in use does not change yet
            state.localPanel = false;
            renderSettings();
            document.querySelector('input[name="mode"][value="user"]')?.focus();
            return;
          }
          state.localPanel = false;
          state.userPanel = false;
          state.demoNow = false;
          apply({ mode: value, demoChosen: value === "demo" });
        },
      }),
      h(
        "span",
        { class: "mode-text" },
        h(
          "span",
          { class: "mode-title" },
          title,
          !enabled &&
            h("span", {
              class: "tag tag-unavailable",
              text: t("kind.unavailable"),
            }),
        ),
        h("span", { class: "mode-hint", text: hint }),
        value === "server" && modes.server && liveState(),
      ),
    );
  // the hosted model says how it is, live (/api/health): no « Tester » button for a server nobody configures here
  const liveState = () => {
    const ms = modelState();
    const key = ms === "waking" ? "waking" : ms === "down" ? "asleep" : ms === "off" ? "off" : "ready";
    return h("span", { class: `mode-state is-${key}` }, h("span", { class: "chip-dot", "aria-hidden": "true" }), t(`set.mode.server.${key}`));
  };

  const result = h("p", {
    class: "test-result",
    id: "endpoint-result",
    role: "status",
    "aria-live": "polite",
  });
  const urlInput = h("input", {
    id: "set-endpoint",
    type: "url",
    inputmode: "url",
    autocomplete: "off",
    spellcheck: "false",
    placeholder: "https://…/v1",
    value: p.endpoint,
    "aria-describedby": "set-endpoint-hint",
  });
  const tokenInput = h("input", {
    id: "set-token",
    type: "password",
    autocomplete: "off",
    spellcheck: "false",
    placeholder: "hf_…",
    value: p.token,
    "aria-describedby": "set-token-hint",
  });
  const modelInput = h("input", {
    id: "set-model",
    type: "text",
    autocomplete: "off",
    spellcheck: "false",
    placeholder: "bird",
    value: p.model,
    "aria-describedby": "set-model-hint",
  });
  const accessInput = h("input", {
    id: "set-access",
    type: "password",
    autocomplete: "off",
    value: p.access,
    "aria-describedby": "set-access-hint",
  });
  const reveal = h("button", {
    class: "btn btn-outline btn-small",
    type: "button",
    "aria-pressed": "false",
    "aria-controls": "set-token",
    text: t("set.endpoint.show"),
  });
  reveal.addEventListener("click", () => {
    const show = tokenInput.type === "password";
    tokenInput.type = show ? "text" : "password";
    reveal.textContent = t(show ? "set.endpoint.hide" : "set.endpoint.show");
    reveal.setAttribute("aria-pressed", String(show));
  });
  const collect = () => ({
    endpoint: urlInput.value.trim(),
    token: tokenInput.value.trim(),
    model: modelInput.value.trim(),
    access: accessInput.value.trim(),
  });
  function apply(patch, quiet, near = "set-model-title") {
    Object.assign(state.prefs, collect(), patch || {});
    savePrefs();
    if (patch)
      hooks.onPrefs(); // a mode, language or theme change redraws the app
    else hooks.onSaved(); // a typed field is only saved: redrawing here would steal the next click
    if (!quiet) savedNear(near);
  }
  for (const input of [urlInput, tokenInput, modelInput, accessInput])
    input.addEventListener("change", () => apply(null, true));

  const draft = shown === "user" && mode !== "user";
  // « Utiliser ce serveur »: the draft becomes the mode (an address is needed: an empty one keeps the mode in use)
  const useBtn = button("btn-primary", "check", t("set.save"), () => {
    const url = urlInput.value.trim();
    if (!url) {
      result.className = "test-result is-bad";
      result.replaceChildren(icon("alert"), h("span", { text: t("error.invalid_url") }));
      urlInput.focus();
      return;
    }
    state.userPanel = false;
    state.demoNow = false;
    apply({ mode: "user", demoChosen: false });
  });
  useBtn.id = "endpoint-use";
  const testBtn = button(
    "btn-outline",
    "check",
    t("set.endpoint.test"),
    async () => {
      apply(null, true);
      testBtn.disabled = true;
      result.className = "test-result";
      result.textContent = t("set.endpoint.testing");
      const out = await hooks.testEndpoint(shown === "user" ? "user" : undefined);
      if (out.ok && draft && urlInput.value.trim()) {
        // a successful test of the draft: this server is now the one in use
        state.userPanel = false;
        state.demoNow = false;
        apply({ mode: "user", demoChosen: false });
        return;
      }
      if (out.ok && typeof out.images === "boolean") {
        state.prefs.userImages = out.images; // the photo button follows what this endpoint can do
        savePrefs();
      }
      testBtn.disabled = false;
      result.className = `test-result ${out.ok ? "is-ok" : out.status === "waking" ? "is-calm" : "is-bad"}`;
      result.replaceChildren(
        icon(out.ok ? "check" : out.status === "waking" ? "moon" : "alert"),
        h("span", { text: out.message }),
      );
      result.dataset.status = out.status;
    },
  );
  testBtn.id = "endpoint-test";

  const userFields = () => [
    h(
      "fieldset",
          { class: "endpoint" },
          h("legend", { class: "sr-only", text: t("set.mode.user") }),
          field(
            "set-endpoint",
            t("set.endpoint.url"),
            t("set.endpoint.url.hint"),
            urlInput,
          ),
          field(
            "set-token",
            t("set.endpoint.token"),
            t("set.endpoint.token.hint"),
            h("div", { class: "input-row" }, tokenInput, reveal),
          ),
          field(
            "set-model",
            t("set.endpoint.model"),
            t("set.endpoint.model.hint"),
            modelInput,
          ),
        ),
        h(
          "p",
          { class: "tradeoff" },
          icon("info"),
          h("span", { text: t("set.endpoint.tradeoff") }),
        ),
        h("div", { class: "test-row" }, testBtn, draft && useBtn, result),
  ];

  const general = h(
      "section",
      { class: "panel", "aria-labelledby": "set-general-title" },
      h("h3", { id: "set-general-title", text: t("set.general") }),
      field(
        "set-lang",
        t("set.lang"),
        null,
        select(
          "set-lang",
          p.lang,
          [
            ["fr", "Français"],
            ["en", "English"],
          ],
          (v) => apply({ lang: v }, false, "set-lang"),
        ),
      ),
      field(
        "set-theme",
        t("set.theme"),
        null,
        select(
          "set-theme",
          p.theme,
          [
            ["system", t("set.theme.system")],
            ["light", t("set.theme.light")],
            ["dark", t("set.theme.dark")],
          ],
          (v) => apply({ theme: v }, false, "set-theme"),
        ),
      ),
      // the composer's « Niveau de réflexion », with its six choices and words: one setting, two places (UX audit
      // 03/12/2026: an on/off switch here said nothing of « Auto » and of which one wins)
      field(
        "set-reflexion",
        t("set.reflexion"),
        t("set.reflexion.hint"),
        select(
          "set-reflexion",
          state.reflexion,
          [], // syncPlanSettings fills the available levels
          (v) => {
            hooks.onReflexion?.(v);
            announce(t("set.saved"));
          },
        ),
      ),
      // the agent team lives here, not in the composer (one button fewer): Auto lets Bird call the team when needed
      field(
        "agent-mode",
        t("composer.agent.aria"),
        t(`composer.agent.hint.${["auto", "on", "off"].includes(state.agent) ? state.agent : "auto"}`),
        select(
          "agent-mode",
          ["auto", "on", "off"].includes(state.agent) ? state.agent : "auto",
          [
            ["auto", t("composer.agent.auto")],
            ["on", t("composer.agent.on")],
            ["off", t("composer.agent.off")],
          ],
          (v) => {
            state.agent = saveAgentMode(v, globalThis.localStorage, globalThis.sessionStorage);
            const hint = document.getElementById("agent-mode-hint");
            if (hint) hint.textContent = t(`composer.agent.hint.${state.agent}`);
            savedNear("agent-mode");
          },
        ),
      ),
    );
  const modelSection = h(
      "section",
      {
        class: "panel",
        id: "settings-model",
        "aria-labelledby": "set-model-title",
      },
      h("h3", { id: "set-model-title", text: t("set.model") }),
      h("p", { class: "hint", text: t("set.model.lead") }),
      h(
        "div",
        {
          class: "modes",
          role: "radiogroup",
          "aria-labelledby": "set-model-title",
        },
        // the demo exists only where no model is connected (a showcase deployment, the e2e server): never beside a real one
        // health not known yet (a cold start): the server is being reached, it is not « unavailable »
        state.health && !modes.server && modeCard("demo", t("set.mode.demo"), t("set.mode.demo.hint"), true),
        // a demo deployment has no hosted model: no greyed « indisponible » card either
        (modes.server || !state.health) &&
        modeCard(
          "server",
          t("set.mode.server"),
          modes.server
            ? t("set.mode.server.hint")
            : state.health
              ? t("set.mode.server.off")
              : t("set.mode.server.waking"),
          !!modes.server || !state.health,
        ),
        // a choice the visitor cannot make is not shown (never a greyed « indisponible » card)
        localOffered() ? modeCard("local", t("local.mode"), t("local.mode.hint"), true) : betaClosed() && betaCard(),
      ),
      localPending &&
        h(
          "div",
          { class: "local-pending", role: "status", "data-local": "pending" },
          h("p", { class: "local-pending-text" }, h("strong", { text: t("local.pending") }), " ", t("local.pending.p", { model: t(`local.pending.by.${mode}`) })),
          h("button", {
            class: "link",
            type: "button",
            "data-act": "local-pending-close",
            text: t("local.pending.close"),
            onclick: () => {
              state.localPanel = false;
              renderSettings();
            },
          }),
        ),
      shown === "local" && localPanel({ onPrefs: () => hooks.onPrefs() }),
      hl.bird_local && h("p", { class: "tradeoff" }, icon("monitor"), h("span", { text: t("local.here") })),
      // SET-06: one's own server is for the few who run one: folded under « Avancé », its words stay out of sight
      modes.user &&
        h(
          "details",
          { class: "advanced", open: shown === "user" },
          h("summary", null, icon("chevron", "chev"), h("span", { text: t("set.advanced") })),
          h("div", { class: "modes", role: "radiogroup", "aria-label": t("set.advanced") }, modeCard("user", t("set.mode.user"), t("set.mode.user.hint"), true)),
          shown !== "user" && h("p", { class: "hint endpoint-off", text: t("set.endpoint.choose") }),
          shown === "user" && userFields(),
        ),
      shown !== "local" &&
        (hl.access_required || p.access) &&
        field(
          "set-access",
          t("set.access"),
          t(hl.access_required ? "set.access.needed" : "set.access.hint"),
          accessInput,
        ),
    );
  // « Données »: export, import, the sync; the destructive actions wait apart in « Zone sensible » (N5)
  const dataSection = h(
    "section",
    { class: "panel", "aria-labelledby": "set-data-title" },
    h("h3", { id: "set-data-title", text: t("set.data") }),
    h("p", { class: "hint", text: t("set.data.lead") }),
    syncPanel(),
    h(
      "div",
      { class: "data-row" },
      button("btn-outline", "download", t("set.data.export"), async () => {
        const now = new Date();
        // « Projets »: their text files' words live in IndexedDB (projects.js reads them)
        const projects = await import("./projects.js").catch(() => null);
        const texts = await projects?.exportTexts().catch(() => new Map());
        download(exportName(now), "application/json", JSON.stringify(exportData(store, now, texts, projects?.liveProjects() || []), null, 1));
        announce(t("set.data.exported"));
      }),
      importButton(),
    ),
    // « Importer depuis ChatGPT ou Claude »: their official export, read on this device (history-import.js)
    h("div", { class: "data-row" }, historyImportButton()),
    h("p", { class: "hint", text: t("hi.lead") }),
  );
  // N5: the two actions that cannot be undone, as quiet rows at the end, each behind the app's confirmation
  const dangerRow = (title, text, label, act, run) =>
    h(
      "div",
      { class: "set-danger-row" },
      h("div", { class: "set-danger-text" }, h("b", { text: title }), h("p", { class: "hint", text })),
      button("btn-outline btn-small btn-danger", "", label, run, { "data-act": act }),
    );
  const danger = h(
    "section",
    { class: "panel set-danger", id: "settings-danger", "aria-labelledby": "set-danger-title" },
    h("h3", { id: "set-danger-title", text: t("set.danger") }),
    h("p", { class: "hint", text: t("set.danger.lead") }),
    // the conversations only (settings and instructions stay); « Tout réinitialiser » empties everything
    state.convs.length > 0 &&
      dangerRow(t("set.data.clear"), t("set.danger.clear.p"), t("set.danger.clear.btn"), "clear-all", () => hooks.onClearAll?.()),
    dangerRow(t("set.danger.reset"), t("set.danger.reset.p"), t("set.danger.reset.btn"), "reset-all", async () => {
      const ok = await confirmDialog({
        title: t("set.data.reset.title"),
        text: t("set.data.reset.confirm"),
        ok: t("set.data.reset.ok"),
        cancel: t("cx.clear.cancel"),
      });
      if (!ok) return;
      for (const key of store.keys("bird.")) store.set(key, null);
      resetPrefs();
      savePrefs();
      hooks.onReset();
      toast(t("toast.cleared"), "ok");
    }),
  );
  // « Aide »: the keyboard shortcuts (KEY-01: here and behind « ? », never on a touch screen alone) and the first
  // visit's presentation (« À propos » opens Bird's site when there is one)
  const help = h(
    "section",
    { class: "panel", "aria-labelledby": "set-help-title" },
    h("h3", { id: "set-help-title", text: t("set.help") }),
    h("p", { class: "keys-entry" }, button("btn-quiet btn-small", "keyboard", t("nav.shortcuts"), () => openShortcuts())),
    h("p", { class: "intro-entry" }, button("btn-quiet btn-small", "info", t("about.intro"), () => openWelcome(), { "data-act": "intro" })),
  );
  put(
    body,
    settingsLayout({
      general: [general, help],
      cloud: [cloudSettings()],
      perso: [
        perso().on ? voicePanel() : null, // « Votre ton » (BIRD_PERSONALIZE): typed, applied in a temporary chat too
        personalPanel(),
        memoryPanel(),
        perso().on ? habitsPanel() : null,
        requestsPanel(),
      ],
      model: [
        modelSection,
        connectorsSlot(), // « Connecteurs »: the MCP services Bird may use in the chat (connectors.js, on first need)
        toolsPanel(),
        // « Mon ordinateur · bêta »: the folders Bird local may read (never on the hosted chat alone)
        hooks.folderPanel?.(),
      ],
      data: [
        dataSection,
        archivedPanel(),
        sharesPanel(), // « Liens partagés » (signed in, where sharing exists)
        perso().on ? dataPanel({ forgetServer: forgetPersonal }) : null,
        danger,
      ],
      account: [accountSection(), apiKeysPanel()],
    }),
  );
  syncPlanSettings();
}

// ------------------------------------------------------------------ the settings' sections (N4)
// Général, Personnalisation, Modèle, Données, Compte. A large screen: a rail on the left, every section on the page,
// the rail following the scroll. A phone: the list of sections first, then one section as its own page (« Toutes les
// sections » goes back). #reglages-modele, #reglages-donnees… open on their section (app.js).

function cloudSettings() {
  const panel = h("section", { class:"panel", id:"cloud-settings" });
  const active = () => panel.isConnected && state.view === "settings" && !panel.closest("[hidden]");
  const load = () => import("./cloud-center.js")
    .then(m => {
      const email = profile().account?.email;
      const visible = () => active() && email === profile().account?.email;
      if (active()) return m.mount(panel, { headers:hooks.cloudHeaders, visible, signIn:openAccountPanel, email });
    })
    .catch(() => { if (active()) panel.replaceChildren(button("btn-outline", "retry", t("set.sec.cloud"), load)); });
  // A phone has one settings page per section. Do not fetch a hidden page.
  if (!setPhone() || setSection === "cloud") load();
  return panel;
}
export const SETTINGS_SECTIONS = ["general", "perso", "model", "cloud", "data", "account"];
const SECTION_KEY = { general: "set.sec.general", perso: "set.sec.perso", model: "set.sec.model", cloud: "set.sec.cloud", data: "set.sec.data", account: "set.sec.account" };
const SECTION_ICON = { general: "gear", perso: "edit", model: "spark", cloud: "monitor", data: "folder", account: "shield" };
let setSection = null; // the section a phone shows (null: the list); a large screen: the one the rail marks
const setPhone = () => window.matchMedia("(max-width: 640px)").matches;

/** The account in a few lines: who is signed in and the panel, « Se connecter », or that this server has none. */
function accountSection() {
  const { online, account } = profile();
  return h(
    "section",
    { class: "panel", id: "settings-account", "aria-labelledby": "set-account-title" },
    h("h3", { id: "set-account-title", text: t("set.sec.account") }),
    account
      ? h(
          "div",
          { class: "set-account" },
          h("span", { class: "set-account-avatar", "aria-hidden": "true", text: account.initials }),
          h("span", { class: "set-account-who" }, account.name && h("b", { text: account.name }), h("span", { text: account.email })),
        )
      : h("p", { class: "hint", text: t(online ? "set.account.anon" : "set.account.none") }),
    online &&
      h(
        "div",
        { class: "data-row" },
        button("btn-outline", "", t(account ? "set.account.manage" : "set.account.signin"), () => openAccountPanel(), {
          "data-act": "account",
        }),
      ),
  );
}

function settingsLayout(groups) {
  const phone = setPhone();
  if (setSection && !SETTINGS_SECTIONS.includes(setSection)) setSection = null;
  const current = setSection || (phone ? null : "general");
  const rail = h(
    "nav",
    { class: "set-rail", "aria-label": t("set.sec.nav") },
    h(
      "ul",
      null,
      SETTINGS_SECTIONS.map((k) =>
        h(
          "li",
          null,
          h(
            "button",
            {
              class: "set-rail-item",
              type: "button",
              "data-set-section": k,
              "aria-current": !phone && k === current ? "true" : null,
              onclick: () => showSettingsSection(k, { focus: true }),
            },
            h("span", { class: "set-rail-icon" }, icon(SECTION_ICON[k])),
            h("span", { class: "set-rail-name", text: t(SECTION_KEY[k]) }),
            h("span", { class: "set-rail-chev", "aria-hidden": "true" }, icon("chevron")),
          ),
        ),
      ),
    ),
  );
  const sections = SETTINGS_SECTIONS.map((k) =>
    h(
      "div",
      {
        class: "set-sec",
        id: `set-sec-${k}`,
        "data-set-group": k,
        role: "group",
        "aria-labelledby": `set-sec-${k}-title`,
        hidden: phone && k !== current ? true : null,
      },
      h(
        "div",
        { class: "set-sec-head" },
        h("button", {
          class: "link set-back",
          type: "button",
          text: `‹ ${t("set.sec.back")}`,
          onclick: () => showSettingsSection(null, { focus: true }),
        }),
        h("h3", { class: "set-sec-title", id: `set-sec-${k}-title`, tabindex: "-1", text: t(SECTION_KEY[k]) }),
      ),
      ...groups[k].filter(Boolean),
    ),
  );
  // a section's first panel named like the section (Général, Données, Compte): its own title is said once, by the
  // section's heading; the panel keeps it for screen readers
  for (const sec of sections) {
    const own = sec.querySelector(":scope > .panel > h3:first-child");
    if (own && own.textContent.trim() === sec.querySelector(".set-sec-title").textContent.trim()) own.classList.add("sr-only");
  }
  const layout = h(
    "div",
    { class: `set-layout${phone ? (current ? " is-sub" : " is-list") : ""}`, "data-section": current || "" },
    rail,
    h("div", { class: "set-body" }, sections),
  );
  watchRail();
  return layout;
}

/** Open a section: a phone shows it as its own page (null: the list); a large screen scrolls to it. */
export function showSettingsSection(name, { focus = false } = {}) {
  setSection = name;
  const scroller = $("scroll");
  if (setPhone() || !name) {
    renderSettings();
    if (scroller) scroller.scrollTop = 0;
    if (focus) document.querySelector(name ? `#set-sec-${name}-title` : `.set-rail-item[data-set-section="${lastSection || "general"}"]`)?.focus({ preventScroll: true });
    lastSection = name || lastSection;
    return;
  }
  lastSection = name;
  const sec = document.getElementById(`set-sec-${name}`);
  if (!sec || !scroller) return;
  markRail(name);
  // the page's own scroller only (scrollIntoView scrolled the window too: the top bar went off screen, lot 3)
  scroller.scrollTop += sec.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 8;
  if (focus) document.getElementById(`set-sec-${name}-title`)?.focus({ preventScroll: true });
}
let lastSection = null;

/** The section that holds the element `id` (« Archivées » from the sidebar, a model panel…), opened. */
export function revealInSettings(id) {
  const el = document.getElementById(id);
  const group = el?.closest("[data-set-group]")?.dataset.setGroup;
  if (group && (setPhone() ? setSection !== group : true)) showSettingsSection(group);
  return document.getElementById(id);
}

function markRail(name) {
  for (const b of document.querySelectorAll(".set-rail-item"))
    if (b.dataset.setSection === name) b.setAttribute("aria-current", "true");
    else b.removeAttribute("aria-current");
}

let railWatched = false;
/** A large screen: the rail marks the section in view as the page scrolls. */
function watchRail() {
  if (railWatched) return;
  railWatched = true;
  $("scroll")?.addEventListener(
    "scroll",
    () => {
      if (setPhone() || $("view-settings")?.hidden) return;
      const top = $("scroll").getBoundingClientRect().top + 80;
      let at = "general";
      for (const sec of document.querySelectorAll(".set-sec")) if (sec.getBoundingClientRect().top <= top) at = sec.dataset.setGroup;
      // the page's end: the last sections cannot reach the top; the one asked for (rail, #reglages-donnees) stays
      // marked while it is on screen
      const s = $("scroll");
      const asked = lastSection && document.getElementById(`set-sec-${lastSection}`);
      if (asked && s.scrollTop + s.clientHeight >= s.scrollHeight - 2 && asked.getBoundingClientRect().top < s.getBoundingClientRect().bottom)
        at = lastSection;
      markRail(at);
    },
    { passive: true },
  );
  // a phone turned into a large screen (or back): the layout follows
  window.matchMedia("(max-width: 640px)").addEventListener?.("change", () => !$("view-settings")?.hidden && renderSettings());
}

// Keep the navigation labels in the shell. Load key controls only in settings or the API console.
function apiKeysPanel() {
  if (!state.health?.api?.enabled) return null;
  const slot = h("div", { "aria-busy":"true" });
  import("./api-keys.js").then(m => {
    if (!slot.isConnected) return;
    const panel = m.apiKeysPanel();
    if (panel) slot.replaceWith(panel);
    else slot.remove();
  }, () => slot.remove());
  return slot;
}

/** « Connecteurs » (docs/MCP.md): connectors.js and its stylesheet load when Réglages first shows. */
function connectorsSlot() {
  const slot = h("div", { class: "cn-slot" });
  import("./connectors.js").then((m) => slot.isConnected !== false && slot.replaceWith(m.connectorsPanel()), () => slot.remove());
  return slot;
}

/** « Importer » : a .json made by « Exporter mes conversations », added to what this browser keeps. */
function importButton() {
  const file = h("input", { type: "file", accept: "application/json,.json", class: "sr-only", tabindex: "-1", "aria-hidden": "true" });
  file.addEventListener("change", async () => {
    const f = file.files?.[0];
    file.value = "";
    if (!f) return;
    try {
      const got = importData(store, JSON.parse(await f.text()));
      hooks.onImported?.();
      toast(t("set.data.imported", { n: fmtInt(got.added + got.updated) }), "ok");
    } catch {
      toast(t("set.data.import.bad"), "error");
    }
  });
  const btn = button("btn-outline", "upload", t("set.data.import"), () => file.click());
  return h("span", { class: "data-import" }, btn, file);
}

/** « Importer depuis ChatGPT ou Claude »: the file is read here, a preview says what it holds before anything is kept. */
function historyImportButton() {
  const file = h("input", { type: "file", accept: ".zip,.json,application/zip,application/json", class: "sr-only", tabindex: "-1", "aria-hidden": "true", "data-act": "hi-file" });
  file.addEventListener("change", async () => {
    const f = file.files?.[0];
    file.value = "";
    if (!f) return;
    const m = await import("./history-import.js").catch(() => null);
    if (m) await m.importHistory(f, () => hooks.onImported?.());
  });
  const btn = button("btn-outline", "upload", t("hi.button"), () => file.click(), { "data-act": "hi-open" });
  return h("span", { class: "data-import" }, btn, file);
}

// ------------------------------------------------------------------ about, welcome, shortcuts

export function renderAbout() {
  const block = (title, ...children) =>
    h("section", { class: "panel" }, h("h3", { text: title }), ...children);
  // the privacy policy and the terms of use, pages of the « À propos » site, in a new tab (no site: no block)
  const legalBlock = () => {
    const links = legalLinks(state.health?.site_url, state.prefs.lang);
    if (!links) return null;
    return block(
      t("about.legal"),
      h(
        "ul",
        { class: "data-list legal-list" },
        [
          ["about.legal.privacy", links.privacy],
          ["about.legal.terms", links.terms],
        ].map(([key, href]) =>
          h("li", null, icon("file"), h("a", { href, target: "_blank", rel: "noopener", text: t(key) })),
        ),
      ),
    );
  };
  // « Énergie »: Bird's philosophy (needs brought close to available energy), the ambition to invest in renewable
  // energy for data centres, and the site's energy page in a new tab (no site: the words alone)
  const energyBlock = () => {
    const href = energyLink(state.health?.site_url, state.prefs.lang);
    return h(
      "section",
      { class: "panel about-energy", id: "about-energy", "aria-labelledby": "about-energy-title" },
      h("h3", { id: "about-energy-title", text: t("about.energy") }),
      h("p", { class: "about-energy-lead", text: t("about.energy.lead") }),
      h("p", { text: t("about.energy.scale") }),
      h("p", { text: t("about.energy.ambition") }),
      href && h("p", null, h("a", { class: "link", href, target: "_blank", rel: "noopener", text: t("about.energy.more") })),
    );
  };
  put(
    $("view-about-body"),
    h(
      "div",
      { class: "about-brand" },
      h("img", {
        class: "lockup only-light",
        src: new URL("./brand/logo-stacked.svg", import.meta.url).href,
        alt: "Bird S 4B",
        width: "87",
        height: "112",
      }),
      h("img", {
        class: "lockup only-dark",
        src: new URL("./brand/logo-stacked-dark.svg", import.meta.url).href,
        alt: "Bird S 4B",
        width: "87",
        height: "112",
      }),
      h("p", { class: "page-lead", text: t("about.tagline") }),
    ),
    h(
      "p",
      { class: "about-intro" },
      h(
        "button",
        {
          id: "about-intro",
          class: "btn",
          type: "button",
          onclick: () => openWelcome(),
        },
        icon("info"),
        h("span", { class: "btn-label", text: t("about.intro") }),
      ),
      // « Bird dans mon entreprise », further down this page: one press brings the section up
      companyEntry(() => showCompany($("scroll"))),
      // the corporate site, in a new tab: the chat (and an answer being written) stays where it is (SET-02)
      state.health?.site_url &&
        h("a", { class: "btn btn-quiet", href: sitePage(state.health.site_url, state.prefs.lang) || state.health.site_url, target: "_blank", rel: "noopener", text: t("about.site") }),
    ),
    h("a", {class:"about-learn", href: state.prefs.lang === "en" ? "/en/academy" : "/academie"},
      h("div", {}, h("strong",{text:"Bird Academy"}),
        h("p",{text:state.prefs.lang === "en" ? "Practise checking AI answers. Earn a course certificate for each quiz you pass and a final certificate after all eight." :
          "Apprenez à vérifier les réponses de l’IA. Obtenez un certificat par quiz réussi et le certificat final après les huit quiz."})),
      h("span",{"aria-hidden":"true",text:"→"})),
    block(t("about.what"), h("p", { text: t("about.what.p") })),
    block(t("about.deal"), h("p", { text: t("about.deal.p") })),
    block(t("about.where"), h("p", { text: t("about.where.p") })),
    energyBlock(),
    companyBlock({
      siteUrl: state.health?.site_url,
      lang: state.prefs.lang,
      onTry: (text) => hooks.onGuardDemo?.(text), // a fresh conversation, like the protection demo
      onFootprint: () => document.dispatchEvent(new CustomEvent("bird:open-footprint")),
    }),
    block(t("about.built"), h("p", { text: t("about.built.p") })),
    block(
      t("about.data"),
      h(
        "ul",
        { class: "data-list" },
        h(
          "li",
          null,
          icon("check"),
          h("span", { text: t("about.data.browser") }),
        ),
        h(
          "li",
          null,
          icon("send"),
          h("span", { text: t("about.data.server") }),
        ),
        h(
          "li",
          null,
          icon("read_page"),
          h("span", { text: t("about.data.web") }),
        ),
      ),
    ),
    block(t("about.meter"), h("p", { text: t("about.meter.p") })),
    // the free software Bird serves itself, each with its licence (served from this site, never a third party)
    block(
      t("about.oss"),
      h("p", { text: t("about.oss.p") }),
      h(
        "ul",
        { class: "data-list oss-list" },
        [
          ["about.oss.katex", "/static/vendor/katex/LICENSE.txt"],
          ["about.oss.carlito", "/static/fonts/OFL.txt"],
        ].map(([key, href]) =>
          h(
            "li",
            null,
            icon("file"),
            h(
              "span",
              null,
              `${t(key)} · `,
              h("a", { href, target: "_blank", rel: "noopener", text: t("about.oss.licence") }),
            ),
          ),
        ),
      ),
    ),
    legalBlock(),
    block(
      t("ex.guard.title"),
      h("p", { text: t("ex.guard.p") }),
      h("button", {
        class: "btn",
        type: "button",
        "data-example": "guard",
        text: t("ex.guard.title"),
        onclick: () => hooks.onGuardDemo?.(t("ex.guard.prompt")),
      }),
    ),
    h("p", {
      class: "hint",
      text: t("about.current", {
        model: activeModel(),
        mode: t(`mode.${activeMode()}`),
      }),
    }),
  );
}

// The bird mark: a constant drawn here, never model output.
const MARK =
  '<svg class="w-mark" viewBox="0 0 64 56" aria-hidden="true" focusable="false"><path d="M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 49.5 5 49z"/><path d="M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z"/><path d="M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z"/></svg>';
// The energy drawing of the « À propos » site, compact and centred: the sun, the wind and the waves, in a slight arc,
// joined by short converging links to the Bird mark in its tile (the welcome's title says it in words, so the drawing
// is decorative). A constant drawn here, never model output.
const ENERGY_ILL =
  '<svg class="w-energy" viewBox="0 0 240 96" aria-hidden="true" focusable="false"><g class="w-en-src"><circle cx="58" cy="17" r="5"/><path d="M58 6.5V9M58 25v2.5M47.5 17H50M66 17h2.5M50.6 9.6l1.75 1.75M65.4 24.4l-1.75-1.75M50.6 24.4l1.75-1.75M65.4 9.6l-1.75 1.75"/><circle cx="46" cy="44" r="1.6"/><path d="M46 42.4V33.5M47.4 44.8l7.6 4.4M44.6 44.8l-7.6 4.4M46 45.6V61M41 61h10"/><path d="M46 77c2-1.6 4-1.6 6 0s4 1.6 6 0 4-1.6 6 0 4 1.6 6 0M46 84c2-1.6 4-1.6 6 0s4 1.6 6 0 4-1.6 6 0 4 1.6 6 0"/></g><path class="w-en-link" d="M72 18C104 18 124 36 143 41M60 46C90 47 120 48 143 48M74 80C104 80 124 60 143 55"/><rect class="w-en-halo" x="144" y="20" width="56" height="56" rx="18"/><rect class="w-en-node" x="150" y="26" width="44" height="44" rx="12"/><g class="w-en-mark" transform="translate(154 33.3) scale(0.54)"><path d="M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 49.5 5 49z"/><path d="M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z"/><path d="M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z"/></g></svg>';
const svgFrom = (markup) => {
  const wrap = document.createElement("span");
  wrap.innerHTML = markup;
  return wrap.firstChild;
};

// The welcome's examples: a quick action's key and its icon. The request itself is the catalogue's template
// (quick-actions.js), the one the home's starters and « / » write.
const WELCOME_EXAMPLES = [
  ["deck", "make_slides"],
  ["chart", "make_chart"],
  ["code", "terminal"],
  ["search", "lookup_entity"],
];

function setWelcomeLang(lang) {
  if (state.prefs.lang !== lang) {
    state.prefs.lang = lang;
    savePrefs();
    hooks.onPrefs?.(); // applyStrings() and a redraw of the app behind the dialog
  }
  openWelcome({ focusLang: lang });
}

export function openWelcome({ focusLang } = {}) {
  const dialog = $("welcome");
  const start = h("button", {
    id: "welcome-start",
    class: "btn btn-primary btn-cta",
    type: "button",
    text: t("welcome.start"),
    onclick: () => dialog.close(),
  });
  // One screen, read in a few seconds: what Bird is (the brand line and its promise), what to ask it (four examples
  // from the quick actions' catalogue: a click writes one in the message box, nothing is sent), then three plain
  // facts (files, where it runs for you, privacy). The story itself lives on the « À propos » site.
  const example = ([key, ico]) => {
    const say = template(key, t, { demo: isDemo() }).text;
    return h(
      "li",
      null,
      h(
        "button",
        {
          class: "w-ex",
          type: "button",
          "data-try": key,
          "aria-describedby": "welcome-try-hint",
          onclick: () => {
            dialog.close();
            hooks.onQuickAction?.(key); // the composer holds the example, its subject selected: edit, then send
          },
        },
        h("span", { class: "w-ex-icon" }, icon(ico)),
        h("b", { class: "w-ex-name", text: t(`qa.${key}`) }),
        h("span", { class: "w-ex-say", text: say }),
      ),
    );
  };
  const note = (ico, key, cls = "") => h("li", { class: `w-note ${cls}`.trim() }, h("span", { class: "w-note-icon" }, icon(ico)), h("span", { text: t(key) }));
  const site = state.health?.site_url;
  put(
    $("welcome-body"),
    h(
      "section",
      { class: "w-step" },
      h(
        "header",
        { class: "w-head" },
        // the brand reads « Bird » (a parameter count is jargon: it stays in À propos)
        h("span", { class: "w-brand" }, svgFrom(MARK), h("b", { text: "Bird" })),
        h(
          "span",
          { class: "w-tools" },
          h(
            "span",
            { class: "w-lang", role: "group", "aria-label": t("welcome.lang") },
            ["fr", "en"].map((lang) =>
              h("button", {
                class: "w-lang-opt",
                type: "button",
                lang,
                "data-lang": lang,
                "aria-pressed": String(state.prefs.lang === lang),
                "aria-label": lang === "fr" ? "Français" : "English",
                text: lang.toUpperCase(),
                onclick: () => setWelcomeLang(lang),
              }),
            ),
          ),
          h(
            "button",
            {
              id: "welcome-close",
              class: "btn btn-quiet btn-icon w-close",
              type: "button",
              "aria-label": t("close"),
              title: t("close"),
              onclick: () => dialog.close(),
            },
            icon("cross"),
          ),
        ),
      ),
      h(
        "p",
        { class: "w-kicker" },
        h("i", { "aria-hidden": "true" }),
        t("welcome.france"),
      ),
      svgFrom(ENERGY_ILL),
      h("h2", { id: "welcome-title", class: "w-title", text: t("welcome.title") }),
      h(
        "p",
        { id: "welcome-lead", class: "w-lead" },
        t("welcome.credo"),
        site && " ",
        site && h("a", { class: "w-more", href: sitePage(site, state.prefs.lang) || site, text: t("welcome.more") }),
      ),
      h(
        "div",
        { class: "w-try", role: "group", "aria-labelledby": "welcome-try" },
        h(
          "p",
          { class: "w-try-head" },
          h("b", { id: "welcome-try", text: t("welcome.try") }),
          h("span", { id: "welcome-try-hint", text: t("welcome.try.hint") }),
        ),
        h("ul", { class: "w-examples" }, WELCOME_EXAMPLES.map(example)),
      ),
      h(
        "ul",
        { class: "w-notes", "aria-label": t("welcome.notes") },
        note("clip", "welcome.note.file"),
        note("monitor", "welcome.note.ways", "w-note-ways"),
        // an account: what the product says of its history (saved to the account when it is on), never « this browser »
        note("shield", !accountEmail() ? "welcome.note.private" : historyOn() ? "welcome.note.account" : "welcome.note.plain"),
      ),
      h(
        "div",
        { class: "w-actions" },
        // optional: the dialog closes, then three or four coach marks point at the real interface (welcome-tour.js)
        h(
          "button",
          {
            id: "welcome-tour",
            class: "btn btn-quiet w-tour",
            type: "button",
            onclick: () => {
              const back = dialog.returnTo; // reopened from Réglages or À propos: the tour gives the focus back there
              dialog.close();
              import("./welcome-tour.js").then((m) => m.startTour({ returnTo: back }), () => {});
            },
          },
          icon("spark"),
          h("span", { class: "btn-label", text: t("welcome.tour") }),
        ),
        start,
      ),
    ),
  );
  // a click beside the sheet closes it, like the app's other dialogs (its padding is on .w-step: the target is the backdrop)
  dialog.onclick = (e) => e.target === dialog && dialog.close();
  if (!dialog.open) {
    dialog.returnTo = document.activeElement;
    dialog.showModal();
    dialog.scrollTop = 0;
  }
  const lang = focusLang && dialog.querySelector(`[data-lang="${focusLang}"]`);
  // the sheet itself takes the focus (its title is read, no ring drawn on « Commencer » before any key was pressed);
  // Tab goes on to its buttons. A language switched with the keyboard keeps the focus on its button.
  if (lang) lang.focus({ preventScroll: true });
  else {
    dialog.tabIndex = -1;
    dialog.focus({ preventScroll: true });
  }
}

// ------------------------------------------------------------------ first impression (fi-app): starter cards
// A starter prepares a request in the composer. The person can edit it before sending.

// the visit's number, kept in this browser only: the small cards change a little at each reload (startersFor)
function visitNumber() {
  try {
    const n = Number(localStorage.getItem("bird.home.visit")) || 0;
    localStorage.setItem("bird.home.visit", String(n + 1));
    return n;
  } catch {
    return 0; // storage refused: the first set
  }
}
// Three featured actions and a fourth suggestion that changes between visits.
const HOME_STARTERS = startersFor(visitNumber()).slice(0, 4);

function renderStarters() {
  const list = $("starters");
  if (!list) return;
  put(
    list,
    HOME_STARTERS.map((a) =>
      h(
        "li",
        { class: a.featured ? "is-featured" : null },
        h(
          "button",
          {
            class: `starter starter-${a.key}${a.featured ? " is-featured" : ""}`,
            type: "button",
            "data-starter": a.key,
            "aria-describedby": "starter-hint",
            title: t(`qa.${a.key}.p`),
            onclick: () => hooks.onQuickAction?.(a.key),
          },
          h("span", { class: "starter-icon" }, icon(a.icon)),
          h(
            "span",
            { class: "starter-text" },
            h("span", { class: "starter-title", "data-i18n": `qa.${a.key}`, text: t(`qa.${a.key}`) }),
            // a phone's half-width chip: the short form where the title would touch the border (app.css)
            t(`qa.${a.key}.short`) !== `qa.${a.key}.short`
              ? h("span", { class: "starter-title-short", "data-i18n": `qa.${a.key}.short`, text: t(`qa.${a.key}.short`) })
              : "",
          ),
        ),
      ),
    ),
    // « Plus d'outils »: the whole catalogue (map, weather, code, minutes…), the same list as « / »
    h(
      "li",
      { class: "starters-more-item" },
      h(
        "button",
        {
          id: "starters-more",
          class: "starter starters-more",
          type: "button",
          "aria-haspopup": "listbox",
          onclick: () => hooks.onTools?.(),
        },
        h("span", { class: "starter-icon" }, icon("plus")),
        h("span", { class: "starter-text" }, h("span", { class: "starter-title", "data-i18n": "qa.more", text: t("qa.more") })),
      ),
    ),
  );
  // the chips arrive one after the other (CSSOM, allowed by the CSP: no inline style attribute)
  [...list.children].forEach((li, i) => li.style.setProperty("--i", i));
}
renderStarters();

export function openShortcuts() {
  const mac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
  const mod = mac ? "⌘" : "Ctrl";
  const en = state.prefs.lang === "en";
  const shift = en ? "Shift" : "Maj";
  // N7: a touch screen's Enter starts a new line (app.js): the sheet never says it sends there
  const touch = window.matchMedia("(hover: none) and (pointer: coarse)").matches;
  const row = (keys, label) =>
    h(
      "div",
      null,
      h(
        "dt",
        null,
        keys.map((k) => h("kbd", { text: k })),
      ),
      h("dd", { text: label }),
    );
  put(
    $("shortcuts-body"),
    h(
      "dl",
      { class: "keys" },
      // N7: the conventions people know (Ctrl/⌘+K searches, Ctrl/⌘+Shift+O starts a conversation); Ctrl+Shift+F
      // still searches (app.js keeps the former binding as an alias)
      row([mod, "K"], t("keys.search")),
      row([mod, shift, "O"], t("keys.new")),
      row(["/"], t("keys.focus")), // one row: « / » goes to the box, then opens the quick actions
      touch ? row([mod, en ? "Enter" : "Entrée"], t("keys.send")) : row([en ? "Enter" : "Entrée"], t("keys.send")),
      !touch && row([shift, en ? "Enter" : "Entrée"], t("keys.newline")),
      row([en ? "Esc" : "Échap"], t("keys.stop")),
      row(["↑"], t("keys.editLast")),
      row([mod, shift, ";"], t("keys.copyLast")),
      row(["Alt", shift, "C"], t("keys.quote")),
      row([mod, "B"], t("keys.side")),
      row(["?"], t("keys.help")),
    ),
    touch && h("p", { class: "hint keys-touch", text: t("keys.touch") }),
  );
  const dialog = $("shortcuts");
  if (!dialog.open) dialog.showModal();
}
