"""Post-train gate: a new checkpoint ships only if the benchmark says it is not worse than the one it replaces.

``compare(old, new)`` reads two reports of ``jobs/bird_job.py`` (``bench_<tag>.json``: ``scores.suites`` →
{suite: {"n", "score"}}, ``scores.overall``) run on the SAME bench file, and returns a verdict:

- every suite present in both is compared; a drop is tolerated only within noise: ``max(tolerance, z × SE)`` with
  SE the binomial standard error of the old score on that suite's n (scores are means of 0..1 items);
- the « guarded » suites (brand and identity, tool calling, grounding, language) tolerate no drop beyond noise,
  with a tighter z: those are what the preference stage is for;
- the macro-average (``overall``) must not drop beyond ``max(tolerance, z × SE_overall)``, the suites' errors combined;
- a suite missing from the new report fails the gate (a bench that did not run is not a pass).

Pure functions, no I/O: tests/test_gate.py. CLI: scripts/bench_gate.py.
"""

from __future__ import annotations

import math

GUARDED = ("identity", "brand", "tool", "when2call", "irrelevance", "grounded", "language", "lang", "concise")


def _guarded(suite: str) -> bool:
    s = suite.lower()
    return any(g in s for g in GUARDED)


def compare(old: dict, new: dict, tolerance: float = 0.01, z: float = 2.0, z_guarded: float = 1.0) -> dict:
    """{"pass": bool, "overall": {...}, "suites": [{suite, n, old, new, delta, allowed, ok}], "failed": [...]}"""
    o_s = (old.get("scores") or old).get("suites") or {}
    n_s = (new.get("scores") or new).get("suites") or {}
    rows, failed = [], []
    for suite in sorted(o_s):
        o = o_s[suite]
        nw = n_s.get(suite)
        if o.get("score") is None:
            continue
        if not nw or nw.get("score") is None:
            rows.append({"suite": suite, "n": o.get("n"), "old": o["score"], "new": None, "delta": None,
                         "allowed": None, "ok": False})  # fmt: skip
            failed.append(suite)
            continue
        p, n = float(o["score"]), max(int(o.get("n") or 1), 1)
        se = math.sqrt(max(p * (1 - p), 1e-6) / n)
        allowed = max(tolerance, (z_guarded if _guarded(suite) else z) * se)
        delta = round(float(nw["score"]) - p, 4)
        ok = delta >= -allowed
        rows.append({"suite": suite, "n": n, "old": p, "new": float(nw["score"]), "delta": delta,
                     "allowed": round(allowed, 4), "ok": ok, "guarded": _guarded(suite)})  # fmt: skip
        if not ok:
            failed.append(suite)
    oo = (old.get("scores") or old).get("overall")
    no = (new.get("scores") or new).get("overall")
    overall = {"old": oo, "new": no, "delta": None if oo is None or no is None else round(no - oo, 4)}
    # the macro-average's own noise: the suites' standard errors combined (mean of k independent suites)
    ses = [math.sqrt(max(r["old"] * (1 - r["old"]), 1e-6) / r["n"]) for r in rows if r.get("n")]
    se_overall = math.sqrt(sum(s * s for s in ses)) / len(ses) if ses else 0.0
    overall["allowed"] = round(max(tolerance, z * se_overall), 4)
    overall_ok = overall["delta"] is None or overall["delta"] >= -overall["allowed"]
    if not overall_ok:
        failed.append("overall")
    return {"pass": not failed, "overall": overall, "suites": rows, "failed": failed}


def table(verdict: dict) -> str:
    """The verdict as a Markdown table, for docs/measures/."""
    lines = ["| suite | n | avant | après | écart | tolérance | |", "|---|---:|---:|---:|---:|---:|---|"]
    for r in verdict["suites"]:
        mark = "ok" if r["ok"] else "**régression**"
        new = "—" if r["new"] is None else f"{r['new']:.3f}"
        delta = "—" if r["delta"] is None else f"{r['delta']:+.3f}"
        allowed = "—" if r["allowed"] is None else f"{r['allowed']:.3f}"
        lines.append(f"| {r['suite']} | {r['n']} | {r['old']:.3f} | {new} | {delta} | {allowed} | {mark} |")
    o = verdict["overall"]
    if o["old"] is not None and o["new"] is not None:
        lines.append(f"| **overall** | | {o['old']:.3f} | {o['new']:.3f} | {o['delta']:+.3f} | | "
                     f"{'ok' if 'overall' not in verdict['failed'] else '**régression**'} |")  # fmt: skip
    lines.append("")
    lines.append("Verdict : " + ("**passe**" if verdict["pass"] else "**refusé** (" + ", ".join(verdict["failed"]) + ")"))
    return "\n".join(lines)
