"""Réflexion « auto » on small talk (audit of the chat systems, P1): « Bonjour, ça va ? » already skips the router; the
level call (reflexion.decide, up to 2.5 s, joined up to 4.25 s) was still made for a level the hint knows (Colibri).
Measured in docs/measures/chatsys-2026-12-02.md."""

from __future__ import annotations

import time
from pathlib import Path

from birds.harness import Agent
from birds.harness import reflexion as R
from birds.harness.config import Config
from birds.harness.llm import FakeClient


class Tok:
    def apply_chat_template(self, messages, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        return "\n".join(f"<{m['role']}>{m.get('content') or ''}" for m in messages) + "\n<assistant>"


class Timed(FakeClient):
    """A probeable endpoint: the level call takes ``delay`` seconds and is counted."""

    router_structured = "structured_outputs"
    url = "https://m.test/v1/completions"

    def __init__(self, delay=0.0):
        super().__init__(["Bonjour ! Je vais bien, merci."] * 4)
        self.delay, self.level_calls, self.router_calls = delay, 0, 0

    def generate(self, prompt, max_tokens, stop, **kw):
        if "combien Bird réfléchit" in prompt or "how long Bird thinks" in prompt:
            self.level_calls += 1
            time.sleep(self.delay)
            return {"text": R.decision_json("colibri"), "prompt_tokens": 300, "completion_tokens": 6, "seconds": 0.1}
        if '"modules"' in prompt:
            self.router_calls += 1
        return super().generate(prompt, max_tokens, stop, **kw)


def run(text, delay=0.0, history=None):
    llm = Timed(delay)
    cfg = Config(workspace=Path("/tmp"), audit_file=None)
    t0 = time.monotonic()
    r = Agent(llm, Tok(), cfg).run(text, history=history or [], reflexion="auto")
    return r, llm, time.monotonic() - t0


def test_small_talk_makes_no_level_call():
    for text in ("Bonjour, ça va ?", "merci !", "hi"):
        r, llm, _ = run(text)
        assert llm.level_calls == 0, text
        assert r.reflexion["level"] == "colibri" and r.reflexion["auto"] is True


def test_a_request_still_asks_the_model_for_its_level():
    _, llm, _ = run("analyse le marché du vélo en France et compare trois scénarios")
    assert llm.level_calls == 1


def test_small_talk_does_not_wait_for_the_level_call():
    # a slow level call (1.5 s) no longer sits before the answer of « Bonjour »
    _, _, took = run("Bonjour, ça va ?", delay=1.5)
    assert took < 1.0, took
