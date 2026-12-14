// Owner-only catalogue. Keep the numbers received from the server in memory for this view only.
import { cloudMargin } from "./cloud-margin.js";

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
const validCredits = n => positiveInt(n, 1_000_000);
const samePlans = (a, b) => a.every((p, i) => p.credits === b[i].credits && p.price_cents === b[i].price_cents);

export function tokenRateMicros(input) {
  const rate = scaledPrice(input, 6);
  return validRate(rate) ? rate : NaN;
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

export function validatePlan(p) {
  if (!p.name.trim() || p.name.length > 50 || /[\p{C}\p{Z}]/u.test(p.name.replaceAll(" ", ""))) return "name";
  if (!slug.test(p.id) || (!p.version && ["anon", "free", "pro"].includes(p.id))) return "id";
  if (p.price_cents !== null && (!Number.isSafeInteger(p.price_cents) || p.price_cents < 0 || p.price_cents > 10000000)) return "price";
  for (const key of ["messages", "agent"]) {
    if (!Number.isInteger(p[key]) || p[key] < 0 || p[key] > 1000000) return key;
  }
  if (p.messages && p.agent > p.messages) return "agent";
  return null;
}

export function assignable(plans, currentId) {
  return plans.filter(p => p.status === "active" && p.id !== currentId && p.id !== "anon" && p.tier !== "anon");
}

export function planAccess(plan) {
  const access = plan?.access || {};
  const flags = ["chat", "agent", "files", "studio", "office", "connectors"];
  return {
    max_reflexion: access.max_reflexion ?? "albatros",
    ...Object.fromEntries(flags.map(k => [k, access[k] ?? true])),
    images: plan?.id === "anon" ? null : access.images ?? null,
  };
}

export function subscriptions(data, { h, call, toast, failed, askConfirm, selectTab, shortDate, current, lang, refresh }) {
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
    chat: msg("Chat hébergé", "Hosted chat"), agent: msg("Missions du mode Agent", "Agent mode tasks"),
    files: msg("Pièces jointes du chat", "Chat attachments"), studio: msg("Exécution Studio", "Studio runs"),
    office: msg("Agent Microsoft 365", "Microsoft 365 agent"), connectors: msg("Connecteurs du chat", "Chat connectors"),
  };
  const imageLabel = msg("Images par jour", "Daily images");
  const defaultLabel = msg("Par défaut", "Default");
  const permissionKeys = anon => Object.keys(permissions).filter(k => !anon || k !== "office");
  const maxLevel = msg("Réflexion maximale", "Maximum reasoning");
  const nameOf = p => p.id === "anon" ? msg("Non connecté", "Signed out") : p.name;
  const cancel = msg("Annuler", "Cancel");
  const save = msg("Enregistrer", "Save");
  const noCharge = msg("Tarifs indicatifs. Aucun paiement ne sera déclenché.", "Prices are indicative. No payment will be taken.");
  const errors = {
    conflict: msg("Cette offre a changé. Actualisez les données avant de réessayer.", "This plan changed. Refresh the data before retrying."),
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
  const summary = p => [nameOf(p), price(p.price_cents), msg("Messages par jour ", "Daily messages ") + limit(p.messages),
    labels.agent + " " + limit(p.agent)].join(" · ");

  function accessSummary(p) {
    const anon = p.id === "anon";
    const a = planAccess(p);
    const off = permissionKeys(anon).filter(k => !a[k]).map(k => permissions[k]);
    const parts = [maxLevel + " " + levels[a.max_reflexion]];
    if (!anon) parts.push(imageLabel + " " + (a.images ?? defaultLabel));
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

  function accessEditor(seed) {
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
    section.append(label(maxLevel, level), note(msg("Le chat peut utiliser ce niveau et tous les niveaux inférieurs.",
      "Chat can use this level and all lower levels.")), toggles);
    const images = h("input", { id: "sub-images", type: "number", min: 0, max: 1000, inputmode: "numeric",
      value: initial.images ?? "", placeholder: defaultLabel });
    if (!anon) {
      images.addEventListener("invalid", () => { section.open = true; });
      section.append(label(imageLabel, images), note(msg("0 interdit les images. Laissez vide pour utiliser la limite de l’installation.",
        "0 blocks images. Leave blank for the installation default.")));
    }
    return { section, values: () => ({ ...initial, max_reflexion: level.value,
      ...Object.fromEntries(controls.map(([key, box]) => [key, box.checked])),
      images: !anon && images.value !== "" ? images.valueAsNumber : null }) };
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
    const messages = cap("messages"), agent = cap("agent");
    if (proposal) form.append(note(existing
      ? msg("Prix BirdCloud prérempli. Prix actuel de l’offre ", "BirdCloud price prefilled. Current account plan price ") + price(seed.price_cents) + "."
      : msg("Prix BirdCloud prérempli. Choisissez les accès et les limites de cette offre. Aucun compte ne lui sera attribué.",
        "BirdCloud price prefilled. Choose access and limits for this plan. No account will be assigned.")));
    if (anon) form.append(note(msg("Ces limites s’appliquent aux visiteurs sans connexion. Cette offre ne peut pas être attribuée à un compte.",
      "These limits apply to visitors who are signed out. This plan cannot be assigned to an account.")));
    else form.append(
      h("div", { class: "sub-fields" }, [
        label(msg("Nom", "Name"), name), label(msg("Identifiant", "ID"), id),
        label(msg("Niveau d’accès", "Access tier"), tier), label(msg("État", "Status"), mode),
      ]),
      label(msg("Tarif mensuel en euros", "Monthly price in euros"), euro), note(noCharge));
    form.append(h("fieldset", { class: "sub-fields" }, [
        h("legend", { text: msg("Limites quotidiennes", "Daily limits") }),
        label(labels.messages, messages), label(labels.agent, agent),
      ]), note(msg("0 signifie sans limite pour les messages et missions. Chaque mission compte aussi comme un message.",
        "0 means unlimited for messages and tasks. Each task also counts as a message.")));
    if (locked && !anon) form.append(note(seed.members ? msg("Le niveau et l’état sont verrouillés tant que des comptes utilisent cette offre.",
      "The tier and status are locked while accounts use this plan.") : msg("Le niveau et l’état de cette offre sont fixes.", "This plan’s tier and status are fixed.")));
    const access = accessEditor(seed);
    form.append(access.section, error, actions);
    form.onsubmit = async e => {
      e.preventDefault();
      if (submit.disabled || !current()) return;
      const body = { id: id.value, name: name.value.trim(), price_cents: priceCents(euro.value), tier: anon ? "anon" : tier.value,
        messages: messages.valueAsNumber, agent: agent.valueAsNumber, status: mode.value, version: seed?.version || 0,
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
          agent: msg("Les missions ne peuvent pas dépasser le nombre de messages.", "The task limit can’t exceed the message limit."),
        }[problem] || errors.invalid);
        form.querySelector("#sub-" + problem).focus();
        return;
      }
      if (live || body.status === "active") {
        const impact = live && !anon ? count(seed.members) + msg(" sur cette offre. ", " on this plan. ") : "";
        if (!await askConfirm({ primary: true, title: msg("Appliquer ces changements ?", "Apply these changes?"),
          body: impact + summary(body) + " · " + status[body.status] + ". " + accessSummary(body) + ". " + noCharge, ok: save })) return;
      }
      if (!current() || !dlg.open) return;
      saving(true);
      const r = await call("/api/admin/subscriptions", { method: "POST", body });
      saving(false);
      if (!r.ok || !r.data?.ok || r.data.plan?.id !== body.id) return reject(r);
      dlg.close();
      toast(msg("Offre enregistrée.", "Plan saved."));
      refresh("sub-edit-" + body.id);
    };
    dlg.showModal();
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
    if (!r.ok || !r.data?.ok || !plan?.id || !Array.isArray(days) || !days.length) return reject(r);
    const selectable = assignable(data.plans, plan.id);
    const pick = select("sub-assignment", plan.id, [plan, ...selectable].map(p => [p.id, p.name]));
    const recap = h("div", { class: "sub-selected" });
    const selected = () => selectable.find(p => p.id === pick.value);
    pick.onchange = () => {
      const next = selected();
      submit.disabled = !next;
      recap.replaceChildren(note(summary(next || plan)));
    };
    submit.textContent = msg("Changer d’offre", "Change plan");
    submit.hidden = false;
    pick.onchange();
    form.insertBefore(trend(days, days.at(-1), true), error);
    form.insertBefore(label(msg("Abonnement", "Subscription"), pick), error);
    form.insertBefore(recap, error);
    form.onsubmit = async e => {
      e.preventDefault();
      const next = selected();
      if (!next || submit.disabled || !current()) return;
      if (!await askConfirm({ primary: true, title: msg("Changer l’offre de ce compte ?", "Change this account’s plan?"),
        body: user.email + " · " + plan.name + " → " + summary(next) + ". " + accessSummary(next) + ". " + noCharge, ok: submit.textContent })) return;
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

  // The BirdCloud price book is independent of the quotas granted to individual accounts.
  function cloudPricing() {
    const title = msg("Tarifs BirdCloud", "BirdCloud prices");
    const card = h("section", { class: "sub-cloud", id: "cloud-pricing", "aria-label": title });
    const publishedLabel = live => live ? msg("Publié", "Published") : status.draft;
    const euro = value => new Intl.NumberFormat(locale, { style: "currency", currency: "EUR",
      maximumFractionDigits: 8 }).format(value);
    const rates = p => msg("Entrée ", "Input ") + euro(p.input_micros / 1e6) +
      msg(" · Sortie ", " · Output ") + euro(p.output_micros / 1e6) +
      msg(" par million de jetons · Recharge minimum ", " per million tokens · Minimum top-up ") + euro(p.topup_cents / 100);
    const heading = h("h3", { text: title });
    const paid = [msg("Essentiel", "Essential"), "Plus", "Premium"];
    const names = { free: msg("Découverte", "Discovery"), essential: paid[0], plus: paid[1], pro: paid[2] };
    const percent = rate => rate > .59995 && rate < .60 ? msg("< 60 %", "< 60%") :
      new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 2 }).format(rate);
    const marginWarning = msg("Marge inférieure à 60 %. Publication bloquée.", "Margin below 60%. Publishing is blocked.");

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
      return h("details", { class: "sub-cloud-compare", open: !!card.querySelector(".sub-cloud-compare[open]") }, [
        h("summary", { text: msg("Comparer avec les offres des comptes", "Compare with account plans") }),
        note(msg("Prix mensuels TTC comparés par identifiant exact. Un même prix ne garantit ni les mêmes accès ni les mêmes limites.",
          "Monthly prices including VAT, matched by exact ID. Equal prices do not imply equal access or limits.")),
        h("ul", {}, rows),
      ]);
    }

    function render(p, focus) {
      const edit = button(msg("Modifier les tarifs", "Edit prices"), () => openPricing(p, edit), "btn-outline",
        { id: "cloud-edit", "aria-haspopup": "dialog" });
      card.replaceChildren(h("div", {}, [
        h("div", { class: "sub-cloud-heading" }, [heading, h("span", { class: "sub-status " + (p.published ? "active" : "draft"),
          text: publishedLabel(p.published) })]),
        note(msg("À la demande · ", "Pay as you go · ") + rates(p)),
        !cloudMargin(p).ok && h("p", { class: "error", text: marginWarning }),
      ]), edit, comparison(p));
      if (focus) edit.focus();
    }

    async function load(retry) {
      card.replaceChildren(heading, h("p", { class: "sub-note", role: "status", text: msg("Chargement…", "Loading…") }));
      const r = await call(cloudPath);
      if (!current()) return;
      if (r.status === 401) return failed(r);
      if (r.ok && r.data?.ok && validCloudPricing(r.data.pricing)) return render(r.data.pricing, retry);
      const again = button(msg("Réessayer", "Retry"), () => load(true));
      card.replaceChildren(h("div", {}, [heading, note(msg("Tarifs indisponibles.", "Prices unavailable."))]), again);
      if (retry) again.focus();
    }

    const decimal = value => String(value).replace(".", msg(",", "."));
    const amount = (id, value) => h("input", { id: "cloud-" + id, inputmode: "decimal", autocomplete: "off",
      value: decimal(value), required: true });

    function planFields(seed) {
      const section = h("details", { class: "sub-access sub-cloud-plans" }, [
        h("summary", { text: msg("Forfaits de la page À propos", "Plans on the About page") }),
        note(msg("Prix TTC et crédits par mois pour un compte.", "Monthly prices including VAT and credits per account.")),
      ]);
      const rows = seed.plans.map(({ id, price_cents, credits, months }) => {
        const cost = amount(id + "-price", price_cents / 100);
        cost.disabled = id === "free";
        const units = h("input", { id: "cloud-" + id + "-credits", inputmode: "numeric", autocomplete: "off",
          value: credits, required: true });
        section.append(h("fieldset", { class: "sub-fields" }, [
          h("legend", { text: names[id] }), label(msg("Prix (€)", "Price (€)"), cost), label(msg("Crédits", "Credits"), units),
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
        return { id, months, cost, units };
      });
      section.addEventListener("invalid", () => { section.open = true; }, true);
      function values() {
        return rows.map(({ id, months, cost, units }) => ({
          id, months, price_cents: priceCents(cost.value), credits: /^\d+$/.test(units.value) ? Number(units.value) : NaN,
        }));
      }
      function invalid(plans, showError) {
        for (const [i, plan] of plans.entries()) {
          const badPrice = plan.id !== "free" && !validAmount(plan.price_cents);
          if (!badPrice && validCredits(plan.credits)) continue;
          section.open = true;
          showError(badPrice ? msg("Saisissez un montant de 0,01 € à 100 000 € avec deux décimales au maximum.",
            "Enter €0.01 to €100,000 with up to two decimal places.") : msg("Saisissez un nombre entier de 1 à 1 000 000 crédits.",
            "Enter 1 to 1,000,000 credits as a whole number."));
          (badPrice ? rows[i].cost : rows[i].units).focus();
          return true;
        }
        return false;
      }
      const summary = plans => plans.map(p => names[p.id] + " " + price(p.price_cents) + " · " +
        num(p.credits) + msg(" crédits", " credits")).join(", ");
      function rebase(before, after) {
        values().forEach((p, i) => {
          if (p.price_cents === before[i].price_cents) {
            rows[i].cost.value = decimal(after[i].price_cents / 100);
            rows[i].cost.dispatchEvent(new Event("input"));
          }
          if (p.credits === before[i].credits) rows[i].units.value = after[i].credits;
        });
      }
      return { section, values, invalid, summary, rebase };
    }

    function marginPanel() {
      const stats = h("dl", { class: "sub-cloud-stats" });
      const warning = h("p", { class: "error", id: "cloud-warning" });
      const section = h("section", { class: "sub-cloud-margins", "aria-live": "polite" }, [
        h("strong", { text: msg("Marges estimées · objectif 60 %", "Estimated margins · 60% target") }), stats, warning,
        h("details", {}, [
          h("summary", { text: msg("Hypothèses de calcul", "Pricing assumptions") }),
          note(msg("Par million de jetons hors cache, 0,06 $ en entrée et 0,36 $ en sortie. Parité euro-dollar, TVA de 20 %, frais de 2,2 % TTC et 0,25 € par paiement.",
            "Per million uncached tokens, $0.06 for input and $0.36 for output. EUR/USD at parity, 20% VAT, fees of 2.2% on the VAT-inclusive price plus €0.25 per payment.")),
          note(msg("À la demande, le calcul retient la recharge minimum et réserve 10 % du revenu HT à l’exploitation.",
            "Pay-as-you-go margins assume the minimum top-up and reserve 10% of revenue excluding VAT for operations.")),
          note(msg("Forfaits de Découverte à Premium, avec tous les crédits consommés. Le calcul retient 900, 60, 30 et 10 comptes actifs, avec 0,02 €, 0,10 €, 0,50 € et 2 € de coûts mensuels hors jetons par compte.",
            "Plans from Discovery to Premium assume full credit use and 900, 60, 30 and 10 active accounts respectively. Monthly non-token costs per account are €0.02, €0.10, €0.50 and €2.")),
        ]),
      ]);
      function update(p) {
        const m = cloudMargin(p);
        const metrics = [[msg("Entrée", "Input"), m?.input], [msg("Sortie", "Output"), m?.output],
          [msg("Forfaits réunis", "All plans"), m?.portfolio]];
        stats.replaceChildren(...metrics.map(([name, value]) => h("div", {}, [
          h("dt", { text: name }), h("dd", { class: value < .60 ? "error" : "", text: m ? percent(value) : "—" }),
        ])));
        warning.hidden = !m || m.ok;
        if (warning.hidden) return;
        const reasons = [marginWarning];
        if (!Number.isFinite(m.minInput)) reasons.push(msg("Augmentez la recharge minimum.", "Increase the minimum top-up."));
        else {
          if (p.input_micros < m.minInput) reasons.push(msg("Entrée minimum ", "Minimum input ") + euro(m.minInput / 1e6) + ".");
          if (p.output_micros < m.minOutput) reasons.push(msg("Sortie minimum ", "Minimum output ") + euro(m.minOutput / 1e6) + ".");
        }
        m.bundles.forEach((value, i) => { if (value < .60) reasons.push(paid[i] + " " + percent(value) + "."); });
        if (m.portfolio < .60) reasons.push(msg("Revoyez l’ensemble des forfaits.", "Review the combined plan margins."));
        if (p.published) reasons.push(msg("Décochez la publication pour enregistrer en privé.", "Uncheck publishing to save privately."));
        warning.textContent = reasons.join(" ");
      }
      return { section, update };
    }

    function openPricing(seed, back) {
      const { dlg, form, error, submit, actions, reject, showError, saving } = modal(title, back);
      const input = amount("input", seed.input_micros / 1e6);
      const output = amount("output", seed.output_micros / 1e6);
      const topup = amount("topup", seed.topup_cents / 100);
      const publish = h("input", { type: "checkbox", id: "cloud-publish", checked: seed.published });
      const example = h("output", { id: "cloud-sample", for: "cloud-input cloud-output", "aria-live": "polite" });
      const plans = planFields(seed);
      const margins = marginPanel();
      const review = h("div", { class: "sub-cloud-review", hidden: true });
      const scope = msg("Les forfaits et les tarifs au jeton sont indicatifs. Aucun encaissement ni changement de quota.",
        "Plans and token prices are estimates. No payment or quota change.");
      form.append(h("fieldset", { class: "sub-fields" }, [
        h("legend", { text: msg("Euros TTC par million de jetons", "EUR per million tokens, including VAT") }),
        label(msg("Entrée", "Input"), input), label(msg("Sortie", "Output"), output),
      ]), h("div", { class: "sub-cloud-example" }, [
        msg("1 M en entrée et 250 000 en sortie", "1M input and 250,000 output"), example,
      ]), label(msg("Recharge minimum (€ TTC)", "Minimum top-up (EUR incl. VAT)"), topup),
      plans.section, margins.section,
      h("label", { class: "sub-cloud-toggle" }, [publish, msg("Afficher tous ces tarifs sur la page À propos", "Show all these prices on the About page")]),
      note(scope), review, error, actions);
      function readPricing() {
        return { published: publish.checked, input_micros: tokenRateMicros(input.value), output_micros: tokenRateMicros(output.value),
          topup_cents: priceCents(topup.value), plans: plans.values() };
      }
      function estimate() {
        const p = readPricing();
        const total = (p.input_micros + p.output_micros / 4) / 1e6;
        example.value = Number.isFinite(total) ? euro(total) : "—";
        margins.update(p);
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
        if (tokenRateMicros(input.value) === baseline.input_micros) input.value = decimal(next.input_micros / 1e6);
        if (tokenRateMicros(output.value) === baseline.output_micros) output.value = decimal(next.output_micros / 1e6);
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
        const draft = readPricing();
        const { plans: requested, ...prices } = draft;
        const body = { version: baseline.version, ...prices };
        if (!validRate(body.input_micros) || !validRate(body.output_micros)) {
          showError(msg("Saisissez un tarif entre 0,000001 € et 100 000 € avec six décimales au maximum.",
            "Enter a price from €0.000001 to €100,000 with up to six decimal places."));
          return (validRate(body.input_micros) ? output : input).focus();
        }
        if (!validAmount(body.topup_cents)) {
          showError(msg("Saisissez une recharge entre 0,01 € et 100 000 € avec deux décimales au maximum.",
            "Enter a top-up from €0.01 to €100,000 with up to two decimal places."));
          return topup.focus();
        }
        if (plans.invalid(requested, showError)) return;
        if (body.published && !cloudMargin(draft)?.ok) {
          margins.update(draft);
          margins.section.scrollIntoView({ block: "center" });
          publish.focus({ preventScroll: true });
          return;
        }
        if (!samePlans(requested, baseline.plans)) body.plans = requested;
        const confirmTitle = body.published ? msg("Publier les forfaits et tarifs sur la page À propos ?", "Publish plans and prices on the About page?")
          : baseline.published ? msg("Retirer tous ces tarifs de la page À propos ?", "Remove all these prices from the About page?")
          : msg("Remplacer le brouillon ?", "Replace the draft?");
        if ((body.published || baseline.published || baseline !== seed) && !await askConfirm({
          primary: true, title: confirmTitle, body: rates(body) + ". " + plans.summary(requested) + ". " + scope,
          ok: body.published ? msg("Publier", "Publish") : save,
        })) return;
        if (!current() || !dlg.open) return dlg.close();
        saving(true);
        const r = await call(cloudPath, { method: "POST", body });
        saving(false);
        if (!current() || !dlg.open) return dlg.close();
        if (r.status === 409) {
          submit.disabled = true;
          review.hidden = false;
          review.replaceChildren(button(msg("Comparer les versions", "Compare versions"), compare));
          showError(msg("Les tarifs ont changé. Comparez les versions avant d’enregistrer.",
            "Prices have changed. Compare versions before saving."));
          return;
        }
        const p = r.data?.pricing;
        if (!r.ok || !r.data?.ok || !validCloudPricing(p) || p.version !== body.version + 1 || !samePlans(requested, p.plans) ||
          !["published", "input_micros", "output_micros", "topup_cents"].every(k => p[k] === body[k])) {
          if (r.status === 422 && r.code === "margin") return showError(marginWarning);
          if (r.status === 401 || r.status === 422) return reject(r);
          return showError(msg("Enregistrement non confirmé. Votre saisie est conservée.", "Save not confirmed. Your edits are still here."));
        }
        dlg.close();
        render(p, true);
        toast(msg("Tarifs BirdCloud enregistrés.", "BirdCloud prices saved."));
      };
      dlg.showModal();
    }
    load(false);
    return card;
  }

  function dashboard() {
    const title = msg("Abonnements", "Subscriptions");
    const dashboard = h("section", { class: "sub-root", "aria-label": title });
    const newPlan = button(msg("Créer une offre", "Create plan"), e => edit(e.currentTarget), "btn-primary", { id: "sub-create" });
    const members = button(msg("Voir les comptes", "View accounts"), () => selectTab("users", true), "btn-outline", { id: "sub-accounts" });
    dashboard.append(h("header", { class: "sub-header" }, [h("h2", { text: title }), members, newPlan]),
      trend(data.daily, data.today), cloudPricing(), h("div", {}, [
        h("h3", { text: msg("Offres et limites quotidiennes", "Plans and daily limits") }),
        note(noCharge),
      ]));
    const cards = data.plans.map(p => h("article", { class: "sub-card" }, [
      h("div", { class: "sub-row" }, [h("h4", { text: nameOf(p) }), h("span", { class: "sub-status " + p.status, text: status[p.status] })]),
      h("p", { class: "sub-price", text: price(p.price_cents) }), quotas(p),
      h("div", { class: "sub-row" }, [note(p.id === "anon" ? msg("Sans compte", "No account needed") : count(p.members)),
        button(msg("Modifier", "Edit"), e => edit(e.currentTarget, p), "btn-outline", {
          id: "sub-edit-" + p.id, "aria-label": msg("Modifier ", "Edit ") + nameOf(p),
        })]),
    ]));
    dashboard.append(h("div", { class: "sub-cards" }, cards));
    return dashboard;
  }
  return { dashboard, account };
}
