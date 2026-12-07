"""A local Bird for tests/e2e/sheet_format.spec.js (« Ouvrir dans le tableur » on a table of an answer): a scripted
model that answers « ventes » with a Markdown table holding French numbers, percentages, euros and dates.
    .venv/bin/python tests/e2e/sheet_tables_server.py 9379 &
"""

import json
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from birds.harness.llm import FakeClient  # noqa: E402
from birds.web.backends import HarnessBackend  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from tests.test_web import _Tok, settings  # noqa: E402

TABLE = """Voici les ventes du trimestre par produit :

| Produit | Quantité | Part | Prix moyen | Dernière vente |
|---|---|---|---|---|
| Alpha | 1 234,5 | 12 % | 12,50 € | 03/01/2026 |
| Bêta | 2 000 | 3,5 % | 7 € | 04/01/2026 |
| Gamma | 15 | 84,5 % | 1 200,00 € | 05/01/2026 |
"""


class Scripted(FakeClient):
    def generate(self, prompt, max_tokens, stop, *, on_token=None, think_limit=None, **kw):
        try:
            got = json.loads(prompt)
            msgs, think = got["messages"], bool(got.get("think"))
        except (ValueError, KeyError, TypeError):
            msgs, think = [], False
        users = [m for m in msgs if m.get("role") == "user"]
        ask = str(users[-1].get("content") or "") if users else ""
        out = TABLE if "ventes" in ask.lower() else ""
        self.outputs = [("</think>\n\n" if think and out else "") + out]  # the browser asks for reflection
        return super().generate(prompt, max_tokens, stop, on_token=on_token, think_limit=think_limit, **kw)


backend = HarnessBackend(Scripted([]), _Tok(), kind="completions", model="bird-test")
app = create_app(settings(), server_backend=backend)
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
