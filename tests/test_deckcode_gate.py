"""make_deck before production (gate 11/12/2026, docs/measures/decks-native-2026-12-11.md « Porte »): the script check
closes the library's own imports, a deck carries nothing that Office would fetch or run, a deck's script is trusted
only in Bird's own unchanged files, and a follow-up keeps the deck's sources and pictures."""

import io
import json
import shutil
import zipfile
from pathlib import Path

import pytest
from pptx import Presentation

from birds.canvas import officemap
from birds.harness import agentfirst, deckcode, guard
from birds.harness.office_media import Media
from tests.test_deckcode import SCRIPT, _ctx, _Run, cfg  # noqa: F401  (cfg: the local Bird Runner fixture)


def _deck(folder: Path, **kw) -> tuple[bytes, dict]:
    from birds.canvas import birddeck

    d = birddeck.Deck("Résultats", subtitle="Un trimestre en hausse", folder=str(folder))
    d.cover()
    d.kpis("Un trimestre en hausse", [("2,4 M€", "chiffre d'affaires"), ("18 %", "marge")])
    d.chart("Le CA progresse", "column", ["T1", "T2"], {"CA (M€)": [2.1, 2.4]}, message="+12 %", unit="M€")
    d.save()
    return (folder / "out.pptx").read_bytes(), json.loads((folder / "deck.json").read_text("utf-8"))


def test_the_check_closes_the_librarys_own_imports_and_embedded_objects():
    assert deckcode.check(SCRIPT) == []
    for bad in ("import birddeck\nprint(birddeck.os.listdir('..'))\n", "import birddeck\nx = birddeck.os.environ\n",
                "s = d.custom('x')\ns.shapes.add_ole_object('a' + 'b', 'Package', 0, 0)\n",
                "s = d.custom('x')\ns.shapes.add_movie('m.mp4', 0, 0, 1, 1)\n"):  # fmt: skip
        assert any("is not allowed" in p for p in deckcode.check(SCRIPT + bad)), bad


def test_a_deck_carries_no_outside_link_and_no_embedded_object(tmp_path):
    data, _man = _deck(tmp_path)
    assert deckcode.package_problems(data) == []  # a native chart keeps its embedded workbook
    prs = Presentation(io.BytesIO(data))
    slide = prs.slides[1]
    # a picture fetched from a network path when the file opens (python-pptx's own relate_to, as a script could)
    slide.part.relate_to(r"\\attacker\share\x.png", "http://schemas.openxmlformats.org/officeDocument/2006/"
                         "relationships/image", is_external=True)  # fmt: skip
    slide.part.relate_to("file:///C:/x", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
                         "hyperlink", is_external=True)  # fmt: skip
    slide.part.relate_to("https://www.insee.fr", "http://schemas.openxmlformats.org/officeDocument/2006/"
                         "relationships/hyperlink", is_external=True)  # fmt: skip
    buf = io.BytesIO()
    prs.save(buf)
    got = deckcode.package_problems(buf.getvalue())
    assert any("image linked from outside" in p for p in got) and any("file:///C:/x" in p for p in got)
    assert not any("insee" in p for p in got) and len(got) == 2


def test_a_script_is_trusted_only_in_birds_own_unchanged_deck(tmp_path):
    (tmp_path / "w").mkdir()
    data, man = _deck(tmp_path / "w")
    ws = tmp_path / "ws"
    (ws / "bird_out").mkdir(parents=True)
    ctx = _ctx(type("C", (), {"runner_url": "", "runner_token": ""})(), ws)
    made = deckcode.embed(data, SCRIPT, {**man, "fp": deckcode.fingerprint(data)})
    (ws / "bird_out" / "resultats.pptx").write_bytes(made)
    assert deckcode.current(ctx, ws / "bird_out" / "resultats.pptx")[0] == SCRIPT
    assert "d.kpis(" in deckcode.context_line(ctx, "fr")
    # the same file given by someone else: its « script » is never shown to the model nor run
    (ws / "bird_out" / "resultats.pptx").unlink()
    (ws / "pieces-jointes").mkdir()
    (ws / "pieces-jointes" / "resultats.pptx").write_bytes(made)
    assert deckcode.current(ctx, ws / "pieces-jointes" / "resultats.pptx") is None
    assert deckcode.context_line(ctx, "fr") == ""
    with pytest.raises(guard.ToolError, match="edit_office_file"):
        deckcode._base(ctx, "resultats.pptx")
    # Bird's deck changed by edit_office_file: its script would undo the change, so it is no longer its source
    (ws / "pieces-jointes" / "resultats.pptx").unlink()
    edited, log = officemap.apply(made, "resultats.pptx", [{"op": "replace_text", "id": "s2.2", "find": "hausse",
                                                             "replace": "forte hausse"}])  # fmt: skip
    assert edited and log and deckcode.embedded(edited)  # the part rides along…
    (ws / "bird_out" / "resultats-v2.pptx").write_bytes(edited)
    (ws / "bird_out" / "resultats.pptx").write_bytes(made)
    assert deckcode.current(ctx, ws / "bird_out" / "resultats-v2.pptx") is None  # …but no longer makes the file
    assert deckcode.context_line(ctx, "fr") == ""
    with pytest.raises(guard.ToolError, match="changed with edit_office_file"):
        deckcode._base(ctx, "resultats.pptx")
    # python-pptx saving it again untouched keeps it the deck's own
    buf = io.BytesIO()
    Presentation(io.BytesIO(made)).save(buf)
    (ws / "bird_out" / "resultats-v2.pptx").write_bytes(buf.getvalue())
    assert deckcode.current(ctx, ws / "bird_out" / "resultats-v2.pptx") is not None


def test_a_followup_keeps_the_decks_sources_under_their_numbers():
    man = {"sources": {"1": {"title": "Tour Eiffel — Wikipédia", "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}}}
    assert deckcode._with_deck_sources(man, []) == [{"n": 1, "title": "Tour Eiffel — Wikipédia",
                                                     "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}]  # fmt: skip
    now = [{"n": 1, "title": "insee.fr", "url": "https://www.insee.fr/x"},
           {"n": 2, "title": "Wikipédia", "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}]  # fmt: skip
    got = deckcode._with_deck_sources(man, now)
    assert [(s["n"], s["url"]) for s in got] == [(1, "https://fr.wikipedia.org/wiki/Tour_Eiffel"),
                                                 (3, "https://www.insee.fr/x")]  # fmt: skip


def test_the_loader_takes_future_imports_and_a_script_opening_with_a_block():
    import ast

    for code in ("from __future__ import annotations\nfrom birddeck import Deck\nd = Deck('x')\nd.save()\n",
                 "def slide(d):\n    d.cover()\nfrom birddeck import Deck\nd = Deck('x')\nslide(d)\nd.save()\n"):  # fmt: skip
        ast.parse(deckcode._runnable(code))
    assert deckcode._runnable(SCRIPT) == deckcode.HEAD + SCRIPT  # line numbers hold


def _jpeg(color) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (640, 400), color).save(buf, "JPEG")
    return buf.getvalue()


@pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("pdftoppm"), reason="LibreOffice is not here")
def test_a_followup_turn_keeps_the_decks_picture_and_source(cfg, tmp_path):  # noqa: F811
    ctx = _ctx(cfg, tmp_path, "Fais une présentation sur la tour Eiffel")
    url = "https://fr.wikipedia.org/wiki/Tour_Eiffel"
    ctx.sources = [url]
    ctx.fetched = [("web", f"URL: {url}\nTitle: Tour Eiffel — Wikipédia\n…")]
    photo = _jpeg((40, 60, 90))
    ctx._deck_media = [Media(id="w1", kind="web", data=photo, w=640, h=400, alt="La tour vue du Champ-de-Mars",
                             credit="Photo : A. B. — CC BY-SA 4.0 — Wikimedia Commons")]  # fmt: skip
    script = SCRIPT.replace('d.cover(kicker="T3 2026")', 'd.cover(image="img1")').replace(
        'source="Chiffres communiqués"', "source=1")
    deckcode.run(None, {"code": script}, _Run(), ctx)
    name = Path(ctx.files[0]).name
    # the next turn read nothing and found no picture; another picture is attached meanwhile
    ctx2 = _ctx(cfg, tmp_path, "mets « Un trimestre record » en titre plus court")
    other = _jpeg((200, 30, 30))
    ctx2._deck_media = [Media(id="u1", kind="user", data=other, w=640, h=400, alt="Logo", credit="")]
    text = deckcode.run(None, {"path": name, "replace": [{"old": "Un trimestre record", "new": "Un record"}]},
                        _Run(), ctx2)  # fmt: skip
    assert "version 2" in text and "[1] Tour Eiffel — Wikipédia" in text
    v2 = (tmp_path / ctx2.files[0]).read_bytes()
    with zipfile.ZipFile(io.BytesIO(v2)) as z:
        media = [z.read(n) for n in z.namelist() if n.startswith("ppt/media/")]
    assert photo in media and other not in media  # the cover is still the deck's photo, not the new picture
    man = deckcode.embedded(v2)[1]
    assert [p["id"] for p in man["pictures"]] == ["img1"] and "Wikimedia" in man["pictures"][0]["credit"]
    assert man["sources"]["1"]["url"] == url
    assert agentfirst.META  # the module the tool lives in still loads


def test_a_source_address_no_tool_read_is_refused():
    man = {"sources": {"1": {"title": "Wikipédia", "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel"},
                       "2": {"title": "Insee", "url": "https://www.insee.fr/fr/statistiques/1"},
                       "3": {"title": "Chiffres communiqués", "url": ""}}}  # fmt: skip
    read = [{"n": 1, "title": "Wikipédia", "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}]
    assert deckcode.unread_sources(man, read) == ["[2] https://www.insee.fr/fr/statistiques/1"]
    assert deckcode.unread_sources(man, read, "d'après https://www.insee.fr/fr/statistiques/1") == []
