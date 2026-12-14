"""Split translated text across existing Office runs and patch only the addressed XML bytes."""

from __future__ import annotations

import re
from bisect import bisect_left
from xml.parsers import expat
from xml.sax.saxutils import escape

_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_WORD_TEXT = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_TAG = re.compile(rb"<[^\s/>]+")
_SIZE = re.compile(rb"""<[^\s/>]+(?:\s+[^\s=/>]+\s*=\s*(?:"[^"]*"|'[^']*'))*?\s+sz\s*=\s*['"](\d+)['"]""")


def divide(nodes, value):
    """Keep the original runs and their fonts. Prefer word boundaries at the original relative positions."""
    if len(nodes) == 1:
        return [value]
    # A label and explanation can change length independently in translation.
    # Preserve an unambiguous separator on its own side of the style boundary.
    if len(nodes) == 2:
        left, right = (n.text for n in nodes)
        for marker in (" — ", " – ", " : ", ": "):
            if value.count(marker) == 1 and (left + right).count(marker) == 1:
                if left.endswith(marker):
                    cut = value.index(marker) + len(marker)
                    return [value[:cut], value[cut:]]
                if right.startswith(marker):
                    cut = value.index(marker)
                    return [value[:cut], value[cut:]]
    # Keep unchanged runs (notably styled figures or units) at either end on their own.
    left, right, start, end = 0, len(nodes), 0, len(value)
    while left + 1 < right and value.startswith(nodes[left].text, start, end):
        start += len(nodes[left].text)
        left += 1
    while left + 1 < right and value.endswith(nodes[right - 1].text, start, end):
        right -= 1
        end -= len(nodes[right].text)
    if start or end != len(value):
        return ([n.text for n in nodes[:left]] + divide(nodes[left:right], value[start:end])
                + [n.text for n in nodes[right:]])
    total = sum(len(n.text) for n in nodes)
    before = [m.start() for m in re.finditer(r"\s+", value)]
    after = [m.end() for m in re.finditer(r"\s+", value)]
    cuts, passed = [0], 0
    for left, right in zip(nodes, nodes[1:], strict=False):
        passed += len(left.text)
        at = round(passed * len(value) / total)
        boundaries = after if left.text[-1].isspace() else before if right.text[0].isspace() else []
        if boundaries:
            i = bisect_left(boundaries, at)
            at = min(boundaries[max(0, i - 1):i + 1], key=lambda b: abs(b - at))
        cuts.append(max(cuts[-1], at))
    cuts.append(len(value))
    return [value[a:b] for a, b in zip(cuts, cuts[1:], strict=False)]


def _inline_marker(text):
    """Recognise whole figures and names, allowing typographic spacing in the translation."""
    token = text.strip()
    if len(token) > 100 or not any(c.isdigit() or c.isupper() for c in token):
        return None
    percent = token[-1] in "%‰"
    words = token[:-1].split() if percent else token.split()
    pattern = r"\s+".join(map(re.escape, words))
    if percent:
        pattern += r"\s*" + token[-1]
    if token[0].isalnum():
        pattern = r"(?<!\w)" + pattern
    if token[-1].isalnum():
        pattern += r"(?!\w)"
    if token[0].isdigit():
        pattern = r"(?<!\d[.,])" + pattern
    if token[-1].isdigit():
        pattern += r"(?![.,]\d)"
    return re.compile(pattern)


def divide_translation(nodes, source, value):
    """Keep distinct figures and names in their original Word or PowerPoint runs."""
    # A translated clause can move a bold number far from its old relative
    # position. Match unambiguous interior runs first, then split only the gaps.
    # Bound repeated searches on long or highly fragmented paragraphs.
    if len(nodes) < 3 or len(nodes) * (len(source) + len(value)) > 250_000:
        return divide(nodes, value)
    pieces = []
    left = offset = 0
    pos = len(nodes[0].text)
    for i, node in enumerate(nodes[1:-1], 1):
        text = node.text
        pos += len(text)
        marker = _inline_marker(text)
        if marker is None:
            continue
        old = marker.search(source)
        if not old or old.start() != pos - len(text.lstrip()) or marker.search(source, old.start() + 1):
            continue
        new = marker.search(value)
        if not new or marker.search(value, new.start() + 1):
            continue
        start, end = new.span()
        # Underlines and highlighting also cover spaces inside the styled run.
        if text[0].isspace():
            while start > offset and value[start - 1].isspace():
                start -= 1
        if text[-1].isspace():
            while end < len(value) and value[end].isspace():
                end += 1
        if start < offset or (i == left and start != offset):
            # Reordered markers or no intervening run to receive new words.
            return divide(nodes, value)
        if i > left:
            pieces.extend(divide(nodes[left:i], value[offset:start]))
        pieces.append(value[start:end])
        left, offset = i + 1, end
    pieces.extend(divide(nodes[left:], value[offset:]))
    return pieces


def patch(raw, root, edits):
    # lxml identified the exact nodes. Locate their UTF-8 byte ranges with a real
    # XML parser, so even prefixes, comments and attribute quoting survive unchanged.
    parser = expat.ParserCreate(namespace_separator="}")
    elements = iter(e for e in root.iter() if isinstance(e.tag, str))
    pieces, cursor, active = [], 0, None

    def start(name, attrs):
        nonlocal active, cursor
        element = next(elements, None)
        if element is None or element.tag != ("{" + name if "}" in name else name):
            raise ValueError("ambiguous XML address")
        if element in edits:
            if element.tag == _DRAWING + "rPr":
                # Only the numeric value of this exact run's size attribute.
                attr = _SIZE.match(raw, parser.CurrentByteIndex)
                if not attr or int(attr[1]) != int(attrs["sz"]):
                    raise ValueError("cannot identify PowerPoint run size")
                pieces.extend((raw[cursor:attr.start(1)], str(edits.pop(element)).encode("ascii")))
                cursor = attr.end(1)
                return
            if len(element):
                raise ValueError("non-text run")
            if element.tag == _WORD_TEXT and edits[element].strip() != edits[element] and element.get(_SPACE) != "preserve":
                # In Word a space pushed to a new run boundary is otherwise silently discarded.
                tag = _TAG.match(raw, parser.CurrentByteIndex)
                if not tag or _SPACE in element.attrib:
                    raise ValueError("ambiguous Word spacing")
                at = tag.end()
                pieces.extend((raw[cursor:at], b' xml:space="preserve"'))
                cursor = at
            active = element

    def content(*_):
        if active is not None and active in edits:
            pieces.append(raw[cursor:parser.CurrentByteIndex])
            pieces.append(escape(edits.pop(active), {"\r": "&#13;"}).encode("ascii", "xmlcharrefreplace"))

    def end(name):
        nonlocal cursor, active
        if active is not None:
            cursor = parser.CurrentByteIndex
            active = None

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.CharacterDataHandler = parser.StartCdataSectionHandler = content
    parser.Parse(raw, True)
    if edits:
        raise ValueError("missing text node")
    return b"".join([*pieces, raw[cursor:]])
