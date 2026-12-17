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
  const notice = document.getElementById("cloud-subscribe");
  notice.querySelector("button").onclick = () => notice.close();
  notice.onclick = event => { if (event.target === notice) notice.close(); };
  const imageLabel = panel.querySelector("[data-image-model]");
  const imageIncluded = panel.querySelector("[data-image-included]");
  const imageExcluded = panel.querySelector("[data-image-excluded]");
  const task = panel.querySelector("#cloud-task");
  const basis = panel.querySelector("[data-basis]");
  const workspace = panel.querySelector("#cloud-workspace");
  const period = plan => plan.months === 12 ? (en ? " / year" : " / an") : (en ? " / month" : " / mois");
  const total = plan => amount(plan.months * plan.price_cents);
  const integer = new Intl.NumberFormat(locale);
  const captions = en ? {
    reports: ["summary", "summaries", "Estimates for Bird35B summaries only, using the full monthly allowance."],
    images: ["image", "images", "Estimates for square image generation only, using the full monthly allowance."],
    edits: ["edit", "edits", "Estimates for square image edits only, using the full monthly allowance."],
  } : {
    reports: ["synthèse", "synthèses", "Estimation si tout le forfait du mois sert à résumer des documents avec Bird35B."],
    images: ["image", "images", "Estimation si tout le forfait du mois sert à créer des images carrées."],
    edits: ["retouche", "retouches", "Estimation si tout le forfait du mois sert à retoucher des images carrées."],
  };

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
    const extended = pricing.plans.some(p => p && ("examples" in p || "workspaces" in p));
    return cards.every(card => {
      const plan = pricing.plans.find(p => p?.id === card.dataset.plan);
      return plan && plan.months === (plan.id === "essential" ? 12 : 1) &&
        (!extended || (Number.isInteger(plan.workspaces) && plan.workspaces >= 0 && plan.workspaces <= 10 &&
          Number.isSafeInteger(plan.examples?.reports) && plan.examples.reports >= 0 &&
          ["images", "edits"].every(k => !(k in plan.examples) || within(plan.examples[k], 1e12)) &&
          (plan.id !== "free" || !(plan.workspaces || plan.examples.images || plan.examples.edits)))) &&
        (plan.id === "free" ? plan.price_cents === 0 : within(plan.price_cents, 1e7));
    });
  }

  function schedule(plan) {
    if (!plan.price_cents) return en ? "Free account" : "Compte gratuit";
    if (plan.months === 1) return en ? "Billed monthly" : "Paiement mensuel";
    return (en ? "Equivalent to " : "Soit ") + amount(plan.price_cents) + (en ? " / month" : " / mois");
  }

  function show(pricing) {
    const models = [...pricing.models].sort((a,b) => tier(a) - tier(b));
    const selected = planPicker.value || "plus";
    const byId = new Map(pricing.plans.map(p => [p.id, p]));
    const extended = Boolean(pricing.plans[0].examples);
    panel.querySelector(".cloud-compare").hidden = basis.hidden = panel.querySelector(".cloud-method").hidden = !extended;
    for (const option of task.options) {
      option.disabled = !pricing.plans.some(p => p.examples?.[option.value] != null);
    }
    if (!task.selectedOptions.length || task.selectedOptions[0].disabled) task.value = "reports";
    function compare() {
      const [one, many, explanation] = captions[task.value];
      basis.textContent = explanation;
      for (const card of cards) {
        const plan = byId.get(card.dataset.plan);
        const node = card.querySelector("[data-estimate]");
        const count = plan.examples?.[task.value];
        node.hidden = !extended;
        node.textContent = count == null ? (en ? "Not included" : "Non inclus") :
          (count ? "≈ " + integer.format(count) : "< 1") + " " + (count > 1 ? many : one);
      }
    }
    task.onchange = compare;
    compare();
    // This is the only public name (IMAGE_PUBLIC_NAME, birds/harness/imagegen.py). Unknown labels and internal routes
    // stay off the page.
    const imageName = pricing.image_model === "BirdImage v1" ? pricing.image_model : "";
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
      const plan = byId.get(current);
      const create = extended ? plan.examples.images : plan.price_cents;
      const edit = extended ? plan.examples.edits : plan.price_cents;
      imageLabel.textContent = (create || edit) && imageName ? imageName + " + BirdCloud" : "";
      imageIncluded.hidden = !(create || edit);
      imageExcluded.hidden = !imageIncluded.hidden;
      panel.querySelector("[data-image-operations]").textContent = create && edit ?
        (en ? "Image creation and editing included." : "Création et retouche incluses.") : create ?
        (en ? "Image creation only." : "Création uniquement.") : (en ? "Image editing only." : "Retouche uniquement.");
      imageExcluded.textContent = current === "free" ?
        (en ? "No image generation or editing for visitors or Discovery accounts." :
          "Création et retouche indisponibles sans compte et avec Découverte.") :
        (en ? "Image tools unavailable." : "Outils d’image indisponibles.");
      workspace.hidden = !extended;
      workspace.textContent = plan.workspaces ? (en ?
        "Up to " + plan.workspaces + (plan.workspaces === 1 ? " private workspace" : " private workspaces at once") + ", subject to availability." :
        "Jusqu’à " + plan.workspaces + (plan.workspaces === 1 ? " atelier privé" : " ateliers privés simultanés") +
        ", selon disponibilité.") : (en ? "Code runs in a shared workspace." : "Votre code s’exécute dans un atelier partagé.");
    }

    planPicker.replaceChildren();
    for (const card of cards) {
      const plan = pricing.plans.find(p => p.id === card.dataset.plan);
      card.querySelector("[data-price]").textContent = total(plan);
      card.querySelector("[data-period]").textContent = period(plan);
      card.querySelector("[data-schedule]").textContent = schedule(plan);
      const capacity = card.querySelector("[data-workspace]");
      capacity.hidden = !extended;
      capacity.textContent = plan.workspaces ? plan.workspaces + (en ?
        (plan.workspaces === 1 ? " private workspace" : " private workspaces") :
        (plan.workspaces === 1 ? " atelier privé" : " ateliers privés")) :
        (en ? "Shared workspace" : "Atelier partagé");
      const name = card.querySelector("h3").textContent;
      const option = document.createElement("option");
      option.value = plan.id;
      option.textContent = name + " · " + total(plan) + period(plan);
      option.selected = plan.id === selected;
      planPicker.append(option);
      // This preview never changes the selected plan, calls an account endpoint or submits a payment.
      const subscribe = card.querySelector("button.cloud-action");
      if (subscribe) {
        subscribe.setAttribute("aria-label", subscribe.textContent + " · " + name);
        const choice = notice.querySelector("#cloud-choice");
        if (notice.open && notice.dataset.planId === plan.id) choice.textContent = option.textContent;
        subscribe.onclick = () => {
          notice.dataset.planId = plan.id;
          choice.textContent = option.textContent;
          subscribe.focus({preventScroll: true});
          notice.showModal();
        };
      }
      const access = card.querySelector(".cloud-access");
      const size = models.filter(model => included(model, plan.id)).length;
      const unit = en ? (size === 1 ? " model" : " models") : (size > 1 ? " modèles" : " modèle");
      access.textContent = size ? (en ? "View " : "Voir ") + size + unit : (en ? "View plan" : "Voir le forfait");
      access.setAttribute("aria-label", name + " · " + access.textContent);
      access.onclick = () => {
        planPicker.value = plan.id;
        selectPlan();
        const detail = panel.querySelector(".cloud-detail");
        planPicker.focus({preventScroll: true});
        if (detail.getBoundingClientRect().bottom > innerHeight || detail.getBoundingClientRect().top < 0)
          detail.scrollIntoView({block: "nearest"});
      };
    }
    planPicker.onchange = selectPlan;
    selectPlan();

    fallback.hidden = true;
    panel.hidden = false;
    markSection();
  }

  // The public quote can change independently of the pricing version (for example
  // image availability or private workspaces). Refresh the entire quote together.
  let current, rendered, checkedAt = 0;
  function withdraw() {
    rendered = undefined;
    if (notice.open) notice.close();
    panel.hidden = true;
    fallback.hidden = false;
  }
  async function load() {
    if (current || document.hidden) return;
    const stop = current = new AbortController();
    const timeout = setTimeout(() => stop.abort(), 5000);
    root.setAttribute("aria-busy", "true");
    checkedAt = Date.now();
    try {
      const response = await fetch("/api/birdcloud/pricing", {
        cache: "no-store", credentials: "omit", mode: "same-origin", redirect: "error", signal: stop.signal
      });
      const data = response.ok && await response.json();
      if (current !== stop) return;
      if (data?.ok !== true || !valid(data.pricing)) return withdraw();
      // Leave keyboard focus, the native picker and live regions untouched on unchanged polls.
      const quote = JSON.stringify(data.pricing);
      if (quote !== rendered) {
        show(data.pricing);
        rendered = quote;
      }
    } catch {
      if (current === stop) withdraw();
    } finally {
      clearTimeout(timeout);
      if (current === stop) {
        current = undefined;
        root.setAttribute("aria-busy", "false");
      }
    }
  }

  function cancel() {
    current?.abort();
    current = undefined;
    root.setAttribute("aria-busy", "false");
  }
  function inView() {
    const rect = root.getBoundingClientRect();
    return notice.open || (rect.bottom > 0 && rect.top < innerHeight);
  }
  // Returning from another tab or window should not require refreshing the page.
  document.addEventListener("visibilitychange", () => document.hidden ? cancel() : load());
  window.addEventListener("focus", load);
  window.addEventListener("pageshow", event => {
    if (!event.persisted) return;
    cancel();
    withdraw();
    load();
  });
  // Recheck long-running comparisons only while visible, including after scrolling back.
  const interval = 60000;
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting) && Date.now() - checkedAt >= interval) load();
    }).observe(root);
  }
  setInterval(() => { if (!document.hidden && inView()) load(); }, interval);
  load();
}());
