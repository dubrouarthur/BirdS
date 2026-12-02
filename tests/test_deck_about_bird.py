"""A deck or a document about Bird itself (live 02/12/2026: « Prépare une présentation sur bird models » was researched
on the web and illustrated with a cartoon bird): Bird's official card (about_bird) is the research source, its facts
are the only ones on Bird, and the pictures are Bird's own visuals (birds/canvas/brand.py). Another Bird (the film,
the animal, Twitter's bird, the scooters) and another Arthur never get either."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.canvas import brand
from birds.canvas import progressive as pg
from birds.harness import about_intents, grounding
from birds.harness import office_media as om
from birds.harness import router as R
from birds.harness.tools.opendata import about
from birds.scoring import brand_violation

ROOT = Path(__file__).resolve().parents[1]


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BENCH = _script("bench_deck_about_bird")
BG = _script("bench_grounding")


def _plan(subject: str, kind: str = "slides", research: str = "entity"):
    return R.Plan(R.Decision(modules=[R.Call("office", {"kind": kind, "subject": subject, "research": research})],
                             source="model"))  # fmt: skip


# ------------------------------------------------------------------ the decision: the model's subject, mapped


@pytest.mark.parametrize("q,subject,want", BG.OWN_YES)
def test_a_subject_that_is_bird_is_researched_from_its_official_card(q, subject, want):
    assert grounding.decide(q, False, _plan(subject)).own == want  # the router's subject (the model decides)
    assert grounding.decide(q, False).own == want  # router off: Bird's whole names in the words


@pytest.mark.parametrize("q,subject", BG.OWN_NO)
def test_another_bird_or_another_arthur_never_gets_birds_card(q, subject):
    assert grounding.decide(q, False, _plan(subject)).own == ""
    assert grounding.decide(q, False).own == ""


def test_the_hard_vetoes_still_win_and_the_model_saying_no_research_is_kept():
    assert grounding.decide("Fais une présentation sur Bird Models à partir de ce fichier", True).own == ""
    assert grounding.decide("modèle vierge de présentation Bird Models").subject == ""
    assert grounding.decide("présentation sur Bird Models", False, _plan("", research="none")).subject == ""
    # « notre » with Bird's whole name: the user is Bird's team, its official facts are still theirs
    assert grounding.decide("présentation sur notre startup Bird Models").own == "company"


def test_the_research_hint_names_the_card_title():
    assert about_intents.research_hint("slides about bird models") == ("Bird Models", "company")
    assert about_intents.research_hint("fais un doc sur arthur dubrou") == ("Arthur Dubrou", "founder")
    assert about_intents.research_hint("make a deck about Bird S 4B") == ("Bird S 4B", "bird")
    assert about_intents.research_hint("présentation sur les oiseaux") == ("", "")


# ------------------------------------------------------------------ the sheet: Bird's press kit, nothing else


def _tool(calls, lang="fr"):
    def tool(name, args, ctx=None):
        calls.append(name)
        ctx = ctx or SimpleNamespace(sources=[], lang=lang, step_info=None)
        step = SimpleNamespace(error=None, flags=[], info={}, decision="allow")
        if name == "about_bird":
            text = about.about_bird(args, ctx)
            step.info = dict(ctx.step_info)
            return step, text, ctx
        step.info = {"results": BENCH.OTHER_BIRDS}
        return step, "", ctx

    return tool


def test_the_sheet_is_the_press_kit_with_its_page_and_no_web_search():
    calls: list = []
    sh = grounding.build(_tool(calls), grounding.Choice("Bird Models", "entity", "model", own="company"), "fr",
                         full=True, words="Prépare une présentation sur Bird Models")  # fmt: skip
    assert calls == ["about_bird"]  # never a web search on « Bird »: it finds other Birds
    assert sh.found and sh.own == "company" and sh.widget["first_party"]
    assert [s["url"] for s in sh.sources] == [about.PAGE["fr"]]
    assert sh.sources[0]["title"] == "Bird Models · dossier de presse"
    text = "\n".join(t for _, t in sh.lines)
    for fact in ("Arthur Dubrou", "Paris", "4 milliards de paramètres", "environ 100 fois plus petit", "en France"):
        assert fact in text
    assert sh.as_dict()["own"] == "company"
    note = grounding.note(sh, "fr", {1: 3})
    assert note.startswith("Faits officiels de Bird Models (dossier de presse)") and "[3] " in note
    assert "seuls faits" in note and "autre Bird" in note
    assert brand_violation(note) is None
    assert grounding.lines_for(sh, "Contact") == sh.lines  # every slide may need any of Bird's facts
    en = grounding.note(grounding.build(_tool([], "en"), grounding.Choice("Bird S 4B", "entity", "model", own="bird"), "en"),
                        "en")  # fmt: skip
    assert en.startswith("Bird Models' official facts (press kit)") and "4 billion parameters" in en


def test_an_invented_figure_about_bird_is_removed_by_the_audit():
    sh = grounding.build(_tool([]), grounding.Choice("Bird Models", "entity", "model", own="company"), "fr")
    ev = grounding.evidence(sh, "Prépare une présentation sur Bird Models")
    a = grounding.Audit()
    block = {"title": "Chiffres clés", "parts": [{"t": "list", "items": [
        "Bird S 4B compte 4 milliards de paramètres [1]", "Bird Models a levé 12 millions d'euros en 2025",
        "Fondée à Miami en 2017"]}]}  # fmt: skip
    grounding.audit_block(block, ev, "Prépare une présentation sur Bird Models", a, figures=True)
    items = block["parts"][0]["items"]
    assert items == ["Bird S 4B compte 4 milliards de paramètres [1]"]


def test_an_edit_of_a_deck_about_bird_keeps_its_official_card():
    doc = {"kind": "deck", "sources": [{"n": 1, "url": about.PAGE["fr"], "title": "Bird Models · dossier de presse"}]}
    c = grounding.subject_of(doc)
    assert c is not None and c.own == "company"
    assert grounding.subject_of({"kind": "deck", "sources": [{"url": "https://fr.wikipedia.org/wiki/Oiseau"}]}).own == ""


# ------------------------------------------------------------------ the whole pipeline (recorded tools)


@pytest.mark.parametrize("q,kind,want", BENCH.YES)
def test_a_deck_about_bird_uses_its_facts_and_its_own_visuals(q, kind, want):
    r = BENCH.measure(q, kind)
    assert r["own"] == want and r["calls"][0] == "about_bird" and "lookup_entity" not in r["calls"]
    assert r["press_cited"] and {"arthur dubrou", "askbird.io"} <= set(r["official_in_plan"])
    assert r["foreign_in_deck"] == []  # Miami's scooters, the 1988 film: never Bird's story
    assert r["stock_bird_pictures"] == 0 and r["brand_pictures"] >= 2
    if kind == "deck":
        assert r["cover"].startswith(brand.CREDIT["en" if r["lang"] == "en" else "fr"])
    assert not any(web_q for web_q in r["calls"] if web_q == "web_search")  # every slide named Bird: the card


@pytest.mark.parametrize("q,kind", BENCH.NO)
def test_another_bird_gets_the_usual_research_and_pictures(q, kind):
    r = BENCH.measure(q, kind)
    assert r["own"] == "" and "about_bird" not in r["calls"] and not r["press_cited"]
    assert r["brand_pictures"] == 0 and r["card"] is not True


def test_the_bench_scores_after_the_fix():
    yes = [BENCH.measure(q, k) for q, k, _ in BENCH.YES]
    no = [BENCH.measure(q, k) for q, k in BENCH.NO]
    s = BENCH.score(yes, no)
    assert s["yes_official_facts"] == len(BENCH.YES) and s["yes_foreign_facts"] == 0
    assert s["yes_brand_cover"] == sum(k == "deck" for _, k, _ in BENCH.YES) and s["yes_stock_bird_pictures"] == 0
    assert s["no_bird_card"] == 0 and s["no_brand_pictures"] == 0
    # the brand rules (review 02/12/2026): no hardware, no base model, no figure the press kit does not give
    assert s["yes_brand_rule_breaks"] == 0 and s["yes_numbers_not_in_kit"] == 0 and s["yes_bare_100"] == 0


@pytest.mark.parametrize("words", ["j'ai besoin d'une présentation sur Bird", "j'ai adoré Bird, fais-en une présentation",
                                   "présentation sur Bird pour mon cours, j'ai oral demain"])  # fmt: skip
def test_the_french_j_ai_is_not_ai(words):
    assert about_intents.research_subject("Bird", words) == ""
    assert about_intents.research_hint(words) == ("", "")
    assert about_intents.research_subject("Bird", "make slides about Bird, the AI assistant") == "company"


@pytest.mark.parametrize("lang,before,after", [
    ("fr", "100 fois plus petit qu'un grand modèle [1]", "Environ 100 fois plus petit qu'un grand modèle [1]"),
    ("fr", "Bird S 4B est 100 fois plus petit", "Bird S 4B est environ 100 fois plus petit"),
    ("fr", "Bird S 4B est environ 100 fois plus petit", "Bird S 4B est environ 100 fois plus petit"),
    ("fr", "1 100 fois", "1 100 fois"),
    ("en", "It is 100x smaller", "It is about 100x smaller"),
    ("en", "About 100 times smaller", "About 100 times smaller"),
])  # fmt: skip
def test_the_size_figure_keeps_its_about_as_the_press_kit_says_it(lang, before, after):
    b = {"title": "100 fois plus petit", "parts": [{"t": "list", "items": [before]}, {"t": "kpi", "items": [{"value": "100 fois", "label": "x"}]},
                   {"t": "image", "query": "100 fois"}]}  # fmt: skip
    brand.approx(b, lang)
    assert b["parts"][0]["items"] == [after]
    assert b["parts"][1]["items"][0]["value"] == ("Environ" if lang == "fr" else "About") + " 100 fois"
    assert b["parts"][2]["query"] == "100 fois"  # a picture query is not prose
    assert b["title"] == ("Environ" if lang == "fr" else "About") + " 100 fois plus petit"


def test_a_slide_on_another_topic_in_a_deck_about_bird_is_searched_without_other_birds():
    calls: list = []
    plan = BENCH.scripted_plan("présentation de Bird pour un investisseur", "deck", "Bird", "fr")
    plan["slides"][4] = {**plan["slides"][4], "data": "web", "search": "petits modèles de langage énergie"}
    e = pg.Env(llm=BENCH.ScriptedLLM(plan), tok=BENCH.Tok(), lang="fr", words="présentation de Bird pour un investisseur",
               kind="deck", aid="a0123456789ab", emit=lambda ev: None, finder=BENCH.stock_finder([]),
               tool=BENCH.recorded_tool("fr", calls), level="faucon", structured="", subject="Bird", research="entity",
               research_source="model", own="company")  # fmt: skip
    res = pg.Pipeline(e).run()
    assert calls.count("web_search") == 1  # the slide that does not name Bird: searched as usual
    assert "miami" not in json.dumps(res.doc, ensure_ascii=False).lower()


def test_parallel_picture_searches_get_distinct_visuals_and_the_cover_its_own():
    # live 02/12: the cover and four slides asked for Bird pictures at once; two jobs took the same visual twice
    plan = BENCH.scripted_plan("Prépare une présentation sur Bird Models", "deck", "Bird Models", "fr")
    for i, q in ((1, "Bird Models office Paris"), (3, "Arthur Dubrou at desk"), (5, "Bird logo on website")):
        plan["slides"][i] = {**plan["slides"][i], "visual": "image", "layout": "image-right", "image_query": q}
    plan["cover_image"] = "Bird Models office Paris"
    for _ in range(5):
        e = pg.Env(llm=BENCH.ScriptedLLM(plan), tok=BENCH.Tok(), lang="fr", words="Prépare une présentation sur Bird "
                   "Models", kind="deck", aid="a0123456789ab", emit=lambda ev: None, finder=BENCH.stock_finder([]),
                   tool=BENCH.recorded_tool("fr", []), level="faucon", structured="", subject="Bird Models",
                   research="entity", research_source="model", own="company")  # fmt: skip
        doc = pg.Pipeline(e).run().doc
        media = doc["media"]
        assert media[doc["cover"]["media"]]["source"].endswith("#visuel-1")  # the cover: the mark on obsidian
        srcs = [m["source"] for m in media.values()]
        assert len(srcs) == len(set(srcs)) and all(brand.is_press(s) for s in srcs if "openverse" not in s)
        parts = [p for b in doc["blocks"] for p in b["parts"] if p.get("t") == "image"]
        assert sum(1 for p in parts if p.get("media")) >= 3


# ------------------------------------------------------------------ Bird's own visuals


def test_the_visuals_exist_are_light_and_are_credited_to_bird_models():
    for name, *_ in brand.ASSETS:
        for lg in ("fr", "en"):
            p = brand.DIR / name.format(lang=lg)
            assert p.is_file() and p.stat().st_size < 120_000
    m = brand.media(0, "w0", "fr")
    assert m.kind == "web" and m.w == 1600 and m.h == 900 and m.data
    assert m.credit == "Visuel officiel de Bird Models" and m.licence == "© Bird Models"
    assert m.source.startswith(about.PAGE["fr"]) and brand.is_press(m.source)
    en = brand.media(1, "w2", "en")
    assert en.alt.startswith("A large model and Bird S 4B") and en.logo  # the figure is never cropped


def test_each_visual_is_placed_once_and_the_cover_comes_first():
    used: list[str] = []
    got = []
    for i in range(len(brand.ASSETS) + 1):
        m = brand.pick(used, f"w{i}", "fr", cover=i == 0)
        if m is None:
            break
        used.append(m.source)
        got.append(m.source.rsplit("#", 1)[1])
    assert got == ["visuel-1", "visuel-2", "visuel-3", "visuel-4"]
    assert brand.pick(used, "w9", "fr") is None  # then a placeholder, never a stock bird


def test_the_brand_finder_keeps_the_usual_search_for_other_pictures_and_refuses_a_stock_bird():
    def stock(q, exclude, mid):
        return om.Media(id=mid, kind="web", data=b"x", title=q, alt=q, source=f"https://openverse.org/{q}")

    find = brand.finder(stock, "fr", cover_query="Bird Models")
    assert find("Bird Models", [], "w1").credit.startswith("Visuel officiel")  # the cover query
    assert find("logo Bird", [], "w2").credit.startswith("Visuel officiel")
    assert find("Paris skyline", [], "w3").source == "https://openverse.org/Paris skyline"
    assert find("a colourful parrot", [], "w4") is None  # a stock bird never stands for Bird
    assert brand.about_bird("Bird Models team") and not brand.about_bird("solar panels")


def test_the_visuals_say_only_the_press_kits_figures():
    spec = importlib.util.spec_from_file_location("deck_visuals", ROOT / "press" / "src" / "deck_visuals.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for lg, labels in mod.SCALE.items():
        text = " ".join(labels)
        assert brand_violation(text) is None
        assert ("100 fois plus petit" if lg == "fr" else "100 times smaller") in text


def test_a_deck_citing_birds_press_page_gets_the_brand_finder(monkeypatch):
    from birds.web import canvas_web

    agent = SimpleNamespace(llm=None, http=None, cfg=SimpleNamespace())
    monkeypatch.setattr(om, "Fetcher", lambda *a, **k: None)
    doc = {"kind": "deck", "cover": {"query": "Bird Models"}, "media": {},
           "sources": [{"n": 1, "url": about.PAGE["fr"], "title": "Bird Models · dossier de presse"}]}  # fmt: skip
    find = canvas_web._finder("server", agent, doc, "fr")
    assert find("Bird Models", [], "w1").credit.startswith("Visuel officiel")
    other = canvas_web._finder("server", agent, {"kind": "deck", "sources": []}, "fr")
    assert other.__qualname__ != find.__qualname__


def test_the_package_ships_the_visuals():
    assert '"canvas/brand/*"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
