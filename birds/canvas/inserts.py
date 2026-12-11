"""A chart or a table the conversation already holds, put into the open document or deck by the harness.

« Insère cette courbe dans le document » after a chart was shown: the chart's data is the conversation's own (the
tool's result, drawn in the chat), so the harness places it as it is — row for row, with its unit and its source —
instead of asking the model to copy twenty figures from a memo line (measured: docs/measures/doc-followups-…).
The same for the last table written in an answer. Only a request that says nothing else: a definite or
demonstrative reference (« ce graphique », « le tableau », « this chart ») and, at most, where it goes (« dans le
document », « à la fin », « après la section 2 », « dans la section 3 »). Anything more (« et commente-le », « un
graphique de l'évolution des ventes ») is the model's to write.

Rules as a net, never the only way: with no chart or table in the conversation this module says nothing and the
turn is the model's, which is also told what the conversation holds (``turn.turn_message``).
"""

from __future__ import annotations

import re

from . import dsl, patch

_VERB = (r"(?:ins[èe]re[rz]?|ajoute[rz]?|rajoute[rz]?|mets?|mettre|int[èée]gre[rz]?|place[rz]?|colle[rz]?|inclus|"
         r"incorpore[rz]?|reprends|insert|add|put|include|paste|drop|place)")  # fmt: skip
_DET = r"(?:ce|cet|cette|le|la|ces|les|this|that|the|these|those)"
_CHART = r"(?:graphiques?|graphes?|courbes?|diagrammes?|histogrammes?|camemberts?|charts?|graphs?|plots?|curves?)"
_TABLE = r"(?:tableaux?|tables?)"
_LEAD = (r"(?:ok|okay|oui|et|alors|maintenant|puis|ensuite|super|parfait|merci|please|now|and|then|great|"
         r"peux-tu|tu peux|pourrais-tu|can you|could you|stp|svp)")  # fmt: skip
ASK = re.compile(
    rf"^\W*(?:{_LEAD}[\s,!.]+){{0,3}}{_VERB}(?:-(?:le|la|les|moi))?\s+(?:moi\s+)?(?:aussi\s+|donc\s+|also\s+)?"
    rf"{_DET}\s+(?:derni[eè]re?\s+|last\s+|m[êe]me\s+|same\s+)?(?P<what>{_CHART}|{_TABLE})\b(?P<rest>.*)$",
    re.I | re.S,
)
_ARTIFACT = (r"(?:document|doc|rapport|note|dossier|compte[- ]rendu|pr[ée]sentation|deck|diaporama|diapos?|slides?|"
             r"report|presentation|canevas|canvas)")  # fmt: skip
# where it goes, and the small words around: what is left of the request once these are removed must be nothing
_WHERE = re.compile(
    rf"\b(?:dans|au|à|a|en|sur|vers|into|in|to|at|on|inside)\s+(?:(?:le|la|les|ce|cette|mon|ma|notre|the|this|my|our)\s+)?"
    rf"{_ARTIFACT}\b(?:\s+(?:ouverte?|en cours|actuel(?:le)?|open|current))?|"
    r"\b(?:à|a|at|to)\s+(?:la|the)\s+(?:fin|end)(?:\s+(?:du|de la|of the)\s+\w+)?|\b(?:au|at the)\s+(?:d[ée]but|start|beginning)"
    r"(?:\s+(?:du|de la|of the)\s+\w+)?|\b(?:en|at the)\s+(?:dernier|premier|end|start)\b|"
    rf"\b(?:apr[èe]s|avant|after|before|dans|in|into|inside|à|au sein de)\s+(?:(?:la|le|the)\s+)?{patch._UNIT}"
    r"\s*(?:n°\s*)?\d{1,2}\b|"
    rf"\b(?:apr[èe]s|avant|after|before|dans|in|into)\s+(?:la|le|the)\s+(?:premi[èe]re?|deuxi[èe]me|seconde?|"
    rf"troisi[èe]me|quatri[èe]me|derni[èe]re?|first|second|third|fourth|last)\s+{patch._UNIT}\b|"
    r"\b(?:s'il (?:te|vous) pla[iî]t|stp|svp|please|merci|thanks|aussi|also|too|ici|here|directement|maintenant|now)\b",
    re.I,
)
_INSIDE = re.compile(rf"\b(?:dans|in|into|inside|à|au sein de)\s+(?:(?:la|le|the)\s+)?(?:\w+\s+)?{patch._UNIT}\b", re.I)


_PICTURE = (r"(?:images?|figures?|photos?|illustrations?|visuels?|captures?(?:\s+d'[ée]cran)?|pictures?|pics?|"
            r"screenshots?)")  # fmt: skip
ASK_PICTURE = re.compile(
    rf"^\W*(?:{_LEAD}[\s,!.]+){{0,3}}{_VERB}(?:-(?:le|la|les|moi))?\s+(?:moi\s+)?(?:aussi\s+|donc\s+|also\s+)?"
    rf"(?:{_DET}\s+|l['’]\s*|(?:mon|ma|mes|notre|nos|my|our)\s+)(?:derni[eè]re?\s+|last\s+|m[êe]me\s+|same\s+)?"
    rf"(?P<what>{_PICTURE})\b(?P<rest>.*)$",
    re.I | re.S,
)
_FILE = r"(?P<file>[A-Za-z0-9À-ÿ_][A-Za-z0-9À-ÿ._()+,=@-]{0,119}\.(?:png|jpe?g|webp|gif))"
ASK_FILE = re.compile(
    rf"^\W*(?:{_LEAD}[\s,!.]+){{0,3}}{_VERB}(?:-(?:le|la|les|moi))?\s+(?:moi\s+)?(?:aussi\s+|donc\s+|also\s+)?"
    rf"(?:(?:{_DET}|l')\s*(?:fichier|file|{_PICTURE}|{_CHART})\s+)?[«\"'`]?\s*{_FILE}\s*[»\"'`]?(?P<rest>.*)$",
    re.I | re.S,
)


# the picture the person sent: « la photo jointe », « l'image que je t'ai envoyée », "the image I attached"
_ATTACHED = re.compile(r"\b(?:ci[- ]?jointe?s?|jointe?s?|attached|envoy[ée]e?s?|upload[ée]e?s?|"
                       r"que je (?:t['’]\s*|vous\s+)?ai\s+(?:envoy|partag|joint|transmis|upload|mis)\w*|"
                       r"(?:that\s+|which\s+)?i\s+(?:just\s+)?(?:sent|shared|attached|uploaded)(?:\s+you)?)",
                       re.I)  # fmt: skip
# « après le calendrier », « sous la partie contexte », "below the budget section": a section named by its title
_TITLE_PLACE = re.compile(r"\b(?P<how>apr[èe]s|avant|sous|en dessous d[eu']|au[- ]dessous d[eu']|dans|under|below|"
                          r"after|before|in|into)\s+(?:(?:la|le|les|l['’]|the)\s*)?(?:(?:section|partie|part|"
                          r"chapitre|paragraphe)\s+(?:(?:sur|de|du|des|d['’]|about|on|of)\s+)?(?:(?:la|le|les|l['’]|"
                          r"the)\s*)?)?(?P<title>[\w'’ -]{3,60}?)(?:\s+(?:section|part|partie))?\s*[.!]?\s*$",
                          re.I)  # fmt: skip


def title_place(words: str, doc: dict | None) -> tuple[str, str, re.Match] | None:
    """(« after » | « before » | « inside », block id, the match) when the words place something relative to a section
    named by its title (« après le calendrier »), else None. The place word nearest the end wins: in « l'image jointe
    dans le document après le contexte » the section is « contexte », not « document après le contexte » (live
    10/12/2026: the picture went to the end)."""
    if not isinstance(doc, dict):
        return None
    found, pos = [], 0
    while (m := _TITLE_PLACE.search(words or "", pos)) is not None:
        found.append(m)
        pos = m.start() + 1
    for m in reversed(found):
        want = patch._fold(m.group("title"))
        if not want or len(want) < 3:
            continue
        hits = [b["id"] for b in doc.get("blocks") or [] if want in patch._fold(b.get("title") or "")
                or patch._fold(b.get("title") or "") in want and len(patch._fold(b.get("title") or "")) >= 4]
        if len(hits) != 1:
            continue
        how = m.group("how").lower()
        mode = "before" if how in ("avant", "before") else "inside" if how in ("dans", "in", "into") else "after"
        return mode, hits[0], m
    return None


def ask_picture(words: str, doc: dict | None = None) -> str | None:
    """The file name ('' for « cette image », « la figure », « ma photo », « l'image jointe »: the conversation's
    latest picture) when the words only ask to put a picture OF THE CONVERSATION into the open artifact; None
    otherwise (a picture to search — « une image de tramway » —, a question, a second instruction)."""
    w = (words or "").strip()
    if not w or len(w) > 200 or "?" in w or "\n" in w:
        return None
    m = ASK_FILE.match(w)
    name = m.group("file") if m else ""
    m = m or ASK_PICTURE.match(w)
    if not m:
        return None
    rest = _ATTACHED.sub(" ", m.group("rest"))
    placed = title_place(rest, doc)
    if placed:
        rest = rest[: placed[2].start()]
    rest = _WHERE.sub(" ", rest)
    if re.sub(r"[\s.,;:!]+", "", rest):
        return None  # « … de tramway », « … et commente-la »: a search or more than an insertion
    return name


_THIS_PICTURE = re.compile(rf"\b(?:ce|cet|cette|ces|this|that|these|those)\s+(?:derni[eè]re?\s+|last\s+)?"
                           rf"(?:{_PICTURE}|{_CHART})\b|\.(?:png|jpe?g|webp|gif)\b", re.I)


def points_at_picture(words: str) -> bool:
    """The words point at a picture that exists (« cette image », « ce graphique », « figure-1.png »), whatever
    else they ask: with a picture in the conversation, the model places it (never a web search for « cette image »)."""
    return bool(_THIS_PICTURE.search(words or ""))


def picture_part(pictures: list[dict] | None, name: str = "", made_only: bool = False) -> dict | None:
    """The image part that places a picture of the conversation: the one named, else the latest (``made_only``: only
    one Bird delivered — a run's figure —, never a photo sent with the message)."""
    from . import files as convfiles

    pool = [p for p in pictures or [] if not (made_only and p.get("own"))]
    pic = convfiles.find(name, pool) if name else (pool[0] if pool else None)
    if pic is None or not convfiles.file_name(pic.get("name") or ""):
        return None
    label = convfiles.label_of(pic["name"])
    return {"t": "image", "file": pic["name"], "query": pic["name"][:120], "alt": label[:160], "caption": ""}


def picture_title(part: dict) -> str:
    """The title of the section a picture of the conversation gets (its file name made readable)."""
    from . import files as convfiles

    return convfiles.title_of(part["file"])


def ask(words: str) -> str | None:
    """'chart' or 'table' when the words only ask to put THE chart / table of the conversation into the open
    artifact; None otherwise (a question, another object, a description of a new chart, a second instruction)."""
    w = (words or "").strip()
    if not w or len(w) > 160 or "?" in w or "\n" in w:
        return None
    m = ASK.match(w)
    if not m:
        return None
    rest = _WHERE.sub(" ", m.group("rest"))
    if re.sub(r"[\s.,;:!]+", "", rest):
        return None  # « … de l'évolution des ventes », « … et commente-le »: more than an insertion
    return "table" if re.fullmatch(_TABLE, m.group("what"), re.I) else "chart"


def chart_part(spec) -> dict | None:
    """A chart the browser sent back (the conversation's own, shown the turns before) as a validated chart part."""
    from birds.harness.office_media import chart_spec_ok

    if not chart_spec_ok(spec):
        return None
    from birds.harness import chartsense

    # the figures are checked against the conversation like any chart (figures.check): no ``origin`` from the browser
    src = chartsense.src_of({"data_source": spec.get("data_source")}) if isinstance(spec.get("data_source"), dict) else {}
    if not src and spec.get("source") in ("request", "file"):  # the person's own figures, or their file's
        src = {"label": "user"} if spec["source"] == "request" else {"label": "file"}
    line = chartsense.source_line(src, "fr").split(":", 1)[-1].strip() if src else _source(spec)
    try:
        part = dsl._part_ok({"t": "chart", "type": spec.get("type"), "unit": spec.get("unit") or "",
                             "title": spec.get("title") or "", "columns": spec["columns"],
                             "rows": [[str(r[0]), *r[1:]] for r in spec["rows"]],
                             "source": line[:200], **({"src": src} if src else {})})  # fmt: skip
    except (dsl.Invalid, KeyError, TypeError, ValueError):
        return None
    # inserted as it is (the same figures, the same order): only the layout, the takeaway and the text alternative
    part["look"] = chartsense.look(part)
    if lines := chartsense.headlines(part):
        part["headline"] = lines[0]
    part["alt"] = chartsense.describe(part)[:1200]
    return part


def _source(spec: dict) -> str:
    """The chart's readable source line: an open-data series names its own (``data_source.label``); the chat's
    provenance keywords (« request », « model »…) are not a source to print."""
    src = spec.get("data_source")
    if isinstance(src, dict) and isinstance(src.get("label"), str):
        return src["label"][:200]
    s = spec.get("source")
    return s[:200] if isinstance(s, str) and s not in ("request", "file", "web", "model", "data") else ""


_ROW = re.compile(r"^\s*\|(.+)\|\s*$")
_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")


def tables_in(text: str) -> list[dict]:
    """The Markdown tables of an answer, in order: [{'title', 'rows'}] (title: the heading just above, if any)."""
    out: list[dict] = []
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines) - 1:
        if _ROW.match(lines[i]) and _RULE.match(lines[i + 1]):
            rows = [[c.strip() for c in _ROW.match(lines[i]).group(1).split("|")]]
            j = i + 2
            while j < len(lines) and _ROW.match(lines[j]):
                rows.append([c.strip() for c in _ROW.match(lines[j]).group(1).split("|")])
                j += 1
            head = next((ln for ln in reversed(lines[max(0, i - 3):i]) if ln.strip()), "")
            m = re.match(r"^\s*(?:#{1,4}\s+|\*\*)(.+?)(?:\*\*)?\s*:?\s*$", head)
            width = len(rows[0])
            rows = [r[:width] + [""] * (width - len(r)) for r in rows]
            rows = [[re.sub(r"\*\*|__|`", "", c)[:200] for c in r] for r in rows]
            if len(rows) >= 2 and 2 <= width <= 8:
                out.append({"title": (m.group(1).strip()[:80] if m else ""), "rows": rows[:40]})
            i = j
        else:
            i += 1
    return out


def last_table(messages) -> dict | None:
    """The last table written in the two last answers of the conversation."""
    seen = 0
    for m in reversed(list(messages or [])):
        role = m.get("role") if isinstance(m, dict) else getattr(m, "role", None)
        if role != "assistant":
            continue
        content = m.get("content") if isinstance(m, dict) else getattr(m, "content", "")
        found = tables_in(content if isinstance(content, str) else "")
        if found:
            return found[-1]
        seen += 1
        if seen >= 2:
            break
    return None


def plan(words: str, doc: dict, charts: list[dict] | None, table: dict | None, lang: str = "fr",
         pictures: list[dict] | None = None, chart_turn: int = -1):  # fmt: skip
    """(operations, what, sentence) for an insertion the harness makes itself, or None. ``pictures``: the pictures
    the conversation holds ([{name, turn, own}], the newest first: canvas/files.py); ``chart_turn``: the position
    of the answer that showed the last chart. « Ce graphique » is the latest of the two: the chart Bird drew from
    data, or the figure a run drew on the remote computer."""
    if not isinstance(doc, dict) or doc.get("kind") not in ("deck", "doc"):
        return None
    what = ask(words)
    part = None
    if what is None:
        name = ask_picture(words, doc)
        if name is None:
            return None
        part = picture_part(pictures, name)
        if part is None:
            return None  # no such picture in the conversation: the model's turn (a search, or it says so)
        what = "picture"
    elif what == "chart":
        made = [p for p in pictures or [] if not p.get("own")]
        if made and (not charts or int(made[0].get("turn") or 0) > int(chart_turn if chart_turn is not None else -1)):
            part = picture_part(made)
            what = "picture" if part is not None else what
    fr = lang != "en"
    if what == "picture":
        from . import files as convfiles

        title = convfiles.title_of(part["file"])
    elif what == "chart":
        if not charts:
            return None
        from birds.harness import chartsense

        # its takeaway, text alternative and source line in the document's language (« Source: your figures »)
        part = chartsense.localize(dict(charts[-1]), "fr" if fr else "en")
        title = part.get("title") or ("Graphique" if fr else "Chart")
    else:
        if not table:
            return None
        try:
            part = dsl._part_ok({"t": "table", "rows": table["rows"]})
        except (dsl.Invalid, KeyError, TypeError):
            return None
        title = table.get("title") or ("Tableau" if fr else "Table")
    ids = patch.refs(words, doc)
    inside = doc["kind"] == "doc" and ids and _INSIDE.search(words) and not re.search(
        r"\b(?:apr[èe]s|avant|after|before)\b", words, re.I)  # fmt: skip
    by_title = title_place(words, doc) if not ids else None
    if by_title:  # « après le calendrier », « dans la partie budget »: the section named by its title
        mode, bid, _ = by_title
        ids = [bid]
        inside = doc["kind"] == "doc" and mode == "inside"
    name = {"doc": ("le document", "the document"), "deck": ("la présentation", "the deck")}[doc["kind"]][0 if fr else 1]
    thing = {"chart": ("le graphique", "the chart"), "table": ("le tableau", "the table"),
             "picture": ("l'image", "the picture")}[what][0 if fr else 1]  # fmt: skip
    if inside:
        b = doc["blocks"][patch._index(doc, ids[0])]
        ops = [{"op": "append", "id": ids[0], "part": part}]
        where = f"dans « {b.get('title') or ''} »" if fr else f"in \"{b.get('title') or ''}\""
    else:
        if by_title and by_title[0] == "after":
            after = by_title[1]
        elif by_title:  # before that section
            j = patch._index(doc, by_title[1])
            after = doc["blocks"][j - 1]["id"] if j > 0 else "start"
        else:
            after = patch._default_after(doc, words)
        ops = [{"op": "insert", "after": after, "block": {"title": title, "parts": [part], "notes": ""}}]
        if after == "start":
            where = "au début" if fr else "at the start"
        elif after == "end":
            where = "à la fin" if fr else "at the end"
        else:
            b = doc["blocks"][patch._index(doc, after)]
            where = f"après « {b.get('title') or ''} »" if fr else f"after \"{b.get('title') or ''}\""
    label = f" « {part.get('title')} »" if what == "chart" and part.get("title") and fr else \
        f" \"{part.get('title')}\"" if what == "chart" and part.get("title") else ""  # fmt: skip
    if what == "picture":
        said = (f"J'ai inséré {thing} « {part['file']} » dans {name}, {where} : c'est celle de la conversation." if fr
                else f"I put {thing} \"{part['file']}\" into {name}, {where}: the one from this conversation.")
    elif fr:
        said = (f"J'ai inséré {thing}{label} dans {name}, {where} : ce sont les données de la conversation, "
                "à l'identique.")  # fmt: skip
    else:
        said = f"I put {thing}{label} into {name}, {where}: the conversation's own data, unchanged."
    return ops, what, said


def offer_text(charts: list[dict] | None, table: dict | None, lang: str = "fr") -> str:
    """What the conversation holds, written in the document's own format for a patch the model writes (« ajoute le
    graphique dans la section 2 et commente-le »): the exact block to copy, never figures to recall."""
    bits = []
    if charts:
        bits.append("\n".join(dsl._part_dsl(charts[-1])))
    if table:
        try:
            bits.append("\n".join(dsl._part_dsl(dsl._part_ok({"t": "table", "rows": table["rows"]}))))
        except dsl.Invalid:
            pass
    bits = [b for b in bits if b.strip()]
    if not bits:
        return ""
    head = ("[Conversation] Le graphique ou le tableau montré juste avant, prêt à copier tel quel dans le document "
            "si la demande en parle :" if lang != "en" else
            "[Conversation] The chart or table shown just before, ready to copy as it is into the document if the "
            "request is about it:")  # fmt: skip
    return head + "\n" + "\n\n".join(bits)
