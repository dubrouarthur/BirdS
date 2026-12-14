"""Native pagination must survive an ordinary save and reopen in Word."""

import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Pt
from openpyxl import load_workbook

from birds.canvas import birddoc


@pytest.mark.parametrize("count,cols", [(90, 3), (160, 3), (60, 8)])
def test_native_appendix_uses_available_cells_and_keeps_every_record(tmp_path, count, cols):
    d = birddoc.Doc("Maintenance du réseau de bibliothèques", kind="memo", folder=tmp_path)
    header = ["Site"] + [f"Lot {i}" for i in range(cols - 2)] + ["Coût (€)"]
    data = [[f"Atelier {i:03d}"] + ["Diagnostic"] * (cols - 2) + [350] for i in range(1, count + 1)]
    d.table(header, data, title="Calendrier des contrôles", total=True)
    table, = Document(d.save()).tables
    assert len(table.rows) == count + 2
    assert table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
    assert [row.cells[0].text for row in table.rows[1:-1]] == [r[0] for r in data]
    assert table.rows[-1].cells[-1].text.replace("\u202f", "") == str(count * 350)


def test_oversize_table_is_rejected_without_writing_a_truncated_document(tmp_path):
    d = birddoc.Doc("Annexe", kind="memo", folder=tmp_path)
    d.table(["Site", "Action", "Montant"], [[i, "Contrôle", 350] for i in range(161)])
    with pytest.raises(birddoc.DocError, match="161 rows, at most 160 for 3 columns"):
        d.save()
    assert not list(tmp_path.glob("*.docx"))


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


@pytest.mark.parametrize("numbered", [False, True])
def test_long_native_lists_and_timeline_keep_all_content_and_sources(tmp_path, numbered):
    d = birddoc.Doc("Évolution des transports régionaux", kind="memo", folder=tmp_path)
    d.heading("Les mesures en faveur des déplacements dans les villes et les communes rurales sur toute la période")
    line = "Les associations des usagers du secteur participent au diagnostic des besoins de mobilité."
    paragraph = " ".join([line] * 16)
    d.para(paragraph)
    items = [(f"Zone {n:02d}", " ".join([line] * 4)) for n in range(1, 26)]
    events = [(str(year), f"Ouverture du site {year}.") for year in range(1980, 2026)]
    d.bullets(items, numbered=numbered, source="Enquête annuelle")
    d.timeline(events, source="Archives de la région")
    doc = Document(d.save())
    assert paragraph in [p.text for p in doc.paragraphs]
    style = "List Number" if numbered else "List Bullet"
    entries = [p for p in doc.paragraphs if p.style.name == style]
    assert [p.text for p in entries] == [f"{label} — {text}" for label, text in items]
    assert all(p.runs[0].bold for p in entries)
    table, = doc.tables
    assert [(r.cells[0].text, r.cells[1].text) for r in table.rows] == events
    assert all(r._tr.xpath("./w:trPr/w:cantSplit") for r in table.rows)
    assert not table._tbl.xpath(".//w:br[@w:type='page']")
    assert any("Enquête annuelle" in p.text for p in doc.paragraphs)
    assert any("Archives de la région" in p.text for p in doc.paragraphs)
    blocks = json.loads((tmp_path / "doc.json").read_text())["blocks"]
    assert blocks[-2]["items"] == [f"{label} {text}" for label, text in items]
    assert blocks[-1]["text"].endswith(events[-1][1])


@pytest.mark.parametrize("n,widths", [(1, [1]), (5, [3, 2]), (6, [3, 3]), (9, [3, 3, 3])])
def test_more_figures_use_balanced_native_rows_with_one_attribution(tmp_path, n, widths):
    d = birddoc.Doc("Suivi du parc", kind="memo", folder=tmp_path)
    items = [(str(index), "abonnés", f"Zone {index}") for index in range(1, n + 1)]
    d.kpis(items, source="Synthèse des adhésions")
    doc = Document(d.save())
    assert [len(t.columns) for t in doc.tables] == widths
    assert all(t.rows[0]._tr.xpath("./w:trPr/w:cantSplit") for t in doc.tables)
    source = next(p for p in doc.paragraphs if "Synthèse des adhésions" in p.text)
    assert source.paragraph_format.keep_with_next and source._p.getnext() == doc.tables[0]._tbl
    assert [cell.text for t in doc.tables for cell in t.rows[0].cells] == ["\n".join(item) for item in items]
    assert sum("Synthèse des adhésions" in p.text for p in doc.paragraphs) == 1
    assert len(json.loads((tmp_path / "doc.json").read_text())["blocks"]) == 1


@pytest.mark.parametrize(("cite", "links"), [("", {0, 3}), ("Registre", {0, 3, 4})])
def test_lists_and_timelines_keep_pairs_and_source_but_allow_middle_breaks(tmp_path, cite, links):
    d = birddoc.Doc("Parcours", kind="memo", folder=tmp_path)
    events = [(str(i), f"Atelier {i}") for i in range(5)]
    d.timeline(events, source=cite)
    d.bullets(events, source=cite)
    doc = Document(d.save())
    assert _links(doc.tables[0]) == links
    entries = [p for p in doc.paragraphs if p.style.name == "List Bullet"]
    assert {i for i, p in enumerate(entries) if p.paragraph_format.keep_with_next} == links
    if cite:
        assert doc.paragraphs[-1].paragraph_format.keep_together
        assert not doc.paragraphs[-1].paragraph_format.keep_with_next


@pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("pdftotext"), reason="requires Writer and Poppler")
def test_short_blocks_and_attributions_render_on_one_page_each(tmp_path):
    d = birddoc.Doc("Bibliothèques", kind="memo", folder=tmp_path)
    d.para("Préparation des ouvertures.")
    cases = []
    for kind in ("box", "kpi", "quote", "list", "timeline", "single"):
        for space in (30, 48, 66, 75):
            # Vary remaining space without depending on the exact width of an installed font.
            p = d.doc.add_paragraph("Préparatifs")
            p.paragraph_format.page_break_before = True
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = Pt(722 - space)
            a, b, c = (f"{prefix}{kind}{space}" for prefix in ("Alpha", "Bravo", "Charlie"))
            cases.append((a, b, c))
            if kind == "box":
                d.callout(f"{b} Les bibliothécaires assurent la réception des ouvrages avant l’ouverture. {c}", title=a)
            elif kind == "kpi":
                d.kpis([("3750", a, b), ("38", "Sites ouverts", "Pour les lecteurs")], source=c)
            elif kind == "quote":
                d.quote(f"{a} Le réseau mutualise ses collections.", author=b, source=c)
            elif kind == "list":
                d.bullets([a, b], source=c)
            else:
                d.timeline([(a, b)] if kind == "single" else [("Avril", a), ("Mai", b)], source=c)
    src = Path(d.save())
    subprocess.run(["soffice", "--headless", "--norestore", f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}",
                    "--convert-to", "pdf", "--outdir", str(tmp_path), str(src)], timeout=45, capture_output=True, check=True)
    pages = subprocess.check_output(["pdftotext", "-layout", str(src.with_suffix(".pdf")), "-"],
                                    text=True, timeout=10).split("\f")
    for words in cases:
        assert all(sum(page.count(w) for page in pages) == 1 for w in words), words
        assert any(all(w in page for w in words) for page in pages), words


def test_long_blocks_can_span_pages_without_losing_text_or_forcing_a_new_page(tmp_path):
    d = birddoc.Doc("Bibliothèques", kind="memo", folder=tmp_path)
    lines = "\n".join(f"Annexe {i}" for i in range(110))
    d.callout(lines, title="Travaux")
    d.kpis([("3750", "Livres", lines)], source="Inventaire")
    d.timeline([("Avril", lines)], source="Calendrier")
    doc = Document(d.save())
    assert len(doc.tables) == 3
    for table in doc.tables:
        assert not table.rows[0]._tr.xpath("./w:trPr/w:cantSplit")
        assert table.rows[0].cells[-1].text.endswith(lines)
    assert not doc.tables[0].cell(0, 0).paragraphs[0].paragraph_format.keep_with_next


def test_native_chart_keeps_a_whole_two_year_series(tmp_path):
    d = birddoc.Doc("Fréquentation", kind="memo", folder=tmp_path)
    months = [f"{m:02d}/{y}" for y in (2024, 2025) for m in range(1, 13)]
    visits = list(range(100, 124))
    d.chart("line", months, {"Visites": visits})
    with zipfile.ZipFile(d.save()) as z:
        data = z.read("word/embeddings/Microsoft_Excel_Sheet1.xlsx")
    sheet = load_workbook(io.BytesIO(data), data_only=True).active
    assert list(sheet.values)[1:] == list(zip(months, visits, strict=True))


@pytest.mark.parametrize("kind", ["timeline", "bullets", "kpis"])
def test_oversize_generated_sections_do_not_write_partial_outputs(tmp_path, kind):
    d = birddoc.Doc("Suivi du parc", kind="memo", folder=tmp_path)
    getattr(d, kind)((str(i), f"Site {i}") for i in range(500))
    with pytest.raises(birddoc.DocError, match=kind):
        d.save()
    assert not list(tmp_path.iterdir())


def test_long_content_is_still_checked_in_full(tmp_path):
    d = birddoc.Doc("Projet", kind="memo", folder=tmp_path)
    d.bullets([f"Contrôle {i}" for i in range(20)] + ["Dépenses à compléter"])
    with pytest.raises(birddoc.DocError, match="placeholder"):
        d.save()
    with pytest.raises(birddoc.DocError, match="character budget"):
        d.para("x" * birddoc.MAX["text_chars"])
    assert not list(tmp_path.iterdir())


def test_short_contents_has_two_real_targets_and_page_fields(tmp_path):
    d = birddoc.Doc("Guide", folder=tmp_path)
    d.toc()
    for title in ["Avant le départ", "Au retour"]:
        d.heading(title)
        d.para("Vérifier les réservations.")
    doc = Document(d.save())
    assert len(doc.element.body.xpath(".//w:hyperlink")) == 2
    assert len(doc.element.body.xpath(".//w:instrText[contains(., 'PAGEREF')]")) == 2
    blank = birddoc.Doc("Guide", folder=tmp_path)
    blank.toc()
    blank.para("Vérifier les réservations.")
    with pytest.raises(birddoc.DocError, match="no headings"):
        blank.save()


def test_long_cover_letter_and_cv_sections_keep_the_last_entry(tmp_path):
    report = birddoc.Doc("Présentation", folder=tmp_path)
    report.cover(facts=[(f"Site {i}", f"Adresse {i}") for i in range(1, 8)])
    report.para("Regroupement de sept agences.")
    assert any("Adresse 7" in p.text for p in Document(report.save()).paragraphs)
    letter = birddoc.Doc("Lettre", kind="letter", folder=tmp_path)
    letter.letter(["Société"], ["Commune"], "Demande de rendez-vous", [f"Point {i}" for i in range(1, 9)])
    assert any("Point 8" in p.text for p in Document(letter.save()).paragraphs)
    cv = birddoc.Doc("Candidature", kind="cv", folder=tmp_path)
    cv.cv_header("Camille", "Analyste", ["Lyon"])
    cv.cv_side("Outils", [f"Logiciel {i}" for i in range(1, 14)])
    cv.cv_entry("Recherche", bullets=[f"Mission {i}" for i in range(1, 7)])
    left, right = Document(cv.save()).tables[0].rows[0].cells
    assert "Logiciel 13" in left.text and "Mission 6" in right.text
