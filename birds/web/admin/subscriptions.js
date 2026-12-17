// Owner-only catalogue. Keep the numbers received from the server in memory for this view only.
import { cacheRates, cloudMargin, DEFAULT_MARGIN_BPS, formatMargin, IMAGE_PUBLIC_NAME, imageEndpointLabel, includedOnPlan,
  modelProblem, modelRates, suggestedAllowance, suggestedDebit, minimumImageDebit, unitEconomics } from "./cloud-margin.js";
export { includedOnPlan };

const slug = /^[a-z][a-z0-9_]{0,23}$/;
const states = ["active", "draft", "archived"];

export function planId(name) {
  return name.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/^[^a-z]+/, "")
    .replace(/[^a-z0-9]+/g, "_").slice(0, 24).replace(/_+$/, "");
}

// Parse the decimal digits directly. A token rate can be smaller than one cent.
function scaledPrice(input, digits) {
  const raw = input.trim();
  if (!raw) return null;
  if (!/^\d+(?:[.,]\d+)?$/.test(raw)) return NaN;
  const [whole, fraction = ""] = raw.split(/[.,]/);
  if (fraction.length > digits) return NaN;
  const amount = Number(whole + fraction.padEnd(digits, "0"));
  return Number.isSafeInteger(amount) ? amount : NaN;
}

export function priceCents(input) {
  return scaledPrice(input, 2);
}

const cloudPath = "/api/admin/birdcloud/pricing";
const positiveInt = (n, max) => Number.isSafeInteger(n) && n > 0 && n <= max;
const validRate = n => positiveInt(n, 100_000_000_000);
const validAmount = n => positiveInt(n, 10_000_000);
const samePlans = (a, b) => a.every((p, i) => p.credit_cents === b[i].credit_cents && p.price_cents === b[i].price_cents);
const sameAccess = (a, b) => (a.min_plan ?? "free") === (b.min_plan ?? "free") &&
  (a.plan_ids ?? []).length === (b.plan_ids ?? []).length && (a.plan_ids ?? []).every(id => b.plan_ids?.includes(id));
const sameModels = (a, b) => a.length === b.length && a.every(m => {
  const saved = b.find(other => other.id === m.id);
  return saved && sameAccess(m, saved) &&
    ["label", "enabled", "provider", "remote_model", "context", "vision", ...modelRates].every(k => m[k] === saved[k]);
});
const savedPricing = (sent, saved) => validCloudPricing(saved) && saved.version === sent.version + 1 &&
  samePlans(sent.plans, saved.plans) && sameModels(sent.models, saved.models) &&
  sent.published === saved.published && sent.topup_cents === saved.topup_cents;

export function tokenRateMicros(input) {
  const rate = scaledPrice(input, 6);
  return validRate(rate) ? rate : NaN;
}

// Empty pairs restore automatic prices. Margin suggestions are optional.
export function imagePricePair(cost, price) {
  const pair = [scaledPrice(cost, 6), scaledPrice(price, 6)];
  if (pair.every(v => v === null)) return pair;
  return pair.every(v => positiveInt(v, 100_000_000)) ? pair : null;
}

// Reject incomplete data before displaying, editing or confirming a price book.
export function validCloudPricing(p) {
  return positiveInt(p?.version, 2_147_483_647) && typeof p.published === "boolean" && cloudMargin(p) !== null;
}

// Pricing is monthly even when the displayed plan is billed annually. Names, tiers and
// credit counts are never substitutes for the account plan's ID, rights or daily limits.
export function compareCloudPlans(pricing, accounts) {
  return pricing.plans.map(plan => {
    const account = accounts.find(p => p.id === plan.id);
    const state = !account ? "missing" : account.status !== "active" ? "inactive" :
      plan.price_cents === account.price_cents ? "same" : "different";
    return { plan, account, state };
  });
}

// Verify the saved selection and all unaffected plans before showing success.
export function confirmedSelection(before, after, plan, selected) {
  if (!validCloudPricing(after) || after.version !== before.version + 1 ||
      before.published !== after.published || before.topup_cents !== after.topup_cents ||
      !samePlans(before.plans, after.plans) || before.models.length !== after.models.length) return false;
  return before.models.every(m => {
    const updated = after.models.find(other => other.id === m.id);
    if (!updated || !["label", "provider", "remote_model", "context", "vision", ...modelRates]
      .every(k => m[k] === updated[k])) return false;
    if (["bird35", "bird-factory"].includes(m.id)) return sameModels([m], [updated]);
    return before.plans.every(({ id }) => includedOnPlan(after, updated, id) ===
      (id === plan ? selected.includes(m.id) : includedOnPlan(before, m, id)));
  });
}

export function validatePlan(p) {
  if (!p.name.trim() || p.name.length > 50 || /[\p{C}\p{Z}]/u.test(p.name.replaceAll(" ", ""))) return "name";
  if (!slug.test(p.id) || (!p.version && ["anon", "free", "pro"].includes(p.id))) return "id";
  if (p.price_cents !== null && (!Number.isSafeInteger(p.price_cents) || p.price_cents < 0 || p.price_cents > 10000000)) return "price";
  if (p.access?.sandbox === true && !paidAccount(p)) return "sandbox";
  if (p.access?.sandbox_limit != null && (!paidAccount(p) || p.access.sandbox === false ||
      !positiveInt(p.access.sandbox_limit, 10))) return "sandbox-limit";
  for (const key of ["messages", "agent"]) {
    // The signed-out profile stores its daily credits in hundredths under « messages ».
    if (!Number.isInteger(p[key]) || p[key] < 0 || p[key] > 1000000) return key === "messages" && p.id === "anon" ? "credits" : key;
  }
  if (p.messages && p.agent > p.messages) return p.id === "anon" ? "credits" : "agent";
  return null;
}

export function assignable(plans, currentId) {
  return plans.filter(p => p.status === "active" && p.id !== currentId && p.id !== "anon" && p.tier !== "anon");
}

const hasAllowance = p => p.id !== "anon" && Number.isSafeInteger(p.credit_cents) && p.credit_cents >= 0;

export function monthlyPlans(data) {
  // The server sends its policy even when the price book cannot be read.
  // Older cloud catalogues only marked the plans with their credit amounts.
  return !!data?.monthly_policy || !!data?.plans?.some(hasAllowance);
}

// The signed-in account plan sets the price. A paid plan can inherit the Free access tier.
const paidAccount = plan => !!plan && !["anon","free"].includes(plan.id) && plan.tier !== "anon" &&
  validAmount(plan.price_cents);

// Keep the inherited value separate from an explicit override when editing.
export const defaultSandboxLimit = id => id === "max" ? 6 : id === "pro" ? 4 : 2;

export function cloudImageAccess(plan) {
  if (!paidAccount(plan)) return "unpaid";
  if (plan.access?.chat === false) return "chat-off";
  return plan.access?.images === 0 ? "off" : "on";
}

export function planAccess(plan) {
  const access = plan?.access || {};
  const flags = ["chat", "agent", "files", "studio", "office", "connectors"];
  return {
    max_reflexion: access.max_reflexion ?? "albatros",
    ...Object.fromEntries(flags.map(k => [k, access[k] ?? true])),
    sandbox: access.sandbox ?? null,
    sandbox_limit: access.sandbox_limit ?? null,
    images: plan?.id === "anon" ? null : access.images ?? null,
  };
}

export function subscriptions(data, { h, call, toast, failed, askConfirm, selectTab, shortDate, monthlyCredits, current, lang, refresh }) {
  if (!document.getElementById("subscriptions-style"))
    document.head.append(h("link", { id: "subscriptions-style", rel: "stylesheet", href: "/admin/assets/subscriptions.css" }));
  const en = lang === "en";
  const msg = (fr, eng) => en ? eng : fr;
  const locale = msg("fr-FR", "en-GB");
  const num = n => new Intl.NumberFormat(locale).format(n);
  const price = n => n == null ? msg("Tarif non défini", "Price not set")
    : new Intl.NumberFormat(locale, { style: "currency", currency: "EUR", minimumFractionDigits: n % 100 ? 2 : 0 })
      .format(n / 100) + msg(" / mois", " / month");
  const limit = n => n === 0 ? msg("Illimité", "Unlimited") : num(n);
  const count = n => n === 1 ? msg("1 compte", "1 account") : num(n) + msg(" comptes", " accounts");
  const labels = {
    messages: "Messages", agent: msg("Dont missions Agent", "Of which agent tasks"), active: msg("Comptes actifs", "Active accounts"),
  };
  const status = { active: msg("Active", "Active"), draft: msg("Brouillon", "Draft"), archived: msg("Archivée", "Archived") };
  const tiers = { free: "Free", pro: "Premium" };
  const levels = {
    colibri: msg("Instantané · Colibri", "Instant · Hummingbird"),
    hirondelle: msg("Rapide · Hirondelle", "Quick · Swallow"),
    faucon: msg("Précis · Faucon", "Precise · Falcon"),
    chouette: msg("Approfondi · Chouette", "Deep · Owl"),
    albatros: msg("Endurance · Albatros", "Endurance · Albatross"),
  };
  const permissions = {
    chat: msg("Chat hébergé", "Hosted chat"), agent: msg("Mode Agent", "Agent mode"),
    files: msg("Pièces jointes du chat", "Chat attachments"), studio: msg("Exécution Studio", "Studio runs"),
    office: msg("Agent Microsoft 365", "Microsoft 365 agent"), connectors: msg("Connecteurs du chat", "Chat connectors"),
  };
  const imageLabel = msg("Images par jour", "Daily images");
  const dedicated = msg("Sandbox dédiée", "Dedicated sandbox");
  const shared = msg("Atelier partagé", "Shared workspace");
  const paidOnly = msg("La sandbox dédiée est réservée aux offres payantes.", "Dedicated sandboxes require a paid plan.");
  const noChat = msg("Atelier indisponible tant que le chat est désactivé.", "The workspace is unavailable while chat is disabled.");
  const workspace = p => p.access?.chat === false ? msg("Atelier désactivé", "Workspace disabled")
    : !paidAccount(p) || p.access?.sandbox === false ? shared
    : dedicated + (p.access?.sandbox === true ? "" : " · auto") + " · " +
      (p.access?.sandbox_limit ?? defaultSandboxLimit(p.id)) + msg(" par compte", " per account");
  const defaultLabel = msg("Par défaut", "Default");
  const permissionKeys = anon => Object.keys(permissions).filter(k => !anon || k !== "office");
  const maxLevel = msg("Réflexion maximale", "Maximum reasoning");
  const nameOf = p => p.id === "anon" ? msg("Non connecté", "Signed out") : p.name;
  const cancel = msg("Annuler", "Cancel");
  const save = msg("Enregistrer", "Save");
  const contractTerms = msg("Les prix et crédits des forfaits payants changent pour les nouvelles souscriptions. Les contrats en cours conservent leurs conditions.",
    "Price and credit changes on paid plans apply to new subscriptions. Existing contracts keep their terms.");
  const noCharge = msg("Tarifs indicatifs. Aucun paiement ne sera déclenché.", "Prices are indicative. No payment will be taken.");
  const errors = {
    missing_provider_rate: msg("Ajoutez ou réactivez le tarif du fournisseur sélectionné dans Modèles → Bird35B avant de publier.",
      "Add or enable a rate for the selected provider in Models → Bird35B before publishing."),
    conflict: msg("Cette offre a changé. Actualisez les données avant de réessayer.", "This plan changed. Refresh the data before retrying."),
    catalogue_price: msg("Le prix public a changé. Actualisez les offres avant de réessayer.",
      "The public price changed. Refresh the plans before retrying."),
    in_use: msg("Réaffectez les comptes concernés avant de changer de niveau ou de retirer cette offre.",
      "Reassign the accounts on this plan before changing its tier or retiring it."),
    invalid: msg("Vérifiez les valeurs saisies.", "Check the values you entered."),
    not_found: msg("Cette offre ou ce compte n’existe plus.", "This plan or account no longer exists."),
    unavailable: msg("Le catalogue est indisponible.", "The catalogue is unavailable."),
  };
  const button = (text, onclick, cls = "btn-outline", attrs = {}) =>
    h("button", { class: "btn " + cls, type: "button", text, onclick, ...attrs });
  const note = text => h("p", { class: "sub-note", text });
  const label = (text, control) => h("label", { class: "field" }, [text, control]);
  const select = (id, value, items, disabled = false) => h("select", { id, disabled },
    items.map(([v, text]) => h("option", { value: v, text, selected: v === value })));
  const quotas = p => h("dl", { class: "sub-quotas" }, ["messages", "agent"].map(k =>
    h("div", {}, [h("dt", { text: labels[k] }), h("dd", { text: limit(p[k]) })])));
  const monthly = monthlyPlans(data);
  const dailyPlan = p => !monthly || p?.id === "anon";
  // A visitor's day is an allowance in credits, held in hundredths with the profile.
  const guestCredits = p => p.messages === 0 ? msg("Crédits illimités", "Unlimited credits")
    : num(p.messages / 100) + (p.messages < 200 ? msg(" crédit par jour", " credit a day") : msg(" crédits par jour", " credits a day"));
  const summary = p => {
    const parts = [nameOf(p), price(p.price_cents)];
    if (p.id === "anon") parts.push(guestCredits(p));
    else if (dailyPlan(p)) {
      parts.push(msg("Messages par jour ", "Daily messages ") + limit(p.messages), labels.agent + " " + limit(p.agent));
    }
    return parts.join(" · ");
  };

  function accessSummary(p, tracked = monthly) {
    const anon = p.id === "anon";
    const a = planAccess(p);
    const off = permissionKeys(anon).filter(k => !a[k]).map(k => permissions[k]);
    const parts = [workspace(p), maxLevel + " " + levels[a.max_reflexion]];
    if (!anon && tracked) {
      if (cloudImageAccess(p) === "on") parts.push(msg(`${IMAGE_PUBLIC_NAME} autorisé`, `${IMAGE_PUBLIC_NAME} allowed`));
      else off.push(IMAGE_PUBLIC_NAME);
    } else if (!anon) parts.push(imageLabel + " " + (a.images ?? defaultLabel));
    if (off.length) parts.push(msg("Accès désactivés — ", "Disabled access — ") + off.join(", "));
    return parts.join(" · ");
  }

  function trend(days, today, personal = false) {
    const keys = personal ? ["messages", "agent"] : Object.keys(labels);
    const stats = h("dl", { class: "sub-today" }, keys.map(k =>
      h("div", {}, [h("dt", { text: labels[k] }), h("dd", { text: num(today[k]) })])));
    const chart = h("section", { class: "sub-trend" }, [h("h3", { text: msg("Aujourd’hui", "Today") }), stats]);
    if (!days.length) return chart;
    const scale = Math.max(1, ...days.map(d => d.messages));
    const graph = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    graph.setAttribute("viewBox", "0 0 " + days.length * 20 + " 100");
    graph.setAttribute("preserveAspectRatio", "none");
    graph.setAttribute("aria-hidden", "true");
    days.forEach((day, i) => {
      for (const key of ["messages", "agent"]) {
        if (!day[key]) continue;
        const bar = document.createElementNS(graph.namespaceURI, "rect");
        const size = Math.max(1, 100 * day[key] / scale);
        for (const [k,v] of Object.entries({ x: i * 20 + 3, y: 100 - size, height: size, width: 14, rx: 2, class: key }))
          bar.setAttribute(k, v);
        graph.append(bar);
      }
    });
    const daily = h("table", {}, [
      h("thead", {}, h("tr", {}, [h("th", { text: "Date", scope: "col" }),
        ...keys.map(k => h("th", { text: labels[k], scope: "col" }))])),
      h("tbody", {}, days.slice().reverse().map(d => h("tr", {}, [
        h("th", { text: shortDate(d.day, lang), scope: "row" }), ...keys.map(k => h("td", { text: num(d[k]) })),
      ]))),
    ]);
    chart.append(h("div", { class: "sub-plot" }, [graph,
      h("div", { class: "sub-axis" }, [days[0], days.at(-1)].map(d => h("span", { text: shortDate(d.day, lang) }))),
    ]), h("details", {}, [h("summary", { text: msg("Détail des 30 derniers jours", "Last 30 days in detail") }),
      h("div", { class: "sub-days", tabindex: "0" }, daily)]));
    return chart;
  }

  function modal(title, back) {
    const dlg = h("dialog", { class: "dialog sub-dialog", "aria-labelledby": "sub-title" });
    const form = h("form", {}, h("h2", { id: "sub-title", text: title }));
    const error = h("p", { class: "error", role: "alert", hidden: true });
    const close = button(cancel, () => dlg.close(), "btn-quiet");
    const submit = button(save, null, "btn-primary", { type: "submit", id: "sub-save" });
    const actions = h("div", { class: "dialog-actions" }, [close, submit]);
    let busy = false;
    function showError(text) {
      error.textContent = text;
      error.hidden = false;
      error.scrollIntoView({ block: "nearest" });
    }
    function reject(r) {
      if (r.status === 401) {
        dlg.close();
        return failed(r);
      }
      showError(errors[r.code] || msg("Opération non confirmée. Réessayez.", "Couldn’t confirm the change. Try again."));
    }
    function saving(on) {
      busy = submit.disabled = close.disabled = on;
      form.inert = on;
      dlg.setAttribute("aria-busy", String(on));
    }
    dlg.addEventListener("cancel", e => { if (busy) e.preventDefault(); });
    dlg.addEventListener("close", () => {
      dlg.remove();
      if (back.isConnected) back.focus();
    }, { once: true });
    dlg.append(form);
    document.body.append(dlg);
    return { dlg, form, error, close, submit, actions, showError, reject, saving };
  }

  function accessEditor(seed, form, id, euro) {
    const anon = seed?.id === "anon";
    const initial = planAccess(seed);
    const section = h("details", { class: "sub-access" },
      h("summary", { text: msg("Accès et réflexion", "Access and reasoning") }));
    const level = select("sub-reasoning", initial.max_reflexion, Object.entries(levels));
    const toggles = h("div", { class: "sub-toggles" });
    const controls = permissionKeys(anon).map(key => {
      const box = h("input", { id: "sub-allow-" + key, type: "checkbox", checked: initial[key] });
      toggles.append(h("label", {}, [box, permissions[key]]));
      return [key, box];
    });
    const hosted = toggles.querySelector("#sub-allow-chat");
    let mode = initial.sandbox == null ? "auto" : initial.sandbox ? "dedicated" : "shared";
    const sandbox = select("sub-sandbox", mode, [
      ["auto", msg("Automatique", "Automatic")], ["dedicated", dedicated], ["shared", shared],
    ]);
    const hint = note("");
    hint.id = "sub-sandbox-help";
    sandbox.setAttribute("aria-describedby", hint.id);
    const capacity = select("sub-sandbox-limit", String(initial.sandbox_limit ?? ""), [
      ["", defaultLabel], ...Array.from({ length:10 }, (_, i) => [String(i+1), String(i+1)]),
    ]);
    const capacityField = label(msg("Machines simultanées par compte", "Concurrent machines per account"), capacity);
    const eligible = () => !anon && paidAccount({ id:id.value, price_cents:priceCents(euro.value) });
    const syncWorkspace = event => {
      if (event?.target === sandbox) mode = sandbox.value;
      sandbox.disabled = !eligible();
      sandbox.value = sandbox.disabled ? "shared" : mode;
      capacityField.hidden = capacity.disabled = sandbox.value === "shared";
      capacity.options[0].textContent = defaultLabel + " · " + defaultSandboxLimit(id.value);
      hint.textContent = !hosted.checked ? noChat : sandbox.disabled ? paidOnly :
        mode === "auto" ? msg("Sandbox dédiée pour les offres payantes, atelier partagé pour les autres.",
          "Paid plans get a dedicated sandbox. Other plans use the shared workspace.")
        : mode === "dedicated" ? msg("Chaque projet utilise une machine virtuelle dédiée.",
          "Each project uses a dedicated virtual machine.")
        : msg("Les projets utilisent l’atelier partagé, sans machine dédiée.",
          "Projects use the shared workspace without a dedicated machine.");
    };
    form.append(h("fieldset", { class:"sub-machines sub-fields" }, [
      h("legend", { text:msg("Machines privées", "Private machines") }),
      label(msg("Environnement", "Environment"), sandbox), capacityField, hint,
    ]));
    form.addEventListener("input", syncWorkspace);
    syncWorkspace();
    section.append(label(maxLevel, level), note(msg("Le chat peut utiliser ce niveau et tous les niveaux inférieurs.",
      "Chat can use this level and all lower levels.")), toggles);
    let imageValue = () => null;
    if (!anon && monthly) {
      // Positive legacy values already mean permission in credit mode. Leave them
      // intact on unrelated edits. Explicit choices use null (allowed) or 0 (off).
      let permission = initial.images;
      const chat = toggles.querySelector("#sub-allow-chat");
      const images = h("input", { id:"sub-allow-images", type:"checkbox", "aria-describedby":"sub-images-help" });
      const help = note("");
      help.id = "sub-images-help";
      const sync = () => {
        const state = cloudImageAccess({ id:id.value, price_cents:priceCents(euro.value),
          access:{ chat:chat.checked, images:permission } });
        images.disabled = state === "unpaid" || state === "chat-off";
        images.checked = state === "on";
        help.textContent = state === "unpaid" ? msg(`${IMAGE_PUBLIC_NAME} est réservé aux offres payantes.`, `${IMAGE_PUBLIC_NAME} requires a paid plan.`)
          : state === "chat-off" ? msg(`Activez le chat hébergé pour autoriser ${IMAGE_PUBLIC_NAME}.`, `Enable hosted chat to allow ${IMAGE_PUBLIC_NAME}.`)
          : msg("Les créations et retouches utilisent les crédits mensuels de l’offre.",
            "Image generation and edits use the plan’s monthly credits.");
      };
      toggles.append(h("label", {}, [images, msg(`${IMAGE_PUBLIC_NAME} · Création et retouche`, `${IMAGE_PUBLIC_NAME} · Generate and edit images`)]));
      section.append(help);
      form.addEventListener("input", event => {
        if (event.target === images) permission = images.checked ? null : 0;
        sync();
      });
      sync();
      imageValue = () => permission;
    } else if (!anon) {
      const images = h("input", { id: "sub-images", type: "number", min: 0, max: 1000, inputmode: "numeric",
        value: initial.images ?? "", placeholder: defaultLabel });
      images.addEventListener("invalid", () => { section.open = true; });
      section.append(label(imageLabel, images), note(msg("0 interdit les images. Laissez vide pour utiliser la limite de l’installation.",
        "0 blocks images. Leave blank for the installation default.")));
      imageValue = () => images.value !== "" ? images.valueAsNumber : null;
    }
    return { section, values: () => ({ ...initial, max_reflexion: level.value,
      ...Object.fromEntries(controls.map(([key, box]) => [key, box.checked])),
      sandbox: mode === "shared" ? false : mode === "dedicated" && eligible() ? true : null,
      sandbox_limit: capacity.disabled || !capacity.value ? null : Number(capacity.value),
      images: imageValue() }) };
  }

  function edit(back, seed, proposal) {
    const existing = seed?.version > 0;
    const live = existing && seed.status === "active";
    const anon = seed?.id === "anon";
    const locked = existing && (anon || seed.members > 0 || ["free", "pro"].includes(seed.id));
    const { dlg, form, error, submit, actions, reject, showError, saving } = modal(
      anon ? nameOf(seed) : existing ? msg("Modifier l’offre", "Edit plan") : msg("Créer une offre", "Create plan"), back);
    const input = (id, value, attrs) => h("input", { id: "sub-" + id, autocomplete: "off", value, ...attrs });
    const name = input("name", seed?.name || "", { required: true, maxlength: 50 });
    const id = input("id", seed?.id || "", { required: true, maxlength: 24, disabled: existing, spellcheck: "false" });
    let custom = !!seed;
    id.oninput = () => { custom = true; };
    name.oninput = () => { if (!custom) id.value = planId(name.value); };
    const chooseTier = proposal && !existing;
    const tier = chooseTier
      ? select("sub-tier", "", [["", msg("Choisir…", "Choose…")], ...Object.entries(tiers)])
      : select("sub-tier", seed?.tier || "free", Object.entries(tiers), locked);
    if (chooseTier) tier.required = true;
    const mode = select("sub-status", seed?.status || "draft", states.map(k => [k, status[k]]), locked);
    const amount = proposal?.price_cents ?? seed?.price_cents;
    const euro = input("price", amount == null ? "" : String(amount / 100).replace(".", msg(",", ".")),
      { inputmode: "decimal", placeholder: msg("Non défini", "Not set") });
    const cap = key => input(key, seed?.[key] ?? "", { type: "number", min: 0, max: 1000000, required: true });
    const daily = dailyPlan(seed);
    const messages = anon ? input("credits", String(seed.messages / 100).replace(".", msg(",", ".")),
      { inputmode: "decimal", required: true, maxlength: 8 }) : daily && cap("messages");
    const agent = daily && !anon && cap("agent");
    if (anon) messages.addEventListener("input", () => { error.hidden = true; });
    if (proposal) form.append(note(existing
      ? msg("Prix BirdCloud prérempli. Prix actuel de l’offre ", "BirdCloud price prefilled. Current account plan price ") + price(seed.price_cents) + "."
      : msg("Prix BirdCloud prérempli. Choisissez les accès de cette offre. Aucun compte ne lui sera attribué.",
        "BirdCloud price prefilled. Choose access for this plan. No account will be assigned.")));
    if (anon) form.append(note(msg("Ces limites s’appliquent aux visiteurs sans connexion. Cette offre ne peut pas être attribuée à un compte.",
      "These limits apply to visitors who are signed out. This plan cannot be assigned to an account.")));
    else form.append(
      h("div", { class: "sub-fields" }, [
        label(msg("Nom", "Name"), name), label(msg("Identifiant", "ID"), id),
        label(msg("Niveau d’accès", "Access tier"), tier), label(msg("État", "Status"), mode),
      ]),
      label(msg("Prix mensuel du compte (€ TTC)", "Monthly account price (€ incl. VAT)"), euro), note(contractTerms), note(noCharge));
    if (!anon) {
      let dirty = false, draft = euro.value;
      const link = button(msg("Modifier le prix dans BirdCloud", "Edit price in BirdCloud"), async () => {
        const pick = document.getElementById("quick-plan");
        if (!pick || ![...pick.options].some(o => o.value === id.value)) return showError(errors.unavailable);
        if (dirty && !await askConfirm({ title: msg("Quitter cette offre ?", "Leave this plan?"),
          body: msg("Les modifications non enregistrées seront perdues.", "Unsaved edits will be lost."),
          ok: msg("Quitter", "Leave") })) return;
        if (!current() || !dlg.open) return;
        pick.value = id.value;
        pick.dispatchEvent(new Event("change"));
        dlg.close();
        document.getElementById("quick-public")?.click();
      }, "btn-outline", { id:"sub-price-link", "aria-haspopup":"dialog" });
      euro.parentElement.after(link);
      function syncPrice(event) {
        if (event) dirty = true;
        const published = data.catalogue_prices?.[id.value];
        const managed = mode.value === "active" && Number.isSafeInteger(published);
        if (!euro.disabled) draft = euro.value;
        if (managed) euro.value = String(published / 100).replace(".", msg(",", "."));
        else if (euro.disabled) euro.value = draft;
        euro.disabled = managed;
        link.hidden = !managed;
      }
      form.addEventListener("input", syncPrice);
      syncPrice();
    }
    const tracked = existing && hasAllowance(seed);
    if (tracked) {
      form.append(h("div", { class:"sub-plan-budget" }, [h("strong", { text:allowance(seed) }),
        note(msg("Ajustez les crédits séparément depuis la carte de l’offre.",
          "Edit credits separately on the plan card."))]));
    }
    if (locked && !anon) form.append(note(seed.members ? msg("Le niveau et l’état sont verrouillés tant que des comptes utilisent cette offre.",
      "The tier and status are locked while accounts use this plan.") : msg("Le niveau et l’état de cette offre sont fixes.", "This plan’s tier and status are fixed.")));
    const access = accessEditor(seed, form, id, euro);
    form.append(access.section);
    if (anon) form.append(h("fieldset", { class: "sub-fields" }, [
      h("legend", { text: msg("Limites quotidiennes", "Daily limits") }),
      label(msg("Crédits par jour", "Credits per day"), messages),
      note(msg("0 signifie sans limite. Deux décimales au plus. Les crédits reviennent chaque jour à minuit ; le mode Agent les utilise comme tout autre échange.",
        "0 means unlimited. Up to two decimal places. Credits come back every day at midnight; Agent mode uses them like any other turn.")),
    ]));
    else if (daily) form.append(h("fieldset", { class: "sub-fields" }, [
      h("legend", { text: msg("Limites quotidiennes", "Daily limits") }),
      label(labels.messages, messages), label(labels.agent, agent),
      note(msg("0 signifie sans limite. Chaque mission compte aussi comme un message.",
        "0 means unlimited. Each task also counts as a message.")),
    ]));
    form.append(error, actions);
    form.onsubmit = async e => {
      e.preventDefault();
      if (submit.disabled || !current()) return;
      const body = { id: id.value, name: name.value.trim(), price_cents: priceCents(euro.value), tier: anon ? "anon" : tier.value,
        // These keys are required by the stored plan schema even in credits mode.
        messages: anon ? priceCents(messages.value) : daily ? messages.valueAsNumber : seed?.messages ?? 0,
        // The signed-out profile has no count of tasks: credits are its only limit (0 = none).
        agent: anon ? 0 : daily ? agent.valueAsNumber : seed?.agent ?? 0, status: mode.value, version: seed?.version || 0,
        access: access.values() };
      if (!existing && data.plans.some(p => p.id === body.id)) {
        showError(msg("Cet identifiant existe déjà.", "This ID is already in use."));
        id.focus();
        return;
      }
      const problem = validatePlan(body);
      if (problem) {
        showError({
          id: msg("Utilisez des minuscules, chiffres et _ en commençant par une lettre.", "Start with a lowercase letter, then use lowercase letters, digits or _."),
          price: msg("Indiquez un prix entre 0 et 100 000 € avec deux décimales au maximum.", "Enter a price from €0 to €100,000 with up to two decimal places."),
          sandbox: paidOnly,
          "sandbox-limit": msg("Choisissez entre 1 et 10 sandbox simultanées.", "Choose between 1 and 10 concurrent sandboxes."),
          agent: msg("Les missions ne peuvent pas dépasser le nombre de messages.", "The task limit can’t exceed the message limit."),
          credits: msg("Indiquez des crédits entre 0 et 10 000, avec deux décimales au plus.",
            "Enter credits from 0 to 10,000, with up to two decimal places."),
        }[problem] || errors.invalid);
        form.querySelector("#sub-" + problem)?.focus();
        return;
      }
      if (live || body.status === "active") {
        const impact = live && !anon ? count(seed.members) + msg(" sur cette offre. ", " on this plan. ") : "";
        if (!await askConfirm({ primary: true, title: msg("Appliquer ces changements ?", "Apply these changes?"),
          body: impact + (tracked ? allowance(seed) + msg(" · inchangés. ", " · unchanged. ") : "") +
            summary(body) + " · " + status[body.status] + ". " + accessSummary(body) + ". " + (live && !anon ? contractTerms + " " : "") + noCharge, ok: save })) return;
      }
      if (!current() || !dlg.open) return;
      saving(true);
      const r = await call("/api/admin/subscriptions", { method: "POST", body });
      saving(false);
      if (!r.ok || !r.data?.ok || r.data.plan?.id !== body.id ||
          (r.data.plan.access?.sandbox ?? null) !== body.access.sandbox ||
          (r.data.plan.access?.sandbox_limit ?? null) !== body.access.sandbox_limit) return reject(r);
      dlg.close();
      toast(msg("Offre enregistrée.", "Plan saved."));
      refresh("sub-edit-" + body.id);
    };
    dlg.showModal();
  }

  const policyLabel = {
    check:msg("Le chat vérifie le solde avant chaque demande.", "Chat checks the balance before each request."),
    estimate:msg("Le solde est indicatif pour Bird35B. Les modèles externes exigent un solde positif.",
      "The balance is indicative for Bird35B. Other models require a positive balance."),
    unavailable:msg("Suivi mensuel indisponible sur ce serveur.", "Monthly tracking is unavailable on this server."),
  }[data?.monthly_policy];
  const creditNumber = micros => new Intl.NumberFormat(locale, { maximumFractionDigits:6 }).format(micros / 1e6);
  const credits = micros => creditNumber(micros) + msg(" crédits Bird", " Bird credits");
  const allowance = p => credits(p.credit_cents * 10000) + msg("/mois", "/month");
  const dailyDetails = (title, content) => h("details", { class:"sub-daily" }, [h("summary", { text:title }), content]);
  // Historical receipts keep their route keys. A provider switch does not rename the product.
  const birdRouteName = id => id === "bird35" ? "Bird35B · Inference Endpoint" :
    id === "bird-factory" ? "Bird35B · Hugging Face" : "";
  const rateName = m => birdRouteName(m.id) || m.label || m.id;
  const creditId = id => birdRouteName(id) || ({
    "ext-qwen35-397b":"Qwen3.5 397B",
    "gpt-oss-120b":"GPT-OSS 120B", "deepseek-v41-flash":"DeepSeek V4.1 Flash",
    "qwen3-coder":"Qwen3 Coder", "qwen3-vl":"Qwen3 VL", "deepseek-v4-pro":"DeepSeek V4 Pro",
    "mimo-v26-pro":"MiMo V2.6 Pro"})[id] || id;

  function breakdown(c) {
    const valid = n => Number.isSafeInteger(n) && n >= 0;
    const nf = new Intl.NumberFormat(locale, { maximumFractionDigits:6 });
    const credit = n => nf.format(n / 1e6);
    if (!Array.isArray(c.models) || c.models.some(m => typeof m?.id !== "string" ||
        ![m.measured, m.incomplete, m.prompt_tokens, m.completion_tokens, m.amount_micros].every(valid)) ||
        ![c.images, c.image_unknown, c.image_amount_micros].every(valid) || c.image_unknown > c.images) {
      return note(msg("Détail indisponible.", "Breakdown unavailable."));
    }
    return h("section", { class:"credit-detail" }, [
      h("h3", { text:msg("Crédits par modèle", "Credits by model") }),
      note(msg("Chaque modèle utilise les crédits du mois à son tarif. Les montants sont estimés.",
        "Each model draws from the monthly allowance at its own rate. Amounts are estimates.")),
      c.models.length ? h("ul", {}, c.models.map(m => h("li", {}, [
        h("div", { class:"sub-row" }, [h("strong", { text:creditId(m.id) }), h("strong", { text:credit(m.amount_micros) })]),
        note(num(m.prompt_tokens) + (m.prompt_tokens === 1 ? msg(" jeton en entrée · ", " input token · ")
          : msg(" jetons en entrée · ", " input tokens · ")) + num(m.completion_tokens) +
          msg(" en sortie", m.completion_tokens === 1 ? " output token" : " output tokens")),
        note(num(m.measured) + msg(m.measured === 1 ? " relevé complet" : " relevés complets", " measured") +
          (m.incomplete ? " · " + num(m.incomplete) + msg(m.incomplete === 1 ? " incomplet" : " incomplets", " incomplete") : "")),
      ]))) : note(msg("Aucun relevé ce mois-ci.", "No records this month.")),
      c.images > 0 && h("div", { class:"credit-images" }, [
        h("div", { class:"sub-row" }, [
          h("span", { text:msg(`Dont ${IMAGE_PUBLIC_NAME} · `, `Includes ${IMAGE_PUBLIC_NAME} · `) + num(c.images) + (c.images === 1 ? " image" : " images") }),
          h("strong", { text:credit(c.image_amount_micros) }),
        ]),
        c.image_unknown > 0 && note(msg("Coût inconnu pour ", "Unknown cost for ") + num(c.image_unknown) +
          (c.image_unknown === 1 ? " image." : " images.")),
      ]),
      c.images > 0 && note(msg("Les images et retouches sont déjà incluses dans les montants par modèle.",
        "Images and edits are already included in the model totals.")),
    ]);
  }

  async function usage(user, back) {
    const { dlg, form, error, actions, close, submit, reject, saving } = modal(msg("Consommation", "Usage"), back);
    const loading = h("p", { role: "status", text: msg("Chargement…", "Loading…") });
    close.textContent = msg("Fermer", "Close");
    submit.hidden = true;
    form.append(note(user.email), loading, error, actions);
    dlg.showModal();
    const path = "/api/admin/users/" + encodeURIComponent(user.id);
    const r = await call(path + "/usage");
    if (!dlg.open || !current()) return dlg.close();
    loading.remove();
    const plan = r.data?.plan, days = r.data?.daily;
    const tracked = monthly || "credits" in user ||
      (r.data && typeof r.data === "object" && "credits" in r.data);
    if (!r.ok || !r.data?.ok || !plan?.id || (!tracked && (!Array.isArray(days) || !days.length))) return reject(r);
    const selectable = assignable(data.plans, plan.id);
    const pick = select("sub-assignment", plan.id, [plan, ...selectable].map(p => [p.id, p.name]));
    const recap = h("div", { class: "sub-selected" });
    const selected = () => selectable.find(p => p.id === pick.value);
    // History and catalogue are separate reads. For the current plan prefer the balance
    // in the actual statement. A prospective change only has a catalogue allowance.
    const totals = tracked && monthlyCredits(r.data.credits, true, plan.id);
    const validBalance = tracked && totals.classList.contains("credit-summary");
    const monthlyTerms = target => {
      const currentPlan = target.id === plan.id;
      const included = currentPlan
        ? validBalance && credits(r.data.credits.included_micros)
        : hasAllowance(target) && credits(target.credit_cents * 10000);
      return [price(target.price_cents), included || msg("Crédits indisponibles", "Credits unavailable")].join(" · ");
    };
    pick.onchange = () => {
      const next = selected();
      submit.disabled = !next;
      const target = next || plan;
      recap.replaceChildren(note(tracked ? monthlyTerms(target) : summary(target)), note(workspace(target)));
      // Keep the new terms above the sticky confirmation buttons on small screens.
      if (next && recap.getBoundingClientRect().bottom > actions.getBoundingClientRect().top)
        recap.scrollIntoView({ block:"center" });
    };
    submit.textContent = msg("Changer d’offre", "Change plan");
    submit.hidden = false;
    pick.onchange();
    if (tracked) {
      form.insertBefore(totals, error);
      if (validBalance) form.insertBefore(breakdown(r.data.credits), error);
    }
    if (Array.isArray(days) && days.length) {
      const chart = trend(days, days.at(-1), true);
      form.insertBefore(tracked ? dailyDetails(msg("Activité quotidienne", "Daily activity"), chart) : chart, error);
    }
    form.insertBefore(label(msg("Abonnement", "Subscription"), pick), error);
    form.insertBefore(recap, error);
    form.onsubmit = async e => {
      e.preventDefault();
      const next = selected();
      if (!next || submit.disabled || !current()) return;
      if (!await askConfirm({ primary: true, title: msg("Changer l’offre de ce compte ?", "Change this account’s plan?"),
        body: user.email + " · " + plan.name + " → " + (tracked ? next.name + " · " + monthlyTerms(next) : summary(next))
          + ". " + accessSummary(next, tracked) + ". " +
          msg("Les accès personnalisés seront réinitialisés selon la nouvelle offre. ", "Custom access will reset to the new plan’s defaults. ") + noCharge, ok: submit.textContent })) return;
      if (!current() || !dlg.open) return dlg.close();
      saving(true);
      const result = await call(path + "/subscription", { method: "POST", body: { plan_id: next.id, previous: plan.id } });
      saving(false);
      if (!result.ok || !result.data?.ok || result.data.plan?.id !== next.id) return reject(result);
      dlg.close();
      toast(msg("Abonnement mis à jour.", "Subscription updated."));
      refresh(back.id);
    };
  }

  function account(user) {
    const plan = data.plans.find(p => p.id === user.plan_id);
    if (!plan || plan.id === "anon") return null;
    return button(plan.name + msg(" · Détails", " · Usage"), e => usage(user, e.currentTarget), "btn-quiet sub-user", {
      id: "sub-user-" + user.id, "aria-haspopup": "dialog",
      "aria-label": user.email + " · " + plan.name + msg(" · Consommation et offre", " · Usage and plan"),
    });
  }

  const modelSlots = new Map(), budgetSlots = new Map();
  function planBudget(plan, adjust) {
    const slot = budgetSlots.get(plan.id);
    if (!slot) return;
    if (plan.id === "anon") {
      return slot.replaceChildren(h("strong", { text: guestCredits(plan) }));
    }
    if (!hasAllowance(plan)) {
      if (!monthly) return slot.replaceChildren(quotas(plan));
      return slot.replaceChildren(note(msg("Crédits mensuels indisponibles pour cette offre.", "Monthly credits unavailable for this plan.")));
    }
    slot.replaceChildren(h("div", { class:"sub-plan-budget" }, [
      h("strong", { class:"sub-allowance", text:allowance(plan) }),
      adjust && button(msg("Ajuster les crédits", "Edit credits"), e => adjust(e.currentTarget), "btn-quiet",
        { id:"sub-credits-" + plan.id, "aria-haspopup":"dialog",
          "aria-label":msg("Ajuster les crédits de ", "Edit credits for ") + nameOf(plan) }),
    ]));
  }

  function creditRates(book, plan) {
    const rows = book.models.filter(m => includedOnPlan(book, m, plan.id));
    return h("details", { class:"sub-daily" }, [
      h("summary", { text:msg("Crédits débités par modèle", "Credits used by model") }),
      note(msg("Débit de l’enveloppe pour un million de jetons.", "Credits deducted per million tokens.")),
      h("dl", { class:"sub-quotas sub-credit-rates" }, rows.map(m => h("div", {}, [
        h("dt", { text:rateName(m) }), h("dd", { text:creditNumber(m.input_micros) + msg(" en entrée", " in") +
          " · " + creditNumber(m.output_micros) + msg(" en sortie", " out") +
          (m.cached_input_micros ? " · " + creditNumber(m.cached_input_micros) + msg(" en cache", " cached") : "") }),
      ]))),
      h("a", { href:"/admin/images", target:"_blank", rel:"noopener noreferrer", class:"sub-note",
        title:msg("Ouvrir dans un nouvel onglet", "Open in a new tab"),
        text:msg(`${IMAGE_PUBLIC_NAME} · Tarifs des images et retouches`, `${IMAGE_PUBLIC_NAME} · Image and edit rates`) }),
    ]);
  }
  function planPicker(book, plan, back, configured) {
    const { dlg, form, actions, submit, error, reject, showError, saving } =
      modal(msg("Modèles de l’offre", "Plan models") + " · " + nameOf(plan), back);
    const models = book.models.filter(m => !birdRouteName(m.id));
    const group = h("div", { class:"sub-model-options" }, [
      h("div", { class:"sub-model-option" }, [
        h("strong", { text:"Bird35B" }), h("span", { class:"sub-status active", text:msg("Inclus", "Included") }),
      ]),
    ]);
    const controls = models.map(m => {
      const selected = includedOnPlan(book, m, plan.id);
      const unconfigured = m.provider && Array.isArray(configured) && !configured.includes(m.id);
      const box = h("input", { type:"checkbox", id:"sub-model-" + m.id, checked:selected, disabled:unconfigured && !selected });
      const provider = m.provider === "hf" ? "Hugging Face" : m.provider === "ovh" ? "OVHcloud" : "";
      const detail = [provider, m.remote_model].filter(Boolean).join(" · ");
      const warning = unconfigured ? msg("Fournisseur à configurer", "Set up the provider") :
        !m.enabled ? msg("Cocher pour réactiver sur cette offre uniquement", "Select to reactivate for this plan only") : "";
      group.append(h("label", { class:"sub-model-option" }, [
        h("span", {}, [h("strong", { text:m.label }), detail && note(detail), warning && note(warning)]), box,
      ]));
      return { m, box, selected };
    });
    const update = () => { submit.disabled = !controls.some(row => row.box.checked !== row.selected); };
    form.append(note(book.published ? msg("Chaque modèle utilise le solde mensuel de cette offre.",
      "Each model draws on this plan’s monthly allowance.") : msg("Cette grille est en brouillon.", "This catalogue is a draft.")),
      group, error, actions);
    form.addEventListener("change", update);
    update();
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled || !current()) return;
      const changes = controls.filter(row => row.box.checked !== row.selected);
      const models = controls.filter(row => row.box.checked).map(row => row.m.id);
      if (!changes.length || !await askConfirm({
        primary:true, ok:save, title:msg("Modifier les modèles de ", "Change models for ") + nameOf(plan) + " ?",
        body:changes.map(({ m, box }) => (box.checked ? msg("Ajouter ", "Add ") : msg("Retirer ", "Remove ")) +
          m.label).join(" · ") + ". " + msg("Le prix et les autres offres restent inchangés.",
          "The price and other plans stay the same."),
      }) || !current() || !dlg.open) return;
      saving(true);
      const r = await call("/api/admin/birdcloud/plans/" + plan.id + "/models", {
        method:"POST", body:{ version:book.version, models },
      });
      if (!current() || !dlg.open) return;
      saving(false);
      if (r.status === 409) {
        showError(msg("La grille a changé. Vérifiez la nouvelle version avant de modifier cette offre.",
          "The catalogue changed. Review the new version before editing this plan."));
        const reload = button(msg("Revoir la grille", "Review catalogue"), () => { dlg.close(); refresh(back.id); });
        submit.replaceWith(reload);
        reload.focus();
        return;
      }
      if (!r.ok) return reject(r);
      if (!r.data?.ok || !confirmedSelection(book, r.data.pricing, plan.id, models))
        return showError(msg("Enregistrement non confirmé. Votre sélection est conservée.",
          "Save not confirmed. Your selection is still here."));
      dlg.close();
      toast(msg("Modèles enregistrés pour ", "Models saved for ") + nameOf(plan));
      refresh(back.id);
    };
    dlg.showModal();
  }

  function showPlanModels(book, configured, adjust) {
    for (const plan of data.plans) {
      const slot = modelSlots.get(plan.id);
      const bundle = book.plans.find(p => p.id === plan.id);
      if (!slot || !bundle) continue;
      if (monthly && plan.id !== "anon") {
        if (book.published) {
          // The pricing API owns monthly credits. An account card may predate a price book change.
          plan.credit_cents = bundle.credit_cents;
          planBudget(plan, back => adjust(plan, bundle, back));
        } else {
          delete plan.credit_cents;
          budgetSlots.get(plan.id)?.replaceChildren(note(msg("Grille en brouillon", "Draft catalogue")));
        }
      }
      const selected = book.models.filter(m => !birdRouteName(m.id) && includedOnPlan(book, m, plan.id));
      const names = ["Bird35B", ...selected.map(m => m.label)];
      const missing = selected.filter(m => m.provider && Array.isArray(configured) && !configured.includes(m.id));
      const pick = button(msg("Choisir les modèles", "Choose models"),
        e => planPicker(book, plan, e.currentTarget, configured), "btn-outline",
        { id:"sub-models-" + plan.id, "aria-haspopup":"dialog",
          "aria-label":msg("Choisir les modèles de ", "Choose models for ") + nameOf(plan) });
      slot.replaceChildren(h("div", { class:"sub-model-tags" }, names.map(text => h("span", { text }))),
        ...missing.map(m => note(m.label + msg(" · Fournisseur à configurer", " · Set up the provider"))), pick);
    }
  }

  // The BirdCloud price book is independent of the quotas granted to individual accounts.
  const costLabel = msg("Achat HT (€)", "Cost excl. VAT (€)");
  const saleLabel = msg("Vente (crédits)", "Sale (credits)");
  const rateSummary = (cost, rate) => creditNumber(cost) + msg(" € HT / ", " € excl. VAT / ") + credits(rate);
  const changedRates = msg("Tarifs ou fournisseur modifiés ailleurs. Fermez puis actualisez avant de réessayer.",
    "Rates or provider changed elsewhere. Close and refresh before retrying.");
  const targetPercent = DEFAULT_MARGIN_BPS / 100;
  const imageRateHint = msg("Indiquez les deux montants entre 0,000001 et 100.",
    "Enter both amounts from 0.000001 to 100.");
  function unitSummary(cost, rate) {
    const unit = unitEconomics(cost, rate);
    if (!unit) return "—";
    return "×" + num(unit.ratio) + msg(" · ", " · ") + creditNumber(unit.net) +
      msg(" € HT · marge brute ", " € excl. VAT · gross margin ") + formatMargin(unit.grossMargin, locale);
  }
  const referenceNote = msg("1 crédit = 1 € HT. La marge du modèle est la différence entre les crédits débités et le coût HT, divisée par les crédits débités.",
    "1 credit = €1 excl. VAT. Model margin is the difference between credits charged and supplier cost excluding VAT, divided by credits charged.");
  function unitBreakdown(rows) {
    return h("details", { class:"sub-daily sub-unit-rates" }, [
      h("summary", { text:msg("Comprendre le prix par crédit", "How the credit price works") }),
      note(referenceNote),
      ...rows.filter(([, cost, rate]) => validRate(cost) && validRate(rate))
        .map(([name, cost, rate]) => note(name + " · " + unitSummary(cost, rate))),
    ]);
  }
  function priceTable(unit, rows) {
    return h("table", { class:"model-tariffs" }, [
      h("thead", {}, h("tr", {}, [unit, costLabel, saleLabel].map(text => h("th", { scope:"col", text })))),
      h("tbody", {}, rows.map(([name, cost, rate, info]) => h("tr", {}, [
        h("th", { scope:"row" }, [name, info && h("small", { text:info })]),
        ...[cost, rate].map(v => h("td", { text:validRate(v) ? creditNumber(v) : "—" })),
      ]))),
    ]);
  }

  function imagePrices(ep) {
    const defaults = ep.rate_defaults || {};
    const operations = [
      [msg("Création", "Generation"), "cost_micros", "price_micros", ep.pricing?.generate],
      [msg("Retouche", "Editing"), "edit_cost_micros", "edit_price_micros", ep.pricing?.edit],
    ];
    const keys = operations.flatMap(([,c,p]) => [c,p]);
    const previous = Object.fromEntries(keys.map(k => [k, ep[k] ?? null]));
    const automated = msg("Automatique", "Automatic");
    const unit = msg("Image de 1 Mpx", "1 MP image");
    // the endpoint as the console names it (cloud-margin.js), unless it is the public name the dialog's title says
    const named = imageEndpointLabel(ep);
    const what = [named !== IMAGE_PUBLIC_NAME && named, unit].filter(Boolean).join(" · ");
    const explanation = msg("Une image de 1 024 × 1 024 px vaut 1 Mpx. Les tarifs automatiques sont indicatifs. Le décompte suit les unités facturées.",
      "A 1,024 × 1,024 px image is 1 MP. Automatic rates are estimates. Usage follows billed units.");
    const rows = operations.map(([name, c, p, state]) => {
      if (state === "unsupported") return [name, null, null, msg("Non prise en charge", "Unsupported")];
      const auto = ep[c] == null && ep[p] == null;
      const rates = auto ? defaults : ep;
      if (state === "missing" || !validRate(rates[c]) || !validRate(rates[p]))
        return [name, null, null, msg("Non mesurée", "Unmetered")];
      return [name, rates[c], rates[p], [auto && automated, "×" + num(rates[p] / rates[c])].filter(Boolean).join(" · ")];
    });
    const edit = msg("Modifier les tarifs", "Edit rates");
    function open(back) {
      const { dlg, form, error, submit, actions, showError, reject, saving } = modal(IMAGE_PUBLIC_NAME + " · " + edit, back);
      form.append(note(what), note(referenceNote));
      const inputs = {};
      function input(key) {
        const decimal = v => v == null ? "" : String(v / 1e6).replace(".", msg(",", "."));
        inputs[key] = h("input", { id:"image-" + key, inputmode:"decimal", autocomplete:"off", maxlength:16,
          value:decimal(previous[key]), placeholder:decimal(defaults[key]) || "—" });
        return inputs[key];
      }
      for (const [name,c,p,state] of operations) {
        if (state === "unsupported") continue;
        const hint = note("");
        const cost = input(c), price = input(p);
        const update = () => {
          const v = scaledPrice(cost.value, 6), d = scaledPrice(price.value, 6);
          const min = minimumImageDebit(v);
          const line = v == null && d == null && defaults[c] ? automated + " · " + rateSummary(defaults[c], defaults[p]) :
            validRate(v) && validRate(d) ? unitSummary(v, d) : "";
          hint.textContent = [min <= 100000000 ? msg(`Suggestion à ${targetPercent} % · `,
            `Suggestion at ${targetPercent}% · `) + credits(min) : "", line].filter(Boolean).join(" · ");
          fill.hidden = !Number.isFinite(min) || min > 100000000 || d === min;
        };
        const fill = button(msg("Appliquer la suggestion", "Use suggestion"), () => {
          const min = minimumImageDebit(scaledPrice(cost.value, 6));
          if (!Number.isFinite(min) || min > 100000000) return;
          price.value = String(min / 1e6).replace(".", msg(",", "."));
          price.dispatchEvent(new Event("input", { bubbles:true }));
          price.focus();
        }, "btn-quiet", { id:"image-min-" + p });
        cost.addEventListener("input", update);
        price.addEventListener("input", update);
        update();
        form.append(h("fieldset", { class:"sub-fields" }, [
          h("legend", { text:name }), label(costLabel, cost), label(saleLabel, price), hint, fill,
        ]));
      }
      form.append(note(msg("Pour rétablir un tarif automatique disponible, effacez les deux montants de l’opération.",
        "Clear both amounts for an operation to restore its automatic rate when available.")), error, actions);
      form.addEventListener("input", () => { if (!submit.disabled) error.hidden = true; });
      form.onsubmit = async e => {
        e.preventDefault();
        if (!current() || submit.disabled) return;
        const next = { ...previous };
        const summary = [];
        for (const [name,c,p] of operations) {
          if (!inputs[c]) continue;
          const pair = imagePricePair(inputs[c].value, inputs[p].value);
          if (!pair || (pair[0] === null && previous[c] !== null && !defaults[c])) {
            showError(name + " · " + imageRateHint);
            return inputs[c].focus();
          }
          [next[c], next[p]] = pair;
          if (previous[c] === next[c] && previous[p] === next[p]) continue;
          summary.push(name + " · " + (next[c] === null ? automated + " · " : "") +
            rateSummary(next[c] ?? defaults[c], next[p] ?? defaults[p]));
        }
        if (!summary.length) return dlg.close();
        if (!await askConfirm({ primary:true, title:msg(`Appliquer ces tarifs à ${IMAGE_PUBLIC_NAME} ?`, `Apply these rates to ${IMAGE_PUBLIC_NAME}?`),
          body:[what, ...summary].join(" · "), ok:save })) return;
        if (!current() || !dlg.open) return dlg.close();
        saving(true);
        const r = await call("/api/admin/images/" + encodeURIComponent(ep.id) + "/rates", {
          method:"PATCH", body:{...next, previous, rate_revision:ep.rate_revision},
        });
        saving(false);
        if (!current() || !dlg.open) return dlg.close();
        if (r.status === 409) {
          submit.disabled = true;
          return showError(changedRates);
        }
        if (!r.ok) return reject(r);
        const saved = Array.isArray(r.data?.endpoints) && r.data.endpoints.find(row => row.id === ep.id);
        if (r.data?.reachable === false || !saved || keys.some(k => (saved[k] ?? null) !== next[k]))
          return showError(msg("Enregistrement non confirmé. Vérifiez les tarifs après actualisation.",
            "Save not confirmed. Refresh and verify the rates."));
        dlg.close();
        toast(msg(`Tarifs de ${IMAGE_PUBLIC_NAME} enregistrés.`, `${IMAGE_PUBLIC_NAME} rates saved.`));
        refresh(back.id);
      };
      dlg.showModal();
    }
    return h("div", { class:"model-image-prices" }, [
      priceTable(unit, rows), unitBreakdown(rows), note(explanation),
      /^[a-f0-9]{32}$/.test(ep.rate_revision) && button(edit, e => open(e.currentTarget), "btn-primary",
        { id:"edit-image-rates", "aria-haspopup":"dialog" }),
    ]);
  }

  // Per-model coefficients have their own revision. Editing them cannot republish prices.
  function energyEditor(id, prefix = "energy-") {
    const endpoint = "/api/admin/birdcloud/energy";
    const field = key => h("input", {id:prefix+key, type:"text", inputmode:"decimal",
      autocomplete:"off", disabled:true, placeholder:msg("Automatique", "Automatic")});
    const input = field("in"), output = field("out");
    const status = h("p", {class:"sub-note", role:"status"});
    const hint = note("");
    const commit = button(msg("Enregistrer l’estimation", "Save estimate"), save, "btn-outline", {disabled:true});
    const reload = button(msg("Actualiser", "Refresh"), load, "btn-quiet", {hidden:true});
    const box = h("details", { class:"sub-cloud-cache sub-energy" }, [
      h("summary", {text:msg("Énergie par jeton", "Energy per token")}),
      note(msg("Wh pour 1 000 jetons. Les entrées en cache sont exclues. Videz les deux champs pour rétablir le calcul automatique.",
        "Wh per 1,000 tokens. Cached input is excluded. Clear both fields to restore automatic estimates.")),
      hint,
      h("div", {class:"sub-fields sub-rate-pair"}, [
        label(msg("Entrée · Wh / 1 000", "Input · Wh / 1,000"), input),
        label(msg("Sortie · Wh / 1 000", "Output · Wh / 1,000"), output)
      ]), status, commit, reload
    ]);
    let revision = null, pending = false;
    function busy(v) {
      pending = v;
      input.readOnly = output.readOnly = v;
      commit.disabled = v || revision === null;
      reload.disabled = v;
    }
    function apply(row) {
      revision = row?.revision ?? 0;
      for (const [key,el] of [["in",input],["out",output]]) {
        el.disabled = false;
        const n = row?.["wh_per_1k_"+key];
        el.value = n == null ? "" : String(n).replace(".",msg(",","."));
      }
    }
    async function load() {
      if (pending) return;
      busy(true);
      status.textContent = msg("Chargement…","Loading…");
      const r = await call(endpoint);
      if (r.ok && r.data?.ok && Array.isArray(r.data.profiles)) {
        apply(r.data.profiles.find(p=>p.model_id===id));
        const s = r.data.scenario;
        if (s && birdRouteName(id)) {
          const rates = [s.wh_per_1k_in,s.wh_per_1k_out].map(n=>String(n).replace(".",msg(",",".")));
          hint.textContent = msg("Sans calibration, Bird simule une A100 en France. Entrée ", "Without a calibration, Bird assumes an A100 in France. Input ") +
            rates[0] + msg(" Wh, sortie ", " Wh, output ") + rates[1] + msg(" Wh pour 1 000 jetons.", " Wh per 1,000 tokens.");
        }
        status.textContent = msg("Ce réglage est indépendant des crédits et des tarifs.", "This setting is independent of credits and pricing.");
        reload.hidden = true;
      } else {
        status.textContent = msg("Estimation indisponible.", "Estimate unavailable.");
        reload.hidden = false;
      }
      busy(false);
    }
    async function save() {
      if (pending || revision === null) return;
      const vals = [input, output].map(el=>scaledPrice(el.value,6));
      const reset = vals.every(v=>v===null);
      const bad = vals.findIndex(v=>!positiveInt(v,10000*1e6));
      if (!reset && bad !== -1) {
        status.textContent = msg("Renseignez deux valeurs positives jusqu’à 10 000, avec six décimales maximum.",
          "Enter two positive values up to 10,000 with at most six decimal places.");
        [input,output][bad].focus();
        return;
      }
      busy(true);
      const body = {model_id:id, revision, wh_per_1k_in:reset ? null : vals[0]/1e6, wh_per_1k_out:reset ? null : vals[1]/1e6};
      const r = await call(endpoint, {method:"POST",body});
      const row = r.data?.profile;
      if (r.ok && r.data.ok && row?.revision===revision+1 && row.model_id===id &&
          row.wh_per_1k_in===body.wh_per_1k_in && row.wh_per_1k_out===body.wh_per_1k_out) {
        apply(row);
        status.textContent = msg("Estimation enregistrée. Les tarifs restent inchangés.", "Estimate saved. Prices are unchanged.");
        reload.hidden = true;
      } else {
        status.textContent = r.status===409 ? msg("Estimation modifiée ailleurs. Actualisez pour relire les valeurs.", "Updated elsewhere. Refresh to review the saved values.")
          : msg("Enregistrement non confirmé. Votre saisie est conservée.", "Save not confirmed. Your edits are still here.");
        reload.hidden = false;
      }
      busy(false);
    }
    box.addEventListener("toggle",()=>{ if (box.open && revision===null) load(); });
    for (const el of [input,output]) el.addEventListener("keydown",ev=>{
      if (ev.key==="Enter") {ev.preventDefault();save();}
    });
    return box;
  }

  function cloudPricing(manageModels, pricingLink, birdPrices, configuration) {
    const title = pricingLink ? msg("Modèles externes", "External models") : msg("Tarifs BirdCloud", "BirdCloud prices");
    const card = h("section", { class: pricingLink ? "model-box model-profiles" : "sub-cloud",
      id: pricingLink ? "model-profiles" : "cloud-pricing", "aria-label": title });
    const publishedLabel = live => live ? msg("Publié", "Published") : status.draft;
    const euro = value => new Intl.NumberFormat(locale, { style: "currency", currency: "EUR",
      maximumFractionDigits: 8 }).format(value);
    const recharge = p => msg("Recharge minimum ", "Minimum top-up ") + euro(p.topup_cents / 100);
    const rates = p => recharge(p) + msg(". Crédits en entrée / sortie par million de jetons · ", ". Input / output credits per million tokens · ") +
      p.models.map(m => rateName(m) + (m.provider ? " · " + (m.provider === "hf" ? "Hugging Face" : "OVHcloud") +
        " · " + m.remote_model : "") + " " + (m.enabled ? "(" + accessText(m) + ") " +
        creditNumber(m.input_micros) + " / " + creditNumber(m.output_micros) +
        (m.cached_input_micros ? msg(" · entrée en cache ", " · cached input ") + creditNumber(m.cached_input_micros) : "")
        : msg("(masqué)", "(hidden)"))).join(", ");
    const heading = h("h3", { text: title });
    const paid = [msg("Essentiel", "Essential"), "Plus", "Premium", "Max"];
    const names = { free: msg("Découverte", "Discovery"), essential: paid[0], plus: paid[1], pro: paid[2], max: paid[3] };
    const ids = Object.keys(names);
    const planLabel = id => names[id];
    const accessText = m => m.plan_ids ? m.plan_ids.map(planLabel).join(", ")
      : msg("dès ", "from ") + names[m.min_plan ?? "free"];
    const percent = rate => formatMargin(rate, locale);
    let imageRates;
    const excluded = new Set((data?.plans || []).filter(p => p.access?.images === 0 || p.access?.chat === false).map(p => p.id));
    const simulate = p => cloudMargin(p, imageRates, excluded);
    const cash = new Intl.NumberFormat(locale, { style:"currency", currency:"EUR" }).format;
    const units = new Intl.NumberFormat(locale, { minimumFractionDigits:2, maximumFractionDigits:6 }).format;
    // Same exact price-book calculation for a card and both live editors. Editing an
    // account's separate price must not silently change the basis of this estimate.
    function planMargin(id, account) {
      const head = h("summary");
      const body = h("div");
      const section = h("details", { class:"sub-margin", "data-plan":id }, [head, body]);
      function update(estimate) {
        const row = estimate?.breakdown?.[id];
        section.hidden = !row || !row.available;
        if (!row) return body.replaceChildren();
        const paid = row.margin !== null;
        const differs = account && account.price_cents !== Math.round(row.gross * 100);
        const label = paid ? msg("Marge brute simulée", "Simulated gross margin") : msg("Coût estimé", "Estimated cost");
        head.textContent = label + (differs ? msg(" au prix public", " at public price") : "") +
          " · " + (paid ? percent(row.margin) : cash(-row.result));
        if (row.imageUnknown) head.textContent += msg(" · texte seul", " · text only");
        const entry = (key, title, value) => h("div", { "data-amount":key }, [
          h("dt", { text:title }), h("dd", { text:value }),
        ]);
        const table = h("dl", {}, [
          entry("gross", msg("Prix public TTC","Public price incl. VAT"), cash(row.gross)),
          entry("net", msg("Prix HT","Price excl. VAT"), cash(row.net)),
          entry("credits", msg("Crédits inclus","Included credits"), units(row.credits)),
          entry("inference", msg("Inférence max. HT","Max. inference excl. VAT"), cash(row.inference)),
          entry("result", msg("Résultat brut HT","Gross result excl. VAT"), cash(row.result)),
          paid && entry("allowance-margin", msg("Marge sur les crédits","Allowance margin"), percent(row.allowanceMargin)),
          paid && entry("model-margin", msg("Marge minimale des modèles","Lowest model margin"), percent(row.modelMargin)),
          paid && entry("margin", msg("Marge brute combinée","Combined gross margin"), percent(row.margin)),
        ]);
        body.replaceChildren(note(msg("Par compte et par mois, tous les crédits consommés.",
          "Per account per month, assuming all credits are used.")), table);
        if (paid) body.append(note(msg("Les marges s’appliquent successivement. La marge combinée correspond au résultat brut divisé par le prix HT.",
          "The margins apply in sequence. The combined margin is gross profit divided by the price excluding VAT.")));
        if (differs) body.append(note(msg("Prix du compte hors calcul · ", "Account price excluded · ") + price(account.price_cents)));
        if (!paid) body.append(note(msg("Sans revenu, la marge en pourcentage ne s’applique pas.",
          "With no revenue, a percentage margin does not apply.")));
        if (row.imageUnknown) body.append(note(msg("Tarifs des images indisponibles. Simulation limitée au texte.",
          "Image rates unavailable. Simulation covers text only.")));
        body.append(note((row.imageIncluded ? msg("Texte et images", "Text and images") : msg("Texte", "Text")) +
          msg(" · coût fournisseur le plus élevé par crédit ", " · highest supplier cost per credit ") + euro(row.costPerCredit) + msg(" HT.", " excl. VAT.")));
        if (row.months === 12) body.append(note(msg("Prix mensuel pour un paiement de 12 mois.",
          "Monthly price for a payment covering 12 months.")));
      }
      return { section, update };
    }

    function comparison(p) {
      const states = {
        missing: msg("Offre absente", "Missing plan"), inactive: msg("Offre inactive", "Inactive plan"),
        same: msg("Même prix", "Same price"), different: msg("Écart de prix", "Price differs"),
      };
      const rows = compareCloudPlans(p, data.plans).map(({ plan, account, state }) => {
        const name = names[plan.id];
        const action = !account ? msg("Préparer l’offre", "Prepare plan") : plan.price_cents === account.price_cents
          ? msg("Ouvrir l’offre", "Open plan") : msg("Proposer ce prix", "Suggest this price");
        const editable = account ? account.version > 0 && account.tier !== "anon" : !["free", "pro"].includes(plan.id);
        const prepare = e => edit(e.currentTarget, account || { id: plan.id, name }, plan);
        return h("li", {}, [
          h("div", { class: "sub-match-title" }, [
            h("strong", { text: name }), h("code", { text: plan.id }),
            h("span", { class: "sub-status", text: states[state] }),
          ]),
          h("dl", {}, [
            h("div", {}, [h("dt", { text: "BirdCloud" }), h("dd", { text: price(plan.price_cents) })]),
            h("div", {}, [
              h("dt", { text: msg("Comptes", "Accounts") + (account ? " · " + nameOf(account) : "") }),
              h("dd", { text: account ? price(account.price_cents) : "—" }),
            ]),
          ]),
          editable ? button(action, prepare, "btn-outline", { id: "cloud-offer-" + plan.id,
            "aria-label": action + " · " + name, "aria-haspopup": "dialog" }) : note(errors.unavailable),
        ]);
      });
      return h("details", { class: "sub-cloud-compare sub-cloud-offers", open: !!card.querySelector(".sub-cloud-offers[open]") }, [
        h("summary", { text: msg("Prix publics et prix des comptes", "Public and account prices") }),
        note(msg("La publication synchronise les prix des offres standard actives. Les brouillons et les offres personnalisées restent indépendants.",
          "Publishing updates prices for active standard plans. Drafts and custom plans remain independent.")),
        h("ul", {}, rows),
      ]);
    }

    let usage, configured;
    function simulation(p) {
      if (usage === undefined) return [];
      if (!usage || !/^\d{4}-(0[1-9]|1[0-2])$/.test(usage.month) || !Array.isArray(usage.models) ||
          usage.models.some(m => !m || typeof m.id !== "string" ||
            ["measured", "incomplete", "prompt_tokens", "completion_tokens", "amount_micros"]
              .some(k => !Number.isSafeInteger(m[k]) || m[k] < 0))) {
        return [note(msg("Simulation indisponible.", "Usage simulation unavailable."))];
      }
      const month = new Intl.DateTimeFormat(locale, { month: "long", year: "numeric", timeZone: "UTC" })
        .format(new Date(usage.month + "-01T00:00:00Z"));
      return [h("details", { class: "sub-cloud-compare sub-cloud-usage", open: !!card.querySelector(".sub-cloud-usage[open]") }, [
        h("summary", { text: msg("Simulation de consommation · ", "Usage simulation · ") + month +
          (Number.isSafeInteger(usage.amount_micros) && usage.amount_micros >= 0 ? " · " + credits(usage.amount_micros) : "") }),
        note(msg("Aucun débit. Les relevés incomplets sont indiqués à part.", "No charge. Incomplete records are shown separately.")),
        ...(Number.isSafeInteger(usage.images) && usage.images > 0 && Number.isSafeInteger(usage.image_amount_micros)
          ? [note(msg("Images et retouches", "Images and edits") + " · " + num(usage.images) + " · " +
            msg("part estimée incluse ", "included estimate ") + credits(usage.image_amount_micros) +
            (usage.image_unknown ? msg(" · tarif inconnu pour ", " · unpriced ") + num(usage.image_unknown) : ""))]
          : []),
        usage.models.length ? h("ul", {}, usage.models.map(m => h("li", {}, [
          h("div", {}, [
            h("strong", { text: rateName(p.models.find(x => x.id === m.id) || m) }),
            note(num(m.measured) + msg(m.measured === 1 ? " mesuré · " : " mesurés · ", " measured · ") +
              num(m.incomplete) + msg(m.incomplete === 1 ? " incomplet" : " incomplets", " incomplete")),
          ]),
          h("dl", {}, [
            h("div", {}, [h("dt", { text: msg("Jetons en entrée", "Input tokens") }), h("dd", { text: num(m.prompt_tokens) })]),
            h("div", {}, [h("dt", { text: msg("Jetons en sortie", "Output tokens") }), h("dd", { text: num(m.completion_tokens) })]),
          ]),
          h("strong", { text: credits(m.amount_micros) }),
        ]))) : note(msg("Aucun relevé ce mois-ci.", "No records this month.")),
      ])];
    }

    function renderBirdPrices(p, initial) {
      if (!birdPrices) return;
      const routes = [["bird35", "bird-35b", "Inference Endpoint"], ["bird-factory", "bird-35b-factory", "Hugging Face"]];
      const profiles = routes.map(([id, model, name]) => {
        const m = p.models.find(row => row.id === id);
        const active = configuration.models?.some(row => row.id === model && row.enabled);
        const edit = m ? msg("Modifier les tarifs", "Edit rates") : msg("Définir les tarifs", "Set rates");
        const buttonNode = button(edit, e => openPricing(p, e.currentTarget, id), "btn-outline",
          { id:"edit-" + id, "aria-haspopup":"dialog", "aria-label":edit + " · " + name,
            disabled:!m && p.models.length >= 32 });
        return h("section", { class:"model-tariff" }, [
          h("div", { class:"model-top" }, [h("strong", { text:name }),
            active && h("span", { class:"badge badge-soft", text:msg("Sélectionné", "Selected") })]),
          m ? priceTable(msg("1 M de jetons", "1M tokens"), [
            [msg("Entrée", "Input"), m.cost_input_micros, m.input_micros],
            [msg("Sortie", "Output"), m.cost_output_micros, m.output_micros],
            ...(m.cached_input_micros ? [["Cache", m.cost_cached_input_micros, m.cached_input_micros]] : []),
          ]) : note(p.models.length >= 32 ? msg("Grille complète. Maximum 32 modèles.", "Price list full. Limit of 32 models.")
            : msg("Aucun tarif pour ce fournisseur.", "No rates set for this provider.")),
          m && !m.enabled && note(msg("Tarif désactivé.", "Rate disabled.")),
          buttonNode,
        ]);
      });
      const currentStatus = initial && Object.values(configuration.provider_pricing || {});
      const unavailable = currentStatus && currentStatus.includes("unavailable");
      const warning = unavailable
        ? msg("Impossible de confirmer les tarifs en service. Actualisez avant de changer de fournisseur.",
          "Could not confirm live rates. Refresh before switching providers.") : "";
      birdPrices.replaceChildren(h("div", { class:"model-top" }, [
        h("h3", { text:msg("Tarifs par fournisseur", "Provider rates") }),
        h("span", { class:"sub-status " + (p.published ? "active" : "draft"), text:publishedLabel(p.published) }),
      ]), ...(warning ? [note(warning)] : []), h("div", { class:"model-tariff-grid" }, profiles));
    }

    function renderProfiles(p, focus) {
      renderBirdPrices(p, !focus);
      configuration?.onProfiles?.(p);
      const add = button(msg("Ajouter un modèle", "Add a model"), e => openPricing(p, e.currentTarget, "new"),
        "btn-primary", { id:"model-add", disabled:p.models.length >= 32, "aria-haspopup":"dialog" });
      const profiles = p.models.filter(m => m.id.startsWith("ext-"));
      const cards = profiles.map(m => {
        const edit = button(msg("Modifier", "Edit"), e => openPricing(p, e.currentTarget, m.id), "btn-outline",
          { id:"edit-" + m.id, "aria-haspopup":"dialog", "aria-label":msg("Modifier ", "Edit ") + m.label });
        return h("li", { class:"model-profile" }, [
          h("div", {}, [
            h("div", { class:"model-top" }, [
              h("strong", { text:m.label }),
              h("span", { class:"badge badge-soft", text:m.provider === "hf" ? "Hugging Face" : "OVHcloud" }),
              !m.enabled && h("span", { class:"badge badge-soft", text:msg("Masqué", "Hidden") }),
            ]),
            h("code", { text:m.remote_model }),
            note(accessText(m)),
          ]), edit,
        ]);
      });
      card.replaceChildren(h("div", { class:"model-top" }, [
        h("h2", { text:title }), h("span", { class:"sub-status "+ (p.published ? "active" : "draft"),
          text:publishedLabel(p.published) }),
      ]), note(msg("Hugging Face ou OVHcloud, sur sélection dans le chat.", "Hugging Face or OVHcloud, selected in chat.")),
      h("div", { class:"model-top" }, [add, pricingLink]),
      cards.length ? h("ul", { class:"model-profile-list" }, cards) : note(msg("Aucun modèle personnalisé.", "No custom models.")),
      add.disabled && note(msg("La grille contient déjà 32 modèles.", "The price list already contains 32 models.")) || "");
      if (focus) (birdPrices?.querySelector("#edit-" + focus) || card.querySelector("#edit-" + focus) || add).focus();
    }

    // Two common changes, each scoped to one item. Keep both choices while a
    // save refreshes the versioned price book, never beyond the current view.
    let pickedModel, pickedPlan;
    function quickEditors(book, estimate) {
      const tiles = h("div", { class:"sub-pricing-choices" });
      const field = (name, value) => h("div", {}, [h("dt", { text:name }), h("dd", { text:value })]);
      const firstPlan = book.plans.find(row => row.price_cents && data.plans.some(p => p.id === row.id));
      pickedPlan = pickedPlan || firstPlan?.id || book.plans[0].id;
      const plan = select("quick-plan", pickedPlan, book.plans.map(row => [row.id, planLabel(row.id)]));
      const allowance = h("dl", { class:"sub-pricing-facts", "aria-live":"polite" });
      const adjust = button(msg("Ajuster les crédits", "Edit credits"), e => {
        const bundle = book.plans.find(p => p.id === plan.value);
        const account = data.plans.find(p => p.id === plan.value);
        if (bundle && account) editCredits(book, account, bundle, e.currentTarget);
      }, "btn-outline", { id:"quick-credits", "aria-haspopup":"dialog" });
      const publicPrice = button(msg("Prix public", "Public price"), e =>
        openPricing(book, e.currentTarget, null, plan.value), "btn-outline",
        { id:"quick-public", "aria-haspopup":"dialog" });
      function showPlan() {
        pickedPlan = plan.value;
        const row = estimate.breakdown[pickedPlan];
        adjust.hidden = !monthly || !book.published || !data.plans.some(p => p.id === pickedPlan);
        allowance.replaceChildren(field(msg("Prix TTC", "Incl. VAT"), cash(row.gross)),
          field(msg("Prix HT", "Excl. VAT"), cash(row.net)), field(msg("Crédits", "Credits"), num(row.credits)),
          field(msg("Marge", "Margin"), row.allowanceMargin === null ? "—" : percent(row.allowanceMargin)));
      }
      plan.onchange = showPlan;
      showPlan();
      tiles.append(h("section", {}, [
        label(msg("Forfait · par mois", "Plan · per month"), plan), allowance,
        h("div", { class:"sub-quick-actions" }, [adjust, publicPrice]),
      ]));

      const choices = book.models.map(m => [m.id, rateName(m) + (m.enabled ? "" : msg(" · masqué", " · hidden"))]);
      const model = select("quick-model", pickedModel, choices);
      const table = h("div", { "aria-live":"polite" });
      const rate = button(msg("Modifier ce tarif", "Edit this rate"), e =>
        openPricing(book, e.currentTarget, model.value), "btn-outline", { id:"quick-rate", "aria-haspopup":"dialog" });
      function showModel() {
        pickedModel = model.value;
        const row = book.models.find(m => m.id === pickedModel);
        const head = h("tr", {}, ["",msg("Achat HT", "Cost excl. VAT"),msg("Crédits", "Credits"),msg("Marge", "Margin")]
          .map(text => h("th", { scope:"col", text })));
        const entries = [[msg("Entrée", "Input"), "input_micros"], [msg("Sortie", "Output"), "output_micros"],
          ["Cache", "cached_input_micros"]].filter(([,key]) => row[key]).map(([title,key]) => {
          const cost = row["cost_" + key], debit = row[key];
          return h("tr", {}, [h("th", { scope:"row", text:title }), h("td", { text:euro(cost / 1e6) }),
            h("td", { text:creditNumber(debit) }), h("td", { text:percent(unitEconomics(cost, debit).grossMargin) })]);
        });
        table.replaceChildren(h("table", { class:"sub-quick-table", "aria-label":rateName(row) },
          [h("thead", {}, head), h("tbody", {}, entries)]));
      }
      model.onchange = showModel;
      showModel();
      tiles.append(h("section", {}, [label(msg("Modèle · par million de jetons", "Model · per million tokens"), model),
        table, h("div", { class:"sub-quick-actions" }, [rate,
          button(msg("Tarifs des images", "Image rates"), () => selectTab("images",true), "btn-quiet")])]));
      return tiles;
    }

    // Publishing may also increment the account plan revisions. Never merge
    // the new revision into an older editable copy of its limits or access.
    async function reloadPlans(p) {
      if (pricingLink) return;
      const r = await call("/api/admin/subscriptions");
      if (!current()) return;
      if (r.status === 401) return failed(r);
      if (r.ok && r.data?.ok && Array.isArray(r.data.plans) &&
          (r.data.catalogue_version == null || r.data.catalogue_version === p.version)) {
        Object.assign(data, r.data);
        card.parentElement.querySelector(".sub-cards")?.replaceWith(planCards());
      } else {
        const section = card.parentElement.querySelector(".sub-cards");
        section?.replaceChildren(note(msg("Tarifs enregistrés. Offres à actualiser.", "Prices saved. Refresh the plans.")),
          button(msg("Actualiser", "Refresh"), () => refresh("cloud-edit")));
      }
    }

    function render(p, focus) {
      if (pricingLink) return renderProfiles(p, focus);
      const estimate = simulate(p);
      showPlanModels(p, configured, (plan, bundle, back) => editCredits(p, plan, bundle, back));
      if (monthly && p.published) for (const plan of data.plans) {
        if (!ids.includes(plan.id)) continue;
        const detail = planMargin(plan.id, plan);
        detail.update(estimate);
        budgetSlots.get(plan.id)?.append(detail.section);
      }
      const listed = new Set(p.models.filter(m => m.enabled).map(m => birdRouteName(m.id) ? "bird35" : m.id)).size;
      const edit = button(msg("Grille complète", "Full price list"), () => openPricing(p, edit), "btn-outline",
        { id: "cloud-edit", "aria-haspopup": "dialog" });
      card.replaceChildren(h("div", {}, [
        h("div", { class: "sub-cloud-heading" }, [heading, h("span", { class: "sub-status " + (p.published ? "active" : "draft"),
          text: publishedLabel(p.published) })]),
        note(msg("À la demande · ", "Pay as you go · ") + (listed === 1 ? msg("1 modèle", "1 model")
          : num(listed) + msg(" modèles", " models")) + " · " + recharge(p)),
        note(msg("Chaque compte dispose d’une enveloppe mensuelle commune aux modèles et aux images. Chaque modèle a son tarif.",
          "Models and images share one monthly allowance per account. Each model has its own rate.")),
        p.published && policyLabel && note(policyLabel),
      ]), edit, quickEditors(p, estimate), comparison(p), ...simulation(p));
      if (focus) (card.querySelector("#" + (focus === "quick-public" ? focus :
        focus === true ? "cloud-edit" : "quick-rate")) || edit).focus();
    }

    async function load(retry) {
      card.replaceChildren(heading, h("p", { class: "sub-note", role: "status", text: msg("Chargement…", "Loading…") }));
      const r = await call(cloudPath);
      if (!current()) return;
      if (r.status === 401) return failed(r);
      if (r.ok && r.data?.ok && validCloudPricing(r.data.pricing)) {
        imageRates = r.data.image_rates;
        usage = r.data.usage;
        configured = r.data.configured_models;
        render(r.data.pricing, retry);
        if (manageModels) {
          const command = manageModels;
          manageModels = false;
          if (typeof command === "string") {
            const [action, key] = command.split(":");
            if (action === "plan") {
              const account = data.plans.find(plan => plan.id === key);
              const link = account && document.getElementById("sub-edit-" + account.id);
              if (link) edit(link, account);
              return;
            }
            const aliases = new Map([["bird-35b", "bird35"], ["bird-35b-fast", "bird35"], ["bird-35b-factory", "bird-factory"]]);
            const id = aliases.get(key) || key;
            if (action === "rate" && r.data.pricing.models.some(m => m.id === id)) {
              const model = card.querySelector("#quick-model");
              model.value = id;
              model.dispatchEvent(new Event("change"));
              openPricing(r.data.pricing, card.querySelector("#quick-rate"), id);
            }
            return;
          }
          const link = card.querySelector("#cloud-edit");
          link.scrollIntoView({ block:"center" });
          openPricing(r.data.pricing, link);
        }
        return;
      }
      const again = button(msg("Réessayer", "Retry"), () => load(true));
      birdPrices?.replaceChildren(note(msg("Tarifs Bird35B indisponibles.", "Bird35B rates unavailable.")));
      card.replaceChildren(h("div", {}, [heading, note(msg("Tarifs indisponibles.", "Prices unavailable."))]), again);
      if (retry || manageModels) again.focus();
    }

    const decimal = value => String(value).replace(".", msg(",", "."));
    const amount = (id, value) => h("input", { id: "cloud-" + id, inputmode: "decimal", autocomplete: "off",
      value: decimal(value), required: true });

    // Shortcuts fill the form only. Saving still follows the normal confirmation path.
    function quickMargin(target, apply, caption) {
      const feedback = h("span", { class:"sub-note", role:"status" });
      const action = button(caption, () => {
        target.value = String(targetPercent);
        target.dispatchEvent(new Event("input", { bubbles:true }));
        if (apply.disabled) {
          feedback.textContent = apply.closest("details").querySelector("[role=status]").textContent;
          return;
        }
        apply.click();
        feedback.textContent = msg("Suggestion appliquée. À enregistrer.", "Suggestion applied. Save to confirm.");
        target.form?.addEventListener("input", () => { feedback.textContent = ""; }, { once:true });
        action.focus({preventScroll:true});
      }, "btn-outline", { id:target.id + "-quick" });
      return h("div", { class:"sub-pricing-shortcut" }, [action, feedback]);
    }

    // The suggestion never changes a price until explicitly applied.
    function rateCalculator(prefix, fields) {
      const target = amount(prefix + "target", targetPercent);
      target.required = false;
      const summary = h("p", { class: "sub-note" });
      const result = h("p", { role: "status", tabindex: "-1" });
      let proposal;
      const apply = button(msg("Utiliser ces prix", "Use these prices"), () => {
        if (!proposal) return;
        for (const [k, rate] of Object.entries(proposal)) fields[k].value = decimal(rate / 1e6);
        fields.input_micros.dispatchEvent(new Event("input", { bubbles: true }));
        result.focus({ preventScroll: true });
      }, "btn-outline", { id: "cloud-" + prefix + "apply" });
      target.addEventListener("keydown", e => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        if (!apply.disabled) apply.focus();
      });
      const section = h("details", { class: "sub-cloud-calc" }, [
        h("summary", { text: msg("Calculer avec une autre marge", "Calculate with another margin") }),
        label(msg("Marge brute souhaitée (%)", "Target gross margin (%)"), target),
        summary, result, apply,
      ]);
      function update(m) {
        const bps = scaledPrice(target.value, 2);
        proposal = null;
        apply.disabled = true;
        function warn(text) {
          result.className = "error";
          result.textContent = text;
        }
        summary.textContent = bps === DEFAULT_MARGIN_BPS
          ? msg("À 40 % de marge brute, 0,36 € de coût HT donne 0,60 crédit. Vous restez libre de fixer le prix.",
            "At 40% gross margin, a €0.36 cost before VAT gives 0.60 credits. You can set your own price.")
          : msg("Suggestion calculée sur la vente hors TVA. Vous restez libre de fixer le prix.",
            "Suggestion based on sales excluding VAT. You can set your own price.");
        if (!Number.isInteger(bps) || bps < 0 || bps >= 10000)
          return warn(msg("Saisissez de 0 à 99,99 %, avec deux décimales au maximum.",
            "Enter 0 to 99.99% with up to two decimals."));
        const prices = { input_micros: msg("Entrée", "Input"), output_micros: msg("Sortie", "Output") };
        if (cacheRates.some(k => k in m)) prices.cached_input_micros = "Cache";
        if (Object.keys(prices).some(k => !validRate(m["cost_" + k])) || m.cost_cached_input_micros > m.cost_input_micros)
          return warn(msg("Vérifiez les prix d’achat de ce modèle.", "Check this model’s purchase prices."));
        const rates = Object.fromEntries(Object.keys(prices).map(k => [k, suggestedDebit(m["cost_" + k], bps)]));
        if (!Object.values(rates).every(validRate))
          return warn(msg("Le prix requis dépasse 100 000 crédits par million de jetons.",
            "The required price exceeds 100,000 credits per million tokens."));
        proposal = rates;
        apply.disabled = Object.keys(rates).every(k => m[k] === rates[k]);
        result.className = "";
        result.textContent = Object.entries(rates).map(([k, rate]) => prices[k] + " " + credits(rate)).join(" · ") +
          (apply.disabled ? msg(". Prix déjà saisis.", ". Prices already entered.") : "");
      }
      const quick = quickMargin(target, apply, msg("Prix à 40 %", "Rates at 40%"));
      return { section, update, quick };
    }

    function modelFields(seed) {
      const list = h("div", { class: "sub-cloud-models" });
      const rows = [];
      let counter = 0;
      const add = button(msg("Ajouter un modèle", "Add a model"), () => {
        if (rows.length >= 32) return;
        const row = append();
        row.panel.open = true;
        row.fields.id.focus();
        row.fields.id.dispatchEvent(new Event("input", { bubbles: true }));
      }, "btn-outline", { id: "cloud-add" });
      const section = h("section", { class: "sub-cloud-editor" }, [
        h("h3", { text: msg("Coûts et crédits par million de jetons", "Costs and credits per million tokens") }),
        note(msg("Achat = coût fournisseur HT. Vente = crédits débités au client. 1 crédit vaut 1 € HT.",
          "Cost is the supplier price before VAT. Sales use customer credits. 1 credit is €1 before VAT.")),
        add, list,
      ]);
      function append(initial) {
        const prefix = "model-" + counter++ + "-";
        const field = (k, extra) => h("input", { id: "cloud-" + prefix + k, value: initial?.[k] || "",
          autocomplete: "off", maxlength: 48, required: true, ...extra });
        const fields = {
          id: field("id", { disabled: !!initial, spellcheck: "false", autocapitalize: "none" }),
          label: field("label"),
          min_plan: select("cloud-" + prefix + "min_plan", initial?.min_plan ?? "free", Object.entries(names)),
          enabled: h("input", { type: "checkbox", id: "cloud-" + prefix + "enabled", checked: initial?.enabled,
            disabled: initial?.id === "bird35" }),
        };
        fields.min_plan.required = true;
        const custom = !initial || initial.id.startsWith("ext-");
        const choose = custom || !!initial.plan_ids || ["gpt-oss-120b", "deepseek-v41-flash", "qwen3-coder", "qwen3-vl",
          "deepseek-v4-pro", "mimo-v26-pro"].includes(initial.id);
        const boxes = new Map();
        const access = choose ? h("fieldset", { class:"sub-cloud-access" }, [
          h("legend", { text:msg("Forfaits autorisés", "Allowed plans") }),
          ...ids.map(id => {
            const box = h("input", { type:"checkbox", id:"cloud-" + prefix + "plan-" + id });
            boxes.set(id, box);
            return h("label", { class:"sub-cloud-toggle" }, [box, planLabel(id)]);
          }),
        ]) : label(msg("Forfait minimum", "Minimum plan"), fields.min_plan);
        let explicit = false;
        function setAccess(model) {
          explicit = !!model?.plan_ids;
          fields.min_plan.value = model?.min_plan ?? "free";
          const included = model?.plan_ids ?? (model ? ids.slice(ids.indexOf(fields.min_plan.value)) : []);
          boxes.forEach((box, id) => { box.checked = included.includes(id); });
        }
        setAccess(initial);
        function readAccess() {
          if (!choose) return { min_plan:fields.min_plan.value };
          const selected = ids.filter(id => boxes.get(id).checked);
          const min = selected[0] ?? "free";
          const contiguous = selected.length === ids.length - ids.indexOf(min);
          return { min_plan:min, ...(custom || explicit || !contiguous ? { plan_ids:selected } : {}) };
        }
        let route = null;
        if (custom) {
          fields.id.placeholder = "ext-modele";
          fields.provider = select("cloud-" + prefix + "provider", initial?.provider || "", [
            ["", msg("Choisir un fournisseur", "Choose a provider")], ["hf", "Hugging Face"], ["ovh", "OVHcloud"],
          ]);
          fields.remote_model = field("remote_model", { maxlength:243, required:false, spellcheck:"false", autocapitalize:"none" });
          fields.context = field("context", { inputmode:"numeric", maxlength:7, required:false, value:initial?.context ?? 8192 });
          fields.vision = h("input", { type:"checkbox", id:"cloud-" + prefix + "vision", checked:initial?.vision });
          const hint = note("");
          const updateRoute = () => {
            const provider = fields.provider.value;
            fields.remote_model.placeholder = provider === "ovh" ? "Modele-123" : "org/model:provider";
            hint.textContent = provider ? msg("Clé à configurer dans Réglages sécurisés · ", "Key in Secure settings · ") +
              (provider === "ovh" ? "BIRD_CATALOGUE_OVH_TOKEN" : "BIRD_CATALOGUE_HF_TOKEN") :
              msg("Les clés se configurent dans Réglages sécurisés.", "Set the keys in Secure settings.");
          };
          fields.provider.addEventListener("change", updateRoute);
          updateRoute();
          route = h("div", { class:"sub-external" }, [
            label(msg("Fournisseur", "Provider"), fields.provider), hint,
            label(msg("Nom du modèle chez le fournisseur", "Provider model name"), fields.remote_model),
            h("div", { class:"sub-fields" }, [
              label(msg("Contexte en jetons", "Context in tokens"), fields.context),
              h("label", { class:"sub-cloud-toggle" }, [fields.vision, msg("Accepte les images", "Accepts images")]),
            ]),
            note(msg("De 8 192 à 1 048 576 jetons. Utilisation sur choix explicite uniquement.",
              "8,192 to 1,048,576 tokens. Only used when explicitly selected.")),
          ]);
        }
        for (const k of modelRates) {
          fields[k] = amount(prefix + k, initial?.[k] ? initial[k] / 1e6 : "");
          if (cacheRates.includes(k)) fields[k].required = false;
        }
        const cacheError = h("p", { class: "error", hidden: true });
        const cache = h("details", { class: "sub-cloud-cache", open: !!initial?.cached_input_micros }, [
          h("summary", { text: msg("Entrée en cache", "Cached input") }),
          note(msg("Laissez les deux champs vides pour appliquer les tarifs d’entrée habituels.",
            "Leave both fields blank to use standard input prices.")),
          h("div", { class: "sub-fields sub-rate-pair" }, [
            label(costLabel + " · cache", fields.cost_cached_input_micros),
            label(saleLabel + " · cache", fields.cached_input_micros),
          ]), cacheError,
        ]);
        const economics = h("p", { class:"sub-note sub-unit-rates" });
        const calculator = rateCalculator(prefix, fields);
        const title = h("span");
        const description = h("span", { class: "sub-cloud-model-state" });
        const example = h("output", { for: fields.input_micros.id + " " + fields.output_micros.id });
        const panel = h("details", { class: "sub-cloud-model", open: !rows.length }, [
          h("summary", {}, [title, description]),
          h("div", { class: "sub-fields", hidden: !!birdRouteName(initial?.id) }, [
            label(msg("Identifiant", "ID"), fields.id), label(msg("Nom public", "Display name"), fields.label),
          ]),
          route, access,
          h("div", { class:"sub-fields sub-rate-pair sub-rate-main" }, [
            label(costLabel + msg(" · entrée", " · input"), fields.cost_input_micros),
            label(saleLabel + msg(" · entrée", " · input"), fields.input_micros),
            label(costLabel + msg(" · sortie", " · output"), fields.cost_output_micros),
            label(saleLabel + msg(" · sortie", " · output"), fields.output_micros),
          ]),
          cache, calculator.quick, calculator.section,
          h("div", { class: "sub-cloud-example" }, [msg("1 M en entrée hors cache et 250 000 en sortie", "1M uncached input and 250,000 output"), example]), economics,
          h("label", { class: "sub-cloud-toggle" }, [fields.enabled, msg("Inclure dans la grille", "Include in the price list")]),
        ]);
        panel.addEventListener("invalid", () => { panel.open = true; }, true);
        const netRates = ["input_micros","output_micros","cached_input_micros"].map(k => {
          const field = fields[k], hint = h("small", {class:"sub-rate-net", id:field.id+"-net"});
          field.setAttribute("aria-describedby",hint.id);
          field.parentElement.append(hint);
          return [k,hint];
        });
        const row = { fields, panel, title, description, example, economics, netRates, cache, cacheError, calculator,
          boxes, setAccess, readAccess, saved: initial?.id };
        rows.push(row);
        if (!initial) panel.append(button(msg("Retirer ce nouveau modèle", "Remove this new model"), () => {
          rows.splice(rows.indexOf(row), 1);
          panel.remove();
          add.disabled = rows.length >= 32;
          add.focus();
          list.dispatchEvent(new Event("input", { bubbles: true }));
        }, "btn-quiet"));
        list.append(panel);
        add.disabled = rows.length >= 32;
        return row;
      }
      seed.models.forEach(append);
      function values() {
        return rows.map(({ fields: f, readAccess }) => ({
          id: f.id.value.trim(), label: f.label.value.trim(), enabled: f.enabled.checked, ...readAccess(),
          ...(f.provider ? { provider:f.provider.value, remote_model:f.remote_model.value.trim(), vision:f.vision.checked,
            context:/^\d+$/.test(f.context.value) ? Number(f.context.value) : NaN } : {}),
          ...Object.fromEntries(modelRates.filter(k => !cacheRates.includes(k) || f[k].value.trim())
            .map(k => [k, tokenRateMicros(f[k].value)])),
        }));
      }
      function update(models, estimates) {
        rows.forEach(({ title, description, example, economics, cacheError, calculator }, i) => {
          const m = models[i], margins = estimates?.[i];
          calculator.update(m);
          for (const [k,hint] of rows[i].netRates) {
            const unit = unitEconomics(m["cost_"+k],m[k]);
            hint.hidden = !unit;
            if (unit) hint.textContent = creditNumber(unit.net) + msg(" € HT · marge ", " € excl. VAT · margin ") + percent(unit.grossMargin);
          }
          const cost = m.cost_input_micros + m.cost_output_micros / 4;
          const debit = m.input_micros + m.output_micros / 4;
          economics.textContent = Number.isFinite(cost) && Number.isFinite(debit) && debit > 0 ?
            msg("Achat ", "Cost ") + euro(cost/1e6) + msg(" HT · Vente ", " excl. VAT · Sales ") +
            euro(debit/1e6) + msg(" HT · Marge brute ", " excl. VAT · Gross margin ") + percent(1 - cost / debit) : "";
          cacheError.hidden = !cacheRates.includes(modelProblem(m));
          if (!cacheError.hidden) cacheError.textContent = msg(
            "Saisissez les deux tarifs, positifs et au plus égaux aux tarifs d’entrée correspondants, avec six décimales au maximum.",
            "Enter both prices, positive and no higher than their standard input prices, with up to six decimal places.");
          title.textContent = (rateName(m) || msg("Nouveau modèle", "New model")) +
            (m.enabled ? " · " + accessText(m) : "");
          const total = (m.input_micros + m.output_micros / 4) / 1e6;
          example.value = !Number.isFinite(total) ? "—" : units(total) + msg(" crédits Bird", " Bird credits");
          description.textContent = (!m.enabled ? msg("Masqué · ", "Hidden · ") : "") + (margins
            ? msg("Marge brute · entrée / sortie ", "Gross margin · input / output ") + percent(margins.input) + " / " + percent(margins.output) +
              (margins.cached === null ? "" : msg(" · Cache ", " · Cache ") + percent(margins.cached))
            : msg("Marges indisponibles", "Margins unavailable"));
        });
      }
      function invalid(models, showError) {
        const used = new Set(rows.filter(row => row.saved).map(row => row.saved));
        const names = new Set();
        if (rows.length > 32) {
          showError(msg("Retirez un nouveau modèle pour revenir à 32 modèles au maximum.",
            "Remove a new model to return to at most 32 models."));
          return true;
        }
        for (const [i, m] of models.entries()) {
          const row = rows[i], duplicate = !row.saved && used.has(m.id);
          const taken = names.has(m.label.toLowerCase());
          const problem = duplicate ? "id" : taken ? "label" : modelProblem(m);
          if (!problem) { used.add(m.id); names.add(m.label.toLowerCase()); continue; }
          row.panel.open = true;
          const advice = {
            provider:msg("Choisissez le fournisseur.", "Choose a provider."),
            remote_model:m.provider === "hf" ? msg("Indiquez un fournisseur précis · org/modèle:fournisseur", "Use org/model:provider with a named provider")
              : msg("Indiquez le nom OVHcloud, par exemple Modele-123.", "Enter the OVHcloud name, such as Model-123."),
            context:msg("Saisissez un entier entre 8 192 et 1 048 576.", "Enter an integer from 8,192 to 1,048,576."),
            plan_ids:msg("Sélectionnez au moins un forfait.", "Select at least one plan."),
          };
          if (problem === "label" && row.fields.provider && /^bird\s*(?:35b?|4b?|full|factory)/i.test(m.label))
            advice.label = msg("Nom réservé à Bird. Choisissez un autre nom.", "This name is reserved for Bird. Choose another name.");
          if (problem === "id" && row.fields.provider && !duplicate)
            advice.id = msg("Utilisez ext- suivi de 1 à 36 minuscules, chiffres ou tirets.",
              "Use ext- followed by 1 to 36 lowercase letters, digits or hyphens.");
          if (advice[problem]) {
            showError(advice[problem]);
            (problem === "plan_ids" ? row.boxes.get("free") : row.fields[problem]).focus();
            return true;
          }
          if (cacheRates.includes(problem)) {
            row.cache.open = true;
            showError(row.cacheError.textContent);
            row.fields[problem].focus();
            return true;
          }
          showError(duplicate ? msg("Identifiant déjà utilisé.", "ID already in use.") : taken
            ? msg("Nom public déjà utilisé.", "Display name already in use.") : problem === "id"
            ? msg("Commencez par une lettre minuscule. Utilisez des minuscules, des chiffres ou des tirets.",
              "Start with a lowercase letter. Use lowercase letters, digits or hyphens.")
            : problem === "label" ? msg("Utilisez des lettres, chiffres, espaces ou les caractères - . ( ) _ +.",
              "Use letters, numbers, spaces or the characters - . ( ) _ +.")
            : msg("Saisissez un tarif entre 0,000001 € et 100 000 € avec six décimales au maximum.",
              "Enter a price from €0.000001 to €100,000 with up to six decimal places."));
          row.fields[problem].focus();
          return true;
        }
        return false;
      }
      function rebase(before, after) {
        const local = values();
        // A model removed elsewhere must not silently return. Keep any local edits in
        // a new, removable row, with the quotation switched off until reviewed.
        for (let i = rows.length - 1; i >= 0; --i) {
          const row = rows[i];
          if (!row.saved || after.some(m => m.id === row.saved)) continue;
          rows.splice(i, 1);
          row.panel.remove();
          const [old] = local.splice(i, 1);
          if (sameModels([old], before.filter(m => m.id === row.saved))) continue;
          const draft = append();
          for (const k of ["id", "label", "provider", "remote_model", "context", ...modelRates])
            if (row.fields[k]) draft.fields[k].value = row.fields[k].value;
          draft.fields.vision.checked = !!row.fields.vision?.checked;
          draft.fields.provider.dispatchEvent(new Event("change"));
          draft.setAccess(old);
          draft.panel.open = true;
        }
        for (const m of after) {
          const i = rows.findIndex(row => row.saved === m.id);
          if (i < 0) { append(m); continue; }
          const prev = before.find(b => b.id === m.id);
          const f = rows[i].fields;
          if (local[i].label === prev.label) f.label.value = m.label;
          if (local[i].enabled === prev.enabled) f.enabled.checked = m.enabled;
          if (sameAccess(local[i], prev)) rows[i].setAccess(m);
          if (f.provider) {
            // Provider and remote ID are one choice. Never pair a local ID with a different provider on conflict.
            if (local[i].provider === prev.provider && local[i].remote_model === prev.remote_model) {
              f.provider.value = m.provider;
              f.remote_model.value = m.remote_model;
              f.provider.dispatchEvent(new Event("change"));
            }
            if (local[i].vision === prev.vision) f.vision.checked = m.vision;
            if (local[i].context === prev.context) f.context.value = m.context;
          }
          const cacheEdited = cacheRates.some(k => local[i][k] !== prev[k]);
          for (const k of modelRates) {
            if (cacheRates.includes(k) && cacheEdited) continue;
            if (local[i][k] === prev[k]) f[k].value = m[k] ? decimal(m[k] / 1e6) : "";
          }
        }
        add.disabled = rows.length >= 32;
      }
      // Reuse the versioned price editor and its checks. Only the chosen profile is
      // editable here. A conflict reveals the complete set for explicit review.
      function selectProfile(id) {
        let row = id === "new" ? append() : rows.find(item => item.saved === id);
        if (birdRouteName(id)) {
          // Earlier price books may have only the dedicated route. Never infer
          // the other provider's costs or activate a new provider on a price edit.
          row ||= append({ id, label:"Bird35B HF", min_plan:seed.models.find(m => m.id === "bird35").min_plan, enabled:true });
          row.fields.min_plan.parentElement.hidden = true;
          if (row.fields.enabled.checked) row.fields.enabled.parentElement.hidden = true;
        }
        add.hidden = true;
        for (const item of rows) item.panel.hidden = item !== row;
        row.panel.open = true;
        const remove = row.panel.querySelector(":scope > button");
        if (remove) remove.hidden = true;
        return row;
      }
      function showAll() {
        add.hidden = false;
        rows.forEach(row => {
          row.panel.hidden = false;
          const remove = row.panel.querySelector(":scope > button");
          if (remove) remove.hidden = false;
        });
      }
      return { section, values, update, invalid, rebase, selectProfile, showAll };
    }

    // Estimate a monthly allowance independently of model prices. Applying
    // a suggestion only fills this plan's field, and still needs confirmation.
    function allowanceCalculator(id, price, units) {
      const prefix = id + "-allowance-";
      const target = amount(prefix + "target", targetPercent);
      target.required = false;
      const result = h("p", { class:"sub-note", role:"status" });
      const propose = () => suggestedAllowance(price(), priceCents(target.value));
      const apply = button(msg("Utiliser ces crédits", "Use these credits"), () => {
        const cents = propose();
        if (!validAmount(cents) || units.readOnly || units.disabled) return;
        units.value = decimal(cents / 100);
        units.dispatchEvent(new Event("input", { bubbles:true }));
        units.focus();
      }, "btn-outline", { id:"cloud-" + prefix + "apply" });
      target.addEventListener("keydown", e => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        if (!apply.disabled) apply.focus();
      });
      const section = h("details", { class:"sub-cloud-calc" }, [
        h("summary", { text:msg("Calculer les crédits mensuels", "Calculate monthly credits") }),
        label(msg("Marge sur les crédits (%)", "Allowance margin (%)"), target),
        note(msg("Bird déduit cette marge du prix HT et arrondit les crédits au centième inférieur.",
          "Bird subtracts this margin from the price before VAT and rounds credits down to a hundredth.")),
        result, apply,
      ]);
      function update() {
        const cents = propose();
        apply.disabled = !validAmount(cents) || priceCents(units.value) === cents || units.readOnly || units.disabled;
        result.textContent = !validAmount(price()) ? msg("Saisissez un prix mensuel TTC.", "Enter a monthly price including VAT.")
          : !Number.isInteger(cents) ? msg("Saisissez de 0 à 99,99 %.", "Enter 0 to 99.99%.")
          : !cents ? msg("L’enveloppe calculée est inférieure à 0,01 crédit.", "The allowance is below 0.01 credits.")
          : cash(price() / 120) + msg(" HT · ", " excl. VAT · ") + credits(cents * 10000);
      }
      target.addEventListener("input", update);
      units.addEventListener("input", update);
      update();
      return { section, update, target, apply };
    }

    function planFields(seed) {
      const section = h("details", { class: "sub-access sub-cloud-plans" }, [
        h("summary", { text: msg("Forfaits de la page À propos", "Plans on the About page") }),
        note(msg("Prix mensuels TTC, TVA de 20 %. La marge sur les crédits se calcule sur le prix HT. Le texte et les images partagent la même enveloppe.",
          "Monthly prices include 20% VAT. The allowance margin uses the price before VAT. Text and images share one allowance.")),
      ]);
      const rows = seed.plans.map(({ id, price_cents, credit_cents, months }) => {
        const cost = amount(id + "-price", price_cents / 100);
        cost.disabled = id === "free";
        const units = amount(id + "-credits", credit_cents / 100);
        section.append(h("fieldset", { class: "sub-fields" }, [
          h("legend", { text: names[id] }), label(msg("Prix TTC (€)", "Price incl. VAT (€)"), cost),
          label(msg("Crédits", "Credits"), units),
        ]));
        if (months === 12) {
          const annual = h("output", { for: cost.id });
          const update = () => {
            const cents = priceCents(cost.value);
            annual.value = validAmount(cents) ? euro(cents * months / 100) + msg(" en une fois par an", " billed annually") : "—";
          };
          cost.addEventListener("input", update);
          update();
          section.append(annual);
        }
        const calculator = id === "free" ? null : allowanceCalculator(id, () => priceCents(cost.value), units);
        if (calculator) section.append(calculator.section);
        const margin = planMargin(id);
        section.append(margin.section);
        return { id, months, cost, units, calculator, margin };
      });
      section.addEventListener("invalid", () => { section.open = true; }, true);
      function values() {
        return rows.map(({ id, months, cost, units }) => ({
          id, months, price_cents: priceCents(cost.value), credit_cents: priceCents(units.value),
        }));
      }
      function invalid(plans, showError) {
        for (const [i, plan] of plans.entries()) {
          const badPrice = plan.id !== "free" && !validAmount(plan.price_cents);
          if (!badPrice && validAmount(plan.credit_cents)) continue;
          section.open = true;
          showError(badPrice ? msg("Saisissez un montant de 0,01 € à 100 000 € avec deux décimales au maximum.",
            "Enter €0.01 to €100,000 with up to two decimal places.") : msg("Saisissez de 0,01 à 100 000 crédits avec deux décimales au maximum.",
            "Enter 0.01 to 100,000 credits with up to two decimal places."));
          (badPrice ? rows[i].cost : rows[i].units).focus();
          return true;
        }
        return false;
      }
      const summary = plans => plans.map(p => names[p.id] + " " + price(p.price_cents) + " · " +
        num(p.credit_cents / 100) + msg(" crédits", " credits")).join(", ");
      function rebase(before, after) {
        values().forEach((p, i) => {
          if (p.price_cents === before[i].price_cents) {
            rows[i].cost.value = decimal(after[i].price_cents / 100);
            rows[i].cost.dispatchEvent(new Event("input"));
          }
          if (p.credit_cents === before[i].credit_cents) rows[i].units.value = decimal(after[i].credit_cents / 100);
        });
      }
      return { section, values, invalid, summary, rebase, update: m => rows.forEach(r => { r.calculator?.update(); r.margin.update(m); }) };
    }

    function editCredits(seed, plan, bundle, back) {
      const { dlg, form, error, submit, actions, reject, showError, saving } = modal(
        msg("Crédits mensuels", "Monthly credits") + " · " + nameOf(plan), back);
      const units = amount("monthly-credits", bundle.credit_cents / 100);
      const margins = h("p", { class:"sub-note", role:"status" });
      const detail = planMargin(plan.id, plan);
      // Reuse the versioned price book. Never send an account edit or change a neighbouring plan.
      function quote() {
        const n = priceCents(units.value);
        const plans = seed.plans.map(p => p === bundle ? { ...p, credit_cents:n } : p);
        const body = { ...seed, plans };
        const estimate = validAmount(n) && simulate(body);
        detail.update(estimate);
        submit.disabled = !estimate || n === bundle.credit_cents;
        margins.className = "error";
        margins.hidden = Boolean(estimate);
        margins.textContent = msg("Saisissez entre 0,01 et 100 000 crédits, avec deux décimales au maximum.",
          "Enter 0.01 to 100,000 credits with up to two decimals.");
        return { body, n };
      }
      form.append(note(msg("Prix public", "Public price") + " " + price(bundle.price_cents)),
        label(msg("Crédits Bird par compte et par mois", "Bird credits per account per month"), units),
        note(contractTerms),
        detail.section, creditRates(seed, plan), margins, error, actions);
      if (bundle.price_cents) {
        const calc = allowanceCalculator("monthly", () => bundle.price_cents, units);
        const action = quickMargin(calc.target, calc.apply, msg("Crédits à 40 %", "Credits at 40%"));
        detail.section.before(action, calc.section);
      }
      units.addEventListener("input", () => { error.hidden = true; quote(); });
      quote();
      form.onsubmit = async event => {
        event.preventDefault();
        if (submit.disabled || !current()) return;
        const { body, n } = quote();
        if (submit.disabled || !await askConfirm({
          primary:true, ok:save, title:msg("Ajuster les crédits de ", "Edit credits for ") + nameOf(plan) + " ?",
          body:num(bundle.credit_cents / 100) + " → " + allowance({credit_cents:n}) + ". " + contractTerms + " " +
            msg("Le prix, les accès et les autres offres restent inchangés. Aucun paiement.", "Prices, access and other plans stay unchanged. No payment."),
        }) || !current() || !dlg.open) return;
        saving(true);
        const r = await call(cloudPath, { method:"POST", body });
        if (!current() || !dlg.open) return;
        saving(false);
        if (r.status === 409) {
          units.readOnly = true;
          showError(msg("La grille a changé. Votre saisie n’a pas été appliquée.", "The catalogue changed. Your edit was not applied."));
          const reload = button(msg("Actualiser", "Refresh"), () => { dlg.close(); refresh(back.id); });
          submit.replaceWith(reload);
          reload.focus();
          return;
        }
        if (!r.ok) return reject(r);
        if (!r.data?.ok || !savedPricing(body, r.data.pricing))
          return showError(msg("Enregistrement non confirmé. Votre saisie est conservée.", "Save not confirmed. Your edits are still here."));
        saving(true);
        await reloadPlans(r.data.pricing);
        if (!current() || !dlg.open) return;
        dlg.close();
        imageRates = r.data.image_rates;
        render(r.data.pricing, false);
        document.getElementById(back.id)?.focus();
        toast(msg("Crédits mensuels mis à jour.", "Monthly credits updated."));
      };
      dlg.showModal();
      units.select();
    }

    function openPricing(seed, back, profileId, focusPlan) {
      const bird = birdRouteName(profileId);
      const rateOnly = back.id === "quick-rate";
      const focused = rateOnly || !!focusPlan;
      const profileName = rateOnly ? rateName(seed.models.find(row => row.id === profileId)) : bird;
      const caption = profileName || (focusPlan ? planLabel(focusPlan) : !profileId ? title : profileId === "new" ? msg("Ajouter un modèle", "Add a model")
        : msg("Modifier le modèle", "Edit model"));
      const { dlg, form, error, submit, actions, reject, showError, saving } = modal(caption, back);
      const models = modelFields(seed);
      const profile = profileId && models.selectProfile(profileId);
      if (rateOnly) {
        // Routing, permissions and energy each have a separate editor.
        for (const element of profile.panel.querySelectorAll(":scope > :is(.sub-fields:not(.sub-rate-main), .sub-external, fieldset, label)")) element.hidden = true;
      } else if (profile && seed.models.some(m=>m.id===profileId)) profile.cache.after(energyEditor(profileId));
      const topup = amount("topup", seed.topup_cents / 100);
      const publish = h("input", { type: "checkbox", id: "cloud-publish", checked: seed.published });
      const plans = planFields(seed);
      const review = h("div", { class: "sub-cloud-review", hidden: true });
      const scope = focusPlan ? contractTerms + " " + noCharge : profileName ? msg("Ces tarifs ne changent ni le fournisseur sélectionné ni les forfaits.",
        "These rates do not change the selected provider or plans.") : msg("La publication met à jour les prix des offres standard actives et les accès par forfait. Aucun paiement ne sera déclenché.",
        "Publishing updates active standard plan prices and model access by plan. No payment will be taken.") + (profile ? "" : " " + contractTerms);
      const topupField = label(msg("Recharge minimum (€ TTC)", "Minimum top-up (EUR incl. VAT)"), topup);
      const publishField = h("label", { class:"sub-cloud-toggle" },
        [publish, msg("Afficher tous ces tarifs sur la page À propos", "Show all these prices on the About page")]);
      const sharedFields = [topupField, plans.section, publishField];
      if (profile) sharedFields.forEach(field => { field.hidden = true; });
      if (focusPlan) {
        models.section.hidden = topupField.hidden = publishField.hidden = true;
        let skip = false;
        for (const element of plans.section.children) {
          if (element.matches("fieldset")) skip = !element.querySelector("#cloud-" + focusPlan + "-credits");
          if (skip) element.hidden = true;
        }
      }
      form.append(models.section, topupField, plans.section, publishField,
        note((profile || focused) && !seed.published ? msg("Brouillon. Publiez depuis Tarifs et marges pour ouvrir les accès.",
          "Draft. Publish in Pricing and margins to grant access.") : scope), review, error, actions);
      function readPricing() {
        // A shortcut can only change its own visible values. Preserve every
        // other rate, access list and route exactly as read from this version.
        if (rateOnly) {
          const values = models.values();
          return { ...seed, models:seed.models.map((row, i) => {
            if (row.id !== profileId) return row;
            const updated = { ...row };
            for (const key of modelRates) {
              if (key in values[i]) updated[key] = values[i][key];
              else delete updated[key];
            }
            return updated;
          }) };
        }
        if (focusPlan) {
          const entries = plans.values();
          return { ...seed, plans:seed.plans.map((row, i) => row.id === focusPlan ? entries[i] : row) };
        }
        return { published: publish.checked, models: models.values(),
          topup_cents: priceCents(topup.value), plans: plans.values() };
      }
      function estimate() {
        const p = readPricing();
        const m = simulate(p);
        models.update(p.models, m?.models);
        plans.update(m);
      }
      form.addEventListener("input", () => {
        if (!submit.disabled) error.hidden = true;
        estimate();
      });
      estimate();
      let baseline = seed;
      async function compare() {
        saving(true);
        const r = await call(cloudPath);
        saving(false);
        if (!current() || !dlg.open) return dlg.close();
        if (r.status === 401) return reject(r);
        if (!r.ok || !r.data?.ok || !validCloudPricing(r.data.pricing)) {
          submit.disabled = true;
          showError(msg("Comparaison indisponible. Votre saisie est conservée.", "Couldn’t load current prices. Your edits are still here."));
          return;
        }
        // Keep local edits, but adopt concurrent changes where this form still has the old values.
        const next = r.data.pricing;
        if (profile) {
          models.showAll();
          sharedFields.forEach(field => { field.hidden = false; });
        }
        models.rebase(baseline.models, next.models);
        if (priceCents(topup.value) === baseline.topup_cents) topup.value = decimal(next.topup_cents / 100);
        if (publish.checked === baseline.published) publish.checked = next.published;
        plans.rebase(baseline.plans, next.plans);
        baseline = next;
        estimate();
        error.hidden = true;
        review.replaceChildren(h("strong", { text: msg("Version enregistrée", "Saved version") + " · " + publishedLabel(baseline.published) }),
          note(rates(baseline)), note(plans.summary(baseline.plans)),
          note(msg("Vérifiez votre saisie avant de remplacer cette version.", "Review your edits before replacing this version.")));
        review.scrollIntoView({ block: "nearest" });
        submit.focus();
      }
      form.onsubmit = async e => {
        e.preventDefault();
        if (!current() || submit.disabled) return;
        const body = { version: baseline.version, ...readPricing() };
        if (models.invalid(body.models, showError)) return;
        if (!validAmount(body.topup_cents)) {
          showError(msg("Saisissez une recharge entre 0,01 € et 100 000 € avec deux décimales au maximum.",
            "Enter a top-up from €0.01 to €100,000 with up to two decimal places."));
          return topup.focus();
        }
        if (plans.invalid(body.plans, showError)) return;
        const estimate = cloudMargin(body);
        if (!estimate) return showError(errors.invalid);
        const confirmTitle = focusPlan && body.published ? msg("Publier cette offre ?", "Publish this plan?")
          : profileName && body.published ? msg("Publier ces tarifs ?", "Publish these rates?")
          : body.published ? msg("Publier les forfaits et tarifs sur la page À propos ?", "Publish plans and prices on the About page?")
          : baseline.published ? msg("Retirer tous ces tarifs de la page À propos ?", "Remove all these prices from the About page?")
          : msg("Remplacer le brouillon ?", "Replace the draft?");
        const selected = profileName && body.models.find(m => m.id === profileId);
        const description = focusPlan ? plans.summary(body.plans.filter(p => p.id === focusPlan)) : selected ? [profileName, msg("1 M de jetons", "1M tokens"),
          msg("Entrée", "Input") + " · " + rateSummary(selected.cost_input_micros, selected.input_micros),
          msg("Sortie", "Output") + " · " + rateSummary(selected.cost_output_micros, selected.output_micros),
          selected.cached_input_micros && "Cache · " + rateSummary(selected.cost_cached_input_micros, selected.cached_input_micros),
          !selected.enabled && msg("Tarif désactivé", "Rate disabled"),
        ].filter(Boolean).join(" · ") : rates(body) + ". " + plans.summary(body.plans);
        if ((body.published || baseline.published || baseline !== seed) && !await askConfirm({
          primary: true, title: confirmTitle, body: description + ". " + scope,
          ok: body.published ? msg("Publier", "Publish") : save,
        })) return;
        if (!current() || !dlg.open) return dlg.close();
        saving(true);
        const r = await call(cloudPath, { method: "POST", body });
        saving(false);
        if (!current() || !dlg.open) return dlg.close();
        if (r.status === 409 && (bird || focused)) {
          submit.disabled = true;
          showError(changedRates);
          return;
        }
        if (r.status === 409) {
          submit.disabled = true;
          review.hidden = false;
          review.replaceChildren(button(msg("Comparer les versions", "Compare versions"), compare));
          showError(msg("Les tarifs ont changé. Comparez les versions avant d’enregistrer.",
            "Prices have changed. Compare versions before saving."));
          return;
        }
        const p = r.data?.pricing;
        if (!r.ok || !r.data?.ok || !savedPricing(body, p)) {
          if (r.status === 401 || r.status === 422) return reject(r);
          return showError(msg("Enregistrement non confirmé. Votre saisie est conservée.", "Save not confirmed. Your edits are still here."));
        }
        saving(true);
        await reloadPlans(p);
        if (!current() || !dlg.open) return;
        dlg.close();
        imageRates = r.data.image_rates;
        render(p, profile ? profile.fields.id.value.trim() : focusPlan ? "quick-public" : true);
        toast(profile && !bird ? msg("Modèle enregistré.", "Model saved.") : msg("Tarifs BirdCloud enregistrés.", "BirdCloud prices saved."));
      };
      dlg.showModal();
      if (focusPlan) {
        plans.section.open = true;
        const control = form.querySelector("#cloud-" + focusPlan + (focusPlan === "free" ? "-credits" : "-price"));
        control?.focus();
        control?.scrollIntoView({ block:"center" });
      } else if (profile) (profileName ? profile.fields.cost_input_micros : profile.saved ? profile.fields.label : profile.fields.id).focus();
    }
    load(false);
    return card;
  }

  function dashboard(manageModels = false) {
    const title = msg("Offres et tarification", "Plans and pricing");
    const dashboard = h("section", { class: "sub-root", "aria-label": title });
    const newPlan = button(msg("Créer une offre", "Create plan"), e => edit(e.currentTarget), "btn-primary", { id: "sub-create" });
    const members = button(msg("Voir les comptes", "View accounts"), () => selectTab("users", true), "btn-outline", { id: "sub-accounts" });
    const tracked = monthly;
    const history = trend(data.daily, data.today);
    dashboard.append(h("header", { class: "sub-header" }, [h("h2", { text: title }), members, newPlan]),
      tracked ? dailyDetails(msg("Activité quotidienne", "Daily activity"), history) : history, cloudPricing(manageModels), h("div", {}, [
        h("h3", { text: tracked ? msg("Offres et crédits mensuels", "Plans and monthly credits") : msg("Offres et limites quotidiennes", "Plans and daily limits") }),
        note(contractTerms + " " + noCharge),
      ]));
    dashboard.append(planCards());
    return dashboard;
  }

  function planCards() {
    modelSlots.clear();
    budgetSlots.clear();
    for (const p of data.plans) {
      modelSlots.set(p.id, h("div", { class:"sub-plan-models" }));
      budgetSlots.set(p.id, h("div"));
      planBudget(p);
    }
    const order = ["anon", "free", "essential", "plus", "pro", "max"];
    const rank = p => order.includes(p.id) ? order.indexOf(p.id) : order.length;
    const cards = [...data.plans].sort((a,b) => rank(a) - rank(b)).map(p => h("article", { class: "sub-card" }, [
      h("div", { class: "sub-row" }, [h("h4", { text: nameOf(p) }), h("span", { class: "sub-status " + p.status, text: status[p.status] })]),
      h("p", { class: "sub-price", text: price(p.price_cents) }),
      budgetSlots.get(p.id),
      h("div", { class:"sub-machine-link" }, [h("p", { class:"sub-note sub-workspace", text:workspace(p) }),
        paidAccount(p) && button(msg("Configurer", "Configure"), e => {
          edit(e.currentTarget, p);
          document.getElementById("sub-sandbox")?.focus();
        }, "btn-quiet", { id:"sub-vm-" + p.id, "aria-label":msg("Configurer les machines de ", "Configure machines for ") + nameOf(p) }),
      ]),
      modelSlots.get(p.id),
      h("div", { class: "sub-row" }, [note(p.id === "anon" ? msg("Sans compte", "No account needed") : count(p.members)),
        button(msg("Modifier", "Edit"), e => edit(e.currentTarget, p), "btn-outline", {
          id: "sub-edit-" + p.id, "aria-label": msg("Modifier ", "Edit ") + nameOf(p),
        })]),
    ]));
    return h("div", { class: "sub-cards" }, cards);
  }
  return { dashboard, account, tracked: monthly, imagePrices, energyEditor,
    profiles: (link, prices, configuration) => cloudPricing(false, link, prices, configuration) };
}
