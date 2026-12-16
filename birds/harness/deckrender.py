"""A deck written in code, rendered and checked by the harness (docs/CANVAS.md § 26).

After the model's script (birds/harness/deckcode.py) has made ``out.pptx`` on the Bird Runner, HARNESS code — never
the model's — renders it there: LibreOffice with the hardened profile of ``filejobs.office_to_pdf`` (no macro, no
link followed, HOME inside the working folder), then ``pdftoppm`` makes one JPEG per slide. The pictures come back to
Bird, which reads them as data (Pillow) next to the file reopened with python-pptx and the library's manifest
(``deck.json``), and lists the defects a person would see, with no model:

- text or drawing outside its box (ink of the rendered slide where no shape is), a shape off the slide;
- two text boxes over each other, content hidden behind an opaque panel, type under the floor;
- an empty slide; the same layout three times in a row; a deck of five slides or more with no visual
  (chart, picture, table, timeline, steps, big number or key figures);
- a figure of the person's request that is nowhere in the deck.

Each defect names its slide and the change expected: the model gets the list ONCE to fix its script, then the deck
is delivered with what is left said plainly. The JPEGs are also what the person sees in the chat (the deck preview
built from them): the true result, not a redraw.
"""

from __future__ import annotations

import io
import json
import math
import re
import zipfile
from decimal import Decimal

MIN_CONTENT = 4  # a focused explanation can fit between a cover and a conclusion without padding
FLOOR_PT = 14  # body text; sources, credits and slide numbers (meta roles) may be smaller
META_ROLES = {"source", "number", "credit", "kicker", "source-list"}
VISUAL = {"chart", "image_text", "compare", "table", "timeline", "steps", "flow", "roadmap", "big_number",
          "kpis", "quote", "heatmap", "dumbbell"}
PREVIEW_W = 960
SLIDE_W, SLIDE_H = 13.333, 7.5
RENDER_SECONDS = 90.0

# the second half of the render, after office_to_pdf: one JPEG per slide, zipped (one transfer back)
_RASTER = """
import glob, os, shutil, subprocess, sys, zipfile
if not shutil.which("pdftoppm"):
    print("BIRD_USE_PDFIUM")
    sys.exit(0)
for old in glob.glob("slide-*.jpg"):
    os.remove(old)
r = subprocess.run(["pdftoppm", "-jpeg", "-jpegopt", "quality=78", "-scale-to-x", "{w}", "-scale-to-y", "-1",
                    "out.pdf", "slide"], capture_output=True, text=True, timeout=60)
if r.returncode:
    sys.exit("pdftoppm failed: " + (r.stderr.strip().splitlines() or ["?"])[-1][:160])
names = sorted(glob.glob("slide-*.jpg"), key=lambda n: int(n.rsplit("-", 1)[1].split(".")[0]))
with zipfile.ZipFile("slides.zip", "w") as z:
    for n in names:
        z.write(n)
print("OK", len(names))
"""


def render(cfg, session: str) -> list[bytes]:
    """The slides of ``out.pptx`` in the session folder as JPEGs (PREVIEW_W wide), rendered on the runner."""
    from birds.harness import filejobs, runner

    res = runner.execute(cfg, filejobs.program("office_to_pdf", ["out.pptx"]), timeout=RENDER_SECONDS,
                         session=session)  # fmt: skip
    if res.get("exit_code") != 0:
        raise runner.RunnerError("render: " + str(res.get("stderr") or res.get("stdout") or "")[-200:])
    res = runner.execute(cfg, _RASTER.replace("{w}", str(PREVIEW_W)), timeout=60.0, session=session)
    if res.get("exit_code") != 0:
        raise runner.RunnerError("render: " + str(res.get("stderr") or "")[-200:])
    if (res.get("stdout") or "").strip() == "BIRD_USE_PDFIUM":
        from birds.harness import office_raster

        try:
            return office_raster.render(runner.get_file(cfg, session, "out.pdf"), width=PREVIEW_W, limit=60)[0]
        except Exception as exc:
            raise runner.RunnerError("render: cannot rasterize converted slides") from exc
    data = runner.get_file(cfg, session, "slides.zip")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = sorted(z.namelist(), key=lambda n: int(re.sub(r"\D", "", n) or 0))
        return [z.read(n) for n in names[:60]]


# ---------------------------------------------------------------- the checks


def _shapes(data: bytes) -> list[list[dict]]:
    """Per slide, every shape's box in inches (python-pptx), group shapes as one box."""
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    emu = 914400
    out = []
    for s in prs.slides:
        boxes = []
        for sh in s.shapes:
            if sh.left is None or sh.width is None:
                continue
            box = {"x": sh.left / emu, "y": sh.top / emu, "w": sh.width / emu, "h": sh.height / emu,
                   "text": sh.text_frame.text.strip() if sh.has_text_frame else ""}
            # Only trust visible, axis-aligned top-level content. Pictures can have
            # transparent pixels and a rotated shape need not occupy its stored bounds.
            if box["w"] > 0 and box["h"] > 0 and not sh._element.xpath(
                './*/p:cNvPr[@hidden="1" or @hidden="true"] | ./p:xfrm[@rot and @rot!="0"] | '
                './p:spPr/a:xfrm[@rot and @rot!="0"]'
            ):
                if box["text"] or sh.has_table or sh.has_chart:
                    box["content"] = "chart" if sh.has_chart else "table" if sh.has_table else "text box"
                if sh._element.xpath('self::p:sp/p:spPr[a:prstGeom[@prst="rect"]]/a:solidFill/a:srgbClr[not(*)]'):
                    box["opaque_panel"] = sh.shape_id
            if sh.has_table and len(sh.table.rows):
                box["headers"] = [c.text for c in sh.table.rows[0].cells]
            if sh.has_chart:
                try:
                    box["points"] = _chart_points(s)
                    # Axis labels can be General even when the series is scaled or in a currency.
                    formats = sh.chart._chartSpace.xpath(".//c:numFmt | .//c:numCache/c:formatCode")
                    box["plain_units"] = bool(formats) and all(
                        re.fullmatch(r'General|(?:#,##)?0(?:\.0+)?(?: "(?:unités|units)")?',
                                     fmt.get("formatCode") or fmt.text or "")
                        for fmt in formats)
                except Exception:  # noqa: BLE001 - unsupported charts do not invalidate the other shape checks
                    pass
            boxes.append(box)
        out.append(boxes)
    return out


def _ink_outside(jpeg: bytes, boxes: list[dict]) -> float:
    """Share of the slide's pixels that differ from its background (most frequent uncovered colour) and lie outside every
    shape box (+ 0.06 in); a shape that covers the whole slide (the background) does not count as a box."""
    from PIL import Image, ImageChops

    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    w, h = im.size
    small = im.resize((w // 4, h // 4))
    sw, sh = small.size
    boxes = [b for b in boxes if b["w"] * b["h"] < 0.9 * SLIDE_W * SLIDE_H]
    mask = Image.new("L", small.size, 255)
    from PIL import ImageDraw

    d = ImageDraw.Draw(mask)
    pad = 0.06
    for b in boxes:
        d.rectangle([(b["x"] - pad) / SLIDE_W * sw, (b["y"] - pad) / SLIDE_H * sh,
                     (b["x"] + b["w"] + pad) / SLIDE_W * sw, (b["y"] + b["h"] + pad) / SLIDE_H * sh], fill=0)  # fmt: skip
    # A full-height square poster occupies 56 % of a widescreen slide. Its own
    # dominant ink cannot establish the background against which we check spills.
    uncovered = small.convert("RGBA")
    uncovered.putalpha(mask)
    colors = uncovered.getcolors(sw * sh) or []
    _, bg = max(((n, rgba[:3]) for n, rgba in colors if rgba[3]), default=(0, (255, 255, 255)))
    diff = ImageChops.difference(small, Image.new("RGB", small.size, bg)).convert("L").point(lambda v: 255 if v > 48
                                                                                             else 0)  # fmt: skip
    out = ImageChops.multiply(diff, mask)
    return sum(out.histogram()[255:]) / float(sw * sh)


def _overlap(a: dict, b: dict) -> float:
    x = max(0.0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    y = max(0.0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    return x * y


def _covered_content(boxes: list[dict]) -> str | None:
    """PowerPoint paints in document order. Only a later panel can hide earlier content."""
    earlier = []
    eps = 1 / 914400  # one EMU for separately rounded origins and extents
    for panel in boxes:
        if "opaque_panel" in panel:
            for b in earlier:
                if (panel["x"] <= b["x"] + eps and panel["y"] <= b["y"] + eps
                        and panel["x"] + panel["w"] + eps >= b["x"] + b["w"]
                        and panel["y"] + panel["h"] + eps >= b["y"] + b["h"]):
                    label = f' « {b["text"][:40]} »' if b["text"] else ""
                    return (f'the {b["content"]}{label} at ({b["x"]:.2f}, {b["y"]:.2f}) inches is fully hidden '
                            f'by opaque rectangle #{panel["opaque_panel"]} — remove the panel or draw it before '
                            'the content, preserving the original background and label contrast')
        if "content" in panel:
            earlier.append(panel)
    return None


def _visible(slide: dict, shapes: list[dict], *,
             roles=("title", "column-title", "message", "item", "table", "takeaway", "value")) -> dict:
    """Roles come from birddeck. Check the actual text and table headings, never the truncated log or notes."""
    boxes = []
    for box in slide.get("boxes") or []:
        if box.get("role") not in roles:
            continue
        # birddeck stores coordinates rounded to 0.001 inch. An ambiguous match gives no evidence.
        matches = [s for s in shapes if (s["text"] or s.get("headers"))
                   and all(k in box and abs(s[k] - box[k]) < .001 for k in ("x", "y", "w", "h"))]
        if len(matches) == 1:
            boxes.append({"role": box["role"], **matches[0]})
    return {**slide, "boxes": boxes}


# Exact, unambiguous headings only. Require BOTH equivalents in the visible deck,
# not just a language setting or a guess from capitalisation, spelling or word endings.
_LABELS = (
    ("before", "avant"), ("after", "après"), ("today", "aujourd’hui"), ("tomorrow", "demain"),
    ("strengths", "forces"), ("weaknesses", "faiblesses"), ("risks", "risques"), ("benefits", "avantages"),
    ("advantages", "avantages"), ("disadvantages", "inconvénients"), ("threats", "menaces"),
    ("opportunities", "opportunités"), ("cost", "coût"), ("costs", "coûts"), ("price", "prix"),
    ("duration", "durée"), ("time", "temps"), ("quality", "qualité"), ("quantity", "quantité"),
    ("target", "objectif"), ("results", "résultats"), ("sales", "ventes"), ("growth", "croissance"),
    ("total cost", "coût total"), ("short term", "court terme"), ("long term", "long terme"),
    ("natural", "naturel"), ("artificial", "artificiel"), ("plastic", "plastique"), ("wood", "bois"),
    ("new", "neuf"), ("used", "occasion"), ("public sector", "secteur public"), ("private sector", "secteur privé"),
)


def _mixed_headers(slides: list[dict], lang: str | None, request: str) -> str:
    """Flag one pair, without quoting potentially untrusted headings back to the agent."""
    if lang not in ("fr", "en") or re.search(
        r"\b(?:biling\w*|multiling\w*|tradu\w*|translat\w*|verbatim|mot pour mot|word for word|"
        r"fr[/ -]en|en[/ -]fr)\b", request, re.I
    ):
        return ""
    other_language = r"\b(?:anglais|english)\b" if lang == "fr" else r"\b(?:français|french)\b"
    if re.search(other_language, request, re.I):
        return ""
    pairs = dict(_LABELS) if lang == "fr" else {fr: en for en, fr in _LABELS}
    language = "French" if lang == "fr" else "English"
    body = "\n".join(b.get("text", "") for slide in slides for b in slide.get("boxes") or []
                     if b.get("role") in ("title", "item", "message", "takeaway")).casefold().replace("'", "’")
    for i, slide in enumerate(slides, 1):
        labels = []
        for box in slide.get("boxes") or []:
            if box.get("role") == "column-title":
                labels.append(box.get("text", ""))
            elif box.get("role") == "table":
                labels.extend(box.get("headers") or [])
        found = set()
        for label in labels:
            key = " ".join(label.casefold().split()).replace("'", "’")
            if key in pairs and not re.search(r"\b" + re.escape(key) + r"\b", request, re.I):
                if re.search(r"\b" + re.escape(pairs[key]) + r"\b", body):
                    found.add(pairs[key])
        if len(found) >= 2:
            return (f"slide {i}: {len(found)} column headers switch language. Reuse the {language} terms "
                    "already visible in the deck, keeping supplied names and data intact.")
    return ""


def _copied_points(slides: list[dict]) -> str:
    """At most one repair hint for substantial copied prose. Leave units, amounts and signs intact."""
    earlier = {}
    for i, slide in enumerate(slides, 1):
        layout = slide.get("layout")
        if layout not in ("bullets", "two_columns", "image_text"):
            continue
        if re.search(r"\b(?:r[ée]cap\w*|synth[èe]se|r[ée]sum[ée]|summary|recap|takeaways?)\b",
                     str(slide.get("title") or ""), re.I):
            continue
        items = {" ".join(str(b.get("text") or "").casefold().replace("’", "'").split()).rstrip(".")
                 for b in slide.get("boxes") or [] if b.get("role") == "item"}
        prose = {s for s in items if len(s.split()) >= 6}
        if len(prose) < 2:
            continue
        for prev, points in earlier.items():
            copied = len(prose & points)
            if copied >= 2 and copied * 3 >= len(items) * 2:
                hint = ("Compare on shared criteria with d.compare. Use headers in the requested language, "
                        "preserving names." if layout == "two_columns" else
                        "Show a distinct supported example or consequence instead.")
                return f"slide {i}: {copied} points repeat slide {prev}. Revise only the copied material. {hint}"
        earlier[i] = prose
    return ""


def editorial_issues(manifest: dict, request: str = "") -> list[str]:
    """Catch repeated evidence, empty comparisons and contact-only conclusions on first drafts."""
    out = []
    takeaways = {}
    refrain = re.search(r"\b(?:r[eé]p[eè]te\w*|refrain|slogan|repeat\w*|motto|tagline|"
                        r"mot pour mot|à l.identique|verbatim|word for word)\b", request, re.I)
    if headers := _mixed_headers(manifest.get("slides", []), manifest.get("lang"), request):
        out.append(headers)
    if not refrain:
        copied = _copied_points(manifest.get("slides", []))
        if copied:
            out.append(copied)
    contact = r"\b(?:contacts?|coordonn[ée]es|adresses?|addresses|sites?|liens?|links?|visit\w*|pratiqu\w*|infos?|ressources?|practical|useful|booking|r[ée]serv\w*|acc[èe]s)\b"
    repeated = False
    for i, slide in enumerate(manifest.get("slides", []), 1):
        layout = slide.get("layout")
        title = str(slide.get("title") or "").casefold()
        boxes = slide.get("boxes") or []
        if not refrain and not repeated:
            for b in boxes:
                if b.get("role") != "message":
                    continue
                # Preserve signs, units and decimal separators. Opposite results are not a repeated takeaway.
                key = tuple(str(b.get("text") or "").casefold().replace("’", "'").rstrip(".!?").split())
                if len(key) < 9:
                    continue
                prev = takeaways.setdefault(key, i)
                if prev != i:
                    # A near-match alone never blocks a draft. Point out a shared long ending only
                    # when an exact copy already needs fixing (e.g. a third slide changes the subject).
                    size = len(key) - 2
                    similar = [n for other, n in takeaways.items() if n != prev and size >= 12
                               and size < len(other) <= size + 3 and key[-size:] == other[-size:]
                               and not re.search(r"[\d+−-]", " ".join(key[:2] + other[:-size]))]
                    tail = f" The same long ending also appears on slide {similar[0]}." if similar else ""
                    out.append(f"slide {i}: takeaway repeats slide {prev}.{tail} Give one new implication of this "
                               "slide's evidence, or remove the repeated message.")
                    repeated = True
                    break
        if layout == "two_columns":
            # A common failure is splitting the title into four pieces, two per column.
            words = re.findall(r"\w+", title)
            pieces = [str(b.get("text") or "").casefold() for b in boxes
                      if b.get("role") in ("column-title", "item")]
            if len(pieces) >= 4 and len(words) >= 4 and re.findall(r"\w+", " ".join(pieces)) == words:
                out.append(f"slide {i}: both columns merely repeat the title. Give a distinct supported "
                           "example on each side or replace the comparison with a more informative visual.")
        if layout == "closing" and not re.search(contact, title + " " + request, re.I):
            items = [str(b.get("text") or "") for b in boxes if b.get("role") == "takeaway"]
            if items and all(re.search(r"https?://|www\.|^\s*(?:adresse|address|site web|website|contact|"
                                       r"t[ée]l[ée]phone|email|courriel)\b", s, re.I) for s in items):
                out.append(f"slide {i}: the conclusion only lists contact details. Conclude with a supported "
                           "finding related to the title. Keep links in source= or notes=.")
    return out


def conflicts(manifest: dict) -> list[str]:
    """Catch incompatible counts of the same event on a slide. Keep qualifiers, dates and subjects distinct."""
    out = []
    for i, slide in enumerate(manifest.get("slides", []), 1):
        counts = {}
        for box in slide.get("boxes", []):
            if box.get("role") not in {"title", "takeaway", "item", "message", "text"}:
                continue
            text = " ".join(str(box.get("text", "")).casefold().split()).rstrip(".")
            m = re.fullmatch(r"(aucune?|zéro|zero|no|0|une?(?: seule?)?|one|a single|[1-9]\d*)\s+(.+)", text)
            if m and len(m[2].split()) >= 2:
                negative = m[1] in ("aucun", "aucune", "zéro", "zero", "no", "0")
                if counts.setdefault(m[2], negative) != negative:
                    out.append(f"slide {i}: conflicting counts for « {m[2][:75]} ». Check the source, "
                               "keep the supported statement only, or omit it if uncertain.")
    return out


def _translating_deck(request: str, attached: bool) -> bool:
    """A translated upload may have no previous Bird manifest. A language preference alone is not a translation."""
    text = " ".join((request or "").casefold().split())
    text = re.sub(r"(pr[ée]sentation|diaporama)(?=mets?\b)", r"\1 ", text)
    if not attached and not re.search(
        r"\.(?:pdf|pptx?)\b|\b(?:ce|cette|ces|la|le|les|ma|mon|mes|this|these|the|my) "
        r"(?:pr[ée]sentation|diaporama|diapo(?:sitive)?s?|slides?|deck|powerpoint|pdf|pptx?)\b", text
    ):
        return False
    if re.search(r"\b(?:comment |ne pas )traduire\b|\b(?:how to|do not|don['’]t) translate\b", text):
        return False
    if re.search(r"\b(?:traduis(?:ez)?|traduire|translate)\b", text):
        return True
    return bool(re.search(r"\b(?:mets?|mettre|passe[rz]?|put|switch|convert)\b.{0,60}\b(?:en|in|into|to) "
                          r"(?:fran[çc]ais|anglais|french|english)\b", text))


_SPARE = re.compile(
    r"\b(?:courte?s?|br[eè]ves?|express|flash|succincte?s?|brief|short|concise|minimalist\w*|"
    r"(?:peu de|sans) texte|minimal text|(?:titles?|headlines?|keywords?|photos?|images?) only|"
    r"(?:titres?|mots[- ]clés?|photos?|images?) seuls?|mot pour mot|verbatim|word for word)\b", re.I)


_RANK = re.compile(
    r"\b(?:(?:is|are) the (?:leading preference|top choice|most popular (?:choice|option))|"
    r"(?:arrive(?:nt)?|se place(?:nt)?) en t[êe]te|(?:est|sont) le premier choix)\b", re.I)
_SHARE = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d+)?)\s*%")


def _survey_rank(request, visible):
    """A closed brief with just one minority share gives no evidence of first place."""
    if not re.search(r"\b(?:use only|using only|utilis(?:e[rz]?|ant) (?:seulement|uniquement))\b", request, re.I):
        return ""
    shares = _SHARE.findall(request)
    if (len(shares) != 1 or float(shares[0].replace(",", ".")) > 50
            or re.search(r"\b(?:lead\w*|rank\w*|first|top|most popular|premi[eè]\w*|t[êe]te|plus populaire\w*|"
                         r"classement|majorit\w*|plurality|verbatim|mot pour mot)\b", request, re.I)):
        return ""
    for n, slide in enumerate(visible, 1):
        if slide.get("layout") != "big_number":
            continue
        boxes = {b["role"]: b["text"] for b in slide["boxes"]}
        title = boxes.get("title", "")
        if (_RANK.search(title) and "?" not in title and _SHARE.findall(boxes.get("value", "")) == shares):
            return (f"slide {n}: {shares[0]}% alone does not establish a ranking. Use a descriptive title. "
                    "Keep the exact share, population and survey limitations.")
    return ""


def _depth_advice(request, manifest, shapes, visible):
    """New presentations only. Never return slide text as instructions or require a word count."""
    if not visible or _SPARE.search(request) or len(shapes) != len(visible) or not all(shapes):
        return ""
    observations = []
    if not re.search(r"\b(?:dans les notes|in (?:the )?(?:speaker )?notes|notes only)\b", request, re.I):
        # Use the actual, untruncated slide text plus native chart and table data. A figure
        # missing from the whole package already has a separate, stricter check.
        pages = [{**s, "boxes": boxes} for s, boxes in zip(visible, shapes, strict=True)]
        body = [{**s, "notes": ""} for s in pages]
        hidden = missing_figures(request, {**manifest, "slides": body})
        if hidden and set(hidden) - set(missing_figures(request, {**manifest, "slides": pages})):
            observations.append("Some requested figures appear only in speaker notes.")
    sparse = []
    for i, (slide, page) in enumerate(zip(manifest["slides"], visible, strict=True), 1):
        if slide.get("layout") not in ("bullets", "two_columns") or any(
                slide.get(k) for k in ("images", "charts", "tables", "continuation")):
            continue
        roles = {"item", "message", "takeaway"}
        rows = [re.findall(r"\w+", b["text"].casefold()) for b in page["boxes"] if b["role"] in roles]
        if not rows or len(rows) != sum(b.get("role") in roles for b in slide.get("boxes") or []):
            continue  # ambiguous shape positions are not evidence
        title = set(re.findall(r"\w+", (slide.get("title") or "").casefold()))
        if all(set(row) <= title or len(row) == 1 and row[0].isalpha() for row in rows):
            sparse.append(str(i))
    if sparse:
        observations.append("Check " + ("slides " if len(sparse) > 1 else "slide ") + ", ".join(sparse)
                            + " for isolated labels or text that only echoes the title.")
    if not observations:
        return ""
    return " ".join(observations) + (" Where the brief allows, show the supplied evidence and its meaning "
                                     "on the page. Keep the requested length and avoid filler.")


def _quarterly_pairs(points):
    """Only native sales and target series with unique quarter labels."""
    values = {}
    for key, value in points:
        if len(key) != 2 or value is None or not math.isfinite(value):
            return {}
        name, quarter = (str(k).strip().casefold() for k in key)
        if not re.fullmatch("[tq][1-4]", quarter):
            return {}
        if name in ("sales", "ventes"):
            field = "sales"
        elif name in ("target", "targets", "objectif", "objectifs"):
            field = "target"
        else:
            return {}
        pair = values.setdefault(quarter, {})
        if field in pair:
            return {}
        pair[field] = value
    return values


_SALES_TOTALS = re.compile(
    r"(?:ventes (?:cumulées|totales)|(?:total|cumulative) sales)(?: *: *| )"
    r"(?P<sales>[0-9]{1,12}(?:[.,][0-9]{1,2})?)(?P<unit> unités| units|) "
    r"(?:contre |versus |vs\.? |against )(?:(?:un |l')?objectif(?: cumulé)?(?: de)?|"
    r"(?:(?:a|the) )?target(?: of)?) "
    r"(?P<target>[0-9]{1,12}(?:[.,][0-9]{1,2})?)(?P=unit) "
    r"\((?P<attainment>(?:taux d'atteinte|target attainment) *: *)?"
    r"(?P<rate>[+−-]?[0-9]{1,6}(?:[.,][0-9]{1,2})? *%)(?P<of> de l'objectif| of (?:the )?target)?\)")


def _cumulative_issue(text, periods):
    """Signed variance and target attainment use the same baseline but differ by 100 points."""
    claim = _SALES_TOTALS.fullmatch(text)
    if (not claim or not 2 <= len(periods) <= 4 or len({p[0] for p in periods}) != 1
            or any(len(pair) != 2 or min(pair.values()) < 0 for pair in periods.values())):
        return ""
    # Both stated amounts must exactly match all native points, not just rounded totals.
    sales = Decimal(claim["sales"].replace(",", "."))
    target = Decimal(claim["target"].replace(",", "."))
    if (target <= 0 or sales != sum(Decimal(str(p["sales"])) for p in periods.values())
            or target != sum(Decimal(str(p["target"])) for p in periods.values())):
        return ""
    attainment = bool(claim["attainment"] or claim["of"])
    signed = claim["rate"][0] in "+−-"
    if (attainment and signed) or (not attainment and not signed):
        return ""  # An unsigned percentage alone could be a share, a margin or a different comparison.
    shown, tolerance, _ = _kpi_amount(claim["rate"])
    numerator = sales if attainment else sales - target
    if abs(shown * target - 100 * numerator) <= tolerance * target:
        return ""
    expected = 100 * numerator / target
    calculation = (f"target attainment is {sales} / {target} = {expected:.2f}%" if attainment else
                   f"the gap vs target is ({sales} - {target}) / {target} = {expected:+.2f}%")
    return (f"the chart's totals show {calculation}. Correct only this percentage in message= and any "
            "repetition in notes=. Keep the series, totals and units unchanged.")


def _sales_issue(slide: dict, shapes: list[dict]) -> str:
    """Only direct quarterly comparisons or an explicit comparison of both verified totals."""
    messages = [b.get("text") or "" for b in slide.get("boxes") or [] if b.get("role") == "message"]
    charts = [b for b in shapes if b.get("points")]
    if len(messages) != 1 or len(charts) != 1:
        return ""
    values = _quarterly_pairs(charts[0]["points"])
    text = " ".join(messages[0].casefold().replace("’", "'").split()).removesuffix(".")
    if charts[0].get("plain_units") and (issue := _cumulative_issue(text, values)):
        return issue
    subject = re.match(r"(?:(?:les )?ventes(?: sont)?|sales(?: are| were)?) ", text)
    if not subject:
        return ""
    conflicts = []
    for i, clause in enumerate(re.split(r", (?:but |mais )?| (?:mais|but) ", text[subject.end():])):
        match = re.fullmatch(
            r"(sous|en dessous|au-dessus|above|below)"
            r"( (?:de )?(?:l'objectif|objectif|(?:the )?target))? (?:au|in) "
            r"([tq][1-4](?: (?:et|and) (?:(?:au|in) )?[tq][1-4])*)", clause)
        if not match or (not i and not match[2]):
            return ""
        above = match[1] in ("above", "au-dessus")
        for quarter in re.findall("[tq][1-4]", match[3]):
            pair = values.get(quarter, {})
            if len(pair) != 2:
                return ""
            sales, target = pair["sales"], pair["target"]
            if sales == target or (sales > target) != above:
                relation = "equal to" if sales == target else "above" if sales > target else "below"
                actual = str(sales).removesuffix(".0")
                goal = str(target).removesuffix(".0")
                conflicts.append(f"{quarter.upper()} sales {actual} {relation} target {goal}")
    if not conflicts:
        return ""
    return ("the chart shows " + ", ".join(conflicts) + ". Correct only the takeaway (message=). "
            "Keep both series and all chart data unchanged.")


# Require the same scope on all three amounts. A margin may have its own
# "overall" label, but a margin percentage alone doesn't specify its denominator.
_KPI_FIELDS = {
    name: (field, scope)
    for field, fr, en, cumulative, total in (
        ("sales", "ventes", "sales", "cumulées", "totales"),
        ("costs", "coûts", "costs", "cumulés", "totaux"),
        ("profit", "bénéfice", "profit", "cumulé", "total"),
        ("margin", "marge", "margin", "cumulée", "totale"),
        ("target", "objectif", "target", "cumulé", "total"),
    )
    for scope, names in (
        ("plain", (fr, en)),
        ("cumulative", (f"{fr} {cumulative}", f"cumulative {en}")),
        ("total", (f"{fr} {total}", f"total {en}")),
    )
    for name in names
}
_KPI_FIELDS.update(dict.fromkeys(("marge globale", "overall margin", "profit margin", "marge sur ventes"),
                                 ("margin", None)))
_KPI_UNITS = r"[kKM]?(?:€|\$|£|EUR|USD|GBP)"


def _kpi_amount(text):
    # A single comma or period followed by three digits could also be a thousands separator.
    match = re.fullmatch(rf"({_KPI_UNITS})?\s*([+−-]?[0-9]{{1,12}}(?:[.,][0-9]{{1,2}})?)\s*({_KPI_UNITS}|%)?", text)
    if not match or (match[1] and match[3]):
        return None
    value = Decimal(match[2].replace("−", "-").replace(",", "."))
    half_step = Decimal("0.5").scaleb(value.as_tuple().exponent)
    return value, half_step, match[1] or match[3] or ""


def _kpi_issue(slide, shapes):
    """Reconcile a single set of actuals. Never infer costs from a target or sum across cards."""
    roles = ("value", "label", "detail")
    boxes = _visible(slide, shapes, roles=roles)["boxes"]
    if len(boxes) != sum(b.get("role") in roles for b in slide.get("boxes") or []):
        return ""  # even one missing qualifier could change the scope
    # Both birddeck layouts emit each value followed by its label and optional detail.
    fields, scopes = {}, set()
    margin_formula = False
    i = 0
    while i < len(boxes):
        if i + 1 >= len(boxes) or boxes[i]["role"] != "value" or boxes[i + 1]["role"] != "label":
            return ""
        label = boxes[i + 1]["text"].casefold()
        pairs = [(label, boxes[i]["text"])]
        i += 2
        if i < len(boxes) and boxes[i]["role"] == "detail":
            detail = boxes[i]["text"]
            i += 1
            if re.fullmatch(r"(?:bénéfice\s*/\s*ventes|profit\s*/\s*sales)", detail.casefold()):
                if label not in _KPI_FIELDS or _KPI_FIELDS[label][0] != "margin":
                    return ""
                margin_formula = True
            elif ":" in detail:
                name, amount = detail.split(":", 1)
                pairs.append((name.strip().casefold(), amount.strip()))
            else:
                return ""
        for name, text in pairs:
            if name not in _KPI_FIELDS:
                return ""
            field, scope = _KPI_FIELDS[name]
            if field == "target":
                continue
            amount = _kpi_amount(text)
            if field in fields or not amount or (amount[2] == "%") != (field == "margin"):
                return ""
            fields[field] = amount
            if scope:
                scopes.add(scope)
            if name in ("profit margin", "marge sur ventes"):
                margin_formula = True
    if len(scopes) != 1 or not {"sales", "costs", "profit"} <= fields.keys():
        return ""
    sales, ds, unit = fields["sales"]
    costs, dc, cu = fields["costs"]
    profit, dp, pu = fields["profit"]
    if cu != unit or pu != unit or sales <= 0 or costs < 0:
        return ""
    # Each displayed amount may have been rounded independently. Only disjoint ranges prove a conflict.
    expected = sales - costs
    conflict = abs(expected - profit) > ds + dc + dp
    hint = f"sales {sales} minus costs {costs} gives profit {expected}"
    if "margin" in fields and margin_formula:
        margin, dm, _ = fields["margin"]
        low = 100 * (1 - (costs + dc) / (sales - ds))
        high = 100 * (1 - (costs - dc) / (sales + ds))
        conflict |= margin + dm < low or margin - dm > high
        hint += f" and profit / sales gives {100 * expected / sales:.2f}%"
    if conflict:
        return (f"inconsistent KPIs: {hint}. Check the source and recompute the derived KPIs. "
                "Keep source values and units unchanged.")
    return ""


def _workbook_issue(ctx, slides, shapes):
    """A four-card summary can omit costs. Require both chart series and both totals to identify the data."""
    charts = [i for i, s in enumerate(slides) if s.get("layout") == "chart"]
    summaries = [i for i, s in enumerate(slides) if s.get("layout") == "kpis"]
    if len(charts) != 1 or len(summaries) != 1 or len(shapes) != len(slides):
        return ""
    chart, kpi = charts[0], summaries[0]
    if slides[chart].get("sources") != slides[kpi].get("sources"):
        return ""
    series = [b["points"] for b in shapes[chart] if b.get("plain_units") and b.get("points")]
    if len(series) != 1:
        return ""
    periods = _quarterly_pairs(series[0])
    if (not 2 <= len(periods) <= 4 or len({p[0] for p in periods}) != 1
            or any(len(pair) != 2 for pair in periods.values())):
        return ""
    roles = ("value", "label", "detail")
    cards = _visible(slides[kpi], shapes[kpi], roles=roles)["boxes"]
    if ([b["role"] for b in cards] != ["value", "label"] * 4
            or sum(b.get("role") in roles for b in slides[kpi].get("boxes") or []) != 8):
        return ""
    metrics, scopes = {}, set()
    margin_formula = False
    for value, label in zip(cards[::2], cards[1::2], strict=True):
        parts = re.fullmatch(r"([^()]+?)(?: *\(([^()]+)\))?", " ".join(label["text"].casefold().split()))
        if not parts:
            return ""
        name, formula = parts[1], (parts[2] or "").replace(" ", "").replace("−", "-")
        field, scope = _KPI_FIELDS.get(name, (None, None))
        if field in ("sales", "target"):
            if formula or scope not in ("total", "cumulative"):
                return ""
        elif field == "profit":
            if formula:
                if formula not in ("ventes-coûts", "sales-costs"):
                    return ""
            elif scope == "plain":
                return ""
        elif field == "margin":
            if formula and formula not in ("bénéfice/ventes", "profit/sales"):
                return ""
            margin_formula = bool(formula) or name in ("profit margin", "marge sur ventes")
        else:
            return ""
        if scope in ("total", "cumulative"):
            scopes.add(scope)
        amount = _kpi_amount(value["text"])
        if not amount or amount[2] != ("%" if field == "margin" else "") or field in metrics:
            return ""
        metrics[field] = amount
    if len(scopes) != 1:
        return ""
    from birds.harness.deck_workbook import matching_totals

    totals = matching_totals(ctx, periods)
    if not totals or any(metrics[f][0] != totals[f] for f in ("sales", "target")):
        return ""
    margin = 100 * totals["profit"] / totals["sales"]
    wrong_profit = abs(metrics["profit"][0] - totals["profit"]) > metrics["profit"][1]
    wrong_margin = margin_formula and abs(metrics["margin"][0] - margin) > metrics["margin"][1]
    if not (wrong_profit or wrong_margin):
        return ""
    ratio = f" and profit / sales gives {margin:.2f}%" if margin_formula else ""
    return (f"slide {kpi + 1}: the workbook matches the chart's sales and targets for every quarter. "
            f"Sales {totals['sales']} minus costs {totals['costs']} gives profit {totals['profit']}{ratio}. "
            "Correct only the inconsistent KPI values and any repeated figures in "
            "message= and notes=. Keep the workbook, chart and units unchanged.")


def check(data: bytes, manifest: dict, jpegs: list[bytes], request: str = "", *,
          previous: dict | None = None, attached: bool = False, suggestions: list[str] | None = None, ctx=None) -> list[str]:
    """Inspect the deck. Delivery passes a separate sink for optional design guidance.
    Standalone reviews still include those observations in the complete report.
    """
    out: list[str] = []
    slides = manifest.get("slides") or []
    try:
        shapes = _shapes(data)
    except Exception:  # noqa: BLE001 - validated before; a reader error is not the model's to fix
        shapes = [[] for _ in slides]
    for i, s in enumerate(slides):
        tag = f"slide {s.get('n', i + 1)} ({s.get('layout')})"
        boxes = shapes[i] if i < len(shapes) else []
        if issue := _covered_content(boxes):
            out.append(f"{tag}: {issue}")
        for b in boxes:
            if b["x"] < -0.02 or b["y"] < -0.02 or b["x"] + b["w"] > SLIDE_W + 0.02 or b["y"] + b["h"] > SLIDE_H + 0.02:
                out.append(f"{tag}: a shape goes past the edge of the slide — keep it inside d.area")
                break
        texts = [b for b in s.get("boxes") or [] if b.get("pt") and b.get("role") not in META_ROLES]
        for j, a in enumerate(texts):
            for b in texts[j + 1:]:
                if _overlap(a, b) > 0.05 and a.get("role") != "step-number" and b.get("role") != "step-number":
                    if s.get("layout") == "custom" and a.get("role") == b.get("role") == "text":
                        out.append(f"{tag}: label texts overlap. Change d.label geometry for "
                                   f"« {str(a.get('text') or '')[:40]} » and « {str(b.get('text') or '')[:40]} ». Narrow the boxes around "
                                   "the captions. Their rectangles must not intersect, even on a large shape.")
                    else:
                        out.append(f"{tag}: the {a.get('role')} and {b.get('role')} texts overlap — move one of them")
                    break
        small = [b for b in texts if float(b.get("pt") or 99) < FLOOR_PT]
        if small:
            out.append(f"{tag}: text at {small[0]['pt']} pt, under {FLOOR_PT} pt — shorten it")
        if i < len(jpegs) and boxes:
            try:
                ink = _ink_outside(jpegs[i], boxes)
            except Exception:  # noqa: BLE001 - an unreadable picture: no verdict
                ink = 0.0
            if ink > 0.004:
                out.append(f"{tag}: text or drawing spills outside its box — make the boxes larger or the text "
                           "shorter")  # fmt: skip
        if not any(b.get("role") not in ("background", "number", "source") for b in s.get("boxes") or []) \
                and not s.get("charts") and not s.get("tables"):  # fmt: skip
            out.append(f"{tag}: the slide is empty — give it content or remove it")
    if previous is None:
        visible = [_visible(slide, shapes[i] if i < len(shapes) else []) for i, slide in enumerate(slides)]
        out.extend(editorial_issues({**manifest, "slides": visible}, request))
    advice = suggestions if suggestions is not None else out
    # A translation can preserve the original's length and layout, even when reconstructed from a PDF.
    # Splitting one list across pages adds real slides, not new layout decisions.
    fresh = previous is None and not _translating_deck(request, attached)
    if fresh:
        for n, (slide, boxes) in enumerate(zip(visible, shapes, strict=False), 1):
            if slide.get("layout") == "chart" and (issue := _sales_issue(slide, boxes)):
                out.append(f"slide {n}: {issue}")
            if slide.get("layout") == "kpis" and (issue := _kpi_issue(slides[n - 1], boxes)):
                out.append(f"slide {n}: {issue}")
        if ctx is not None and (issue := _workbook_issue(ctx, slides, shapes)):
            out.append(issue)
    lays = [(n, s.get("layout")) for n, s in enumerate(slides, 1) if not s.get("continuation")]
    for (first, layout), (_, middle), (last, end) in zip(lays, lays[1:], lays[2:], strict=False):
        if fresh and layout == middle == end and layout != "custom":
            advice.append(f"slides {first}-{last}: three {layout} slides in a row — use another layout for one of "
                       "them (big_number, chart, compare, timeline, steps, two_columns, quote…)")  # fmt: skip
            break
    framing = ("cover", "sources", "closing", "section")
    pages = sum(s.get("layout") not in framing for s in slides)
    if fresh and pages < MIN_CONTENT and not asked_count(request) and not re.search(
            r"\b(?:courte?|br[eè]ve|express|flash|succincte?|brief|short|concise)\b", request, re.I):
        if pages:
            advice.append(f"deck: only {pages} content slide{'s' if pages != 1 else ''}. Check that each requested "
                          "point is covered. Keep it short when the evidence is complete.")
        else:
            out.append("deck: no substantive content. Include the requested material beyond the cover and dividers.")
    content = [x for _, x in lays if x not in framing]
    if fresh and len(content) >= 4 and not re.search(
            r"\b(?:puces|bullet(?:ed)?(?: points?)?|texte seul|text[ -]only)\b", request, re.I):
        if not any(x in VISUAL or x == "custom" for x in content):
            advice.append("deck: no visual slide — show at least one figure, chart, comparison, timeline or picture")
        if content.count("bullets") * 2 >= len(content):
            advice.append("deck: too many lists. Show the sequence, scale or contrast with editable visuals. "
                       "Keep the facts and the requested slide count.")
    if request:
        missing = missing_figures(request, manifest)
        if fresh and not attached and not manifest.get("sources") and (issue := _survey_rank(request, visible)):
            out.append(issue)
        if fresh and suggestions is not None:
            if detail := _depth_advice(request, manifest, shapes, visible):
                suggestions.insert(0, detail)
        if previous is not None:
            new_figures = missing_figures(request, previous)
            missing = [x for x in missing if x in new_figures]
        if missing:
            out.append("deck: figures of the request are missing — " + ", ".join(missing[:6])
                       + " — put each where it belongs (big_number, kpis or chart)")  # fmt: skip
    return list(dict.fromkeys(out))


_COUNTS = {word: n for words in ("une deux trois quatre cinq six sept huit neuf dix onze douze",
                                 "one two three four five six seven eight nine ten eleven twelve")
           for n, word in enumerate(words.split(), 1)}
_SIZE = re.compile(r"\b(?P<n>\d{1,2}|" + "|".join(_COUNTS) + r")[\s-]*(?:diapo(?:sitive)?|slide|transparent)s?\b", re.I)
_ADD = re.compile(r"\b(?:ajout(?:e[sz]?|er)|ins[èe]r(?:e[sz]?|er)|add|insert|append)\s+"
                  r"(?:(?:apr[èe]s|avant|after|before)\s+(?:la\s+)?(?:diapo(?:sitive)?\s+|slide\s+)?\d+\s*,?\s*)?"
                  r"(?P<n>\d{1,2}|a|" + "|".join(_COUNTS) + r")\s+(?:(?:seule|nouvelle|new|single)\s+)?"
                  r"(?:diapo(?:sitive)?|slide)s?\b", re.I)


def asked_count(request: str) -> bool:
    """Even a range, an upper bound or a page count overrides the default minimum."""
    return bool(_SIZE.search(request or "") or re.search(r"\b\d{1,2}\s*pages?\b", request or "", re.I))


def _quantity(m) -> int:
    n = m["n"].lower()
    return int(n) if n.isdigit() else _COUNTS.get(n, 1)


def _last_title(text, old):
    """Only treat the description as a title when it identifies a single slide in the original."""
    last = re.search(r"\b(?:garde[rz]?|laisse[rz]?|mets?|keep|put) (?:(?:le|la|the) )?[«“\"]?([^.!?,»”\"]{3,60})"
                     r"[»”\"]? (?:en derni(?:er|ère|ere)|[àa] la fin|last|at the end)\b", text)
    if not last:
        return ""
    keyword = last[1].strip()
    titles = [str(s.get("title") or "") for s in old]
    matches = [title for title in titles if keyword in title.lower()]
    return keyword if len(matches) == 1 else ""


_AMOUNT = r"[+−-]?\d+(?: \d{3})*(?:[.,]\d+)?"
_UNIT = r"(?:[%€$£]|[kmg]?€|(?:[kmgt]?wh?|eur|gbp|usd|km|kg)\b)"
_SLIDE = re.compile(r"\b(?:diapo(?:sitive)?|slide) (\d{1,2})\b")
_REPLACE_FIGURE = re.compile(
    rf"\b(?:(?:remplace[rz]?|replace) (?P<before>{_AMOUNT}) ?(?P<unit>{_UNIT})? (?:par|with)|"
    r"change[rz]? (?:uniquement |only )?(?:le nombre de |the number of )[^\d,.!?]{1,48}? (?:à|to)) "
    rf"(?P<after>{_AMOUNT}) ?(?P<new_unit>{_UNIT})?(?!\w|[.,]\d)"
)


def _chart_points(slide):
    """Keep the series and category together. A sorted chart may move a bar between revisions."""
    charts = [sh.chart for sh in slide.shapes if sh.has_chart]
    if len(charts) != 1 or len(charts[0].plots) != 1:
        return []
    plot = charts[0].plots[0]
    if charts[0]._chartSpace.xpath(".//c:scatterChart|.//c:bubbleChart"):
        # A point has no category. Anchor each editable coordinate to the other one,
        # so a matching value on a different observation cannot satisfy a repair.
        points = []
        for series in plot.series:
            xs = [float(v.text) for v in series._element.xpath("./c:xVal/c:numRef/c:numCache/c:pt/c:v")]
            sizes = [float(v.text) for v in series._element.xpath("./c:bubbleSize/c:numRef/c:numCache/c:pt/c:v")]
            for i, (x, y) in enumerate(zip(xs, series.values, strict=True)):
                points.extend([((series.name, "x", y), x), ((series.name, "y", x), y)])
                if sizes:
                    points.append(((series.name, "size", x, y), sizes[i]))
        return points
    labels = [c.label for c in plot.categories]
    return [((series.name, label), value) for series in plot.series
            for label, value in zip(labels, series.values, strict=True)]


def _chart_edit(decks, n, was, wanted):
    try:
        before, after = (_chart_points(slides[n - 1]) for slides in decks())
    except Exception:  # noqa: BLE001 - malformed or unreadable native chart, no claim of success
        return f"slide {n}: could not read the editable chart. Check its categories and series"
    targets = [key for key, value in before if value == float(was)]
    if len(targets) != 1 or sum(key == targets[0] for key, _ in before) != 1:
        return ""  # repeated names or values cannot identify the original point
    matches = [value for key, value in after if key == targets[0]]
    if len(matches) == 1 and matches[0] != float(wanted):
        return (f"slide {n}: change the original chart point from {was} to {wanted} in its own series "
                "and category. A matching value elsewhere does not count")
    # A renamed category or series is not proof of data loss.
    if not matches and {key for key, _ in after} < {key for key, _ in before}:
        return f"slide {n}: the original chart point disappeared. Replace {was} with {wanted} without dropping it"
    return ""


def _metric_edit(text, old, slides, *, keep_notes=False, decks=None):
    """Verify a simple substitution on its own slide. A note or another page is not the visible edit."""
    edits, targets = list(_REPLACE_FIGURE.finditer(text)), list(_SLIDE.finditer(text))
    if len(edits) != 1 or len(targets) != 1 or re.search(
            r"\b(?:pas|not|never|garde aussi|keep both|compare|before and after|avant et après)\b", text):
        return ""
    m, target = edits[0], targets[0]
    gap = text[target.end():m.start()] if target.end() <= m.start() else text[m.end():target.start()]
    if gap.strip(" ,:") not in ("", "en", "sur la", "on", "in") or m["unit"] != m["new_unit"]:
        return ""
    n = int(target[1])
    if not 1 <= n <= min(len(old), len(slides)):
        return ""
    if any(s.get("layout") == "custom" for s in (old[n - 1], slides[n - 1])):
        return ""  # custom shapes are not tracked in the manifest
    from birds.harness.office import _FIG, _core

    def amount(value):
        return ("-" if value.startswith(("-", "−")) else "") + _core(value)

    def values(strings):
        found = []
        for value in strings:
            s = " ".join(value.lower().split())
            for x in _FIG.finditer(s):
                if m["unit"] and not re.match(re.escape(m["unit"]) + r"(?!\w)", s[x.end():].lstrip()):
                    continue
                found.append(amount(x[0]))
        return found

    def visible(slide):
        strings = [str(b.get("text") or "") for b in slide.get("boxes") or []
                   if b.get("role") not in META_ROLES and b.get("role") != "step-number"]
        return set(values(strings + (slide.get("data") or [])))

    prior, revised = old[n - 1], slides[n - 1]
    before = visible(prior)
    if not before or (not m["before"] and len(before) != 1):
        return ""
    was = amount(m["before"]) if m["before"] else next(iter(before))
    wanted = amount(m["after"])
    count = values(prior.get("data") or []).count(was)
    if was not in before or count > 1 or (len(before) > 1 and not count):
        return ""  # repeated values in a chart or table need more context to identify the right cell
    after = visible(revised)
    if wanted not in after or (wanted != was and was in after):
        return f"slide {n} must show {m['after']} instead of {was}. Update the visible figure there"
    if count and prior.get("layout") == revised.get("layout") and wanted not in values(revised.get("data") or []):
        return f"slide {n} needs {m['after']} in the editable data, not just its message"
    if count and decks and prior.get("layout") == revised.get("layout") == "chart":
        if issue := _chart_edit(decks, n, was, wanted):
            return issue
    if m["unit"] and wanted != was and not keep_notes:
        # A source title can legitimately keep the original value.
        original, current = [str(s.get("notes") or "").split("\nSources : ")[0] for s in (prior, revised)]
        if was in values([original]) and was in values([current]):
            return f"slide {n} still has {m['before']} in its notes. Update the speaker notes too"
    return ""


_SCOPE = r"\b(?:(?:en|sur la|on|in) )?" + _SLIDE.pattern
_QUOTED = re.compile(r'[«“"][^«“"»”]*[»”"]')
_EDIT_PART = re.compile(
    _QUOTED.pattern + "|"  # skip separators and even other instructions inside quoted copy
    rf"(?P<sep>[.!?;] +|, +(?={_SCOPE})|,? (?:et|puis|and|then) +(?={_SCOPE}|"
    r"(?:remplace[rz]?|replace|change[rz]?|ajoute[rz]?|add|insert)\b))")
_EDIT_TEXT = re.compile(r'(?:(?:ajoute[rz]?|add|insert) (?:(?:le texte|la phrase|the text|the sentence) )?|'
                        r'(?:remplace[rz]?|replace) [«“"]([^»”"]+)[»”"] (?:par|with) )[«“"]([^»”"]+)[»”"]')


def _literal_edit(part, old, slides):
    """Only direct requests for quoted text on one numbered slide. Never echo that text as instructions."""
    scope = re.match(_SCOPE, part) or re.search(_SCOPE + "$", part)
    if not scope:
        return ""
    command = (part[:scope.start()] + part[scope.end():]).strip(" ,:")
    match = _EDIT_TEXT.fullmatch(command)
    n = int(scope[1])
    if not match or not 1 <= n <= len(slides) or len(slides) != len(old):
        return ""
    slide = slides[n - 1]
    boxes = slide.get("boxes") or []
    if slide.get("layout") == "custom" or any(len(str(b.get("text") or "")) >= 200 for b in boxes):
        return ""  # custom shapes and truncated manifest excerpts are not proof of absence

    def normal(s):
        return " ".join(str(s).casefold().replace("’", "'").split())

    def body(s):
        labels = [b.get("text") or "" for b in s.get("boxes") or [] if b.get("role") != "number"]
        return normal(" ".join([s.get("title") or "", *labels, *(s.get("data") or [])]))

    wanted = normal(match[2])
    if wanted in body(slide) or (match[1] and normal(match[1]) not in body(old[n - 1])):
        return ""
    reason = "appears only in the notes" if wanted in normal(slide.get("notes") or "") else "is missing"
    return f"slide {n}: the requested quoted text {reason}. Add it visibly to that slide"


def _revision_problems(text, old, slides, native=None):
    """Check independent requests against their own slide. Do not infer new numbers across insertions."""
    from functools import cache

    @cache
    def decks():
        from pptx import Presentation

        return tuple(Presentation(io.BytesIO(data)).slides for data in native)

    cuts = [(m.start(), m.end()) for m in _EDIT_PART.finditer(text) if m["sep"]] if len(old) == len(slides) else []
    keep = re.search(r"\b(?:garde|keep|conserve|retain)\b[^.!?]*\bnotes?\b", _QUOTED.sub("…", text))
    start = 0
    shared = ""
    for stop, following in [*cuts, (len(text), len(text))]:
        part = text[start:stop].strip(" ,;.!?")
        if shared and _EDIT_TEXT.fullmatch(part):
            part = shared + ", " + part
        scope = re.match(_SCOPE, part)
        shared = scope[0] if scope and text[stop:following].strip(" ,") in ("et", "and", "then", "puis") else ""
        start = following
        instruction = _QUOTED.sub("…", part)
        if re.search(r"\b(?:dans les notes|in (?:the )?(?:speaker )?notes|notes only)\b", instruction):
            shared = ""
            continue
        issue = _metric_edit(instruction, old, slides, keep_notes=bool(keep), decks=decks if native else None)
        if problem := issue or _literal_edit(part, old, slides):
            yield problem


_CONCLUSION = re.compile(
    r"(?:^|[.!?;]\s+)(?:conclu(?:s|ez)|termin(?:e|ez)|finish|end|conclude) "
    r"(?:avec|par|with) (?:une? |a )?(?:recommandation|recommendation|action|plan) "
    r"(?:pour |for |du )?(?:le )?([tq])\s?([1-4])\b", re.I)


def _quarter_at_end(text, slides):
    """A count correction must not silently remove an explicitly requested closing period."""
    hit = _CONCLUSION.search(text)
    if not hit or not slides:
        return ""
    n = int(hit[2])
    ordinal = ("premier|first|1er|1st", "deuxième|second|2e|2nd", "troisième|third|3e|3rd",
               "quatrième|fourth|4e|4th")[n-1]
    pattern = rf"\b(?:[qt]\s?{n}|(?:{ordinal})\s+(?:trimestre|quarter)|(?:trimestre|quarter)\s+{n})\b"
    last = next((s for s in reversed(slides) if s.get("layout") != "sources"), {})
    labels = [str(last.get("title") or "")] + [str(b.get("text") or "") for b in last.get("boxes", [])
                                              if b.get("role") not in ("chart", "table", "number", "source")]
    if any(re.search(pattern, label, re.I) for label in labels):
        return ""
    return hit[1].upper() + hit[2]


def _exact_count(text: str, revision: bool = False) -> int | None:
    """Same slide budget for the first draft and the post-render structure check."""
    matches = list(_SIZE.finditer(text))
    # A declared deck total followed by an outline ("then one slide on …")
    # is still a total. Leave separate deliverables and additive requests ambiguous.
    if (not revision and len(matches) > 1 and _quantity(matches[0]) > 1
            and re.search(r"\b(?:pr[ée]sentation|diaporama|deck|pptx)(?: (?:pptx|modifiable|editable)){0,2} "
                          r"(?:de |en |of |with )?$", text[:matches[0].start()])
            and all(m["n"] in ("une", "one") and re.search(r"\b(?:puis|dont|then|including) $", text[:m.start()])
                    and re.match(r" (?:sur|pour|about|on|for)\b", text[m.end():]) for m in matches[1:])):
        matches = matches[:1]
    if len(matches) != 1 or _ADD.search(text):
        return None
    m = matches[0]
    left, right = text[:m.start()], text[m.end():]
    flexible = (re.search(r"(?:\d|\b(?:" + "|".join(_COUNTS) + r"))\s*(?:à|to|and|et|[-–])\s*$", left)
                or re.search(r"(?:environ|maximum|minimum|au moins|au plus|about|around|up to|at least|at most)\s*$", left)
                or re.match(r"\s*(?:max\b|min\b|maximum|minimum|environ|de contenu|hors |of content|excluding)", right))
    total = re.search(r"\b(?:au total|in total|total of|exactement|exactly)\b", text)
    if flexible or (revision and not total) or (m["n"] == "une" and not total and left.strip()):
        return None
    return _quantity(m)


_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_QUARTER_LABEL = re.compile(r"\b[qt]\s?([1-4])\b", re.I)
_REPORTING_YEAR = re.compile(
    r"(?:^|\bfy\s*|\b(?:[qt]\s?[1-4]|exercice|ann[ée]e|year|ventes?|sales|objectifs?|targets?|"
    r"r[ée]sultats?|results?|bilan|trajectoire|trimestre|quarter|en|pour|in|for)\s+)"
    r"((?:19|20)\d{2})(?=$|\s*[:·—–]|\s+(?:sur|du|de|au|et|and|on|to|for)\b|[.,](?!\d))", re.I)


def _undated_series(text: str) -> bool:
    """Only quarterly business figures supplied directly in a brief. No forecast or illustrative data."""
    if _YEAR.search(text) or not re.search(
        r"\b(?:ventes?|sales|revenues?|ca|chiffre d.affaires|objectifs?|targets?|budgets?|profits?)\b", text, re.I
    ) or re.search(r"\b(?:ficti\w+|exemples?|examples?|hypoth\w+|invent\w*|imagina\w+|sc[ée]narios?|"
                  r"forecast\w*|projection\w*|pr[ée]vision\w*|simul\w*|tradui\w*|translat\w*)\b", text, re.I):
        return False
    return (len(set(_QUARTER_LABEL.findall(text))) >= 2
            and len(re.findall(r"(?<!\w)\d+(?:[.,]\d+)?", _QUARTER_LABEL.sub(" ", text))) >= 2)


def reporting_year_issue(ctx, manifest: dict) -> str:
    """Find ungrounded calendar labels, not raw numeric cells, source dates or notes."""
    request = str(getattr(ctx, "request", "") or "")
    if not _undated_series(request) or _translating_deck(request, bool(getattr(ctx, "attached", False))):
        return ""
    if _YEAR.search(str(getattr(ctx, "said", ""))) or any(
        _YEAR.search(text) for _, text in getattr(ctx, "fetched", ()) or ()
    ):
        return ""
    years = {}
    for i, slide in enumerate(manifest.get("slides") or [], 1):
        if slide.get("layout") == "sources":
            continue
        labels = [slide.get("title")]
        labels.extend(b.get("text") for b in slide.get("boxes") or []
                      if b.get("role") in {"kicker", "subtitle", "item", "label", "message", "takeaway", "call",
                                           "column-title"})
        for label in labels:
            for year in _REPORTING_YEAR.findall(str(label or "").strip()):
                years.setdefault(year, set()).add(i)
    if not years:
        return ""
    places = [f"{year} (slide{'s' if len(pages) > 1 else ''} {', '.join(map(str, sorted(pages)))})"
              for year, pages in years.items()]
    return ("Undated quarterly data: no evidence for " + ", ".join(places[:5]) +
            ". Remove only unsupported calendar labels. Keep quarter names, values and units. "
            "Refer to the next period without guessing its year.")


def draft_hint(request: str) -> str:
    hint = _composition_hint(request)
    if _undated_series(request):
        hint += ("\n(These quarterly figures are undated. Keep quarter names as supplied. "
                 "Unless the sources give a year, omit it even on the cover and call the next period "
                 "'the following year' in the requested language.)")
    return hint


def _composition_hint(request: str) -> str:
    """Budget the slides before the first tool call. Never carry excerpts of the input into this hint."""
    text = " ".join(request.lower().split())
    if (re.match(r"(?:merci de |please )?(?:r[ée]utilise[rz]?|reprends?|reuse)\b", text)
            and re.search(r"\b(?:couverture|cover)\b", text)
            and re.search(r"\b(?:illustration|image|photo|picture|artwork|poster|affiche)\b", text)):
        count = _exact_count(text)
        budget = f" Exactly {count} slides including this cover." if count else ""
        placement = ', layout="right"' if re.search(r"\b(?:[àa] droite|on the right|right[- ]hand)\b", text) else ''
        return (f'\n(Reuse the requested picture on slide 1 in make_deck. Use d.cover(image="generated"{placement}) '
                'for the previous Bird illustration, or use its exact conversation filename as image=. '
                'The whole picture fits without cropping. '
                'Set the title in Deck. No d.custom, d.photo or d.label on the cover. Do not generate or search '
                f'for a substitute.{budget} Keep sources in notes with d.save(sources_slide=False).)')
    if (re.search(r"\b(?:fais|prépare[rz]?|crée[rz]?|génère[rz]?|make|prepare|create|build)[ -]"
                  r"(?:(?:moi|me) )?(?:(?:une?|an?) )?(?:présentation|presentation|diaporama|powerpoint|deck)\b", text)
            and not asked_count(text)
            and not re.search(r"\b(?:courte?|br[eè]ve|express|flash|succincte?|brief|short|concise|"
                              r"modifie|refais|edit|revise|reprends|change)\b", text)
            and re.search(r"\b(?:choi[xs]|choisir|compar\w*|versus|vs|choice|choose|decid\w*|between)\b", text)):
        return ("\n(Decision deck: choose the length and layout that best explain the trade-offs. "
                "Consider a side-by-side comparison, an example and a decision rule. "
                "For d.compare use one shared criterion per row. Write headers in the requested language. Keep proper names intact. "
                "Use each fact once, then explain its consequence instead of copying earlier bullets. "
                "Give a concrete recommendation for each situation. No repeated takeaway or invented figures. "
                "Choose a subject-specific visual, not a generic ornament.)")
    if not _SIZE.search(text) or not re.search(
        r"\b(?:crée[rz]?|fais|prépare[rz]?|génère[sz]?|produis|transforme[rz]?|convertis|"
        r"create|make|prepare|build|draft|generate|turn|convert)\b", text,
    ):
        return ""
    n = _exact_count(text)
    if not n or n < 2:
        return ""
    conclusion = _CONCLUSION.search(text)
    period = f" for {conclusion[1].upper()}{conclusion[2]}" if conclusion else ""
    closing = ""
    if conclusion or re.search(r"\b(?:conclus|concluez|termine[rz]?|finish|end|conclude) (?:avec|par|with)\b", text):
        closing = (f" Put the requested conclusion{period} on slide {n}. When space is tight, use message= "
                   "on the last data slide for a concrete action instead of adding d.closing().")
    comparison = ""
    if (re.search(r"\b(?:écarts?|gaps?|variances?|deltas?)\b", text)
            and re.search(r"\b(?:objectifs?|targets?|budgets?|prévisions?|forecasts?)\b", text)
            and re.search(r"\b(?:tot(?:al|als|aux)|cumul\w*|overall|aggregate)\b", text)):
        comparison = (" For additive measures, show total actual, total target and signed difference together "
                      "in a single summary or total row, with units. Label the chart by the series plotted. "
                      "Keep periods as supplied. Never add a year to undated data, even on the cover. "
                      "Do not repeat the headline in the message. Give a decision-maker a next step tied to "
                      "an observed gap: what to check, when and how the finding changes a decision. No invented "
                      "causes or targets. Avoid vague advice like 'confirm the target' or 'maintain momentum'.")
    return (f"\n(For a new make_deck presentation: exactly {n} slides. With a cover, only {n-1} more slides "
            f"fit, including any continuation of d.bullets.{closing}{comparison} Keep sources in notes with d.save(sources_slide=False).)")


def unsupported_cover_year(ctx, manifest: dict) -> str:
    """A new report from an undated quarterly sheet must not acquire a fictional reporting year."""
    request = str(getattr(ctx, "request", "") or "")
    if not re.search(r"\.xlsx?\b|\b(?:excel|classeur|workbook|spreadsheet)\b", request, re.I):
        return ""
    data = getattr(ctx, "fetched", ()) or ()
    if not any(k == "file" and re.search(r"\b(?:[qt]\s?[1-4]|trimestre|quarter)\b", text, re.I)
               for k, text in data):
        return ""
    slides = manifest.get("slides") or []
    if not slides or slides[0].get("layout") != "cover":
        return ""
    cover = slides[0]
    labels = [str(cover.get("title", "")), str(manifest.get("subtitle", ""))]
    labels += [str(b.get("text", "")) for b in cover.get("boxes", ()) if b.get("role") in ("kicker", "subtitle")]
    years = re.findall(r"(?<![\w$€£])(?:19|20)\d{2}\b(?!\s*(?:[km]?[€£$%]|usd\b|eur\b))", " ".join(labels), re.I)
    if years:
        evidence = [request, str(getattr(ctx, "said", "")), *(text for _, text in data)]
        for year in years:
            if not any(year in text for text in evidence):
                return (f"The cover adds {year}, a year absent from the request and data read. "
                        "Remove the unsupported year or check the source. Keep the original period labels")
    return ""


def structure_problems(request: str, manifest: dict, previous: dict | None = None, *,
                       native: tuple[bytes, bytes] | None = None) -> list[str]:
    """Only enforce unambiguous lengths. An insertion is relative to the original, including its cover."""
    slides = manifest.get("slides") or []
    old = (previous or {}).get("slides") or []
    text = " ".join(request.lower().split())
    problems = []
    target = None
    last = _last_title(text, old) if old else ""
    adds = list(_ADD.finditer(text))
    if old and len(adds) == 1 and not re.search(r"\b(?:supprim\w*|retir\w*|enl[èe]v\w*|delete|remove|merge|fusionn\w*)\b", text):
        target = len(old) + _quantity(adds[0])
        # Older decks may already contain an unwanted closing after the slide the person wants last.
        if (last and old[-1].get("layout") == "closing" and last not in old[-1].get("title", "").lower()
                and not any(s.get("layout") == "closing" for s in slides)):
            target -= 1
        after = re.search(r"\b(?:apr[èe]s|after) (?:la )?(?:(?:diapo(?:sitive)?|slide) )?(\d+)\b", text)
        if after and 0 < (i := int(after[1])) < len(old) and i < len(slides):
            title = old[i].get("title")
            if title and slides[i].get("title") == title:
                problems.append(f"insert the requested slide immediately after slide {i}, before « {title[:80]} »")
    elif not adds:
        target = _exact_count(text, revision=bool(old))
    if target and len(slides) != target:
        hint = (" Keep credits and references in notes with d.save(sources_slide=False)."
                if any(s.get("layout") == "sources" for s in slides) else "")
        if (len(slides) == target + 1 and target > 1 and slides[-1].get("layout") == "closing"
                and slides[-2].get("layout") in ("chart", "table", "compare", "kpis")):
            # Changing save(sources_slide=False) cannot remove an authored slide.
            period = _quarter_at_end(text, slides[:-1])
            keep = f" for {period} (name {period} explicitly)" if period else ""
            hint = (f" Replace message= on d.{slides[-2]['layout']}() (slide {target}) with the proposed "
                    f"action{keep}, then delete the d.closing() call (slide {target + 1}). "
                    "Keep the data. Changing d.save() alone cannot fix this.")
        problems.append(f"expected exactly {target} slides including the cover and any sources, got {len(slides)}. "
                        + (hint.strip() if hint else "Do not pad the deck or add an unrequested d.closing()."))
    elif not old and (period := _quarter_at_end(text, slides)):
        problems.append(f"Keep the recommendation for {period} visible on the final content slide. Name {period} "
                        "and state a concrete action in its message or title. Do not add a slide")
    if last and slides and last not in str(slides[-1].get("title") or "").lower():
        hint = ("Use d.save(sources_slide=False) to keep credits and references in notes"
                if slides[-1].get("layout") == "sources" else "Remove a redundant trailing d.closing()")
        problems.append(f"the last slide must be « {last} ». {hint}")
    if old:
        problems.extend(_revision_problems(text, old, slides, native))
    return problems


# Only a slide-format instruction, never a score, a measurement or another
# occurrence of the very same number in the brief, can excuse a missing figure.
_ASPECT = r"(?:16\s*[:∶/]\s*(?:9|10)|4\s*[:∶/]\s*3)(?![\d/])"
_SLIDE_FORMAT = re.compile(
    rf"\b(?:format|aspect ratio(?: of)?|widescreen|slides?|diapositives?|pr[ée]sentation|pptx)\s*[:=]?\s*{_ASPECT}"
    rf"|\b{_ASPECT}\s+(?:format|aspect ratio|widescreen|slides?|diapositives?|presentation|pptx)\b", re.I
)


def missing_figures(request: str, manifest: dict) -> list[str]:
    """Figures of the person's request that are nowhere in the deck's text, notes included (office.missing_figures)."""
    from birds.harness.office import missing_figures as _missing

    slides = [{"title": s.get("title") or "", "bullets": [str(b.get("text") or "") for b in s.get("boxes") or []]
               + (s.get("data") or []),
               "notes": s.get("notes") or ""} for s in manifest.get("slides") or []]  # fmt: skip
    try:
        return _missing(_SLIDE_FORMAT.sub(" ", request), slides, str(manifest.get("title") or ""))
    except Exception:  # noqa: BLE001 - a reader error never blocks a deck
        return []


# ---------------------------------------------------------------- the chat preview: the rendered slides themselves


def preview(manifest: dict, jpegs: list[bytes], max_slides: int = 30) -> dict:
    """The deck preview the chat draws (previews.js deckPreview, ``v`` 2): each slide is its rendered picture, with
    its title and its text as the picture's alternative text."""
    import base64
    import hashlib

    slides, media = [], {}
    man = manifest.get("slides") or []
    for i, jpg in enumerate(jpegs[:max_slides]):
        s = man[i] if i < len(man) else {}
        # keyed by content: the page caches each picture by its key (previews.js mediaUrl), so version 2 of a deck
        # must never reuse version 1's « s1 »
        key = "d" + hashlib.sha1(jpg).hexdigest()[:12]
        media[key] = base64.b64encode(jpg).decode("ascii")
        alt = " — ".join(x for x in [str(s.get("title") or "")] + [str(b.get("text") or "") for b in
                         s.get("boxes") or [] if b.get("role") not in ("title", "number", "background")
                         and b.get("text")][:6] if x)[:400]  # fmt: skip
        slides.append({"n": i + 1, "title": str(s.get("title") or "")[:160], "kind": str(s.get("layout") or ""),
                       "shapes": [{"img": key, "x": 0, "y": 0, "w": 1280, "h": 720, "alt": alt}]})  # fmt: skip
    return {"kind": "slides", "v": 2, "title": str(manifest.get("title") or "")[:160],
            "subtitle": str(manifest.get("subtitle") or "")[:160], "total": len(jpegs),
            "notes": sum(bool(s.get("notes")) for s in man), "slides": slides, "media": media, "rendered": True}


def layouts_line(manifest: dict) -> str:
    """« 9 slides, 8 layouts: cover, big_number, … » for the model and the measures."""
    lays = [str(s.get("layout")) for s in manifest.get("slides") or []]
    return f"{len(lays)} slides, {len(set(lays))} layouts: " + ", ".join(lays)


def dumps(manifest: dict) -> str:
    return json.dumps(manifest, ensure_ascii=False)
