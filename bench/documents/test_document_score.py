"""Offline unit tests with invented values, never leaderboard evidence."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import document_score as ds


MANIFEST = {"text": ["a"], "sheets": ["b", "c"]}


def trials():
    for name, wins, cost in (("X", (3, 3, 0), 2), ("Y", (1, 1, 1), 1)):
        for (family, task), passes in zip([("text", "a"), ("sheets", "b"), ("sheets", "c")], wins):
            for attempt in (1, 2, 3):
                yield dict(candidate=name, setup="frozen", family=family, task=task,
                           attempt=attempt, outcome="pass" if attempt <= passes else "fail",
                           cost_usd=cost, agent_s=4.5, model_s=3, calls=2,
                           input_tokens=12, output_tokens=7)


class DocumentScoreTests(unittest.TestCase):
    def setUp(self):
        self.rows = list(trials())

    def test_equal_families_unequal_sizes(self):
        report = ds.score(self.rows, MANIFEST)
        self.assertTrue(report["eligible"])
        x, y = report["candidates"].values()
        self.assertEqual((x["macro"], x["pass^3"], x["pass@3"]), (.75, .75, .75))
        self.assertEqual((y["macro"], y["pass^3"], y["pass@3"]), (1 / 3, 0, 1))
        self.assertEqual((x["cost_usd"], x["cost_per_trial"], x["cost_per_solve"]), (18, 2, 3))
        self.assertEqual((x["performance"], x["economy"], x["overall"]), (100, 50, 85))
        self.assertAlmostEqual(y["overall"], 70 * 4 / 9 + 30)
        self.assertEqual(x["calls_per_trial"], 2)
        self.assertEqual(x["tokens_per_trial"], 19)
        self.assertEqual((x["agent_s_per_trial"], x["model_s_per_trial"]), (4.5, 3))
        self.assertEqual(x["macro_ci95"], [.5, 1])
        self.assertEqual(report, ds.score(reversed(self.rows), {"sheets": ["c", "b"], "text": ["a"]}))

    def test_weight_changes_winner(self):
        cheap = ds.score(self.rows, MANIFEST, 0)
        self.assertEqual([x["overall"] for x in cheap["candidates"].values()], [50, 100])
        best = ds.score(self.rows, MANIFEST, 100)
        self.assertEqual(best["candidates"]["X"]["overall"], 100)
        for w in (-10, 5, 110, True, 70.0):
            with self.assertRaises(ValueError):
                ds.score(self.rows, MANIFEST, w)

    def test_paired_resampling_zero_delta_for_identical_profiles(self):
        rows = self.rows[:9] + [dict(row, candidate="Z") for row in self.rows[:9]]
        report = ds.score(rows, MANIFEST)
        pair, = report["comparisons"]
        self.assertEqual(pair["macro_delta_ci95"], [0, 0])
        self.assertEqual(pair["overall_delta_ci95"], [0, 0])
        self.assertTrue(pair["overall_includes_zero"])
        self.assertEqual(report["candidates"]["X"]["overall_ci95"], [100, 100])

    def test_no_pass_is_no_solve_cost(self):
        result = ds.score([dict(r, outcome="fail") for r in self.rows], MANIFEST)
        self.assertIsNone(result["candidates"]["X"]["cost_per_solve"])
        self.assertEqual(result["candidates"]["X"]["performance"], 0)

    def test_null_telemetry_never_imputed(self):
        self.rows[0].update(calls=None, agent_s=None, output_tokens=None)
        result = ds.score(self.rows, MANIFEST)
        self.assertTrue(result["eligible"])
        for field in ("calls", "tokens", "agent_s", "output_tokens"):
            self.assertIsNone(result["candidates"]["X"][field + "_per_trial"])

    def test_incomplete_or_unpriced_block_every_index_even_at_weight_100(self):
        for reason, changes in (("infra", {"outcome": "infra"}), ("cancelled", {"outcome": "cancelled"}),
                                ("unpriced", {"cost_usd": None}), ("zero_cost", {"cost_usd": 0})):
            with self.subTest(reason=reason):
                rows = [dict(self.rows[0], **changes), *self.rows[1:]]
                result = ds.score(rows, MANIFEST, 100)
                self.assertEqual(result["reasons"], [reason])
                self.assertEqual(result["comparisons"], [])
                self.assertEqual(result["candidates"]["X"]["n_" + reason], 1)
                for c in result["candidates"].values():
                    self.assertIsNone(c["overall"])
                if reason == "unpriced":
                    self.assertIsNone(result["candidates"]["X"]["cost_per_trial"])
                if reason in ("infra", "cancelled"):
                    self.assertIsNone(result["candidates"]["X"]["macro"])

    def test_manifest_detects_omitted_task_even_if_everyone_omits_it(self):
        rows = [r for r in self.rows if r["task"] != "a"]
        report = ds.score(rows, MANIFEST)
        self.assertEqual(report["reasons"], ["missing"])
        self.assertEqual(report["candidates"]["X"]["n_missing"], 3)
        self.assertFalse(ds.score(self.rows[:-1], MANIFEST)["eligible"])
        self.assertFalse(ds.score(self.rows[:9], MANIFEST)["eligible"])

    def test_invalid_facts(self):
        for change in (dict(setup="other"), dict(task="unexpected"), dict(outcome="unknown"),
                       dict(candidate=" A "), dict(setup="\x1b"), dict(attempt=True), dict(attempt=4),
                       dict(attempt=1.0), dict(calls=2.3), dict(cost_usd=False), dict(cost_usd=-1),
                       dict(input_tokens=-1), dict(cost_usd="1"), dict(agent_s=float("inf")),
                       dict(output_tokens=10**400), dict(cost_usd=float("nan")), dict(extra=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ds.score([dict(self.rows[0], **change), *self.rows[1:]], MANIFEST)
        del self.rows[0]["calls"]
        with self.assertRaises(ValueError):
            ds.score(self.rows, MANIFEST)

    def test_no_trials_duplicate_or_invalid_manifest(self):
        for rows in ([], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                ds.score(rows, MANIFEST)
        for manifest in ({}, [], {"text": []}, {"text": ["a", "a"]}, {"text": "a"}):
            with self.assertRaises(ValueError):
                ds.score(self.rows, manifest)

    def test_cli_and_duplicate_json_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, tasks = Path(tmp) / "rows", Path(tmp) / "manifest"
            data.write_text("".join(json.dumps(r) + "\n" for r in self.rows), encoding="utf-8")
            tasks.write_text(json.dumps(MANIFEST), encoding="utf-8")
            argv = ["--input", str(data), "--manifest", str(tasks), "--weight", "70"]
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ds.main(argv), 0)
            self.assertTrue(json.loads(out.getvalue())["eligible"])
            for path in (data, tasks):
                path.write_text('{"text":["a"],"text":["b"]}', encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                    ds.main(argv)
                self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
