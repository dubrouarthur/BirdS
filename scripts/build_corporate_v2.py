"""Build the corporate v2 family (birds/synth/corporate_v2.py): checked records, a manifest and a small sample.

    PYTHONPATH=. .venv/bin/python scripts/build_corporate_v2.py --out out/corporate_v2 [--n 6000 --seed 0] \
        [--manifest-copy docs/data/corporate_v2]

Outputs in ``OUT``: ``train.jsonl`` (birds/schema.py records, the generator's metadata removed), ``manifest.json``
(records per family, language, reasoning share, tool calls per tool, what was dropped and why, SHA-256 of the file)
and ``sample.jsonl`` (60 records, every family). ``--manifest-copy`` also writes the manifest and the sample where
they are committed (the data itself is regenerated from the seed, never committed).

Plugged into scripts/build_mix_v2.py as one more input (its rules then apply: schema, dedup across families,
contamination gate, 1 % eval split).
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.synth import corporate_v2 as C  # noqa: E402

VERSION = 1


def manifest(recs: list[dict], stats: dict, args, sha: str, seconds: float) -> dict:
    fam = collections.Counter(r["task"] for r in recs)
    calls = collections.Counter(tc["function"]["name"] for r in recs for m in r["messages"]
                                for tc in m.get("tool_calls") or [])  # fmt: skip
    kinds = collections.Counter(f"{r['task']}:{r['meta'].get('kind', '')}" for r in recs)
    return {
        "family": "corporate_v2", "version": VERSION, "seed": args.seed, "requested": args.n, "records": len(recs),
        "source": C.SOURCE, "license": C.LICENSE,
        "by_task": dict(sorted(fam.items())), "by_kind": dict(sorted(kinds.items())),
        "by_lang": dict(collections.Counter(r["lang"] for r in recs)),
        "thinking_share": round(sum(r["thinking"] for r in recs) / max(1, len(recs)), 3),
        "with_tool_call": sum(any(m.get("tool_calls") for m in r["messages"]) for r in recs),
        "tool_calls": dict(calls.most_common()),
        "multi_turn": sum(sum(m["role"] == "user" for m in r["messages"]) > 1 for r in recs),
        "dropped": stats, "sha256_train": sha, "seconds": round(seconds, 1),
        "checks": ["birds.schema.errors", "tool args vs catalogue JSON schema (jsonschema)", "tools served = catalogue",
                   "numbers grounded (user, tool result or computed)", "draft_email addresses given by the user",
                   "scoring.brand_violation", "French typography", "answer language", "no CJK",
                   "8-gram contamination vs evals/, bench/, scripts/bench_*.py", "dedup (user turns + answer)",
                   "real harness make_chart and about_bird"],
    }  # fmt: skip


def sample(recs: list[dict], k: int, seed: int) -> list[dict]:
    rng, by = random.Random(seed), collections.defaultdict(list)
    for r in recs:
        by[r["task"]].append(r)
    per = max(1, k // len(by))
    out = [x for t in sorted(by) for x in rng.sample(by[t], min(per, len(by[t])))]
    rest = [r for r in recs if r not in out]
    return out + rng.sample(rest, max(0, k - len(out)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n", type=int, default=6000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--sample", type=int, default=60)
    ap.add_argument("--manifest-copy", type=Path)
    a = ap.parse_args(argv)
    t0 = time.time()
    recs, stats = C.generate(a.n, a.seed)
    bad = [(r["id"], p) for r in recs if (p := C.check(r))]
    if bad:  # generate() keeps only checked records: a failure here is a bug, the build stops
        raise SystemExit(f"{len(bad)} records fail check: {bad[:3]}")
    a.out.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(C.train_view(r), ensure_ascii=False) for r in recs]
    body = ("\n".join(lines) + "\n").encode()
    (a.out / "train.jsonl").write_bytes(body)
    sha = hashlib.sha256(body).hexdigest()
    m = manifest(recs, stats, a, sha, time.time() - t0)
    smp = [json.dumps(C.train_view(r), ensure_ascii=False) for r in sample(recs, a.sample, a.seed)]
    for d in [a.out, a.manifest_copy] if a.manifest_copy else [a.out]:
        d.mkdir(parents=True, exist_ok=True)
        (d / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (d / "sample.jsonl").write_text("\n".join(smp) + "\n", encoding="utf-8")
    print(json.dumps({k: m[k] for k in ("records", "by_task", "by_lang", "thinking_share", "dropped", "sha256_train")},
                     ensure_ascii=False))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
