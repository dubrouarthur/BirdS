// The public catalogue is a read-only comparison. Never infer the plan from a role or a price.
import { $, button, h, icon, state } from "./core.js";
import { sheet } from "./lazy.js";
import { IMAGE_PUBLIC_NAME } from "./answers-i18n.js";

const ids = ["free", "essential", "plus", "pro", "max"];
const count = n => Number.isSafeInteger(n) && n >= 0;
const rank = model => "min_plan" in model ? ids.indexOf(model.min_plan) : 0;

function offers(quote) {
  // Field allowlist shared with the public page. Do not display older private rate or balance fields.
  if (!Array.isArray(quote?.plans) || quote.plans.length !== ids.length ||
      !Array.isArray(quote.models) || !quote.models.length || quote.models.length > 32) return;
  const seen = new Set(), labels = new Set();
  for (const model of quote.models) {
    if (typeof model?.id !== "string" || !/^[a-z][a-z0-9-]{0,47}$/.test(model.id) || seen.has(model.id) ||
        typeof model.label !== "string" || !/^[\p{L}\d .()_+-]{1,48}$/u.test(model.label) ||
        model.label.trim() !== model.label || model.label.includes("  ") || labels.has(model.label.toLowerCase()) ||
        rank(model) < 0 || ("plan_ids" in model && (!Array.isArray(model.plan_ids) || !model.plan_ids.length ||
          model.plan_ids.some(id => !ids.includes(id)) || new Set(model.plan_ids).size !== model.plan_ids.length))) return;
    seen.add(model.id);
    labels.add(model.label.toLowerCase());
  }
  const extended = quote.plans.some(p => p && ("examples" in p || "workspaces" in p));
  const rows = [];
  for (const id of ids) {
    const p = quote.plans.find(plan => plan?.id === id), ex = p?.examples;
    if (!p || p.months !== (id === "essential" ? 12 : 1) || !count(p.price_cents) ||
        p.price_cents > 1e7 || (p.price_cents === 0) !== (id === "free")) return;
    if (extended && (!count(p.workspaces) || p.workspaces > 10 || !count(ex?.reports) ||
        ["images", "edits"].some(k => k in ex && (!count(ex[k]) || !ex[k] || ex[k] > 1e12)) ||
        (id === "free" && (p.workspaces || ex.images || ex.edits)))) return;
    const models = quote.models.filter(m => m.plan_ids ? m.plan_ids.includes(id) : rank(m) <= ids.indexOf(id));
    if (!models.length) return;
    rows.push({ id, price: p.price_cents, months: p.months, models: models.map(m => m.label),
      spaces: p.workspaces, examples: ex, images: quote.image_model === IMAGE_PUBLIC_NAME && (ex?.images || ex?.edits) });
  }
  return rows;
}

function comparison(rows, current, en, keep) {
  const locale = en ? "en-GB" : "fr-FR";
  const names = [en ? "Discovery" : "Découverte", en ? "Essential" : "Essentiel", "Plus", "Premium", "Max"];
  const name = p => names[ids.indexOf(p.id)];
  const amount = cents => (cents / 100).toLocaleString(locale,
    { style: "currency", currency: "EUR", minimumFractionDigits: cents % 100 ? 2 : 0 });
  const price = p => amount(p.price * p.months);
  const period = p => p.months === 12 ? en ? " / year" : " / an" : en ? " / month" : " / mois";
  const active = en ? "Current" : "Actuel";
  const selected = ids.includes(keep) ? ids.indexOf(keep) : Math.min(rows.length - 1, ids.indexOf(current) + 1);
  const detail = h("section", { class: "upgrade-detail", "aria-live": "polite", "aria-atomic": "true" });
  const fact = (glyph, ...text) => h("p", { class: "upgrade-fact" }, icon(glyph), h("span", {}, ...text));
  function render(p) {
    const ex = p.examples;
    const estimate = (n, singular, plural, alternative = false) => h("span", {},
      alternative && h("small", { text: en ? "or" : "ou" }),
      h("span", {}, h("b", { text: n ? "≈ " + n.toLocaleString(locale) : "< 1" }), n > 1 ? plural : singular));
    const space = !p.spaces ? en ? "Shared workspace" : "Atelier partagé" :
      en ? "Up to " + p.spaces + " private workspace" + (p.spaces > 1 ? "s" : "") + ", subject to availability" :
        "Jusqu’à " + p.spaces + " atelier" + (p.spaces > 1 ? "s privés" : " privé") + ", selon disponibilité";
    const images = ex?.images && ex.edits ? en ? "Image creation and editing" : "Création et retouche d’images" :
      ex?.images ? en ? "Image creation" : "Création d’images" : en ? "Image editing" : "Retouche d’images";
    detail.replaceChildren(
      h("h3", { text: name(p) }),
      h("p", { class: "upgrade-price" }, h("b", { text: price(p) }), period(p)),
      h("p", { class: "upgrade-period", text: p.months === 12 ?
        (en ? "Billed annually, equivalent to " : "Facturation annuelle, soit ") +
          amount(p.price) + (en ? " / month" : " / mois") :
        p.price ? en ? "Billed monthly" : "Facturation mensuelle" : en ? "Free account" : "Compte gratuit" }),
      fact("chat", ...p.models.map(label => h("span", { text: label + " + BirdCloud" }))),
      ...(ex?.images || ex?.edits ? [fact("image", images, p.images && h("span", { text: IMAGE_PUBLIC_NAME + " + BirdCloud" }))] : []),
      ...(p.spaces !== undefined ? [fact("monitor", space)] : []),
      ...(ex ? [h("div", { class: "upgrade-example" },
        h("h4", { text: en ? "One month of usage" : "Exemple sur un mois" }),
        h("p", { class: "upgrade-numbers" },
          estimate(ex.reports, en ? "summary" : "synthèse", en ? "summaries" : "synthèses"),
          ex.images && estimate(ex.images, "image", "images", true),
          ex.edits && estimate(ex.edits, en ? "edit" : "retouche", en ? "edits" : "retouches", true)),
        h("p", { class: "upgrade-note", text: en ?
          "Each estimate uses the entire monthly allowance for one task. Actual usage varies." :
          "Chaque estimation utilise tout le forfait pour une seule activité. La consommation réelle varie." }))] : []),
    );
  }
  const chooser = en ? "Compare plans" : "Comparer les offres";
  const mobile = h("select", { "aria-label": chooser, onchange: () => select(mobile.selectedIndex) });
  const list = h("div", { class: "upgrade-list", role: "radiogroup", "aria-label": chooser });
  function select(index) {
    mobile.selectedIndex = index;
    list.querySelectorAll("input")[index].checked = true;
    render(rows[index]);
  }
  rows.forEach((p, index) => {
    const here = p.id === current;
    const cost = price(p) + period(p);
    mobile.append(h("option", { value: p.id, text: name(p) + (here ? " · " + active : " – " + cost) }));
    list.append(h("label", { "data-offer": p.id },
      h("input", { type: "radio", name: "upgrade-preview", value: p.id, onchange: () => select(index) }),
      h("span", {}, h("b", { text: name(p) }), here && h("small", { text: active })),
      h("span", { text: cost })));
  });
  select(selected);
  return h("div", { class: "upgrade-grid" }, list, mobile, detail);
}

export async function show(owner, email, current) {
  await sheet("upgrade.css");
  if (owner !== email() || $("upgrade-panel")) return;
  const en = state.prefs.lang === "en";
  const opener = document.activeElement;
  const close = button("btn-quiet btn-icon", "cross", en ? "Close" : "Fermer", () => dlg.close(), { autofocus: true });
  const body = h("div", { class: "upgrade-body" });
  const dlg = h("dialog", { class: "modal upgrade", id: "upgrade-panel", "aria-labelledby": "upgrade-title",
    "aria-describedby": "upgrade-note" },
    h("div", { class: "modal-head upgrade-head" },
      h("h2", { id: "upgrade-title", text: en ? "Compare plans" : "Comparer les offres" }), close),
    h("p", { id: "upgrade-note" }, icon("info"),
      h("span", { text: en ? "Subscriptions are coming soon. Prices for new subscriptions. Your plan stays the same." :
        "Souscription à venir. Prix des nouvelles souscriptions. Votre forfait reste inchangé." })),
    body,
    h("div", { class: "upgrade-footer" },
      h("span", { text: en ? "Prices per account, including French VAT." : "Prix par compte, TTC en France." }),
      state.health?.site_url && h("a", { class: "link", href: en ? "/a-propos/en/#pricing" : "/a-propos/#tarifs",
        target: "_blank", rel: "noopener noreferrer", text: en ? "View all plans" : "Voir toutes les offres",
        "aria-label": en ? "View all plans (new tab)" : "Voir toutes les offres (nouvel onglet)" })));
  let request, shown, marked;
  function display(rows) {
    const active = body.contains(document.activeElement);
    const keep = body.querySelector("select")?.value;
    marked = current();
    const next = comparison(rows, marked, en, keep);
    shown = rows;
    body.replaceChildren(next);
    if (active) {
      const radio = next.querySelector("input:checked");
      (radio?.offsetWidth ? radio : next.querySelector("select")).focus({preventScroll:true});
    }
  }
  const changed = () => {
    if (owner !== email()) dlg.close();
    else if (shown && marked !== current()) display(shown);
  };
  async function load() {
    request?.abort();
    if (!shown) {
      if (body.contains(document.activeElement)) close.focus();
      body.replaceChildren(h("p", { role: "status", text: en ? "Loading plans…" : "Chargement des offres…" }));
    }
    const controller = request = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    try {
      const r = await fetch("/api/birdcloud/pricing", {
        method: "GET", credentials: "omit", mode: "same-origin", cache: "no-store", signal: controller.signal,
      });
      const data = r.ok && await r.json();
      const rows = data?.ok === true && offers(data.pricing);
      if (!rows) throw Error();
      if (request === controller && dlg.open && email() === owner) display(rows);
    } catch {
      if (request === controller && dlg.open && email() === owner) {
        shown = null;
        if (body.contains(document.activeElement)) close.focus();
        body.replaceChildren(h("p", { role: "status", text: en ? "Plans are temporarily unavailable." :
          "Les offres sont momentanément indisponibles." }),
          button("btn-outline btn-small", "retry", en ? "Retry" : "Réessayer", load));
      }
    } finally { clearTimeout(timer); }
  }
  dlg.addEventListener("close", () => {
    request?.abort();
    document.removeEventListener("bird:account", changed);
    document.removeEventListener("bird:catalogue", load);
    dlg.remove();
    if (owner === email()) (opener?.isConnected && opener !== document.body ? opener :
      document.querySelector('#account-panel[open] [data-act="upgrade"]') ||
      document.querySelector('#model-status [data-act="upgrade"], #send-why [data-act="upgrade"]') || $("composer-input"))?.focus();
  }, { once: true });
  document.addEventListener("bird:account", changed);
  document.addEventListener("bird:catalogue", load);
  document.body.append(dlg);
  dlg.showModal();
  load();
}
