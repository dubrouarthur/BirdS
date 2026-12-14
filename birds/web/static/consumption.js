import { h, icon, state, t } from "./core.js";
import { tierKey, usageRows } from "./account-data.js";
import { resetWhen } from "./quota-data.js";
import { sheet } from "./lazy.js";
import { cloudUsage, monthlyUse } from "./model-picker-data.js";

sheet("consumption.css");

const en = () => state.prefs.lang === "en";
const locale = () => en() ? "en-GB" : "fr-FR";
const number = n => n.toLocaleString(locale());
const count = n => Number.isSafeInteger(n) && n >= 0;
const span = (cls, text) => h("span", { class: cls, text });
const retry = onclick => h("button", { class: "link", type: "button", text: en() ? "Retry" : "Réessayer", onclick });

function meter({ key, used, limit, ratio, label = t(key), text = limit
  ? t("account.use.of", { used: number(used), limit: number(limit) })
  : number(used) + (en() ? " · Unlimited" : " · Illimité") }) {
  const fill = h("span");
  fill.style.inlineSize = (100 * ratio) + "%";
  return h("div", { class: "acct-meter" },
    h("div", { class: "acct-meter-head" }, span("", label), span("acct-count", text)),
    !!limit && h("div", {
      class: "acct-bar", role: "progressbar", "aria-label": label, "aria-valuemin": 0,
      "aria-valuemax": limit, "aria-valuenow": Math.min(used, limit), "aria-valuetext": text,
    }, fill));
}

function valid(days) {
  if (!Array.isArray(days) || days.length !== 30) return false;
  return days.every((row, i) => {
    if (!count(row?.messages) || !count(row.agent) || !/^\d{4}-\d\d-\d\d$/.test(row.day)) return false;
    const time = Date.parse(row.day);
    return Number.isFinite(time) && new Date(time).toISOString().startsWith(row.day)
      && (!i || time - Date.parse(days[i - 1].day) === 86400000);
  });
}

function chart(days) {
  const date = new Intl.DateTimeFormat(locale(), { day: "numeric", month: "short", timeZone: "UTC" });
  const total = field => number(days.reduce((n, day) => n + day[field], 0));
  const peak = Math.max(1, ...days.map(day => day.messages));
  const bars = days.map(day => {
    const bar = h("span");
    const value = h("span");
    value.style.blockSize = (100 * day.messages / peak) + "%";
    bar.append(value);
    return bar;
  });
  const slider = h("input", { type: "range", min: 0, max: 29, step: 1, value: 29,
    "aria-label": en() ? "Messages by day" : "Messages par jour" });
  const readout = h("div", { class: "use-day" });
  function select() {
    const i = Number(slider.value);
    const row = days[i];
    const label = date.format(Date.parse(row.day));
    const messages = t("account.use.messages") + " " + number(row.messages);
    const missions = "Missions " + number(row.agent);
    bars.forEach((bar, j) => bar.classList.toggle("selected", i === j));
    readout.replaceChildren(h("strong", { text: label }), span("", messages), span("", missions));
    slider.setAttribute("aria-valuetext", [label, messages, missions].join(", "));
  }
  slider.addEventListener("input", select);
  select();
  return h("div", { class: "use-history" },
    h("div", { class: "use-sums" },
      h("span", {}, h("b", { text: total("messages") }), t("account.use.messages")),
      h("span", {}, h("b", { text: total("agent") }), "Missions")),
    h("div", { class: "use-series" }, h("div", { class: "use-bars", "aria-hidden": "true" }, bars), slider),
    readout);
}

function imageUsage(i) {
  const known = count(i.count);
  const share = known && Number.isFinite(i.percent) && i.percent >= 0 && i.percent <= 100
    ? monthlyUse(i, state.prefs.lang).percent : "";
  const active = i.enabled === true && i.label === "birdimage";
  return h("div", { class: "use-images acct-fine" },
    h("div", { class: "acct-meter-head" }, "Images", known && span("", number(i.count))),
    active && h("div", { text: (en() ? "Current model" : "Modèle actuel") + " · " + i.label }),
    share ? share + (en() ? " of your plan, included above" : " du forfait, inclus dans le total")
      : en() ? "Usage unavailable" : "Consommation indisponible");
}

function monthly(box, section, read, live, reload) {
  const health = state.health;
  const tracking = !health.cloud_usage;
  let initial = cloudUsage(health);
  const title = en() ? "Monthly usage" : "Consommation du mois";
  box.setAttribute("aria-label", title);
  if (!tracking && !initial) return section.append(span("acct-fine", t("md.unavailable")));
  function render(usage, incomplete, images) {
    const { label, percent, note } = monthlyUse(usage, state.prefs.lang);
    const month = new Date(usage.month + "-01").toLocaleDateString(locale(), {
      year: "numeric", month: "long", timeZone: "UTC" });
    const estimate = incomplete || images?.incomplete ? (en() ? "Partial estimate" : "Estimation partielle") : note;
    section.replaceChildren(meter({ label, text: percent, used: usage.percent, limit: 100, ratio: usage.percent / 100 }),
      span("acct-fine", [month, estimate].filter(Boolean).join(" · ")));
    if (images) section.append(imageUsage(images));
  }
  async function load() {
    const fromRetry = section.contains(document.activeElement);
    section.setAttribute("aria-busy", "true");
    if (initial) render(initial, health.cloud_usage.incomplete);
    else section.replaceChildren(span("acct-fine", title + "…"));
    let data;
    try {
      data = await read("birdcloud", AbortSignal.timeout(6000), tracking);
      if (!data) return;
      const fresh = cloudUsage({ cloud_usage: data.usage });
      if (!fresh) {
        if (!tracking && data.usage === null) {
          initial = null;
          reload?.();
        }
        throw Error();
      }
      render(fresh, data.usage.incomplete, data.images);
      if (!tracking && state.health === health) {
        if (fresh.version === initial?.version)
          state.health = { ...health, cloud_usage: { ...fresh, incomplete: data.usage.incomplete === true } };
        else reload?.();
      }
    } catch {
      if (!live()) return;
      if (!initial) section.replaceChildren(h("strong", { text: title }));
      section.append(h("div", { class: "use-result" },
        span("acct-fine", en() ? "Couldn’t refresh usage." : "Actualisation indisponible."), retry(load)));
      if (data?.images) section.append(imageUsage({ ...data.images, count: null }));
    } finally {
      section.removeAttribute("aria-busy");
      if (live() && fromRetry && document.body === document.activeElement)
        (section.querySelector("button") || section).focus({ preventScroll: true });
    }
  }
  return load();
}

export function show(box, quota, email, current, refresh, reload, showPlan) {
  box.removeAttribute("aria-busy");
  if (!email) {
    const rows = state.quota?.visitor ? usageRows(state.quota) : [];
    box.classList.add("use-visitor");
    box.replaceChildren(h("strong", { text: t(tierKey("anon")) + (rows.length ? " · " + t("account.today") : "") }),
      ...rows.map(({ key, used, limit }) => span("", (key === "account.use.agent" ? "Missions" : t(key))
        + " " + number(used) + "/" + number(limit))));
    return;
  }
  const live = () => box.closest("dialog[open]") && email === current();
  async function read(scope, signal, requireOwner = true) {
    const res = await fetch("/api/" + scope + "/usage", { cache: "no-store", credentials: "same-origin", signal });
    const data = res.ok ? await res.json() : null;
    const owner = data?.account?.email;
    if (!live() || signal.aborted) return;
    if (res.status === 401 || (owner && owner !== email)) {
      box.closest("dialog").close();
      refresh();
      reload?.();
      return;
    }
    if (!data?.ok || ((requireOwner || data.images) && !owner)) throw Error();
    return data;
  }
  const showMonth = state.health?.monthly_tracking === true || state.health?.cloud_usage;
  const rows = usageRows(quota);
  const today = h("div", { class: "use-today" });
  const reset = Number(quota?.reset_at) * 1000;
  function daily(plan, rows) {
    if (!showMonth) showPlan(box, plan);
    const when = reset > 0 && reset < 8.64e15 && resetWhen(reset, state.prefs.lang);
    today.replaceChildren(h("div", { class: "use-head" },
      h("h3", { id: "acct-today", text: t("account.today") }),
      when && span("acct-fine", t("account.reset", { when: t(when.key, { time: when.time }) }))),
    ...rows.map(meter),
    span("acct-fine", !rows.length ? (en() ? "Daily counts unavailable." : "Compteurs du jour indisponibles.")
      : (en() ? "Messages include Agent Mode missions." : "Les missions sont incluses dans les messages.")));
  }
  daily(quota?.plan, rows);
  const summary = h("summary", {}, icon("calendar"), en() ? "Last 30 days" : "30 derniers jours", icon("chevron"));
  const result = h("div", { class: "use-result" });
  const details = h("details", { class: "use-details" }, summary, result);
  let request;
  async function load() {
    request?.abort();
    const controller = request = new AbortController();
    result.replaceChildren(h("p", { role: "status", class: "acct-fine", text: en() ? "Loading…" : "Chargement…" }));
    try {
      const data = await read("account", controller.signal);
      if (!data || !details.open) return;
      if (!valid(data.daily)) throw Error();
      const last = data.daily.at(-1), plan = data.plan;
      if (count(plan?.messages) && count(plan.agent)) {
        daily(plan, usageRows({ messages: { limit: plan.messages, used: last.messages },
          agent: { limit: plan.agent, used: last.agent } }));
      }
      result.replaceChildren(chart(data.daily));
    } catch {
      if (!live() || controller.signal.aborted || !details.open) return;
      result.replaceChildren(h("p", { role: "status", class: "acct-fine",
        text: en() ? "History is unavailable." : "Historique indisponible." }), retry(load));
    }
  }
  details.addEventListener("toggle", () => {
    if (details.open) load();
    else {
      request?.abort();
      result.replaceChildren();
    }
  });
  if (!showMonth) {
    box.replaceChildren(today, details);
    return;
  }
  const section = h("div", { class: "use-month", role: "status", tabindex: -1, "aria-atomic": "true" });
  box.replaceChildren(section);
  if (rows.length) {
    const label = en() ? "Daily limits" : "Limites quotidiennes";
    box.append(h("details", { class: "use-details use-limits" },
      h("summary", {}, label, icon("chevron")), today, details));
  }
  return monthly(box, section, read, live, reload);
}
