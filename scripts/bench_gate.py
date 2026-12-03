"""Post-train gate between two bench reports of jobs/bird_job.py (same bench file): birds/gate.py.

  .venv/bin/python -I scripts/bench_gate.py out/sft/bench_sft.json out/dpo/bench_dpo.json [--tolerance 0.01]

Prints the Markdown table (to paste in docs/measures/) and exits 1 when the new checkpoint regresses.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.gate import compare, table  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--tolerance", type=float, default=0.01)
    ap.add_argument("--z", type=float, default=2.0)
    ap.add_argument("--z-guarded", type=float, default=1.0)
    a = ap.parse_args()
    old = json.loads(Path(a.old).read_text(encoding="utf-8"))
    new = json.loads(Path(a.new).read_text(encoding="utf-8"))
    v = compare(old, new, a.tolerance, a.z, a.z_guarded)
    print(table(v))
    raise SystemExit(0 if v["pass"] else 1)


if __name__ == "__main__":
    main()
