// The public page of a shared conversation (/s/<id>, birds/web/share.py): the snapshot embedded by the server as JSON
// (never executed) is drawn with the chat's own renderers: the Markdown of the answers (markdown.js, escaped by
// construction), the cards from the tools' stored results (widgets.js: no tool runs again), the charts (chart.js),
// the pictures served by Bird. Read only: no composer, no edit; « Reprendre dans Bird » copies it into the visitor's own
// conversation (share.js resume). Same CSP as the chat, without any frame.

import { fmtEnergy, h, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { renderBlocks } from "./markdown.js";
import { SHARE_STRINGS, tn } from "./share-i18n.js";
import { totalEnergy } from "./share-data.js";

for (const [lang, strings] of Object.entries(SHARE_STRINGS)) Object.assign(STRINGS[lang], strings);

const raw = document.getElementById("sh-data")?.textContent || "{}";
let data = {};
try {
  data = JSON.parse(raw);
} catch {
  data = {};
}
const ui = data.ui === "en" ? "en" : "fr";
state.prefs.lang = ui; // the controls in the reader's language; the messages keep theirs (lang on the thread)
document.documentElement.lang = ui;
const snap = data.snap || { turns: [] };
const thread = document.getElementById("sh-thread");

const labels = () => ({
  copy: t("pg.copy"),
  copied: t("pg.copied"),
});
// the Markdown's own words (turns.js mdLabels), in the reader's language
const mdLabels = () => ({
  text: t("md.lang.text"),
  wrap: t("code.wrap"),
  download: t("code.download"),
  downloadLabel: t("code.download.label"),
  more: t("code.more"),
  less: t("code.less"),
  copyFormula: t("code.copy.formula"),
  copyTex: t("md.math.copy"),
  copied: t("code.copied.formula"),
  listMore: t("md.more"),
  table: t("md.table"),
  callout: { note: t("md.callout.note"), tip: t("md.callout.tip"), important: t("md.callout.important"), warn: t("md.callout.warn") },
});

function userTurn(turn) {
  const notes = [];
  if (turn.att) notes.push(h("span", { class: "sh-note", text: `${t("pg.not_shared.att")}${turn.att > 1 ? ` ×${turn.att}` : ""}` }));
  if (turn.img) notes.push(h("span", { class: "sh-note", text: `${t("pg.not_shared.img")}${turn.img > 1 ? ` ×${turn.img}` : ""}` }));
  for (const name of turn.att_names || []) notes.push(h("span", { class: "sh-note is-name", text: name }));
  return h(
    "section",
    { class: "turn turn-user sh-turn sh-uturn" },
    h("h2", { class: "sr-only", text: t("sh.you") }),
    h("div", { class: "bubble-wrap" }, h("div", { class: "bubble" }, h("p", { class: "bubble-text", text: turn.content || "" }))),
    notes.length ? h("div", { class: "sh-notes" }, notes) : null,
  );
}

function sourcesList(turn) {
  const list = turn.answer?.sources || [];
  if (!list.length) return null;
  return h(
    "details",
    { class: "sh-sources" },
    h("summary", null, h("span", { text: `${t("pg.sources")} · ${list.length}` })),
    h(
      "ol",
      { class: "sh-source-list" },
      list.map((s) => {
        let host = "";
        try {
          host = new URL(s.url).hostname.replace(/^www\./, "");
        } catch {
          /* kept as text */
        }
        return h(
          "li",
          { id: `src-${turn.id}-${s.n}`, tabindex: "-1" },
          h("span", { class: "sh-src-n num", text: String(s.n) }),
          h("a", { href: s.url, rel: "noopener noreferrer nofollow", target: "_blank" }, h("span", { class: "sh-src-title", text: s.title || host }), h("span", { class: "sh-src-host", text: host })),
        );
      }),
    ),
  );
}

function images(turn) {
  const list = (turn.answer?.web_images || []).filter((img) => /^\/(?:api\/img\?|static\/demo\/)/.test(img.src || ""));
  if (!list.length) return null;
  return h(
    "div",
    { class: "sh-images" },
    list.map((img) =>
      h(
        "figure",
        { class: "sh-image" },
        h("img", { src: img.src, alt: img.alt || img.title || "", loading: "lazy", decoding: "async", referrerpolicy: "no-referrer" }),
        (img.credit || img.licence || img.page) &&
          h(
            "figcaption",
            null,
            img.page ? h("a", { href: img.page, rel: "noopener noreferrer nofollow", target: "_blank", text: img.credit || img.title || img.page }) : h("span", { text: img.credit || "" }),
            img.licence ? h("span", { text: ` · ${img.licence}` }) : null,
          ),
      ),
    ),
  );
}

function birdTurn(turn, mods) {
  const md = h("div", { class: "md" });
  const cites = (turn.answer?.sources || []).map((s) => Number(s.n));
  const blocks = renderBlocks(String(turn.answer?.content || ""), {
    cites,
    anchor: `src-${turn.id}`,
    citeLabel: `${t("pg.sources")} {n}`,
    copyCode: labels().copy,
    copyText: labels().copy,
    rich: true,
    final: true,
    lang: snap.lang || ui,
    suppress: turn.answer?.widgets?.length ? ["kpis"] : [],
    expanded: new Set(),
    labels: mdLabels(),
  });
  md.insertAdjacentHTML("beforeend", blocks.join("")); // safe by construction: renderBlocks escapes all text first
  const parts = [h("h2", { class: "sr-only", text: t("sh.bird") }), md];
  const shown = { ...turn, ui: {}, status: "done" };
  if (mods.widgets && turn.answer?.widgets?.length) {
    try {
      const el = mods.widgets.renderWidgets(shown, turn.answer.widgets);
      if (el) parts.push(el);
    } catch (err) {
      console.warn("shared cards", err);
    }
  }
  if (mods.chart && turn.answer?.charts?.length)
    parts.push(
      h(
        "div",
        { class: "cards chart-cards" },
        turn.answer.charts.slice(0, 3).map((spec) => {
          try {
            return mods.chart.renderChart(spec, { lang: ui });
          } catch {
            return null;
          }
        }),
      ),
    );
  parts.push(images(turn), sourcesList(turn));
  if (turn.usage && typeof turn.usage.energy_wh === "number")
    parts.push(h("p", { class: "sh-receipt num" }, `${fmtEnergy(turn.usage.energy_wh, turn.usage.energy_kind)}${turn.usage.seconds ? ` · ${Math.round(turn.usage.seconds * 10) / 10} s` : ""}`));
  return h("article", { class: "turn turn-bird sh-turn", "data-turn": turn.id }, parts);
}

async function draw() {
  // the cards and charts: the same modules the chat loads on first need (lazy.js), with their style sheets linked
  // by the page itself; a failure leaves the words, never a blank page
  const mods = {};
  await Promise.all([
    import("./widgets.js").then((m) => (mods.widgets = m), () => null),
    import("./chart.js").then((m) => (mods.chart = m), () => null),
  ]);
  thread.replaceChildren(...(snap.turns || []).map((turn) => (turn.role === "user" ? userTurn(turn) : birdTurn(turn, mods))));
  thread.removeAttribute("aria-busy");
  const total = totalEnergy(snap.turns);
  const foot = document.getElementById("sh-energy");
  if (total && foot) {
    foot.textContent = tn(t, "pg.energy", total.n, { energy: fmtEnergy(total.wh, total.kind) });
    foot.hidden = false;
  }
  // the code blocks' « Copier »: the chat wires them in turns.js; here, the same button copies its block
  thread.addEventListener("click", (e) => {
    const btn = e.target.closest?.("[data-copy-code]");
    if (!btn) return;
    const code = btn.closest("figure")?.querySelector("code")?.textContent || "";
    navigator.clipboard?.writeText(code).then(() => (btn.textContent = labels().copied), () => {});
  });
}

/** « Signaler ce contenu »: asked once, then one POST (the server logs the link's id for the owner, never the reader). */
function wireReport() {
  const btn = document.getElementById("sh-report");
  if (!btn || !data.id) return;
  btn.addEventListener("click", async () => {
    if (btn.dataset.state === "ask") {
      btn.disabled = true;
      let ok = false;
      try {
        const r = await fetch(`/api/s/${encodeURIComponent(data.id)}/report`, { method: "POST", credentials: "same-origin", cache: "no-store" });
        ok = r.ok;
      } catch {
        ok = false;
      }
      const line = btn.parentElement;
      line.replaceChildren(document.createTextNode(t(ok ? "pg.report.done" : "pg.report.failed")));
      line.setAttribute("role", "status");
      return;
    }
    btn.dataset.state = "ask";
    const ask = h("span", { class: "sh-report-ask", text: `${t("pg.report.ask")} ` });
    btn.before(ask);
    btn.textContent = t("pg.report.ok");
    btn.classList.add("is-ask");
    btn.focus();
  });
}

draw();
wireReport();
