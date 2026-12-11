// Bird Academy quizzes: the lesson checks (graded here, answers in the course data, immediate feedback) and the
// course quizzes and final exam (graded by the server: answers never reach the browser, docs/ACADEMY.md § 6).

import { button, h, icon, live, tr } from "./dom.js";
import { guide } from "./guide.js";

/** Pure: local grading of a lesson check. answers[i] is a choice index or null. */
export function grade(questions, answers) {
  const results = questions.map((q, i) => (answers[i] === q.answer ? 1 : 0));
  return { score: results.reduce((a, b) => a + b, 0), total: questions.length, results };
}

/** Pure: may a set of answers be sent (one per question, each a choice index)? */
export const complete = (questions, answers) =>
  questions.length > 0 && questions.every((q, i) => Number.isInteger(answers[i]) && answers[i] >= 0 && answers[i] < q.choices.length);

/** Pure: a score in percent, rounded down (never 70 % shown for 69.9 %). */
export const percent = (score, total) => (total ? Math.floor((score / total) * 100) : 0);

let uid = 0;

function choiceGroup(q, lang, name, chosen, onPick, { locked = false, answer = null } = {}) {
  const legend = h("legend", { class: "ac-q-text", text: tr(q.q, lang) });
  const list = h("div", { class: "ac-choices", role: "radiogroup" });
  q.choices.forEach((c, i) => {
    const id = `${name}-${i}`;
    const state = answer === null ? "" : i === answer ? "is-right" : i === chosen ? "is-wrong" : "";
    const input = h("input", { type: "radio", name, id, value: String(i), checked: chosen === i, disabled: locked });
    input.addEventListener("change", () => onPick(i));
    list.append(h("label", { class: `ac-choice ${state}`.trim(), for: id }, input,
      h("span", { class: "ac-choice-mark", "aria-hidden": "true" }), h("span", { class: "ac-choice-text", text: tr(c, lang) })));
  });
  return h("fieldset", { class: "ac-q" }, legend, list);
}

/** A lesson check: every question at once, feedback as soon as a choice is made, results kept by `onDone`. */
export function lessonCheck(questions, { lang, t, previous = null, onDone }) {
  const root = h("div", { class: "ac-check" });
  const say = live(root);
  const body = h("div", { class: "ac-check-body" });
  root.prepend(body);
  const answers = questions.map(() => null);
  const draw = () => {
    body.replaceChildren();
    questions.forEach((q, i) => {
      const name = `ac-check-${++uid}`;
      const done = answers[i] !== null;
      const box = h("div", { class: "ac-q-wrap" },
        h("p", { class: "ac-q-num", text: t("quiz.qOf", i + 1, questions.length) }),
        choiceGroup(q, lang, name, answers[i], (pick) => {
          answers[i] = pick;
          const ok = pick === q.answer;
          say(`${ok ? t("quiz.right") : t("quiz.review")}. ${tr(q.why, lang)}`);
          draw();
          body.querySelectorAll(".ac-q-wrap")[i]?.querySelector(".ac-feedback")?.focus();
          if (answers.every((a) => a !== null)) onDone?.(grade(questions, answers).results);
        }, { locked: done, answer: done ? q.answer : null }));
      if (done) {
        const ok = answers[i] === q.answer;
        box.append(h("div", { class: `ac-feedback ${ok ? "is-right" : "is-wrong"}`, tabindex: "-1" },
          icon(ok ? "check" : "cross"), h("strong", { text: ok ? t("quiz.right") : t("quiz.review") }), " ",
          h("span", { text: tr(q.why, lang) })));
      }
      body.append(box);
    });
    if (answers.every((a) => a !== null)) {
      const g = grade(questions, answers);
      body.append(guide(g.score === g.total ? "happy" : g.score >= g.total / 2 ? "neutral" : "surprised",
        t(g.score === g.total ? "check.perfect" : "check.done", g.score, g.total), { lang }),
      h("p", {}, button(t("check.again"), () => { answers.fill(null); draw(); }, { class: "ac-btn ac-btn-quiet" })));
    } else if (previous && previous.length === questions.length) {
      const sc = previous.reduce((a, b) => a + b, 0);
      body.append(h("p", { class: "ac-muted", text: t("check.previous", sc, previous.length) }));
    }
  };
  draw();
  return root;
}

async function call(url, init) {
  let r;
  try {
    r = await fetch(url, { credentials: "same-origin", headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    return { error: "offline" };
  }
  let body = null;
  try {
    body = await r.json();
  } catch {
    /* no JSON */
  }
  if (!r.ok) return { error: (body && body.detail && body.detail.code) || `http_${r.status}`, status: r.status, body };
  return { body };
}

/** A course quiz or the final exam, graded by the server: one question at a time, then the explanations. */
export function remoteQuiz({ url, lang, t, kind = "course", onResult }) {
  const root = h("div", { class: "ac-remote" });
  const say = live(root);
  const body = h("div", { class: "ac-remote-body", "aria-busy": "false" });
  root.prepend(body);
  let quiz = null;
  let answers = [];
  let at = 0;

  const fail = (code) => {
    const key = code === "offline" ? "err.offline" : code === "rate_limited" ? "err.rate" : code === "bad_ticket" ? "err.ticket"
      : code === "exam_closed" ? "err.closed" : "err.generic";
    body.replaceChildren(guide("surprised", t(key), { lang }), h("p", {}, button(t("quiz.restart"), start, { class: "ac-btn" })));
    say(t(key));
  };

  async function start() {
    body.setAttribute("aria-busy", "true");
    body.replaceChildren(h("p", { class: "ac-muted", text: t("quiz.loading") }));
    const { body: data, error } = await call(url, { method: "GET" });
    body.setAttribute("aria-busy", "false");
    if (error) return fail(error);
    quiz = data;
    answers = quiz.questions.map(() => null);
    at = 0;
    question();
  }

  function question() {
    const q = quiz.questions[at];
    const n = quiz.questions.length;
    const name = `ac-remote-${++uid}`;
    const bar = h("div", { class: "ac-bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(n), "aria-valuenow": String(at + 1), "aria-label": t("quiz.qOf", at + 1, n) },
      h("span", { style: { width: `${((at + 1) / n) * 100}%` } }));
    const answered = answers.filter((a) => a !== null).length;
    const next = at < n - 1
      ? button(t("quiz.next"), () => { at += 1; question(); }, { class: "ac-btn" })
      : button(t("quiz.send"), send, { class: "ac-btn ac-btn-primary", disabled: answered < n });
    body.replaceChildren(
      h("p", { class: "ac-q-num", text: t("quiz.qOf", at + 1, n) }), bar,
      choiceGroup(q, lang, name, answers[at], (pick) => { answers[at] = pick; question(); body.querySelector(`#${name}-${pick}`)?.focus(); }),
      h("div", { class: "ac-quiz-nav" },
        at > 0 ? button(t("quiz.prev"), () => { at -= 1; question(); }, { class: "ac-btn ac-btn-quiet" }) : h("span"),
        h("span", { class: "ac-muted", text: t("quiz.answered", answered, n) }), next));
    body.querySelector(".ac-q-text")?.setAttribute("tabindex", "-1");
    body.querySelector(".ac-q-text")?.focus({ preventScroll: true });
  }

  async function send() {
    body.setAttribute("aria-busy", "true");
    const { body: data, error } = await call(url, { method: "POST", body: JSON.stringify({ ticket: quiz.ticket, answers }) });
    body.setAttribute("aria-busy", "false");
    if (error) return fail(error);
    results(data);
    onResult?.(data);
  }

  function results(res) {
    const pct = percent(res.score, res.total);
    const msg = res.passed ? t(kind === "exam" ? "exam.passed" : "quiz.passed", res.score, res.total, pct)
      : t(kind === "exam" ? "exam.failed" : "quiz.failed", res.score, res.total, pct);
    const list = h("ol", { class: "ac-explain" });
    res.explanations.forEach((e, i) => {
      const q = quiz.questions[i];
      list.append(h("li", { class: e.ok ? "is-right" : "is-wrong" },
        h("p", { class: "ac-explain-q" }, icon(e.ok ? "check" : "cross"), h("strong", { text: e.ok ? t("quiz.right") : t("quiz.review") }), " ", tr(q.q, lang)),
        !e.ok ? h("p", { class: "ac-muted", text: `${t("quiz.yours")} ${e.chosen === null ? "—" : tr(q.choices[e.chosen], lang)}` }) : null,
        h("p", {}, h("span", { class: "ac-muted", text: `${t("quiz.answer")} ` }), tr(q.choices[e.answer], lang)),
        h("p", { class: "ac-why", text: tr(e.why, lang) })));
    });
    body.replaceChildren(
      h("div", { class: `ac-score ${res.passed ? "is-pass" : "is-fail"}`, tabindex: "-1" },
        h("p", { class: "ac-score-num" }, h("span", { text: `${res.score}` }), h("small", { text: ` / ${res.total}` })),
        h("p", { class: "ac-score-pct", text: `${pct} %` })),
      guide(res.passed ? "happy" : "surprised", msg, { lang }),
      res.note === "already_graded" ? h("p", { class: "ac-muted", text: t("quiz.already") }) : null,
      h("details", { class: "ac-details", open: !res.passed }, h("summary", { text: t("quiz.explanations") }), list),
      h("p", {}, button(t("quiz.restart"), start, { class: "ac-btn ac-btn-quiet" })));
    body.querySelector(".ac-score")?.focus();
    say(msg);
  }

  body.append(h("p", {}, button(t(kind === "exam" ? "exam.start" : "quiz.start"), start, { class: "ac-btn ac-btn-primary" })));
  return root;
}
