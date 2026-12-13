"""Lucide examples are optional, local, passive, and licensed in the HTML itself."""

import hashlib
import io
import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from birds.canvas import codekit
from birds.canvas.codekit import lucide, web_patterns
from birds.engine import skills
from birds.workshop import engine


def test_pinned_license_and_passive_paths():
    license_file = Path(lucide.__file__).with_name("LUCIDE-LICENSE").read_bytes()
    assert (
        hashlib.sha256(license_file).hexdigest() == "b495047bd93a9b06913511076f504daba17d5bbeb3e0650f3bb53a4220329c57"
    )
    isc, feather = license_file.decode().split("---", 1)
    assert isc.strip() in lucide.NOTICE
    derived = set(feather.split("Feather project:", 1)[1].split("The MIT License", 1)[0].strip().split(", "))
    assert "clock" in derived and not derived.intersection(lucide.ICONS)
    assert len(lucide.ICONS) == 6
    for name in lucide.ICONS:
        svg = ET.fromstring(lucide.icon(name))
        assert svg.get("aria-hidden") == "true" and svg.get("stroke") == "currentColor"
        for item in svg:
            assert item.tag in ("path", "circle", "rect") and len(item) == 0
            assert set(item.attrib) <= {"x", "y", "cx", "cy", "width", "height", "r", "rx", "ry", "d"}


@pytest.mark.parametrize(
    ("lang", "prompt"), [("fr", "Un site avec des icônes SVG"), ("en", "A website with inline icons")]
)
def test_local_icon_guide_is_optional_and_license_travels_with_snippet(lang, prompt):
    name = "lucide-links"
    assert (
        name in codekit.hint(prompt)["patterns"] and name in codekit.schema()["properties"]["patterns"]["items"]["enum"]
    )
    selected = {"source": "model", "template": "none", "patterns": [name], "free": True}
    example = web_patterns.snippet(codekit.PATTERNS[name], lang)
    assert example.startswith(lucide.NOTICE) and len(example) < 1800
    assert example in codekit.context(selected, lang) and example in web_patterns.project_example(selected, lang)
    assert lucide.NOTICE not in codekit.context({**selected, "patterns": []}, lang)
    assert not web_patterns.project_example({**selected, "source": "fallback"}, lang)
    assert "bird-web-icons" in skills.for_turn("atelier", engine.MACHINE_TOOLS)
    assert "bird-web-icons" not in skills.for_turn("chat")
    guide = skills.render("bird-web-icons", lang)
    assert example in guide and all(lucide.icon(n) in guide for n in lucide.ICONS)
    assert len(guide) < 3800 and not any(
        s in guide for s in ("<script", "http:", "https:", "xlink:", "data:", "@import")
    )
    assert lucide.NOTICE not in skills.render("bird-code-project", lang)


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node for Bird's actual preview and ZIP")
def test_canvas_preview_and_zip_keep_svg_license():
    page = "<!doctype html><html lang='fr'><body>" + lucide.LINKS["code"] + "</body></html>"
    files = [
        {"name": "index.html", "text": page},
        {"name": "journal.html", "text": "Carnet"},
        {"name": "guide.html", "text": "Guide"},
    ]
    script = """
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
import {bundle,zip} from "./birds/web/static/canvas-code.js";
const files=JSON.parse(readFileSync(0,"utf8"));
const b=bundle({kind:"code",code:{files}});
assert.ok(b.previewable && b.html.includes(files[0].text));
assert.deepEqual(b.external,[]);
process.stdout.write(zip(files));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=json.dumps(files).encode(),
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        timeout=20,
        check=True,
    )
    with zipfile.ZipFile(io.BytesIO(out.stdout)) as saved:
        assert saved.testzip() is None
        assert saved.read("index.html").decode() == page
        assert set(saved.namelist()) == {"index.html", "guide.html", "journal.html"}
