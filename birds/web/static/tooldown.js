// « Service unavailable » card under an answer: a data tool's provider timed out, refused (429), broke (5xx) or sent
// garbage, and no card of that tool came back (birds/harness/toolerrors.py, birds/web/widgets.py unavailable_card).
// One calm sentence from the harness (never the model's text), and « Réessayer » sends the person's own words again.
// Built with h() only (text nodes); the look is the chat's calm notice (app.css .notice, .notice-calm).
import { button, h, icon, state } from "./core.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export const TOOLDOWN_STRINGS = {
  fr: { title: "Source momentanément indisponible", retry: "Réessayer", note: "Rien n'a été inventé à sa place." },
  en: { title: "Source temporarily unavailable", retry: "Try again", note: "Nothing was made up in its place." },
};
const tt = (k) => TOOLDOWN_STRINGS[lang()][k];

export function renderUnavailable(w) {
  if (!w || !w.summary) return null;
  const ask = String(w.ask || "").trim();
  return h(
    "div",
    { class: "notice notice-calm", role: "status", "data-widget": "unavailable", "data-code": String(w.code || "") },
    icon("info"),
    h(
      "div",
      { class: "notice-text" },
      h("strong", { text: tt("title") }),
      h("p", { text: `${String(w.summary)} ${tt("note")}` }),
    ),
    w.retry && ask
      ? h(
          "div",
          { class: "notice-actions" },
          button("btn-outline btn-small", "retry", tt("retry"), () =>
            document.dispatchEvent(new CustomEvent("bird:ask", { detail: ask })),
          ),
        )
      : null,
  );
}

/** Nothing of that kind around the town understood, and other towns bear the name: each one a ready ask, written by
 * the server in the conversation's language (« Pizzerias à Boulogne-sur-Mer »). */
export function renderPlaceAlts(w) {
  const alts = (w?.alternatives || []).filter((a) => a && a.ask);
  if (!alts.length) return null;
  return h(
    "div",
    { class: "notice notice-calm", role: "status", "data-widget": "place_alts" },
    icon("search"),
    h(
      "div",
      { class: "notice-text" },
      w.lead && h("strong", { text: String(w.lead) }),
      w.text && h("p", { text: String(w.text) }),
    ),
    h(
      "div",
      { class: "notice-actions" },
      alts.map((a) =>
        button("btn-outline btn-small", "search", String(a.name || a.ask), () =>
          document.dispatchEvent(new CustomEvent("bird:ask", { detail: String(a.ask) })),
        ),
      ),
    ),
  );
}

/** The card as plain text (copy, export). */
export function unavailableText(w) {
  if (w?.type === "place_alts") return [w.text, w.lead, ...(w.alternatives || []).map((a) => a.name)].filter(Boolean).join(" ");
  return w?.summary ? String(w.summary) : "";
}

export const TOOLDOWN_RENDER = { unavailable: renderUnavailable, place_alts: renderPlaceAlts };
