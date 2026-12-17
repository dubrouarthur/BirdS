// « Génération d'image — endpoints » (birds/web/admin_images.py, docs/IMAGES.md): the owner's page /admin/images.
// The list of image endpoints, add / edit / disable / default / remove, and « Tester » (one small picture).
// The session is the console's cookie (HttpOnly); writes carry the X-Bird-Admin header. A key is never typed here:
// an entry names the environment variable that holds it. Every node is built with textContent (no HTML from data).

import { DEFAULT_MARGIN_BPS, formatMargin, IMAGE_PUBLIC_NAME, imageEndpointLabel, minimumImageDebit, storedImageLabel,
  unitEconomics } from "/admin/assets/cloud-margin.js";

const TEXT = {
  fr: {
    pill: "Administration", back: "← Console", other: "English", loading: "Chargement…",
    title: `${IMAGE_PUBLIC_NAME} · Services de génération`,
    intro: "Le service auquel Bird demande ses images. Un seul est utilisé à la fois : celui par défaut, s'il est activé et que sa clé est présente. La clé n'est jamais saisie ici : indiquez le nom de la variable d'environnement qui la contient.",
    "src.console": "Liste enregistrée depuis cette page", "src.env": "Liste fournie par l'environnement (BIRD_IMAGE_*)",
    "src.default": "Configuration par défaut", "src.off": "Génération d'image coupée (BIRD_IMAGE=0)",
    "local": "Sans base de données : la liste reste sur cette instance jusqu'à son redémarrage.",
    "unreachable": "La base de données n'a pas répondu : la liste affichée est la dernière connue.",
    add: "Ajouter un endpoint", reset: "Revenir à l'environnement", "reset.ask": "Oublier la liste enregistrée et revenir à la configuration de l'environnement ?",
    none: "Aucun endpoint. La génération d'image est indisponible dans le chat.",
    "tag.default": "Par défaut", "tag.active": "Utilisé par le chat", "tag.off": "Désactivé", "tag.key": "Clé présente", "tag.nokey": "Clé absente",
    kind: "Type", url: "Adresse de base", model: "Modèle", key: "Variable de la clé", provider: "Fournisseur", steps: "Étapes", license: "Licence",
    auto: "automatique", "steps.auto": "réglage du service",
    test: "Tester", testing: "Génération d'une petite image…", edit: "Modifier", disable: "Désactiver", enable: "Activer",
    makeDefault: "Choisir par défaut", remove: "Supprimer", "remove.ask": "Supprimer l'endpoint « {label} » ?",
    "test.ok": "Image reçue en {s} s · {w}×{h} · {kb} Ko · {provider}", "test.alt": "Image de test générée par IA",
    "form.add": "Nouvel endpoint", "form.edit": "Modifier « {label} »", id: "Identifiant", "id.hint": "minuscules, chiffres, tirets",
    label: "Nom affiché", "url.hint": "https uniquement ; laissé vide : le routeur Hugging Face",
    "model.hint": "Identifiant technique indiqué par le fournisseur", "model.change": "Changer l’identifiant du modèle",
    "key.hint": "HF_TOKEN ou un nom commençant par BIRD_IMAGE_",
    "provider.hint": "Inference Providers seulement ; vide : choisi automatiquement", "steps.hint": "0 : réglage du service",
    "license.hint": "affichée sous l'image, ex. Apache-2.0", enabled: "Activé", save: "Enregistrer", cancel: "Annuler",
    rates: "Tarifs par mégapixel", generation: "Création", retouching: "Retouche",
    supplier: "Coût fournisseur (€ HT)", credits: "Prix interne (crédits)",
    "rates.hint": "1 crédit vaut 1 € HT. Deux champs vides appliquent le tarif automatique de Bird quand il est disponible (40 % de marge). Vous pouvez fixer un autre prix.",
    "rates.auto": "Automatique si connu", "rates.suggestion": "Suggestion pour {target} % de marge · {n} crédits",
    "rates.margin": "Marge brute HT · {n}",
    "rates.reuse": "La configuration du fournisseur a changé. Conserver les anciens tarifs personnalisés pour cette nouvelle configuration ?",
    "rates.summary": "{cost} € HT · {price} crédits / MP",
    "e.bad_rates": "Renseignez le coût et le prix ensemble, entre 0,000001 et 100, avec 6 décimales au plus.",
    saved: "Enregistré.", "signed_out": "Connectez-vous d'abord à la console.", "signin": "Ouvrir la console", closed: "Console fermée.",
    "e.no_key": "La variable {key_env} n'est pas définie sur cette instance : ajoutez la clé dans l'environnement du serveur.",
    "e.auth": "Le service a refusé la clé (vérifiez la variable et ses droits).", "e.busy": "Le service est saturé ou limite le débit. Réessayez dans un instant.",
    "e.down": "Le service d'image est en panne ou en cours de démarrage.", "e.timeout": "Le service n'a pas répondu à temps.",
    "e.unreachable": "Le service est injoignable.", "e.bad_answer": "Réponse illisible : le type d'endpoint ne correspond sans doute pas.",
    "e.filtered": "Le filtre de sécurité du service a retenu l'image de test.", "e.refused": "Le service a refusé la demande (modèle ou paramètres).",
    "e.too_large": "Réponse trop volumineuse.", "e.not_configured": "Endpoint non configuré.", "e.too_fast": "Un test à la fois : réessayez dans quelques secondes.",
    "e.too_many": "Trop de tests cette heure-ci : réessayez plus tard.", "e.key_host": "HF_TOKEN n'est envoyé qu'à Hugging Face : donnez à un autre service sa propre variable BIRD_IMAGE_….",
    "e.url_not_allowed": "Adresse refusée : privée ou bloquée par les règles de sortie.", "e.https_only": "L'adresse doit commencer par https://.",
    "e.cannot_resolve": "Ce nom d'hôte ne se résout pas.", "e.bad_url": "Adresse invalide (https, sans identifiants ni paramètres).",
    "e.bad_id": "Identifiant : 1 à 32 minuscules, chiffres ou tirets.", "e.bad_kind": "Type inconnu.", "e.bad_label": "Donnez un nom.",
    "e.bad_model": "Identifiant de modèle invalide.", "e.bad_key_env": "Variable de clé : HF_TOKEN ou un nom commençant par BIRD_IMAGE_ (majuscules).",
    "e.bad_provider": "Fournisseur invalide pour ce type.", "e.bad_steps": "Étapes : de 0 à 100.", "e.bad_list": "12 endpoints au plus.",
    "e.duplicate_id": "Cet identifiant existe déjà.", "e.default_disabled": "Activez cet endpoint avant de le choisir par défaut.",
    "e.unknown_field": "Une entrée ne contient jamais de clé.", "e.bad_entry": "Entrée invalide.", "e.bad_flag": "Activé : oui ou non.", "e.unavailable": "La base de données n'a pas répondu. Réessayez.",
    "e.generic": "L'action n'a pas abouti. Réessayez.",
  },
  en: {
    pill: "Administration", back: "← Console", other: "Français", loading: "Loading…",
    title: `${IMAGE_PUBLIC_NAME} · Generation services`,
    intro: "The service Bird asks its pictures from. One is used at a time: the default one, when it is enabled and its key is present. A key is never typed here: give the name of the environment variable that holds it.",
    "src.console": "List saved from this page", "src.env": "List given by the environment (BIRD_IMAGE_*)",
    "src.default": "Default configuration", "src.off": "Image generation switched off (BIRD_IMAGE=0)",
    "local": "No database: the list stays on this instance until it restarts.",
    "unreachable": "The database did not answer: the list shown is the last one known.",
    add: "Add an endpoint", reset: "Back to the environment", "reset.ask": "Forget the saved list and go back to the environment's configuration?",
    none: "No endpoint. Image generation is unavailable in the chat.",
    "tag.default": "Default", "tag.active": "Used by the chat", "tag.off": "Disabled", "tag.key": "Key present", "tag.nokey": "Key missing",
    kind: "Kind", url: "Base URL", model: "Model", key: "Key variable", provider: "Provider", steps: "Steps", license: "Licence",
    auto: "automatic", "steps.auto": "the service's setting",
    test: "Test", testing: "Making one small picture…", edit: "Edit", disable: "Disable", enable: "Enable",
    makeDefault: "Make default", remove: "Remove", "remove.ask": "Remove the endpoint “{label}”?",
    "test.ok": "Picture received in {s} s · {w}×{h} · {kb} KB · {provider}", "test.alt": "AI-generated test picture",
    "form.add": "New endpoint", "form.edit": "Edit “{label}”", id: "Identifier", "id.hint": "lowercase letters, digits, hyphens",
    label: "Display name", "url.hint": "https only; empty: the Hugging Face router",
    "model.hint": "Use the technical identifier from your provider", "model.change": "Change model identifier",
    "key.hint": "HF_TOKEN or a name starting with BIRD_IMAGE_",
    "provider.hint": "Inference Providers only; empty: chosen automatically", "steps.hint": "0: the service's setting",
    "license.hint": "shown under the picture, e.g. Apache-2.0", enabled: "Enabled", save: "Save", cancel: "Cancel",
    rates: "Rates per megapixel", generation: "Generation", retouching: "Editing",
    supplier: "Supplier cost (€ excl. VAT)", credits: "Internal price (credits)",
    "rates.hint": "1 credit is €1 excl. VAT. Leave both fields blank to use Bird’s automatic rate when available (40% margin). You can set your own price.",
    "rates.auto": "Automatic if known", "rates.suggestion": "Suggested for a {target}% margin · {n} credits",
    "rates.margin": "Gross margin excl. VAT · {n}",
    "rates.reuse": "The provider settings have changed. Keep the existing custom rates for this new configuration?",
    "rates.summary": "€{cost} excl. VAT · {price} credits / MP",
    "e.bad_rates": "Enter both cost and price between 0.000001 and 100, with up to 6 decimal places.",
    saved: "Saved.", "signed_out": "Sign in to the console first.", "signin": "Open the console", closed: "Console closed.",
    "e.no_key": "The variable {key_env} is not set on this instance: add the key to the server's environment.",
    "e.auth": "The service refused the key (check the variable and its rights).", "e.busy": "The service is busy or rate-limited. Try again shortly.",
    "e.down": "The image service is down or starting.", "e.timeout": "The service did not answer in time.",
    "e.unreachable": "The service cannot be reached.", "e.bad_answer": "Unreadable answer: the endpoint kind probably does not match.",
    "e.filtered": "The service's safety filter withheld the test picture.", "e.refused": "The service refused the request (model or parameters).",
    "e.too_large": "The answer is too large.", "e.not_configured": "Endpoint not configured.", "e.too_fast": "One test at a time: try again in a few seconds.",
    "e.too_many": "Too many tests this hour: try again later.", "e.key_host": "HF_TOKEN is only sent to Hugging Face: give another service its own BIRD_IMAGE_… variable.",
    "e.url_not_allowed": "Address refused: private or blocked by the egress rules.", "e.https_only": "The address must start with https://.",
    "e.cannot_resolve": "This host name does not resolve.", "e.bad_url": "Invalid address (https, no credentials, no query).",
    "e.bad_id": "Identifier: 1 to 32 lowercase letters, digits or hyphens.", "e.bad_kind": "Unknown kind.", "e.bad_label": "Give it a name.",
    "e.bad_model": "Invalid model id.", "e.bad_key_env": "Key variable: HF_TOKEN or a name starting with BIRD_IMAGE_ (capitals).",
    "e.bad_provider": "Invalid provider for this kind.", "e.bad_steps": "Steps: 0 to 100.", "e.bad_list": "At most 12 endpoints.",
    "e.duplicate_id": "This identifier already exists.", "e.default_disabled": "Enable this endpoint before making it the default.",
    "e.unknown_field": "An entry never carries a key.", "e.bad_entry": "Invalid entry.", "e.bad_flag": "Enabled: yes or no.", "e.unavailable": "The database did not answer. Try again.",
    "e.generic": "That did not work. Try again.",
  },
}; // prettier-ignore

const state = { lang: "fr", data: null, form: null, results: new Map(), busy: new Set() };

export function t(key, vars = {}) {
  const text = (TEXT[state.lang] || TEXT.fr)[key] ?? TEXT.fr[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

function errorText(code, vars) {
  return `e.${code}` in TEXT.fr ? t(`e.${code}`, vars) : t("e.generic");
}

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid);
  return el;
}

function toast(text, kind = "") {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = text;
  el.dataset.kind = kind;
  el.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove("show"), 4200);
}

async function api(method, path, body) {
  const headers = { Accept: "application/json" };
  if (method !== "GET") headers["X-Bird-Admin"] = "1";
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let r;
  try {
    r = await fetch(path, { method, headers, credentials: "same-origin", body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    return { ok: false, status: 0, code: "generic", data: null };
  }
  let data = null;
  try {
    data = await r.json();
  } catch {
    /* an empty or non-JSON answer */
  }
  const err = (data && (data.error || data.detail)) || {};
  return { ok: r.ok, status: r.status, code: err.code || (r.status === 503 ? "unavailable" : "generic"), data };
}

function fact(label, value, code = false) {
  return h("div", {}, h("dt", { text: label }), h("dd", {}, code ? h("code", { text: value }) : value));
}

function kindLabel(id) {
  const k = (state.data?.kinds || []).find((x) => x.id === id);
  return k ? k[state.lang] || k.fr : id;
}

function resultNode(ep) {
  const r = state.results.get(ep.id);
  if (state.busy.has(ep.id)) return h("p", { class: "img-result", role: "status", "aria-busy": "true", text: t("testing") });
  if (!r) return null;
  if (!r.ok) return h("p", { class: "img-result", "data-kind": "error", role: "alert", text: errorText(r.code, r) });
  const kb = Math.max(1, Math.round(r.bytes / 1024));
  return h(
    "div",
    { class: "img-result", role: "status" },
    h("img", { src: r.url, alt: t("test.alt"), width: 96, height: 96 }),
    h("span", { text: t("test.ok", { s: r.seconds, w: r.width, h: r.height, kb, provider: r.provider }) }),
  );
}

// the public name people read; an endpoint's label goes through the console's one mapping (cloud-margin.js)
const brand = IMAGE_PUBLIC_NAME;
const legacy = value => /qwen/i.test(value || "");
const endpointLabel = imageEndpointLabel;

function endpointCard(ep) {
  const off = !ep.enabled;
  const tags = [
    ep.default && h("span", { class: "img-tag accent", text: t("tag.default") }),
    state.data.active === ep.id && h("span", { class: "img-tag ok", text: t("tag.active") }),
    off && h("span", { class: "img-tag", text: t("tag.off") }),
    h("span", { class: `img-tag ${ep.key_set ? "ok" : "warn"}`, text: t(ep.key_set ? "tag.key" : "tag.nokey") }),
  ];
  const busy = state.busy.has(ep.id);
  return h(
    "li",
    { class: "card img-ep", "data-id": ep.id, "data-off": off ? "1" : null },
    h("div", { class: "img-ep-head" }, h("h2", { class: "img-ep-title", text: endpointLabel(ep) }), tags),
    h(
      "dl",
      { class: "img-facts" },
      fact(t("kind"), kindLabel(ep.kind)),
      fact(t("model"), brand),
      fact(t("url"), ep.base_url, true),
      fact(t("key"), ep.key_env, true),
      ep.kind === "hf_providers" && fact(t("provider"), ep.provider || t("auto")),
      fact(t("steps"), ep.steps ? String(ep.steps) : t("steps.auto")),
      ep.license && fact(t("license"), ep.license),
      rates.map(([key, cost, price]) => {
        const row = ep[cost] ? ep : ep.rate_defaults;
        if (!row?.[cost] || !row[price]) return null;
        return fact(t(key), t("rates.summary", { cost: decimal(row[cost]), price: decimal(row[price]) }) +
          " · " + marginText(row[cost], row[price]));
      }),
    ),
    resultNode(ep),
    h(
      "div",
      { class: "img-actions" },
      h("button", { class: "btn btn-outline btn-small", type: "button", disabled: busy, onclick: () => test(ep), text: t("test") }),
      h("button", { class: "btn btn-quiet btn-small", type: "button", onclick: () => openForm(ep), text: t("edit") }),
      h("button", { class: "btn btn-quiet btn-small", type: "button", onclick: () => toggle(ep), text: t(off ? "enable" : "disable") }),
      !ep.default && !off && h("button", { class: "btn btn-quiet btn-small", type: "button", onclick: () => act("POST", `/api/admin/images/${ep.id}/default`), text: t("makeDefault") }),
      h("button", { class: "btn btn-danger-quiet btn-small", type: "button", onclick: () => remove(ep), text: t("remove") }),
    ),
  );
}

function field(name, label, hint, value, attrs = {}) {
  return h(
    "label",
    { class: "field" },
    h("span", { text: label }),
    h("input", { name, value: value ?? "", autocomplete: "off", spellcheck: "false", ...attrs }),
    hint && h("span", { class: "hint", text: hint }),
  );
}

// A change of steps, licence, etc. must keep the actual provider identifier.
// Only ask for a different id when the administrator explicitly replaces it.
function modelField(ep) {
  const input = value => field("model", t("model"), t("model.hint"), value, { maxlength: 160 });
  if (!legacy(ep.model)) return input(ep.model);
  const group = h("div", { class: "field" }, h("strong", { text: brand }),
    h("input", { type: "hidden", name: "model", value: ep.model }),
    h("button", { class: "btn btn-outline btn-small", type: "button", text: t("model.change"), onclick: () => {
      const replacement = input("");
      group.replaceWith(replacement);
      replacement.querySelector("input").focus();
    } }));
  return group;
}

const rates = [
  ["generation", "cost_micros", "price_micros"],
  ["retouching", "edit_cost_micros", "edit_price_micros"],
];
const routeFields = ["model", "kind", "provider", "base_url", "key_env"];

function decimal(value) {
  if (value == null) return "";
  const digits = String(value).padStart(7, "0");
  const fraction = digits.slice(-6).replace(/0+$/, "");
  return digits.slice(0, -6) + (fraction ? (state.lang === "fr" ? "," : ".") + fraction : "");
}

function micros(value) {
  const text = value.trim();
  if (!text) return null;
  const m = /^(\d{0,6})(?:[,.](\d{1,6}))?$/.exec(text);
  if (!m) return false;
  const amount = BigInt(m[1] + (m[2] || "").padEnd(6, "0"));
  return amount > 0n && amount <= 100000000n ? Number(amount) : false;
}

function marginText(cost, rate) {
  const value = unitEconomics(cost, rate)?.grossMargin;
  if (!Number.isFinite(value)) return "";
  const n = formatMargin(value, state.lang);
  return t("rates.margin", { n });
}

function ratesPanel(ep) {
  return h("section", { class: "img-prices", "aria-labelledby": "img-price-title" },
    h("h3", { id: "img-price-title", text: t("rates") }),
    h("p", { class: "hint", text: t("rates.hint") }),
    h("div", { class: "img-form-grid" }, rates.map(([key, cost, price]) => {
      const input = (name, label) => field(name, t(label), "", decimal(ep[name]), {
        inputmode: "decimal", type: "text", placeholder: decimal(ep.rate_defaults?.[name]) || t("rates.auto"),
      });
      const supplier = input(cost, "supplier"), credits = input(price, "credits");
      const note = h("div", { role: "status" });
      const group = h("fieldset", {}, h("legend", { text: t(key) }), supplier, credits, note);
      const update = () => {
        const a = supplier.querySelector("input"), b = credits.querySelector("input");
        const automatic = !a.value.trim() && !b.value.trim();
        const n = micros(automatic ? a.placeholder : a.value);
        const rate = micros(automatic ? b.placeholder : b.value);
        note.replaceChildren();
        if (n && rate) note.append(h("div", { text: marginText(n, rate) }));
        const suggested = minimumImageDebit(n);
        if (suggested <= 100000000) note.append(h("div", { class: "hint",
          text: t("rates.suggestion", { target: DEFAULT_MARGIN_BPS / 100, n: decimal(suggested) }) }));
      };
      group.addEventListener("input", update);
      update();
      return group;
    })),
  );
}

function formNode() {
  const f = state.form;
  if (!f) return null;
  const ep = f.ep || {};
  const clearExamples = ({ target }) => {
    const error = document.getElementById("img-form-error");
    if (target.closest(".img-prices") && error.textContent === t("e.bad_rates")) error.hidden = true;
    if (!routeFields.includes(target.name)) return;
    for (const [, cost, price] of rates) {
      for (const key of [cost, price]) target.form.elements.namedItem(key).placeholder = t("rates.auto");
      target.form.elements.namedItem(cost).closest("fieldset").dispatchEvent(new Event("input"));
    }
  };
  const kinds = h(
    "select",
    { name: "kind" },
    (state.data.kinds || []).map((k) => h("option", { value: k.id, selected: (ep.kind || "hf_providers") === k.id, text: k[state.lang] || k.fr })),
  );
  const title = f.ep ? t("form.edit", { label: endpointLabel(f.ep) }) : t("form.add");
  return h(
    "form",
    { class: "card img-form", id: "img-form", novalidate: true, "aria-labelledby": "img-form-title",
      oninput: clearExamples, onsubmit: submit },
    h("h2", { id: "img-form-title", text: title }),
    h(
      "div",
      { class: "img-form-grid" },
      f.ep && legacy(ep.id) ? h("input", { type: "hidden", name: "id", value: ep.id }) :
        field("id", t("id"), t("id.hint"), ep.id, { required: true, readonly: Boolean(f.ep), maxlength: 32, pattern: "[a-z0-9][a-z0-9-]*" }),
      field("label", t("label"), "", endpointLabel(ep), { required: true, maxlength: 60 }),
      h("label", { class: "field" }, h("span", { text: t("kind") }), kinds),
      field("base_url", t("url"), t("url.hint"), ep.base_url, { type: "url", inputmode: "url", maxlength: 300, placeholder: state.data.hf_router }),
      modelField(ep),
      field("key_env", t("key"), t("key.hint"), ep.key_env || state.data.default_key_env, { required: true, maxlength: 60 }),
      field("provider", t("provider"), t("provider.hint"), ep.provider, { maxlength: 40 }),
      field("steps", t("steps"), t("steps.hint"), String(ep.steps ?? 0), { type: "number", min: 0, max: 100, inputmode: "numeric" }),
      field("license", t("license"), t("license.hint"), ep.license, { maxlength: 40 }),
    ),
    ratesPanel(ep),
    h("label", { class: "img-check" }, h("input", { type: "checkbox", name: "enabled", checked: ep.enabled !== false }), h("span", { text: t("enabled") })),
    h("p", { class: "error", id: "img-form-error", role: "alert", hidden: !f.error, text: f.error || "" }),
    h(
      "div",
      { class: "img-form-actions" },
      h("button", { class: "btn btn-quiet", type: "button", onclick: () => ((state.form = null), render()), text: t("cancel") }),
      h("button", { class: "btn btn-primary", type: "submit", text: t("save") }),
    ),
  );
}

function render() {
  document.documentElement.lang = state.lang;
  document.title = t("title");
  document.getElementById("pill").textContent = t("pill");
  document.getElementById("back").textContent = t("back");
  const lang = document.getElementById("btn-lang");
  lang.textContent = t("other");
  lang.lang = state.lang === "fr" ? "en" : "fr";
  const main = document.getElementById("main");
  const d = state.data;
  if (!d) return;
  if (d.gate) {
    main.replaceChildren(
      h("section", { class: "card img-empty" }, h("p", { text: t(d.gate) }), d.gate === "signed_out" && h("p", {}, h("a", { class: "btn btn-primary", href: "/admin", text: t("signin") }))),
    );
    return;
  }
  const notes = [!d.shared && t("local"), d.shared && !d.reachable && t("unreachable")].filter(Boolean);
  main.replaceChildren(
    h("div", { class: "img-head" }, h("h1", { text: t("title") }), h("p", { text: t("intro") })),
    ...notes.map((n) => h("p", { class: "note", text: n })),
    h(
      "div",
      { class: "img-bar" },
      h("span", { class: `img-tag ${d.source === "off" ? "warn" : ""}`, text: t(`src.${d.source}`) }),
      h("span", { class: "grow" }),
      d.source === "console" && h("button", { class: "btn btn-quiet btn-small", type: "button", onclick: reset, text: t("reset") }),
      h("button", { class: "btn btn-primary btn-small", type: "button", id: "img-add", disabled: d.endpoints.length >= d.max, onclick: () => openForm(null), text: t("add") }),
    ),
    ...[formNode()].filter(Boolean), // no open form: nothing (replaceChildren would write « null »)
    d.endpoints.length ? h("ul", { class: "img-list" }, d.endpoints.map(endpointCard)) : h("p", { class: "card img-empty", text: t("none") }),
  );
}

function openForm(ep) {
  state.form = { ep, error: "" };
  render();
  const form = document.getElementById("img-form");
  form?.scrollIntoView({ block: "nearest" });
  form?.querySelector(ep ? 'input[name="label"]' : 'input[name="id"]')?.focus();
}

async function submit(event) {
  event.preventDefault();
  const fd = new FormData(event.target);
  const id = String(fd.get("id") || "").trim().toLowerCase(); // prettier-ignore
  const body = {
    label: storedImageLabel(String(fd.get("label") || "").trim()), // the public name kept: the internal id stored

    kind: String(fd.get("kind") || ""),
    base_url: String(fd.get("base_url") || "").trim(),
    model: String(fd.get("model") || "").trim(),
    key_env: String(fd.get("key_env") || "").trim(),
    provider: String(fd.get("provider") || "").trim(),
    steps: Math.max(0, Math.min(100, Number.parseInt(fd.get("steps"), 10) || 0)),
    license: String(fd.get("license") || "").trim(),
    enabled: fd.get("enabled") === "on",
  };
  const fail = (code, name = "label") => {
    const error = document.getElementById("img-form-error");
    error.hidden = false;
    error.textContent = errorText(code);
    event.target.elements.namedItem(name)?.focus();
  };
  for (const [, cost, price] of rates) {
    const a = micros(fd.get(cost)), b = micros(fd.get(price));
    if (a === false || b === false || (a === null) !== (b === null))
      return fail("bad_rates", !a ? cost : price);
    if (a || state.form?.ep?.[cost]) {
      body[cost] = a;
      body[price] = b;
    }
  }
  if (!/^[a-z0-9][a-z0-9-]{0,31}$/.test(id)) return fail("bad_id");
  if (!state.form?.ep && state.data.endpoints.some((e) => e.id === id)) return fail("duplicate_id");
  const old = state.form?.ep;
  if (old && routeFields.some(k => (old[k] || "") !== body[k]) &&
      rates.some(([, c, p]) => old[c] && body[c] === old[c] && body[p] === old[p]) &&
      !window.confirm(t("rates.reuse"))) return;
  const r = await api("PUT", `/api/admin/images/${encodeURIComponent(id)}`, body);
  if (!r.ok) return gate(r) || fail(r.code);
  state.data = r.data;
  state.form = null;
  render();
  toast(t("saved"));
}

function gate(r) {
  if (r.status !== 401 && r.status !== 404) return false;
  state.data = { gate: r.status === 401 ? "signed_out" : "closed" };
  render();
  return true;
}

async function act(method, path, body) {
  const r = await api(method, path, body);
  if (!r.ok) return gate(r) || toast(errorText(r.code), "error");
  state.data = r.data;
  render();
  toast(t("saved"));
}

function toggle(ep) {
  return act("POST", `/api/admin/images/${ep.id}/enabled`, { enabled: !ep.enabled });
}

function remove(ep) {
  if (window.confirm(t("remove.ask", { label: endpointLabel(ep) }))) act("DELETE", `/api/admin/images/${ep.id}`);
}

function reset() {
  if (window.confirm(t("reset.ask"))) act("POST", "/api/admin/images/reset");
}

async function test(ep) {
  state.busy.add(ep.id);
  const old = state.results.get(ep.id);
  if (old?.url) URL.revokeObjectURL(old.url);
  state.results.delete(ep.id);
  render();
  const r = await api("POST", `/api/admin/images/${ep.id}/test`);
  state.busy.delete(ep.id);
  if (!r.ok) {
    if (gate(r)) return;
    state.results.set(ep.id, { ok: false, code: r.code });
  } else if (!r.data.ok) {
    state.results.set(ep.id, r.data);
  } else {
    // the picture came inside the answer: shown from memory (blob:), never from an address
    const bytes = Uint8Array.from(atob(r.data.data), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: "image/jpeg" }));
    state.results.set(ep.id, { ...r.data, data: undefined, url });
  }
  render();
}

async function load() {
  const r = await api("GET", "/api/admin/images");
  if (!r.ok) {
    if (!gate(r)) {
      state.data = { gate: "closed" };
      render();
      toast(errorText(r.code), "error");
    }
    return;
  }
  state.data = r.data;
  render();
}

function boot() {
  try {
    const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}") || {};
    state.lang = prefs.lang === "en" ? "en" : "fr";
  } catch {
    /* storage unavailable: French */
  }
  document.getElementById("btn-lang").addEventListener("click", () => {
    state.lang = state.lang === "fr" ? "en" : "fr";
    try {
      const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}") || {};
      prefs.lang = state.lang;
      localStorage.setItem("bird.prefs", JSON.stringify(prefs));
    } catch {
      /* this page only */
    }
    render();
  });
  load();
}

if (typeof document !== "undefined") boot();
