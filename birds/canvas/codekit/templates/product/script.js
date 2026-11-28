// Coloris, quantité et panier (en mémoire : aucune donnée ne quitte la page).
const UNIT_PRICE = 29.9;
const euro = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });
const qty = document.getElementById("qty");
const hero = document.getElementById("hero");
let cart = 0;

function clamp() {
  qty.value = Math.min(10, Math.max(1, parseInt(qty.value, 10) || 1));
  document.getElementById("price").textContent = euro.format(UNIT_PRICE * qty.value);
}
document.getElementById("minus").addEventListener("click", () => { qty.value = Number(qty.value) - 1; clamp(); });
document.getElementById("plus").addEventListener("click", () => { qty.value = Number(qty.value) + 1; clamp(); });
qty.addEventListener("change", clamp);

document.querySelectorAll('input[name="color"]').forEach((input) => {
  input.addEventListener("change", () => {
    document.getElementById("color-name").textContent = input.value;
    hero.style.setProperty("--tone", input.dataset.tone);
    hero.setAttribute("aria-label", "Visuel du produit, coloris " + input.value);
  });
});
document.querySelectorAll(".thumbs .shot").forEach((thumb) => {
  thumb.addEventListener("click", () => hero.style.setProperty("--tone", thumb.style.getPropertyValue("--tone")));
});

document.getElementById("add").addEventListener("click", () => {
  cart += Number(qty.value);
  document.getElementById("cart-count").textContent = cart;
  const color = document.querySelector('input[name="color"]:checked').value;
  document.getElementById("status").textContent = `Ajouté : ${qty.value} × ${color}.`;
});
clamp();
