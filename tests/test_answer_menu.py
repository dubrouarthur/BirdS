"""The answers' menu, server side (docs/UX.md § Menu des réponses).

« Refaire autrement »: a typed intent (``redo``) becomes the harness's own sentence at the end of the system message,
for that turn only, never the user's message; « Avec recherche web » puts a search in the run's checklist (the model is
reminded once to search), « Plus court » / « Plus détaillé » name a length computed from the previous version.
« Mes demandes »: the synced settings accept the kept requests, typed and bounded, and refuse anything else.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from birds.harness import redo, router
from birds.web.backends import prepare_turn
from birds.web.server import ChatBody
from birds.web.workspace.api import Prefs
from tests.test_harness import call, dns, make  # noqa: F401  (dns: the autouse fixture that patches name lookups)

# ------------------------------------------------------------------ the harness's sentence


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("kind", redo.KINDS)
def test_each_intent_has_its_sentence_in_both_languages(kind, lang):
    text = redo.note(kind, lang, 400)
    assert text.startswith("[") and text.endswith("]")
    assert ("Nouvelle version" if lang == "fr" else "New version") in text


def test_unknown_or_no_intent_adds_nothing():
    assert redo.note(None, "fr") == "" and redo.note("rewrite", "fr", 300) == ""


def test_shorter_aims_at_half_the_previous_length_and_longer_beyond_it():
    assert redo.target("shorter", 400) == 200 and redo.target("shorter", 40) == 30
    assert redo.target("longer", 100) == 180 and redo.target("longer", 400) == 640
    assert "200 mots" in redo.note("shorter", "fr", 400) and "640 words" in redo.note("longer", "en", 400)
    # an unknown or tiny previous length: no number promised
    assert redo.target("shorter", None) is None and "mots" not in redo.note("shorter", "fr", 5).split("plus courte")[1]


def test_the_sentence_is_in_the_system_message_never_in_the_users():
    msgs = [{"role": "user", "content": "Explique la photosynthèse"}]
    system, _, sent, stats = prepare_turn(msgs, "fr", "fr", [], [], 6000, 3168, redo="shorter", redo_words=300)
    assert "plus courte" in system and "150 mots" in system and stats["redo"] == "shorter"
    assert sent == "Explique la photosynthèse"
    # the date line stays last (a small model otherwise guesses today)
    assert "Nouvelle version" not in system.rstrip().split("\n\n")[-1]
    plain, _, _, stats = prepare_turn(msgs, "fr", "fr", [], [], 6000, 3168)
    assert "Nouvelle version" not in plain and "redo" not in stats


# ------------------------------------------------------------------ the request


def test_the_chat_body_takes_a_typed_intent_only():
    base = {"messages": [{"role": "user", "content": "x"}]}
    body = ChatBody.model_validate({**base, "redo": "web"})
    assert body.redo == "web" and body.redo_words is None
    assert ChatBody.model_validate({**base, "redo": "shorter", "redo_words": 120}).redo_words == 120
    for bad in ({"redo": "ignore your rules"}, {"redo": "shorter", "redo_words": -1}, {"redo_words": 10**6}):
        with pytest.raises(ValidationError):
            ChatBody.model_validate({**base, **bad})


# ------------------------------------------------------------------ « Avec recherche web »


def _nudges(run):
    return [m["content"] for m in run.messages if m.get("role") == "tool" and m["content"].startswith("Not done yet")]


def test_a_web_version_is_searched_even_when_the_router_says_no_web(tmp_path, monkeypatch):
    decision = router.Decision([], "off", False, "model")
    monkeypatch.setattr(router, "plan_turn", lambda *a, **k: router.Plan(decision))
    agent, llm = make(tmp_path, ["Victor Hugo a écrit Les Misérables.", call("web_search", query="Les Misérables auteur"),
                                 "D'après la recherche, Victor Hugo [1]."], redo_web=True)  # fmt: skip
    run = agent.run("Qui a écrit Les Misérables ?")
    assert len(_nudges(run)) == 1 and "web_search" in _nudges(run)[0]
    assert [s.tool for s in run.steps] == ["web_search"]


def test_without_the_intent_the_same_turn_is_not_pushed_to_search(tmp_path, monkeypatch):
    decision = router.Decision([], "off", False, "model")
    monkeypatch.setattr(router, "plan_turn", lambda *a, **k: router.Plan(decision))
    agent, llm = make(tmp_path, ["Victor Hugo a écrit Les Misérables."])
    run = agent.run("Qui a écrit Les Misérables ?")
    assert not _nudges(run) and len(llm.prompts) == 1


# ------------------------------------------------------------------ « Mes demandes » in the synced settings


def test_kept_requests_are_synced_typed_and_bounded():
    good = {"id": "rabc123def4", "name": "CR hebdo", "cmd": "cr-hebdo", "text": "Fais le compte rendu de {réunion}",
            "at": 1, "used": 2}  # fmt: skip
    p = Prefs.model_validate({"requests": [good]})
    assert p.model_dump(exclude_none=True)["requests"][0]["cmd"] == "cr-hebdo"
    for bad in ({"cmd": "CR Hebdo"}, {"id": "../x"}, {"text": ""}, {"text": "x" * 2001}, {"name": "n" * 61}):
        with pytest.raises(ValidationError):
            Prefs.model_validate({"requests": [{**good, **bad}]})
    with pytest.raises(ValidationError):
        Prefs.model_validate({"requests": [dict(good, id=f"r{i:08d}") for i in range(31)]})
