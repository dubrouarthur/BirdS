// Only the live card owns this view. Neither the turn nor its public widget receives personal fields.
import { activeMode, h, icon, state } from "./core.js";

const lang = () => state.prefs.lang === "en" ? "en-GB" : "fr-FR";
const say = (fr, en) => lang() === "en-GB" ? en : fr;

function dateKey(instant, timeZone) {
  return new Intl.DateTimeFormat("sv-SE", { timeZone, dateStyle: "short" }).format(instant);
}

// Compare calendar dates, not a 24-hour duration. Midnight and DST vary by city.
export function personalDay(w, now = new Date()) {
  if (!w || w.demo || !["today", "tomorrow"].includes(w.day)) return null;
  try {
    const tz = w.tz || Intl.DateTimeFormat().resolvedOptions().timeZone;
    const day = new Date(dateKey(now, tz) + "T00:00:00Z");
    if (w.day === "tomorrow") day.setUTCDate(day.getUTCDate() + 1);
    return day.toISOString().slice(0, 10) === w.date ? tz : null;
  } catch { return null; }
}

export function personalLink(kind, url) {
  if (typeof url !== "string") return "";
  if (kind === "gmail") return /^https:\/\/mail\.google\.com\/mail\/#inbox\/[A-Za-z0-9_-]{1,128}$/.test(url) ? url : "";
  if (kind !== "calendar") return "";
  try {
    const eid = new URL(url).searchParams.get("eid");
    if (eid && /^[A-Za-z0-9_+/-]{1,1024}={0,2}$/.test(eid) &&
        url === "https://calendar.google.com/calendar/event?eid=" + encodeURIComponent(eid)) return url;
  } catch { /* Unexpected links are displayed as plain titles. */ }
  return "";
}

export function stamp(value, date, timeZone) {
  const d = new Date(value || "");
  if (!Number.isFinite(d.getTime())) return "";
  const other = dateKey(d, timeZone) !== date;
  return new Intl.DateTimeFormat(lang(), { timeZone, hour: "2-digit", minute: "2-digit",
    ...(other && { day: "numeric", month: "short" }) }).format(d);
}

const action = (act, text, run) => h("button", {
  class: "brief-textbtn", type: "button", "data-act": "brief-personal-" + act,
  text, onclick: e => run(e.currentTarget),
});

function row(kind, item, date, tz) {
  const mail = kind === "gmail";
  const label = item.title || (mail ? say("Sans objet", "No subject") : say("Sans titre", "Untitled"));
  const at = mail ? stamp(item.at, date, tz) : item.all_day ? say("Toute la journée", "All day") :
    [item.start, item.end].map(t => stamp(t, date, tz)).filter(Boolean).join(" – ");
  const href = personalLink(kind, item.url);
  const title = h("bdi", { text: label });
  return h("li", { class: "bp-item" },
    h("span", { class: "bp-meta num", text: at }),
    h("div", { class: "bp-body" }, href ?
      h("a", { href, target: "_blank", rel: "noreferrer noopener" }, title) : title,
    mail && item.sender && h("bdi", { class: "bp-meta", text: item.sender })));
}

function section(kind, data, ctx) {
  const mail = kind === "gmail";
  const name = mail ? say("Gmail · Non lus", "Gmail · Unread") : say("Google Agenda", "Google Calendar");
  const part = h("section", { class: "brief-sec bp-source", "data-sec": "personal-" + kind, "aria-label": name },
    h("h4", {}, icon(mail ? "draft_email" : "calendar"), name));
  const note = text => h("p", { class: "brief-calm", text });
  if (data.status !== "ok" || !Array.isArray(data.items)) {
    const expired = ["expired", "denied"].includes(data.status);
    part.append(h("div", { class: "bp-line" },
      note(expired ? say("Autorisation à renouveler.", "Access needs renewal.") :
        say("Lecture momentanément indisponible.", "Temporarily unavailable.")),
      expired ? action("reconnect", say("Reconnecter", "Reconnect"), el => ctx.api.openPersonal(el, kind)) :
        action("retry", say("Réessayer", "Retry"), ctx.retry)));
  } else if (!data.items.length) {
    part.append(note(mail ? say("Aucun message non lu dans la boîte de réception.", "No unread messages in your inbox.") :
      say("Aucun rendez-vous prévu.", "No events scheduled.")));
  } else {
    const rows = data.items.map(item => row(kind, item, ctx.date, ctx.tz));
    part.append(h("ul", {}, rows.slice(0, 3)));
    const n = rows.length - 3;
    if (n > 0) part.append(h("details", {}, h("summary", { text: say(`Afficher la suite (+${n})`, `Show more (+${n})`) }),
      h("ul", {}, rows.slice(3))));
  }
  if (data.more) part.append(h("a", { class: "brief-textbtn", target: "_blank", rel: "noreferrer noopener",
    href: mail ? "https://mail.google.com/mail/#inbox" : "https://calendar.google.com/calendar/",
    text: mail ? say("Tout voir dans Gmail", "View all in Gmail") : say("Ouvrir l’agenda", "Open calendar") }));
  return part;
}

function display(ctx, result) {
  const { card, api } = ctx;
  const slot = h("div", { class: "brief-personal" });
  const manage = label => action("manage", label, el => api.openPersonal(el, "brief"));
  const { calendar, gmail } = result.sources || {};
  if (!calendar && !(gmail && ctx.today)) {
    if (!result.available) return;
    slot.append(manage(say("Personnaliser avec mon agenda et Gmail", "Add my calendar and Gmail")));
    card.querySelector(".brief-foot").append(slot);
    return;
  }
  if (calendar) slot.append(section("calendar", calendar, ctx));
  if (gmail && ctx.today) slot.append(section("gmail", gmail, ctx));
  slot.append(h("div", { class: "bp-line bp-note" },
    h("span", { text: say("Privé · Hors historique et partage", "Private · Not saved or shared") }),
    manage(say("Gérer mes sources", "Manage sources"))));
  card.querySelector(".brief-head").after(slot);
}

export function latestBrief(conv, turn) {
  if (!turn || turn.mode !== "server" || turn.shared || turn.hidden || turn.role !== "assistant") return false;
  return conv?.turns?.findLast(t => !t.hidden &&
    (t.answer?.widgets?.length ? t.answer.widgets : t.widgets)?.some(w => w?.type === "brief")) === turn;
}

let active;
// A redraw may replace this card while a fetch is running. Drop the old instance, including its response.
export async function attach(card, w, turn) {
  if (!latestBrief(state.conv, turn) || !personalDay(w)) return;
  const api = await import("./personal-api.js");
  if (!card.closest("#conversation") || !card.isConnected || !latestBrief(state.conv, turn)) return;
  const tz = personalDay(w);
  if (!tz) return;
  const css = new URL("./personal-brief.css", import.meta.url).href;
  if (!document.querySelector(`link[href="${css}"]`)) document.head.append(h("link", { rel: "stylesheet", href: css }));
  active?.();
  let owner = api.personalOwner(), seen = false, started = false, revision = 0, pending;
  const events = new AbortController();
  const valid = () => card.isConnected && latestBrief(state.conv, turn) && !events.signal.aborted;
  const clear = () => {
    revision++;
    pending?.abort();
    pending = null;
    started = false;
    card.querySelector(".brief-personal")?.remove();
  };
  const dispose = () => {
    clear();
    events.abort();
    observer.disconnect();
    removed.disconnect();
    if (active === dispose) active = null;
  };
  active = dispose;
  const retry = () => { clear(); load(); };
  const allowed = () => valid() && !document.hidden && state.view === "chat" && activeMode() === "server" &&
    owner && owner === api.personalOwner() && personalDay(w) === tz;
  async function load() {
    if (started || !seen || !allowed()) return;
    started = true;
    const ticket = ++revision;
    const now = () => ticket === revision && allowed();
    try {
      pending = new AbortController();
      const signal = AbortSignal.any?.([pending.signal, AbortSignal.timeout(24000)]);
      const result = await api.personalRequest("/brief?" + new URLSearchParams({ date: w.date, tz }), { signal });
      if (now() && result.date === w.date && result.tz === tz)
        display({ card, api, retry, date: w.date, today: w.day === "today", tz }, result);
    } catch (e) {
      if (!now() || ["unauthorized", "signed_out", "account_changed"].includes(e.message)) return;
      card.querySelector(".brief-foot").append(h("div", { class: "brief-personal bp-line" },
        say("Sources personnelles indisponibles.", "Personal sources unavailable."),
        action("retry", say("Réessayer", "Retry"), retry)));
    } finally {
      if (ticket === revision) {
        pending = null;
        if (!allowed()) started = false;
      }
    }
  }
  const observer = new IntersectionObserver(([entry]) => {
    seen = entry.isIntersecting;
    if (seen) load();
  });
  const removed = new MutationObserver(() => { if (!valid()) dispose(); });
  removed.observe(card.closest("#conversation"), { childList: true });
  observer.observe(card);
  const listen = (target, key, fn) => target.addEventListener(key, fn, { signal: events.signal });
  listen(document, "bird:account", () => {
    if (owner && owner !== api.personalOwner()) return dispose();
    owner = api.personalOwner();
    load();
  });
  listen(document, "bird:personal-changed", retry);
  listen(document, "visibilitychange", () => document.hidden ? clear() : load());
  listen(window, "pagehide", clear);
  listen(window, "pageshow", load);
}
