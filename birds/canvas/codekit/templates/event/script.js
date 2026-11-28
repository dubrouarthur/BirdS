// Menu mobile, compte à rebours, onglets accessibles (flèches gauche / droite), réservation de démonstration.
const EVENT_DAY = new Date("2027-07-09T19:00:00");
const menuBtn = document.querySelector(".menu-btn");
const nav = document.getElementById("nav");
menuBtn.addEventListener("click", () =>
  menuBtn.setAttribute("aria-expanded", String(nav.classList.toggle("open"))),
);

const days = Math.ceil((EVENT_DAY - new Date()) / 86400000);
document.getElementById("days").textContent = days > 0 ? days : "0";

const tabs = [...document.querySelectorAll('[role="tab"]')];
function select(tab) {
  tabs.forEach((t) => {
    const on = t === tab;
    t.setAttribute("aria-selected", String(on));
    t.tabIndex = on ? 0 : -1;
    document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
  });
  tab.focus();
}
tabs.forEach((t, i) => {
  t.addEventListener("click", () => select(t));
  t.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") select(tabs[(i + 1) % tabs.length]);
    if (e.key === "ArrowLeft")
      select(tabs[(i - 1 + tabs.length) % tabs.length]);
  });
});

document.querySelectorAll("[data-ticket]").forEach((b) =>
  b.addEventListener("click", () => {
    document.getElementById("status").textContent =
      `${b.dataset.ticket} : réservation prête (démonstration, rien n'est payé).`;
  }),
);
document.getElementById("year").textContent = new Date().getFullYear();
