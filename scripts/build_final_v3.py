"""Final v3 = final v2 - judge drops - cheap filters (review findings) + gen5 DPO pairs. No generation.

Usage: .venv/bin/python scripts/build_final_v3.py <dir holding final_v2/, gen5/out/ and final_v3/>"""

import collections
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from birds.synth import final_v2 as fv

S = sys.argv[1]
V2, OUT, G = f"{S}/final_v2", f"{S}/final_v3", f"{S}/gen5/out"
drop = set(open(f"{G}/judge/drop.txt").read().split())
REFUSAL = re.compile(
    r"\b(I'?m sorry, but I can(?:'|no)t|I cannot (?:help|translate|assist|provide)|As an AI (?:language )?model|I am unable to (?:translate|assist))",
    re.I,
)
IDENT = re.compile(
    r"\b(Open ?Assistant|ChatGPT|OpenAI|GPT-4|GPT-3\.5|Claude|Anthropic|Gemini|LLaMA|Llama ?[23]|Mistral AI|Qwen|DeepSeek|Nemotron)\b"
)
FENCELESS = re.compile(
    r"(?m)^(python|javascript|java|bash|sql|cpp|c\+\+|json|html|css)\s*\n(?:(?:def |import |class |from |for |if |print\(|function |const |let |var |SELECT |#include|<))"
)
MCQ = re.compile(r"'\]|\[\s*'")


def why(rec):
    if fv.keys(rec)[0] in drop:
        return "judge"
    for m in rec["messages"]:
        if m["role"] != "assistant":
            continue
        c = m.get("content") or ""
        if rec.get("lang") == "fr" and REFUSAL.search(c):  # English refusals are legit safety data in English records
            return "english_refusal"
        if IDENT.search(c) and "bird" not in rec.get("source", "").lower():
            return "other_identity"
        if "```" not in c and FENCELESS.search(c):
            return "code_fence_lost"
    if (
        rec.get("lang") == "fr"
        and "multiple" in json.dumps(rec.get("task", "")).lower()
        and MCQ.search(json.dumps(rec["messages"], ensure_ascii=False))
    ):
        return "mcq_broken"
    return None


rej = collections.Counter()
by_src = collections.Counter()
kept = 0
with open(f"{OUT}/sft/train.jsonl", "w") as out:
    for line in open(f"{V2}/sft/train.jsonl"):
        rec = json.loads(line)
        r = why(rec)
        if r:
            rej[r] += 1
            by_src[(r, rec.get("source"))] += 1
            continue
        out.write(line)
        kept += 1
for f in ("eval.jsonl", "eval_templates.jsonl"):
    open(f"{OUT}/sft/{f}", "w").write(open(f"{V2}/sft/{f}").read())


# DPO: v2 + gen5, no prompt shared with any dev pair or SFT eval, ≤ 6 pairs per prompt
def pkey(p):
    return hashlib.sha1(
        json.dumps([m for m in p["prompt"] if m["role"] != "system"], ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


# every gen5 preference run (dpo = first teacher, dpo_q / dpo_d = later runs with other teachers), in a fixed order
GEN_DPO = [d for d in (f"{G}/dpo", f"{G}/dpo_q", f"{G}/dpo_d") if os.path.exists(f"{d}/pairs_train.jsonl")]
dev = [json.loads(ln) for f in [f"{V2}/dpo/pairs_dev.jsonl"] + [f"{d}/pairs_dev.jsonl" for d in GEN_DPO] for ln in open(f)]
devk = {pkey(p) for p in dev}
evalfu = {fv.contam_gate.fold(fv.first_user(json.loads(ln))) for ln in open(f"{V2}/sft/eval.jsonl")}
per = collections.Counter()
dpo_rej = collections.Counter()
ntrain = 0
seen = set()
with open(f"{OUT}/dpo/pairs_train.jsonl", "w") as out:
    for f in [f"{V2}/dpo/pairs_train.jsonl"] + [f"{d}/pairs_train.jsonl" for d in GEN_DPO]:
        for ln in open(f):
            p = json.loads(ln)
            k = pkey(p)
            fu = fv.contam_gate.fold(next((m["content"] for m in p["prompt"] if m["role"] == "user"), ""))
            sig = k + hashlib.sha1(json.dumps([p["chosen"], p["rejected"]], ensure_ascii=False).encode()).hexdigest()
            if k in devk:
                dpo_rej["dev_prompt"] += 1
                continue
            if fu in evalfu:
                dpo_rej["sft_eval_prompt"] += 1
                continue
            if sig in seen:
                dpo_rej["duplicate"] += 1
                continue
            if per[k] >= 6:
                dpo_rej["cap6"] += 1
                continue
            per[k] += 1
            seen.add(sig)
            out.write(ln)
            ntrain += 1
with open(f"{OUT}/dpo/pairs_dev.jsonl", "w") as out:
    for p in dev:
        out.write(json.dumps(p, ensure_ascii=False) + "\n")
man = {
    "version": "final_v3-1",
    "base": "final_v2 (final_v2-7)",
    "sft_train": kept,
    "sft_rejected": dict(rej),
    "sft_rejected_top_sources": {f"{a}|{b}": n for (a, b), n in by_src.most_common(25)},
    "dpo_sources": [os.path.relpath(d, S) for d in GEN_DPO],
    "dpo_train": ntrain,
    "dpo_dev": len(dev),
    "dpo_rejected": dict(dpo_rej),
}
json.dump(man, open(f"{OUT}/manifest.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(man, ensure_ascii=False, indent=1))
