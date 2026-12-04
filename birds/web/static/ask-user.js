// « Question de Bird » (birds/harness/clarify.py): a request that misses the one thing Bird needs (« fais un document
// sur la directive »: which one?) gets one short question instead of a guess. The MODEL decides to ask (the router's
// « ask »); the harness checks it and builds this card from that checked shape only. The options ARE the answer, not
// next steps: they live in the card and widgetAsks() gives none, so the one chip row under answers stays the place for
// next steps. A tap sends the option as the next message (« bird:ask », app.js), « Passer, fais au mieux » sends the
// fixed sentence the server reads as « go ahead »; a field takes any other answer. Built with h() only (text nodes).
import { h, icon, state } from "./core.js";

export const ASK_USER_STRINGS = {
  fr: {
    kicker: "Question de Bird",
    pick: "Répondez en un clic",
    other: "Autre réponse",
    placeholder: "Votre réponse…",
    send: "Envoyer",
    skip: "Passer, fais au mieux",
    sent: "Réponse envoyée : {a}",
    busy: "Bird répond encore : la réponse partira quand il aura fini.",
  },
  en: {
    kicker: "Question from Bird",
    pick: "Answer in one tap",
    other: "Other answer",
    placeholder: "Your answer…",
    send: "Send",
    skip: "Skip, use your best guess",
    sent: "Answer sent: {a}",
    busy: "Bird is still answering: send this once it is done.",
  },
};
const SKIP = { fr: "Fais au mieux sans plus de précisions.", en: "Go ahead with your best guess." };

const langOf = (w) => (w?.lang === "en" || (!w?.lang && state.prefs?.lang === "en") ? "en" : "fr");

/** The reply sent after this card, when the conversation already holds one (a reload, an older turn). */
export function answeredWith(turn) {
  const turns = state.conv?.turns || [];
  const i = turns.indexOf(turn);
  if (i < 0) return "";
  const next = turns.slice(i + 1).find((x) => x?.role === "user");
  return next ? String(next.content || "").trim() : "";
}

/** The card's text for a copy or an export: the question and its options. */
export function askUserText(w) {
  if (!w?.question) return "";
  const L = ASK_USER_STRINGS[langOf(w)];
  return [`${L.kicker} : ${w.question}`, ...(w.options || []).map((o) => `– ${o}`)].join("\n");
}

export function renderAskUser(w, turn) {
  if (!w || typeof w.question !== "string" || !Array.isArray(w.options) || w.options.length < 2) return null;
  const lg = langOf(w);
  const L = ASK_USER_STRINGS[lg];
  const id = `asku-${Math.random().toString(36).slice(2, 8)}`;
  const status = h("p", { class: "asku-status", role: "status", "aria-live": "polite" });
  const controls = [];
  const card = h("section", {
    class: "asku",
    role: "group",
    "aria-labelledby": `${id}-q`,
    "data-widget": "ask_user",
  });
  // once answered (here, or a later turn in the conversation): the choice stays visible, nothing sends twice
  const settle = (answer) => {
    card.classList.add("is-answered");
    for (const c of controls) {
      c.disabled = true;
      const said = c.getAttribute("data-answer");
      if (said !== null && c.classList.contains("asku-opt")) c.setAttribute("aria-pressed", String(said === answer));
    }
    status.textContent = answer ? L.sent.replace("{a}", answer.length > 80 ? `${answer.slice(0, 79)}…` : answer) : "";
  };
  const send = (text) => {
    const q = String(text || "").replace(/\s+/g, " ").trim().slice(0, 300);
    if (!q || card.classList.contains("is-answered")) return;
    if (state.busy) {
      status.textContent = L.busy;
      return;
    }
    // app.js cancels the event when it cannot send now (a confirmation pending): the card stays open and nothing
    // is shown as sent that was not
    const sent = document.dispatchEvent(new CustomEvent("bird:ask", { detail: q, cancelable: true }));
    if (sent) settle(q);
    else status.textContent = L.busy;
  };
  const options = w.options.slice(0, 4).map((o) => {
    const b = h(
      "button",
      { type: "button", class: "asku-opt", "aria-pressed": "false", onclick: () => send(o) },
      h("span", { text: String(o) }),
    );
    b.setAttribute("data-answer", String(o));
    controls.push(b);
    return h("li", {}, b);
  });
  // arrow keys move between the options (one list, Tab enters and leaves it)
  const list = h("ul", {
    class: "asku-opts",
    "aria-label": w.question,
    onkeydown: (e) => {
      if (!["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp"].includes(e.key)) return;
      const btns = controls.filter((c) => c.classList.contains("asku-opt"));
      const at = btns.indexOf(document.activeElement);
      if (at < 0) return;
      e.preventDefault();
      const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1;
      btns[(at + step + btns.length) % btns.length].focus();
    },
  }, options); // prettier-ignore
  const input = h("input", {
    id: `${id}-in`,
    type: "text",
    name: "answer",
    autocomplete: "off",
    maxlength: "200",
    placeholder: L.placeholder,
  });
  const go = h("button", { class: "btn btn-outline", type: "submit", text: L.send });
  controls.push(input, go);
  const form = h(
    "form",
    {
      class: "asku-form",
      onsubmit: (e) => {
        e.preventDefault();
        if (!input.value.trim()) return input.focus();
        send(input.value);
      },
    },
    h("label", { class: "sr-only", for: `${id}-in`, text: L.other }),
    h("div", { class: "input-row" }, input, go),
  );
  const skipText = String(w.skip || SKIP[lg]);
  const skip = h("button", { type: "button", class: "asku-skip", onclick: () => send(skipText) }, L.skip);
  skip.setAttribute("data-answer", skipText);
  controls.push(skip);
  card.append(
    // the question is the answer's own text just above: read to screen readers here, never shown twice
    h("p", { class: "asku-q sr-only", id: `${id}-q`, text: w.question }),
    h("p", { class: "asku-kicker", "aria-hidden": "true" }, icon("chat"), h("span", { text: L.pick })),
    list,
    form,
    skip,
    status,
  );
  // a later message closes the card; it is echoed as « the answer » only when it is one of the card's own answers
  // (an option, « Passer »): a free reply may be a new request, read as such by the server (clarify.merge)
  const before = answeredWith(turn);
  if (before) settle([...w.options.slice(0, 4).map(String), skipText].includes(before) ? before : "");
  return card;
}

export const ASK_USER_RENDER = { ask_user: renderAskUser };
