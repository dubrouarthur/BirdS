"""Pure ranking helpers of the web search (no I/O, no dependency): URL canonicalisation and dedup, the quality of an
engine's answer, reciprocal rank fusion, BM25 for tie-breaks and for read_page's passages, dates.

- ``quality``: an answer is weak with fewer than 3 results, fewer than 2 distinct domains, fewer than 40 % of the
  top results about the query (``on_topic``: one of its content words, two when it has five or more unless the
  title holds one; accents folded, stop words, years, numbers and generic words such as « meilleurs », « gratuit »,
  « en ligne » out unless part of a name (« Top 14 », « Fox News »), 5-letter prefixes: a page that shares only
  « 2026 » is off topic, live 04/12/2026), or more than half of the
  engines asked unresponsive with fewer than 5 results. A weak answer is kept and merged with the next engine's
  instead of being passed on as it is (the production answer of 02/12: one Wikidata page for « prix du gazole »).
- ``rrf``: Σ w / (k + rank), k = 60 (Cormack, Clarke and Büttcher, SIGIR 2009): engines merge without normalising
  their scores; 2 results per domain at most; each result keeps the engine it came from.
Thresholds are measured on the fixed bench (scripts/search_eval.py, docs/measures/search-2026-12-02.md).
"""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MIN_RESULTS = 3
MIN_DOMAINS = 2
MIN_COVERAGE = 0.4
DOWN_MAX_RESULTS = 0  # with most engines down, fewer results than this is weak: 5 tried, no useful@5 gain, 11x Brave calls
RRF_K = 60
PER_DOMAIN = 2
WEIGHTS = {"searxng": 1.0, "brave": 1.1, "tavily": 1.0, "relay": 1.0, "wikipedia": 0.7, "kiwix": 0.7}
BM25_WEIGHT = 0.0  # tie-break weight of BM25 after fusion: measured, no gain on useful@5 (kept at 0, see docs)

_TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|gclsrc|dclid|msclkid|yclid|twclid|srsltid|_ga|_gl|cmpid|mc_[a-z]+|ref|"
                       r"ref_src|igshid|_hsenc|_hsmi|xtor|at_[a-z_]+|ns_[a-z_]+)$", re.I)
STOP = set("""le la les l un une des du de d au aux et ou en dans sur pour par avec sans ce cet cette ces qui que quoi
quel quelle quels quelles est sont a ont été être fait faire plus moins tres très comment pourquoi quand où ou
the a an of to in on for by with and or is are was were be how what why when where which who this that these those
from at as it its do does""".split())  # fmt: skip


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")


def terms(text: str) -> list[str]:
    """The query's content words as 5-letter prefixes (« démarches » and « démarche » meet), stop words out."""
    out = []
    for w in re.findall(r"[a-z0-9]+", fold(text)):
        if w in STOP or (len(w) < 3 and not w.isdigit()):
            continue
        p = w[:5]
        if p not in out:
            out.append(p)
    return out


_FR_WORDS = set("""le la les un une des du de au aux et ou en dans sur pour par avec sans ce cette ces qui que quoi
quel quelle quels quelles est sont comment pourquoi quand combien prix tarif erreur horaires meilleur meilleure
aide aides démarche demarche site officiel mairie impôt impot""".split())  # fmt: skip
_EN_WORDS = set("""the of to in on for by with and or is are was were be how what why when where which who this
that these does do from at it its error fault failed failure exception dumped core not found install
installation tutorial guide documentation docs release version vs versus best price prices review reviews news
latest example examples between without using""".split())  # fmt: skip


def query_lang(text: str) -> str | None:
    """« en » or « fr » when a query string is plainly in that language (its common words; accents count for
    French), None when it cannot tell (names, a single technical term): a cheap signal, never a guess."""
    raw = str(text or "").lower()
    words = re.findall(r"[a-zà-ÿ']+", raw)
    if not words:
        return None
    fr = sum(1 for w in words if w in _FR_WORDS or fold(w) in _FR_WORDS) + (1 if re.search(r"[éèêàùçîôœ]", raw) else 0)
    en = sum(1 for w in words if w in _EN_WORDS)
    if en and not fr:
        return "en"
    if fr and not en:
        return "fr"
    return None


def canonical(url: str) -> str:
    """The URL two engines give for the same page: lower-case scheme and host, no ``www.`` / ``m.`` / ``mobile.`` /
    ``amp.`` label (``fr.m.wikipedia.org`` is ``fr.wikipedia.org``), a Google AMP cache copy unwrapped
    (``www-x-fr.cdn.ampproject.org/c/s/www.x.fr/…``), no AMP variant (``/amp/`` segment, ``.amp.html``, ``?amp=1``,
    ``outputType=amp``), no tracking parameter, sorted parameters, no fragment, no trailing slash. Used for dedup and
    for read_page's « was this a search result » check, never to fetch."""
    try:
        p = urlsplit(str(url or "").strip())
    except ValueError:
        return str(url or "")
    host = (p.hostname or "").lower().rstrip(".")
    m = re.match(r"^/[cvi]/(s/)?([a-z0-9.-]+\.[a-z]{2,})(/.*)?$", p.path or "", re.I)
    if host.endswith(".cdn.ampproject.org") and m:
        inner = ("https" if m.group(1) else "http") + "://" + m.group(2) + (m.group(3) or "/")
        return canonical(inner + (f"?{p.query}" if p.query else ""))
    labels = host.split(".")
    while len(labels) > 2 and labels[0] in ("www", "m", "mobile", "amp"):
        labels = labels[1:]
    if len(labels) > 2:  # a mobile label inside the host: fr.m.wikipedia.org, en.mobile.example.com
        labels = [labels[0]] + [x for x in labels[1:-2] if x not in ("m", "mobile")] + labels[-2:]
    host = ".".join(labels)
    try:
        port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    except ValueError:
        port = ""
    path = re.sub(r"/amp(?=/)", "", p.path or "")
    path = re.sub(r"/amp/?$", "", path)
    path = re.sub(r"\.amp\.html?$", ".html", path, flags=re.I)
    path = path.rstrip("/") or ""
    pairs = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k)
             and not (k.lower() == "amp" or (k.lower() == "outputtype" and v.lower() == "amp"))]  # fmt: skip
    query = urlencode(sorted(pairs))
    scheme = (p.scheme or "https").lower()
    scheme = "https" if scheme in ("http", "https") else scheme
    return urlunsplit((scheme, host + port, path, query, ""))


def domain(url: str) -> str:
    """The canonical host (``fr.wikipedia.org``)."""
    host = urlsplit(canonical(url)).hostname or ""
    return host


# Public suffixes of more than one label that Bird's results meet (a small built-in list, no download): the site
# is the label before them. Hosting platforms where each subdomain is someone else's site count as suffixes too.
_SUFFIXES = frozenset("""gouv.fr asso.fr nom.fr com.fr tm.fr presse.fr cci.fr notaires.fr avocat.fr
co.uk org.uk gov.uk ac.uk ltd.uk me.uk nhs.uk police.uk com.au net.au org.au gov.au edu.au co.nz govt.nz
co.jp ne.jp or.jp go.jp ac.jp com.br gov.br co.in gov.in co.za gov.za com.cn gov.cn com.mx gob.mx com.ar gob.es
gc.ca gouv.qc.ca gv.at ac.at co.at admin.ch gov.it edu.it gov.pl com.pl com.tr gov.tr co.kr go.kr com.sg gov.sg
europa.eu github.io gitlab.io blogspot.com wordpress.com over-blog.com overblog.com canalblog.com wixsite.com
netlify.app vercel.app pages.dev herokuapp.com substack.com tumblr.com hautetfort.com skyrock.com
""".split())  # fmt: skip
_PER_EDITION = ("wikipedia.org", "wikimedia.org", "wiktionary.org", "wikisource.org", "wikivoyage.org")


def site(url: str) -> str:
    """The registrable domain of a result (eTLD+1): ``immobilier.lefigaro.fr`` and ``www.lefigaro.fr`` are one
    site (``lefigaro.fr``), ``impots.gouv.fr`` and ``service-public.fr`` two; a Wikipedia language edition stays
    its own site (``fr.wikipedia.org``). The per-site cap and the diversity of an answer count with it."""
    host = domain(url)
    labels = host.split(".")
    if len(labels) <= 2 or re.fullmatch(r"[\d.]+", host):
        return host
    if any(host == d or host.endswith("." + d) for d in _PER_EDITION):
        return ".".join(labels[-3:])
    for n in (3, 2):
        if len(labels) > n and ".".join(labels[-n:]) in _SUFFIXES:
            return ".".join(labels[-(n + 1):])
    return ".".join(labels[-2:])


# A prior on the kind of source, not on its relevance: an official page moves up OFFICIAL_SHIFT ranks, a forum, a
# social network or a Q&A site moves down LOW_SHIFT ranks (moved here from crew.py, which uses the same lists for
# the reading order of a deep research). Measured on the fixed bench (official@3, useful@5, docs/measures).
OFFICIAL = re.compile(
    r"(?:^|\.)(?:insee\.fr|gouv\.fr|dares\.travail-emploi\.gouv\.fr|ined\.fr|europa\.eu|banque-france\.fr|"
    r"service-public\.fr|urssaf\.fr|cre\.fr|ademe\.fr|oecd\.org|ecb\.europa\.eu|bpifrance\.fr|caf\.fr|"
    r"ameli\.fr|legifrance\.gouv\.fr|francetravail\.fr|info-retraite\.fr|gov\.uk|gov|who\.int|un\.org)$",
    re.I,
)
LOW = re.compile(
    r"(?:^|\.)(?:reddit\.com|quora\.com|facebook\.com|linkedin\.com|x\.com|twitter\.com|youtube\.com|tiktok\.com|"
    r"pinterest\.\w+|instagram\.com|medium\.com|commentcamarche\.net|forum\.\w+|doctissimo\.fr|"
    r"answers\.com)$",
    re.I,
)
OFFICIAL_SHIFT = 2.5
LOW_SHIFT = 2.5


def prior(url: str) -> float:
    """Ranks a result moves by its kind of source: + official, − forum / social / Q&A, 0 otherwise."""
    host = domain(url)
    if OFFICIAL.search(host):
        return OFFICIAL_SHIFT
    if LOW.search(host):
        return -LOW_SHIFT
    return 0.0


def _url_rank(url: str) -> tuple:
    """How good a URL is to show and cite, among copies of one page: https, no mobile host, nothing to strip."""
    u = str(url or "")
    try:
        p = urlsplit(u)
    except ValueError:
        return (1, 1, 1, len(u))
    host = (p.hostname or "").lower()
    mobile = any(x in ("m", "mobile", "amp") for x in host.split(".")[:-2]) or host.endswith(".cdn.ampproject.org")
    noisy = bool(p.query) and urlencode(parse_qsl(p.query, keep_blank_values=True)) != urlencode(
        [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k)])  # fmt: skip
    amp = bool(re.search(r"/amp(/|$)|\.amp\.html?$", p.path or "", re.I))
    return (p.scheme != "https", mobile or amp, noisy, len(u))


def merge_copy(row: dict, other: dict) -> None:
    """Fold a second copy of the same page into ``row``: a missing title, date or image filled, the longer snippet,
    the cleaner URL (https, not mobile, no tracking)."""
    for f in ("title", "date", "image"):
        if not row.get(f) and other.get(f):
            row[f] = other[f]
    if len(str(other.get("snippet") or "")) > len(str(row.get("snippet") or "")):
        row["snippet"] = other["snippet"]
    if other.get("url") and _url_rank(other["url"]) < _url_rank(row.get("url") or ""):
        row["url"] = other["url"]


def dedupe(results: list[dict]) -> list[dict]:
    """One row per page (canonical URL), in the order of the first copy; the copies fill its gaps (merge_copy)."""
    rows: dict[str, dict] = {}
    for r in results:
        c = canonical(r.get("url") or "")
        if c in rows:
            merge_copy(rows[c], r)
        else:
            rows[c] = dict(r)
    return list(rows.values())


# words that say what kind of page is wanted, not what it is about: an off-topic page shares them as easily as a
# year (« Généalogie gratuite en ligne : les 4 meilleurs sites en 2026 » for « Star Academy audiences 2026 », live
# 04/12/2026). As 5-letter prefixes, like ``terms``.
GENERIC = set("""meill best top gratu free ligne onlin site sites liste list guide tuto tutor actua news info infos
nouve new lates derni recen aujou today annee year years mois month semai week jour day jours days tout savoir pdf
avis review revie""".split())  # fmt: skip


def _is_year(tok: str) -> bool:
    return len(tok) == 4 and tok.isdigit() and tok[:2] in ("19", "20")


def _names(query: str) -> list[str]:
    """The generic words that are part of a name, as folded phrases: next to a number that is not a year (« Top 14 »,
    « Info 3 »), or capitalised after a capitalised word (« Fox News », « Radio Free Europe »). Matched as a phrase
    in a result, never as a lone word (review 04/12/2026: « Top 14 classement » left with « classement » alone)."""
    toks = re.findall(r"\w+", str(query or ""))
    out: list[str] = []
    for i, tok in enumerate(toks):
        f = fold(tok)
        if f[:5] not in GENERIC:
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        prev = toks[i - 1] if i else ""
        if nxt.isdigit() and not _is_year(nxt):
            phrase = f"{f} {nxt}"
        elif prev and tok[:1].isupper() and prev[:1].isupper() and not prev.isdigit():
            phrase = f"{fold(prev)} {f}"
        else:
            continue
        if phrase not in out:
            out.append(phrase)
    return out


def content_terms(query: str) -> list[str]:
    """The query's terms that say what it is about: no year, no number, no generic word, but the names that hold one
    (« top 14 », « fox news », matched as phrases). A query made only of those (« meilleurs sites 2026 ») keeps its
    terms."""
    q = terms(query)
    names = _names(query)
    inside = {w[:5] for n in names for w in n.split()}
    kept = [t for t in q if not t.isdigit() and t not in GENERIC and t not in inside]
    return (names + kept) or q


def _need(content: list[str]) -> int:
    """Content terms a result must hold to be on topic: one for a query of up to four content words (« autre
    question sur le gazole », « Bundestagswahl Ergebnisse Wahlkreis München »), two from five (« résultats
    élections municipales 2026 Lyon Villeurbanne »), or one in the title."""
    return 1 if len(content) <= 4 else 2


def _flat(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9]+", fold(text))) + " "


def _hits(content: list[str], text: str) -> int:
    words, flat = set(terms(text)), None
    n = 0
    for t in content:
        if " " in t:
            flat = flat if flat is not None else _flat(text)
            n += f" {t} " in flat
        else:
            n += t in words
    return n


def on_topic(query: str, row: dict, content: list[str] | None = None) -> bool:
    content = content_terms(query) if content is None else content
    if not content:
        return True
    need = _need(content)
    title = str(row.get("title", ""))
    if _hits(content, f"{title} {row.get('snippet', '')} {row.get('url', '')}") >= need:
        return True
    return need > 1 and _hits(content, title) >= 1


def coverage(query: str, results: list[dict], loose: bool = False) -> float:
    """The share of results about the query: each holds its content terms (``on_topic``); ``loose``: any term of
    the query, a year or a generic word included (the check before 04/12/2026, kept to name why a page is weak)."""
    if not terms(query) or not results:
        return 0.0
    if loose:
        q = terms(query)
        hit = 0
        for r in results:
            text = set(terms(f"{r.get('title', '')} {r.get('snippet', '')} {r.get('url', '')}"))
            if any(t in text for t in q):
                hit += 1
        return hit / len(results)
    content = content_terms(query)
    return sum(1 for r in results if on_topic(query, r, content)) / len(results)


YEAR = re.compile(r"\b(20\d\d)\b")
MIN_YEAR_SHARE = 0.4


def years(text: str) -> list[str]:
    return list(dict.fromkeys(YEAR.findall(str(text or ""))))


def year_share(query: str, results: list[dict]) -> float | None:
    """The share of results that carry the year the query asks about (« aides rénovation 2026 ») in their title,
    snippet, URL or date; None when the query names no year."""
    asked = years(query)
    if not asked or not results:
        return None
    hit = sum(1 for r in results if any(y in f"{r.get('title', '')} {r.get('snippet', '')} {r.get('url', '')} "
                                             f"{r.get('date', '')}" for y in asked))  # fmt: skip
    return hit / len(results)


def quality(query: str, results: list[dict], down=(), asked=(), top: int | None = None) -> tuple[bool, list[str]]:
    """(good enough, reasons it is weak). ``down``: engines that did not answer; ``asked``: engines asked; ``top``:
    the results the model will read (the topic and the year are judged on them, never on the tail of the list).
    ``off_topic_year_only``: the results share only the year or a generic word with the query."""
    reasons = []
    if len(results) < MIN_RESULTS:
        reasons.append("few_results")
    if len({site(r.get("url") or "") for r in results}) < MIN_DOMAINS:
        reasons.append("few_domains")
    head = results[: max(top, MIN_RESULTS)] if top else results
    if terms(query) and coverage(query, head) < MIN_COVERAGE:
        # « off_topic_year_only » only when the query has a year, a number or a generic word to share
        loose = coverage(query, head, loose=True) >= MIN_COVERAGE and len(content_terms(query)) < len(terms(query))
        reasons.append("off_topic_year_only" if loose else "off_topic")
    share = year_share(query, head)
    if share is not None and share < MIN_YEAR_SHARE:  # « barème 2026 » answered with 2024 and 2025 pages
        reasons.append("wrong_year")
    asked = set(asked) | set(down)
    if asked and len(set(down)) * 2 > len(asked) and len(results) < DOWN_MAX_RESULTS:
        reasons.append("engines_down")
    return not reasons, reasons


def rrf(lists: list[tuple[str, list[dict]]], k: int = RRF_K, per_domain: int | None = PER_DOMAIN, query: str = "",
        weights: dict | None = None, use_prior: bool = True, tag: bool = True) -> list[dict]:  # fmt: skip
    """Merge ranked lists [(backend name, results)]: deterministic (ties by first appearance), dedup by canonical URL
    (copies merged by merge_copy: the first one's order, a missing title, date or image filled, the cleaner URL),
    ``engine`` = origin. The source prior moves a result a few ranks (official up, forums down), never more; at most
    ``per_domain`` results per site (None: no cap, a single-site backend such as Wikipedia). ``tag`` False: rows
    are not given an ``engine`` (one backend's own list, reordered by the prior only)."""
    weights = WEIGHTS if weights is None else weights
    score: dict[str, float] = {}
    first: dict[str, tuple[int, int]] = {}
    rows: dict[str, dict] = {}
    for li, (name, results) in enumerate(lists):
        w = weights.get(name, 1.0)
        for rank, r in enumerate(results, 1):
            c = canonical(r.get("url") or "")
            if not c:
                continue
            shift = prior(c) if use_prior else 0.0
            score[c] = score.get(c, 0.0) + w / (k + max(0.5, rank - shift))
            if c not in rows:
                rows[c], first[c] = (dict(r, engine=r.get("engine") or name) if tag else dict(r)), (rank, li)
            else:
                merge_copy(rows[c], r)
    if BM25_WEIGHT and query:
        keys = list(rows)
        b = bm25(query, [f"{rows[c].get('title', '')} {rows[c].get('snippet', '')}" for c in keys])
        top = max(b) if b and max(b) > 0 else 1.0
        for c, s in zip(keys, b, strict=True):
            score[c] += BM25_WEIGHT * s / top
    order = sorted(rows, key=lambda c: (-score[c], first[c]))
    out, per = [], {}
    for c in order:
        d = site(c)
        if per_domain is not None and per.get(d, 0) >= per_domain:
            continue
        per[d] = per.get(d, 0) + 1
        out.append(rows[c])
    return out


def cap_domains(results: list[dict], per_domain: int = PER_DOMAIN) -> list[dict]:
    out, per = [], {}
    for r in results:
        d = site(r.get("url") or "")
        if per.get(d, 0) >= per_domain:
            continue
        per[d] = per.get(d, 0) + 1
        out.append(r)
    return out


# ---------------------------------------------------------------- BM25 (Okapi, k1 = 1.2, b = 0.75)


def bm25(query: str, docs: list[str], k1: float = 1.2, b: float = 0.75) -> list[float]:
    q = terms(query)
    toks = [[w[:5] for w in re.findall(r"[a-z0-9]+", fold(d)) if w not in STOP] for d in docs]
    if not q or not toks:
        return [0.0] * len(docs)
    n = len(toks)
    avg = sum(len(t) for t in toks) / n or 1.0
    df = {t: sum(1 for d in toks if t in d) for t in q}
    out = []
    for d in toks:
        s = 0.0
        for t in q:
            f = d.count(t)
            if not f:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * len(d) / avg))
        out.append(s)
    return out


WINDOW = 1200  # a paragraph longer than this (a table, a PDF page, a single-newline extraction) is cut in windows
INTRO_MAX = 800


def _windows(para: str, size: int = WINDOW) -> list[tuple[str, str]]:
    """[(window, header)]: a long paragraph cut on its lines into windows of about ``size`` characters; a markdown
    table's header row (and its |---| line) is the ``header`` of each later window, so a row keeps its columns. A
    paragraph with no line break is cut on its sentences."""
    if len(para) <= size:
        return [(para, "")]
    lines = para.split("\n")
    if len(lines) == 1:
        lines = re.split(r"(?<=[.!?;])\s+", para)
    header = ""
    if len(lines) > 2 and lines[0].lstrip().startswith("|") and re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", lines[1]):
        header = lines[0] + "\n" + lines[1]
    out, cur = [], []
    for ln in lines:
        while len(ln) > size:  # one huge line: cut on spaces
            cut = ln[:size].rsplit(" ", 1)[0] or ln[:size]
            if cur:
                out.append("\n".join(cur))
                cur = []
            out.append(cut)
            ln = ln[len(cut):].lstrip()
        if cur and sum(len(x) + 1 for x in cur) + len(ln) > size:
            out.append("\n".join(cur))
            cur = []
        cur.append(ln)
    if cur:
        out.append("\n".join(cur))
    return [(w, header if i and header else "") for i, w in enumerate(out)]


def passages(query: str, text: str, budget: int, keep_intro: int = 1, top: int = 12) -> tuple[str, bool]:
    """(text within about ``budget`` characters, cut or not): the introduction (the first heading and the first
    paragraphs, up to INTRO_MAX), the passages that best match the query (BM25; a long paragraph — a table, a PDF
    page — scored by windows of its lines, a table row keeping its header), then their neighbours and the head of
    the page until the budget is used, in their original order, ``[…]`` where text was left out. Without a query,
    or when nothing matches it: the head of the page, never a heading alone."""
    if len(text) <= budget:
        return text, False
    head = text[:budget].rsplit(" ", 1)[0] + " […]"
    paras = [p for p in re.split(r"\n\s*\n|\n(?=#)", text) if p.strip()]
    if not query or not terms(query):
        return head, True
    pieces: list[tuple[str, str, int]] = []  # (text, table header, index of the paragraph it comes from)
    for pi, p in enumerate(paras):
        pieces += [(w, h, pi) for w, h in _windows(p)]
    if len(pieces) <= keep_intro:
        return head, True
    scores = bm25(query, [w for w, _, _ in pieces])
    if not any(x > 0 for x in scores):
        return head, True
    chosen: set[int] = set()
    used = 0

    def take(i: int) -> bool:
        nonlocal used
        cost = len(pieces[i][0]) + 2
        if i in chosen or used + cost > budget:
            return False
        chosen.add(i)
        used += cost
        return True

    intro = 0
    for i, (w, _, _) in enumerate(pieces):  # the introduction: the title and the first text, not the heading alone
        if intro >= INTRO_MAX or (intro and not w.lstrip().startswith("#") and intro + len(w) > INTRO_MAX):
            break
        if take(i):
            intro += len(w)
        if not w.lstrip().startswith("#") and intro >= 200:
            break
    best = [i for i in sorted(range(len(pieces)), key=lambda i: (-scores[i], i)) if scores[i] > 0][:top]
    for i in best:
        take(i)
    for dist in (1, 2, 3):  # the context of the matches: the text just before and after them
        for i in sorted(best):
            for j in (i - dist, i + dist):
                if 0 <= j < len(pieces):
                    take(j)
    for i in range(len(pieces)):  # the rest of the budget: the head of the page
        if used >= budget * 0.95:
            break
        take(i)
    out, prev = [], -1
    for i in sorted(chosen):
        w, header, pi = pieces[i]
        same = prev >= 0 and pieces[prev][2] == pi
        if prev >= 0 and i != prev + 1:
            out.append("\n\n[…]\n\n")
        elif same:
            out.append("\n")
        elif prev >= 0:
            out.append("\n\n")
        if header and not (same and i == prev + 1):
            w = header + "\n" + w
        out.append(w)
        prev = i
    if prev < len(pieces) - 1:
        out.append("\n\n[…]")
    return "".join(out)[: budget + 400], True


# ---------------------------------------------------------------- dates

_MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], 1)}  # fmt: skip
_MONTHS.update({m: i for i, m in enumerate(["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
                                            "septembre", "octobre", "novembre", "decembre"], 1)})  # fmt: skip


def norm_date(value, today: date | None = None) -> str:
    """AAAA-MM-JJ from an engine's date: ISO (``2026-11-28T08:00:00``), « 3 days ago », « November 28, 2026 »,
    « 28 novembre 2026 ». '' when it cannot be read (never a guess)."""
    s = " ".join(str(value or "").split())
    if not s:
        return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        except ValueError:
            return ""
    today = today or date.today()
    m = re.match(r"^(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago$", s, re.I)
    if m:
        n, unit = int(m[1]), m[2].lower()
        days = {"minute": 0, "hour": 0, "day": n, "week": 7 * n, "month": 30 * n, "year": 365 * n}[unit]
        return (today - timedelta(days=days)).isoformat()
    f = fold(s)
    m = re.match(r"^([a-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", f) or None
    if m and m[1] in _MONTHS:
        return _safe(int(m[3]), _MONTHS[m[1]], int(m[2]))
    m = re.match(r"^(\d{1,2})\s+([a-z]+)\.?\s+(\d{4})", f)
    if m and m[2] in _MONTHS:
        return _safe(int(m[3]), _MONTHS[m[2]], int(m[1]))
    try:
        return datetime.strptime(s[:31], "%a, %d %b %Y %H:%M:%S %z").date().isoformat()
    except ValueError:
        return ""


def _safe(y: int, mth: int, d: int) -> str:
    try:
        return date(y, mth, d).isoformat()
    except ValueError:
        return ""
