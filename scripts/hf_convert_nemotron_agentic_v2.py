"""Nemotron-SFT-Agentic-v2, tool_calling subset (nvidia/Nemotron-SFT-Agentic-v2, CC BY 4.0) -> tool-use traces.

Single- and multi-step tool use with the tool environment simulated, reasoning kept (``thinking`` records), in
the same shape as Nemotron-Agentic-v1 already in the mix (``birds.synth.open_more_v2.conv_agentic_v1`` is reused:
system/tools folded, unused tools pruned, reasoning capped, tau2 domains dropped).

Provenance is checked ROW BY ROW from ``metadata``:

- generator (``sdg_model``): DeepSeek-V3.2 (MIT), GLM-4.6 (MIT), GPT-OSS-120B (Apache-2.0) only;
- seed (``source``): only seeds whose own content is clean: ToolEyes tool sets, xLAM / APIGen (CC BY 4.0, open
  models), NVIDIA's own ``missing_func`` and ``custom_*`` tool sets. Rejected: ``glaive`` (generator unnamed),
  ``ultra_tools`` (UltraTool, written with GPT-4), ``api_bank`` (dialogues partly written with GPT models),
  ``when2call`` and ``auto_tools`` (generator not verified); ``Agent-Ark/Toucan-1.5M`` only with ``--toucan``
  (Toucan is already in Bird's mix);
- the ``search`` and ``interactive_agent`` subsets are not read (their card names no generator for every part).

Quality: a trajectory where the simulated tool refuses two calls or more (``Invalid tool call``; in a 30-row read
these refusals often contradicted the tool's own schema) is dropped; a call whose argument contradicts the tool's schema (a number or boolean given as a string, an unknown
argument when ``additionalProperties`` is false) rejects the trajectory: the label would teach a wrong call.

The file is ~15 GB: pass byte-range samples (whole lines; a cut line is skipped).

    .venv/bin/python scripts/hf_convert_nemotron_agentic_v2.py --input <chunks.jsonl> [...] --out <dir> \
        --bench-stats bench_stats.json --bench bench.jsonl --against <prod train.jsonl> --tokenizer tokenizer.json
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hf_convert_common as C  # noqa: E402

PROV = C.Provenance(
    source="nemotron_agentic_v2",
    repo="nvidia/Nemotron-SFT-Agentic-v2",
    revision="data/tool_calling.jsonl (main), byte-range samples",
    license="cc-by-4.0",
    generator="DeepSeek-V3.2 (MIT), GLM-4.6 (MIT), GPT-OSS-120B (Apache-2.0), per row (metadata.sdg_model)",
    attribution="NVIDIA, Nemotron-SFT-Agentic-v2 (CC BY 4.0).",
    notes="tool_calling subset only; seeds glaive, ultra_tools, api_bank, when2call, auto_tools excluded",
)
GENERATORS = {"DeepSeek-v3.2", "GLM-4.6", "GPT-OSS-120B"}
SEEDS = {"tool_eyes", "xlam", "xlam_tools", "missing_func"}
SEED_PREFIXES = ("custom_",)
TOUCAN = "Agent-Ark/Toucan-1.5M"
TYPES = {"number": (int, float), "integer": (int,), "boolean": (bool,), "string": (str,), "array": (list,),
         "object": (dict,)}  # fmt: skip


def seed_ok(source: str, toucan: bool) -> bool:
    return source in SEEDS or source.startswith(SEED_PREFIXES) or (toucan and source == TOUCAN)


def args_ok(rec: dict) -> bool:
    """Every call's arguments agree with its tool's schema (types of declared properties; no unknown argument
    when the schema forbids them)."""
    tools = {t["function"]["name"]: t["function"].get("parameters") or {} for t in rec.get("tools") or []}
    for m in rec["messages"]:
        for c in m.get("tool_calls") or []:
            fn = c["function"]
            params = tools.get(fn["name"]) or {}
            props = params.get("properties") or {}
            for k, v in fn["arguments"].items():
                if k not in props:
                    if params.get("additionalProperties") is False:
                        return False
                    continue
                want = props[k].get("type") if isinstance(props[k], dict) else None
                if isinstance(want, str) and want in TYPES:
                    ok = isinstance(v, TYPES[want]) and not (want in ("number", "integer") and isinstance(v, bool))
                    if not ok:
                        return False
            missing = [r for r in params.get("required") or [] if r not in fn["arguments"]]
            if missing:
                return False
    return True


def convert(row: dict, toucan: bool) -> list[dict] | str:
    from birds.synth import open_more_v2 as M

    md = row.get("metadata") or {}
    if md.get("sdg_model") not in GENERATORS:
        return "generator_not_allowed"
    if not seed_ok(str(md.get("source") or ""), toucan):
        return f"seed_{md.get('source')}"
    if row.get("filter_reason"):
        return "flagged_by_upstream"
    errs = sum(
        "Invalid tool call" in str(m.get("content") or "") for m in row.get("messages") or [] if m.get("role") == "tool"
    )
    if errs >= 2:
        return "env_error_loop"  # the simulated tool keeps refusing calls (often against its own schema)
    out = M.conv_agentic_v1(row)
    if isinstance(out, str):
        return out
    recs = []
    for i, r in enumerate(out):
        if not args_ok(r):
            return "args_contradict_schema"
        uid = md.get("uuid") or ""
        r = {**r, "id": f"nemoagv2-{uid}" + (f"-{i}" if i else ""), "template": f"nemoagv2_{md.get('source')}"}
        recs.append(r)
    return recs


def rows(paths: list[str]):
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue  # a line cut by the byte range


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", nargs="+", required=True, help="tool_calling.jsonl samples (whole lines)")
    ap.add_argument("--limit", type=int, default=2500, help="records at most (seeded sample)")
    ap.add_argument("--toucan", action="store_true", help="also keep the Toucan-seeded rows (GPT-OSS-120B)")
    C.add_cli(ap)
    a = ap.parse_args(argv)
    seen, data = set(), []
    for r in rows(a.input):
        uid = (r.get("metadata") or {}).get("uuid")
        if uid and uid in seen:
            continue
        seen.add(uid)
        data.append(r)
    random.Random(a.seed).shuffle(data)
    why: collections.Counter = collections.Counter()

    def cands():
        n = 0
        for r in data:
            got = convert(r, a.toucan)
            if isinstance(got, str):
                why[got] += 1
                yield got
                continue
            for rec in got:
                if n >= a.limit:
                    return
                n += 1
                yield rec

    man = C.run(a, "nemotron_agentic_v2_tools", PROV, cands(), extra={"rows_read": len(data), "limit": a.limit,
                                                                       "toucan": a.toucan})  # fmt: skip
    print(
        json.dumps({k: man[k] for k in ("kept", "rejected", "audit", "tokens", "tasks")}, ensure_ascii=False, indent=1)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
