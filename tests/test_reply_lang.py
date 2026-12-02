"""Bird answers in the language the person writes in, not the interface's (owner's report, 02/12/2026: an English
interface, « Fais une présentation sur Gérard Larcher… » then « ajoute des images », harness sentences in English).

The conversation's language is decided by the server from the person's words (birds/harness/lang.py), sent to the
app (``conv_lang`` of the ``user`` event) and sent back (``conv_lang``): the persona stays the same within a conversation."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from birds.harness import FakeClient
from birds.harness.lang import first_lang, guess
from birds.web import canvas_web, crew_web
from birds.web.backends import HarnessBackend, conv_lang, decided_lang, pin_lang, run_lang, turn_lang
from birds.web.server import create_app
from birds.web.settings import Settings

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_reply_lang as B  # noqa: E402

OWNER_1 = "Fais une présentation sur Gérard Larcher, président du Sénat"
OWNER_2 = "ajoute des images"


@pytest.mark.parametrize(
    "text,want",
    [
        (OWNER_1, "fr"),
        ("Fais une présentation sur Gérard Larcher", "fr"),
        ("merci", "fr"),
        ("fais une presentation sur la tour eiffel", "fr"),  # no accent
        ("Make a deck about the Élysée palace and its history", "en"),  # French names in English text
        ("Who is Gérard Larcher, the president of the French Sénat?", "en"),
        ("Traduis ce texte : The quick brown fox jumps over the lazy dog, and the dog does not care.", "fr"),
        ("Résume ce mail :\nDear team,\nPlease find the final report attached. We will discuss it on Monday.", "fr"),
        ("Que veut dire « the elephant in the room » ?", "fr"),  # the quoted words are not the person's
        ("pourquoi ce code plante ?\n```js\nconst the = this.is.and.for;\n```", "fr"),  # nor the code
        ("Gérard Larcher", None),  # a name says nothing
        ("ok", None),
        ("https://www.senat.fr/", None),
    ],
)
def test_guess(text, want):
    assert guess(text) == want


def test_the_interface_is_only_the_fallback():
    assert first_lang("ok", "en") == "en" and first_lang("ok", "fr") == "fr"
    assert first_lang(OWNER_1, "en") == "fr" and first_lang("Hello", "fr") == "en"


def test_the_conversation_language_is_read_in_the_first_message_and_then_kept():
    first = [{"role": "user", "content": OWNER_1}]
    assert pin_lang(None, first, "en") == "fr"
    assert pin_lang("en", first, "en") == "fr"  # an older app pinned the interface's language: not a decision
    assert decided_lang(None, [{"role": "user", "content": "ok"}], "en") is None  # nothing said yet: no event
    two = [*first, {"role": "assistant", "content": "…"}, {"role": "user", "content": "Now in English please, thanks"}]
    assert pin_lang("fr", two, "en") == "fr"  # a pin is kept: the persona never changes
    named = [{"role": "user", "content": "Gérard Larcher"}, {"role": "assistant", "content": "…"},
             {"role": "user", "content": "qui est-ce ?"}]  # fmt: skip
    assert pin_lang(None, named, "en") == "fr"  # the first message that says it decides


def test_owner_case_short_french_follow_up_stays_french():
    ui = "en"
    r1 = SimpleNamespace(conv_lang=None, messages=[{"role": "user", "content": OWNER_1}], lang=ui)
    c1 = conv_lang(r1)
    assert (c1, turn_lang(r1, c1)) == ("fr", "fr")
    history = [*r1.messages, {"role": "assistant", "content": "Voici la présentation."},
               {"role": "user", "content": OWNER_2}]  # fmt: skip
    r2 = SimpleNamespace(conv_lang=decided_lang(None, r1.messages, ui), messages=history, lang=ui)
    c2 = conv_lang(r2)
    assert (c2, turn_lang(r2, c2)) == ("fr", "fr")
    # a clear switch still switches this run (the persona stays French)
    r3 = SimpleNamespace(conv_lang="fr", messages=[*history, {"role": "assistant", "content": "…"},
                         {"role": "user", "content": "Now please write the same summary in English for the team"}],
                         lang=ui)  # fmt: skip
    assert (conv_lang(r3), turn_lang(r3, conv_lang(r3))) == ("fr", "en")


def test_a_text_handed_over_in_the_other_language_keeps_the_conversation_language():
    mail = ("Résume ce mail :\nDear team, please find the report attached. We will discuss it with the board on "
            "Monday and I would like each of you to read it before then.")  # fmt: skip
    assert run_lang(mail, "fr") == "fr"
    assert run_lang("Now please write the same summary in English for the team, and make it shorter", "fr") == "en"


def test_bench_fixed_set():
    """scripts/bench_reply_lang.py: the numbers of docs/measures/reply-language-2026-12-02.md, never lower."""
    after = B.measure("after")
    assert after["ok"] >= 240 and after["total"] >= 242
    assert all(v["persona_changes"] == 0 for v in after["by_ui"].values())
    assert after["ok"] > B.measure("before")["ok"]


class _Tok:
    def apply_chat_template(self, messages, tools=None, **_):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages})


def _sse(r):
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


def test_api_owner_case_english_interface_french_person(monkeypatch):
    """Through /api/chat: the interface in English, the person writes French. The user event says conv_lang « fr »;
    the persona is French on both turns; the canvas, the team and the harness get « fr »; no « write in English »."""
    seen = []

    def plan_for(request, words, lang, *a, **k):
        seen.append(("canvas", lang))
        return None

    def run_crew(agent, decision, request, ctx, **kw):
        seen.append(("crew", kw["lang"]))
        return None

    monkeypatch.setattr(canvas_web, "plan_for", plan_for)
    monkeypatch.setattr(crew_web, "run_crew", run_crew)
    llm = FakeClient(["Voici une présentation sur Gérard Larcher."] * 6)
    app = create_app(Settings(rate_limit=0), server_backend=HarnessBackend(llm, _Tok()))
    with TestClient(app) as c:
        r1 = c.post("/api/chat", json={"messages": [{"role": "user", "content": OWNER_1}], "lang": "en"})
        ev1 = _sse(r1)
        langs = [e.get("conv_lang") for e in ev1 if e.get("type") == "user"]
        assert langs == ["fr"]
        n1 = len(llm.prompts)
        r2 = c.post("/api/chat", json={
            "messages": [{"role": "user", "content": OWNER_1},
                         {"role": "assistant", "content": "Voici une présentation sur Gérard Larcher."},
                         {"role": "user", "content": OWNER_2}],
            "lang": "en", "conv_lang": langs[0]})  # fmt: skip
        ev2 = _sse(r2)
    assert [e.get("conv_lang") for e in ev2 if e.get("type") == "user"] == ["fr"]
    for p in llm.prompts[:1] + llm.prompts[n1 : n1 + 1]:
        assert json.loads(p)["messages"][0]["content"].startswith("Tu es Bird")
    assert not any("write your whole answer in English" in p for p in llm.prompts)
    assert seen and all(lang == "fr" for _, lang in seen)
    answers = [e for e in ev2 if e.get("type") == "answer"]
    assert answers and "Voici" in answers[0]["content"]
