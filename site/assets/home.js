// The three local contact sheets are also ordinary links when scripts are disabled.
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
  };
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
  function show(next) {
    const titles = slides[active.dataset.kind];
    const loop = n => (n + titles.length) % titles.length;
    const direction = Math.sign(next - index);
    index = loop(next);
    for (const link of links) {
      if (link === active) link.setAttribute("aria-current", "true");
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
    stage.setAttribute("aria-label", (en ? "Enlarge slide in French, " : "Agrandir la diapositive, ") + label);
    if (dialog.open) draw(cut, index);
    const frame = dialog.open ? cut : frames[0];
    if (motion.matches && direction && frame.animate) {
      frame.getAnimations().forEach(animation => animation.cancel());
      frame.animate([{transform:"translateX(" + (direction * 3) + "%)", opacity:.7}, {transform:"none", opacity:1}],
        {duration:220, easing:"ease-out"});
    }
  }
  links.forEach(link => link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
    event.preventDefault();
    active = link;
    show(0);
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
    view.append(controls);
    cut.remove();
    stage.focus({preventScroll: true});
  });
  frames[0].firstChild.addEventListener("error", () => {
    view.hidden = true;
    // Keep the original links usable if a static deployment omitted an asset.
    links.forEach(link => link.replaceWith(link.cloneNode(true)));
    if (dialog.open) dialog.close();
  });
  show(0);
  view.hidden = false;
})();
