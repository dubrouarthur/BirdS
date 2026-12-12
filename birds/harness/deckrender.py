"""A deck written in code, rendered and checked by the harness (docs/CANVAS.md § 26).

After the model's script (birds/harness/deckcode.py) has made ``out.pptx`` on the Bird Runner, HARNESS code — never
the model's — renders it there: LibreOffice with the hardened profile of ``filejobs.office_to_pdf`` (no macro, no
link followed, HOME inside the working folder), then ``pdftoppm`` makes one JPEG per slide. The pictures come back to
Bird, which reads them as data (Pillow) next to the file reopened with python-pptx and the library's manifest
(``deck.json``), and lists the defects a person would see, with no model:

- text or drawing outside its box (ink of the rendered slide where no shape is), a shape off the slide;
- two text boxes over each other; type under the floor;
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
import re
import zipfile

MIN_CONTENT = 5  # content slides of a deck the person gave no length for
FLOOR_PT = 14  # body text; sources, credits and slide numbers (meta roles) may be smaller
META_ROLES = {"source", "number", "credit", "kicker", "source-list"}
VISUAL = {"chart", "image_text", "compare", "table", "timeline", "steps", "big_number", "kpis", "quote"}
PREVIEW_W = 960
SLIDE_W, SLIDE_H = 13.333, 7.5
RENDER_SECONDS = 90.0

# the second half of the render, after office_to_pdf: one JPEG per slide, zipped (one transfer back)
_RASTER = """
import glob, os, subprocess, sys, zipfile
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
            boxes.append({"x": sh.left / emu, "y": sh.top / emu, "w": sh.width / emu, "h": sh.height / emu,
                          "text": bool(getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip())})
        out.append(boxes)
    return out


def _ink_outside(jpeg: bytes, boxes: list[dict]) -> float:
    """Share of the slide's pixels that differ from its background (its most frequent colour) and lie outside every
    shape box (+ 0.06 in); a shape that covers the whole slide (the background) does not count as a box."""
    from PIL import Image, ImageChops

    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    w, h = im.size
    small = im.resize((w // 4, h // 4))
    sw, sh = small.size
    bg = max(small.getcolors(sw * sh) or [(1, (255, 255, 255))])[1]
    boxes = [b for b in boxes if b["w"] * b["h"] < 0.9 * SLIDE_W * SLIDE_H]
    diff = ImageChops.difference(small, Image.new("RGB", small.size, bg)).convert("L").point(lambda v: 255 if v > 48
                                                                                             else 0)  # fmt: skip
    mask = Image.new("L", small.size, 255)
    from PIL import ImageDraw

    d = ImageDraw.Draw(mask)
    pad = 0.06
    for b in boxes:
        d.rectangle([(b["x"] - pad) / SLIDE_W * sw, (b["y"] - pad) / SLIDE_H * sh,
                     (b["x"] + b["w"] + pad) / SLIDE_W * sw, (b["y"] + b["h"] + pad) / SLIDE_H * sh], fill=0)  # fmt: skip
    out = ImageChops.multiply(diff, mask)
    return sum(out.histogram()[255:]) / float(sw * sh)


def _overlap(a: dict, b: dict) -> float:
    x = max(0.0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    y = max(0.0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    return x * y


def check(data: bytes, manifest: dict, jpegs: list[bytes], request: str = "", *, previous: dict | None = None) -> list[str]:
    """The defects of the rendered deck, each « slide N (layout): what — expected fix ». [] = nothing seen."""
    out: list[str] = []
    slides = manifest.get("slides") or []
    try:
        shapes = _shapes(data)
    except Exception:  # noqa: BLE001 - validated before; a reader error is not the model's to fix
        shapes = [[] for _ in slides]
    for i, s in enumerate(slides):
        tag = f"slide {s.get('n', i + 1)} ({s.get('layout')})"
        boxes = shapes[i] if i < len(shapes) else []
        for b in boxes:
            if b["x"] < -0.02 or b["y"] < -0.02 or b["x"] + b["w"] > SLIDE_W + 0.02 or b["y"] + b["h"] > SLIDE_H + 0.02:
                out.append(f"{tag}: a shape goes past the edge of the slide — keep it inside d.area")
                break
        texts = [b for b in s.get("boxes") or [] if b.get("pt") and b.get("role") not in META_ROLES]
        for j, a in enumerate(texts):
            for b in texts[j + 1:]:
                if _overlap(a, b) > 0.05 and a.get("role") != "step-number" and b.get("role") != "step-number":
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
    lays = [s.get("layout") for s in slides]
    # A revision keeps its own length and layout choices. Never ask the model to pad a short deck,
    # redesign existing slides, or restore a figure the person just asked to replace.
    for i in range(len(lays) - 2):
        if previous is not None:
            break
        if lays[i] == lays[i + 1] == lays[i + 2] and lays[i] not in ("custom",):
            out.append(f"slides {i + 1}-{i + 3}: three {lays[i]} slides in a row — use another layout for one of "
                       "them (big_number, chart, compare, timeline, steps, two_columns, quote…)")  # fmt: skip
            break
    content = [x for x in lays if x not in ("cover", "sources", "closing", "section")]
    if previous is None and len(content) < MIN_CONTENT and not asked_count(request):
        out.append(f"deck: only {len(content)} content slides — a presentation has 5 to 10 between the cover and "
                   "the closing (unless the person asked for fewer): add the slides the topic needs, each with "
                   "its own layout")  # fmt: skip
    if previous is None and len(content) >= 4 and not any(x in VISUAL for x in content):
        out.append("deck: no visual slide — show at least one figure, chart, comparison, timeline or picture")
    if request:
        missing = missing_figures(request, manifest)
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


def _metric_edit(text, old, slides):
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
    if m["unit"] and wanted != was and not re.search(r"\b(?:garde|keep|conserve|retain)\b[^.!?]*\bnotes?\b", text):
        # A source title can legitimately keep the original value.
        original, current = [str(s.get("notes") or "").split("\nSources : ")[0] for s in (prior, revised)]
        if was in values([original]) and was in values([current]):
            return f"slide {n} still has {m['before']} in its notes. Update the speaker notes too"
    return ""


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


def structure_problems(request: str, manifest: dict, previous: dict | None = None) -> list[str]:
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
    elif not adds and len(matches := list(_SIZE.finditer(text))) == 1:
        m = matches[0]
        left, right = text[:m.start()], text[m.end():]
        flexible = (re.search(r"(?:\d|\b(?:" + "|".join(_COUNTS) + r"))\s*(?:à|to|and|et|[-–])\s*$", left)
                    or re.search(r"(?:environ|maximum|minimum|au moins|au plus|about|around|up to|at least|at most)\s*$", left)
                    or re.match(r"\s*(?:max\b|min\b|maximum|minimum|environ|de contenu|hors |of content|excluding)", right))
        total = re.search(r"\b(?:au total|in total|total of|exactement|exactly)\b", text)
        if not flexible and (not old or total) and not (m["n"] == "une" and not total and left.strip()):
            target = _quantity(m)
    if target and len(slides) != target:
        hint = (" Keep credits and references in notes with d.save(sources_slide=False)."
                if any(s.get("layout") == "sources" for s in slides) else "")
        if (len(slides) == target + 1 and target > 1 and slides[-1].get("layout") == "closing"
                and slides[-2].get("layout") in ("chart", "table", "compare", "kpis")):
            # Changing save(sources_slide=False) cannot remove an authored slide.
            period = _quarter_at_end(text, slides[:-1])
            keep = f" for {period} (name {period} explicitly)" if period else ""
            hint = (f" Move the key recommendation{keep} into message= on d.{slides[-2]['layout']}() "
                    f"(slide {target}) and delete the d.closing() call (slide {target + 1}). "
                    "Keep the data. Changing d.save() alone cannot fix this.")
        problems.append(f"expected exactly {target} slides including the cover and any sources, got {len(slides)}. "
                        + (hint.strip() if hint else "Do not pad the deck or add an unrequested d.closing()."))
    elif not old and (period := _quarter_at_end(text, slides)):
        problems.append(f"Keep the recommendation for {period} visible on the final content slide. Name {period} "
                        "and state the proposed action in its message or title. Do not add a slide")
    if last and slides and last not in str(slides[-1].get("title") or "").lower():
        hint = ("Use d.save(sources_slide=False) to keep credits and references in notes"
                if slides[-1].get("layout") == "sources" else "Remove a redundant trailing d.closing()")
        problems.append(f"the last slide must be « {last} ». {hint}")
    if old and (problem := _metric_edit(text, old, slides)):
        problems.append(problem)
    return problems


def missing_figures(request: str, manifest: dict) -> list[str]:
    """Figures of the person's request that are nowhere in the deck's text, notes included (office.missing_figures)."""
    from birds.harness.office import missing_figures as _missing

    slides = [{"title": s.get("title") or "", "bullets": [str(b.get("text") or "") for b in s.get("boxes") or []]
               + (s.get("data") or []),
               "notes": s.get("notes") or ""} for s in manifest.get("slides") or []]  # fmt: skip
    try:
        return _missing(request, slides, str(manifest.get("title") or ""))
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
