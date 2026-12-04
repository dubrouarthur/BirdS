"""« Zéro chiffre inventé »: precision and recall of the figure reconciliation on the fixed annotated set.

Offline, no model, no network: evals/figures/annotated.py holds ~150 answers whose every figure is annotated
(found, computed, known, invented, or not a figure); birds.harness.figures extracts and reconciles them against each
scenario's evidence, and this script scores the result.

    precision   of the figures marked found or computed (green), the share really backed by the evidence
    recall      of the figures really backed (found or computed by hand), the share marked green
    caught      of the invented figures, the share marked « non vérifié »
    unmatched   of the figures checked, the share marked « non vérifié »
    false_alarm of the figures really backed, the share marked « non vérifié » (the anxious badge)

Launch gate: precision >= 98 % on the annotated sets, and at most 1 % of made-up figures shown green on the
adversarial set (random results of 10 to 80 values, --set adversarial). Run:

    .venv/bin/python scripts/figures_eval.py [--set annotated|holdout|holdout2|adversarial] [--json …] [-v]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.harness import figures as F  # noqa: E402

GATE = 0.98
_MARK = re.compile(r"⟦([^|⟧]+)\|([fckx-])⟧")


SETS = {"annotated": "annotated.py", "holdout": "holdout.py", "holdout2": "holdout2.py"}


def load(name: str = "annotated") -> tuple[list[dict], date]:
    spec = importlib.util.spec_from_file_location(f"figures_{name}", ROOT / "evals" / "figures" / SETS[name])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.SCENARIOS, date(*mod.TODAY)


def plain(annotated: str) -> tuple[str, list[tuple[int, int, str, str]]]:
    """(the answer without its marks, [(start, end, label, raw)])."""
    out, spans, last = [], [], 0
    pos = 0
    for m in _MARK.finditer(annotated):
        out.append(annotated[last : m.start()])
        pos += m.start() - last
        raw, label = m.group(1), m.group(2)
        spans.append((pos, pos + len(raw), label, raw))
        out.append(raw)
        pos += len(raw)
        last = m.end()
    out.append(annotated[last:])
    return "".join(out), spans


def evidence(scn: dict) -> list[F.Evidence]:
    return [F.Evidence(e["text"], origin=e.get("origin", "tool"), label=e.get("label", ""), tool=e.get("tool", ""),
                       source=e.get("source"), license=e.get("license"), n=e.get("n"))  # fmt: skip
            for e in scn["evidence"]]


def baseline(text: str, ev: list[F.Evidence], lang: str, today: date) -> dict:
    """Before: the exact-value check the harness already had (facts.values, two decimals, no rounding, no unit,
    no derived value, no date), on the same extraction."""
    from birds.harness import facts

    have = set()
    for e in ev:
        have |= facts.values(e.text)
    items = []
    for f in F.extract(text, lang):
        want = facts.values(f.raw) if f.value is not None else set()
        ok = bool(want) and any(abs(w - h) < 0.006 for w in want for h in have)
        items.append({"raw": f.raw, "start": f.start, "end": f.end, "status": "found" if ok else "unverified"})
    return {"items": items}


def score(verbose: bool = False, name: str = "annotated", before: bool = False) -> dict:
    scenarios, today = load(name)
    rows = []
    for scn in scenarios:
        ev = evidence(scn)
        for k, ann in enumerate(scn["answers"]):
            text, spans = plain(ann)
            rep = (baseline if before else F.reconcile)(text, ev, scn["lang"], today=today)
            used = set()
            for it in rep["items"]:
                hit = next((j for j, (a, b, _, _) in enumerate(spans) if it["start"] < b and a < it["end"]), None)
                label = spans[hit][2] if hit is not None else "noise"
                if hit is not None:
                    used.add(hit)
                rows.append({"case": f"{scn['id']}#{k}", "raw": it["raw"], "label": label, "status": it["status"],
                             "formula": it.get("formula", "")})  # fmt: skip
            for j, (_a, _b, label, raw) in enumerate(spans):
                if j not in used and label != "-":
                    rows.append({"case": f"{scn['id']}#{k}", "raw": raw, "label": label, "status": "missed"})
    green = [r for r in rows if r["status"] in ("found", "computed") and r["label"] not in ("noise", "-")]
    right = [r for r in green if r["label"] in ("f", "c", "k")]
    backed = [r for r in rows if r["label"] in ("f", "c")]
    invented = [r for r in rows if r["label"] == "x"]
    checked = [r for r in rows if r["status"] in ("found", "computed", "unverified")]
    n_answers = sum(len(s["answers"]) for s in scenarios)
    out = {
        "set": f"evals/figures/{SETS[name]} (v1)" + (" — before: exact values only" if before else ""),
        "scenarios": len(scenarios),
        "answers": n_answers,
        "figures_annotated": sum(1 for r in rows if r["label"] in ("f", "c", "k", "x")),
        "by_label": {k: sum(1 for r in rows if r["label"] == k) for k in ("f", "c", "k", "x")},
        "precision": round(len(right) / len(green), 4) if green else None,
        "precision_found": _ratio([r for r in right if r["status"] == "found"], [r for r in green if r["status"] == "found"]),
        "precision_computed": _ratio([r for r in right if r["status"] == "computed"],
                                     [r for r in green if r["status"] == "computed"]),
        "recall": _ratio([r for r in backed if r["status"] in ("found", "computed")], backed),
        "recall_found": _ratio([r for r in backed if r["label"] == "f" and r["status"] in ("found", "computed")],
                               [r for r in backed if r["label"] == "f"]),
        "recall_computed": _ratio([r for r in backed if r["label"] == "c" and r["status"] in ("found", "computed")],
                                  [r for r in backed if r["label"] == "c"]),
        "caught": _ratio([r for r in invented if r["status"] == "unverified"], invented),
        "unmatched": _ratio([r for r in checked if r["status"] == "unverified"], checked),
        "false_alarm": _ratio([r for r in backed if r["status"] == "unverified"], backed),
        "known_ok": _ratio([r for r in rows if r["label"] == "k" and r["status"] in ("known", "found")],
                           [r for r in rows if r["label"] == "k"]),
        "extraction_missed": sum(1 for r in rows if r["status"] == "missed"),
        "extraction_noise": sum(1 for r in rows if r["label"] in ("noise", "-")),
        "wrong_green": [f"{r['case']} « {r['raw']} » {r['status']} {r.get('formula', '')}".strip()
                        for r in green if r["label"] == "x"],
        "gate": GATE,
    }
    out["passes_gate"] = out["precision"] is not None and out["precision"] >= GATE
    if verbose:
        for r in rows:
            bad = (r["label"] == "x" and r["status"] in ("found", "computed")) or (
                r["label"] in ("f", "c") and r["status"] != "found" and r["status"] != "computed") or r["label"] in (
                "noise", "-")  # fmt: skip
            if bad:
                print(f"  {r['case']:<24} {r['label']:<6} {r['status']:<10} « {r['raw']} » {r.get('formula', '')}")
    return out


# ------------------------------------------------------------------ the adversarial set

ADV_GATE = 0.01  # at most 1 % of made-up figures shown green next to large results
ADV_SEED = 20261204


def _fr(v: float, dec: int) -> str:
    s = f"{v:,.{dec}f}" if dec else f"{round(v):,}"
    return s.replace(",", "\u202f").replace(".", ",")


def adversarial_cases(n_per: int = 60) -> list[tuple[str, str, list[F.Evidence], float]]:
    """Made-up figures next to large results (the review of 04/12/2026): lists, one-line lists, tables and percentage
    lines of 10 to 80 random values, an answer sentence with one figure found nowhere, with and without a word
    shared with every line. Fixed seed: the same set every run. Returns (layout, answer, evidence, invented)."""
    import random

    rng = random.Random(ADV_SEED)
    out = []
    layouts = ("lines", "oneline", "table", "pct", "page")
    for layout in layouts:
        for size in (10, 20, 40, 80):
            for k in range(n_per):
                shared = k % 2 == 1
                if layout == "pct":
                    vals = [round(rng.uniform(1, 60), 1) for _ in range(size)]
                    text = "\n".join(f"Ligne {i} : {_fr(v, 1)} %" for i, v in enumerate(vals))
                    inv = round(rng.uniform(1, 60), 1)
                    if inv in vals:
                        continue
                    ans = (f"Le taux de la ligne observée est de {_fr(inv, 1)} %." if shared else
                           f"Le taux observé est de {_fr(inv, 1)} %.")  # fmt: skip
                else:
                    dec = 2 if k % 3 == 0 else 0
                    vals = [round(rng.uniform(100, 9999), dec) for _ in range(size)]
                    if layout == "lines":
                        text = "\n".join(f"Facture {i} : {_fr(v, dec)} €" for i, v in enumerate(vals))
                    elif layout == "oneline":
                        text = "Ventes : " + " ; ".join(f"{_fr(v, dec)} €" for v in vals)
                    elif layout == "table":
                        half = size // 2
                        text = "| Poste | 2025 | 2024 |\n|---|---|---|\n" + "\n".join(
                            f"| Poste {i} | {_fr(vals[i], dec)} € | {_fr(vals[half + i], dec)} € |" for i in range(half))
                    else:
                        text = " ".join(f"Le magasin {i} a vendu pour {_fr(v, dec)} € en novembre." for i, v in
                                        enumerate(vals))  # fmt: skip
                    inv = round(rng.uniform(100, 19999), dec)
                    if inv in vals:
                        continue
                    word = {"lines": "factures", "oneline": "ventes", "table": "postes", "page": "magasins"}[layout]
                    ans = (f"Le montant des {word} retenu est de {_fr(inv, dec)} €." if shared else
                           f"Le montant dû est de {_fr(inv, dec)} €.")  # fmt: skip
                out.append((layout, ans, [F.Evidence(text, origin="tool", label="Résultat")], inv))
    return out


def adversarial(verbose: bool = False) -> dict:
    """The false-green rate of made-up figures next to large results: the share marked found or computed."""
    import time

    rows = []
    t0 = time.monotonic()
    for layout, ans, ev, _inv in adversarial_cases():
        rep = F.reconcile(ans, ev, "fr", today=date(2026, 12, 4))
        st = rep["items"][0]["status"] if rep["items"] else "missed"
        rows.append((layout, st, ans, rep["items"][0].get("formula", "") if rep["items"] else ""))
        if verbose and st in ("found", "computed"):
            print(f"  adversarial {layout:<8} {st:<9} {ans} {rows[-1][3]}")
    green = [r for r in rows if r[1] in ("found", "computed")]
    out = {
        "set": f"adversarial (made-up figures next to 10 to 80 random values, seed {ADV_SEED})",
        "cases": len(rows),
        "false_green": round(len(green) / len(rows), 4),
        "false_computed": round(sum(1 for r in green if r[1] == "computed") / len(rows), 4),
        "by_layout": {k: round(sum(1 for r in green if r[0] == k) / max(1, sum(1 for r in rows if r[0] == k)), 4)
                      for k in sorted({r[0] for r in rows})},  # fmt: skip
        "seconds": round(time.monotonic() - t0, 1),
        "gate": ADV_GATE,
    }
    out["passes_gate"] = out["false_green"] <= ADV_GATE
    return out


def _ratio(a: list, b: list) -> float | None:
    return round(len(a) / len(b), 4) if b else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="write the scores to this file")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every miss, false green and noise")
    ap.add_argument("--set", default="annotated", choices=[*sorted(SETS), "adversarial"])
    ap.add_argument("--before", action="store_true", help="score the exact-value check the harness had before")
    a = ap.parse_args()
    if a.set == "adversarial":
        out = adversarial(a.verbose)
        for k, v in out.items():
            print(f"{k}: {v}")
        if a.json:
            Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    out = score(a.verbose, a.set, a.before)
    for k, v in out.items():
        if k != "wrong_green":
            print(f"{k}: {v}")
    for w in out["wrong_green"]:
        print(f"  wrong green: {w}")
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
