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
    assert after["ok"] >= 328 and after["total"] >= 330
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


# ---------------------------------------------------------------- review of 02/12/2026 (each finding, one test)

NEWS_EN = ("The government announced on Monday that the new budget will be presented to parliament next week, with "
           "cuts to several programs.")  # fmt: skip
NEWS_FR = ("Le gouvernement a annoncé lundi que le nouveau budget sera présenté au Parlement la semaine prochaine, "
           "avec des coupes dans plusieurs programmes.")  # fmt: skip


@pytest.mark.parametrize(
    "text,want",
    [
        (f"Résume : {NEWS_EN}", "fr"),
        (f"Résume :\n{NEWS_EN}", "fr"),
        (f"Traduis : {NEWS_EN}", "fr"),
        (f"Corrige : {NEWS_EN}", "fr"),
        (f"{NEWS_EN}\n\nrésume", "fr"),
        (f"Summarize: {NEWS_FR}", "en"),
        (f"Translate: {NEWS_FR}", "en"),
        (f"Summarize:\n{NEWS_FR}", "en"),
        (f"{NEWS_FR}\n\nsummarize", "en"),
    ],
)
def test_a_one_word_instruction_decides_over_the_pasted_text(text, want):
    assert guess(text) == want
    other = "en" if want == "fr" else "fr"
    assert run_lang(text, want) == want  # a follow-up in a conversation of that language does not switch
    assert guess(f"{text}") != other


CODE = "corrige ce code :\nfor item in the_list:\n    if item is not None and item in data:\n        return item"


@pytest.mark.parametrize(
    "text",
    [
        "Explique la phrase 'to be or not to be, that is the question'",
        "explique 'it is what it is'",
        "Ajoute une diapo sur 'The State of the Union' and the speech",
        "Explique la phrase ‘to be or not to be, that is the question’",
        CODE,
    ],
)
def test_single_quotes_and_indented_code_are_not_the_persons_words(text):
    assert guess(text) == "fr"
    assert run_lang(text, "fr") == "fr"


def test_elisions_and_apostrophes_are_not_quotes():
    assert guess("l'histoire de l'art au musée d'Orsay") == "fr"
    assert guess("I don't think it's 'that bad' really, what do you think?") == "en"


@pytest.mark.parametrize(
    "text,want",
    [
        ("A presentation on Gérard Larcher, président du Sénat", None),  # undecidable: the interface decides
        ("Present the Conseil d'État", "en"),
        ("Make a presentation on la Belle Époque", "en"),
        ("Fais une présentation sur Gérard Larcher, président du Sénat", "fr"),
        ("parle-moi du Conseil d'État", "fr"),
        ("fais une présentation sur la Tour Eiffel", "fr"),
        ("Bonjour Marie, peux-tu m'aider ?", "fr"),
    ],
)
def test_a_french_name_phrase_does_not_make_english_text_french(text, want):
    assert guess(text) == want
    assert first_lang("A presentation on Gérard Larcher, président du Sénat", "en") == "en"


@pytest.mark.parametrize(
    "text",
    ["Présentation Larcher", "Biographie Gérard Larcher", "Résumé Wikipédia", "Diaporama Napoléon", "Recette Crêpes",
     "Météo Paris", "convertis 100 dollars en euros", "calcule 2+2", "plus court", "en francais", "aide", "diapos IA",
     "PIB France 2020-2024", "parfait"],
)  # fmt: skip
def test_short_french_requests_are_french(text):
    assert guess(text) == "fr"


def test_an_accentless_french_sentence_switches_an_english_conversation_a_short_one_does_not():
    assert run_lang("fais une presentation sur Gerard Larcher", "en") == "fr"
    assert run_lang("peux-tu ajouter des images ?", "en") == "fr"
    assert run_lang("ajoute des images", "en") == "en"
    assert run_lang("add some pictures", "fr") == "fr"


def test_an_old_app_across_the_deploy_keeps_the_owners_case_french():
    """A tab still running the app of before 02/12/2026 sends the interface's language every turn, unmarked."""
    msgs, convs = [], []
    for text in (OWNER_1, OWNER_2, "merci"):
        msgs = [*msgs, {"role": "user", "content": text}]
        r = SimpleNamespace(conv_lang="en", conv_lang_src=None, messages=msgs, lang="en")
        convs.append((conv_lang(r), turn_lang(r, conv_lang(r))))
        msgs.append({"role": "assistant", "content": "…"})
    assert convs == [("fr", "fr")] * 3


def test_an_edited_first_message_is_read_again():
    first = [{"role": "user", "content": "Make a deck about the Eiffel Tower"}]
    assert pin_lang("fr", first, "en", "text") == "en"
    assert pin_lang("fr", first, "fr", "text") == "en"
    assert pin_lang("fr", [{"role": "user", "content": "ok"}], "en", "text") == "fr"  # nothing to read: the pin


def test_a_provisional_choice_does_not_follow_the_interface_setting():
    """« ok »: the interface's language when the conversation began, sent back as « ui »: an interface toggle
    changes neither the persona nor a confirmation token's digest; the first message that says it decides once."""
    ok = [{"role": "user", "content": "ok"}]
    assert pin_lang(None, ok, "en") == "en"
    assert pin_lang("en", ok, "fr", "ui") == "en"
    later = [*ok, {"role": "assistant", "content": "…"}, {"role": "user", "content": "fais une présentation"}]
    assert pin_lang("en", later, "en", "ui") == "fr"
    assert decided_lang("en", ok, "en", "ui") is None


def test_notes_appended_to_past_turns_do_not_decide():
    """The app sends back ``turn.sent`` (the image or attachment note appended): only the person's words count."""
    from birds.web.backends import _ATTACH_NOTE

    note = next(iter(_ATTACH_NOTE.values()))
    sent = f"ajoute des images\n\n[{note} : The quarterly report shows that the revenue of the company has grown.]"
    assert decided_lang(None, [{"role": "user", "content": sent}], "en") == "fr"


def test_bench_counts_every_persona_change_and_an_old_app():
    after, old = B.measure("after"), B.measure("oldapp")
    # only undecided openings switch: « ok », « Paris vs Lyon »… and the owner's « super » / « top » then French
    # (set owner_pizza, 02/12/2026) under an English interface
    assert all(v["persona_changes_all"] <= 3 for v in after["by_ui"].values())
    assert old["ok"] >= 328 and all(v["persona_changes"] == 0 for v in old["by_ui"].values())


def test_api_provisional_choice_in_the_user_event():
    llm = FakeClient(["D'accord."] * 2)
    app = create_app(Settings(rate_limit=0), server_backend=HarnessBackend(llm, _Tok()))
    with TestClient(app) as c:
        ev = _sse(c.post("/api/chat", json={"messages": [{"role": "user", "content": "ok"}], "lang": "en"}))
    users = [e for e in ev if e.get("type") == "user"]
    assert [(e["conv_lang"], e["conv_lang_src"]) for e in users] == [("en", "ui")]


@pytest.mark.parametrize("raise_kind", ["waking", "internal"])
def test_api_error_sentences_follow_the_persons_language(raise_kind):
    from birds.harness.llm import EndpointError
    from birds.web import endpoint as ep
    from birds.web.server import INTERNAL_ERROR

    class Boom(HarnessBackend):
        def run(self, request, ctx):
            if raise_kind == "internal":
                raise RuntimeError("boom")
            raise EndpointError("waking", "asleep")

    app = create_app(Settings(rate_limit=0), server_backend=Boom(FakeClient([]), _Tok()))
    with TestClient(app) as c:
        ev = _sse(c.post("/api/chat", json={"messages": [{"role": "user", "content": OWNER_1}], "lang": "en"}))
    errors = [e for e in ev if e.get("type") == "error"]
    want = INTERNAL_ERROR["fr"] if raise_kind == "internal" else ep.explain("waking", "fr")
    assert errors and errors[0]["message"] == want
