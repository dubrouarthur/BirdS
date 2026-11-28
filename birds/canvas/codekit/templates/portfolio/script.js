// Menu mobile, filtre des projets (aria-pressed), formulaire vérifié (rien n'est envoyé dans l'aperçu).
const menuBtn = document.querySelector(".menu-btn");
const nav = document.getElementById("nav");
menuBtn.addEventListener("click", () =>
  menuBtn.setAttribute("aria-expanded", String(nav.classList.toggle("open"))),
);

document.querySelectorAll("[data-tag]").forEach((btn) => {
  if (btn.tagName !== "BUTTON") return;
  btn.addEventListener("click", () => {
    document.querySelectorAll(".filters button").forEach((b) => {
      const on = b === btn;
      b.setAttribute("aria-pressed", String(on));
      b.className = on ? "btn soft" : "btn ghost";
    });
    document.querySelectorAll(".work").forEach((w) => {
      w.hidden =
        btn.dataset.tag !== "tous" && w.dataset.tag !== btn.dataset.tag;
    });
  });
});

const form = document.getElementById("form");
form.addEventListener("submit", (e) => {
  e.preventDefault();
  const bad = [...form.elements].filter(
    (el) => el.required && !el.checkValidity(),
  );
  form
    .querySelectorAll("[required]")
    .forEach((el) => el.setAttribute("aria-invalid", String(bad.includes(el))));
  const status = document.getElementById("status");
  if (bad.length) {
    status.textContent = "";
    bad[0].focus();
    return;
  }
  status.textContent =
    "Merci, message prêt à partir (démonstration : rien n'est envoyé).";
  form.reset();
});
document.getElementById("year").textContent = new Date().getFullYear();
