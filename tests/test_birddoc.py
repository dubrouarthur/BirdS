"""birddoc (birds/canvas/birddoc.py): Bird's Word library for make_word (docs/CANVAS.md § 27). Each kind of
document comes out as a real Word file python-docx reopens: styles, headings, tables, a native chart with its
workbook, the contents with page-number fields, a letter's layout, a CV's columns, a contract's articles; facts
the person did not give are fields, never invented; every problem comes back at once, with the block and the fix."""

import io
import json
import zipfile

import pytest
from docx import Document

from birds.canvas import birddeck, birddoc
from birds.canvas.birddoc import Doc, DocError


@pytest.mark.parametrize("items,expected", [
    ([["Pistes cyclables", "80 000 €", "mars 2027"], ["Arrêts de bus", "40 000 €", "juin 2027"]], "120 000 €"),
    ([["Pistes cyclables", "85 000 €", "mars 2027"], ["Signalétique", "5 000 €", "mai 2027"],
      ["Arrêts de bus", "40 000 €", "juin 2027"]], "130 000 €"),
])
def test_word_totals_after_creation_and_revision_of_a_municipal_budget(tmp_path, items, expected):
    d = Doc("Mobilité 2027", kind="report", folder=str(tmp_path))
    d.table(["Action", "Montant", "Date"], items, title="Actions de mobilité 2027", total=True)
    table = Document(d.save()).tables[0]
    assert [[cell.text for cell in row.cells] for row in table.rows[1:-1]] == items
    assert [cell.text for cell in table.rows[-1].cells] == ["Total", expected, ""]
    assert all(row.cells[1].paragraphs[0].alignment == birddoc.WD_ALIGN_PARAGRAPH.RIGHT for row in table.rows)


@pytest.mark.parametrize("lang,values,expected", [
    ("fr", ["**1 250,10 €**", "−1 000,40 €", 50, "0,30 €"], "300,00 €"),
    ("fr", ["5 000", 400, "-5 400"], "0"),
    ("fr", [0.1, 0.2], "0,3"),
    ("en", ["$1,200.20", "$30.15", 10], "$1,240.35"),
    ("en", [1000, 100000], "101,000"),
])
def test_word_totals_use_every_amount_and_keep_the_columns_unit(tmp_path, lang, values, expected):
    d = Doc("Budget", kind="memo", folder=str(tmp_path), lang=lang)
    d.table(["Name", "Price", "Year", "Rate"], [[f"Item {i}", x, 2027, "10%"] for i, x in enumerate(values)],
            total="Net")
    total = Document(d.save()).tables[0].rows[-1]
    assert [cell.text for cell in total.cells] == ["Net", expected, "", ""]


@pytest.mark.parametrize("values", [["20 €", "30 $"], ["2 k€", "100 €"], [42, "{{Montant}}"], [8, "12 %"],
                                    ["23/05/2027", "27/05/2027"], ["1 25 €", "20 €"]])
def test_word_totals_never_publish_an_empty_or_partial_sum(tmp_path, values):
    d = Doc("Budget", kind="memo", folder=str(tmp_path))
    d.table(["Poste", "Montant"], [["Un", values[0]], ["Deux", values[1]]], total=True)
    with pytest.raises(DocError, match="no column can be summed"):
        d.save()


def _report(folder, **kw):
    d = Doc("Bilan de l'année", subtitle="Une année de croissance mesurée", folder=str(folder), **kw)
    d.cover(kicker="Coopérative des Monts", facts=[("Période", "2026"), ("Rédigé par", "{{Nom du rédacteur}}")])
    d.toc()
    d.heading("L'essentiel de l'année", 1)
    d.para("La coopérative a **gagné 120 adhérents** et ouvert un second point de vente, sans dégrader sa marge.",
           source="Chiffres communiqués")
    d.kpis([("1 240", "adhérents", "+11 % sur un an"), ("2", "points de vente"), ("18 %", "marge brute")])
    d.heading("Les ventes", 1)
    d.chart("column", ["2024", "2025", "2026"], {"Ventes (k€)": [410, 455, 512]}, title="Les ventes progressent",
            unit="k€")
    d.table(["Poste", "Montant (€)"], [["Achats", 254000], ["Salaires", 118000], ["Loyer", 36000]],
            title="Les charges de l'année", total=True)
    d.heading("Les adhérents", 1)
    d.bullets(["Une assemblée générale très suivie", ("Nouveaux venus", "surtout des familles")])
    d.heading("Perspectives", 1)
    d.callout("Un troisième point de vente est à l'étude pour 2028.", kind="key", title="À retenir")
    return d


def test_a_report_has_its_cover_contents_chart_table_and_fields(tmp_path):
    out = _report(tmp_path).save()
    doc = Document(out)
    styles = [p.style.name for p in doc.paragraphs]
    assert styles.count("Heading 1") == 4 and "TOC 1" in styles
    assert any("Tableau 1" in p.text for p in doc.paragraphs)
    assert len(doc.tables) >= 2  # the key figures and the table
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert "word/charts/chart1.xml" in names  # a native Word chart, editable
        assert any(n.startswith("word/embeddings/") and n.endswith(".xlsx") for n in names)  # with its data
        body = z.read("word/document.xml").decode()
        assert body.count("PAGEREF _Toc_bird_") == 4  # one page-number field per heading of level 1
        footer = "".join(z.read(n).decode() for n in names if n.startswith("word/footer"))
        assert "NUMPAGES" in footer and " PAGE " in footer
    man = json.loads((tmp_path / "doc.json").read_text())
    assert man["kind"] == "report" and len(man["toc"]) == 4
    assert man["fields"] == ["Nom du rédacteur"]
    kinds = [b["kind"] for b in man["blocks"]]
    assert kinds[:2] == ["cover", "toc"] and {"chart", "table", "kpis", "callout"} <= set(kinds)


def test_a_letter_a_cv_and_a_contract_each_have_their_own_layout(tmp_path):
    d = Doc("Lettre de candidature", kind="letter", folder=str(tmp_path / "l"))
    (tmp_path / "l").mkdir()
    d.letter(sender=["{{Prénom Nom}}", "{{Adresse}}"], recipient=["{{Entreprise}}", "Service RH"],
             subject="Candidature au poste de responsable logistique", salutation="Madame, Monsieur,",
             body=["Votre offre a retenu toute mon attention : elle correspond au poste que je recherche.",
                   "J'ai appris à organiser les flux d'un entrepôt et à suivre les indicateurs de service."],
             closing="Je vous prie d'agréer, Madame, Monsieur, mes salutations distinguées.", signature="{{Prénom Nom}}")
    text = "\n".join(p.text for p in Document(d.save()).paragraphs)
    assert "Objet : Candidature au poste de responsable logistique" in text and "[Prénom Nom]" in text

    (tmp_path / "c").mkdir()
    c = Doc("CV", kind="cv", folder=str(tmp_path / "c"))
    c.cv_header("{{Prénom Nom}}", "Technicien de maintenance", ["{{e-mail}}", "{{Ville}}"],
                summary="Technicien rigoureux, formé à la maintenance préventive.")
    c.cv_side("Compétences", ["Électrotechnique", "Pneumatique"])
    c.cv_section("Expérience")
    c.cv_entry("Technicien (alternance)", "{{Entreprise}}", "{{2024 – 2026}}", bullets=["Maintenance de 3 lignes"])
    cv = Document(c.save())
    assert len(cv.tables) == 1 and len(cv.tables[0].columns) == 2  # the side column and the main column
    assert "Technicien de maintenance" in cv.tables[0].cell(0, 1).text or any(
        "Technicien de maintenance" in p.text for p in cv.paragraphs)

    (tmp_path / "k").mkdir()
    k = Doc("Convention de partenariat", kind="contract", folder=str(tmp_path / "k"))
    k.parties([("la Ville", ["{{Commune}}"]), ("l'Association", ["{{Nom de l'association}}"])])
    k.article("Objet", "La convention fixe les conditions du soutien de la Ville au festival.")
    k.article("Durée", ["Elle prend effet à sa signature.", "Elle se termine à la remise en état du site."])
    k.signatures(["Pour la Ville", "Pour l'Association"])
    ct = Document(k.save())
    heads = [p.text for p in ct.paragraphs if p.style.name == "Heading 2"]
    assert heads == ["Article 1 — Objet", "Article 2 — Durée"]
    man = json.loads((tmp_path / "k" / "doc.json").read_text())
    assert [b["kind"] for b in man["blocks"]] == ["parties", "article", "article", "signatures"]


def test_every_problem_comes_back_at_once_with_its_block(tmp_path):
    d = Doc("Note", kind="memo", folder=str(tmp_path))
    d.heading("Un", 2)  # a level 2 before any level 1
    d.para("Le budget est à compléter.")  # a placeholder
    d.table(["A", "B"], [["x", ""], ["", ""]])  # mostly empty
    d.chart("column", ["a", "b"], {"S": [1, "deux"]})  # text in a series
    d.image("photo.jpg")  # not a picture Bird gave
    with pytest.raises(DocError) as e:
        d.save()
    text = str(e.value)
    assert "before any level-1 heading" in text and "placeholder" in text and "empty" in text
    assert "numbers only" in text and "unknown" in text
    assert text.count("\n") >= 4  # one problem a line


def test_the_document_palettes_are_the_decks():
    for name, deck in birddeck.THEMES.items():
        doc = birddoc.THEMES[name]
        if name != "night":  # a printed page stays light in « night »: its dark band and cover keep the deck's
            for k in ("ink", "head", "accent", "muted", "soft", "tint", "hair", "chart"):
                assert doc[k] == deck[k], (name, k)
        assert doc["dark"] == deck["dark"]


def test_long_form_keeps_all_named_fields_and_highlights_them(tmp_path):
    d = Doc("Fiche", kind="memo", folder=str(tmp_path))
    d.heading("Coordonnées", 1)
    d.para(" ".join(f"{{{{Champ {i}}}}}" for i in range(32)))
    d.table(["Nom", "Courriel"], [[f"{{{{Nom {i}}}}}", f"{{{{Courriel {i}}}}}"] for i in range(1, 21)])
    form = Document(d.save())
    assert form.tables[0].rows[-1].cells[1].text == "[Courriel 20]"
    assert len(form.element.body.xpath(".//w:highlight")) == 72
    manifest = json.loads((tmp_path / "doc.json").read_text())
    assert len(manifest["fields"]) == manifest["field_uses"] == 72
    d2 = Doc("Fiche", kind="memo", folder=str(tmp_path))
    d2.heading("Coordonnées", 1)
    d2.para("Le responsable est {{Nom du responsable}}.")
    out = d2.save()
    with zipfile.ZipFile(out) as z:
        body = z.read("word/document.xml").decode()
    assert "[Nom du responsable]" in body and 'w:highlight w:val="yellow"' in body
    assert io.BytesIO(open(out, "rb").read()).getbuffer().nbytes > 5000


def test_blanks_never_stand_for_figures_or_content(tmp_path):
    # live 12/12/2026 (after 1): a report of « [Nombre] » key figures, a chart of 12 and 18 « {{unité}} » and a
    # table of « [Action 1] | [Date] | [Résultat] »: a form, not a report; refused with the fix
    d = Doc("Rapport", kind="report", folder=str(tmp_path))
    d.heading("L'année", 1)
    d.kpis([("{{Nombre}}", "adhérents"), ("{{Montant}}", "budget")])
    d.chart("column", ["{{Année N-1}}", "{{Année N}}"], {"Indicateur": [12, 18]}, unit="{{unité}}")
    d.table(["Action", "Période", "Résultat"], [["{{Action 1}}", "{{Date}}", "{{Résultat}}"],
                                                ["{{Action 2}}", "{{Date}}", "{{Résultat}}"]])
    with pytest.raises(DocError) as e:
        d.save()
    text = str(e.value)
    assert "is no figure" in text and "draws figures nobody gave" in text and "the rows are named by fields" in text
    ok = Doc("Rapport", kind="report", folder=str(tmp_path))
    ok.heading("L'année", 1)
    ok.para("L'association compte {{nombre d'adhérents}} adhérents.")  # a field inside a real sentence: fine
    ok.table(["Activité", "Bénévoles", "Heures"], [["Accueil", "{{nombre}}", "{{heures}}"],
                                                  ["Animation", "{{nombre}}", "{{heures}}"]])  # real rows, their values
    ok.save()
