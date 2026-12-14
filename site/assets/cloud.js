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

  // Follow the three product sections. Standard anchor links also work with JavaScript off.
  const navigation = document.querySelector(".about-links");
  const links = [...navigation.querySelectorAll("a")];
  const sections = links.map(a => document.getElementById(a.hash.slice(1)));
  const last = document.getElementById("rse");
  function markSection() {
    const top = navigation.getBoundingClientRect().bottom + innerHeight * 0.2;
    let active = -1;
    if (last.getBoundingClientRect().top > top) {
      sections.forEach((section, index) => {
        if (section.getBoundingClientRect().top <= top) active = index;
      });
    }
    links.forEach((link, index) => {
      if (index === active && !link.hasAttribute("aria-current")) link.setAttribute("aria-current", "location");
      if (index !== active) link.removeAttribute("aria-current");
    });
  }
  markSection();
  window.addEventListener("scroll", markSection, {passive: true});
  window.addEventListener("resize", markSection);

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
  const amount = cents => (cents % 100 ? decimal : whole).format(cents / 100);
  const list = panel.querySelector("[data-models]");
  const planPicker = document.getElementById("cloud-plan");
  const imageLabel = panel.querySelector("[data-image-model]");
  const imageIncluded = panel.querySelector("[data-image-included]");
  const imageExcluded = panel.querySelector("[data-image-excluded]");

  // Read only public plan and access fields. Earlier API versions may also send billing data.
  function valid(pricing) {
    const within = (n, max) => Number.isSafeInteger(n) && n > 0 && n <= max;
    if (!pricing || !Array.isArray(pricing.plans) ||
        pricing.plans.length !== cards.length || !Array.isArray(pricing.models) ||
        !within(pricing.models.length, 32)) return false;
    const ids = new Set();
    const labels = new Set();
    for (const model of pricing.models) {
      if (typeof model?.id !== "string" || !/^[a-z][a-z0-9-]{0,47}$/.test(model.id) || ids.has(model.id) ||
          typeof model.label !== "string" || !/^[\p{L}\d .()_+-]{1,48}$/u.test(model.label) ||
          model.label !== model.label.trim() || model.label.includes("  ") || labels.has(model.label.toLowerCase()) ||
          tier(model) < 0 || ("plan_ids" in model && (!Array.isArray(model.plan_ids) ||
            !model.plan_ids.length || model.plan_ids.some(id => !tiers.includes(id)) ||
            new Set(model.plan_ids).size !== model.plan_ids.length))) return false;
      ids.add(model.id);
      labels.add(model.label.toLowerCase());
    }
    return cards.every(card => {
      const plan = pricing.plans.find(p => p?.id === card.dataset.plan);
      return plan && plan.months === (plan.id === "essential" ? 12 : 1) &&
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
        const name = document.createElement("strong");
        name.textContent = model.label;
        row.append(name, " + BirdCloud");
        return row;
      });
      list.replaceChildren(...rows);
      panel.querySelector("[data-empty]").hidden = rows.length > 0;
      const paid = pricing.plans.some(p => p.id === current && p.price_cents > 0);
      imageLabel.textContent = paid && imageName ? imageName + " + BirdCloud" : "";
      imageIncluded.hidden = !paid;
      imageExcluded.hidden = paid;
    }

    planPicker.replaceChildren();
    for (const card of cards) {
      const plan = pricing.plans.find(p => p.id === card.dataset.plan);
      card.querySelector("[data-price]").textContent = amount(plan.price_cents);
      card.querySelector("[data-schedule]").textContent = schedule(plan);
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
        panel.querySelector(".cloud-detail").scrollIntoView({block: "start"});
      };
    }
    planPicker.onchange = selectPlan;
    selectPlan();

    fallback.hidden = true;
    panel.hidden = false;
    markSection();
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
