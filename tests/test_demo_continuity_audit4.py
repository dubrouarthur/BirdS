"""La démo (audit 4, plateforme) : chaque suite que Bird propose sur une présentation ou un document donne une nouvelle
version, jamais « En mode démo, je sais… » pour ce qu'il vient lui-même de proposer."""

from types import SimpleNamespace

import pytest

from birds.canvas import turn
from birds.harness import nextsteps
from birds.web import canvas_demo


def _demo_turn(words, canvas, lang):
    events, got = [], {}
    run = SimpleNamespace(ctx=SimpleNamespace(emit=events.append, sign=lambda p: "t"), lang=lang, extra_completion=0,
                          think=lambda *a, **k: None, pause=lambda *a, **k: None, adopted=None,
                          finish=lambda said, **kw: got.update(said=said, **kw))  # fmt: skip
    p = turn.plan(words, canvas, lang)
    assert p is not None, words
    canvas_demo.run(run, p, words)
    final = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
    return p, (final[-1] if final else None), got


ASKS = {
    "deck": {"fr": "Crée une présentation sur la tour Eiffel", "en": "Create a deck about the Eiffel Tower"},
    "doc": {"fr": "Rédige un document de cadrage sur le télétravail", "en": "Create a document about remote work"},
}


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("kind", ["deck", "doc"])
def test_every_demo_chip_on_a_deck_or_doc_gives_a_new_version(kind, lang):
    p, first, _ = _demo_turn(ASKS[kind][lang], None, lang)
    assert first is not None and first["doc"]["kind"] == kind
    chips = [(x[0], x[1]) for x in nextsteps.DEMO[lang][kind]] + [(x[0], x[1]) for x in nextsteps.DEMO_MORE[lang][kind]]
    limit = canvas_demo.DEMO_LIMIT[lang]
    for label, prompt in chips:
        canvas = {"aid": p.aid, "version": 1, "doc": first["doc"], "open": True}
        _, final, got = _demo_turn(prompt, canvas, lang)
        assert got.get("said") != limit, f"{label}: refused"
        assert final is not None, f"{label}: no new version ({got.get('said')!r})"


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_closing_slide_is_added_last_from_the_deck_titles(lang):
    p, first, _ = _demo_turn(ASKS["deck"][lang], None, lang)
    prompt = nextsteps.DEMO_MORE[lang]["deck"][1][1]
    _, final, got = _demo_turn(prompt, {"aid": p.aid, "version": 1, "doc": first["doc"], "open": True}, lang)
    blocks = final["doc"]["blocks"]
    assert len(blocks) == len(first["doc"]["blocks"]) + 1
    assert blocks[-1]["title"] == "Conclusion"


# ---------------------------------------------------------------- the e-mail starter and its chips


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from tests.test_web import settings

    with TestClient(create_app(settings())) as c:
        yield c


def _turns(client, first: str, lang: str, follow: int = 3):
    """The starter, then each time the first chip offered: (answer, chips) per turn, the answers kept as history."""
    from tests.test_web import parse_sse

    messages, out, text = [], [], first
    for _ in range(1 + follow):
        messages.append({"role": "user", "content": text})
        r = client.post("/api/chat", json={"messages": messages, "lang": lang}, headers={"x-bird-mode": "demo"})
        ev = parse_sse(r.text)
        answer = next(e for e in ev if e["type"] == "answer")
        chips = next((e["items"] for e in ev if e["type"] == "suggestions"), [])
        out.append((answer, chips))
        messages.append({"role": "assistant", "content": answer["content"]})
        if not chips:
            break
        text = chips[0]["prompt"]
    return out


STARTERS = {"fr": "Rédige un mail pour décaler la réunion de lundi à mardi",
            "en": "Write an email moving Monday's meeting to Tuesday"}  # i18n.js qa.mail.tpl


def test_the_starters_are_the_app_ones():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "birds/web/static/i18n.js").read_text(encoding="utf-8")
    for s in STARTERS.values():
        assert f'"qa.mail.tpl": "{s}"' in text


@pytest.mark.parametrize("lang,days", [("fr", ("lundi", "mardi")), ("en", ("Monday", "Tuesday"))])
def test_the_mail_starter_answers_its_own_request_and_each_chip_makes_a_new_version(client, lang, days):
    turns = _turns(client, STARTERS[lang], lang)
    first = turns[0][0]["draft_email"]
    assert "Camille" not in first["body"] and "offre" not in first["subject"].lower()
    assert days[0] in first["body"] and days[1] in first["body"] and days[1] in first["subject"]
    assert first["to"] == ""  # no recipient made up: the card asks for one
    bodies = [a["draft_email"]["body"] for a, _ in turns]
    assert len(turns) >= 3 and len(set(bodies)) == len(bodies), bodies  # never the same draft again
    for i, (answer, chips) in enumerate(turns[1:], start=2):
        assert f"Version {i}" in answer["content"]
    for _, chips in turns:
        assert 2 <= len(chips) <= 3
        labels = [c["label"] for c in chips]
        assert len(set(labels)) == len(labels)


def test_a_chip_already_applied_is_not_offered_again(client):
    turns = _turns(client, STARTERS["fr"], "fr", follow=2)
    warm = "Rends le ton plus chaleureux"
    assert warm in [c["label"] for c in turns[0][1]]
    assert "J'espère que vous allez bien" in turns[1][0]["draft_email"]["body"]
    assert warm not in [c["label"] for c in turns[1][1]]


def test_the_recorded_reply_to_camille_is_still_there(client):
    (answer, chips), *_ = _turns(client, "Réponds à Camille : l'offre nous convient, demande le délai de livraison et "
                                         "les conditions de paiement", "fr", follow=0)  # fmt: skip
    assert answer["draft_email"]["to"] == "camille@example.org" and "Camille" in answer["draft_email"]["body"]
