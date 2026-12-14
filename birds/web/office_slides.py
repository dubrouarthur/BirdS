"""Check the same explicit slide edits during tool use and at delivery."""

import io
import re


def requests_for(prompt):
    """Explicit visual edits only, scoped to each editor note. A subject or a quoted word isn't a style."""
    from birds.canvas import brand

    text = re.sub(r"^(?:Modifie|Edit) « [^\n]+ »\.\s*", "", prompt).casefold()
    text = re.sub(r'''«[^»\n]*»|“[^”\n]*”|"[^"\n]*"|(?<!\w)'[^'\n]*'(?!\w)''', "…", text)
    text = re.sub(r"\b(?:sans|ne|don't|don’t|do not|without|keep|preserve|conserve|garde)\b"
                  r"[^,\n.;]*?(?=[,\n.;]|\b(?:mais|puis|but|then)\b|$)", "", text)
    unit = r"(?:slides?|diapo(?:sitive)?s?)"
    if re.search(r"\b(?:ajoute[rz]?|cr[ée]e[rz]?|supprime[rz]?|ins[èe]re[rz]?|duplique[rz]?|déplace[rz]?|"
                 r"add|create|insert|delete|remove|move|duplicate|reorder)\s+"
                 rf"(?:(?:une?|les?|la|des|deux|nouvelle?s?|autre|a|the|another|one|two|new|\d+)\s+){{0,3}}{unit}\b", text):
        return []  # Intentional structural changes need different checks.
    colors = "|".join(rx for rx, _ in brand.NAMED) + "|blanc|blanche|white"
    fonts = "|".join(sorted(brand._KNOWN_FONTS, key=len, reverse=True))
    bg = rf"(?:fond|arri[èe]re[- ]plan|background|{unit}(?: \d+)?)"
    face = r"(?:police(?: (?:de |du )?texte)?|font|typeface)"
    parts = re.split(r"^(?:slide|diapositive|page) ([1-9]\d{0,3}) — ", text, flags=re.M)
    if len(parts) == 1:
        # A plain follow-up can have several instructions. Never carry a style from one slide to another.
        parts = re.split(rf"\b(?:sur la|on(?: the)?) {unit} ([1-9]\d{{0,3}})\b", text)
        if len(parts) <= 3 or parts[0].strip():
            parts = ["", "", text]
    color = rf"(?:#[a-f0-9]{{6}}|{colors})"
    local = re.compile(r"\b(?:sous-?titres?|titres?|titles?|headings?|tableaux?|tables?|colonnes?|columns?|"
                       r"cellules?|cells?|bandeau|banner|encadré|zone|logo|chart|graphique|footer|pied de page)\b")
    requests = []
    for number, body in zip(parts[1::2], parts[2::2], strict=True):
        targets = set(re.findall(rf"\b{unit} ([1-9]\d{{0,3}})\b", body))
        if number:
            targets.add(number)
        if len(targets) > 1 or re.search(rf"\b{unit} \d+\s*(?:et|and|à|to|[-–,])\s*\d", body):
            continue
        number = next(iter(targets), "0")
        # A replacement names the *old* style first. Never send it back as a repair target.
        body = re.sub(rf"\b(fond|background) (?:from )?{color} (?:par|en|to|with) (?:du |un |a )?({color})\b",
                      r"\1 \2", body)
        body = re.sub(rf"\b{color} background (?:with|to) (?:a |an )?({color})\b", r"background \1", body)
        body = re.sub(rf"\b({face}) (?:from )?(?:{fonts}) (?:par|en|to|with) ({fonts})\b", r"\1 \2", body)
        # The native checks below are slide-wide. Do not prescribe a change to the whole
        # slide when the user has asked for a narrower edit or a different, unknown colour.
        whole = " ".join(clause for clause in re.split(r"[.;\n]", body) if not local.search(clause)
                         and not re.search(rf"\b(?:replace|remplace|change)\b.*\b(?:{color}|{fonts}) "
                                           r"(?:par|to|with|en) ", clause))
        fill = re.search(rf"\b{bg}\b\s*(?:soit |to be |to |en |: )?({color})\b"
                         rf"|\b({colors})\s+background\b", whole)
        font = re.search(rf"\b{face}:?\s+(?:en |to )?({fonts})\b|\b({fonts})\s+{face}\b", whole)
        photo = re.search(r"\b(?:ajoute[rz]?|ins[èe]re[rz]?|mets?|avec|et|add|insert|with|and|include)\s+"
                          r"(?:(?:une?|la|a|an|the|new|nouvelle|vraie|real)\s+|l['’]){0,3}(?:photo|image|picture)\b", body)
        if fill or font or photo:
            requests.append((int(number), fill and (fill[1] or fill[2]), font and (font[1] or font[2]), bool(photo)))
    return requests


def _matches_fill(actual, requested):
    """Hex values are exact. A named colour allows nearby shades, not an unchanged contrasting background."""
    import colorsys

    from birds.canvas import brand

    if not re.fullmatch(r"[a-fA-F0-9]{6}", actual):
        return False
    if requested.startswith("#"):
        return actual.casefold() == requested[1:]
    hue, saturation, value = colorsys.rgb_to_hsv(*bytes.fromhex(actual))
    if requested in ("noir", "noire", "black"):
        return value < 60
    if requested in ("blanc", "blanche", "white"):
        return value >= 240 and saturation < .1
    if requested in ("gris", "grise", "gray", "grey"):
        return 60 <= value < 240 and saturation < .3
    expected = next(hx[1:] for pattern, hx in brand.NAMED if re.fullmatch(pattern, requested))
    ref, _, brightness = colorsys.rgb_to_hsv(*bytes.fromhex(expected))
    distance = min(abs(hue - ref), 1 - abs(hue - ref))
    return saturation > .25 and value >= 50 and (brightness > 140 or value <= 160) and distance <= 20 / 360


def missing(source, result, requests):
    from pptx.oxml.ns import qn
    from pptx.parts.image import ImagePart

    from birds.canvas import officemap, pptx_style
    from birds.harness import office_media

    def pictures(deck, slide):
        # Exclude unused resources, hidden pictures and shapes entirely outside the slide.
        # Bounds are in slide coordinates, including transformed children of ordinary groups.
        visible = list(slide._element.xpath("./p:cSld/p:bg/p:bgPr/a:blipFill/a:blip"))
        for shape, box in pptx_style._layers(slide.shapes):
            if box is None:
                continue
            x, y, w, h = box
            # A sliver along an edge or a tracking pixel does not satisfy a request for a photo.
            if (min(x + w, deck.slide_width) - max(x, 0) < deck.slide_width / 100
                    or min(y + h, deck.slide_height) - max(y, 0) < deck.slide_height / 100):
                continue
            if shape._element.xpath("ancestor-or-self::*/p:nvGrpSpPr/p:cNvPr[@hidden='1' or @hidden='true']"
                                    "|./*/p:cNvPr[@hidden='1' or @hidden='true']"):
                continue
            visible.extend(shape._element.xpath("./p:blipFill/a:blip|./p:spPr/a:blipFill/a:blip"))
        return {part.sha1: part for blip in visible if (rid := blip.get(qn("r:embed")))
                and not blip.xpath("./a:alphaModFix[@amt='0']")
                and isinstance(part := slide.part.related_part(rid), ImagePart)}

    def has_new_picture(slide, idx):
        before = pictures(source, source.slides[idx])
        for digest, part in pictures(result, slide).items():
            if digest not in before:
                try:
                    with office_media._open(part.blob) as image:
                        if image.mode != "RGBA" or image.getextrema()[3][1] > 0:
                            return True
                except office_media.ImageError:
                    continue
        return False

    gaps = []
    for number, fill, font, photo in requests:
        if number > len(result.slides) or (not number and len(result.slides) != 1):
            gaps.append((number, "target", ""))
            continue
        idx = (number or 1) - 1
        slide = result.slides[idx]
        if fill and not _matches_fill(pptx_style.background(slide, result.slide_width, result.slide_height), fill):
            gaps.append((idx + 1, "background", fill))
        if font:
            names = {(run.font.name or p.font.name or "").casefold() for frame in officemap._pptx_frames(slide)
                     for p in frame.paragraphs for run in p.runs if run.text.strip()}
            if names != {font}:
                gaps.append((idx + 1, "font", font))
        if photo and not has_new_picture(slide, idx):
            gaps.append((idx + 1, "photo", ""))
    return list(dict.fromkeys(gaps))


def labels(gaps, lang):
    terms = ({"target": "la diapositive à modifier", "background": "le fond", "font": "la police", "photo": "la photo"}
             if lang == "fr" else
             {"target": "the target slide", "background": "the background", "font": "the font", "photo": "the photo"})
    return list(dict.fromkeys(terms[key] for _, key, _ in gaps))


def feedback(original, revised, requests, *, retry):
    """Only trusted instructions and allowlisted style names may precede the untrusted tool result."""
    from pptx import Presentation

    source = Presentation(io.BytesIO(original))
    result = Presentation(io.BytesIO(revised))
    if [s.slide_id for s in result.slides] != [s.slide_id for s in source.slides]:
        return ("Slide count or order changed. This copy will be withheld. "
                "Do not add slides or claim success. " +
                ("Restore the original order and count before finishing." if retry else "Report the problem."))
    gaps = missing(source, result, requests)
    if not gaps:
        return ""
    items = [f"Slide {n}: {key} {value}".strip() if n else "target slide" for n, key, value in gaps[:8]]
    notes = ["Unverified in saved PowerPoint: " + "; ".join(items) + ". Do not claim these changes."]
    kinds = {key for _, key, _ in gaps}
    if retry and kinds.intersection({"background", "font"}):
        notes.append("Correct only the missing styles now. Use read_attachment on the newest copy, then "
                     "edit_office_file with its base_revision and the same slide id. Preserve previous edits.")
        if "background" in kinds:
            notes.append("Use set_theme with background.")
        if "font" in kinds:
            notes.append("Use format_text with font.")
    elif not retry:
        notes.append("Stop retrying and report what remains.")
    if "target" in kinds:
        notes.append("Ask which slide to edit. Do not guess.")
    if "photo" in kinds:
        notes.append("If no suitable photo is available, ask for it. Never fabricate one.")
    return " ".join(notes)
