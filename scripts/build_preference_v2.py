"""Build the preference pairs v2 (DPO stage after the SFT v2 mix): birds/synth/preference_v2.py.

  .venv/bin/python -I scripts/build_preference_v2.py --out out/pref_v2 [--n 6000 --seed 0]
      [--bench-stats out/bench/bench_stats.json] [--tokenizer Qwen/Qwen3.5-4B --max-len 4096] [--sample 40]
      [--max-per-prompt 4]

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
    # every other bench and eval (scripts/bench_*.py, evals/): their string constants, matched exactly once folded
    import ast

    for f in sorted((ROOT / "scripts").glob("bench_*.py")):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                out.add(P._fold(node.value))
    for f in sorted((ROOT / "evals").rglob("*.json*")) if (ROOT / "evals").is_dir() else []:
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                _strings(json.loads(line), out)
            except ValueError:
                continue
    out = {s.rstrip(" ?.!") for s in out}
    return {s for s in out if len(s) >= 8}


def prompt_key(p: dict) -> str:
    """The conversation a pair is asked on, system prompt aside."""
    conv = [P._strip(m) for m in p["prompt"] if m["role"] != "system"]
    return hashlib.sha1(json.dumps(conv, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def cap_per_prompt(pairs: list[dict], k: int) -> tuple[list[dict], int]:
    """At most ``k`` pairs per conversation: a prompt asked 39 times would weigh 39 times in DPO (and its chosen
    answer 39 times in SFT); several rejections per prompt help, dozens only teach the template."""
    seen: collections.Counter = collections.Counter()
    kept = []
    for p in pairs:
        key = prompt_key(p)
        if seen[key] < k:
            kept.append(p)
        seen[key] += 1
    return kept, len(pairs) - len(kept)


def unique_chosen(pairs: list[dict]) -> list[dict]:
    """The chosen side once per (conversation, chosen answer): the SFT mix must not repeat an answer per rejection."""
    seen, out = set(), []
    for p in pairs:
        key = (prompt_key(p), json.dumps([P._strip(m) for m in p["chosen"]], ensure_ascii=False, sort_keys=True))
        if key not in seen:
            seen.add(key)
            out.append(P.as_record(p, "chosen"))
    return out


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
    ap.add_argument("--max-per-prompt", type=int, default=4, help="pairs kept per conversation (rejections of it)")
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
        if any(P._fold(u).rstrip(" ?.!") in bench for u in users):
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
    train, capped_train = cap_per_prompt([p for p in kept if p["family"] not in held], a.max_per_prompt)
    dev, capped_dev = cap_per_prompt([p for p in kept if p["family"] in held], a.max_per_prompt)
    dropped["over_prompt_cap_train"] = capped_train
    dropped["over_prompt_cap_dev"] = capped_dev
    files = {
        "pairs_train.jsonl": train,
        "pairs_dev.jsonl": dev,
        "sft_chosen.jsonl": unique_chosen(train),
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
        "max_per_prompt": a.max_per_prompt,
        "distinct_prompts": {"train": len({prompt_key(p) for p in train}), "dev": len({prompt_key(p) for p in dev})},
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
