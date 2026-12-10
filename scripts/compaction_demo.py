"""Serve the chat with a scripted model and a small history budget, to see « Contexte résumé » in the real page (no
model, no network): after a few long turns the window drops the first ones, the scripted model returns the facts of
the dropped block (checked by birds/harness/compaction.py like any model output) and the last answer shows the note.

    .venv/bin/python scripts/compaction_demo.py --port 9273 &
    BIRD_URL=http://127.0.0.1:9273/ SHOTS=docs/screenshots node scripts/compaction_ui_shot.js
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ANSWER = (
    "Voici une proposition détaillée pour cette étape, avec les points à vérifier, les délais à prévoir et une "
    "solution de repli si besoin. " * 6
).strip()


class Scripted:
    """The facts call: the person's figures of turn 1, as a model would restate them; any other call: an answer."""

    router_structured = "structured_outputs"
    url = "http://scripted.invalid/v1/completions"

    def generate(self, prompt, max_tokens, stop, **kw):
        if "Ces tours vont sortir du contexte" in prompt or "These turns are leaving the context" in prompt:
            first = re.search(r"Tour 1 — Personne : (.*)", prompt.rsplit("<|im_start|>user", 1)[-1])
            facts = []
            if first and "1 450" in first.group(1):
                facts = [{"turn": 1, "fact": "Voyage à Lisbonne avec sa sœur, du 14 au 19 mars."},
                         {"turn": 1, "fact": "Budget total de 1 450 euros pour les deux, à ne pas dépasser."}]  # fmt: skip
            text = json.dumps({"facts": facts}, ensure_ascii=False)
        elif kw.get("extra", {}).get("structured_outputs"):
            text = "{}"  # a routing question: nothing to say, the harness's own defaults apply
        else:
            text = ANSWER
        return {"text": text, "prompt_tokens": len(prompt) // 4, "completion_tokens": len(text) // 4}


def main(argv=None) -> None:
    import uvicorn

    from birds.harness.template import TemplateTokenizer
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9273)
    a = ap.parse_args(argv)
    backend = HarnessBackend(Scripted(), TemplateTokenizer(), model="bird-demo-compaction", history_tokens=700)
    app = create_app(Settings(rate_limit=0), server_backend=backend)
    print(f"compaction demo http://127.0.0.1:{a.port}")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
