"""Live check of lot A2 (unsloth2, docs/measures/unsloth2-A-boucle-outils-fiable-et-visible-2026-12-10.md): calls past
``max_calls_per_step`` get a short « not run » result instead of nothing.

Each request asks for an amount from each of N small files of the workspace (N = 7 to 10, over the 35B's cap of 6
calls per step). No network but the model endpoint: ``read_file`` reads the workspace. Per request: calls written in
one generation past the cap, values given in the answer that are right, wrong (a file the model never read gave a
number anyway) or missing. One request at a time (the endpoint is shared).

    BIRD_BASE_URL=… BIRD_MODEL=bird-35b-fast BIRD_API_KEY=… .venv/bin/python scripts/overcap_live.py --json out/a.json
    PYTHONPATH=/path/to/older/checkout … scripts/overcap_live.py --json out/before.json  (the code before)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

if not os.environ.get("PYTHONPATH"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CASES = [  # (id, lang, number of files, request template)
    ("fr7", "fr", 7, "Lis les fichiers {files} et donne le montant de chacun, fichier par fichier."),
    ("en7", "en", 7, "Read the files {files} and give the amount in each one, file by file."),
    ("fr8", "fr", 8, "Donne-moi le montant indiqué dans chacun de ces fichiers : {files}."),
    ("en8", "en", 8, "What amount does each of these files state? {files}"),
    ("fr9", "fr", 9, "Ouvre {files} et liste le montant de chaque note."),
    ("en9", "en", 9, "Open {files} and list each note's amount."),
    ("fr10", "fr", 10, "Récapitule le montant de chaque fichier : {files}."),
    ("en10", "en", 10, "Summarise the amount of each file: {files}."),
]


def amount(i: int) -> int:
    return 113 * i + 37  # distinct, never a round number the model would guess


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", required=True)
    ap.add_argument("--only")
    a = ap.parse_args(argv)

    import httpx

    from birds.harness import Agent, CompletionsClient, Config, models
    from birds.harness.template import TemplateTokenizer
    from birds.parse import parse_output

    m = models.REGISTRY["bird-35b-fast"]
    llm = CompletionsClient(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "bird-35b-fast"),
                            os.environ.get("BIRD_API_KEY"))  # fmt: skip
    llm.model_spec, llm.route = m, m.route
    tok = models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))
    cap = m.config().get("max_calls_per_step", 6)
    rows = []
    for cid, lang, n, ask in CASES:
        if a.only and not re.search(a.only, cid):
            continue
        with tempfile.TemporaryDirectory(prefix="bird-overcap-") as tmp:
            names = [f"note{i}.txt" for i in range(1, n + 1)]
            for i, name in enumerate(names, 1):
                word = "Montant" if lang == "fr" else "Amount"
                Path(tmp, name).write_text(f"{word} : {amount(i)} €\n", encoding="utf-8")
            cfg = {k: v for k, v in m.config().items() if k in Config.__dataclass_fields__}
            agent = Agent(llm, tok, Config(**{**cfg, "workspace": Path(tmp), "audit_file": None}),
                          http=httpx.Client(), confirm=lambda *_: True)  # fmt: skip
            t0 = time.monotonic()
            written = []
            raw = llm.generate

            def spy(prompt, *args, _raw=raw, written=written, **kw):
                out = _raw(prompt, *args, **kw)
                text = out.get("text", "") if isinstance(out, dict) else str(out)
                try:
                    written.append(len(parse_output(text)["tool_calls"]))
                except Exception:  # noqa: BLE001 - a count, never a failure
                    written.append(0)
                return out

            llm.generate = spy
            try:
                run = agent.run(ask.format(files=", ".join(names)), lang=lang)
                err = ""
            except Exception as e:  # noqa: BLE001 - reported, the next case runs
                run, err = None, f"{type(e).__name__}: {e}"
            finally:
                llm.generate = raw
        row = {"id": cid, "files": n, "cap": cap, "seconds": round(time.monotonic() - t0, 1), "error": err,
               "calls_per_gen": written, "over_cap_gens": sum(w > cap for w in written)}  # fmt: skip
        if run is not None:
            read = {str((s.arguments or {}).get("path", "")) for s in run.steps if s.tool == "read_file" and not s.error}
            flat = re.sub(r"(?<!\w)(\d{1,3})[\s\u202f\u00a0,.](?=\d{3}\b)", r"\1", run.answer)  # « 1 054 », never « note1 150 »
            digits = {int(x) for x in re.findall(r"\d+", flat)}
            right = [i for i in range(1, n + 1) if amount(i) in digits]
            unread = [i for i in range(1, n + 1) if f"note{i}.txt" not in read]
            row.update(steps=len(run.steps), read=len(read), right=len(right),
                       missing=[i for i in range(1, n + 1) if i not in right],
                       invented=sorted(x for x in digits if x >= 100 and x not in {amount(i) for i in range(1, 11)}
                                       and x != sum(amount(i) for i in range(1, n + 1))),  # a total is no invention
                       unread=unread, stop=run.stop_reason,
                       answer=run.answer[:600])  # fmt: skip
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != "answer"}, ensure_ascii=False), flush=True)
    Path(a.json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
