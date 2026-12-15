"""make_word / make_excel (birds/harness/doccode.py): a new Word document or Excel workbook written as native code,
run on a real local Bird Runner (as tests/test_deckcode.py), rendered by LibreOffice and checked (docrender.py),
delivered with its rendered pages as the chat's preview (and its PDF when asked), its script inside the file; a
follow-up makes the next version of the same file. The agent sees one tool for a new document, one for a workbook."""

import io
import json
import os
import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest
from docx import Document

from birds.harness import agentfirst, doccode, docrender, guard, toolresult
from birds.harness.config import Config, Context
from tests.fixtures.local_runner import office_runner

cfg = office_runner
LO = pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("pdftoppm"), reason="LibreOffice is not here")

WORD = """from birddoc import Doc
d = Doc("Note de rentrée", subtitle="Ce qui change en septembre", kind="memo", theme="forest")
d.cover(kicker="Collège des Tilleuls", facts=[("Date", "{{Date}}"), ("Rédigé par", "{{Nom du principal}}")])
d.toc()
d.heading("Les horaires", 1)
d.para("Les cours commencent à **8 h 15** et finissent à 16 h 45. La pause de midi dure une heure et demie.")
d.page_break()
d.heading("La cantine", 1)
d.table(["Jour", "Service"], [["Lundi", "Self"], ["Mardi", "Self"], ["Jeudi", "Repas à thème"]], title="Les services")
d.page_break()
d.heading("Les clubs", 1)
d.bullets(["Théâtre le mardi", "Robotique le jeudi", ("Chorale", "le vendredi midi")])
d.callout("Les inscriptions aux clubs ferment le 20 septembre.", kind="key", title="À retenir")
d.save()
"""

EXCEL = """from birdsheet import Book
b = Book("Suivi des dépenses d'un club", theme="corporate")
r = b.sheet("Synthèse", title="Le club en un coup d'œil")
b.inputs("Hypothèses", [("cotisation", "Cotisation annuelle", 45, "eur", "exemple à remplacer"),
                        ("membres", "Nombre de membres", 60, "int")])
s = b.sheet("Dépenses", title="Dépenses par trimestre", note="Montants en euros")
s.table("Depenses", ["Trimestre", "Matériel", "Déplacements", "Total"],
        [[t, m, d, "=[Matériel]+[Déplacements]"] for t, m, d in (("T1", 300, 120), ("T2", 450, 200),
                                                                   ("T3", 150, 380), ("T4", 600, 90))],
        formats={"Matériel": "eur", "Déplacements": "eur", "Total": "eur"}, total=True)
s.chart("column", "Depenses", x="Trimestre", y=["Matériel", "Déplacements"], title="Le matériel pèse le plus")
r.kpis([("Recettes", "=cotisation*membres", "eur"), ("Dépenses", "=SUM(Depenses[Total])", "eur"),
        ("Solde", "=cotisation*membres-SUM(Depenses[Total])", "eur")])
b.save()
"""


class _Run:
    lang = "fr"


def _ctx(cfg, tmp_path, request="Fais une note de rentrée pour les parents"):
    c = Config(workspace=tmp_path, audit_file=None, runner_url=cfg.runner_url, runner_token=cfg.runner_token)
    ctx = Context(config=c, http=None)
    ctx.request = request
    ctx.agent_first = True
    return ctx


# ---------------------------------------------------------------- the script's checks


def test_the_check_allows_the_library_and_refuses_the_rest():
    assert doccode.check(WORD, "docx") == [] and doccode.check(EXCEL, "xlsx") == []
    assert any("import os" in p for p in doccode.check("import os\n" + WORD, "docx"))
    assert any("import openpyxl" in p for p in doccode.check("import openpyxl\n" + WORD, "docx"))
    assert any("import docx" in p for p in doccode.check("import docx\n" + EXCEL, "xlsx"))
    assert doccode.check("import docx\n" + WORD, "docx") == []  # python-docx itself, under the library
    assert any("open()" in p for p in doccode.check(WORD + "open('x')\n", "docx"))
    assert any("__class__" in p for p in doccode.check(WORD + "().__class__\n", "docx"))
    assert any("save()" in p for p in doccode.check("from birddoc import Doc\nd = Doc('x')\n", "docx"))
    assert any("syntax" in p for p in doccode.check("d = (", "docx"))


def test_error_of_keeps_the_librarys_message():
    err = 'Traceback…\n  File "<string>", line 4\nbirddoc.DocError: block 3 (table): a table needs rows\nDoc: empty'
    assert doccode.error_of(err, "docx") == "block 3 (table): a table needs rows\nDoc: empty"
    assert doccode.error_of("birdsheet.BookError: Ventes!D5: « x »", "xlsx") == "Ventes!D5: « x »"


def test_the_script_rides_inside_both_files_and_their_fingerprint_holds(tmp_path):
    from birds.canvas.birddoc import Doc
    from birds.canvas.birdsheet import Book

    d = Doc("Note", kind="memo", folder=str(tmp_path))
    d.heading("Un", 1)
    d.para("Une phrase.")
    raw = Path(d.save()).read_bytes()
    data = doccode.embed(raw, WORD, {"title": "Note"}, "docx")
    assert doccode.embedded(data) == (WORD, {"title": "Note"})
    assert doccode.fingerprint(data) == doccode.fingerprint(raw)  # the script part is not « the file »
    assert Document(io.BytesIO(data)).paragraphs  # still a document python-docx (and Word) opens
    b = Book("Suivi", folder=str(tmp_path))
    b.sheet("Feuille", title="Suivi").table("Lignes", ["Mois", "Montant"], [["Janvier", 10], ["Février", 12]])
    raw = Path(b.save()).read_bytes()
    data = doccode.embed(raw, EXCEL, {"title": "Suivi"}, "xlsx")
    assert doccode.embedded(data)[0] == EXCEL and doccode.fingerprint(data) == doccode.fingerprint(raw)
    assert openpyxl.load_workbook(io.BytesIO(data)).sheetnames == ["Feuille"]
    assert doccode.embedded(raw) is None


def test_a_part_fetched_from_outside_is_refused(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/_rels/document.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
                   '2006/relationships"><Relationship Id="r1" Type="http://x/image" Target="\\\\srv\\a.png" '
                   'TargetMode="External"/><Relationship Id="r2" Type="http://x/hyperlink" Target="file:///etc" '
                   'TargetMode="External"/><Relationship Id="r3" Type="http://x/oleObject" Target="e.bin"/>'
                   '</Relationships>')  # fmt: skip
    text = "; ".join(doccode.package_problems(buf.getvalue(), "docx"))
    assert "linked from outside" in text and "only web" in text and "embedded oleObject" in text


# ---------------------------------------------------------------- the tool, on a real runner


@LO
@pytest.mark.parametrize("lang,request_text", [
    ("fr", "Crée seulement la page de garde de mon dossier."),
    ("en", "Make just a cover page for my report."),
])
def test_cover_only_when_requested_and_no_trailing_page(cfg, tmp_path, lang, request_text):
    code = 'from birddoc import Doc\nd = Doc("Orion", kind="memo", lang="' + lang + '")\nd.cover()\nd.save()'
    ctx = _ctx(cfg, tmp_path, request_text)
    ctx.lang = lang
    doccode.run(None, {"code": code, "pdf": True}, _Run(), ctx, "docx")
    assert ctx.step_info["document"]["pages"] == 1
    docx = tmp_path / ctx.files[0]
    assert "Orion" in [p.text for p in Document(docx).paragraphs]
    prior = docx.read_bytes()
    other = _ctx(cfg, tmp_path, "Rédige un rapport complet avec une page de garde.")
    with pytest.raises(guard.ToolError, match="empty"):
        doccode.run(None, {"code": code}, _Run(), other, "docx")
    assert not other.files and docx.read_bytes() == prior


@LO
def test_cover_edit_does_not_drop_the_body_or_prevent_standalone_export(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path, "Crée un rapport Word.")
    code = ('from birddoc import Doc\nd = Doc("Orion", kind="memo", lang="fr")\n'
            'd.cover()\nd.para("Corps à garder.")\nd.save()')
    doccode.run(None, {"code": code}, _Run(), ctx, "docx")
    first = tmp_path / ctx.files[0]
    original = first.read_bytes()
    change = {"path": first.name, "replace": [{"old": 'd.para("Corps à garder.")', "new": ""}]}
    edit = _ctx(cfg, tmp_path, "Modifie uniquement la page de garde.")
    with pytest.raises(guard.ToolError, match="body"):
        doccode.run(None, change, _Run(), edit, "docx")
    assert not edit.files and original == first.read_bytes()
    extract = _ctx(cfg, tmp_path, "Extrais uniquement la page de garde.")
    doccode.run(None, change, _Run(), extract, "docx")
    assert extract.files[0].endswith("-v2.docx") and original == first.read_bytes()
    translate = _ctx(cfg, tmp_path, "Translate to English, then export to PDF.")
    doccode.run(None, {"path": Path(extract.files[0]).name, "pdf": True,
                       "replace": [{"old": 'lang="fr"', "new": 'lang="en"'}]}, _Run(), translate, "docx")
    assert translate.files[0].endswith("-v3.docx") and translate.step_info["document"]["pages"] == 1
    assert len(translate.files) == 2 and original == first.read_bytes()
    # English month day, year regardless of the calendar date on the runner.
    cover = Document(tmp_path / translate.files[0])
    assert any(", " in p.text and p.text[-4:].isdigit() for p in cover.paragraphs)


@LO
def test_word_layout_repair_keeps_the_requested_pdf_in_sync(cfg, tmp_path):
    from pypdf import PdfReader

    ctx = _ctx(cfg, tmp_path, "Fais une note Word sur une seule page avec son PDF.")
    ctx.vision = True
    code = """from birddoc import Doc
d = Doc("Permanence de quartier", kind="memo", theme="forest")
d.heading("Accueil du samedi", 1)
d.para("La salle du parc ouvre le matin pour les inscriptions.")
d.page_break()
d.heading("Prochain rendez-vous", 1)
d.para("Rendez-vous provisoire au parc.")
d.save()
"""
    with pytest.raises(guard.ToolError, match="2 pages for a one-page brief"):
        doccode.run(None, {"code": code, "pdf": True}, _Run(), ctx, "docx")
    assert not ctx.files
    # Follow the automatic review's instruction to send only the exact replacements.
    result = doccode.run(None, {"replace": [
        {"old": "d.page_break()", "new": ""},
        {"old": "Rendez-vous provisoire au parc.", "new": "Retrouvez Nadia au kiosque le samedi."},
    ]}, _Run(), ctx, "docx")
    assert len(ctx.files) == 2
    native, pdf = [tmp_path / rel for rel in ctx.files]
    assert native.suffix == ".docx" and pdf.name == native.with_suffix(".pdf").name
    meta = ctx.step_info["document"]
    assert meta["pdf"] is True and meta["checked"] is True and pdf.name in result
    assert not ctx._doccode["docx"].get("pdf")  # no carry-over to the next independent document
    reader = PdfReader(pdf)
    preview = ctx.step_info["preview"]
    assert len(reader.pages) == preview["total"] == len(preview["pages"]) == 1
    _assert_rendered_pages(result, preview)
    for text in (" ".join(p.text for p in Document(native).paragraphs), reader.pages[0].extract_text(),
                 preview["pages"][0]["alt"]):
        assert "Nadia au kiosque" in " ".join(text.split()) and "provisoire" not in text


@LO
def test_word_review_checks_the_edited_page_of_an_existing_document(cfg, tmp_path):
    from pypdf import PdfReader

    ctx = _ctx(cfg, tmp_path, "Create a five-page Word bulletin.")
    ctx.lang = "en"
    notices = [("Welcome", "The park opens on Saturday."), ("Tickets", "Tickets are available at the old gate."),
               ("Parking", "Parking is free."), ("Lunch", "Bring your own picnic."), ("Bikes", "Ride on the paths.")]
    pages = '\nd.page_break()\n'.join(f'd.heading("{title}", 1)\nd.para("{body}")' for title, body in notices)
    code = 'from birddoc import Doc\nd = Doc("Park notices", kind="memo", lang="en")\n' + pages + '\nd.save()'
    doccode.run(None, {"code": code}, _Run(), ctx, "docx")
    first = tmp_path / ctx.files[0]
    original = first.read_bytes()
    edit = _ctx(cfg, tmp_path, "Change only the ticket gate on page two and include a PDF.")
    edit.lang, edit.vision, edit.office_cli = "en", True, True
    result = doccode.run(None, {"path": first.name, "pdf": True,
                                "replace": [{"old": "old gate", "new": "south gate"}]}, _Run(), edit, "docx")
    native, pdf = [tmp_path / rel for rel in edit.files]
    assert first.read_bytes() == original and native.name.endswith("-v2.docx")
    assert any("south gate" in p.text for p in Document(native).paragraphs)
    preview = edit.step_info["preview"]
    reader = PdfReader(pdf)
    assert len(preview["pages"]) == len(reader.pages) == 5
    assert "south gate" in reader.pages[1].extract_text()
    assert edit.step_info["document"]["changed_pages"] == [2]
    assert "page numbers in order: 2)" in result
    assert toolresult.images_of(result) == ["data:image/jpeg;base64," + preview["media"][preview["pages"][1]["img"]]]


@LO
def test_a_document_is_made_rendered_and_then_changed_as_its_next_version(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path)
    ctx.vision = True
    text = doccode.run(None, {"code": WORD, "pdf": True}, _Run(), ctx, "docx")
    assert "File created" in text and "Les horaires" in text and "2 field(s)" in text
    docx, pdf = ctx.files
    assert docx.endswith(".docx") and pdf.startswith("bird_out/runner/") and pdf.endswith(".pdf")
    assert (tmp_path / pdf).read_bytes().startswith(b"%PDF")
    data = (tmp_path / docx).read_bytes()
    doc = Document(io.BytesIO(data))
    assert [p.text for p in doc.paragraphs if p.style.name == "Heading 1"] == ["Les horaires", "La cantine",
                                                                               "Les clubs"]  # fmt: skip
    body = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    assert body.count("PAGEREF _Toc_bird_") == 3
    pages = [p.text for p in doc.paragraphs if p.style.name == "TOC 1"]
    assert pages and all(p.rstrip()[-1].isdigit() for p in pages)  # the contents' page numbers, filled
    prev = ctx.step_info["preview"]
    assert prev["kind"] == "document" and prev["v"] == 2 and prev["rendered"]
    _assert_rendered_pages(text, prev)
    assert len(prev["pages"]) == ctx.step_info["document"]["pages"] >= 2
    assert all(prev["media"][p["img"]] for p in prev["pages"]) and "horaires" in json.dumps(prev["pages"])
    # the conversation's context names the document with its script; a follow-up changes it as its next version
    ctx2 = _ctx(cfg, tmp_path, "Ajoute les sorties scolaires, détaille les horaires et précise le titre des clubs.")
    ctx2.docs_native = True
    line = doccode.context_line(ctx2, "fr")
    assert "make_word" in line and 'd.heading("Les clubs", 1)' in line
    edits = [{"old": 'd.callout(', "new": 'd.heading("Les sorties", 1)\nd.para("Deux sorties par classe et par '
              'an, au musée et en forêt.")\nd.callout('},
             {"old": 'd.heading("Les horaires", 1)', "new": 'd.heading("Les **horaires**", 1)\n'
              'd.heading("La semaine", 2)\nd.heading("La cantine", 3)'},
             {"old": "Les clubs", "new": "Les clubs et les activités sportives et scientifiques disponibles "
              "pendant la pause méridienne"}]  # fmt: skip
    text2 = doccode.run(None, {"path": Path(docx).name, "replace": edits}, _Run(), ctx2, "docx")
    assert "version 2" in text2 and ctx2.files[0].endswith("-v2.docx") and (tmp_path / docx).exists()
    v2 = Document(io.BytesIO((tmp_path / ctx2.files[0]).read_bytes()))
    assert "Les sorties" in [p.text for p in v2.paragraphs if p.style.name == "Heading 1"]
    # The level-3 « La cantine » is absent from the contents. It cannot consume the next chapter's page.
    toc = [p.text for p in v2.paragraphs if p.style.name in ("TOC 1", "TOC 2")]
    assert toc[0] == "Les horaires\t3" and toc[2] == "La cantine\t4"
    assert [entry.split("\t")[-1] for entry in toc] == ["3", "3", "4", "5", "5"]


def test_contents_match_a_wrapped_heading_and_leave_missing_entries_unset():
    entries = [{"bookmark": "a", "text": "Calendrier des activités proposées aux adultes"},
               {"bookmark": "b", "text": "Calendrier des activités proposées aux enfants"},
               {"bookmark": "c", "text": "Tarifs"}]
    pages = ["Sommaire\nCalendrier des activités proposées\naux enfants............. 3\nTarifs.....4"]
    assert docrender.toc_pages(pages, entries) == {"b": "3", "c": "4"}


def _assert_rendered_pages(text, prev):
    images = toolresult.images_of(text)
    assert 1 <= len(images) <= 3
    expected = {"data:image/jpeg;base64," + prev["media"][p["img"]] for p in prev["pages"]}
    assert set(images) <= expected


@LO
def test_a_workbook_is_recalculated_and_its_errors_go_back_twice(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path, "Un suivi des dépenses du club avec un graphique")
    ctx.vision = True
    text = doccode.run(None, {"code": EXCEL}, _Run(), ctx, "xlsx")
    assert "3 sheet(s)" in text and "recalculated" in text and "cotisation" in text
    prev = ctx.step_info["preview"]
    assert prev["pages"] and {p.get("label") for p in prev["pages"]} >= {"Synthèse", "Dépenses"}
    _assert_rendered_pages(text, prev)
    wb = openpyxl.load_workbook(tmp_path / ctx.files[0])
    assert "Depenses" in wb["Dépenses"].tables and len(wb["Dépenses"]._charts) == 1
    # a division by an empty input: Bird's recalculation finds it; it goes back once, then the file is delivered
    ctx2 = _ctx(cfg, tmp_path, "Un suivi des dépenses du club")
    bad = EXCEL.replace('("Solde", "=cotisation*membres-SUM(Depenses[Total])", "eur")',
                        '("Par membre", "=SUM(Depenses[Total])/(membres-60)", "eur")')
    for _ in range(2):  # a formula in error: two fix rounds (other defects: one)
        with pytest.raises(guard.ToolError) as e:
            doccode.run(None, {"code": bad}, _Run(), ctx2, "xlsx")
        assert "#DIV/0!" in str(e.value) and "Synthèse!" in str(e.value) and not ctx2.files
    text = doccode.run(None, {"code": bad}, _Run(), ctx2, "xlsx")
    assert "Still seen" in text and len(ctx2.files) == 1


def test_a_library_error_goes_back_with_the_block_and_the_fix(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path)
    with pytest.raises(guard.ToolError) as e:
        doccode.run(None, {"code": WORD.replace('d.toc()\n', 'd.toc()\nd.image("photo.jpg")\n')}, _Run(), ctx, "docx")
    assert "photo.jpg" in str(e.value) and "unknown" in str(e.value) and not ctx.files
    with pytest.raises(guard.ToolError, match="may not run"):
        doccode.run(None, {"code": "import os\n" + WORD}, _Run(), ctx, "docx")
    with pytest.raises(guard.ToolError, match="no workbook named"):
        doccode.run(None, {"path": "absent.xlsx", "code": EXCEL}, _Run(), ctx, "xlsx")


def test_a_file_the_person_gave_is_never_run_as_a_script(cfg, tmp_path):
    from birds.canvas.birddoc import Doc

    out = tmp_path / "bird_out"
    out.mkdir()
    d = Doc("Note", kind="memo", folder=str(tmp_path))
    d.heading("Un", 1)
    d.para("Une phrase.")
    raw = Path(d.save()).read_bytes()
    # a script inside, but no fingerprint of Bird's delivery: someone else's file
    (out / "note.docx").write_bytes(doccode.embed(raw, "from birddoc import Doc\nd.save()", {"title": "x"}, "docx"))
    ctx = _ctx(cfg, tmp_path)
    with pytest.raises(guard.ToolError, match="no make_word script"):
        doccode.run(None, {"path": "note.docx", "replace": [{"old": "x", "new": "y"}]}, _Run(), ctx, "docx")
    assert doccode.context_line(ctx, "fr") == ""


# ---------------------------------------------------------------- the agent's view


def test_the_agent_offers_make_word_and_make_excel_with_a_runner(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path)
    assert agentfirst.docs_on(ctx, ctx.config) and ctx.docs_native
    names = [t["function"]["name"] for t in agentfirst.schemas([], False, None, docs=True)]
    assert {"make_word", "make_excel"} <= set(names) and {"make_word", "make_excel"} <= set(agentfirst.META)
    assert "make_word" not in [t["function"]["name"] for t in agentfirst.schemas([], False, None)]
    _l, hinted = agentfirst.hint("Rédige un rapport sur la qualité de l'air", False, "fr", {"make_document"},
                                 docs=True)  # fmt: skip
    assert hinted == ["make_word"]
    _l, hinted = agentfirst.hint("Fais un tableau Excel des ventes", False, "fr", {"make_sheet"}, docs=True)
    assert hinted == ["make_excel"]
    _l, hinted4b = agentfirst.hint("Rédige un rapport sur la qualité de l'air", False, "fr", {"make_document"})
    assert hinted4b == ["make_document"]
    tool = {"type": "function", "function": {"name": "make_sheet", "description": "Make a sheet.",
                                             "parameters": {"type": "object", "properties": {}}}}  # fmt: skip
    # Rebuilding the catalogue after search or resume must still expose only the native workbook.
    assert agentfirst.adapt([tool], ctx) == []
    legacy = agentfirst.adapt([tool], SimpleNamespace(docs_native=False))
    assert legacy[0]["function"]["name"] == "make_sheet"
    assert agentfirst.SHEET_FORMULAS in legacy[0]["function"]["description"]
    canvas = [t for t in agentfirst.schemas([], True, None, docs=True) if t["function"]["name"] == "create_in_canvas"]
    assert "make_word" in canvas[0]["function"]["description"]
    os.environ[doccode.ENV] = "0"
    try:
        assert not doccode.offered(ctx.config)
    finally:
        del os.environ[doccode.ENV]
    assert json.dumps(doccode.schema("docx")) and json.dumps(doccode.schema("xlsx"))


def test_word_writer_checks_the_lead_against_the_chronology():
    guide = doccode.schema("docx")["function"]["description"]
    assert "Check the lead against the dates" in guide
    assert "A later use or outcome cannot explain an earlier decision" in guide
    assert "describe events in order" in guide
    assert 'kind="letter", one page' not in guide and 'kind="cv", one page' not in guide
    assert "when requested or useful for navigation" in guide


def test_with_make_word_the_templates_cannot_be_loaded_even_by_exact_name():
    tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": {"properties": {}}}}
             for n, d in (("make_document", "Make a Word document report."), ("make_sheet", "Make a spreadsheet."),
                          ("web_search", "Search the web."))]  # fmt: skip
    shown, later = agentfirst.split(tools, docs=True)
    assert "make_document" not in shown and not later
    assert "make_sheet" not in shown  # one spreadsheet system (owner, 12/12/2026): a table is make_excel, never the old sheet
    shown4b, later4b = agentfirst.split(tools)
    assert "make_document" in shown4b and not later4b
    agent = SimpleNamespace(tools=tools)
    ctx = SimpleNamespace(deferred={"make_document", "make_sheet"}, docs_native=True)
    out = agentfirst._search(agent, {"query": "document word report"}, None, ctx)
    assert "make_word" in out and "make_document" not in ctx.deferred
    out = agentfirst._search(agent, {"query": "make_document"}, None, ctx)
    assert "make_word" in out and "- make_document:" not in out
    index = json.dumps(agentfirst.schemas([tools[1]], False, None, docs=True))
    assert "make_excel" in index and "make_sheet" not in index


def test_editorial_feedback_never_forces_rewriting_a_valid_letter_or_report():
    r = docrender.Rendered(texts=["a", "b\nc\nPage 2 sur 2"], pages=2)
    letter = {"kind": "letter", "words": 300}
    assert not docrender.check_doc(letter, r)
    assert any("letter runs on 2 pages" in x for x in docrender.doc_advice(letter, r))
    assert not docrender.doc_advice(letter, r, "Une lettre de deux pages")
    assert not docrender.check_doc(letter, r, "Une lettre de deux pages")
    assert any("one-page brief" in x for x in docrender.check_doc(letter, r, "Une lettre d’une page"))
    report = {"kind": "report", "words": 120, "blocks": [{"kind": "para", "text": "Un résultat."}]}
    assert not docrender.check_doc(report, r)
    assert any("120 words" in x for x in docrender.doc_advice(report, r))
    assert not docrender.doc_advice(report, r, "Rédige un court rapport")
    assert not docrender.doc_advice(report, r, revision=True)
    assert docrender.pages_asked("un rapport en deux pages") == 2 and docrender.pages_asked("un rapport") is None
    out = docrender.check_book({"charts": 0}, docrender.Rendered(), "un budget avec graphiques")
    assert any("asked for charts" in x for x in out)


def test_empty_shells_and_missing_evidence_still_require_attention():
    for blocks in ([], [{"kind": "cover"}, {"kind": "page_break"}], [{"kind": "para", "text": "  "}]):
        assert docrender.word_problems("Un rapport", {"blocks": blocks}, None)
    outline = {"blocks": [{"kind": "heading", "text": "Bilan"}]}
    assert docrender.word_problems("Un rapport", outline, None)
    assert not docrender.word_problems("Un plan", outline, None)
    assert not docrender.word_problems("Un tableau", {"blocks": [{"kind": "table", "rows": 2}]}, None)
    assert not docrender.word_problems("Une image", {"blocks": [{"kind": "image"}]}, None)
    blank = io.BytesIO()
    from PIL import Image

    Image.new("L", (100, 100), 255).save(blank, "JPEG")
    errors = docrender.check_doc({"kind": "report"}, docrender.Rendered(jpegs=[blank.getvalue()]),
                                 "Le budget est de 17 450 euros")
    assert any("page is empty" in x for x in errors)
    assert any("figures of the request" in x for x in errors)


@LO
def test_short_word_report_delivered_in_one_run_with_advice_only(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path, "Rédige un rapport sur le lancement du club")
    code = """from birddoc import Doc
d = Doc("Le lancement du club", kind="report")
d.heading("Les inscriptions")
d.para("Les familles inscrivent leur enfant à la rentrée auprès du secrétariat de l’école.")
d.save()
"""
    result = doccode.run(None, {"code": code}, _Run(), ctx, "docx")
    assert "Optional editorial notes" in result and "Still seen" not in result
    assert len(ctx.files) == 1 and ctx.step_info["document"]["defects"] == 0
    assert ctx.step_info["document"]["rendered"]
    doc = Document(tmp_path / ctx.files[0])
    assert any("secrétariat" in p.text for p in doc.paragraphs)


def _page(down: float) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("L", (600, 850), 255)
    ImageDraw.Draw(im).rectangle((60, 60, 540, int(850 * down)), fill=40)
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


def test_cv_contents_and_form_suggestions_are_independent_of_defects():
    half = docrender.Rendered(jpegs=[_page(0.5)], texts=["Jeanne\nDéveloppeuse"], pages=1)
    cv = {"kind": "cv", "words": 200}
    assert not docrender.check_doc(cv, half)
    assert any("CV fills" in x for x in docrender.doc_advice(cv, half))
    full = docrender.Rendered(jpegs=[_page(0.85)], texts=["Jeanne\nDéveloppeuse"], pages=1)
    assert not docrender.doc_advice(cv, full)
    for longer in [docrender.Rendered(pages=3), docrender.Rendered(pages=2, texts=["Jeanne", "Langues"])]:
        assert not docrender.check_doc(cv, longer)
        assert docrender.doc_advice(cv, longer)
    memo = {"kind": "memo", "words": 500, "toc": True}
    short = docrender.Rendered(pages=3)
    assert not docrender.check_doc(memo, short)
    assert any("contents page" in x for x in docrender.doc_advice(memo, short))
    assert not docrender.doc_advice(memo, short, "Ajoute un sommaire")
    assert not docrender.doc_advice(memo, docrender.Rendered(pages=4))
    long = {"kind": "report", "words": 800, "blocks": [{"kind": "heading", "level": 1}] * 4}
    assert not docrender.check_doc(long, docrender.Rendered(pages=7))
    assert docrender.doc_advice(long, docrender.Rendered(pages=7))
    for details in [{"field_uses": 50}, {"fields": [str(i) for i in range(25)]}]:
        report = {"kind": "report", "words": 480, **details}
        assert not docrender.check_doc(report, short)
        assert any("fields" in x for x in docrender.doc_advice(report, short))
        assert not docrender.doc_advice(report, short, "Un formulaire de contact")
    assert not docrender.doc_advice({"kind": "contract", "words": 480, "field_uses": 50}, short)


def test_a_failed_make_call_answered_as_made_is_sent_back_while_runs_remain():
    def step(tool, error=None):
        return SimpleNamespace(tool=tool, error=error)

    ctx = SimpleNamespace(_doccode={"docx": {"runs": 1}, "xlsx": {"runs": 1}})
    assert doccode.unfinished([step("make_excel", "defects")], ctx) == "make_excel"
    assert doccode.unfinished([step("make_excel", "defects"), step("make_excel")], ctx) == ""
    assert doccode.unfinished([step("make_word"), step("web_search", "x")], ctx) == ""
    ctx._doccode["xlsx"]["runs"] = doccode.MAX_RUNS  # nothing left to try: the honest failure answer stands
    assert doccode.unfinished([step("make_excel", "defects")], ctx) == ""
    assert "make_excel" in doccode.unfinished_note("make_excel", "fr") and "nothing was delivered" in \
        doccode.unfinished_note("make_excel", "en")


def test_with_make_word_the_canvas_no_longer_offers_documents_or_sheets():
    def kinds(docs):
        tool = [t for t in agentfirst.schemas([], True, None, docs=docs) if t["function"]["name"] ==
                "create_in_canvas"][0]  # fmt: skip
        return tool["function"]["parameters"]["properties"]["kind"]["enum"]

    assert kinds(True) == ["deck", "code"]
    # one spreadsheet system (owner, 12/12/2026): never a canvas sheet, even without Bird's computer (make_sheet
    # then writes the .xlsx and it opens in the Classeur)
    assert "doc" in kinds(False) and "sheet" not in kinds(False)


def test_the_render_profile_sets_the_persons_locale_where_libreoffice_reads_it():
    fr, en = docrender._profile("fr"), docrender._profile("en")
    assert '<item oor:path="/org.openoffice.Setup/L10N"><prop oor:name="ooSetupSystemLocale"' in fr
    assert "<value>fr-FR</value>" in fr and "fr-FR" not in en and "DisableMacrosExecution" in fr
    assert "org.openoffice.Office.Setup" not in fr  # the earlier slip: a path LibreOffice never reads


def test_make_excel_download_has_values_before_excel_opens_and_unchanged_formulas(tmp_path):
    from birds.canvas.birdsheet import Book

    b = Book("Budget de mai", folder=str(tmp_path))
    sheet = b.sheet("Budget", title="Dépenses de mai", note="Montants en euros")
    sheet.table("Depenses", ["Poste", "Montant"], [["Train", 85], ["Hôtel", 140], ["Repas", 35]],
                formats={"Montant": "eur"}, total=True)
    sheet.chart("column", "Depenses", x="Poste", y=["Montant"], title="Dépenses par poste")
    raw = Path(b.save()).read_bytes()
    manifest = json.loads((tmp_path / "book.json").read_text())
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, request="Un budget de mai")
    rendered = docrender.Rendered(recalc=b"incomplete conversion")
    docrender.check_book(manifest, rendered)
    result = doccode._deliver(ctx, "xlsx", EXCEL, raw, manifest, rendered, [], None, 1, [], False)
    assert "Full spreadsheet recalculation was unavailable" in result
    path = tmp_path / ctx.files[0]
    assert openpyxl.load_workbook(path, data_only=True)["Budget"]["C8"].value == 260
    ws = openpyxl.load_workbook(path)["Budget"]
    assert ws["C8"].value == "=SUM(C5:C7)" and "Depenses" in ws.tables and len(ws._charts) == 1
    assert doccode.current(ctx, path) is not None  # fingerprinted with the cache, ready for the next turn


def test_fresh_calc_results_fill_unsupported_formulas_without_replacing_the_input_cells():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["B1"], ws["C1"] = 2, "=UNSUPPORTED(A1)", "=1/0"
    raw, recalc = io.BytesIO(), io.BytesIO()
    wb.save(raw)
    ws["A1"], ws["B1"], ws["C1"] = 99, "A & B", "#DIV/0!"
    wb.save(recalc)
    rendered = docrender.Rendered(recalc=recalc.getvalue())
    manifest = {"formulas": {"Sheet!B1": "=UNSUPPORTED(A1)", "Sheet!C1": "=1/0"}}
    errors = docrender.check_book(manifest, rendered)
    assert rendered.calc_complete and "#DIV/0!" in errors[0]
    data = docrender.cache_workbook(raw.getvalue(), rendered)
    ws = openpyxl.load_workbook(io.BytesIO(data), data_only=True).active
    assert ws["A1"].value == 2 and ws["B1"].value == "A & B"
    assert ws["C1"].value == "#DIV/0!" and ws["C1"].data_type == "e"
    assert openpyxl.load_workbook(io.BytesIO(data)).active["B1"].value == "=UNSUPPORTED(A1)"


def test_workbook_preview_keeps_pages_with_missing_extracted_text():
    r = docrender.Rendered(jpegs=[b"one", b"two"], texts=["Budget — Mai"], pages=2)
    result = docrender.preview({"sheets": [{"name": "Mai"}]}, r, "xlsx")
    assert result["pages"][0]["label"] == "Mai"
    assert len(result["pages"]) == 2 and not result["pages"][1]["alt"]


def test_repair_without_path_uses_the_same_word_file(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path)
    doccode.run(None, {"code": WORD}, _Run(), ctx, "docx")
    original = tmp_path / ctx.files[0]
    ctx2 = _ctx(cfg, tmp_path, "Remplace les clubs par les ateliers")
    wrong = WORD.replace("Les clubs", "Les ateliers").replace("d.save()", "d.nonexistent()\nd.save()")
    with pytest.raises(guard.ToolError):
        doccode.run(None, {"path": original.name, "code": wrong}, _Run(), ctx2, "docx")
    doccode.run(None, {"replace": [{"old": "d.nonexistent()\n", "new": ""}]}, _Run(), ctx2, "docx")
    assert ctx2.files[0].endswith("-v2.docx")
    assert "Les ateliers" in [p.text for p in Document(tmp_path / ctx2.files[0]).paragraphs]
    assert "Les clubs" in [p.text for p in Document(original).paragraphs]


def test_word_table_revisions_respect_the_original_introduction_and_title():
    first = {"title": "Mobilité", "kind": "report", "words": 7,
             "blocks": [{"kind": "para", "text": "Notre plan. Deux projets."}, {"kind": "table", "rows": 2}]}
    edited = {**first, "blocks": [first["blocks"][0], {"kind": "table", "rows": 3}]}
    other = {**edited, "title": "Budget", "blocks": [{"kind": "para", "text": "Trois projets."}]}
    request = "Ajoute une ligne et garde le titre et l'introduction inchangés."
    assert not docrender.word_problems(request, edited, first)
    assert len(docrender.word_problems(request, other, first)) == 2
    assert len(docrender.word_problems("Keep the title and the introduction unchanged", other, first)) == 2
    assert len(docrender.word_problems("Conserve le titre et modifie l’introduction", other, first)) == 1
    assert not docrender.word_problems("Change le titre et l’introduction", other, first)
    assert not docrender.check_doc(edited, docrender.Rendered(), request, revision=True)
    assert not docrender.check_doc(first, docrender.Rendered(), "Écris un rapport détaillé")
    assert docrender.doc_advice(first, docrender.Rendered(), "Écris un rapport détaillé")
    for prompt in ("Une introduction de deux phrases, puis un tableau.", "A two-sentence introduction and a table."):
        assert not docrender.check_doc(first, docrender.Rendered(), prompt)
        assert not docrender.doc_advice(first, docrender.Rendered(), prompt)
        assert not docrender.word_problems(prompt, first, None)
        assert docrender.word_problems(prompt, other, None)


def test_preview_distinguishes_sheet_names_with_a_common_prefix_and_punctuation():
    names = ["Ventes", "Ventes Est", "Coûts (€)", "Ventes"]
    manifest = {"sheets": [{"name": n} for n in names[:-1]]}
    texts = [f"Suivi — {n}       Page {i} / 4" for i, n in enumerate(names, 1)]
    texts[-1] = "Rappel — Ventes Est\n" + texts[-1]
    assert docrender.sheet_labels(manifest, texts) == names


@LO
def test_workbook_revision_after_renaming_sheets_recalculates_all_the_links(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path, "Fais le suivi des dépenses du club")
    doccode.run(None, {"code": EXCEL}, _Run(), ctx, "xlsx")
    first = tmp_path / ctx.files[0]
    ctx2 = _ctx(cfg, tmp_path, "Change la cotisation, renomme les onglets et conserve le graphique.")
    edits = [{"old": "Hypothèses", "new": "Données d'entrée"},
             {"old": 'b.sheet("Dépenses"', "new": 'b.sheet("Dépenses de l\'année (€)"'},
             {"old": 'annuelle", 45', "new": 'annuelle", 50'}]
    result = doccode.run(None, {"path": first.name, "replace": edits}, _Run(), ctx2, "xlsx")
    assert "version 2" in result and "Workbook recalculated with LibreOffice" in result
    second = tmp_path / ctx2.files[0]
    assert second.name.endswith("-v2.xlsx") and doccode.current(ctx2, second)
    tabs = ["Synthèse", "Données d'entrée", "Dépenses de l'année (€)"]
    assert [p["label"] for p in ctx2.step_info["preview"]["pages"]] == tabs
    wb = openpyxl.load_workbook(second)
    assert wb.sheetnames == tabs and len(wb[tabs[2]]._charts) == 1
    assert openpyxl.load_workbook(first, data_only=True)["Synthèse"]["B5"].value == 2700
    values = openpyxl.load_workbook(second, data_only=True)
    kpis = [c.value for c in values["Synthèse"][5] if isinstance(c.value, (int, float))]
    assert kpis == [3000, 2290, 710]


@pytest.mark.parametrize(("request_text", "previous", "result"), [
    ("Affiche la marge globale en pourcentage à deux décimales.", {}, 2),
    ("Show percentages to two decimal places.", {}, 2),
    ("Deux décimales pour les pourcentages.", {}, 2),
    ("Taux à zéro décimale", {}, 0),
    ("Montants à deux décimales, marge en %.", {}, 1),
    ("Pas de pourcentage à deux décimales.", {}, 1),
    ("Marge à deux décimales, taux à une décimale", {}, 1),
    ("Ajoute une ligne.", {"pct_precision": 2}, 2),
    ("Show the rate with one decimal place", {"pct_precision": 2}, 1),
    ("Change the title", {"pct_precision": "2"}, 1),
])
def test_ratio_precision_is_scoped(request_text, previous, result):
    assert doccode._pct_precision(request_text, previous) == result


def test_percentage_precision_survives_revision_without_rounding_or_summing_ratios(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(docrender, "render", lambda *a, **kw: docrender.Rendered())
    code = '''from birdsheet import Book
b = Book("Bilan", lang="fr")
s = b.sheet("Synthèse", title="Bilan")
s.kpis([("Marge globale", "=140/380", "pct"), ("Cible", 0.4, "pct0")])
s.table("Taux", ["Période", "Ratio"], [["T1", 0.2], ["T2", 0.3]], formats={"Ratio":"pct2"}, total=True)
b.save()
'''
    ctx = _ctx(cfg, tmp_path, "Fais un tableur avec la marge en pourcentage à deux décimales.")
    doccode.run(None, {"code": code}, _Run(), ctx, "xlsx")
    first = tmp_path / ctx.files[0]
    edit = _ctx(cfg, tmp_path, "Remplace la marge par 150 sur 390.")
    doccode.run(None, {"path": first.name, "replace": [{"old": "140/380", "new": "150/390"}]}, _Run(), edit, "xlsx")
    for path, formula in ((first, "=140/380"), (tmp_path / edit.files[0], "=150/390")):
        assert doccode.embedded(path.read_bytes())[1]["pct_precision"] == 2
        sheet = openpyxl.load_workbook(path).active
        assert sheet["B5"].value == formula and sheet["B5"].number_format == "0.00%"
        assert sheet["E5"].number_format == "0%"
        assert sum(c.number_format == "0.00%" for row in sheet for c in row if c.value is not None) == 3
        assert not any(c.data_type == "f" and "SUM(" in c.value for row in sheet for c in row)
