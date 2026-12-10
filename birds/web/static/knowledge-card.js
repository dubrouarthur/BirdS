// The « Dans vos documents » card under an answer (search_knowledge, birds/harness/tools/knowledge.py): the passages
// the search kept, exactly as the documents say them, each with its number [n] (the same as the answer's citation),
// its document and its page; « Ouvrir » opens the viewer at that passage (the « bird:kb-open » event, knowledge.js).
// Built from the tool's result only (never the model's text), with h() and text nodes.
import { button, h, icon, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { KB_STRINGS } from "./knowledge-i18n.js";

for (const [lang, strings] of Object.entries(KB_STRINGS)) Object.assign(STRINGS[lang], strings);

const plural = (n, one, many) => (Number(n) === 1 ? t(one) : t(many, { n: Number(n) || 0 }));

export function openPassage(detail) {
  document.dispatchEvent(new CustomEvent("bird:kb-open", { detail }));
}

function hitRow(hit) {
  const doc = String(hit.doc_name || "");
  const label = String(hit.label || "");
  const text = String(hit.text || "").replace(/\s+/g, " ").trim();
  return h(
    "li",
    { class: "kb-hit", "data-n": String(hit.n || "") },
    h("span", { class: "kb-hit-n num", "aria-hidden": "true", text: String(hit.n || "") }),
    h(
      "div",
      { class: "kb-hit-body" },
      h("p", { class: "kb-hit-where" }, h("span", { class: "kb-hit-doc", text: doc }), h("span", { class: "kb-hit-label", text: label })),
      h("p", { class: "kb-hit-text", text: text.length > 320 ? `${text.slice(0, 317)}…` : text }),
    ),
    button("btn-outline btn-small kb-hit-open", "", t("kb.card.open"), () => openPassage({ base: hit.base, doc: hit.doc, passage: hit.id }), {
      "aria-label": t("kb.card.open.aria", { doc, label }),
      "data-act": "kb-open",
    }),
  );
}

export function renderKnowledge(w) {
  if (!w || !Array.isArray(w.hits)) return null;
  const hits = w.hits.filter((x) => x && typeof x === "object").slice(0, 8);
  const q = String(w.query || "").slice(0, 120);
  const s = w.searched || {};
  const bases = (Array.isArray(s.bases) ? s.bases : []).map((b) => `« ${String(b).slice(0, 60)} »`).join(", ");
  const lead = hits.length ? (hits.length === 1 ? t("kb.card.lead.one", { q }) : t("kb.card.lead", { n: hits.length, q })) : t("kb.card.none", { q });
  return h(
    "section",
    { class: "card kb-card", "data-widget": "knowledge", "aria-label": t("kb.card.title") },
    h("div", { class: "kb-card-head" }, icon("read_file"), h("h4", { class: "kb-card-h", text: t("kb.card.title") })),
    h("p", { class: "kb-card-lead", text: lead }),
    hits.length ? h("ol", { class: "kb-hits" }, hits.map(hitRow)) : null,
    h(
      "p",
      { class: "kb-card-scan" },
      t("kb.card.searched", { bases, docs: plural(s.docs, "kb.docs.one", "kb.docs"), passages: plural(s.passages, "kb.passages.one", "kb.passages") }),
    ),
    h("p", { class: "card-source kb-card-source", text: t("kb.card.source") }),
  );
}

/** The card as plain text (copy, export): the passages and where they come from. */
export function knowledgeText(w) {
  return (w?.hits || []).map((x) => `[${x.n}] ${x.doc_name} — ${x.label} : ${String(x.text || "").replace(/\s+/g, " ").slice(0, 400)}`).join("\n");
}

export const KNOWLEDGE_RENDER = { knowledge: renderKnowledge };
export const kbLang = () => (state.prefs.lang === "en" ? "en" : "fr");
