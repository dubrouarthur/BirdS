// Données : un exemple dans l'aperçu (hors ligne). Hors de l'aperçu, LIVE = true lit une API (voir loadData).
const LIVE = false;
const SAMPLE = {
  label: "Exemple (données fictives)",
  rows: [
    { month: "Jan", value: 12400, count: 310 },
    { month: "Fév", value: 13900, count: 334 },
    { month: "Mar", value: 15100, count: 362 },
    { month: "Avr", value: 14200, count: 341 },
    { month: "Mai", value: 16800, count: 398 },
    { month: "Juin", value: 18300, count: 421 },
  ],
};

async function loadData() {
  if (!LIVE) return SAMPLE;
  const res = await fetch("https://exemple.org/api/donnees"); // l'URL de l'API choisie
  if (!res.ok) throw new Error("API : " + res.status);
  const json = await res.json();
  return { label: "Source : nom de l'API", rows: json.rows };
}

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const num = new Intl.NumberFormat("fr-FR");
const euro = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const fmt = (key, v) => (key === "value" ? euro.format(v) : num.format(v));

function kpis(rows) {
  const last = rows[rows.length - 1];
  const prev = rows[rows.length - 2] || last;
  const total = rows.reduce((s, r) => s + r.value, 0);
  const items = [
    ["Total", euro.format(total), null],
    ["Dernier mois", euro.format(last.value), (last.value - prev.value) / prev.value],
    ["Nombre (dernier mois)", num.format(last.count), (last.count - prev.count) / prev.count],
    ["Moyenne mensuelle", euro.format(total / rows.length), null],
  ];
  document.getElementById("kpis").innerHTML = items
    .map(([label, value, d]) => `<article class="card kpi"><p class="label">${label}</p><p class="value">${value}</p>${
      d == null ? "" : `<p class="delta ${d >= 0 ? "up" : "down"}">${d >= 0 ? "▲" : "▼"} ${(Math.abs(d) * 100).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} %</p>`
    }</article>`)
    .join("");
}

// Histogramme SVG : une barre par ligne, axes légers, valeur au survol (title).
function chart(rows, key) {
  const svg = document.getElementById("chart");
  const W = 640, H = 260, pad = { l: 56, r: 12, t: 12, b: 28 };
  const max = Math.max(...rows.map((r) => r[key])) * 1.1 || 1;
  const bw = (W - pad.l - pad.r) / rows.length;
  const y = (v) => H - pad.b - (v / max) * (H - pad.t - pad.b);
  let out = "";
  for (let i = 0; i <= 4; i++) {
    const v = (max / 4) * i;
    out += `<line class="grid-line" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/>`;
    out += `<text x="${pad.l - 8}" y="${y(v) + 4}" text-anchor="end">${num.format(Math.round(v))}</text>`;
  }
  rows.forEach((r, i) => {
    const x = pad.l + i * bw + bw * 0.18;
    out += `<rect class="bar" x="${x}" y="${y(r[key])}" width="${bw * 0.64}" height="${H - pad.b - y(r[key])}" rx="6"><title>${esc(r.month)} : ${fmt(key, r[key])}</title></rect>`;
    out += `<text x="${x + bw * 0.32}" y="${H - 8}" text-anchor="middle">${esc(r.month)}</text>`;
  });
  svg.innerHTML = out;
}

function table(rows) {
  document.querySelector("#table tbody").innerHTML = rows
    .map((r) => `<tr><td>${esc(r.month)}</td><td class="num">${euro.format(r.value)}</td><td class="num">${num.format(r.count)}</td></tr>`)
    .join("");
}

async function main() {
  const data = await loadData();
  document.getElementById("source").textContent = data.label;
  document.getElementById("period").textContent = `${data.rows[0].month} – ${data.rows[data.rows.length - 1].month}`;
  const metric = document.getElementById("metric");
  kpis(data.rows);
  chart(data.rows, metric.value);
  table(data.rows);
  metric.addEventListener("change", () => chart(data.rows, metric.value));
}
main().catch((e) => { document.getElementById("source").textContent = "Erreur : " + e.message; });
