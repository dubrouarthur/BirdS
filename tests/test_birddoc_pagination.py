"""Native table pagination must survive an ordinary save and reopen in Word."""

import pytest
from docx import Document

from birds.canvas import birddoc


def _links(table):
    indices = set()
    for i, row in enumerate(table.rows):
        links = {bool(cell.paragraphs[0].paragraph_format.keep_with_next) for cell in row.cells}
        assert len(links) == 1
        if True in links:
            indices.add(i)
    return indices


@pytest.mark.parametrize("kind", ["report", "memo"])
def test_wide_budget_repeats_its_header_and_keeps_totals_with_context(tmp_path, kind):
    d = birddoc.Doc("Rénovation des écoles", kind=kind, folder=tmp_path)
    d.heading("Les interventions prévues")
    data = [[f"École {i}", "Réfection du préau", 1250] for i in range(1, 31)]
    d.table(["Site", "Travaux", "Montant (€)"], data, title="Budget", total=True, source="Plan pluriannuel")
    d.heading("Les prochaines étapes")
    d.para("Les directions valident le calendrier.")
    doc = Document(d.save())
    table, = doc.tables
    assert len(table.rows) == 32
    assert table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
    assert all(row._tr.xpath("./w:trPr/w:cantSplit") for row in table.rows)
    assert _links(table) == {0, 1, 29, 30, 31}
    assert [c.text for c in table.rows[-1].cells] == ["Total", "", "37 500"]
    assert doc.styles["Caption"].paragraph_format.keep_with_next
    source, = [p for p in doc.paragraphs if "Plan pluriannuel" in p.text]
    assert source.paragraph_format.keep_together
    assert not source.paragraph_format.keep_with_next
    assert not table._tbl.xpath(".//w:br[@w:type='page']")


@pytest.mark.parametrize("count,total,note,links", [
    (1, False, "", {0}),
    (1, False, "Données internes", {0, 1}),
    (1, True, "", {0, 1}),
    (2, True, "Montants hors taxes", {0, 1, 2, 3}),
    (8, False, "", {0, 1, 7}),
    (8, True, "", {0, 1, 7, 8}),
    (8, False, "Montants hors taxes", {0, 1, 7, 8}),
])
def test_last_row_only_follows_existing_totals_or_notes(tmp_path, count, total, note, links):
    d = birddoc.Doc("Les ventes", kind="memo", folder=tmp_path)
    d.table(["Lieu", "Montant"], [[f"Site {i}", i] for i in range(1, count + 1)], total=total, note=note)
    d.para("Le bilan est définitif.")
    assert _links(Document(d.save()).tables[0]) == links


def test_replaying_the_first_word_layout_keeps_its_pagination(tmp_path, monkeypatch):
    monkeypatch.setattr(birddoc, "WORD_LAYOUT", 1)
    d = birddoc.Doc("Les ventes", kind="report", folder=tmp_path)
    d.table(["Lieu", "Montant"], [["Lyon", 150], ["Paris", 250]], total=True, source="Caisse")
    assert not _links(Document(d.save()).tables[0])
