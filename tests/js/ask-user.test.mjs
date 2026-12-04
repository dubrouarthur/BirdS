// « Question de Bird » (ask-user.js, birds/harness/clarify.py): the model asked ONE question; the card shows it with
// its options as large buttons, a field for any other answer and « Passer, fais au mieux ». A tap sends the answer as
// the next message (« bird:ask »), once; the options are the answer, never next-step chips (widgetAsks gives none).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const doc = install();
const sent = [];
globalThis.CustomEvent = class {
  constructor(type, init) {
    this.type = type;
    this.detail = init?.detail;
    this.cancelable = Boolean(init?.cancelable);
  }
};
// app.js cancels « bird:ask » when it cannot send (a confirmation pending): ``refuse`` plays that
let refuse = false;
doc.dispatchEvent = (ev) => {
  if (refuse) return !ev.cancelable;
  sent.push(ev);
  return true;
};

const { ASK_USER_STRINGS, askUserText, renderAskUser } = await import("../../birds/web/static/ask-user.js");
const { state } = await import("../../birds/web/static/core.js");

const CARD = {
  type: "ask_user",
  v: 1,
  question: "Sur quelle directive voulez-vous le document ?",
  options: ["NIS2 (cybersécurité)", "CSRD (durabilité)", "Directive Machines"],
  missing: "subject",
  skip: "Fais au mieux sans plus de précisions.",
  lang: "fr",
  ask: "fais un document sur la directive",
};
const buttons = (el) => el.querySelectorAll("button");

test("French first, English parity: the same keys, no empty string", () => {
  const { fr, en } = ASK_USER_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) assert.ok(fr[k] && en[k], k);
});

test("the card: a labelled group, the question, one button per option, a labelled field and « Passer »", () => {
  const el = renderAskUser(CARD, {});
  assert.equal(el.getAttribute("data-widget"), "ask_user");
  assert.equal(el.getAttribute("role"), "group");
  const q = el.querySelector(".asku-q");
  assert.equal(el.getAttribute("aria-labelledby"), q.getAttribute("id"));
  assert.equal(q.textContent, CARD.question);
  const opts = el.querySelectorAll(".asku-opt");
  assert.deepEqual(opts.map((b) => b.textContent), CARD.options);
  assert.ok(opts.every((b) => b.getAttribute("type") === "button" && b.getAttribute("aria-pressed") === "false"));
  const input = el.querySelector("input");
  const label = el.querySelector("label");
  assert.ok(input && label && label.getAttribute("for") === input.getAttribute("id"));
  assert.match(el.textContent, /Passer, fais au mieux/);
  assert.ok(q.classList.contains("sr-only")); // the answer's text above shows it: read, never shown twice
  assert.match(el.textContent, /Répondez en un clic/);
  const en = renderAskUser({ ...CARD, lang: "en", question: "Which one?", skip: "Go ahead with your best guess." }, {});
  assert.match(en.textContent, /Answer in one tap/);
  assert.match(en.textContent, /Skip, use your best guess/);
});

test("a tap sends the option once, then the card shows the choice and sends nothing more", () => {
  sent.length = 0;
  const el = renderAskUser(CARD, {});
  const opts = el.querySelectorAll(".asku-opt");
  opts[1].click();
  assert.deepEqual(sent.map((e) => [e.type, e.detail]), [["bird:ask", "CSRD (durabilité)"]]);
  assert.equal(opts[1].getAttribute("aria-pressed"), "true");
  assert.ok(buttons(el).every((b) => b.disabled));
  assert.match(el.querySelector(".asku-status").textContent, /Réponse envoyée : CSRD/);
  opts[0].click();
  assert.equal(sent.length, 1);
});

test("« Passer, fais au mieux » sends the fixed sentence; the field sends the person's own words", () => {
  sent.length = 0;
  renderAskUser(CARD, {}).querySelector(".asku-skip").click();
  assert.equal(sent.at(-1).detail, "Fais au mieux sans plus de précisions.");
  const el = renderAskUser(CARD, {});
  el.querySelector("input").value = "  la directive  sur les machines ";
  el.querySelector("form").dispatch("submit");
  assert.equal(sent.at(-1).detail, "la directive sur les machines");
});

test("while Bird still answers, nothing is sent and the card says so", () => {
  sent.length = 0;
  state.busy = true;
  const el = renderAskUser(CARD, {});
  el.querySelectorAll(".asku-opt")[0].click();
  state.busy = false;
  assert.equal(sent.length, 0);
  assert.match(el.querySelector(".asku-status").textContent, /Bird répond encore/);
});

test("an answered question (a later turn) is shown answered, never sendable again", () => {
  const turn = { role: "assistant" };
  state.conv = { turns: [{ role: "user", content: "fais un document sur la directive" }, turn,
                         { role: "user", content: "NIS2 (cybersécurité)" }] }; // prettier-ignore
  const el = renderAskUser(CARD, turn);
  assert.equal(el.querySelectorAll(".asku-opt")[0].getAttribute("aria-pressed"), "true");
  assert.ok(buttons(el).every((b) => b.disabled));
  state.conv = { turns: [] };
});

test("a later message that is not one of the card's answers closes it without echoing it as the answer", () => {
  const turn = { role: "assistant" };
  state.conv = { turns: [{ role: "user", content: "fais un document sur la directive" }, turn,
                         { role: "user", content: "merci" }] }; // prettier-ignore
  const el = renderAskUser(CARD, turn);
  assert.ok(buttons(el).every((b) => b.disabled));
  assert.ok(el.querySelectorAll(".asku-opt").every((b) => b.getAttribute("aria-pressed") === "false"));
  assert.equal(el.querySelector(".asku-status").textContent, "");
  state.conv = { turns: [] };
});

test("when the app cannot send (a confirmation pending), the card stays open and says nothing was sent", () => {
  sent.length = 0;
  refuse = true;
  const el = renderAskUser(CARD, {});
  el.querySelectorAll(".asku-opt")[0].click();
  refuse = false;
  assert.equal(sent.length, 0);
  assert.ok(!el.classList.contains("is-answered"));
  assert.ok(buttons(el).every((b) => !b.disabled));
  assert.doesNotMatch(el.querySelector(".asku-status").textContent, /Réponse envoyée/);
  el.querySelectorAll(".asku-opt")[0].click();
  assert.equal(sent.length, 1);
});

test("a card without a question or two options is not drawn; the text export lists the options", () => {
  assert.equal(renderAskUser({ ...CARD, options: ["seule"] }, {}), null);
  assert.equal(renderAskUser({ ...CARD, question: 3 }, {}), null);
  assert.equal(askUserText(CARD), "Question de Bird : Sur quelle directive voulez-vous le document ?\n– NIS2 " +
    "(cybersécurité)\n– CSRD (durabilité)\n– Directive Machines"); // prettier-ignore
});
