"""Contamination gate of the « work » family (birds/synth/work_v2.py): no evaluation or bench item may enter training.

The gate collects every string literal (and every JSON string) of the evaluation material:

- ``scripts/bench_*.py``, ``scripts/*eval*.py``, ``scripts/trigger_bench.py``, ``scripts/router_data.py`` and the other
  live checks (``*_live*.py``, ``*_check*.py``);
- everything under ``evals/`` and ``bench/`` (.py, .json, .jsonl);
- the gold fixtures under ``tests/fixtures`` (.json, .jsonl).

A training request is refused when, after folding (lowercase, accents and punctuation removed, spaces squeezed):

- it is equal to one of those strings (``exact``);
- it shares a word 8-gram with one of them (``ngram8``), for requests of 8 words or more;
- its word 3-gram set overlaps one of them with a Jaccard similarity of 0.8 or more (``near``), for requests of 4
  words or more (a near copy with one word changed).

The request is the person's own words only (never the system prompt, which carries the harness's fixed examples).
Build-time only: pure Python, no network.
"""

from __future__ import annotations

import ast
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_GLOBS = ("bench_*.py", "*eval*.py", "trigger_bench.py", "router_data.py", "*_live*.py", "*live_check*.py",
                "build_bench.py", "answer_format_bench.py", "attach_context_bench.py", "history_memory_bench.py",
                "outbound_bench.py", "cache_bench.py", "searxng_bench.py", "doc_bench.py")  # fmt: skip
DIRS = ("evals", "bench")
FIXTURE_DIR = "tests/fixtures"
MIN_CHARS = 6  # shorter literals (« ok », « fr ») are code, not items
NGRAM = 8
NEAR = 0.8


def fold(text: object) -> str:
    s = unicodedata.normalize("NFKD", str(text or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^\w]+", " ", s)
    return " ".join(s.split())


def _py_strings(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text("utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append(node.value)
        elif isinstance(node, ast.JoinedStr):  # an f-string: its fixed parts
            out.extend(v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
    return out


def _json_strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _json_strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _json_strings(v)]
    return []


def _file_strings(path: Path) -> list[str]:
    if path.suffix == ".py":
        return _py_strings(path)
    try:
        text = path.read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    if path.suffix == ".jsonl":
        out = []
        for line in text.splitlines():
            try:
                out += _json_strings(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out
    if path.suffix == ".json":
        try:
            return _json_strings(json.loads(text))
        except json.JSONDecodeError:
            return []
    return []


def eval_files(root: Path = ROOT) -> list[Path]:
    files: set[Path] = set()
    for g in SCRIPT_GLOBS:
        files |= set((root / "scripts").glob(g))
    for d in DIRS:
        for ext in ("*.py", "*.json", "*.jsonl"):
            files |= set((root / d).rglob(ext))
    for ext in ("*.json", "*.jsonl"):
        files |= set((root / FIXTURE_DIR).rglob(ext))
    return sorted(files)


def _shingles(words: list[str], n: int) -> set[str]:
    return {" ".join(words[i : i + n]) for i in range(len(words) - n + 1)}


class Gate:
    """``Gate().hit(text)`` → None (clean) or the reason (``exact:<file>``, ``ngram8:<file>``, ``near:<file>``)."""

    def __init__(self, root: Path = ROOT, extra: list[str] | None = None):
        self.exact: dict[str, str] = {}
        self.grams: dict[str, str] = {}
        self.tri: list[tuple[set[str], str]] = []
        self.tri_index: dict[str, list[int]] = defaultdict(list)
        self.files = eval_files(root)
        for path in self.files:
            name = path.relative_to(root).as_posix()
            for s in _file_strings(path):
                self._add(s, name)
        for s in extra or []:
            self._add(s, "extra")

    def _add(self, s: str, name: str) -> None:
        f = fold(s)
        if len(f) < MIN_CHARS:
            return
        self.exact.setdefault(f, name)
        words = f.split()
        if len(words) >= NGRAM:
            for g in _shingles(words, NGRAM):
                self.grams.setdefault(g, name)
        if 4 <= len(words) <= 60:
            tri = _shingles(words, 3)
            i = len(self.tri)
            self.tri.append((tri, name))
            for g in tri:
                self.tri_index[g].append(i)

    def hit(self, text: str) -> str | None:
        f = fold(text)
        if not f:
            return None
        if f in self.exact:
            return "exact:" + self.exact[f]
        words = f.split()
        if len(words) >= NGRAM:
            for g in _shingles(words, NGRAM):
                if g in self.grams:
                    return "ngram8:" + self.grams[g]
        if len(words) >= 4:
            tri = _shingles(words, 3)
            cand: dict[int, int] = defaultdict(int)
            for g in tri:
                for i in self.tri_index.get(g, ()):
                    cand[i] += 1
            for i, shared in cand.items():
                other, name = self.tri[i]
                if shared / (len(tri) + len(other) - shared) >= NEAR:
                    return "near:" + name
        return None

    def stats(self) -> dict:
        return {"files": len(self.files), "strings": len(self.exact), "ngrams": len(self.grams)}


__all__ = ["Gate", "eval_files", "fold"]
