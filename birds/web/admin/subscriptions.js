// Owner-only catalogue. Keep the numbers received from the server in memory for this view only.
const slug = /^[a-z][a-z0-9_]{0,23}$/;
const states = ["active", "draft", "archived"];

export function planId(name) {
  return name.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/^[^a-z]+/, "")
    .replace(/[^a-z0-9]+/g, "_").slice(0, 24).replace(/_+$/, "");
}

export function priceCents(input) {
  const raw = input.trim();
  if (!raw) return null;
  if (!/^\d+(?:[.,]\d{1,2})?$/.test(raw)) return NaN;
  const [whole, fraction = ""] = raw.split(/[.,]/);
  const cents = Number(whole + fraction.padEnd(2, "0"));
  return Number.isSafeInteger(cents) ? cents : NaN;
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

  function edit(back, seed) {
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
    const tier = select("sub-tier", seed?.tier || "free", Object.entries(tiers), locked);
    const mode = select("sub-status", seed?.status || "draft", states.map(k => [k, status[k]]), locked);
    const euro = input("price", seed?.price_cents == null ? "" : String(seed.price_cents / 100).replace(".", msg(",", ".")),
      { inputmode: "decimal", placeholder: msg("Non défini", "Not set") });
    const cap = key => input(key, seed?.[key] ?? "", { type: "number", min: 0, max: 1000000, required: true });
    const messages = cap("messages"), agent = cap("agent");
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

  function dashboard() {
    const title = msg("Abonnements", "Subscriptions");
    const dashboard = h("section", { class: "sub-root", "aria-label": title });
    const newPlan = button(msg("Créer une offre", "Create plan"), e => edit(e.currentTarget), "btn-primary", { id: "sub-create" });
    const members = button(msg("Voir les comptes", "View accounts"), () => selectTab("users", true), "btn-outline", { id: "sub-accounts" });
    dashboard.append(h("header", { class: "sub-header" }, [h("h2", { text: title }), members, newPlan]),
      trend(data.daily, data.today), h("div", {}, [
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
