"""Public Wikimedia media in a work-docs MCP session. Real tool calls, no external traffic."""

import io
import json
import zipfile

import pytest
from PIL import Image
from test_deckcode import cfg  # noqa: F401 - isolated local Runner
from test_engine_execute import Backend, fresh, world

from birds.engine import execute, modes
from birds.engine import store as storage
from birds.harness import deckcode, doccode, office_media
from birds.harness.tools.opendata import article, entity

ASK = "Prépare une présentation illustrée sur la tour Eiffel."
TOOLS = ["make_slides", "make_document", "lookup_entity", "web_search"]
SOURCE = "https://fr.wikipedia.org/wiki/Tour_Eiffel"
CREDIT = "A. Auteur — CC BY-SA 4.0 — Wikimedia Commons"
DECK = """from birddeck import Deck
d = Deck("La tour Eiffel", subtitle="Un repère sur la Seine")
d.cover(image="img1")
d.big_number("330", "mètres", title="La hauteur de la tour", source=1)
d.timeline("La construction", [("1887", "Début du chantier"), ("1889", "Ouverture")], source=1)
d.save(sources_slide=False)
"""
WORD = """from birddoc import Doc
d = Doc("La tour Eiffel", kind="memo")
d.lead("La tour Eiffel domine Paris depuis le Champ-de-Mars.", source=1, image="img1")
d.heading("Les étapes du chantier")
d.para("Le chantier a débuté en 1887 et la tour a ouvert en 1889.", source=1)
d.save()
"""


def fixture(monkeypatch, *, target="make_deck", request=ASK, web="bird", scope="web",
            licence="CC BY-SA 4.0", tools=TOOLS, runner=None, budget=None):
    monkeypatch.setenv("BIRD_DECK_NATIVE", "1")
    monkeypatch.setenv("BIRD_DOCS_NATIVE", "1")
    monkeypatch.setattr(Backend, "search", object())
    monkeypatch.setattr(Backend, "config", {
        "runner_url": runner.runner_url if runner else "http://127.0.0.1:1",
        "runner_token": runner.runner_token if runner else "fixture",
    })
    src = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a8/Tour_Eiffel.jpg/330px-Tour_Eiffel.jpg"
    summary = {"title": "Tour Eiffel", "wikibase_item": "Q243", "extract": "La tour Eiffel mesure 330 mètres.",
               "thumbnail": {"source": src}, "content_urls": {"desktop": {"page": SOURCE}}}
    meta = {"LicenseShortName": {"value": licence}, "Artist": {"value": "A. Auteur"}}
    response = {"query": {"pages": {"1": {"imageinfo": [{"extmetadata": meta}]}}}}
    monkeypatch.setattr(entity, "_summary", lambda *a: summary)
    monkeypatch.setattr(entity, "_entities", lambda *a, **k: {})
    monkeypatch.setattr(entity.http, "get", lambda *a: response)
    urls = []
    data = io.BytesIO()
    Image.new("RGB", (960, 1250), "blue").save(data, "JPEG")
    monkeypatch.setattr(office_media.Fetcher, "image", lambda _, url: urls.append(url) or data.getvalue())
    return (*world(tools, request, mode="work-docs", web=web, budget=budget,
                   context={"office_subject": target, "search_scope": {"sources": scope}}), urls)


def lookup(ex, rec, call_id="entity"):
    return ex.call(rec, "lookup_entity", {"name": "tour Eiffel", "article": False}, call_id)


@pytest.mark.parametrize("target", ["make_deck", "make_word"])
def test_real_runner_uses_sealed_photo_without_refetch(tmp_path, monkeypatch, cfg, target):  # noqa: F811
    ask = ("Prépare une présentation illustrée de 3 diapositives sur la tour Eiffel." if target == "make_deck"
           else "Une note Word illustrée sur la tour Eiffel.")
    db, ex, token, rec, urls = fixture(monkeypatch, target=target, request=ask, runner=cfg)
    monkeypatch.setattr(article, "fetch", lambda *a: [])
    monkeypatch.setattr(article, "for_document", lambda *a, **k: "Un chantier de deux ans.")
    out = ex.call(rec, "lookup_entity", {"name": "tour Eiffel", "article": True}, "entity")
    assert not out.is_error and "img1" in out.text and "chantier de deux ans" in out.text and len(urls) == 1
    assert lookup(ex, rec).replayed
    st = fresh(db, token)["state"]
    [photo] = st["office_photos"]
    assert photo["credit"] == CREDIT and photo["name"] == "Tour_Eiffel.jpg"
    assert "https:" not in json.dumps(photo) and not st["files"] and st["file_bytes"] == photo["size"]
    assert not execute.record(db, rec, "entity")["files"]
    execute.restore(db, fresh(db, token), tmp_path)
    assert not list(tmp_path.iterdir())
    # A new worker has neither the previous context nor the first worker's in-memory file cache.
    db = storage.EngineStore(db.raw, db.ring)
    second = execute.Executor(db, lambda _: Backend())
    code = DECK if target == "make_deck" else WORD
    made = second.call(fresh(db, token), target, {"code": code}, "write")
    assert made.status == "done", made.text
    state = fresh(db, token)["state"]
    [file] = state["files"].values()
    assert file["call"] == "write" and state["file_bytes"] == file["size"] + photo["size"]
    raw = db.get_file(rec["owner"], rec["tid"], file["fkey"])
    _, manifest = (deckcode if target == "make_deck" else doccode).embedded(raw)
    assert manifest["pictures"][0]["credit"] == CREDIT and manifest["sources"]["1"]["url"] == SOURCE
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert any("/media/" in name for name in archive.namelist())
    assert len(urls) == 1


@pytest.mark.parametrize("changes", [
    {"web": "off"}, {"web": "engine"}, {"scope": "academic"}, {"request": ASK + " Sans internet."},
    {"tools": ["lookup_entity", "make_slides"]},
])
def test_closed_or_unavailable_web_cannot_lookup(monkeypatch, changes):
    _, ex, _, rec, urls = fixture(monkeypatch, **changes)
    with pytest.raises(execute.UnknownTool):
        lookup(ex, rec)
    assert not urls


@pytest.mark.parametrize("changes", [
    {"target": "make_excel"}, {"scope": "public"}, {"licence": "CC BY-NC"},
    {"tools": ["lookup_entity", "web_search"]}, {"request": "Présentation sur la tour Eiffel sans photos"},
    {"request": "Un document sur la tour Eiffel", "target": "make_word"},
    {"request": "Présentation sur les monuments de Paris"},
])
def test_no_image_download_without_reuse_rights_and_intent(monkeypatch, changes):
    db, ex, token, rec, urls = fixture(monkeypatch, **changes)
    result = lookup(ex, rec)
    assert "330" in result.text and "img1" not in result.text
    assert not urls and not fresh(db, token)["state"].get("office_photos")


@pytest.mark.parametrize("limit", [0, 100])
def test_file_quota_retains_the_article_without_promising_a_picture(monkeypatch, limit):
    db, ex, token, rec, _ = fixture(monkeypatch, budget=modes.Budget(10, 10, 60, file_bytes=limit))
    result = lookup(ex, rec)
    assert not result.is_error and "330" in result.text and "img1" not in result.text
    assert not db.raw.files and not fresh(db, token)["state"].get("office_photos")


def test_stale_session_cannot_allocate_the_same_slot_twice(monkeypatch):
    db, ex, token, rec, urls = fixture(monkeypatch)
    assert "img1" in lookup(ex, rec).text
    assert "img2" not in lookup(ex, rec, "again").text
    assert len(urls) == 1
    state = execute.attach(db, fresh(db, token), "notes.txt", b"test")["state"]
    [photo] = state["office_photos"]
    assert state["file_bytes"] == photo["size"] + 4


def test_unverified_credit_page_is_never_transferred(monkeypatch):
    db, ex, token, rec, _ = fixture(monkeypatch)
    original = entity._office_photo

    def mismatch(ctx, w):
        answer = original(ctx, w)
        ctx.office_photos[0].source = "https://other.invalid/example"
        return answer

    monkeypatch.setattr(entity, "_office_photo", mismatch)
    out = lookup(ex, rec)
    assert not out.is_error and "img1" not in out.text and not db.raw.files
    assert not fresh(db, token)["state"].get("office_photos")


def test_stale_lookup_cannot_exceed_call_budget(monkeypatch):
    db, ex, token, rec, urls = fixture(monkeypatch, budget=modes.Budget(10, 1, 60))
    assert "img1" in lookup(ex, rec).text
    assert lookup(ex, rec, "again").text == execute.BUDGET["fr"]
    assert fresh(db, token)["state"]["calls"] == len(urls) == 1


def test_zero_file_budget_never_writes_attachments_or_outputs(monkeypatch):
    db, ex, token, rec, _ = fixture(monkeypatch, budget=modes.Budget(10, 10, 60, file_bytes=0))
    with pytest.raises(storage.StoreError, match="limit_bytes"):
        execute.attach(db, rec, "request.txt", b"fixture")

    def emit(agent, args, run, ctx):
        (ctx.workspace / "out.pptx").write_bytes(b"fixture")
        ctx.files.append("out.pptx")
        return "Deck ready."

    monkeypatch.setattr(deckcode, "run", emit)
    made = ex.call(rec, "make_deck", {"code": DECK}, "write")
    assert made.is_error and not db.raw.files
    assert not fresh(db, token)["state"]["files"]
