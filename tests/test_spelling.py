"""A misspelt famous name is resolved, a citation token never reaches the user (owner report of 04/12/2026).

Live on askbird.io: « Qui était george brassen ? » → « Je n'ai rien trouvé de fiable sur « george brassen » [n]. Les
résultats renvoyent à d'autres personnes ou à des pages sans ce nom [n]. Précisez l'entreprise, le domaine ou la ville
concernée pour mieux chercher. » Four defects, checked here offline (Wikipedia / Wikidata answers in their APIs' own
shapes, tests/fixtures/entity/spelling.json, and a scripted model):

1. « [n] »: the harness's notes taught the token (« en citant [n] ») and nothing took it out; now the notes name real
   numbers, the answer's last pass removes any token (birds/web/citations.py ``strip_placeholders``, also in the
   renderer), and a sentence that says nothing was found carries no mark;
2. the near typo of a famous name (birds/harness/spelling.py) gets the card, said corrected; a look-alike that is not
   famous, a longer surname or context words that do not fit stay a question chip;
3. the question asked when nothing is found fits what was asked about (« qui était … ? »: an era, a field);
4. « renvoyent »: the model's own spelling, in no template (noted for the v4 dataset, docs/TRAINING_V2.md).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

from birds.harness import Agent, Config, Context, FakeClient, person, spelling
from birds.harness.agent import person_chips
from birds.harness.tools.opendata import http as odhttp
from birds.web import citations

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

import spelling_eval  # noqa: E402
from test_chart import Tok  # noqa: E402

FIX = json.loads((ROOT / "tests" / "fixtures" / "entity" / "spelling.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------- the shape of a typo


@pytest.mark.parametrize("asked,title", [
    ("george brassen", "Georges Brassens"), ("victor ugo", "Victor Hugo"), ("einstien", "Einstein"),
    ("marseil", "Marseille"), ("emanuel macron", "Emmanuel Macron"), ("georges pompidoo", "Georges Pompidou"),
    ("edit piaf", "Édith Piaf"), ("bordeau", "Bordeaux"), ("napoleon bonapart", "Napoléon Bonaparte"),
    ("louis vuiton", "Louis Vuitton"), ("airbuss", "Airbus"), ("Victor Hugot", "Victor Hugo (écrivain)"),
])  # fmt: skip
def test_a_near_typo_has_the_shape_of_one(asked, title):
    assert spelling.typo_of(asked, title)


@pytest.mark.parametrize("asked,title", [
    ("arthur dubrou", "Arthur du Roi"),  # a word split: another name
    ("Jean Dupont", "Jean Dupontel"),  # a longer surname
    ("Anne Roux", "Anne Rouxel"), ("Luc Moreau", "Luc Moreno"),
    ("Marie Curie", "Marie Curie"),  # the same name is no correction
    ("moliere", "Molière"),  # accents only: the same name too
    ("Paul Martin", "Paul Morin"), ("marseil", "Marseille-en-Beauvaisis"),
    ("einstien", "Albert Einstein"),  # one word asked, two in the title
    ("tom", "tim"),  # too short to be sure
])  # fmt: skip
def test_another_name_has_not(asked, title):
    assert not spelling.typo_of(asked, title)


def test_edit_distance_counts_a_swap_as_one():
    assert spelling.edits("einstien", "einstein") == 1
    assert spelling.edits("brassen", "brassens") == 1
    assert spelling.edits("marseil", "marseille") == 2
    assert spelling.edits("dupont", "dupontel") == 2


def test_fame_counts_wikipedia_editions_only():
    ent = FIX["ent"]
    wikis = len(ent["Q41380"]["sitelinks"]) - 1  # commonswiki is not a Wikipedia
    assert spelling.wiki_reach(ent["Q41380"]) == wikis >= spelling.FAMOUS and spelling.famous(ent["Q41380"])
    assert spelling.wiki_reach(ent["Q900001"]) == 2 and not spelling.famous(ent["Q900001"])
    assert spelling.wiki_reach({"sitelinks": {"commonswiki": {}, "wikidatawiki": {}, "frwiktionary": {}}}) == 0
    assert not spelling.famous(None)


def test_variants_toggle_a_final_s():
    assert spelling.variants("george brassen")[0] == "Georges Brassens"
    assert "Georges Brassens" in spelling.variants("georges brassen")
    assert spelling.variants("") == [] and spelling.variants("a b c d e") == []


def test_swap_puts_the_corrected_name_in_a_query():
    assert spelling.swap('"george brassen" chansons', "george brassen", "Georges Brassens") == \
        '"Georges Brassens" chansons'  # fmt: skip
    assert spelling.swap("biographie de George Brassen", "george brassen", "Georges Brassens (chanteur)") == \
        "biographie de Georges Brassens"  # fmt: skip
    assert spelling.swap("Sète musée", "george brassen", "Georges Brassens") == ""


# ---------------------------------------------------------------- the card: corrected, or still a question


@pytest.mark.parametrize("case", FIX["cases"], ids=[c["id"] for c in FIX["cases"]])
def test_lookup_cases(case):
    ok, why = spelling_eval.lookup_ok(case)
    assert ok, why


def test_the_card_says_the_correction_lightly_and_offers_the_exact_spelling():
    case = next(c for c in FIX["cases"] if c["id"] == "brassens")
    got = spelling_eval.look(case)
    assert "orthographe corrigée" in got["text"] and "« george brassen »" in got["text"]
    assert "Source à citer : [1]" in got["text"]

    class S:
        tool, info = "lookup_entity", {"found": 1, "corrected": {"from": "george brassen", "to": "Georges Brassens"}}

    assert person_chips([S()], "fr") == [{"label": "Je cherchais bien « george brassen »",
                                          "prompt": "Cherche « george brassen » sur le web, avec cette orthographe "
                                                    "exacte"}]  # fmt: skip


def test_the_eval_set_passes_in_full():
    assert spelling_eval.main() == 0


# ---------------------------------------------------------------- the live transcript, end to end


class _Rec:
    name, label = "searxng", "SearXNG"

    def __init__(self, rows):
        self.rows, self.queries = rows, []

    def search(self, query, n, lang=None):
        self.queries.append(query)
        return self.rows[:n]


def _wiki(monkeypatch, lang="fr"):
    rec = spelling_eval.recorded(spelling_eval.world(lang))
    monkeypatch.setattr(odhttp, "get", lambda ctx, u, **k: rec(u))


def _look(name):
    return f"<tool_call>\n<function=lookup_entity>\n<parameter=name>\n{name}\n</parameter>\n</function>\n</tool_call>"


def _web(query):
    return f"<tool_call>\n<function=web_search>\n<parameter=query>\n{query}\n</parameter>\n</function>\n</tool_call>"


def test_qui_etait_george_brassen_gets_the_card_and_no_token(tmp_path, monkeypatch):
    _wiki(monkeypatch)
    search = _Rec([])
    llm = FakeClient([_look("George Brassen"),
                      "Georges Brassens (orthographe corrigée) est un auteur-compositeur-interprète français [n], né "
                      "à Sète en 1921 [1]."])  # fmt: skip
    agent = Agent(llm, Tok(), Config(workspace=tmp_path), search=search, http=httpx.Client())
    run = agent.run("Qui était George Brassen ?")
    assert [s.tool for s in run.steps] == ["lookup_entity"]  # the card answers: no web search for the misspelling
    w = run.steps[0].info["widget"]
    assert w["title"] == "Georges Brassens" and w["corrected"] == {"from": "George Brassen"}
    assert "[n]" not in run.answer and "(orthographe corrigée)" in run.answer and "[1]" in run.answer
    assert run.chips and run.chips[0]["label"] == "Je cherchais bien « George Brassen »"
    assert search.queries == []


def test_a_later_web_search_tries_the_corrected_form_too(tmp_path, monkeypatch):
    """The card resolved « george brassen » this turn: the model's own search for the misspelling asks the corrected
    form too, as its alternative query (same Context, as in a run)."""
    from birds.harness.tools.web import web_search

    _wiki(monkeypatch)
    search = _Rec([{"title": "Georges Brassens — chansons", "url": "https://chansons.test/gb",
                    "snippet": "Georges Brassens a écrit Les Copains d'abord."}])  # fmt: skip
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, search=search, lang="fr",
                  request="Qui était george brassen ? Et ses chansons ?")  # fmt: skip
    from birds.harness.tools.opendata import OPENDATA_TOOLS

    OPENDATA_TOOLS["lookup_entity"]({"name": "George Brassen"}, ctx)
    assert ctx.spelling == {"from": "george brassen", "to": "Georges Brassens"}, ctx.step_info
    web_search({"query": "george brassen chansons"}, ctx)
    assert search.queries == ["george brassen chansons", "Georges Brassens chansons"]
    search.queries.clear()
    web_search({"query": "Sète musée"}, ctx)  # a search without the misspelling is left alone
    assert search.queries == ["Sète musée"]


def test_nothing_found_the_answer_carries_no_token_no_mark_and_a_fitting_question(tmp_path, monkeypatch):
    """No card, the web names nobody: the note never says « [n] », asks for an era or a field, not a company."""
    _wiki(monkeypatch)
    # this test reads the last word on a « nothing found »: the retry ladder (tests/test_persist.py) stays out
    from birds.harness import persist

    monkeypatch.setattr(persist, "exempt", lambda *a, **k: "test")
    rows = [{"title": "Brassen (homonymie)", "url": "https://x.test/1", "snippet": "Brassen est un nom."},
            {"title": "Sète tourisme", "url": "https://x.test/2", "snippet": "Visiter Sète."}]  # fmt: skip
    search = _Rec(rows)
    said = ("Je n'ai rien trouvé de fiable sur « Lucien Brassen » [n] [1]. Les résultats renvoient à d'autres pages "
            "[n]. Précisez son époque ou son domaine.")  # fmt: skip
    llm = FakeClient([_look("Lucien Brassen"), said])
    agent = Agent(llm, Tok(), Config(workspace=tmp_path), search=search, http=httpx.Client())
    run = agent.run("Qui était Lucien Brassen ?")
    assert [s.tool for s in run.steps] == ["lookup_entity", "web_search"]
    blob = json.dumps(json.loads(llm.prompts[-1])["messages"], ensure_ascii=False)
    assert "[n]" not in blob and "sans aucune marque de citation" in blob and "son époque ou son domaine" in blob
    assert "son métier, son entreprise" not in blob
    assert "[n]" not in run.answer
    # the chat's citation pass: the « nothing found » sentence keeps no mark
    content, _sources, stats = citations.reconcile(run.answer, [], {}, rows)
    assert "[1]" not in content.split(".")[0] and stats["dropped"] >= 1


# ---------------------------------------------------------------- tokens and marks (the harness's last word)


@pytest.mark.parametrize("answer,want", spelling_eval.TOKENS)
def test_citation_tokens_never_reach_the_user(answer, want):
    assert citations.strip_placeholders(answer)[0] == want


def test_strip_footer_takes_tokens_out_first():
    out, _ = citations.strip_footer("Brassens est né à Sète [n].\n\nSources : [1]", [{"n": 1, "url": "https://a"}])
    assert "[n]" not in out


def test_a_finding_with_a_mark_keeps_it():
    srcs = [{"n": 1, "url": "https://fr.wikipedia.org/wiki/Georges_Brassens", "title": "Georges Brassens"}]
    texts = {1: "Georges Brassens est né le 22 octobre 1921 à Sète."}
    out, _, _ = citations.reconcile("Georges Brassens est né à Sète en 1921 [1].", srcs, texts)
    assert out.endswith("[1].")
    # « je n'ai pas trouvé X, mais … » goes on with a finding: its mark is checked as usual
    out, _, _ = citations.reconcile("Je n'ai pas trouvé sa date de mort, mais il est né à Sète en 1921 [1].", srcs,
                                    texts)  # fmt: skip
    assert out.endswith("[1].")


# ---------------------------------------------------------------- the question fits what was asked about


@pytest.mark.parametrize("request_,kind", [
    ("Qui était george brassen ?", "person_past"), ("qui fut Lucien Barbezat ?", "person_past"),
    ("who was george brassen?", "person_past"), ("qui est Camille Lefébure ?", "person"),
    ("who is Camille Lefebure?", "person"),
])  # fmt: skip
def test_the_question_fits_the_person(request_, kind):
    assert person.clarify_kind(request_, True) == kind


def test_the_question_fits_a_thing():
    assert person.clarify_kind("c'est quoi Zorglubcorp ?", False, "company") == "company"
    assert person.clarify_kind("c'est où Marseil ?", False, "city") == "place"
    assert "pays" in person.clarify("c'est où ?", "fr", False, "place")


def test_no_note_teaches_a_literal_token():
    info = {"asked": "george brassen", "found": 0, "person": True}
    for lang in ("fr", "en"):
        assert "[n]" not in person.lookup_note(info, lang, "« \"george brassen\" »", request="Qui était george brassen ?")
        assert "[n]" not in person.lookup_note(info, lang, "", "down", request="Qui était george brassen ?")
        assert "[n]" not in person.web_note("george brassen", [], "searxng", lang, "Qui était george brassen ?")
        assert "[n]" not in person.web_down_note("george brassen", lang, "Qui était george brassen ?")
    named = person.web_note("Camille Lefébure", [{"title": "Camille Lefébure, journaliste", "snippet": ""},
                                                 {"title": "Autre", "snippet": ""}], "searxng", "fr")  # fmt: skip
    assert "([1])" in named and "[n]" not in named


# ---------------------------------------------------------------- review of 04/12/2026


PAIRS = Path(__file__).resolve().parent / "js" / "fixtures" / "placeholder_pairs.json"


def test_the_js_pair_fixture_is_what_the_server_does():
    """tests/js/rich.test.mjs runs markdown.js's stripPlaceholders on these pairs: they are the server's own output,
    so the two patterns are tested as a pair (regenerate the file when TOKENS changes)."""
    pairs = json.loads(PAIRS.read_text(encoding="utf-8"))
    want = [[a, citations.strip_placeholders(a)[0]] for a, _w in spelling_eval.TOKENS
            if "`" not in a and a.lstrip()[:1] != "{" and not a.lstrip().startswith(("- [", "1. ["))]  # fmt: skip
    assert pairs == want


def test_the_two_patterns_are_written_alike():
    """The token list and the anchors are the same text in birds/web/citations.py and markdown.js."""
    import re

    js = (Path(citations.__file__).parent / "static" / "markdown.js").read_text(encoding="utf-8")
    js_tokens = "".join(re.findall(r'String\.raw`([^`]*)`', js.split("const PH_TOKEN =", 1)[1].split(";", 1)[0]))
    assert js_tokens == citations._PH_TOKEN
    assert re.search(r"const PH_WORD = String\.raw`([^`]*)`", js).group(1) == citations._PH_WORD


def test_an_answer_that_starts_with_a_link_is_cleaned_on_the_agent_path(tmp_path):
    llm = FakeClient(["[Georges Brassens](https://fr.wikipedia.org/wiki/Georges_Brassens) est né à Sète [n]."])
    run = Agent(llm, Tok(), Config(workspace=tmp_path), http=httpx.Client()).run("Parle-moi de Brassens")
    assert "[n]" not in run.answer and run.answer.startswith("[Georges Brassens](")


def test_a_json_answer_is_left_alone():
    for raw in ('{"key_points": [ ], "n": "[n]"}', '[{"a": [n]}]'.replace("[n]", "[]")):
        assert citations.strip_placeholders(raw) == (raw, 0)


@pytest.mark.parametrize("case", spelling_eval.CLARIFY_MISS, ids=[c[1] for c in spelling_eval.CLARIFY_MISS])
def test_a_miss_asks_the_question_of_its_kind(case):
    assert spelling_eval.clarify_miss_ok(*case)


def test_a_dead_near_entry_asks_for_the_era_even_in_the_present_tense(monkeypatch):
    """« qui est george brassen » with Wikidata busy (no fame known): the chip stays, and the question is the era."""
    from birds.harness.tools.opendata import OPENDATA_TOOLS, entity

    _wiki(monkeypatch)
    monkeypatch.setattr(entity, "_famous", lambda ctx, qid: False)
    monkeypatch.setattr(entity, "_entities", lambda *a, **k: {})
    ctx = Context(config=Config(workspace=Path("."), audit_file=None), http=None, lang="fr",
                  request="qui est george brassen ?")  # fmt: skip
    ctx.search = object()
    OPENDATA_TOOLS["lookup_entity"]({"name": "George Brassen"}, ctx)
    assert ctx.step_info["found"] == 0 and ctx.step_info["kind"] == "person_past"


def _counting(monkeypatch, lang="fr"):
    rec = spelling_eval.recorded(spelling_eval.world(lang))
    calls: list[str] = []

    def get(ctx, u, **k):
        calls.append(u)
        return rec(u)

    monkeypatch.setattr(odhttp, "get", get)
    return calls


def _lookup(name, request, lang="fr"):
    from birds.harness.tools.opendata import OPENDATA_TOOLS

    ctx = Context(config=Config(workspace=Path("."), audit_file=None), http=None, lang=lang, request=request)
    ctx.search = object()
    OPENDATA_TOOLS["lookup_entity"]({"name": name}, ctx)
    return ctx


def test_a_private_person_miss_costs_one_wikipedia_search_request(monkeypatch):
    """The « s » variants ride on the search request: no extra round trip before the web search (review 04/12)."""
    calls = _counting(monkeypatch)
    ctx = _lookup("Lucien Barbezat", "qui est Lucien Barbezat ?")
    assert ctx.step_info["found"] == 0
    action = [u for u in calls if "wikipedia.org/w/api.php" in u]
    assert len(action) == 1 and "list=search" in action[0] and "titles=" in action[0]


def test_the_fame_is_read_on_the_cards_own_wikidata_request(monkeypatch):
    calls = _counting(monkeypatch)
    ctx = _lookup("George Brassen", "Qui était george brassen ?")
    assert ctx.step_info["found"] == 1
    wd = [u for u in calls if "wbgetentities" in u]
    assert not any("props=sitelinks&" in u or u.endswith("props=sitelinks") for u in wd)  # no second fame request
    assert any("sitelinks" in u and "sitefilter" not in u for u in wd)


def test_a_thing_found_by_a_final_s_alone_is_a_question_unless_the_context_fits(monkeypatch):
    _wiki(monkeypatch)
    ctx = _lookup("Lydias", "c'est quoi Lydias ?")
    assert ctx.step_info["found"] == 0 and ctx.step_info["suggest"]["title"] == "Lydia"
    ctx = _lookup("Lydias", "c'est quoi Lydias, le royaume antique ?")
    assert ctx.step_info["found"] == 1


def test_the_exact_spelling_chip_is_never_corrected_again(monkeypatch):
    _wiki(monkeypatch)
    prompt = person_chips([type("S", (), {"tool": "lookup_entity", "info": {
        "found": 1, "corrected": {"from": "george brassen"}}})()], "fr")[0]["prompt"]  # fmt: skip
    assert spelling.exact_request(prompt) == "george brassen"
    ctx = _lookup("george brassen", prompt)
    assert ctx.step_info["found"] == 0 and not ctx.spelling
    en = person_chips([type("S", (), {"tool": "lookup_entity", "info": {
        "found": 1, "corrected": {"from": "tom hank"}}})()], "en")[0]["prompt"]  # fmt: skip
    assert spelling.keeps(en, "Tom Hank")


def test_the_correction_chip_comes_with_a_step_on_the_subject():
    class S:
        tool = "lookup_entity"
        info = {"found": 1, "corrected": {"from": "george brassen"},
                "widget": {"title": "Georges Brassens", "kind": "human"}}

    chips = person_chips([S()], "fr")
    assert [c["label"] for c in chips] == ["Je cherchais bien « george brassen »", "Ses œuvres et faits marquants"]
    assert "Georges Brassens" in chips[1]["prompt"]


def test_the_models_own_alternative_query_is_kept(tmp_path, monkeypatch):
    from birds.harness.tools.web import web_search

    search = _Rec([{"title": "t", "url": "https://x.test/1", "snippet": "s"}])
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, search=search, lang="fr",
                  request="Qui était george brassen ?")  # fmt: skip
    ctx.spelling = {"from": "george brassen", "to": "Georges Brassens"}
    web_search({"query": "george brassen chansons", "alt_query": "chanteur sétois moustache"}, ctx)
    assert search.queries == ["george brassen chansons", "chanteur sétois moustache"]
