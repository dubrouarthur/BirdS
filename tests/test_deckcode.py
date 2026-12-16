"""make_deck (birds/harness/deckcode.py): a new deck written as native PowerPoint code, run on a real local Bird Runner
(as tests/test_officecode.py), rendered and checked (deckrender.py), delivered with its rendered slides as the
chat's preview, its script inside the file; a follow-up makes the next version of the same deck."""

import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.harness import agentfirst, deckcode, deckrender, guard
from birds.harness.config import Config, Context
from tests.fixtures.local_runner import office_runner

cfg = office_runner

SCRIPT = """from birddeck import Deck
d = Deck("Résultats du trimestre", subtitle="Une PME qui grandit : CA, marge et clients", theme="modern")
d.cover(kicker="T3 2026")
d.big_number("2,4 M€", "de chiffre d'affaires", context="+12 % sur un an", title="Un trimestre record",
             source="Chiffres communiqués")
d.kpis("Les indicateurs clés", [("+12 %", "croissance du CA"), ("18 %", "marge"), ("3", "nouveaux clients")])
d.chart("Le CA progresse", "column", ["T1", "T2", "T3"], {"CA (M€)": [2.0, 2.2, 2.4]}, message="+12 % en un an",
        unit="M€")
d.steps("Objectifs 2027", [("Recruter", "deux commerciaux"), ("Ouvrir", "un second site"), ("Viser", "3 M€")])
d.two_columns("Ce qui a porté le trimestre", ("Moteurs", ["Trois nouveaux clients"]), ("Vigilance", ["Marge à tenir"]))
d.closing("À retenir", ["CA de 2,4 M€, +12 %", "Marge de 18 %"], call="Valider le plan 2027")
d.save()
"""


class _Run:
    lang = "fr"


def _ctx(cfg, tmp_path, request="Présente les résultats : CA 2,4 M€ (+12 %), marge 18 %, 3 nouveaux clients"):
    c = Config(workspace=tmp_path, audit_file=None, runner_url=cfg.runner_url, runner_token=cfg.runner_token)
    ctx = Context(config=c, http=None)
    ctx.request = request
    ctx.agent_first = True
    return ctx


@pytest.mark.parametrize("version", [1, 2, 3])
def test_measured_facts_replay_the_layout_of_the_delivered_deck(tmp_path, version):
    script = """from birddeck import Deck
d = Deck("Le budget")
d.cover()
d.bullets("Actions", ["2 pistes cyclables", "3 arrêts de bus"])
d.save()
"""
    shutil.copyfile(deckcode.LIB, tmp_path / "birddeck.py")
    previous = {"art_version": version}
    for title in ("Le budget", "Le budget révisé"):
        run = deckcode._runnable(script.replace("Le budget", title), previous)
        subprocess.run([sys.executable, "-I", "-c", run], cwd=tmp_path, check=True, timeout=15)
        previous = json.loads((tmp_path / "deck.json").read_text())
        assert previous["art_version"] == version
        assert previous["slides"][1]["layout"] == ("kpis" if version == 3 else "bullets")
        deck = Presentation(tmp_path / "out.pptx")
        assert deck.slides[0].shapes.title.text == title
        assert any(s.has_text_frame and s.text == "2 pistes cyclables" for s in deck.slides[1].shapes) == (version < 3)


def test_the_check_refuses_files_processes_dunders_and_other_modules():
    assert deckcode.check(SCRIPT) == []
    assert any("import os" in p for p in deckcode.check("import os\n" + SCRIPT))
    assert any("open()" in p for p in deckcode.check(SCRIPT + "open('x')\n"))
    assert any("__class__" in p for p in deckcode.check(SCRIPT + "().__class__\n"))
    assert any("subprocess" in p for p in deckcode.check("import subprocess\n" + SCRIPT))
    assert any("save()" in p for p in deckcode.check("from birddeck import Deck\nd = Deck('x')\n"))
    # a source's web address is text, not an access
    assert deckcode.check(SCRIPT.replace("d.cover(", "d.source(1, 'Insee', 'https://www.insee.fr')\nd.cover(")) == []


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not here")
def test_chart_repair_changes_the_right_point_even_if_the_requested_value_already_exists(cfg, tmp_path):
    import zipfile

    import openpyxl

    script = """from birddeck import Deck
d = Deck("Ateliers de lecture", theme="forest")
d.cover()
d.chart("Participation par secteur", "column", ["Nord", "Sud", "Ouest"], {"Taux": [18, 23, 12]}, unit="%")
d.bullets("Prochains ateliers", ["Préparer les livres.", "Prévenir les bénévoles."])
d.save()
"""
    first = _ctx(cfg, tmp_path, "Fais trois diapositives sur les ateliers de lecture.")
    deckcode.run(None, {"code": script}, _Run(), first)
    original = tmp_path / first.files[0]
    saved = original.read_bytes()
    edit = _ctx(cfg, tmp_path, "Sur la diapo 2, remplace 18 % par 23 %.")
    edit.vision = True
    with pytest.raises(guard.ToolError, match="slide 2.*chart"):
        deckcode.run(None, {"path": original.name, "replace": [{"old": "[18,", "new": "[20,"}]}, _Run(), edit)
    assert not edit.files
    result = deckcode.run(None, {"replace": [{"old": "[20,", "new": "[23,"}]}, _Run(), edit)
    assert original.read_bytes() == saved and len(edit.files) == 1
    revised = tmp_path / edit.files[0]
    assert revised.name.endswith("-v2.pptx") and edit.step_info["deck"]["changed_slides"] == [2]
    assert "slide numbers in order: 2)" in result
    for path, values in [(original, [18, 23, 12]), (revised, [23, 23, 12])]:
        slides = Presentation(path).slides
        chart, = [s.chart for s in slides[1].shapes if s.has_chart]
        assert list(chart.series[0].values) == values
        assert [c.label for c in chart.plots[0].categories] == ["Nord", "Sud", "Ouest"]
        assert f"Nord {values[0]} %" in slides[1].notes_slide.notes_text_frame.text
        with zipfile.ZipFile(path) as archive:
            workbook, = [name for name in archive.namelist() if name.endswith(".xlsx")]
            sheet = openpyxl.load_workbook(io.BytesIO(archive.read(workbook)), data_only=True).active
            assert list(sheet.values)[1:] == list(zip(["Nord", "Sud", "Ouest"], values, strict=True))


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not here")
def test_drawn_diagram_reopens_with_editable_labels_and_only_the_corrected_slide_changes(cfg, tmp_path):
    script = """from birddeck import Deck
d = Deck("La collecte des fruits", theme="forest")
d.cover()
d.custom("Le camion conduit les pommes du verger au marché", source="Circuit communiqué")
d.draw("arrow", 35, 38, 30, 24)
d.label("Verger", 0, 30, 32, 40, size=28, bold=True)
d.label("Marché", 68, 30, 32, 40, size=28, bold=True)
d.save(sources_slide=False)
"""
    ctx = _ctx(cfg, tmp_path, "Fais 2 diapositives avec un schéma du trajet des pommes.")
    assert "d.draw(" in deckcode.schema()["function"]["description"]
    deckcode.run(None, {"code": script}, _Run(), ctx)
    original = tmp_path / ctx.files[0]
    edited = _ctx(cfg, tmp_path, "Remplace Marché par Halle sur le schéma.")
    deckcode.run(None, {"path": original.name, "replace": [{"old": "Marché", "new": "Halle"}]}, _Run(), edited)
    assert edited.step_info["deck"]["changed_slides"] == [2]
    for path, target in [(original, "Marché"), (tmp_path / edited.files[0], "Halle")]:
        data = path.read_bytes()
        slide = Presentation(io.BytesIO(data)).slides[1]
        assert target in {shape.text for shape in slide.shapes if shape.has_text_frame}
        assert target in slide.notes_slide.notes_text_frame.text
        assert not any(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for shape in slide.shapes)
        assert deckcode.embedded(data)[1]["slides"][1]["layout"] == "custom"


def test_error_of_keeps_birddecks_message():
    err = 'Traceback…\n  File "<string>", line 4\nbirddeck.DeckError: slide 4 (timeline): 7 dates, 2 to 6\nslide 5 (x): y'
    assert deckcode.error_of(err) == "slide 4 (timeline): 7 dates, 2 to 6\nslide 5 (x): y"


def test_the_script_rides_inside_the_pptx_and_powerpoint_parts_stay_valid(tmp_path):
    from birds.canvas import birddeck

    d = birddeck.Deck("T", folder=str(tmp_path))
    d.cover()
    d.bullets("Un", ["a", "b"])
    d.save()
    data = deckcode.embed((tmp_path / "out.pptx").read_bytes(), SCRIPT, {"title": "T"})
    assert deckcode.embedded(data) == (SCRIPT, {"title": "T"})
    assert len(Presentation(io.BytesIO(data)).slides) == 2  # still a deck python-pptx (and PowerPoint) opens
    assert deckcode.embedded((tmp_path / "out.pptx").read_bytes()) is None


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice required")
def test_repair_covered_label_before_delivery(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path, "Fais 2 diapositives avec un panneau vert portant le mot Soleil.")
    label = 'd.label("Soleil", 30, 40, 40, 15)'
    panel = 'd.draw("rect", 25, 30, 50, 45, color="accent")'
    script = f"""from birddeck import Deck
d = Deck("Énergie solaire", theme="forest")
d.cover()
d.custom("Trajet de la lumière")
{label}
{panel}
d.save()
"""
    with pytest.raises(guard.ToolError, match=r"slide 2 .*Soleil.*fully hidden"):
        deckcode.run(None, {"code": script}, _Run(), ctx)
    assert not ctx.files
    fix = {"replace": [{"old": f"{label}\n{panel}", "new": f"{panel}\n{label}"}]}
    deckcode.run(None, fix, _Run(), ctx)
    info = ctx.step_info["deck"]
    assert info["rendered"] and info["checked"] and not info["defects"]
    assert len(ctx.files) == 1
    assert Presentation(tmp_path / ctx.files[0]).slides[1].shapes[-1].text == "Soleil"


def test_undated_sales_deck_repair(cfg, tmp_path, monkeypatch):
    ctx = _ctx(cfg, tmp_path, "Fais 3 diapositives. Ventes du T1 au T4 en k€ : 42, 59, 51, 76. "
               "Objectifs : 45, 50, 55, 60. Termine par une décision.")
    script = """from birddeck import Deck
d = Deck("Studio Frêne · Ventes 2026")
d.cover()
d.chart("Ventes et objectifs", "column", ["T1", "T2", "T3", "T4"],
        {"Ventes": [42, 59, 51, 76], "Objectifs": [45, 50, 55, 60]}, unit="k€")
d.closing("Décision", ["Valider le bilan", "Fixer les objectifs 2027"])
d.save()
"""
    monkeypatch.setattr(deckrender, "render", lambda *_: [])
    with pytest.raises(guard.ToolError, match=r"2026 \(slide 1\).*2027 \(slide 3\)"):
        deckcode.run(None, {"code": script}, _Run(), ctx)
    assert not ctx.files
    fix = {"replace": [{"old": "Ventes 2026", "new": "Ventes de T1 à T4"},
                       {"old": "objectifs 2027", "new": "objectifs du prochain exercice"}]}
    deckcode.run(None, fix, _Run(), ctx)
    assert ctx.step_info["deck"]["defects"] == 0 and len(ctx.files) == 1
    slides = Presentation(tmp_path / ctx.files[0]).slides
    chart, = [s.chart for s in slides[1].shapes if s.has_chart]
    assert [list(s.values) for s in chart.series] == [[42, 59, 51, 76], [45, 50, 55, 60]]
    assert [c.label for c in chart.plots[0].categories] == ["T1", "T2", "T3", "T4"]
    text = " ".join(s.text for slide in slides for s in slide.shapes if s.has_text_frame)
    assert "2026" not in text and "2027" not in text and "prochain exercice" in text
    # No extra round or lost delivery after the last script. The unresolved years are disclosed.
    ctx = _ctx(cfg, tmp_path, ctx.request)
    ctx._deck_runs = deckcode.MAX_RUNS - 1
    result = deckcode.run(None, {"code": script}, _Run(), ctx)
    assert ctx.step_info["deck"]["defects"] == 1 and "2027 (slide 3)" in result


def test_unverified_year_stops_delivery_and_can_be_repaired_in_place(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path, "Fais une présentation sur les ventes de ventes.xlsx.")
    ctx.fetched.append(["file", "Trimestre | Ventes\nT1 | 2,0\nT2 | 2,2\nT3 | 2,4"])
    with pytest.raises(guard.ToolError, match="cover adds 2026"):
        deckcode.run(None, {"code": SCRIPT}, _Run(), ctx)
    assert not ctx.files
    fix = {"replace": [{"old": "T3 2026", "new": "T3"}]}
    deckcode.run(None, fix, _Run(), ctx)
    assert len(ctx.files) == 1
    slide = Presentation(tmp_path / ctx.files[0]).slides[0]
    assert not any("2026" in s.text for s in slide.shapes if s.has_text_frame)


@pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("pdftoppm"), reason="LibreOffice is not here")
def test_a_deck_is_made_rendered_checked_and_then_edited_as_its_next_version(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path)
    text = deckcode.run(None, {"code": SCRIPT}, _Run(), ctx)
    assert "File created" in text and "big_number" in text
    assert len(ctx.files) == 1 and ctx.files[0].endswith(".pptx")
    data = (tmp_path / ctx.files[0]).read_bytes()
    prs = Presentation(io.BytesIO(data))
    assert [s.shapes.title.text_frame.text for s in prs.slides][:2] == ["Résultats du trimestre", "Un trimestre record"]
    assert sum(1 for s in prs.slides for sh in s.shapes if getattr(sh, "has_chart", False) and sh.has_chart) == 1
    prev = ctx.step_info["preview"]
    assert prev["v"] == 2 and prev["rendered"] and len(prev["slides"]) == len(prs.slides)
    assert all(prev["media"][s["shapes"][0]["img"]] for s in prev["slides"])  # the rendered pictures themselves
    assert ctx.step_info["deck"]["layouts"] >= 6
    # Repeating the creation with or without the filename never starts a second VM run.
    from unittest.mock import patch

    from birds.harness import runner

    with patch.object(runner, "execute", side_effect=AssertionError("unexpected rebuild")):
        for args in ({"code": SCRIPT}, {"path": Path(ctx.files[0]).name, "code": SCRIPT}):
            repeated = deckcode.run(None, args, _Run(), ctx)
            assert "already delivered" in repeated and len(ctx.files) == 1
            assert ctx._deck_runs == 0
    # the conversation's context now names the deck with its script; a follow-up changes it as its next version
    ctx2 = _ctx(cfg, tmp_path, "mets la diapo des indicateurs en premier")
    ctx2.deck_native = True
    line = deckcode.context_line(ctx2, "fr")
    assert "make_deck" in line and "d.kpis(" in line
    name = Path(ctx.files[0]).name
    kpis = SCRIPT[SCRIPT.index("d.kpis("):SCRIPT.index("d.chart(")]
    edits = [{"old": kpis, "new": ""}, {"old": "d.big_number(", "new": kpis + "d.big_number("}]
    text2 = deckcode.run(None, {"path": name, "replace": edits}, _Run(), ctx2)
    assert "version 2" in text2
    v2 = Presentation(io.BytesIO((tmp_path / ctx2.files[0]).read_bytes()))
    assert v2.slides[1].shapes.title.text_frame.text == "Les indicateurs clés"
    assert ctx2.files[0].endswith("-v2.pptx") and (tmp_path / ctx.files[0]).exists()


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not here")
def test_style_advice_does_not_block_the_first_delivery(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path, "Fais une présentation sur le vélo")
    same = SCRIPT.replace('d.big_number("2,4 M€"', 'd.bullets("Un", ["a", "b"])\nd.bullets("Deux", ["c", "d"])\n'
                          'd.bullets("Trois", ["e", "f"])\nd.big_number("2,4 M€"')
    text = deckcode.run(None, {"code": same}, _Run(), ctx)
    assert "Optional design feedback" in text and "three bullets slides in a row" in text
    assert len(ctx.files) == 1 and not ctx._deck_fixed
    saved = deckcode.embedded((tmp_path / ctx.files[0]).read_bytes())[1]
    assert not saved["defects"] and saved["design_suggestions"]


TREES = "Fais une présentation sur les sapins de noels en plastique ou des vrais ? un choix difficile"
TREE_DECK = '''from birddeck import Deck
d = Deck("Sapin naturel ou artificiel ?", theme="forest")
d.cover()
d.bullets("Le naturel apporte une odeur de forêt", ["Choisir un arbre frais", "Arroser le pied"])
d.bullets("Le plastique se range", ["Démonter le sapin", "Conserver le carton"])
d.bullets("La collecte varie selon la commune", ["Vérifier la date", "Retirer les décorations"])
d.compare("Le choix dépend de la place disponible", ["Naturel", "Artificiel"], [("Après Noël", "Collecte", "Stockage"), ("Entretien", "Eau", "Dépoussiérage")])
d.save()
'''
TREE_FIX = {"replace": [
    {"old": 'd.bullets("Le plastique se range", ["Démonter le sapin", "Conserver le carton"])',
     "new": 'd.steps("Le plastique se range (32 €)", [("Démonter", "Séparer les branches"), ("Ranger", "Conserver le carton")])'},
    {"old": 'd.bullets("La collecte varie selon la commune", ["Vérifier la date", "Retirer les décorations"])',
     "new": 'd.two_columns("Préparer la collecte", ("En mairie", ["Vérifier la date"]), ("À la maison", ["Retirer les décorations"]))'},
]}


@pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("pdftoppm"), reason="LibreOffice is not here")
def test_last_script_reaches_layout_then_a_changed_deck_can_finish(cfg, tmp_path):
    from types import SimpleNamespace

    from birds.harness import doccode

    ctx = _ctx(cfg, tmp_path, TREES + " Indique le prix de 32 €.")
    ctx.deck_native = True
    for theme in ("pine", "spruce", "fir"):
        with pytest.raises(guard.ToolError, match="unknown theme"):
            deckcode.run(None, {"code": TREE_DECK.replace("forest", theme)}, _Run(), ctx)
    with pytest.raises(guard.ToolError, match="figures of the request are missing"):
        deckcode.run(None, {"code": TREE_DECK}, _Run(), ctx)
    assert not ctx.files and ctx._deck_runs == deckcode.MAX_RUNS
    assert doccode.unfinished([SimpleNamespace(tool="make_deck", error="layout")], ctx) == "make_deck"
    for old in (TREE_DECK + "# no change", TREE_DECK.replace("forest", "pine")):
        with pytest.raises(guard.ToolError, match="changed script"):
            deckcode.run(None, {"code": old}, _Run(), ctx)
    with pytest.raises(guard.ToolError, match="same deck"):
        deckcode.run(None, {"path": "other.pptx", **TREE_FIX}, _Run(), ctx)
    assert not ctx.files and ctx._deck_runs == deckcode.MAX_RUNS
    deckcode.run(None, TREE_FIX, _Run(), ctx)
    assert len(ctx.files) == 1 and not ctx._deck_repair
    data = (tmp_path / ctx.files[0]).read_bytes()
    assert len(Presentation(io.BytesIO(data)).slides) == 5
    manifest = deckcode.embedded(data)[1]
    assert manifest["slides"][2]["layout"] == "steps"
    assert not manifest["defects"]


@pytest.mark.parametrize("failure", ["same", "timeout", "last_repair"])
def test_no_extra_script_for_a_stalled_deck_or_a_second_layout_retry(cfg, tmp_path, failure, monkeypatch):
    from birds.harness import runner

    ctx = _ctx(cfg, tmp_path, TREES + " Indique le prix de 32 €.")
    bad = TREE_DECK.replace("forest", "pine")
    execute = runner.execute

    def script(cfg, code, **kwargs):
        if failure == "timeout" and ctx._deck_runs == 2 and "from birddeck import Deck" in code:
            return {"exit_code": 1, "timed_out": True}
        return execute(cfg, code, **kwargs)

    monkeypatch.setattr(runner, "execute", script)
    monkeypatch.setattr(deckrender, "render", lambda *_: [b"unused"])  # layout from the native PPTX itself
    for theme in ("pine", "spruce", "fir"):
        with pytest.raises(guard.ToolError, match="unknown theme|timed out"):
            deckcode.run(None, {"code": bad if failure == "same" else bad.replace("pine", theme)}, _Run(), ctx)
    with pytest.raises(guard.ToolError, match="unknown theme|figures of the request are missing"):
        deckcode.run(None, {"code": bad if failure == "same" else TREE_DECK}, _Run(), ctx)
    if failure == "last_repair":
        with pytest.raises(guard.ToolError, match="No attempts remain"):
            deckcode.run(None, {"code": bad.replace("pine", "holly")}, _Run(), ctx)
    assert ctx._deck_runs == (5 if failure == "last_repair" else 4) and not ctx.files
    with pytest.raises(guard.ToolError, match="already ran"):
        deckcode.run(None, TREE_FIX, _Run(), ctx)
    assert not deckcode.can_run(ctx) and not ctx.files


def test_a_library_error_goes_back_with_the_slide_and_the_fix(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path)
    bad = SCRIPT.replace('d.cover(kicker="T3 2026")', 'd.cover(image="photo.jpg")')
    with pytest.raises(guard.ToolError) as e:
        deckcode.run(None, {"code": bad}, _Run(), ctx)
    assert "slide 1 (cover): image 'photo.jpg' is unknown" in str(e.value)
    with pytest.raises(guard.ToolError) as e:
        deckcode.run(None, {"code": "import os\n" + SCRIPT}, _Run(), ctx)
    assert "may not run" in str(e.value)


def test_the_render_checks_find_spills_and_repeats(tmp_path):
    from PIL import Image

    man = {"title": "T", "slides": [{"n": i + 1, "layout": "bullets", "title": "x", "boxes": [
        {"role": "item", "x": 1, "y": 2, "w": 4, "h": 1, "pt": 12, "text": "a"},
        {"role": "item", "x": 1.5, "y": 2.2, "w": 4, "h": 1, "pt": 18, "text": "b"}]} for i in range(3)]}
    buf = io.BytesIO()
    im = Image.new("RGB", (960, 540), "white")
    im.paste((0, 0, 0), (800, 450, 900, 520))  # ink where no shape is
    im.save(buf, "JPEG")
    from birds.canvas import birddeck

    d = birddeck.Deck("T", folder=str(tmp_path))
    d.cover()
    d.bullets("U", ["a", "b"])
    d.bullets("V", ["a", "b"])
    d.save()
    out = deckrender.check((tmp_path / "out.pptx").read_bytes(), man, [buf.getvalue()] * 3, "CA 2,4 M€")
    text = "\n".join(out)
    assert "under 14 pt" in text and "overlap" in text and "three bullets" in text
    assert "spills outside" in text and "2,4" in text


def test_the_agent_offers_make_deck_with_a_runner_and_hints_it_for_a_new_deck(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path)
    assert agentfirst.deck_on(ctx, ctx.config) and ctx.deck_native
    names = [t["function"]["name"] for t in agentfirst.schemas([], False, None, deck=True)]
    assert "make_deck" in names and "make_deck" in agentfirst.META
    assert "make_deck" not in [t["function"]["name"] for t in agentfirst.schemas([], False, None)]
    line, hinted = agentfirst.hint("Fais une présentation sur la tour Eiffel", False, "fr", {"make_slides"},
                                   deck=True)  # fmt: skip
    assert hinted == ["make_deck"]
    _l, hinted4b = agentfirst.hint("Fais une présentation sur la tour Eiffel", False, "fr", {"make_slides"})
    assert hinted4b == ["make_slides"]
    slides = {"type": "function", "function": {"name": "make_slides", "description": "Make slides.",
                                               "parameters": {"type": "object", "properties": {}}}}  # fmt: skip
    assert not agentfirst.adapt([slides], ctx)
    os.environ[deckcode.ENV] = "0"
    try:
        assert not deckcode.offered(ctx.config)
    finally:
        del os.environ[deckcode.ENV]
    assert json.dumps(deckcode.schema())  # a plain JSON schema


def test_short_decks_get_optional_guidance_only_unless_the_person_named_the_length(tmp_path):
    from birds.canvas import birddeck

    d = birddeck.Deck("T", folder=str(tmp_path))
    d.cover()
    d.big_number("330 m", "de haut", title="Haute")
    d.closing("À retenir", ["a b", "c d"])
    d.save()
    man = json.loads((tmp_path / "deck.json").read_text())
    data = (tmp_path / "out.pptx").read_bytes()
    advice = []
    assert not deckrender.check(data, man, [], "Fais une présentation sur X", suggestions=advice)
    assert any("only 1 content slide" in x for x in advice)
    assert not any("at least" in x for x in advice)
    framing = {"slides": [man["slides"][0], man["slides"][-1]]}
    assert any("no substantive content" in x for x in deckrender.check(b"", framing, [], "Fais une présentation sur X",
                                                                     suggestions=[]))
    assert not any("content slides" in x for x in deckrender.check(data, man, [], "Fais 3 diapos sur X"))


def test_with_make_deck_the_template_deck_is_never_loadable():
    tools = [{"type": "function", "function": {"name": n, "description": "x", "parameters": {}}}
             for n in ("make_slides", "make_document", "web_search")]
    shown, later = agentfirst.split(tools, deck=True)
    assert "make_slides" not in shown and not later
    shown4b, later4b = agentfirst.split(tools)
    assert "make_slides" in shown4b and not later4b


def test_a_search_for_a_presentation_points_to_make_deck():
    from types import SimpleNamespace

    tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": {"properties": {}}}}
             for n, d in (("make_slides", "Make a presentation deck."), ("make_map", "A map."))]
    agent = SimpleNamespace(tools=tools)
    ctx = SimpleNamespace(deferred={"make_slides", "make_map"}, deck_native=True)
    out = agentfirst._search(agent, {"query": "présentation presentation"}, None, ctx)
    assert "make_deck" in out and "make_slides" not in ctx.deferred
    out = agentfirst._search(agent, {"query": "make_slides"}, None, ctx)
    assert "make_deck" in out and "- make_slides:" not in out
    ctx4b = SimpleNamespace(deferred={"make_slides"}, deck_native=False)
    assert "- make_slides:" in agentfirst._search(agent, {"query": "presentation"}, None, ctx4b)
    index = agentfirst.schemas([tools[0]], False, None, deck=True)
    assert "make_deck" in json.dumps(index) and "make_slides" not in json.dumps(index)


def test_exact_total_and_single_insertion_keep_short_deck_and_version(cfg, tmp_path):
    """Live case: an extra closing, then a spurious second Actions page to reach the default minimum."""
    short = '''from birddeck import Deck
d = Deck("Mobilité 2027")
d.cover(kicker="Mairie")
d.bullets("Diagnostic", ["600 trajets par jour"], message="600 trajets par jour")
d.bullets("Actions", ["2 pistes cyclables", "3 arrêts de bus"])
d.timeline("Calendrier janvier à juin", [("Janvier", "Début"), ("Juin", "Fin")])
d.save()
'''
    extra = 'd.closing("Synthèse", ["600 trajets par jour", "2 pistes cyclables"])\n'
    ctx = _ctx(cfg, tmp_path, "Fais un PowerPoint de 4 diapositives avec un titre puis diagnostic, actions, calendrier.")
    for _ in range(2):
        with pytest.raises(guard.ToolError, match="exactly 4 slides"):
            deckcode.run(None, {"code": short.replace("d.save()", extra + "d.save()")}, _Run(), ctx)
        assert not ctx.files
    deckcode.run(None, {"replace": [{"old": extra, "new": ""}]}, _Run(), ctx)
    source = tmp_path / ctx.files[0]
    assert len(Presentation(source).slides) == 4
    next_ctx = _ctx(cfg, tmp_path, "Remplace 600 par 720 en diapo 2, ajoute après la 3 une diapo titrée « Budget » "
                    "indiquant 120 000 €. Garde le calendrier en dernier.")
    insert = 'd.big_number("120 000 €", "budget", title="Budget")\n'
    double = 'd.two_columns("Autres actions", ("Vélo", ["Deux pistes"]), ("Bus", ["Trois arrêts"]))\n'
    wrong = short.replace("600", "720").replace("d.timeline(", insert + double + "d.timeline(")
    with pytest.raises(guard.ToolError, match="exactly 5 slides"):
        deckcode.run(None, {"path": source.name, "code": wrong}, _Run(), next_ctx)
    assert not next_ctx.files
    deckcode.run(None, {"replace": [{"old": double, "new": ""}]}, _Run(), next_ctx)
    assert next_ctx.files[0].endswith("-v2.pptx")
    slides = Presentation(tmp_path / next_ctx.files[0]).slides
    assert [s.shapes.title.text for s in slides] == [
        "Mobilité 2027", "Diagnostic", "Actions", "Budget", "Calendrier janvier à juin"]
    text = " ".join(sh.text for slide in slides for sh in slide.shapes if sh.has_text_frame)
    assert "600" not in text and "720" in text and "120 000 €" in text
    assert len(Presentation(source).slides) == 4


def test_structure_guard_does_not_turn_ranges_or_slide_references_into_totals():
    old = {"slides": [{"title": t} for t in ("Titre", "Diagnostic", "Actions", "Calendrier")]}
    new = {"slides": old["slides"] + [{"title": "Budget"}]}
    for ask in ("4 à 6 diapos", "3–5 slides", "up to 6 slides", "environ 6 diapos", "4 slides of content"):
        assert not deckrender.structure_problems(ask, new), ask
    for ask in ("Fais quatre diapos", "Make a four-slide deck", "I want exactly 4 slides"):
        assert deckrender.structure_problems(ask, new), ask
    assert not deckrender.structure_problems("Corrige les 2 diapositives du début", old, old)
    problems = deckrender.structure_problems("Ajoute une diapositive après la 3. Garde le calendrier en dernier.", new, old)
    assert len(problems) == 2 and "after slide 3" in problems[0] and "last slide" in problems[1]
    legacy = {"slides": old["slides"] + [{"title": "Résumé", "layout": "closing"}]}
    fixed = {"slides": old["slides"][:3] + [{"title": "Budget"}, old["slides"][-1]]}
    assert not deckrender.structure_problems("Ajoute après la 3 une diapo. Garde le calendrier en dernier.", fixed, legacy)


def test_revision_checks_the_visible_figure_at_the_requested_position_only():
    old = {"slides": [{"title": "Trajets"}, {"boxes": [{"role": "item", "text": "600 trajets par jour"},
                                                       {"role": "number", "text": "2"}]}]}
    elsewhere = {"boxes": [{"role": "value", "text": "720"}]}
    note_only = {"slides": [old["slides"][0], {**old["slides"][1], "notes": "720"}, elsewhere]}
    stale = {"slides": [old["slides"][0], {"boxes": [*old["slides"][1]["boxes"], *elsewhere["boxes"]]}]}
    fixed = {"slides": [old["slides"][0], elsewhere, old["slides"][1]]}
    for ask in ("change uniquement le nombre de trajets à 720 en diapo 2",
                "Remplace 600 par 720 en diapo 2", "Replace 600 with 720 on slide 2"):
        for wrong in (note_only, stale):
            assert "slide 2 must show 720" in deckrender.structure_problems(ask, wrong, old)[0]
        assert not deckrender.structure_problems(ask, fixed, old)
    # A comparison may legitimately need both numbers.
    assert not deckrender.structure_problems("Compare 600 et 720 en diapo 2", stale, old)
    assert not deckrender.structure_problems("Ne remplace pas 600 par 720 en diapo 2", old, old)


def test_long_slide_error_keeps_the_cause_in_the_chat_preview():
    issue = "TypeError: Deck.timeline() got an unexpected keyword argument 'caption'"
    trace = '  File "<string>", line 27\n ], message="Très long"\n' + '^' * 1800 + '\n' + issue
    hint = deckcode.error_of(trace)
    assert hint.startswith(issue)
    assert "events" in hint and "message" in hint and "line 27" in hint and "^^" not in hint
