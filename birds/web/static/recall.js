// The personal recall cards (docs/PERSONALIZATION.md § Rappel): « Dans vos échanges » (recall, open_deliverable) and
// « Ce que Bird retient » (memory_lookup, memory_forget), drawn from the tool's result (birds/harness/tools/recall.py),
// never from the model's text. Each hit is dated and opens in one click (the conversation, or the deliverable in
// the canvas: the « bird:open » event, app.js); the forget card erases nothing before « Oublier ». Visible to the
// person alone: the search ran on their own synced copy. Built with h() only (text nodes); strings pz.rc.* / pz.mn.*.
import { button, h, icon, state, t } from "./core.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export function dayOf(v) {
  if (!v) return "";
  const d = typeof v === "number" ? new Date(v) : new Date(String(v));
  if (Number.isNaN(d.getTime())) return "";
  try {
    return new Intl.DateTimeFormat(lang() === "en" ? "en-GB" : "fr-FR", { day: "numeric", month: "short", year: "numeric" }).format(d);
  } catch {
    return "";
  }
}

/** The title of a hit: the conversation's own title on this device when it has one, else the server's. */
function titleOf(hit) {
  const local = (state.convs || []).find((c) => c.id === hit.conv);
  return String(hit.title || local?.title || "").trim() || t("pz.rc.untitled");
}

const KIND_ICON = { conversation: "chat", deliverable: "file", result: "info" };

function hitRow(hit) {
  const title = titleOf(hit);
  const date = dayOf(hit.date);
  const who = hit.kind === "conversation" && (hit.label === "you" || hit.label === "bird") ? t(`pz.rc.who.${hit.label}`) : "";
  const meta = [t(`pz.rc.kind.${hit.kind}`), who, date].filter(Boolean).join(" · ");
  const open = () =>
    document.dispatchEvent(new CustomEvent("bird:open", { detail: { conv: String(hit.conv || ""), aid: String(hit.aid || ""), turn: String(hit.turn || "") } }));
  return h(
    "li",
    { class: "rc-hit", "data-kind": hit.kind },
    h("span", { class: "rc-ic", "aria-hidden": "true" }, icon(KIND_ICON[hit.kind] || "search")),
    h(
      "div",
      { class: "rc-text" },
      h("p", { class: "rc-title", text: title }),
      h("p", { class: "rc-meta", text: meta }),
      hit.snippet ? h("p", { class: "rc-snip", text: String(hit.snippet) }) : null,
    ),
    hit.conv
      ? button("btn-outline btn-small rc-open", "", t("pz.rc.open"), open, { "aria-label": t("pz.rc.open.aria", { title, date }), "data-act": "rc-open" })
      : null,
  );
}

export function renderRecall(w) {
  if (!w || !Array.isArray(w.hits)) return null;
  const hits = w.hits.filter((x) => x && typeof x === "object").slice(0, 8);
  const q = String(w.query || "").slice(0, 120);
  const n = hits.length;
  const lead = n ? (n === 1 ? t("pz.rc.found.one", { q }) : t("pz.rc.found", { n, q })) : w.sync_off ? t("pz.rc.off") : t("pz.rc.none", { q });
  return h(
    "section",
    { class: "card rc-card", "data-widget": "recall", "aria-label": t(w.mode === "open" ? "pz.rc.title.open" : "pz.rc.title.search") },
    h("div", { class: "rc-head" }, icon("search"), h("h4", { class: "rc-h", text: t(w.mode === "open" ? "pz.rc.title.open" : "pz.rc.title.search") })),
    h("p", { class: "rc-lead", text: lead }),
    n ? h("ul", { class: "rc-list" }, hits.map(hitRow)) : null,
    w.total ? h("p", { class: "rc-scan", text: t("pz.rc.scanned", { n: Number(w.scanned) || 0, total: Number(w.total) || 0 }) }) : null,
    h("p", { class: "card-source rc-source", text: t("pz.rc.source") }),
  );
}

function noteRow(it, forgetting) {
  const when = dayOf(it.created);
  const conv = it.origin ? (state.convs || []).find((c) => c.id === it.origin) : null;
  const prov =
    it.source === "you"
      ? t("pz.mn.by.you")
      : when
        ? conv
          ? t("pz.mn.learned.in", { date: when, title: conv.title || t("pz.rc.untitled") })
          : it.origin
            ? t("pz.mn.deleted", { date: when })
            : t("pz.mn.learned", { date: when })
        : "";
  const uses = Number(it.uses) || 0;
  const meta = [prov, uses ? (uses === 1 ? t("pz.mn.uses.one") : t("pz.mn.uses", { n: uses })) : ""].filter(Boolean).join(" · ");
  return h(
    "li",
    { class: `rc-note${forgetting ? " is-forget" : ""}`, "data-note": String(it.id || "") },
    h("p", { class: "rc-title", text: String(it.text || "") }),
    meta ? h("p", { class: "rc-meta", text: meta }) : null,
  );
}

/** « Ce que Bird retient » (lookup) or « Oublier ? » (forget, with its confirmation). */
export function renderNotes(w, turn) {
  if (!w || !Array.isArray(w.items)) return null;
  const items = w.items.filter((x) => x && typeof x === "object").slice(0, 20);
  const forget = w.mode === "forget";
  const done = turn?.ui?.forgot; // "yes" | "no" | "failed"
  const card = h("section", { class: "card rc-card", "data-widget": "memory_notes", "data-mode": forget ? "forget" : "lookup" });
  const settings = () => document.dispatchEvent(new CustomEvent("bird:settings", { detail: "settings-memory" }));
  const parts = [
    h("div", { class: "rc-head" }, icon(forget ? "trash" : "spark"), h("h4", { class: "rc-h", text: t(forget ? "pz.mn.title.forget" : "pz.mn.title.lookup") })),
  ];
  if (!w.on) parts.push(h("p", { class: "rc-lead", text: t("pz.mn.off") }));
  else if (!items.length) parts.push(h("p", { class: "rc-lead", text: t("pz.mn.empty") }));
  else parts.push(h("ul", { class: "rc-list" }, items.map((it) => noteRow(it, forget && !done))));
  if (forget && items.length && w.on) {
    if (done === "yes") parts.push(h("p", { class: "rc-done", role: "status", text: t("pz.mn.forgotten") }));
    else if (done === "no") parts.push(h("p", { class: "rc-done", role: "status", text: t("pz.mn.kept") }));
    else
      parts.push(
        h(
          "div",
          { class: "rc-acts" },
          button("btn-outline btn-small", "trash", items.length === 1 ? t("pz.mn.forget") : t("pz.mn.forget.n", { n: items.length }), async (e) => {
            e.currentTarget.disabled = true;
            const ws = await import("./workspace.js");
            const oks = await Promise.all(items.map((it) => ws.forgetNote(String(it.id || ""))));
            turn.ui = { ...(turn.ui || {}), forgot: oks.every(Boolean) ? "yes" : "failed" };
            card.replaceWith(renderNotes(w, turn));
            document.dispatchEvent(new CustomEvent("bird:redraw", { detail: turn }));
          }, { "data-act": "mn-forget" }),
          button("btn-quiet btn-small", "", t("pz.cancel"), () => {
            turn.ui = { ...(turn.ui || {}), forgot: "no" };
            card.replaceWith(renderNotes(w, turn));
            document.dispatchEvent(new CustomEvent("bird:redraw", { detail: turn }));
          }, { "data-act": "mn-cancel" }),
        ),
      );
    if (done === "failed") parts.push(h("p", { class: "rc-done", role: "alert", text: t("pz.mn.failed") }));
  }
  parts.push(h("div", { class: "rc-foot" }, h("p", { class: "card-source rc-source", text: t("pz.mn.source") }), button("btn-quiet btn-small", "", t("pz.mn.settings"), settings)));
  card.replaceChildren(...parts);
  return card;
}

/** The cards as plain text (copy, export): what they show, nothing more. */
export function recallText(w) {
  if (w?.type === "recall") return (w.hits || []).map((x) => `${x.title || ""} (${dayOf(x.date)}) : ${x.snippet || ""}`).join("\n");
  if (w?.type === "memory_notes") return (w.items || []).map((x) => `- ${x.text}`).join("\n");
  return "";
}

export const RECALL_RENDER = { recall: renderRecall, memory_notes: renderNotes };
