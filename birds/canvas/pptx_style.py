"""Local, native slide styling. Never rebuild a slide, edit a master or fetch an image."""

import copy
import io
import math


def write_piece(node, value):
    """Write the changed span of an a:r or a:br without encoding soft breaks as literal _x000B_."""
    from pptx.oxml.ns import qn
    from pptx.oxml.xmlchemy import OxmlElement

    is_run = node.tag == qn("a:r")
    if is_run and "\v" not in value:
        node.text = value
        return
    for i, segment in enumerate(value.split("\v")):
        if i:
            node.addprevious(OxmlElement("a:br") if is_run else copy.deepcopy(node))
        if not segment:
            continue
        if is_run:
            run = copy.deepcopy(node)
        else:
            run = OxmlElement("a:r")
            props = node.find(qn("a:rPr"))
            if props is not None:
                run.append(copy.deepcopy(props))
            run.append(OxmlElement("a:t"))
        run.text = segment
        node.addprevious(run)
    node.getparent().remove(node)


def _layers(shapes):
    """Read slide-space bounds without ungrouping or rewriting any DrawingML transforms."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    stack = [(iter(shapes), 0, 0, 1, 1)]
    while stack:
        items, x, y, sx, sy = stack[-1]
        shape = next(items, None)
        if shape is None:
            stack.pop()
            continue
        left, top, w, h = shape.left, shape.top, shape.width, shape.height
        if None in (left, top, w, h):
            yield shape, None
            continue
        # A transformed group's children use chOff/chExt, not the slide's coordinate system.
        # Keep rotated groups and the cover's motif as single objects.
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP and not shape.rotation and not shape.name.startswith("Bird · "):
            xf = shape._element.xfrm
            if (xf is not None and xf.chOff is not None and xf.chExt is not None
                    and xf.chExt.cx and xf.chExt.cy and w and h):
                dx = sx * w / xf.chExt.cx * (-1 if xf.flipH else 1)
                dy = sy * h / xf.chExt.cy * (-1 if xf.flipV else 1)
                ox = x + sx * (left + (w if xf.flipH else 0)) - dx * xf.chOff.x
                oy = y + sy * (top + (h if xf.flipV else 0)) - dy * xf.chOff.y
                stack.append((iter(shape.shapes), ox, oy, dx, dy))
                continue
        cx, cy = x + sx * (left + w / 2), y + sy * (top + h / 2)
        angle = math.radians(shape.rotation)
        c, s = abs(math.cos(angle)), abs(math.sin(angle))
        width, height = abs(sx) * (w * c + h * s), abs(sy) * (h * c + w * s)
        yield shape, (cx - width / 2, cy - height / 2, width, height)


def _panels(slide, width, height):
    """Bird decks paint a solid rectangle over p:bg, sometimes followed by an editorial paper panel."""
    from pptx.enum.dml import MSO_FILL
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    for i, (shape, box) in enumerate(_layers(slide.shapes)):
        if (i > 1 or not box or shape.shape_type != MSO_SHAPE_TYPE.AUTO_SHAPE or shape.text.strip()
                or shape._element.xpath("./p:spPr/a:prstGeom/@prst") != ["rect"]
                or shape.fill.type != MSO_FILL.SOLID or shape.rotation or abs(box[0]) > 2 or abs(box[1]) > 2
                or abs(box[3] - height) > 2):
            break
        if abs(box[2] - width) > 2:
            # A user's side panel may be a chart or deliberate colour block. Only Bird's
            # split cover identifies the partial second rectangle as part of the background.
            if not (i and width / 2 < box[2] < width and slide._element.xpath(
                    ".//p:grpSp/p:nvGrpSpPr/p:cNvPr[starts-with(@name,'Bird · ')]")):
                break
        yield shape


def _covered(slide, width, height):
    """A full-bleed photograph (e.g. a flattened PDF page) covers even an explicit p:bg."""
    if not slide._element.xpath("./p:cSld/p:spTree//p:pic"):
        return False
    for shape, box in _layers(slide.shapes):
        if (box and box[0] <= 2 and box[1] <= 2 and box[0] + box[2] >= width - 2
                and box[1] + box[3] >= height - 2 and shape._element.xpath("self::p:pic|.//p:pic")):
            return True
    return False


def background(slide, width, height):
    """Read the visible local RGB fill without materializing an inherited slide background."""
    if _covered(slide, width, height):
        return ""
    for panel in _panels(slide, width, height):
        value = panel._element.xpath("./p:spPr/a:solidFill/a:srgbClr/@val")
        return value[0].upper() if value else ""
    value = slide._element.xpath("./p:cSld/p:bg/p:bgPr/a:solidFill/a:srgbClr/@val")
    return value[0].upper() if value else ""


def set_background(slide, width, height, color):
    from pptx.dml.color import RGBColor

    if _covered(slide, width, height):
        return "a full-slide picture covers the background"
    if slide._element.xpath("./p:cSld/p:bg/p:bgPr/a:blipFill"):
        return "a background picture would be removed"
    for layer in (slide.background, *_panels(slide, width, height)):
        fill = layer.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(color)
    return ""


def _between(right, bottom, margin, w, h, obstacles):
    """Find a slot between objects; 'obstacles' includes the gutter and is sorted by top edge."""
    x = margin
    while x + w <= right:
        y = margin
        advance = right
        for top, left, end, base in obstacles:
            if y + h <= top:
                break
            if x + w <= left or end <= x or base <= y:
                continue
            # Slide below the obstacle. Until one of these blockers ends, a shift to the
            # right cannot expose new space above, so skip directly to that edge.
            y = base
            advance = min(advance, end)
            if y + h > bottom:
                break
        if y + h <= bottom:
            # Balance the remaining whitespace, first horizontally and then vertically.
            edge = min((left for top, left, _, base in obstacles
                        if left >= x + w and top < y + h and base > y), default=right)
            x = (x + min(right, edge) - w) // 2
            edge = min((top for top, left, end, _ in obstacles
                        if top >= y + h and left < x + w and end > x), default=bottom)
            return x, (y + min(bottom, edge) - h) // 2, w, h
        x = advance
    return None


def _spot(width, height, ratio, occupied):
    """Fit the complete picture into free space, never covering existing text, tables or figures."""
    margin = math.ceil(min(width, height) * .045)
    boxes = ((math.floor(y - margin), math.floor(x - margin), math.ceil(x + w + margin),
              math.ceil(y + h + margin)) for x, y, w, h in occupied)
    # Among aligned shapes, use the furthest blocking edge first to skip an entire row at once.
    obstacles = sorted(boxes, key=lambda box: (box[0], -box[2]))
    max_w = min(width - 2 * margin, (height - 2 * margin) * ratio)
    for scale in range(20, 4, -1):
        w = int(max_w * scale / 20)
        h = int(w / ratio)
        if min(w, h) <= 0:
            break
        for x in ((width - w) // 2, width - margin - w, margin):
            for y in ((height - h) // 2, height - margin - h, margin):
                if all(x + w <= left or end <= x or y + h <= top or base <= y for top, left, end, base in obstacles):
                    return x, y, w, h
        if slot := _between(width - margin, height - margin, margin, w, h, obstacles):
            return slot
    return None


def insert_picture(slide, width, height, media, alt):
    """Return a refusal reason, or an empty string after inserting an embedded picture."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.oxml.ns import qn

    from birds.canvas.birddeck import MOTIF_CHOICES

    if not media or not media.data:
        return "unknown chat picture (use the exact attached name or img1)"
    # Also covers pictures in nested or rotated groups. Never dereference external links.
    for blip in slide._element.xpath(".//a:blip[@r:embed]"):
        if slide.part.related_part(blip.get(qn("r:embed"))).blob == media.data:
            return "this picture is already on the slide"
    behind = {p._element for p in _panels(slide, width, height)}
    occupied = []
    for shape, box in _layers(slide.shapes):
        if shape._element in behind or (shape.is_placeholder and shape.has_text_frame and not shape.text.strip()):
            continue
        # A Bird cover reserves this panel for artwork. Its paths remain editable behind the image.
        if (shape.shape_type == MSO_SHAPE_TYPE.GROUP and shape.name.startswith("Bird · ")
                and shape.name[7:] in MOTIF_CHOICES
                and all(part.has_text_frame and not part.text.strip() for part in shape.shapes)):
            continue
        if box is None:
            return "cannot verify free space on the slide"
        occupied.append(box)
    spot = _spot(width, height, media.ratio, occupied)
    if not spot:
        return "no free space without covering existing content"
    pic = slide.shapes.add_picture(io.BytesIO(media.data), *spot)
    label = " · ".join(x for x in (alt.strip() or media.alt, media.credit) if x)
    pic._element.nvPicPr.cNvPr.set("descr", label)
    return ""
