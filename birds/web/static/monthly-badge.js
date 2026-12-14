import { $, h, state } from "./core.js";
import { sheet } from "./lazy.js";
import { cloudUsage, monthlyUse } from "./model-picker-data.js";

// Do not insert two unstyled buttons into the header while CSS is still in flight.
// The optional indicator can wait without blocking sign-in, the composer or the profile.
const styles = sheet("monthly-badge.css", 0).then(() => {
  const href = new URL("./monthly-badge.css", import.meta.url).href;
  return !!document.querySelector(`link[href="${href}"]`)?.sheet;
});
let pending;
let owner, reading, request, refresh, language, checked = 0;
const en = () => state.prefs.lang === "en";

function paint() {
  const full = reading && monthlyUse(reading, state.prefs.lang);
  const title = full ? [full.label, full.percent, full.note].filter(Boolean).join(" · ")
    : en() ? "Monthly usage unavailable" : "Consommation du mois indisponible";
  const n = reading?.percent;
  for (const id of ["monthly-badge", "monthly-top"]) {
    const b = $(id);
    b.title = title;
    b.setAttribute("aria-label", title + (en() ? ". View account" : ". Voir mon compte"));
    b.textContent = en() ? "This month" : "Ce mois";
    b.classList.toggle("no-reading", !reading);
    b.classList.toggle("near-limit", n >= 90);
    b.style.setProperty("--fraction", (n || 0) / 100);
  }
}

async function read() {
  if (!owner) return;
  request?.abort();
  const controller = request = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8000);
  let value = null;
  try {
    const res = await fetch("/api/birdcloud/usage?summary=true", {
      cache: "no-store", mode: "same-origin", signal: controller.signal,
    });
    const data = res.ok && await res.json();
    if (data?.ok && data.account?.email === owner && !data.usage?.incomplete)
      value = cloudUsage({ cloud_usage: data.usage });
  } catch { /* Missing usage never means zero. */ }
  finally { clearTimeout(timeout); }
  if (request !== controller) return;
  checked = Date.now();
  reading = value;
  paint();
}

function schedule() {
  clearTimeout(refresh);
  if (owner) refresh = setTimeout(read, 750);
}

document.addEventListener("bird:usage", schedule);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && Date.now() - checked > 60000) schedule();
});
document.addEventListener("close", e => {
  if (e.target.id === "account-panel") schedule();
}, true);

export async function sync(email, plan, open) {
  const update = pending = {};
  const ready = await styles;
  if (!ready || pending !== update) return;
  if (!state.health?.monthly_tracking && !state.health?.cloud_usage) email = null;
  const changed = email !== owner;
  if (!changed && language === state.prefs.lang && $("monthly-plan")?.textContent === plan) return;
  language = state.prefs.lang;
  if (changed) {
    request?.abort();
    request = reading = null;
    clearTimeout(refresh);
    owner = email;
    for (const id of ["monthly-badge", "monthly-top", "monthly-plan"]) $(id)?.remove();
  }
  if (!owner) return;
  if (changed) {
    const button = id => h("button", { id, type: "button", class: "monthly-meter",
      "aria-haspopup": "dialog", onclick: () => open() });
    $("side-profile-name").after(h("span", { id: "monthly-plan" }));
    $("side-profile").after(button("monthly-badge"));
    $("btn-new-top").before(button("monthly-top"));
    read();
  }
  $("monthly-plan").textContent = plan;
  paint();
}
