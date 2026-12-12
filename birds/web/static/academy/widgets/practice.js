// Local, deterministic follow-ups for the library case study. No formula or
// Python from the lesson is evaluated. Loaded only after checking an answer.
import { button, fill, h, strings } from "./kit.js";

export const STR = {
  fr: {
    sheet: "Mini-tableur · Achats", amount: (n) => `${n} €`, sum: "SOMME",
    headings: ["Article", "Qté", "Prix", "Total"], items: ["Papier", "Couvertures", "Colle"],
    total: "Hors livraison", extra: "Ajouter le sous-total du devis", quantity: "Flacons de colle",
    duplicate: (amount) => `Les achats valent ${amount}. Décochez l’ajout de F2 pour éviter de les compter à nouveau.`,
    correct: "Le total correspond au devis. Passez à cinq flacons et observez les lignes 4 et 5.",
    changed: (line, delta) => `La colle coûte maintenant ${line}. Le budget augmente de ${delta}. Revenez à quatre flacons pour le vérifier.`,
    shipping: "Livraison en attente de tarif", bottles: (n) => `${n} flacons`,
    seats: "Simuler une réservation", occupied: "Places déjà prises", before: "Avant", after: "Après",
    confirm: "Confirmation", wait: "Liste d’attente", capacity: "Capacité de 10 places",
    space: "Il reste une place. Les deux versions confirment la demande.",
    full: "La salle est pleine. Seule la condition >= inclut l’égalité et évite la onzième confirmation.",
    over: "La capacité est déjà dépassée. Les deux versions mettent la nouvelle demande en attente.",
  },
  en: {
    sheet: "Mini spreadsheet · Purchases", amount: (n) => `€${n}`, sum: "SUM",
    headings: ["Item", "Qty", "Price", "Total"], items: ["Paper", "Covers", "Glue"],
    total: "Before delivery", extra: "Add the quoted subtotal", quantity: "Glue bottles",
    duplicate: (amount) => `The items cost ${amount}. Uncheck the box for F2 to avoid counting the same purchases twice.`,
    correct: "The total matches the quote. Try five bottles and watch rows 4 and 5.",
    changed: (line, delta) => `Glue now costs ${line}. The budget goes up by ${delta}. Switch back to four bottles to check.`,
    shipping: "Delivery charge pending", bottles: (n) => `${n} bottles`,
    seats: "Simulate a booking", occupied: "Seats already taken", before: "Before", after: "After",
    confirm: "Confirmed", wait: "Waiting list", capacity: "Capacity of 10 seats",
    space: "One seat is still free. Both versions confirm the booking.",
    full: "The room is full. Only >= includes equality and prevents an eleventh confirmation.",
    over: "The room is already over capacity. Both versions put the new request on the waiting list.",
  },
};

const REFERENCE = 100;
export function recalculate(bottles, includeSubtotal) {
  const rows = [[12, 3], [10, 4], [bottles, 6]].map(([qty, price]) => ({ qty, price, cost: qty * price }));
  const purchases = rows.reduce((sum, item) => sum + item.cost, 0);
  return { rows, purchases, total: purchases + (includeSubtotal ? REFERENCE : 0) };
}

function options(label, values, names, select) {
  const buttons = values.map((value) => button(names(value), () => {
    for (const [i, btn] of buttons.entries()) btn.setAttribute("aria-pressed", String(values[i] === value));
    select(value);
  }, { class: "aw-opt", "aria-pressed": String(value === values[0]) }));
  return h("div", { class: "aw-options", role: "group", "aria-label": label }, buttons);
}

function quote(el, t) {
  let bottles = 4;
  const paper = h("table", { "aria-label": t("sheet") });
  const formula = h("code", { class: "aw-formula" });
  const status = h("p", { class: "aw-feedback", role: "status" });
  const money = (n) => t("amount", n);
  const include = h("input", { type: "checkbox", checked: true, on: { change: draw } });
  const change = options(t("quantity"), [4, 5], (n) => t("bottles", n), (value) => { bottles = value; draw(); });
  function draw() {
    const extra = include.checked;
    const { rows, purchases, total } = recalculate(bottles, extra);
    const largest = Math.max(...rows.map((row) => row.cost));
    el.classList.toggle("is-correct", !extra);
    fill(formula, h("strong", { text: "D5" }), `=${t("sum")}(D2:D4)`, extra && h("mark", { text: "+F2" }));
    fill(paper,
      h("thead", {}, h("tr", {}, t("headings").map((label, i) => h("th", { scope: "col" },
        h("small", { text: "ABCD"[i] }), label)))),
      h("tbody", {}, rows.map(({ qty, price, cost }, i) => h("tr", {},
        h("th", { scope: "row" }, h("small", { text: i + 2 }), t("items")[i]),
        h("td", { text: qty }), h("td", { text: money(price) }),
        h("td", { text: money(cost), style: { "--cost": `${100 * cost / largest}%` } })))),
      h("tfoot", {}, h("tr", {}, h("th", { scope: "row", colspan: 3 }, h("small", { text: 5 }), t("total")),
        h("td", { text: money(total) }))));
    for (const b of change.children) b.disabled = extra;
    const tip = extra ? t("duplicate", money(purchases)) : bottles === 4 ? t("correct") :
      t("changed", money(rows[2].cost), money(total - REFERENCE));
    fill(status, h("strong", { text: `${money(total)} · ` }), tip);
  }
  fill(el, h("strong", { text: t("sheet") }), formula, paper,
    h("span", { class: "aw-muted", text: t("shipping") }),
    h("label", {}, include, `${t("extra")} (F2, ${money(REFERENCE)})`), status, change);
  draw();
}

export function bookingResults(taken, capacity = 10) {
  return { before: taken > capacity ? "wait" : "confirm", after: taken >= capacity ? "wait" : "confirm" };
}

function booking(el, t) {
  const results = h("div", { class: "aw-comparison", role: "status" });
  const draw = (n) => {
    const { before, after } = bookingResults(n);
    const result = (label, comparison, value) => h("div", {},
      h("small", { text: t(label) }), h("code", { text: `${n} ${comparison} 10 → ${value === "wait" ? "True" : "False"}` }),
      h("strong", { text: t(value) }));
    fill(results, result("before", ">", before), result("after", ">=", after),
      h("p", { text: t(n === 10 ? "full" : n < 10 ? "space" : "over") }));
  };
  fill(el, h("strong", { text: t("seats") }), h("span", { class: "aw-muted", text: t("capacity") }),
    h("div", { class: "aw-lab-controls" }, t("occupied"), options(t("occupied"), [9, 10, 11], String, draw)), results);
  draw(9);
}

export function mount(el, name, lang) {
  el.className = "aw-lab";
  const t = strings(STR, lang);
  if (name === "quote") quote(el, t);
  if (name === "booking") booking(el, t);
}
