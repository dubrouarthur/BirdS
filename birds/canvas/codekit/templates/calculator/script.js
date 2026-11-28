// Calculatrice sans eval : deux opérandes, un opérateur, la priorité suit l'ordre de saisie (comme une calculatrice
// de poche). Clavier et boutons passent par la même fonction.
const display = document.getElementById("display");
const expr = document.getElementById("expr");
const SIGN = { "+": "+", "-": "−", "*": "×", "/": "÷" };
let cur = "0";
let prev = null;
let op = null;
let fresh = false;

const fmt = (s) => {
  const n = Number(s);
  if (!Number.isFinite(n)) return "Erreur";
  return s.endsWith(".")
    ? s.replace(".", ",")
    : n.toLocaleString("fr-FR", { maximumFractionDigits: 10 });
};
const show = () => {
  display.textContent = fmt(cur);
  expr.textContent = prev != null && op ? `${fmt(prev)} ${SIGN[op]}` : "";
};
const apply = (a, b, o) => {
  const x = Number(a);
  const y = Number(b);
  const r =
    o === "+"
      ? x + y
      : o === "-"
        ? x - y
        : o === "*"
          ? x * y
          : y === 0
            ? NaN
            : x / y;
  return String(Math.round(r * 1e10) / 1e10);
};

function press(k) {
  if (/^\d$/.test(k)) {
    cur = fresh || cur === "0" ? k : (cur + k).slice(0, 16);
    fresh = false;
  } else if (k === ".") {
    if (fresh) {
      cur = "0";
      fresh = false;
    }
    if (!cur.includes(".")) cur += ".";
  } else if (k in SIGN) {
    if (op && !fresh) cur = apply(prev, cur, op);
    prev = cur;
    op = k;
    fresh = true;
  } else if (k === "=") {
    if (op) {
      cur = apply(prev, cur, op);
      prev = null;
      op = null;
      fresh = true;
    }
  } else if (k === "%") {
    cur = String(Number(cur) / 100);
  } else if (k === "back") {
    cur = cur.length > 1 ? cur.slice(0, -1) : "0";
  } else if (k === "C") {
    cur = "0";
    prev = null;
    op = null;
    fresh = false;
  }
  if (cur === "NaN") {
    cur = "0";
    display.textContent = "Erreur";
    expr.textContent = "";
    return;
  }
  show();
}

document.getElementById("keys").addEventListener("click", (e) => {
  const b = e.target.closest("[data-k]");
  if (b) press(b.dataset.k);
});
document.addEventListener("keydown", (e) => {
  const map = {
    Enter: "=",
    "=": "=",
    Backspace: "back",
    Escape: "C",
    ",": ".",
    x: "*",
  };
  const k = map[e.key] || e.key;
  if (/^[\d.+\-*/%=]$/.test(k) || ["back", "C"].includes(k)) {
    e.preventDefault();
    press(k);
  }
});
show();
