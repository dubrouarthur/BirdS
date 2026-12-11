"""The logos of the connector library: local files, sanitized, and the catalogue's ``icon`` fields (docs/MCP.md
« Logos de la bibliothèque »). Rerunnable; nothing here runs in the product.

Steps:

- ``build`` — from the packages, unpacked each in its own directory (``npm pack simple-icons``,
  ``@iconify-json/logos``, ``@lobehub/icons-static-svg``, ``@thesvg/icons``, then ``tar -xzf``; a package's
  JavaScript is read as text, never run): the logos named in
  ``scripts/connector_icons.json`` are rebuilt by the sanitizer (birds/web/studio/connector_icons.py) and written to
  ``birds/web/static/connectors/icons/``; then every entry of ``connectors.json`` gets the ``icon`` of its publisher (by
  the host of its website), a file nobody uses any more is removed, and the catalogue is validated before it is written.
- ``site`` — for a publisher no package covers: its own icon, fetched from its official site only (the home page's
  ``<link rel=icon>``, ``/apple-touch-icon.png``, ``/favicon.svg``; the same host or one of its subdomains), an SVG
  sanitized like the others, a picture decoded and re-encoded as a 96-pixel PNG; its address is recorded in
  ``connector_icons.json`` (``fetched``). Run it from a machine whose network reaches the vendors' sites, then ``build``.
- ``report`` — the coverage: entries and publishers with a logo, by source, and those left with their monogram.

    .venv/bin/python -I scripts/connector_icons.py build --simple-icons DIR --svg-logos DIR --lobe DIR --thesvg DIR
    .venv/bin/python -I scripts/connector_icons.py site [--only host,host]
    .venv/bin/python -I scripts/connector_icons.py report
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from birds.web.studio import connector_icons as icons  # noqa: E402
from birds.web.studio import connectors  # noqa: E402

MAPPING = Path(__file__).with_name("connector_icons.json")
LICENSES = {"simple-icons": "CC0-1.0", "svg-logos": "CC0-1.0", "lobe-icons": "MIT"}
SPDX = {"MIT", "CC0-1.0", "Unlicense", "Apache-2.0", "CC-BY-4.0"}
_TS_META = re.compile(r'^export const (slug|title|hex|license|url) = "([^"\\]{0,300})";$', re.M)
_TS_VARIANT = re.compile(r'^  "([a-z0-9-]{1,20})": `([^`$]{1,60000})`,?$', re.M)
PREFIX = {v: k for k, v in icons.SOURCES.items()}
MAX_FETCH = 512_000
SIDE = 96  # pixels: a 48-pixel tile on a 2x screen


def host_of(url: str) -> str:
    return httpx.URL(url).host.lower().removeprefix("www.")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------- the packages


class Packages:
    """The three unpacked packages, read as data (never imported, never run)."""

    def __init__(self, simple: Path | None, logos: Path | None, lobe: Path | None, thesvg: Path | None = None):
        self.simple, self.logos, self.lobe, self.thesvg = simple, logos, lobe, thesvg
        self._si = {x["slug"]: x for x in json.loads(_read(simple / "data" / "simple-icons.json"))} if simple else {}
        self._lg = json.loads(_read(logos / "icons.json")) if logos else {"icons": {}, "aliases": {}}

    def get(self, source: str, name: str, variant: str = "default") -> dict:
        """{svg, kind, color?, license} of one logo, the SVG as the package has it (to be sanitized)."""
        if source == "simple-icons":
            meta = self._si.get(name)
            if not meta or not self.simple:
                raise KeyError(f"simple-icons: no {name}")
            lic = (meta.get("license") or {}).get("type") or LICENSES[source]
            return {"svg": _read(self.simple / "icons" / f"{name}.svg"), "kind": "glyph", "color": meta["hex"].upper(), "license": lic}
        if source == "svg-logos":
            data = self._lg["icons"].get(name) or self._lg["icons"].get((self._lg.get("aliases") or {}).get(name, {}).get("parent", ""))
            if not data:
                raise KeyError(f"svg-logos: no {name}")
            w, h = data.get("width", self._lg.get("width", 256)), data.get("height", self._lg.get("height", 256))
            return {"svg": icons.wrap(data["body"], w, h), "kind": "image", "license": LICENSES[source]}
        if source == "lobe-icons":
            path = self.lobe / "icons" / f"{name}.svg" if self.lobe else None
            if not path or not path.is_file():
                raise KeyError(f"lobe-icons: no {name}")
            return {"svg": _read(path), "kind": "image" if name.endswith("-color") else "glyph", "license": LICENSES[source]}
        if source == "thesvg":
            path = self.thesvg / "dist" / f"{name}.js" if self.thesvg and re.fullmatch(r"[a-z0-9-]+", name) else None
            if not path or not path.is_file():
                raise KeyError(f"thesvg: no {name}")
            text = _read(path)  # a generated module, read as text: its metadata lines and its template strings
            meta, variants = dict(_TS_META.findall(text)), dict(_TS_VARIANT.findall(text))
            if variant not in variants and variant != "glyph":
                raise KeyError(f"thesvg: {name} has no {variant} variant")
            # the package is MIT; a logo stays its owner's: a licence is kept when it is one, else « trademark »
            lic = meta.get("license", "") if meta.get("license", "") in SPDX else "trademark"
            if variant in ("mono", "glyph"):  # a one-colour mark (glyph: the default one's shape): in the brand's colour
                hexa = meta.get("hex", "").upper()
                svg = variants["mono" if variant == "mono" else "default"]
                return {"svg": svg, "kind": "glyph", "license": lic, **({"color": hexa} if re.fullmatch(r"[0-9A-F]{6}", hexa) else {})}
            return {"svg": variants[variant], "kind": "image", "license": lic}
        raise KeyError(source)


def file_name(source: str, name: str, ext: str = "svg") -> str:
    out = f"{PREFIX[source]}-{name.lower().replace('_', '-').replace('.', '-')}.{ext}"
    if not icons.FILE.match(out):
        raise ValueError(out)
    return out


# ---------------------------------------------------------------- build


def build(pk: Packages, mapping: dict, *, out: Path = icons.ICONS, path: Path = connectors.PATH) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    made: dict[str, dict] = {}  # site host → icon field
    problems = []
    for host, (source, name, *variant) in sorted(mapping.get("sites", {}).items()):
        try:
            got = pk.get(source, name, *variant)
            svg = icons.sanitize_svg(got["svg"])
        except (KeyError, icons.IconError) as e:
            problems.append(f"{host}: {e}")
            continue
        fname = file_name(source, "-".join([name, *[v for v in variant if v != "default"]]))
        (out / fname).write_text(svg + "\n", encoding="utf-8")
        field = {"file": fname, "kind": got["kind"]}
        if got["kind"] == "glyph" and got.get("color"):
            field["color"] = got["color"]
        field.update(source=source, license=got["license"])
        made[host] = field
    for host, f in sorted(mapping.get("fetched", {}).items()):  # the vendors' own icons (the site step)
        if host not in made and (out / f["file"]).is_file():
            made[host] = {"file": f["file"], "kind": "image", "source": "site", "url": f["url"]}
    overrides = mapping.get("entries", {})
    raw = json.loads(path.read_text(encoding="utf-8"))
    for e in raw["connectors"]:
        field = overrides.get(e["id"]) or made.get(host_of(e.get("website") or e["url"]))
        rebuilt = {}
        for k, v in e.items():
            if k == "icon":
                continue
            rebuilt[k] = v
            if k == "monogram" and field:
                rebuilt["icon"] = field
        e.clear()
        e.update(rebuilt)
    used = {e["icon"]["file"] for e in raw["connectors"] if "icon" in e}
    for p in out.iterdir():
        if icons.FILE.match(p.name) and p.name not in used:
            p.unlink()  # nobody's logo any more
    connectors.validate(raw)  # never write a catalogue the product would refuse
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    connectors.catalogue.cache_clear()
    return {"files": len(used), "problems": problems}


# ---------------------------------------------------------------- the vendors' own sites


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found: list[tuple[str, str, str]] = []  # (rel, href, sizes)

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        rel = a.get("rel", "").lower()
        if tag == "link" and a.get("href") and ("icon" in rel.split() or "apple-touch-icon" in rel):
            self.found.append((rel, a["href"], a.get("sizes", "")))


def _same_site(url: str, host: str) -> bool:
    try:
        u = httpx.URL(url)
    except Exception:
        return False
    h = (u.host or "").lower()
    return u.scheme == "https" and u.port in (None, 443) and (h.removeprefix("www.") == host or h.endswith("." + host))


def _get(http: httpx.Client, url: str) -> bytes | None:
    with http.stream("GET", url, follow_redirects=True, timeout=15) as r:
        if r.status_code != 200 or not _same_site(str(r.url), host_of(url)):
            return None
        body = b""
        for chunk in r.iter_bytes():
            body += chunk
            if len(body) > MAX_FETCH:
                return None
        return body


def _picture(data: bytes) -> bytes | None:
    """A raster icon decoded and re-encoded as a small PNG (no metadata, no extra chunk), or None if too small."""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = 4096 * 4096
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("PNG", "ICO", "JPEG", "WEBP", "GIF"):
            return None
        img.load()
    except Exception:  # noqa: BLE001 - whatever a site sends: not a picture
        return None
    if min(img.size) < 48:
        return None  # a 16-pixel favicon would be a blur on the tile: the monogram is better
    img = img.convert("RGBA")
    img.thumbnail((SIDE, SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def site_icon(http: httpx.Client, host: str) -> tuple[str, bytes, str] | None:
    """(ext, bytes, source url) of the vendor's own icon, from its official site only, or None."""
    home = f"https://{host}/"
    try:
        page = _get(http, home)
    except httpx.HTTPError:
        return None
    cands: list[tuple[int, str]] = []
    if page:
        p = _Links()
        try:
            p.feed(page[:1_000_000].decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001 - a broken page: the usual paths only
            pass
        for rel, href, sizes in p.found:
            url = urljoin(home, href)
            rank = 0 if url.lower().split("?")[0].endswith(".svg") else 1 if "apple-touch-icon" in rel else 2
            big = max((int(s.split("x")[0]) for s in sizes.lower().split() if "x" in s and s.split("x")[0].isdigit()), default=0)
            cands.append((rank * 10_000 - big, url))
    cands += [(5_000, urljoin(home, "/favicon.svg")), (15_000, urljoin(home, "/apple-touch-icon.png"))]
    for _, url in sorted(set(cands)):
        if not _same_site(url, host):
            continue  # a logo on someone else's server is not the vendor's own page
        try:
            data = _get(http, url)
        except httpx.HTTPError:
            continue
        if not data:
            continue
        if data.lstrip()[:5] in (b"<svg ", b"<?xml") or url.lower().split("?")[0].endswith(".svg"):
            try:
                return "svg", (icons.sanitize_svg(data.decode("utf-8")) + "\n").encode(), url
            except (icons.IconError, UnicodeDecodeError):
                continue
        png = _picture(data)
        if png:
            return "png", png, url
    return None


def fetch_sites(mapping: dict, only: set[str] | None = None, out: Path = icons.ICONS) -> dict:
    raw = json.loads(connectors.PATH.read_text(encoding="utf-8"))
    hosts = sorted({host_of(e.get("website") or e["url"]) for e in raw["connectors"]} - set(mapping.get("sites", {})))
    if only:
        hosts = [h for h in hosts if h in only]
    fetched = mapping.setdefault("fetched", {})
    done, missed = [], []
    with httpx.Client(trust_env=True, headers={"User-Agent": "Bird-connector-icons/1.0"}) as http:
        for host in hosts:
            got = site_icon(http, host)
            if not got:
                missed.append(host)
                continue
            ext, data, url = got
            fname = file_name("site", host.replace(".", "-"), ext)
            out.mkdir(parents=True, exist_ok=True)
            (out / fname).write_bytes(data)
            fetched[host] = {"file": fname, "url": url}
            done.append(host)
    MAPPING.write_text(json.dumps(mapping, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return {"fetched": done, "missed": missed}


# ---------------------------------------------------------------- report


def report(path: Path = connectors.PATH) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = raw["connectors"]
    pubs: dict[str, dict | None] = {}
    for e in entries:
        pubs.setdefault(host_of(e.get("website") or e["url"]), e.get("icon"))
    return {
        "entries": len(entries),
        "entries_with_logo": sum(1 for e in entries if "icon" in e),
        "publishers": len(pubs),
        "publishers_with_logo": sum(1 for v in pubs.values() if v),
        "by_source": dict(Counter(v["source"] for v in pubs.values() if v)),
        "by_kind": dict(Counter(v["kind"] for v in pubs.values() if v)),
        "monograms": sorted(h for h, v in pubs.items() if not v),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["build", "site", "report"])
    ap.add_argument("--simple-icons", type=Path, help="the unpacked simple-icons package (its 'package' directory)")
    ap.add_argument("--svg-logos", type=Path, help="the unpacked @iconify-json/logos package")
    ap.add_argument("--lobe", type=Path, help="the unpacked @lobehub/icons-static-svg package")
    ap.add_argument("--thesvg", type=Path, help="the unpacked @thesvg/icons package")
    ap.add_argument("--only", default="", help="site: these hosts only, comma-separated")
    a = ap.parse_args()
    mapping = json.loads(MAPPING.read_text(encoding="utf-8"))
    if a.step == "build":
        got = build(Packages(a.simple_icons, a.svg_logos, a.lobe, a.thesvg), mapping)
        print(json.dumps(got, ensure_ascii=False, indent=1))
    elif a.step == "site":
        got = fetch_sites(mapping, {h.strip() for h in a.only.split(",") if h.strip()} or None)
        print(json.dumps(got, ensure_ascii=False, indent=1))
    out = report()
    print(json.dumps({k: v for k, v in out.items() if k != "monograms"}, indent=1))
    print(f"{len(out['monograms'])} publishers keep their monogram: {', '.join(out['monograms'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
