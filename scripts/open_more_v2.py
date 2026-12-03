"""More open datasets for the v2 mix: build, inspect, sample (birds/synth/open_more_v2.py has the rules).

  python scripts/open_more_v2.py list
  python scripts/open_more_v2.py build --out OUT [--only name ...] [--scale 1.0]
         [--refs refs.jsonl.zst eval.jsonl ...]   # eval references: 13-gram decontamination
         [--against bird_train.jsonl ...]         # Bird's own data: same user turn -> dropped
  python scripts/open_more_v2.py sample --out OUT --n 40 [--only name ...]

Needs httpx (already in the venv) and, for parquet sources, pyarrow (+ zstandard to read .zst refs):
  uv pip install --target <dir> pyarrow zstandard && export PYTHONPATH=<dir>
Sources are built one after another (one parquet row group in memory at a time). OUT/manifest.json is
rewritten after every source, so a long build can be resumed with --only.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.synth import open_more_v2 as M  # noqa: E402


def cmd_list(a) -> None:
    for s in M.SPECS:
        print(f"{s.name:28} {s.kind:5} {s.target:>6}  {s.license:12} {s.repo}")
    print(f"{len(M.SPECS)} sources, target {sum(s.target for s in M.SPECS):,} records")


def cmd_build(a) -> None:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    man_path = out / "manifest.json"
    manifest = json.loads(man_path.read_text()) if man_path.exists() else {"sources": {}}
    dec = None
    if a.refs:
        dec = M.Decontaminator()
        counts = {}
        for p in a.refs:
            counts[Path(p).name] = dict(M.load_refs(dec, Path(p)))
        manifest["refs"] = counts
        print(f"decontamination: {dec.refs} references, {len(dec.grams)} grams")
    against = M.load_against(Path(p) for p in a.against) if a.against else None
    seen: set[str] = set()
    ctx: dict = {}
    specs = M.SPECS if not a.only else [M.by_name()[n] for n in a.only]
    for s in specs:
        entry = M.build(s, out, scale=a.scale, dec=dec, seen=seen, against=against, ctx=ctx)
        manifest["sources"][s.name] = entry
        manifest["built"] = time.strftime("%Y-%m-%d %H:%M:%S")
        manifest["scale"] = a.scale
        if "rl_trajectories" in ctx:
            manifest["rl_trajectories"] = {k: len(v) for k, v in ctx["rl_trajectories"].items()}
        man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    total = sum(e["kept"] for e in manifest["sources"].values())
    print(f"total kept: {total:,} -> {man_path}")


def cmd_sample(a) -> None:
    out = Path(a.out)
    files = sorted(out.glob("*/part-*.jsonl"))
    if a.only:
        files = [f for f in files if f.parent.name in a.only]
    rnd = random.Random(a.seed)
    per = max(1, a.n // max(1, len({f.parent.name for f in files})))
    shown = 0
    for name in sorted({f.parent.name for f in files}):
        rows = [line for f in files if f.parent.name == name for line in f.open(encoding="utf-8")]
        for line in rnd.sample(rows, min(per, len(rows))):
            r = json.loads(line)
            print(f"\n===== {r['id']}  [{r.get('lang')}] {r.get('task')}")
            for m in r.get("prompt") or r.get("messages") or []:
                print(_fmt(m, a.chars))
            for k in ("expected", "chosen", "rejected"):
                if k in r:
                    print(f"--- {k}:")
                    print(_fmt(r[k], a.chars))
            if "seed" in r:
                print(json.dumps(r["seed"], ensure_ascii=False)[: a.chars])
            shown += 1
    print(f"\n{shown} records shown")


def _fmt(m: dict, n: int) -> str:
    text = m.get("content") or ""
    s = f"[{m['role']}] {text[:n]}{'…' if len(text) > n else ''}"
    if m.get("reasoning_content"):
        s += f"\n   (reasoning {len(m['reasoning_content'])} chars)"
    for c in m.get("tool_calls") or []:
        s += f"\n   -> {c['function']['name']}({json.dumps(c['function']['arguments'], ensure_ascii=False)[:200]})"
    return s


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    b = sub.add_parser("build")
    b.add_argument("--out", required=True)
    b.add_argument("--only", nargs="*")
    b.add_argument("--scale", type=float, default=1.0)
    b.add_argument("--refs", nargs="*")
    b.add_argument("--against", nargs="*")
    s = sub.add_parser("sample")
    s.add_argument("--out", required=True)
    s.add_argument("--n", type=int, default=40)
    s.add_argument("--only", nargs="*")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--chars", type=int, default=400)
    a = p.parse_args()
    {"list": cmd_list, "build": cmd_build, "sample": cmd_sample}[a.cmd](a)


if __name__ == "__main__":
    main()
