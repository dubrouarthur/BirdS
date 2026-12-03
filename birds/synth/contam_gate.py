"""Contamination gate of the synthetic families: no training request may copy an evaluation or benchmark item.

The index holds every string of the evaluation material (``EVAL_GLOBS``): the string literals of the bench and eval
scripts (read with ``ast``, never imported) and every string value of the JSON / JSONL sets of ``evals/``,
``bench/`` and ``tests/evals``. A training text is rejected, after folding (lower case, no accents, no punctuation),
when:

- it equals an indexed string (``exact``), however short (« et en yens », « ok »: trigger-bench follow-ups);
- it shares a run of 8 words with one (``ngram8``);
- an indexed item of 3 words or more makes most of it (``contains``: « Salut, qui es-tu ? » for « Qui es-tu ? »);
- its MinHash estimate of the Jaccard similarity of character 5-shingles with one is at least 0.8 (``near``).

Every user turn of a conversation is checked, history included (the audit of 03/12/2026: bench follow-ups slipped
through history). ``assert_clean`` fails the build; it never only warns. Pure Python, no dependency.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import struct
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL_GLOBS = (
    "scripts/bench_*.py",
    "scripts/*eval*.py",
    "scripts/*_check.py",
    "scripts/*_bench.py",
    "scripts/trigger_bench.py",
    "scripts/router_data.py",
    "bench/**/*.py",
    "bench/**/*.json",
    "bench/**/*.jsonl",
    "evals/**/*.py",
    "evals/**/*.json",
    "evals/**/*.jsonl",
    "tests/evals/**/*.json",
    "tests/evals/**/*.jsonl",
    "tests/fixtures/reply_lang_cases.json",
)
NGRAM, NEAR, CONTAINS, SHINGLE, PERMS, MINHASH_MAX = 8, 0.8, 0.6, 5, 64, 2000
BANDS, ROWS = 16, 4
_MASK = (1 << 32) - 1
_SEEDS = [int.from_bytes(hashlib.blake2b(f"perm{i}".encode(), digest_size=4).digest(), "little") for i in range(PERMS)]


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").replace("’", "'").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def minhash(f: str) -> tuple[int, ...]:
    s = f"  {f}  "
    sh = {int.from_bytes(hashlib.blake2b(s[i : i + SHINGLE].encode(), digest_size=4).digest(), "little")
          for i in range(max(1, len(s) - SHINGLE + 1))}  # fmt: skip
    return tuple(min(((h ^ seed) * 0x9E3779B1) & _MASK for h in sh) for seed in _SEEDS)


def _bands(sig: tuple[int, ...]) -> list[bytes]:
    return [bytes([b]) + struct.pack(f"<{ROWS}I", *sig[b * ROWS : (b + 1) * ROWS]) for b in range(BANDS)]


def _ngrams(f: str) -> set[str]:
    w = f.split()
    return {" ".join(w[i : i + NGRAM]) for i in range(len(w) - NGRAM + 1)}


def _strings(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if path.suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []
        return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    out: list[str] = []

    def walk(o):
        if isinstance(o, str):
            out.append(o)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    lines = text.splitlines() if path.suffix == ".jsonl" else [text]
    for line in lines:
        try:
            walk(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


@dataclass
class Index:
    exact: set[str] = field(default_factory=set)
    grams: set[str] = field(default_factory=set)
    sigs: list[tuple[int, ...]] = field(default_factory=list)
    buckets: dict[bytes, list[int]] = field(default_factory=dict)
    files: int = 0

    def add(self, text: str) -> None:
        f = fold(text)
        if len(f) < 2 or f in self.exact or not re.search(r"[a-z]", f):
            return
        self.exact.add(f)
        self.grams |= _ngrams(f)
        if 3 <= len(f.split()) and len(f) <= MINHASH_MAX:
            sig = minhash(f)
            self.sigs.append(sig)
            for b in _bands(sig):
                self.buckets.setdefault(b, []).append(len(self.sigs) - 1)

    def hit(self, text: str) -> str | None:
        """'exact', 'ngram8', 'contains' or 'near' when ``text`` copies an indexed item, else None."""
        f = fold(text)
        if not f:
            return None
        if f in self.exact:
            return "exact"
        if any(g in self.grams for g in _ngrams(f)):
            return "ngram8"
        w = f.split()
        if len(w) <= 40:
            for n in range(len(w) - 1, 2, -1):
                if n / len(w) < CONTAINS:
                    break
                if any(" ".join(w[i : i + n]) in self.exact for i in range(len(w) - n + 1)):
                    return "contains"
        if len(w) < 3 or len(f) > MINHASH_MAX / NEAR:
            # only items of at most MINHASH_MAX characters carry a signature, and the Jaccard similarity of two
            # shingle sets is at most the ratio of their sizes: a longer text can never reach NEAR with one of them
            return None
        sig, seen = minhash(f), set()
        for b in _bands(sig):
            for k in self.buckets.get(b, ()):
                if k not in seen:
                    seen.add(k)
                    if sum(x == y for x, y in zip(sig, self.sigs[k], strict=True)) / PERMS >= NEAR:
                        return "near"
        return None


def build_index(root: Path = ROOT, globs=EVAL_GLOBS, extra=()) -> Index:
    idx, seen = Index(), set()
    for g in globs:
        for p in sorted(root.glob(g)):
            if p.is_file() and p not in seen:
                seen.add(p)
                idx.files += 1
                for s in _strings(p):
                    idx.add(s)
    for s in extra:
        idx.add(s)
    return idx


_DEFAULT: Index | None = None


def default_index() -> Index:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = build_index()
    return _DEFAULT


def record_hit(rec: dict, idx: Index | None = None) -> str | None:
    """The first copied user turn of a record, as « kind: text », or None."""
    idx = idx or default_index()
    for m in rec.get("messages") or []:
        if m.get("role") == "user":
            why = idx.hit(str(m.get("content") or ""))
            if why:
                return f"{why}: {str(m.get('content'))[:80]}"
    return None


def assert_clean(records, idx: Index | None = None) -> None:
    bad = [(r.get("id"), h) for r in records if (h := record_hit(r, idx))]
    if bad:
        raise AssertionError(f"{len(bad)} records copy evaluation items, e.g. {bad[:5]}")
