"""The progressive deck / document pipeline (birds/canvas/progressive.py, docs/CANVAS.md § 11): the plan is
validated, a statistic is never a photo, pictures and figures come from tools, a failed picture is a designed
placeholder, the exports carry the pictures and the native charts."""

from __future__ import annotations

import base64
import io
import json
import re
import threading
from pathlib import Path
from types import SimpleNamespace

from birds.canvas import dsl, export, images
from birds.canvas import progressive as pg
from birds.harness import office_media as om


class Tok:
    def apply_chat_template(self, messages, tools=None, tokenize=False, add_generation_prompt=True, **kw):
        return "\n".join(m["content"] for m in messages)


PLAN = {
    "title": "La mobilité douce à Lyon",
    "subtitle": "Conseil municipal",
    "audience": "les élus",
    "message": "Le vélo et la marche gagnent du terrain.",
    "cover_image": "Lyon cyclists street",
    "slides": [
        {"title": "Pourquoi agir", "intent": "le constat", "layout": "image-right", "visual": "image",
         "image_query": "[cyclists Lyon 1]", "data": "none"},
        {"title": "Le vélo cargo en chiffres", "intent": "les chiffres", "layout": "bullets", "visual": "image",
         "image_query": "Paris bike cargo statistics", "data": "web", "search": "vélo cargo chiffres"},
        {"title": "Le chômage recule", "intent": "contexte", "layout": "chart", "visual": "chart",
         "data": "statistics", "indicator": "unemployment", "places": "France", "since": "2015"},
        {"title": "Les étapes", "intent": "le plan", "layout": "steps", "visual": "diagram", "data": "none"},
        {"title": "Un quartier piéton", "intent": "exemple", "layout": "image-left", "visual": "image",
         "image_query": "pedestrian street market", "data": "none"},
        {"title": "Décider", "intent": "la suite", "layout": "bullets", "visual": "none", "data": "none"},
    ],
}  # fmt: skip


class LLM:
    """The plan first (structured output), then one slide per call, named after the slide's title."""

    def __init__(self, plan=PLAN):
        self.plan, self.calls, self.lock = plan, [], threading.Lock()

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        with self.lock:
            self.calls.append(prompt)
        if "[Plan]" in prompt:
            return {"text": json.dumps(self.plan), "completion_tokens": 300, "prompt_tokens": 500}
        title = prompt.split("« ", 2)[2].split(" »", 1)[0] if "diapositive" in prompt else "Section"
        slide = re.search(r"(?:diapositive|section) (\d+) sur \d+ : « (.+?) »", prompt)
        if slide is None or slide.group(2) == "Pourquoi agir":
            body = (
                f"# {title}\n- La métropole de Lyon compte 1 400 km d'aménagements cyclables [1]\n"
                "- La Part-Dieu accueille la plus grande vélostation de France\n"
                "- Les Voies lyonnaises relieront 12 lignes d'ici 2026\n- Des rues scolaires devant 40 écoles\n"
            )
        else:  # every slide its own points: a fact said twice is removed (progressive.dedupe_across)
            title, k = slide.group(2), 6 * int(slide.group(1))
            words = [_NOUNS[(k + j) % len(_NOUNS)] for j in range(6)]
            body = f"# {title}\n" + "".join(f"- {title} : {words[2 * j]} et {words[2 * j + 1]} au quotidien\n"
                                             for j in range(3))  # fmt: skip
        return {"text": body, "completion_tokens": 120, "prompt_tokens": 400}


_NOUNS = ["tramways", "trottoirs", "stationnements", "squares", "passerelles", "quais", "marchés", "gares", "places",
          "pistes", "budgets", "crèches", "jardins", "parvis", "ruelles", "berges", "halles", "carrefours", "fontaines",
          "tunnels", "écluses", "remparts", "kiosques", "bassins", "terrasses", "allées", "hangars", "pontons",
          "chantiers", "musées", "lycées", "stades", "piscines", "bibliothèques", "théâtres", "jetées", "phares",
          "moulins", "vergers", "étangs", "collines", "prairies"]  # fmt: skip


def _jpeg() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (320, 200), (40, 120, 200)).save(buf, "JPEG")
    return buf.getvalue()


def finder(found: set[str]):
    def find(q, exclude, mid):
        if not any(w in q.lower() for w in found):
            return None
        return om.Media(id=mid, kind="photo", data=_jpeg(), fmt="jpeg", w=320, h=200, alt=q, title=q,
                        credit="Jane Doe — CC BY — Wikimedia Commons", licence="CC BY",
                        source=f"https://commons.wikimedia.org/wiki/File:{q.replace(' ', '_')}.jpg")  # fmt: skip

    return find


def tool(name, args, ctx=None):
    ctx = ctx or SimpleNamespace(charts=[])
    step = SimpleNamespace(error=None, flags=[], info={})
    if name == "get_statistics":
        ctx.charts = [{"type": "line", "unit": "%", "title": "Taux de chômage, France", "columns": ["Année", "France"],
                       "rows": [["2015", 10.4], ["2019", 8.4], ["2024", 7.3]],
                       "data_source": {"label": "Eurostat", "dataset": "une_rt_a",
                                       "url": "https://ec.europa.eu/eurostat/databrowser/view/une_rt_a"}}]  # fmt: skip
        text = (
            "Graphique affiché à l'utilisateur (ne cite pas cette note) : « Taux de chômage » (annuel), données "
            "réelles Eurostat une_rt_a. France : 10,4 % en 2015 → 7,3 % en 2024. Ne redessine pas le graphique"
        )
        return step, text, ctx
    if name == "web_search":
        step.info = {"results": [{"url": "https://www.lyon.fr/velo", "title": "Le vélo à Lyon",
                                  "snippet": "La métropole de Lyon compte 1 400 km d'aménagements cyclables en 2024."}]}  # fmt: skip
        return step, "results", ctx
    step.error = "blocked"
    return step, "", ctx


def env(kind="deck", events=None, plan=PLAN, found=("cyclists", "pedestrian", "lyon")):
    events = [] if events is None else events
    return pg.Env(llm=LLM(plan), tok=Tok(), lang="fr", words="Fais une présentation sur la mobilité douce à Lyon",
                  kind=kind, aid="a0123456789ab", emit=events.append, finder=finder(set(found)), tool=tool,
                  level="faucon", structured="")  # fmt: skip


def test_the_plan_is_validated_and_a_statistic_is_never_a_photo():
    repairs: list[str] = []
    o = pg.parse_outline(json.dumps(PLAN), "deck", "mobilité douce", "fr", repairs)
    by = {it.title: it for it in o.items}
    assert by["Pourquoi agir"].query == "cyclists Lyon"  # the model's notation cleaned
    stat = by["Le vélo cargo en chiffres"]
    assert stat.visual == "kpi" and stat.query == ""  # a statistic: key figures (web data), never a photo
    assert by["Les étapes"].visual == "steps"  # a diagram is drawn by the canvas
    assert any("photo of a statistic" in r for r in repairs)
    assert pg.parse_outline("pas un plan", "deck", "x") is None


def test_the_pipeline_gathers_in_parallel_and_streams_the_deck():
    events: list[dict] = []
    res = pg.Pipeline(env(events=events)).run()
    doc = res.doc
    snaps = [e for e in events if e["type"] == "canvas" and e["phase"] == "stream"]
    assert len(snaps) >= 3  # the outline, then the slides filling in
    assert all(b.get("pending") for b in snaps[0]["doc"]["blocks"])
    media = [m for e in events if e["type"] == "canvas_media" for m in e["media"]]
    assert {m["id"] for m in media} >= {"w0", "w1", "w5"}  # the cover and the two photos, found by the tool
    assert all(m["licence"] and m["credit"] for m in media)
    chart = next(p for b in doc["blocks"] for p in b["parts"] if p["t"] == "chart")
    assert chart["source"].startswith("Eurostat") and chart["rows"][0] == ["2015", 10.4]
    body = [b for b in doc["blocks"] if b["title"] != "Sources"]
    assert len(body) == 6 and all(len(b["parts"]) >= 1 for b in body)
    first = next(b for b in body if b["title"] == "Pourquoi agir")
    assert len([x for p in first["parts"] if p["t"] == "list" for x in p["items"]]) >= 3  # full content
    assert not any(p["t"] == "image" for b in body if b["title"] == "Le vélo cargo en chiffres" for p in b["parts"])
    assert doc["sources"] and doc["sources"][0]["url"].startswith("https://")
    lines = [ln["text"] for ln in res.lines]
    assert any(t.startswith("Plan : 6 diapositives") for t in lines)
    assert dsl.validate(doc)["blocks"]  # a valid canvas document


def test_a_picture_not_found_is_a_designed_placeholder_with_a_clean_label():
    res = pg.Pipeline(env(found=("cyclists",))).run()  # the pedestrian street is not found
    ph = [p for b in res.doc["blocks"] for p in b["parts"] if p["t"] == "image" and not p.get("media")]
    assert len(ph) == 1 and ph[0]["missing"] is True and ph[0]["query"] == "pedestrian street market"
    kept = dsl.validate(res.doc)
    assert any(p.get("missing") for b in kept["blocks"] for p in b["parts"] if p["t"] == "image")
    assert res.counts["missing_images"] == 1
    # the search is not repeated after the turn (images.resolve skips a placeholder already searched)
    assert images.resolve(res.doc, lambda q, e, m: (_ for _ in ()).throw(AssertionError("searched again"))) == []


def test_a_document_has_full_sections_and_a_fast_level_reads_no_web():
    e = env(kind="doc", plan={**PLAN, "sections": PLAN["slides"][:5], "slides": None})
    e.level = "hirondelle"
    calls = []
    e.tool = lambda *a, **k: calls.append(a) or tool(*a, **k)
    res = pg.Pipeline(e).run()
    assert res.doc["kind"] == "doc" and len(res.doc["blocks"]) == 5
    assert calls == []  # Hirondelle: plan, pictures and writing only


def test_the_write_prompt_asks_for_specific_content():
    o = pg.parse_outline(json.dumps(PLAN), "deck", "mobilité douce", "fr")
    msg = pg.write_message(o, 5, "mobilité douce", "fr", pg.Gathered())
    assert "3 à 5 points précis" in msg and "jamais une généralité" in msg
    o2 = pg.parse_outline(json.dumps({**PLAN, "sections": PLAN["slides"][:4]}), "doc", "x", "en")
    assert "2 to 4 paragraphs" in pg.write_message(o2, 0, "x", "en", pg.Gathered())


def test_exports_carry_the_pictures_and_a_native_chart():
    res = pg.Pipeline(env()).run()
    doc = dsl.validate(res.doc)
    jpeg = base64.b64encode(_jpeg()).decode()
    media = {mid: jpeg for mid in (doc.get("media") or {})}
    data, _name, _ = export.export(doc, "pptx", media)
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    shapes = [sh for s in prs.slides for sh in s.shapes]
    assert sum(1 for sh in shapes if sh.shape_type == 13) >= 2  # pictures
    assert any(getattr(sh, "has_chart", False) and sh.has_chart for sh in shapes)  # a native, editable chart
    docx_doc = {**doc, "kind": "doc"}
    blob = export.export(docx_doc, "docx", media)[0]
    from docx import Document

    d = Document(io.BytesIO(blob))
    assert len(d.inline_shapes) >= 2  # the photos and the chart as figures


def test_a_new_deck_request_runs_the_pipeline_in_the_web_turn(tmp_path, monkeypatch):
    """The whole chat turn: plan, slides streamed, the final version and the chat line (no web, no pictures here:
    the transport is the subject)."""
    import pytest

    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    monkeypatch.setenv("BIRD_CANVAS_PROGRESSIVE", "1")
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr(images, "search_web", lambda *a, **k: None)  # no picture source reachable in tests
    plan = {**PLAN, "slides": [{**s, "data": "none"} for s in PLAN["slides"]]}

    class Web(LLM):
        def generate(self, prompt, max_tokens, stop, deadline=None, extra=None, **_):
            return super().generate(prompt, max_tokens, stop, deadline, extra)

    backend = HarnessBackend(Web(plan), Tok(), model="bird-test")
    s = Settings(demo_delay=0.0, signing_secret=b"x" * 32, signing="configured", rate_limit=0)
    with TestClient(create_app(s, server_backend=backend)) as client:
        r = client.post("/api/chat", json={"messages": [{"role": "user", "content":
                        "Fais une présentation sur la mobilité douce à Lyon"}], "reflexion": "hirondelle"})  # fmt: skip
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    kinds = [e["type"] for e in events]
    assert "canvas_progress" in kinds
    final = next(e for e in events if e["type"] == "canvas" and e["phase"] == "final")
    assert len(final["doc"]["blocks"]) == 6
    ph = [p for b in final["doc"]["blocks"] for p in b["parts"] if p["t"] == "image"]
    assert ph and all(p.get("missing") for p in ph)  # searched, not found: designed placeholders
    answer = next(e for e in events if e["type"] == "answer")
    assert answer["canvas"]["aid"] == final["aid"]


def test_the_single_generation_never_keeps_a_photo_of_a_statistic():
    from birds.canvas import turn

    doc = {"kind": "deck", "title": "Vélo", "blocks": [
        {"id": "b1", "title": "Chiffres", "parts": [{"t": "text", "text": "a"},
                                                    {"t": "image", "query": "[Paris bike cargo statistics]"}]},
        {"id": "b2", "title": "Rue", "parts": [{"t": "image", "query": "Photo : [cargo bike street 2]"}]}]}  # fmt: skip
    repairs: list[str] = []
    turn.photo_queries(doc, repairs)
    assert [p["t"] for p in doc["blocks"][0]["parts"]] == ["text"] and repairs
    assert doc["blocks"][1]["parts"][0]["query"] == "cargo bike street"


def test_echoed_or_repeated_queries_off_subject_series_and_notation_are_caught():
    plan = {**PLAN, "slides": [
        {"title": "Chômage des jeunes", "visual": "image", "image_query": "uniquement", "data": "none", "intent": "x",
         "layout": "image-right"},
        {"title": "Le marché du travail", "visual": "image", "image_query": "job center queue", "data": "none",
         "intent": "x", "layout": "bullets"},
        {"title": "Les seniors", "visual": "image", "image_query": "job center queue", "data": "none", "intent": "x",
         "layout": "bullets"},
        {"title": "Démographie", "visual": "chart", "data": "statistics", "indicator": "population", "intent": "x",
         "layout": "chart"},
    ]}  # fmt: skip
    repairs: list[str] = []
    o = pg.parse_outline(json.dumps(plan), "deck", "Fais une présentation sur la mobilité douce", "fr", repairs)
    # « uniquement » is an echo of the instructions: no concrete thing to show, no photo slot (nor its layout)
    assert (o.items[0].query, o.items[0].visual, o.items[0].layout) == ("", "none", "")
    assert o.items[1].query == "job center queue"
    assert (o.items[2].query, o.items[2].visual) == ("", "none")  # never the picture of another slide
    assert o.items[3].data == "web" and o.items[3].indicator == ""  # a population chart off-subject: vetoed
    block = {"parts": [
        {"t": "text", "text": "[Graphique des données officielles : population de 65 à 68 M] La ville change [1]."},
        {"t": "steps", "items": [{"title": "<étape>", "text": "Concerter"}, {"title": "<date>", "text": ""}]},
        {"t": "list", "items": ["Graphique montrant la tendance descendante", "10,4 % en 2015 [1]"]},
        {"t": "chart", "type": "line", "columns": ["a", "b"], "rows": [["2015", 10.4]], "source": "Eurostat"},
    ]}  # fmt: skip
    assert pg.scrub(block) >= 2
    assert block["parts"][0]["text"] == "La ville change [1]."
    assert block["parts"][1]["items"] == [{"title": "", "text": "Concerter"}]
    assert block["parts"][2]["items"] == ["10,4 % en 2015 [1]"]  # a point announcing the chart beside it goes
    twice = {**PLAN, "slides": [*PLAN["slides"], {**PLAN["slides"][2], "title": "Le chômage en 2024"}]}
    o2 = pg.parse_outline(json.dumps(twice), "deck", "mobilité douce", "fr")
    assert [it.data for it in o2.items].count("statistics") == 1  # one chart per series


def test_the_same_picture_is_never_placed_twice():
    same = lambda q, exclude, mid: None if "https://x/1.jpg" in exclude else om.Media(  # noqa: E731
        id=mid, kind="photo", data=_jpeg(), fmt="jpeg", w=320, h=200, alt=q, title=q, credit="c", licence="CC0",
        source="https://x/1.jpg")  # fmt: skip
    e = env()
    e.finder = same
    res = pg.Pipeline(e).run()
    placed = [p for b in res.doc["blocks"] for p in b["parts"] if p["t"] == "image" and p.get("media")]
    cover = 1 if (res.doc.get("cover") or {}).get("media") else 0
    assert len(placed) + cover == 1


def test_a_plan_without_any_fact_gets_web_facts_at_full_depth():
    plan = {**PLAN, "slides": [{**x, "data": "none", "visual": "none"} for x in PLAN["slides"]]}
    calls: list[str] = []
    e = env(plan=plan)
    e.tool = lambda name, args, ctx=None: calls.append(name) or tool(name, args, ctx)
    res = pg.Pipeline(e).run()
    assert calls.count("web_search") >= 3 and any("no fact planned" in r for r in res.repairs)
    assert res.doc["sources"]


def test_an_unrelated_search_result_is_never_a_source_and_a_slide_never_says_it_twice():
    def junk(name, args, ctx=None):
        step = SimpleNamespace(error=None, flags=[], info={"results": [
            {"url": "https://fr.wikipedia.org/wiki/Jordanie_football", "title": "Équipe de Jordanie de football",
             "snippet": "La sélection nationale de football de Jordanie dispute la coupe d'Asie depuis 1984."}]})  # fmt: skip
        return step, "", ctx

    e = env()
    e.tool = junk
    p = pg.Pipeline(e)
    p.gather_until = 1e18
    assert p.web(pg.Item("Le train de nuit Paris-Vienne", search="train de nuit Europe")) == []
    block = {"parts": [
        {"t": "list", "items": ["1850 : premier train de nuit en France", "1870 : extension du réseau en Allemagne"]},
        {"t": "timeline", "items": [{"when": "1850", "what": "premier train de nuit en France"},
                                    {"when": "1870", "what": "extension du réseau en Allemagne"}]},
    ]}  # fmt: skip
    assert pg.dedupe_visual(block) == 1 and [x["t"] for x in block["parts"]] == ["timeline"]


# ------------------------------------------------------------------ research before writing (grounding.py)

CURIE = json.loads((Path(__file__).parent / "fixtures" / "entity" / "marie_curie.json").read_text(encoding="utf-8"))


class CurieLLM(LLM):
    """Each slide: two facts of the sheet (cited), an invented year and a quotation of an invented author."""

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        if "[Plan]" in prompt:
            return super().generate(prompt, max_tokens, stop, deadline, extra)
        with self.lock:
            self.calls.append(prompt)
        title = prompt.split("« ", 3)[3].split(" »", 1)[0] if "diapositive" in prompt else "Section"
        return {"text": f"# {title}\n- Marie Curie naît à Varsovie en 1867 [1]\n- Prix Nobel de physique en 1903 [1]\n"
                        "- Elle fonde un laboratoire à Lyon en 1925\n- « La science éclaire le monde » — auteur inconnu\n",
                "completion_tokens": 80, "prompt_tokens": 400}  # fmt: skip


def _curie_env(level="hirondelle", widget=CURIE, plan=None, events=None):
    calls: list = []

    def t(name, args, ctx=None):
        calls.append(name)
        if name == "lookup_entity":
            step = SimpleNamespace(error=None, flags=[], info={"widget": widget} if widget else {"found": 0},
                                   decision="allow")  # fmt: skip
            return step, "fiche", ctx
        if name == "web_search" and widget is None:
            return SimpleNamespace(error=None, flags=[], info={"results": []}, decision="allow"), "", SimpleNamespace()
        return tool(name, args, ctx)

    p = plan or {**PLAN, "title": "Marie Curie", "slides": [{**s, "data": "none"} for s in PLAN["slides"]]}
    p["slides"][0] = {**p["slides"][0], "facts": ["Marie Curie fonde l'Institut du radium en 1925",
                                                  "Marie Curie naît à Varsovie"]}  # fmt: skip
    e = env(events=events, plan=p)
    e.llm = CurieLLM(p)
    e.words, e.level, e.tool = "Fais une présentation sur Marie Curie", level, t
    e.subject, e.research, e.research_source = "Marie Curie", "entity", "model"
    return e, calls


def test_a_fast_level_researches_the_subject_once_before_the_plan():
    events: list = []
    e, calls = _curie_env(events=events)
    res = pg.Pipeline(e).run()
    assert calls == ["lookup_entity"]  # Hirondelle: the subject sheet only, never a per-slide web search
    plan_prompt = next(c for c in e.llm.calls if "[Plan]" in c)
    assert "Faits établis sur « Marie Curie »" in plan_prompt and "physicienne et chimiste" in plan_prompt
    writes = [c for c in e.llm.calls if "[Plan]" not in c and "[Relecture]" not in c]
    assert writes and all(c.index("Faits établis") < c.index("[Canevas]") for c in writes)  # right after the ask
    src = {s["url"]: s for s in res.doc["sources"]}
    assert src["https://fr.wikipedia.org/wiki/Marie_Curie"]["licence"] == "CC BY-SA 4.0 · données CC0"
    sources_slide = next(b for b in res.doc["blocks"] if b["title"] == "Sources")
    assert sources_slide["parts"][0]["items"][0].endswith("· CC BY-SA 4.0 · données CC0")  # title — site · licence
    assert res.counts["research"]["status"] == "found"
    text = json.dumps([b for b in res.doc["blocks"] if b["title"] != "Sources"], ensure_ascii=False)
    assert "Varsovie en 1867" in text and "1925" not in text and "auteur inconnu" not in text
    # six lines on the sheet: four slides at most (progressive.evidence_cap), each one cleaned
    n = len(res.outline.items)
    assert res.counts["evidence_cap"] == n == 4
    assert res.counts["removed"] >= 2 * n and res.counts["removed_quote_author"] >= n


def test_a_planned_fact_no_source_carries_is_an_intention_never_a_fact():
    e, _ = _curie_env()
    res = pg.Pipeline(e).run()
    first = res.outline.items[0]
    assert first.facts == ["Marie Curie naît à Varsovie"]  # carried by the sheet
    assert first.ideas == ["Marie Curie fonde l'Institut du radium en 1925"]
    msg = next(c for c in e.llm.calls if "diapositive 1 sur" in c)
    assert "- Marie Curie naît à Varsovie" in msg and "pistes non vérifiées" in msg
    assert "1925" not in json.dumps(res.doc, ensure_ascii=False)  # an unsupported year never reaches the deck


def test_no_source_found_the_deck_says_so_and_the_checklist_shows_the_research():
    events: list = []
    e, calls = _curie_env(widget=None, events=events)
    e.level = "faucon"
    res = pg.Pipeline(e).run()
    assert calls[:2] == ["lookup_entity", "web_search"]
    first = res.doc["blocks"][0]["parts"][0]
    assert first["t"] == "callout" and first["tone"] == "warn" and "aucune source trouvée" in first["text"]
    plans = [ev for ev in events if ev["type"] == "plan"]
    assert plans and plans[0]["items"][0]["kind"] == "research"
    first_write = next(i for i, ev in enumerate(events) if ev["type"] == "canvas")
    first_research = next(i for i, ev in enumerate(events) if ev["type"] == "plan")
    assert first_research < first_write  # the research is shown before anything is written
    final = plans[-1]["items"]
    assert final[0]["status"] == "failed" and final[0]["note"] == "aucune source trouvée"
    assert dsl.validate(res.doc)["blocks"]


def test_own_material_makes_no_lookup_in_the_pipeline():
    from birds.harness import grounding

    c = grounding.decide("Fais une présentation sur notre bilan 2016")
    e, calls = _curie_env()
    e.subject, e.research = c.subject, c.research
    pg.Pipeline(e).run()
    assert calls == []


def test_without_research_the_plans_facts_stay_facts():
    e, calls = _curie_env()
    e.subject, e.research = "", "none"  # the user's own deck: nothing researched, the plan is not demoted
    res = pg.Pipeline(e).run()
    assert calls == [] and res.outline.items[0].ideas == []
    assert "Marie Curie fonde l'Institut du radium en 1925" in res.outline.items[0].facts


def test_no_source_found_still_removes_invented_dates_and_authors():
    e, _calls = _curie_env(widget=None)
    e.said = "Ma classe est allée au musée en 2019."
    res = pg.Pipeline(e).run()
    text = json.dumps([b for b in res.doc["blocks"] if b["title"] != "Sources"], ensure_ascii=False)
    assert "1925" not in text and "auteur inconnu" not in text and "Rédigé sans recherche" in text


def test_the_canvas_asks_the_router_with_the_conversation():
    from birds.harness import router as R
    from birds.web import canvas_web

    seen: list = []
    d = R.Decision([R.Call("office", {"kind": "slides", "subject": "Simone Veil", "research": "entity"})],
                   source="model")  # fmt: skip

    def plan_turn(agent, words, history, **kw):
        seen.append(history)
        return R.Plan(d)

    hist = [{"role": "user", "content": "parle-moi de Simone Veil"}, {"role": "assistant", "content": "…"}]
    old = R.plan_turn
    R.plan_turn = plan_turn
    try:
        c = canvas_web._research_choice(SimpleNamespace(), "fais-en une présentation", "fr", "server", 200.0, hist)
    finally:
        R.plan_turn = old
    assert seen == [hist] and c.subject == "Simone Veil"


# ---------------------------------------------------------------- the review: Bird re-reads the whole (06/12/2026)


class Reviewing(LLM):
    """Flags slide 2 once at the review; the rewrite of a flagged slide is longer and says so."""

    def __init__(self, verdict, cut_first=False, thin=False):
        super().__init__()
        self.verdict, self.cut_first, self.thin, self.cut_done = verdict, cut_first, thin, False

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        if "[Relecture]" in prompt:
            with self.lock:
                self.calls.append(prompt)
            return {"text": json.dumps(self.verdict), "completion_tokens": 40, "prompt_tokens": 900}
        if "Défaut à corriger" in prompt:
            with self.lock:
                self.calls.append(prompt)
            body = "# Réécrit\n- Un seul point\n" if self.thin else (
                "# Réécrit\n- La partie reprise développe son sujet avec des passerelles neuves\n"
                "- Elle ajoute les kiosques et les fontaines du centre\n- Elle détaille les vergers et les étangs\n"
                "- Elle conclut sur les collines et les prairies voisines\n")
            return {"text": body, "completion_tokens": 120, "prompt_tokens": 500}
        out = super().generate(prompt, max_tokens, stop, deadline, extra)
        if self.cut_first and "[Plan]" not in prompt and not self.cut_done:
            self.cut_done = True
            return {**out, "text": out["text"][:40], "finish_reason": "length"}
        return out


def _run(llm):
    e = env()
    e.llm = llm
    return pg.Pipeline(e).run(), e


def test_the_review_sends_a_flagged_slide_back_once_with_what_is_wrong():
    res, e = _run(Reviewing({"verdict": "revise", "parts": [{"n": 2, "problem": "La partie est trop mince."},
                                                           {"n": 99, "problem": "hors document"},
                                                           {"n": 3, "problem": "x"}]}))
    redo = [c for c in e.llm.calls if "Défaut à corriger" in c]
    assert len(redo) == 1 and "La partie est trop mince." in redo[0]  # the valid part only, told why
    assert res.counts["reviewed"] == 1 and res.counts["review_rewritten"] == 1
    assert any("passerelles neuves" in json.dumps(b, ensure_ascii=False) for b in res.doc["blocks"])
    assert any(r.startswith("review: slide 2 rewritten") for r in res.repairs)
    review = next(c for c in e.llm.calls if "[Relecture]" in c)
    assert "--- Diapositive 1 ---" in review and "mobilité douce à Lyon" in review


def test_a_review_that_says_ok_or_nothing_readable_changes_nothing():
    for verdict in ({"verdict": "ok", "parts": []}, "pas du json"):
        res, e = _run(Reviewing(verdict))
        assert not [c for c in e.llm.calls if "Défaut à corriger" in c] and "review_rewritten" not in res.counts
    assert pg.review_parse({"verdict": "revise", "parts": [{"n": True, "problem": "un vrai problème"}]}, 5) == []
    assert pg.review_schema(6)["properties"]["parts"]["maxItems"] == pg.REVIEW_MAX


def test_a_thinner_rewrite_is_never_kept():
    res, _ = _run(Reviewing({"verdict": "revise", "parts": [{"n": 2, "problem": "La partie est trop mince."}]},
                            thin=True))
    assert "review_rewritten" not in res.counts and any("not kept" in r for r in res.repairs)
    assert not any("Un seul point" in json.dumps(b, ensure_ascii=False) for b in res.doc["blocks"])


def test_a_slide_cut_by_the_length_limit_is_written_again_with_more_room():
    res, e = _run(Reviewing({"verdict": "ok", "parts": []}, cut_first=True))
    assert res.counts["rewritten"] == 1 and any("cut by the length limit: written again" in r for r in res.repairs)
    assert all(b.get("parts") for b in res.doc["blocks"])


def test_a_cut_slide_survives_a_failed_second_write():
    import re

    class CutThenFail(LLM):
        def __init__(self):
            super().__init__()
            self.state = {}

        def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
            if "[Relecture]" in prompt:
                return {"text": '{"verdict":"ok","parts":[]}'}
            out = super().generate(prompt, max_tokens, stop, deadline, extra)
            if "[Plan]" in prompt or not re.search(r"(?:diapositive|section) 6 sur", prompt):
                return out
            k = self.state.get("d", 0)
            self.state["d"] = k + 1
            if k == 0:
                return {**out, "finish_reason": "length"}  # most of the slide is there, the last point cut
            raise TimeoutError("endpoint slow on the retry")

    res, _ = _run(CutThenFail())
    assert any("au quotidien" in json.dumps(p, ensure_ascii=False) for p in res.doc["blocks"][5]["parts"])
    assert any("second write failed" in r for r in res.repairs)


def test_a_reviewed_chart_slide_keeps_its_chart():
    res, _ = _run(Reviewing({"verdict": "revise", "parts": [{"n": 3, "problem": "La partie est trop mince pour la demande."}]}))
    assert [b["title"] for b in res.doc["blocks"] for p in b["parts"] if p["t"] == "chart"]
