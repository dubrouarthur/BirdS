"""A document about a real subject, made by the agent (owner's production report 11/12/2026, « oulah n'importe
quoi »: « crée un document sur la ville de Saint-Cloud et mets-y des graphiques de l'évolution de la population »
gave 93 words, a « Sommaire » of « 2 », the Sources on one line, the Insee chart left in the chat on 29 000 → 30 200).

Measured before / after: docs/measures/doc-turn-quality-2026-12-11.md. Covered here, without the model:
- the data: Insee's whole census series (1968 on), the agent's text carrying every value, a stock drawn from zero;
- the material: a Wikipedia article digested by sections (article.py), asked by the agent (lookup_entity article);
- the agent's fields (docturn.py): a section's ``chart``, ``next_steps``, the deliverable asked and not made;
- the document completed from the tools (canvas/fromtools.py): the chart in its section, the Sources as a list of
  the turn's real sources, figures no tool gave dropped, the chips; and the whole path through canvas_web._adopt;
- the page: no table of contents under 5 sections / 900 words (same cases as canvas-doc.js), lists kept as lists,
  honest axes in the shared layout (chartsense.look) and the Word / PDF image (office_media.chart_png).
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.canvas import convert, docx_out, dsl, fromtools
from birds.harness import Config, Context, chartsense, docturn
from birds.harness.tools.opendata import article, sources, stats

FIX = Path(__file__).resolve().parent / "fixtures"
MELODI = json.loads((FIX / "melodi_saint_cloud_92064.json").read_text())


def _ctx(lang="fr", agent_first=True):
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.agent_first = agent_first
    return ctx


@pytest.fixture
def saint_cloud(monkeypatch):
    """Insee Melodi DS_POPULATIONS_HISTORIQUES for COM-92064 as recorded on 11/12/2026."""
    monkeypatch.setattr(stats, "best_commune", lambda ctx, t: {"code": "92064", "name": "Saint-Cloud"})
    monkeypatch.setattr(sources.http, "get", lambda ctx, url, *a, **k: MELODI)


# ------------------------------------------------------------------ the data


def test_a_communes_population_is_the_whole_census_series_from_1968(saint_cloud):
    ctx = _ctx()
    text = stats.get_statistics({"indicator": "population", "places": "Saint-Cloud"}, ctx).replace("\u202f", " ")
    spec = ctx.charts[0]
    years = [r[0] for r in spec["rows"]]
    assert years[:5] == ["1968", "1975", "1982", "1990", "1999"] and years[5] == "2006" and years[-1] == "2023"
    assert dict((r[0], r[1]) for r in spec["rows"])["1968"] == 28158  # PSDC before 2006, PMUN after
    assert spec["zero"] is True  # a stock: drawn from zero (chart.js lineAxis, chartsense.look)
    assert "sans doubles comptes" in spec["data_source"]["subtitle"]
    # the agent reads every value, the minimum and the maximum, and where the chart goes in a document
    assert "1968 : 28 158" in text and "2023 : 29 855" in text
    assert "maximum 30 193 hab. en 2016" in text and "minimum 28 139 hab. en 1975" in text
    assert '"chart": "c1"' in text and "Ne redessine pas le graphique" in text and "[1]" in text


def test_the_4b_keeps_its_trained_text(saint_cloud):
    ctx = _ctx(agent_first=False)
    text = stats.get_statistics({"indicator": "population", "places": "Saint-Cloud"}, ctx)
    assert text.startswith("Graphique affiché") and "Valeurs de la série" not in text


# ------------------------------------------------------------------ the material


ART = """Saint-Cloud est une commune française.

== Géographie ==
Saint-Cloud est située à l'ouest de Paris, sur la rive gauche de la Seine. Elle est desservie par le tramway T2.

=== Communes limitrophes ===
Boulogne-Billancourt, Garches, Sèvres.

== Histoire ==
Le domaine de Saint-Cloud fut une résidence royale puis impériale. Le château brûla en 1870.

== Culture locale et patrimoine ==
Le domaine national de Saint-Cloud est un parc de 460 hectares dessiné par André Le Nôtre.

== Notes et références ==
1. une note

== Liens externes ==
Site officiel
"""


def test_the_article_digest_keeps_the_sections_and_drops_the_boilerplate():
    heads = [s["title"] for s in article.tree(ART) if s["title"]]  # the lead first, untitled
    assert heads[:3] == ["Géographie", "Histoire", "Culture locale et patrimoine"]
    assert not any("Notes" in h or "Liens" in h for h in heads)
    text = article.digest(ART, budget=4000)
    assert "Le Nôtre" in text and "tramway T2" in text and "Communes limitrophes" in text
    assert "Site officiel" not in text
    assert len(article.digest(ART * 40, budget=3000)) <= 3300


# ------------------------------------------------------------------ the agent's fields


MAKE_DOC = {"type": "function", "function": {"name": "make_document", "description": "A Word document.",
            "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "sections": {
                "type": "array", "items": {"type": "object", "properties": {"heading": {"type": "string"},
                                                                            "content": {"type": "string"}}}}}}}}  # fmt: skip


def test_the_agent_sees_chart_and_next_steps_the_trained_schema_does_not():
    ctx = _ctx()
    t = docturn.adapt_tool(MAKE_DOC, ctx)
    props = t["function"]["parameters"]["properties"]
    assert props["sections"]["items"]["properties"]["chart"]["pattern"] == "^c[0-9]{1,2}$"
    assert props["next_steps"]["maxItems"] == 3
    assert "chart" not in MAKE_DOC["function"]["parameters"]["properties"]["sections"]["items"]["properties"]
    args = docturn.take("make_document", {"title": "T", "sections": [], "next_steps": [
        "Ajoute une section sur les transports", "https://x.y", "Ajoute une section sur les transports", "ok"]}, ctx)
    assert "next_steps" not in args
    assert ctx.doc_next == [{"label": "Ajoute une section sur les transports",
                             "prompt": "Ajoute une section sur les transports"}]  # fmt: skip
    got = docturn.take("lookup_entity", {"name": "Saint-Cloud", "article": True}, ctx)
    assert got == {"name": "Saint-Cloud"} and ctx.entity_article is True


@pytest.mark.parametrize("request_, want", [
    ("crée un document sur la ville de Saint-Cloud et mets-y des graphiques", True),
    ("peux-tu me faire un rapport sur Chamonix ?", True),
    ("qu'est-ce qu'un document de cadrage ?", False),
    ("météo à Lyon", False),
])  # fmt: skip
def test_a_document_asked_and_not_made_is_sent_back_once(request_, want):
    assert docturn.missing(request_, [], False, "fr") is want
    made = [SimpleNamespace(tool="make_document", error=None)]
    assert docturn.missing(request_, made, False, "fr") is False
    assert docturn.missing(request_, [], True, "fr") is False  # an attached file: its change is the likelier ask
    assert "make_document" in docturn.missing_note("fr") and "make_document" in docturn.missing_note("en")


# the fixed set of the send-back (review 12/12/2026): before the guard, 6 of the 15 requests that ask for no document
# were sent back (« donne-moi les documents nécessaires pour une carte grise » would come back as a document); after,
# 0 of 15, and the 14 that ask for one are still found
MISSING_CASES = [
    ("fr", "crée un document sur la ville de Saint-Cloud et mets-y des graphiques de l'évolution de la population", True),
    ("fr", "Fais un document sur Lyon avec des graphiques sur sa population", True),
    ("fr", "Un document sur l'évolution du chômage en France avec un graphique", True),
    ("fr", "Crée un rapport sur la Bretagne avec des chiffres clés", True),
    ("fr", "peux-tu me faire un rapport sur Lyon ?", True),
    ("fr", "un compte rendu de la réunion d'hier stp", True),
    ("fr", "rédige un document Word sur la Bretagne", True),
    ("fr", "Je voudrais un document sur l'histoire de Rome", True),
    ("fr", "J'ai besoin d'un rapport sur la Bretagne", True),
    ("fr", "Fais-moi une note de synthèse sur la réforme des retraites", True),
    ("en", "write a report on renewable energy in Europe", True),
    ("en", "Create a document about Paris with charts of its population", True),
    ("en", "make me a report on unemployment in Spain", True),
    ("en", "Can you write me a report on the history of Rome?", True),
    ("fr", "Je dois écrire un document sur la cybersécurité, tu as des conseils ?", False),
    ("fr", "J'écris un rapport sur la Bretagne : quelles sources me conseilles-tu ?", False),
    ("fr", "donne-moi les documents nécessaires pour une carte grise", False),
    ("fr", "Quels documents faut-il pour renouveler un passeport ?", False),
    ("fr", "liste les documents à fournir pour un dossier de location", False),
    ("fr", "Quels sont les documents obligatoires pour vendre une voiture ?", False),
    ("fr", "donne-moi les documents requis pour une demande de naturalisation", False),
    ("fr", "Comment rédiger un bon document de cadrage ?", False),
    ("fr", "traduis ce document en anglais", False),
    ("fr", "résume le document que je t'ai envoyé hier", False),
    ("fr", "quelle est la population de Saint-Cloud ?", False),
    ("en", "what documents do I need for a visa?", False),
    ("en", "give me the documents required for a French visa", False),
    ("en", "I have to write a report on climate change, any tips?", False),
    ("en", "list the documents needed to rent a flat in Paris", False),
]


def test_the_send_back_set_no_false_trigger_and_every_document_found():
    got = [(text, docturn.missing(text, [], False, lang), want) for lang, text, want in MISSING_CASES]
    assert [t for t, g, w in got if g and not w] == []  # false triggers: 6 before the guard
    assert [t for t, g, w in got if w and not g] == []  # documents asked and missed: 0 before and after
    # on such a turn the entry's article is not fetched by default either (asks_document reads the same)
    ctx = SimpleNamespace(request="donne-moi les documents nécessaires pour une carte grise", lang="fr")
    assert docturn.take("lookup_entity", {"name": "Carte grise"}, ctx) == {"name": "Carte grise"}
    assert not getattr(ctx, "entity_article", False)


# ------------------------------------------------------------------ the document completed from the tools


def _turn(saint_cloud_ctx, sections: list[dict], next_steps=None):
    ctx = saint_cloud_ctx
    args = {"title": "Saint-Cloud", "sections": sections}
    wp = "https://fr.wikipedia.org/wiki/Saint-Cloud"
    entity = ("Fiche « Saint-Cloud » — commune française. Le domaine national de Saint-Cloud est un parc de "
              "460 hectares. Source à citer : [2].")  # fmt: skip
    steps = [SimpleNamespace(tool="get_statistics", error=None, arguments={}, info={}),
             SimpleNamespace(tool="lookup_entity", error=None, arguments={}, info={
                 "widget": {"url": wp, "title": "Saint-Cloud", "license": {"label": "CC BY-SA 4.0"}}}),
             SimpleNamespace(tool="make_document", error=None, arguments=args,
                             info={"next": next_steps} if next_steps else {})]  # fmt: skip
    return SimpleNamespace(steps=steps, charts=list(ctx.charts), sources=[*ctx.sources, wp], source_titles={},
                           messages=[{"role": "tool", "content": ctx._stat_text}, {"role": "tool", "content": entity}],
                           answer="", files=[], chips=[], canvas=None)  # fmt: skip


@pytest.fixture
def stat_ctx(saint_cloud):
    ctx = _ctx()
    ctx._stat_text = stats.get_statistics({"indicator": "population", "places": "Saint-Cloud"}, ctx)
    return ctx


SECTIONS = [
    {"heading": "Présentation", "content": "Saint-Cloud est une commune des Hauts-de-Seine [2]."},
    {"heading": "Population", "chart": "c1", "content": (
        "La population passe de 28 158 habitants en 1968 à 29 855 en 2023 [1]. Elle culmine à 30 193 en 2016 [1].\n\n"
        "La ville accueille 45 000 visiteurs par an.")},
    {"heading": "Patrimoine", "content": "Le domaine national est un parc de 460 hectares [2]."},
    {"heading": "Sources", "content": "Insee, Wikipédia, mes souvenirs."},
]


def test_the_chart_goes_into_the_section_the_model_named_with_its_source(stat_ctx):
    run = _turn(stat_ctx, SECTIONS, next_steps=[{"label": "Ajoute les transports", "prompt": "Ajoute une section "
                                                 "sur les transports"}])  # fmt: skip
    doc = convert.from_tool("make_document", run.steps[-1].arguments, "fr")
    repairs: list[str] = []
    got = fromtools.complete(doc, run, "fr", repairs, "crée un document sur Saint-Cloud")
    pop = next(b for b in doc["blocks"] if b["title"] == "Population")
    chart = next(p for p in pop["parts"] if p["t"] == "chart")
    assert pop["parts"][0]["t"] == "text" and pop["parts"][1] is chart  # after the first paragraph
    assert chart["origin"] == "statistics" and chart["src"]["label"] == "Insee"
    assert chart["look"]["ymin"] == 0 and chart["look"]["zero"] is True and not chart["look"]["break"]
    assert [r[0] for r in chart["rows"]][0] == "1968" and chart["alt"]
    assert got["charts"] == ["c1"] and got["next"][0]["prompt"] == "Ajoute une section sur les transports"
    # a figure no tool gave is dropped, the tools' figures stay
    text = " ".join(p.get("text", "") for p in pop["parts"])
    assert "45 000" not in text and "28 158" in text and "30 193" in text
    # the model's « Sources » prose rebuilt as a list of the turn's real sources; « [n] » became footnotes
    src = next(b for b in doc["blocks"] if b["title"] == "Sources")
    assert src["parts"][0]["t"] == "list" and len(src["parts"][0]["items"]) == 2
    assert "mes souvenirs" not in json.dumps(src, ensure_ascii=False)
    assert any("Wikipédia" in x and "CC BY-SA" in x for x in src["parts"][0]["items"])
    assert any("Insee" in x for x in src["parts"][0]["items"])
    assert "[^" in pop["parts"][0]["text"] and doc.get("footnotes")
    assert dsl._part_ok(chart)["look"]["zero"] is True  # the layout survives validation


def test_a_chart_the_model_did_not_place_goes_where_its_subject_is(stat_ctx):
    secs = [{**s} for s in SECTIONS]
    secs[1].pop("chart")
    run = _turn(stat_ctx, secs)
    doc = convert.from_tool("make_document", run.steps[-1].arguments, "fr")
    repairs: list[str] = []
    fromtools.complete(doc, run, "fr", repairs)
    pop = next(b for b in doc["blocks"] if b["title"] == "Population")
    assert any(p["t"] == "chart" for p in pop["parts"]) and any("not named by the model" in r for r in repairs)
    # no section about it: a « En chiffres » section of its own, before the Sources
    secs2 = [s for s in secs if s["heading"] != "Population"]
    run2 = _turn(stat_ctx, secs2)
    doc2 = convert.from_tool("make_document", run2.steps[-1].arguments, "fr")
    fromtools.complete(doc2, run2, "fr", [])
    titles = [b["title"] for b in doc2["blocks"]]
    assert titles.index("En chiffres") == titles.index("Sources") - 1


def test_the_whole_path_through_the_canvas_adoption(stat_ctx):
    from birds.web import canvas_web

    run = _turn(stat_ctx, SECTIONS, next_steps=[{"label": "Ajoute les transports", "prompt": "Ajoute une section "
                                                 "sur les transports"}])  # fmt: skip
    canvas_web._adopt(run, None, "fr", "crée un document sur Saint-Cloud et mets-y des graphiques")
    doc = run.canvas["doc"]
    assert any(p["t"] == "chart" for b in doc["blocks"] for p in b["parts"])
    assert run.canvas["next"][0]["prompt"] == "Ajoute une section sur les transports"
    ref = canvas_web.ref(run)
    assert ref["next"][0]["prompt"] == "Ajoute une section sur les transports" and len(ref["next"]) <= 3
    # the citations survived finish_doc (numbered footnotes of real sources, never dropped as dead)
    assert doc.get("footnotes") and "[^" in json.dumps(doc["blocks"], ensure_ascii=False)
    # a short document: no table of contents in the .docx nor in the canvas (same rule)
    assert not docx_out.look(doc)["toc"]


# ------------------------------------------------------------------ the page


def test_table_of_contents_cases_shared_with_the_canvas():
    for c in json.loads((FIX / "doc_toc_cases.json").read_text()):
        assert docx_out.words(c["doc"]) == c["words"], c["name"]
        assert docx_out.look(c["doc"])["toc"] is c["toc"], c["name"]


def test_lists_written_without_marks_stay_lists():
    parts = dsl._content_parts(["[1] Wikipédia — Saint-Cloud", "[2] Insee — Populations historiques"], [])
    assert parts == [{"t": "list", "ordered": False,
                      "items": ["[1] Wikipédia — Saint-Cloud", "[2] Insee — Populations historiques"]}]  # fmt: skip
    one = dsl._content_parts(["Sources : 1. Wikipédia, Saint-Cloud. 2. Insee, recensements. 3. Wikidata."], [])
    assert one[0] == {"t": "text", "text": "Sources :"}
    assert one[1]["t"] == "list" and one[1]["ordered"] and len(one[1]["items"]) == 3
    # prose citations are never a list
    prose = dsl._content_parts(["La commune [1] est située à l'ouest [2] de Paris [3] sur la Seine."], [])
    assert [p["t"] for p in prose] == ["text"]


def test_honest_axes_in_the_shared_layout_and_the_word_image():
    rows = [["1968", 28158], ["1975", 28139], ["1999", 28157], ["2006", 29385], ["2016", 30193], ["2023", 29855]]
    part = {"t": "chart", "type": "line", "columns": ["Année", "Saint-Cloud"], "rows": rows}
    cut = chartsense.look(part)
    assert cut["ymin"] > 0 and cut["break"] is True  # unmarked: its range, with the break said
    zero = chartsense.look({**part, "look": {"zero": True}})
    assert zero["ymin"] == 0 and zero["break"] is False and zero["zero"] is True
    from birds.harness import office_media

    assert office_media._uneven_years([r[0] for r in rows]) == [1968, 1975, 1999, 2006, 2016, 2023]
    assert office_media._uneven_years(["2019", "2020", "2021"]) is None
    for lk in (cut, zero):
        png = office_media.chart_png({**part, "look": lk, "unit": "hab."}, ["1E5BD8"])
        assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_the_agent_gathering_a_document_has_room_for_an_entry_its_article_and_a_series(monkeypatch):
    """Live bench 11/12/2026 (after2): lookup_entity took the 6 open-data requests of the answer, get_statistics was
    refused and the document lost its chart. The agent loop has 12; the 4B keeps 6."""
    from birds.harness import guard
    from birds.harness.tools.opendata import http as odhttp

    monkeypatch.setattr(guard, "fetch_bytes", lambda *a, **k: (200, "application/json", b"{}", {}))
    monkeypatch.setattr(odhttp.geo.POLICY, "get", lambda *a, **k: None)
    monkeypatch.setattr(odhttp.geo.POLICY, "put", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(odhttp.geo.POLICY, "wait_turn", lambda *a, **k: None)
    for agent_first, room in ((True, odhttp.MAX_CALLS_AGENT), (False, odhttp.MAX_CALLS)):
        ctx = _ctx(agent_first=agent_first)
        for i in range(room):
            odhttp.get(ctx, f"https://fr.wikipedia.org/w/api.php?n={i}", store=False)
        with pytest.raises(odhttp.ToolError, match="lookup limit"):
            odhttp.get(ctx, "https://fr.wikipedia.org/w/api.php?n=last", store=False)
    assert odhttp.MAX_CALLS_AGENT >= 8 > odhttp.MAX_CALLS


def test_on_a_document_turn_the_entry_brings_its_article_unless_the_model_says_no():
    ctx = _ctx()
    ctx.request = "crée un document sur la ville de Saint-Cloud et mets-y des graphiques"
    assert docturn.take("lookup_entity", {"name": "Saint-Cloud"}, ctx) == {"name": "Saint-Cloud"}
    assert ctx.entity_article is True
    ctx.entity_article = False
    docturn.take("lookup_entity", {"name": "Saint-Cloud", "article": False}, ctx)
    assert ctx.entity_article is False  # the model's explicit choice stands
    chat = _ctx()
    chat.request = "qui est le maire de Saint-Cloud ?"
    docturn.take("lookup_entity", {"name": "Saint-Cloud"}, chat)
    assert not getattr(chat, "entity_article", False)


# ------------------------------------------------------------------ no regression on other documents (review 12/12/2026)


def _plain_turn(args, msgs, steps=(), sources=(), charts=()):
    make = SimpleNamespace(tool="make_document", error=None, arguments=args, info={})
    return SimpleNamespace(steps=[*steps, make], charts=list(charts), sources=list(sources), source_titles={},
                           messages=msgs, answer="", files=[], chips=[], canvas=None)  # fmt: skip


def test_a_document_written_without_research_keeps_its_figures():
    """make_document's own result is a tool message too: a recipe written from the request lost « 250 g de farine »
    and its whole « Préparation ». Nothing looked up, nothing checked (as before fromtools)."""
    args = {"title": "Crêpes", "sections": [
        {"heading": "Ingrédients", "content": "- 250 g de farine\n- 4 œufs\n- 50 cl de lait\n- 30 g de beurre"},
        {"heading": "Préparation", "content": "Laissez reposer la pâte 60 minutes. Faites cuire à 180 °C."}]}
    msgs = [{"role": "user", "content": "Crée une fiche recette de crêpes"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
            {"role": "tool", "content": "File created: crepes.docx (2 sections)."}]  # fmt: skip
    run = _plain_turn(args, msgs)
    doc = convert.from_tool("make_document", args, "fr")
    repairs: list[str] = []
    fromtools.complete(doc, run, "fr", repairs, "Crée une fiche recette de crêpes")
    text = json.dumps(doc["blocks"], ensure_ascii=False)
    assert "250 g de farine" in text and "180 °C" in text and not any("removed" in r for r in repairs)


def test_earlier_answers_and_the_open_document_keep_their_figures():
    """« Ajoute la superficie » looked up this turn: the population an earlier answer gave (its tool result is not in
    the history) and the open document's figures stay; a figure of nowhere still goes."""
    wp = "https://fr.wikipedia.org/wiki/Lyon"
    args = {"title": "Lyon", "sections": [
        {"heading": "Population", "content": "Lyon compte 522 250 habitants [1]. Le budget atteint 1 234 millions."},
        {"heading": "Territoire", "content": "La commune s'étend sur 47,87 km² [1]. Elle compte 9 arrondissements."},
        {"heading": "Métropole", "content": "La métropole réunit 59 communes."}]}
    msgs = [{"role": "system", "content": "x"},
            {"role": "user", "content": "Quelle est la population de Lyon ?"},
            {"role": "assistant", "content": "Lyon compte 522 250 habitants (Insee) [1]."},
            {"role": "user", "content": "ajoute la superficie au document"},
            {"role": "assistant", "content": "Lyon a 1 234 millions de budget", "tool_calls": [{"id": "1"}]},
            {"role": "tool", "content": "Fiche « Lyon ». Superficie : 47,87 km². Source à citer : [1]."},
            {"role": "tool", "content": "File created"}]  # fmt: skip
    steps = [SimpleNamespace(tool="lookup_entity", error=None, arguments={}, info={})]
    run = _plain_turn(args, msgs, steps, sources=[wp])
    doc = convert.from_tool("make_document", args, "fr")
    open_doc = {"aid": "a1", "version": 1, "doc": {"kind": "doc", "blocks": [
        {"id": "b1", "title": "Métropole", "parts": [{"t": "text", "text": "La métropole réunit 59 communes."}]}]}}
    fromtools.complete(doc, run, "fr", [], "ajoute la superficie au document", open_doc)
    text = json.dumps(doc["blocks"], ensure_ascii=False)
    assert "522 250" in text and "47,87" in text and "59 communes" in text
    assert "1 234" not in text  # a draft of this turn is no evidence


def test_a_letter_gets_no_sources_section_nor_chart(stat_ctx):
    from birds.web import canvas_web

    args = {"title": "Demande de rendez-vous", "sections": [
        {"heading": "Objet", "content": "Madame, Monsieur, je souhaite rencontrer le service de l'urbanisme."},
        {"heading": "Formule", "content": "Je vous prie d'agréer mes salutations distinguées."}]}
    run = _turn(stat_ctx, args["sections"])
    run.steps[-1].arguments = {**args}
    canvas_web._adopt(run, None, "fr", "écris une lettre à la mairie de Saint-Cloud pour un rendez-vous")
    doc = run.canvas["doc"]
    assert doc["template"] == "lettre" and [b["title"] for b in doc["blocks"]] == ["Objet", "Formule"]
    assert not any(p["t"] == "chart" for b in doc["blocks"] for p in b["parts"])


def test_the_article_is_never_cut_after_an_initial_or_an_abbreviation():
    """Live 12/12/2026 (review, real article): « la mairie … a été conçue par l'architecte J. » ended a section."""
    text = ("La mairie, commencée en février 1870, est conçue par l'architecte J. Robert et achevée plus tard. "
            "Le site est occupé dès 52 av. J.-C. par des Gaulois qui y bâtissent un habitat sur la colline.")
    out = article.cut(text, 120)
    assert out.endswith("achevée plus tard.") and "J. Robert" in out
    assert article.cut(text, 160).endswith("achevée plus tard.")  # never « … 52 av. » nor « … av. J.-C. »
    assert article.cut("Une phrase courte. Puis une autre bien plus longue qui dépasse.", 30) == "Une phrase courte."


def test_an_article_asked_and_not_read_is_said_never_asked_again(monkeypatch):
    """Live 12/12/2026 (review, Wikipedia 429): the article was asked by default and refused, and the entry still told
    the agent to « call lookup_entity with article: true » — the same refused request again."""
    from birds.harness.guard import ToolError
    from birds.harness.tools.opendata import entity

    def busy(*a, **k):
        raise ToolError("Wikipedia is busy (429)")

    monkeypatch.setattr(article, "fetch", busy)
    w = {"title": "Saint-Cloud", "description": "commune française", "url": "https://fr.wikipedia.org/wiki/Saint-Cloud"}
    ctx = _ctx()
    ctx.entity_article = True
    text = entity._agent_text(ctx, w, "Saint-Cloud est une commune.", "", "", "fr", 1)
    assert "n'a pas pu être lu" in text and "article: true" not in text and ctx.step_info["article"] == 0
    plain = entity._agent_text(_ctx(), w, "Saint-Cloud est une commune.", "", "", "en", 1)
    assert "call lookup_entity with article: true" in plain  # not asked: the agent may still ask for it


def test_a_chart_not_placed_goes_to_what_it_measures_before_its_place(stat_ctx):
    """« Histoire de Saint-Cloud » came first and took the population chart: what it measures decides first."""
    secs = [{"heading": "Histoire de Saint-Cloud", "content": "Le domaine national est un parc de 460 hectares [2]."},
            {"heading": "Population", "content": "La population passe de 28 158 habitants en 1968 à 29 855 en 2023 [1]."}]
    run = _turn(stat_ctx, secs)
    doc = convert.from_tool("make_document", run.steps[-1].arguments, "fr")
    fromtools.complete(doc, run, "fr", [])
    where = [b["title"] for b in doc["blocks"] if any(p["t"] == "chart" for p in b["parts"])]
    assert where == ["Population"]
    # no section about the population: its place's section takes it, never the « Sources »
    run2 = _turn(stat_ctx, [secs[0], {"heading": "Sources", "content": "Insee [1]"}])
    doc2 = convert.from_tool("make_document", run2.steps[-1].arguments, "fr")
    fromtools.complete(doc2, run2, "fr", [])
    assert [b["title"] for b in doc2["blocks"] if any(p["t"] == "chart" for p in b["parts"])] == [
        "Histoire de Saint-Cloud"]
