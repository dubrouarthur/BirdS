"""The whole Wikipedia article of a lookup_entity card, by sections, as material for a document.

« Crée un document sur la ville de Saint-Cloud » (owner's production report, 11/12/2026): the card gave three
sentences and four Wikidata facts, and the document had 93 words. When the agent asks for the article (its own
argument ``article: true``, agentfirst.adapt), the card's result also carries the article's main sections (history,
geography, economy, heritage, transport…) in its own words, each cut at a sentence end, within a budget: the agent
writes from them and cites the same source. The plain text comes from the Action API (``prop=extracts``,
``explaintext``), the article Wikipedia publishes under CC BY-SA 4.0. Nothing is summarised or rewritten here.
"""

from __future__ import annotations

import re

from . import http

WP_API = "https://{lang}.wikipedia.org/w/api.php"
BUDGET = 12_000  # characters of article given to the agent (its whole result stays under max_result_chars)
PER_SECTION = 1_600  # one top-level section at most (a long « Politique » never eats the others' room)
SUB_MIN = 220  # a subsection shorter than this is kept whole when it fits
# the sections that are lists of links, references or election tables, never material for a text
_SKIP = re.compile(
    r"^(?:notes?(?:\s+et\s+r[ée]f[ée]rences)?|r[ée]f[ée]rences?|voir\s+aussi|liens?\s+externes?|bibliographie|"
    r"articles?\s+connexes|annexes?|sources?|see\s+also|external\s+links|further\s+reading|bibliography|"
    r"notes\s+and\s+references|footnotes|citations|galerie|gallery|filmographie|discographie)$",
    re.I,
)
_HEAD = re.compile(r"^(={2,6})\s*(.+?)\s*={2,6}\s*$", re.M)


def fetch(ctx, title: str, lang: str) -> str:
    """The article's plain text with « == Section == » markers; '' when Wikipedia gives none."""
    data = http.get(ctx, http.url(WP_API.format(lang=lang), {
        "action": "query", "format": "json", "formatversion": "2", "prop": "extracts", "explaintext": 1,
        "exsectionformat": "wiki", "redirects": 1, "titles": title.strip()}), retry=False)  # fmt: skip
    pages = ((data or {}).get("query") or {}).get("pages") if isinstance(data, dict) else None
    page = next((p for p in pages or [] if isinstance(p, dict) and not p.get("missing")), None)
    return str((page or {}).get("extract") or "")


def tree(text: str) -> list[dict]:
    """[{'title', 'lead', 'subs': [(title, text)]}] of the top-level sections, in order (the introduction first,
    titled ''). Deeper headings fold into their level-3 parent."""
    out: list[dict] = [{"title": "", "lead": "", "subs": []}]
    pos = 0
    sub: list | None = None
    for m in _HEAD.finditer(text):
        body = text[pos : m.start()].strip()
        if sub is not None:
            sub[1] = (sub[1] + "\n" + body).strip()
        else:
            out[-1]["lead"] = (out[-1]["lead"] + "\n" + body).strip()
        level, title = len(m.group(1)), m.group(2).strip()
        if level == 2:
            out.append({"title": title, "lead": "", "subs": []})
            sub = None
        elif level == 3:
            sub = [title, ""]
            out[-1]["subs"].append(sub)
        # level 4 and deeper: their text joins the level-3 subsection (or the section) above
        pos = m.end()
    tail = text[pos:].strip()
    if sub is not None:
        sub[1] = (sub[1] + "\n" + tail).strip()
    else:
        out[-1]["lead"] = (out[-1]["lead"] + "\n" + tail).strip()
    return [s for s in out if (s["title"] == "" or not _SKIP.match(s["title"])) and (s["lead"] or s["subs"])]


def cut(text: str, n: int) -> str:
    """The first ``n`` characters of ``text`` ending on a sentence (never mid-word); '' when nothing fits."""
    t = " ".join(str(text or "").split())
    if len(t) <= n:
        return t
    head = t[:n]
    end = max(head.rfind(". "), head.rfind(" ; "), head.rfind("! "), head.rfind("? "))
    return head[: end + 1].strip() if end >= n // 3 else head.rsplit(" ", 1)[0] + " …"


def digest(text: str, budget: int = BUDGET) -> str:
    """The article within ``budget`` characters: every top-level section gets its share (its lead, then each
    subsection's opening sentences, named), so history, geography, economy and heritage all come through."""
    secs = [s for s in tree(text) if s["title"]]  # the introduction is already the card's summary
    if not secs:
        return ""
    share = max(500, min(PER_SECTION, budget // len(secs)))
    lines = []
    for s in secs:
        room = share
        parts = []
        if s["lead"]:
            lead = cut(s["lead"], room if not s["subs"] else max(SUB_MIN, room // (len(s["subs"]) + 1)))
            if lead:
                parts.append(lead)
                room -= len(lead)
        subs = [(t, b) for t, b in s["subs"] if b.strip()]
        for i, (t, b) in enumerate(subs):
            if room < 80:
                break
            each = max(SUB_MIN, room // (len(subs) - i))
            piece = cut(b, min(each, room) - len(t) - 3)
            if piece:
                parts.append(f"{t} : {piece}")
                room -= len(piece) + len(t) + 3
        if parts:
            lines.append(f"## {s['title']}\n" + "\n".join(parts))
    out = "\n".join(lines)
    return out[:budget]
