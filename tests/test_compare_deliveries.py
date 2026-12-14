import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import compare_deliveries as compare

SCRIPT = Path(compare.__file__)


def _run(*args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True, timeout=8)


@pytest.fixture
def sample():
    data = compare.template(2)
    data["protocol"].update(model="synthetic", limits="test conditions")
    for pair in data["pairs"]:
        for side in compare.SIDES:
            report = {"case": pair["case"], "protocol_version": 2, "passed": True, "score": 100}
            if report["case"] == compare.OFFICE:
                report["checks"] = dict.fromkeys(compare.OFFICE_CHECKS, True)
            else:
                report["views"] = {w: dict.fromkeys(compare.CODE_CHECKS, True) for w in ("360", "1280")}
            pair[side].update(state="scored", ms=10, cost_eur_micros=100, claimed_success=True,
                              review_passed=True, report=report)
    return data


def test_totals_include_interruptions_and_review_rejections(sample, tmp_path):
    a, b, c, d = sample["pairs"]
    a["A"].update(state="timeout", ms=1000, claimed_success=False, review_passed=False, report=None)
    b["A"].update(state="no_delivery", review_passed=False, report=None)
    c["A"]["review_passed"] = False
    d["B"]["report"]["views"]["360"]["discount"] = False
    d["B"]["report"]["passed"] = False
    path = tmp_path / "blind.json"
    path.write_text(json.dumps(sample))
    result = _run("score", path)
    assert result.returncode == 0
    data = json.loads(result.stdout)
    assert data["all"]["A"] == {
        "attempts": 4, "accepted": 1, "success_pct": 25, "false_successes": 2, "false_success_pct": 50, "timeouts": 1,
        "no_delivery": 1, "median_ms": 10, "p95_ms": 1000, "total_eur_micros": 400, "eur_micros_per_success": 400,
    }
    assert data["all"]["paired"] == {"only_A": 1, "only_B": 3, "both": 0, "neither": 0}
    assert data[compare.OFFICE]["A"]["eur_micros_per_success"] is None
    assert data[compare.CODE]["B"]["false_successes"] == 1
    assert "synthetic" not in result.stdout


@pytest.mark.parametrize("problem", ["missing", "duplicate", "missing_side", "no_cost", "time", "partial", "tampered",
                                     "stale", "mixed", "unknown", "no_review", "desktop_only", "wrong_type", "empty"])
def test_invalid_pairs_never_result_in_a_score(sample, problem):
    pairs = sample["pairs"]
    row = pairs[0]["A"]
    report = row["report"]
    if problem == "missing":
        pairs.pop()
    elif problem == "duplicate":
        pairs[1] = pairs[0]
    elif problem == "missing_side":
        del pairs[0]["B"]
    elif problem == "no_cost":
        row["cost_eur_micros"] = None
    elif problem == "time":
        row["ms"] = -1
    elif problem == "partial":
        del report["checks"]["hidden_sheet"]
    elif problem == "tampered":
        report["checks"]["confidentiality"] = False
    elif problem == "stale":
        report["protocol_version"] = 1
    elif problem == "mixed":
        report["case"] = compare.CODE
    elif problem == "unknown":
        report["checks"]["other"] = True
    elif problem == "no_review":
        row["review_passed"] = None
    elif problem == "desktop_only":
        del pairs[-1]["B"]["report"]["views"]["360"]
    elif problem == "wrong_type":
        report["checks"]["confidentiality"] = 1
    elif problem == "empty":
        sample["protocol"]["model"] = " "
    with pytest.raises((KeyError, ValueError, TypeError)):
        compare.compare(sample)


def test_cli_creates_slots_and_rejects_duplicate_keys_without_echo(sample, tmp_path):
    blank = json.loads(_run("init", "--trials", "2").stdout)
    assert len(blank["pairs"]) == 4
    path = tmp_path / "results.json"
    path.write_text(json.dumps(sample).replace('"ms": 10', '"ms": "sensitive", "ms": 10', 1))
    result = _run("score", path)
    assert result.returncode == 2 and not result.stdout
    assert "sensitive" not in result.stderr
