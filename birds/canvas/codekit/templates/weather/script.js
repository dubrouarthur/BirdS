// Prévisions Open-Meteo (sans clé, données CC BY 4.0). L'aperçu de Bird n'a pas de réseau : la page le dit et
// montre des données d'exemple ; publiée, elle lit les prévisions en direct.
const PLACE = { name: "Paris", lat: 48.8566, lon: 2.3522 };
const API =
  `https://api.open-meteo.com/v1/forecast?latitude=${PLACE.lat}&longitude=${PLACE.lon}` +
  "&current=temperature_2m,weather_code&daily=weather_code,temperature_2m_max,temperature_2m_min&timezone=auto";
const SAMPLE = {
  current: { temperature_2m: 14, weather_code: 2 },
  daily: {
    time: [
      "2026-12-01",
      "2026-12-02",
      "2026-12-03",
      "2026-12-04",
      "2026-12-05",
      "2026-12-06",
      "2026-12-07",
    ],
    weather_code: [2, 3, 61, 61, 3, 1, 0],
    temperature_2m_max: [15, 13, 11, 10, 12, 13, 14],
    temperature_2m_min: [8, 7, 6, 5, 6, 6, 7],
  },
};
// codes WMO → icône et libellé
const WMO = [
  [0, "☀️", "Ciel dégagé"],
  [2, "⛅", "Éclaircies"],
  [3, "☁️", "Couvert"],
  [48, "🌫️", "Brouillard"],
  [67, "🌧️", "Pluie"],
  [77, "🌨️", "Neige"],
  [82, "🌦️", "Averses"],
  [99, "⛈️", "Orage"],
];
const wmo = (c) => WMO.find(([max]) => c <= max) || WMO[WMO.length - 1];
const $ = (id) => document.getElementById(id);

async function load() {
  try {
    const res = await fetch(API);
    if (!res.ok) throw new Error("HTTP " + res.status);
    return { data: await res.json(), live: true };
  } catch {
    return { data: SAMPLE, live: false };
  }
}

function chart(d) {
  const W = 640,
    H = 220,
    p = { l: 36, r: 16, t: 16, b: 28 };
  const all = [...d.temperature_2m_max, ...d.temperature_2m_min];
  const lo = Math.min(...all) - 2,
    hi = Math.max(...all) + 2;
  const x = (i) => p.l + (i * (W - p.l - p.r)) / (d.time.length - 1);
  const y = (v) => H - p.b - ((v - lo) / (hi - lo)) * (H - p.t - p.b);
  const line = (arr) =>
    arr.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join(" ");
  let s = "";
  for (let v = Math.ceil(lo); v <= hi; v += 4)
    s += `<line class="grid-line" x1="${p.l}" x2="${W - p.r}" y1="${y(v)}" y2="${y(v)}"/><text x="4" y="${y(v) + 4}">${v}°</text>`;
  s += `<path class="line" d="${line(d.temperature_2m_max)}"/><path class="line" style="stroke:var(--muted)" d="${line(d.temperature_2m_min)}"/>`;
  d.time.forEach((t, i) => {
    s += `<circle class="dot" cx="${x(i)}" cy="${y(d.temperature_2m_max[i])}" r="4"><title>${t} : ${d.temperature_2m_max[i]} °C</title></circle>`;
    s += `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${new Date(t).toLocaleDateString("fr-FR", { weekday: "short" })}</text>`;
  });
  $("chart").innerHTML = s;
}

async function main() {
  const { data, live } = await load();
  const [, icon, label] = wmo(data.current.weather_code);
  $("now-temp").textContent = Math.round(data.current.temperature_2m);
  $("now-icon").textContent = icon;
  $("now-desc").textContent = label;
  $("updated").textContent = live
    ? "Mis à jour à " +
      new Date().toLocaleTimeString("fr-FR", {
        hour: "2-digit",
        minute: "2-digit",
      })
    : "";
  if (!live) {
    $("note").hidden = false;
    $("note").textContent =
      "Aperçu hors ligne : données d'exemple. Publiée, la page lit les prévisions d'Open-Meteo en direct.";
  }
  const d = data.daily;
  $("days").innerHTML = d.time
    .map(
      (t, i) =>
        `<li><p class="d">${new Date(t).toLocaleDateString("fr-FR", { weekday: "long" })}</p>` +
        `<p class="i" aria-hidden="true">${wmo(d.weather_code[i])[1]}</p><p class="t">${Math.round(d.temperature_2m_max[i])}° / ` +
        `<span class="muted">${Math.round(d.temperature_2m_min[i])}°</span></p><p class="sr-only">${wmo(d.weather_code[i])[2]}</p></li>`,
    )
    .join("");
  chart(d);
}
main();
