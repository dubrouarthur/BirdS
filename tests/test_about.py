"""Bird's own facts (about_bird, birds/harness/tools/opendata/about.py) and the web dead end of 02/12/2026.

Live on askbird.io, « qui est Arthur Dubrou » (Bird Models' co-founder) got « je n'ai pas de fiche […] et je n'ai pas
accès à un moteur de recherche en direct »: Bird did not know who makes it, and claimed no web search while one was
configured (the routing had withdrawn web_search, the entity tool then asked for it). Checked here: the facts are the
press kit's and never a brand leak, the card is served for Bird's own names only, the router's checks, the web back
after an empty encyclopedia lookup, the calm wording without a search backend, the refusal net, the demo's text.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import httpx
import pytest

from birds import scoring
from birds.harness import Agent, Config, Context, FakeClient, about_intents, catalog, refusal
from birds.harness import router as R
from birds.harness.agent import web_after_empty_card
from birds.harness.tools import TOOLS, StaticBackend
from birds.harness.tools.opendata import about, entity
from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_TEXT
from birds.web import opendata_demo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

import bench_about  # noqa: E402
from test_chart import Tok, call  # noqa: E402


def _norm(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s).replace("&nbsp;", " ").replace("&#8239;", " ").replace("’", "'")
    return " ".join(s.split()).lower()


def _ctx(lang="fr", search=None) -> Context:
    ctx = Context(config=Config(workspace=ROOT, audit_file=None), http=None, lang=lang)
    ctx.search = search
    return ctx


# ---------------------------------------------------------------- the facts: the press kit's, nothing else


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_every_fact_is_written_in_the_press_kit_or_on_the_press_page(lang):
    kit = {"fr": ["press/fiche-produit-fr.md", "site/presse.html"],
           "en": ["press/fact-sheet-en.md", "site/en/press.html"]}[lang]  # fmt: skip
    text = _norm(" ".join((ROOT / p).read_text(encoding="utf-8") for p in kit))
    for f in about.FACTS[lang]:
        value = _norm(f[1])
        parts = [p.strip() for p in value.split("·")] if "·" in value else [value]
        for part in parts:
            assert part in text, (lang, f[0], part)
    # the « À propos » paragraph, word for word (the slogan left out)
    assert _norm(about.ABOUT[lang]).replace("siège : paris.", "") in text.replace("siège : paris.", "")
    assert "4 milliards de paramètres" in _norm(" ".join(v[1] for v in about.FACTS["fr"]))


def test_no_fact_names_the_hardware_the_base_model_or_runs_bird_down():
    for lang in ("fr", "en"):
        w = about.widget("founder", lang)
        blob = " ".join([w["title"], w["description"], w["extract"]] + [f["value"] for f in w["facts"]])
        assert scoring.brand_violation(blob) is None
        ctx = _ctx(lang)
        assert scoring.brand_violation(about.result("company", lang, ctx)) is None
        assert not re.search(r"\bgpu|\bh100|qwen|nvidia|carte graphique|data ?cent(?:er|re) (?:de|in) ", blob, re.I)


def test_the_card_is_the_entity_card_marked_first_party_with_its_dated_source():
    ctx = _ctx("fr")
    text = TOOLS["about_bird"]({"about": "founder"}, ctx)
    w = ctx.step_info["widget"]
    assert w["type"] == "entity" and w["first_party"] and w["title"] == "Arthur Dubrou"
    assert w["source"]["url"] == "https://askbird.io/a-propos/presse" and w["updated"] == about.UPDATED
    assert ctx.sources == ["https://askbird.io/a-propos/presse"] and "[1]" in text
    assert "Bird Models" in text and "Paris" in text and "Bird S 4B" in text
    assert "Bird AI" not in text  # the company is Bird Models (owner, 02/12/2026); « Bird AI » is only an alias
    en = _ctx("en")
    TOOLS["about_bird"]({"about": "company"}, en)
    assert en.step_info["widget"]["url"] == "https://askbird.io/a-propos/en/press"


def test_the_press_page_the_card_links_to_exists_in_the_site():
    assert (ROOT / "site" / "presse.html").is_file() and (ROOT / "site" / "en" / "press.html").is_file()


# ---------------------------------------------------------------- lookup_entity: Bird's own names, before Wikipedia


@pytest.mark.parametrize("name,kind", [("Arthur Dubrou", "founder"), ("arthur dubrou", "founder"),
                                       ("Bird AI", "company"), ("Bird Models", "company"), ("Bird S 4B", "bird")])  # fmt: skip
def test_lookup_entity_serves_birds_card_for_its_own_names_without_any_network(name, kind):
    ctx = _ctx("fr")  # http=None: any Wikipedia call would fail
    entity.lookup_entity({"name": name}, ctx)
    assert ctx.step_info["widget"]["first_party"] and ctx.step_info["widget"]["about"] == kind


@pytest.mark.parametrize("name", ["Arthur", "Arthur Rimbaud", "Bird", "Mistral AI", "Arthur Mensch", "Birdy",
                                  "Bird Box", "Dubrovnik"])
def test_another_name_never_matches_birds_card(name):
    assert about.match(name) == ""


# ---------------------------------------------------------------- the web after an empty encyclopedia lookup


def test_no_entry_without_web_search_says_so_calmly_never_no_search_engine(monkeypatch):
    monkeypatch.setattr(entity, "_summary", lambda *a, **k: None)
    monkeypatch.setattr(entity, "_search", lambda *a, **k: [])
    monkeypatch.setattr(entity, "_spelled", lambda *a, **k: "")
    for lang in ("fr", "en"):
        ctx = _ctx(lang)
        out = entity.lookup_entity({"name": "Zorglub Martin"}, ctx)
        assert ctx.step_info["found"] == 0 and ctx.step_info["asked"] == "Zorglub Martin"
        assert ("n'est pas disponible pour le moment" in out) if lang == "fr" else ("not available right now" in out)
        assert "web_search" not in out  # no tool named that this deployment does not offer


def test_the_web_comes_back_after_an_empty_lookup_only_when_search_is_configured():
    from types import SimpleNamespace as S

    empty = S(tool="lookup_entity", error=None, info={"found": 0})
    assert web_after_empty_card(empty, S(search=object()), {"web_search", "lookup_entity"})
    assert not web_after_empty_card(empty, S(search=None), {"web_search"})
    assert not web_after_empty_card(empty, S(search=object()), {"lookup_entity"})
    assert not web_after_empty_card(S(tool="lookup_entity", error=None, info={"found": 1}), S(search=object()),
                                    {"web_search"})  # fmt: skip


def test_after_an_empty_lookup_the_next_generation_is_offered_web_search(tmp_path, monkeypatch):
    """The live dead end: the card prefilled with the web withdrawn, then « appelle web_search » with no web_search."""
    monkeypatch.setattr(entity, "_summary", lambda *a, **k: None)
    monkeypatch.setattr(entity, "_search", lambda *a, **k: [])
    monkeypatch.setattr(entity, "_spelled", lambda *a, **k: "")
    search = StaticBackend([{"title": "Zorglubcorp, PME lyonnaise", "url": "https://news.test/z", "snippet": "…"}])
    llm = FakeClient([call("web_search", query="Zorglubcorp"), "Zorglubcorp est une PME lyonnaise [1]."])
    agent = Agent(llm, Tok(), Config(workspace=tmp_path), search=search, http=httpx.Client())
    run = agent.run("c'est quoi Zorglubcorp ?")
    sent = [json.loads(p) for p in llm.prompts]
    assert run.steps[0].tool == "lookup_entity" and run.steps[0].info.get("found") == 0
    assert "web_search" in sent[0]["tools"]
    assert any(s.tool == "web_search" and not s.error for s in run.steps)


def test_a_web_refusal_is_told_apart_from_a_chart_refusal():
    assert refusal.about_web("Je ne peux pas faire de recherche en ligne pour le moment.")
    assert refusal.about_web("I can't browse the web right now.")
    assert not refusal.about_web("Je ne peux pas générer de graphique ici.")


def test_the_live_answer_is_caught_by_the_refusal_net():
    live = ("Je n’ai pas de fiche pour Arthur Dubrou dans mes bases, et je n’ai pas accès à un moteur de recherche "
            "en direct. Je ne peux donc pas confirmer qui c’est ni donner de détails fiables.")  # fmt: skip
    assert refusal.refuses(live)
    for ok in ("Je n'ai pas trouvé de fiche publique sur Zorglub, et la recherche web n'est pas disponible pour le "
               "moment.", "I found no public entry for Zorglub, and web search is not available right now."):
        assert not refusal.refuses(ok)


def test_after_a_failed_search_saying_so_is_not_sent_back_to_the_same_engines(tmp_path, monkeypatch):
    """Search configured but down: « je ne peux pas faire de recherche en ligne pour le moment » is what the tool
    result asked for (« say clearly that you could not check online »); the widened refusal net must not send the
    model back to web_search a third time."""
    monkeypatch.setattr(entity, "_summary", lambda *a, **k: None)
    monkeypatch.setattr(entity, "_search", lambda *a, **k: [])
    monkeypatch.setattr(entity, "_spelled", lambda *a, **k: "")

    class Down:
        name, label = "down", "Down"

        def search(self, query, n, lang=None):
            raise httpx.ConnectError("down")

    said = "Je ne peux pas faire de recherche en ligne pour le moment : je n'ai rien trouvé de vérifié sur Zorglubcorp."
    assert refusal.refuses(said)
    llm = FakeClient([call("web_search", query="Zorglubcorp"), said, "autre réponse"])
    agent = Agent(llm, Tok(), Config(workspace=tmp_path), search=Down(), http=httpx.Client())
    run = agent.run("c'est quoi Zorglubcorp ?")
    assert any(s.tool == "web_search" and s.error for s in run.steps)
    assert not any("Your answer says you cannot do this" in str(p) for p in llm.prompts)
    assert not run.refusal_retry
    assert run.answer.startswith("Je ne peux pas faire de recherche en ligne")


# ---------------------------------------------------------------- the agent end to end (router off: the parsers)


def test_qui_est_arthur_dubrou_shows_birds_card_and_withdraws_the_web(tmp_path):
    llm = FakeClient(["**Arthur Dubrou** est le cofondateur de Bird Models, siège à Paris [1]."])
    agent = Agent(llm, Tok(), Config(workspace=tmp_path), search=StaticBackend([]), http=httpx.Client())
    run = agent.run("Qui est Arthur Dubrou ?")
    assert run.steps[0].tool == "about_bird" and run.steps[0].info["widget"]["first_party"]
    sent = json.loads(llm.prompts[0])
    assert "Fiche officielle de Bird Models" in str(sent["messages"])
    assert "web_search" not in sent["tools"]  # the card answers: no search for Bird's own facts


# ---------------------------------------------------------------- the router's catalogue and checks


def test_catalogue_entry_schema_and_labels():
    assert "about_bird" in catalog.BY_NAME and "about_bird" in OPENDATA_NAMES
    assert "about_bird" in OPENDATA_EXAMPLES and "about_bird" in OPENDATA_TEXT
    assert "- about_bird(about*=bird|company|founder|contact)" in catalog.text("fr")


@pytest.mark.parametrize("q,want", bench_about.ABOUT_YES + bench_about.ABOUT_ROUTER_YES)
def test_a_router_call_on_a_clear_ask_is_grounded_and_not_vetoed(q, want):
    c = R.Call("about_bird", {"about": want})
    assert R.ground(c, q, "", "fr") == "" and R.veto_reason(c, q) == ""


@pytest.mark.parametrize("q", [q for q in bench_about.ABOUT_NO if not re.search(r"dubrou|bird ai|\byou\b|t'a\b", q, re.I)]
                         + ["rédige un mail à Arthur Dubrou pour fixer un rendez-vous",
                            "fais une présentation sur Bird AI", "write a LinkedIn post about Bird AI",
                            # the cue once matched « tu es d… » and « come from » anywhere
                            "tu es d'accord avec moi ?", "vous êtes disponible demain ?",
                            "where does this word come from?"])
def test_a_router_call_on_a_look_alike_is_refused(q):
    c = R.Call("about_bird", {"about": "company"})
    assert R.ground(c, q, "", "fr") or R.veto_reason(c, q), q


def test_parser_hint_and_guards():
    assert about_intents.about("qui est Arthur Dubrou ?").args == {"about": "founder"}
    assert about_intents.about("qui est le fondateur de Mistral ?") is None
    assert about_intents.about("qui est Arthur Rimbaud ?") is None
    assert about_intents.about("rédige un mail à Arthur Dubrou") is None


# ---------------------------------------------------------------- the demo: the real card, its own text


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_demo_answer_is_written_from_the_card(lang):
    ctx = _ctx(lang)
    TOOLS["about_bird"]({"about": "founder"}, ctx)
    w = ctx.step_info["widget"]
    text, titles = opendata_demo.answer("about_bird", [w], [], {}, lang)
    assert "Arthur Dubrou" in text and "Bird Models" in text and "Paris" in text and "[1]" in text
    assert list(titles) == [w["source"]["url"]]
    assert scoring.brand_violation(text) is None


def test_the_demo_scenario_for_qui_est_arthur_dubrou_shows_the_card():
    from birds.web.backends import pick_scenario

    assert pick_scenario("Qui est Arthur Dubrou ?") == "opendata"
    assert pick_scenario("Who is Arthur Dubrou?") == "opendata"
