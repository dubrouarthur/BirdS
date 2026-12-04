"""Numbered sources of a deck or a document: the one place where citations become « [n] » / « [^n] » and a
« Sources » slide or the document's notes.

A writer (the progressive turn today, any research step tomorrow) puts « [k] » after a fact, k being the number of
the page it read in ``sources`` ({"n", "url", "title", "domain", "licence"?}). ``attach`` then:

- folds a subject's Wikidata card into its Wikipédia article (one subject, one source line: « Pays : France [2] »
  was a second source for one trivial line, seen live 04/12/2026);
- numbers the sources by first citation (1, 2, 3 in reading order), drops a citation to a number nobody read and
  never leaves an empty « [ ] »;
- a deck: a slide whose points all cite the same source says it ONCE, in its footer (``block["cite"]``: « Source :
  Wikipédia · CC BY-SA 4.0 »), not « [1] » after every point; a slide that mixes sources keeps its markers, drawn
  as small numbered chips (canvas, .pptx). The last slide « Sources » (``role: "sources"``) lists title, site and
  licence: never a raw address (the renderers link each row from ``doc["sources"]``);
- a document: « [^1] » footnote calls and ``footnotes`` (« Title — Site (licence) » and its ``url``), real Word
  footnotes in the .docx, numbered under the page in the preview.

``doc["sources"]`` keeps the cited ones, renumbered and structured ({n, title, site, domain, licence, url}).
Nothing is invented: a source never cited is not listed.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from . import dsl

CITE = re.compile(r"\[\^?(\d{1,2})\]")
EMPTY = re.compile(r"\s?\[\s*\^?\s*\]")
TITLE = {"fr": "Sources", "en": "Sources"}
_SITES = (("wikipedia.org", "Wikipédia", "Wikipedia"), ("wikidata.org", "Wikidata", "Wikidata"),
          ("wikimedia.org", "Wikimedia", "Wikimedia"))  # fmt: skip


def part_texts(p: dict) -> list[str]:
    out = [str(p.get(k) or "") for k in ("text", "by")]
    for it in p.get("items") or []:
        out += [str(v) for v in (it.values() if isinstance(it, dict) else [it])]
    for col in p.get("columns") or []:  # a comparison's points cite too (they were renumbered, never counted)
        if isinstance(col, dict):
            out += [str(x) for x in col.get("items") or []]
    for r in p.get("rows") or []:  # a table's cells cite too
        out += [str(c) for c in (r if isinstance(r, (list, tuple)) else []) if isinstance(c, str)]
    return out


def domain(url: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def site_and_title(src: dict, lang: str = "fr") -> tuple[str, str]:
    """(site, title) of a source: « Wikipédia » for any Wikipedia, else the site a page's title names after its last
    dash (« Le télétravail en 2023 — DARES »), else its domain. The title loses that suffix."""
    url, title = str(src.get("url") or ""), str(src.get("title") or "").strip()
    host = domain(url)
    for key, fr, en in _SITES:
        if host.endswith(key):
            bare = re.sub(rf"\s+[—–|-]\s+(?:{fr}|{en})\s*$", "", title, flags=re.I).strip()
            return (en if lang == "en" else fr), bare or title
    m = re.match(r"^(?P<t>.{4,}?)\s+[—–|-]\s+(?P<s>[^—–|]{2,40})$", title)
    if m:
        return m.group("s").strip(), m.group("t").strip()
    return host, title or host


def short_link(url: str, limit: int = 48) -> str:
    """« fr.wikipedia.org/wiki/Boulogne_(rivière) »: decoded, without the scheme, ellipsised in the middle."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    s = unquote((parts.hostname or "") + parts.path).rstrip("/")
    s = s[4:] if s.startswith("www.") else s
    return s if len(s) <= limit else s[: limit - 12] + "…" + s[-11:]


def _subject(src: dict) -> str:
    """The subject a Wikipedia or Wikidata page is about: its title without the site suffix, folded."""
    from birds.harness import crew_checks as cc

    title = re.sub(r"\s+[—–|-]\s+(?:Wikip[ée]dia|Wikidata)\s*$", "", str(src.get("title") or ""), flags=re.I)
    if not title.strip():  # no title: the article's own name in its address (« /wiki/Boulogne_(rivière) »)
        title = unquote(urlsplit(str(src.get("url") or "")).path.rsplit("/", 1)[-1]).replace("_", " ")
    return " ".join(cc.fold(title).split())


def _fold_wikidata(sources: list[dict]) -> dict[int, int]:
    """{wikidata n: wikipedia n} when the same research gave both FOR THE SAME SUBJECT (a subject's card and its
    article: « Boulogne — Wikidata » and « Boulogne — Wikipédia »). A Wikidata item about another subject stays its
    own source, with its own licence (CC0), never credited to an unrelated article."""
    wiki = {}
    for s in sources:
        if domain(str(s.get("url"))).endswith("wikipedia.org") and _subject(s):
            wiki.setdefault(_subject(s), s["n"])
    out = {}
    for s in sources:
        if domain(str(s.get("url"))).endswith("wikidata.org") and _subject(s) in wiki:
            out[s["n"]] = wiki[_subject(s)]
    return out


def strip_marks(text: str) -> str:
    """The text without its citation markers (and without an empty « [ ] »)."""
    return re.sub(r"\s{2,}", " ", EMPTY.sub("", re.sub(r"\s?\[\^?\d{1,2}\]", "", str(text or "")))).strip()


def _texts_of(b: dict):
    for p in b.get("parts") or []:
        yield from part_texts(p)
        if p.get("source"):
            yield str(p["source"])


def _points(b: dict) -> list[str]:
    """The text points of a slide that state something (list items, card or step texts, sentences of a text part):
    what a footer « Source : … » would vouch for. Titles of cards and labels are not points."""
    out = []
    for p in b.get("parts") or []:
        t = p.get("t")
        if t in ("text", "callout", "quote"):
            out += [x for x in re.split(r"(?<=[.!?])\s+", strip_space(p.get("text"))) if len(x) > 3]
        elif t in ("list", "steps", "cards", "kpi") and isinstance(p.get("items"), list):
            for it in p["items"]:
                if isinstance(it, dict):
                    v = " ".join(str(x) for x in it.values() if isinstance(x, str) and x)
                else:
                    v = str(it)
                if v.strip():
                    out.append(v)
        elif t == "compare":
            for col in p.get("columns") or []:
                out += [str(x) for x in col.get("items") or [] if str(x).strip()]
    return out


def strip_space(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _rewrite(p: dict, fn) -> None:
    for key in ("text", "by", "source", "caption"):
        if isinstance(p.get(key), str):
            p[key] = fn(p[key]).strip()
    if isinstance(p.get("items"), list):
        p["items"] = [fn(x).strip() if isinstance(x, str) else
                      {k: fn(v).strip() if isinstance(v, str) else v for k, v in x.items()}
                      for x in p["items"]]  # fmt: skip
    for col in p.get("columns") or []:
        if isinstance(col, dict):
            col["items"] = [fn(x).strip() for x in col.get("items") or []]
    if p.get("t") == "table":
        p["rows"] = [[fn(c).strip() for c in r] for r in p.get("rows") or []]


def attach(doc: dict, sources: list[dict], kind: str | None = None) -> list[dict]:
    """Number the citations of ``doc`` by first appearance, drop unknown ones, list the cited sources (a « Sources »
    slide for a deck, footnotes for a document). Returns the cited sources, renumbered. In place."""
    kind = kind or doc.get("kind") or "doc"
    lang = "en" if doc.get("lang") == "en" else "fr"
    alias = _fold_wikidata(sources)
    known = {s["n"] for s in sources}
    order: list[int] = []
    for b in doc.get("blocks") or []:
        for t in _texts_of(b):
            for m in CITE.finditer(t):
                k = alias.get(int(m.group(1)), int(m.group(1)))
                if k in known and k not in order:
                    order.append(k)
    remap = {old: new for new, old in enumerate(order, 1)}

    def renum(text: str) -> str:
        def sub(m):
            k = alias.get(int(m.group(1)), int(m.group(1)))
            if k not in remap:
                return ""
            return (f"[^{remap[k]}]" if kind == "doc" else f" [{remap[k]}]")

        out = re.sub(r"\s?\[\^?(\d{1,2})\]", sub, EMPTY.sub("", text))
        out = re.sub(r"(\s?\[\^?\d{1,2}\])(?:\s?\1)+", r"\1", out)  # « [1] [1] »: once
        return re.sub(r"[ \t]{2,}", " ", out)

    for b in doc.get("blocks") or []:
        for p in b.get("parts") or []:
            _rewrite(p, renum)
    by_n = {s["n"]: s for s in sources}
    cited = []
    for old, new in remap.items():
        s = by_n[old]
        site, title = site_and_title(s, lang)
        also = [x for x, y in alias.items() if y == old and x in by_n]
        lic = str(s.get("licence") or "")
        wd_lic = next((str(by_n[x].get("licence") or "") for x in also if by_n[x].get("licence")), "")
        if wd_lic and wd_lic != lic:  # the card's data keep their own licence (Wikidata: CC0), said beside
            lic = f"{lic} · {'data' if lang == 'en' else 'données'} {wd_lic}" if lic else wd_lic
        cited.append({"n": new, "title": title or site, "site": site + (" · Wikidata" if also else ""),
                      "domain": domain(str(s.get("url") or "")), "licence": lic, "url": str(s.get("url") or "")})
    doc["sources"] = cited
    if kind == "deck":
        for b in doc.get("blocks") or []:
            nums = {int(m.group(1)) for t in _texts_of(b) for m in CITE.finditer(t)}
            # one source for the whole slide: its footer says it, once — only when EVERY point of the slide cites
            # it (« Fait sourcé [1] », « Opinion non sourcée »: a footer would make the opinion look sourced)
            if len(nums) == 1 and all(CITE.search(t) for t in _points(b)):
                b["cite"] = sorted(nums)
                for p in b.get("parts") or []:
                    _rewrite(p, strip_marks)
            elif nums:
                b.pop("cite", None)
        if cited:
            doc.setdefault("blocks", []).extend(sources_blocks(doc, cited, lang))
    elif cited:
        doc["footnotes"] = [{"n": str(s["n"]), "text": f"{s['title']} — {s['site']}" + (
            f" ({s['licence']})" if s.get("licence") else ""), "url": s["url"]} for s in cited]  # fmt: skip
    return cited


def _source_items(cited: list[dict]) -> list[str]:
    return [f"{s['title']} — {s['site']}" + (f" · {s['licence']}" if s.get("licence") else "") for s in cited]


PER_SLIDE = 6  # sources on one « Sources » slide (two columns past 3): more continue on « Sources (suite) »
_MORE = {"fr": "Sources (suite)", "en": "Sources (cont.)"}


def sources_blocks(doc: dict, cited: list[dict], lang: str, first_id: str | None = None) -> list[dict]:
    """The « Sources » slide(s): PER_SLIDE numbered rows each, never a row cut off (a 16-source deck gets three
    slides, its numbers 14-16 still point to something). ``range`` = [first n, last n] of the slide's rows."""
    out = []
    for k in range(0, len(cited), PER_SLIDE):
        chunk = cited[k : k + PER_SLIDE]
        out.append({"id": first_id if (k == 0 and first_id) else dsl.new_id(doc), "notes": "", "role": "sources",
                    "title": TITLE[lang] if k == 0 else _MORE[lang], "range": [chunk[0]["n"], chunk[-1]["n"]],
                    "parts": [{"t": "list", "items": _source_items(chunk), "ordered": True}]})  # fmt: skip
    return out


_SOURCES_TITLE = re.compile(r"^\s*(?:sources?|r[ée]f[ée]rences?|bibliograph(?:ie|y))(?:\s*\((?:suite|cont(?:inued|\.)?)\))?\s*$", re.I)


def unfold(b: dict) -> dict:
    """A copy of a slide whose footer carries its source (``cite``), with « [n] » written back after each point: what
    the model is shown on a follow-up turn, so a rewrite of the slide keeps where its facts came from."""
    if not b.get("cite") or is_sources(b):
        return b
    out = dsl.clone(b)
    mark = "".join(f" [{n}]" for n in out.pop("cite"))
    for p in out.get("parts") or []:
        t = p.get("t")
        if t in ("text", "callout", "quote") and str(p.get("text") or "").strip():
            p["text"] = str(p["text"]).rstrip() + mark
        elif t in ("list", "steps") and isinstance(p.get("items"), list):
            p["items"] = [(x.rstrip() + mark) if isinstance(x, str) else
                          ({**x, "text": str(x.get("text") or "").rstrip() + mark} if x.get("text") else x)
                          for x in p["items"]]  # fmt: skip
        elif t == "cards" and isinstance(p.get("items"), list):
            p["items"] = [{**x, "text": str(x.get("text") or "").rstrip() + mark} if isinstance(x, dict) and
                          x.get("text") else x for x in p["items"]]  # fmt: skip
    return out


def refresh(doc: dict, old: dict | None = None) -> None:
    """After a follow-up turn (birds/canvas/patch.py): the deck's sources stay true. A marker to a number nobody read
    goes; a slide whose points all cite one source says it in its footer again, a slide that mixes keeps its chips;
    the « Sources » slide (kept by its role, or found again by its title after a translation) is rebuilt from
    ``doc["sources"]``: the list of what was read is a record, never prose the model rewrites. In place."""
    if doc.get("kind") != "deck":
        return
    known = {int(s["n"]) for s in doc.get("sources") or [] if isinstance(s, dict) and isinstance(s.get("n"), int)}
    blocks = doc.get("blocks") or []
    if not known:
        return

    def keep_known(text: str) -> str:
        out = re.sub(r"\s?\[\^?(\d{1,2})\]", lambda m: m.group(0) if int(m.group(1)) in known else "",
                     EMPTY.sub("", text))
        return re.sub(r"(\s?\[\d{1,2}\])(?:\s?\1)+", r"\1", out)

    had_sources = any(is_sources(b) for b in (old or {}).get("blocks") or [])
    if had_sources and not any(is_sources(x) for x in blocks):
        # a translated or rewritten deck: its slides titled « Sources » at the end are still the list
        for b in reversed(blocks):
            if not _SOURCES_TITLE.match(str(b.get("title") or "")):
                break
            b["role"] = "sources"
    at = next((i for i, b in enumerate(blocks) if is_sources(b)), None)
    if at is not None:  # the list of what was read is a record: rebuilt from doc.sources, cut into slides again
        first = blocks[at]
        lang = "en" if doc.get("lang") == "en" or str(first.get("title") or "").strip().lower().startswith(
            "sources (cont") else "fr"  # fmt: skip
        rest = [b for b in blocks if not is_sources(b)]
        fresh = sources_blocks(doc, list(doc["sources"]), lang, first_id=first.get("id"))
        fresh[0]["title"] = first.get("title") or fresh[0]["title"]
        doc["blocks"] = blocks = rest[:at] + fresh + rest[at:]
    for b in blocks:
        if is_sources(b):
            continue
        for p in b.get("parts") or []:
            _rewrite(p, keep_known)
        nums = {int(m.group(1)) for t in _texts_of(b) for m in CITE.finditer(t)}
        if len(nums) == 1 and all(CITE.search(t) for t in _points(b)):
            b["cite"] = sorted(nums)
            for p in b.get("parts") or []:
                _rewrite(p, strip_marks)
        elif nums:
            b.pop("cite", None)
        elif b.get("cite"):
            b["cite"] = [n for n in b["cite"] if n in known]
            if not b["cite"]:
                b.pop("cite")


def clean_sources(raw) -> list[dict]:
    """``doc["sources"]`` as validated (dsl.validate): typed, capped, http(s) addresses only."""
    out = []
    for s in (raw if isinstance(raw, list) else [])[:30]:
        if not isinstance(s, dict) or not isinstance(s.get("n"), int) or not 0 < s["n"] < 100:
            continue
        url = str(s.get("url") or "")
        if not re.match(r"^https?://[^\s<>\"']{3,}$", url) or len(url) > 600:
            url = ""
        try:
            fields = {k: dsl._str(s.get(k), 200) for k in ("title", "site", "domain", "licence")}
        except dsl.Invalid:
            continue
        out.append({"n": s["n"], **fields, "url": url})
    return out


def is_sources(b: dict) -> bool:
    return b.get("role") == "sources"
