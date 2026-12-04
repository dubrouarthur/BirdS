"""Search backends for web_search, asked in this order (docs/SEARCH.md):

1. Brave     (``brave_api_key``)   Brave Search API, https://api.search.brave.com/res/v1/web/search: the licensed
                                   index first, within the operator's monthly cap (tools/search_spend.py)
2. SearXNG   (``searxng_urls``)    self-hosted meta search, JSON API, the free fallback (and the first news source);
                                   with several instances a ``SearxngPool`` rotates the first one and hedges to the
                                   next (slow or weak answer), RRF fusion. ``BIRD_SEARCH_PRIMARY=searxng``: 2 before 1
3. Tavily    (``tavily_api_key``)  Tavily Search API, POST https://api.tavily.com/search (a second licensed index)
   Relay     (``search_relay_url``) Bird local: the hosted chat's search, through its search-only relay
4. Wikipedia (default, no key)     MediaWiki Action API of fr/en.wikipedia.org, its REST twin, then Wikimedia
                                   Enterprise when configured; a hosted Kiwix copy (``BIRD_KIWIX_URL``) before it

Every backend has ``name`` (stable id), ``label`` (shown in the UI) and ``search(query, n, lang=..., *, deadline=None,
recency=None)`` returning ``[{"title", "url", "snippet", "date"?, "image"?}]``; ``search_with_info`` returns
``(results, info)`` without shared state (the relay is called from several threads at once). ``FallbackSearch`` walks
the chain within one time budget (tools/search_budget.py), skips backends whose breaker is open, passes to the next
one on an error, an empty list or a weak answer (tools/search_rank.py), merges weak answers with the next one
(reciprocal rank fusion) instead of replacing them, and records every step in ``info["tried"]``.

The backend URLs are fixed here or set by the operator, never by the model, so they are not subject to the read_page
egress policy; each call has a timeout (cut to the time left) and a response size cap.
"""

from __future__ import annotations

import html
import inspect
import json
import logging
import re
import threading
from concurrent.futures import TimeoutError as FuturesTimeout
from datetime import UTC

from birds.harness import cachepolicy
from birds.harness.tools import search_rank as R
from birds.harness.tools.search_budget import (
    BREAKERS,
    CACHE,
    CACHE_TTL_DAY_S,
    CACHE_TTL_S,
    CACHE_TTL_WEAK_S,
    NEWS_TTL_S,
    POOL_SHARE,
    RESERVE_S,
    STATS,
    Deadline,
    breaker_code,
    key_of,
    now,
    real,
    timeout_for,
)
from birds.harness.tools.search_spend import SPEND

USER_AGENT = "BirdAssistant/0.3 (bot; small work assistant{contact}) httpx"
MAX_BYTES = 1_000_000
CACHE_TTL = 6 * 3600.0  # a Wikipedia search answer is kept this long (process-wide cache of the open-data tools)
RECENCY = ("day", "week", "month", "year")
log = logging.getLogger("bird.search")


def user_agent(contact: str | None = None) -> str:
    """Descriptive User-Agent as Wikimedia's policy requires: name/version (contact) library. Without a contact of
    the operator's (``BIRD_SEARCH_CONTACT``), Bird's public page: a UA without one is throttled or refused (403)."""
    from birds.harness.wikimedia import CONTACT_URL

    return USER_AGENT.format(contact=f"; {contact or CONTACT_URL}")


def _locale(lang: str | None) -> str:
    """The language-region code engines expect: fr-FR / en-US (SearXNG, Brave's ui_lang); an English query of a
    French conversation (``QueryLang("en", region="fr")``): plain ``en`` (English pages, wherever they are)."""
    if region_of(lang) != str(lang or ""):
        return str(lang)
    return {"fr": "fr-FR", "en": "en-US"}.get(str(lang or ""), str(lang or ""))


class QueryLang(str):
    """The language of one query string (``"en"``) that keeps the conversation's region (``region="fr"``): an English
    technical query of a French conversation is searched in English, still from France (Brave's ``country``)."""

    region: str = ""

    def __new__(cls, value: str, region: str = ""):
        obj = super().__new__(cls, value)
        obj.region = region or value
        return obj


def region_of(lang) -> str:
    return getattr(lang, "region", "") or str(lang or "")


def _recency(value) -> str | None:
    return value if value in RECENCY else None


class SearchError(Exception):
    """A search backend failed in a way worth telling the user. ``code`` is stable (UI translation); ``tried`` is the
    trace of the chain when every backend failed."""

    def __init__(self, code: str, message: str, retry_after: float | None = None, tried: list | None = None):
        super().__init__(message)
        self.code, self.retry_after, self.tried = code, retry_after, tried


def _status_error(r, label: str) -> SearchError:
    if r.status_code in (401, 403):
        return SearchError("search_unauthorized", f"{label} refused the API key (HTTP {r.status_code})")
    if r.status_code in (402, 432, 433):
        return SearchError("search_quota", f"{label}: search quota or plan limit reached (HTTP {r.status_code})")
    if r.status_code == 429:
        return SearchError("search_rate_limited", f"{label} is rate limiting searches (HTTP 429)", _retry_after(r))
    if r.status_code in (400, 422):
        return SearchError("search_bad_request", f"{label} rejected the query (HTTP {r.status_code})")
    return SearchError("search_failed", f"{label} failed (HTTP {r.status_code})")


def _json(r, label: str = "the search service") -> dict:
    if r.status_code >= 400:
        raise _status_error(r, label)
    if len(r.content) > MAX_BYTES:
        raise ValueError("search response too large")
    data = r.json()
    return data if isinstance(data, dict) else {}


def _retry_after(r) -> float | None:
    try:
        return float(r.headers.get("retry-after") or "")
    except ValueError:
        return None


def _image(url) -> dict:
    """{"image": url} for an absolute https image URL a backend tied to one result, else {} (never shown to the
    model; the web app proxies it through /api/img, see birds.web.server)."""
    url = str(url or "").strip()
    return {"image": url} if url.startswith("https://") and len(url) <= 2048 else {}


def _clean(text) -> str:
    text = re.sub(r"<[^>]+>", "", str(text or ""))
    return " ".join(html.unescape(text).split())


def code_of(exc: BaseException) -> str:
    """The stable code of a backend failure (trace, breaker, UI)."""
    import httpx

    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        return code
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    return "search_failed"


# Engines a SearXNG instance can query without a key or a CAPTCHA, asked by name when its default engines answer
# nothing (``engines=`` reaches an engine even when the instance has it off). Probe of the production instance,
# 28/11/2026: duckduckgo (CAPTCHA) and google cse (suspended) answered 0 results; bing 10, yahoo 7; qwant « access
# denied ». The Brave scraper is out (429 then suspended 300 s from Railway, logs 29/11-02/12; deploy/searxng/
# settings.yml has it off): Bird asks the Brave API itself. Every name here must be enabled in settings.yml
# (tests/test_deploy.py); wikipedia answers when the general engines are blocked. ``BIRD_SEARXNG_FALLBACK``
# overrides the list.
FALLBACK_ENGINES = ("bing", "yahoo", "wikipedia")
DEGRADED_S = 300.0  # once the default engines failed, the fallback engines are asked first for this long
_DEGRADED: dict[str, float] = {}
_TIME_RANGE = {"day": "day", "week": "week", "month": "month", "year": "year"}
# strict: a product decision (tests/test_safety.py). The plan's « moderate if it gives more results » needs the live
# measure (scripts/search_record.py --safesearch 1 vs 2); Bird's own adult filter stays the real guard either way
SAFESEARCH = 2


def fallback_engines() -> tuple[str, ...]:
    import os

    raw = os.environ.get("BIRD_SEARXNG_FALLBACK")
    if raw is None:
        return FALLBACK_ENGINES
    return tuple(e.strip() for e in raw.split(",") if re.fullmatch(r"[\w .-]{2,40}", e.strip()))


def _down(data: dict) -> list[str]:
    return [str(e[0]) for e in data.get("unresponsive_engines") or [] if isinstance(e, (list, tuple)) and e]


class SearxngBackend:
    """SearXNG JSON API (`/search?format=json`; the instance must enable the json format).

    The base URL is set by the operator, not by the model, so it may be a local address. ``key``: the gate's shared
    secret (deploy/searxng-gate), sent as ``X-Bird-Search-Key``, never logged. An answer with no result while engines
    were unresponsive (CAPTCHA, suspended, timeout) is an outage, not « no results »: the keyless fallback engines are
    asked by name, and when they answer nothing either a ``search_unavailable`` error lets the chain go on. Both
    modes drop the engines' own redirect pages and put article pages before home pages. ``info`` says which engines
    answered and which did not (the chain's quality check reads them).
    """

    name, label = "searxng", "SearXNG"
    TIMEOUT = 6.0  # the instance's own max_request_timeout is 5 s

    def __init__(self, base_url: str, http, timeout: float = TIMEOUT, clock=None, key: str | None = None):
        self.url, self.http, self.timeout = base_url.rstrip("/") + "/search", http, timeout
        self.clock = clock or now
        self.key = key or None
        self.last: dict = {}

    def __repr__(self) -> str:  # never the URL's secret parts nor the key
        return f"SearxngBackend(label={self.label!r})"

    def _headers(self) -> dict:
        return {"X-Bird-Search-Key": self.key} if self.key else {}

    def params(self, query: str, lang: str | None, engines=(), recency: str | None = None) -> dict:
        params = {"q": query, "format": "json", "safesearch": SAFESEARCH,
                  **({"language": _locale(lang)} if lang else {})}  # fmt: skip
        if engines:
            params["engines"] = ",".join(engines)
        if _recency(recency):
            params["time_range"] = _TIME_RANGE[recency]
        return params

    def _ask(self, query: str, lang: str | None, engines=(), deadline=None, recency=None) -> dict:
        r = self.http.get(self.url, params=self.params(query, lang, engines, recency), headers=self._headers(),
                          timeout=timeout_for(deadline, self.timeout))  # fmt: skip
        return _json(r, self.label)

    def search(self, query: str, n: int, lang: str | None = None, *, deadline=None, recency=None) -> list[dict]:
        results, self.last = self.search_with_info(query, n, lang, deadline=deadline, recency=recency)
        return results

    def search_with_info(self, query, n, lang=None, *, deadline=None, recency=None) -> tuple[list[dict], dict]:
        spare = fallback_engines()
        degraded = _DEGRADED.get(self.url, 0.0) > self.clock()
        data = self._ask(query, lang, spare if degraded and spare else (), deadline, recency)
        down = _down(data)
        used = "fallback" if degraded and spare else "default"
        room = deadline is None or deadline.left() > 1
        if not data.get("results") and down and spare and not degraded and room:
            _DEGRADED[self.url] = self.clock() + DEGRADED_S
            data, used = self._ask(query, lang, spare, deadline, recency), "fallback"
            down = _down(data)
        elif not data.get("results") and down and degraded and spare and room:
            # degraded, and the fallback engines fail now: the default engines may be back (symmetric to the step
            # above); without this, a healthy instance stays « blocked » for the rest of DEGRADED_S
            data, used = self._ask(query, lang, (), deadline, recency), "default"
            down = _down(data)
        raw = [x for x in data.get("results") or [] if isinstance(x, dict)]
        alive = sorted({str(e) for x in raw for e in (x.get("engines") or [])})
        raw = [x for x in raw if _link(x.get("url"))]  # bing.com/ck/…, in.bing.com/: never a source
        raw = _demote_homes(query, raw)
        if not raw and down:
            raise SearchError("search_unavailable", f"{self.label}: no engine answered ({', '.join(down[:4])})")
        if raw and used == "default":
            _DEGRADED.pop(self.url, None)
        out = []
        for x in R.dedupe(raw):  # the whole list (up to KEEP × n): the chain caps per site, then cuts at n
            date = R.norm_date(x.get("publishedDate") or x.get("pubdate"))
            out.append({"title": _clean(x.get("title")), "url": str(x.get("url") or ""),
                        "snippet": _clean(x.get("content"))[:600], **({"date": date} if date else {}),
                        **_image(x.get("thumbnail") or x.get("img_src"))})  # fmt: skip
            if len(out) >= KEEP * n:
                break
        info = {"backend": self.name, "label": self.label, "engines": used, **({"down": down[:6]} if down else {}),
                **({"asked": sorted(set(alive) | set(down))} if alive or down else {})}  # fmt: skip
        return out, info

    def news(self, query: str, n: int, lang: str | None = None, *, deadline=None) -> list[dict]:
        """Headlines of the last 24 hours: SearXNG's « news » category (``time_range=day``). Title, link, date and
        the engine's own source name only: the morning brief shows headlines and links, never article text.
        ``deadline``: the news budget (search_budget.Deadline), the instance's own timeout cut to it."""
        # Yahoo News has no time_range support: with « day » SearXNG skips it and nothing comes back. Yahoo News is
        # English-language (US outlets whatever the locale): asked without time_range in English only, kept to the
        # past 36 hours by its own dates. In French the request stays « day » (Wikinews, rarely fresh) and the chain
        # goes on to Brave News, which has French outlets. Bing News (back in the default with image 2026.12.1,
        # docs/measures/searxng-evolve-2026-12-02.md) gives no date at all: an undated headline is never kept,
        # whatever the language, so it cannot pass for today's nor stop the chain before Brave News's dated ones.
        english = (lang or "").lower().startswith("en")
        params = {"q": query, "format": "json", "safesearch": SAFESEARCH, "categories": "news",
                  **({} if english else {"time_range": "day"}), **({"language": _locale(lang)} if lang else {})}  # fmt: skip
        data = _json(self.http.get(self.url, params=params, headers=self._headers(),
                                   timeout=timeout_for(deadline, self.timeout)), self.label)  # fmt: skip
        out = []
        for x in data.get("results") or []:
            date = (x.get("publishedDate") or x.get("pubdate")) if isinstance(x, dict) else None
            if not _dated(date) or (english and not _fresh(date, hours=36)):
                continue
            if isinstance(x, dict) and _news_link(x.get("url")):
                out.append({"title": _clean(x.get("title")), "url": str(x.get("url")), "date":
                            str(x.get("publishedDate") or x.get("pubdate") or "")[:32],
                            "outlet": _clean(x.get("source") or "")[:60]})  # fmt: skip
        return out[:n]


_ENGINE_HOSTS = re.compile(r"(^|\.)(bing|yahoo|brave|duckduckgo|google|msn)\.[a-z.]+$")
_ENGINE_PATHS = ("/search", "/ck/", "/aclick", "/go/", "/url", "/r/")


def _link(url) -> bool:
    """A usable result link: http(s), a real host, and not the search engine's own home or redirect page
    (``in.bing.com/``, ``bing.com/ck/…``). A site's home page stays: it is the answer to « le site de la mairie »."""
    from urllib.parse import urlsplit

    try:
        p = urlsplit(str(url or ""))
    except ValueError:
        return False
    host = p.hostname or ""
    engine_page = _ENGINE_HOSTS.search(host) and (p.path.strip("/") == "" or p.path.startswith(_ENGINE_PATHS))
    return p.scheme in ("http", "https") and "." in host and not engine_page


def _dated(date) -> bool:
    """A headline with a readable ISO date (Bing News gives none: such a headline is never shown as the day's)."""
    from datetime import datetime

    try:
        datetime.fromisoformat(str(date or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _fresh(date, hours: float, now=None) -> bool:
    """A headline dated within the last ``hours`` (ISO date, naive = UTC). No date or an unreadable one: not fresh."""
    from datetime import datetime

    try:
        d = datetime.fromisoformat(str(date or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    d = d if d.tzinfo else d.replace(tzinfo=UTC)
    age = ((now or datetime.now(UTC)) - d).total_seconds()
    return -3600 <= age <= hours * 3600


def _news_link(url) -> bool:
    """A headline's link: an article of an outlet, never a page of the search engine itself (« bing.com/news/… »)."""
    from urllib.parse import urlsplit

    try:
        host = urlsplit(str(url or "")).hostname or ""
    except ValueError:
        return False
    return _link(url) and not _ENGINE_HOSTS.search(host)


KEEP = 3  # a backend returns up to KEEP × n results: the per-site cap and the adult filter run before the cut at n


def _demote_homes(query: str, raw: list[dict]) -> list[dict]:
    """The engines' order, except a bare home page that is neither the engines' first answer nor about the query
    (its host or title holds none of the query's words): moved after the pages. « site officiel de la CAF »:
    ``caf.fr/`` ranked first stays first. At most one home page keeps its rank."""
    words = R.terms(query)
    out, late, kept = [], [], 0
    for i, x in enumerate(raw):
        url = x.get("url")
        if _article(url):
            out.append(x)
            continue
        own = R.terms(f"{R.domain(url).replace('.', ' ')} {x.get('title') or ''}")
        on_subject = i == 0 or any(t in own for t in words)
        if on_subject and not kept:
            kept += 1
            out.append(x)
        else:
            late.append(x)
    return out + late


def _article(url) -> bool:
    """A result that points at a page: an http(s) URL with a host and a path (not a bare home page)."""
    from urllib.parse import urlsplit

    try:
        p = urlsplit(str(url or ""))
    except ValueError:
        return False
    return p.scheme in ("http", "https") and "." in p.netloc and (p.path.strip("/") != "" or bool(p.query))


def probe(base_url: str, http, *, query: str = "Paris", timeout: float = 4.0, lang: str = "fr",
          key: str | None = None) -> dict:  # fmt: skip
    """The health of a SearXNG instance (``/api/health/full``): results on a canary query sent with the same
    parameters as a real search (language, safesearch, gate key), the engines that answered, the unresponsive ones
    and why, and whether the fallback engines answer. Never raises; never shows the URL."""
    import time

    b = SearxngBackend(base_url, http, key=key)
    out: dict = {"backend": "searxng", "query": query}
    t0 = time.monotonic()
    for which, engines in (("default", ()), ("fallback", fallback_engines())):
        if which == "fallback" and (out.get("results") or not engines):
            break
        try:
            r = http.get(b.url, params=b.params(query, lang, engines), headers=b._headers(), timeout=timeout)
            data = _json(r, "SearXNG")
        except Exception as e:  # noqa: BLE001 - the probe reports, never raises
            out[which] = {"ok": False, "error": e.code if isinstance(e, SearchError) else type(e).__name__}
            continue
        results = data.get("results") or []
        alive = sorted({str(en) for x in results for en in (x.get("engines") or [])})
        down = [{"engine": str(e[0]), "why": str(e[1])[:80] if len(e) > 1 else ""}
                for e in data.get("unresponsive_engines") or [] if isinstance(e, (list, tuple)) and e]  # fmt: skip
        out[which] = {"ok": bool(results), "results": len(results), "alive": alive, "unresponsive": down,
                      **({"engines": list(engines)} if engines else {})}  # fmt: skip
        out["results"] = out.get("results", 0) or len(results)
    out["ok"] = bool((out.get("default") or {}).get("ok"))
    out["degraded"] = not out["ok"] and bool((out.get("fallback") or {}).get("ok"))
    out["seconds"] = round(time.monotonic() - t0, 2)
    return out


def engine_errors(base_url: str, http, *, key: str | None = None, timeout: float = 4.0) -> dict | None:
    """Per-engine error counts of a SearXNG instance (``/stats/errors``, ``enable_metrics: true``, through the gate
    with its key): {engine: errors}, the 12 worst. None when the instance does not expose them. Never raises."""
    try:
        r = http.get(base_url.rstrip("/") + "/stats/errors", headers={"X-Bird-Search-Key": key} if key else {},
                     timeout=timeout)  # fmt: skip
        data = r.json() if r.status_code == 200 and len(r.content) < MAX_BYTES else None
    except Exception:  # noqa: BLE001 - a health detail, never an error
        return None
    if not isinstance(data, dict):
        return None
    counts = {}
    for engine, errors in data.items():
        if isinstance(errors, list):
            counts[str(engine)[:40]] = sum(int(e.get("count") or 1) if isinstance(e, dict) else 1 for e in errors)
    return dict(sorted(counts.items(), key=lambda kv: -kv[1])[:12])


class BraveBackend:
    """Brave Search API (web results). Docs: https://api-dashboard.search.brave.com/app/documentation (``country``,
    ``search_lang``, ``ui_lang`` and ``freshness``; without a country Brave answers for the United States)."""

    name, label = "brave", "Brave Search"
    costly = True  # a paid credit per call: never asked for the alternative query
    URL = "https://api.search.brave.com/res/v1/web/search"
    FRESHNESS = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}

    def __init__(self, api_key: str, http, timeout: float = 6.0, sleep=None, retries: int = 1, spend=None):
        import time

        self.key, self.http, self.timeout = api_key, http, timeout
        self.sleep, self.retries = sleep or time.sleep, retries
        self.spend = spend or SPEND["brave"]  # the operator's monthly cap (BIRD_BRAVE_MONTHLY_CAP), search_spend.py
        self.last: dict = {}

    def __repr__(self) -> str:
        return "BraveBackend(key=set)"

    @staticmethod
    def limit_error(r) -> SearchError:
        """429 from Brave: X-RateLimit-Remaining / -Reset hold one comma-separated value per window
        (per second, per month). A monthly remaining of 0 means the plan's quota is used up."""

        def values(name):
            try:
                return [float(x) for x in (r.headers.get(name) or "").split(",") if x.strip()]
            except ValueError:
                return []

        remaining, reset = values("x-ratelimit-remaining"), values("x-ratelimit-reset")
        if len(remaining) > 1 and remaining[-1] <= 0:
            return SearchError(
                "search_quota",
                "Brave Search: the monthly search quota is used up (HTTP 429)",
                reset[-1] if len(reset) > 1 else None,
            )
        return SearchError(
            "search_rate_limited", "Brave Search is rate limiting searches (HTTP 429)", reset[0] if reset else None
        )

    @classmethod
    def params(cls, query: str, n: int, lang: str | None, recency: str | None) -> dict:
        country = {"fr": "FR", "en": "US"}.get(region_of(lang))
        return {
            "q": query,
            "count": max(1, min(KEEP * int(n), 20)),  # one credit whatever the count: the cap per site needs more
            # an English query of a French chat: no language filter (Brave's search_lang is a hard one), same country
            **({"search_lang": str(lang), "ui_lang": _locale(lang)} if lang in ("fr", "en")
               and region_of(lang) == str(lang) else {}),
            **({"country": country} if country else {}),
            **({"freshness": cls.FRESHNESS[recency]} if _recency(recency) else {}),
            "extra_snippets": "true",
            "safesearch": "strict",
        }

    def search(self, query: str, n: int, lang: str | None = None, *, deadline=None, recency=None) -> list[dict]:
        results, self.last = self.search_with_info(query, n, lang, deadline=deadline, recency=recency)
        return results

    def search_with_info(self, query, n, lang=None, *, deadline=None, recency=None) -> tuple[list[dict], dict]:
        _within_budget(self)
        params = self.params(query, n, lang, recency)
        headers = {"Accept": "application/json", "X-Subscription-Token": self.key}
        r = self.http.get(self.URL, params=params, headers=headers, timeout=timeout_for(deadline, self.timeout))
        if r.status_code == 429:
            err = self.limit_error(r)
            wait = max(1.0, err.retry_after or 1.0)
            room = deadline is None or deadline.left() > wait + 2.0
            if err.code == "search_rate_limited" and (err.retry_after or 0) <= 2 and self.retries and room:
                self.sleep(wait)  # per-second window: one polite retry, only when the budget allows it
                r = self.http.get(self.URL, params=params, headers=headers,
                                  timeout=timeout_for(deadline, self.timeout))  # fmt: skip
                if r.status_code == 429:
                    raise self.limit_error(r)
            else:
                raise err
        _billed(self, r)
        results = ((_json(r, self.label).get("web") or {}).get("results")) or []
        out = []
        for x in results[: KEEP * n]:
            if not isinstance(x, dict):
                continue
            extra = " ".join(_clean(e) for e in (x.get("extra_snippets") or [])[:2] if isinstance(e, str))
            snippet = _clean(x.get("description")) + (" " + extra if extra else "")
            date = R.norm_date(x.get("page_age")) or R.norm_date(x.get("age"))
            thumb = x.get("thumbnail") if isinstance(x.get("thumbnail"), dict) else {}
            image = _image(thumb.get("src")) if not thumb.get("logo") else {}  # Brave's own image proxy
            out.append({"title": _clean(x.get("title")), "url": x.get("url") or "", "snippet": snippet[:600],
                        **({"date": date} if date else {}), **image})  # fmt: skip
        return out, {"backend": self.name, "label": self.label}

    NEWS_URL = "https://api.search.brave.com/res/v1/news/search"

    def news(self, query: str, n: int, lang: str | None = None, *, deadline=None) -> list[dict]:
        """Brave's News Search (``freshness=pd``: the past day). Title, link, age and the outlet's host only."""
        _within_budget(self)
        params = {"q": query, "count": max(1, min(int(n), 20)), "freshness": "pd", "safesearch": "strict",
                  **({"search_lang": lang} if lang else {}), **({"country": "fr"} if lang == "fr" else {})}  # fmt: skip
        headers = {"Accept": "application/json", "X-Subscription-Token": self.key}
        r = self.http.get(self.NEWS_URL, params=params, headers=headers, timeout=timeout_for(deadline, self.timeout))
        if r.status_code == 429:
            raise self.limit_error(r)
        _billed(self, r)
        out = []
        for x in _json(r, self.label).get("results") or []:
            if isinstance(x, dict) and _news_link(x.get("url")):
                meta = x.get("meta_url") if isinstance(x.get("meta_url"), dict) else {}
                out.append({"title": _clean(x.get("title")), "url": str(x.get("url")),
                            "date": str(x.get("page_age") or "")[:32] or _clean(x.get("age"))[:32],
                            "outlet": _clean(meta.get("hostname") or "")[:60]})  # fmt: skip
        return out[:n]


def _within_budget(backend) -> None:
    """A licensed API past the operator's monthly cap is not asked: ``search_budget`` (no breaker), the free tiers
    answer (tools/search_spend.py)."""
    spend = getattr(backend, "spend", None)
    if spend is not None and not spend.allow():
        raise SearchError("search_budget", f"{backend.label}: the monthly budget set by the operator is used up")


def _billed(backend, r) -> None:
    """One billed request: a 2xx answer (a refused key, a quota or a rate limit is not billed)."""
    spend = getattr(backend, "spend", None)
    if spend is not None and 200 <= r.status_code < 300:
        spend.spend(1)


class TavilyBackend:
    """Tavily Search API. Docs: https://docs.tavily.com/documentation/api-reference/endpoint/search (``country``
    for the general topic, ``time_range``)."""

    name, label = "tavily", "Tavily"
    costly = True
    URL = "https://api.tavily.com/search"
    COUNTRY = {"fr": "france", "en": "united states"}

    def __init__(self, api_key: str, http, timeout: float = 8.0, spend=None):
        self.key, self.http, self.timeout = api_key, http, timeout
        self.spend = spend or SPEND["tavily"]  # BIRD_TAVILY_MONTHLY_CAP
        self.last: dict = {}

    def __repr__(self) -> str:
        return "TavilyBackend(key=set)"

    def search(self, query: str, n: int, lang: str | None = None, *, deadline=None, recency=None) -> list[dict]:
        results, self.last = self.search_with_info(query, n, lang, deadline=deadline, recency=recency)
        return results

    def search_with_info(self, query, n, lang=None, *, deadline=None, recency=None) -> tuple[list[dict], dict]:
        _within_budget(self)
        body = {"query": query, "max_results": max(1, min(KEEP * int(n), 20)), "search_depth": "basic",
                "topic": "general",
                **({"country": self.COUNTRY[region_of(lang)]} if region_of(lang) in self.COUNTRY else {}),
                **({"time_range": recency} if _recency(recency) else {})}  # fmt: skip
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        r = self.http.post(self.URL, json=body, headers=headers, timeout=timeout_for(deadline, self.timeout))
        _billed(self, r)
        out = []
        for x in (_json(r, self.label).get("results") or [])[: KEEP * n]:
            if isinstance(x, dict):
                date = R.norm_date(x.get("published_date"))
                out.append({"title": _clean(x.get("title")), "url": x.get("url") or "",
                            "snippet": _clean(x.get("content"))[:600], **({"date": date} if date else {})})  # fmt: skip
        return out, {"backend": self.name, "label": self.label}


class _Refused(Exception):
    """One Wikipedia API refused or failed (429 / 403 / 5xx, timeout, connection, non-JSON, a JSON error such as
    maxlag): its twin is asked next. ``status`` 0 for a transport failure, -1 for a timeout."""

    def __init__(self, status: int, wait: float | None):
        super().__init__(f"HTTP {status}" if status > 0 else "no answer")
        self.status, self.wait = status, wait


ENTERPRISE_MIN_S = 1.5  # below this, Wikimedia Enterprise is not asked


class WikipediaBackend:
    """Wikipedia full-text search with the intro of each page, from the MediaWiki Action API, else its twin.

    No key. Encyclopaedic, not news: fine for facts, definitions, organisations; weak for prices, rates or
    anything recent. The language follows the conversation (fr or en). Wikimedia asks API clients for a
    descriptive User-Agent with a contact (https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)
    and limits unauthenticated clients (https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits): 200 requests a
    minute, 3 at once, ``Retry-After`` honoured. The Action API (``w/api.php``) and the REST API answer
    independently, so when one fails (429 / 403 / 5xx, timeout, connection, an HTML page, a JSON error such as
    ``maxlag``) the other one (``w/rest.php/v1/search/page``) is asked, then Wikimedia Enterprise when the server holds
    its credentials, for a title only (from opensearch, or a short query). A short ``Retry-After`` (≤ 3 s) is waited
    for once when the budget allows it; a longer one keeps that API aside meanwhile. Answers are cached
    (``CACHE_TTL``); never more than 3 Wikimedia requests at once in the process.
    """

    name = "wikipedia"
    honours_recency = False  # an encyclopedia: no freshness filter, its pages are never « today's » news
    LANGS = ("fr", "en")
    _warned: set = set()

    def __init__(
        self, http, timeout: float = 5.0, contact: str | None = None, lang: str = "fr", sleep=None, retries: int = 1,
        enterprise=None,
    ):  # fmt: skip
        import time

        from birds.harness import wikimedia

        self.http, self.timeout, self.default_lang = http, timeout, lang if lang in self.LANGS else "fr"
        self.sleep, self.retries = sleep or time.sleep, retries
        self.headers = {"User-Agent": user_agent(contact), "Accept": "application/json"}
        self.enterprise = enterprise if enterprise is not None else wikimedia.enterprise()
        self.last: dict = {}

    @property
    def label(self) -> str:
        return self.label_for(self.default_lang)

    @staticmethod
    def label_for(lang: str | None) -> str:
        return "Wikipedia (en)" if lang == "en" else "Wikipédia"

    def _get(self, url: str, params: dict, deadline=None):
        from urllib.parse import urlsplit

        import httpx

        from birds.harness import wikimedia

        try:
            with wikimedia.slot(urlsplit(url).hostname, error=lambda: _Refused(503, None)):
                r = self.http.get(url, params=params, headers=self.headers, timeout=timeout_for(deadline, self.timeout))
        except httpx.TimeoutException:
            raise _Refused(-1, None) from None  # no answer in time: the twin API
        except httpx.HTTPError:
            raise _Refused(0, None) from None  # connection refused or cut: the twin API
        if r.status_code in wikimedia.FAILOVER or r.status_code >= 500:
            raise _Refused(r.status_code, _retry_after(r))
        return r

    @staticmethod
    def _data(r, label: str) -> dict:
        """The JSON of an answer; an HTML page or an API error in a 200 (maxlag, ratelimited) is a failure."""
        try:
            data = _json(r, label)
        except ValueError:
            raise _Refused(502, None) from None
        err = data.get("error")
        if isinstance(err, dict):
            raise _Refused(503 if err.get("code") in ("maxlag", "ratelimited") else 502, _retry_after(r))
        return data

    def _action(self, query: str, n: int, lang: str, deadline=None) -> list[dict]:
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": n,
            "prop": "extracts|info|pageimages",
            "piprop": "thumbnail",  # pilicense stays at its default, "free": free-licence images only
            "pithumbsize": 640,
            "pilimit": n,
            "exintro": 1,
            "explaintext": 1,
            "exsentences": 4,
            "exlimit": n,
            "inprop": "url",
            "utf8": 1,
        }  # no maxlag: it is meant for bots that write, not for an interactive read
        r = self._get(f"https://{lang}.wikipedia.org/w/api.php", params, deadline)
        pages = ((self._data(r, self.label_for(lang)).get("query") or {}).get("pages")) or []
        pages = sorted((p for p in pages if isinstance(p, dict)), key=lambda p: p.get("index") or 0)
        return [
            {
                "title": _clean(p.get("title")),
                "url": p.get("fullurl")
                or f"https://{lang}.wikipedia.org/wiki/{str(p.get('title', '')).replace(' ', '_')}",
                "snippet": _clean(p.get("extract"))[:600],
                **_image((p.get("thumbnail") or {}).get("source") if isinstance(p.get("thumbnail"), dict) else None),
            }
            for p in pages[:n]
        ]

    def _rest(self, query: str, n: int, lang: str, deadline=None) -> list[dict]:
        """The core REST API's page search: title, description and a highlighted excerpt per page."""
        from birds.harness import wikimedia

        r = self._get(f"https://{lang}.wikipedia.org/w/rest.php/v1/search/page", {"q": query, "limit": n}, deadline)
        out = []
        for p in (self._data(r, self.label_for(lang)).get("pages") or [])[:n]:
            if not isinstance(p, dict) or not p.get("title"):
                continue
            desc, excerpt = _clean(p.get("description")), _clean(p.get("excerpt"))
            thumb = str(((p.get("thumbnail") or {}) if isinstance(p.get("thumbnail"), dict) else {}).get("url") or "")
            out.append({"title": _clean(p.get("title")), "url": wikimedia.wiki_url(lang, p.get("key") or p["title"]),
                        "snippet": (f"{desc}. {excerpt}" if desc and excerpt else desc or excerpt)[:600],
                        **_image(_rest_thumb(thumb))})  # fmt: skip
        return out

    def _title(self, query: str, lang: str, deadline=None) -> str | None:
        """The title Enterprise should look up: opensearch's first match when it answers, else the query itself
        when it is short enough to be a title (4 words at most), else None (Enterprise is not asked)."""
        if deadline is None or deadline.left() > 2.0:
            try:
                r = self._get(f"https://{lang}.wikipedia.org/w/api.php", {"action": "opensearch", "search": query,
                              "limit": 1, "namespace": 0, "format": "json"}, deadline)  # fmt: skip
                data = r.json()
                if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list) and data[1]:
                    return str(data[1][0])
            except (_Refused, ValueError):
                pass
        words = query.split()
        return " ".join(words) if 0 < len(words) <= 4 else None

    def _enterprise(self, query: str, n: int, lang: str, deadline=None) -> tuple[list[dict], str]:
        """(rows, code): Wikimedia Enterprise looks up one exact title, not a search. ``code`` names a failure
        (``wikipedia_enterprise_auth`` for refused credentials), '' otherwise."""
        from birds.harness import wikimedia

        if deadline is not None and deadline.left() < ENTERPRISE_MIN_S:
            return [], ""  # not enough time left for a lookup (login included): the error of the first two stays
        title = self._title(query, lang, deadline)
        if not title:
            return [], ""
        title = title[:1].upper() + title[1:]
        try:
            row = self.enterprise.article(self.http, title, lang, deadline=deadline)
        except Exception as e:  # noqa: BLE001 - the last route: its failure leaves the error of the first two
            code = getattr(e, "code", "") or ("timeout" if code_of(e) == "timeout" else "wikipedia_failed")
            if code == "wikipedia_enterprise_auth" and code not in self._warned:
                self._warned.add(code)
                log.warning(json.dumps({"event": "search_backend_auth", "backend": "wikimedia_enterprise"}))
            return [], code
        if not row:
            return [], ""
        return [{"title": _clean(row.get("name") or title), "url": wikimedia.wiki_url(lang, row.get("name") or title),
                 "snippet": _clean(row.get("abstract"))[:600]}], ""  # fmt: skip

    def search(self, query: str, n: int, lang: str | None = None, *, deadline=None, recency=None) -> list[dict]:
        results, self.last = self.search_with_info(query, n, lang, deadline=deadline, recency=recency)
        return results

    def search_with_info(self, query, n, lang=None, *, deadline=None, recency=None) -> tuple[list[dict], dict]:
        from birds.harness import geo, wikimedia

        lang = lang if lang in self.LANGS else self.default_lang
        n = max(1, min(int(n), 10))
        key = geo.Policy.key("opendata", "wikipedia-search", lang, " ".join(str(query).split()), n)
        hit = geo.POLICY.get(key)
        if hit is not None:
            rows, via = (hit.get("rows") or [], hit.get("via") or "") if isinstance(hit, dict) else (hit, "")
            return [dict(x) for x in rows], {"backend": self.name, "label": self._label(lang, via), "cached": True,
                                             **({"via": via} if via and via != "action" else {})}  # fmt: skip
        host = f"{lang}.wikipedia.org"
        order = [r for r in (("action", self._action), ("rest", self._rest)) if not wikimedia.COOL.hot((host, r[0]))]
        statuses, waits = [], []
        found, via, extra = None, "", []
        for kind, fetch in order:
            if deadline is not None and deadline.expired():
                break
            try:
                found, via = fetch(query, n, lang, deadline), kind
                break
            except _Refused as e:
                statuses.append(e.status)
                waits.append(e.wait)
                wikimedia.COOL.mark((host, kind), e.wait)
        # classic Wikipedia first, its short polite retry included; Wikimedia Enterprise only as the last resort
        wait = wikimedia.short_wait(waits)
        room = deadline is None or deadline.left() > (wait or 0) + 3.0
        if found is None and wait is not None and order and self.retries and room:
            self.sleep(wait)
            try:
                found, via = order[0][1](query, n, lang, deadline), order[0][0]
            except _Refused as e:
                statuses.append(e.status)
                waits.append(e.wait)
        if found is None and self.enterprise is not None and (deadline is None or not deadline.expired()):
            rows, ecode = self._enterprise(query, n, lang, deadline)
            found = rows or None
            via = "enterprise" if found else ""
            if ecode:
                extra.append({"backend": "wikipedia", "label": "Wikimedia Enterprise", "code": ecode})
        if found is None and (statuses and all(x == -1 for x in statuses) or not statuses and order):
            raise SearchError("timeout", f"{self.label_for(lang)}: no answer in time", tried=extra or None)
        if found is None:
            status = next((x for x in reversed(statuses) if x > 0), 0) if statuses else 429
            err = wikimedia.error_for(status, next((w for w in waits if w), None))
            raise SearchError(err.code, f"{self.label_for(lang)}: {err}", err.retry_after, tried=extra or None)
        if found:
            geo.POLICY.put(key, {"rows": found, "via": via}, cachepolicy.ttl("encyclopedia", CACHE_TTL))
        return found, {"backend": self.name, "label": self._label(lang, via), **({"via": via} if via != "action" else {}),
                       **({"tried": extra} if extra else {})}  # fmt: skip

    def _label(self, lang: str | None, via: str) -> str:
        """« Wikipédia », or « Wikipédia · via Wikimedia Enterprise » when the answer came from the paid-tier fallback."""
        return self.label_for(lang) + (" · via Wikimedia Enterprise" if via == "enterprise" else "")


def _rest_thumb(url: str) -> str:
    """A REST search thumbnail (``//thumb.wikimedia.org/…/60px-X.jpg?utm_…``) as a 320 px upload.wikimedia.org one."""
    url = ("https:" + url) if url.startswith("//") else url
    m = re.match(r"^https://(?:thumb|upload)\.wikimedia\.org(/[^?#]+)", url)
    return "https://upload.wikimedia.org" + re.sub(r"/\d{2,4}px-", "/320px-", m.group(1)) if m else ""


class KiwixBackend:
    """A hosted copy of Wikipedia served by kiwix-serve (``BIRD_KIWIX_URL``; ``BIRD_KIWIX_BOOK`` names the ZIM,
    else the ZIM of the conversation's language is searched). Full-text search, ``/search?content=…&pattern=…
    &format=xml`` (kiwix-tools docs: https://kiwix-tools.readthedocs.io/en/latest/kiwix-serve.html), no quota and
    nothing sent to Wikimedia. Asked before Wikipedia when configured. Every result links to the article on
    wikipedia.org (the page ``/content/<book>/<title>`` is the same article): the source shown is Wikipedia,
    CC BY-SA 4.0. With a pinned book, the links take the book's language (``wikipedia_fr_all_maxi``), not the
    conversation's. The URL is the operator's (it may be a private address), never the model's."""

    name = "kiwix"
    honours_recency = False  # an offline copy of an encyclopedia: nothing in it is « today's »
    ISO3 = {"fr": "fra", "en": "eng"}

    def __init__(self, base_url: str, http, book: str | None = None, timeout: float = 4.0, lang: str = "fr"):
        self.base, self.http, self.timeout = base_url.rstrip("/"), http, timeout
        self.book = (book or "").strip() or None
        self.default_lang = lang if lang in self.ISO3 else "fr"
        m = re.search(r"(?:^|_)(fr|en)(?:_|$)", self.book or "")
        self.book_lang = m.group(1) if m else None
        self.last: dict = {}

    @property
    def label(self) -> str:
        return self.label_for(self.default_lang)

    @staticmethod
    def label_for(lang: str | None) -> str:
        return WikipediaBackend.label_for(lang) + " (copie Kiwix)"

    def search(self, query: str, n: int, lang: str | None = None, *, deadline=None, recency=None) -> list[dict]:
        results, self.last = self.search_with_info(query, n, lang, deadline=deadline, recency=recency)
        return results

    def search_with_info(self, query, n, lang=None, *, deadline=None, recency=None) -> tuple[list[dict], dict]:
        from urllib.parse import unquote, urlsplit
        from xml.etree import ElementTree

        from birds.harness import wikimedia

        lang = lang if lang in self.ISO3 else self.default_lang
        link_lang = self.book_lang or lang
        n = max(1, min(int(n), 10))
        params = {"pattern": query, "format": "xml", "pageLength": n}
        params.update({"content": self.book} if self.book else {"books.filter.lang": self.ISO3[lang]})
        r = self.http.get(self.base + "/search", params=params, timeout=timeout_for(deadline, self.timeout))
        if r.status_code >= 400:
            raise _status_error(r, "Kiwix")
        body = r.content[:MAX_BYTES]
        if b"<!DOCTYPE" in body[:2048].upper() or b"<!ENTITY" in body.upper():
            raise SearchError("search_failed", "Kiwix: unexpected answer")  # no DTD, no entity expansion
        try:
            root = ElementTree.fromstring(body)
        except ElementTree.ParseError:
            raise SearchError("search_failed", "Kiwix: unreadable answer") from None
        out = []
        for item in root.iter("item"):
            path = unquote(urlsplit(item.findtext("link") or "").path)
            m = re.match(r"^(?:/[^/]+)*?/content/[^/]+/(?:A/)?(.+)$", path)
            title = _clean(item.findtext("title"))
            if not m or not title:
                continue
            out.append({"title": title, "url": wikimedia.wiki_url(link_lang, m.group(1)),
                        "snippet": _clean("".join(item.find("description").itertext())
                                          if item.find("description") is not None else "")[:600]})  # fmt: skip
            if len(out) >= n:
                break
        return out, {"backend": self.name, "label": self.label_for(link_lang), "via": "kiwix"}


# ---------------------------------------------------------------- one attempt, the SearXNG pool, the chain


def _accepts(fn, name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


def search_with_info(backend, query: str, n: int, lang=None, *, deadline=None, recency=None) -> tuple[list, dict]:
    """(results, info) from any backend: Bird's own (``search_with_info``, no shared state) or a plain one
    (``search`` and its ``last``, e.g. a test double or a backend written before ``lang`` existed)."""
    fn = getattr(backend, "search_with_info", None)
    if callable(fn):
        return fn(query, n, lang=lang, deadline=deadline, recency=recency)
    kw = {k: v for k, v in (("deadline", deadline), ("recency", recency)) if v is not None and
          _accepts(backend.search, k)}  # fmt: skip
    if _accepts(backend.search, "lang"):
        results = backend.search(query, n, lang=lang, **kw)
    else:  # a backend written before the lang parameter existed
        results = backend.search(query, n, **kw)
    label = backend.label_for(lang) if hasattr(backend, "label_for") else getattr(backend, "label", "")
    return list(results or []), {"backend": getattr(backend, "name", "?"), "label": label,
                                 **dict(getattr(backend, "last", None) or {})}  # fmt: skip


def _label_of(backend, lang) -> str:
    return backend.label_for(lang) if hasattr(backend, "label_for") else getattr(backend, "label", "")


def attempt(backend, query: str, n: int, lang, deadline, recency) -> dict:
    """Ask one backend; never raises. Records its breaker and counters (a composite records its members). A bonus
    search (``deadline.bonus``: the alternative query) records counters only, never a breaker: its failures say
    nothing the main query will not say."""
    t0 = now()
    granted = deadline.left() if deadline is not None else None
    exc, results, info = None, [], {}
    try:
        results, info = search_with_info(backend, query, n, lang, deadline=deadline, recency=recency)
        code = "ok" if results else "empty"
    except Exception as e:  # noqa: BLE001 - every failure is a step of the trace, the chain goes on
        exc, code = e, code_of(e)
    seconds = now() - t0
    if not getattr(backend, "composite", False):
        if not getattr(deadline, "bonus", False):
            BREAKERS.record(key_of(backend), breaker_code(code, granted, getattr(backend, "timeout", None)),
                            getattr(exc, "retry_after", None))  # fmt: skip
        STATS.attempt(getattr(backend, "name", "?"), code, seconds)
    label = info.get("label") or _label_of(backend, lang)
    entry = {"backend": getattr(backend, "name", "?"), "label": label, "code": code, "seconds": round(seconds, 2),
             "results": len(results)}  # fmt: skip
    if recency and not getattr(backend, "honours_recency", True):
        entry["recency_ignored"] = True  # the trace says so: this tier has no freshness filter
    sub = list(info.get("tried") or getattr(exc, "tried", None) or [])
    return {"backend": backend, "results": list(results), "info": info, "code": code, "exc": exc, "entry": entry,
            "sub": sub, "recency": recency if recency in ("day", "week") else None, "n": n}  # fmt: skip


def assess(query: str, a: dict) -> None:
    """Mark an answered attempt good or weak (``low_quality`` in the trace, with why)."""
    if not a["results"]:
        a["good"] = False
        return
    if getattr(a["backend"], "trusted_quality", False):  # the relay ran the server's own chain and checks
        a["good"] = True
        return
    ok, why = R.quality(query, a["results"], a["info"].get("down") or (), a["info"].get("asked") or (),
                        top=a.get("n"))  # fmt: skip
    a["good"] = ok
    if not ok:
        a["entry"].update(code="low_quality", why=why)


_POOL: dict = {}
_POOL_LOCK = threading.Lock()


def _executor(kind: str = "hedge"):
    """Worker threads of the search: « hedge » for the instances of a pool, « alt » for alternative queries (two
    pools, so an alternative query waiting on its own hedges never starves them)."""
    from concurrent.futures import ThreadPoolExecutor

    with _POOL_LOCK:
        if kind not in _POOL:
            _POOL[kind] = ThreadPoolExecutor(max_workers=16 if kind == "hedge" else 8,
                                             thread_name_prefix=f"bird-search-{kind}")  # fmt: skip
        return _POOL[kind]


def _drain_pools() -> None:
    """Wait for the searches still running (the loser of a hedge keeps going after the answer and records its
    counters, its breaker): without this, a reset is undone a moment later by an attempt of the previous run. The
    alternative-query pool first, since its tasks submit to the hedge pool; each one is shut down outside the lock,
    as a worker may itself ask for a pool."""
    for kind in ("alt", "hedge"):
        with _POOL_LOCK:
            pool = _POOL.pop(kind, None)
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)


def _merge(query: str, answers: list[dict], n: int) -> list[dict]:
    """One answer: deduplicated (tracking copies, http/https) and at most 2 results per domain, whatever the backend
    (Brave, Tavily, the relay; a single-site backend such as Wikipedia keeps its pages); several: reciprocal rank
    fusion, which does the same."""
    lists = [(getattr(a["backend"], "name", "?"), _marked(a)) for a in answers]
    if len(answers) == 1:
        rows = answers[0]["results"]
        single = len({R.site(r.get("url") or "") for r in rows}) <= 1  # Wikipedia, Kiwix: one site by nature
        return R.rrf(lists, query=query, per_domain=None if single else R.PER_DOMAIN, tag=False)[:n]
    return R.rrf(lists, query=query)[:n]


def _marked(a: dict) -> list[dict]:
    """The rows of an answer, each one flagged ``undated_index`` when its backend ignores the freshness asked
    (Wikipedia, Kiwix): web_search tells the model these are not current."""
    if getattr(a["backend"], "honours_recency", True) or not a.get("recency"):
        return a["results"]
    return [dict(r, undated_index=True) for r in a["results"]]


class SearxngPool:
    """Several SearXNG instances as one tier. The first instance asked turns at each call (round robin), skipping
    those whose breaker is open; when it has not answered within ``hedge_after`` seconds, or answered badly (an error,
    nothing, or a weak answer), the next instance is asked at once. The first good answer wins; weak answers that
    arrive within the budget are merged (RRF). Different regions mean different egress IPs: a CAPTCHA on one
    instance does not stop the search."""

    name = "searxng"
    composite = True

    def __init__(self, backends: list, hedge_after: float = 1.5):
        self.backends, self.hedge_after = list(backends), hedge_after
        self.label = self.backends[0].label if self.backends else "SearXNG"
        self.url = getattr(self.backends[0], "url", "") if self.backends else ""
        self._turn, self._lock = 0, threading.Lock()
        self.last: dict = {}

    def news(self, query: str, n: int, lang: str | None = None, *, deadline=None) -> list[dict]:
        """Headlines from the first instance that has some, hedged as the search is: the next instance is asked
        when one fails, finds nothing, or has not answered within ``hedge_after`` (before: one after the other, up
        to 6 s each before Brave News; audit of the chat systems, P3). Breakers set aside an instance only while
        another one is left to ask."""
        from concurrent.futures import FIRST_COMPLETED, wait

        deadline = deadline or Deadline()
        with self._lock:
            start = self._turn % max(1, len(self.backends))
            self._turn += 1
        order = self.backends[start:] + self.backends[:start]
        live = [b for b in order if not BREAKERS.is_open(key_of(b))] or order
        futs: list = []
        err, last = None, deadline.clock()

        def launch(b):
            nonlocal last
            last = deadline.clock()
            futs.append(_executor().submit(_news_of, b, query, n, lang, deadline))

        launch(live.pop(0))
        while True:
            for f in [f for f in futs if f.done()]:
                futs.remove(f)
                try:
                    got = f.result()
                except Exception as e:  # noqa: BLE001 - the next instance
                    err = e
                    continue
                if got:
                    return got
            late = deadline.clock() - last >= self.hedge_after
            if live and (not futs or late) and deadline.left() > 1.0:
                launch(live.pop(0))
                continue
            if not futs or deadline.expired():
                break
            wait_for = deadline.left()
            if live:
                wait_for = min(wait_for, max(0.01, self.hedge_after - (deadline.clock() - last)))
            wait(futs, timeout=real(wait_for), return_when=FIRST_COMPLETED)
        if err is not None:
            raise err
        return []

    def search(self, query: str, n: int, lang: str | None = None, *, deadline=None, recency=None) -> list[dict]:
        results, self.last = self.search_with_info(query, n, lang, deadline=deadline, recency=recency)
        return results

    def search_with_info(self, query, n, lang=None, *, deadline=None, recency=None) -> tuple[list[dict], dict]:
        from concurrent.futures import FIRST_COMPLETED, wait

        with self._lock:
            start = self._turn % max(1, len(self.backends))
            self._turn += 1
        order = self.backends[start:] + self.backends[:start]
        tried, live = [], []
        for b in order:
            if BREAKERS.is_open(key_of(b)):  # the alternative query too: an instance set aside gets no request
                tried.append({"backend": b.name, "label": b.label, "code": "circuit_open", "seconds": 0.0,
                              "results": 0})  # fmt: skip
            else:
                live.append(b)
        if not live:
            raise SearchError("circuit_open", "SearXNG: every instance is set aside for a while", tried=tried)
        deadline = deadline or Deadline()
        t0, futs, seen, answers = deadline.clock(), [], set(), []
        weak_at = None  # when the first weak answer came in

        def launch(b):
            futs.append((_executor().submit(cachepolicy.carry(attempt), b, query, n, lang, deadline, recency), b, deadline.clock()))

        launch(live.pop(0))
        while True:
            for f, _, _ in futs:
                if f.done() and id(f) not in seen:
                    seen.add(id(f))
                    a = f.result()
                    assess(query, a)
                    tried.append(a["entry"])
                    if a["results"]:
                        answers.append(a)
                        weak_at = weak_at if weak_at is not None else deadline.clock()
            if any(a["good"] for a in answers):
                break
            running = [f for f, _, _ in futs if not f.done()]
            late = deadline.clock() - t0 >= self.hedge_after
            if live and (not running or late) and deadline.left() > 1.0:
                launch(live.pop(0))
                continue
            if not running or deadline.expired():
                break
            # every instance asked and a weak answer in hand: an instance still running after ``stall`` seconds
            # (3 × hedge_after) is given up for this turn and the next tier gets its turn (before: the hung
            # instance's whole timeout, ~6 s); a younger one, hedged late, still gets its chance
            stall = STALL_FACTOR * self.hedge_after
            ages = [deadline.clock() - at for f, _, at in futs if not f.done()]
            if not live and weak_at is not None and min(ages) >= stall:
                break
            wait_for = deadline.left()
            if live:
                wait_for = min(wait_for, max(0.01, self.hedge_after - (deadline.clock() - t0)))
            if weak_at is not None and not live:
                wait_for = min(wait_for, max(0.01, stall - min(ages)))
            wait(running, timeout=real(wait_for), return_when=FIRST_COMPLETED)
        for f, b, at in futs:  # an instance still running when the pool answers: shown, never hidden
            if not f.done():
                tried.append({"backend": b.name, "label": b.label, "code": "pending",
                              "seconds": round(deadline.clock() - at, 2), "results": 0})  # fmt: skip
        if not answers:
            last = next((t["code"] for t in reversed(tried) if t["code"] not in ("circuit_open", "empty", "pending")),
                        None)  # fmt: skip
            if last is None and any(t["code"] == "empty" for t in tried):
                return [], {"backend": self.name, "label": self.label, "tried": tried}
            raise SearchError(last or "timeout", "SearXNG: no instance answered", tried=tried)
        good = [a for a in answers if a["good"]]
        used = _prune(query, answers)  # a good answer: the weak ones keep only their on-topic rows
        best = good[0] if good else answers[0]
        results = _merge(query, used, n)
        info = {k: v for k, v in best["info"].items() if k not in ("tried",)}
        labels = list(dict.fromkeys(a["entry"]["label"] for a in (good[:1] or answers)))  # who really answered
        info.update(backend=self.name, label=" + ".join(labels), tried=tried, instances=len(self.backends))
        if len(used) > 1:
            info["merged"] = len(used)
        return results, info


STALL_FACTOR = 3.0  # an instance running 3 × hedge_after (4.5 s) while another one answered weakly: given up


def deadline_bonus(deadline) -> bool:
    return bool(getattr(deadline, "bonus", False))


class FallbackSearch:
    """A first backend; when it fails (quota, refused key, outage, open breaker), finds nothing or answers weakly,
    the next one of the chain — all within one time budget.

    An HTTP 200 with an empty list is treated as a failure too: a meta search whose engines all refused answers
    ``results: []`` in a tenth of a second. A weak answer (search_rank.quality) is kept and merged (RRF) with the
    next backend's. ``last`` / the returned info say which backend answered, why the first one was skipped
    (``fallback_from`` / ``fallback_code``) and every step (``tried``: backend, label, code, seconds, results).
    When every backend failed: ``SearchError("search_unavailable", tried=…)``; when some answered « nothing »: [].
    """

    def __init__(self, primary, fallback):
        self.primary, self.fallback = primary, fallback
        self.name, self.label = primary.name, primary.label
        self.cache = False  # make_search turns it on for the chain it builds
        self.last: dict = {}

    def label_for(self, lang) -> str:
        return _label_of(self.primary, lang)

    def search(self, query: str, n: int, lang: str | None = None, *, deadline=None, recency=None) -> list[dict]:
        results, self.last = self.search_with_info(query, n, lang, deadline=deadline, recency=recency)
        return results

    def _cache_key(self, query, n, lang, recency) -> str:
        sig = [(type(b).__name__, getattr(b, "name", ""), getattr(b, "url", "") or getattr(b, "base", ""))
               for b in chain(self)]  # fmt: skip
        return CACHE.key(sig, " ".join(R.fold(query).split()), f"{lang or ''}/{region_of(lang)}", recency or "", n)

    def search_with_info(self, query, n, lang=None, *, deadline=None, recency=None) -> tuple[list[dict], dict]:
        recency = _recency(recency)
        key = self._cache_key(query, n, lang, recency) if self.cache else None
        if not key:
            return self._search(query, n, lang, deadline, recency, None)
        deadline = deadline or Deadline()
        hit = CACHE.get(key, recency=recency)
        if hit is None:
            with _INFLIGHT_LOCK:
                flight = _INFLIGHT.get(key)
                mine = flight is None
                if mine:
                    flight = _INFLIGHT[key] = _Flight()
            if not mine:  # the same search is running (another turn, a parallel step): its outcome, not a 2nd call
                if flight.done.wait(real(max(0.0, deadline.left()))) and flight.outcome is not None:
                    STATS.count("inflight_shared")
                    got, err = flight.outcome
                    if err is not None:  # every engine failed a moment ago: the same answer, no second round
                        raise SearchError(err.code, str(err), err.retry_after, tried=err.tried)
                    return [dict(x) for x in got[0]], dict(got[1], cached=True)
                hit = CACHE.get(key, recency=recency)  # the first one was late: what it stored, else a search of our own
            else:
                STATS.count("cache_miss")
                try:
                    got = self._search(query, n, lang, deadline, recency, key)
                    shared = {k: v for k, v in got[1].items() if k != "tried"}
                    flight.outcome = ([dict(x) for x in got[0]], shared), None
                    return got
                except SearchError as e:
                    flight.outcome = None, e
                    raise
                finally:
                    with _INFLIGHT_LOCK:
                        _INFLIGHT.pop(key, None)
                    flight.done.set()
        if hit is not None:
            STATS.count("cache_hit")
            return [dict(x) for x in hit[0]], dict(hit[1], cached=True)
        return self._search(query, n, lang, deadline, recency, key)

    def _search(self, query, n, lang, deadline, recency, key) -> tuple[list[dict], dict]:
        deadline = deadline or Deadline()
        tiers = chain(self)
        tried, kept, empty_from = [], [], None
        for i, b in enumerate(tiers):
            if deadline.expired():  # never asked: not « too slow », « not asked (out of time) »
                tried.append({"backend": getattr(b, "name", "?"), "label": _label_of(b, lang),
                              "code": "skipped_budget", "seconds": 0.0, "results": 0})  # fmt: skip
                continue
            if deadline_bonus(deadline) and getattr(b, "costly", False):
                continue  # the alternative query never spends a paid credit nor the relay's daily quota
            if not getattr(b, "composite", False) and BREAKERS.is_open(key_of(b)):  # bonus or not: set aside
                tried.append({"backend": getattr(b, "name", "?"), "label": _label_of(b, lang), "code": "circuit_open",
                              "seconds": 0.0, "results": 0})  # fmt: skip
                continue
            a = attempt(b, query, n, lang, _share(deadline, b, i == len(tiers) - 1), recency)
            if getattr(b, "composite", False) and a["sub"]:
                tried.extend(a["sub"])  # the pool's own trace: one step per instance
            else:
                tried.append(a["entry"])
                tried.extend(t for t in a["sub"] if t not in tried)
            if a["exc"] is not None:
                continue
            if a["results"]:
                assess(query, a)
                kept.append(a)
            else:
                empty_from = empty_from or a
            if not a["results"] or not a["good"]:
                wide = _without_recency(b, query, n, lang, deadline, recency, i == len(tiers) - 1)
                if wide is not None:
                    tried.extend(wide["sub"] or [wide["entry"]])
                    if wide["results"]:
                        kept.append(wide)
                        if wide["good"]:
                            break
            if not a["results"]:
                continue
            if a["good"] or i == len(tiers) - 1:
                break
        first = tiers[0] if tiers else self.primary
        kept = _prune(query, kept)
        if kept:
            results = _merge(query, kept, n)
            win = kept[0]
            info = {k: v for k, v in win["info"].items() if k != "tried"}
            labels = []
            for a in kept:
                lab = a["info"].get("label") or _label_of(a["backend"], lang)
                if lab not in labels:
                    labels.append(lab)
            info.update(backend=info.get("backend") or getattr(win["backend"], "name", "?"), label=" + ".join(labels))
            if len(kept) > 1:
                info["merged"] = [getattr(a["backend"], "name", "?") for a in kept]
            if any(r.get("undated_index") for r in results):
                info["not_recent"] = True  # a day / week ask answered (in part) by an encyclopedia
            if any(a.get("relaxed") for a in kept):
                info["recency_relaxed"] = recency  # web_search tells the model these may be older than asked
            if win["backend"] is not first:
                info.update(fallback_from=_label_of(first, lang), fallback_code=_first_code(tried))
                STATS.count("fallback")
            info["tried"] = tried
            # a fallback or a merge of weak answers: kept 60 s, the first engine may be back; no tier good at all
            # (every engine answered off topic): not kept, the next ask tries again (live 04/12/2026: the same junk
            # served twice from the cache)
            if key and results and any(a.get("good") for a in kept):
                weak = bool(info.get("fallback_from") or info.get("merged"))
                life = cachepolicy.ttl("search", CACHE_TTL_S)
                ttl = min(life or 0, CACHE_TTL_WEAK_S if weak else CACHE_TTL_DAY_S if recency == "day" else life or 0)
                CACHE.put(key, (results, {k: v for k, v in info.items() if k not in ("tried", "fallback_from",
                                                                                      "fallback_code")}), ttl)  # fmt: skip
            _log_call(info, results, deadline)
            return results, info
        if empty_from is not None:
            info = {k: v for k, v in empty_from["info"].items() if k != "tried"}
            info.update(backend=getattr(empty_from["backend"], "name", "?"),
                        label=info.get("label") or _label_of(empty_from["backend"], lang), tried=tried)  # fmt: skip
            _log_call(info, [], deadline)
            return [], info
        _log_call({"backend": "none", "tried": tried}, [], deadline)
        raise SearchError("search_unavailable", "every search engine failed", tried=tried)


RELAX_MIN_S = 1.5  # the SearXNG tier asked again without time_range only when it keeps this much, the backups theirs
RELAX_MAX_S = 3.0


def _without_recency(b, query, n, lang, deadline, recency, last) -> dict | None:
    """The SearXNG tier asked once more without ``time_range`` when its answer for a freshness window was weak or
    empty: with ``time_range`` SearXNG sets aside the engines that cannot filter by date (Mwmbl, Wikipedia) and only
    Bing and Yahoo answer, the two whose index depends on the egress IP (live 04/12/2026, « Star Academy audiences
    2026 », month: off-topic pages). Before the paid tier, within the same budget, never on the alternative query;
    the answer is flagged ``relaxed`` so web_search says the results may be older than asked. For a day or a week
    only when no tier follows: the paid backup filters by date itself (Brave ``freshness=pd``), and today's diesel
    price is better from it than from last year's pages (review 04/12/2026)."""
    if not recency or recency not in _TIME_RANGE or getattr(b, "name", "") != "searxng" or deadline_bonus(deadline):
        return None
    if recency in ("day", "week") and not last:
        return None
    left = deadline.left()
    room = left if last else left - deadline.total * (1 - POOL_SHARE)
    if room < RELAX_MIN_S:
        return None
    wide = attempt(b, query, n, lang, deadline.sub(min(room, RELAX_MAX_S)), None)
    for t in wide["sub"] or [wide["entry"]]:
        t["recency_dropped"] = True  # the trace: this step was asked without the window
    if wide["exc"] is not None or not wide["results"]:
        return wide if wide["exc"] is None else dict(wide, results=[])
    assess(query, wide)
    wide["relaxed"] = recency
    STATS.count("recency_relaxed_tier")
    return wide


def _prune(query: str, kept: list[dict]) -> list[dict]:
    """The answers merged, without the off-topic rows of the weak ones once an answer is good: an engine's junk
    (pages that share only the year with the query) never reaches the top 5 through the fusion."""
    if not any(a.get("good") for a in kept):
        return kept
    content = R.content_terms(query)
    out = []
    for a in kept:
        if a.get("good"):
            out.append(a)
            continue
        rows = [r for r in a["results"] if R.on_topic(query, r, content)]
        if rows:
            out.append(dict(a, results=rows))
    return out


class _Flight:
    """One search in progress: the identical ones that arrive meanwhile wait for its outcome (results, an empty
    answer or the chain's failure) instead of paying a second request; an empty answer is not cached, so the cache
    alone would send them to the paid tier again."""

    __slots__ = ("done", "outcome")

    def __init__(self):
        self.done, self.outcome = threading.Event(), None


_INFLIGHT: dict[str, _Flight] = {}  # cache key -> the search running for it (single flight per process)
_INFLIGHT_LOCK = threading.Lock()


def _share(deadline: Deadline, backend, last: bool) -> Deadline:
    """The part of the budget one tier may use: all of what is left for the last one; the SearXNG pool at most
    ``POOL_SHARE`` of the budget when backups follow (a paid fallback always gets ~4 s); any other tier leaves
    ``RESERVE_S`` to the ones after it, when it keeps 2.5 s itself (the relay: Bird local's Wikipedia still answers)."""
    left = deadline.left()
    if last:
        return deadline
    if isinstance(backend, SearxngPool) or getattr(backend, "name", "") == "searxng":
        return deadline.sub(min(left, max(2.0, deadline.total * POOL_SHARE)))
    return deadline.sub(left - RESERVE_S) if left - RESERVE_S >= 2.5 else deadline


def _first_code(tried: list[dict]) -> str:
    for t in tried:
        if t.get("code") not in ("ok",):
            return {"empty": "empty"}.get(t["code"], t["code"])
    return "search_failed"


def _log_call(info: dict, results: list, deadline) -> None:
    """One structured line per web search: backends and codes, never the query (docs/SEARCH.md, diagnostics)."""
    try:
        log.info(json.dumps({"event": "search_call", "backend": info.get("backend"), "n": len(results),
                             "tried": [t.get("code") for t in info.get("tried") or []],
                             "seconds": round(deadline.total - deadline.left(), 2)}))  # fmt: skip
    except Exception:  # noqa: BLE001 - logging never breaks a search
        pass


def chain(search) -> list:
    """The backends of a search chain, in the order they are asked."""
    out = []
    while isinstance(search, FallbackSearch):
        out.extend(chain(search.primary) if isinstance(search.primary, FallbackSearch) else [search.primary])
        search = search.fallback
    return out + ([search] if search is not None else [])


def instances(search) -> list:
    """Every single backend, SearXNG instances of a pool included (health pages)."""
    out = []
    for b in chain(search):
        out.extend(b.backends if isinstance(b, SearxngPool) else [b])
    return out


def search_many(search, queries: list[str], n: int, lang=None, *, recency=None, deadline=None) -> tuple[list, dict]:
    """The model's query and its alternative (``alt_query``) asked in parallel within one budget, merged by RRF; the
    info is the first query's. The alternative is a bonus: it only asks the chain's free tiers (SearXNG, Kiwix,
    Wikipedia; never Brave, Tavily or the relay's quota), never records a breaker failure, and once the main query has
    answered it gets at most ``ALT_GRACE_S`` more. An alternative that fails or is late changes nothing."""
    queries = [q for q in queries if q]
    if len(queries) > 1 and " ".join(R.fold(queries[1]).split()) == " ".join(R.fold(queries[0]).split()):
        queries = queries[:1]  # the same words again: one search, not two (the second would only hit the cache)
    deadline = deadline or Deadline()
    langs = [query_lang(q, lang) for q in queries]
    if len(queries) == 1:
        results, info = search_with_info(search, queries[0], n, langs[0], deadline=deadline, recency=recency)
        return results, _with_lang(info, langs[0], lang)
    free = [b for b in chain(search) if not getattr(b, "costly", False)]
    alt = None
    # the alternative in the same language is held back ALT_HEDGE_S: a main query that has already answered a full
    # page by then needs no second search (one SearXNG request instead of two); a slow, thin or failed one gets it.
    # An alternative in another language (an English query in a French chat) always goes: it brings other sources.
    main = None
    if free and str(langs[1]) == str(langs[0]):
        main = _executor("main").submit(cachepolicy.carry(search_with_info), search, queries[0], n, langs[0], deadline=deadline,
                                        recency=recency)  # fmt: skip
        try:
            results, info = main.result(timeout=real(min(ALT_HEDGE_S, max(0.0, deadline.left()))))
        except FuturesTimeout:
            pass
        else:
            if len(results) >= n:
                STATS.count("alt_skipped")
                return results, _with_lang(info, langs[0], lang)
    thin = main is not None and main.done()  # answered before the hedge with less than a page: alt asked now
    if free:
        bonus = deadline.sub(deadline.left(), bonus=True)
        target = search if isinstance(search, FallbackSearch) else free[0]
        alt = _executor("alt").submit(cachepolicy.carry(search_with_info), target, queries[1], n, langs[1], deadline=bonus,
                                      recency=recency)  # fmt: skip
    if main is not None:
        results, info = main.result()
    else:
        results, info = search_with_info(search, queries[0], n, langs[0], deadline=deadline, recency=recency)
    info = _with_lang(info, langs[0], lang)
    if str(langs[1]) != str(lang or ""):
        info = dict(info, alt_lang=str(langs[1]))
    more = []
    if alt is not None:
        grace = min(ALT_LATE_S if thin else ALT_GRACE_S, deadline.left()) if results else deadline.left()
        try:
            more, _ = alt.result(timeout=real(grace))
        except Exception:  # noqa: BLE001 - the alternative is a bonus (late, failed or nothing found)
            more = []
    if more:
        results = R.rrf([("main", results), ("alt", more)], weights={"main": 1.0, "alt": 0.8}, query=queries[0],
                        use_prior=False)[:n]  # fmt: skip
        info = dict(info, alt_query=True)
    return results, info


ALT_GRACE_S = 1.0
ALT_HEDGE_S = 0.8  # a main query answered with a full page within this time: no alternative search
ALT_LATE_S = 2.5  # an alternative asked after a thin main answer: the time it gets (it started late)


def query_lang(query: str, lang):
    """The language one query string is searched in: the conversation's, unless the string itself is plainly in the
    other language (search_rank.query_lang: an English technical query in a French chat); the region stays."""
    found = R.query_lang(query)
    if found and lang in ("fr", "en") and found != str(lang):
        return QueryLang(found, region=str(lang))
    return lang


def _with_lang(info: dict, used, lang) -> dict:
    return dict(info, query_lang=str(used)) if str(used or "") != str(lang or "") else info


NEWS_FREE_S, NEWS_PAID_S = 6.0, 4.0  # the free news sources' share of the brief's wait, then Brave News's own


def _news_of(backend, query: str, n: int, lang, deadline):
    """``backend.news`` with the budget when it takes one (a backend of an older shape has no ``deadline``)."""
    import inspect

    fn = backend.news
    try:
        takes = "deadline" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        takes = False
    return fn(query, n, lang=lang, deadline=deadline) if takes else fn(query, n, lang=lang)


def news(search, query: str, n: int, lang: str | None = None) -> tuple[list[dict], str, str]:
    """(headlines, label of the engine that answered, code) from the first backend of the chain that has a news
    search (SearXNG « news », Brave News). ``code``: '' (found), « empty » (asked, nothing in the past day),
    « unavailable » (every news backend failed), « none » (no backend of this deployment searches news). The free
    sources share ``NEWS_FREE_S``; the paid one, asked only when they found nothing, has its own ``NEWS_PAID_S``."""
    code = "none"
    free = Deadline(NEWS_FREE_S)
    key = None
    if getattr(search, "cache", False):  # the chain make_search built (never a test's bare backend)
        key = CACHE.key("news", [getattr(b, "name", "") for b in chain(search)], " ".join(R.fold(query).split()),
                        lang or "", n)  # fmt: skip
    hit = CACHE.get(key, kind="news") if key else None
    if hit is not None:
        STATS.count("news_cache_hit")
        return [dict(x) for x in hit[0]], hit[1], ""
    # the free news sources first (SearXNG), the paid one (Brave News) only when they find nothing fresh
    for b in sorted(chain(search), key=lambda b: bool(getattr(b, "costly", False))):
        fn = getattr(b, "news", None)
        if not callable(fn):
            continue
        try:
            got = _news_of(b, query, n, lang, Deadline(NEWS_PAID_S) if getattr(b, "costly", False) else free)
        except Exception:  # noqa: BLE001 - a news backend down: the next one, then a calm « unavailable »
            code = "unavailable" if code == "none" else code
            continue
        if got:
            # the brief's headlines, kept 15 minutes (cachepolicy « news »): a second brief in the same quarter of
            # an hour shows the same titles without asking the engines again
            if key:
                CACHE.put(key, ([dict(x) for x in got], getattr(b, "label", "")),
                          cachepolicy.ttl("news", NEWS_TTL_S), kind="news")  # fmt: skip
            return got, getattr(b, "label", ""), ""
        code = "empty"
    return [], "", code


def probe_chain(search, query: str = "actualités France", n: int = 3, lang: str | None = "fr", clock=None) -> list[dict]:
    """Ask every backend of the chain on its own (no fallback), for a health check: one row per backend,
    ``{"backend", "label", "ok", "results", "code", "seconds"}``; ``ok`` only when it found something, so a
    meta search that answers ``[]`` to everything shows as down (``code: "empty"``), not as on."""
    import time

    clock = clock or time.monotonic
    rows = []
    for backend in instances(search):
        t0, code, found = clock(), "", 0
        try:
            found = len(backend.search(query, n, lang=lang) or [])
            code = "" if found else "empty"
        except SearchError as e:
            code = e.code
        except Exception:  # noqa: BLE001 - a probe reports, it never raises
            code = "search_failed"
        label = backend.label_for(lang) if hasattr(backend, "label_for") else getattr(backend, "label", "")
        rows.append(
            {"backend": getattr(backend, "name", "?"), "label": label, "ok": bool(found), "results": found,
             "code": code, "seconds": round(clock() - t0, 2)}
        )  # fmt: skip
    return rows


RELAY_CODES = {"search_quota", "search_rate_limited", "search_unavailable", "search_unauthorized", "search_failed",
               "timeout", "circuit_open", "wikipedia_rate_limited", "wikipedia_unavailable", "wikipedia_forbidden"}  # fmt: skip


class RelayBackend:
    """The web search of Bird's hosted chat (``POST <site>/api/search/relay``), for a Bird local that has no search
    engine of its own: the person uses Bird from its web page, nothing to configure. Search only — pages are still
    read from this machine. The site is set by the launcher (an allowed origin), never by the model. The server's
    error code is kept (a daily quota is not an outage); a quota or a rate limit sets the relay aside for its
    ``Retry-After`` (the chain's breaker) instead of paying a 15 s wait at every turn. The request says how long
    this client waits (``budget``: its share of the 9 s, ~2 s kept for the local Wikipedia tier), and the server
    answers within that minus a margin, never more than ``RELAY_BUDGET_S``."""

    name, label = "relay", "Bird"
    trusted_quality = True  # the server's chain already checked and merged
    costly = True  # each call counts against the relay's daily quota and rate limit

    def __init__(self, site: str, http, timeout: float = 15.0, token: str | None = None):
        self.url, self.http, self.timeout = site.rstrip("/") + "/api/search/relay", http, timeout
        self.token = token  # Bird local in closed beta: this installation's relay token (birds/web/local_beta.py)
        self.last: dict = {}

    def __repr__(self) -> str:
        return "RelayBackend()"

    def search(self, query: str, n: int, lang: str | None = None, *, deadline=None, recency=None) -> list[dict]:
        results, self.last = self.search_with_info(query, n, lang, deadline=deadline, recency=recency)
        return results

    def search_with_info(self, query, n, lang=None, *, deadline=None, recency=None) -> tuple[list[dict], dict]:
        headers = {"X-Bird-Relay": self.token} if self.token else {}
        body = {"q": query[:300], "n": max(1, min(int(n), 10)), "lang": lang,
                **({"recency": recency} if _recency(recency) else {}),
                # how long this client waits: the server ends its own chain before (search_budget.RELAY_MARGIN_S)
                **({"budget": round(min(30.0, max(1.0, deadline.left())), 1)} if deadline is not None else {})}  # fmt: skip
        r = self.http.post(self.url, json=body, headers=headers, timeout=timeout_for(deadline, self.timeout))
        if r.status_code == 403:  # the closed beta: no token, or a revoked installation; Wikipedia takes over
            raise SearchError("beta_closed", "Bird local · bêta fermée : la recherche relayée par Bird demande l'accès")
        if r.status_code == 429:
            try:  # the hosted chat answers {"detail": {"code": "quota_reached", …}} with Retry-After
                body = r.json() if r.content else {}
                err = (body.get("detail") or body.get("error") or {}) if isinstance(body, dict) else {}
            except ValueError:
                err = {}
            quota = isinstance(err, dict) and err.get("code") == "quota_reached"
            raise SearchError("search_quota" if quota else "search_rate_limited",
                              f"{self.label}: {'daily search quota reached' if quota else 'too many searches'}",
                              _retry_after(r))  # fmt: skip
        data = _json(r, self.label)
        if data.get("error"):
            code = str(data["error"])
            code = code if code in RELAY_CODES else "search_unavailable"
            wait = data.get("retry_after")
            raise SearchError(code, f"{self.label}: {code}", float(wait) if isinstance(wait, (int, float)) else None)
        # the step says the real engine, reached through Bird's chat: « SearXNG · via Bird », never a bare « Bird »
        engine = str(data.get("label") or "").strip()[:40] or {"searxng": "SearXNG", "brave": "Brave", "tavily": "Tavily",
                                                                "wikipedia": "Wikipédia"}.get(str(data.get("via")), "")  # fmt: skip
        info = {"backend": self.name, "via": data.get("via") or "bird", "label": f"{engine} · via Bird" if engine else
                "Bird"}  # fmt: skip
        out = []
        for x in data.get("results") or []:
            if isinstance(x, dict) and str(x.get("url") or "").startswith(("https://", "http://")):
                date = R.norm_date(x.get("date"))
                out.append({"title": str(x.get("title") or "")[:300], "url": str(x["url"])[:2000],
                            "snippet": str(x.get("snippet") or "")[:1000], **({"date": date} if date else {})})  # fmt: skip
        return out[:n], info


_SHARED = {"client": None}


def shared_client():
    """The search engines' HTTP client, shared by every turn of the process: keep-alive to the operator's engines
    (no TLS handshake per turn), HTTP/1.1, at most 20 connections. Search only: read_page keeps its own client,
    pinned to the address it validated."""
    import httpx

    with _POOL_LOCK:
        if _SHARED["client"] is None:
            _SHARED["client"] = httpx.Client(timeout=15.0, http2=False, follow_redirects=False,
                                             limits=httpx.Limits(max_connections=20, max_keepalive_connections=10))  # fmt: skip
        return _SHARED["client"]


def searxng_urls(cfg) -> list[str]:
    urls = list(getattr(cfg, "searxng_urls", None) or ())
    if getattr(cfg, "searxng_url", None):
        urls.insert(0, cfg.searxng_url)
    out = []
    for u in urls:
        u = str(u or "").strip().rstrip("/")
        if u and u not in out:
            out.append(u)
    return out


def make_search(cfg, http):
    """The search chain the configuration gives: Brave first when its key is set, then the SearXNG instance(s) (a pool
    when there are several; first when there is no Brave key, or with ``BIRD_SEARCH_PRIMARY=searxng``), then Tavily (or the hosted relay for Bird local), each one the backup of the one before, and the no-key
    Wikipedia search last (unless ``search_default="none"``). None when search is off."""
    import os

    contact = getattr(cfg, "search_contact", None)
    wiki = (
        WikipediaBackend(http, contact=contact) if getattr(cfg, "search_default", "wikipedia") == "wikipedia" else None
    )
    kiwix = getattr(cfg, "kiwix_url", None) or os.environ.get("BIRD_KIWIX_URL", "").strip()
    if wiki is not None and kiwix:  # a hosted copy of Wikipedia: asked first, Wikipedia itself as its backup
        book = getattr(cfg, "kiwix_book", None) or os.environ.get("BIRD_KIWIX_BOOK", "").strip()
        wiki = FallbackSearch(KiwixBackend(kiwix, http, book=book), wiki)
    tiers = []
    key = getattr(cfg, "searxng_key", None)
    sx = [SearxngBackend(u, http, key=key) for u in searxng_urls(cfg)]
    for i, b in enumerate(sx[1:], 2):
        b.label = f"SearXNG {i}"
    pool = SearxngPool(sx, hedge_after=hedge_after()) if len(sx) > 1 else sx[0] if sx else None
    brave = BraveBackend(cfg.brave_api_key, http) if getattr(cfg, "brave_api_key", None) else None
    # the licensed API first when it is configured (docs/SEARCH.md, « Ordre de la chaîne »); SearXNG is the free
    # fallback (cap reached, quota, outage, weak answer) and the first news source. BIRD_SEARCH_PRIMARY=searxng
    # puts it back in front (a rollback without a deploy of code)
    order = [brave, pool] if brave is not None and search_primary() == "licensed" else [pool, brave]
    tiers.extend(t for t in order if t is not None)
    if getattr(cfg, "tavily_api_key", None):
        tiers.append(TavilyBackend(cfg.tavily_api_key, http))
    if getattr(cfg, "search_relay_url", None):
        tiers.append(RelayBackend(cfg.search_relay_url, http, token=getattr(cfg, "search_relay_token", None)))
    tail = wiki
    for backend in reversed(tiers):
        tail = FallbackSearch(backend, tail) if tail else backend
    if tail is not None and not isinstance(tail, FallbackSearch):
        tail = FallbackSearch(tail, None)  # one backend alone still gets breakers, the cache, counters, the log line
    if tail is not None:
        tail.cache = True
    return tail


def search_primary() -> str:
    """« searxng » (default, owner decision 02/12/2026: the free meta search first, Brave only as the paid fallback)
    or « licensed » (``BIRD_SEARCH_PRIMARY=licensed``: Brave, when its key is set, before SearXNG)."""
    import os

    v = (os.environ.get("BIRD_SEARCH_PRIMARY") or "").strip().lower()
    return "licensed" if v == "licensed" else "searxng"


HEDGE_S = 1.5


def hedge_after() -> float:
    """Seconds before the pool asks the next SearXNG instance (``BIRD_SEARXNG_HEDGE_S``): set it above the real p75
    of an instance (scripts/search_record.py, docs/measures/), else most searches hit both instances and double the
    scraping of their engines. 1.5 s until measured."""
    import os

    try:
        v = float(os.environ.get("BIRD_SEARXNG_HEDGE_S") or HEDGE_S)
    except ValueError:
        v = HEDGE_S
    return min(max(v, 0.3), 5.0)


def reset_state() -> None:
    """Forget degraded instances, breakers, cached results and counters (tests, the bench)."""
    from birds.harness.tools import search_budget, search_spend

    _drain_pools()
    _DEGRADED.clear()
    search_budget.reset()
    search_spend.reset()
