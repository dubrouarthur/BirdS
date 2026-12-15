"""Reproduce the mobile Eiffel Tower request. Inspect routes and content, not just file extensions."""
from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from birds.harness import agentfirst, deckcode, deckrender, doccode, guard, office_media
from birds.harness.config import Config, Context
from birds.harness.tools import files
from birds.harness.tools.opendata import entity
from tests.test_agent_first import agent_for, call
from tests.test_engine_execute import Backend, world

ASK = "Fais une présentation sur la tour Eiffel"
RUNNER = dict(runner_url="http://127.0.0.1:1", runner_token="test-transport-disabled")


@pytest.mark.parametrize("deck,docs,kinds", [
    (True, True, ["code"]), (True, False, ["doc", "code"]),
    (False, True, ["deck", "code"]), (False, False, ["deck", "doc", "code"]),
])
def test_canvas_agrees_with_deployment(deck, docs, kinds):
    schemas = agentfirst.schemas([], True, deck=deck, docs=docs)
    canvas = next(t["function"] for t in schemas if t["function"]["name"] == "create_in_canvas")
    assert canvas["parameters"]["properties"]["kind"]["enum"] == kinds
    for old, new in agentfirst.replacements(deck=deck, docs=docs).items():
        assert old not in json.dumps(schemas) and new in json.dumps(schemas)


@pytest.mark.parametrize("legacy,kind,native", [
    ("make_slides", "deck", "make_deck"), ("make_document", "doc", "make_word"),
])
def test_direct_canvas_and_template_attempts_are_redirected(tmp_path, legacy, kind, native):
    agent, llm = agent_for([call("create_in_canvas", kind=kind, request=ASK),
                            call(legacy, title="Tour Eiffel"), "Je n’ai pas pu produire le fichier."],
                           tmp_path, **RUNNER)
    agent._canvas_ok = True
    run = agent.run(ASK, lang="fr")
    assert not getattr(run, "canvas_ask", None) and run.stop_reason != "canvas"
    assert [s.tool for s in run.steps[:2]] == ["create_in_canvas", legacy]
    assert all(native in s.error for s in run.steps[:2])
    assert all(native in p["tools"] and legacy not in p["tools"] for p in llm.prompts)
    assert not list(tmp_path.rglob("*.pptx"))
    ctx = Context(Config(workspace=tmp_path, **RUNNER), http=None)
    ctx.agent_first = ctx.deck_native = ctx.docs_native = True
    ctx.config.canvas_sink = lambda *a: pytest.fail("unexpected legacy canvas")
    with pytest.raises(guard.ToolError, match=native):
        getattr(files, legacy)({}, ctx)


def test_research_alone_is_not_a_presentation(tmp_path, monkeypatch):
    from birds.harness.agent import TOOLS

    monkeypatch.setitem(TOOLS, "lookup_entity", lambda args, ctx: "Tour Eiffel, Paris, 1889.")
    monkeypatch.setattr(deckcode, "run", lambda agent, args, run, ctx: "Built: tour.pptx")
    agent, llm = agent_for([call("lookup_entity", name="Tour Eiffel"), "La tour Eiffel date de 1889.",
                            call("make_deck", code="d.save()"), "Voici le fichier."], tmp_path, **RUNNER)
    run = agent.run(ASK, lang="fr")
    assert [s.tool for s in run.steps] == ["lookup_entity", "make_deck"]
    assert any("requested presentation is missing" in str(p["messages"]) for p in llm.prompts)


def test_qwen_mcp_never_publishes_a_replaced_or_unapproved_writer(monkeypatch):
    monkeypatch.setattr(Backend, "config", RUNNER)
    for allowed, expected in [(["make_slides"], {"make_deck"}), (["make_document"], {"make_word"}),
                              (["make_slides", "make_document", "make_sheet"], {"make_word", "make_deck", "make_excel"})]:
        _, executor, _, rec = world(allowed, ASK, mode="work-docs")
        names = {t.name for t in executor.tools(rec)}
        assert names == expected | {"calculate"}
    monkeypatch.setenv("BIRD_DECK_NATIVE", "0")
    _, executor, _, rec = world(["make_slides"], ASK, mode="work-docs")
    assert {t.name for t in executor.tools(rec)} == {"make_slides", "calculate"}


def test_deck_failures_request_a_fix_without_retrying_success_or_exhaustion():
    ctx = SimpleNamespace(deck_native=True)
    failed = SimpleNamespace(tool="make_deck", error="invalid code")
    assert doccode.unfinished([failed], ctx) == "make_deck"
    assert doccode.unfinished([failed, SimpleNamespace(tool="make_deck", error=None)], ctx) == ""
    ctx._deck_runs = deckcode.MAX_RUNS
    assert doccode.unfinished([failed], ctx) == ""


def test_a_balanced_short_talk_needs_no_padding_but_alternating_list_slides_are_checked():
    def issues(layouts, **kw):
        slides = [{"layout": k, "boxes": [{"role": "body", "text": "Test", "pt": 18}]} for k in layouts]
        return deckrender.check(b"", {"slides": slides}, [], ASK, **kw)
    assert not issues(["cover", "big_number", "chart", "timeline", "image_text", "closing"])
    layouts = ["cover", "bullets", "timeline", "bullets", "chart", "closing"]
    assert any("too many lists" in e for e in issues(layouts))
    assert not issues(layouts, previous={"slides": []})


def test_targeted_document_keeps_the_cause_and_consequence_in_a_long_article():
    from birds.harness.tools.opendata import article

    passage = "== Histoire ==\n=== Radio et télévision ===\n" + "Les essais se poursuivent. " * 34
    passage += "La concession est prolongée.\n== Entretien ==\nLa peinture dure plusieurs années."
    passage += "\n== Références ==\n=== Radio ===\nRéférence de bas de page."
    text = article.for_document(passage, "Tour Eiffel", "Fiche sur la radio de la tour Eiffel", brief=True)
    assert "concession est prolongée" in text and "peinture" not in text and "bas de page" not in text
    assert article.for_document(passage, "Tour Eiffel", ASK) == article.digest(passage)
    assert len(article.for_document(passage * 80, "Tour Eiffel", "Radio et télévision")) <= article.BUDGET


def test_word_brief_is_not_an_encyclopedia_card():
    req = "Crée une fiche Word illustrée d’une page sur la tour Eiffel."
    assert agentfirst.hint(req, False, "fr", set(), docs=True)[1] == ["make_word"]
    assert not agentfirst.hint(req, False, "fr", set(), docs=False)[1]
    assert not agentfirst.hint(req, True, "fr", set(), docs=True)[1]
    assert not agentfirst.hint("Comment ouvrir Word ?", False, "fr", set(), docs=True)[1]


def test_first_draft_binds_verified_photo_and_missing_save_to_the_editable_script():
    ctx = SimpleNamespace(office_photos=[SimpleNamespace(title="Le musée")], request="Fais une présentation sur le musée")
    deck = 'from birddeck import Deck\nd = Deck("Le musée")\nd.cover(kicker="Été")\nd.steps("Plan", [])'
    finished = deckcode.finish_draft(ctx, deck)
    assert 'd.cover(kicker="Été", image="img1")' in finished
    assert finished.endswith("\nd.save()") and deckcode.finish_draft(ctx, finished) == finished
    assert "img1" not in deckcode.finish_draft(ctx, deck.replace("d.cover(", "d.cover(image=None, "))
    assert "img1" not in deckcode.finish_draft(ctx, deck + '\nd.image_text("Hall", "img2")')
    assert deckcode.finish_draft(ctx, deck + "\nd.save(") == deck + "\nd.save("
    assert deckcode.finish_draft(ctx, "import os\nos.remove('x')") == "import os\nos.remove('x')"
    ctx.request = "Une couverture sobre, uniquement du texte"
    assert "img1" not in deckcode.finish_draft(ctx, deck)
    note = 'from birddoc import Doc\nd = Doc("Le musée")\nd.lead("Une idée.", source=1)'
    assert 'source=1, image="img1")\nd.save()' in deckcode.finish_draft(ctx, note, word=True)


def _photo(tmp_path, monkeypatch, license_name="CC BY-SA 4.0", restricted=False):
    ctx = Context(config=Config(workspace=tmp_path), http=None, request=ASK, web_ok=True)
    ctx.office_subject = "make_deck"
    src = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a8/Tour_Eiffel.jpg/330px-Tour_Eiffel.jpg"
    meta = {"LicenseShortName": {"value": license_name}, "Artist": {"value": "A. Auteur"},
            "NonFree": {"value": str(restricted)}}
    response = {"query": {"pages": {"1": {"imageinfo": [{"extmetadata": meta}]}}}}
    monkeypatch.setattr(entity.http, "get", lambda *a: response)
    image = entity._image(ctx, {"thumbnail": {"source": src}})
    return ctx, {"title": "Tour Eiffel", "image": image}


def test_verified_media_survives_prior_empty_inventory_and_has_real_credit(tmp_path, monkeypatch):
    ctx, w = _photo(tmp_path, monkeypatch)
    assert not deckcode._media(ctx)
    buf = io.BytesIO()
    Image.new("RGB", (960, 1250), "blue").save(buf, "JPEG")
    seen = []
    monkeypatch.setattr(office_media.Fetcher, "image", lambda _, url: seen.append(url) or buf.getvalue())
    assert 'd.cover(image="img1")' in entity._office_photo(ctx, w)
    assert len(seen) == 1 and seen[0].endswith("/960px-Tour_Eiffel.jpg")
    [(photo, raw)] = deckcode.fresh_pictures(ctx, 'd.cover(image="img1")')
    assert photo["id"] == "img1" and "CC BY-SA 4.0" in photo["credit"] and "A. Auteur" in photo["credit"]
    assert Image.open(io.BytesIO(raw)).size[0] > 400
    assert not entity._office_photo(ctx, w) and len(seen) == 1


@pytest.mark.parametrize("lic,restricted", [("CC BY-NC", False), ("CC BY-ND", False), ("CC BY", True)])
def test_no_download_without_reuse_rights_or_permission(tmp_path, monkeypatch, lic, restricted):
    monkeypatch.setattr(office_media.Fetcher, "image", lambda *a: pytest.fail("unexpected download"))
    ctx, w = _photo(tmp_path, monkeypatch, lic, restricted)
    assert not entity._office_photo(ctx, w)
    ctx, w = _photo(tmp_path, monkeypatch)
    for req in (ASK + " sans photos", ASK + " sans image", "Make slides on Venus", ASK + " text only",
                ASK + " sans aucune photo", ASK + " hors ligne", ASK + " sans recherche web",
                ASK + " à partir de mes notes uniquement, n’utilise pas Internet", ASK + " no web search"):
        ctx.request = req
        assert not entity._office_photo(ctx, w)
    ctx.request, ctx.web_ok = ASK, False
    assert not entity._office_photo(ctx, w)
    ctx.web_ok, ctx.search_scope = True, {"sources": "academic"}
    assert not entity._office_photo(ctx, w)
