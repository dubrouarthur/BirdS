// Bird Academy quizzes (static/academy/js/quiz.js): the lesson checks are graded here, the course quizzes and the
// exam by the server; the pure scoring and the « may it be sent » rule.
import assert from "node:assert/strict";
import { test } from "node:test";

import { complete, grade, percent } from "../../birds/web/static/academy/js/quiz.js";

const Q = [
  { q: "a", choices: ["x", "y", "z"], answer: 1 },
  { q: "b", choices: ["x", "y"], answer: 0 },
  { q: "c", choices: ["x", "y", "z", "w"], answer: 3 },
];

test("grading a lesson check", () => {
  assert.deepEqual(grade(Q, [1, 0, 3]), { score: 3, total: 3, results: [1, 1, 1] });
  assert.deepEqual(grade(Q, [0, null, 3]), { score: 1, total: 3, results: [0, 0, 1] });
  assert.equal(grade(Q, ["1", 0, 3]).score, 2); // a string is not the index
});

test("a quiz is sent only with one valid answer per question", () => {
  assert.equal(complete(Q, [1, 0, 3]), true);
  assert.equal(complete(Q, [1, 0]), false);
  assert.equal(complete(Q, [1, 0, 4]), false);
  assert.equal(complete(Q, [1, -1, 0]), false);
  assert.equal(complete(Q, [1, 0.5, 0]), false);
  assert.equal(complete([], []), false);
});

test("percentages are rounded down: the pass marks are never shown early", () => {
  assert.equal(percent(7, 10), 70);
  assert.equal(percent(24, 30), 80);
  assert.equal(percent(23, 30), 76);
  assert.equal(percent(2, 3), 66);
  assert.equal(percent(0, 0), 0);
});
