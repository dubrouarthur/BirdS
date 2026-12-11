"""Serve the chat with two scripted models, Bird S 4B and Bird 35B, each priced with its own energy figures, to see
the Consommation panel and an answer's receipt in the real page (no model, no network):

    .venv/bin/python scripts/energy_35b_demo.py --port 9274 &
    BIRD_URL=http://127.0.0.1:9274/ SHOTS=docs/screenshots node scripts/energy_35b_shot.js

The scripted answers report fixed token counts (turn « B » of docs/measures/energy-35b-2026-12-10.md: 6 000 tokens
read, 4 000 of them from the prefix cache, 400 written), so the figures on screen can be checked by hand.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ANSWER = {
    "fr": "Voici une réponse de démonstration, écrite par un modèle scripté pour montrer la consommation d'un tour.",
    "en": "Here is a demonstration answer, written by a scripted model to show what one turn consumes.",
}


class Scripted:
    url = "http://scripted.invalid/v1/completions"

    def __init__(self, label: str):
        self.label = label

    def generate(self, prompt, max_tokens, stop, **kw):
        if kw.get("extra", {}).get("structured_outputs"):
            return {"text": "{}", "prompt_tokens": 300, "completion_tokens": 2, "busy_seconds": 0.3}
        text = ANSWER["en" if "Hello" in prompt or "Hi " in prompt else "fr"]
        # 6 000 read (4 000 cached), 400 written; the stream's time as an endpoint alone would take it (network incl.)
        return {"text": text, "prompt_tokens": 6000, "completion_tokens": 400, "cached_tokens": 4000,
                "busy_seconds": 2.0, "seconds": 2.0, "first_token_seconds": 0.3}  # fmt: skip


def main(argv=None) -> None:
    import uvicorn

    from birds.harness import models
    from birds.harness.template import TemplateTokenizer
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app, harness_config
    from birds.web.settings import Settings

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9274)
    a = ap.parse_args(argv)
    s = Settings(rate_limit=0)
    four = HarnessBackend(Scripted("4b"), TemplateTokenizer(), model="bird-s-4b", config=harness_config(s))
    four.model_key = "bird-s-4b"
    m = models.BIRD_35B
    big_llm = Scripted("35b")
    big_llm.model_spec = m
    cfg = {**harness_config(s), **m.config(), **models.energy_config(m)}
    big = HarnessBackend(big_llm, models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m)),
                         model="bird-35b", config=cfg, history_tokens=m.history_tokens,
                         msg_cap_tokens=m.history_msg_tokens)  # fmt: skip
    big.model_key = "bird-35b"
    app = create_app(s, server_backend=four)
    app.state.hosted.extra["bird-35b"] = big

    class Up:
        value = "ready"

        def get(self):
            return self.value

        def note(self, v):
            self.value = v

    app.state.hosted.status["bird-35b"] = Up()
    print(f"energy demo http://127.0.0.1:{a.port}")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
