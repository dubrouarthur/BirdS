// « Fiche démarche » under an answer (find_demarche): the official Service-Public.gouv.fr fiche (DILA, Licence
// Ouverte 2.0) the model picked for an administrative need. Situations as tabs (the one the person named first),
// numbered sections, the cases inside them, the CERFA forms and online services as buttons, the delays the fiche
// writes, the competent body, and « Mis à jour le … · Source : Service-Public.gouv.fr (DILA) · Licence Ouverte ».
// Everything comes from the server's widget (the harness read it from the fiche's XML), never from model text;
// built with h() only (text nodes, no innerHTML with data). The fiche's own text stays French (lang="fr").
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const DEMARCHE_STRINGS = {
  fr: {
    title: "Vos droits et démarches",
    updated: "Mis à jour le {date}",
    situations: "Votre situation",
    steps: "Étapes et conditions",
    more: "Lire la suite",
    "more.n": "La suite sur la fiche complète.",
    forms: "Formulaires",
    cerfa: "Cerfa n° {num}",
    services: "En ligne",
    deadlines: "Délais écrits dans la fiche",
    "deadline.date": "si le délai court à partir d'aujourd'hui : {date}",
    body: "Organisme compétent",
    where: "Où s'adresser : {name}",
    partial: "Une partie de cette fiche dépend de vos réponses sur service-public.fr : ouvrez la fiche complète.",
    note: "Fiche officielle reprise telle quelle : Bird n'ajoute ni règle, ni montant, ni délai.",
    open: "Ouvrir la fiche complète",
    copy: "Copier la fiche",
    copied: "Fiche copiée",
    source: "Source",
    note_k: "À noter",
    "note.ANoter": "À noter",
    "note.ASavoir": "À savoir",
    "note.Rappel": "Rappel",
    attention: "Attention",
    essentials: "Présentation",
    "step.more": "Voir cette étape",
    "kind.Fiche pratique": "Fiche pratique",
    "kind.Question-réponse": "Question-réponse",
  },
  en: {
    title: "Your rights and procedures",
    updated: "Updated on {date}",
    situations: "Your situation",
    steps: "Steps and conditions",
    more: "Read more",
    "more.n": "Continued on the full fiche.",
    forms: "Forms",
    cerfa: "Cerfa no. {num}",
    services: "Online",
    deadlines: "Delays written in the fiche",
    "deadline.date": "if the delay starts today: {date}",
    body: "Competent body",
    where: "Where to go: {name}",
    partial: "Part of this fiche depends on your answers on service-public.fr: open the full fiche.",
    note: "The official fiche as published (in French): Bird adds no rule, amount or delay.",
    open: "Open the full fiche",
    copy: "Copy the fiche",
    copied: "Fiche copied",
    source: "Source",
    note_k: "Note",
    "note.ANoter": "Note",
    "note.ASavoir": "Good to know",
    "note.Rappel": "Reminder",
    attention: "Warning",
    essentials: "Overview",
    "step.more": "Show this step",
    "kind.Fiche pratique": "Fact sheet",
    "kind.Question-réponse": "Question and answer",
  },
};

const dt = (key, vars = {}) =>
  String(DEMARCHE_STRINGS[lang()][key] ?? DEMARCHE_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");

export function fmtDay(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
}

const SHOWN = 3; // paragraphs of a section shown before « Lire la suite »: an uncluttered card

/** The situation shown first: the one the model picked (w.selected), within range. */
export function selectedIndex(w) {
  const n = Array.isArray(w?.situations) ? w.situations.length : 0;
  const i = Number.isInteger(w?.selected) ? w.selected : 0;
  return i >= 0 && i < n ? i : 0;
}

/** « Cerfa n° 10071*16 » or the form's own title when it has no number. */
export function formLabel(c) {
  return c?.num ? dt("cerfa", { num: c.num }) : String(c?.title || "");
}

/** « Mis à jour le 1 janvier 2024 · Source : Service-Public.gouv.fr (DILA) · Licence Ouverte 2.0 ». */
export function sourceLine(w) {
  const sep = lang() === "en" ? ": " : " : ";
  return [
    w?.updated ? dt("updated", { date: fmtDay(w.updated) }) : "",
    `${dt("source")}${sep}${w?.source?.label || "Service-Public.gouv.fr (DILA)"}`,
    w?.license?.label || "",
  ]
    .filter(Boolean)
    .join(" · ");
}

const lineText = (ln) => String(ln?.x || "");

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function demarcheText(w, markdown = false) {
  if (!w || w.type !== "demarche") return "";
  const sep = lang() === "en" ? ": " : " : ";
  const s = (w.situations || [])[selectedIndex(w)] || { steps: [] };
  const out = [`${dt("title")} — ${w.title || ""}${s.title ? ` (${s.title})` : ""}`];
  if (w.intro) out.push(w.intro);
  (s.steps || []).forEach((st, i) => {
    out.push(`${i + 1}. ${st.title || dt("essentials")}`);
    for (const ln of st.lines || []) if (ln.t !== "svc" && ln.t !== "body") out.push(`   - ${lineText(ln)}`);
    for (const c of st.cases || []) out.push(`   - ${c.title}${sep}${(c.lines || []).map(lineText).join(" ")}`);
  });
  for (const c of w.cerfa || [])
    out.push(`${dt("forms")}${sep}${markdown && safeUrl(c.url || "") ? `[${formLabel(c)}](${c.url})` : formLabel(c)} — ${c.title || ""}`);
  for (const d of w.deadlines || []) out.push(`${dt("deadlines")}${sep}${d.text}`);
  if (w.body?.title) out.push(`${dt("body")}${sep}${w.body.title}`);
  const url = safeUrl(w.url || "");
  out.push(markdown && url ? `${sourceLine(w)} — [service-public.fr](${url})` : `${sourceLine(w)}${url ? ` — ${url}` : ""}`);
  return out.join("\n");
}

const ext = (href, label, cls = "widget-link") => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        { class: cls, href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer" },
        h("span", { text: label }),
        icon("mail", "ext"),
      )
    : h("span", { text: label });
};

/** One section's paragraphs as nodes: lists grouped, notes labelled, a service as a link. */
export function lineNodes(lines) {
  const out = [];
  let list = null;
  for (const ln of lines || []) {
    if (ln.t === "li") {
      if (!list) {
        list = h("ul", { class: "dm-list" });
        out.push(list);
      }
      list.append(h("li", { text: lineText(ln) }));
      continue;
    }
    list = null;
    if (ln.t === "h") out.push(h("p", { class: "dm-sub", text: lineText(ln) }));
    else if (ln.t === "note")
      out.push(
        h(
          "p",
          { class: `dm-note${ln.k === "Attention" ? " dm-note-warn" : ""}` },
          h("strong", { text: `${ln.k === "Attention" ? dt("attention") : DEMARCHE_STRINGS.fr[`note.${ln.k}`] ? dt(`note.${ln.k}`) : dt("note_k")} ` }),
          lineText(ln),
        ),
      );
    else if (ln.t === "svc") out.push(h("p", { class: "dm-svc" }, ext(ln.u, lineText(ln))));
    else if (ln.t === "body") out.push(h("p", { class: "dm-p", text: dt("where", { name: lineText(ln) }) }));
    else out.push(h("p", { class: "dm-p", text: lineText(ln) }));
  }
  return out;
}

const OPEN_STEPS = 2; // sections shown whole; the next ones by their titles (one click), an uncluttered card

const STOP = new Set(["vous", "etes", "avez", "votre", "vos", "pour", "dans", "avec", "sans", "une", "des", "cas", "your", "with"]);
const words = (s) =>
  String(s || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .split(/[^a-z0-9]+/)
    .filter((x) => x.length > 3 && !STOP.has(x));

/** The case opened first: the one whose title shares a word with the person's situation, else the first of one or
 * two cases (« Quelle est la durée… »: the answer is never behind a click), else none. */
export function openCase(cases, situation) {
  const n = Array.isArray(cases) ? cases.length : 0;
  if (!n) return -1;
  const want = new Set(words(situation));
  const hit = want.size ? cases.findIndex((c) => words(c?.title).some((x) => want.has(x))) : -1;
  if (hit >= 0) return hit;
  return n <= 2 ? 0 : -1;
}

/** How many of a section's lines show before « Lire la suite »: SHOWN, past a run of sub-headings, and never a
 * line ending on « : » without the list it announces. */
export function shownCount(lines) {
  const all = Array.isArray(lines) ? lines : [];
  let k = Math.min(SHOWN, all.length);
  while (k < all.length && all[k - 1].t === "h") k += 1;
  if (k > 0 && k < all.length && /:\s*$/.test(lineText(all[k - 1])) && all[k].t === "li")
    while (k < all.length && all[k].t === "li") k += 1;
  return k;
}

function stepNode(st, i, situation) {
  const lines = st.lines || [];
  const k = shownCount(lines);
  const head = lines.slice(0, k);
  const rest = lines.slice(k);
  const cases = st.cases || [];
  const open = openCase(cases, situation);
  const title = st.title || dt("essentials");
  const body = [
    ...lineNodes(head),
    cases.length > 0 &&
      h(
        "div",
        { class: "dm-cases" },
        cases.map((c, j) => h("details", { class: "dm-case", ...(j === open ? { open: true } : {}) }, h("summary", { text: c.title }), ...lineNodes(c.lines))),
      ),
    (rest.length > 0 || st.more) &&
      h(
        "details",
        { class: "dm-more" },
        h("summary", { text: dt("more") }),
        ...lineNodes(rest),
        st.more && h("p", { class: "dm-p muted", text: dt("more.n") }),
      ),
  ];
  const folded = i >= OPEN_STEPS;
  return h(
    "li",
    { class: `dm-step${folded ? " dm-step-folded" : ""}` },
    h("span", { class: "dm-num num", "aria-hidden": "true", text: String(i + 1) }),
    folded
      ? h(
          "details",
          { class: "dm-step-body dm-fold", lang: "fr" },
          h("summary", { class: "dm-step-title", title: dt("step.more") }, h("span", { text: title })),
          ...body,
        )
      : h("div", { class: "dm-step-body", lang: "fr" }, h("h5", { class: "dm-step-title", text: title }), ...body),
  );
}

function panel(s, id, hidden) {
  const el = h(
    "div",
    { class: "dm-panel", role: "tabpanel", id, tabindex: "0" },
    h("ol", { class: "dm-steps" }, (s.steps || []).map((st, i) => stepNode(st, i, s.title))),
  );
  el.hidden = hidden; // the property, as the tabs then switch it
  return el;
}

export function renderDemarche(w) {
  if (!w || w.type !== "demarche" || !Array.isArray(w.situations) || !w.situations.length) return null;
  const uid = Math.random().toString(36).slice(2, 8);
  const id = `w-dm-${uid}`;
  const sel = selectedIndex(w);
  const sits = w.situations;
  const tabbed = sits.length > 1 && sits.every((s) => s.title);
  const panels = sits.map((s, i) => panel(s, `${id}-p${i}`, tabbed ? i !== sel : i !== 0));
  let bar = null;
  if (tabbed) {
    const tabs = sits.map((s, i) =>
      h("button", {
        class: "dm-tab",
        type: "button",
        role: "tab",
        id: `${id}-t${i}`,
        "aria-selected": i === sel ? "true" : "false",
        "aria-controls": `${id}-p${i}`,
        tabindex: i === sel ? "0" : "-1",
        lang: "fr",
        text: s.title,
      }),
    );
    panels.forEach((p, i) => p.setAttribute("aria-labelledby", `${id}-t${i}`));
    const show = (k) => {
      tabs.forEach((b, i) => {
        b.setAttribute("aria-selected", String(i === k));
        b.tabIndex = i === k ? 0 : -1;
        panels[i].hidden = i !== k;
      });
    };
    bar = h("div", { class: "dm-tabs", role: "tablist", "aria-label": dt("situations") }, tabs);
    tabs.forEach((b, i) => b.addEventListener("click", () => show(i)));
    bar.addEventListener("keydown", (e) => {
      const i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      const n = tabs.length;
      const k =
        e.key === "ArrowRight" ? (i + 1) % n : e.key === "ArrowLeft" ? (i - 1 + n) % n : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : -1;
      if (k < 0) return;
      e.preventDefault();
      tabs[k].focus();
      show(k);
    });
  }
  const cerfa = Array.isArray(w.cerfa) ? w.cerfa : [];
  const services = Array.isArray(w.services) ? w.services : [];
  const deadlines = Array.isArray(w.deadlines) ? w.deadlines : [];
  const kind = w.kind ? dt(`kind.${w.kind}`) : "";
  // the date of the fiche is said once, in the footer with the source and the licence
  const meta = [DEMARCHE_STRINGS.fr[`kind.${w.kind}`] ? kind : w.kind, w.audience].filter(Boolean).join(" · ");
  return h(
    "section",
    { class: "widget widget-demarche od-card", "aria-labelledby": id, "data-widget": "demarche", "data-fiche": w.id || "" },
    h("h3", { class: "eyebrow widget-title", text: dt("title") }),
    h(
      "div",
      { class: "dm-head" },
      h("h4", { class: "dm-title", id, lang: "fr", text: w.title || "" }),
      meta && h("p", { class: "dm-meta muted num", text: meta }),
    ),
    w.intro && h("p", { class: "dm-intro", lang: "fr", text: w.intro }),
    bar,
    h("h5", { class: "dm-label muted", text: dt("steps") }),
    ...panels,
    cerfa.length > 0 &&
      h(
        "div",
        { class: "dm-block" },
        h("h5", { class: "dm-label muted", text: dt("forms") }),
        h(
          "ul",
          { class: "dm-forms" },
          cerfa.map((c) =>
            h(
              "li",
              { class: "dm-form" },
              ext(c.url, formLabel(c), "btn btn-outline btn-small dm-cerfa"),
              h("span", { class: "dm-form-title muted", lang: "fr", text: c.title || "" }),
            ),
          ),
        ),
      ),
    services.length > 0 &&
      h(
        "div",
        { class: "dm-block" },
        h("h5", { class: "dm-label muted", text: dt("services") }),
        h(
          "ul",
          { class: "dm-forms" },
          services.map((s) =>
            h("li", { class: "dm-form" }, ext(s.url, s.title || "", "widget-link dm-service"), s.source && h("span", { class: "dm-form-title muted", lang: "fr", text: s.source })),
          ),
        ),
      ),
    deadlines.length > 0 &&
      h(
        "div",
        { class: "dm-block" },
        h("h5", { class: "dm-label muted", text: dt("deadlines") }),
        h(
          "ul",
          { class: "dm-deadlines" },
          deadlines.map((d) =>
            h(
              "li",
              { class: "dm-deadline" },
              h("span", { class: "dm-deadline-icon", "aria-hidden": "true" }, icon("calendar")),
              h(
                "span",
                {},
                h("span", { class: "dm-deadline-text", lang: "fr", text: d.text }),
                d.date && h("span", { class: "dm-deadline-date muted num", text: dt("deadline.date", { date: fmtDay(d.date) }) }),
              ),
            ),
          ),
        ),
      ),
    w.body?.title &&
      h(
        "dl",
        { class: "kv dm-facts" },
        h("div", {}, h("dt", { text: dt("body") }), h("dd", { lang: "fr" }, w.body.url ? ext(w.body.url, w.body.title) : w.body.title, w.body.detail ? ` — ${w.body.detail}` : "")),
      ),
    w.partial && h("p", { class: "widget-note dm-partial", text: dt("partial") }),
    h("p", { class: "widget-note", text: dt("note") }),
    h(
      "p",
      { class: "place-actions dm-actions" },
      safeUrl(w.url || "") && ext(w.url, dt("open"), "btn btn-small dm-open"),
      button("btn-outline btn-small", "copy", dt("copy"), () => copyText(demarcheText(w), dt("copied"))),
    ),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: [w.updated ? dt("updated", { date: fmtDay(w.updated) }) : ""].filter(Boolean).join("") }),
      w.updated && " · ",
      h("span", { text: `${dt("source")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url || w.url, w.source?.label || "Service-Public.gouv.fr (DILA)"),
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
    ),
  );
}

export const DEMARCHE_RENDER = { demarche: renderDemarche };
