"""Design tokens (birds/canvas/tokens.py): one source for the five themes and the user's brand, every renderer fed
from it, every colour legible."""

from __future__ import annotations

import io
import json
import random
import re
import zipfile
from pathlib import Path

import pytest

from birds.canvas import deck_pptx, docx_out, dsl, images, tokens
from birds.harness import office

ROOT = Path(__file__).resolve().parents[1]
LEGACY = json.loads((ROOT / "tests" / "fixtures" / "tokens_presets.json").read_text("utf-8"))


def test_presets_reproduce_the_four_former_copies_byte_for_byte():
    assert list(office.THEMES)[:len(LEGACY["office"])] == list(LEGACY["office"])
    assert {k: office.THEMES[k] for k in LEGACY["office"]} == LEGACY["office"]
    assert {k: deck_pptx.PALETTES[k] for k in LEGACY["pptx"]} == LEGACY["pptx"]
    assert {k: [list(c) for c in images._PALETTES[k]] for k in LEGACY["image"]} == LEGACY["image"]
    assert tuple(office.THEMES) == tuple(deck_pptx.PALETTES) == tuple(images._PALETTES) == tokens.BASES
    for base in tokens.BASES:  # no tokens: exactly the preset, whatever renders it
        pal, repairs = tokens.resolve({"base": base})
        assert not repairs and not pal.custom
        assert tokens.office_c(pal) == office.THEMES[base]
        assert tokens.pptx_palette(pal) == deck_pptx.PALETTES[base]
        assert tokens.image_palette(pal) == images._PALETTES[base]


def test_canvas_css_carries_the_preset_variables():
    css = (ROOT / "birds" / "web" / "static" / "canvas.css").read_text("utf-8")
    for base in tokens.BASES:
        body = re.search(r"\.cvt-" + base + r"\s*\{(.*?)\}", css, re.S).group(1)
        for k, v in tokens.css_vars(tokens.resolve({"base": base})[0]).items():
            got = re.search(re.escape(k) + r":\s*(#[0-9a-fA-F]{6})", body)
            assert got and got.group(1).lower() == v, (base, k)


def test_resolve_is_pure_and_deterministic():
    t = {"base": "warm", "accent": "#6D28D9", "accent2": "#C9A227", "font_head": "Poppins", "density": "airy"}
    a, ra = tokens.resolve(dict(t))
    b, rb = tokens.resolve(dict(t))
    assert a == b and ra == rb
    assert t == {"base": "warm", "accent": "#6D28D9", "accent2": "#C9A227", "font_head": "Poppins", "density": "airy"}


@pytest.mark.parametrize("base", ["corporate", "night"])
def test_any_brand_colour_ends_legible(base):
    rnd = random.Random(7)
    for _ in range(250):
        hx = "#" + "".join(rnd.choice("0123456789ABCDEF") for _ in range(6))
        hx2 = "#" + "".join(rnd.choice("0123456789ABCDEF") for _ in range(6))
        pal, _ = tokens.resolve({"base": base, "accent": hx, "accent2": hx2, "ink": hx2})
        d = pal.deck
        assert tokens.contrast(d["accent"], d["bg"]) >= 4.5, hx  # the accent writes text
        assert tokens.contrast(d["accent2"], d["bg"]) >= 3.0, hx2  # marks and bars
        assert tokens.contrast(d["ink"], d["bg"]) >= 4.5
        assert tokens.contrast(d["muted"], d["bg"]) >= 4.5
        assert tokens.contrast(pal.on_accent, d["accent"]) >= 3.0
        for c in pal.office["CHART"].split(",")[:5]:
            assert tokens.contrast(c, d["bg"]) >= 3.0, (hx, c)
        if base == "corporate":  # the brand's deep shade carries the cover and its text
            assert tokens.contrast(d["on-dark"], d["dark"]) >= 4.5


def test_a_clamp_is_said_in_both_languages():
    pal, repairs = tokens.resolve({"base": "corporate", "accent": "#FF5500"})
    assert pal.deck["accent"] != "FF5500" and tokens.contrast(pal.deck["accent"], "FFFFFF") >= 4.5
    assert repairs and repairs[0]["fr"].startswith("#FF5500 assombri à #") and "lisibilité du texte" in repairs[0]["fr"]
    assert repairs[0]["en"].startswith("#FF5500 darkened to #")


def test_invalid_tokens_are_dropped_and_named():
    tok, notes = tokens.clean({"base": "night", "accent": "violet", "font_head": "Comic", "density": "airy"})
    assert tok == {"base": "night", "density": "airy"}
    assert len(notes) == 2 and all("fr" in n and "en" in n for n in notes)
    d = dsl.validate({"kind": "deck", "theme": "night", "blocks": [], "tokens": {"accent": "#6d28d9", "x": 1}})
    assert d["tokens"] == {"accent": "#6D28D9"}


def test_the_bundled_fonts_have_their_files_and_licences():
    fonts = ROOT / "birds" / "web" / "static" / "fonts"
    css = (ROOT / "birds" / "web" / "static" / "canvas-fonts.css").read_text("utf-8")
    assert css.split("*/", 1)[1].strip() == tokens.font_face_css().strip()
    for name, f in tokens.FONTS.items():
        if not f["file"]:
            continue
        for cut in ("regular", "bold"):
            assert (fonts / f"{f['file']}-{cut}.woff2").stat().st_size > 4000, name
        assert "SIL Open Font License" in (fonts / f["licence_file"]).read_text("utf-8")


def test_pptx_export_follows_the_tokens(tmp_path):
    d = dsl.parse("---\ntitle: T\n---\n# A\n- x\n- y\n# B\n::: kpi\n12 % | Part\n:::\n", "deck")
    d["tokens"] = {"accent": "#6D28D9", "font_head": "Poppins", "font_body": "Inter"}
    buf = io.BytesIO()
    out = deck_pptx.build(buf, d, [])
    pal = tokens.of_doc(d)[0]
    assert out["palette"] == tokens.pptx_palette(pal) and out["palette"]["accent"] == "6D28D9"
    assert out["fonts"] == ("Poppins", "Inter")
    z = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/slides/slide"))
    assert "6D28D9" in xml and 'typeface="Inter"' in xml and 'typeface="Poppins"' in xml
    assert 'typeface="Calibri"' not in xml.replace('typeface="Consolas"', "")
    # without tokens: the preset, as before
    plain = deck_pptx.build(io.BytesIO(), {**d, "tokens": None}, [])
    assert plain["palette"] == deck_pptx.PALETTES["corporate"]


def test_docx_export_follows_the_tokens_and_the_columns(tmp_path):
    d = dsl.parse("---\ntitle: R\n---\n# Intro\nTexte.\n# Analyse\nUn texte.\n- a\n- b\n# Fin\nMerci.\n", "doc")
    d["blocks"][1]["layout"] = "columns"
    d["tokens"] = {"accent": "#6D28D9", "font_body": "Source Serif 4"}
    path = tmp_path / "r.docx"
    st = docx_out.build(path, d, [])
    assert st["columns"] == ["b2"]
    z = zipfile.ZipFile(path)
    doc_xml, styles = z.read("word/document.xml").decode(), z.read("word/styles.xml").decode()
    cols = re.findall(r"<w:cols [^>]*>", doc_xml)
    assert any('w:num="2"' in c for c in cols) and any('w:num="1"' in c for c in cols)
    assert "Source Serif 4" in styles
    pal = tokens.of_doc(d)[0]
    assert pal.office["BLUE"] == "6D28D9" and pal.office["NAVY"] in (doc_xml + styles).upper()


def test_a_page_restyle_writes_only_tokens_css():
    from birds.canvas import code as codefiles
    from birds.canvas import codekit, intent

    files = codekit.apply_kit([{"name": "index.html", "lang": "html", "text": "<!doctype html><html><head>"
                                "<link rel=\"stylesheet\" href=\"style.css\"></head><body><h1>Hi</h1></body></html>"},
                               {"name": "style.css", "lang": "css", "text": "h1{color:var(--accent)}"}])  # fmt: skip
    doc = {"kind": "code", "title": "P", "code": codefiles.make_code(files)}
    code = intent.site_restyle(doc, {"accent": "#6D28D9"})
    names = [f["name"] for f in code["files"]]
    assert names.index("tokens.css") == names.index("kit.css") + 1
    old = {f["name"]: f["text"] for f in files}
    new = {f["name"]: f["text"] for f in code["files"]}
    assert new["style.css"] == old["style.css"] and new["kit.css"] == old["kit.css"]
    assert new["index.html"].index("kit.css") < new["index.html"].index("tokens.css")
    assert "--accent: #6d28d9;" in new["tokens.css"] and "prefers-color-scheme: dark" in new["tokens.css"]
    again = intent.site_restyle({**doc, "code": code}, {"accent": "#2E7D32"})  # a second restyle: one tokens.css
    assert [f["name"] for f in again["files"]].count("tokens.css") == 1
    assert {f["name"]: f["text"] for f in again["files"]}["index.html"].count("tokens.css") == 1
