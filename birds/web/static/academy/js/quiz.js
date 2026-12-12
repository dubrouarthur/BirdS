// Bird Academy quizzes: the lesson checks (graded here, answers in the course data, immediate feedback) and the
// course quizzes and final exam (graded by the server: answers never reach the browser, docs/ACADEMY.md § 6).

import { button, fill, h, icon, live, tr } from "./dom.js";
import { guide } from "./guide.js";

/** Pure: local grading of a lesson check. answers[i] is a choice index or null. */
export function grade(questions, answers) {
  const results = questions.map((q, i) => (answers[i] === q.answer ? 1 : 0));
  return { score: results.reduce((a, b) => a + b, 0), total: questions.length, results };
}

/** Lesson checks only. Keep the correct answers in their original slots when retrying mistakes. */
export function retryAnswers(questions, results) {
  const valid = Array.isArray(results) && results.length === questions.length &&
    results.every((r) => r === 0 || r === 1) && results.includes(0);
  return questions.map((q, i) => valid && results[i] === 1 ? q.answer : null);
}

/** Pure: may a set of answers be sent (one per question, each a choice index)? */
export const complete = (questions, answers) =>
  questions.length > 0 && questions.every((q, i) => Number.isInteger(answers[i]) && answers[i] >= 0 && answers[i] < q.choices.length);

/** Pure: a score in percent, rounded down (never 70 % shown for 69.9 %). */
export const percent = (score, total) => (total ? Math.floor((score / total) * 100) : 0);

let uid = 0;

function choiceGroup(q, lang, name, chosen, onPick, { instant = false, locked = false, answer = null } = {}) {
  const legend = h("legend", { class: "ac-q-text", tabindex: "-1", text: tr(q.q, lang) });
  const list = h("div", { class: "ac-choices" });
  q.choices.forEach((c, i) => {
    const id = `${name}-${i}`;
    const state = answer === null ? "" : i === answer ? "is-right" : i === chosen ? "is-wrong" : "";
    const content = [h("span", { class: "ac-choice-mark", "aria-hidden": "true" }), h("span", { class: "ac-choice-text", text: tr(c, lang) })];
    const cls = `ac-choice ${state}`.trim();
    // Arrow keys select a native radio immediately. In an instant check that would
    // lock the first option reached before a keyboard user could read the others.
    if (instant) {
      list.append(button(content, () => onPick(i), { class: cls, disabled: locked }));
      return;
    }
    const input = h("input", { type: "radio", name, id, value: String(i), checked: chosen === i, disabled: locked });
    input.addEventListener("change", () => onPick(i));
    list.append(h("label", { class: cls, for: id }, input, content));
  });
  return h("fieldset", { class: "ac-q" }, legend, list);
}

/** A lesson check: every question at once, feedback as soon as a choice is made, results kept by `onDone`. */
export function lessonCheck(questions, { lang, t, previous = null, onDone }) {
  const root = h("div", { class: "ac-check" });
  const say = live(root);
  const body = h("div", { class: "ac-check-body" });
  root.prepend(body);
  let answers = questions.map(() => null);
  let active = questions.map((_, i) => i);
  function restart(results) {
    answers = retryAnswers(questions, results);
    active = answers.flatMap((answer, i) => answer === null ? [i] : []);
    previous = null;
    draw();
    body.querySelector(".ac-q-text")?.focus();
  }
  function retry(results) {
    const count = results.filter((r) => !r).length;
    return count ? button(t("check.retry", count), () => restart(results), { class: "ac-btn ac-btn-primary" }) : null;
  }
  const draw = () => {
    body.replaceChildren();
    if (previous?.length === questions.length && answers.every((a) => a === null)) {
      const sc = previous.reduce((a, b) => a + b, 0);
      body.append(h("p", { class: "ac-actions" }, h("span", { class: "ac-muted", text: t("check.previous", sc, previous.length) }), retry(previous)));
    }
    active.forEach((i, index) => {
      const q = questions[i];
      const name = `ac-check-${++uid}`;
      const done = answers[i] !== null;
      const box = h("div", { class: "ac-q-wrap" },
        h("p", { class: "ac-q-num", text: t("quiz.qOf", index + 1, active.length) }),
        choiceGroup(q, lang, name, answers[i], (pick) => {
          answers[i] = pick;
          const ok = pick === q.answer;
          say(`${ok ? t("quiz.right") : t("quiz.review")}. ${tr(q.why, lang)}`);
          draw();
          body.querySelectorAll(".ac-q-wrap")[index]?.querySelector(".ac-feedback")?.focus();
          if (answers.every((a) => a !== null)) onDone?.(grade(questions, answers).results);
        }, { instant: true, locked: done, answer: done ? q.answer : null }));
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
      h("p", { class: "ac-actions" }, retry(g.results), button(t("check.again"), () => restart(null), { class: "ac-btn ac-btn-quiet" })));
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

const PREFIX = "bird.academy.attempt:";
const attemptKey = (scope) => PREFIX + (scope ? scope + ":" : "") + "/";

export function clearAttempts(scope = "") {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith(attemptKey(scope))) sessionStorage.removeItem(key);
  } catch { /* storage disabled */ }
}

// Only this tab, only until the server ticket expires. Always submit the original signed ticket for grading.
export function readAttempt(raw, now = Date.now()) {
  try {
    const data = JSON.parse(raw);
    const { quiz, answers, at } = data;
    const qs = quiz.questions;
    if (!Number.isFinite(quiz.expires) || quiz.expires * 1000 <= now || typeof quiz.ticket !== "string" ||
        !Array.isArray(qs) || !Array.isArray(answers) || ![10, 30].includes(qs.length) ||
        answers.length !== qs.length || !Number.isInteger(at) || at < 0 || at >= qs.length ||
        !qs.every((q, i) => q.q && Array.isArray(q.choices) && q.choices.length >= 2 &&
          (answers[i] === null || (Number.isInteger(answers[i]) && answers[i] >= 0 && answers[i] < q.choices.length)))) return null;
    return data;
  } catch { return null; }
}

/** A course quiz or the final exam, graded by the server: one question at a time, then the explanations. */
export function remoteQuiz({ url, lang, t, kind = "course", scope = "", onResult }) {
  const key = attemptKey(scope) + url.slice(1);
  function discard() {
    try { sessionStorage.removeItem(key); } catch { /* unavailable */ }
  }
  const root = h("div", { class: "ac-remote" });
  const say = live(root);
  const body = h("div", { class: "ac-remote-body", "aria-busy": "false" });
  root.prepend(body);
  let quiz = null;
  let answers = [];
  let at = 0;
  const remember = () => {
    try { sessionStorage.setItem(key, JSON.stringify({ quiz, answers, at })); } catch { /* private browsing */ }
  };

  const fail = (code) => {
    const key = code === "offline" ? "err.offline" : code === "rate_limited" ? "err.rate" : code === "bad_ticket" ? "err.ticket"
      : code === "exam_closed" ? "err.closed" : "err.generic";
    const retry = quiz && code !== "bad_ticket" && code !== "exam_closed" && complete(quiz.questions, answers);
    if (!retry) discard();
    fill(body, guide("surprised", t(key), { lang }), h("p", {},
      retry ? button(t("quiz.retrySend"), send, { class: "ac-btn ac-btn-primary" }) : null,
      button(t("quiz.restart"), start, { class: "ac-btn" })));
    say(t(key));
  };

  async function start() {
    body.setAttribute("aria-busy", "true");
    fill(body, h("p", { class: "ac-muted", text: t("quiz.loading") }));
    const { body: data, error } = await call(url, { method: "GET" });
    body.setAttribute("aria-busy", "false");
    if (error || !data) return fail(error || "response");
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
    const count = h("span", { class: "ac-muted" });
    const next = button("", () => {
      if (at < n - 1) at += 1;
      else if (answers.includes(null)) at = answers.indexOf(null);
      else return send();
      question();
    });
    const update = () => {
      remember();
      count.textContent = t("quiz.answered", answers.filter((a) => a !== null).length, n);
      const last = at === n - 1;
      const missing = answers.indexOf(null);
      next.textContent = !last ? t("quiz.next") : missing < 0 || missing === at ? t("quiz.send") : t("quiz.missing", missing + 1);
      next.disabled = last && missing === at;
      next.classList.toggle("ac-btn-primary", last && missing < 0);
    };
    update();
    fill(body,
      h("p", { class: "ac-q-num", text: t("quiz.qOf", at + 1, n) }), bar,
      choiceGroup(q, lang, name, answers[at], (pick) => { answers[at] = pick; update(); }),
      h("div", { class: "ac-quiz-nav" },
        at > 0 ? button(t("quiz.prev"), () => { at -= 1; question(); }, { class: "ac-btn ac-btn-quiet" }) : h("span"),
        count, next));
    body.querySelector(".ac-q-text")?.focus();
  }

  async function send() {
    if (body.getAttribute("aria-busy") === "true" || !complete(quiz.questions, answers)) return;
    body.setAttribute("aria-busy", "true");
    for (const control of body.querySelectorAll("button, input")) control.disabled = true;
    const { body: data, error } = await call(url, { method: "POST", body: JSON.stringify({ ticket: quiz.ticket, answers }) });
    body.setAttribute("aria-busy", "false");
    if (error || !data) return fail(error || "response");
    discard();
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
    fill(body,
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

  let saved;
  try { saved = readAttempt(sessionStorage.getItem(key)); } catch { /* private browsing */ }
  if (saved) {
    body.append(h("p", { class: "ac-actions" },
      button(t("quiz.resume", saved.at + 1, saved.answers.length), () => {
        if (saved.quiz.expires * 1000 <= Date.now()) return fail("bad_ticket");
        ({ quiz, answers, at } = saved);
        question();
      }, { class: "ac-btn ac-btn-primary" }),
      button(t("quiz.restart"), start, { class: "ac-btn ac-btn-quiet" })));
  } else {
    discard();
    body.append(h("p", {}, button(t(kind === "exam" ? "exam.start" : "quiz.start"), start, { class: "ac-btn ac-btn-primary" })));
  }
  return root;
}
