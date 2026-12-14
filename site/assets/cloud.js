// About page. Selecting a plan previews its models without starting a purchase.
(function () {
  "use strict";
  // Older bookmarks still reach their section now that secondary topics are collapsed by default.
  function showTopic() {
    const section = document.getElementById(location.hash.slice(1));
    const topic = section?.querySelector("details.home-fold.wrap");
    if (topic) topic.open = true;
  }
  showTopic();
  window.addEventListener("hashchange", showTopic);

  const root = document.querySelector("[data-cloud]");
  const panel = root.querySelector("[data-prices]");
  const fallback = root.querySelector("[data-on-request]");
  const cards = [...panel.querySelectorAll("[data-plan]")];
  const tiers = cards.map(card => card.dataset.plan);
  const tier = model => "min_plan" in model ? tiers.indexOf(model.min_plan) : 0;
  const included = (model, id) => model.plan_ids ? model.plan_ids.includes(id) : tier(model) <= tiers.indexOf(id);
  const en = document.documentElement.lang === "en";
  const locale = en ? "en-GB" : "fr-FR";
  const currency = { style: "currency", currency: "EUR", maximumFractionDigits: 2 };
  const whole = new Intl.NumberFormat(locale, { ...currency, minimumFractionDigits: 0 });
  const decimal = new Intl.NumberFormat(locale, currency);
  const precise = new Intl.NumberFormat(locale, { ...currency, maximumFractionDigits: 6 });
  const amount = cents => (cents % 100 ? decimal : whole).format(cents / 100);
  const list = panel.querySelector("[data-models]");
  const planPicker = document.getElementById("cloud-plan");
  const imageLabel = panel.querySelector("[data-image-model]");
  const imageIncluded = panel.querySelector("[data-image-included]");
  const imageExcluded = panel.querySelector("[data-image-excluded]");

  // If any plan or rate is missing, show the on-request copy instead of a partial catalogue.
  function valid(pricing) {
    const within = (n, max) => Number.isSafeInteger(n) && n > 0 && n <= max;
    if (!pricing || !within(pricing.topup_cents, 1e7) || !Array.isArray(pricing.plans) ||
        pricing.plans.length !== cards.length || !Array.isArray(pricing.models) ||
        !within(pricing.models.length, 32)) return false;
    const ids = new Set();
    const labels = new Set();
    for (const model of pricing.models) {
      if (typeof model?.id !== "string" || !/^[a-z][a-z0-9-]{0,47}$/.test(model.id) || ids.has(model.id) ||
          typeof model.label !== "string" || !/^[\p{L}\d .()_+-]{1,48}$/u.test(model.label) ||
          model.label !== model.label.trim() || model.label.includes("  ") || labels.has(model.label.toLowerCase()) ||
          tier(model) < 0 || ("plan_ids" in model && (!Array.isArray(model.plan_ids) ||
            !model.plan_ids.length || model.plan_ids.some(id => !tiers.includes(id)))) ||
          !within(model.input_micros, 1e11) || !within(model.output_micros, 1e11) ||
          ("cached_input_micros" in model && !within(model.cached_input_micros, model.input_micros))) return false;
      ids.add(model.id);
      labels.add(model.label.toLowerCase());
    }
    return cards.every(card => {
      const plan = pricing.plans.find(p => p?.id === card.dataset.plan);
      return plan && plan.months === (plan.id === "essential" ? 12 : 1) &&
        (!("usage_multiple" in plan) || (Number.isSafeInteger(plan.usage_multiple) &&
          plan.usage_multiple > 0 && (plan.id !== "free" || plan.usage_multiple === 1))) &&
        (plan.id === "free" ? plan.price_cents === 0 : within(plan.price_cents, 1e7));
    });
  }

  function schedule(plan) {
    if (!plan.price_cents) return en ? "No payment" : "Sans paiement";
    if (plan.months === 1) return en ? "Billed monthly" : "Facturation mensuelle";
    const total = amount(plan.price_cents * plan.months);
    return total + (en ? " billed annually" : " en une fois par an");
  }

  function show(pricing) {
    const models = [...pricing.models].sort((a,b) => tier(a) - tier(b));
    const selected = planPicker.value || "plus";
    // This is the only public name. Unknown labels and internal routes stay off the page.
    const imageName = pricing.image_model === "birdimage" ? pricing.image_model : "";
    function selectPlan() {
      const current = planPicker.value;
      for (const card of cards) {
        const chosen = card.dataset.plan === current;
        card.toggleAttribute("data-selected", chosen);
        card.querySelector(".cloud-access").setAttribute("aria-pressed", String(chosen));
      }
      const rows = models.filter(m => included(m, current)).map(model => {
        const row = document.createElement("li");
        row.textContent = model.label;
        return row;
      });
      list.replaceChildren(...rows);
      panel.querySelector("[data-empty]").hidden = rows.length > 0;
      const paid = pricing.plans.some(p => p.id === current && p.price_cents > 0);
      imageLabel.textContent = paid ? imageName : "";
      imageIncluded.hidden = !paid;
      imageExcluded.hidden = paid;
    }

    panel.querySelector("[data-comparison]").hidden = !pricing.plans.some(plan => plan.usage_multiple);
    planPicker.replaceChildren();
    for (const card of cards) {
      const plan = pricing.plans.find(p => p.id === card.dataset.plan);
      card.querySelector("[data-price]").textContent = amount(plan.price_cents);
      card.querySelector("[data-schedule]").textContent = schedule(plan);
      const volume = card.querySelector("[data-volume]");
      volume.hidden = !plan.usage_multiple;
      volume.textContent = plan.usage_multiple
        ? (en ? "Usage ×" : "Volume ×") + plan.usage_multiple.toLocaleString(locale)
        : "";
      const name = card.querySelector("h3").textContent;
      const option = document.createElement("option");
      option.value = plan.id;
      option.textContent = name + " · " + amount(plan.price_cents) + (en ? " / month" : " / mois");
      option.selected = plan.id === selected;
      planPicker.append(option);
      const access = card.querySelector(".cloud-access");
      const size = models.filter(model => included(model, plan.id)).length;
      const unit = en ? (size === 1 ? " model" : " models") : (size > 1 ? " modèles" : " modèle");
      access.textContent = size ? (en ? "View " : "Voir ") + size + unit : (en ? "View plan" : "Voir le forfait");
      access.setAttribute("aria-label", name + " · " + access.textContent);
      access.onclick = () => {
        planPicker.value = plan.id;
        selectPlan();
        planPicker.focus({preventScroll: true});
        panel.querySelector(".cloud-meter").scrollIntoView({block: "start"});
      };
    }
    planPicker.onchange = selectPlan;
    selectPlan();

    // Per-token prices belong only to the separate, collapsed pay-as-you-go section.
    panel.querySelector("[data-topup]").textContent = amount(pricing.topup_cents);
    const details = panel.querySelector(".cloud-help");
    details.open = false;
    const rates = details.querySelector("[data-rates]");
    rates.replaceChildren();
    details.ontoggle = () => {
      if (!details.open || rates.childElementCount) return;
      for (const model of models) {
        const row = document.createElement("li");
        const label = document.createElement("strong");
        label.textContent = model.label;
        const read = precise.format(model.input_micros / 1e6);
        const write = precise.format(model.output_micros / 1e6);
        let text = en ? read + " input · " + write + " output" : read + " en entrée · " + write + " en sortie";
        if (model.cached_input_micros) {
          const cached = precise.format(model.cached_input_micros / 1e6);
          text += " · " + cached + (en ? " cached input" : " pour l’entrée en cache");
        }
        row.append(label, text);
        rates.append(row);
      }
    };
    fallback.hidden = true;
    panel.hidden = false;
  }

  async function load() {
    const stop = new AbortController();
    const timeout = setTimeout(() => stop.abort(), 5000);
    root.setAttribute("aria-busy", "true");
    panel.hidden = true;
    fallback.hidden = false;
    try {
      const response = await fetch("/api/birdcloud/pricing", {
        cache: "no-store", credentials: "omit", mode: "same-origin", redirect: "error", signal: stop.signal
      });
      if (!response.ok) return;
      const data = await response.json();
      if (data?.ok === true && valid(data.pricing)) show(data.pricing);
    } catch {
      // The standalone site has no pricing service. Keep the same fallback as without JS.
    } finally {
      clearTimeout(timeout);
      root.setAttribute("aria-busy", "false");
    }
  }
  load();
  window.addEventListener("pageshow", event => { if (event.persisted) load(); });
}());
