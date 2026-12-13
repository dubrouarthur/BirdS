// Bird Academy quizzes: the lesson checks (graded here, answers in the course data, immediate feedback) and the
// course quizzes (graded by the server: answers never reach the browser, docs/ACADEMY.md § 6).

import { button, fill, h, icon, live, tr } from "./dom.js";
import { guide } from "./guide.js";
import { peek, TOKEN } from "./progress.js";
import { request, submissionId } from "./sync.js";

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

// A partial or unrelated response must not erase a complete attempt. The server checks the signature.
export function matchesGrade(data, quiz, answers, course) {
  const qs = quiz.questions, n = qs.length, items = data?.explanations;
  if (data?.total !== n || !Array.isArray(items) || items.length !== n ||
      !items.every((e, i) => e?.id === qs[i].id && e.chosen === answers[i] && e.why &&
        Number.isInteger(e.answer) && qs[i].choices[e.answer] && e.ok === (e.answer === e.chosen)) ||
      data.score !== items.filter(e => e.ok).length || data.passed !== (data.score / n >= quiz.pass)) return false;
  if (!data.passed) return !data.receipt;
  const r = peek(data.receipt);
  return typeof data.receipt === "string" && TOKEN.test(data.receipt) &&
    r?.k === "course" && r.c === course && r.n === n && r.s === data.score;
}

const PREFIX = "bird.academy.attempt:";
const attemptKey = (scope) => PREFIX + (scope ? scope + ":" : "") + "/";

export function clearAttempts(scope = "") {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith(attemptKey(scope))) sessionStorage.removeItem(key);
  } catch { /* storage disabled */ }
}

const usable = (quiz, now) => Number.isFinite(quiz?.expires) && quiz.expires * 1000 > now &&
  typeof quiz.ticket === "string" && !!quiz.ticket && Array.isArray(quiz.questions) &&
  [10, 30].includes(quiz.questions.length) &&
  quiz.questions.every(q => q?.q && Array.isArray(q.choices) && q.choices.length >= 2);

// Only this tab, only until the server ticket expires. Always submit the original signed ticket for grading.
export function readAttempt(raw, now = Date.now()) {
  try {
    const data = JSON.parse(raw);
    const { quiz, answers, at, submission } = data;
    if (!usable(quiz, now) || !Array.isArray(answers)) return null;
    const qs = quiz.questions;
    if (answers.length !== qs.length || !Number.isInteger(at) || at < 0 || at >= qs.length ||
        !answers.every((a, i) => a === null || (Number.isInteger(a) && a >= 0 && a < qs[i].choices.length))) return null;
    if (submission !== undefined && (typeof submission !== "string" || !/^[a-f0-9]{32}$/.test(submission) || !complete(qs, answers))) return null;
    return data;
  } catch { return null; }
}

/** A course quiz, graded by the server: one question at a time, then the explanations. */
export function remoteQuiz({ url, lang, t, scope = "", onResult }) {
  const key = attemptKey(scope) + url.slice(1);
  function discard() {
    try { sessionStorage.removeItem(key); } catch { /* unavailable */ }
  }
  const root = h("div", { class: "ac-remote" });
  const say = live(root);
  const body = h("div", { class: "ac-remote-body", "aria-busy": "false" });
  root.prepend(body);
  let quiz = null, submission;
  let answers = [];
  let at = 0;
  const remember = () => {
    try { sessionStorage.setItem(key, JSON.stringify({ quiz, answers, at, submission })); } catch { /* private browsing */ }
  };

  const fail = (code) => {
    const closed = code === "bad_ticket" || code === "already_graded";
    const retry = submission && !closed;
    const key = code === "rate_limited" ? "err.rate" : code === "bad_ticket" ? "err.ticket"
      : code === "already_graded" ? "quiz.already" : code === "account_changed" ? "quiz.account"
      : code === "quiz_changed" ? "quiz.changed"
      : retry ? "quiz.pending" : code === "offline" ? "err.offline" : "err.generic";
    if (closed) { submission = undefined; discard(); }
    fill(body, guide("surprised", t(key), { lang }), h("p", { class: "ac-actions" },
      retry ? button(t("quiz.retrySend"), send, { class: "ac-btn ac-btn-primary" }) : null,
      button(t("quiz.restart"), start, { class: "ac-btn ac-btn-quiet" })));
    say(t(key));
    body.querySelector("button").focus();
    // Focusing the retry button alone can leave the reason behind the sticky course header.
    body.scrollIntoView({ block: "nearest" });
  };

  async function start() {
    body.setAttribute("aria-busy", "true");
    fill(body, h("p", { class: "ac-muted", text: t("quiz.loading") }));
    const { body: data, status } = await request(url);
    if (!root.isConnected) return;
    body.setAttribute("aria-busy", "false");
    if (status !== 200 || !usable(data, Date.now()) || !Number.isFinite(data.pass) ||
        data.pass <= 0 || data.pass > 1 || !data.questions.every(q => q.id))
      return fail(status ? data?.detail?.code : "offline");
    submission = undefined;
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
    const last = at === n - 1;
    const finish = () => {
      if (!answers.includes(null)) return send();
      at = answers.indexOf(null);
      question();
    };
    const next = button(t("quiz.next"), last ? finish : () => { at += 1; question(); });
    // Once the last question is answered, preserve free review and offer a direct
    // route to the next gap or submission, including after reloading the quiz.
    const shortcut = h("div", { class: "ac-quiz-shortcut" });
    const update = () => {
      remember();
      count.textContent = t("quiz.answered", answers.filter((a) => a !== null).length, n);
      const missing = answers.indexOf(null);
      const label = missing < 0 || missing === at ? t("quiz.send") : t("quiz.missing", missing + 1);
      if (last) {
        next.textContent = label;
        next.disabled = missing === at;
        next.classList.toggle("ac-btn-primary", missing < 0);
      } else if (answers[n - 1] !== null && answers[at] !== null) {
        fill(shortcut, button(label, finish, { class: "ac-btn ac-btn-primary" }));
      }
    };
    update();
    fill(body,
      h("p", { class: "ac-q-num", text: t("quiz.qOf", at + 1, n) }), bar,
      choiceGroup(q, lang, name, answers[at], (pick) => { answers[at] = pick; update(); }),
      h("div", { class: "ac-quiz-nav" },
        at > 0 ? button(t("quiz.prev"), () => { at -= 1; question(); }, { class: "ac-btn ac-btn-quiet" }) : h("span"),
        count, next), shortcut);
    body.querySelector(".ac-q-text")?.focus();
  }

  async function send() {
    if (body.getAttribute("aria-busy") === "true" || !complete(quiz.questions, answers)) return;
    submission ??= submissionId();
    remember();
    body.setAttribute("aria-busy", "true");
    for (const control of body.querySelectorAll("button, input")) control.disabled = true;
    const { body: data, status } = await request(url, "POST", { ticket: quiz.ticket, answers, submission_id: submission });
    if (!root.isConnected) return;
    body.setAttribute("aria-busy", "false");
    if (status !== 200) return fail(status ? data?.detail?.code : "offline");
    if (data?.note === "already_graded") return fail(data.note);
    if (!matchesGrade(data, quiz, answers, url.split("/").pop())) return fail("response");
    results(data);
    submission = undefined;
    discard();
  }

  function results(res) {
    const pct = percent(res.score, res.total);
    const msg = t(res.passed ? "quiz.passed" : "quiz.failed", res.score, res.total, pct);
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
      onResult?.(res),
      h("details", { class: "ac-details", open: !res.passed }, h("summary", { text: t("quiz.explanations") }), list),
      h("p", {}, button(t("quiz.restart"), start, { class: "ac-btn ac-btn-quiet" })));
    body.querySelector(".ac-score")?.focus();
    say(msg);
  }

  let saved;
  try { saved = readAttempt(sessionStorage.getItem(key)); } catch { /* private browsing */ }
  if (saved?.submission) {
    ({ quiz, answers, at, submission } = saved);
    fail("pending");
  } else if (saved) {
    body.append(h("p", { class: "ac-actions" },
      button(t("quiz.resume", saved.at + 1, saved.answers.length), () => {
        if (saved.quiz.expires * 1000 <= Date.now()) return fail("bad_ticket");
        ({ quiz, answers, at } = saved);
        question();
      }, { class: "ac-btn ac-btn-primary" }),
      button(t("quiz.restart"), start, { class: "ac-btn ac-btn-quiet" })));
  } else {
    discard();
    body.append(h("p", {}, button(t("quiz.start"), start, { class: "ac-btn ac-btn-primary" })));
  }
  return root;
}
