"""A document the agent wrote with make_document, completed from what its tools returned (never from its text).

Owner's production report, 11/12/2026 (« oulah n'importe quoi »): the Insee chart of the turn stayed in the chat,
the document's « Sources » was a line the model wrote, a figure of no tool (« code INSEE : 92069 ») went in.
Measured before: docs/measures/doc-turn-quality-2026-12-11.md. canvas_web._adopt calls ``complete`` on the
document converted from the call:

- **figures**: every sentence, point or row of the model's text whose figure no tool result of the turn (nor the
  person's words) carries is dropped, as the canvas pipeline does (progressive.check_figures); a rounding of a
  figure a tool gave (« près de 30 000 ») is the same figure;
- **charts**: each chart the turn's tools made (get_statistics, make_chart from real figures) goes into the section
  the model named in its ``chart`` field (docturn.py), as a native chart part with its caption, source and licence
  (dsl « chart », drawn in the canvas, exported in the .docx and the PDF). A chart the model did not place stays
  in: in the section that speaks of its subject, else a section of its own (a safety net, said in the repairs);
- **sources**: the « [n] » the model wrote become footnotes numbered from the turn's real sources (citations.py);
  a « Sources » section the model wrote is rebuilt as a list of those sources (title, site, licence), never its
  prose; a document that cites nothing gets that list once;
- **next steps**: the follow-ups the model proposed in its call (docturn.next_steps), validated, become the chips.
"""

from __future__ import annotations

import json
import math
import re

from . import citations, dsl

_SOURCES = re.compile(r"^\s*(?:sources?|r[ée]f[ée]rences?|bibliograph(?:ie|y)|sources\s+et\s+r[ée]f[ée]rences)"
                      r"\s*(?:\((?:suite|cont(?:inued|\.)?)\))?\s*:?\s*$", re.I)  # fmt: skip
_WORD = re.compile(r"[a-zà-ÿ]{5,}", re.I)
_STOP = {"evolution", "évolution", "depuis", "entre", "population", "graphique", "chart", "about", "selon"}
TITLE = {"fr": "En chiffres", "en": "Key figures"}
LICENCES = (("wikipedia.org", "CC BY-SA 4.0"), ("wikidata.org", "CC0"), ("insee.fr", "Licence Ouverte 2.0"),
            ("europa.eu", "CC BY 4.0"), ("worldbank.org", "CC BY 4.0"))  # fmt: skip


def complete(doc: dict, run, lang: str, repairs: list[str], words: str = "", open_canvas: dict | None = None) -> dict:
    """``doc`` (kind doc, made from the turn's make_document call) completed in place; returns what the caller
    keeps on the canvas entry: {'next': chips, 'charts': placed}. ``open_canvas``: the deliverable open in the
    canvas, whose figures came from earlier turns (a whole document written again keeps them)."""
    if doc.get("kind") != "doc":
        return {}
    step = next((s for s in reversed(getattr(run, "steps", []) or []) if s.tool == "make_document" and not s.error
                 and isinstance(s.arguments, dict)), None)  # fmt: skip
    if step is None:
        return {}
    lg = "en" if lang == "en" else "fr"
    results = tool_texts(run)
    known = [words, *said_before(run)]
    if isinstance(open_canvas, dict) and isinstance(open_canvas.get("doc"), dict):
        known.append(json.dumps(open_canvas["doc"].get("blocks") or [], ensure_ascii=False))
    dropped = check(doc, "\n".join(known), results, run)
    if dropped:
        repairs.append(f"{dropped} sentence(s) or point(s) with a figure no tool gave removed")
    from . import templates

    tid = templates.pick(doc.get("template"), words, str(doc.get("title") or ""))[0]
    if (templates.TEMPLATES.get(tid) or templates.TEMPLATES[templates.DEFAULT]).letter:
        # a letter stays a letter (review 12/12/2026: a « Sources » section was added under « Je vous prie
        # d'agréer… »): no chart nor list of sources put into it; its figures are still checked above
        placed: list[str] = []
    else:
        placed = place_charts(doc, step.arguments, run, lg, repairs)
        sources(doc, run, lg, repairs)
    out: dict = {"charts": placed}
    nxt = (getattr(step, "info", None) or {}).get("next")
    if isinstance(nxt, list) and nxt:
        out["next"] = [x for x in nxt if isinstance(x, dict) and x.get("label") and x.get("prompt")][:3]
    return out


def tool_texts(run) -> list[str]:
    """What the tools of the turn gave the model (the tool messages of the run), the sources of its figures."""
    out = []
    for m in getattr(run, "messages", None) or []:
        if isinstance(m, dict) and m.get("role") == "tool" and isinstance(m.get("content"), str):
            out.append(m["content"])
    return out


def _rounded(values: set[float]) -> set[float]:
    """A figure a tool gave, rounded as a writer rounds it (« près de 30 000 » for 29 855): 2 and 3 significant
    digits, for values of 100 and more."""
    out = set()
    for v in values:
        if abs(v) >= 100:
            for digits in (2, 3):
                k = digits - 1 - int(math.floor(math.log10(abs(v))))
                out.add(round(round(v, k), 6))
    return out


def researched(run) -> bool:
    """The turn looked its subject up: a real source cited, or a series of open data drawn. A document written
    from the conversation or the person's words alone (a recipe, a letter, a training plan) is never checked here,
    as before this module (review 12/12/2026: « 250 g de farine » and a whole « Préparation » dropped from a recipe,
    because make_document's own result and the harness's notes counted as tool results)."""
    if any(str(u).startswith(("https://", "http://")) for u in getattr(run, "sources", None) or []):
        return True
    return any(isinstance(c, dict) and c.get("source") == "data" for c in getattr(run, "charts", None) or [])


def said_before(run) -> list[str]:
    """The conversation's own words: every message of the person, and Bird's answers of the earlier turns (checked
    when they were given; their tool results are not in the history) — never a draft of this turn. Review
    12/12/2026: « mets-le dans un document » after « Lyon compte 522 250 habitants (Insee) » lost every figure."""
    msgs = [m for m in getattr(run, "messages", None) or [] if isinstance(m, dict)]
    first_tool = next((i for i, m in enumerate(msgs) if m.get("role") == "tool"), len(msgs))
    turn_at = max((i for i, m in enumerate(msgs[:first_tool]) if m.get("role") == "user"), default=-1)
    return [m["content"] for i, m in enumerate(msgs) if isinstance(m.get("content"), str) and
            (m.get("role") == "user" or (m.get("role") == "assistant" and i < turn_at))]  # fmt: skip


def check(doc: dict, words: str, results: list[str], run) -> int:
    """The model's figures against the turn's: progressive.check_figures on every block (the harness's chart
    parts are never checked: their origin says where they come from). Only on a turn that looked its subject up
    (``researched``); ``words``: the person's words, the earlier answers and the open deliverable (``complete``)."""
    if not results or not researched(run):
        return 0
    from birds.harness import crew_checks as cc

    from .progressive import check_figures

    series = [" ".join(" ".join(str(x) for x in r) for r in c.get("rows") or [] if isinstance(r, list))
              for c in getattr(run, "charts", None) or [] if isinstance(c, dict) and c.get("source") != "model"]
    allowed = cc.allowed_figures(words, *results, *series)
    allowed |= _rounded(allowed)
    allowed |= cc.derived_figures(words)  # a total or a growth of the person's own table (progressive.check)
    return sum(check_figures(b, allowed, "doc") for b in doc.get("blocks") or [])


def chart_part(spec: dict, lang: str) -> dict | None:
    """A chart of the turn as a document's chart part: the series as the tool returned it, its source and licence,
    origin « statistics » for open data (figures.HARNESS: never re-checked), « insert » for the person's figures."""
    from . import inserts

    if not isinstance(spec, dict) or spec.get("source") == "model":
        return None  # a chart of the model's own figures is flagged in the chat, never put in a file
    part = inserts.chart_part(spec)
    if part is None:
        return None
    part["origin"] = "statistics" if spec.get("source") == "data" else "insert"
    if spec.get("zero") is True:  # a stock or a count: from zero in every renderer (chartsense.look)
        from birds.harness import chartsense

        part["look"] = chartsense.look({**part, "look": {**(part.get("look") or {}), "zero": True}})
    try:
        return dsl._part_ok(part)
    except (dsl.Invalid, KeyError, TypeError, ValueError):
        return None


def _words(text: str) -> set[str]:
    return {w.casefold() for w in _WORD.findall(str(text or ""))} - _STOP


def place_charts(doc: dict, args: dict, run, lang: str, repairs: list[str]) -> list[str]:
    """The turn's charts into the document: where the model said (a section's ``chart``), else in the section
    that speaks of the chart's subject, else in a section of their own. Returns the ids placed."""
    charts = {str(c.get("id")): c for c in getattr(run, "charts", None) or [] if isinstance(c, dict) and c.get("id")}
    if not charts:
        return []
    blocks = doc.get("blocks") or []
    by_title = {str(b.get("title") or "").strip().casefold(): b for b in blocks}
    placed: list[str] = []

    def put(b: dict, cid: str) -> bool:
        part = chart_part(charts[cid], lang)
        if part is None:
            return False
        parts = b.setdefault("parts", [])
        at = next((k + 1 for k, p in enumerate(parts) if p.get("t") == "text"), len(parts))
        parts.insert(min(at, dsl.MAX_PARTS - 1), part)
        del parts[dsl.MAX_PARTS :]
        placed.append(cid)
        return True

    for s in args.get("sections") or []:
        if not isinstance(s, dict):
            continue
        cid = str(s.get("chart") or "").strip()
        b = by_title.get(dsl._cut(str(s.get("heading") or ""), dsl.MAX_TITLE).strip().casefold())
        if cid in charts and cid not in placed and b is not None:
            put(b, cid)
    for cid, spec in charts.items():
        if cid in placed or spec.get("source") == "model":
            continue
        topic = _words(spec.get("title")) | _words(" ".join(str(c) for c in (spec.get("columns") or [])[1:]))
        # what the chart measures first (« Population » of « Population, Lyon (…) », « chômage » of « Taux de
        # chômage, France »), then its places and series: a « Histoire de Saint-Cloud » never takes the population
        # chart from « Population » (review 12/12/2026)
        what = {w.casefold() for w in _WORD.findall(str(spec.get("title") or "").split(",")[0])} - {
            "evolution", "évolution", "graphique", "chart", "depuis", "entre", "selon", "about"}  # fmt: skip

        def heads(b: dict) -> set[str]:
            return {w.casefold() for w in _WORD.findall(str(b.get("title") or ""))}

        body = [b for b in blocks if not _SOURCES.match(str(b.get("title") or ""))]
        best = next((b for b in body if heads(b) & what), None) or next((b for b in body if heads(b) & topic), None)
        if best is None:
            if len(blocks) >= dsl.MAX_BLOCKS:
                continue
            best = {"id": dsl.new_id(doc), "title": TITLE[lang], "parts": [], "notes": ""}
            at = next((i for i, b in enumerate(blocks) if _SOURCES.match(str(b.get("title") or ""))), len(blocks))
            blocks.insert(at, best)
        if put(best, cid):
            repairs.append(f"chart {cid} of the turn placed in « {best.get('title')} » (not named by the model)")
    return placed


# ------------------------------------------------------------------ the turn's sources


def turn_sources(run) -> list[dict]:
    """The turn's sources, numbered as the tools gave them to the model (« Source à citer : [n] »): {n, url,
    title, licence}. Titles from the tools themselves (a card's title, a page's, a series' dataset)."""
    titles: dict[str, str] = {str(u): str(t) for u, t in (getattr(run, "source_titles", None) or {}).items() if t}
    lic: dict[str, str] = {}
    for s in getattr(run, "steps", []) or []:
        info = getattr(s, "info", None) or {}
        w = info.get("widget") if isinstance(info.get("widget"), dict) else None
        if w and w.get("url"):
            titles.setdefault(str(w["url"]), str(w.get("title") or ""))
            if isinstance(w.get("license"), dict) and w["license"].get("label"):
                lic.setdefault(str(w["url"]), str(w["license"]["label"]))
        src = w.get("source") if w and isinstance(w.get("source"), dict) else None
        if src and src.get("url"):  # a card of open data (a commune, a company…): what it shows, then its provider
            first = (w.get("communes") or [{}])[0] if isinstance(w.get("communes"), list) else {}
            what = str(w.get("title") or w.get("name") or (first or {}).get("name") or "")
            titles.setdefault(str(src["url"]), " — ".join(x for x in (what, str(src.get("label") or "")) if x))
            if isinstance(w.get("license"), dict) and w["license"].get("label"):
                lic.setdefault(str(src["url"]), str(w["license"]["label"]))
        page = info.get("page") if isinstance(info.get("page"), dict) else None
        if page and page.get("url") and page.get("title"):
            titles.setdefault(str(page["url"]), str(page["title"]))
    for c in getattr(run, "charts", None) or []:
        src = c.get("data_source") if isinstance(c, dict) else None
        if isinstance(src, dict) and src.get("url"):
            name = " ".join(x for x in (str(src.get("label") or ""), str(src.get("dataset") or "")) if x)
            titles.setdefault(str(src["url"]), f"{name} — {c.get('title') or ''}".strip(" —"))
            if src.get("license"):
                lic.setdefault(str(src["url"]), str(src["license"]))
    out = []
    for n, url in enumerate(getattr(run, "sources", None) or [], 1):
        u = str(url)
        if not u.startswith(("https://", "http://")):
            continue
        host = citations.domain(u)
        licence = lic.get(u) or next((x for d, x in LICENCES if host.endswith(d)), "")
        out.append({"n": n, "url": u, "title": titles.get(u) or host, "licence": licence})
    return out


def _items(srcs: list[dict], lang: str) -> list[str]:
    out = []
    for s in srcs:
        site, title = citations.site_and_title(s, lang)
        line = title if not site or site.casefold() in title.casefold() else f"{title} — {site}"
        out.append(line + (f" · {s['licence']}" if s.get("licence") else ""))
    return out[: dsl.MAX_ITEMS]


def sources(doc: dict, run, lang: str, repairs: list[str]) -> None:
    """Footnotes from the model's « [n] », numbered from the turn's sources; the model's « Sources » section rebuilt
    from those sources; one list added when the document cites nothing."""
    srcs = turn_sources(run)
    if not srcs:
        return
    cited = citations.attach(doc, srcs, "doc")
    blocks = doc.get("blocks") or []
    listed = [b for b in blocks if _SOURCES.match(str(b.get("title") or ""))]
    for b in listed[1:]:
        blocks.remove(b)
    if listed:
        listed[0]["parts"] = [{"t": "list", "ordered": True, "items": _items(cited or srcs, lang)}]
        repairs.append("the model's « Sources » section rebuilt from the turn's sources")
    elif not cited:
        blocks.append({"id": dsl.new_id(doc), "title": citations.TITLE[lang], "notes": "",
                       "parts": [{"t": "list", "ordered": True, "items": _items(srcs, lang)}]})  # fmt: skip
        repairs.append("a « Sources » section listing the turn's sources added (the text cites none)")
