"""Follow-up turns change the current artifact instead of regenerating it.

Three ways in, from the cheapest:

1. ``direct_ops``: the user's words alone name the change (« supprime la diapo 3 », « thème chaleureux »,
   « remplace l'image de la slide 2 par une photo de tramway », « inverse les slides 2 et 3 »). The harness applies
   it without any model call.
2. ``parse_patch``: the model was given the outline with block ids and wrote targeted operations
   (``@replace b3`` + the new block, ``@after b4``, ``@delete b2``, ``@theme warm``). Lenient: French verbs, a
   missing ``@``, a block that kept its ``[b3]`` tag (= replace b3), new blocks with no directive (placed where the
   user said, else before the closing slide), or the whole deck written again (a full rewrite, ids kept by title).
3. ``apply``: the operations, checked one by one (an unknown id is reported, never guessed silently).
"""

from __future__ import annotations

import re

from . import dsl

# ------------------------------------------------------------------ applying operations


def _index(doc: dict, bid: str | None) -> int:
    for i, b in enumerate(doc.get("blocks") or []):
        if b.get("id") == bid:
            return i
    return -1


def _fresh(doc: dict, block: dict, keep_id: str | None = None) -> dict:
    b = {"id": keep_id or dsl.new_id(doc), "title": str(block.get("title") or ""), "parts": list(block.get("parts") or []),
         "notes": str(block.get("notes") or "")}  # fmt: skip
    if block.get("layout") in dsl.LAYOUT_NAMES:
        b["layout"] = block["layout"]
    for k in ("cite", "role"):  # a duplicated slide keeps where its facts came from (and the Sources slide its role)
        if block.get(k):
            b[k] = dsl.clone(block[k]) if isinstance(block[k], list) else block[k]
    return b


def _points_same(old: dict, nb: dict) -> bool:
    """Most points of the new block say what the old one said (a reworded slide, not new content)."""
    from .progressive import _content, _same_point

    def pts(b):
        from .citations import _points

        return [w for w in (_content(t) for t in _points(b)) if len(w) >= 2]

    a, n = pts(old), pts(nb)
    return bool(n) and sum(any(_same_point(w, o) or len(w & o) >= 0.5 * min(len(w), len(o)) for o in a)
                           for w in n) >= 0.5 * len(n)  # fmt: skip


def _other_lang(a: str, b: str) -> bool:
    """Both texts say their language, and they differ."""
    from birds.harness.lang import guess

    la, lb = guess(a), guess(b)
    return bool(la and lb and la != lb)


def _carry(old: dict, nb: dict) -> None:
    """What a rewritten block keeps of the one it replaces: the layout the person picked (when the model wrote
    none), and for a picture of the same search its media, its alt text and its caption (the block shown to the
    model may not carry them: a hand-written alt text is never lost on a rewrite)."""
    if not nb.get("layout") and old.get("layout") in dsl.LAYOUT_NAMES:
        nb["layout"] = old["layout"]
    if old.get("notes") and not nb.get("notes") and not _other_lang(old["notes"], dsl.block_dsl(nb, ids=False)):
        # speaker notes the rewrite did not mention are kept, never lost on a replace; never French notes under a
        # slide the model wrote in English (a translation): the slide's own words decide, an empty « @notes » clears
        nb["notes"] = old["notes"]
    # the Sources slide stays the Sources slide (its list is rebuilt from doc.sources); the slide's footer source
    # stays when the model wrote no marker back and the points are still the old facts
    _carry_sources(old, nb)
    olds = [p for p in old.get("parts") or [] if p.get("t") == "image"]
    for p in nb.get("parts") or []:
        if p.get("t") != "image":
            continue
        prev = next((o for o in olds if o.get("query") == p.get("query")), None)
        if prev is None:
            continue
        for k in ("media", "exclude"):
            if prev.get(k) and not p.get(k):
                p[k] = dsl.clone(prev[k]) if isinstance(prev[k], dict | list) else prev[k]
        if prev.get("alt") and (not p.get("alt") or p.get("alt") == p.get("query")):
            p["alt"] = prev["alt"]
        if prev.get("caption") and not p.get("caption"):
            p["caption"] = prev["caption"]


def _carry_sources(old: dict, nb: dict) -> None:
    from .citations import CITE, _texts_of

    if old.get("role") and not nb.get("role"):
        nb["role"] = old["role"]
    if old.get("cite") and not nb.get("cite") and not any(CITE.search(t) for t in _texts_of(nb)) and \
            _points_same(old, nb):  # fmt: skip
        nb["cite"] = list(old["cite"])


def picture_of(doc: dict, where: str) -> dict | None:
    """The picture shown on the cover (``where`` = « cover ») or on a block: {'media', 'query', 'alt'}, or None when
    there is none (a placeholder still searched counts as none: nothing to copy)."""
    if where == "cover":
        cover = doc.get("cover") if isinstance(doc.get("cover"), dict) else {}
        return dict(cover) if cover.get("media") and not cover.get("off") else None
    i = _index(doc, where)
    if i < 0:
        return None
    return next((dict(p) for p in doc["blocks"][i].get("parts") or [] if p.get("t") == "image" and p.get("media")),
                None)  # fmt: skip


def apply(doc: dict, ops: list[dict]) -> tuple[dict, list[str], list[str]]:
    """(new document, what was done, what could not be done). The input document is not modified."""
    out = dsl.clone(doc)
    out.setdefault("blocks", [])
    done, failed = [], []
    for op in ops or []:
        kind = op.get("op")
        blocks = out["blocks"]
        if kind == "replace":
            i = _index(out, op.get("id"))
            if i < 0:
                failed.append(f"replace: no block {op.get('id')}")
                continue
            nb = _fresh(out, op["block"], blocks[i]["id"])
            if not nb["title"]:
                nb["title"] = blocks[i].get("title") or ""  # « @replace b3 » followed by bullets only
            _carry(blocks[i], nb)
            blocks[i] = nb
            done.append(f"replace {blocks[i]['id']}")
        elif kind == "insert":
            if len(blocks) >= dsl.MAX_BLOCKS:
                failed.append("insert: the document is full")
                continue
            after = op.get("after")
            if after in (None, "start"):
                at = 0
            elif after == "end":
                at = len(blocks)
            else:
                i = _index(out, after)
                if i < 0:
                    failed.append(f"insert: no block {after}, added at the end")
                    i = len(blocks) - 1
                at = i + 1
            nb = _fresh(out, op["block"])
            blocks.insert(at, nb)
            done.append(f"insert {nb['id']}")
        elif kind == "delete":
            i = _index(out, op.get("id"))
            if i < 0:
                failed.append(f"delete: no block {op.get('id')}")
                continue
            if len(blocks) == 1:
                failed.append("delete: the last block is kept")
                continue
            blocks.pop(i)
            done.append(f"delete {op.get('id')}")
        elif kind == "move":
            i = _index(out, op.get("id"))
            if i < 0:
                failed.append(f"move: no block {op.get('id')}")
                continue
            b = blocks.pop(i)
            after = op.get("after")
            if after in (None, "start"):
                at = 0
            elif after == "end":
                at = len(blocks)
            else:
                j = _index(out, after)
                if j < 0:
                    blocks.insert(i, b)
                    failed.append(f"move: no block {after}")
                    continue
                at = j + 1
            blocks.insert(at, b)
            done.append(f"move {b['id']}")
        elif kind == "swap":
            i, j = _index(out, op.get("id")), _index(out, op.get("other"))
            if i < 0 or j < 0:
                failed.append("swap: unknown block")
                continue
            blocks[i], blocks[j] = blocks[j], blocks[i]
            done.append(f"swap {op.get('id')} {op.get('other')}")
        elif kind == "duplicate":
            i = _index(out, op.get("id"))
            if i < 0 or len(blocks) >= dsl.MAX_BLOCKS:
                failed.append(f"duplicate: no block {op.get('id')}")
                continue
            nb = _fresh(out, dsl.clone(blocks[i]))
            blocks.insert(i + 1, nb)
            done.append(f"duplicate {blocks[i]['id']} -> {nb['id']}")
        elif kind == "notes":
            i = _index(out, op.get("id"))
            if i < 0:
                failed.append(f"notes: no block {op.get('id')}")
                continue
            said = dsl._cut(str(op.get("text") or "").strip(), dsl.MAX_TEXT)
            if said:
                blocks[i]["notes"] = said
            else:  # « @notes b3 » with no text: the slide's notes are removed
                blocks[i].pop("notes", None)
            done.append(f"notes {blocks[i]['id']}" + ("" if said else " cleared"))
        elif kind == "theme":
            name = dsl.theme_of(op.get("theme")) or (op.get("theme") if op.get("theme") in dsl.THEMES else None)
            if not name:
                failed.append("theme: unknown theme")
                continue
            out["theme"] = name
            done.append(f"theme {name}")
        elif kind == "meta":
            for k in ("title", "subtitle"):
                if isinstance(op.get(k), str):
                    out[k] = dsl._cut(op[k].strip(), dsl.MAX_TITLE)
                    done.append(k)
        elif kind == "retitle":
            i = _index(out, op.get("id"))
            if i < 0:
                failed.append(f"retitle: no block {op.get('id')}")
                continue
            blocks[i]["title"] = dsl._cut(str(op.get("title") or "").strip(), dsl.MAX_TITLE)
            done.append(f"retitle {op.get('id')}")
        elif kind == "append":
            # one more part at the end of a block (a chart or a table of the conversation put « dans la section 2 »)
            # (or the paragraphs « @append b3 » wrote: the section's own parts untouched, these added after them)
            i = _index(out, op.get("id"))
            new_parts = [op["part"]] if op.get("part") else list(op.get("parts") or [])
            if i < 0 or not new_parts or len(blocks[i]["parts"]) + len(new_parts) > dsl.MAX_PARTS:
                failed.append(f"append: no room in block {op.get('id')}")
                continue
            new_parts = [dsl.clone(p) for p in new_parts]
            last = blocks[i]["parts"][-1] if blocks[i]["parts"] else None
            first = new_parts[0]
            cap = dsl.LIMITS_DOCX["items"] if dsl._from_docx(out) else dsl.MAX_ITEMS  # a Word list keeps its length
            if (last and last.get("t") == "list" and first.get("t") == "list"
                    and bool(last.get("ordered")) == bool(first.get("ordered"))
                    and len(last.get("items") or []) + len(first.get("items") or []) <= cap):  # fmt: skip
                # « @append b2 » then « - un point » under a section that ends with a list: the bullet joins that
                # list (one list of four, not a second list of one under it)
                last["items"] = list(last.get("items") or []) + list(first.get("items") or [])
                new_parts = new_parts[1:]
            blocks[i]["parts"] += new_parts
            done.append(f"append {op['id']}")
        elif kind == "cell":
            # one cell of a table (row 0 = the header row), every other cell and part as it was
            i = _index(out, op.get("id"))
            tables = [p for p in blocks[i]["parts"] if p.get("t") == "table"] if i >= 0 else []
            k = op.get("table") or 0
            t = tables[k] if 0 <= k < len(tables) else None
            r, c = op.get("row"), op.get("col")
            if t is None or not (isinstance(r, int) and isinstance(c, int)) or not (0 <= r < len(t["rows"])) or \
                    not (0 <= c < len(t["rows"][r])):  # fmt: skip
                n = len(t["rows"]) if t else 0
                m = len(t["rows"][0]) if t and t["rows"] else 0
                failed.append(f"cell: block {op.get('id')} has no table cell ({r}, {c})"
                              + (f": its table has {n} rows and {m} columns, row 0 is the header" if t else
                                 ": it holds no table"))  # fmt: skip
                continue
            t["rows"][r][c] = dsl._cut(str(op.get("value") or "").strip(), 200)
            done.append(f"cell {op['id']} {r} {c}")
        elif kind == "style":
            # the design tokens (birds/canvas/tokens.py): colours and fonts merged on top of the theme, content
            # untouched (a restyle never changes a word)
            from . import tokens

            got = tokens.merge(out, op.get("tokens") or {})
            if got == (out.get("tokens") or {}):
                failed.append("style: nothing new")
                continue
            if got:
                out["tokens"] = got
            else:
                out.pop("tokens", None)
            done.append("style")
        elif kind == "unstyle":
            if out.pop("tokens", None) is not None:
                done.append("unstyle")
        elif kind == "code" and out.get("kind") == "code" and isinstance(op.get("code"), dict):
            out["code"] = dsl.clone(op["code"])  # a page restyled by the harness (its tokens.css), files as given
            done.append("code")
        elif kind == "layout" and op.get("layout") == "flow" and out.get("kind") == "doc":
            i = _index(out, op.get("id"))
            if i < 0:
                failed.append(f"layout: no block {op.get('id')}")
                continue
            blocks[i].pop("layout", None)
            done.append(f"layout {op['id']}")
        elif kind == "layout":
            i = _index(out, op.get("id"))
            name = op.get("layout")
            if i < 0 or name not in dsl.LAYOUT_NAMES:
                failed.append(f"layout: no block {op.get('id')} or unknown layout")
                continue
            blocks[i]["layout"] = name
            done.append(f"layout {op['id']}")
        elif kind == "lang":
            if op.get("lang") in ("fr", "en"):
                out["lang"] = op["lang"]
                done.append("lang")
        elif kind == "illustrate":
            done.append("illustrate")  # the pictures are planned and searched by the turn (canvas_web.run_direct)
        elif kind == "uncover":
            cover = out.get("cover")
            if isinstance(cover, dict) and cover.get("media"):
                out["cover"] = {**cover, "off": True}
                done.append("uncover")
            else:
                failed.append("uncover: no cover picture")
        elif kind == "cover_image":
            # « remplace l'image de la diapo 1 », « change la photo de couverture »: a new search for the cover (the
            # one shown excluded), its picture put back if it had been removed
            cover = out.get("cover") if isinstance(out.get("cover"), dict) else {}
            if op.get("from"):  # « … par celle de la diapo 3 »: that picture, as it is (no search)
                got = picture_of(out, op["from"])
                if not got:
                    failed.append(f"cover_image: no picture on {op['from']}")
                    continue
                out["cover"] = {"query": str(got.get("query") or got.get("alt") or "")[:120], "media": got["media"]}
                done.append("cover_image")
                continue
            query = str(op.get("query") or cover.get("query") or out.get("title") or "").strip()[:120]
            if not query:
                failed.append("cover_image: nothing to search")
                continue
            new = {"query": query}
            if op.get("again") and cover.get("media") and not cover.get("off"):
                new["exclude"] = [cover["media"], *[x for x in cover.get("exclude", []) if isinstance(x, str)]][:8]
            out["cover"] = new
            done.append("cover_image")
        elif kind in ("image", "unimage"):
            i = _index(out, op.get("id"))
            if i < 0:
                failed.append(f"{kind}: no block {op.get('id')}")
                continue
            parts = blocks[i]["parts"]
            k = next((n for n, p in enumerate(parts) if p.get("t") == "image"), -1)
            if kind == "unimage":
                if k >= 0:
                    parts.pop(k)
                    done.append(f"unimage {op['id']}")
                else:
                    failed.append(f"unimage: block {op['id']} has no picture")
                continue
            old = parts[k] if k >= 0 else {}
            if op.get("from"):  # « … par celle de la diapo 3 », « … celle de la couverture »: copied, no search
                got = picture_of(out, op["from"])
                if not got:
                    failed.append(f"image: no picture on {op['from']}")
                    continue
                q = str(got.get("query") or got.get("alt") or "")[:120]
                new = {"t": "image", "query": q, "alt": str(got.get("alt") or q)[:200], "caption": "",
                       "media": got["media"]}  # fmt: skip
                if k >= 0:
                    parts[k] = new
                else:
                    parts.append(new)
                done.append(f"image {op['id']}")
                continue
            query = str(op.get("query") or old.get("query") or blocks[i]["title"] or out.get("title") or "")[:120]
            new = {"t": "image", "query": query, "alt": query, "caption": ""}
            if op.get("again") and old.get("media"):
                new["exclude"] = [old["media"], *[x for x in old.get("exclude", []) if isinstance(x, str)]][:8]
            if k >= 0:
                parts[k] = new
            else:
                parts.append(new)
            done.append(f"image {op['id']}")
        else:
            failed.append(f"unknown operation {kind!r}")
    return out, done, failed


# ------------------------------------------------------------------ the user's words: block references

_UNIT = r"(?:slides?|diapos?(?:itives?)?|transparents?|pages?|sections?|parties|partie|blocs?|paragraphes?|chapitres?)"
_ORD = {
    "première": 1, "premiere": 1, "premier": 1, "first": 1, "deuxième": 2, "deuxieme": 2, "seconde": 2, "second": 2,
    "troisième": 3, "troisieme": 3, "third": 3, "quatrième": 4, "quatrieme": 4, "fourth": 4, "cinquième": 5,
    "cinquieme": 5, "fifth": 5, "sixième": 6, "sixieme": 6, "sixth": 6, "dernière": -1, "derniere": -1, "dernier": -1,
    "last": -1, "avant-dernière": -2, "avant-derniere": -2, "avant dernière": -2, "avant derniere": -2,
    "penultimate": -2, "second to last": -2, "second-to-last": -2, "next to last": -2, "next-to-last": -2,
}  # fmt: skip
_REF = re.compile(
    rf"\b(?:(?:la|le|les|the|du|de la|of)\s+)?(?:{_UNIT})\s*(?:n°\s*|no\.?\s*|numéro\s*|number\s*)?(\d{{1,2}})\b|"
    rf"(?:\b(?:la|le|the)\s+|\bl['’]\s*)(avant[- ]derni[èe]re|avant[- ]dernier|penultimate|(?:second|next)[- ]to[- ]last|"
    rf"première|premiere|premier|first|deuxième|deuxieme|seconde|second|troisième|troisieme|third|"
    rf"quatrième|quatrieme|fourth|cinquième|cinquieme|fifth|sixième|sixieme|sixth|dernière|derniere|dernier|last)\s+"
    rf"{_UNIT}|\b{_UNIT}\s+(\d{{1,2}})\b|\b(b\d{{1,3}})\b",
    re.I,
)


# ------------------------------------------------------------------ the numbering a person sees
# ONE numbering everywhere a number is read or said: the one on screen. A deck's cover is slide 1 (the slide footer
# « 2 / 8 », the panel, the card's count, the presenter and the exported .pptx all count it), so its first block is
# slide 2; a document has no numbered cover, its first section is section 1. « Supprime la diapo 3 » removes the
# third slide the person sees, and the answer says « Diapositive 3 » of that same slide (audit 03/12/2026: it removed
# the panel's slide 4 and said « Diapositive 3 … 6 diapositives » under a card that said 7).


def _ord(word: str) -> int | None:
    """« troisième » -> 3, « dernière » -> -1, « avant-dernière », "second to last" -> -2."""
    return _ORD.get(re.sub(r"\s+", " ", word.lower().replace("’", "'")).strip())


def first_no(doc: dict | None) -> int:
    """The number shown on the first block: 2 in a deck (the cover is slide 1), 1 in a document."""
    return 2 if (doc or {}).get("kind") == "deck" else 1


def shown_no(doc: dict | None, index: int) -> int:
    """The number the person sees on the block at ``index`` (0-based) of ``doc``."""
    return index + first_no(doc)


def shown_count(doc: dict | None) -> int:
    """How many slides (cover included) or sections the person sees."""
    return len((doc or {}).get("blocks") or []) + first_no(doc) - 1


def index_of_no(doc: dict | None, n: int) -> int:
    """The block index of the number ``n`` the person said (``-1`` = the last one, ``-2`` the one before); -1 for a
    deck's cover (slide 1) or a number out of the deliverable."""
    blocks = (doc or {}).get("blocks") or []
    i = len(blocks) + n if n < 0 else n - first_no(doc)  # -1 the last, -2 « l'avant-dernière »
    return i if 0 <= i < len(blocks) else -1


def _numbers(words: str) -> list[int]:
    """Every block number the words say (« la diapo 3 », « la première », « slides 2 à 4 »), ``-1`` for « la
    dernière »."""
    out = []
    for m in _REF.finditer(words or ""):
        num, ordw, num2 = m.group(1), m.group(2), m.group(3)
        if num or num2:
            out.append(int(num or num2))
        elif ordw:
            out.append(_ord(ordw))
    return [n for n in out + _listed(words) if n is not None]


_COVER_WORD = re.compile(r"\b(?:la\s+|the\s+)?(?:couverture|page de (?:garde|titre)|diapo(?:sitive)? de titre|"
                         r"cover(?:\s+slide)?|title slide)\b", re.I)  # fmt: skip


def cover_said(words: str, doc: dict | None) -> bool:
    """The words point at a deck's cover: its number (« la diapo 1 », « la première slide ») or its name."""
    if (doc or {}).get("kind") != "deck":
        return False
    bare = re.sub(r"[«\"“][^»\"”]*[»\"”]", " ", words or "")
    return 1 in _numbers(bare) or bool(_COVER_WORD.search(bare))


def refs(words: str, doc: dict) -> list[str]:
    """Block ids the user's words point at, in order: « la diapo 3 », « slide n°2 », « la dernière section »,
    « b4 ». Numbered as shown (``first_no``): in a deck the cover is slide 1 and names no block here
    (``cover_said``), « la diapo 3 » is the second block."""
    blocks = doc.get("blocks") or []
    out = []
    for m in _REF.finditer(words or ""):
        num, ordw, num2, bid = m.group(1), m.group(2), m.group(3), m.group(4)
        n = None
        if num or num2:
            n = int(num or num2)
        elif ordw:
            n = _ord(ordw)
        if bid:
            if _index(doc, bid.lower()) >= 0:
                out.append(bid.lower())
            continue
        if n is None:
            continue
        idx = index_of_no(doc, n)
        if idx >= 0:
            out.append(blocks[idx]["id"])
    # « slides 2 et 3 », « les diapos 2, 3 et 4 », « la diapositive 2 et la 3 », « slides 1 à 4 », « 2-4 »
    for n in _listed(words):
        idx = index_of_no(doc, n)
        if idx >= 0 and blocks[idx]["id"] not in out:
            out.append(blocks[idx]["id"])
    return out


# « slides 1 à 4 », « diapos 2-4 », « de la 2 à la 5 », « slides 2 through 4 »
_RANGE = re.compile(rf"\b{_UNIT}\s+(?:(?:de|from)\s+)?(?:(?:la|le|l['’]|the)\s*)?(\d{{1,2}})\s*"
                    rf"(?:à|a|au|-|–|—|to|through|thru|jusqu['’]?\s*(?:à|a)?)\s*(?:(?:la|le|l['’]|the)\s*)?"
                    rf"(\d{{1,2}})\b", re.I)  # fmt: skip
# « slides 2 et 3 », « la diapositive 2 et la 3 », « slides 2, 3 and 4 »
_LIST = re.compile(rf"\b{_UNIT}\s+(\d{{1,2}})((?:\s*(?:,|et|and|&)\s*(?:(?:la|le|l['’]|the)\s+)?\d{{1,2}}\b)+)",
                   re.I)  # fmt: skip


def _listed(words: str) -> list[int]:
    """Every number a range or a list of blocks names, in order (a range of at most 30 blocks)."""
    out: list[int] = []
    for m in _RANGE.finditer(words or ""):
        a, b = int(m.group(1)), int(m.group(2))
        if a <= b and b - a < 30:
            out.extend(range(a, b + 1))
    for m in _LIST.finditer(words or ""):
        out.extend(int(x) for x in [m.group(1), *re.findall(r"\d{1,2}", m.group(2))])
    return list(dict.fromkeys(out))


def _numbers_said(words: str) -> int:
    """How many blocks the words number (a range counted whole): more than ``refs`` resolved means a block the
    words alone cannot place (out of the deck, an unusual phrasing): the model's turn, never a partial change."""
    bare = re.sub(r"[«\"“][^»\"”]*[»\"”]", " ", words or "")
    said = set(_listed(bare))
    said.update(int(x) for x in re.findall(r"\b(\d{1,2})\b", bare))
    return len(said)


_DELETE = re.compile(r"\b(?:supprime[rz]?|enl[eè]ve[rz]?|retire[rz]?|efface[rz]?|vire[rz]?|delete|remove|drop)\b", re.I)
_DUP = re.compile(r"\b(?:duplique[rz]?|dupliquer|copie[rz]? (?:la|le)|duplicate|clone)\b", re.I)
_MOVE = re.compile(r"\b(?:d[ée]place[rz]?|mets?|mettre|passe[rz]?|remonte[rz]?|descend[sz]?|move|put)\b", re.I)
_SWAP = re.compile(r"\b(?:inverse[rz]?|[ée]change[rz]?|permute[rz]?|swap)\b", re.I)
_THEME_WORD = re.compile(r"\b(?:th[eè]me|style|look|habillage|couleurs?|palette|design|theme)\b", re.I)
_THEME_NAME = re.compile(
    r"\b(sobre|corporate|classique|institutionnel|bleu|bird|moderne?|modern|tech|chaleureu(?:x|se)|warm|chaud|"
    r"terracotta|for[êe]t|forest|vert|nature|nuit|night|sombre|dark|noir)\b", re.I
)
_IMAGE_WORD = re.compile(r"\b(?:images?|photos?|illustrations?|visuels?|pictures?|picture)\b", re.I)
_REPLACE = re.compile(r"\b(?:remplace[rz]?|change[rz]?|modifie[rz]?|autre|nouvelle|replace|swap|another|different)\b",
                      re.I)  # fmt: skip
# what a picture has besides itself: a caption, a place, a size, a filter. « Change la légende de la photo de
# couverture », « mets l'image de couverture à droite » are no new search (contre-revue 03/12/2026)
_PICTURE_ATTR = re.compile(r"\b(?:l[ée]gendes?|captions?|cr[ée]dits?|credits?|taille|size|[àa] (?:droite|gauche)|"
                           r"(?:to|on) the (?:right|left)|position|plus (?:grande?|petite?)|bigger|smaller|larger|"
                           r"agrandi\w*|r[ée]dui\w*|enlarge|shrink|resize|recadr\w*|crop\w*|noir et blanc|"
                           r"black and white|flou\w*|blur\w*|luminosit[ée]|brightness|contraste?|opacit[ée]|opacity)\b",
                           re.I)  # fmt: skip
_ADD_IMAGE = re.compile(r"\b(?:r?ajoute[rz]?|mets?|ins[èe]re[rz]?|add|insert|put)\b", re.I)
# the whole deliverable illustrated (« illustre la présentation », « il faudrait des images ») or left bare
_ILLUSTRATE = re.compile(r"\b(?:illustre[rz]?|illustrate|(?:il faudrait|il manque|j.aimerais|je voudrais|i.d like|"
                         r"we need) (?:des |une |un |plus d.|some |more )?(?:images?|photos?|illustrations?|visuels?|"
                         r"pictures?))\b", re.I)  # fmt: skip
_BARE = re.compile(r"\b(?:sans|without|no) (?:images?|photos?|pictures?|illustrations?)\b", re.I)
# the title of the deliverable itself (its cover in a deck): « change le titre de la présentation », « renomme le
# document », "change the deck's title"; ``own`` names the deliverable, else ``cover_said`` must point at the cover
_OWN_TITLE = re.compile(
    r"\b(?:(?:change[rz]?|modifie[rz]?|remplace[rz]?|mets?)\s+(?:le\s+)?titre|renomme[rz]?|rename|retitle|"
    r"change\s+the\s+title|set\s+the\s+title)\b\s*(?:(?:de|du|of)\s+)?(?:(?P<own>(?:la\s+|le\s+|cette\s+|ce\s+|"
    r"ma\s+|mon\s+|the\s+|this\s+|my\s+)?(?:pr[ée]sentation|deck|document|doc)\b(?:['’]s\s+title)?)|(?:la\s+|the\s+)?(?:couverture|"
    r"cover|diapo(?:sitive)?\s+1|slide\s+1|premi[èe]re\s+diapo(?:sitive)?|first\s+slide)\b)|"
    r"\bchange\s+the\s+(?P<own2>deck|presentation|document)['’]s\s+title\b",
    re.I,
)
_TITLE_TO = re.compile(r"^\s*(?:en|:|par|to|as|pour)\s+[«\"“']?\s*(?P<t>[^«»\"”]{2,120}?)\s*[»\"”']?\s*[.!]?\s*$",
                       re.I)  # fmt: skip
_TITLE_WISH = re.compile(r"\b(?:quelque chose|un truc|plus|moins|mieux|meilleur|something|more|less|better|catchier|"
                         r"punchier|shorter|longer)\b", re.I)  # fmt: skip
_RENAME = re.compile(r"\b(?:renomme[rz]?|rename|retitle|change[rz]? le titre|titre)\b", re.I)
# layout vocabulary (« en trois blocs visuels », « en deux colonnes », « in visual blocks »): never a picture ask,
# though « visuels » / « visual » is also a picture word
_LAYOUT_WORDS = re.compile(r"\b(?:blocs?|blocks?|colonnes?|columns?|cartes|cards|tuiles|tiles|mise en page|layout)\b",
                           re.I)  # fmt: skip
# the slide layouts the words alone name (« mets-la en deux colonnes », « en intercalaire », « image à gauche »)
_LAYOUT_ASK = (
    (re.compile(r"\b(?:en|in|on|sur)\s+(?:deux|2|two)\s+(?:colonnes|columns)\b", re.I), "columns"),
    (re.compile(r"\b(?:en\s+intercalaire|as\s+a\s+(?:section\s+)?divider)\b", re.I), "section"),
    (re.compile(r"\b(?:image|photo|picture)\s+(?:à|a|on the|to the)\s+gauche\b|\b(?:image|photo|picture)\s+"
                r"(?:on the |to the )?left\b", re.I), "image-left"),  # fmt: skip
    (re.compile(r"\b(?:image|photo|picture)\s+(?:à|a)\s+droite\b|\b(?:image|photo|picture)\s+"
                r"(?:on the |to the )?right\b", re.I), "image-right"),  # fmt: skip
)
# the block the person pointed at in the canvas, named by a pronoun (« supprime cette diapo », « delete this slide »,
# « mets-la à la fin », « move it to the end »): with a target, those words are about it
_DEICTIC = re.compile(r"\b(?:cette|ce|cet|this|that)\s+(?:diapo(?:sitive)?|slide|section|partie|bloc|block|page|"
                      r"paragraphe|part)\b|-(?:la|le|les)\b|\b(?:it|celle-ci|celui-ci)\b", re.I)  # fmt: skip
# « déplace la 3 après la 5 », « inverse la 2 et la 3 »: a bare number after a move or swap verb is a block
_BARE_NUM = re.compile(r"\b(?:la|le|l['’]|the|apr[èe]s|avant|after|before|et|and|swap|move|inverse[rz]?|permute[rz]?)"
                       r"\s+(?:la\s+|le\s+|the\s+)?"
                       r"(\d{1,2})\b(?!\s*(?:%|points?|mots?|lignes?|words?|lines?|bullets?|puces?|fois|times|"
                       # "Move 2 slides to the end", "Swap 2 images": a count, not slide 2 (contre-revue des restes)
                       r"slides|diapos|diapositives|images|photos|pictures|sections|pages|parties|blocs|blocks|"
                       r"rows|colonnes|columns)\b)", re.I)
_STRICT_MOVE = re.compile(r"\b(?:d[ée]place[rz]?|move|inverse[rz]?|[ée]change[rz]?|permute[rz]?|swap)\b", re.I)
# the place a move names: « en position 2 », « en 3e position », and, closing the words, « déplace la 7 en 2 »,
# « move slide 7 to 2 » (revue 03/12/2026: « Déplace la 7 en 2 » got no plan at all)
_POSITION = re.compile(r"\b(?:en|à la|a la|in|to|at)\s+(?:(?:position|place|rang)\s+(?:n°\s*)?(\d{1,2})\b|"
                       r"(\d{1,2})(?:e|ème|eme|re|er|nd|rd|th|st)?\s+(?:position|place|rang)\b|"
                       r"(?:(?:la|the)\s+)?(\d{1,2})(?:e|ème|eme|re|er|nd|rd|th|st)?\s*[.!]?\s*$)", re.I)  # fmt: skip


def position_said(text: str) -> int | None:
    """The position a move names (``_POSITION``), or None."""
    m = _POSITION.search(text or "")
    return int(next(g for g in m.groups() if g)) if m else None


def move_refs(words: str, doc: dict) -> list[str]:
    """``refs`` plus the bare numbers a move or a swap names (« déplace la 3 après la 5 »), in the order said."""
    blocks = doc.get("blocks") or []
    found: list[tuple[int, str]] = []
    for m in _REF.finditer(words or ""):
        ids = refs(m.group(0), doc)
        found += [(m.start(), i) for i in ids[:1]]
    if _STRICT_MOVE.search(words or "") or re.search(rf"\b{_UNIT}\b", words or "", re.I):
        for m in _BARE_NUM.finditer(words or ""):
            if re.search(r"\b(?:en|à la|a la|in|to|at)\s+(?:position|place|rang)\s+(?:n°\s*)?\d{1,2}$",
                         (words or "")[max(0, m.start() - 12) : m.end()], re.I):  # fmt: skip
                continue
            idx = index_of_no(doc, int(m.group(1)))
            if idx >= 0 and not any(abs(pos - m.start(1)) < 3 for pos, _ in found):
                found.append((m.start(1), blocks[idx]["id"]))
    found.sort()
    return list(dict.fromkeys(i for _, i in found))


def position_after(doc: dict, bid: str, n: int) -> str | None:
    """The ``after`` of a move that puts ``bid`` at the position ``n`` the person sees (``first_no``: in a deck
    position 2 is the first after the cover, which stays first: « en position 1 » lands right after it), or None
    out of range."""
    rest = [b["id"] for b in doc.get("blocks") or [] if b["id"] != bid]
    n = max(n - first_no(doc) + 1, 1) if doc.get("kind") == "deck" else n
    if not 1 <= n <= len(rest) + 1:
        return None
    return "start" if n == 1 else rest[n - 2]


# the article of a subject searched: "a tram", « un tramway » -> "tram", « tramway » (a search engine reads the noun;
# « La Rochelle », « Le Mans » keep theirs: a name)
# « Des Moines », "The Hague", « Du Guesclin »: a capital « The », « Des », « Du » before a capital is part of a name
# ("the Eiffel Tower" loses its « the »)
_ARTICLE = re.compile(r"^(?:(?i:an?|some|une?|d['’]une?)\s+|(?:the|des|du)\s+|(?:The|Des|Du)\s+(?![A-ZÀ-Þ]))")


def _subject(q: str) -> str:
    """« a tram » -> « tram », « un tramway » -> « tramway » (``_ARTICLE``)."""
    q = (q or "").strip(" .,;:")
    bare = _ARTICLE.sub("", q, count=1).strip()
    return bare if len(bare) >= 2 else q


def _image_query(words: str) -> str:
    """« … par une photo de tramway à Lyon » -> 'tramway à Lyon'; "add a picture of a tram to slide 4" -> 'tram';
    "change the picture on slide 2 to a tram" -> 'tram'. The article is never part of the search (contre-revue
    03/12/2026: "a tram")."""
    text = words.strip()
    lead = re.search(r"\b(?:par|avec|with|by)\s+(?P<rest>[^.?!]{2,100})$", text, re.I) or re.search(
        r"\b(?:to|into|en)\s+(?P<rest>(?:une?|an?)\s+[^.?!]{2,100})$", text, re.I)  # fmt: skip
    if lead:
        rest = lead.group("rest").strip()
    else:
        # « ajoute une photo d'un tramway à la diapo 4 », "add a picture of a tram to slide 4": the subject after the
        # picture word, before the place it goes
        named = re.search(rf"\b(?:images?|photos?|illustrations?|visuels?|pictures?)\s+(?:de|d['’]|du|des|of|showing)\s*"
                          rf"(?P<q>(?!\s*(?:la |le |les |l['’]|the )?(?:{_UNIT}|couverture|cover)\b)[^.?!]{{2,80}}?)"
                          rf"\s+(?:to|on|in|for|onto|à|a|sur|dans|pour|en)\s+(?:la |le |l['’]|the )?(?:{_UNIT}|couverture|"
                          r"cover)\b", text, re.I)  # fmt: skip
        if not named:
            return ""
        rest = named.group("q")
    m = re.match(
        r"(?:une?|des|la|le|les|an?|the)?\s*(?:(?:autre|nouvelle|another|new)\s+)?"
        r"(?:images?|photos?|illustrations?|visuels?|pictures?)?\s*"
        r"(?:de|d['’]|du|des|of|showing|montrant|représentant|sur)?\s*(?P<q>.{2,80})$",
        rest,
        re.I,
    )
    if not m:
        return ""
    q = m.group("q").strip(" .,;:")
    q = re.sub(rf"^(?:la|le|les|l['’])?\s*{_UNIT}\s*\d+\s*", "", q, flags=re.I).strip()
    if _IMAGE_WORD.fullmatch(q) or not q or re.fullmatch(r"(?:la|le|une|un|the|a)\b.*", q, re.I) and len(q) < 6:
        return ""
    if re.match(r"(?:celle|celui|the one|the same|la m[êe]me|le m[êe]me)\b", q, re.I):
        return ""  # « par celle de la diapo 3 »: a picture already there (``_copy_of``), never words to search
    return _subject(q)


# « remplace l'image de la diapo 1 par celle de la diapo 3 », « mets sur la diapo 4 la même image que sur la diapo 3 »,
# "use the picture of slide 3 on the cover": a picture already in the deliverable, named by its place
_FROM_PICTURE = re.compile(
    r"(?:\b(?:par|avec|with|by|for)\s+(?:celle|celui|la m[êe]me(?:\s+(?:image|photo|illustration))?|l['’]image|la photo|"
    r"l['’]illustration|the one|the same(?:\s+(?:one|picture|image|photo))?|the (?:picture|image|photo))|"
    r"\b(?:la|le) m[êe]me (?:image|photo|illustration|visuel)|\bthe same (?:picture|image|photo)|"
    r"\b(?:use|utilise[rz]?|reprends|reprendre|copie[rz]?|copy|mets|mettre|put)\s+(?:the |l['’]|la |le )?(?:picture|image|photo|"
    r"illustration|visuel))\s+"
    r"(?:que\s+(?:sur|dans|de|en)|qu['’](?:en|à|a|sur)|as\s+(?:on|in)|de|du|d['’]|of|on|from|in|sur)\s+"
    rf"(?P<src>(?:la |le |l['’]|the )?(?:{_UNIT}|couverture|cover|page de garde)\b(?:\s*n°)?(?:\s*\d{{1,2}})?)"
    # (« par la photo de couverture d'un magazine »: a subject, not the cover)
    r"(?!\s*(?:d['’]|de\s|du\s|des\s|of\s))",
    re.I,
)


def _copy_of(text: str, doc: dict) -> tuple[list[dict], str] | None:
    """The copy of a picture already in the deliverable (``_FROM_PICTURE``): ``[{"op": "image", "id": …, "from": …}]``
    or ``[{"op": "cover_image", "from": …}]``, ``from`` = a block id or « cover ». None when the words name no such
    copy (contre-revue 03/12/2026: « … par celle de la diapo 3 » searched the words « celle de la diapo 3 »)."""
    m = _FROM_PICTURE.search(text)
    if not m:
        return None
    src_words = m.group("src")
    src = "cover" if cover_said(src_words, doc) else next(iter(refs(src_words, doc)), None)
    rest = text[: m.start()] + " " + text[m.end() :]
    dst_ids = refs(rest, doc)
    if src is None:
        return None
    if cover_said(rest, doc) and not dst_ids:
        return ([{"op": "cover_image", "from": src}], "copy_image") if src != "cover" else None
    if len(dst_ids) != 1 or dst_ids[0] == src:
        return None
    return [{"op": "image", "id": dst_ids[0], "from": src}], "copy_image"


# Words that make a change uncertain: a negation (« ne mets pas »), a contrast (« plutôt que de la supprimer »,
# « sans »), a question or a hesitation (« non attends, laisse »). The model reads those, never a regex.
_UNSURE = re.compile(
    r"\b(?:ne|n['’]|pas|jamais|plut[ôo]t|sans|sauf|non|attends?|laisse[rz]?|surtout|h[ée]site|peut-[êe]tre|"
    r"not|don['’]?t|never|instead|rather|without|except|wait|maybe)\b|\?",
    re.I,
)
_ACTION = re.compile(
    r"\b(?:supprime[rz]?|enl[eè]ve[rz]?|retire[rz]?|efface[rz]?|vire[rz]?|delete|remove|drop|duplique[rz]?|"
    r"dupliquer|copie[rz]?|duplicate|clone|d[ée]place[rz]?|mets?|mettre|passe[rz]?|remonte[rz]?|descend[sz]?|move|"
    r"put|inverse[rz]?|[ée]change[rz]?|permute[rz]?|swap|renomme[rz]?|rename|retitle|change[rz]?|modifie[rz]?|"
    r"remplace[rz]?|replace|ajoute[rz]?|ins[èe]re[rz]?|add|insert|touche[rz]?)\b",
    re.I,
)


def _unsure(text: str) -> bool:
    """A negation, contrast, question or hesitation, or more than one action: not for the words alone to apply."""
    bare = re.sub(r"[«\"“][^»\"”]*[»\"”]", " ", text)  # a new title in quotes is not an instruction
    return bool(_UNSURE.search(bare)) or len(_ACTION.findall(bare)) > 1


def _foreign_move(text: str, doc: dict) -> bool:
    """A move or a swap that names another object than the deliverable's parts (« déplace le rendez-vous de la 2 à
    la 4 », "move the meeting from the 3 to the 5", « inverse les lignes 2 et 3 »): never the slides moved
    (contre-revue 03/12/2026). A word of a block's title is that block (« déplace méthode à la fin »)."""
    from .intents import move_object

    noun = move_object(text)
    if not noun:
        return False
    titles = {w for b in doc.get("blocks") or [] for w in re.findall(r"[\w-]{3,}", _fold(str(b.get("title") or "")))}
    return _fold(noun) not in titles


def direct_ops(words: str, doc: dict, target: str | None = None) -> tuple[list[dict], str] | None:
    """(operations, kind) when the user's words alone say what to change; None when the model must write it (and
    always on a negation, a contrast, a question, a hesitation or two actions: see ``_unsure``). ``target``: the
    block the person pointed at (« Demander à Bird » on it): « supprime cette diapo », « mets-la à la fin », « ajoute
    une image » are then about it."""
    text = (words or "").strip()
    # « sans images » alone is an instruction, not a hesitation (« sans » otherwise leaves the words to the model)
    bare_only = re.fullmatch(r"\W*(?:et\s+)?(?:sans|without|no)\s+(?:les\s+|the\s+)?(?:images?|photos?|pictures?|"
                             r"illustrations?)\W*", text, re.I)  # fmt: skip
    if not text or len(text) > 240 or not doc or doc.get("kind") not in ("deck", "doc") or (
            _unsure(text) and not bare_only):  # fmt: skip
        return None
    ids = move_refs(text, doc) if (_MOVE.search(text) or _SWAP.search(text)) else refs(text, doc)
    implied = False
    if target and _index(doc, target) >= 0 and (not ids or _DEICTIC.search(text) and target not in ids):
        # ✦ on a block: the words are about it (« supprime cette diapo »), a number said is another block
        ids = [target] + [i for i in ids if i != target]
        implied = True
    pictures = bool(_IMAGE_WORD.search(text)) and not _LAYOUT_WORDS.search(text)
    if pictures and (copied := _copy_of(text, doc)):
        return copied  # « remplace l'image de la diapo 1 par celle de la diapo 3 »: that picture, copied
    from .intents import picture_treatment

    if pictures and picture_treatment(text) and not _image_query(text):
        # « change l'image de la diapo 1 en noir et blanc »: a treatment of the picture shown, never the accent colour
        # (contre-revue 03/12/2026) nor a new search; the canvas has no picture filter: the model answers
        return None
    theme = dsl.named_preset(text) or _THEME_NAME.search(text)
    if theme and re.search(r"\b(?:plus|moins|trop|un peu|more|less|a bit)\s+$", text[: theme.start()], re.I):
        # « rends le style plus sobre »: a comparison with the look shown, not the name of a theme (live 11/12/2026,
        # journey MA t3: « sobre » named the deck's own theme and the answer was « déjà ainsi : rien à changer »);
        # EditIntent (birds/canvas/intent.py) restyles it
        theme = None
    # a theme named (« passe en thème Nuit »): applied as said. A vague ask (« change le design », « plus épuré ») no
    # longer cycles to the next preset: it goes to EditIntent (birds/canvas/intent.py), which restyles or asks; a
    # colour word after « couleurs » (« les couleurs en vert ») is a colour, not the Forest theme (intent too)
    colour_word = theme is not None and theme.group(1).lower() in ("bleu", "vert", "noir", "orange", "blue", "green")
    if _THEME_WORD.search(text) and theme and not (colour_word and not re.search(
            r"\b(?:th[eè]me|theme|style|look|habillage)\b", text, re.I)):  # fmt: skip
        return [{"op": "theme", "theme": dsl.theme_of(theme.group(1))}], "theme"
    if not ids and not pictures and (m := _OWN_TITLE.search(text)) and (cover_said(text, doc) or m.group("own") or m.group("own2")):
        # « Change le titre de la présentation en Bilan », « renomme la diapo 1 en Bilan » (the chip of the cover's
        # answer, turn.cover_plan): the deliverable's own title, the cover's (revue 03/12/2026: it went to the model,
        # the demo answered that it could not)
        t = _TITLE_TO.search(text[m.end() :])
        title = t.group("t").strip() if t else ""
        if not re.search(r"[«\"“]", text[m.end() :]) and _TITLE_WISH.search(title):
            return None  # « … en quelque chose de plus percutant »: a wish, the model writes the title
        return ([{"op": "meta", "title": title}], "retitle") if title else None
    if not ids and pictures and cover_said(text, doc) and _DELETE.search(text) and not _REPLACE.search(text):
        # « retire l'image de la diapo 1 », « enlève la photo de couverture »: the cover's picture only
        cover = doc.get("cover") or {}
        return ([{"op": "uncover"}], "unimage") if cover.get("media") and not cover.get("off") else None
    if not ids and pictures and cover_said(text, doc) and (_REPLACE.search(text) or _ADD_IMAGE.search(text)):
        # « remplace l'image de la diapo 1 », « change la photo de couverture », « mets une photo de tramway en
        # couverture »: the cover's picture, searched again (revue 03/12/2026: it went to the model, which cannot
        # place a picture)
        if _PICTURE_ATTR.search(re.sub(r"\b(?:noir (?:et|&) blanc|black (?:and|&) white)\b", " ", text, flags=re.I)) \
                or _PICTURE_ATTR.search(text) and not _image_query(text):  # fmt: skip
            # « change la légende de la photo de couverture », « mets-la à droite »: not a new picture (« par une photo
            # de vélo en noir et blanc » is one: its words are searched)
            return None
        named = re.search(r"\b(?:images?|photos?|illustrations?|visuels?|pictures?)\s+(?:de|d['’]|du|des|of)\s*"
                          r"(?P<q>[^.?!]{2,80}?)\s+(?:en|comme|pour la|as(?: the)?|for the|on the)\s+"
                          r"(?:couverture|cover)\b", text, re.I)  # fmt: skip
        q = _image_query(text) or (_subject(named.group("q")) if named else "")
        return [{"op": "cover_image", "query": q, "again": not q}], "cover_image"
    if not ids and (pictures or _ILLUSTRATE.search(text)):
        # « ajoute des images », « illustre la présentation », « enlève toutes les images »: the whole deliverable.
        # The patch format has no picture operation: left to the model, nothing could be applied (live 02/12/2026,
        # « ajoute des images » on a 5-slide deck: « I left the deck as it was »). Which slides get a picture, and
        # of what, is then the model's choice (``pictures.ask``, structured), the titles standing in.
        if _BARE.search(text) or (_DELETE.search(text) and not _REPLACE.search(text)):
            ops = [{"op": "unimage", "id": b["id"]} for b in doc.get("blocks") or []
                   if any(p.get("t") == "image" for p in b.get("parts") or [])]  # fmt: skip
            if (doc.get("cover") or {}).get("media") and not doc["cover"].get("off"):
                ops.append({"op": "uncover"})
            return (ops, "unimage_all") if ops else None
        if _ADD_IMAGE.search(text) or _ILLUSTRATE.search(text):
            return [{"op": "illustrate"}], "illustrate"
        return None
    if not ids:
        return None
    for pattern, name in _LAYOUT_ASK:
        if pattern.search(text) and len(ids) == 1:
            from . import layouts

            block = doc["blocks"][_index(doc, ids[0])]
            if doc.get("kind") != "deck" or not layouts.fits(block, name):
                return None  # the content must change to take that layout: the model rewrites the block
            return [{"op": "layout", "id": ids[0], "layout": name}], "layout"
    if pictures:
        if _DELETE.search(text) and not _REPLACE.search(text):
            return [{"op": "unimage", "id": i} for i in ids], "unimage"
        if _REPLACE.search(text) or _ADD_IMAGE.search(text):
            q = _image_query(text)
            return [{"op": "image", "id": i, "query": q, "again": not q} for i in ids], "image"
        return None
    if (_MOVE.search(text) or _SWAP.search(text)) and _foreign_move(text, doc):
        return None  # « déplace le rendez-vous de la 2 à la 4 »: another object named, never the slides moved
    if _SWAP.search(text) and len(ids) == 2:
        return [{"op": "swap", "id": ids[0], "other": ids[1]}], "swap"
    pos = position_said(text)
    if pos is not None and _MOVE.search(text) and ids and not re.search(r"\b(?:avant|apr[èe]s|before|after)\b",
                                                                         text, re.I):  # fmt: skip
        after = position_after(doc, ids[0], pos)
        return ([{"op": "move", "id": ids[0], "after": after}], "move") if after else None
    if (_DELETE.search(text) or _DUP.search(text)) and _numbers_said(text) > len(dict.fromkeys(ids)) - implied:
        return None  # « supprime les diapos 2 à 9 » on five: never a partial change said done
    if _DELETE.search(text) and not re.search(r"\b(?:mots?|phrases?|lignes?|points?|puces?|words?|sentences?|bullets?|"
                                              r"lines?|chiffres?|ce qui|tout ce)\b", text, re.I):  # fmt: skip
        return [{"op": "delete", "id": i} for i in ids], "delete"
    if _DUP.search(text):
        return [{"op": "duplicate", "id": i} for i in ids], "duplicate"
    if _MOVE.search(text) and (
        len(ids) == 2
        or re.search(
            r"\b(?:au d[ée]but|en premier|en t[êe]te|(?:at|to) the (?:start|beginning)|first|"
            r"à la fin|en dernier|(?:at|to) the end|last)\b",
            text,
            re.I,
        )
    ):
        if re.search(
            r"\b(?:au d[ée]but|en premier|en t[êe]te|en premi[èe]re position|(?:at|to) the (?:start|beginning)|"
            r"first)\b", text, re.I
        ):
            return [{"op": "move", "id": ids[0], "after": "start"}], "move"
        if re.search(r"\b(?:à la fin|a la fin|en dernier|at the end|to the end|last)\b", text, re.I):
            return [{"op": "move", "id": ids[0], "after": "end"}], "move"
        if len(ids) == 2:
            target = ids[1]
            if re.search(r"\b(?:avant|before)\b", text, re.I):
                j = _index(doc, target)
                after = doc["blocks"][j - 1]["id"] if j > 0 else "start"
                if after == ids[0]:
                    return None
                return [{"op": "move", "id": ids[0], "after": after}], "move"
            return [{"op": "move", "id": ids[0], "after": target}], "move"
    if _RENAME.search(text) and len(ids) == 1 and (not implied or re.search(r"\b(?:renomme|rename|retitle)", text,
                                                                               re.I)):  # fmt: skip
        m = re.search(r"\b(?:en|:|par|to|as)\s+[«\"“']?(?P<t>[^«»\"”']{2,120}?)[»\"”']?\s*$", text, re.I)
        if m:
            return [{"op": "retitle", "id": ids[0], "title": m.group("t").strip()}], "retitle"
    return None


_PART_WORD = (r"(?:sections?|parties|partie|chapitres?|paragraphes?|blocs?|slides?|diapos?(?:itives?)?|part|"
              r"chapter|paragraph|block)")  # fmt: skip
_NEW_BLOCK = re.compile(rf"\b(?:ajoute[rz]?|rajoute[rz]?|ins[èe]re[rz]?|cr[ée]e[rz]?|add|insert|create|append)\s+"
                        rf"(?:(?:une?|deux|trois|des|a|an|two|some|another)\s+)(?:nouvelles?\s+|autres?\s+|new\s+)?"
                        rf"{_PART_WORD}\b", re.I)  # fmt: skip
_RELATIVE = re.compile(r"\b(?:apr[èe]s|avant|after|before|entre|between)\b", re.I)
# titles a person names with the article alone: « réécris l'introduction », « raccourcis la conclusion »
_STRUCTURAL = re.compile(r"(?:introduction|intro|conclusion|r[ée]sum[ée]|synth[èe]se|sommaire|contexte|summary|"
                         r"overview|background|annexes?|appendix|recommandations?|recommendations?)", re.I)  # fmt: skip


def _fold(text: str) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def named_target(words: str, doc: dict) -> str | None:
    """The ONE block an edit is about, when the words name it: « améliore la section 2 », « la deuxième partie »,
    « développe la partie sur le marché », « réécris l'introduction ». The model is then shown that block only and
    rewrites it (as « Demander à Bird » on a block does), instead of having to pick a tag in the whole document.
    None when the words add a new block (« ajoute une section … »), place something relative to a block (« après la
    section 2 »), name several blocks or none."""
    text = (words or "").strip()
    blocks = (doc or {}).get("blocks") or []
    if not text or len(text) > 400 or not blocks or doc.get("kind") not in ("deck", "doc"):
        return None
    if _NEW_BLOCK.search(text) or _RELATIVE.search(text):
        return None
    if _SWAP.search(text) or _STRICT_MOVE.search(text) or _POSITION.search(text) or (_MOVE.search(text) and re.search(
            r"\b(?:au d[ée]but|à la fin|a la fin|en t[êe]te|en premier|en dernier|(?:at|to) the (?:start|beginning|end))\b",
            text, re.I)):  # fmt: skip
        return None  # a move is not a rewrite of the block moved (the outline and @move say it)
    ids = list(dict.fromkeys(refs(text, doc)))
    if len(ids) == 1:
        return ids[0]
    if ids:
        return None
    said = " " + _fold(text) + " "
    found = []
    for b in blocks:
        title = _fold(b.get("title") or "")
        tokens = [t for t in title.split() if len(t) >= 4]
        if not tokens:
            continue
        core = " ".join(t for t in title.split() if len(t) >= 3 and t not in ("les", "des", "une", "the", "and"))
        if not core or f" {core} " not in said:
            continue
        # named as a part (« la partie sur le marché », « la section prix ») or by a structural title with its article
        head = said[: said.index(f" {core} ") + 1]
        if re.search(rf"\b{_PART_WORD}\s+(?:(?:sur|de|du|des|d|about|on|of|intitulee?|titled|called)\s+)?"
                     rf"(?:(?:le|la|les|l|the)\s+)?$", head) or (
                _STRUCTURAL.fullmatch(core) and re.search(r"\b(?:l|la|le|the|cette|this|mon|ma|my)\s+$", head)):  # fmt: skip
            found.append(b["id"])
    return found[0] if len(found) == 1 else None


# ------------------------------------------------------------------ what the model wrote

_OP = re.compile(
    r"^\s*@?\s*(?P<verb>replace|remplace[rz]?|modifie[rz]?|update|edit|r[ée][ée]cri[st]|rewrite|"
    r"insert[- ]?after|insert|ins[èe]re[rz]?(?: apr[èe]s)?|add[- ]?after|add|append|ajoute[rz]?(?: apr[èe]s)?|after|"
    r"apr[èe]s|before|avant|insert[- ]?before|start|d[ée]but|end|fin|delete|remove|supprime[rz]?|retire[rz]?|"
    r"move|d[ée]place[rz]?|theme|th[èe]me|subtitle|sous[- ]titre|title|titre|cell|cellule|read|lis|lire|"
    r"figure|notes?)\b\s*:?\s*(?P<rest>.*)$",
    re.I,
)


def _verb(v: str) -> str:
    v = v.lower()
    if re.match(r"replace|remplace|modifie|update|edit|r[ée][ée]cri|rewrite", v):
        return "replace"
    if re.match(r"delete|remove|supprime|retire", v):
        return "delete"
    if re.match(r"move|d[ée]place", v):
        return "move"
    if re.match(r"theme|th[èe]me", v):
        return "theme"
    if re.match(r"subtitle|sous", v):
        return "subtitle"
    if re.match(r"title|titre", v):
        return "title"
    if re.match(r"before|avant|insert[- ]?before", v):
        return "before"
    if re.match(r"start|d[ée]but", v):
        return "start"
    if re.match(r"end|fin|append", v) or v in ("add", "ajoute", "ajouter", "ajoutez", "insert", "insère", "insere"):
        return "end"
    return "after"


def _is_op_line(line: str) -> re.Match | None:
    s = line.strip()
    if not s.startswith("@") and not re.match(r"^[A-Z]{3,}\b", s):
        return None  # without '@', only an all-caps verb line (REPLACE b3) is an operation, never prose
    return _OP.match(s.lstrip("@ "))


def _default_after(doc: dict, words: str) -> str:
    """Where a new block goes when nothing says: where the user said (« après la slide 3 », « au début », « à la
    fin »), else before a closing block (« Merci », « Questions », « Conclusion »), else at the end. « À la fin »
    is the last place, after a closing slide too: what a person who says it expects (revue 03/12/2026: « ajoute une
    diapo … à la fin » landed before « Prochaines étapes » and the answer said « diapositive 7 » of 8)."""
    ids = refs(words, doc)
    if re.search(r"\b(?:au d[ée]but|en premier|at the start|at the beginning)\b", words or "", re.I):
        return "start"
    if re.search(r"(?:\b[àa] la (?:toute )?fin|\ben (?:toute )?fin\b|\ben dernier\b|\btout au bout\b|\b(?:at|to) the "
                 r"(?:very )?end\b|\bas the last\b|\blast slide\b)(?!\s+(?:de|du|des|d['’]|of)\b(?!\s+(?:la |the )?"
                 r"(?:pr[ée]sentation|diaporama|deck|document|rapport|presentation|report)\b))", words or "", re.I) \
            and not _RELATIVE.search(words or ""):
        # (never « à la fin de la diapo 3 », « en fin de compte »: the end of something else)
        return "end"  # fmt: skip
    if not ids and cover_said(words, doc) and re.search(r"\b(?:apr[èe]s|after|suite [àa])\b", words or "", re.I):
        return "start"  # « après la couverture », « après la diapo 1 »: the first slide after the cover
    if ids and re.search(r"\b(?:apr[èe]s|after|suite [àa])\b", words or "", re.I):
        return ids[0]
    if ids and re.search(r"\b(?:avant|before)\b", words or "", re.I):
        j = _index(doc, ids[0])
        return doc["blocks"][j - 1]["id"] if j > 0 else "start"
    blocks = doc.get("blocks") or []
    placed = _template_place(doc, words)
    if placed:
        return placed
    if len(blocks) > 1 and re.match(r"(?i)^\s*(?:merci|thanks?|thank you|questions?|conclusion|contact|q ?& ?a|"
                                    r"prochaines? [ée]tapes|next steps)", blocks[-1].get("title") or ""):  # fmt: skip
        return blocks[-2]["id"]
    return "end"


def _template_place(doc: dict, words: str) -> str | None:
    """A section the document's template expects (« ajoute une section Périmètre »): after the last section of
    the document that comes before it in the template's order (« Périmètre » after « Objectifs »), else first."""
    if doc.get("kind") != "doc" or not doc.get("template"):
        return None
    from . import templates

    tpl = templates.TEMPLATES.get(doc["template"])
    if tpl is None or not tpl.sections:
        return None
    said = templates.fold(words)
    asked = next((k for k, sec in enumerate(tpl.sections) if re.search(rf"\b(?:{sec.match})", said)
                  and re.search(r"\b(?:section|partie|ajoute|add)\b", said)), None)  # fmt: skip
    if asked is None:
        return None
    at = "start"
    for b in doc.get("blocks") or []:
        title = templates.fold(b.get("title") or "")
        rank = next((k for k, sec in enumerate(tpl.sections) if re.search(rf"\b(?:{sec.match})", title)), None)
        if rank is not None and rank < asked:
            at = b["id"]
        elif rank is not None and rank > asked:
            break
    return at


_STRUCTURE = re.compile(r"(?m)^\s{0,3}#{1,3}\s+\S|^\s*:::|^-{3,}\s*$")


def parse_patch(text: str, doc: dict, words: str = "", target: str | None = None,
                repairs: list[str] | None = None, sources: dict | None = None) -> tuple[list[dict], str]:  # fmt: skip
    """(operations, mode) from what the model wrote on a patch turn. mode: 'ops' (directives or tagged blocks),
    'rewrite' (the whole document again), 'insert' (new blocks placed by the harness), 'target' (the block the
    user pointed at in the canvas, rewritten), 'read' (only ``@read`` lines: one ``{"op": "read", "ids"}`` to answer
    with the blocks' text before the model acts) or 'none'. ``sources``: what the conversation holds for
    ``@figure`` (docops.figure_part)."""
    repairs = repairs if repairs is not None else []
    src = str(text or "").replace("\r\n", "\n")
    if doc.get("kind") == "doc" and not target:
        from . import docops

        obj = docops.json_ops_in(src)
        if obj is not None:  # the named operations (docops.OPERATIONS) written as JSON
            got, reads, errors = docops.from_json(obj, doc, sources)
            repairs += [f"json: {e}" for e in errors]
            if reads and not got:
                return [{"op": "read", "ids": reads}], "read"
            got = fit(got, words, doc, repairs)
            return _resolve_last(got), "ops" if got else "none"
    if any(_is_op_line(ln) for ln in src.split("\n")):
        content = src  # « @replace b2 » before the first heading is an operation, not chat prose
    else:
        _, content, _ = dsl.split_answer(src)
    kind = doc.get("kind") or "deck"
    lines = content.split("\n")
    ops: list[dict] = []
    if target:
        return _target_ops(content, doc, words, target, repairs)
    if any(_is_op_line(ln) for ln in lines):
        chunks: list[tuple[re.Match, list[str]]] = []
        for ln in lines:
            m = _is_op_line(ln)
            if m:
                chunks.append((m, []))
            elif chunks:
                chunks[-1][1].append(ln)
        for m, body in chunks:
            raw_verb = m.group("verb").lower()
            verb, rest = _verb(raw_verb), m.group("rest").strip()
            bid = re.search(r"\bb\d{1,3}\b", rest)
            bid_s = bid.group(0) if bid else None
            block_text = "\n".join(body)
            if kind == "doc":
                special = _doc_line(raw_verb, rest, bid_s, block_text, doc, sources, repairs)
                if special is not None:
                    ops += special
                    continue
            elif re.match(r"cell|read|lis|lire|figure", raw_verb):
                continue  # document-only lines on a deck: nothing to do (never slide text)
            if re.match(r"notes?$", raw_verb):
                # « @notes b3 » then the text: the speaker notes alone, the slide kept as it is (live 10/12/2026:
                # notes asked on every slide meant 11 full replaces, 3 written, layouts lost)
                # the text under the line, or on the line itself (« @notes b3 Insister sur… »: live 10/12/2026 on
                # 35B Fast, read as an empty text, all the deck's notes cleared on « ajoute des notes »)
                inline = rest[bid.end():].strip(" :—–-\t") if bid else ""
                said = "\n".join(([inline] if inline else []) + body).strip()
                said = re.sub(r"^(?:notes?(?: de l['’]orateur)?|speaker notes)\s*:\s*", "", said, flags=re.I).strip()
                if kind == "deck" and bid_s:  # an empty text clears the notes (« supprime les notes de l'orateur »)
                    ops.append({"op": "notes", "id": bid_s, "text": said})
                else:
                    repairs.append("notes line without a slide: ignored")
                continue
            if verb == "theme":
                ops.append({"op": "theme", "theme": rest.split()[0] if rest else ""})
                continue
            if verb in ("title", "subtitle"):
                ops.append({"op": "meta", verb: rest.strip("\"'«» ")})
                continue
            if verb == "delete":
                for x in re.findall(r"\bb\d{1,3}\b", rest) or ([bid_s] if bid_s else []):
                    ops.append({"op": "delete", "id": x})
                continue
            if verb == "move":
                found = re.findall(r"\bb\d{1,3}\b", rest)
                if found:
                    after = (
                        found[1] if len(found) > 1 else ("start" if re.search(r"d[ée]but|start", rest, re.I) else "end")
                    )
                    if len(found) > 1 and re.search(r"\b(?:avant|before)\b", rest, re.I):
                        j = _index(doc, found[1])
                        after = doc["blocks"][j - 1]["id"] if j > 0 else "start"
                    ops.append({"op": "move", "id": found[0], "after": after})
                continue
            parsed = dsl.parse(block_text, kind, doc.get("lang") or "fr", repairs)["blocks"]
            if not parsed:
                repairs.append(f"operation {verb} without content ignored")
                continue
            if verb == "replace":
                target_id = bid_s or parsed[0].get("id")
                if _index(doc, target_id) < 0:
                    # the model's block, not the ask's verb, decides (« intègre / complète avec / crée une diapo »
                    # add as surely as « ajoute »): a block written again under the title of an existing one is that
                    # block's new text (live 10/12/2026: such inserts duplicated sections on « ton plus formel »);
                    # a second copy of a block already rewritten this turn is refused; a new title is inserted
                    same = _same_title(doc, parsed[0])
                    if same is not None and same[1] == "block" and len(parsed) == 1:
                        if any(o.get("op") == "replace" and o.get("id") == same[0] for o in ops):
                            repairs.append(f"replace of unknown block {target_id} repeating {same[0]}: refused")
                        else:
                            repairs.append(f"replace of unknown block {target_id}: replace of {same[0]} (same title)")
                            ops.append({"op": "replace", "id": same[0], "block": parsed[0]})
                        continue
                    repairs.append(f"replace of unknown block {target_id}: inserted instead")
                    ops += [{"op": "insert", "after": _default_after(doc, words), "block": b} for b in parsed]
                    continue
                ops.append({"op": "replace", "id": target_id, "block": parsed[0]})
                anchor = target_id
                for b in parsed[1:]:
                    ops.append({"op": "insert", "after": anchor, "block": b})
                    anchor = "__last__"
                continue
            if verb == "start":
                after = "start"
            elif verb == "end":
                after = (
                    bid_s
                    if bid_s and re.search(r"apr[èe]s|after", m.group("verb") + rest, re.I)
                    else (_default_after(doc, words))
                )
            elif verb == "before":
                j = _index(doc, bid_s)
                after = doc["blocks"][j - 1]["id"] if j > 0 else "start"
            else:
                after = bid_s or _default_after(doc, words)
            for b in parsed:
                b.pop("id", None)
                ops.append({"op": "insert", "after": after, "block": b})
                after = "__last__"
        reads = [x for o in ops if o.get("op") == "read" for x in o["ids"]]
        ops = [o for o in ops if o.get("op") != "read"]
        if reads and not ops:
            return [{"op": "read", "ids": list(dict.fromkeys(reads))}], "read"
        ops = fit(ops, words, doc, repairs)
        return _resolve_last(ops), "ops" if ops else "none"
    new = dsl.parse(content, kind, doc.get("lang") or "fr", repairs)
    _drop_outline_copies(new, repairs)
    blocks = new["blocks"]
    if not blocks:
        return [], "none"
    if not _STRUCTURE.search(content) and not any(b.get("title") for b in blocks):
        # prose with no heading, no tag, no directive (an apology, a mail the user asked for): a chat answer, never
        # a new untitled block
        repairs.append("untagged prose kept in the chat")
        return [], "none"
    old = doc.get("blocks") or []
    old_ids = {b["id"] for b in old}
    tagged = [b for b in blocks if _tag_of(content, b) in old_ids]
    if tagged and len(blocks) < max(2, int(len(old) * 0.6)):
        # « # [b3] Les risques » : the model kept the id of the block it rewrote
        anchor = None
        for b in blocks:
            tid = _tag_of(content, b)
            if tid in old_ids:
                ops.append({"op": "replace", "id": tid, "block": b})
                anchor = tid
            else:
                ops.append({"op": "insert", "after": anchor or _default_after(doc, words), "block": b})
                anchor = "__last__"
        return _resolve_last(ops), "ops"
    if len(blocks) >= max(2, int(len(old) * 0.6)) or not old:
        return [{"op": "rewrite", "doc": new}], "rewrite"
    after = _default_after(doc, words)
    for b in blocks:
        ops.append({"op": "insert", "after": after, "block": b})
        after = "__last__"
    return _resolve_last(ops), "insert"


_CELL = re.compile(r"^(?:b\d{1,4}\s+)?(?:(?:r|row|l|ligne)\s*)?(\d{1,2})\s*[, ]\s*(?:(?:c|col|colonne)\s*)?(\d{1,2})"
                   r"\s*[:=]\s*(.+)$", re.I)  # fmt: skip


def _doc_line(verb: str, rest: str, bid: str | None, body: str, doc: dict, sources: dict | None,
              repairs: list[str]) -> list[dict] | None:
    """The document-only operation lines (docops): ``@append b3`` + text (added at the end of section b3, the rest
    of it untouched), ``@cell b3 2 3 = 120 000`` (one table cell, row 0 = header), ``@read b3`` (inspect first),
    ``@figure after b3 photo.jpg`` (a figure the conversation holds). None: not one of these, read as before."""
    from . import docops

    if re.match(r"read|lis|lire", verb):
        found = re.findall(r"\bb\d{1,4}\b", rest)
        return [{"op": "read", "ids": found}] if found else []
    if verb.startswith("cell"):
        m = _CELL.match(rest.strip())
        if bid and m:
            return [{"op": "cell", "id": bid, "row": int(m.group(1)), "col": int(m.group(2)),
                     "value": m.group(3).strip()}]  # fmt: skip
        # « @cell b4 Toiture = 15 000 », « @cell b4 Toiture | Montant = 15 000 »: the row by its label
        got = docops.cell_by_label(doc, bid, rest) if bid else None
        if isinstance(got, dict):
            return [got]
        repairs.append(got or f"cell line not understood: « {rest[:60]} » (write « @cell b3 <row label> = value »)")
        return []
    if verb.startswith("figure"):
        src = re.sub(r"\b(?:after|apr[èe]s|in|dans)\b|\bb\d{1,4}\b", " ", rest).strip(" :«»\"'")
        inside = bool(bid and re.search(r"\b(?:in|dans)\b", rest, re.I))
        one = {"op": "insert_figure", "source": src, **({"id": bid} if inside else {"after": bid or "end"})}
        got, _, errors = docops.from_json({"ops": [one]}, doc, sources)
        repairs += [f"figure: {e}" for e in errors]
        return got
    if verb == "append" and bid:
        parts = docops._parts_of(body, doc, repairs)
        if not parts:
            repairs.append(f"append to {bid} without content ignored")
            return []
        return [{"op": "append", "id": bid, "parts": parts}]
    return None


def _target_ops(content: str, doc: dict, words: str, target: str, repairs: list[str]) -> tuple[list[dict], str]:
    """« Demander à Bird » on one block: that block rewritten, never sibling blocks inserted next to it. Operation
    lines the model wrote are read as operations (« @theme night » changes the theme, never becomes slide text;
    « @delete b2 » deletes it), and extra headings are folded into the block (cards on a slide, sub-headings in a
    document section)."""
    kind = doc.get("kind") or "deck"
    base = doc["blocks"][_index(doc, target)]
    doc_ops: list[dict] = []
    body: list[str] = []
    deleted = False
    for ln in content.split("\n"):
        m = _is_op_line(ln)
        if not m:
            body.append(ln)
            continue
        verb, rest = _verb(m.group("verb")), m.group("rest").strip()
        found = re.findall(r"\bb\d{1,3}\b", rest)
        if verb == "theme" and rest:
            doc_ops.append({"op": "theme", "theme": rest.split()[0]})
        elif verb in ("title", "subtitle") and rest:
            doc_ops.append({"op": "meta", verb: rest.strip("\"'«» ")})
        elif verb == "delete":
            doc_ops += [{"op": "delete", "id": x} for x in (found or [target])]
            deleted = deleted or target in (found or [target])
        elif verb == "move":
            after = "start" if re.search(r"d[ée]but|start", rest, re.I) else "end"
            others = [x for x in found if x != target]
            if others:
                after = others[0]
                if re.search(r"\b(?:avant|before)\b", rest, re.I):
                    j = _index(doc, others[0])
                    after = doc["blocks"][j - 1]["id"] if j > 0 else "start"
            doc_ops.append({"op": "move", "id": target, "after": after})
        # @replace / @after lines only announce the block that follows
    text = "\n".join(body)
    blocks = dsl.parse(text, kind, doc.get("lang") or "fr", repairs)["blocks"] if text.strip() else []
    if doc_ops:
        repairs.append(f"target: {len(doc_ops)} operation line(s) read as operations")
    ops = fit(doc_ops, words, doc, repairs)
    if blocks and not deleted:
        ops.insert(0, {"op": "replace", "id": target, "block": _one_block(blocks, base, kind, text, repairs)})
    return (ops, "target") if ops else ([], "none")


def _card_text(b: dict) -> str:
    for p in b.get("parts") or []:
        if p.get("t") == "text" and p.get("text"):
            return str(p["text"])
        if p.get("t") == "list" and p.get("items"):
            return "; ".join(str(x).strip() for x in p["items"] if str(x).strip())
    return ""


def _one_block(blocks: list[dict], base: dict, kind: str, text: str, repairs: list[str]) -> dict:
    """The one block a targeted answer gives: several headings (« # Pourquoi », « # Observé », « # À décider »
    written for « en 3 blocs ») become the cards of that slide (a section's sub-headings in a document)."""
    if len(blocks) == 1:
        return blocks[0]
    head = blocks[0]
    same = _fold(head.get("title")) == _fold(base.get("title")) or _tag_of(text, head) == base.get("id")
    rest = blocks[1:] if same else blocks
    out = {"title": (head.get("title") if same else base.get("title")) or "", "notes": head.get("notes") or "",
           "parts": list(head.get("parts") or []) if same else []}  # fmt: skip
    if head.get("layout") and same:
        out["layout"] = head["layout"]
    items = [{"title": dsl._cut(b.get("title") or "", 80), "text": dsl._cut(_card_text(b), 300)} for b in rest]
    if kind == "deck" and 2 <= len(items) <= 6 and all(i["title"] or i["text"] for i in items):
        out["parts"] = [p for p in out["parts"] if p.get("t") not in ("list", "cards")]
        out["parts"].append({"t": "cards", "items": items})
        out.pop("layout", None)
        repairs.append(f"target: {len(rest)} extra headings folded into cards")
    else:
        for b in rest:
            if b.get("title"):
                out["parts"].append({"t": "heading", "level": 2, "text": b["title"]})
            out["parts"] += list(b.get("parts") or [])
        repairs.append(f"target: {len(rest)} extra blocks merged into the block")
    out["parts"] = out["parts"][: dsl.MAX_PARTS]
    return out


_ADD_ASK = re.compile(r"\b(?:ajoute[rz]?|rajoute[rz]?|ins[èe]re[rz]?|add|insert|append)\b", re.I)
_CHANGE_ASK = re.compile(
    r"\b(?:remplace[rz]?|modifie[rz]?|change[rz]?|reformule[rz]?|r[ée][ée]cri[st]|retravaille[rz]?|am[ée]liore[rz]?|"
    r"corrige[rz]?|compl[èe]te[rz]?|enrichi[st]|d[ée]veloppe[rz]?|replace|change|rewrite|improve|fix|expand|"
    r"mets? [àa] jour|update)\b",
    re.I,
)
_SHORT_ASK = re.compile(r"\b(?:raccourci[srt]?|r[ée]dui[st]|all[èe]ge[rz]?|condense[rz]?|r[ée]sume[rz]?|simplifie[rz]?|"
                        r"plus (?:court|concis|bref|simple)e?s?|moins (?:long|de texte)|shorter|shorten|trim|"
                        r"simplify)\b", re.I)  # fmt: skip


def _size(block: dict) -> int:
    return len(dsl.block_dsl(block, ids=False))


def fit(ops: list[dict], words: str, doc: dict, repairs: list[str]) -> list[dict]:
    """The operations the user's words asked for, the others set aside: a 4B model tends to copy the format's
    examples (a delete nobody asked for, a replace next to the slide it was asked to add). Without the user's words
    (tests, internal calls) nothing is set aside."""
    w = words or ""
    if not w.strip():
        return ops
    add, change, short = bool(_ADD_ASK.search(w)), bool(_CHANGE_ASK.search(w)), bool(_SHORT_ASK.search(w))
    out = []
    for op in ops:
        kind = op.get("op")
        if kind == "delete" and not _DELETE.search(w):
            repairs.append(f"delete of {op.get('id')} not asked: ignored")
            continue
        if kind == "theme" and not _THEME_WORD.search(w):
            repairs.append("theme not asked: ignored")
            continue
        if kind == "move" and not _MOVE.search(w) and not _SWAP.search(w):
            repairs.append(f"move of {op.get('id')} not asked: ignored")
            continue
        if kind == "replace" and add and not change and not short and any(o.get("op") == "insert" for o in ops):
            repairs.append(f"replace of {op.get('id')} next to the block asked for: ignored")
            continue
        if kind == "insert" and short and not add:
            repairs.append("insert on a shortening ask: ignored")
            continue
        if kind == "insert" and not add:
            same = _same_title(doc, op.get("block") or {})
            if same is not None and same[1] == "block" and not any(o.get("op") == "replace" and o.get("id") == same[0]
                                                                   for o in ops):  # fmt: skip
                # « passe tout le document dans un ton plus formel »: a section written again under its own title is
                # that section's new text, never a second copy of it (live 10/12/2026: 7 → 9 sections)
                repairs.append(f"insert of an existing section on a non-add ask: replace of {same[0]}")
                op = {"op": "replace", "id": same[0], "block": op["block"]}
            elif same is not None and not _moved_out(ops, same[0], op.get("block") or {}):
                repairs.append(f"insert repeating a title of {same[0]} on a non-add ask: ignored")
                continue
        if kind == "replace" and short and not add:
            j = _index(doc, op.get("id"))
            if j >= 0 and _size(op["block"]) > _size(doc["blocks"][j]):
                repairs.append(f"replace of {op.get('id')} longer than the original on a shortening ask: ignored")
                continue
        out.append(op)
    return out


def _moved_out(ops: list[dict], bid: str, block: dict) -> bool:
    """The same turn rewrites ``bid`` without the sub-heading the new block is titled after: the sub-part is made a
    section of its own (« fais de la sous-partie Méthode une section à part »), never a copy."""
    title = _fold(block.get("title") or "")
    for o in ops:
        if o.get("op") == "replace" and o.get("id") == bid:
            parts = (o.get("block") or {}).get("parts") or []
            return not any(p.get("t") == "heading" and _fold(p.get("text") or "") == title for p in parts)
    return False


def _same_title(doc: dict, block: dict) -> tuple[str, str] | None:
    """(id, 'block' | 'heading') of the existing block whose title — or one of whose sub-headings — is the new
    block's title (folded), or None."""
    title = _fold(block.get("title") or "")
    if not title:
        return None
    for b in doc.get("blocks") or []:
        if _fold(b.get("title") or "") == title:
            return str(b.get("id")), "block"
    for b in doc.get("blocks") or []:
        if any(p.get("t") == "heading" and _fold(p.get("text") or "") == title for p in b.get("parts") or []):
            return str(b.get("id")), "heading"
    return None


_OUTLINE_ITEM = re.compile(r"^\s*\[\s*b\d{1,4}\s*\]\s")


def _drop_outline_copies(new: dict, repairs: list[str]) -> None:
    """A list made of the outline's lines (« [b1] Introduction », « [b2] Le marché… »): the 4B copied the outline
    it was shown into the slide it added (seen live). Such a list is not content: it is removed."""
    for b in new.get("blocks") or []:
        keep = []
        for p in b.get("parts") or []:
            items = p.get("items") or [] if p.get("t") == "list" else []
            if len(items) >= 2 and sum(1 for x in items if _OUTLINE_ITEM.match(str(x))) >= max(2, len(items) // 2):
                repairs.append(f"outline copied into '{b.get('title') or ''}': removed")
                continue
            keep.append(p)
        b["parts"] = keep


def _tag_of(content: str, block: dict) -> str | None:
    """The id tag the model left on this block's heading (the parser keeps it as the block id)."""
    return block.get("id") if re.search(rf"\[\s*{re.escape(str(block.get('id')))}\s*\]", content) else None


def _resolve_last(ops: list[dict]) -> list[dict]:
    """``after: '__last__'`` (right after the block inserted just before) is resolved when applied: see apply_all."""
    return ops


def apply_all(doc: dict, ops: list[dict]) -> tuple[dict, list[str], list[str]]:
    """``apply`` plus the two harness-only operations: 'rewrite' (a new version of the whole document, keeping
    the theme, the media and the ids of blocks whose title did not change) and inserts chained with '__last__'."""
    cur = dsl.clone(doc)
    done_all, failed_all = [], []
    last = None
    for op in ops:
        if op.get("op") == "rewrite":
            cur = rewrite(cur, op["doc"])
            done_all.append("rewrite")
            continue
        if op.get("after") == "__last__":
            op = {**op, "after": last or "end"}
        cur, done, failed = apply(cur, [op])
        done_all += done
        failed_all += failed
        if done and op.get("op") == "insert":
            last = done[-1].split()[-1]
        elif done and op.get("op") == "replace":
            last = op.get("id")
    from .citations import refresh

    refresh(cur, doc)  # markers, footers and the Sources slide stay true after the change
    return cur, done_all, failed_all


def rewrite(old: dict, new: dict) -> dict:
    """The new text of the whole document as the next version: the theme, subtitle and pictures already chosen
    are kept unless the model changed them, and a block keeps its id when its title is the same."""
    out = dsl.clone(old)
    out["title"] = new.get("title") or old.get("title") or ""
    out["subtitle"] = new.get("subtitle") or old.get("subtitle") or ""
    if old.get("kind") == "sheet" and new.get("kind") == "sheet":
        # a sheet is its columns and rows: the new ones are the version (live 04/12/2026: they were dropped, and
        # the « new version » was the empty base)
        sh = new.get("sheet") or {}
        out["sheet"] = {"columns": list(sh.get("columns") or []), "rows": [list(r) for r in sh.get("rows") or []]}
        out.pop("blocks", None)
        return out
    out["theme"] = new.get("theme") or old.get("theme")
    if new.get("footnotes"):
        out["footnotes"] = new["footnotes"]
    if new.get("cover"):
        keep = (old.get("cover") or {}) if (old.get("cover") or {}).get("query") == new["cover"].get("query") else {}
        out["cover"] = {**new["cover"], **({"media": keep["media"]} if keep.get("media") else {})}
    by_title = {re.sub(r"\W+", " ", (b.get("title") or "").lower()).strip(): b for b in old.get("blocks") or []}
    blocks = []
    used: set[str] = set()
    for b in new.get("blocks") or []:
        key = re.sub(r"\W+", " ", (b.get("title") or "").lower()).strip()
        prev = by_title.get(key)
        nb = {"id": "", "title": b.get("title") or "", "parts": b.get("parts") or [], "notes": b.get("notes") or ""}
        if b.get("layout"):
            nb["layout"] = b["layout"]
        if prev and prev["id"] not in used:
            nb["id"] = prev["id"]
            used.add(prev["id"])
            _carry_sources(prev, nb)
            # the picture already found for this block stays (same query), so a rewrite does not search again
            old_img = next((p for p in prev.get("parts") or [] if p.get("t") == "image" and p.get("media")), None)
            for p in nb["parts"]:
                if p.get("t") == "image" and old_img and p.get("query") == old_img.get("query"):
                    p["media"] = old_img["media"]
        blocks.append(nb)
    nxt = max([int(old.get("_next") or 1)] + [int(b["id"][1:]) + 1 for b in old.get("blocks") or []])
    for nb in blocks:
        if not nb["id"]:
            nb["id"], nxt = f"b{nxt}", nxt + 1
    out["blocks"], out["_next"] = blocks, nxt
    return out
