"""Kit styles must survive the same multipage navigation in the preview and in the exported files."""

import pytest

from birds.canvas import codekit, turn


def page(name, head=""):
    return {"name": name, "lang": "html", "text": f'<html><head>{head}</head><body class="wrap">Site</body></html>'}


def test_every_page_links_the_shared_kit_before_its_own_styles():
    css = '<link href="style.css" rel="stylesheet">'
    source = [
        page("index.html", css),
        page("bottes.html", "<!-- kit.css -->\n" + css),
        page("sacs/index.html", '<style>.brand {color:var(--ink)}</style>'),
        page("sacs/ville/fiche.html", "<style>p{margin:0}</style>\r\n<link rel='stylesheet' href='../kit.css?v=2'>"),
        {"name": "style.css", "lang": "css", "text": ":root{--accent:#bb5200}"},
    ]
    linked = codekit.apply_kit(source)
    assert [f["name"] for f in linked].count("kit.css") == 1
    pages = {f["name"]: f["text"] for f in linked if f["lang"] == "html"}
    for name in ("index.html", "bottes.html"):
        assert pages[name].index('href="kit.css"') < pages[name].index(css)
    assert pages["sacs/index.html"].index('href="../kit.css"') < pages["sacs/index.html"].index("<style>")
    nested = pages["sacs/ville/fiche.html"]
    assert nested.count("kit.css") == 1 and nested.index("href='../../kit.css?v=2'") < nested.index("<style>")
    assert source[0]["text"] == page("index.html", css)["text"]
    assert codekit.apply_kit(linked) == linked


def test_a_second_edit_restores_only_the_bird_link_and_keeps_the_manual_content():
    base = codekit.apply_kit([page("index.html")])
    update = page("collections/bottes.html", '<link rel="stylesheet" href="../style.css">')
    update["text"] = update["text"].replace("Site", '<img src="../bottes.jpg" alt="Bottes en cuir">')
    fixed, = codekit.guard_patch([update], base)
    assert fixed["text"].replace('<link rel="stylesheet" href="../kit.css">' + "\n", "") == update["text"]
    assert fixed != update
    assert codekit.guard_patch([fixed], base) == [fixed]
    for free in ([], [{"name": "kit.css", "lang": "css", "text": ".brand { margin: 0 }"}]):
        assert codekit.guard_patch([update], free) == [update]


def test_an_independent_design_in_a_sibling_file_is_preserved():
    free = page("poster.html", "<style>" + ".item{padding:10px}" * 10 + "</style>")
    linked = codekit.apply_kit([page("index.html"), free])
    assert linked[-1] == free
    assert codekit.guard_patch([free], linked) == [free]


@pytest.mark.parametrize(("lang", "words", "terms"), [
    ("fr", "Mets tout le site en orange et ajoute des photos", ("manuelles", "photos", "légendes", "chemins relatifs")),
    ("en", "Use orange across the site and add photos", ("manual", "photos", "captions", "relative paths")),
])
def test_free_site_edits_keep_the_compound_request_and_require_visual_checks(lang, words, terms):
    kit = {"free": True, "template": "none"}
    assert 'aria-current="page"' in codekit.context(kit, lang)
    base = {"kind": "code", "code": {"files": [page("index.html")], "kit": kit}}
    prompt = turn.turn_message(turn.Plan(mode="patch", aid="a1", kind="code", base=base), words, lang)
    assert words in prompt and all(term in prompt for term in (*terms, "360", "1280"))
