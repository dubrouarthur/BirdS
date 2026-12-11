// « Fiche recette » under an answer (find_recipe): the recipe a web page publishes as schema.org/Recipe, read by the
// harness (birds/harness/recipes.py). Title, publisher and link, times, a servings control that rescales the leading
// quantity of each ingredient line in the browser, checkable ingredients, numbered steps, « Copier les ingrédients ».
// Everything comes from the server's widget (the tool's result), never from model text; built with h() only (text
// nodes, no innerHTML with data). The recipe's own text stays in its language (lang attribute) and belongs to its
// publisher: the card names it, links to the page and says so.
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export const RECIPE_STRINGS = {
  fr: {
    title: "Recette",
    from: "Recette de {site}",
    written: "Recette rédigée par Bird",
    "written.note":
      "Aucune page ouverte ne publiait cette recette : Bird l'a rédigée lui-même, sans page source. Ajustez les cuissons à votre four.",
    by: "par {author}",
    prep: "Préparation",
    cook: "Cuisson",
    total: "En tout",
    rating: "Note",
    "rating.value": "{value}/{best}",
    "rating.count": "{count} avis",
    servings: "Nombre de personnes",
    for: "Pour",
    people: "personnes",
    person: "personne",
    less: "Moins",
    more: "Plus",
    "less.n": "Une personne de moins",
    "more.n": "Une personne de plus",
    said: "Quantités pour {n} {unit}",
    scaled:
      "Quantités recalculées par Bird pour {n} {unit}, à partir de la recette écrite pour {base}. Les étapes et les temps restent ceux de la recette.",
    reset: "Revenir à {base}",
    ingredients: "Ingrédients",
    steps: "Étapes",
    "steps.more": "La suite des étapes est sur la page de la recette.",
    nutrition: "Valeurs nutritionnelles indiquées par la page",
    "nutrition.serving": "pour {serving}",
    "n.calories": "Énergie",
    "n.protein": "Protéines",
    "n.carbs": "Glucides",
    "n.fat": "Lipides",
    "n.fiber": "Fibres",
    "n.sugar": "Sucres",
    "n.sodium": "Sodium",
    copy: "Copier les ingrédients",
    copied: "Ingrédients copiés",
    open: "Ouvrir la page de la recette",
    source: "Source",
    rights: "Le texte de la recette appartient à son éditeur.",
    "rights.photo": "Texte et photo appartiennent à leur éditeur.",
    photo: "Photo du plat : {title}",
  },
  en: {
    title: "Recipe",
    from: "Recipe from {site}",
    written: "Recipe written by Bird",
    "written.note":
      "No page opened published this recipe: Bird wrote it itself, with no source page. Adjust the cooking to your oven.",
    by: "by {author}",
    prep: "Prep",
    cook: "Cooking",
    total: "In all",
    rating: "Rating",
    "rating.value": "{value}/{best}",
    "rating.count": "{count} reviews",
    servings: "Number of people",
    for: "For",
    people: "people",
    person: "person",
    less: "Fewer",
    more: "More",
    "less.n": "One person fewer",
    "more.n": "One more person",
    said: "Quantities for {n} {unit}",
    scaled:
      "Quantities rescaled by Bird for {n} {unit}, from the recipe written for {base}. The steps and the times stay the recipe's own.",
    reset: "Back to {base}",
    ingredients: "Ingredients",
    steps: "Steps",
    "steps.more": "The remaining steps are on the recipe's page.",
    nutrition: "Nutrition facts given by the page",
    "nutrition.serving": "per {serving}",
    "n.calories": "Energy",
    "n.protein": "Protein",
    "n.carbs": "Carbohydrates",
    "n.fat": "Fat",
    "n.fiber": "Fibre",
    "n.sugar": "Sugars",
    "n.sodium": "Sodium",
    copy: "Copy the ingredients",
    copied: "Ingredients copied",
    open: "Open the recipe page",
    source: "Source",
    rights: "The recipe's text belongs to its publisher.",
    "rights.photo": "Text and photo belong to their publisher.",
    photo: "Photo of the dish: {title}",
  },
};

const rt = (key, vars = {}) =>
  String(RECIPE_STRINGS[lang()][key] ?? RECIPE_STRINGS.fr[key] ?? key).replace(
    /\{(\w+)\}/g,
    (_, k) => vars[k] ?? "",
  );

// ------------------------------------------------------------------ durations

/** « 45 min », « 1 h 30 », « 2 h », « 1 j 2 h » / "1 h 30 min", "1 d 2 h" (minutes from the page's ISO-8601 time). */
export function fmtDuration(mins, lg = lang()) {
  const m = Math.round(Number(mins));
  if (!Number.isFinite(m) || m <= 0) return "";
  const d = Math.floor(m / 1440);
  const hh = Math.floor((m % 1440) / 60);
  const mm = m % 60;
  if (d)
    return [`${d} ${lg === "en" ? "d" : "j"}`, hh ? `${hh} h` : ""]
      .filter(Boolean)
      .join(" ");
  if (hh && mm)
    return `${hh} h ${String(mm).padStart(2, "0")}${lg === "en" ? " min" : ""}`;
  return hh ? `${hh} h` : `${mm} min`;
}

// ------------------------------------------------------------------ quantities

const VULGAR = {
  "½": 1 / 2, "⅓": 1 / 3, "⅔": 2 / 3, "¼": 1 / 4, "¾": 3 / 4, "⅕": 1 / 5, "⅖": 2 / 5, "⅗": 3 / 5, "⅘": 4 / 5,
  "⅙": 1 / 6, "⅚": 5 / 6, "⅛": 1 / 8, "⅜": 3 / 8, "⅝": 5 / 8, "⅞": 7 / 8,
}; // prettier-ignore
const V = "½⅓⅔¼¾⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞";
// one number as recipes write it: « 1 1/2 », « 1½ », « 1/2 », « ½ », « 1 500 », « 1,5 », « 1.5 », « 250 »
const NUM = `(?:\\d{1,4}\\s+\\d{1,3}\\s*/\\s*\\d{1,3}|\\d{1,4}\\s*[${V}]|\\d{1,3}\\s*/\\s*\\d{1,3}|[${V}]|\\d{1,3}(?:[\\u00a0\\u202f ]\\d{3})+(?![\\d/,.])|\\d{1,6}(?:[.,]\\d{1,3})?)`;
const LEAD = new RegExp(
  `^(\\s*(?:(?:environ|env\\.|about|approx\\.|around)\\s+|[~≈]\\s*)?)(${NUM})(?:(\\s*(?:-|–|—|à|to|ou|or)\\s*)(${NUM}))?`,
  "i",
);

/** One number token → {value, style} or null. style: "slash" | "vulgar" | "comma" | "dot" | "group" | "int". */
export function parseNumber(token) {
  const s = String(token || "").trim();
  let m = s.match(/^(\d+)\s+(\d+)\s*\/\s*(\d+)$/);
  if (m)
    return Number(m[3])
      ? { value: Number(m[1]) + Number(m[2]) / Number(m[3]), style: "slash" }
      : null;
  m = s.match(new RegExp(`^(\\d+)\\s*([${V}])$`));
  if (m) return { value: Number(m[1]) + VULGAR[m[2]], style: "vulgar" };
  m = s.match(/^(\d+)\s*\/\s*(\d+)$/);
  if (m)
    return Number(m[2])
      ? { value: Number(m[1]) / Number(m[2]), style: "slash" }
      : null;
  if (VULGAR[s]) return { value: VULGAR[s], style: "vulgar" };
  if (/^\d{1,3}(?:[   ]\d{3})+$/.test(s))
    return { value: Number(s.replace(/[   ]/g, "")), style: "group" };
  m = s.match(/^(\d+)([.,])(\d+)$/);
  if (m)
    return {
      value: Number(`${m[1]}.${m[3]}`),
      style: m[2] === "," ? "comma" : "dot",
    };
  return /^\d+$/.test(s) ? { value: Number(s), style: "int" } : null;
}

/**
 * The leading quantity of an ingredient line: « 250 g de farine », « 1/2 l de lait », « ½ c. à café », « 2 à 3
 * pommes », « 1,5 kg », « 1 1/2 cups ». Returns {pre, a, sep, b, rest} or null when the line starts with no quantity
 * (« sel, poivre ») or with a number that is no quantity (« 100 % cacao », « 0 »): such a line is never scaled.
 */
export function parseQuantity(line) {
  const text = String(line ?? "");
  const m = text.match(LEAD);
  if (!m) return null;
  const a = parseNumber(m[2]);
  const b = m[4] ? parseNumber(m[4]) : null;
  if (
    !a ||
    !(a.value > 0) ||
    a.value > 100000 ||
    (m[4] && (!b || !(b.value > 0)))
  )
    return null;
  const rest = text.slice(m[0].length);
  if (/^\s*(?:%|‰|°|e\b|er\b|ère\b|st\b|nd\b|rd\b|th\b|\/)/i.test(rest))
    return null; // a rate, a degree, an ordinal
  if (/^\d/.test(rest)) return null; // a longer number we did not read whole: leave the line alone
  return { pre: m[1], a, sep: m[3] || "", b, rest };
}

const FRACTIONS = [[1 / 8, "1/8", "⅛"], [1 / 4, "1/4", "¼"], [1 / 3, "1/3", "⅓"], [3 / 8, "3/8", "⅜"], [1 / 2, "1/2", "½"],
  [5 / 8, "5/8", "⅝"], [2 / 3, "2/3", "⅔"], [3 / 4, "3/4", "¾"], [7 / 8, "7/8", "⅞"]]; // prettier-ignore

/** A scaled value written the way the line wrote its own: a fraction stays a fraction when it falls on one. */
export function formatNumber(value, style = "int", lg = lang()) {
  if (!Number.isFinite(value) || value <= 0) return "";
  if (style === "slash" || style === "vulgar") {
    const whole = Math.floor(value + 1e-6);
    const part = value - whole;
    if (part < 0.012) return String(whole);
    if (part > 0.988) return String(whole + 1);
    const f = FRACTIONS.find(([x]) => Math.abs(x - part) < 0.012);
    if (f) {
      const glyph = style === "vulgar" ? f[2] : f[1];
      return whole ? `${whole} ${glyph}` : glyph;
    }
  }
  const rounded =
    value >= 100
      ? Math.round(value)
      : value >= 10
        ? Math.round(value * 10) / 10
        : Math.round(value * 100) / 100;
  const comma = style === "comma" || (style !== "dot" && lg !== "en");
  let s = String(rounded || Math.round(value * 1000) / 1000);
  if (style === "group" && rounded >= 1000)
    s = String(rounded).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return comma ? s.replace(".", ",") : s;
}

/** The ingredient line for `factor` times the recipe: only its leading quantity changes; an unreadable line stays. */
export function scaleLine(line, factor, lg = lang()) {
  const text = String(line ?? "");
  if (!Number.isFinite(factor) || factor <= 0 || Math.abs(factor - 1) < 1e-9)
    return text;
  const q = parseQuantity(text);
  if (!q) return text;
  const a = formatNumber(q.a.value * factor, q.a.style, lg);
  const b = q.b ? formatNumber(q.b.value * factor, q.b.style, lg) : "";
  if (!a || (q.b && !b)) return text;
  return `${q.pre}${a}${q.b ? q.sep + b : ""}${q.rest}`;
}

export const MAX_SERVINGS = 100;

/** The recipe's own number of servings (the base of the control), or 0 when the page gives none. */
export function baseServings(w) {
  const n = Number(w?.yield?.n);
  return Number.isInteger(n) && n >= 1 && n <= 500 ? n : 0;
}

/** The servings the card opens on: the number asked (w.servings) when the recipe has a base, else its own. */
export function startServings(w) {
  const base = baseServings(w);
  const n = Number(w?.servings);
  return base && Number.isInteger(n) && n >= 1 && n <= MAX_SERVINGS ? n : base;
}

const PEOPLE =
  /^(?:personnes?|pers\.?|convives?|people|persons?|servings?|portions?|parts?)?$/i;

/** « personnes » / "people" for a bare number or a people word; the publisher's own unit otherwise (« cookies »). */
export function unitLabel(w, n) {
  const unit = String(w?.yield?.unit || "").trim();
  if (!PEOPLE.test(unit)) return unit;
  return n === 1 ? rt("person") : rt("people");
}

/** Every ingredient line for `n` servings. */
export function scaledIngredients(w, n) {
  const base = baseServings(w);
  const list = Array.isArray(w?.ingredients) ? w.ingredients.map(String) : [];
  if (!base || !n || n === base) return list;
  return list.map((x) =>
    scaleLine(
      x,
      n / base,
      w.lang === "en" || w.lang === "fr" ? w.lang : lang(),
    ),
  );
}

const flatSteps = (w) =>
  (Array.isArray(w?.sections) ? w.sections : []).flatMap((s) =>
    Array.isArray(s?.steps) ? s.steps : [],
  );

/** « Préparation 10 min · Cuisson 20 min · En tout 1 h 30 ». */
export function timesLine(w) {
  const t = w?.times || {};
  return ["prep", "cook", "total"]
    .filter((k) => fmtDuration(t[k]))
    .map((k) => `${rt(k)} ${fmtDuration(t[k])}`)
    .join(" · ");
}

const fmtRating = (v) =>
  lang() === "en" ? String(v) : String(v).replace(".", ",");

/** « 4,7/5 · 312 avis » (the page's own aggregate rating), or "". */
export function ratingLine(w) {
  const r = w?.rating;
  if (!r || !(Number(r.value) > 0)) return "";
  const out = rt("rating.value", { value: fmtRating(r.value), best: r.best || 5 });
  const count = Number(r.count) > 0 ? new Intl.NumberFormat(lang() === "en" ? "en-GB" : "fr-FR").format(r.count) : "";
  return count ? `${out} · ${rt("rating.count", { count })}` : out;
}

/** The ingredient list as plain text (« Copier les ingrédients »): the title, the servings shown, one line each. */
export function ingredientsText(w, n = startServings(w)) {
  const head = n
    ? `${w.title || ""} — ${rt("for").toLowerCase()} ${n} ${unitLabel(w, n)}`
    : String(w.title || "");
  return [head, ...scaledIngredients(w, n).map((x) => `- ${x}`)].join("\n");
}

/** Plain-text summary (« copier la réponse », Markdown export). */
export function recipeText(w, markdown = false) {
  if (!w || w.type !== "recipe") return "";
  const sep = lang() === "en" ? ": " : " : ";
  const n = startServings(w);
  const site = w.site || w.host || "";
  const out = [`${rt("title")} — ${w.title || ""}`];
  const meta = [
    n ? `${rt("for")} ${n} ${unitLabel(w, n)}` : w.yield?.text || "",
    timesLine(w),
  ]
    .filter(Boolean)
    .join(" · ");
  if (meta) out.push(meta);
  out.push(`${rt("ingredients")}${sep}`.trimEnd());
  for (const x of scaledIngredients(w, n)) out.push(`- ${x}`);
  out.push(`${rt("steps")}${sep}`.trimEnd());
  flatSteps(w).forEach((s, i) => out.push(`${i + 1}. ${s}`));
  if (w.written) {
    out.push(`${rt("written")}. ${rt("written.note")}`);
    return out.join("\n");
  }
  const url = safeUrl(w.url || "");
  const from = rt("from", { site });
  out.push(
    `${rt("source")}${sep}${markdown && url ? `[${from}](${url})` : `${from}${url ? ` — ${url}` : ""}`}. ${rt("rights")}`,
  );
  return out.join("\n");
}

const ext = (href, label, cls = "widget-link") => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        {
          class: cls,
          href: url,
          target: "_blank",
          rel: "noopener noreferrer",
          referrerpolicy: "no-referrer",
        },
        h("span", { text: label }),
        icon("mail", "ext"),
      )
    : h("span", { text: label });
};

export function renderRecipe(w) {
  if (
    !w ||
    w.type !== "recipe" ||
    !Array.isArray(w.ingredients) ||
    !w.ingredients.length
  )
    return null;
  const uid = Math.random().toString(36).slice(2, 8);
  const id = `w-rc-${uid}`;
  const own = /^[a-z]{2}$/.test(String(w.lang || "")) ? w.lang : null; // the recipe's own language
  const site = String(w.site || w.host || "");
  const base = baseServings(w);
  let n = startServings(w);

  // ---- ingredients: a checkable list; only the text of each line changes with the servings (the ticks stay)
  const lines = w.ingredients.map((x, i) => {
    const text = h("span", { class: "rc-ing-text", lang: own });
    const box = h("input", {
      type: "checkbox",
      class: "rc-check",
      id: `${id}-i${i}`,
    });
    return {
      text,
      node: h(
        "li",
        { class: "rc-ing" },
        h("label", { class: "rc-ing-label", for: `${id}-i${i}` }, box, text),
      ),
    };
  });
  const count = h("output", {
    class: "rc-count num",
    id: `${id}-n`,
    "aria-live": "polite",
  });
  const note = h("p", { class: "widget-note rc-scaled muted" });
  const reset = base
    ? button("btn-outline btn-small rc-reset", null, "", () => set(base))
    : null;
  const less = base
    ? button("btn-outline btn-icon rc-step rc-less", null, rt("less.n"), () =>
        set(n - 1),
      )
    : null;
  const more = base
    ? button("btn-outline btn-icon rc-step rc-more", null, rt("more.n"), () =>
        set(n + 1),
      )
    : null;
  if (less)
    less.append(
      h("span", { class: "rc-sign", "aria-hidden": "true", text: "−" }),
    );
  if (more)
    more.append(
      h("span", { class: "rc-sign", "aria-hidden": "true", text: "+" }),
    );

  let card = null;
  function paint() {
    if (card) card.setAttribute("data-servings", String(n || ""));
    const shown = scaledIngredients(w, n);
    lines.forEach((ln, i) => {
      ln.text.textContent = shown[i] ?? "";
    });
    if (!base) return;
    count.textContent = `${n} ${unitLabel(w, n)}`;
    less.disabled = n <= 1;
    more.disabled = n >= MAX_SERVINGS;
    const scaled = n !== base;
    note.hidden = !scaled;
    reset.hidden = !scaled;
    const baseText = `${base} ${unitLabel(w, base)}`;
    note.textContent = scaled
      ? rt("scaled", { n, unit: unitLabel(w, n), base: baseText })
      : "";
    const label = reset.querySelector(".btn-label");
    if (label) label.textContent = rt("reset", { base: baseText });
  }
  function set(next) {
    n = Math.min(MAX_SERVINGS, Math.max(1, Math.round(next)));
    paint();
  }

  // ---- steps: numbered across the recipe's sections
  let k = 0;
  const sections = (Array.isArray(w.sections) ? w.sections : []).map((sec) =>
    h(
      "div",
      { class: "rc-section" },
      sec.title &&
        h("h6", { class: "rc-section-title", lang: own, text: sec.title }),
      h(
        "ol",
        { class: "rc-steps", start: String(k + 1) },
        (sec.steps || []).map((s) => {
          k += 1;
          return h(
            "li",
            { class: "rc-step-row" },
            h("span", {
              class: "rc-num num",
              "aria-hidden": "true",
              text: String(k),
            }),
            h("p", { class: "rc-step-text", lang: own, text: s }),
          );
        }),
      ),
    ),
  );

  const times = ["prep", "cook", "total"].filter((key) =>
    fmtDuration(w.times?.[key]),
  );
  const rating = ratingLine(w);
  const nutri =
    w.nutrition && typeof w.nutrition === "object" ? w.nutrition : null;
  const nutriKeys = nutri
    ? [
        "calories",
        "protein",
        "carbs",
        "fat",
        "fiber",
        "sugar",
        "sodium",
      ].filter((key) => nutri[key])
    : [];
  const img =
    typeof w.image === "string" && w.image.startsWith("/api/img?")
      ? w.image
      : ""; // only this server's signed proxy
  const picture = img
    ? h("img", {
        class: "rc-img",
        src: img,
        alt: rt("photo", { title: w.title || "" }),
        loading: "lazy",
        decoding: "async",
      })
    : null;
  const figure = picture ? h("div", { class: "rc-figure" }, picture) : null;
  if (picture) picture.addEventListener("error", () => figure.remove()); // an expired or refused picture: no broken frame

  const el = h(
    "section",
    {
      class: "widget widget-recipe od-card",
      "aria-labelledby": id,
      "data-widget": "recipe",
      "data-servings": String(n || ""),
    },
    h("h3", { class: "eyebrow widget-title", text: rt("title") }),
    h(
      "div",
      { class: `rc-top${figure ? " rc-pictured" : ""}` },
      h(
        "div",
        { class: "rc-top-text" },
        h("h4", { class: "rc-name", id, lang: own, text: w.title || "" }),
        h(
          "p",
          { class: "rc-from muted" },
          w.written
            ? h("span", { class: "rc-site", text: rt("written") })
            : ext(w.url, rt("from", { site }), "widget-link rc-site"),
          !w.written && w.author ? ` · ${rt("by", { author: w.author })}` : "",
        ),
        w.description &&
          h("p", { class: "rc-desc", lang: own, text: w.description }),
        (times.length > 0 || rating) &&
          h(
            "dl",
            { class: "rc-facts" },
            times.map((key) =>
              h(
                "div",
                { class: "rc-fact" },
                h("dt", { class: "muted", text: rt(key) }),
                h("dd", { class: "num", text: fmtDuration(w.times[key]) }),
              ),
            ),
            rating &&
              h("div", { class: "rc-fact rc-rating" }, h("dt", { class: "muted", text: rt("rating") }), h("dd", { class: "num", text: rating })),
          ),
      ),
      figure,
    ),
    h(
      "div",
      { class: "rc-block" },
      h(
        "div",
        { class: "rc-ing-head" },
        h("h5", { class: "rc-label", text: rt("ingredients") }),
        base
          ? h(
              "div",
              {
                class: "rc-servings",
                role: "group",
                "aria-label": rt("servings"),
              },
              h("span", { class: "rc-for muted", text: rt("for") }),
              less,
              count,
              more,
            )
          : w.yield?.text &&
              h("p", {
                class: "rc-yield muted",
                lang: own,
                text: w.yield.text,
              }),
      ),
      h(
        "ul",
        { class: "rc-ings" },
        lines.map((ln) => ln.node),
      ),
      base > 0 && note,
      base > 0 && reset,
    ),
    h(
      "div",
      { class: "rc-block" },
      h("h5", { class: "rc-label", text: rt("steps") }),
      ...sections,
      w.more && h("p", { class: "widget-note muted", text: rt("steps.more") }),
    ),
    nutriKeys.length > 0 &&
      h(
        "div",
        { class: "rc-block rc-nutri" },
        h("h5", {
          class: "rc-label",
          text: nutri.serving
            ? `${rt("nutrition")} (${rt("nutrition.serving", { serving: nutri.serving })})`
            : rt("nutrition"),
        }),
        h(
          "dl",
          { class: "rc-facts rc-nutri-list" },
          nutriKeys.map((key) =>
            h(
              "div",
              { class: "rc-fact" },
              h("dt", { class: "muted", text: rt(`n.${key}`) }),
              h("dd", { class: "num", text: String(nutri[key]) }),
            ),
          ),
        ),
      ),
    h(
      "p",
      { class: "place-actions rc-actions" },
      button("btn-outline btn-small rc-copy", "copy", rt("copy"), () =>
        copyText(ingredientsText(w, n), rt("copied")),
      ),
      safeUrl(w.url || "") &&
        ext(w.url, rt("open"), "btn btn-outline btn-small rc-open"),
    ),
    w.written
      ? h(
          "footer",
          { class: "widget-source od-source rc-written" },
          h("span", { class: "rc-rights", text: rt("written.note") }),
        )
      : h(
          "footer",
          { class: "widget-source od-source" },
          h("span", {
            text: `${rt("source")}${lang() === "en" ? ":" : " :"} `,
          }),
          ext(
            w.source?.url || w.url,
            rt("from", { site: w.source?.label || site }),
          ),
          " · ",
          h("span", {
            class: "rc-rights",
            text: rt(img ? "rights.photo" : "rights"),
          }),
        ),
  );
  card = el;
  paint();
  return el;
}

export const RECIPE_RENDER = { recipe: renderRecipe };
