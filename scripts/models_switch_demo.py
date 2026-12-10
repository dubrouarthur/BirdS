"""Serve the chat and the console with two scripted models (Bird S 4B, Bird 35B) to see the models switched on and
off in the real pages (docs/MODELS.md « Activer les modèles »): the console's « Modèles » tab, the model menu with a
model « En réserve », and « Bird est en bêta » when every model is off. No model, no network, no database (the
console's choice stays in this process).

    .venv/bin/python scripts/models_switch_demo.py --port 9275 --on bird-35b --big waking &
    BIRD_URL=http://127.0.0.1:9275/ SHOTS=docs/screenshots node scripts/models_switch_shot.js
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CODE = "models-switch-demo-code"


class Scripted:
    url = "http://scripted.invalid/v1/completions"

    def generate(self, prompt, max_tokens, stop, **kw):
        if kw.get("extra", {}).get("structured_outputs"):
            return {"text": "{}", "prompt_tokens": 300, "completion_tokens": 2}
        return {"text": "Réponse de démonstration.", "prompt_tokens": 600, "completion_tokens": 40}

    def status(self):
        return "ready"


def main(argv=None) -> None:
    import uvicorn

    from birds.harness import models
    from birds.harness.template import TemplateTokenizer
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app, harness_config
    from birds.web.settings import Settings

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9275)
    ap.add_argument("--on", default="bird-35b", help="BIRD_MODELS_ENABLED at start (« none » for none)")
    ap.add_argument("--big", default="waking", choices=("ready", "waking", "down"), help="Bird 35B's state")
    a = ap.parse_args(argv)
    s = Settings(rate_limit=0, admin_code=CODE, models_enabled=a.on, accounts=False)
    four = HarnessBackend(Scripted(), TemplateTokenizer(), model="bird-s-4b", config=harness_config(s))
    four.model_key = "bird-s-4b"
    m = models.BIRD_35B
    big_llm = Scripted()
    big_llm.model_spec = m
    big = HarnessBackend(big_llm, models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m)),
                         model="bird-35b", config={**harness_config(s), **m.config()})  # fmt: skip
    big.model_key = "bird-35b"
    app = create_app(s, server_backend=four)
    app.state.hosted.extra["bird-35b"] = big

    class Fixed:
        value, since = a.big, None

        def get(self):
            return self.value

        def note(self, v):
            pass  # the demo keeps its state

    app.state.hosted.status["bird-35b"] = Fixed()
    print(f"models switch demo http://127.0.0.1:{a.port} (admin code {CODE})")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
