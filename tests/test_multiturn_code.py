"""Multi-turn code projects (docs/measures/multiturn-code-2026-12-11.md): the creation rule's structure, and a game
laid out by that rule really running in the preview (bundler, import map, three.js, modules after classic scripts)
and its rules running in Node."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from birds.canvas import work as workmod

ROOT = Path(__file__).resolve().parents[1]
SPLIT = ROOT / "evals" / "multiturn_code" / "split3d"
CHROMIUM = Path("/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell")


def test_only_a_short_page_is_one_file_and_a_game_is_split_by_role():
    fr, en = workmod.NEW_PROJECT["fr"], workmod.NEW_PROJECT["en"]
    assert "Seule une page courte" in fr and "Only a short page" in en
    assert "ne mets jamais un jeu ou une application dans un seul fichier" in fr
    assert "never put a game or an application in one file" in en
    assert "Ne découpe pas une page courte en dix fichiers" in fr and "Do not split a short page into ten files" in en
    # the « small game in one index.html » of before is gone in both languages
    assert "petit jeu (une vue, peu d'état) : un seul index.html" not in fr
    assert "small game (one view, little state): one index.html" not in en
    for text in (fr, en):
        # roles named, a README that says them (later turns read it), the rules testable in Node
        for word in ("css/style.css", "main.js", "README.md", "globalThis.App", "module.exports", "node --test"):
            assert word in text, word
        # three.js files are modules placed after the classic scripts; never import/export between own files
        assert 'type=\\"module\\"' not in text and 'type="module"' in text
        assert "window.App" not in text


def test_the_split_game_fixture_follows_the_rule():
    html = (SPLIT / "index.html").read_text(encoding="utf-8")
    classic = html.index('<script src="js/game.js" defer>')
    assert all(html.index(f'<script type="module" src="js/{n}.js">') > classic for n in ("render", "input", "main"))
    assert "import" not in (SPLIT / "js" / "game.js").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_rules_file_of_a_split_game_runs_in_node():
    code = "const g=require('./js/game.js');const s=g.create();g.step(s,1,{up:true});console.log(s.car.z)"
    out = subprocess.run(["node", "-e", code], cwd=SPLIT, capture_output=True, text=True, timeout=30, check=True)
    assert out.stdout.strip() == "-5"


@pytest.mark.skipif(shutil.which("node") is None or not CHROMIUM.exists(), reason="no browser here")
def test_a_split_three_js_game_runs_in_the_preview_frame():
    """The layout the rule asks for (logic as a classic deferred script, rendering, input and start as modules that
    import "three" themselves, sharing globalThis.App) runs in the preview's own frame, bundler and three.js copy."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import multiturn_code_eval as m

    from birds.web import canvas_work

    files = {str(p.relative_to(SPLIT)): p.read_text(encoding="utf-8") for p in SPLIT.rglob("*") if p.is_file()}
    doc = canvas_work.page_doc(files, "Split", "fr")
    journeys = json.loads(m.JOURNEYS.read_text(encoding="utf-8"))["journeys"]
    gta = next(j for j in journeys if j["id"] == "gta")
    probes = [{**p, "turn": k} for k, t in enumerate(gta["turns"], 1) for p in t["probes"] if k in (1, 5)]
    got = m.probe(doc, probes, None)
    assert got.get("ok"), got
    assert got["load"]["errors"] == [] and got["load"]["webgl"]
    assert [p["ok"] for p in got["probes"]] == [True, True, True], got["probes"]
