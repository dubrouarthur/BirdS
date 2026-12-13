"""A complete Word translation must still be the user's editable file."""

import base64
import io
import zipfile

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as ET

from birds.web import docx_text, native_word, translate_turn
from tests import test_translate_turn as chat

backend_fixture = chat.backend_fixture


def _save(doc):
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _parts(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _word():
    doc = Document()
    doc.add_heading("Pilot project", 0)
    body = doc.add_paragraph()
    body.add_run("Installed capacity: ").bold = True
    body.add_run("12 MW").italic = True
    doc.add_table(1, 1).cell(0, 0).text = "Mass 30 tonnes"
    link = OxmlElement("w:hyperlink")
    rel = doc.part.relate_to("https://example.invalid/details", RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link.set(qn("r:id"), rel)
    source = doc.add_paragraph("Source: ")
    link.append(source.add_run("Read more")._r)
    source._p.append(link)
    source.add_run("Review notes").font.hidden = True
    doc.sections[0].header.paragraphs[0].text = "Energy (MWh)"
    footer = doc.sections[0].footer.paragraphs[0]
    footer.add_run("Report ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    field.append(footer.add_run("Page field")._r)
    footer._p.append(field)
    return _save(doc)


@pytest.mark.parametrize("prompt", [
    "Traduis ce document Word en français sans changer la mise en page",
    "Traduis Plan.docx vers le français", "Translate this Word document into French",
    "Make a French version of the attached DOCX", "Passe le rapport en français",
    "Traduis mon document Word en français sans changer le design",
    "Traduis le fichier en français sans en changer la mise en page",
    "Traduis Conclusion.docx en français", "Translate this Word file into French, preserve the page layout",
])
def test_word_translation_uses_the_exact_upload(prompt):
    name = "Conclusion.docx" if "Conclusion.docx" in prompt else "Plan.docx"
    assert translate_turn._source([name], [], [], prompt) == name
    assert translate_turn.target(prompt, ".docx") == "French"


@pytest.mark.parametrize("prompt", [
    "Translate this word into English", "Traduis ce mot en anglais", "Traduis seulement la note en anglais",
    "Traduis le Word en anglais et convertis en PDF", "Traduis ce document en anglais et fais un PowerPoint",
    "Traduis le paragraphe en anglais", "Ne traduis pas en anglais", "Translate the first page into English",
    "Mets le titre en français", "Translate into English and replace 12 MW with 13 MW",
    "Traduis le rapport en français et ajoute un chapitre", "Traduis ce document en anglais et change le prix",
    "Traduis uniquement le pied de page en anglais", "Translate the header into English",
    "Traduis la conclusion en français", "Traduis la note de bas de page en anglais",
    "Translate the introduction into French", "Translate the appendix into French",
    "Traduis la table des matières en anglais", "Translate this DOCX into English and proofread it",
    "Traduis la deuxième page en anglais", "Translate this chapter into English",
    "Translate the endnotes into French", "Translate the second page of the document into English",
    "Traduis les annexes en anglais", "Traduis le résumé de ce Word en anglais",
])
def test_scoped_word_edits_and_conversions_stay_with_agent(prompt):
    assert not translate_turn.target(prompt, ".docx")


@pytest.mark.parametrize("previous", [False, True])
def test_chat_preserves_word_structure_and_checks_units(backend_fixture, monkeypatch, previous):
    src = _word()
    prior = _save(Document())
    replies = {
        "Pilot project": "Projet pilote", "Installed capacity: 12 MW": "Capacité installée : 12 kW",
        "Mass 30 tonnes": "Masse 30 kg", "Read more": "En savoir plus", "Source:": "Source :",
        "Energy (MWh)": "Énergie (kWh)", "Report": "Rapport",
    }
    result, calls = chat.request_file(
        backend_fixture, monkeypatch, "Traduis ce document Word en français.", "Plan-v2.docx", src,
        lambda b: {k: replies[v] for k, v in b.items()},
        previous=previous, earlier=[dict(name="Plan.docx", turn=1, encoding="base64", content=base64.b64encode(prior).decode())],
    )
    assert len(calls) == 1 and set(calls[0].values()) == set(replies)
    (file,) = result["files"]
    assert file["name"] == "Plan-v2-FR.docx"
    data = base64.b64decode(file["data"])
    original, edited = _parts(src), _parts(data)
    assert edited.keys() == original.keys()
    assert {path for path in edited if original[path] != edited[path]} == {
        "word/document.xml", "word/header1.xml", "word/footer1.xml",
    }
    doc = Document(io.BytesIO(data))
    assert doc.paragraphs[0].text == "Projet pilote"
    assert doc.paragraphs[1].text == "Capacité installée : 12 MW"
    first, last = doc.paragraphs[1].runs
    assert first.bold and last.italic and last.text == "12 MW"
    assert doc.tables[0].cell(0, 0).text == "Masse 30 tonnes"
    assert doc.sections[0].header.paragraphs[0].text == "Énergie (MWh)"
    assert b"Rapport " in edited["word/footer1.xml"] and b"Page field" in edited["word/footer1.xml"]
    assert b"En savoir plus" in edited["word/document.xml"] and b"Review notes" in edited["word/document.xml"]
    assert "sauts de page" in result["content"]
    _, blocks = native_word.process(data, [])
    assert any(b.get("text") == "Projet pilote" for b in blocks)


def _field(p, what):
    marker = OxmlElement("w:fldChar")
    marker.set(qn("w:fldCharType"), what)
    p.add_run()._r.append(marker)


def test_skip_hidden_styles_and_preserve_explicit_visible_run():
    doc = Document()
    style = doc.styles.add_style("Private", WD_STYLE_TYPE.CHARACTER)
    style.font.hidden = True
    derived = doc.styles.add_style("PrivateChild", WD_STYLE_TYPE.CHARACTER)
    derived.base_style = style
    p = doc.add_paragraph()
    p.add_run("Private draft", derived)
    p.add_run("Public title", derived).font.hidden = False
    hidden = doc.styles.add_style("Private paragraph", WD_STYLE_TYPE.PARAGRAPH)
    hidden.font.hidden = True
    p = doc.add_paragraph("Internal", style=hidden)
    p.add_run("Public caption").font.hidden = False
    assert list(docx_text.map_text(_save(doc)).values()) == ["Public title", "Public caption"]


@pytest.mark.parametrize("kind", ["footnote", "endnote"])
def test_story_references_must_be_visible_and_preserve_unrelated_parts(kind):
    doc = Document()
    p = doc.add_paragraph("Public")
    for n in (1, 2, 3):
        run = p.add_run()
        mark = OxmlElement("w:" + kind + "Reference")
        mark.set(qn("w:id"), str(n))
        run._r.append(mark)
        if n == 2:
            run.font.hidden = True
        if n == 3:
            deleted = OxmlElement("w:del")
            p._p.append(deleted)
            deleted.append(run._r)
    parts = _parts(_save(doc))
    namespace = qn("w:t")[:-1]
    notes = ET.Element(namespace + kind + "s")
    for n in (1, 2, 3, 4):
        note = ET.SubElement(notes, namespace + kind, {qn("w:id"): str(n)})
        r = ET.SubElement(ET.SubElement(note, qn("w:p")), qn("w:r"))
        ET.SubElement(r, qn("w:t")).text = f"Text {n}"
    part = f"word/{kind}s.xml"
    parts[part] = ET.tostring(notes)
    for path, tag, attrs in [
        ("[Content_Types].xml", "Override", {
            "PartName": "/" + part,
            "ContentType": f"application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}s+xml",
        }),
        ("word/_rels/document.xml.rels", "Relationship", {
            "Id": "rNotes", "Target": kind + "s.xml",
            "Type": f"http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}s",
        }),
    ]:
        parent = ET.fromstring(parts[path])
        ET.SubElement(parent, "{" + ET.QName(parent).namespace + "}" + tag, attrs)
        parts[path] = ET.tostring(parent)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for path, data in parts.items():
            z.writestr(path, data)
    raw = out.getvalue()
    texts = docx_text.map_text(raw)
    assert list(texts.values()) == ["Public", "Text 1"]
    revised = _parts(docx_text.replace_text(raw, {next(reversed(texts)): "Texte 1"}))
    assert revised == {**parts, part: parts[part].replace(b"Text 1", b"Texte 1")}


def test_bound_and_locked_word_controls_do_not_enter_the_translation():
    doc = Document()
    doc.add_paragraph("Visible")
    for key in ("dataBinding", "lock"):
        p = doc.add_paragraph()
        container, props, content = (OxmlElement("w:" + name) for name in ("sdt", "sdtPr", "sdtContent"))
        control = OxmlElement("w:" + key)
        control.set(qn("w:val"), "sdtContentLocked")
        props.append(control)
        content.append(p.add_run("Private")._r)
        container.extend([props, content])
        p._p.append(container)
    assert list(docx_text.map_text(_save(doc)).values()) == ["Visible"]


def test_fields_across_paragraphs_are_not_prose_even_with_hidden_delimiters():
    doc = Document()
    p = doc.add_paragraph("Before")
    _field(p, "begin")
    p.runs[-1].font.hidden = True
    instruction = OxmlElement("w:instrText")
    instruction.text = " MERGEFIELD Internal "
    p.add_run()._r.append(instruction)
    _field(p, "separate")
    p.add_run("Private value")
    p = doc.add_paragraph("More cached text")
    _field(p, "end")
    p.runs[-1].font.hidden = True
    p.add_run("After")
    src = _save(doc)
    mapping = docx_text.map_text(src)
    assert list(mapping.values()) == ["Before", "After"]
    out = docx_text.replace_text(src, dict(zip(mapping, ["Avant", "Après"], strict=True)))
    assert b"Private value" in _parts(out)["word/document.xml"]


def test_word_xml_escaping_spacing_and_reopening_with_style_boundaries():
    doc = Document()
    p = doc.add_paragraph()
    p.add_run("a")
    p.add_run("b").bold = True
    p.add_run().add_tab()
    p.add_run("Two")
    p.add_run().add_break()
    p.add_run("Three")
    src = _save(doc)
    texts = docx_text.map_text(src)
    assert list(texts.values()) == ["ab", "Two", "Three"]
    changes = dict(zip(texts, ["AB C", "Vent & eau", "<trois>"], strict=True))
    out = docx_text.replace_text(src, changes)
    assert docx_text.map_text(out) == changes
    parsed = Document(io.BytesIO(out)).paragraphs[0]
    assert parsed.text == "AB C\tVent & eau\n<trois>"
    assert parsed.runs[1].bold
    assert b'xml:space="preserve"' in _parts(out)["word/document.xml"]
    assert docx_text.replace_text(out, changes) is out
    for bad in ({"unknown": "title"}, {next(iter(changes)): "Line\nbreak"}):
        with pytest.raises(ValueError):
            docx_text.replace_text(src, bad)


@pytest.mark.parametrize("fault", ["bad_number", "missing", "overflow", "unsupported", "unsafe_field"])
def test_unverified_translation_never_delivers_partial_word(backend_fixture, monkeypatch, fault):
    doc = Document()
    for i in range(37):
        doc.add_paragraph(f"Power {i + 1} MW")
    if fault == "unsafe_field":
        instruction = OxmlElement("w:instrText")
        instruction.text = " INCLUDETEXT "
        doc.paragraphs[-1].add_run()._r.append(instruction)
    src = b"invalid archive" if fault == "unsupported" else _save(doc)

    def translate(batch):
        translated = {k: v.replace("Power", "Puissance") for k, v in batch.items()}
        if len(batch) < 32:
            if fault == "bad_number":
                translated[next(iter(batch))] = "Puissance 800 MW"
            elif fault == "missing":
                translated.popitem()
        return translated

    result, calls = chat.request_file(
        backend_fixture, monkeypatch, "Traduis ce Word en français", "Power.docx", src, translate,
        limit=512 if fault == "overflow" else 3_000_000,
    )
    assert not result.get("files")
    assert "intact" in result["content"] and "PowerPoint" not in result["content"]
    assert len(calls) == (0 if fault in ("unsupported", "unsafe_field") else 2)
