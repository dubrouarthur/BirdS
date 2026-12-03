"""Build the « tools » family of the Bird S retrain (birds/synth/tools_v2.py): procedural, validated, gated.

    .venv/bin/python scripts/build_tools_v2.py --out out/tools_v2 [--seed 0 --scale 1.0]
    .venv/bin/python scripts/build_tools_v2.py --out out/tools_v2 --sample data/synth/tools_v2

Writes ``train.jsonl`` (the training records, ``birds/schema.py`` format, read by jobs/bird_job.py) and
``manifest.json`` (counts per sub-family, per tool, language and reasoning shares, rejections by reason, the SHA-256
of train.jsonl) into ``--out``. Nothing large goes to git: ``--sample DIR`` also writes a small reviewed sample
(``sample.jsonl``, 40 records spread over the sub-families) and the manifest there, which are committed. The
contamination gate (birds/synth/contam_gate.py) runs inside the build and the script re-checks the whole file at the
end: a record that copies an evaluation item fails the build.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.synth import contam_gate, tools_v2  # noqa: E402


def write_jsonl(path: Path, records: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    path.write_text(data, encoding="utf-8")
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def sample(records: list[dict], n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    by_sub: dict[str, list[dict]] = {}
    for r in records:
        by_sub.setdefault(r["meta"]["sub"], []).append(r)
    per = max(1, n // len(by_sub))
    out = [r for recs in by_sub.values() for r in rng.sample(recs, min(per, len(recs)))]
    return sorted(out, key=lambda r: r["id"])[:n]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--scale", type=float, default=1.0, help="multiplies every target count (1.0 = audit targets)")
    ap.add_argument("--sample", type=Path, default=None, help="also write sample.jsonl + manifest.json here (for git)")
    a = ap.parse_args(argv)
    gate = contam_gate.default_index()
    result = tools_v2.build(seed=a.seed, scale=a.scale, gate=gate, log=lambda m: print(m, flush=True))
    records = sorted(result["records"], key=lambda r: r["id"])
    contam_gate.assert_clean(records, gate)  # the build fails, it never only warns
    sha = write_jsonl(a.out / "train.jsonl", records)
    man = tools_v2.manifest(result, a.seed, a.scale, sha)
    man["eval_index"] = {"files": gate.files, "strings": len(gate.exact)}
    (a.out / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.sample:
        smp = sample(records, 40, a.seed)
        man_s = {**man, "sample_sha256": write_jsonl(a.sample / "sample.jsonl", smp), "sample_records": len(smp)}
        (a.sample / "manifest.json").write_text(json.dumps(man_s, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: man[k] for k in ("records", "by_sub", "lang", "thinking_share", "train_sha256")},
                     ensure_ascii=False))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
