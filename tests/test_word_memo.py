"""Short briefs made by the chat should open on their decision, including a budget table."""

import pytest
from docx import Document
from docx.oxml.ns import qn

from birds.harness import office
from birds.harness.config import Config, Context
from birds.harness.guard import ToolError
from birds.harness.tools.files import make_document


def _note(tmp_path, budget, *, lang="fr", **options):
    ctx = Context(config=Config(workspace=tmp_path), http=None, lang=lang)
    sections = [
        {"heading": "Décision demandée", "content": "Financer une expérimentation de trois mois."},
        {"heading": "Périmètre", "content": "Les magasins de Nantes participent au test."},
        {"heading": "Budget", "content": budget},
        {"heading": "Calendrier", "content": "Ouverture le 4 janvier."},
        {"heading": "Suivi", "content": "L’équipe présentera les résultats au comité en avril."},
    ]
    make_document({"title": "Remboursements", "sections": sections, "_media": [], **options}, ctx)
    doc = Document(tmp_path / ctx.files[0])
    return doc, [b["k"] for b in ctx.step_info["preview"]["blocks"]]


@pytest.mark.parametrize("budget", [
    "| Poste | Budget HT |\n|---|---|\n| Logiciel | 9 600 € |\n| Formation | 4 800 € |\n| Total | 14 400 € |",
    "Poste\tBudget HT\nLogiciel\t9 600 €\nFormation\t4 800 €\nTotal\t14 400 €",
])
def test_short_budget_opens_on_the_decision_in_word_and_chat(tmp_path, budget):
    doc, blocks = _note(tmp_path, budget)
    assert not {"pb", "toc", "toch"} & set(blocks)
    assert blocks[:4] == ["title", "subtitle", "h", "p"] and blocks.count("table") == 1
    assert "TOC " not in doc.element.xml and not doc.element.xpath('//w:br[@w:type="page"]')
    assert doc.paragraphs[2].text == "Décision demandée"
    assert sum(p.style.name == "Heading 1" for p in doc.paragraphs) == 5
    table, = doc.tables
    assert table.cell(3, 1).text == "14 400 €"
    assert table.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
    assert all(r._tr.trPr.find(qn("w:cantSplit")) is not None for r in table.rows)
    assert all(c.paragraphs[0].paragraph_format.keep_with_next for c in table.rows[-2].cells)
    assert all(not c.paragraphs[0].paragraph_format.keep_with_next for c in table.rows[-1].cells)


def test_small_note_honours_explicit_contents_and_literal_pipe_is_not_a_figure(tmp_path):
    doc, blocks = _note(tmp_path, "Nantes | Rennes")
    assert not doc.tables and "toc" not in blocks
    doc, blocks = _note(tmp_path, "Nantes | Rennes", toc=True, lang="en")
    assert "toc" in blocks and "TOC " in doc.element.xml
    assert any(p.text == "Contents" for p in doc.paragraphs)


def test_large_table_keeps_navigation_when_it_contains_few_words(tmp_path):
    table = "Centre\tCode\n" + "\n".join(f"Site {i}\tN{i:02d}" for i in range(90))
    doc, blocks = _note(tmp_path, table)
    assert "toc" in blocks and "TOC " in doc.element.xml
    assert len(doc.tables[0].rows) == 91
    doc, blocks = _note(tmp_path, table, toc=False)
    assert "toc" not in blocks and "TOC " not in doc.element.xml


def _register(count):
    return "Site\tCode\tLot\n" + "\n".join(f"Site {i}\tN{i:03d}\tPhase 2" for i in range(1, count + 1))


def test_chat_word_appendix_keeps_every_record_and_correct_preview_count(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path), http=None, lang="fr")
    make_document({"title": "Registre", "sections": [{"heading": "Sites", "content": _register(500)}],
                   "_media": []}, ctx)
    table, = Document(tmp_path / ctx.files[0]).tables
    assert len(table.rows) == 501 and table.cell(500, 1).text == "N500"
    assert table.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
    assert not table.rows[250].cells[0].paragraphs[0].paragraph_format.keep_with_next
    preview, = [b for b in ctx.step_info["preview"]["blocks"] if b["k"] == "table"]
    assert len(preview["rows"]) + preview["more"] == 501


def test_oversized_table_never_silently_truncates_generation_or_answer_export(tmp_path):
    big = _register(600)
    with pytest.raises(ToolError, match=r"601 rows.*533.*3 columns.*[Ss]plit"):
        _note(tmp_path, big)
    assert not list(tmp_path.rglob("*.docx"))
    path = tmp_path / "answer.docx"
    office.docx_from_markdown(path, "Registre", big)
    doc = Document(path)
    assert not doc.tables and doc.paragraphs[-1].text == big
    assert len(doc.paragraphs[-1].paragraph_format.tab_stops) == 2
