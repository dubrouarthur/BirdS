"""Canvas audit of 03/12/2026 (audit4): the minutes from the user's notes, a sheet edited as its next version, a page
section named and pointed at, a component titled with its subject, a restyle that recolours the illustration, chips that
never repeat the edit just made, and the « vous » register."""

from __future__ import annotations

import pytest

from birds.canvas import code as codefiles
from birds.canvas import components, convert, dsl, intent, patch, turn
from birds.harness import nextsteps
from birds.web import backends, canvas_demo, canvas_web

NOTES = ("Fais le compte rendu de la réunion à partir de ces notes : budget validé, pilote lancé en mars, "
         "Paul gère le planning")  # fmt: skip


def test_the_minutes_title_drops_the_notes_and_names_the_deliverable():
    assert convert.subject(NOTES) == "Compte rendu de la réunion"
    assert convert.subject("Fais le compte rendu de la réunion d'équipe : budget validé") == \
        "Compte rendu de la réunion d'équipe"
    assert convert.subject("Write the minutes from these notes: budget approved") != "These notes"


def test_the_minutes_are_built_from_the_users_notes_only():
    md = canvas_demo.minutes_from_notes(NOTES, "fr")
    assert "- Budget validé" in md and "- Pilote lancé en mars" in md
    assert "| Gérer le planning | Paul | À fixer |" in md
    assert "Lancer le pilote" not in md and "Référent" not in md  # the scripted example is gone
    assert md.count("Budget validé") == 1  # each note once
    text = canvas_demo.doc_text(convert.subject(NOTES), NOTES, "fr", NOTES)
    assert "D'après vos notes" in text and "Paul" in text and "Exemple de démonstration" not in text
    assert canvas_demo.minutes_from_notes("Fais le compte rendu de la réunion", "fr") == ""  # no notes: the example
    en = canvas_demo.minutes_from_notes("Write the minutes from these notes: budget approved, Anna handles the venue",
                                        "en")  # fmt: skip
    assert "| Handle the venue | Anna |" in en and "- Budget approved" in en


@pytest.fixture
def deck():
    return dsl.parse("---\ntitle: Plan vélo\n---\n# Contexte\n- a\n- b\n# Planning\n- T1\n- T2\n", "deck")


def test_a_component_is_titled_with_its_subject(deck):
    c = components.mentioned("Ajoute une jauge du taux de remplissage", "deck")
    assert c is not None
    assert components.subject_of("Ajoute une jauge du taux de remplissage", c) == "taux de remplissage"
    assert components.subject_of("Ajoute une jauge à la fin", c) == ""
    assert components.subject_of("Ajoute une jauge sur la diapo 3", c) == ""
    p = turn.plan("Ajoute une jauge du taux de remplissage", {"aid": "a1", "version": 1, "doc": deck, "open": True},
                  "fr")  # fmt: skip
    new = patch.apply_all(deck, p.ops)[0]
    block = new["blocks"][-1]
    assert block["title"] == "Taux de remplissage"
    assert block["parts"][0]["items"][0]["label"] == "Taux de remplissage"
    assert "taux de remplissage" in p.label.casefold() or "Taux de remplissage" in str(p.said or p.label)


def test_a_restyle_recolours_the_illustration_too():
    html = ('<html><head><link rel="stylesheet" href="kit.css"></head><body>'
            '<div class="art" style="--tone:#3047c9" role="img">✦</div>'
            '<div class="art big" style="--tone:#a8642a; inline-size: 4rem" role="img">✦</div></body></html>')  # fmt: skip
    doc = {"kind": "code", "title": "Site", "code": {"files": [{"name": "index.html", "lang": "html", "text": html},
                                                              {"name": "kit.css", "lang": "css", "text": ""}]}}  # fmt: skip
    out = intent.site_restyle(doc, {"accent": "#6D28D9"})
    page = next(f["text"] for f in out["files"] if f["name"] == "index.html")
    assert "#3047c9" not in page and "#a8642a" not in page
    assert 'style="inline-size: 4rem"' in page and "tokens.css" in page
    for tpl in ("landing", "minisite", "event"):  # a portfolio tints each work on purpose (its restyle evens them)
        path = codefiles.__file__.rsplit("/", 1)[0] + f"/codekit/templates/{tpl}/index.html"
        assert "--tone:#" not in open(path, encoding="utf-8").read(), tpl


def test_a_chip_never_repeats_the_edit_just_made():
    doc = {"blocks": [{"id": "b1", "title": "Contexte"}, {"id": "b2", "title": "Les risques"}]}
    prompt = "Ajoute une diapositive sur les risques."
    assert not nextsteps._step_fits(prompt, "", doc, "Ajoute une diapo sur les risques", "Ajoute une diapo sur les risques")
    assert not nextsteps._step_fits(prompt, "", doc, "autre chose", "Ajoute une diapo sur les risques")  # already there
    assert nextsteps._step_fits(prompt, "", {"blocks": [{"id": "b1", "title": "Contexte"}]}, "autre", "x")


def test_the_canvas_copy_says_vous():
    import inspect

    src = inspect.getsource(intent)
    for tu in ("Indique-les", "que tu cites", "Indique tes", "Indique les chiffres"):
        assert tu not in src, tu


SHEET = {"title": "Budget pilote", "columns": ["Poste", "Quantité", "Coût unitaire (€)", "Total (€)"],
         "rows": [["Hébergement", 1, 180, "=B2*C2"], ["Atelier", 2, 250, "=B3*C3"]]}  # fmt: skip


def test_a_sheet_remade_by_its_tool_is_the_next_version_of_the_open_one():
    first = backends.canvas_ref("make_sheet", SHEET, "fr")
    assert first and first["kind"] == "sheet" and first.get("version", 1) == 1
    opened = {"aid": first["aid"], "version": 1, "doc": first["doc"], "open": True}
    rows = [*SHEET["rows"], ["Total", "", "", "=SUM(D2:D3)"]]
    again = backends.canvas_ref("make_sheet", {**SHEET, "rows": rows}, "fr", opened)
    assert again["aid"] == first["aid"] and again["version"] == 2 and again["base"] == 1
    other = backends.canvas_ref("make_sheet", {**SHEET, "title": "Autre"}, "fr", opened)
    assert other["aid"] != first["aid"] and "base" not in other  # another deliverable: a new one


def test_same_deliverable_needs_same_kind_and_title():
    open_c = {"aid": "x1", "version": 3, "doc": {"kind": "sheet", "title": "Budget pilote"}}
    assert canvas_web._same_deliverable(open_c, {"kind": "sheet", "title": "budget  pilote"}) == ("x1", 3)
    assert canvas_web._same_deliverable(open_c, {"kind": "doc", "title": "Budget pilote"}) is None
    assert canvas_web._same_deliverable(None, {"kind": "sheet", "title": "Budget pilote"}) is None


PAGE = ('<!doctype html><html><body><nav><a href="#offre">Offre</a></nav><main><section id="offre"><h2>Offre</h2>'
        '</section></main></body></html>')  # fmt: skip


def _code(html):
    return {"kind": "code", "title": "Atelier", "code": {"files": [{"name": "index.html", "lang": "html", "text": html}]}}


def test_a_page_section_added_is_named_with_its_next_steps():
    new = PAGE.replace("</main>", '<section id="tarifs"><h2>Tarifs</h2><p>x</p></section></main>')
    base, doc = _code(PAGE), _code(new)
    assert codefiles.added_sections(base, doc) == ["Tarifs"]
    assert turn.code_change(base, doc, "fr") == "Section « Tarifs » ajoutée à la page"
    assert turn.code_change(base, doc, "en") == "“Tarifs” section added to the page"
    assert turn.code_change(base, base, "fr") == ""
    steps = codefiles.section_steps(doc, "Tarifs", "fr")
    assert steps[0]["label"] == "Lien « Tarifs » au menu"
    files = {f["name"]: f for f in doc["code"]["files"]}
    out = canvas_demo.nav_step(files, steps[0]["prompt"])
    assert '<a href="#tarifs">Tarifs</a></nav>' in out
    linked = _code(out.split("\n", 1)[1].rsplit("```", 1)[0])
    assert codefiles.section_steps(linked, "Tarifs", "fr") == []
    assert turn.code_change(doc, linked, "fr") == "Lien « Tarifs » ajouté au menu"
    assert turn.code_change(doc, linked, "en") == "“Tarifs” link added to the menu"


def test_the_preview_focus_script_is_valid_once_written():
    # the script canvas_web writes into the sandboxed preview: its regex survives the two string levels
    assert "replace(/\\\\s+/g" in canvas_web.FRAME_HTML  # JS source « /\\s+/ », a string value « /\s+/ »


def test_the_preview_shell_and_the_scripts_it_writes_parse(tmp_path):
    """The sandboxed preview's shell (canvas_web.FRAME_HTML) runs in node with a stub DOM: a render message with a
    part to bring into view is written, and every <script> it writes parses (a quote or an escape lost between the
    Python, JS and written-script levels blanked the preview: audit 03/12/2026)."""
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("node is not installed")
    h = canvas_web.FRAME_HTML
    shell = h[h.index("<script>") + 8: h.rindex("</script>")]
    harness = """
const out = []; let onMsg = null;
globalThis.parent = { postMessage() {} };
globalThis.addEventListener = (k, f) => { if (k === "message") onMsg = f; };
globalThis.document = { open() {}, write(x) { out.push(x); }, close() {} };
""" + shell + """
onMsg({ source: parent, data: { bird: "render", html: "<p>x</p>", focus: { id: "tarifs", text: "Nos « tarifs »" } } });
const written = out.join("");
const scripts = [...written.matchAll(/<script>([\\s\\S]*?)<\\/script>/g)].map((m) => m[1]);
if (scripts.length < 2) throw new Error("no focus script written");
for (const s of scripts) new Function(s);
console.log("ok", scripts.length);
"""
    f = tmp_path / "frame.js"
    f.write_text(harness, encoding="utf-8")
    run = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30)
    assert run.returncode == 0 and run.stdout.startswith("ok"), run.stderr[-800:]


def test_a_note_starting_with_a_common_word_is_no_owner():
    """Review of 03/12/2026: « budget pilote lancé en mars » was read « Piloter lancé en mars · Budget »."""
    md = canvas_demo.minutes_from_notes("Compte rendu : budget pilote lancé en mars, projet suit son cours, "
                                        "Paul gère le planning, Décision : on garde le prestataire", "fr")  # fmt: skip
    assert "- Budget pilote lancé en mars" in md and "| Budget |" not in md
    assert "| Projet |" not in md and "- Projet suit son cours" in md
    assert "| Gérer le planning | Paul | À fixer |" in md
    assert md.index("Décision : on garde") > md.index("# Décisions")
    md = canvas_demo.minutes_from_notes("Compte rendu : Budget pilote lancé, Marie Dupont envoie le devis", "fr")
    assert "| Envoyer le devis | Marie Dupont |" in md and "| Budget |" not in md


def test_a_second_section_of_the_same_name_is_named_and_has_its_own_id():
    one = PAGE.replace("</main>", '<section id="tarifs"><h2>Tarifs</h2></section>\n</main>')
    base, doc = _code(one), _code(one.replace("</main>", "<section><h2>Tarifs</h2></section></main>"))
    assert codefiles.added_sections(base, doc) == ["Tarifs"]  # counted, not looked up
    assert turn.code_change(base, doc, "fr") == "Section « Tarifs » ajoutée à la page"
    files = {"index.html": {"name": "index.html", "lang": "html", "text": one}}
    out = canvas_demo.pattern_step(files, "Ajoute une section tarifs", "fr")
    assert 'id="tarifs-2"' in out and out.count('id="tarifs"') == 0


def test_a_figure_given_with_the_subject_is_not_in_the_title():
    gauge = components.mentioned("ajoute une jauge du taux de remplissage de 80 %", "deck")
    assert components.subject_of("ajoute une jauge du taux de remplissage de 80 %", gauge) == "taux de remplissage"
    assert components.subject_of("add a gauge of the fill rate at 80%", gauge) == "fill rate"
    assert components.subject_of("ajoute une jauge du chiffre d'affaires 2025", gauge) == "chiffre d'affaires 2025"
