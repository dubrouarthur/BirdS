"""A local Bird for tests/e2e/tables.spec.js (live 04/12/2026, « il ne fait plus de tableau dans la conversation »): a
scripted model that fails the way the served one did, so the harness's answer is what the browser shows.
    .venv/bin/python tests/e2e/tables_server.py 9263 &

- « … tableau des métriques … et de leur intérêt »: the model first calls make_sheet with NO row (the live failure);
  the harness refuses it, and the model answers with a filled Markdown table in the chat;
- « Mets ce tableau dans un tableur »: make_sheet with the rows, then « Le tableur est prêt : [….xlsx](//) » (the
  dead link of the live answer);
- an edit of the open sheet (the SHEET_PATCH prompt): the whole table written again, three rows more."""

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

COLS = ["Métrique", "Intérêt"]
ROWS = [
    ["Loss d'entraînement", "Mesure l'écart entre les prédictions et les cibles sur les données vues"],
    ["Loss de validation", "Révèle le surapprentissage quand elle remonte alors que l'entraînement baisse"],
    ["Perplexité", "Exponentielle de la loss moyenne par token, lisible pour un modèle de langage"],
    ["Exactitude", "Part des prédictions justes, trompeuse si les classes sont déséquilibrées"],
]
MORE = [
    ["Score F1", "Équilibre précision et rappel, utile quand une classe est rare"],
    ["Norme du gradient", "Repère une explosion ou une disparition du gradient"],
    ["Taux d'apprentissage", "Vérifie que le planning (montée puis décroissance) se déroule comme prévu"],
]


def md(rows) -> str:
    return "\n".join(["| " + " | ".join(COLS) + " |", "|---|---|"] + ["| " + " | ".join(r) + " |" for r in rows])


def call(name: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


class Scripted(FakeClient):
    def generate(self, prompt, max_tokens, stop, *, on_token=None, think_limit=None, **kw):
        try:
            got = json.loads(prompt)
            msgs, think = got["messages"], bool(got.get("think"))
        except (ValueError, KeyError, TypeError):
            msgs, think = [], False
        last = msgs[-1] if msgs else {}
        users = [m for m in msgs if m.get("role") == "user"]
        ask = str(users[-1].get("content") or "") if users else ""
        tool_said = str(last.get("content") or "") if last.get("role") == "tool" else ""
        if "Écris le tableau complet mis à jour" in ask:
            out = "Trois métriques de plus.\n\n" + md(ROWS + MORE)
        elif "tableur" in ask.lower() and "[Canevas]" not in ask:
            out = ("Le tableur est prêt : [métriques-dentrainement-20261204-162931.xlsx](//) avec deux colonnes."
                   if tool_said else call("make_sheet", title="Métriques d'entraînement", columns=COLS, rows=ROWS))
        elif "métriques" in ask.lower() or "metriques" in ask.lower():
            out = ("Voici les principales métriques d'entraînement et ce que chacune vous apprend :\n\n" + md(ROWS)
                   if tool_said else call("make_sheet", title="Métriques d'entraînement et intérêt", columns=COLS,
                                          rows=[]))  # fmt: skip
        else:
            out = ""
        self.outputs = [("</think>\n\n" if think and out else "") + out]  # the browser asks for reflection
        return super().generate(prompt, max_tokens, stop, on_token=on_token, think_limit=think_limit, **kw)


backend = HarnessBackend(Scripted([]), _Tok(), kind="completions", model="bird-test")
app = create_app(settings(), server_backend=backend)
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
