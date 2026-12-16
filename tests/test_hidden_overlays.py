"""A generated finish panel must not cover the start menu in the preview or exported project."""
import io
import zipfile

import pytest

from birds.canvas import code, gitrepo, webfiles
from birds.web import canvas_web, canvas_work
from tests.test_atelier_page import _accept
from tests.test_code_path import store  # noqa: F401
from tests.test_runner_check import body, needs_browser
from tests.test_runner_layout import render
from tests.test_webfiles import contents, files

CSS = "/* UI */ .screen { position:absolute; inset:0; display:grid; place-items:center }"
PANELS = ('<section class="screen" id="menu"><button>Play</button></section>'
          '<section class="screen" id="finish" hidden><button>Replay</button></section>')
JS = """
const startPanel = document.querySelector('#menu'), endPanel = document.querySelector('#finish');
function checkOnly(active, inactive) {
    if (!active.getClientRects().length || inactive.getClientRects().length) throw Error("overlap");
}
function toggle(done) {
    startPanel.hidden = done;
    endPanel.hidden = !done;
}
checkOnly(startPanel, endPanel);
toggle(true);
checkOnly(endPanel, startPanel);
toggle(false);
checkOnly(startPanel, endPanel);
"""
PAGE = f'<!doctype html><html><head><style>{CSS}</style></head><body>{PANELS}<script>{JS}</script></body></html>'
LINKED = ('<!doctype html><html><head><link rel="stylesheet" href="style.css"></head>'
          f'<body>{PANELS}<script src="app.js"></script></body></html>')
RULE = '.screen[hidden]:not([hidden="until-found" i])'
SINGLE = "Tout dans un seul fichier HTML."


def test_project_exports_checked_revision_only_on_first_generation(store):  # noqa: F811
    token, repo = store.new("Jeu", {"kind": "bird"})
    markup = LINKED.replace("</body>", '<script src="other.js"></script></body>')
    source = {"index.html": markup, "style.css": CSS, "app.js": JS, "other.js": "const t = 0;"}
    head, _ = repo.commit({k: v.encode() for k, v in source.items()}, "First")
    state = {"head": head, "base": None}
    extra = {"token": token, "new": True, "words": "Crée un jeu"}
    doc = canvas_work.page_doc(source)
    assert canvas_work._organize(repo, state, dict(extra, attached=True), doc, "fr") is doc
    assert repo.ref() == head
    checked = canvas_work._organize(repo, state, extra, doc, "fr")
    snapshot = contents(code.files_of(checked))
    assert RULE in snapshot["style.css"] and {**snapshot, "style.css": CSS} == source
    assert repo.ref() == state["head"] != head
    raw, _ = repo.zip()
    with zipfile.ZipFile(io.BytesIO(raw)) as exported:
        assert {name: exported.read(name).decode() for name in exported.namelist()} == snapshot
    assert canvas_work._organize(repo, state, extra, checked, "fr") is checked
    assert len(repo.log()) == 2


def test_inline_canvas_and_first_vm_commit_agree_existing_revision_untouched(tmp_path):
    doc = canvas_work.page_doc({"index.html": PAGE})
    repairs = []
    canvas_web._web_files(doc, SINGLE, doc, repairs)
    assert not repairs and contents(code.files_of(doc)) == {"index.html": PAGE}
    canvas_web._web_files(doc, SINGLE, None, repairs)
    snapshot = contents(code.files_of(doc))
    assert len(repairs) == 1 and RULE in snapshot["index.html"]
    repo = gitrepo.Repo.init(tmp_path / "game.git")
    saved = _accept(repo, PAGE, SINGLE)
    assert repo.files_at(saved.sha) == {"index.html": snapshot["index.html"].encode()}
    assert saved.resend == ["index.html"]
    edited = _accept(repo, PAGE, SINGLE)
    assert repo.files_at(edited.sha) == {"index.html": PAGE.encode()} and not edited.resend


@pytest.mark.parametrize("html", [
    PAGE.replace(" hidden>", ' hidden="until-found">'),
    PAGE.replace(" hidden>", ' aria-hidden="true">'),
    PAGE.replace(PANELS, "<template>" + PANELS + "</template>"),
    PAGE.replace(CSS, CSS + "[hidden]{opacity:0}"),
    PAGE.replace(".screen", ".background"),
    PAGE.replace("position:absolute;", ""),
    PAGE.replace("<head>", '<head><meta http-equiv="Content-Security-Policy">'),
    PAGE.replace(JS, "document.querySelector('#finish').style.display='grid'"),
])
def test_ambiguous_cases_not_rewritten(html):
    original = files(html)
    assert webfiles.protect_hidden(original) is original


@needs_browser
def test_chromium_checks_start_finish_and_replay_at_both_widths(tmp_path):
    original = files(LINKED, **{"style.css": CSS, "app.js": JS})
    before = render(tmp_path, body(contents(original), "before", clicks=False, budget_s=14))
    assert before["errors_total"] and "overlap" in str(before["errors"])
    checked = webfiles.protect_hidden(original)
    after = render(tmp_path, body(contents(checked), "after", clicks=False, budget_s=14))
    assert not after["errors_total"] and len(after["widths"]) == 2
