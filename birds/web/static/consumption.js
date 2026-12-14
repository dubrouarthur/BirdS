// Account dialog only. Visitors see today's local quota and never request an account history.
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

function showPlan(box, plan) {
  const label = box.closest("dialog").querySelector(".acct-tier > span");
  if (!label || !["free", "pro"].includes(plan?.tier)) return;
  const cents = plan.price_cents;
  label.className = "use-plan";
  label.replaceChildren(h("strong", { text: t(tierKey(plan.tier)) }));
  if (count(cents)) {
    const price = (cents / 100).toLocaleString(locale(), {
      style: "currency", currency: "EUR", minimumFractionDigits: cents % 100 ? 2 : 0,
    });
    label.append(span("use-price", price + (en() ? " / month" : " / mois")));
  }
}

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

// One keyboard stop for all thirty days. Use the server's date, even west of UTC.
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

// The signed-in Cloud view uses one percentage only. Keep the last reading if the refresh fails.
async function monthly(box, initial, email, current, refresh, reload) {
  const health = state.health;
  const live = () => box.closest("dialog[open]") && email === current() && state.health === health;
  const render = usage => {
    const { label, percent, note } = monthlyUse(usage, state.prefs.lang);
    box.setAttribute("aria-label", label);
    box.replaceChildren(meter({ label, text: percent, used: usage.percent, limit: 100, ratio: usage.percent / 100 }));
    if (note) box.append(span("acct-fine", note));
  };
  render(initial);
  try {
    const res = await fetch("/api/birdcloud/usage", {
      cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(6000),
    });
    const data = res.ok ? await res.json() : null;
    if (!live()) return;
    if (res.status === 401) {
      box.closest("dialog").close();
      refresh();
      reload?.();
      return;
    }
    if (!data?.ok) throw Error();
    const fresh = cloudUsage({ cloud_usage: data.usage });
    if (!fresh && data.usage !== null) throw Error();
    if (fresh) render(fresh);
    else box.remove();
    // Never combine a new offer version with the previous catalogue.
    if (fresh && fresh.version === initial.version) state.health = { ...health, cloud_usage: fresh };
    else reload?.();
  } catch {
    if (live()) box.append(span("acct-fine", en() ? "Couldn’t refresh usage." : "Actualisation indisponible."));
  } finally {
    box.removeAttribute("aria-busy");
  }
}

export function show(box, quota, email, current, refresh, reload) {
  if (!email) {
    const rows = state.quota?.visitor ? usageRows(state.quota) : [];
    box.classList.add("use-visitor");
    box.removeAttribute("aria-busy");
    box.replaceChildren(h("strong", { text: t(tierKey("anon")) + (rows.length ? " · " + t("account.today") : "") }),
      ...rows.map(({ key, used, limit }) => span("", (key === "account.use.agent" ? "Missions" : t(key))
        + " " + number(used) + "/" + number(limit))));
    return;
  }
  const cloud = cloudUsage(state.health);
  if (cloud) return monthly(box, cloud, email, current, refresh, reload);
  if (state.health?.cloud_usage?.unavailable) {
    box.removeAttribute("aria-busy");
    box.replaceChildren(span("acct-fine", t("md.unavailable")));
    return;
  }
  const today = h("div", { class: "use-today" });
  const reset = Number(quota?.reset_at) * 1000;
  function daily(plan, rows) {
    showPlan(box, plan);
    const when = reset > 0 && reset < 8.64e15 && resetWhen(reset, state.prefs.lang);
    today.replaceChildren(h("div", { class: "use-head" },
      h("h3", { id: "acct-today", text: t("account.today") }),
      when && span("acct-fine", t("account.reset", { when: t(when.key, { time: when.time }) }))),
    ...rows.map(meter),
    span("acct-fine", !rows.length ? (en() ? "Daily counts unavailable." : "Compteurs du jour indisponibles.")
      : (en() ? "Messages include Agent Mode missions." : "Les missions sont incluses dans les messages.")));
  }
  daily(quota?.plan, usageRows(quota));
  const summary = h("summary", {}, icon("calendar"), en() ? "Last 30 days" : "30 derniers jours", icon("chevron"));
  const result = h("div", { class: "use-result" });
  const details = h("details", { class: "use-details" }, summary, result);
  let request;
  async function load() {
    request?.abort();
    const controller = request = new AbortController();
    const live = () => !controller.signal.aborted && details.open
      && box.closest("dialog[open]") && email === current();
    result.replaceChildren(h("p", { role: "status", class: "acct-fine", text: en() ? "Loading…" : "Chargement…" }));
    try {
      const res = await fetch("/api/account/usage", {
        cache: "no-store", credentials: "same-origin", signal: controller.signal,
      });
      const data = res.ok ? await res.json() : null;
      if (!live()) return;
      if (res.status === 401 || (data?.account?.email && data.account.email !== email)) {
        box.closest("dialog").close();
        return refresh();
      }
      if (!data?.ok || !email || data.account?.email !== email || !valid(data.daily)) throw Error();
      const last = data.daily.at(-1), plan = data.plan;
      if (count(plan?.messages) && count(plan.agent)) {
        daily(plan, usageRows({ messages: { limit: plan.messages, used: last.messages },
          agent: { limit: plan.agent, used: last.agent } }));
      }
      result.replaceChildren(chart(data.daily));
    } catch {
      if (!live()) return;
      result.replaceChildren(h("p", { role: "status", class: "acct-fine",
        text: en() ? "History is unavailable." : "Historique indisponible." }),
      h("button", { class: "link", type: "button", text: en() ? "Retry" : "Réessayer", onclick: load }));
    }
  }
  details.addEventListener("toggle", () => {
    if (details.open) load();
    else {
      request?.abort();
      result.replaceChildren();
    }
  });
  box.replaceChildren(today, details);
  box.removeAttribute("aria-busy");
}
