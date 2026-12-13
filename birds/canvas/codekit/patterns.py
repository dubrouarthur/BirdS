"""The pattern library of the code kit: short, working snippets built on kit.css that the picker can ask for.

Each pattern: ``fr`` / ``en`` (one line, what the catalogue shows the picker) and ``code`` (the snippet shown to the
model, HTML first, then the script it needs). Every snippet is accessible (labels, roles, keyboard, aria-live),
light and dark through the kit's variables, and draws without any network (no image, font or script online).
``tests/test_codekit.py`` runs each one in a page with kit.css.
"""

from __future__ import annotations

from .web_patterns import STANDALONE

PATTERNS: dict[str, dict[str, str]] = {
    "header-nav": {
        "fr": "en-tête collant avec navigation et bouton Menu sur mobile",
        "en": "sticky header with navigation and a Menu button on mobile",
        "code": """<header class="site-head"><div class="wrap bar">
  <a class="brand" href="#">Nom</a>
  <button class="menu-btn" type="button" aria-expanded="false" aria-controls="nav">Menu</button>
  <nav id="nav" class="nav" aria-label="Navigation principale"><a href="#a">Section A</a><a href="#b">Section B</a></nav>
</div></header>
<script>
const mb = document.querySelector(".menu-btn"), nv = document.getElementById("nav");
mb.addEventListener("click", () => mb.setAttribute("aria-expanded", String(nv.classList.toggle("open"))));
</script>""",
    },
    "hero": {
        "fr": "héros : accroche, titre, phrase, deux boutons, illustration dessinée",
        "en": "hero: eyebrow, title, lead, two buttons, a drawn illustration",
        "code": """<section class="hero"><div class="wrap hero-grid">
  <div><p class="eyebrow">Accroche</p><h1>Titre</h1><p class="lead">Une phrase.</p>
    <div class="actions"><a class="btn" href="#go">Action</a><a class="btn ghost" href="#more">En savoir plus</a></div></div>
  <div class="art" style="--tone:#3047c9" role="img" aria-label="Ce que montre l'illustration">✦</div>
</div></section>""",
    },
    "cards": {
        "fr": "grille de cartes (atouts, services, membres) qui passe en colonne sur mobile",
        "en": "grid of cards (features, services, people) that stacks on mobile",
        "code": """<div class="grid">
  <article class="card"><div class="icon" aria-hidden="true">◆</div><h3>Titre</h3><p class="muted">Une phrase.</p></article>
  <article class="card"><div class="icon" aria-hidden="true">●</div><h3>Titre</h3><p class="muted">Une phrase.</p></article>
</div>""",
    },
    "facts": {
        "fr": "fiche d'identité (liste de définitions : taille, habitat, statut…)",
        "en": "fact sheet (definition list: size, habitat, status…)",
        "code": """<dl class="facts card"><dt>Taille</dt><dd>…</dd><dt>Habitat</dt><dd>…</dd><dt>Statut</dt><dd>…</dd></dl>""",
    },
    "kpis": {
        "fr": "chiffres clés en cartes, avec évolution ▲ ▼",
        "en": "key figures as cards, with ▲ ▼ change",
        "code": """<section class="kpis" aria-label="Chiffres clés">
  <article class="card kpi"><p class="label">Chiffre d'affaires</p><p class="value">18 300 €</p><p class="delta up">▲ 8,9 %</p></article>
  <article class="card kpi"><p class="label">Commandes</p><p class="value">421</p><p class="delta down">▼ 1,2 %</p></article>
</section>""",
    },
    "svg-bars": {
        "fr": "histogramme SVG dessiné en JavaScript (axes, valeurs au survol)",
        "en": "SVG bar chart drawn in JavaScript (axes, values on hover)",
        "code": """<svg id="bars" class="chart" viewBox="0 0 640 240" role="img" aria-label="Ventes par mois"></svg>
<script>
function bars(svg, rows) { // rows: [["Jan", 120], …]
  const W = 640, H = 240, l = 44, b = 26, max = Math.max(...rows.map((r) => r[1])) * 1.1 || 1;
  const bw = (W - l - 8) / rows.length, y = (v) => H - b - (v / max) * (H - b - 10);
  let s = "";
  for (let i = 0; i <= 4; i++) { const v = (max / 4) * i; s += `<line class="grid-line" x1="${l}" x2="${W}" y1="${y(v)}" y2="${y(v)}"/><text x="${l - 6}" y="${y(v) + 4}" text-anchor="end">${Math.round(v)}</text>`; }
  rows.forEach(([k, v], i) => { const x = l + i * bw + bw * 0.2;
    s += `<rect class="bar" x="${x}" y="${y(v)}" width="${bw * 0.6}" height="${H - b - y(v)}" rx="6"><title>${k} : ${v}</title></rect><text x="${x + bw * 0.3}" y="${H - 8}" text-anchor="middle">${k}</text>`; });
  svg.innerHTML = s;
}
bars(document.getElementById("bars"), [["Jan", 120], ["Fév", 135], ["Mar", 160]]);
</script>""",
    },
    "svg-line": {
        "fr": "courbe SVG (évolution dans le temps) avec points et grille",
        "en": "SVG line chart (a trend over time) with dots and grid",
        "code": """<svg id="line" class="chart" viewBox="0 0 640 220" role="img" aria-label="Évolution"></svg>
<script>
function line(svg, labels, values) {
  const W = 640, H = 220, l = 40, b = 26, lo = Math.min(...values), hi = Math.max(...values) || 1;
  const x = (i) => l + (i * (W - l - 12)) / Math.max(1, values.length - 1), y = (v) => H - b - ((v - lo) / (hi - lo || 1)) * (H - b - 14);
  const d = values.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join(" ");
  svg.innerHTML = `<path class="area" d="${d} L${x(values.length - 1)},${H - b} L${x(0)},${H - b} Z"/><path class="line" d="${d}"/>` +
    values.map((v, i) => `<circle class="dot" cx="${x(i)}" cy="${y(v)}" r="4"><title>${labels[i]} : ${v}</title></circle><text x="${x(i)}" y="${H - 6}" text-anchor="middle">${labels[i]}</text>`).join("");
}
line(document.getElementById("line"), ["2022", "2023", "2024"], [12, 15, 19]);
</script>""",
    },
    "data-table": {
        "fr": "tableau de données triable par colonne (boutons dans les en-têtes) avec filtre de recherche",
        "en": "data table sortable by column (buttons in the headers) with a search filter",
        "code": """<label class="lbl" for="q">Rechercher</label> <input id="q" class="input" type="search" placeholder="Filtrer…">
<div class="scroll"><table class="table" id="tbl"><thead><tr>
  <th aria-sort="none"><button type="button" data-k="0">Pays</button></th>
  <th class="num" aria-sort="none"><button type="button" data-k="1">Population (M)</button></th>
</tr></thead><tbody></tbody></table></div>
<script>
const ROWS = [["France", 68.4], ["Allemagne", 84.5], ["Italie", 58.9]];
let sortK = 0, dir = 1;
function draw() {
  const q = document.getElementById("q").value.trim().toLowerCase();
  const rows = ROWS.filter((r) => r.join(" ").toLowerCase().includes(q))
    .sort((a, b) => (a[sortK] > b[sortK] ? dir : a[sortK] < b[sortK] ? -dir : 0));
  document.querySelector("#tbl tbody").innerHTML = rows.map((r) => `<tr><td>${r[0]}</td><td class="num">${r[1].toLocaleString("fr-FR")}</td></tr>`).join("");
}
document.querySelectorAll("#tbl th button").forEach((b) => b.addEventListener("click", () => {
  const k = Number(b.dataset.k); dir = k === sortK ? -dir : 1; sortK = k;
  document.querySelectorAll("#tbl th").forEach((th) => th.setAttribute("aria-sort", "none"));
  b.parentElement.setAttribute("aria-sort", dir > 0 ? "ascending" : "descending"); draw();
}));
document.getElementById("q").addEventListener("input", draw);
draw();
</script>""",
    },
    "tabs": {
        "fr": "onglets accessibles (role tab, flèches du clavier)",
        "en": "accessible tabs (tab roles, arrow keys)",
        "code": """<div class="tabs"><div role="tablist" aria-label="Rubriques">
  <button role="tab" id="t1" aria-selected="true" aria-controls="p1">Un</button>
  <button role="tab" id="t2" aria-selected="false" aria-controls="p2" tabindex="-1">Deux</button></div>
  <div role="tabpanel" id="p1" aria-labelledby="t1">…</div><div role="tabpanel" id="p2" aria-labelledby="t2" hidden>…</div></div>
<script>
const tabs = [...document.querySelectorAll('[role="tab"]')];
const pick = (t) => tabs.forEach((x) => { const on = x === t; x.setAttribute("aria-selected", String(on)); x.tabIndex = on ? 0 : -1;
  document.getElementById(x.getAttribute("aria-controls")).hidden = !on; if (on) x.focus(); });
tabs.forEach((t, i) => { t.onclick = () => pick(t); t.onkeydown = (e) => {
  if (e.key === "ArrowRight") pick(tabs[(i + 1) % tabs.length]); if (e.key === "ArrowLeft") pick(tabs[(i + tabs.length - 1) % tabs.length]); }; });
</script>""",
    },
    "modal": {
        "fr": "fenêtre modale accessible (<dialog>, Échap pour fermer, focus rendu)",
        "en": "accessible modal (<dialog>, Escape closes, focus returned)",
        "code": """<button class="btn" type="button" id="open">Ouvrir</button>
<dialog class="modal" id="dlg" aria-labelledby="dlg-t"><h2 id="dlg-t">Titre</h2><p>Contenu.</p>
  <form method="dialog"><button class="btn">Fermer</button></form></dialog>
<script>
const dlg = document.getElementById("dlg"), opener = document.getElementById("open");
opener.addEventListener("click", () => dlg.showModal());
dlg.addEventListener("close", () => opener.focus());
</script>""",
    },
    "accordion": {
        "fr": "questions fréquentes en accordéon (<details>, sans script)",
        "en": "FAQ accordion (<details>, no script)",
        "code": """<details class="acc"><summary>Question ?</summary><p>Réponse courte.</p></details>
<details class="acc"><summary>Autre question ?</summary><p>Réponse courte.</p></details>""",
    },
    "form-validation": {
        "fr": "formulaire validé à la saisie : message sous chaque champ, aria-invalid, focus sur l'erreur",
        "en": "form validated as you type: message under each field, aria-invalid, focus on the error",
        "code": """<form id="f" novalidate><div class="field"><label for="email">E-mail *</label>
  <input id="email" name="email" type="email" required autocomplete="email" aria-describedby="email-err"><p class="err" id="email-err"></p></div>
  <button class="btn" type="submit">Envoyer</button><p class="status" id="st" role="status" aria-live="polite"></p></form>
<script>
const f = document.getElementById("f");
const msg = { email: (v) => (/^[^\\s@]+@[^\\s@]+\\.[^\\s@]{2,}$/.test(v) ? "" : "Adresse e-mail invalide.") };
const check = (el) => { const m = msg[el.name](el.value); el.setAttribute("aria-invalid", String(!!m)); document.getElementById(el.name + "-err").textContent = m; return !m; };
f.addEventListener("submit", (e) => { e.preventDefault(); const bad = [...f.elements].filter((el) => msg[el.name] && !check(el));
  if (bad.length) return bad[0].focus(); document.getElementById("st").textContent = "Envoyé (démonstration)."; });
</script>""",
    },
    "switch": {
        "fr": "interrupteur (mensuel / annuel, option) qui met à jour des prix ou un affichage",
        "en": "switch (monthly / yearly, an option) that updates prices or a view",
        "code": """<label class="switch"><input type="checkbox" role="switch" id="yearly"> Facturation annuelle (−20 %)</label>
<p><strong data-month="19">19 €</strong> / mois</p>
<script>
document.getElementById("yearly").addEventListener("change", (e) => document.querySelectorAll("[data-month]").forEach((el) => {
  const m = Number(el.dataset.month); el.textContent = (e.target.checked ? Math.round(m * 0.8) : m) + " €"; }));
</script>""",
    },
    "timeline": {
        "fr": "frise chronologique (dates et étapes)",
        "en": "timeline (dates and steps)",
        "code": """<ol class="timeline"><li><time datetime="2019">2019</time>Création</li><li><time datetime="2024">2024</time>Étape</li></ol>""",
    },
    "illustration": {
        "fr": "illustration sans image en ligne : bloc dégradé avec emoji ou SVG dessiné, et son texte alternatif",
        "en": "an illustration without online pictures: gradient block with an emoji or a drawn SVG, and its alt text",
        "code": """<figure><div class="art" style="--tone:#a8642a" role="img" aria-label="Ce que représente l'illustration">🐾</div>
  <figcaption>Légende courte.</figcaption></figure>
<!-- ou un SVG simple : <svg viewBox="0 0 100 60" role="img" aria-label="…"><ellipse cx="50" cy="36" rx="30" ry="16" fill="currentColor"/></svg> -->""",
    },
    "gallery": {
        "fr": "galerie de photos (fichiers images/… trouvés par Bird, sous licence libre) : grille, légendes, texte "
              "alternatif, chargement différé",
        "en": "photo gallery (images/… files Bird found, free licence): grid, captions, alt text, lazy loading",
        "code": """<section class="section" id="galerie" data-section="gallery"><div class="wrap"><h2>En images</h2>
  <div class="gallery">
    <figure><img src="images/sujet.jpg" alt="Ce que montre la photo" loading="lazy" decoding="async"><figcaption>Légende courte.</figcaption></figure>
  </div>
</div></section>
<!-- seulement les fichiers listés par Bird dans [Images trouvées par Bird] ; jamais d'adresse http -->""",
    },
    "fetch-fallback": {
        "fr": "appel d'une API publique avec données d'exemple embarquées et note visible quand le réseau manque (l'aperçu)",
        "en": "public API call with embedded sample data and a visible note when there is no network (the preview)",
        "code": """<p id="note" class="note" hidden></p>
<script>
const SAMPLE = { /* une petite réponse d'exemple, de la même forme que celle de l'API */ };
async function load(url) {
  try { const r = await fetch(url); if (!r.ok) throw new Error("HTTP " + r.status); return { data: await r.json(), live: true }; }
  catch { const n = document.getElementById("note"); n.hidden = false;
    n.textContent = "Aperçu hors ligne : données d'exemple. Publiée, la page lit l'API en direct."; return { data: SAMPLE, live: false }; }
}
</script>""",
    },
    "quiz": {
        "fr": "quiz à choix multiples : une question à la fois, réponse expliquée, score final",
        "en": "multiple-choice quiz: one question at a time, explained answer, final score",
        "code": """<section class="card" aria-live="polite"><p class="muted" id="qn"></p><h2 id="qt"></h2><div class="stack" id="qa"></div><p id="qf"></p>
  <button class="btn" type="button" id="next" hidden>Question suivante</button></section>
<script>
const Q = [{ q: "Question ?", a: ["Réponse A", "Réponse B", "Réponse C"], ok: 1, why: "Explication courte." }];
let i = 0, score = 0;
function show() { const it = Q[i]; document.getElementById("qn").textContent = `Question ${i + 1} / ${Q.length}`;
  document.getElementById("qt").textContent = it.q; document.getElementById("qf").textContent = ""; document.getElementById("next").hidden = true;
  document.getElementById("qa").innerHTML = it.a.map((t, k) => `<button class="btn ghost" type="button" data-k="${k}">${t}</button>`).join(""); }
document.getElementById("qa").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; const it = Q[i], good = Number(b.dataset.k) === it.ok;
  if (good) score++; document.querySelectorAll("#qa button").forEach((x) => (x.disabled = true));
  document.getElementById("qf").textContent = (good ? "Bonne réponse. " : "Raté. ") + it.why; document.getElementById("next").hidden = false; });
document.getElementById("next").addEventListener("click", () => { i++; if (i < Q.length) return show();
  document.getElementById("qt").textContent = `Score : ${score} / ${Q.length}`; document.getElementById("qa").innerHTML = ""; document.getElementById("next").hidden = true; });
show();
</script>""",
    },
    "kanban": {
        "fr": "tableau kanban : colonnes, ajout de carte, déplacement par boutons (accessible au clavier)",
        "en": "kanban board: columns, add a card, move it with buttons (keyboard accessible)",
        "code": """<form id="add" class="row"><label class="sr-only" for="t">Nouvelle carte</label><input id="t" class="input" required placeholder="Nouvelle tâche">
  <button class="btn">Ajouter</button></form>
<div class="grid" id="board"></div>
<script>
const COLS = ["À faire", "En cours", "Terminé"]; let cards = [{ t: "Exemple", c: 0 }];
function draw() { document.getElementById("board").innerHTML = COLS.map((name, c) => `<section class="card"><h3>${name}</h3>` +
  cards.map((k, i) => k.c !== c ? "" : `<p class="row"><span>${k.t}</span>${c ? `<button class="icon-btn" data-i="${i}" data-d="-1" aria-label="Reculer">←</button>` : ""}` +
  `${c < 2 ? `<button class="icon-btn" data-i="${i}" data-d="1" aria-label="Avancer">→</button>` : ""}</p>`).join("") + "</section>").join(""); }
document.getElementById("board").addEventListener("click", (e) => { const b = e.target.closest("[data-i]"); if (!b) return; cards[b.dataset.i].c += Number(b.dataset.d); draw(); });
document.getElementById("add").addEventListener("submit", (e) => { e.preventDefault(); const t = document.getElementById("t"); cards.push({ t: t.value.trim(), c: 0 }); t.value = ""; draw(); });
draw();
</script>""",
    },
    "countdown": {
        "fr": "compte à rebours ou minuteur (démarrer, pause, réinitialiser)",
        "en": "countdown or timer (start, pause, reset)",
        "code": """<p class="kpi"><span class="value" id="clock" aria-live="off">25:00</span></p>
<div class="row"><button class="btn" type="button" id="go">Démarrer</button><button class="btn ghost" type="button" id="reset">Réinitialiser</button></div>
<script>
let left = 25 * 60, timer = null; const clock = document.getElementById("clock"), go = document.getElementById("go");
const draw = () => (clock.textContent = `${String(Math.floor(left / 60)).padStart(2, "0")}:${String(left % 60).padStart(2, "0")}`);
go.addEventListener("click", () => { if (timer) { clearInterval(timer); timer = null; go.textContent = "Reprendre"; return; }
  go.textContent = "Pause"; timer = setInterval(() => { left = Math.max(0, left - 1); draw(); if (!left) { clearInterval(timer); timer = null; } }, 1000); });
document.getElementById("reset").addEventListener("click", () => { clearInterval(timer); timer = null; left = 25 * 60; go.textContent = "Démarrer"; draw(); });
</script>""",
    },
    "pricing": {
        "fr": "grille de tarifs : trois formules, la formule conseillée mise en avant",
        "en": "pricing grid: three plans, the recommended one highlighted",
        "code": """<div class="grid">
  <article class="card"><h3>Essentiel</h3><p class="kpi"><span class="value" data-month="9">9 €</span> / mois</p><ul><li>Atout</li></ul><a class="btn ghost" href="#">Choisir</a></article>
  <article class="card" style="border-color:var(--accent)"><span class="badge">Conseillé</span><h3>Pro</h3><p class="kpi"><span class="value" data-month="19">19 €</span> / mois</p><a class="btn" href="#">Choisir</a></article>
</div>""",
    },
    **STANDALONE,
}
