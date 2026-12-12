"""The logos of the connector library (docs/MCP.md « Logos de la bibliothèque »): the SVG sanitizer
(birds/web/studio/connector_icons.py), the files Bird serves (static/connectors/icons: clean, used, small, credited),
the build script on packages made up here (scripts/connector_icons.py), the harvest that keeps them
(scripts/connectors_harvest.py), the chat card's candidate (birds/harness/tools/connectors.py)."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

import pytest

from birds.web.studio import connector_icons as icons
from birds.web.studio import connectors

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
import connectors_fixture as fx  # noqa: E402

SVG = "http://www.w3.org/2000/svg"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- the sanitizer


def test_the_sanitizer_keeps_shapes_and_paint_and_nothing_that_runs_loads_or_links():
    dirty = f"""<?xml version="1.0"?>
    <svg xmlns="{SVG}" xmlns:xlink="http://www.w3.org/1999/xlink" width="24" height="24" viewBox="0 0 24 24"
         onload="alert(1)" style="flex:none" class="x" role="img">
      <title>Brand</title><desc>d</desc><metadata>m</metadata>
      <script>alert(1)</script>
      <style>@import url(https://evil.example/x.css); .a{{fill:#f00}} .b,.c{{fill:url(https://evil.example/#p)}}</style>
      <foreignObject><div xmlns="http://www.w3.org/1999/xhtml">hi</div></foreignObject>
      <image href="https://evil.example/t.png" width="1" height="1"/>
      <a href="javascript:alert(1)"><path d="M0 0h1v1z"/></a>
      <text x="1" y="1">Bird</text>
      <animate attributeName="fill" to="red"/>
      <defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient></defs>
      <path class="a" d="M0 0h24v24H0z" onclick="x()" fill="#000"/>
      <path class="b" d="M1 1h2v2z" style="fill:#0f0;stroke:url(https://evil.example/#s)"/>
      <rect x="2" y="2" width="4" height="4" fill="url(#g)" filter="url(#f)"/>
      <use xlink:href="#g" x="1"/>
      <use href="https://evil.example/sprite.svg#a"/>
      <circle cx="12" cy="12" r="3" fill="javascript:alert(1)"/>
    </svg>"""
    out = icons.sanitize_svg(dirty)
    assert out.startswith(f'<svg xmlns="{SVG}" viewBox="0 0 24 24">') and out.endswith("</svg>")
    for bad in ("script", "alert", "onload", "onclick", "style", "class", "foreignObject", "image", "evil", "javascript",
                "<a", "<text", "animate", "title", "desc", "metadata", "filter", "role", "@import", "xlink"):  # fmt: skip
        assert bad not in out, bad
    assert '<path d="M0 0h24v24H0z" fill="#f00"/>' in out  # a class rule beats the attribute (after an @import)
    assert '<path d="M1 1h2v2z" fill="#0f0"/>' in out  # the inline style beats the class rule; its outside url goes
    assert 'fill="url(#g)"' in out and '<use href="#g" x="1"/>' in out  # a paint server of the file itself stays
    assert out.count("<use") == 1  # a use pointing outside goes
    assert '<circle cx="12" cy="12" r="3"/>' in out  # a script as a colour is dropped, the shape stays
    assert icons.is_clean(out) and icons.sanitize_svg(out) == out  # rebuilding what was rebuilt changes nothing
    assert "\n" not in out


@pytest.mark.parametrize(
    "text, why",
    [
        ('<!DOCTYPE svg [<!ENTITY a "aaaaaaaa">]><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="&a;"/></svg>', "document type"),
        ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0"', "well-formed"),
        ('<html xmlns="http://www.w3.org/1999/xhtml"><body/></html>', "root"),
        ("<svg viewBox='0 0 1 1'><path d='M0 0h1v1z'/></svg>", "root"),  # not in the SVG namespace
        ('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0h1v1z"/></svg>', "viewBox"),
        ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><script>x</script></svg>', "drawable"),
        ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><g><g/></g></svg>', "drawable"),
        ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">' + "<path d='M0 0'/>" * 40_000 + "</svg>", "size"),
        (None, "size"),
    ],
)
def test_the_sanitizer_refuses_what_it_cannot_rebuild_safely(text, why):
    with pytest.raises(icons.IconError) as e:
        icons.sanitize_svg(text)
    assert why in str(e.value), str(e.value)
    assert not icons.is_clean(text or "")


@pytest.mark.parametrize(
    "attr",
    [
        'fill="URL(https://evil.example/a.svg#x)"',  # CSS ignores the case of a function name: so does the sanitizer
        'mask="Url(//evil.example/m.svg#m)"',
        'style="fill:uRl(https://evil.example/#a)"',
        'mask="image-set(evil.example/x.png 1x)"',  # any function outside colours, transforms and url(#id)
        'fill="image(evil.example/x.png)"',
        'stroke="attr(data-x)"',
        'fill="url (https://evil.example/#a)"',
    ],
)
def test_no_case_or_function_trick_takes_a_value_outside_the_file(attr):
    out = icons.sanitize_svg(f'<svg xmlns="{SVG}" viewBox="0 0 1 1"><path d="M0 0h1v1z" {attr}/></svg>')
    assert "evil" not in out and "(" not in out and out.endswith('<path d="M0 0h1v1z"/></svg>'), out
    # what a logo really uses stays: a local paint server, colours, transforms
    kept = icons.sanitize_svg(f'<svg xmlns="{SVG}" viewBox="0 0 1 1"><path d="M0 0h1v1z" fill="rgb(1,2,3)" transform="matrix(1 0 0 1 0 0) rotate(5)" mask="url(#m)"/></svg>')
    assert 'fill="rgb(1,2,3)"' in kept and 'transform="matrix(1 0 0 1 0 0) rotate(5)"' in kept and 'mask="url(#m)"' in kept


def test_width_and_height_give_a_viewbox_and_iconify_bodies_are_wrapped():
    out = icons.sanitize_svg(f'<svg xmlns="{SVG}" width="32" height="16"><path d="M0 0h32v16z"/></svg>')
    assert 'viewBox="0 0 32 16"' in out and "width" not in out.split(">")[0]
    wrapped = icons.wrap('<path fill="#f00" d="M0 0h256v256z"/>', 256, 128)
    assert icons.sanitize_svg(wrapped) == f'<svg xmlns="{SVG}" viewBox="0 0 256 128"><path fill="#f00" d="M0 0h256v256z"/></svg>'


# ---------------------------------------------------------------- the files Bird serves


def test_every_logo_file_is_clean_used_small_and_named_for_its_source():
    from PIL import Image

    files = sorted(p for p in icons.ICONS.iterdir() if p.is_file())
    assert len(files) >= 100
    used = {e["icon"]["file"] for e in connectors.load() if "icon" in e}
    for p in files:
        assert icons.FILE.match(p.name), p.name  # nothing else in the directory
        assert p.name in used, f"{p.name}: nobody's logo"
        assert p.stat().st_size < 16_000, p.name
        if p.suffix == ".svg":
            text = p.read_text(encoding="utf-8")
            assert icons.is_clean(text), p.name
            assert not re.search(r"script|javascript|on\w+=|<style|href=\"(?!#)|url\((?!#)|<image|<text", text, re.I), p.name
        else:  # a vendor's own picture, decoded and re-encoded small
            with Image.open(p) as img:
                assert img.format == "PNG" and max(img.size) <= 96, p.name
    assert sum(p.stat().st_size for p in files) < 450_000  # the directory's own budget (tests/test_web.py)


def test_the_logos_cover_most_of_the_library_and_say_where_they_come_from():
    entries = connectors.load()
    with_logo = [e for e in entries if "icon" in e]
    assert len(with_logo) >= 150, len(with_logo)
    publishers = {e["website"]: e.get("icon") for e in entries}
    assert sum(1 for v in publishers.values() if v) >= 110
    for e in with_logo:
        i = e["icon"]
        assert i["source"] == icons.SOURCES[i["file"].split("-", 1)[0]], e["id"]
        assert i["source"] == "site" or i["license"], e["id"]  # a package's logo carries its licence
        if i["kind"] == "glyph":
            assert i["file"].endswith(".svg"), e["id"]
    # the best-known publishers the owner asked for have their logo
    have = {e["id"] for e in with_logo}
    assert {"github", "gitlab", "notion", "linear", "atlassian", "stripe", "paypal", "figma", "canva", "hubspot",
            "zapier", "vercel", "supabase", "huggingface", "aws-knowledge", "cloudflare-docs", "context7"} <= have  # fmt: skip
    # no logo is a look-alike: the mapping names the publisher's own brand (reviewed), a host of the catalogue
    mapping = json.loads((ROOT / "scripts" / "connector_icons.json").read_text(encoding="utf-8"))
    sites = {connectors.httpx.URL(e["website"]).host.removeprefix("www.") for e in entries}
    assert set(mapping["sites"]) <= sites
    for host, spec in mapping["sites"].items():
        assert spec[0] in ("simple-icons", "svg-logos", "lobe-icons", "thesvg") and 2 <= len(spec) <= 3, host


def test_the_credits_are_shown_in_the_library_and_in_the_docs():
    strings = (ROOT / "birds" / "web" / "static" / "studio-connectors-i18n.js").read_text(encoding="utf-8")
    for needle in ("Simple Icons", "SVG Logos", "Lobe Icons", "theSVG", "CC0 1.0", "MIT", "propriétaires", "owners"):
        assert needle in strings, needle
    doc = (ROOT / "docs" / "MCP.md").read_text(encoding="utf-8")
    for needle in ("Logos de la bibliothèque", "Simple Icons", "CC0", "scripts/connector_icons.py", "connector_icons.json"):
        assert needle in doc, needle


# ---------------------------------------------------------------- the build script


def _packages(tmp: Path) -> dict:
    si = tmp / "si"
    (si / "data").mkdir(parents=True)
    (si / "icons").mkdir()
    (si / "data" / "simple-icons.json").write_text(json.dumps([{"title": "Carnet", "slug": "carnet", "hex": "1d4ed8", "source": "https://carnet.example.com"},
                                                               {"title": "Coffre", "slug": "coffre", "hex": "0f766e", "source": "x", "license": {"type": "MIT"}}]))  # fmt: skip
    (si / "icons" / "carnet.svg").write_text(f'<svg role="img" viewBox="0 0 24 24" xmlns="{SVG}"><title>Carnet</title><path d="M0 0h24v24H0z"/></svg>')
    (si / "icons" / "coffre.svg").write_text(f'<svg viewBox="0 0 24 24" xmlns="{SVG}"><script>alert(1)</script><path d="M1 1h2v2z" onclick="x()"/></svg>')
    logos = tmp / "logos"
    logos.mkdir()
    (logos / "icons.json").write_text(json.dumps({"width": 256, "height": 256, "icons": {"agenda-icon": {"body": '<path fill="#e11d48" d="M0 0h256v256z"/>'}}}))
    lobe = tmp / "lobe" / "icons"
    lobe.mkdir(parents=True)
    tsvg = tmp / "thesvg" / "dist"
    tsvg.mkdir(parents=True)
    (tsvg / "agenda.js").write_text('const variantSvgs = {\n  "default": `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><path d="M0 0h8v8z"/></svg>`,\n};\n'
                                    'export const slug = "agenda";\nexport const hex = "E11D48";\nexport const license = "Trademark of Agenda Inc.";\n')  # fmt: skip
    return {"si": si, "logos": logos, "lobe": tmp / "lobe", "thesvg": tmp / "thesvg"}


def test_the_build_writes_sanitized_files_sets_the_icons_prunes_the_rest_and_validates(tmp_path, monkeypatch):
    mod = _script("connector_icons")
    pk = _packages(tmp_path)
    out = tmp_path / "icons"
    out.mkdir()
    (out / "si-old.svg").write_text("<svg/>")  # nobody's any more: removed
    (out / "keep-me.txt").write_text("not a logo name: left alone")
    cat = copy.deepcopy(fx.CATALOGUE)
    for e, site in zip(cat["connectors"], ("https://carnet.example.com/", "https://coffre.example.com/", "https://www.agenda.example.com/"), strict=True):
        e["website"] = site
    path = tmp_path / "connectors.json"
    path.write_text(json.dumps(cat))
    monkeypatch.setattr(connectors, "ICONS", out)
    mapping = {"sites": {"carnet.example.com": ["simple-icons", "carnet"], "coffre.example.com": ["simple-icons", "coffre"],
                         "agenda.example.com": ["svg-logos", "agenda-icon"], "absent.example.com": ["lobe-icons", "nope"]}}  # fmt: skip
    got = mod.build(mod.Packages(pk["si"], pk["logos"], pk["lobe"], pk["thesvg"]), mapping, out=out, path=path)
    assert got["files"] == 3 and got["problems"] == ["absent.example.com: 'lobe-icons: no nope'"]
    assert not (out / "si-old.svg").exists() and (out / "keep-me.txt").exists()
    written = json.loads(path.read_text())
    by = {e["id"]: e for e in written["connectors"]}
    assert by["carnet"]["icon"] == {"file": "si-carnet.svg", "kind": "glyph", "color": "1D4ED8", "source": "simple-icons", "license": "CC0-1.0"}
    assert by["coffre"]["icon"]["license"] == "MIT"  # an icon's own licence is kept
    assert by["agenda"]["icon"] == {"file": "logos-agenda-icon.svg", "kind": "image", "source": "svg-logos", "license": "CC0-1.0"}
    assert list(by["carnet"])[:5] == ["id", "name", "publisher", "monogram", "icon"]  # beside the monogram it replaces
    for f in out.glob("*.svg"):
        assert icons.is_clean(f.read_text()), f.name
    assert "script" not in (out / "si-coffre.svg").read_text() and "onclick" not in (out / "si-coffre.svg").read_text()
    # a vendor's site icon recorded by the site step comes after the packages; a package logo wins
    (out / "site-agenda-example-com.png").write_bytes(b"x")
    mapping = {"sites": {"carnet.example.com": ["simple-icons", "carnet"]},
               "fetched": {"agenda.example.com": {"file": "site-agenda-example-com.png", "url": "https://agenda.example.com/apple-touch-icon.png"}}}  # fmt: skip
    mod.build(mod.Packages(pk["si"], pk["logos"], pk["lobe"], pk["thesvg"]), mapping, out=out, path=path)
    by = {e["id"]: e for e in json.loads(path.read_text())["connectors"]}
    assert by["agenda"]["icon"] == {"file": "site-agenda-example-com.png", "kind": "image", "source": "site", "url": "https://agenda.example.com/apple-touch-icon.png"}
    assert "icon" not in by["coffre"] and not (out / "si-coffre.svg").exists()  # unmapped: the monogram again
    # thesvg: the module is read as text; a licence that is not one is said « trademark »
    got = mod.Packages(None, None, None, pk["thesvg"]).get("thesvg", "agenda")
    assert got["kind"] == "image" and got["license"] == "trademark" and "<path" in got["svg"]
    assert mod.Packages(None, None, None, pk["thesvg"]).get("thesvg", "agenda", "glyph")["color"] == "E11D48"
    with pytest.raises(KeyError):
        mod.Packages(None, None, None, pk["thesvg"]).get("thesvg", "../agenda")


def test_the_site_step_keeps_the_vendors_own_host_only_and_small_clean_pictures():
    from PIL import Image

    mod = _script("connector_icons")
    assert mod._same_site("https://example.com/favicon.svg", "example.com")
    assert mod._same_site("https://www.example.com/a.png", "example.com")
    assert mod._same_site("https://cdn.example.com/a.png", "example.com")
    for bad in ("http://example.com/a.png", "https://example.com.evil.net/a.png", "https://evil.net/example.com/a.png",
                "https://example.com:8443/a.png", "javascript:alert(1)"):  # fmt: skip
        assert not mod._same_site(bad, "example.com"), bad
    big = io.BytesIO()
    Image.new("RGBA", (256, 256), (29, 78, 216, 255)).save(big, "PNG")
    png = mod._picture(big.getvalue())
    with Image.open(io.BytesIO(png)) as img:
        assert img.format == "PNG" and img.size == (96, 96)
    tiny = io.BytesIO()
    Image.new("RGBA", (16, 16)).save(tiny, "PNG")
    assert mod._picture(tiny.getvalue()) is None  # a 16-pixel favicon would be a blur: the monogram is better
    assert mod._picture(b"<html>not a picture</html>") is None
    p = mod._Links()
    p.feed('<link rel="icon" href="/f.svg"><link rel="apple-touch-icon" sizes="180x180" href="/a.png"><link rel="stylesheet" href="/s.css">')
    assert p.found == [("icon", "/f.svg", ""), ("apple-touch-icon", "/a.png", "180x180")]


# ---------------------------------------------------------------- the harvest keeps them; the chat card draws them


def test_the_harvest_keeps_logos_and_featured_and_rebuilds_what_waited_for_its_check():
    mod = _script("connectors_harvest")
    old = {"featured": ["kept", "gone"], "connectors": [
        {"id": "kept", "name": "Kept", "publisher": "K", "monogram": "Ke", "icon": {"file": "si-github.svg"}, "category": "development",
         "description": {"fr": "a", "en": "a"}, "url": "https://mcp.kept.example.com/mcp", "transport": "streamable-http", "status": "soon",
         "auth": {"kind": "unknown"}, "registry": "com.example/kept", "website": "https://kept.example.com/",
         "verified": {"date": "2026-12-01", "result": "unverified", "server": "", "tools": None, "read_only": None, "what": {"fr": "x", "en": "x"}}}]}  # fmt: skip
    kept = [{"id": "kept", "name": "Kept", "publisher": "K", "category": "development", "description": {"fr": "a", "en": "a"},
             "url": "https://mcp.kept.example.com/mcp", "transport": "streamable-http", "registry": "com.example/kept",
             "domain": "kept.example.com", "source": "registry", "auth": None, "headers": []}]  # fmt: skip
    probes = {"https://mcp.kept.example.com/mcp": {"result": "open", "server": "Kept 1.0", "tools": 4, "read_only": 4}}
    cat = mod.build(kept, probes, {"categories": [{"id": "development", "fr": "Dév", "en": "Dev"}]}, old, "2026-12-12")
    e = cat["connectors"][0]
    assert e["verified"]["result"] == "open" and e["status"] == "available"  # it answered today: it flips
    assert e["icon"] == {"file": "si-github.svg"} and list(e)[:5] == ["id", "name", "publisher", "monogram", "icon"]
    assert cat["featured"] == ["kept"]  # an id gone from the catalogue leaves the row


def test_a_catalogue_candidate_of_the_chat_carries_its_logo_never_its_provenance_fields():
    from birds.harness.tools import connectors as chat

    entry = next(e for e in connectors.load() if e["id"] == "github")
    got = chat._from_catalogue(entry, "fr")
    assert got["icon"] == {"file": "si-github.svg", "kind": "glyph", "color": "181717"}
    plain = {k: v for k, v in entry.items() if k != "icon"}
    assert "icon" not in chat._from_catalogue(plain, "en")


def test_featured_follows_the_operator_switch(monkeypatch):
    raw = copy.deepcopy(fx.CATALOGUE)
    raw["featured"] = ["agenda", "carnet"]
    checked = connectors.validate(raw)
    assert checked["featured"] == ["agenda", "carnet"]
    monkeypatch.setattr(connectors, "catalogue", lambda: checked)
    assert connectors.public("")["featured"] == ["agenda", "carnet"]
    assert connectors.public("carnet,coffre")["featured"] == ["carnet"]
    assert connectors.validate(fx.CATALOGUE)["featured"] == []
    real = json.loads(connectors.PATH.read_text(encoding="utf-8"))
    assert 6 <= len(real["featured"]) <= connectors.MAX_FEATURED
