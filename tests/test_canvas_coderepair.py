"""The page a small model wrote, made whole (``birds/canvas/coderepair.py``), on the real pages of the live code
evaluation (docs/measures/code-eval-2026-11-28-*.json) and on the cuts the length limit makes."""

import json
from pathlib import Path

import pytest

from birds.canvas import code as codefiles
from birds.canvas import coderepair, turn
from birds.web import canvas_web

MEASURES = Path(__file__).resolve().parents[1] / "docs" / "measures"
LIVE = [r for f in ("code-eval-2026-11-28-before.json", "code-eval-2026-11-28-after.json")
        for r in json.loads((MEASURES / f).read_text(encoding="utf-8")) if r.get("code")]  # fmt: skip


def entry(r: dict) -> str:
    files = codefiles.files_of(r)
    return files[codefiles.entry_index(files)]["text"]


def test_the_live_pages_without_a_viewport_get_one_and_nothing_else_changes():
    missing = [r["id"] for r in LIVE if "viewport" not in entry(r)]
    assert missing == ["minisite", "calculator", "game", "event"]  # the model's pages of 28/11/2026, before the kit
    for r in LIVE:
        text, notes = coderepair.tidy_html(entry(r))
        assert '<meta name="viewport"' in text or 'name="viewport"' in text
        if r["id"] in missing:
            assert notes == ["viewport added"]
            # only the line is added: every other line of the page stays as the model wrote it
            assert text.replace('\n<meta name="viewport" content="width=device-width, initial-scale=1">', "") == entry(r)
        else:
            assert notes == [] and text == entry(r)


def test_tidy_is_idempotent_on_every_live_page():
    for r in LIVE:
        once, _ = coderepair.tidy_html(entry(r))
        assert coderepair.tidy_html(once) == (once, [])


@pytest.mark.parametrize("cut,closed", [
    ("<style>\nbody { margin: 0", "</style>"),
    ("<script>\nlet n = 0;\nfunction go() {", "</script>"),
    ("<!-- en-tête", "-->"),
    ("<textarea id=t>bonjour", "</textarea>"),
])  # fmt: skip
def test_a_page_cut_inside_a_raw_element_is_closed_before_the_end(cut, closed):
    live = entry(next(r for r in LIVE if r["id"] == "landing"))
    head = live[: live.index("</head>")]
    text, notes = coderepair.tidy_html(head + cut)
    assert closed in text and text.rstrip().endswith("</html>")
    assert text.index(closed) < text.index("</html>")
    assert any("closed" in n for n in notes)


def test_a_fragment_becomes_a_whole_page_with_its_heading_as_title():
    text, notes = coderepair.tidy_html("<h1>Les <em>Lycaons</em></h1>\n<p>Un canidé.</p>", "fr")
    assert text.startswith("<!doctype html>\n<html lang=\"fr\">")
    assert "<title>Les Lycaons</title>" in text and "<p>Un canidé.</p>" in text
    assert notes == ["fragment put in a whole page"]
    en, _ = coderepair.tidy_html("<p>x</p>", "en")
    assert '<html lang="en">' in en


def test_a_page_without_doctype_lang_or_charset_gets_them():
    text, notes = coderepair.tidy_html("<html><head><title>T</title></head><body><p>x</p></body></html>")
    assert text.startswith("<!doctype html>\n<html lang=\"fr\">")
    assert '<meta charset="utf-8">' in text
    assert notes == ["doctype added", "lang added", "charset added", "viewport added"]


def test_the_turn_tidies_a_creation_and_only_the_files_a_patch_rewrote():
    p = turn.Plan("create", "code", "a0123456789ab")
    calc = next(r for r in LIVE if r["id"] == "calculator")
    doc = {"kind": "code", "title": "Calculatrice", "code": dict(calc["code"])}
    repairs: list[str] = []
    canvas_web.tidy_code(p, doc, "fr", repairs)
    assert repairs == ["index.html: viewport added"]
    assert 'name="viewport"' in codefiles.files_of(doc)[0]["text"]
    # a patch that rewrote only script.js: the old index.html (no viewport) is left byte for byte
    base = {"kind": "code", "title": "Calculatrice", "code": dict(calc["code"])}
    patched = codefiles.files_of(base)
    patched = [dict(f, text=f["text"] + "\n// v2") if f["name"] == "script.js" else f for f in patched]
    doc2 = {"kind": "code", "title": "Calculatrice", "code": codefiles.make_code(patched)}
    pp = turn.Plan("patch", "code", "a0123456789ab", base=base)
    repairs2: list[str] = []
    canvas_web.tidy_code(pp, doc2, "fr", repairs2)
    assert repairs2 == [] and codefiles.files_of(doc2)[0]["text"] == entry(calc)
