"""Inline citations [n] the harness can stand behind (chat audit R27, grounding audit 02/12/2026).

The model is told which number to cite (« Source à citer : [1] », on every page read and every data tool) but a
small model often writes a sourced answer with no mark at all, cites the position of a search result instead of
the page's number, or puts a mark on a sentence its page does not hold. After the run, in the ordinary chat path:

- ``strip_footer``: a reference list the model wrote itself (« [1] réponse de l'outil find_places »,
  « Sources : [1] ») is removed; the sources panel is the list. A real source it named keeps its mark inline.
- ``reconcile``: each mark the model wrote is checked against the page it points to. A mark that names a search
  result's position becomes the number of that page when it was read, or a source of its own (the result's
  snippet, ``"from": "search"``) when the answer was written from the snippets. A sentence its page does not hold
  takes the number of the page that does, or loses the mark. A number that points to nothing is removed (it would
  show as raw text).
- ``attribute``: each sentence still unmarked gets ``[n]`` only when the text of source n really holds it: a figure
  of the sentence is on that page and a fair share of its long words too, or most of its long words are.

Nothing is invented: a sentence that no page read supports keeps no mark. The page texts are what the tools
returned to the model in this run (``read_page`` results, the entity card's extract and facts, the search
results' snippets), never fetched again.
"""

from __future__ import annotations

import json
import re
import unicodedata
from urllib.parse import urlsplit

from birds.harness import crew_checks as cc

_CITE = re.compile(r"\[(\d{1,2})\]")
# a citation mark in prose: never an index (« liste[1] »), inline code or a Markdown link (« [1](https://…) »)
_MARK = re.compile(r"(?<![\w`])\[(\d{1,2})\](?!\()")
_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_SKIP_LINE = re.compile(r"^\s{0,3}(?:#|\||>|\[!|[-*_]{3,}\s*$)")  # headings, tables, quotes, rules
_SENTENCE = re.compile(r"(?<=[.!?…»”)\]])\s+(?=[A-ZÀ-ÖØ-Þ«\"0-9])")
_TAIL = re.compile(r"([.!?…:;]+[»”)\]]*|\s*)$")


def _page_url(content: str) -> str:
    """The URL of a read_page result. The tool message starts with the untrusted-data note (guard.wrap_untrusted),
    then « URL: … »: the line is looked for in the first lines, never only at the very start."""
    for line in content.split("\n", 4)[:4]:
        if line.startswith("URL: "):
            return line[5:].strip()
    return ""


def source_texts(messages: list[dict], steps, sources: list[dict]) -> dict[int, str]:
    """{n: what the tools returned for source n in this run}: pages read (« URL: … » results) and entity cards."""
    by_url = {str(s.get("url")): int(s["n"]) for s in sources if s.get("url") and str(s.get("n", "")).isdigit()}
    out: dict[int, list[str]] = {}
    for m in messages or []:
        content = m.get("content")
        if m.get("role") != "tool" or not isinstance(content, str) or "URL: " not in content[:400]:
            continue
        url = _page_url(content)
        if url in by_url:
            out.setdefault(by_url[url], []).append(content)
    for s in steps or []:
        if getattr(s, "tool", "") == "search_knowledge":  # a passage of the person's documents (tools/knowledge.py)
            for p in (getattr(s, "info", None) or {}).get("passages") or []:
                if str(p.get("url")) in by_url:
                    out.setdefault(by_url[str(p["url"])], []).append(str(p.get("text") or ""))
            continue
        w = (getattr(s, "info", None) or {}).get("widget") or {}
        if getattr(s, "tool", "") != "lookup_entity" or w.get("type") != "entity":
            continue
        url = str((w.get("source") or {}).get("url") or w.get("url") or "")
        if url in by_url:
            facts = " ; ".join(
                f"{f.get('label')} : {f.get('value')} {f.get('date') or ''}" for f in w.get("facts") or []
            )
            parts = [w.get("title"), w.get("description"), w.get("extract"), facts]
            out.setdefault(by_url[url], []).append("\n".join(str(p) for p in parts if p))
    return {n: "\n".join(t) for n, t in out.items()}


def _seen(step) -> list[dict]:
    """Every result one web_search showed the model (``seen``: all of them, snippets capped), else its first five."""
    info = getattr(step, "info", None) or {}
    return [r for r in info.get("seen") or info.get("results") or [] if r.get("url")]


def search_results(steps) -> list[dict]:
    """The results of the last web_search of the run, in the order the model saw them (position 1 first, all of
    them, not only the first five): what a mark « [k] » names when the model cites a result's position."""
    out: list[dict] = []
    for s in steps or []:
        if getattr(s, "tool", "") != "web_search" or getattr(s, "error", None):
            continue
        got = _seen(s)
        if got:
            out = got
    return out


def earlier_results(steps) -> list[dict]:
    """The results of the run's other web searches (a refinement, a first weak search): a sentence the model wrote
    from one of their snippets is credited to it, never by position (positions are the last search's)."""
    runs = [_seen(s) for s in steps or [] if getattr(s, "tool", "") == "web_search" and not getattr(s, "error", None)]
    runs = [r for r in runs if r]
    last = {str(r.get("url")) for r in (runs[-1] if runs else [])}
    out, seen = [], set(last)
    for got in runs[:-1]:
        for r in got:
            if str(r.get("url")) not in seen:
                seen.add(str(r.get("url")))
                out.append(r)
    return out


_YEAR = re.compile(r"(?<![\d,.])(?:19|20)\d\d(?![\d,.]\d)")


def _years_ok(sentence: str, text: str) -> bool:
    """Every year the sentence states is on the page (its text, its « Date: » line, the snippet's date): « En
    novembre 2026, l'inflation est de 1,3 % [1] » is not backed by a page about November 2024."""
    page = set(_YEAR.findall(text or ""))
    missing = [y for y in _YEAR.findall(_CITE.sub(" ", sentence)) if y not in page]
    if not missing:
        return True
    # « 2000 € » written « 2 000 € » on the page is an amount, not a year: its figure on the page backs it
    amounts = cc.allowed_figures(text or "")
    return all(cc.on_page(float(y), amounts) for y in missing)


def _backs(sentence: str, text: str, figures: set[float]) -> float:
    """How well one page backs one sentence (0: not at all). A figure of the sentence on the page counts most."""
    if not _years_ok(sentence, text):
        return 0.0
    sentence = _CITE.sub(" ", sentence)
    words = [w for w in re.findall(r"[a-z]{5,}", cc.fold(sentence)) if w not in cc._STOPWORDS]
    share = cc.support(sentence, text) if len(words) >= 3 else 0.0
    figs = [v for _raw, v in cc.figures(sentence)]
    on = sum(cc.on_page(v, figures) for v in figs)
    if figs and on == len(figs) and share >= 0.3:
        return 2.0 + share
    if not figs and share >= 0.6:
        return share
    return 0.0


def _holds(sentence: str, text: str, figures: set[float]) -> bool:
    """The page the model cited may hold the sentence: every figure of it is on the page and a third of its long
    words are (the « weak » threshold of the team's citation check). Looser than ``_backs``: a mark the model chose
    is kept unless the page clearly does not say it."""
    if not _years_ok(sentence, text):
        return False
    sentence = _CITE.sub(" ", sentence)
    figs = [v for _raw, v in cc.figures(sentence)]
    if figs and not all(cc.on_page(v, figures) for v in figs):
        return False
    return cc.support(sentence, text) >= 0.34


# ------------------------------------------------------------------ marks that point to nothing by construction

# « [n] », « [^n] », « [?] », « [source] », « [réf.] », « [citation nécessaire] », « [#] », « [N°] »: a citation
# template's token the model copied (live 04/12/2026, « Je n'ai rien trouvé de fiable sur « george brassen » [n]. »).
# Narrow on purpose (review of 04/12): « x[n] », « X[k] », « [X] » (a concentration), « […] » (a cut quotation),
# « Oui [x] Non [ ] » (a form) and « [no] » are real text and stay. A token goes only after a word and a space, right
# after a closing punctuation mark, or at the start of a line, and only when a space, a punctuation mark or a real
# mark follows. Never after « : », « , », « = » or « ( » (« "key_points": [ ] » is data). « [ ] » goes only when a
# punctuation mark or a real « [1] » follows it (« … à Sète [ ]. »). The same pattern, letter for letter, is
# RE_PLACEHOLDER_CITE in birds/web/static/markdown.js (tests/test_spelling.py checks the pair on every eval case).
_PH_WORD = r"[0-9A-Za-z\u00C0-\u024F_*%'’)]"
_PH_TOKEN = (r"\^?n|\?+|#|n°|num[ée]ro|number|r[ée]f[ée]rences?|r[ée]f\.?(?:[ \u00a0]+n[ée]cessaire)?|refs?|"
             r"sources?|citations?(?:[ \u00a0]+(?:n[ée]cessaire|needed))?|cite|\d{1,2}[ \u00a0]*[-–][ \u00a0]*n")
_PLACEHOLDER = re.compile(
    r"(?:(?<=" + _PH_WORD + r")[ \t\u00a0\u202f]{1,2}|(?<=[.!?;»”])[ \t\u00a0\u202f]{0,2}|^[ \t]*)"
    r"(?:\[(?:" + _PH_TOKEN + r")\](?=$|[\s.,;:!?…»”)\[])|\[[ \u00a0]+\](?=[.!?…]|[ \u00a0]?\[\d))",
    re.I | re.M,
)
# a line that is data or code, not prose: nothing is taken out of it (« {"m": ["a", [ ]]} », « m = [n] if ok »)
_DATA_LINE = re.compile(r'[{}]|"\s*:|\s=\s|==|=>')
_TASK = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+\[[ xX]\]")
# a sentence that says nothing was found: no page backs it, it carries no mark (« Je n'ai rien trouvé de fiable »)
_NOTHING = re.compile(
    r"\b(?:n['’]ai\s+(?:rien|pas|aucun\w*)\s+trouv|rien\s+(?:de\s+fiable\s+)?(?:n['’]est\s+sorti|trouv)|aucun\s+"
    r"(?:r[ée]sultat|source|page|fiche)\w*\s+(?:fiable\s+)?(?:ne\s+)?(?:nomme|parle|mentionne|trouv|correspond)|"
    r"found\s+nothing|(?:did\s*n['’]?t|could\s*n['’]?t|could\s+not|did\s+not)\s+find|no\s+(?:reliable\s+)?"
    r"(?:results?|sources?|information)\s+(?:about|on|for|names?|mentions?))",
    re.I,
)


def _says_nothing(sentence: str) -> bool:
    """The sentence only says nothing was found: no figure, no « mais … » that goes on with a finding."""
    bare = _CITE.sub(" ", sentence)
    return bool(_NOTHING.search(bare)) and not cc.figures(bare) and not re.search(
        r"\b(?:mais|cependant|toutefois|en revanche|but|however|although)\b", bare, re.I)


def _drop_token(m: re.Match) -> str:
    """The token goes; the space before it stays when a real mark follows (« né [n][1] » → « né [1] »)."""
    whole, after = m.group(0), m.string[m.end():m.end() + 1]
    lead = whole[: len(whole) - len(whole.lstrip(" \t\u00a0\u202f"))]
    return lead if lead and after == "[" else ""


def _is_json(content: str) -> bool:
    """The whole answer is a JSON value (an object or a list), not prose that starts with « [ » (a link)."""
    text = content.strip()
    if text[:1] not in ("{", "["):
        return False
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def strip_placeholders(content: str) -> tuple[str, int]:
    """(content without the citation tokens that name no source, tokens removed). Never in code (fences and
    inline code), never a task list's box nor a Markdown link. The harness's last word on « [n] »: a mark the user
    sees is a number the sources panel lists, or nothing."""
    if not content or "[" not in content:
        return content, 0
    if _is_json(content):  # a structured answer is data, never prose (« "key_points": [] »)
        return content, 0
    removed = 0
    lines, fenced = content.split("\n"), False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if fenced or "[" not in line:
            continue
        box = _TASK.match(line)  # « 1. [ ] tâche »: the list's box is kept as written
        head, line = (box.group(0), line[box.end():]) if box else ("", line)
        spans: list[str] = []  # inline code is set aside: the pattern sees the line whole (« ^ », the char before)

        def _keep(m: re.Match, spans=spans) -> str:
            spans.append(m.group(0))
            return f"\x00{len(spans) - 1}\x00"

        prose = re.sub(r"`[^`\n]*`", _keep, line)
        if _DATA_LINE.search(prose):
            continue
        indent = len(prose) - len(prose.lstrip(" \t"))
        prose, n = _PLACEHOLDER.subn(_drop_token, prose)
        if n:
            removed += n
            prose = prose[:indent] + prose[indent:].lstrip(" \t")  # « [n] Wikipédia » → « Wikipédia »
            lines[i] = head + re.sub(r"\x00(\d+)\x00", lambda m, spans=spans: spans[int(m.group(1))], prose)
    return "\n".join(lines), removed


def _place(part: str, n: int) -> str:
    """``part`` with « [n] » before its final punctuation."""
    core = part.rstrip()
    tail = _TAIL.search(core)
    return f"{core[: tail.start()].rstrip()} [{n}]{tail.group(1)}{part[len(core):]}"


class _Pool:
    """The texts a mark may point to: the sources (pages, entity cards) and the search results' snippets. A snippet
    becomes a source the first time the answer is credited to it."""

    def __init__(self, sources: list[dict], texts: dict[int, str], results: list[dict], extra: list[dict] | None = None):
        self.sources = [dict(s) for s in sources]
        self.positions = len(results or [])  # « [k] » names the k-th result of the last search only
        self.by_n = {int(s["n"]): s for s in self.sources if str(s.get("n", "")).isdigit()}
        self.by_url = {str(s.get("url")): int(s["n"]) for s in self.sources if s.get("url") and str(s.get("n", "")).isdigit()}
        self.texts = {n: t for n, t in (texts or {}).items() if t and t.strip() and n in self.by_n}
        self.figures = {n: cc.allowed_figures(t) for n, t in self.texts.items()}
        self.results = list(results or []) + list(extra or [])  # then the other searches' results (by content only)
        self.snips: dict[int, str] = {}  # search position -> title and snippet
        for k, r in enumerate(self.results, 1):
            body = " ".join(str(r.get(x) or "") for x in ("title", "snippet", "date")).strip()
            if body:
                self.snips[k] = body
        self.snip_figs = {k: cc.allowed_figures(t) for k, t in self.snips.items()}
        self.added = 0

    def candidates(self, k: int) -> list[tuple[str, int]]:
        """What « [k] » may mean: source k, and the k-th search result (as the page read from it, or its snippet)."""
        out: list[tuple[str, int]] = []
        if k in self.by_n:
            out.append(("src", k))
        if 1 <= k <= self.positions:
            url = str(self.results[k - 1].get("url") or "")
            if url in self.by_url:
                if ("src", self.by_url[url]) not in out:
                    out.append(("src", self.by_url[url]))
            elif k in self.snips:
                out.append(("snip", k))
        return out

    def text(self, c: tuple[str, int]) -> tuple[str, set[float]] | None:
        kind, i = c
        if kind == "src":
            return (self.texts[i], self.figures[i]) if i in self.texts else None
        return self.snips[i], self.snip_figs[i]

    def number(self, c: tuple[str, int]) -> int:
        """The source number of a candidate; a snippet is listed as a source the first time it is cited."""
        kind, i = c
        if kind == "src":
            return i
        r = self.results[i - 1]
        url = str(r.get("url") or "")
        if url in self.by_url:
            return self.by_url[url]
        n = max(self.by_n, default=0) + 1
        host = urlsplit(url).hostname or url
        src = {"n": n, "title": " ".join(str(r.get("title") or "").split())[:150] or host, "url": url,
               "from": "search"}  # fmt: skip
        self.sources.append(src)
        self.by_n[n], self.by_url[url] = src, n
        self.texts[n] = self.snips[i]
        self.figures[n] = self.snip_figs[i]
        self.added += 1
        return n

    def best(self, sentence: str, snippets: bool) -> tuple[str, int] | None:
        """The text that strictly backs an unmarked sentence: a page first, a snippet only when allowed."""
        scored = [(_backs(sentence, t, self.figures[n]), 1, -n, ("src", n)) for n, t in self.texts.items()]
        if snippets:
            scored += [(_backs(sentence, t, self.snip_figs[k]), 0, -k, ("snip", k)) for k, t in self.snips.items()
                       if str(self.results[k - 1].get("url") or "") not in self.by_url]  # fmt: skip
        scored = [s for s in scored if s[0] > 0]
        return max(scored)[3] if scored else None


def _sentences(content: str):
    """(line index, parts of the line, whether each part is prose to check) for every line of the answer."""
    fenced = False
    for i, line in enumerate(content.split("\n")):
        if _FENCE.match(line):
            fenced = not fenced
            yield i, [line], [False]
            continue
        if fenced:
            yield i, [line], [False]
            continue
        if _SKIP_LINE.match(line):  # a table row is checked as a whole when it carries marks
            yield i, [line], [line.lstrip().startswith("|") and bool(_CITE.search(line))]
            continue
        parts = _SENTENCE.split(line)
        yield i, parts, [not re.search(r"https?://", p) for p in parts]


_GROUP = re.compile(r"(?<![\w`])\[(\^?\d{1,2}(?:\s*[,;–—-]\s*\^?\d{1,2})*)\](?!\()")


def split_groups(content: str) -> str:
    """« [1, 2] », « [1-3] », « [^1] » (grouped or footnote marks, common with small models) as separate marks
    « [1][2] », « [1][2][3] », « [1] »: each is then checked like any other. Never in code."""
    def one(m: re.Match) -> str:
        inner = m.group(1)
        if not re.search(r"[,;–—-]|\^", inner):
            return m.group(0)
        out: list[int] = []
        for a, sep, b in re.findall(r"\^?(\d{1,2})(?:\s*([–—-])\s*\^?(\d{1,2}))?", inner):
            lo = int(a)
            hi = int(b) if sep and b and 0 <= int(b) - lo <= 6 else lo
            out += [x for x in range(lo, hi + 1) if x not in out]
        return "".join(f"[{x}]" for x in out)

    lines, fenced = content.split("\n"), False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced and "[" in line:
            parts = re.split(r"(`[^`]*`)", line)
            lines[i] = "".join(p if p.startswith("`") else _GROUP.sub(one, p) for p in parts)
    return "\n".join(lines)


def _clauses(part: str) -> list[tuple[list[int], str]]:
    """[(marks, clause)] of a sentence with several marks: each group of adjacent marks with the text since the
    previous group (the last one keeps what follows it). « … 1,4 % selon l'Insee [1], mais 1,7 % selon Eurostat
    [2]. » → ([1], « … 1,4 % selon l'Insee »), ([2], « mais 1,7 % selon Eurostat. »)."""
    groups = []
    for m in re.finditer(r"(?:\s*(?<![\w`])\[\d{1,2}\](?!\())+", part):
        groups.append((m.start(), m.end(), [int(x) for x in _MARK.findall(m.group(0))]))
    out, prev = [], 0
    for j, (a, b, ks) in enumerate(groups):
        end = len(part) if j == len(groups) - 1 else a
        out.append((ks, part[prev:a] + (part[b:end] if j == len(groups) - 1 else "")))
        prev = b
    return out


def _group_holds(clause: str, texts: list[tuple[str, set[float]]]) -> list[bool]:
    """Marks grouped on one clause (« [1][2] »): each page that holds part of it is kept when the group, together,
    holds every figure and year of the clause and enough of its words."""
    clause = _CITE.sub(" ", clause)
    figs = [v for _raw, v in cc.figures(clause)]
    joined = "\n".join(t for t, _ in texts)
    if not _years_ok(clause, joined) or cc.support(clause, joined) < 0.34:
        return [False] * len(texts)
    if not all(any(cc.on_page(v, f) for _, f in texts) for v in figs):
        return [False] * len(texts)
    return [(not figs and cc.support(clause, t) > 0) or any(cc.on_page(v, f) for v in figs) for t, f in texts]


def reconcile(
    content: str, sources: list[dict], texts: dict[int, str], results: list[dict] | None = None,
    extra: list[dict] | None = None,
) -> tuple[str, list[dict], dict]:  # fmt: skip
    """(content with every model mark checked, the sources (with the snippets the answer was credited to), counts).

    A sentence with several marks is checked clause by clause (each mark against the text it closes: two sources
    that disagree, « 1,4 % selon l'Insee [1], mais 1,7 % selon Eurostat [2] »), grouped marks « [1][2] » together.
    ``extra``: the run's other searches' results, credited by content, never by position.

    Counts: ``checked`` marks, ``moved`` to another number, ``dropped``, ``added`` by attribution, ``snippets``
    listed as sources, ``unsourced_figures``: unmarked sentences whose figures no page nor snippet holds (left
    unmarked; the figures check shows them as unverified)."""
    content = split_groups(content) if content else content
    pool = _Pool(sources, texts, results or [], extra)
    stats = {"checked": 0, "moved": 0, "dropped": 0, "added": 0, "snippets": 0, "unsourced_figures": 0}
    if not content or not _MARK.search(content) and not pool.texts and not pool.snips:
        return content, pool.sources, stats
    snippets_ok = not pool.texts  # unmarked sentences go to snippets only when no page was read
    lines = content.split("\n")
    for i, parts, prose in _sentences(content):
        new = []
        for part, check in zip(parts, prose, strict=True):
            if not check:
                new.append(part)
                continue
            marks = [int(x) for x in _MARK.findall(part)]
            if _says_nothing(part):  # « Je n'ai rien trouvé de fiable sur X [1]. »: no page says that
                if marks:
                    stats["checked"] += len(marks)
                    stats["dropped"] += len(marks)
                    part = re.sub(r"[ \t ]*" + _MARK.pattern, "", part)
                new.append(part)
                continue
            if not marks:
                if len(part.strip()) >= 40 and not part.lstrip().startswith("|"):
                    c = pool.best(part, snippets_ok)
                    figs = cc.figures(_CITE.sub(" ", part))
                    if c is None and figs and not snippets_ok:
                        # a sentence with figures no page read holds: a search result's snippet may (« Saison 14 :
                        # 3,5 millions, 21,5 % », live 04/12/2026, left with no mark); ``_backs`` asks every figure
                        c = pool.best(part, True)
                    if c is not None:
                        part = _place(part, pool.number(c))
                        stats["added"] += 1
                    elif figs:
                        # no source holds its figures: no mark (a mark would vouch for them); « Zéro chiffre
                        # inventé » (birds/harness/figures.py) shows them as unverified, counted here
                        stats["unsourced_figures"] += 1
                new.append(part)
                continue
            mapping: dict[int, int | None] = {}
            scope: dict[int, str] = {k: part for k in marks}  # the text each mark is checked against
            grouped: dict[int, bool] = {}
            if len(set(marks)) > 1:
                for ks, clause in _clauses(part):
                    for k in ks:
                        scope[k] = clause if len(_CITE.sub("", clause).strip()) >= 8 else part
                    if len(set(ks)) > 1:  # « [1][2] » on one clause: the group holds it together
                        cands = [next(iter(pool.candidates(k)), None) for k in dict.fromkeys(ks)]
                        texts_ = [pool.text(c) if c is not None else None for c in cands]
                        if all(t is not None for t in texts_):
                            for k, ok in zip(dict.fromkeys(ks), _group_holds(clause, texts_), strict=True):
                                grouped[k] = ok
            for k in dict.fromkeys(marks):
                stats["checked"] += 1
                cands = pool.candidates(k)
                held = [c for c in cands if (t := pool.text(c)) is not None and (
                    _holds(scope[k], *t) or (grouped.get(k) and c == cands[0]))]  # fmt: skip
                unchecked = [c for c in cands if pool.text(c) is None]  # a data tool's source: no text to check
                if held:
                    target = held[0]
                elif unchecked:
                    target = unchecked[0]
                else:
                    target = pool.best(scope[k], snippets=True) if len(scope[k].strip()) >= 25 else None
                mapping[k] = pool.number(target) if target is not None else None
                if mapping[k] is None:
                    stats["dropped"] += 1
                elif mapping[k] != k:
                    stats["moved"] += 1
            part = _MARK.sub(lambda m, to=mapping: "\0" if to.get(int(m.group(1))) is None
                             else f"[{to[int(m.group(1))]}]", part)  # fmt: skip
            part = re.sub(r"[ \t]*\0", "", part)
            part = re.sub(r"(\[\d{1,2}\])(?:\s*\1)+", r"\1", part)  # « [2] [2] » once
            new.append(part)
        lines[i] = " ".join(new) if len(parts) > 1 else new[0]
    stats["snippets"] = pool.added
    return "\n".join(lines), pool.sources, stats


def attribute(content: str, sources: list[dict], texts: dict[int, str]) -> tuple[str, int]:
    """(content with [n] after each unmarked sentence a page read backs, number of marks added). The marks the
    model wrote are left to ``reconcile``; the other sentences are attributed even when some are marked."""
    texts = {n: t for n, t in (texts or {}).items() if t and t.strip()}
    if not texts or not content:
        return content, 0
    pool = _Pool(sources, texts, [])
    out = content.split("\n")
    added = 0
    for i, parts, prose in _sentences(content):
        new = []
        for part, check in zip(parts, prose, strict=True):
            if check and not _CITE.search(part) and len(part.strip()) >= 40 and not part.lstrip().startswith("|") \
                    and not _says_nothing(part):  # fmt: skip
                c = pool.best(part, snippets=False)
                if c is not None:
                    part = _place(part, c[1])
                    added += 1
            new.append(part)
        out[i] = " ".join(new) if len(parts) > 1 else new[0]
    return "\n".join(out), added


# ------------------------------------------------------------------ a reference list the model wrote itself

_REF_LINE = re.compile(r"^\s*(?:[-*•]\s*)?\[(\d{1,2})\]\s*[:.\-–—]?\s*(.{0,240})$")
_SOURCES_HEAD = re.compile(
    r"^\s*\(?\s*(?:\*\*|__|#{1,4}\s*)?(?:sources?|r[ée]f[ée]rences?|bibliograph(?:ie|y)|(?P<more>further reading|"
    r"pour en savoir plus|lectures? compl[ée]mentaires?|to learn more))"
    r"(?:\s+(?:utilis[ée]e?s|consult[ée]e?s|cit[ée]e?s|used|consulted|cited))?\s*(?:\*\*|__)?\s*"
    r"(?:(?::|\s:)\s*(?:\*\*|__)?\s*(?P<rest>.{0,240}?))?\s*(?:\*\*|__)?\s*\)?\s*\.?$",
    re.I,
)
# « … donne l'accès. Source : [1]. », « (sources : [1], [2]) » at the end of the last line
_SOURCES_TAIL = re.compile(
    r"\s*\(?\s*(?:\*\*)?(?:sources?|r[ée]f[ée]rences?)(?:\*\*)?\s*:\s*((?:\[\d{1,2}\][\s,;]*(?:et\s+|and\s+)?)+)"
    r"[^\n\[]{0,80}?\)?\s*\.?\s*$",
    re.I,
)
_LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+.{0,240}$")
# « 1. [1] Puremédias – audiences du prime », « 2. Écran total – bilan [2] », « - Télé-Loisirs [3] »: an item of a
# reference list the model numbered itself (live 04/12/2026: « 1. 1 Puremédias … [2] », the list's numbers and
# the marks out of step once the marks were renumbered). Taken as the list only under a « Sources : » heading.
_REF_ITEM = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+(?:\[\d{1,2}\].{0,240}|.{0,240}?\[\d{1,2}\][\s.,;)]*)$")
_TOOL_TALK = re.compile(r"\b(?:l['’]outil|the\s+tool|tool\s+(?:result|response|output))\b", re.I)
_ITEM_HEAD = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
# a figure in an item (a share, an amount, a count): an answer's line, never a reference's title; a year may be in one
_FIGURE = re.compile(r"%|€|\$|\b(?!(?:19|20)\d\d\b)\d+")


def _words(text: str) -> set[str]:
    folded = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    return {w[:5] for w in re.findall(r"[a-z0-9]+", folded) if len(w) >= 4}


def _names_its_source(line: str, by_n: dict[int, dict]) -> bool:
    """« 2. Écran total – bilan [2] » is a reference entry: a short title, no figure but a year, that shares a word
    with the title or the site of a source of the run (any: the list's numbers and the marks may be out of step).
    « 1. Le nucléaire a produit 65 % [1] » or « 1. Les poissons gras [1] » under « ## Sources » (of energy, of
    vitamin D) is the answer itself (review 04/12/2026)."""
    marks = [int(x) for x in _CITE.findall(line)]
    rest = _CITE.sub(" ", _ITEM_HEAD.sub("", line, count=1))
    rest = re.sub(r"https?://\S+", " ", rest).strip(" \t.,;:–—-()")
    if not marks or len(rest) > 100 or _FIGURE.search(rest):
        return False
    words = _words(rest)
    for src in by_n.values():
        host = urlsplit(str(src.get("url") or "")).hostname or ""
        if words & _words(f"{src.get('title') or ''} {host.removeprefix('www.')}"):
            return True
    return False


def _tool_names() -> set[str]:
    try:
        from birds.harness.tools import TOOLS

        return set(TOOLS)
    except Exception:  # noqa: BLE001
        return set()


def names_a_tool(line: str) -> bool:
    """The line speaks of the harness's tools (« réponse de l'outil find_places »): never shown to the user."""
    return bool(_TOOL_TALK.search(line)) or any(re.search(rf"\b{re.escape(t)}\b", line) for t in _tool_names())


def _reference_rest(rest: str) -> bool:
    """What follows « Sources : » is a reference (marks, links, a tool, a short name such as « OpenStreetMap »),
    not a sentence of the answer (« Sources de financement : subventions, prêts »)."""
    rest = rest.strip()
    return (not rest or bool(_CITE.search(rest)) or bool(re.search(r"https?://", rest)) or names_a_tool(rest)
            or (len(rest) <= 60 and not re.search(r"[.,;]\s", rest)))  # fmt: skip


def strip_footer(content: str, sources: list[dict]) -> tuple[str, int]:
    """(content without the reference list the model wrote at its end, lines removed). The sources panel lists
    the sources; a number of a real source named there and cited nowhere else is kept inline, on the last
    sentence before the list. A line that names a tool is always dropped. A citation template's token (« [n] »,
    « [ ] ») goes first (``strip_placeholders``): the chat path's first look at the marks."""
    content, _tokens = strip_placeholders(content)
    if not content or ("[" not in content and not re.search(r"(?i)sources?|r[ée]f[ée]rences?", content[-300:])):
        return content, 0
    known = {int(s["n"]) for s in sources or [] if str(s.get("n", "")).isdigit()}
    by_n = {int(s["n"]): s for s in sources or [] if str(s.get("n", "")).isdigit()}
    lines = content.rstrip().split("\n")
    marks: list[int] = []
    cut = len(lines)
    j = len(lines) - 1
    pending: list[int] = []  # marks of numbered items read so far: the list's only once a « Sources : » heads them
    while j >= 0:
        line = lines[j]
        if not line.strip():
            j -= 1
            continue
        ref = _REF_LINE.match(line)
        head = _SOURCES_HEAD.match(line)
        if ref and not pending:
            marks.append(int(ref.group(1)))
        elif head and _reference_rest(head.group("rest") or "") and not (
                head.group("more") and _CITE.sub("", head.group("rest") or "").strip(" ,;.")):
            # « Pour en savoir plus : [2] » is a list; « Pour en savoir plus : appelez le 3939 » is the answer
            marks += [int(x) for x in _CITE.findall(head.group("rest") or "")] + pending
            pending = []
        elif _LIST_ITEM.match(line) and re.search(r"https?://", line) and not pending:
            pass  # « - https://… » under a « Sources : » line
        elif (_REF_ITEM.match(line) and _names_its_source(line, by_n)) or (ref and pending) or (pending and _LIST_ITEM.match(line)
                                                             and re.search(r"https?://", line)):
            pending += [int(x) for x in _CITE.findall(line)]
            j -= 1
            continue
        else:
            break
        cut = j
        j -= 1
    removed = len(lines) - cut
    if removed and not any(x.strip() for x in lines[:cut]):
        return content, 0  # the whole answer is the list: kept (nothing to say instead)
    body = lines[:cut]
    while body and not body[-1].strip():
        body.pop()
    if body:
        m = _SOURCES_TAIL.search(body[-1])
        if m and m.start() > 0:
            marks += [int(x) for x in _CITE.findall(m.group(1))]
            body[-1] = body[-1][: m.start()].rstrip()
            if body[-1] and body[-1][-1] not in ".!?…:":
                body[-1] += "."
            removed += 1
    if not removed:
        return content, 0
    text = "\n".join(body)
    keep = sorted(n for n in set(marks) if n in known and f"[{n}]" not in text)
    if keep and body:
        last = len(body) - 1
        while last > 0 and (not body[last].strip() or _FENCE.match(body[last]) or _SOURCES_HEAD.match(body[last])):
            last -= 1  # never on a line that is itself a header
        line = body[last].rstrip()
        tail = _TAIL.search(line)
        body[last] = line[: tail.start()].rstrip() + "".join(f" [{n}]" for n in keep) + tail.group(1)
        text = "\n".join(body)
    return text, removed
