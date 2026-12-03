"""Build the « work » family of the Bird S retrain (birds/synth/work_v2.py) into a data folder for jobs/bird_job.py.

    .venv/bin/python scripts/build_work_v2.py --out out/work_v2            # train.jsonl, eval.jsonl, manifest.json
    .venv/bin/python scripts/build_work_v2.py --out out/work_v2 --scale 0.1 --only edit_intent,canvas_patch
    .venv/bin/python scripts/build_work_v2.py --sample data/work_v2_sample.jsonl --sample-size 48

The generated files stay out of git (they are rebuilt from the seed); only the code, a small sample and the
manifest (counts per sub-family, sha256 of each file) are committed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

from birds.synth import work_v2 as W  # noqa: E402


def _write(path: Path, recs: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs)
    path.write_text(data, "utf-8")
    return hashlib.sha256(data.encode()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "work_v2")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--only", default="", help="comma-separated sub-families")
    ap.add_argument("--sample", type=Path, help="also write a small stratified sample here (committed)")
    ap.add_argument("--sample-size", type=int, default=48)
    ap.add_argument("--manifest", type=Path, help="copy of manifest.json (committed)")
    a = ap.parse_args(argv)
    only = [x for x in a.only.split(",") if x] or None
    unknown = [x for x in only or [] if x not in W.GENERATORS]
    if unknown:
        ap.error(f"unknown sub-family: {', '.join(unknown)}")
    res = W.build(seed=a.seed, scale=a.scale, only=only, log=lambda *x: print(*x, file=sys.stderr))
    man = res["manifest"]
    man["files"] = {"train.jsonl": _write(a.out / "train.jsonl", res["train"]),
                    "eval.jsonl": _write(a.out / "eval.jsonl", res["eval"])}  # fmt: skip
    text = json.dumps(man, ensure_ascii=False, indent=2) + "\n"
    (a.out / "manifest.json").write_text(text, "utf-8")
    if a.manifest:
        a.manifest.parent.mkdir(parents=True, exist_ok=True)
        a.manifest.write_text(text, "utf-8")
    if a.sample:
        rng = random.Random(a.seed)
        by_sub: dict[str, list[dict]] = {}
        for r in res["train"]:
            by_sub.setdefault(r["sub"], []).append(r)
        k = max(1, a.sample_size // max(1, len(by_sub)))
        sample = [r for sub in sorted(by_sub) for r in rng.sample(by_sub[sub], min(k, len(by_sub[sub])))]
        _write(a.sample, sample)
    t = man["total"]
    print(f"work_v2: {t['train']} train, {t['eval']} eval, {t['thinking']} with reasoning, fr {t['fr']} / en {t['en']}"
          f" → {a.out}")
    short = [f"{s}: {v['kept']}/{v['target']}" for s, v in man["subs"].items() if v["kept"] < v["target"]]
    if short:
        print("below target: " + ", ".join(short))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
