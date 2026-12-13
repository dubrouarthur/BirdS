"""Agent edits must preserve Word links in place, without linking new surrounding words."""

import io

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from birds.canvas import officemap
from birds.harness.office_doc import _bookmark, link

REPORT = "https://example.invalid/report"


def _edit(doc, text, target="p1"):
    source = io.BytesIO()
    doc.save(source)
    data, log = officemap.apply(source.getvalue(), "report.docx", [{"op": "set_text", "id": target, "text": text}])
    assert data and log == [f"set_text {target}"], log
    return Document(io.BytesIO(data))


@pytest.mark.parametrize("target", ["p1", "t1.r1.c1", "hdr1.p1", "ftr1.p1"])
def test_agent_keeps_the_native_link_and_each_run_style_while_correcting_both_sides(target):
    def paragraph(doc):
        if target == "p1":
            return doc.paragraphs[0]
        if target.startswith("t"):
            return doc.tables[0].cell(0, 0).paragraphs[0]
        part = doc.sections[0].header if target.startswith("hdr") else doc.sections[0].footer
        return part.paragraphs[0]

    doc = Document()
    doc.add_paragraph()
    doc.add_table(rows=1, cols=1)
    p = paragraph(doc)
    p.add_run("Consultez ").bold = True
    link(p, REPORT, "le bilan ", color="245C96")
    suffix = p.add_run("annuel")
    suffix.italic = True
    p.hyperlinks[0]._element.append(suffix._r)
    p.add_run(" avant lundi.").underline = True
    _bookmark(p, "Bilan", 7)
    original = p.hyperlinks[0]._element.xml
    text = "Lisez aussi le bilan annuel avant jeudi."
    reopened = paragraph(_edit(doc, text, target))
    assert reopened.text == text
    assert [(h.address, h.text) for h in reopened.hyperlinks] == [(REPORT, "le bilan annuel")]
    assert reopened.hyperlinks[0]._element.xml == original
    assert reopened.runs[0].bold and reopened.runs[-1].underline
    assert len(reopened._p.xpath("w:bookmarkStart")) == len(reopened._p.xpath("w:bookmarkEnd")) == 1


@pytest.mark.parametrize("text", ["Read the report", "the report today", "See\nthe report\tplease"])
def test_new_prefix_or_suffix_does_not_extend_a_link_that_filled_the_paragraph(text):
    doc = Document()
    link(doc.add_paragraph(), REPORT, "the report")
    p = _edit(doc, text).paragraphs[0]
    assert p.text == text
    assert [(h.address, h.text) for h in p.hyperlinks] == [(REPORT, "the report")]


def test_insert_between_two_adjacent_links_keeps_external_target_and_internal_bookmark():
    doc = Document()
    p = doc.add_paragraph()
    link(p, REPORT, "Rapport")
    local = OxmlElement("w:hyperlink")
    local.set(qn("w:anchor"), "Annexe")
    local.append(p.add_run("Annexe")._r)
    p._p.append(local)
    _bookmark(doc.add_paragraph("Données"), "Annexe", 1)
    text = "Rapport et Annexe"
    p = _edit(doc, text).paragraphs[0]
    assert p.text == text
    assert [(h.text, h.url, h.fragment) for h in p.hyperlinks] == [("Rapport", REPORT, ""), ("Annexe", "", "Annexe")]
    assert [r.text for r in p.runs] == [" et "]


def test_repeated_label_does_not_capture_plain_text_or_swap_targets():
    doc = Document()
    p = doc.add_paragraph("Report A: ")
    link(p, REPORT, "details")
    p.add_run(". Report B: ")
    link(p, REPORT + "/2", "details")
    p.add_run(". Other details.")
    text = "Report A: details. Report B: details. All details."
    p = _edit(doc, text).paragraphs[0]
    assert p.text == text
    assert [(h.address, h.text) for h in p.hyperlinks] == [(REPORT, "details"), (REPORT + "/2", "details")]


def test_rewrite_drops_only_removed_links_including_unused_relationships():
    doc = Document()
    p = doc.add_paragraph("Use ")
    link(p, REPORT, "Report")
    p.add_run(" or ")
    link(p, REPORT + "/old", "Archive")
    p.add_run(" and ")
    link(p, REPORT, "PDF")
    doc = _edit(doc, "Open Report.")
    p = doc.paragraphs[0]
    assert p.text == "Open Report."
    assert [(h.address, h.text) for h in p.hyperlinks] == [(REPORT, "Report")]
    assert [rel.target_ref for rel in doc.part.rels.values() if rel.reltype == RT.HYPERLINK] == [REPORT]
    doc = _edit(doc, "Completely unrelated.")
    assert not doc.paragraphs[0].hyperlinks
    assert not any(rel.reltype == RT.HYPERLINK for rel in doc.part.rels.values())


@pytest.mark.parametrize("heading", ["Total", "Bilan\nTotal"])
def test_cell_preserves_its_distinct_paragraphs_and_the_link_in_the_second(heading):
    doc = Document()
    cell = doc.add_table(rows=1, cols=1).cell(0, 0)
    cell.text = heading + " 2025"
    link(cell.add_paragraph("Source "), REPORT, "Report")
    text = heading + " 2026\nSource Report"
    cell = _edit(doc, text, "t1.r1.c1").tables[0].cell(0, 0)
    assert cell.text == text
    assert [p.text for p in cell.paragraphs] == [heading + " 2026", "Source Report"]
    assert cell.paragraphs[1].hyperlinks[0].address == REPORT


def test_link_is_not_transferred_to_an_unrelated_longer_word():
    doc = Document()
    link(doc.add_paragraph("See "), REPORT, "AI")
    p = _edit(doc, "See RAIL").paragraphs[0]
    assert p.text == "See RAIL"
    assert not p.hyperlinks


def test_a_standalone_label_can_still_be_renamed():
    doc = Document()
    link(doc.add_paragraph(), REPORT, "Report")
    p = _edit(doc, "Reports").paragraphs[0]
    assert [(h.address, h.text) for h in p.hyperlinks] == [(REPORT, "Reports")]


def test_distant_corrections_in_a_long_repetitive_paragraph():
    doc = Document()
    repeated = "travaux " * 200
    p = doc.add_paragraph("2025 " + repeated)
    link(p, REPORT, "bilan annuel")
    p.add_run(" " + repeated + "31 mai").bold = True
    text = "2026 " + repeated + "bilan annuel " + repeated + "30 juin"
    p = _edit(doc, text).paragraphs[0]
    assert p.text == text and p.runs[-1].bold
    assert [(h.text, h.address) for h in p.hyperlinks] == [("bilan annuel", REPORT)]
