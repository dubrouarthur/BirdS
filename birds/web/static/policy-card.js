// The card of a request declined under the usage policy (birds/web/policy_turn.py): written by the harness, never by
// the model, drawn only from the server's fields, checked again here. « L'équipe Bird a été prévenue » only when the
// server confirmed the record (`reported` true); a grave category adds the no-exception line, the child-safety one the
// help line. Pure: the page passes h(), icon(), t() and its terms page, so node --test draws it.
import { usageHash } from "./account-data.js";

export const CATEGORIES = ["attack", "child_exploitation", "severe_weapons"];
const GRAVE = ["child_exploitation", "severe_weapons"];

/** {category, severity, reported} from an answer's `policy`, or null (never drawn). */
export function cleanPolicy(p) {
  if (!p || typeof p !== "object" || !CATEGORIES.includes(p.category)) return null;
  return { category: p.category, severity: GRAVE.includes(p.category) ? "grave" : "notice", reported: p.reported === true };
}

/** The usage section of the terms page (site/conditions.html #usage, site/en/terms.html #use), same origin only. */
export function usageAnchor(terms, lang) {
  if (typeof terms !== "string" || !terms.startsWith("/") || terms.startsWith("//")) return null;
  return terms + usageHash(lang);
}

export function policyCard(raw, { h, icon, t, terms = null, lang = "fr" }) {
  const p = cleanPolicy(raw);
  if (!p) return null;
  const grave = p.severity === "grave";
  const href = usageAnchor(terms, lang);
  return h(
    "div",
    { class: `notice notice-warn notice-policy${grave ? " is-grave" : ""}`, role: "status", "data-policy": p.category },
    icon("shield"),
    h(
      "div",
      { class: "notice-text" },
      h("strong", { text: t("policy.title") }),
      h("p", { text: t("policy.body") }),
      p.reported && h("p", { class: "policy-reported", text: t("policy.reported") }),
      grave && h("p", { class: "policy-severe", text: t("policy.severe") }),
      p.category === "child_exploitation" && h("p", { class: "policy-help", text: t("policy.help.minors") }),
      href && h("p", { class: "policy-link" }, h("a", { href, target: "_blank", rel: "noopener", text: t("policy.link") })),
    ),
  );
}
