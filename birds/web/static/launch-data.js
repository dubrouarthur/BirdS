// The official opening (BIRD_LAUNCH_AT, /api/health « launch »), page side: pure logic, tested in
// tests/js/launch.test.mjs. The card shows ONLY when the hosted model is down (paused, in error, unreachable) before
// the opening: a running endpoint (ready, or waking from zero) never hides behind it, and after the instant it is gone.

/** The opening instant in ms, or 0: none announced, malformed, already past, or the card withdrawn (« until »). */
export function launchAt(health, now = Date.now()) {
  const at = Number(health?.launch?.at);
  if (!Number.isFinite(at) || at <= 0) return 0;
  const ms = at * 1000;
  const until = Number(health?.launch?.until);
  const end = Number.isFinite(until) && until > 0 ? Math.min(ms, until * 1000) : ms;
  return end > now ? ms : 0;
}

/** When the card goes (ms): the withdrawal instant when there is one, else the opening. */
export function launchEnd(health) {
  const at = Number(health?.launch?.at) * 1000 || 0;
  const until = Number(health?.launch?.until) * 1000 || 0;
  return until > 0 && at > 0 ? Math.min(at, until) : at;
}

/** Whether the launch card replaces the pause: hosted mode, model down, opening ahead. */
export function launchShown({ health, mode, modelState, now = Date.now() }) {
  return mode === "server" && modelState === "down" && launchAt(health, now) > 0;
}

/** Days, hours, minutes, seconds left (all ≥ 0, integers). */
export function countdown(at, now = Date.now()) {
  let s = Math.max(0, Math.floor((at - now) / 1000));
  const days = Math.floor(s / 86400);
  s -= days * 86400;
  const hours = Math.floor(s / 3600);
  s -= hours * 3600;
  const minutes = Math.floor(s / 60);
  return { days, hours, minutes, seconds: s - minutes * 60 };
}

/** « mardi 15 décembre à 19 h » / "Tuesday 15 December, 7 pm", always in Paris time (the official hour). */
export function launchWhen(at, lang, tz = "Europe/Paris") {
  const d = new Date(at);
  const parts = (opts) => new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "fr-FR", { timeZone: tz, ...opts });
  const day = parts({ weekday: "long", day: "numeric", month: "long" }).format(d);
  const hm = Object.fromEntries(
    parts({ hour: "numeric", minute: "2-digit", hourCycle: "h23" })
      .formatToParts(d)
      .map((p) => [p.type, p.value]),
  );
  const hour = Number(hm.hour);
  const min = hm.minute === "00" ? "" : hm.minute;
  // a no-break space inside the time: « 19 h » never splits over two lines (the status line at 360 px did)
  if (lang === "en") {
    const h12 = hour % 12 || 12;
    return `${day}, ${h12}${min ? `:${min}` : ""}\u00a0${hour < 12 ? "am" : "pm"}`;
  }
  return `${day} à ${hour}\u00a0h${min ? `\u00a0${min}` : ""}`;
}

/** The calendar file of the opening (RFC 5545), one hour long, nothing sent anywhere. */
export function launchIcs(at, { title, description, url, stamp = Date.now() }) {
  const pad = (n) => String(n).padStart(2, "0");
  const utc = (ms) => {
    const d = new Date(ms);
    return `${d.getUTCFullYear()}${pad(d.getUTCMonth() + 1)}${pad(d.getUTCDate())}T${pad(d.getUTCHours())}${pad(
      d.getUTCMinutes(),
    )}${pad(d.getUTCSeconds())}Z`;
  };
  const esc = (v) =>
    String(v ?? "")
      .replace(/\\/g, "\\\\")
      .replace(/;/g, "\\;")
      .replace(/,/g, "\\,")
      .replace(/\r?\n/g, "\\n");
  return [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Bird//Launch//FR",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    "BEGIN:VEVENT",
    `UID:bird-launch-${Math.floor(at / 1000)}@askbird.io`,
    `DTSTAMP:${utc(stamp)}`,
    `DTSTART:${utc(at)}`,
    `DTEND:${utc(at + 3600_000)}`,
    `SUMMARY:${esc(title)}`,
    `DESCRIPTION:${esc(description)}`,
    url ? `URL:${esc(url)}` : null,
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    "TRIGGER:-PT15M",
    `DESCRIPTION:${esc(title)}`,
    "END:VALARM",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
  ]
    .filter((l) => l !== null)
    .join("\r\n");
}
