"""Serve the chat on the persistence eval's recorded worlds, to see the retry ladder in the real page (no model, no
network): the scripted model of scripts/persist_eval.py gives up after its first weak attempt, the harness tries
again, and « Ce que Bird a fait » shows each new try.

    .venv/bin/python scripts/persist_demo.py --port 9271 &
    BIRD_URL=http://127.0.0.1:9271/ SHOTS=docs/screenshots node scripts/persist_ui_shot.js

Asks it knows: those of bench/persist_eval/cases.json (« audiences de la Star Academy 2025 », « qui était
maradonna », …). The worlds are fixtures on .test domains, labelled as such in the cases file.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import persist_eval as E  # noqa: E402


class _Router:
    """One scripted model per case, picked by the user's message."""

    def __init__(self, cases: list[dict]):
        self.cases = {E.fold(c["ask"]): c for c in cases}
        self.models: dict[str, E.ScriptedModel] = {}

    def _case(self, prompt: str) -> dict | None:
        try:
            msgs = json.loads(prompt)["messages"]
        except ValueError:
            return None
        user = E.fold(" ".join(str(m.get("content") or "") for m in msgs if m.get("role") == "user"))
        # the page adds its own lines (date, settings) around the words typed: the case whose ask is in there
        hits = [c for k, c in self.cases.items() if k and k in user]
        if not hits:
            print("persist demo: no case for", user[:200], file=sys.stderr)
        return max(hits, key=lambda c: len(c["ask"])) if hits else None

    def generate(self, prompt, max_tokens, stop, **kw):
        case = self._case(prompt)
        if case is None:
            return {"text": "Démo de persistance : posez une des questions du jeu fixe.", "completion_tokens": 8}
        m = self.models.setdefault(case["id"], E.ScriptedModel(case))
        E._patch_entity(case.get("entity") or {})
        world.search_of(case)
        out = m.generate(prompt, max_tokens, stop, **kw)
        if json.loads(prompt).get("think"):  # the page's « Réflexion »: an empty reasoning, then the scripted output
            out = {**out, "text": "</think>\n\n" + out["text"]}
        return out


class Tok(E.Tok):
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        names = [t["function"]["name"] for t in tools or []]
        return json.dumps({"tools": names, "think": bool(enable_thinking), "messages": messages}, ensure_ascii=False)


class _World:
    """The search and the pages of the case being played."""

    name, label = "recorded", "Recorded"

    def __init__(self):
        self.current = E.RecordedSearch([])
        self.pages: dict[str, str] = {}

    def search_of(self, case: dict) -> None:
        if self.current.world is not case.get("search"):
            self.current = E.RecordedSearch(case.get("search") or [])
            self.pages.clear()
            self.pages.update(case.get("pages") or {})

    def search(self, query, n, lang=None, **kw):
        return self.current.search(query, n, lang)


world = _World()


def main(argv=None) -> None:
    import httpx
    import uvicorn

    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9271)
    a = ap.parse_args(argv)
    E._patch_dns()
    cases = json.loads(E.CASES.read_text(encoding="utf-8"))["cases"]
    for c in cases:  # the off-topic page of the first search, so that reading it shows as a normal step
        if c["id"] == "B1":
            c.setdefault("pages", {})["https://tele.test/star-candidats"] = (
                "<html><body><h1>Star Academy 2025 : les candidats</h1><p>Découvrez les élèves de la nouvelle "
                "promotion du château.</p></body></html>")  # fmt: skip
    backend = HarnessBackend(_Router(cases), Tok(), model="bird-demo-persist", search=world,
                             http=httpx.Client(transport=E._transport(world.pages)))  # fmt: skip
    app = create_app(Settings(), server_backend=backend)
    print(f"persistence demo http://127.0.0.1:{a.port}")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
