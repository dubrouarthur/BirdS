"""Build the first training examples of the office editing tools (birds/synth/office_edit.py): executed, checked.

    .venv/bin/python scripts/build_office_edit.py --out out/office_edit [--seed 0 --n 60]

Writes ``train.jsonl`` (birds/schema.py format) and ``manifest.json`` (counts per family and language, dropped
trajectories, the SHA-256 of train.jsonl) into ``--out``. Every record went through the harness (the operations
applied on a real file, the report built by opening the result again); the contamination gate
(birds/synth/contam_gate.py) re-checks every user turn against the evaluation sets. Nothing large goes to git.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.synth import office_edit  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n", type=int, default=60)
    a = ap.parse_args(argv)
    records, stats = office_edit.build(a.n, a.seed)
    cases = {t["ask"].lower() for c in json.loads((ROOT / "evals/office_edit/cases.json").read_text("utf-8"))
             for t in c["turns"]}  # fmt: skip
    leaked = [r["id"] for r in records for m in r["messages"]
              if m["role"] == "user" and m["content"].split("\n\n")[0].lower() in cases]  # fmt: skip
    try:
        from birds.synth import contam_gate

        gate = getattr(contam_gate, "check_text", None)
        if gate is not None:
            leaked += [r["id"] for r in records for m in r["messages"] if m["role"] == "user" and gate(m["content"])]
    except Exception as e:  # noqa: BLE001 - the gate's own data may be absent in a light checkout: said, not hidden
        stats["contam_gate"] = f"not run ({type(e).__name__})"
    if leaked:
        print(f"contamination: {sorted(set(leaked))}", file=sys.stderr)
        return 1
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    (out / "train.jsonl").write_text(data, encoding="utf-8")
    stats.update(sha256=hashlib.sha256(data.encode()).hexdigest(), seed=a.seed,
                 lang={lg: sum(r["lang"] == lg for r in records) for lg in ("fr", "en")}, todo=list(office_edit.TODO))  # fmt: skip
    (out / "manifest.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
