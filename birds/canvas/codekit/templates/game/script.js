// Une partie de 30 s : la cible saute à une place au hasard à chaque touche et toutes les 0,9 s. Record gardé en
// mémoire locale (localStorage, protégé : l'aperçu le simule).
const DURATION = 30;
const $ = (id) => document.getElementById(id);
const board = $("board");
const target = $("target");
let score = 0;
let left = DURATION;
let tick = null;
let hop = null;

const best = () => Number(localStorage.getItem("best") || 0);
$("best").textContent = best();

function place() {
  const r = board.getBoundingClientRect();
  const size = target.offsetWidth || 56;
  target.style.left = Math.random() * Math.max(0, r.width - size) + "px";
  target.style.top = Math.random() * Math.max(0, r.height - size) + "px";
}

function start() {
  score = 0;
  left = DURATION;
  $("score").textContent = 0;
  $("time").textContent = left;
  $("overlay").hidden = true;
  target.hidden = false;
  place();
  target.focus();
  tick = setInterval(() => {
    left -= 1;
    $("time").textContent = left;
    if (left <= 0) stop();
  }, 1000);
  hop = setInterval(place, 900);
}

function stop() {
  clearInterval(tick);
  clearInterval(hop);
  target.hidden = true;
  if (score > best()) localStorage.setItem("best", String(score));
  $("best").textContent = best();
  $("message").textContent = `Terminé : ${score} point${score > 1 ? "s" : ""}.`;
  $("start").textContent = "Rejouer";
  $("overlay").hidden = false;
  $("status").textContent = $("message").textContent;
}

target.addEventListener("click", () => {
  score += 1;
  $("score").textContent = score;
  place();
});
$("start").addEventListener("click", start);
