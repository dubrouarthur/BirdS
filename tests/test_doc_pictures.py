"""Real pictures in documents (birds/canvas/pictures.py): a document made by the trained tool, or written in the
canvas without a photo, gets a header picture and up to three figures where the subject shows — chosen by the
model (validated), searched and credited by the harness; nothing where nothing shows, nothing left empty."""

from __future__ import annotations

import io
import json
import zipfile
from types import SimpleNamespace

from birds.canvas import convert, dsl, images, pictures, turn
from birds.harness import office_media as om

ARGS = {
    "title": "Les vélos cargo à Paris",
    "sections": [
        {"heading": "Introduction", "content": "Le vélo cargo remplace la voiture pour les trajets courts."},
        {"heading": "Les pistes cyclables", "content": "Paris compte plus de mille kilomètres d'aménagements."},
        {"heading": "Les chiffres clés", "content": "La part modale progresse."},
        {"heading": "La livraison du dernier kilomètre", "content": "Les artisans livrent à vélo."},
        {"heading": "Conclusion", "content": "À suivre."},
    ],
}


def _doc(args=ARGS, words="fais un document sur les vélos cargo à Paris", lang="fr"):
    doc = convert.from_tool("make_document", args, lang)
    turn.finish_doc(doc, "doc", words, lang, [])
    return doc


def _jpeg(colour=(200, 60, 40), size=(640, 360)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "JPEG")
    return buf.getvalue()


def _find(q, exclude, mid):
    return om.Media(id=mid, kind="web", data=_jpeg(), fmt="jpeg", w=640, h=360, alt=q, title=f"File:{q}.jpg",
                    credit="Photo : Jane Doe — CC BY 4.0 — Wikimedia Commons", licence="CC BY 4.0",
                    source=f"https://commons.wikimedia.org/wiki/File:{q.replace(' ', '_')}.jpg")  # fmt: skip


def _images(doc):
    return [p for b in doc["blocks"] for p in b["parts"] if p["t"] == "image"]


# ------------------------------------------------------------------ the plan


def test_titles_stand_in_a_header_and_the_sections_that_show_something():
    doc = _doc()
    assert pictures.wanted(doc)
    picked = pictures.by_rule(doc)
    assert picked["header"] == "vélos cargo à Paris"
    # never « Introduction », « Les chiffres clés », « Conclusion »
    assert [s["n"] for s in picked["sections"]] == [2, 4]
    assert picked["sections"][0] == {"n": 2, "query": "vélos cargo pistes cyclables", "caption": "Les pistes cyclables"}
    assert pictures.plan(doc, "fr") == 3
    assert doc["cover"]["query"] == "vélos cargo à Paris"
    assert [p["query"] for p in _images(doc)] == ["vélos cargo pistes cyclables", "vélos cargo livraison du dernier kilomètre"]


def test_a_letter_minutes_or_an_illustrated_document_get_nothing():
    letter = _doc({"title": "Lettre de résiliation", "sections": [{"heading": "Objet", "content": "Résiliation."},
                                                                  {"heading": "Demande", "content": "Merci."}]},
                  "écris une lettre de résiliation")  # fmt: skip
    assert letter["template"] == "lettre" and not pictures.wanted(letter) and pictures.plan(letter) == 0
    minutes = _doc(words="rédige le compte rendu de la réunion vélos cargo")
    assert minutes["template"] == "compte-rendu" and pictures.plan(minutes) == 0
    doc = _doc()
    for b in doc["blocks"][:2]:
        b["parts"].append({"t": "image", "query": "x", "alt": "x", "caption": ""})
    assert not pictures.wanted(doc) and pictures.plan(doc) == 0
    deck = {"kind": "deck", "blocks": [{"title": "a", "parts": []}, {"title": "b", "parts": []}]}
    assert pictures.plan(deck) == 0


def test_the_models_plan_is_validated():
    n = len(ARGS["sections"])
    got = pictures.check(
        {
            "header": "cargo bike Paris street",
            "sections": [
                {"n": 2, "query": "[bike lane Paris 1]", "caption": "Une **piste** cyclable à Paris"},
                {"n": 3, "query": "chart of modal share statistics", "caption": "Les chiffres"},  # never a chart
                {"n": 2, "query": "another one", "caption": "twice the same section"},
                {"n": 9, "query": "out of range", "caption": ""},
                {"n": "x", "query": "not a number", "caption": ""},
                {"n": 4, "query": "delivery cargo bike", "caption": "Un livreur"},
                {"n": 5, "query": "sunset", "caption": "a fourth one"},
            ],
        },
        n,
    )
    assert got["header"] == "cargo bike Paris street"
    assert got["sections"] == [
        {"n": 2, "query": "bike lane Paris", "caption": "Une piste cyclable à Paris"},
        {"n": 4, "query": "delivery cargo bike", "caption": "Un livreur"},
        {"n": 5, "query": "sunset", "caption": "a fourth one"},
    ]
    assert pictures.check({"header": "none", "sections": []}, n) == {"header": "", "sections": []}
    assert pictures.check(["not", "a", "plan"], n) is None and pictures.check({"sections": "x"}, n) is None
    # a schema the endpoint can enforce
    s = pictures.schema(n)
    assert s["properties"]["sections"]["maxItems"] == 3 and s["additionalProperties"] is False


class _LLM:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.prompts = text, error, []

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return {"text": self.text}


def test_bird_chooses_the_pictures_and_the_titles_stand_in_when_it_cannot():
    doc = _doc()
    tok = None
    plan = {"header": "cargo bike Paris", "sections": [{"n": 4, "query": "bike courier", "caption": "Un livreur"}]}
    llm = _LLM(json.dumps(plan)[len(pictures.PREFIX) :])
    got, meta = _ask(llm, tok, doc)
    assert got == {
        "header": "cargo bike Paris",
        "sections": [{"n": 4, "query": "bike courier", "caption": "Un livreur"}],
    }
    assert "Les pistes cyclables" in llm.prompts[0] and "fallback" not in meta
    for bad in (_LLM("pas du json"), _LLM(error=TimeoutError("slow")), None):
        got, meta = _ask(bad, tok, doc)
        assert got is None and meta["fallback"]


def _ask(llm, tok, doc):
    import birds.render as render

    real = render.prompt
    render.prompt = lambda tok, messages, tools, think: messages[0]["content"]
    try:
        return pictures.ask(llm, tok, doc, "fr")
    finally:
        render.prompt = real


# ------------------------------------------------------------------ the pictures


def test_a_planned_document_gets_its_header_and_figures_with_credit_licence_and_source():
    doc = _doc()
    pictures.plan(doc, "fr")
    found = images.resolve(doc, _find, limit=8)
    assert pictures.prune(doc) == 0
    assert len(found) == 3 and doc["cover"]["media"] in doc["media"]
    for p in _images(doc):
        m = doc["media"][p["media"]]
        assert m["licence"] == "CC BY 4.0" and "Jane Doe" in m["credit"] and m["source"].startswith("https://")
        assert p["caption"] and "auto" not in p
    assert "auto" not in doc["cover"]
    clean = dsl.validate(doc)  # what travels to the browser
    assert clean["cover"]["media"] == doc["cover"]["media"] and len(_images(clean)) == 2
    assert _images(clean)[0]["caption"] == "Les pistes cyclables"


def test_a_search_that_finds_nothing_leaves_no_empty_frame():
    doc = _doc()
    pictures.plan(doc, "fr")
    found = images.resolve(doc, lambda q, exclude, mid: _find(q, exclude, mid) if "pistes" in q else None, limit=8)
    assert len(found) == 1 and pictures.prune(doc) == 2
    assert "cover" not in doc and [p["query"] for p in _images(doc)] == ["vélos cargo pistes cyclables"]
    # a picture the person asked for keeps its « Chercher une image » frame
    doc = _doc()
    doc["blocks"][1]["parts"].append({"t": "image", "query": "licorne", "alt": "licorne", "caption": ""})
    images.resolve(doc, lambda *a: None, limit=8)
    assert pictures.prune(doc) == 0 and len(_images(doc)) == 1


def test_the_search_runs_in_the_documents_language():
    """The finder passes the language on: a French query falls back to its head noun (« chaton heureux » → « chaton »),
    which the production path skipped (measured: docs/measures/doc-pictures-2026-11-30.md)."""
    seen = {}
    real = images.search_web

    def fake(query, fetch, exclude=None, mid="w1", deadline=None, judge=None, lang="", also=()):
        seen["lang"] = lang
        return None

    images.search_web = fake
    try:
        images.finder("server", fetch=None, lang="fr")("chaton heureux", [], "w1")
        assert seen["lang"] == "fr"
        images.finder("server", fetch=None, lang="en")("happy kitten", [], "w1")
        assert seen["lang"] == "en"
    finally:
        images.search_web = real


# ------------------------------------------------------------------ the adopted document (make_document)


class _Ctx:
    def __init__(self, left=120.0):
        self.events, self.left = [], left

    def emit(self, ev):
        self.events.append(ev)

    def seconds_left(self):
        return self.left


_AGENT = SimpleNamespace(llm=None, tok=None, cfg=None, http=None)


def _adopt(monkeypatch, ctx, agent=_AGENT, mode="server", find=_find):
    from birds.web import canvas_web

    monkeypatch.setattr(canvas_web, "_finder", lambda mode, agent, doc, lang, deadline=None: find)
    run = SimpleNamespace(steps=[SimpleNamespace(tool="make_document", error=None, arguments=ARGS)], canvas=None,
                          answer="Le document est prêt.", files=["velos.docx"])  # fmt: skip
    canvas_web.adopt_files(run, ctx, "fr", "fais un document sur les vélos cargo à Paris", None, agent=agent, mode=mode)
    return run


def test_a_document_made_by_the_trained_tool_is_illustrated(monkeypatch):
    ctx = _Ctx()
    run = _adopt(monkeypatch, ctx)
    doc = run.canvas["doc"]
    media = [e for e in ctx.events if e["type"] == "canvas_media"]
    assert len(media) == 1 and media[0]["aid"] == run.canvas["aid"]
    assert len(media[0]["media"]) == 3 and all(m["data"] and m["licence"] and m["source"] for m in media[0]["media"])
    assert doc["cover"]["media"] and len(_images(doc)) == 2
    assert any("pictures planned: 3 (titles)" in r for r in run.canvas["repairs"])
    # what the browser gets with the answer keeps them
    from birds.web import canvas_web

    ref = canvas_web.ref(run)
    assert ref["doc"]["cover"]["media"] == doc["cover"]["media"] and len(_images(ref["doc"])) == 2


def test_no_time_left_or_no_agent_the_document_stays_as_written(monkeypatch):
    for ctx, agent in ((_Ctx(left=15.0), SimpleNamespace(llm=None, tok=None, cfg=None, http=None)), (_Ctx(), None)):
        run = _adopt(monkeypatch, ctx, agent=agent)
        assert not ctx.events and "cover" not in run.canvas["doc"] and not _images(run.canvas["doc"])
    run = _adopt(monkeypatch, _Ctx(), find=lambda *a: None)
    assert "cover" not in run.canvas["doc"] and not _images(run.canvas["doc"])  # nothing found: nothing shown


# ------------------------------------------------------------------ the .docx


def test_the_docx_carries_the_header_picture_and_its_credit(tmp_path):
    from birds.canvas import docx_out

    doc = _doc()
    pictures.plan(doc, "fr")
    found = images.resolve(doc, _find, limit=8)
    pictures.prune(doc)
    doc = dsl.validate(doc)
    media = [om.Media(id=e["id"], kind="web", data=_jpeg(), fmt="jpeg", w=640, h=360, alt=e["alt"],
                      credit=e["credit"], licence=e["licence"], source=e["source"]) for e in found]  # fmt: skip
    path = tmp_path / "velos.docx"
    stats = docx_out.build(path, doc, media)
    assert stats["header_picture"] is True and stats["figures"] == 2
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8")
        assert len([n for n in z.namelist() if n.startswith("word/media/")]) >= 1
    cover = doc["cover"]["media"]
    assert f"bird-media:{cover}" in xml and xml.index(f"bird-media:{cover}") < xml.index("Les pistes cyclables")
    assert xml.count("Jane Doe") >= 3 and xml.count("CC BY 4.0") >= 3  # header + two figures: author and licence
    # without the header picture: the document is built as before
    plain = dsl.validate(_doc())
    assert docx_out.build(tmp_path / "plain.docx", plain, [])["header_picture"] is False


def test_the_same_picture_found_twice_is_shown_once():
    doc = _doc()
    pictures.plan(doc, "fr")
    same = lambda q, exclude, mid: om.Media(id=mid, kind="web", data=_jpeg(), fmt="jpeg", w=640, h=360, alt=q,  # noqa: E731
                                            credit="A — CC0 — Openverse", licence="CC0",
                                            source="https://example.org/one")  # fmt: skip
    images.resolve(doc, same, limit=8)
    assert pictures.prune(doc) == 2
    assert doc["cover"]["media"] and not _images(doc) and list(doc["media"]) == [doc["cover"]["media"]]
