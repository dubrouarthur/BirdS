"""Editable Word pages, compact references and layout compatibility across script revisions."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.oxml.ns import qn

from birds.canvas import birddoc
from birds.harness import doccode, docrender, office
from tests.test_doccode import _ctx, _Run, cfg  # noqa: F401


def test_native_lead_and_timeline_remain_editable_and_cited(tmp_path):
    d = birddoc.Doc("Regards sur le viaduc", theme="warm", kind="memo", folder=tmp_path)
    d.source(1, "Archives départementales")
    d.lead("Le viaduc relie les rives. Le trajet raccourcit.", source=1)
    d.heading("De l’étude au chantier")
    d.timeline([("Avril", "La commune approuve le plan."), ("Juin", "**Les travaux** commencent.")], source=1)
    d.para("La circulation est déviée.", source="Note de la mairie")
    d.para("Un rendez-vous est prévu sur place.")
    doc = Document(d.save())
    assert doc.styles["Title"].font.name == "Times New Roman"
    assert doc.sections[0].different_first_page_header_footer
    assert len(doc.tables) == 1
    timeline = doc.tables[0]
    assert len(timeline.columns) == 2 and len(timeline.rows) == 2
    assert timeline.cell(1, 0).text == "Juin" and timeline.cell(1, 1).paragraphs[0].runs[0].bold
    assert all(row._tr.trPr.find(qn("w:cantSplit")) is not None for row in timeline.rows)
    lead = next(p for p in doc.paragraphs if p.style.name == "Lead")
    assert lead.text.endswith("[1]") and "Archives" not in lead.text
    assert any(p.text == "[1] Archives départementales" for p in doc.paragraphs)
    assert any("Note de la mairie" in p.text for p in doc.paragraphs)
    assert any(p.text == "Un rendez-vous est prévu sur place." for p in doc.paragraphs)
    manifest = json.loads((tmp_path / "doc.json").read_text())
    assert manifest["word_layout"] == 4
    assert docrender.word_problems("Introduction de deux phrases", manifest, None) == []
    assert docrender.word_problems("Conserve l’introduction", {"blocks": []}, manifest)


@pytest.mark.parametrize("text", ["…", "..."])
def test_standalone_ellipsis_is_not_copy(tmp_path, text):
    d = birddoc.Doc("Calendrier", subtitle=text, folder=tmp_path)
    d.para("Les travaux se terminent en juin.")
    with pytest.raises(birddoc.DocError, match="placeholder"):
        d.save()


def test_native_explanations_count_towards_report_length_but_values_and_blanks_do_not(tmp_path):
    d = birddoc.Doc("Financement", folder=tmp_path)
    d.bullets(["Détail des dépenses", "Frais fixes"])
    d.table(["Poste", "Montant"], [["Travaux du jardin", "1 250 €"], ["Achats", "{{Prix des achats}}"]])
    d.save()
    manifest = json.loads((tmp_path / "doc.json").read_text())
    assert manifest["words"] == 5 + 2 + 3 + 1


@pytest.mark.parametrize("events", [[], ["A", "B"], [("", "Début"), ("Mars", "Fin")], [(1, "A"), (2,)]])
def test_unusable_timelines_ask_for_a_script_correction(tmp_path, events):
    d = birddoc.Doc("Calendrier", folder=tmp_path)
    d.timeline(events)
    with pytest.raises(birddoc.DocError, match="date, event"):
        d.save()


def test_bibliography_does_not_add_two_pages_to_a_short_brief(tmp_path):
    sections = [{"heading": f"Étape {n}", "content": "Texte court."} for n in range(1, 5)]
    preview = {}
    office.build_docx(tmp_path / "note.docx", "Calendrier", sections, preview=preview, theme="warm",
                      sources=[{"n": 1, "title": "Programme", "url": "https://example.org/programme"}])
    assert not {"pb", "toc", "toch"} & {b["k"] for b in preview["blocks"]}
    doc = Document(tmp_path / "note.docx")
    assert len([p for p in doc.paragraphs if p.style.name == "Heading 1"]) == 5
    assert doc.styles["Title"].font.name == "Times New Roman"
    assert "Sommaire" not in [p.text for p in doc.paragraphs]
    office.build_docx(tmp_path / "toc.docx", "Calendrier", sections, options={"toc": True})
    assert "Sommaire" in [p.text for p in Document(tmp_path / "toc.docx").paragraphs]


@pytest.mark.parametrize("request_text", ["Crée une fiche d’une page", "Un mémo sur une seule page",
                                          "A one-page memo", "Prepare a 1 page summary"])
def test_one_page_means_one_rendered_page(request_text):
    note = {"kind": "memo"}
    assert not docrender.check_doc(note, docrender.Rendered(pages=1), request_text)
    assert not docrender.check_doc(note, docrender.Rendered(), request_text)
    assert any("one-page brief" in s for s in docrender.check_doc(note, docrender.Rendered(pages=2), request_text))
    assert not docrender.check_doc(note, docrender.Rendered(pages=2), "Une page par service")
    assert not docrender.check_doc(note, docrender.Rendered(pages=2), "Une page de garde et une synthèse")


def test_photo_and_lead_are_editable_and_credited_once(tmp_path):
    from PIL import Image

    from birds.harness import deckcode

    image = {"file": "img1.png", "id": "img1", "kind": "web", "alt": "Les arches", "credit": "Auteur — CC BY 4.0"}
    Image.new("RGB", (410, 900), "navy").save(tmp_path / image["file"])
    (tmp_path / "images.json").write_text(json.dumps([image]))
    d = birddoc.Doc("Le pont", kind="memo", folder=tmp_path)
    d.source(1, "Archives")
    intro = "Une série de cinq arches relie les rives."
    d.lead(intro, source=1, image="img1")
    d.heading("Les travaux")
    d.para("La construction débute en avril.")
    doc = Document(d.save())
    assert intro in doc.tables[0].cell(0, 0).text
    assert "Auteur" in doc.tables[0].cell(0, 1).text
    assert doc._element.xml.count("Auteur") == 1
    assert len(doc.inline_shapes) == 1 and doc.inline_shapes[0].height.cm <= 5.41
    meta = json.loads((tmp_path / "doc.json").read_text())
    assert meta["blocks"][0]["image"] == meta["images"][0]["id"] == "img1"
    assert docrender._intro(meta) == [intro]
    script = 'd.lead("Le pont", source=1, image="pont.png")'
    assert 'image="img1"' in deckcode.bind_aliases(script, [({**image, "alias": "pont.png"}, b"")], word=True)


def test_front_page_uses_flowing_word_text(tmp_path):
    d = birddoc.Doc("Financer les travaux", kind="report", folder=tmp_path)
    d.cover(kicker="Bureau municipal", summary="Le calendrier dépend de la notification des aides.")
    d.heading("Quand démarrer les travaux")
    d.para("La commission se prononce en avril.")
    with zipfile.ZipFile(d.save()) as archive:
        body = archive.read("word/document.xml").decode()
    assert "wp:anchor" not in body and "notification des aides" in body
    assert body.count('w:type="page"') == 1


def test_old_script_edits_keep_their_own_cover(cfg, tmp_path, monkeypatch):  # noqa: F811
    ctx = _ctx(cfg, tmp_path, "Modifie la note.")
    original = tmp_path / "bird_out"
    original.mkdir(exist_ok=True)
    with monkeypatch.context() as legacy:
        legacy.setattr(birddoc, "WORD_LAYOUT", 1)
        d = birddoc.Doc("Saison", kind="memo", theme="warm", folder=tmp_path)
        d.cover(kicker="Comité")
        d.para("Ouverture en avril.")
        raw = Path(d.save()).read_bytes()
    script = """from birddoc import Doc
d = Doc("Saison", kind="memo", theme="warm")
d.cover(kicker="Comité")
d.para("Ouverture en avril.")
d.save()"""
    meta = json.loads((tmp_path / "doc.json").read_text())
    meta.pop("word_layout")
    meta["fp"] = doccode.fingerprint(raw)
    (original / "saison.docx").write_bytes(doccode.embed(raw, script, meta, "docx"))
    doccode.run(None, {"path": "saison.docx", "replace": [{"old": "avril", "new": "mai"}]}, _Run(), ctx, "docx")
    changed = (tmp_path / ctx.files[0]).read_bytes()
    assert doccode.embedded(changed)[1]["word_layout"] == 1
    with zipfile.ZipFile(io.BytesIO(changed)) as z:
        body = z.read("word/document.xml").decode()
        assert "wp:anchor" in body and "Ouverture en mai." in body
    assert Document(io.BytesIO(changed)).styles["Title"].font.name == "Arial"


@pytest.mark.parametrize("layout", [2, 3])
def test_prior_word_layout_keeps_its_tables_after_an_agent_revision(cfg, tmp_path, monkeypatch, layout):  # noqa: F811
    ctx = _ctx(cfg, tmp_path, "Modifie la date dans la note.")
    original = tmp_path / "bird_out"
    original.mkdir(exist_ok=True)
    header = ["École", "Travaux", "Montant"]
    rows = [["École du centre", "Réfection des salles de lecture", "12 000 €"]]
    with monkeypatch.context() as legacy:
        legacy.setattr(birddoc, "WORD_LAYOUT", layout)
        d = birddoc.Doc("Travaux", kind="memo", folder=tmp_path)
        d.para("Début en avril.")
        d.table(header, rows)
        d.callout("Contrôle du chantier en juin.", title="Réception")
        d.kpis([("30", "classes")], source="État des lieux")
        raw = Path(d.save()).read_bytes()
    script = f"""from birddoc import Doc
d = Doc("Travaux", kind="memo")
d.para("Début en avril.")
d.table({header!r}, {rows!r})
d.callout("Contrôle du chantier en juin.", title="Réception")
d.kpis([("30", "classes")], source="État des lieux")
d.save()"""
    meta = json.loads((tmp_path / "doc.json").read_text())
    meta["fp"] = doccode.fingerprint(raw)
    (original / "travaux.docx").write_bytes(doccode.embed(raw, script, meta, "docx"))
    doccode.run(None, {"path": "travaux.docx", "replace": [{"old": "avril", "new": "mai"}]}, _Run(), ctx, "docx")
    changed = (tmp_path / ctx.files[0]).read_bytes()
    assert doccode.embedded(changed)[1]["word_layout"] == layout
    doc = Document(io.BytesIO(changed))
    assert any(p.text == "Début en mai." for p in doc.paragraphs)
    assert [t._tbl.xml for t in doc.tables] == [t._tbl.xml for t in Document(io.BytesIO(raw)).tables]
    assert "État des lieux" in doc.paragraphs[-1].text


@pytest.mark.parametrize("lang,amount,rate", [("fr", "128 450 €", "82 %"), ("en", "$128,450", "82%")])
def test_numeric_strings_fit_native_columns_and_stay_editable(tmp_path, lang, amount, rate):
    from birds.web.native_word import process

    doc = birddoc.Doc("Budget", kind="memo", lang=lang, folder=tmp_path)
    heading = "Montant" if lang == "fr" else "Amount"
    doc.table(["Site", "Description", heading, "Responsable", "Taux"],
              [["Les Marronniers", "Rénovation des deux salles de lecture", amount, "Direction des services", rate],
               ["Jean Moulin", "Préau", "**" + amount + "**", "Bureau des travaux", "4%"]])
    raw = Path(doc.save()).read_bytes()
    table, = Document(io.BytesIO(raw)).tables
    assert table.columns[2].width.pt >= 55  # 9.5 pt Arial bold amount, plus the 10 pt cell insets
    assert table.columns[4].width.pt >= 35
    assert sum(c.width.cm for c in table.columns) == pytest.approx(doc.text_w, abs=0.01)
    for row in table.rows:
        for j in (2, 4):
            assert row.cells[j].paragraphs[0].alignment == birddoc.WD_ALIGN_PARAGRAPH.RIGHT
    assert table.cell(2, 2).paragraphs[0].runs[0].bold
    _, blocks = process(raw, [])
    target = next(b for b in blocks if b["text"] == "Préau")
    edited, _ = process(raw, [{"id": target["id"], "text": "Gymnase"}])
    updated, = Document(io.BytesIO(edited)).tables
    assert updated.cell(2, 1).text == "Gymnase"
    assert updated.cell(1, 2).text == amount
    assert updated._tbl.tblGrid.xml == table._tbl.tblGrid.xml


def test_explicit_widths_and_mixed_text_remain_under_the_authors_control(tmp_path):
    d = birddoc.Doc("Plan", kind="memo", folder=tmp_path)
    d.table(["Nom", "Note"], [["Alice", "18 %"], ["Léon", "Appeler le 30 juin"]], widths=[3, 7])
    table, = Document(d.save()).tables
    assert table.columns[0].width.cm == pytest.approx(d.text_w * .3, abs=.01)
    assert table.cell(1, 1).paragraphs[0].alignment == birddoc.WD_ALIGN_PARAGRAPH.LEFT


def test_dense_tables_wrap_prose_before_amounts_and_preserve_the_page_width(tmp_path):
    d = birddoc.Doc("Budget", kind="memo", folder=tmp_path)
    header = ["Commune", "École", "Intervention", "Pilote", "Priorité", "Validation", "Montant", "Taux"]
    row = ["Clermont-Ferrand", "Les Marronniers", "Remplacement des menuiseries", "Municipalité",
           "Immédiate", "Commission départementale", "128\u202f450 €", "82 %"]
    d.table(header, [row])
    table, = Document(d.save()).tables
    assert table.columns[6].width.pt >= 55
    assert sum(c.width.cm for c in table.columns) == pytest.approx(d.text_w, abs=.01)
    assert [c.text for c in table.rows[1].cells] == row
