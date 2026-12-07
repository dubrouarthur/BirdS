// « Bird dans mon entreprise »: the section of « À propos » that makes a decision-maker want a small model of their
// own (views.js renderAbout draws it after « Énergie »). Six benefits, three steps, three everyday cases to try in a
// fresh conversation, and one way on: the site's « Entraîner Bird sur vos tâches » page (no site: no link). Nothing
// to install from here: Bird local is by invitation, and a company's own Bird is set up with the Bird team.
// Strings: company-i18n.js (biz.* keys); rules: app.css « Bird dans mon entreprise ». Address: #a-propos-entreprise.
import { h, icon, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { COMPANY_STRINGS } from "./company-i18n.js";
import { sitePage } from "./account-data.js";

for (const [lang, strings] of Object.entries(COMPANY_STRINGS)) Object.assign(STRINGS[lang], strings);

export const COMPANY_ID = "about-company";
/** [strings key, icon of the app's own set]. */
export const BENEFITS = [
  ["data", "shield"],
  ["where", "find_places"],
  ["cost", "down"],
  ["sober", "leaf"],
  ["own", "edit"],
  ["trust", "check"],
];
export const STEPS = ["step1", "step2", "step3"];
export const CASES = [
  ["mail", "draft_email"],
  ["minutes", "minutes"],
  ["sheet", "make_sheet"],
];

/** The section. `onTry(prompt)` runs a case in a fresh conversation; `onFootprint()` opens « Empreinte ». */
export function companyBlock({ siteUrl, lang, onTry, onFootprint } = {}) {
  const href = sitePage(siteUrl, lang, "training");
  const benefit = ([key, ico]) =>
    h(
      "li",
      { class: "biz-item" },
      h("span", { class: "chip-icon" }, icon(ico)),
      h(
        "div",
        { class: "biz-text" },
        h("h4", { text: t(`biz.${key}`) }),
        h("p", { text: t(`biz.${key}.p`) }),
        key === "sober" &&
          onFootprint &&
          h("p", null, h("button", { class: "link", type: "button", "data-act": "biz-footprint", text: t("biz.sober.more"), onclick: () => onFootprint() })),
      ),
    );
  const step = (key, i) =>
    h(
      "li",
      { class: "biz-step" },
      h("span", { class: "biz-n", "aria-hidden": "true", text: String(i + 1) }),
      h("div", { class: "biz-text" }, h("h5", { text: t(`biz.${key}`) }), h("p", { text: t(`biz.${key}.p`) })),
    );
  const tryCase = ([key, ico]) =>
    h(
      "li",
      null,
      h(
        "button",
        { class: "chip", type: "button", "data-case": key, onclick: () => onTry?.(t(`biz.case.${key}.prompt`)) },
        h("span", { class: "chip-icon" }, icon(ico)),
        h(
          "span",
          { class: "chip-text" },
          h("span", { class: "chip-title", text: t(`biz.case.${key}`) }),
          h("span", { class: "chip-prompt", text: t(`biz.case.${key}.p`) }),
        ),
      ),
    );
  return h(
    "section",
    { class: "panel biz", id: COMPANY_ID, "aria-labelledby": "biz-title" },
    h(
      "header",
      { class: "biz-head" },
      h("p", { class: "eyebrow", text: t("biz.eyebrow") }),
      h("h3", { id: "biz-title", tabindex: "-1", text: t("biz.title") }),
      h("p", { class: "biz-headline", text: t("biz.headline") }),
      h("p", { class: "biz-lead", text: t("biz.lead") }),
    ),
    h("ul", { class: "biz-grid" }, BENEFITS.map(benefit)),
    h("h4", { class: "biz-sub", id: "biz-steps", text: t("biz.steps") }),
    h("ol", { class: "biz-steps", "aria-labelledby": "biz-steps" }, STEPS.map(step)),
    h("h4", { class: "biz-sub", id: "biz-cases", text: t("biz.cases") }),
    h("ul", { class: "biz-cases", "aria-labelledby": "biz-cases" }, CASES.map(tryCase)),
    h(
      "div",
      { class: "biz-cta" },
      href && h("a", { class: "btn btn-primary", href, target: "_blank", rel: "noopener", "data-act": "biz-cta", text: t("biz.cta") }),
      h("p", { class: "hint", text: t("biz.cta.note") }),
    ),
  );
}

/** The entry at the top of « À propos »: one press brings the section up. */
export function companyEntry(onclick) {
  return h(
    "button",
    { id: "about-company-go", class: "btn btn-quiet", type: "button", onclick },
    icon("find_company"),
    h("span", { class: "btn-label", text: t("biz.nav") }),
  );
}

/** Brings the section to the top of the page's own scroller (never the window) and gives its title the focus. */
export function showCompany(scroller) {
  const section = document.getElementById(COMPANY_ID);
  if (!section || !scroller) return false;
  scroller.scrollTop += section.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 12;
  section.querySelector("h3")?.focus({ preventScroll: true });
  return true;
}
