// The guided tour offered by the welcome (« Visite guidée »): three or four coach marks that point at the real
// interface (the message box, the paperclip, the tools, the conversations), one at a time. Optional, left at any
// time (« Passer », Escape), replayed from the welcome (Réglages › Aide › « Revoir la présentation »).
// A modal <dialog> in the top layer: the browser traps the focus and closes it on Escape; a ring drawn over the
// target dims the rest. Nothing here is model output; positions are set through the CSSOM (no inline style: CSP).
import { $, h, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";

export const TOUR_STRINGS = {
  fr: {
    "tour.label": "Visite guidée",
    "tour.count": "Étape {n} sur {total}",
    "tour.next": "Suivant",
    "tour.back": "Précédent",
    "tour.skip": "Passer",
    "tour.done": "Terminer",
    "tour.write": "Écrivez ici",
    "tour.write.p": "Posez une question ou décrivez le travail à faire, avec vos mots. Bird répond dans la conversation.",
    "tour.attach": "Joignez un document",
    "tour.attach.p": "Le trombone ajoute un document ou une image : Bird le résume ou en fait des diapositives.",
    "tour.attach.plus": "Le + ajoute un fichier ou une photo : Bird le résume ou en fait des diapositives.",
    "tour.tools": "Les outils, en un clic",
    "tour.tools.p":
      "Présentation, document, graphique : un clic prépare la demande. Le résultat s'affiche dans la conversation, prêt à l'emploi.",
    "tour.convs": "Vos conversations",
    "tour.convs.p": "Elles se rangent ici : reprenez-en une ou commencez-en une nouvelle à tout moment.",
    "tour.convs.menu": "Ce menu ouvre vos conversations : reprenez-en une ou commencez-en une nouvelle à tout moment.",
  },
  en: {
    "tour.label": "Guided tour",
    "tour.count": "Step {n} of {total}",
    "tour.next": "Next",
    "tour.back": "Back",
    "tour.skip": "Skip",
    "tour.done": "Done",
    "tour.write": "Write here",
    "tour.write.p": "Ask a question or describe the work to do, in your own words. Bird answers in the conversation.",
    "tour.attach": "Attach a document",
    "tour.attach.p": "The paperclip adds a document or an image: Bird summarises it or turns it into slides.",
    "tour.attach.plus": "The + adds a file or a photo: Bird summarises it or turns it into slides.",
    "tour.tools": "Tools, one click away",
    "tour.tools.p":
      "Slides, document, chart: one click prepares the request. The result appears in the conversation, ready to use.",
    "tour.convs": "Your conversations",
    "tour.convs.p": "They are kept here: pick one up again or start a new one at any time.",
    "tour.convs.menu": "This menu opens your conversations: pick one up again or start a new one at any time.",
  },
};
for (const [lang, strings] of Object.entries(TOUR_STRINGS)) Object.assign(STRINGS[lang] || {}, strings);

/** The steps, in order: the first target on screen wins (`[selector, text key]`); a step with none is left out. */
export const TOUR_STEPS = [
  { key: "write", targets: [["#composer", "tour.write.p"]] },
  {
    key: "attach",
    targets: [
      ["#btn-attach", "tour.attach.p"],
      ["#btn-photo", "tour.attach.plus"], // a phone's « + »: file, photo, tools
    ],
  },
  { key: "tools", targets: [["#starters", "tour.tools.p"]] },
  {
    key: "convs",
    targets: [
      ["#conv-list", "tour.convs.p"],
      ["#btn-menu", "tour.convs.menu"],
    ],
  },
];

const onScreen = (el) => {
  if (!el?.getClientRects().length) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth;
};

/** The steps that have something to point at, each with its element and its text. */
export function tourSteps(root = document) {
  const steps = [];
  for (const step of TOUR_STEPS)
    for (const [selector, text] of step.targets) {
      const el = root.querySelector(selector);
      if (!onScreen(el)) continue;
      steps.push({ key: step.key, el, text });
      break;
    }
  return steps;
}

/** Where the card goes: under the target, above it, beside it, or (no room) at the bottom of the screen.
 * Pure: rectangles in, `{ left, top, side }` out, kept inside the viewport with `gap` px around. */
export function placeCard(target, card, view, gap = 12) {
  const clamp = (v, room) => Math.max(gap, Math.min(v, room - gap));
  const midX = clamp(target.left + target.width / 2 - card.width / 2, view.width - card.width);
  const midY = clamp(target.top + target.height / 2 - card.height / 2, view.height - card.height);
  if (target.bottom + gap + card.height + gap <= view.height) return { left: midX, top: target.bottom + gap, side: "below" };
  if (target.top - gap - card.height - gap >= 0) return { left: midX, top: target.top - gap - card.height, side: "above" };
  if (target.right + gap + card.width + gap <= view.width) return { left: target.right + gap, top: midY, side: "right" };
  if (target.left - gap - card.width - gap >= 0) return { left: target.left - gap - card.width, top: midY, side: "left" };
  return { left: midX, top: view.height - card.height - gap, side: "over" };
}

let open = null;

/** Starts the tour on the chat screen. Resolves once it is closed (finished, skipped or Escape). */
export async function startTour({ returnTo } = {}) {
  if (open) return open;
  // a page (Réglages, À propos…) is in front: back to the chat, where the tour's targets are
  if (state.view !== "chat") $("btn-back")?.click();
  for (let i = 0; i < 40 && $("view-chat")?.hidden; i++) await new Promise((done) => setTimeout(done, 25));
  if (open) return open;
  const steps = tourSteps();
  if (!steps.length) return false;
  let at = 0;
  const ring = h("div", { class: "tour-ring", "aria-hidden": "true" });
  const count = h("p", { class: "tour-count" });
  const title = h("h2", { id: "tour-title", class: "tour-title" });
  const text = h("p", { id: "tour-text", class: "tour-text" });
  const skip = h("button", { class: "btn btn-quiet tour-skip", type: "button", "data-act": "skip", text: t("tour.skip") });
  const back = h("button", { class: "btn tour-back", type: "button", "data-act": "back", text: t("tour.back") });
  const next = h("button", { class: "btn btn-primary tour-next", type: "button", "data-act": "next" });
  const card = h(
    "div",
    { class: "tour-card" },
    // read again at each step: the counter, the title and the text change in place
    h("div", { class: "tour-live", "aria-live": "polite", "aria-atomic": "true" }, count, title, text),
    h("div", { class: "tour-actions" }, skip, h("span", { class: "tour-nav" }, back, next)),
  );
  const dialog = h(
    "dialog",
    { id: "tour", class: "tour", "aria-labelledby": "tour-title", "aria-describedby": "tour-text" },
    ring,
    card,
  );
  const px = (el, name, value) => el.style.setProperty(name, `${Math.round(value)}px`);
  const place = () => {
    const r = steps[at].el.getBoundingClientRect();
    const pad = 6;
    const box = {
      left: Math.max(4, r.left - pad),
      top: Math.max(4, r.top - pad),
      right: Math.min(innerWidth - 4, r.right + pad),
      bottom: Math.min(innerHeight - 4, r.bottom + pad),
    };
    box.width = box.right - box.left;
    box.height = box.bottom - box.top;
    px(ring, "left", box.left);
    px(ring, "top", box.top);
    px(ring, "width", box.width);
    px(ring, "height", box.height);
    const c = card.getBoundingClientRect();
    const spot = placeCard(box, { width: c.width, height: c.height }, { width: innerWidth, height: innerHeight });
    px(card, "left", spot.left);
    px(card, "top", spot.top);
    card.dataset.side = spot.side;
  };
  const show = () => {
    const step = steps[at];
    const last = at === steps.length - 1;
    dialog.dataset.step = step.key;
    count.textContent = t("tour.count", { n: at + 1, total: steps.length });
    title.textContent = t(`tour.${step.key}`);
    text.textContent = t(step.text);
    next.textContent = t(last ? "tour.done" : "tour.next");
    back.hidden = at === 0;
    skip.hidden = last; // the last step's one way out is « Terminer »
    step.el.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    place();
  };
  open = new Promise((resolve) => {
    next.onclick = () => {
      if (at === steps.length - 1) return dialog.close("done");
      at += 1;
      show();
    };
    back.onclick = () => {
      at = Math.max(0, at - 1);
      show();
      if (back.hidden) next.focus({ preventScroll: true });
    };
    skip.onclick = () => dialog.close("skip");
    // the arrows move too (a tour is read with one hand on the keyboard); Escape is the dialog's own
    dialog.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" && at < steps.length - 1) next.click();
      else if (e.key === "ArrowLeft" && at > 0) back.click();
    });
    addEventListener("resize", place);
    dialog.addEventListener("close", () => {
      removeEventListener("resize", place);
      dialog.remove();
      open = null;
      // back to the message box (or to the button that started the tour, when it is still there)
      const to = returnTo?.isConnected && returnTo !== document.body ? returnTo : $("composer-input");
      if (to && !window.matchMedia("(pointer: coarse)").matches) to.focus({ preventScroll: true });
      resolve(dialog.returnValue === "done");
    });
    document.body.append(dialog);
    dialog.showModal();
    show();
    next.focus({ preventScroll: true });
  });
  return open;
}
