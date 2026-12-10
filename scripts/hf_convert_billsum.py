"""BillSum (FiscalNote/billsum, CC0-1.0) -> long-document summaries in English for the SFT mix.

US Congressional bills with the summaries written by the Congressional Research Service (human-written, public
domain; the dataset is CC0). One record = the bill pasted by the user with a request for a summary, and the CRS
summary, its short title turned into a bold lead, as the answer. English: the parity side of EUR-Lex-Sum (French
first).

Only the ``train`` split is converted: ``test`` and ``ca_test`` are a public summarisation benchmark and stay
evaluation material (never pass them).

What is kept (docs/data/candidates-2026-12-10.md, « BillSum »):

- the bill fits the context (``--max-ref-chars``, 20 000 by default: about 5 000 tokens);
- the bill's hard-wrapped lines are joined back into paragraphs (sections, enumerations kept on their own line);
  TeX quotes (````X''``) and HTML entities (``&quot;``) are repaired in both texts;
- faithfulness: a sentence of the summary that writes a year the bill does not carry is removed (the CRS
  summaries are sometimes updated after the bill), the record is dropped when less than 70 % is left;
- grounding: at least 75 % of the summary's content words appear in the bill (else the summary describes another
  version of it; about 5 % of the rows);
- ``--limit`` records at most (a seeded random sample: the proposed share of the mix is small).

    .venv/bin/python scripts/hf_convert_billsum.py --input <dl>/train-00000-of-00001.parquet --out <dir> \
        --bench-stats bench_stats.json --bench bench.jsonl --against <prod train.jsonl> --tokenizer tokenizer.json
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hf_convert_common as C  # noqa: E402

PROV = C.Provenance(
    source="billsum",
    repo="FiscalNote/billsum",
    revision="data/train-00000-of-00001.parquet (main)",
    license="cc0-1.0",
    generator="human (summaries by the Congressional Research Service); no model",
    attribution="Kornilova & Eidelman (2019), BillSum (CC0 1.0); US bills and CRS summaries are US public domain.",
    notes="train split only; test and ca_test kept for evaluation",
)
ASK = (
    "Summarize this bill: what it does, who it affects and what it changes in current law.",
    "Can you give me a clear summary of this legislative text? Keep it faithful to the text.",
    "I need a short briefing on this bill for a non-specialist. What does it provide?",
    "Write a summary of the following bill, section by section where it helps.",
)
MIN_COVERAGE = 0.75  # share of the summary's content words (5+ letters) found in the bill
YEAR = re.compile(r"\b(?:17|18|19|20)\d{2}\b")
NEW_PAR = re.compile(r"^(?:SEC(?:TION)?\.?\s|TITLE\s|Subtitle\s|\(\w{1,4}\)|``|[A-Z][A-Z ,.'-]{8,}$)")


def _h(*parts: object) -> int:
    return int(hashlib.sha1("\x1f".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def fix_quotes(t: str) -> str:
    return html.unescape(t).replace("``", "“").replace("''", "”")


def clean_bill(text: str) -> str:
    """Hard-wrapped bill text -> paragraphs: a line continues the previous one unless it opens a section, an
    enumeration item or follows a blank line."""
    out: list[str] = []
    blank = True
    for raw in fix_quotes(text).replace("\r", "").split("\n"):
        line = raw.strip()
        if not line:
            blank = True
            continue
        if blank or not out or NEW_PAR.match(line):
            out.append(line)
        else:
            out[-1] += " " + line
        blank = False
    return re.sub(r"[ \t]{2,}", " ", "\n".join(out)).strip()


def _sentences(par: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.;])\s+(?=[A-Z(])", par) if s.strip()]


def summary_answer(summary: str, bill: str) -> tuple[str, float] | str:
    s = re.sub(r"[ \t]+", " ", fix_quotes(summary).replace("\r", "")).strip()
    s = re.sub(r"(?<=[a-z)])\.(?=[A-Z][a-z])", ". ", s)  # « programs.Urges »
    words = re.findall(r"[a-z]{5,}", s.lower())
    low = bill.lower()
    if words and sum(w[:6] in low for w in words) / len(words) < MIN_COVERAGE:
        return "summary_not_grounded_in_bill"  # a summary of another version of the bill
    lead = ""
    short = re.search(r"may be cited as the \u201c([^\u201d]{4,160})\u201d", bill)
    if short and s.lower().startswith(short.group(1).lower() + " ") and not s.startswith(short.group(1) + " -"):
        lead, s = short.group(1), s[len(short.group(1)) :].lstrip(" -")
    m = (
        None
        if lead
        else re.match(r"^(.{6,160}?(?:Act|Resolution)(?: of \d{4})?)(?: -|\s+(?=This (?:bill|joint resolution)))\s*", s)
    )
    if m and m.group(1).lower() in low:
        lead, s = m.group(1), s[m.end() :]
    alt = re.match(r"^[Oo]r (?:the )?(.{2,80}?) - ", s) if lead else None
    if alt:  # « X Act or HELP Act - Amends … »
        lead, s = f"{lead} ({alt.group(1)})", s[alt.end() :]
    if s.startswith("TABLE OF CONTENTS"):
        return "omnibus_summary"  # a summary of several titles, each its own act
    pars, total, kept = [], 0, 0
    for par in re.split(r"\n\s*\n|\n", s):
        good = []
        for sent in _sentences(par.strip()):
            total += len(sent)
            if all(y in bill for y in YEAR.findall(sent)):
                good.append(sent)
                kept += len(sent)
        if good:
            pars.append(" ".join(good))
    share = kept / total if total else 0.0
    if share < 0.7:
        return "unfaithful_years"
    body = "\n\n".join(pars)
    if len(body) < 150:
        return "summary_too_short"
    if body[:1].islower():
        body = body[0].upper() + body[1:]
    return (f"**{lead}**\n\n{body}" if lead else body), share


def convert(row: dict, idx: int, max_ref_chars: int) -> dict | str:
    text, summary = str(row.get("text") or ""), str(row.get("summary") or "")
    if not (text.strip() and summary.strip()):
        return "empty"
    bill = clean_bill(text)
    if len(bill) > max_ref_chars:
        return "bill_too_long"
    got = summary_answer(summary, bill)
    if isinstance(got, str):
        return got
    answer, _ = got
    key = _h(text, summary)
    k = key % len(ASK)
    return {"id": f"billsum-{key:012x}", "lang": "en", "task": "doc_summary_long", "thinking": False,
            "messages": [{"role": "user", "content": f"{ASK[k]}\n\nHere is the text:\n\n{bill}"},
                         {"role": "assistant", "content": answer}],
            "template": f"billsum_ask{k}"}  # fmt: skip


def rows(path: str):
    import pyarrow.parquet as pq

    yield from pq.read_table(path, columns=["text", "summary", "title"]).to_pylist()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, help="data/train-*.parquet of FiscalNote/billsum")
    ap.add_argument("--max-ref-chars", type=int, default=20000)
    ap.add_argument("--limit", type=int, default=3000, help="random sample size (seeded)")
    C.add_cli(ap)
    a = ap.parse_args(argv)
    if not Path(a.input).name.startswith("train"):
        raise SystemExit("only the train split is converted (test and ca_test are evaluation material)")
    data = list(rows(a.input))
    random.Random(a.seed).shuffle(data)
    cands = (convert(r, i, a.max_ref_chars) for i, r in enumerate(data[: a.limit]))
    man = C.run(a, "billsum_en", PROV, cands, extra={"max_ref_chars": a.max_ref_chars, "limit": a.limit,
                                                      "train_rows": len(data)})  # fmt: skip
    print(json.dumps({k: man[k] for k in ("kept", "rejected", "audit", "tokens")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
