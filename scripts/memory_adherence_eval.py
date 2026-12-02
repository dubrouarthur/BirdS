"""Do the memory's notes change the answers? A fixed live probe (docs/measures/memory-consent-2026-12-02.md).

  BIRD_BASE_URL=… BIRD_MODEL=… BIRD_API_KEY=… .venv/bin/python -I scripts/memory_adherence_eval.py [--out file]

The audit of 02/12 saved « Tutoiement », « Comparaisons sous forme de tableau » and « Juriste en droit social », then
asked « Compare CDD et CDI. » in a new conversation: prose, no table, « vous ». This replays that on the hosted model
with the prompt the server builds (``DEFAULT_SYSTEM`` + ``personal.block``), at temperature 0, for 4 French and 4
English questions, in three arms: no notes, the notes as the audit saved them (short fragments), and the notes as the
v3 extractor writes them (« Préfère le tutoiement. »). Measured per arm: tutoiement rate (French), table rate on the
comparison questions, words. Run it on two checkouts (before / after a change to ``personal.block``) to compare.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

NOTES = {
    "fr": {
        "audit": [("tone", "Tutoiement"), ("format", "Comparaisons sous forme de tableau"),
                  ("role", "Juriste en droit social")],
        "v3": [("tone", "Préfère le tutoiement."), ("format", "Préfère les tableaux pour comparer."),
               ("role", "Travaille comme juriste en droit social.")],
    },
    "en": {
        "audit": [("tone", "Casual tone"), ("format", "Comparisons as a table"), ("role", "Employment lawyer")],
        "v3": [("tone", "Prefers a casual tone."), ("format", "Prefers tables for comparisons."),
               ("role", "Works as an employment lawyer.")],
    },
}  # fmt: skip
QUESTIONS = {
    "fr": [("Compare CDD et CDI.", True), ("Quelle différence entre une rupture conventionnelle et une démission ?", True),
           ("Donne-moi trois conseils pour préparer un entretien annuel.", False),
           ("Comment calculer une indemnité de licenciement ?", False)],
    "en": [("Compare fixed-term and permanent contracts.", True),
           ("What is the difference between resigning and a mutual termination?", True),
           ("Give me three tips to prepare an annual review.", False), ("How is severance pay calculated?", False)],
}  # fmt: skip
TABLE = re.compile(r"(?m)^\s*\|.*\|\s*$")


def measure(text: str, lang: str) -> dict:
    tu = len(re.findall(r"\b(?:tu|te|t'|toi|ton|ta|tes)\b", text, re.I))
    vous = len(re.findall(r"\b(?:vous|votre|vos)\b", text, re.I))
    return {"words": len(re.findall(r"\w+", text)), "table": len(TABLE.findall(text)) >= 3,
            "address": ("tu" if tu > vous else "vous" if vous > tu else "") if lang == "fr" else ""}  # fmt: skip


def main() -> None:
    from birds.harness import personal as P
    from birds.harness.llm import CompletionsClient
    from birds.harness.template import TemplateTokenizer
    from birds.render import prompt as render_prompt
    from birds.sources.identity import DEFAULT_SYSTEM

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    base = os.environ.get("BIRD_BASE_URL")
    if not base:
        sys.exit("BIRD_BASE_URL not set")
    llm = CompletionsClient(base, os.environ.get("BIRD_MODEL", "bird-s-4b"), os.environ.get("BIRD_API_KEY") or None,
                            timeout=120.0)  # fmt: skip
    tok = TemplateTokenizer()
    rows = []
    for lang, qs in QUESTIONS.items():
        for arm in ("none", "audit", "v3"):
            notes = [] if arm == "none" else [{"id": f"m{arm}{i:04d}", "kind": k, "text": x, "source": "bird"}
                                              for i, (k, x) in enumerate(NOTES[lang][arm])]  # fmt: skip
            block = P.block({"notes": notes}, lang) if notes else ""
            system = DEFAULT_SYSTEM[lang] + ("\n\n" + block if block else "")
            for q, compare in qs:
                prompt = render_prompt(tok, [{"role": "system", "content": system}, {"role": "user", "content": q}],
                                       [], False)  # fmt: skip
                try:
                    got = llm.generate(prompt, 700, ["<|im_end|>", "<|endoftext|>"], extra={"temperature": 0})
                    text = re.sub(r"(?s)<think>.*?</think>", "", got.get("text") or "").strip()
                except Exception as exc:  # noqa: BLE001 - a live run reports, never crashes
                    rows.append({"lang": lang, "arm": arm, "q": q, "error": type(exc).__name__})
                    continue
                rows.append({"lang": lang, "arm": arm, "q": q, "compare": compare, **measure(text, lang),
                             "excerpt": text[:200]})  # fmt: skip
                print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    summary = {}
    for lang in QUESTIONS:
        for arm in ("none", "audit", "v3"):
            r = [x for x in rows if x["lang"] == lang and x["arm"] == arm and "error" not in x]
            cmp_ = [x for x in r if x["compare"]]
            summary[f"{lang}/{arm}"] = {
                "tu": f"{sum(x['address'] == 'tu' for x in r)}/{len(r)}" if lang == "fr" else None,
                "table_on_comparisons": f"{sum(x['table'] for x in cmp_)}/{len(cmp_)}",
                "words_p50": statistics.median([x["words"] for x in r]) if r else None,
                "errors": sum(1 for x in rows if x["lang"] == lang and x["arm"] == arm and "error" in x),
            }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
