// Taux du jour : Frankfurter (taux de référence de la BCE, sans clé, code MIT). L'aperçu de Bird n'a pas de réseau :
// la page le dit et montre des taux d'exemple ; publiée, elle lit les taux en direct.
const API = "https://api.frankfurter.app/latest?from=EUR";
const SAMPLE = {
  label: "Aperçu hors ligne : taux d'exemple, non réels. Publiée, la page lit les taux BCE du jour (Frankfurter).",
  rates: { EUR: 1, USD: 1.1, GBP: 0.85, CHF: 0.95, JPY: 160 },
};

async function loadRates() {
  try {
    const res = await fetch(API);
    if (!res.ok) throw new Error("HTTP " + res.status);
    const json = await res.json();
    return { label: `Taux BCE du ${json.date} · source : Frankfurter`, rates: { EUR: 1, ...json.rates } };
  } catch {
    return SAMPLE;
  }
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
