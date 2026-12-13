"""The production Atelier probe against local files and the real offline Chromium renderer."""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from birds.canvas import pagecheck
from birds.web.canvas_web import FRAME_CSP, FRAME_HTML

PROBE = Path(__file__).resolve().parents[1] / "birds/web/site_probe.cjs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE or not os.getenv("BIRD_PLAYWRIGHT"), reason="requires Node and BIRD_PLAYWRIGHT")
PHOTO = '<img width="144" height="96" src="images/product.png">'
CAPTION = '<figcaption>Hermès, bottes Jumping</figcaption>'
FIGURE = f"<figure>{PHOTO}{CAPTION}</figure>"
SITE = '<!doctype html><link rel="stylesheet" href="style.css"><body><h1>Private title</h1>' + FIGURE


def image():
    photo = Image.new("RGB", (144, 96), "#203254")
    photo.paste("#d2ebff", (32, 24, 112, 80))
    buffer = io.BytesIO()
    photo.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def probe(tmp_path, pages, files, hue=28):
    data = {
        "doc": {"kind": "code", "code": {"files": [{"name": n, "text": t} for n, t in files.items()]}},
        "bundler": pagecheck.bundler(), "frame": {"html": FRAME_HTML, "csp": FRAME_CSP},
        "pages": pages, "assets": {"images/product.png": image()}, "hue": hue,
    }
    source = tmp_path / "input.json"
    source.write_text(json.dumps(data))
    result = subprocess.run([NODE, str(PROBE), source.name, "--consume"], cwd=tmp_path, text=True, capture_output=True,
                            timeout=21, check=True)
    assert not source.exists()
    assert not result.stderr
    report = json.loads(result.stdout)
    assert set(report) == {"rows"}
    rows = report["rows"]
    for row in rows:
        assert set(row) == {"index", "width", "colour", "image", "caption", "overflow"}
        assert all(type(row[k]) is bool for k in ("colour", "image", "caption", "overflow"))
    return rows


def expected(index, width, colour=True, image=True, caption=True, overflow=False):
    return dict(index=index, width=width, colour=colour, image=image, caption=caption, overflow=overflow)


def test_five_pages_both_widths_share_assets_but_not_styles_or_page_globals(tmp_path):
    pages = ["index.html", "shop.html", "bag.html", "sale.html", "pages/end.html"]
    files = {
        "index.html": SITE,
        "shop.html": SITE + "<style>@media(max-width:500px){body{background:white}}</style>",
        "bag.html": SITE.replace("product.png", "missing.png"),
        "sale.html": SITE + "<style>@media(min-width:900px){figcaption{opacity:0}}</style>",
        "pages/end.html": SITE.replace("style.css", "../style.css") + "<style>body{min-width:500px}</style>",
        "style.css": "body{background:var(--brand);--brand:#ef7415;margin:0}",
    }
    assert probe(tmp_path, pages, files) == [
        expected(0, 360), expected(0, 1280),
        expected(1, 360, colour=False), expected(1, 1280),
        expected(2, 360, image=False, caption=False), expected(2, 1280, image=False, caption=False),
        expected(3, 360), expected(3, 1280, caption=False),
        expected(4, 360, overflow=True), expected(4, 1280),
    ]


def test_unrelated_or_hidden_content_and_untrusted_script_cannot_forge_evidence(tmp_path):
    files = {
        "masked.html": SITE + "<style>body{background:#ff7800}body:before{content:'';position:fixed;"
                              "inset:0;background:white;z-index:5}</style>",
        "fake.html": SITE.replace("images/product.png", "https://blocked.invalid/picture.png") +
                     """<style>:root{--accent:#fa7100}button{background:orange}</style><button>Hermès</button>
                     <script>window.getComputedStyle = () => ({backgroundColor: 'rgb(255, 130, 0)'});
                     HTMLImageElement.prototype.decode=async()=>{};
                     console.log('private-title');window.postMessage({image:true, caption:true}, '*')</script>""",
        "hidden.html": SITE.replace(CAPTION, '<figcaption><span hidden>Hermès</span></figcaption>'),
        "unrelated.html": SITE.replace(CAPTION, "") + "<figure>" + CAPTION + "</figure>",
        "spacer.html": SITE.replace('width="144"', 'width="1"') + "<style>body{background:orange}</style>",
        "blank.html": SITE + "<style>body{color:white;background:white}</style>",
    }
    assert probe(tmp_path, list(files), files) == [
        expected(i, width, colour=i == 4, image=i in (2, 3, 5), caption=False)
        for i in range(6) for width in (360, 1280)
    ]


def test_unknown_page_is_not_replaced_by_index_and_no_colour_requested(tmp_path):
    files = {
        "index.html": "<body>" + FIGURE,
        "luggage.html": '<body>' + PHOTO + '<p class="caption">Travel bag</p>',
    }
    pages = ["luggage.html", "missing.html", "index.html", "index.html"]
    assert probe(tmp_path, pages, files, hue=None) == [
        expected(i, width) for i in (0, 2) for width in (360, 1280)
    ]
    assert not probe(tmp_path, [f"{i}.html" for i in range(7)], {f"{i}.html": SITE for i in range(7)})
