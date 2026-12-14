// Public preview only. Counts stay in this document and never start a purchase.
(function () {
  "use strict";
  const root = document.querySelector("[data-cloud]");
  const panel = root.querySelector("[data-prices]");
  const fallback = root.querySelector("[data-on-request]");
  const cards = [...panel.querySelectorAll("[data-plan]")];
  const en = document.documentElement.lang === "en";
  const locale = en ? "en-GB" : "fr-FR";
  const count = new Intl.NumberFormat(locale);
  const currency = { style: "currency", currency: "EUR", maximumFractionDigits: 2 };
  const whole = new Intl.NumberFormat(locale, { ...currency, minimumFractionDigits: 0 });
  const decimal = new Intl.NumberFormat(locale, currency);
  const precise = new Intl.NumberFormat(locale, { ...currency, maximumFractionDigits: 12 });
  const amount = cents => (cents % 100 ? decimal : whole).format(cents / 100);
  const fields = [document.getElementById("cloud-in"), document.getElementById("cloud-out")];
  const estimate = document.getElementById("cloud-estimate");

  // If any plan or rate is missing, show the on-request copy instead of a partial catalogue.
  function valid(pricing) {
    const within = (n, max) => Number.isSafeInteger(n) && n > 0 && n <= max;
    if (!pricing || !within(pricing.input_micros, 1e11) || !within(pricing.output_micros, 1e11) ||
        !within(pricing.topup_cents, 1e7) || !Array.isArray(pricing.plans) ||
        pricing.plans.length !== cards.length) return false;
    return cards.every(card => {
      const plan = pricing.plans.find(p => p?.id === card.dataset.plan);
      return plan && plan.months === (plan.id === "essential" ? 12 : 1) && within(plan.credits, 1e6) &&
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
    for (const card of cards) {
      const plan = pricing.plans.find(p => p.id === card.dataset.plan);
      card.querySelector("[data-price]").textContent = amount(plan.price_cents);
      card.querySelector("[data-schedule]").textContent = schedule(plan);
      const label = en ? " credit" : " crédit";
      card.querySelector("[data-credits]").textContent = count.format(plan.credits) +
        label + (plan.credits === 1 ? "" : "s") + (en ? " per month" : " par mois");
    }
    const { input_micros, output_micros, topup_cents } = pricing;
    panel.querySelector("[data-read]").textContent = precise.format(input_micros / 1e6);
    panel.querySelector("[data-write]").textContent = precise.format(output_micros / 1e6);
    panel.querySelector("[data-topup]").textContent = amount(topup_cents);

    function tokens(field) {
      const raw = field.value.trim();
      const grouped = en ? /^\d{1,3}(,\d{3})+$/ : /^\d{1,3}(\s\d{3})+$/;
      const digits = grouped.test(raw) ? raw.replace(/[\s,]/g, "") : raw;
      if (!/^\d+$/.test(digits)) return null;
      const number = Number(digits);
      return Number.isSafeInteger(number) ? number : null;
    }

    function update() {
      const [input, output] = fields.map(field => {
        const n = tokens(field);
        field.setAttribute("aria-invalid", String(n === null));
        return n;
      });
      // Rates are microeuros per million tokens. Never round a request to whole cents.
      estimate.value = input == null || output == null
        ? (en ? "Enter two whole numbers, zero or more." : "Indiquez deux nombres entiers à partir de zéro.")
        : precise.format((BigInt(input) * BigInt(input_micros) + BigInt(output) * BigInt(output_micros)) + "e-12");
    }
    fields.forEach(field => {
      field.oninput = update;
      field.onblur = () => {
        const n = tokens(field);
        if (n !== null) field.value = count.format(n);
      };
      field.onfocus = () => {
        const n = tokens(field);
        if (n !== null) {
          field.value = n;
          field.select();
        }
      };
      if (field !== document.activeElement) field.onblur();
    });
    update();
    fallback.hidden = true;
    panel.hidden = false;
  }

  async function load() {
    const stop = new AbortController();
    const timeout = setTimeout(() => stop.abort(), 5000);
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
    }
  }
  load();
  window.addEventListener("pageshow", event => { if (event.persisted) load(); });
}());
