"""The page check names a file that is not what its name says: an entry page that is a script, a script that needs
``type="module"`` (production, 17/12/2026: « Cannot use import statement outside a module », index.html shown as
text). The second half runs the real check_page.cjs in Chromium with Bird's own bundler, frame and CSP."""
from birds.canvas import pagecheck
from tests.test_page_kind import JS, PAGE
from tests.test_runner_check import body, needs_browser, page
from tests.test_runner_layout import render


def _doc(**files):
    return {"kind": "code", "code": {"files": [{"name": n, "lang": n.rsplit(".", 1)[-1], "text": t}
                                               for n, t in files.items()]}}


def test_page_check_names_the_file_that_is_a_script_and_the_script_that_needs_a_module():
    clean = pagecheck.PageCheck(status="checked", rendered=True, overflow={360: 0, 1280: 0})
    hints = pagecheck.kind_hints(clean, _doc(**{"index.html": JS, "script.js": "console.log(1)"}))
    assert len(hints) == 1 and hints[0].startswith("index.html does not contain HTML: it holds JavaScript")
    assert "project_write" in hints[0] and "script.js" in hints[0] and "Do not patch lines" in hints[0]
    assert pagecheck.kind_hints(clean, _doc(**{"index.html": PAGE, "script.js": JS})) == []
    error = pagecheck.PageError("Uncaught SyntaxError: Cannot use import statement outside a module", "", 1)
    broken = pagecheck.PageCheck(status="checked", rendered=True, errors=(error,), errors_total=1,
                                 overflow={360: 0, 1280: 0})
    hints = pagecheck.kind_hints(broken, _doc(**{"index.html": PAGE, "script.js": JS, "util.js": "var a = 1;"}))
    assert hints == ['script.js uses import / export: load it with <script type="module" src="script.js"></script> '
                     "(a classic <script> cannot import)."]
    export = pagecheck.PageError("Uncaught SyntaxError: Unexpected token 'export'", "", 1)
    broken = pagecheck.PageCheck(status="checked", rendered=True, errors=(export,), errors_total=1)
    assert "util.js" in pagecheck.kind_hints(broken, _doc(**{"index.html": PAGE, "util.js": "export const n = 7;"}))[0]
    assert pagecheck.kind_hints(pagecheck.unavailable("runner_down"), _doc(**{"index.html": JS})) == []


SCENE = ('import * as THREE from "three";\nconst renderer = new THREE.WebGLRenderer({canvas: document.querySelector("#c")});\n'
         'const scene = new THREE.Scene();\nscene.add(new THREE.Mesh(new THREE.BoxGeometry(), '
         'new THREE.MeshBasicMaterial({color: 0xc0392b})));\nconst camera = new THREE.PerspectiveCamera(60, 1, .1, 10);\n'
         'camera.position.z = 3;\nrenderer.render(scene, camera);\n'
         'document.querySelector("#hud").textContent = "three r" + THREE.REVISION;\n')
SHELL = ('<!doctype html><html lang="fr"><head><meta name="viewport" content="width=device-width">'
         '<link rel="stylesheet" href="style.css"></head><body><p id="hud">…</p><canvas id="c" width="300" '
         'height="200"></canvas><script src="script.js"></script></body></html>')


@needs_browser
def test_the_three_file_page_with_a_classic_tag_and_a_three_import_passes_the_page_check(tmp_path):
    task = body(page(SHELL, **{"style.css": "body{margin:0}", "script.js": SCENE}), "module", clicks=False,
                budget_s=14)
    report = render(tmp_path, task)
    check = pagecheck.parse(report)
    assert check.ok and not report["errors_total"], report["errors"]
    assert not report["vendor_missing"] and not report.get("network_blocked")
    assert pagecheck.kind_hints(check, task["doc"]) == []


@needs_browser
def test_the_page_check_reports_an_entry_page_that_is_a_script_and_names_it(tmp_path):
    task = body(page(JS, **{"script.js": SCENE}), "notpage", clicks=False, budget_s=14)
    report = render(tmp_path, task)
    check = pagecheck.parse(report)
    assert not check.ok and report["errors_total"] == 1
    assert "index.html ne contient pas de HTML" in report["errors"][0]["text"]
    assert "index.html holds no HTML" in report["errors"][0]["text"]
    assert not any("outside a module" in e["text"] for e in report["errors"])
    assert pagecheck.kind_hints(check, task["doc"])[0].startswith("index.html does not contain HTML")
