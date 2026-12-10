"""Table questions for the retrain (docs/RETRAIN_V3.md): human-annotated question answering over financial tables.

Source: ``TableQAKit/Reasoning-Table`` (Hugging Face, Apache-2.0 card, arXiv 2506.01710), **only** the files of
``no_reason_sft_data/``: the original sets with their gold answers, no model-written reasoning. Kept: TAT-QA
(CC BY 4.0) and MultiHiertt (MIT). Left out: FinQA (MIT, but noisy gold labels), HiTab (C-UDA, a licence of its
own), WikiTableQuestions (CC BY-SA, share-alike), and from this collection WikiSQL (its targets are pseudo-SQL, not
answers) and TabFact (lemmatised claims), which do not make usable office examples.

The download is data: it is parsed, never executed. A record is the table and its text, the question, and the gold
answer as it is, after an explicit request for the value only (the model learns to be terse when asked,
not whenever it computes); nothing is computed or added here, so no figure can be invented. Thinking is off.

    .venv/bin/python -I scripts/tableqa_v3.py --src <dir with tatqa.json multihiertt.json> --out <file>
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import re
from pathlib import Path

SOURCE = "reasoning_table"
SETS = {  # set -> (upstream licence, records wanted, how the question is found)
    "tatqa": ("cc-by-4.0", 4200, re.compile(r"### Question:\n(?P<q>.+?)\n### Response", re.S)),
    "multihiertt": ("mit", 1600, re.compile(r"## The question:\n(?P<q>.+?)\n## The given tables:", re.S)),
}
UPSTREAM = {"tatqa": "NExTplusplus/TAT-QA (data CC BY 4.0)", "multihiertt": "psunlpgroup/MultiHiertt (MIT)"}
SYSTEM = ("You are Bird, the work assistant built by Bird Models. You are concise, candid and pragmatic: you get to the point, "
          "you say when you don't know, and you answer in the user's language.")  # birds.sources.identity.DEFAULT_SYSTEM["en"]
ASKS = ["{context}\n\nQuestion: {q}", "{context}\n\n{q}", "{q}\n\n{context}", "Here is the data:\n\n{context}\n\n{q}"]
# the short answer is what the person asked for: every request ends with one of these
ONLY = ["Answer with the value only.", "Just the answer, please, no explanation.", "Give only the final figure or phrase.",
        "Reply with the result alone.", "Only the answer, nothing else.", "Short answer only.", "No working needed, just the answer.",
        "Give me the value and nothing more."]  # fmt: skip


def context_of(set_name: str, human: str) -> str:
    """The table(s) and text of a prompt, without the instruction around them."""
    if set_name == "multihiertt":
        m = re.search(r"## The given tables:\n(?P<c>.+?)\n## Response", human, re.S)
        text = m.group("c") if m else ""
        text = re.sub(r"## Table Description:\n.*?(?=## Text:)", "", text, flags=re.S)  # sentences derived from the tables
        text = text.replace("## Text:", "Text:")
    else:
        a = min((i for i in (human.find("### pre_text:"), human.find("### Table:")) if i >= 0), default=-1)
        b = human.find("### Question:")
        text = human[a:b] if 0 <= a < b else ""
        for old, new in (("### pre_text:", "Text:"), ("### post_text:", "Text:"), ("### Table:", "Table:"), ("### table:", "Table:"),
                         ("### Text:", "Text:")):  # fmt: skip
            text = text.replace(old, new)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def convert(set_name: str, rows: list, rng: random.Random, max_chars: int, per_table: int) -> tuple[list[dict], dict]:
    lic, want, ask_re = SETS[set_name]
    st, out, seen, tables = collections.Counter(), [], set(), collections.Counter()
    order = list(range(len(rows)))
    rng.shuffle(order)
    for i in order:
        if len(out) >= want:
            break
        conv = rows[i].get("conversations") if isinstance(rows[i], dict) else None
        if not (isinstance(conv, list) and len(conv) == 2 and all(isinstance(m, dict) and isinstance(m.get("value"), str) for m in conv)):
            st["malformed"] += 1
            continue
        human, gold = conv[0]["value"], conv[1]["value"].strip()
        m = ask_re.search(human)
        ctx = context_of(set_name, human)
        if not m or not ctx or "|" not in ctx:
            st["no table or question"] += 1
            continue
        q = " ".join(m.group("q").split())
        a = gold[len("Answer:"):].strip() if gold.startswith("Answer:") else ""
        if not a or len(a) > 400 or "\n" in a:
            st["no gold answer"] += 1
            continue
        if len(ctx) > max_chars:
            st["table too long"] += 1
            continue
        key = hashlib.sha1((ctx[:400] + "|" + q.lower()).encode()).hexdigest()
        table = hashlib.sha1(ctx[:600].encode()).hexdigest()
        if key in seen:
            st["duplicate"] += 1
            continue
        if tables[table] >= per_table:
            st["same table"] += 1
            continue
        seen.add(key)
        tables[table] += 1
        q = q[0].upper() + q[1:]
        answer = a
        ask = rng.choice(ASKS).format(context=ctx, q=q) + "\n\n" + rng.choice(ONLY)
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": ask},
                {"role": "assistant", "content": answer}]  # fmt: skip
        out.append({"id": f"rt-{set_name}-{key[:12]}", "source": f"{SOURCE}_{set_name}", "license": lic, "lang": "en",
                    "task": "table_qa", "thinking": False, "tools": [], "messages": msgs, "template": f"rt_{set_name}"})  # fmt: skip
        st["kept"] += 1
    return out, dict(st)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", required=True, help="folder with <set>.json (the no_reason_sft_data files)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-chars", type=int, default=9000, help="longer tables and texts are left out (≈ 3 000 tokens)")
    ap.add_argument("--per-table", type=int, default=2, help="questions kept on one table")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    records, stats = [], {"dataset": "TableQAKit/Reasoning-Table", "files": "no_reason_sft_data/ only", "card_license": "apache-2.0",
                          "left_out": {"finqa": "noisy gold labels (a wrong one in three read)", "hitab": "C-UDA licence, not reviewed", "wikitq": "CC BY-SA 4.0 (share-alike)",
                                       "wikisql": "targets are pseudo-SQL, not answers", "tabfact": "lemmatised claims, true/false only"},
                          "sets": {}}  # fmt: skip
    for name in SETS:
        raw = Path(a.src, name + ".json").read_bytes()
        rows = json.loads(raw)
        recs, st = convert(name, rows if isinstance(rows, list) else [], rng, a.max_chars, a.per_table)
        records += recs
        stats["sets"][name] = {"upstream": UPSTREAM[name], "license": SETS[name][0], "rows": len(rows), **st,
                               "file_sha256": hashlib.sha256(raw).hexdigest()}  # fmt: skip
    rng.shuffle(records)
    Path(a.out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), "utf-8")
    Path(a.out).with_suffix(".stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(json.dumps(stats["sets"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
