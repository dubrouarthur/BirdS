"""Post-train gate (birds/gate.py)."""

from birds.gate import compare, table


def rep(**suites):
    s = {k: {"n": n, "score": v} for k, (n, v) in suites.items()}
    main = [v["score"] for v in s.values()]
    return {"scores": {"suites": s, "overall": sum(main) / len(main)}}


def test_same_scores_pass():
    old = rep(tool_call=(200, 0.8), identity=(60, 0.9))
    assert compare(old, old)["pass"]


def test_noise_tolerated_on_small_suite_but_not_a_real_drop():
    old = rep(json=(40, 0.70), tool_call=(400, 0.80))
    v = compare(old, rep(json=(40, 0.66), tool_call=(400, 0.81)))
    assert v["pass"], v  # 4 points on 40 items is within 2 SE
    v = compare(old, rep(json=(40, 0.70), tool_call=(400, 0.74)))
    assert not v["pass"] and "tool_call" in v["failed"]


def test_guarded_suite_is_stricter():
    old = rep(identity=(100, 0.80), other=(100, 0.80), pad=(100, 0.5))
    v = compare(old, rep(identity=(100, 0.74), other=(100, 0.74), pad=(100, 0.62)))
    assert "identity" in v["failed"] and "other" not in v["failed"]


def test_missing_suite_and_overall_drop_fail():
    old = rep(a=(100, 0.8), b=(100, 0.8))
    v = compare(old, rep(a=(100, 0.8)))
    assert not v["pass"] and "b" in v["failed"]
    assert "Verdict" in table(v)
