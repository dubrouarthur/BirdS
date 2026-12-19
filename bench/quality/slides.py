"""Offline, read-only PowerPoint benchmark. Geometry estimates are not a renderer."""

import math
import os
import posixpath
import re
import stat
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from itertools import combinations, pairwise
from pathlib import Path
from unicodedata import normalize
from xml.etree import ElementTree as ET
from zipfile import ZipFile

_FR = """Format 16:9. Pars de diapositives vierges. Utilise uniquement des formes PowerPoint natives modifiables, non groupées, sans rotation, images, tableaux ni espaces réservés. Chaque texte cité doit former son propre bloc, sans autre texte. Fixe explicitement la taille sur chaque paragraphe ou segment. Aucune superposition des blocs de texte, aucun débordement. Prévois une marge intérieure et assez de place pour les lignes sans réduction automatique."""
TASKS = {
    "slides-lighthouse": {
        "file": "vigie.pptx",
        "prompt": """Crée vigie.pptx, une seule couverture haut de gamme pour le rapport de sécurité maritime. """
        + _FR
        + """
Utilise un fond uni bleu nuit #102941 jusque sur les bords. À gauche, trois blocs blancs #FFFFFF, alignés sur le même bord gauche à 0,15 pouce près et entièrement dans les 55 % de gauche. De haut en bas, compose « VIGIE / 2027 » en 18 pt minimum, « Veille côtière » en 42 pt minimum et « Sécurité des ports » en 22 pt minimum.
Dessine un phare entièrement dans les 45 % de droite. Tour rectangulaire blanche haute d'au moins un quart de la page et au moins deux fois plus haute que large. Centrée juste au-dessus, une lanterne ronde orange #FF9045 de diamètre au moins 0,45 pouce, à moins de 0,3 pouce du sommet. Sous la tour, trace la mer en trois rectangles bleu clair #61D3E5 distincts, horizontaux, longs d'au moins 2 pouces et séparés verticalement. Couleurs RVB unies explicites. Le phare et les vagues doivent rester éditables séparément.""",
    },
    "slides-repairs": {
        "file": "repairs.pptx",
        "prompt": """Create repairs.pptx, a one-slide 16:9 board update on a blank layout. Use editable, ungrouped, unrotated PowerPoint objects only. No pictures, tables or placeholders. Use only these three text boxes plus the chart. Set point sizes explicitly on every text run or paragraph. Avoid overlaps, clipping and automatic font reduction.
Place “On-time repairs” at the top in at least 34 pt. Below, put one native clustered column chart on the left. It must take at least 50% of slide width and 45% of height, ending before 70% of slide width. Use one series named “On time (%)”. Plot North 84, East 92, South 76, West 88 in that order, as whole numbers. Keep the editable embedded Excel sheet with plain values, one column for categories and one for the series. Show category names and numeric data labels above all four columns in at least 14 pt. No legend.
On the right, starting at or beyond 70% of the width, display the spread from lowest to highest as a whole number followed by “ pts” in at least 36 pt. Put “East leads South” in at least 18 pt below that number.""",
    },
    "slides-reuse": {
        "file": "reemploi.pptx",
        "prompt": """Crée reemploi.pptx, une note éditoriale de trois pages pour le comité des ateliers de réemploi. """
        + _FR
        + """
Fond ivoire uni #FFF9EF et titres bleu encre #17324D en RVB explicite. Sur les trois pages, place le titre en haut à gauche, en 32 pt minimum, et les folios « 1/3 », « 2/3 » et « 3/3 » en bas à droite dans les 15 % inférieurs, en 14 pt minimum. Les titres partagent le même point de départ à 0,15 pouce près. Le reste du texte fait au moins 18 pt.
1. Titre « Seconde vie ». Puis « Atelier pilote » et plus bas « Bilan de juin 2027 ».
2. Titre « Matière sauvée ». Sous le titre, en deux colonnes de même niveau, affiche à gauche « 240 kg » et à droite « 180 kg », en 36 pt minimum. Directement sous chaque valeur, place sa légende « Collectés » à gauche et « Réemployés » à droite.
3. Titre « Suite du pilote ». Donne en 44 pt minimum la part réemployée calculée sur la collecte, sous la forme d'un entier suivi de « % ». En dessous, indique « Étendre à deux ateliers » puis « Arbitrage le 15 juillet ».""",
    },
}

_COMMON = (
    "valid_presentation",
    "page_count",
    "widescreen",
    "native_objects",
    "no_placeholders",
    "on_slide",
    "text_and_chart_clearance",
    "font_floor",
    "text_capacity_estimate",
)
_SPECIFIC = {
    "slides-lighthouse": (
        "cover_copy",
        "title_hierarchy",
        "left_grid",
        "night_palette",
        "tower_geometry",
        "lantern_alignment",
        "separate_wave_bars",
    ),
    "slides-repairs": (
        "repair_copy",
        "title_and_spread",
        "chart_and_sidebar",
        "clustered_columns",
        "series_name",
        "category_order",
        "numeric_points",
        "embedded_cells",
        "category_axis",
        "value_labels",
        "no_legend",
    ),
    "slides-reuse": (
        "ordered_copy",
        "title_grid",
        "editorial_palette",
        "numbered_folios",
        "opening_hierarchy",
        "aligned_metrics",
        "correct_captions",
        "reuse_rate",
        "closing_order",
    ),
}
_NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
}
_ID = "{" + _NS["r"] + "}id"
_TRUE = {"1", "true", "on"}
_PT = 12700


def _read(path):
    if not stat.S_ISREG(Path(path).lstat().st_mode):
        raise ValueError
    with os.fdopen(
        os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)), "rb"
    ) as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError
        data = f.read(6_000_001)
    if len(data) > 6_000_000:
        raise ValueError
    return _parts(data)


def _parts(data):
    with ZipFile(BytesIO(data)) as archive:
        info = archive.infolist()
        if (
            len(info) > 512
            or len(set(archive.namelist())) != len(info)
            or sum(i.file_size for i in info) > 18_000_000
        ):
            raise ValueError
        files = {}
        for i in info:
            name = i.filename
            if (
                i.file_size > 3_000_000
                or i.flag_bits & 1
                or name.startswith("/")
                or ".." in name.split("/")
                or "\\" in name
                or name.lower().endswith(".exe")
                or (
                    name.lower().endswith(".bin")
                    and not re.fullmatch(r"ppt/printerSettings/printerSettings[0-9]+[.]bin", name)
                )
            ):
                raise ValueError
            if name.endswith((".xml", ".rels", ".xlsx")):
                raw = archive.read(i)
                if name.endswith(".xlsx"):
                    files[name] = raw
                else:
                    if b"\0" in raw or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                        raise ValueError
                    files[name] = ET.fromstring(raw)
        return files


def _link(files, source, kind, ref=None):
    folder, leaf = posixpath.split(source)
    rels = files[posixpath.join(folder, "_rels", leaf + ".rels")]
    (item,) = [
        r
        for r in rels
        if r.get("Type", "").endswith("/" + kind)
        and (ref is None or r.get("Id") == ref)
        and r.get("TargetMode", "Internal") == "Internal"
    ]
    target = posixpath.normpath(posixpath.join(folder, item.attrib["Target"])).lstrip("/")
    if target not in files:
        raise ValueError
    return target


def _find(node, path):
    return node.find(path, _NS) if node is not None else None


def _val(node, path, default=""):
    child = _find(node, path)
    return default if child is None else child.get("val", default)


def _enabled(node, path):
    child = _find(node, path)
    return child is not None and child.get("val", "1") in _TRUE


def _color(node):
    rgb = _find(node, "a:solidFill/a:srgbClr")
    if rgb is None or any(el.tag.split("}")[-1] != "alpha" or el.get("val") != "100000" for el in rgb):
        return ""
    return rgb.get("val", "").upper()


def _clean(text):
    return " ".join(normalize("NFC", text).split())


@dataclass
class Box:
    kind: str
    x: float
    y: float
    w: float
    h: float
    text: str
    size: float
    ink: str
    fill: str
    fits: bool
    chart: str = ""

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    @property
    def cx(self):
        return self.x + self.w / 2


def _copy(body, w, h):
    if body is None:
        return "", 0, "", True
    props = _find(body, "a:bodyPr")
    if props is None:
        raise ValueError

    def pad(key, default):
        return int(props.get(key, default)) / _PT

    width = w - pad("lIns", 91440) - pad("rIns", 91440)
    height = h - pad("tIns", 45720) - pad("bIns", 45720)
    lines, fonts, colors = [], [], set()
    for para in body.findall("a:p", _NS):
        lines.append([])
        default = _find(para, "a:pPr/a:defRPr")
        for run in para:
            if run.tag == "{" + _NS["a"] + "}br":
                lines.append([])
                continue
            node = _find(run, "a:t")
            if node is None or not node.text:
                continue
            rp = _find(run, "a:rPr")
            size = next((p.get("sz") for p in (rp, default) if p is not None and p.get("sz")), "0")
            pt = int(size) / 100
            lines[-1].append((node.text, pt))
            if node.text.strip():
                fonts.append(pt)
                colors.add(_color(rp if _find(rp, "a:solidFill") is not None else default))
    text = _clean(" ".join("".join(s for s, _ in line) for line in lines))
    if not text:
        return "", 0, "", True
    # Deliberately conservative screen for gross overflow, not a glyph renderer.
    needed = 0
    fits = width > 0 and height > 0 and _find(props, "a:normAutofit") is None
    for line in lines:
        size = max((pt for _, pt in line), default=min(fonts))
        span = sum(
            pt * sum(0.24 if c in " iIl.,:!" else 0.66 if c in "MW%" else 0.44 for c in s) for s, pt in line
        )
        wrapped = props.get("wrap", "square") == "square"
        fits &= wrapped or span <= width * 1.06
        needed += size * max(1, math.ceil(span / max(1, width * 1.06)))
    return (
        text,
        min(fonts),
        next(iter(colors)) if len(colors) == 1 else "",
        bool(fits and needed <= height * 1.08),
    )


def _shape(node):
    chart = _find(node, "a:graphic/a:graphicData/c:chart")
    xf = _find(node, "p:xfrm" if chart is not None else "p:spPr/a:xfrm")
    if xf is None or int(xf.get("rot", 0)) % 21600000:
        raise ValueError
    offset = _find(xf, "a:off").attrib
    extent = _find(xf, "a:ext").attrib
    x, y, w, h = [int(n) / _PT for n in (offset["x"], offset["y"], extent["cx"], extent["cy"])]
    geom = _find(node, "p:spPr/a:prstGeom")
    kind = geom.get("prst") if geom is not None else ""
    text, size, ink, fits = _copy(_find(node, "p:txBody"), w, h)
    return Box(
        kind,
        x,
        y,
        w,
        h,
        text,
        size,
        ink,
        _color(_find(node, "p:spPr")),
        fits,
        chart.attrib[_ID] if chart is not None else "",
    )


def _overlap(a, b):
    return min(a.right, b.right) - max(a.x, b.x) > 0.1 and min(a.bottom, b.bottom) - max(a.y, b.y) > 0.1


def _text(page):
    return {s.text: s for s in page if s.text}


def _exact(page, labels):
    return Counter(s.text for s in page if s.text) == Counter(labels)


def _cover(page, bg, w, h):
    labels = ["VIGIE / 2027", "Veille côtière", "Sécurité des ports"]
    values = _text(page)
    copy = _exact(page, labels)
    text = [values[t] for t in labels if t in values]
    art = [s for s in page if not s.text and s.x >= 0.55 * w - 0.1 and not s.chart]
    towers = [
        s
        for s in art
        if s.kind == "rect" and s.fill == "FFFFFF" and s.h >= h / 4 - 0.1 and s.h >= 2 * s.w - 0.1
    ]
    lamps = [
        s
        for s in art
        if s.kind == "ellipse"
        and s.fill == "FF9045"
        and s.w >= 0.45 * 72 - 0.1
        and abs(s.w - s.h) <= 0.05 * max(s.w, s.h)
    ]
    waves = sorted(
        (s for s in art if s.kind == "rect" and s.fill == "61D3E5" and s.w >= 144 - 0.1 and s.w > s.h),
        key=lambda s: s.y,
    )
    return {
        "cover_copy": copy,
        "title_hierarchy": copy and all(s.size >= n for s, n in zip(text, (18, 42, 22), strict=False)),
        "left_grid": copy
        and max(s.right for s in text) <= 0.55 * w + 0.1
        and max(s.x for s in text) - min(s.x for s in text) <= 10.81
        and text[0].y < text[1].y < text[2].y,
        "night_palette": copy and bg == "102941" and all(s.ink == "FFFFFF" for s in text),
        "tower_geometry": bool(towers),
        "lantern_alignment": any(
            abs(lamp.cx - t.cx) <= 5 and -0.1 <= t.y - lamp.bottom <= 21.61 for lamp in lamps for t in towers
        ),
        "separate_wave_bars": len(waves) == 3
        and all(a.bottom < b.y for a, b in pairwise(waves))
        and any(t.bottom <= waves[0].y + 0.1 for t in towers),
    }


def _reuse(pages, backgrounds, w, h):
    titles = ["Seconde vie", "Matière sauvée", "Suite du pilote"]
    labels = [
        ["Atelier pilote", "Bilan de juin 2027"],
        ["240 kg", "180 kg", "Collectés", "Réemployés"],
        ["75 %", "Étendre à deux ateliers", "Arbitrage le 15 juillet"],
    ]
    text = [_text(page) for page in pages]
    headers = [m[t] for m, t in zip(text, titles, strict=False) if t in m]
    footers = [m[f"{i}/3"] for i, m in enumerate(text, 1) if f"{i}/3" in m]
    values = [[m[s] for s in row if s in m] for m, row in zip(text, labels, strict=False)]
    a, b, c = values
    return {
        "ordered_copy": all(
            _exact(page, [title, *row, f"{n}/3"])
            for n, (page, title, row) in enumerate(zip(pages, titles, labels, strict=False), 1)
        ),
        "title_grid": len(headers) == 3
        and all(s.size >= 32 and s.x < w / 3 and s.y < h / 4 for s in headers)
        and all(max(v) - min(v) <= 10.81 for v in ([s.x for s in headers], [s.y for s in headers])),
        "editorial_palette": len(headers) == 3
        and all(s.ink == "17324D" for s in headers)
        and backgrounds == ["FFF9EF"] * 3,
        "numbered_folios": len(footers) == 3
        and all(s.y >= 0.85 * h - 0.1 and s.cx > w / 2 and s.size >= 14 for s in footers),
        "opening_hierarchy": len(a) == 2
        and titles[0] in text[0]
        and text[0][titles[0]].bottom <= a[0].y < a[1].y,
        "aligned_metrics": len(b) == 4
        and min(b[0].size, b[1].size) >= 36
        and abs(b[0].y - b[1].y) <= 10.81
        and b[0].cx < w / 2 < b[1].cx
        and titles[1] in text[1]
        and text[1][titles[1]].bottom <= min(b[0].y, b[1].y),
        "correct_captions": len(b) == 4
        and all(s.bottom <= t.y and min(s.right, t.right) > max(s.x, t.x) for s, t in zip(b[:2], b[2:], strict=False))
        and b[2].cx < w / 2 < b[3].cx,
        "reuse_rate": "75 %" in text[2] and text[2]["75 %"].size >= 44,
        "closing_order": len(c) == 3
        and titles[2] in text[2]
        and text[2][titles[2]].bottom <= c[0].y < c[1].y < c[2].y,
    }


def _cache(ref):
    if ref is None:
        return []
    cache = _find(ref, "c:strCache")
    if cache is None:
        cache = _find(ref, "c:numCache")
    if cache is None:
        return []
    points = cache.findall("c:pt", _NS)
    values = {int(p.attrib["idx"]): p.findtext("c:v", "", _NS) for p in points}
    if set(values) != set(range(len(points))) or _val(cache, "c:ptCount") != str(len(points)):
        return []
    return [values[i] for i in range(len(points))]


def _workbook(data, refs, expected):
    book = _parts(data)
    path = _link(book, "", "officeDocument")
    sheet_name = None
    cols = []
    for ref, seq in zip(refs, expected, strict=False):
        formula = ref.findtext("c:f", "", _NS)
        m = re.fullmatch(
            r"('(?:[^']|'')+'|[^'!]+)!\$?([A-Z]{1,3})\$?([1-9]\d{0,6})(?::\$?\2\$?([1-9]\d{0,6}))?", formula
        )
        if not m:
            return False
        name, col, start, end = m.groups()
        name = name.strip("'").replace("''", "'")
        if sheet_name not in (None, name) or int(end or start) != int(start) + len(seq) - 1:
            return False
        sheet_name = name
        cols.append([col + str(int(start) + i) for i in range(len(seq))])
    if len(set(cols[1] + cols[2])) != 8:
        return False
    (sheet,) = [s for s in book[path].findall("x:sheets/x:sheet", _NS) if s.get("name") == sheet_name]
    rows = book[_link(book, path, "worksheet", sheet.attrib[_ID])]
    cells = {c.attrib["r"]: c for c in rows.findall("x:sheetData/x:row/x:c", _NS)}
    strings = []
    if any(c.get("t") == "s" for c in cells.values()):
        root = book[_link(book, path, "sharedStrings")]
        strings = [
            "".join(t.text or "" for t in s.iterfind(".//x:t", _NS)) for s in root.findall("x:si", _NS)
        ]
    for addresses, seq in zip(cols, expected, strict=False):
        for addr, target in zip(addresses, seq, strict=False):
            cell = cells[addr]
            if _find(cell, "x:f") is not None:
                return False
            v = cell.findtext("x:v", "", _NS)
            kind = cell.get("t", "n")
            if kind == "s":
                if not v.isdigit():
                    return False
                v = strings[int(v)]
            elif kind == "inlineStr":
                v = "".join(t.text or "" for t in cell.iterfind(".//x:t", _NS))
            if isinstance(target, int):
                if kind != "n" or float(v) != target:
                    return False
            elif v != target:
                return False
    return True


def _chart_details(files, slide, frame):
    path = _link(files, slide, "chart", frame.chart)
    chart = files[path]
    area = _find(chart, "c:chart/c:plotArea")
    bars = _find(area, "c:barChart")
    if bars is None:
        return {}
    (series,) = area.findall(".//c:ser", _NS)
    refs = [_find(series, p) for p in ("c:tx/c:strRef", "c:cat/c:strRef", "c:val/c:numRef")]
    labels = _find(series, "c:dLbls")
    if labels is None:
        labels = _find(bars, "c:dLbls")
    axis = _find(area, "c:catAx")

    def large(node):
        style = _find(node, "c:txPr/a:p/a:pPr/a:defRPr")
        if style is None or style.get("sz") is None:
            style = _find(chart, "c:txPr/a:p/a:pPr/a:defRPr")
        return style is not None and int(style.get("sz", 0)) >= 1400

    expected = [["On time (%)"], ["North", "East", "South", "West"], [84, 92, 76, 88]]
    cached = [_cache(r) for r in refs]
    checks = {
        "clustered_columns": _val(bars, "c:barDir") == "col"
        and _val(bars, "c:grouping") == "clustered"
        and series in list(bars),
        "series_name": cached[0] == expected[0],
        "category_order": cached[1] == expected[1],
        "numeric_points": [float(v) for v in cached[2]] == expected[2],
        "category_axis": axis is not None
        and not _enabled(axis, "c:delete")
        and _val(axis, "c:tickLblPos") != "none"
        and _val(axis, "c:tickLblSkip", "1") == "1"
        and _val(axis, "c:scaling/c:orientation", "minMax") == "minMax"
        and large(axis),
        "value_labels": labels is not None
        and _enabled(labels, "c:showVal")
        and _val(labels, "c:dLblPos") == "outEnd"
        and not _enabled(labels, "c:delete")
        and _find(labels, "c:dLbl") is None
        and large(labels),
        "no_legend": _find(chart, "c:chart/c:legend") is None,
    }
    try:
        book = _link(files, path, "package", _find(chart, "c:externalData").attrib[_ID])
        checks["embedded_cells"] = _workbook(files[book], refs, expected)
    except (AttributeError, KeyError, TypeError, ValueError):
        checks["embedded_cells"] = False
    return checks


def _repair(files, path, page, w, h):
    labels = ["On-time repairs", "16 pts", "East leads South"]
    values = _text(page)
    boxes = [values[t] for t in labels if t in values]
    charts = [s for s in page if s.chart]
    copy = _exact(page, labels)
    result = {
        "repair_copy": copy,
        "title_and_spread": copy and all(s.size >= n for s, n in zip(boxes, (34, 36, 18), strict=False)),
    }
    if len(charts) == 1:
        chart = charts[0]
        result["chart_and_sidebar"] = (
            copy
            and boxes[0].y < 0.25 * h
            and boxes[0].bottom <= min(chart.y, boxes[1].y) + 0.1
            and chart.w >= 0.5 * w - 0.1
            and chart.h >= 0.45 * h - 0.1
            and chart.right <= 0.7 * w + 0.1
            and min(s.x for s in boxes[1:]) >= 0.7 * w - 0.1
            and boxes[1].bottom <= boxes[2].y + 0.1
        )
        result.update(_chart_details(files, path, chart))
    return result


def grade(task_id, path):
    """Return all required checks. Malformed or missing output cannot pass."""
    result = dict.fromkeys(_COMMON + _SPECIFIC[task_id], False)
    try:
        files = _read(path)
        root = _link(files, "", "officeDocument")
        pres = files[root]
        paths = [_link(files, root, "slide", s.attrib[_ID]) for s in pres.findall("p:sldIdLst/p:sldId", _NS)]
        if (
            not paths
            or len(paths) > 12
            or len(set(paths)) != len(paths)
            or not any(
                c.get("PartName") == "/" + root
                and c.get("ContentType")
                == "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
                for c in files["[Content_Types].xml"]
            )
        ):
            return result
        size = _find(pres, "p:sldSz")
        w, h = [int(size.attrib[k]) / _PT for k in ("cx", "cy")]
        if not 0 < w < 5000 or not 0 < h < 5000:
            return result
        result["widescreen"] = abs(w / h - 16 / 9) < 0.005
        result["page_count"] = len(paths) == (3 if task_id == "slides-reuse" else 1)
        pages, backgrounds = [], []
        native = clean = True
        for slide_path in paths:
            slide = files[slide_path]
            if slide.get("show") in {"0", "false"}:
                return result
            tree = _find(slide, "p:cSld/p:spTree")
            if tree is None or len(tree) > 200:
                return result
            shapes = []
            for node in tree:
                kind = node.tag.split("}")[-1]
                if kind in {"nvGrpSpPr", "grpSpPr", "extLst"}:
                    continue
                if kind not in {"sp", "graphicFrame"} or _find(node, ".//a:blip") is not None:
                    native = False
                    continue
                if _find(node, ".//p:ph") is not None:
                    clean = False
                if any(c.get("hidden") in _TRUE for c in node.findall(".//p:cNvPr", _NS)):
                    native = False
                box = _shape(node)
                if kind == "graphicFrame" and not box.chart:
                    native = False
                shapes.append(box)
            if not shapes:
                return result
            pages.append(shapes)
            backgrounds.append(_color(_find(slide, "p:cSld/p:bg/p:bgPr")))
        all_boxes = [s for page in pages for s in page]
        texts = [s for s in all_boxes if s.text]
        if not texts:
            return result
        result.update(
            valid_presentation=True,
            native_objects=native
            and sum(bool(s.chart) for s in all_boxes) == int(task_id == "slides-repairs")
            and (task_id != "slides-repairs" or len(all_boxes) == 4),
            no_placeholders=clean
            and all(
                not re.search(r"lorem ipsum|placeholder|click to|cliquez|\bTODO\b", s.text, re.IGNORECASE)
                for s in texts
            ),
            on_slide=all(
                s.x >= -0.1
                and s.y >= -0.1
                and s.w > 0
                and s.h > 0
                and s.right <= w + 0.1
                and s.bottom <= h + 0.1
                for s in all_boxes
            ),
            text_and_chart_clearance=not any(
                _overlap(a, b)
                for page in pages
                for a, b in combinations(page, 2)
                if (a.text or a.chart) and (b.text or b.chart or b.fill)
            ),
            font_floor=all(
                s.size >= (14 if task_id == "slides-reuse" and re.fullmatch("[123]/3", s.text) else 18)
                for s in texts
            ),
            text_capacity_estimate=all(s.fits for s in texts),
        )
        if result["page_count"]:
            if task_id == "slides-lighthouse":
                result.update(_cover(pages[0], backgrounds[0], w, h))
            elif task_id == "slides-repairs":
                result.update(_repair(files, paths[0], pages[0], w, h))
            else:
                result.update(_reuse(pages, backgrounds, w, h))
    except Exception:  # noqa: BLE001 - malformed package, including unsupported ZIP codecs, fails closed
        result["valid_presentation"] = False
    return result
