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
    for i, (answer, _chips) in enumerate(turns[1:], start=2):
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


@pytest.mark.parametrize("lang,ask", [("fr", "Rédige un mail de remerciement à mon équipe"),
                                      ("fr", "Écris un mail pour annuler la réunion de demain"),
                                      ("en", "Write a thank-you email to my team")])
def test_another_mail_is_said_outside_the_recording_never_answered_with_camille(client, lang, ask):
    """Review of audit 4: any mail other than the two recorded ones got the reply to Camille about an offer."""
    (answer, chips), *_ = _turns(client, ask, lang, follow=0)
    assert not answer.get("draft_email") and "Camille" not in answer["content"]
    assert ("enregistrement" if lang == "fr" else "recording") in answer["content"]
    prompts = [c["prompt"] for c in chips]
    assert len(chips) == 2 and STARTERS[lang] in prompts  # both lead to a recorded draft, in the person's language
    nxt = _turns(client, prompts[0], lang, follow=0)[0][0]
    assert nxt["draft_email"]["body"]


def test_a_meeting_moved_to_one_named_day_is_drafted_from_that_day(client):
    (answer, _), *_ = _turns(client, "Rédige un mail pour décaler la réunion à jeudi", "fr", follow=0)
    d = answer["draft_email"]
    assert "jeudi" in d["subject"] and "décaler notre réunion à jeudi" in d["body"] and "Camille" not in d["body"]


@pytest.mark.parametrize("lang,ask", [("fr", "Cherche sur le web les dernières avancées des batteries sodium-ion"),
                                      ("en", "Search the web for the latest on sodium-ion batteries")])
def test_a_search_off_the_recording_never_shows_another_query(client, lang, ask):
    (answer, chips), *_ = _turns(client, ask, lang, follow=0)
    assert answer["sources"] == [] and "petits modèles" not in answer["content"]
    assert "enregistrement" in answer["content"] or "recording" in answer["content"]
    assert len(chips) == 2
    for c in chips:  # each one is in the recording, in this language (no Unesco card in English: none recorded)
        (got, _), *_ = _turns(client, c["prompt"], lang, follow=0)
        assert "enregistrement" not in got["content"] and "recording" not in got["content"], c
    # the chip leads to the recording, which keeps its steps and its sources
    (rec, more), *_ = _turns(client, chips[0]["prompt"], lang, follow=0)
    assert len(rec["sources"]) == 2 and len(more) == 2
    for c in more:  # never the passe-partout chips
        assert "autre source" not in c["prompt"] and "another source" not in c["prompt"]
        (made, _), *_ = _turns(client, c["prompt"], lang, follow=0)
        assert made.get("canvas"), c


def _with_chart(messages, answer):
    ch = (answer.get("charts") or [None])[0]
    m = {"role": "assistant", "content": answer["content"]}
    if ch:  # as app.js sends it back (m.chart)
        m["chart"] = {k: ch[k] for k in ("title", "type", "columns", "rows", "unit", "source", "colors", "horizontal",
                                          "version", "data_source") if ch.get(k) is not None}
    return messages + [m]


@pytest.mark.parametrize("lang,ask", [("fr", "Graphique du PIB de la France et du Japon depuis 2010"),
                                      ("en", "Chart of the GDP of France and Japan since 2010")])
def test_a_chart_edit_keeps_its_official_source_and_the_chips_fit_a_timeline(client, lang, ask):
    from tests.test_web import parse_sse

    def turn(messages):
        ev = parse_sse(client.post("/api/chat", json={"messages": messages, "lang": lang},
                                   headers={"x-bird-mode": "demo"}).text)
        return next(e for e in ev if e["type"] == "answer"), next((e["items"] for e in ev if e["type"] == "suggestions"), [])

    msgs = [{"role": "user", "content": ask}]
    first, chips = turn(msgs)
    assert first["charts"][0]["data_source"]["url"].startswith("https://data.worldbank.org/")
    assert len(chips) == 2 and not any(w in c["prompt"].lower() for c in chips for w in ("camembert", "pie", "trie", "sort"))
    msgs = _with_chart(msgs, first) + [{"role": "user", "content": chips[0]["prompt"]}]
    second, chips2 = turn(msgs)
    v2 = second["charts"][0]
    assert v2["version"] == 2 and v2["type"] == "bar" and v2["source"] == "data"
    assert v2["data_source"]["url"] == first["charts"][0]["data_source"]["url"] and v2["data_source"].get("license")
    assert second["sources"] and second["sources"][0]["url"] == v2["data_source"]["url"]
    assert len(chips2) == 2


def test_a_source_the_page_names_is_kept_only_for_a_known_provider():
    from birds.harness import chartedit

    ok = {"label": "Banque mondiale", "url": "https://data.worldbank.org/indicator/NY.GDP.MKTP.CD", "license": "CC BY 4.0"}
    assert chartedit.data_source(ok)["label"] == "Banque mondiale"
    assert chartedit.data_source({**ok, "url": "https://evil.example.org/"}) is None
    assert chartedit.data_source({**ok, "url": "http://data.worldbank.org/x"}) is None
    assert chartedit.data_source({"url": ok["url"]}) is None


@pytest.mark.parametrize("text,day", [
    ("et le mardi 24 novembre à Lyon ?", "le 24 novembre"),
    ("what about Tuesday 24 November in Lyon?", "24 November"),
    ("et demain à Lyon ?", "demain"),
    ("et après-demain à Lyon ?", "après-demain"),
    ("et ce week-end à Lyon ?", "ce week-end"),
])
def test_every_weather_card_chip_is_read_as_the_same_place_another_day(text, day):
    """The weather card's chips (followups.js: « Et demain ? », « Et le lendemain ? », « Ce week-end »…)."""
    from birds.harness import followup

    got = followup.resolve(text, {"tool": "get_weather", "args": {"place": "Lyon"}}, "fr")
    assert got is not None and got.tool == "get_weather" and got.args["place"] == "Lyon"
    assert got.args["day"].lower() == day.lower()


def test_the_next_day_chip_gets_the_recorded_forecast_in_the_demo(client):
    from tests.test_web import parse_sse

    msgs = [{"role": "user", "content": "Météo heure par heure à Lyon aujourd'hui"}]
    ev = parse_sse(client.post("/api/chat", json={"messages": msgs, "lang": "fr"}, headers={"x-bird-mode": "demo"}).text)
    a = next(e for e in ev if e["type"] == "answer")
    msgs += [{"role": "assistant", "content": a["content"], **({"memo": a["memo"]} if a.get("memo") else {})},
             {"role": "user", "content": "et le mardi 24 novembre à Lyon ?"}]
    ev = parse_sse(client.post("/api/chat", json={"messages": msgs, "lang": "fr"}, headers={"x-bird-mode": "demo"}).text)
    b = next(e for e in ev if e["type"] == "answer")
    assert "Je suis **Bird**" not in b["content"] and b["widgets"][0]["type"] == "weather"
    assert "mardi 24" in b["content"]


@pytest.mark.parametrize("words,lang", [("Crée un site pour mon café", "fr"), ("Fais un site sur le jardinage", "fr"),
                                        ("Crée-moi un petit site pour mon association", "fr")])
def test_the_site_placeholder_of_the_composer_opens_a_page(words, lang):
    """The composer's placeholder « Crée un site pour… » (audit 4) gives a page in the canvas, not a plain answer."""
    p = turn.plan(words, None, lang)
    assert p is not None and p.mode == "create" and p.kind == "code"


@pytest.mark.parametrize("words", [
    "Trouve un site pour réserver un hôtel", "Quel est le meilleur site pour apprendre ?",
    # review of audit 4: the bare noun as opening words, or « propose », asks for an address, never a page to build
    "Un site pour apprendre l'anglais", "Un site pour regarder des films gratuits ?", "un site sur la cuisine japonaise",
    "Site pour apprendre Python", "Propose un site pour réserver un hôtel", "Propose-moi un site pour acheter des vinyles",
    "Crée un compte sur le site pour moi",
])
def test_asking_for_a_website_is_not_making_one(words):
    assert turn.plan(words, None, "fr") is None


def _site_more_prompts(lang):
    """The prompts of followups-data.js siteMore, read from the file itself (the chips the page really offers)."""
    import re
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "birds/web/static/followups-data.js").read_text(encoding="utf-8")
    pairs = re.findall(r'\["((?:Ajoute|Passe) [^"]+\.)",\s*"([^"]+\.)"', js)
    return [fr if lang == "fr" else en for fr, en in pairs]


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_mini_site_keeps_getting_next_steps_and_each_one_is_a_new_version(lang):
    """Audit 4: the Loire mini-site's chips ran out after two edits. Each extra chip (a section it lacks, a colour)
    makes a new version in the demo, and the page's hints then say it is there, so it is not offered again."""
    from birds.canvas import code as codefiles

    ask = {"fr": "Crée un mini-site sur les châteaux de la Loire", "en": "Create a mini-site about Loire castles"}[lang]
    p, final, _ = _demo_turn(ask, None, lang)
    hints = codefiles.hints(codefiles.files_of(final["doc"]))
    assert hints["accent"] and isinstance(hints["sections"], list)
    prompts = _site_more_prompts(lang)
    assert len(prompts) == 5  # three sections, then blue (offered once green) and green
    green = next(x for x in prompts if " vert." in x or " green." in x)
    version, doc = 1, final["doc"]
    for name, prompt in zip(("timeline", "team", "faq", "green"), [*prompts[:3], green], strict=True):
        if name in hints["sections"]:
            continue  # the page has it already: siteMore never offers it
        _, final, got = _demo_turn(prompt, {"aid": p.aid, "version": version, "doc": doc, "open": True}, lang)
        assert final is not None, f"{prompt}: no new version ({got.get('said')!r})"
        version, doc = version + 1, final["doc"]
        after = codefiles.hints(codefiles.files_of(doc))
        assert after != hints, prompt
        hints = after
    assert {"timeline", "team", "faq"} <= set(hints["sections"])
    assert hints["accent"] == "#2e7d32"  # the palette edit's tokens.css: siteMore then offers blue


@pytest.mark.parametrize("lang,ask", [("fr", "Montre sur une carte les restaurants près de la gare de Lyon"),
                                      ("en", "Show restaurants near Gare de Lyon on a map")])  # i18n.js qa.map.tpl
def test_the_map_starter_offers_only_routes_the_demo_has(client, lang, ask):
    """Audit 4: « Itinéraire vers le plus proche » under the demo's near-search answered « pas dans l'enregistrement ».
    The card's own asks are off in the demo, and every chip offered draws its route."""
    (answer, chips), *_ = _turns(client, ask, lang, follow=0)
    w = answer["widgets"][0]
    assert w["type"] == "places" and w["mode"] == "near" and w["asks"] is False
    if lang == "en":  # the routes were recorded in French only (the geocoder answers by language): nothing offered
        assert chips == []
        return
    assert len(chips) == 2
    for c in chips:
        (route, _), *_ = _turns(client, c["prompt"], lang, follow=0)
        assert route["widgets"] and route["widgets"][0]["type"] == "route", c
        assert "enregistrement" not in route["content"]
