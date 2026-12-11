"""Serve the console with three scripted models (Bird S 4B, Bird 35B, Bird 35B Fast) to see « Système d'agent par
modèle » in the real page (docs/MODELS.md § 3 bis, docs/ADMIN.md). No model, no network, no database (the console's
choice stays in this process).

    .venv/bin/python scripts/agent_systems_demo.py --port 9276 &
    BIRD_URL=http://127.0.0.1:9276/ SHOTS=docs/screenshots node scripts/agent_systems_shot.js
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CODE = "agent-systems-demo-code"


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
    ap.add_argument("--port", type=int, default=9276)
    a = ap.parse_args(argv)
    s = Settings(rate_limit=0, admin_code=CODE, accounts=False)
    four = HarnessBackend(Scripted(), TemplateTokenizer(), model="bird-s-4b", config=harness_config(s))
    four.model_key = "bird-s-4b"
    app = create_app(s, server_backend=four)

    class Ready:
        value, since = "ready", None

        def get(self):
            return self.value

        def note(self, v):
            pass

    # Bird 35B Fast with the context its deployment says it serves; Bird 35B left without an endpoint
    m = models.BIRD_35B_FAST
    llm = Scripted()
    llm.model_spec, llm.route = m, m.route
    fast = HarnessBackend(llm, models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m)),
                          model=m.key, config={**harness_config(s), **m.config(), "context_tokens": 32768})  # fmt: skip
    fast.model_key, fast.served_context = m.key, 32768
    app.state.hosted.extra[m.key] = fast
    app.state.hosted.status[m.key] = Ready()
    print(f"agent systems demo http://127.0.0.1:{a.port} (admin code {CODE})")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
