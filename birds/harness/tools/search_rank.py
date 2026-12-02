"""Pure ranking helpers of the web search (no I/O, no dependency): URL canonicalisation and dedup, the quality of an
engine's answer, reciprocal rank fusion, BM25 for tie-breaks and for read_page's passages, dates.

- ``quality``: an answer is weak with fewer than 3 results, fewer than 2 distinct domains, fewer than 40 % of the
  results holding a word of the query (accents folded, stop words out, 5-letter prefixes), or more than half of the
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

_TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|dclid|msclkid|mc_[a-z]+|ref|ref_src|igshid|_hsenc|_hsmi|xtor)$", re.I)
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


def canonical(url: str) -> str:
    """The URL two engines give for the same page: lower-case scheme and host, no ``www.`` / ``m.``, no tracking
    parameter, no fragment, no trailing slash, no ``/amp``. Used for dedup and for read_page's « was this a search
    result » check, never to fetch."""
    try:
        p = urlsplit(str(url or "").strip())
    except ValueError:
        return str(url or "")
    host = (p.hostname or "").lower().rstrip(".")
    for pre in ("www.", "m.", "amp."):
        if host.startswith(pre) and host.count(".") >= 2:
            host = host[len(pre):]
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    path = re.sub(r"/amp/?$", "", p.path or "")
    path = path.rstrip("/") or ""
    query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k)])
    scheme = (p.scheme or "https").lower()
    scheme = "https" if scheme in ("http", "https") else scheme
    return urlunsplit((scheme, host + port, path, query, ""))


def domain(url: str) -> str:
    host = urlsplit(canonical(url)).hostname or ""
    return host


def dedupe(results: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in results:
        c = canonical(r.get("url") or "")
        if c in seen:
            continue
        seen.add(c)
        out.append(r)
    return out


def coverage(query: str, results: list[dict]) -> float:
    q = terms(query)
    if not q or not results:
        return 0.0 if results else 0.0
    hit = 0
    for r in results:
        text = set(t for t in terms(f"{r.get('title', '')} {r.get('snippet', '')} {r.get('url', '')}"))
        if any(t in text for t in q):
            hit += 1
    return hit / len(results)


def quality(query: str, results: list[dict], down=(), asked=()) -> tuple[bool, list[str]]:
    """(good enough, reasons it is weak). ``down``: engines that did not answer; ``asked``: engines asked."""
    reasons = []
    if len(results) < MIN_RESULTS:
        reasons.append("few_results")
    if len({domain(r.get("url") or "") for r in results}) < MIN_DOMAINS:
        reasons.append("few_domains")
    if terms(query) and coverage(query, results) < MIN_COVERAGE:
        reasons.append("off_topic")
    asked = set(asked) | set(down)
    if asked and len(set(down)) * 2 > len(asked) and len(results) < DOWN_MAX_RESULTS:
        reasons.append("engines_down")
    return not reasons, reasons


def rrf(lists: list[tuple[str, list[dict]]], k: int = RRF_K, per_domain: int = PER_DOMAIN, query: str = "",
        weights: dict | None = None) -> list[dict]:  # fmt: skip
    """Merge ranked lists [(backend name, results)]: deterministic (ties by first appearance), dedup by canonical URL
    (the first copy's fields win, a missing date or image is taken from another copy), ``engine`` = origin."""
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
            score[c] = score.get(c, 0.0) + w / (k + rank)
            if c not in rows:
                rows[c], first[c] = dict(r, engine=r.get("engine") or name), (rank, li)
            else:
                for f in ("date", "image", "snippet"):
                    if not rows[c].get(f) and r.get(f):
                        rows[c][f] = r[f]
    if BM25_WEIGHT and query:
        keys = list(rows)
        b = bm25(query, [f"{rows[c].get('title', '')} {rows[c].get('snippet', '')}" for c in keys])
        top = max(b) if b and max(b) > 0 else 1.0
        for c, s in zip(keys, b, strict=True):
            score[c] += BM25_WEIGHT * s / top
    order = sorted(rows, key=lambda c: (-score[c], first[c]))
    out, per = [], {}
    for c in order:
        d = domain(c)
        if per.get(d, 0) >= per_domain:
            continue
        per[d] = per.get(d, 0) + 1
        out.append(rows[c])
    return out


def cap_domains(results: list[dict], per_domain: int = PER_DOMAIN) -> list[dict]:
    out, per = [], {}
    for r in results:
        d = domain(r.get("url") or "")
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


def passages(query: str, text: str, budget: int, keep_intro: int = 1, top: int = 6) -> tuple[str, bool]:
    """(text within ``budget`` characters, cut or not): the introduction, then the paragraphs that best match the
    query (BM25), in their original order, ``[…]`` where paragraphs were left out. Without a query: the head."""
    if len(text) <= budget:
        return text, False
    paras = [p for p in re.split(r"\n\s*\n|\n(?=#)", text) if p.strip()]
    if not query or not terms(query) or len(paras) <= keep_intro:
        return text[:budget].rsplit(" ", 1)[0] + " […]", True
    scores = bm25(query, paras)
    chosen = set(range(min(keep_intro, len(paras))))
    used = sum(len(paras[i]) for i in chosen)
    for i in sorted(range(len(paras)), key=lambda i: (-scores[i], i)):
        if len(chosen) >= keep_intro + top or scores[i] <= 0:
            break
        if i in chosen or used + len(paras[i]) > budget:
            continue
        chosen.add(i)
        used += len(paras[i])
    out, prev = [], -1
    for i in sorted(chosen):
        if prev >= 0 and i != prev + 1:
            out.append("[…]")
        out.append(paras[i][:budget])
        prev = i
    if prev < len(paras) - 1:
        out.append("[…]")
    return "\n\n".join(out)[: budget + 200], True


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
