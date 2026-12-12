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
BUDGET = 13_000  # characters of article given to the agent (its whole result stays under max_result_chars)
SECTION_MIN, SECTION_MAX = 400, 2_400  # one top-level section's room (a long « Politique » never eats the others')
SUB_MIN = 200  # a subsection's opening sentence or two
# the sections that are lists of links, references or election tables, never material for a text
_SKIP = re.compile(
    r"^(?:notes?(?:\s+et\s+r[ée]f[ée]rences)?|r[ée]f[ée]rences?|voir\s+aussi|liens?\s+externes?|bibliographie|"
    r"articles?\s+connexes|annexes?|sources?|see\s+also|external\s+links|further\s+reading|bibliography|"
    r"notes\s+and\s+references|footnotes|citations|galerie|gallery|filmographie|discographie|pour\s+approfondir|"
    r"liste\s+des\s+maires|[ée]lections?\s+\w+|list\s+of\s+mayors)$",
    re.I,
)
_HEAD = re.compile(r"^(={2,6})\s*(.+?)\s*={2,6}\s*$", re.M)
# what may stand before a « . » that ends no sentence: an initial (« J. Robert »), a title or a usual abbreviation
_ABBR = re.compile(r"(?:^|[\s('’])(?:[A-ZÀ-Ý]|M|MM|Mme|Mgr|Dr|St|Ste|av|apr|J\.-C|cf|vol|éd|dir|p|env|hab)$")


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
    titled ''). Every deeper heading is a subsection of its section (« Domaine national de Saint-Cloud » under
    « Lieux et monuments » is named, never lost in its parent's text)."""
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
        else:
            sub = [title, ""]
            out[-1]["subs"].append(sub)
        pos = m.end()
    tail = text[pos:].strip()
    if sub is not None:
        sub[1] = (sub[1] + "\n" + tail).strip()
    else:
        out[-1]["lead"] = (out[-1]["lead"] + "\n" + tail).strip()
    for s in out:
        s["subs"] = [x for x in s["subs"] if x[1].strip() and not _SKIP.match(x[0])]
    return [s for s in out if (s["title"] == "" or not _SKIP.match(s["title"])) and (s["lead"] or s["subs"])]


def cut(text: str, n: int) -> str:
    """The first ``n`` characters of ``text`` ending on a sentence (never mid-word); '' when nothing fits."""
    t = " ".join(str(text or "").split())
    if len(t) <= n:
        return t
    head = t[:n]
    # a « . » after an initial or an abbreviation is no sentence end (review 12/12/2026, live: « la mairie … a été
    # conçue par l'architecte J. » cut before « Robert »; « av. J.-C. »)
    ends = [m.start() for m in re.finditer(r"[.!?](?= )", head) if m.group() != "." or not _ABBR.search(head[: m.start()])]
    end = max(ends[-1] if ends else -1, head.rfind(" ; "))
    return head[: end + 1].strip() if end >= n // 3 else head.rsplit(" ", 1)[0] + " …"


_FORMAT = set("""brief document presentation powerpoint slides diapositive diapositives fiche word docx illustre
illustree illustrees images photos illustration illustres report rapport genere fais cree creer prepare preparez
redige page pages one single create make write illustrated short history overview about explique explain describe
quoi comment pourquoi dates cles sources source key dates points chiffres deux trois avec ainsi ecris donne
diapos powerpoint pptx table tableau precis complete complet visuel visuelle""".split())


def for_document(text: str, title: str, request: str, *, brief: bool = False) -> str:
    """Reserve room for the specific subtopic. A 200-character excerpt often omits the cause or outcome."""
    from birds.harness.office_media import words

    terms = words(request) - words(title) - _FORMAT
    if not terms:
        return digest(text)
    ranked = []
    for section in tree(text):
        for label, body in [(section["title"], section["lead"]), *section["subs"]]:
            matched = words(label) & terms
            if matched and body:
                # Prefer narrative sections to short captions and lists. No request text enters the extract.
                ranked.append((len(matched), min(len(body), 3200), label, body))
    if not ranked:
        return digest(text)
    ranked.sort(key=lambda t: t[:2], reverse=True)
    focused = "\n".join(f"## {label}\n{cut(body, 2900)}" for _, _, label, body in ranked[:2])
    if brief:
        return focused[:6000]  # the entity summary and Wikidata facts already supply general context
    room = BUDGET - len(focused) - 1
    return (focused + "\n" + digest(text, budget=max(0, room)))[:BUDGET]


def digest(text: str, budget: int = BUDGET) -> str:
    """The article within ``budget`` characters: every top-level section gets its share (its lead, then each
    subsection's opening sentences, named), so history, geography, economy and heritage all come through."""
    secs = [s for s in tree(text) if s["title"]]  # the introduction is already the card's summary
    if not secs:
        return ""
    # a section's room grows with what it holds (square root: « Culture et patrimoine » more than « Toponymie »)
    size = [len(s["lead"]) + sum(len(b) for _, b in s["subs"]) for s in secs]
    total = sum(x**0.5 for x in size) or 1.0
    lines = []
    for s, n in zip(secs, size, strict=True):
        room = int(max(SECTION_MIN, min(SECTION_MAX, budget * n**0.5 / total)))
        parts = []
        if s["lead"]:
            lead = cut(s["lead"], room if not s["subs"] else max(SUB_MIN, room // (len(s["subs"]) + 1)))
            if lead:
                parts.append(lead)
                room -= len(lead)
        subs = list(s["subs"])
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
