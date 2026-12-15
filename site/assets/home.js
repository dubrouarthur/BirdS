// The local contact sheets are also ordinary links when scripts are disabled.
// Keep one category in memory and load the next only when requested.
(() => {
  "use strict";
  const gallery = document.querySelector(".folio");
  if (!gallery) return;
  const en = document.documentElement.lang === "en";
  const slides = {
    covers: en ? [
      "Alpine forests", "Flower shapes", "Coloured glass", "The art of engraving",
      "A season in the garden", "Ochre landscapes", "City posters", "Coastal gardens",
    ] : [
      "Les forêts d’altitude", "La forme des fleurs", "Le verre en couleurs", "L’art de la gravure",
      "Une saison au jardin", "Terres d’ocre", "Affiches en ville", "Jardins du littoral",
    ],
    inside: en ? [
      "At the tree line", "The nectar trail", "From stem to thread",
      "A night at the observatory", "Prints on display", "The ochre palette",
    ] : [
      "À la limite des arbres", "Le chemin du nectar", "De la tige au fil",
      "Une nuit à l’observatoire", "Estampes exposées", "La palette des ocres",
    ],
    charts: en ? [
      "Flowers in May", "August visitor peak", "Stained glass in four steps",
      "Gardening schedule", "Spring in the garden", "Garden visitors",
    ] : [
      "Le jardin fleurit en mai", "Les visites culminent en août", "Les étapes du vitrail",
      "Les travaux du jardin", "Le printemps au jardin", "La fréquentation du jardin",
    ],
    sheets: en ? [
      "Festival budget", "Sales by region", "Monthly cash flow",
      "Solar production", "Order breakdown", "Customer satisfaction",
    ] : [
      "Budget d’un festival", "Ventes par région", "Trésorerie mensuelle",
      "Production solaire", "Répartition des commandes", "Satisfaction client",
    ],
  };
  const formats = [...gallery.querySelectorAll("[data-format]")];
  const kinds = gallery.querySelector(".folio-kinds");
  const note = gallery.querySelector(".folio-note");
  const error = gallery.querySelector(".folio-error");
  const links = [...gallery.querySelectorAll("[data-kind]")];
  const view = gallery.querySelector(".folio-view");
  const stage = view.querySelector(".folio-stage");
  const dialog = gallery.querySelector("dialog");
  const controls = view.querySelector(".folio-controls");
  const status = controls.querySelector("[role=status]");
  const sides = [...view.querySelectorAll("[data-side]")];
  const cut = document.createElement("span");
  cut.className = "folio-crop";
  const img = document.createElement("img");
  img.alt = "";
  img.loading = "lazy";
  img.decoding = "async";
  cut.append(img);
  const frames = [stage, ...sides].map(el => el.appendChild(cut.cloneNode(true)));
  const motion = window.matchMedia("(prefers-reduced-motion: no-preference)");
  let active = links[0], index = 0;
  let lastSlide = active;
  const positions = new Map();
  function show(next) {
    const sheet = active.dataset.format === "sheets";
    const titles = slides[active.dataset.kind || active.dataset.format];
    const loop = n => (n + titles.length) % titles.length;
    const direction = Math.sign(next - index);
    index = loop(next);
    positions.set(active, index);
    note.hidden = !sheet;
    kinds.hidden = sheet;
    for (const link of [...formats, ...links]) {
      if (link === active || (!sheet && link.dataset.format === "slides")) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    }
    function draw(frame, n) {
      frame.dataset.frame = n;
      if (frame.firstChild.src !== active.href) {
        // A lazy image cropped below its own origin needs a non-zero box before loading.
        frame.firstChild.width = 2592;
        frame.firstChild.height = 736 * titles.length / 2;
        frame.firstChild.src = active.href;
      }
    }
    draw(frames[0], index);
    sides.forEach((side, i) => {
      const n = loop(index + Number(side.dataset.side));
      draw(frames[i + 1], n);
      side.setAttribute("aria-label", titles[n]);
    });
    const label = titles[index] + " · " + (index + 1) + " / " + titles.length;
    status.textContent = label;
    const zoom = sheet ? (en ? "Enlarge spreadsheet in French, " : "Agrandir le tableur, ")
      : (en ? "Enlarge slide in French, " : "Agrandir la diapositive, ");
    stage.setAttribute("aria-label", zoom + label);
    if (dialog.open) draw(cut, index);
    const frame = dialog.open ? cut : frames[0];
    if (motion.matches && direction && frame.animate) {
      frame.getAnimations().forEach(animation => animation.cancel());
      frame.animate([{transform:"translateX(" + (direction * 3) + "%)", opacity:.7}, {transform:"none", opacity:1}],
        {duration:220, easing:"ease-out"});
    }
  }
  [...formats, ...links].forEach(link => link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
    event.preventDefault();
    if (link.dataset.kind) lastSlide = link;
    active = link.dataset.format === "sheets" ? link : lastSlide;
    error.hidden = true;
    view.hidden = false;
    show(positions.get(active) || 0);
  }));
  [...controls.querySelectorAll("[data-step]"), ...sides].forEach(button => {
    button.addEventListener("click", () => show(index + Number(button.dataset.step || button.dataset.side)));
  });
  gallery.addEventListener("keydown", event => {
    if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return;
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    show(index + (event.key === "ArrowRight" ? 1 : -1));
  });
  let touch;
  gallery.addEventListener("touchstart", event => {
    touch = event.touches.length === 1 && event.target.closest(".folio-crop") ? event.touches[0] : null;
  }, {passive: true});
  gallery.addEventListener("touchend", event => {
    if (!touch) return;
    const dx = event.changedTouches[0].clientX - touch.clientX;
    const dy = event.changedTouches[0].clientY - touch.clientY;
    if (Math.abs(dx) > 46 && Math.abs(dx) > 2 * Math.abs(dy)) show(index + (dx < 0 ? 1 : -1));
    touch = null;
  }, {passive: true});

  // Move controls into the dialog so keyboard focus and the live caption stay together.
  stage.addEventListener("click", () => {
    if (!dialog.showModal) { location.assign(active.href); return; }
    dialog.append(cut, controls);
    dialog.showModal();
    show(index);
  });
  dialog.addEventListener("click", event => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    // The close event is queued. The user may have moved on or reopened the dialog.
    if (dialog.open) return;
    view.append(controls);
    cut.remove();
    const focused = document.activeElement;
    if (!focused || focused === document.body || dialog.contains(focused))
      (view.hidden ? active : stage).focus({preventScroll: true});
  });
  frames[0].firstChild.addEventListener("error", () => {
    // Keep other collections available even if a single sheet fails to load.
    view.hidden = true;
    error.hidden = false;
    if (dialog.open) dialog.close();
    frames.forEach(frame => frame.firstChild.removeAttribute("src"));
  });
  show(0);
  view.hidden = false;
})();

// Interactive KPI illustration. The code excerpt and plot share the same six monthly rows.
(() => {
  const story = document.querySelector(".kpi-story");
  if (!story) return;
  const cta = story.querySelector("[data-open-kpi]");
  if (location.pathname.startsWith("/a-propos/")) cta.href = "/#kpi";
  const en = document.documentElement.lang === "en";
  const pair = story.querySelector(".kpi-pair");
  const periods = [...pair.querySelectorAll("[data-count]")];
  const outputs = pair.querySelectorAll("dd");
  const code = pair.querySelector("code");
  const chart = pair.querySelector("svg");
  const replay = pair.querySelector("[data-replay]");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const months = en ? ["Jan","Feb","Mar","Apr","May","Jun"] : ["Jan","Fév","Mars","Avr","Mai","Juin"];
  const fmt = new Intl.NumberFormat(en ? "en-GB" : "fr-FR", {style:"percent", maximumFractionDigits:1});
  let count = 6;
  let animation;
  const svg = (tag, attrs, text) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (text) node.textContent = text;
    chart.append(node);
    return node;
  };
  function render(n, animate) {
    clearInterval(animation);
    count = n;
    const sales = [72,86,80,114,108,140].slice(0, n);
    const costs = [50,60,56,74,72,96].slice(0, n);
    const targets = [78,82,88,95,105,112].slice(0, n);
    const sum = values => values.reduce((a,b) => a+b, 0);
    const total = sum(sales);
    const margin = (total - sum(costs)) / total;
    const ratio = total / sum(targets);
    periods.forEach(btn => btn.setAttribute("aria-pressed", String(Number(btn.dataset.count) === n)));
    outputs[0].textContent = total;
    outputs[1].textContent = fmt.format(margin);
    outputs[2].textContent = fmt.format(ratio);
    chart.replaceChildren();
    const x = i => (i+.5)*540/n;
    const y = amount => 155 - amount * .89;
    for (const h of [5,55,105,155]) svg("path",{d:"M0 "+h+"H540",stroke:"#e3e6dd"});
    const title = sales.map((s,i) => months[i]+" "+s+" / "+targets[i]).join(", ");
    svg("title",{},title);
    sales.forEach((s,i) => {
      svg("rect",{x:x(i)-19,y:y(s),width:38,height:s,rx:4,fill:"#167665"});
      svg("text",{x:x(i),y:181,"text-anchor":"middle"},months[i]);
      svg("text",{x:x(i),y:y(Math.max(s,targets[i]))-12,"text-anchor":"middle",class:"kpi-num"},String(s));
    });
    svg("polyline",{points:targets.map((v,i)=>x(i)+","+y(v)).join(" "), fill:"none",stroke:"#c37718","stroke-width":3});
    targets.forEach((v,i) => svg("circle",{cx:x(i),cy:y(v),r:4,fill:"#ffd082",stroke:"#995300"}));
    const lines = [
      "// "+(en ? "Monthly figures" : "Chiffres mensuels"),
      "const sales = ["+sales+"]", "const costs = ["+costs+"]", "const targets = ["+targets+"]", "",
      "const sum = values =>", "  values.reduce((a,b) => a+b, 0)", "",
      "const total = sum(sales)", "const margin =", "  (total - sum(costs)) / total",
      "const ratio = total / sum(targets)", "", "// "+(en ? "Target reached" : "Atteinte de l’objectif")+"  "+fmt.format(ratio),
    ];
    code.replaceChildren();
    pair.classList.toggle("is-writing", animate);
    let line = 0;
    function add() {
      const row = document.createElement("span");
      row.textContent = lines[line] || " ";
      code.append(row);
      if (++line === lines.length) {
        clearInterval(animation);
        pair.classList.remove("is-writing");
      }
    }
    if (animate) animation = setInterval(add, 96);
    else while (line < lines.length) add();
  }
  pair.hidden = false;
  render(6, false);
  const observer = new IntersectionObserver(entries => {
    if (entries.some(e => e.isIntersecting)) {
      observer.disconnect();
      if (!reduce.matches) render(count, true);
    }
  }, {threshold:.3});
  observer.observe(pair);
  replay.addEventListener("click", () => render(count, !reduce.matches));
  periods.forEach(btn => btn.addEventListener("click", () => {
    observer.disconnect();
    render(Number(btn.dataset.count), false);
  }));
})();
