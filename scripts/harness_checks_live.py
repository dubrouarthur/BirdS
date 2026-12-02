"""Live A/B of the harness's own checks (harness pass 02/12/2026): the cases where a reminder replaced a good answer.

    BIRD_BASE_URL=… BIRD_MODEL=… .venv/bin/python scripts/harness_checks_live.py --json out/checks_after.json
    PYTHONPATH=/path/to/older/checkout .venv/bin/python scripts/harness_checks_live.py --json out/checks_before.json

One request at a time (the endpoint is shared). The web search fails as it does in a sandbox with no egress (the
answers then show whether a needless search was attempted); everything else is the harness as shipped, router on.
Per case: generations, resets sent to the page (with their reason), tool steps, time to the first visible token,
total seconds and the answer. Nothing is sent anywhere but the model endpoint.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

if not os.environ.get("PYTHONPATH"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

LOAN = "Calcule la mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %"
CASES = [  # (id, lang, request, history)
    ("help_fr", "fr", "j'ai besoin d'aide", None),
    ("help_en", "en", "help", None),
    ("charts_en", "en", "Can you make charts?", None),
    ("charts_fr", "fr", "Tu sais faire des graphiques ?", None),
    ("translate", "fr", "Traduis en anglais : « Je serai en retard de dix minutes, désolé. »", None),
    ("translate_en", "en", "Translate into French: « See you tomorrow at nine. »", None),
    ("translate_mail", "fr", "Traduis ce mail en anglais : « Bonjour Paul, je serai absent vendredi. Merci, Léa »",
     None),
    ("haiku", "fr", "écris un haïku sur l'automne", None),
    ("crepes", "fr", "recette de crêpes pour 10 personnes", None),
    ("names", "fr", "propose 10 noms pour une boulangerie", None),
    ("loan_followup", "fr", "non, plutôt sur 25 ans",
     [{"role": "user", "content": LOAN}, {"role": "assistant", "content": "Mensualité : 1 159,92 €."}]),
    ("pdf_question", "fr", "Tu peux lire un PDF si je te l'envoie ?", None),
    ("email_en", "en", "Draft an email to my manager asking for Friday off", None),
    ("hello", "fr", "Bonjour, ça va ?", None),
    ("thanks", "fr", "merci !", None),
]


class DownSearch:
    """The web as a sandbox sees it: every search fails."""

    def search(self, query, n=5, **kw):
        from birds.harness.guard import ToolError

        raise ToolError("Search unavailable (no network egress)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", required=True)
    ap.add_argument("--only")
    ap.add_argument("--repeats", type=int, default=1)
    a = ap.parse_args(argv)
    import re

    import httpx

    from birds.harness import Agent, CompletionsClient, Config
    from birds.harness.agent import Hooks
    from birds.harness.template import TemplateTokenizer

    base, model = os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "bird")
    llm = CompletionsClient(base, model, os.environ.get("BIRD_API_KEY"))
    rows = []
    for k in range(a.repeats):
        for cid, lang, text, hist in CASES:
            if a.only and not re.search(a.only, cid):
                continue
            seen = {"first": None, "resets": []}
            t0 = time.monotonic()

            def tok(_t, seen=seen, t0=t0):
                if seen["first"] is None and _t.strip():
                    seen["first"] = round(time.monotonic() - t0, 2)

            def reset(why="", seen=seen):
                seen["resets"].append(why)

            with tempfile.TemporaryDirectory(prefix="bird-checks-") as tmp:
                agent = Agent(llm, TemplateTokenizer(), Config(workspace=Path(tmp), audit_file=None),
                              search=DownSearch(), http=httpx.Client(), hooks=Hooks(on_token=tok, on_reset=reset))  # fmt: skip
                try:
                    run = agent.run(text, history=hist, lang=lang)
                    err = ""
                except Exception as e:  # noqa: BLE001 - reported, the next case runs
                    run, err = None, f"{type(e).__name__}: {e}"
            row = {"id": cid, "try": k, "seconds": round(time.monotonic() - t0, 2), "ttft": seen["first"],
                   "resets": seen["resets"], "error": err}  # fmt: skip
            if run is not None:
                gens = [u for u in run.usage if not u.get("kind")]
                row.update(gens=len(gens), router=[u.get("seconds") for u in run.usage if u.get("kind") == "router"],
                           steps=[(s.tool, bool(s.error)) for s in run.steps], answer=run.answer[:400],
                           widgets=[w.get("type") for w in run.widgets], drafts=len(run.drafts))  # fmt: skip
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    Path(a.json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
