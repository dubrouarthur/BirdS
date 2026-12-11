"""Shared finishing pass of the ``scripts/hf_convert_*.py`` converters (candidates of 10/12/2026,
docs/data/candidates-2026-12-10.md).

Every converted record goes through the same gates as the open sources of the production mix, in this order:

1. ``birds.schema.errors``: one format, tool calls structured and declared;
2. ``birds.synth.open_more_v2.quality``: control characters, markup, CJK, identity scrub, refusals, repetitions,
   answer language;
3. dedup: exact key on what is asked and answered (``open_more_v2.dedup_key``), and the same user text as Bird's own
   data (``--against``: the production train file) is dropped;
4. leak audit (the mix builder's): the bench prompt hash (``bench_stats.json`` ``prompt_hashes``, recipe of
   ``scripts/build_bench.fingerprint`` and ``build_mix_v3.prompt_hash``), the contamination gate of the synthetic
   families (``birds.synth.contam_gate``: exact, 8-gram, contains, near, over every user turn) and 13-grams of the
   bench's user turns (``open_more_v2.Decontaminator``). A leak drops the record; the final audit must read 0.

Then the record is counted with the real tokenizer and chat template when ``--tokenizer`` is given (the
``final_v2`` count: ``birds.render.expand`` + ``encode``), else estimated (characters / 3.6).

Pure functions; the CLI of each converter calls ``finish`` then ``write``. Downloaded data is parsed only.
"""

from __future__ import annotations

import collections
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from birds import schema  # noqa: E402
from birds.synth import contam_gate  # noqa: E402
from birds.synth import open_more_v2 as M  # noqa: E402

KEEP = ("id", "source", "license", "lang", "task", "thinking", "tools", "messages", "template")
CHARS_PER_TOKEN = 3.6


@dataclass(frozen=True)
class Provenance:
    source: str  # key of the source in the mix (« source » field)
    repo: str  # Hugging Face repository (or upstream)
    revision: str  # revision / file read
    license: str  # SPDX-like id written on every record
    generator: str  # who wrote the targets, as the card says
    attribution: str  # what CC BY / ODC-By require us to credit
    notes: str = ""


def prompt_hash(rec: dict) -> str:
    """The bench's fingerprint of a prompt (scripts/build_bench.fingerprint, build_mix_v3.prompt_hash)."""
    users = " ".join(m["content"] for m in rec["messages"] if m["role"] == "user" and isinstance(m["content"], str))
    return hashlib.sha1(" ".join(users.lower().split())[:2000].encode()).hexdigest()


@dataclass
class Gates:
    """What a record is checked against. Empty sets mean the check is not available (reported in the manifest)."""

    bench_hashes: set[str] = field(default_factory=set)
    against: set[str] = field(default_factory=set)  # open_more_v2.user_key of Bird's own user turns
    decon: M.Decontaminator | None = None
    contam: contam_gate.Index | None = None
    policy: M.Policy = M.DEFAULT

    @classmethod
    def load(cls, bench_stats: str = "", bench: str = "", against: list[str] | None = None, contam: bool = True,
             policy: M.Policy = M.DEFAULT) -> Gates:  # fmt: skip
        g = cls(policy=policy)
        if bench_stats:
            g.bench_hashes = set(json.loads(Path(bench_stats).read_text(encoding="utf-8")).get("prompt_hashes") or [])
        if bench:
            g.decon = M.Decontaminator()
            M.load_refs(g.decon, Path(bench))
        if against:
            g.against = M.load_against(Path(p) for p in against)
        if contam:
            g.contam = contam_gate.default_index()
        return g

    def describe(self) -> dict:
        return {"bench_prompt_hashes": len(self.bench_hashes), "bench_13gram_refs": self.decon.refs if self.decon else 0,
                "contam_gate": bool(self.contam), "against_user_keys": len(self.against)}  # fmt: skip


def leak(rec: dict, g: Gates) -> str:
    """'' or the first way the record meets an evaluation item."""
    if g.bench_hashes and prompt_hash(rec) in g.bench_hashes:
        return "bench_prompt_hash"
    if g.decon and g.decon.hit(rec):
        return "bench_13gram"
    if g.contam and contam_gate.record_hit(rec, g.contam):
        return "contam_gate"
    return ""


def finish(candidates, prov: Provenance, g: Gates) -> tuple[list[dict], collections.Counter]:
    """Validated, deduplicated, leak-free records (``KEEP`` keys only) and the count of each rejection."""
    out, why, seen = [], collections.Counter(), set()
    for rec in candidates:
        if isinstance(rec, str):  # a converter's own rejection reason
            why[rec] += 1
            continue
        rec = {"source": prov.source, "license": prov.license, **rec}
        rec = {k: rec[k] for k in KEEP if k in rec}
        rec.setdefault("thinking", False)
        if schema.errors(rec):
            why["schema"] += 1
            continue
        rec, bad = M.quality(rec, g.policy)
        if rec is None:
            why["quality_" + bad] += 1
            continue
        key = M.dedup_key(rec)
        if key in seen:
            why["duplicate"] += 1
            continue
        if g.against and any(m["role"] == "user" and M.user_key(m["content"]) in g.against for m in rec["messages"]):
            why["same_user_turn_as_bird_data"] += 1
            continue
        bad = leak(rec, g)
        if bad:
            why["leak_" + bad] += 1
            continue
        seen.add(key)
        out.append(rec)
    return out, why


def audit(records: list[dict], g: Gates) -> dict:
    """Final audit (must be all zeros): leaks, duplicate ids, invalid records."""
    ids = collections.Counter(r["id"] for r in records)
    return {"leaks": sum(1 for r in records if leak(r, g)), "duplicate_ids": sum(1 for n in ids.values() if n > 1),
            "schema_errors": sum(1 for r in records if schema.errors(r))}  # fmt: skip


def count(records: list[dict], tokenizer: str = "", max_len: int = 8192) -> dict:
    """Tokens of one epoch. Exact with ``tokenizer`` (a tokenizer.json: the final_v2 count, Bird's chat template),
    else an estimate from characters."""
    st = {"records": len(records), "examples": 0, "tokens": 0, "label_tokens": 0, "longest": 0, "over_max_len": 0,
          "method": "exact" if tokenizer else f"estimate ({CHARS_PER_TOKEN} chars/token)"}  # fmt: skip
    if tokenizer:
        from birds.synth.final_v2 import QwenTok, encode_check

        tok = QwenTok(tokenizer)
        for r in records:
            why, s = encode_check(tok, r, max_len)
            st["examples"] += s["examples"]
            st["tokens"] += s["tokens"]
            st["label_tokens"] += s["labels"]
            st["longest"] = max(st["longest"], s["longest"])
            st["over_max_len"] += why == "trop_long"
        return st
    from birds.render import expand

    for r in records:
        for ex in expand(r):
            chars = sum(len(m.get("content") or "") + len(m.get("reasoning_content") or "")
                        + len(json.dumps(m.get("tool_calls") or [], ensure_ascii=False)) for m in ex["messages"])  # fmt: skip
            chars += len(json.dumps(ex.get("tools") or [], ensure_ascii=False))
            n = int(chars / CHARS_PER_TOKEN) + 8 * len(ex["messages"])
            last = ex["messages"][-1]
            st["examples"] += 1
            st["tokens"] += n
            st["label_tokens"] += int(len(last.get("content") or "") / CHARS_PER_TOKEN)
            st["longest"] = max(st["longest"], n)
            st["over_max_len"] += n > max_len
    return st


def write(records: list[dict], out: Path, name: str, prov: Provenance, extra: dict) -> dict:
    """``out/<name>.jsonl`` and ``out/<name>.manifest.json`` (counts, tokens, licence, generator, audits, SHA-256)."""
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name}.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    man = {"name": name, "file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
           "provenance": asdict(prov), "langs": dict(collections.Counter(r["lang"] for r in records)),
           "tasks": dict(collections.Counter(r["task"] for r in records)), **extra}  # fmt: skip
    (out / f"{name}.manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    return man


def add_cli(ap) -> None:
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--bench-stats", default="", help="bench_stats.json (prompt hashes)")
    ap.add_argument("--bench", default="", help="bench.jsonl (13-gram references of its user turns)")
    ap.add_argument("--against", nargs="*", default=[], help="Bird's own train files: same user turn -> dropped")
    ap.add_argument("--no-contam-gate", action="store_true", help="skip birds.synth.contam_gate (tests only)")
    ap.add_argument("--tokenizer", default="", help="tokenizer.json for the exact token count")
    ap.add_argument("--max-len", type=int, default=8192)
    ap.add_argument("--seed", type=int, default=0)


def run(a, name: str, prov: Provenance, candidates, policy: M.Policy = M.DEFAULT, extra: dict | None = None) -> dict:
    g = Gates.load(a.bench_stats, a.bench, a.against, contam=not a.no_contam_gate, policy=policy)
    recs, why = finish(candidates, prov, g)
    st = count(recs, a.tokenizer, a.max_len)
    man = write(recs, Path(a.out), name, prov, {"kept": len(recs), "rejected": dict(why), "gates": g.describe(),
                                                 "audit": audit(recs, g), "tokens": st, **(extra or {})})  # fmt: skip
    return man
