// Taux d'exemple dans l'aperçu (hors ligne). Hors de l'aperçu, LIVE = true lit les taux du jour (voir loadRates).
const LIVE = false;
const SAMPLE = { base: "EUR", label: "Taux d'exemple (aperçu hors ligne, non réels)", rates: { EUR: 1, USD: 1.1, GBP: 0.85, CHF: 0.95, JPY: 160 } };

async function loadRates() {
  if (!LIVE) return SAMPLE;
  // Frankfurter (taux de référence de la BCE, sans clé) : https://www.frankfurter.app/docs/
  const res = await fetch("https://api.frankfurter.app/latest?from=EUR");
  if (!res.ok) throw new Error("API : " + res.status);
  const json = await res.json();
  return { base: "EUR", label: `Taux BCE du ${json.date} (Frankfurter)`, rates: { EUR: 1, ...json.rates } };
}

const $ = (id) => document.getElementById(id);
let data = SAMPLE;

function convert() {
  const amount = parseFloat($("amount").value);
  const from = $("from").value;
  const to = $("to").value;
  if (!Number.isFinite(amount)) {
    $("result").textContent = "—";
    return;
  }
  const rate = data.rates[to] / data.rates[from];
  const out = new Intl.NumberFormat("fr-FR", { style: "currency", currency: to, maximumFractionDigits: 2 });
  $("result").textContent = out.format(amount * rate);
  $("rate").textContent = `1 ${from} = ${rate.toLocaleString("fr-FR", { maximumFractionDigits: 4 })} ${to}`;
}

function fill(select, value) {
  select.innerHTML = Object.keys(data.rates).map((c) => `<option value="${c}">${c}</option>`).join("");
  select.value = value;
}

async function main() {
  data = await loadRates();
  fill($("from"), "EUR");
  fill($("to"), "USD");
  $("source").textContent = data.label;
  $("form").addEventListener("input", convert);
  $("form").addEventListener("submit", (e) => e.preventDefault());
  $("swap").addEventListener("click", () => {
    [$("from").value, $("to").value] = [$("to").value, $("from").value];
    convert();
  });
  convert();
}
main().catch((e) => { $("source").textContent = "Erreur : " + e.message; });
