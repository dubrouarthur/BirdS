"""scripts/build_preference_v2.py: per-prompt cap, one SFT record per (conversation, answer), bench exclusion."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_preference_v2 as B  # noqa: E402

from birds.synth import preference_v2 as P  # noqa: E402


def _pairs():
    out, _ = P.generate(400, seed=7)
    return out


def test_cap_per_prompt_and_unique_chosen():
    pairs = _pairs()
    kept, dropped = B.cap_per_prompt(pairs, 2)
    assert dropped == len(pairs) - len(kept)
    counts: dict[str, int] = {}
    for p in kept:
        counts[B.prompt_key(p)] = counts.get(B.prompt_key(p), 0) + 1
    assert max(counts.values()) <= 2
    sft = B.unique_chosen(kept)
    keys = [str([m for m in r["messages"] if m["role"] != "system"]) for r in sft]
    assert len(keys) == len(set(keys)) and len(sft) <= len(kept)


def test_bench_phrasings_cover_every_bench_file():
    bench = B.bench_phrasings()
    # a slide title of scripts/bench_deck_about_bird.py, a user prompt of the brand bank: the builder must drop it
    assert P._fold("Pourquoi un petit modèle ?").rstrip(" ?.!") in bench
