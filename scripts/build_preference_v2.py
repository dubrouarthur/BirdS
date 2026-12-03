"""Build the preference pairs v2 (DPO stage after the SFT v2 mix): birds/synth/preference_v2.py.

  .venv/bin/python -I scripts/build_preference_v2.py --out out/pref_v2 [--n 6000 --seed 0]
      [--bench-stats out/bench/bench_stats.json] [--tokenizer Qwen/Qwen3.5-4B --max-len 4096] [--sample 40]

Writes, in --out:

- ``pairs_train.jsonl``: the pairs of the train families (``{"prompt", "chosen", "rejected", "tools", "failure", ...}``),
  read by ``jobs/bird_dpo.py``;
- ``pairs_dev.jsonl``: whole template families held out (``preference_v2.dev_families``, stratified by failure): the checkpoint of the DPO
  stage is chosen on them (reward accuracy and margin), never on a benchmark;
- ``sft_chosen.jsonl``: the chosen side of the train pairs as SFT records (``birds/schema.py``), to pass to the SFT
  mix (``scripts/build_mix_v2.py --extra``, capped) so the SFT stage already sees the right behaviour;
- ``manifest.json``: counts (per failure, language, split, thinking), sha256 of every file, seed, generator version,
  what was dropped for overlapping a benchmark;
- ``sample.jsonl`` (``--sample``): a few pairs per failure, small enough to commit and read.

No model, no network. The benchmarks are excluded: every phrasing of the trigger bench (``scripts/router_data``), of
the about bench and of the hand-written bench (``bench/handwritten.py``), and, with ``--bench-stats``, every prompt
hash of the built benchmark (the recipe of ``scripts/build_mix.py``'s ``fingerprint``).
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from birds.synth import preference_v2 as P  # noqa: E402


def fingerprint_users(msgs: list[dict]) -> str:
    """scripts/build_mix.py's fingerprint: the user turns, lowercased, spaces folded, sha1."""
    users = " ".join(m["content"] for m in msgs if m["role"] == "user")
    return hashlib.sha1(" ".join(users.lower().split())[:2000].encode()).hexdigest()


def _strings(obj, out: set[str]) -> None:
    if isinstance(obj, str):
        out.add(P._fold(obj))
    elif isinstance(obj, list | tuple):
        for x in obj:
            _strings(x, out)
    elif isinstance(obj, dict):
        for k in ("text", "q", "question", "content", "prompt"):
            if k in obj:
                _strings(obj[k], out)


def bench_phrasings() -> set[str]:
    """Every user phrasing the benches hold, folded (accents, case, spaces)."""
    out: set[str] = set()
    try:
        import router_data

        for it in router_data.items():
            out.add(P._fold(it["text"]))
    except Exception as e:  # noqa: BLE001 - a bench module that cannot load is reported, never silently skipped
        print(f"!! trigger bench not loaded: {e!r}", file=sys.stderr)
        raise
    import bench_about

    for name in ("ABOUT_YES", "ABOUT_NO", "ABOUT_ROUTER_YES"):
        _strings(getattr(bench_about, name, []), out)
    sys.path.insert(0, str(ROOT / "bench"))
    import handwritten

    for name in dir(handwritten):
        if name.isupper() and not name.startswith("SYS"):
            _strings(getattr(handwritten, name), out)
    return {s for s in out if len(s) >= 8}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=6000, help="pairs to generate before the splits (unique, validated)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--fr-share", type=float, default=0.6)
    ap.add_argument("--dev-share", type=float, default=0.15, help="share of template families held out")
    ap.add_argument("--bench-stats", default="", help="bench_stats.json of the built benchmark (prompt_hashes)")
    ap.add_argument("--tokenizer", default="", help="check that both sides render under --max-len (needs transformers)")
    ap.add_argument("--max-len", type=int, default=4096)
    ap.add_argument("--sample", type=int, default=3, help="pairs per failure written to sample.jsonl")
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pairs, gen_stats = P.generate(a.n, seed=a.seed, fr_share=a.fr_share)
    bench = bench_phrasings()
    hashes = set(json.loads(Path(a.bench_stats).read_text())["prompt_hashes"]) if a.bench_stats else set()
    dropped = collections.Counter()
    kept = []
    tok = None
    if a.tokenizer:
        from transformers import AutoTokenizer

        from birds.render import encode, expand

        tok = AutoTokenizer.from_pretrained(a.tokenizer)
    for p in pairs:
        users = [m["content"] for m in p["prompt"] if m["role"] == "user"]
        if any(P._fold(u) in bench for u in users):
            dropped["bench_phrasing"] += 1
            continue
        if hashes and fingerprint_users(p["prompt"]) in hashes:
            dropped["bench_hash"] += 1
            continue
        if tok is not None:
            ok = True
            for side in ("chosen", "rejected"):
                rec = P.as_record(p, side)
                if not all(encode(tok, e, a.max_len) for e in expand(rec)):
                    ok = False
            if not ok:
                dropped["too_long"] += 1
                continue
        kept.append(p)

    held = P.dev_families(kept, a.dev_share)
    train = [p for p in kept if p["family"] not in held]
    dev = [p for p in kept if p["family"] in held]
    files = {
        "pairs_train.jsonl": train,
        "pairs_dev.jsonl": dev,
        "sft_chosen.jsonl": [P.as_record(p, "chosen") for p in train],
    }
    rng = random.Random(a.seed)
    by_failure = collections.defaultdict(list)
    for p in dev + train:
        by_failure[p["failure"]].append(p)
    sample = []
    for f in P.FAILURES:
        got = by_failure.get(f, [])
        sample += rng.sample(got, min(a.sample, len(got)))
    files["sample.jsonl"] = sample
    for name, rows in files.items():
        with open(out / name, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    train_fams = {p["family"] for p in train}
    leak = sorted({p["family"] for p in dev} & train_fams)
    manifest = {
        "generator": f"birds.synth.preference_v2 v{P.VERSION}",
        "source": P.SOURCE,
        "license": P.LICENSE,
        "seed": a.seed,
        "n_requested": a.n,
        "generation": gen_stats,
        "dropped": dict(dropped),
        "bench_phrasings_checked": len(bench),
        "bench_hashes_checked": len(hashes),
        "train": P.summary(train),
        "dev": P.summary(dev),
        "dev_families": sorted({p["family"] for p in dev}),
        "family_overlap_train_dev": leak,
        "files": {name: {"rows": len(rows), "sha256": sha256(out / name)} for name, rows in files.items()},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"train": manifest["train"]["pairs"], "dev": manifest["dev"]["pairs"], "dropped": dict(dropped),
                      "by_failure": manifest["train"]["by_failure"]}, ensure_ascii=False))  # fmt: skip
    if leak:
        raise SystemExit(f"family overlap between train and dev: {leak[:5]}")


if __name__ == "__main__":
    main()
