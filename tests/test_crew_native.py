"""Checked team outlines feed a native Office writer, never an implicit second canvas."""
import shutil

import pytest
from test_crew import Script, call, make_agent
from test_deckcode import cfg  # noqa: F401 - shared isolated Runner fixture

from birds.harness import crew_native, crew_plan, deckcode, doccode
from birds.harness.agent import Hooks
from birds.harness.crew import Brief, Crew, decide
from birds.web.delivery_previews import delivered_previews

ASK = "Prépare une présentation de 4 diapositives sur les collections du musée."
SLIDES = {"title": "Le musée", "slides": [
    {"title": "Le fonds", "bullets": ["330 objets conservés [1]", "La collection est ouverte."]},
    {"title": "Le parcours", "bullets": ["1887, première exposition", "1889, ouverture"]},
    {"title": "Le public", "bullets": ["Visite guidée", "Accès aux archives"]},
]}
SOURCES = [{"n": 1, "url": "https://museum.example.org/collection", "title": "Catalogue"}]
DECK = """from birddeck import Deck
d = Deck("Le musée", "Les collections et leur histoire", theme="warm")
d.cover()
d.big_number("330", "objets conservés", title="Le fonds est ouvert au public", source=1)
d.timeline("La naissance du musée", [("1887", "Première exposition"), ("1889", "Ouverture")])
d.two_columns("Deux façons de découvrir le musée", ("Visite", ["Parcours guidé"]), ("Recherche", ["Accès aux archives"]))
d.save(sources_slide=False)
"""
WORD = """from birddoc import Doc
d = Doc("Le musée", kind="memo", theme="warm")
d.heading("Les collections")
d.para("Le fonds compte 330 objets conservés et la collection est ouverte au public.", source=1)
d.table(["Date", "Événement"], [["1887", "Première exposition"], ["1889", "Ouverture"]])
d.save()
"""
DOC = {"title": "Le musée", "sections": [
    {"heading": "Les collections", "content": "Le fonds compte 330 objets conservés [1]."},
    {"heading": "Les dates", "content": "1887, première exposition. 1889, ouverture."},
]}


def setup(tmp_path, respond, runner=None, ask=ASK):
    events = []
    agent = make_agent(tmp_path, Script(respond), hooks=Hooks(on_agent=events.append))
    agent.cfg.agent_first = True
    agent.cfg.confirm_deliverables = False
    agent.cfg.runner_url = runner.runner_url if runner else "http://127.0.0.1:1"
    agent.cfg.runner_token = runner.runner_token if runner else "test"
    decision = decide(ask, mode="on")
    plan = crew_plan.make_plan(decision, ask)
    plan, _ = crew_plan.apply_edits(plan, {"audience": "experts"})
    crew = Crew(agent, decision, plan=plan)
    crew.own = crew.instr = crew.message = ask
    return crew, events


def build(crew, tool="make_slides"):
    b = Brief(tool, crew.instr, sources=SOURCES, n_slides=4)
    outline = SLIDES if tool == "make_slides" else DOC
    return crew._build(tool, outline, crew._answer_ctx(b, outline), [], SOURCES, brief=b)


@pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("pdftoppm"), reason="LibreOffice required")
@pytest.mark.parametrize("slides", [True, False])
def test_native_assembly_through_real_runner(tmp_path, cfg, slides):  # noqa: F811
    name = "make_deck" if slides else "make_word"
    code = DECK if slides else WORD
    prompt = ASK if slides else "Rédige une note de synthèse sur les collections du musée."
    writer = "make_slides" if slides else "make_document"

    def respond(tools, user, deadline):
        assert tools == [name] and "330 objets" in user
        return call(name, code=code)

    crew, events = setup(tmp_path, respond, cfg, prompt)
    run = build(crew, writer)
    assert run.steps[-1].tool == name, [(s.tool, s.error) for s in run.steps]
    assert not run.steps[-1].error and len(run.files) == 1 and not getattr(run, "canvas", None)
    data = (tmp_path / run.files[0]).read_bytes()
    source, meta = (deckcode if slides else doccode).embedded(data)
    assert source.strip() == code.strip() and meta["sources"]["1"]["url"] == SOURCES[0]["url"]
    preview, _ = delivered_previews(run)
    assert preview[run.files[0]]["rendered"]
    assert run.sources == [SOURCES[0]["url"]]
    assert not any(e.get("type", "").startswith("canvas") for e in events)
    if slides:
        assert len(meta["slides"]) == 4 and "4 diapositives" in run.answer


def test_assembler_receives_evidence_and_count_without_copying_the_old_slide_layout(tmp_path):
    crew, _ = setup(tmp_path, lambda *a: "")
    b = Brief("make_slides", crew.instr, sources=SOURCES, n_slides=4)
    draft = {**SLIDES, "slides": [*SLIDES["slides"], SLIDES["slides"][0],
                                   {"title": "Sources", "bullets": ["[1] Extra source title 3500"]}]}
    writer = crew_native.Writer(crew, b, draft, SOURCES)
    assert writer.prompt.count("330 objets conservés [1]") == 1
    assert '"required_values": ["330", "1887", "1889"]' in writer.prompt
    assert '"bullets"' not in writer.prompt and "3500" not in writer.prompt
    assert "ONLY 3 more slide calls" in writer.instruction
    assert "source=n" in writer.instruction and "notes=" in writer.instruction
    assert len(draft["slides"]) == 5


def test_wrong_fact_retried_without_rebuilding_canvas(tmp_path, monkeypatch):
    crew, events = setup(tmp_path, lambda *a: call("make_deck", code=DECK))
    from birds.canvas.birddeck import Deck

    seen = []

    def fixture(agent, args, run, ctx):
        seen.append(args["code"])
        mk = Deck("Le musée", folder=str(tmp_path))
        mk.source(1, "Catalogue", SOURCES[0]["url"])
        mk.cover()
        mk.big_number("999" if len(seen) == 1 else "330", "objets conservés", title="Le fonds", source=1)
        mk.timeline("Le musée", [("1887", "Première exposition"), ("1889", "Ouverture")])
        mk.bullets("Le public", ["Visite guidée", "Accès aux archives"])
        mk.save(sources_slide=False)
        import json

        data = (tmp_path / "out.pptx").read_bytes()
        meta = json.loads((tmp_path / "deck.json").read_text())
        return deckcode._deliver(ctx, run, DECK, data, meta, [], [], None, 0.1)

    monkeypatch.setattr(deckcode, "run", fixture)
    run = build(crew)
    assert [s.tool for s in run.steps] == ["make_deck", "make_deck"]
    assert "999" in run.steps[0].error and not run.steps[1].error
    assert len(run.files) == len(list((tmp_path / "bird_out").glob("*.pptx"))) == 1
    assert "999" in crew.llm.prompts[1]
    assert not getattr(run, "canvas", None)


def test_two_failures_are_explicit_and_never_switch_to_editing(tmp_path, monkeypatch):
    crew, events = setup(tmp_path, lambda *a: call("make_deck", code=DECK, path="my.pptx"))
    monkeypatch.setattr(deckcode, "run", lambda *a: pytest.fail("A creation cannot change an existing file"))
    run = build(crew)
    assert [s.tool for s in run.steps] == ["make_deck", "make_deck", "make_slides"]
    assert all(s.decision == "rejected" for s in run.steps[:2])
    assert "version simplifiée" in run.answer and run.files


def test_permission_and_budget_boundaries(tmp_path, monkeypatch):
    crew, _ = setup(tmp_path, lambda *a: pytest.fail("Unexpected generation"))
    assert crew_native.available(crew, "make_slides")
    crew.flagged = True
    assert not crew_native.available(crew, "make_slides")
    crew.flagged = False
    crew.calls = crew.max_calls
    assert "version simplifiée" in build(crew).answer
    crew.cfg.runner_ask = True
    assert not crew_native.available(crew, "make_slides")
    crew.cfg.runner_ask = False
    monkeypatch.setenv("BIRD_DECK_NATIVE", "0")
    assert not crew_native.available(crew, "make_slides")
    assert crew_native.available(crew, "make_document")
    crew.cfg.allowed_tools = ()
    assert not crew_native.available(crew, "make_document")


def test_forced_team_does_not_replace_an_edited_file(tmp_path):
    crew, _ = setup(tmp_path, lambda *a: "")
    edit = "Ajoute une diapositive au début de la présentation"
    assert not crew_native.edit_turn(crew.cfg, tmp_path, edit, "make_slides")
    (tmp_path / "museum.pptx").touch()
    assert crew_native.edit_turn(crew.cfg, tmp_path, edit, "make_slides")
    assert not crew_native.edit_turn(crew.cfg, tmp_path, ASK + " Ajoute une diapositive sur les visites.", "make_slides")
    assert not crew_native.edit_turn(crew.cfg, tmp_path, "Fais une présentation à partir de museum.pptx", "make_slides")


def test_action_owner_and_due_date_must_stay_in_the_right_row():
    actions = [{"action": "Ouvrir les archives", "owner": "Alice", "due": "lundi"},
               {"action": "Installer les vitrines", "owner": "Bob", "due": "mardi"}]
    table = {"kind": "table", "cols": 3,
             "cells": ["Ouvrir les archives", "Alice", "lundi", "Installer les vitrines", "Bob", "mardi"]}
    assert crew_native._actions_present(actions, [table])
    table["cells"][2], table["cells"][5] = table["cells"][5], table["cells"][2]
    assert not crew_native._actions_present(actions, [table])


def test_plan_and_sourced_drafts_reach_the_native_writer(tmp_path, monkeypatch):
    from test_crew import ASK_DECK, deck_script

    scripted = deck_script()
    attempts = []

    def respond(tools, user, deadline):
        if tools == ["make_deck"]:
            attempts.append(user)
            return call("make_deck", code=DECK)
        return scripted(tools, user, deadline)

    def rejected(agent, args, run, ctx):
        assert ctx.sources == ["https://news.test/tt1", "https://news.test/tt2"]
        raise guard.ToolError("synthetic transport failure")

    from birds.harness import guard

    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(deckcode, "run", rejected)
    crew, events = setup(tmp_path, respond, ask=ASK_DECK)
    run = crew.run(ASK_DECK, ASK_DECK)
    assert attempts and "verified_outline" in attempts[0] and "tt1" in attempts[0]
    assert "37 %" not in attempts[0] and "26 %" in attempts[0]
    assert all(x in attempts[0] for x in crew_plan.constraint_lines(crew.plan, "fr"))
    assert any(s.tool == "make_deck" and s.error == "synthetic transport failure" for s in run.steps)
    assert run.files and "version simplifiée" in run.answer and crew.calls <= crew.max_calls


def test_blocked_pages_use_sourced_entity_and_reserve_real_retry(tmp_path, monkeypatch):
    from birds.harness import guard, office_media
    from birds.harness.agent import TOOLS

    ask = "Fais une présentation sur la tour Eiffel"
    url = "https://fr.wikipedia.org/wiki/Tour_Eiffel"
    photo = office_media.Media("tower", "web", b"fixture", alt="Tour Eiffel", credit="L. Test — CC BY 4.0 — Commons",
                               licence="CC BY 4.0", source="https://commons.wikimedia.org/wiki/File:Tour.jpg")
    seen = []

    def fail_read(args, ctx):
        raise guard.ToolError("Unavailable page")

    def entity(args, ctx):
        assert args == {"name": "tour Eiffel"} and ctx.entity_article
        assert ctx.agent_first and ctx.office_subject == "make_deck" and ctx.web_ok
        ctx.sources.append(url)
        ctx.office_photos = [photo]
        ctx.step_info = {"found": 1, "widget": {"title": "Tour Eiffel", "url": url, "image": {"page": photo.source}}}
        return "Verified photo of this entry available in make_deck\nLa tour Eiffel mesure 330 mètres."

    def respond(tools, user, deadline):
        if not tools:
            return '{"recherches":["Construction de la tour Eiffel"]}'
        if tools == ["make_deck"]:
            seen.append(user)
            return call("make_deck", code=DECK)
        assert "Verified photo" not in user and "La tour Eiffel mesure 330 mètres" in user
        return call("make_slides", title="La tour Eiffel", slides=[
            {"title": "Au sommet", "bullets": ["La tour Eiffel mesure 330 mètres [1]", "98765 visiteurs"]},
            {"title": "Construction", "bullets": ["Le chantier", "Inauguration"]}])

    def rejected(agent, args, run, ctx):
        assert ctx.office_photos == [photo]
        assert deckcode._sources(ctx) == [{"n": 1, "title": "Tour Eiffel", "url": url}]
        raise guard.ToolError("synthetic verification failure")

    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    monkeypatch.setitem(TOOLS, "read_page", fail_read)
    monkeypatch.setitem(TOOLS, "lookup_entity", entity)
    monkeypatch.setattr(deckcode, "run", rejected)
    crew, events = setup(tmp_path, respond, ask=ask)
    run = crew.run(ask, ask)
    assert any(s.tool == "read_page" and s.error for s in run.steps)
    assert "0 page(s) lue(s)" in run.answer and "Fiche encyclopédique" in run.answer
    assert len(seen) == 2 and "synthetic verification failure" in seen[1]
    assert "img1: Tour Eiffel" in seen[0] and "330" in seen[0] and "98765" not in seen[0]
    assert crew.calls == crew.max_calls == 6 and run.sources == [url]


def test_long_entity_keeps_later_sections_on_the_way_to_the_writer(tmp_path):
    from birds.harness import guard

    text = "Un monument. " + "\n## Situation\n" + "Le centre historique. " * 220
    text += "\n## Histoire\nDes expériences en 1903.\n## Usage\nOuverture des archives au public."
    excerpt = guard.wrap_untrusted(crew_native._article_sample(text), "fr")
    assert len(excerpt) <= 6000
    assert "Des expériences en 1903" in excerpt and "Ouverture des archives" in excerpt
    crew, _ = setup(tmp_path, lambda *a: "")
    crew.trace["entity"] = True
    b = Brief("make_slides", crew.instr, sources=SOURCES, extracts=[{"n": 1, "text": excerpt}])
    assert excerpt in crew._shared(b)


def test_entity_research_respects_scope_and_exclusions(tmp_path):
    ask = "Fais une présentation sur la tour Eiffel"
    crew, _ = setup(tmp_path, lambda *a: "", ask=ask)
    crew.own = ask + " sans internet"
    assert not crew_native.research_allowed(crew)
    crew.own = ask
    crew.agent._search_scope = {"sources": "academic"}
    assert not crew_native.entity_evidence(crew, ["tour Eiffel"])
    crew.agent._search_scope = None
    crew.plan.exclude = ["wikipedia.org"]
    assert not crew_native.entity_evidence(crew, ["tour Eiffel"])
    crew.plan.exclude = []
    assert not crew_native.entity_evidence(crew, ["châteaux de la Loire"])
    assert not crew.steps


@pytest.mark.parametrize("licence", ["CC BY-SA 4.0", "CC BY-NC"])
def test_two_existing_sources_keep_their_numbers_and_use_only_credited_media(tmp_path, monkeypatch, licence):
    from test_native_office_routing import _photo

    from birds.harness import office_media
    from birds.harness.tools.opendata import article, entity

    ask = "Fais une présentation sur la tour Eiffel"
    crew, _ = setup(tmp_path, lambda *a: '{"recherches":["Construction de la tour Eiffel"]}', ask=ask)
    windows = [{"url": f"https://museum.test/{i}", "title": f"Archive {i}", "flagged": False,
                "text": "Construction et inauguration."} for i in [1, 2]]
    monkeypatch.setattr(crew, "_research", lambda *a: windows)
    _, card = _photo(tmp_path, monkeypatch, licence)
    summary = {"title": "Tour Eiffel", "wikibase_item": "Q243", "extract": "La tour Eiffel mesure 330 mètres.",
               "thumbnail": {"source": card["image"]["src"]},
               "content_urls": {"desktop": {"page": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}}}
    monkeypatch.setattr(entity, "_summary", lambda *a: summary)
    monkeypatch.setattr(entity, "_entities", lambda *a, **k: {})
    monkeypatch.setattr(article, "fetch", lambda *a: pytest.fail("Only a photo is needed"))
    urls = []
    monkeypatch.setattr(office_media.Fetcher, "image", lambda _, url: urls.append(url) or b"fixture")
    monkeypatch.setattr(office_media, "prepare", lambda raw, mid, kind, **meta:
                        office_media.Media(mid, kind, raw, w=960, h=1200, **meta))
    brief = crew._brief_generic()
    assert [s["url"] for s in brief.sources] == [w["url"] for w in windows]
    assert [s["n"] for s in brief.sources] == [1, 2] and 330 not in brief.allowed
    assert len(crew.steps) == 1 and not crew.steps[0][1].error
    if licence == "CC BY-NC":
        assert not urls and not crew.office_photos
        return
    assert len(urls) == 1
    writer = crew_native.Writer(crew, brief, SLIDES, brief.sources)
    [photo] = writer.ctx.office_photos
    assert photo.source == "https://commons.wikimedia.org/wiki/File:Tour_Eiffel.jpg"
    assert photo.credit == "A. Auteur — CC BY-SA 4.0 — Wikimedia Commons"
    assert "img1: Tour Eiffel" in writer.prompt
