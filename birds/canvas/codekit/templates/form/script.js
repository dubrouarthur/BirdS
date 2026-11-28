// Validation à la saisie et à l'envoi : message sous chaque champ, aria-invalid, focus sur la première erreur.
const form = document.getElementById("form");
const rules = {
  name: (v) => (v.trim().length >= 2 ? "" : "Indiquez votre nom (2 caractères au moins)."),
  email: (v) => (/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v) ? "" : "Indiquez une adresse e-mail valide."),
  password: (v) => (v.length >= 8 && /\d/.test(v) ? "" : "8 caractères au moins, dont un chiffre."),
  terms: (_, el) => (el.checked ? "" : "Acceptez les conditions pour continuer."),
};

function check(el) {
  const msg = rules[el.name](el.value, el);
  el.setAttribute("aria-invalid", String(!!msg));
  document.getElementById(el.name + "-err").textContent = msg;
  return !msg;
}

function strength(v) {
  let s = 0;
  if (v.length >= 8) s++;
  if (/\d/.test(v)) s++;
  if (/[A-Z]/.test(v) && /[a-z]/.test(v)) s++;
  if (/[^A-Za-z0-9]/.test(v)) s++;
  const bar = document.getElementById("meter");
  bar.style.width = s * 25 + "%";
  bar.style.background = s >= 3 ? "var(--ok)" : "var(--bad)";
}

for (const el of form.elements) {
  if (!rules[el.name]) continue;
  el.addEventListener("blur", () => check(el));
  el.addEventListener("input", () => {
    if (el.name === "password") strength(el.value);
    if (el.getAttribute("aria-invalid") === "true") check(el);
  });
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const fields = [...form.elements].filter((el) => rules[el.name]);
  const bad = fields.filter((el) => !check(el));
  const status = document.getElementById("status");
  if (bad.length) {
    status.textContent = "";
    bad[0].focus();
    return;
  }
  status.textContent = "Compte créé (démonstration : rien n'est envoyé).";
  form.reset();
  strength("");
});
