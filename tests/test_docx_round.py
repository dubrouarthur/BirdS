"""A Word file opened in Bird and saved back into itself (birds/canvas/docx_round.py): what is read, what a change
touches, what stays byte for byte, and LibreOffice opening the result."""

from __future__ import annotations

import base64
import copy
import io
import shutil
import subprocess
import zipfile

import pytest
from lxml import etree

from birds.canvas import docx_round as rt
from birds.canvas import dsl

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _link(par, url, text):
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rid = par.part.relate_to(url, RT.HYPERLINK, is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = text
    r.append(t)
    h.append(r)
    par._p.append(h)


def _png(w=400, h=240, colour=(40, 120, 200)) -> bytes:
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(b, "PNG")
    return b.getvalue()


def _word(wide_table: bool = False, preamble: bool = False) -> bytes:
    """A note as a person writes it in Word: header and footer, title, subtitle, a red italic figure, a link, an
    indented paragraph, bullets, a numbered list under a subheading, a styled table, a picture with its caption."""
    from docx import Document
    from docx.shared import Cm, RGBColor

    d = Document()
    d.sections[0].header.paragraphs[0].text = "Mairie de Lyon — Service des bâtiments"
    d.sections[0].footer.paragraphs[0].text = "Document interne"
    d.add_paragraph("Rénovation de l'école Jules Ferry", style="Title")
    d.add_paragraph("Note au conseil municipal", style="Subtitle")
    if preamble:
        d.add_paragraph("Destinataires : les élus de la commission.")
    d.add_heading("Contexte", 1)
    p = d.add_paragraph("L'école Jules Ferry, construite en 1962, accueille ")
    r = p.add_run("240 élèves")
    r.bold = True
    p.add_run(". Le budget initial est de ")
    r = p.add_run("100 000 euros")
    r.italic = True
    r.font.color.rgb = RGBColor(0xC0, 0, 0)
    p.add_run(". Voir le ")
    _link(p, "https://www.lyon.fr/ecoles", "site de la ville")
    p.add_run(".")
    p2 = d.add_paragraph("La toiture date de la construction et n'a jamais été isolée.")
    p2.paragraph_format.first_line_indent = Cm(1)
    d.add_heading("Objectifs", 1)
    for x in ("Réduire de 40 % la consommation", "Améliorer le confort d'été", "Respecter le décret tertiaire"):
        d.add_paragraph(x, style="List Bullet")
    d.add_heading("Échéances", 2)
    for x in ("Diagnostic en mars", "Chantier en juillet"):
        d.add_paragraph(x, style="List Number")
    d.add_heading("Budget", 1)
    d.add_paragraph("Le budget se répartit en trois postes.")
    t = d.add_table(rows=4, cols=3)
    t.style = "Light Grid Accent 1"
    rows = [("Poste", "Montant", "Statut"), ("Isolation", "60 000 €", "Voté"), ("Fenêtres", "30 000 €", "En étude"),
            ("Toiture", "10 000 €", "À chiffrer")]  # fmt: skip
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    d.add_picture(io.BytesIO(_png()), width=Cm(8))
    d.add_paragraph("Figure 1 : la façade sud", style="Caption")
    d.add_paragraph("Le conseil est invité à voter le budget.")
    if wide_table:
        big = d.add_table(rows=2, cols=25)
        for j in range(25):
            big.cell(0, j).text = f"C{j}"
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


@pytest.fixture(scope="module")
def word() -> bytes:
    return _word()


def _body(data: bytes) -> list[bytes]:
    root = etree.fromstring(zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml"))
    return [etree.tostring(x, method="c14n") for x in root.find(W + "body")]


def _parts_changed(a: bytes, b: bytes) -> list[str]:
    za, zb = zipfile.ZipFile(io.BytesIO(a)), zipfile.ZipFile(io.BytesIO(b))
    return [n for n in za.namelist() if n not in zb.namelist() or za.read(n) != zb.read(n)]


def _texts(data: bytes) -> list[dict]:
    return rt.read(data, "x.docx")[0]["blocks"]


# ------------------------------------------------------------------ reading


def test_a_word_file_is_read_as_sections_with_its_marks_lists_tables_and_pictures(word):
    doc, media = rt.read(word, "ecole.docx")
    assert doc["title"] == "Rénovation de l'école Jules Ferry" and doc["subtitle"] == "Note au conseil municipal"
    assert [b["title"] for b in doc["blocks"]] == ["Contexte", "Objectifs", "Budget"]
    ctx = doc["blocks"][0]["parts"]
    assert ctx == [{"t": "text", "text": "L'école Jules Ferry, construite en 1962, accueille **240 élèves**. Le budget "
                                         "initial est de *100 000 euros*. Voir le [site de la ville]"
                                         "(https://www.lyon.fr/ecoles).\n\nLa toiture date de la construction et n'a "
                                         "jamais été isolée."}]  # fmt: skip
    obj = doc["blocks"][1]["parts"]
    assert obj[0] == {"t": "list", "items": ["Réduire de 40 % la consommation", "Améliorer le confort d'été",
                                             "Respecter le décret tertiaire"], "ordered": False}  # fmt: skip
    assert obj[1] == {"t": "heading", "text": "Échéances", "level": 2}
    assert obj[2] == {"t": "list", "items": ["Diagnostic en mars", "Chantier en juillet"], "ordered": True}
    budget = doc["blocks"][2]["parts"]
    assert budget[1]["rows"][2] == ["Fenêtres", "30 000 €", "En étude"]
    assert budget[2]["t"] == "image" and budget[2]["caption"] == "la façade sud"  # « Figure 1 : » is the page's own
    assert len(media) == 1 and media[0]["id"] == budget[2]["media"] and media[0]["data"]
    src = doc["source"]
    assert src["kind"] == "docx" and src["sha"] == rt.sha_of(word) and set(src["map"]) == {"b1", "b2", "b3"}
    # what the browser sends back is kept by the validation, source included
    v = dsl.validate(copy.deepcopy(doc))
    assert v["source"]["sha"] == src["sha"] and v["blocks"][2]["parts"][1]["rows"] == budget[1]["rows"]


def test_the_text_before_the_first_heading_is_a_section_with_no_heading():
    doc, _ = rt.read(_word(preamble=True), "x.docx")
    first = doc["blocks"][0]
    assert first["title"] == "" and doc["source"]["pre"] == first["id"]
    assert first["parts"] == [{"t": "text", "text": "Destinataires : les élus de la commission."}]


def test_what_the_editor_cannot_hold_is_a_note_and_stays_in_the_file():
    data = _word(wide_table=True)
    doc, _ = rt.read(data, "x.docx")
    note = doc["blocks"][-1]["parts"][-1]
    assert note["t"] == "callout" and "25 colonnes" in note["text"]
    d2 = copy.deepcopy(doc)
    d2["blocks"][0]["parts"][0]["text"] = d2["blocks"][0]["parts"][0]["text"].replace("1962", "1963")
    out, rep = rt.patch(data, d2)
    big = [x for x in _body(data) if b"C24" in x]
    assert big and big[0] in _body(out) and rep.verified  # the 25-column table untouched


def test_a_file_that_is_not_word_is_refused():
    with pytest.raises(rt.Refused):
        rt.read(b"PK\x03\x04 not a docx", "x.docx")
    with pytest.raises(rt.Refused):
        rt.read(b"%PDF-1.7", "x.docx")


# ------------------------------------------------------------------ writing back


def test_no_change_gives_the_very_same_file(word):
    doc, _ = rt.read(word, "ecole.docx")
    out, rep = rt.patch(word, copy.deepcopy(doc))
    assert out == word and rep.changed == rep.added == rep.removed == 0 and rep.verified


def test_a_changed_figure_keeps_its_run_format_and_the_rest_is_untouched(word):
    doc, _ = rt.read(word, "ecole.docx")
    d2 = copy.deepcopy(doc)
    p = d2["blocks"][0]["parts"][0]
    p["text"] = p["text"].replace("100 000 euros", "120 000 euros").replace("240 élèves", "260 élèves")
    out, rep = rt.patch(word, d2)
    assert rep.verified and rep.changed == 1 and rep.added == rep.removed == 0
    # only the body changed: styles, numbering, header, footer, settings, the picture: byte for byte
    assert _parts_changed(word, out) == ["word/document.xml"]
    before, after = _body(word), _body(out)
    assert len(before) == len(after) and sum(a != b for a, b in zip(before, after, strict=True)) == 1
    par = etree.fromstring(next(b for b in after if b"120" in b))
    runs = [r for r in par.iter(W + "r")]
    red = [r for r in runs if r.find(f"{W}rPr/{W}color") is not None]
    assert "".join(t.text for r in red for t in r.iter(W + "t")) == "120 000 euros"  # still red, still italic
    assert all(r.find(f"{W}rPr/{W}i") is not None for r in red)
    assert par.find(W + "hyperlink") is not None  # the link kept


def test_lists_tables_and_sections_change_in_place(word):
    doc, _ = rt.read(word, "ecole.docx")
    d2 = copy.deepcopy(doc)
    b = d2["blocks"]
    b[1]["parts"][0]["items"].insert(1, "Former les agents")
    del b[1]["parts"][0]["items"][2]  # « Améliorer le confort d'été » removed
    b[1]["parts"][2]["items"][1] = "Chantier en août"
    t = b[2]["parts"][1]["rows"]
    t[2][2] = "Voté"
    t.append(["Ventilation", "15 000 €", "Voté"])
    b.append({"id": "b9", "title": "Calendrier", "parts": [{"t": "text", "text": "Les travaux durent **six mois**."},
                                                         {"t": "list", "items": ["Été 2027"], "ordered": False}]})  # fmt: skip
    out, rep = rt.patch(word, d2)
    assert rep.verified, rep.issues
    again = _texts(out)
    assert again[1]["parts"][0]["items"] == ["Réduire de 40 % la consommation", "Former les agents",
                                             "Respecter le décret tertiaire"]  # fmt: skip
    assert again[1]["parts"][2]["items"] == ["Diagnostic en mars", "Chantier en août"]
    assert again[2]["parts"][1]["rows"][-1] == ["Ventilation", "15 000 €", "Voté"]
    assert again[3]["title"] == "Calendrier" and again[3]["parts"][0]["text"] == "Les travaux durent **six mois**."
    # the new item is a bullet of the same list, the new row a row of the same styled table
    body = zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml").decode()
    assert body.count('w:val="ListBullet"') == 4 and body.count('w:val="Heading1"') == 4
    assert "Light" in body and body.count("<w:tr") == 5


def test_a_section_taken_away_or_moved_takes_its_content_along(word):
    doc, _ = rt.read(word, "ecole.docx")
    gone = copy.deepcopy(doc)
    del gone["blocks"][1]
    out, rep = rt.patch(word, gone)
    assert rep.verified and [b["title"] for b in _texts(out)] == ["Contexte", "Budget"]
    assert b"Diagnostic" not in zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml")
    moved = copy.deepcopy(doc)
    moved["blocks"] = [moved["blocks"][2], moved["blocks"][0], moved["blocks"][1]]
    out, rep = rt.patch(word, moved)
    got = _texts(out)
    assert [b["title"] for b in got] == ["Budget", "Contexte", "Objectifs"] and rep.verified
    assert got[0]["parts"][1]["rows"][1][0] == "Isolation" and got[2]["parts"][2]["ordered"] is True


def test_a_section_rewritten_by_the_model_keeps_the_paragraphs_it_did_not_change(word):
    """The model's rewrite of a section comes back as new parts (no trace of the file): the diff still finds the
    paragraphs that are the same and leaves them alone."""
    doc, _ = rt.read(word, "ecole.docx")
    d2 = copy.deepcopy(doc)
    ctx = d2["blocks"][0]["parts"][0]["text"].split("\n\n")
    d2["blocks"][0]["parts"] = [{"t": "text", "text": ctx[0]}, {"t": "callout", "tone": "warn", "text": "Urgent"},
                                {"t": "text", "text": ctx[1]}]  # fmt: skip
    out, rep = rt.patch(word, d2)
    before, after = _body(word), _body(out)
    assert all(x in after for x in before) and len(after) == len(before) + 1
    assert b"Urgent" in b"".join(after) and rep.added == 1 and rep.changed == 0


def test_merged_cells_and_a_new_column_rebuild_only_that_table(word):
    doc, _ = rt.read(word, "ecole.docx")
    d2 = copy.deepcopy(doc)
    t = d2["blocks"][2]["parts"][1]
    t["rows"] = [r + [x] for r, x in zip(t["rows"], ["Année", "2027", "2027", "2028"], strict=True)]
    t["merge"] = [[1, 3, 2, 1]]
    t["rows"][2][3] = ""
    out, rep = rt.patch(word, d2)
    assert rep.verified, rep.issues
    got = _texts(out)[2]["parts"][1]
    assert got["rows"][0] == ["Poste", "Montant", "Statut", "Année"] and got["merge"] == [[1, 3, 2, 1]]
    before, after = _body(word), _body(out)
    assert sum(a != b for a, b in zip(before, after, strict=True)) == 1  # the table alone


def test_a_picture_added_by_bird_goes_into_the_file(word):
    doc, _ = rt.read(word, "ecole.docx")
    d2 = copy.deepcopy(doc)
    d2["blocks"][0]["parts"].append({"t": "image", "media": "w1", "caption": "La cour", "alt": "", "query": "cour"})
    out, rep = rt.patch(word, d2, {"w1": base64.b64encode(_png(300, 200, (200, 60, 40))).decode()})
    names = zipfile.ZipFile(io.BytesIO(out)).namelist()
    assert len([n for n in names if n.startswith("word/media/")]) == 2 and rep.added == 1
    assert "La cour" in zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml").decode()


def test_the_title_and_a_heading_are_edited_where_they_are(word):
    doc, _ = rt.read(word, "ecole.docx")
    d2 = copy.deepcopy(doc)
    d2["title"] = "Rénovation de l'école Jules-Ferry (2027)"
    d2["blocks"][2]["title"] = "Budget prévisionnel"
    out, rep = rt.patch(word, d2)
    again, _ = rt.read(out, "x.docx")
    assert again["title"] == d2["title"] and again["blocks"][2]["title"] == "Budget prévisionnel" and rep.verified


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not installed")
def test_libreoffice_opens_the_patched_file(word, tmp_path):
    doc, _ = rt.read(word, "ecole.docx")
    d2 = copy.deepcopy(doc)
    d2["blocks"][1]["parts"][0]["items"].append("Former les agents")
    d2["blocks"][2]["parts"][1]["rows"].append(["Ventilation", "15 000 €", "Voté"])
    out, _ = rt.patch(word, d2)
    (tmp_path / "note.docx").write_bytes(out)
    subprocess.run(["soffice", "--headless", "--convert-to", "txt:Text", "--outdir", str(tmp_path),
                    str(tmp_path / "note.docx")], check=True, capture_output=True, timeout=120)  # fmt: skip
    text = (tmp_path / "note.txt").read_text(encoding="utf-8-sig")
    for words in ("Former les agents", "Ventilation", "100 000 euros", "Chantier en juillet", "Figure 1 : la façade"):
        assert words in text
    assert "word/header1.xml" not in _parts_changed(word, out)  # « Mairie de Lyon » above each page, as it was


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not installed")
def test_a_file_saved_by_libreoffice_is_read_and_patched_too(word, tmp_path):
    (tmp_path / "in.docx").write_bytes(word)
    subprocess.run(["soffice", "--headless", "--convert-to", "odt", "--outdir", str(tmp_path / "odt"),
                    str(tmp_path / "in.docx")], check=True, capture_output=True, timeout=120)  # fmt: skip
    subprocess.run(["soffice", "--headless", "--convert-to", "docx", "--outdir", str(tmp_path / "lo"),
                    str(tmp_path / "odt" / "in.odt")], check=True, capture_output=True, timeout=120)  # fmt: skip
    lo = (tmp_path / "lo" / "in.docx").read_bytes()
    doc, _ = rt.read(lo, "in.docx")
    assert [b["title"] for b in doc["blocks"]] == ["Contexte", "Objectifs", "Budget"]
    assert doc["blocks"][1]["parts"][0]["items"][0] == "Réduire de 40 % la consommation"
    d2 = copy.deepcopy(doc)
    d2["blocks"][0]["parts"][0]["text"] = d2["blocks"][0]["parts"][0]["text"].replace("1962", "1963")
    out, rep = rt.patch(lo, d2)
    assert rep.verified and "1963" in rt.read(out, "x.docx")[0]["blocks"][0]["parts"][0]["text"]


# ------------------------------------------------------------------ the endpoints


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from tests.test_web import settings

    with TestClient(create_app(settings())) as c:
        yield c


def test_import_then_export_gives_back_the_person_s_file(client, word):
    b64 = base64.b64encode(word).decode()
    r = client.post("/api/canvas/import", json={"name": "ecole.docx", "content": b64})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["aid"] == "a" + rt.sha_of(word)[:12] and j["doc"]["source"]["kind"] == "docx" and len(j["media"]) == 1
    doc = j["doc"]
    doc["blocks"][1]["parts"][0]["items"].append("Former les agents")
    r = client.post("/api/canvas/export", json={"doc": doc, "format": "docx", "original": b64})
    assert r.status_code == 200 and r.headers["x-bird-docx"] == "patched"
    assert "Former les agents" in rt.read(r.content, "x.docx")[0]["blocks"][1]["parts"][0]["items"]
    assert _parts_changed(word, r.content) == ["word/document.xml"]
    # another file than the one opened: a new file is made, never a mix of the two
    other = base64.b64encode(_word(preamble=True)).decode()
    r = client.post("/api/canvas/export", json={"doc": doc, "format": "docx", "original": other})
    assert r.status_code == 200 and r.headers["x-bird-docx"] == "rebuilt"


@pytest.mark.parametrize(
    "body,status",
    [
        ({"name": "note.pdf", "content": "JVBERi0="}, 422),
        ({"name": "note.docx", "content": "%%%"}, 422),
        ({"name": "note.docx", "content": base64.b64encode(b"PK not a docx").decode()}, 422),
    ],
)
def test_import_refuses_what_is_not_a_word_file(client, body, status):
    assert client.post("/api/canvas/import", json=body).status_code == status


def test_import_is_same_origin_only(client, word):
    body = {"name": "ecole.docx", "content": base64.b64encode(word).decode()}
    assert client.post("/api/canvas/import", json=body, headers={"Origin": "https://evil.test"}).status_code == 403
