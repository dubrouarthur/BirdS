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


def plan(words: str, doc: dict, charts: list[dict] | None, table: dict | None, lang: str = "fr"):
    """(operations, what, sentence) for an insertion the harness makes itself, or None."""
    if not isinstance(doc, dict) or doc.get("kind") not in ("deck", "doc"):
        return None
    what = ask(words)
    if what is None:
        return None
    fr = lang != "en"
    if what == "chart":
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
    name = {"doc": ("le document", "the document"), "deck": ("la présentation", "the deck")}[doc["kind"]][0 if fr else 1]
    thing = (("le graphique", "the chart") if what == "chart" else ("le tableau", "the table"))[0 if fr else 1]
    if inside:
        b = doc["blocks"][patch._index(doc, ids[0])]
        ops = [{"op": "append", "id": ids[0], "part": part}]
        where = f"dans « {b.get('title') or ''} »" if fr else f"in \"{b.get('title') or ''}\""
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
    if fr:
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
