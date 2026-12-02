"""Search backends for web_search, chosen by configuration (first match wins):

1. SearXNG   (``searxng_url``)     self-hosted meta search engine, JSON API
2. Brave     (``brave_api_key``)   Brave Search API, https://api.search.brave.com/res/v1/web/search
3. Tavily    (``tavily_api_key``)  Tavily Search API, POST https://api.tavily.com/search
4. Wikipedia (default, no key)     MediaWiki Action API of fr/en.wikipedia.org, intro extracts of the matching pages,
                                   its REST twin when one is rate limited, Wikimedia Enterprise when configured;
                                   a hosted Kiwix copy (``BIRD_KIWIX_URL``) is asked before it when there is one

Every backend has ``name`` (stable id), ``label`` (shown in the UI) and ``search(query, n, lang=...)`` returning
``[{"title", "url", "snippet"}]``. The backend URLs are fixed here or set by the operator, never by the model, so
they are not subject to the read_page egress policy; each call has a timeout and a response size cap.
"""

from __future__ import annotations

import html
import re

USER_AGENT = "BirdAssistant/0.3 (bot; small work assistant{contact}) httpx"
MAX_BYTES = 1_000_000
CACHE_TTL = 6 * 3600.0  # a Wikipedia search answer is kept this long (process-wide cache of the open-data tools)


def user_agent(contact: str | None = None) -> str:
    """Descriptive User-Agent as Wikimedia's policy requires: name/version (contact) library. Without a contact of
    the operator's (``BIRD_SEARCH_CONTACT``), Bird's public page: a UA without one is throttled or refused (403)."""
    from birds.harness.wikimedia import CONTACT_URL

    return USER_AGENT.format(contact=f"; {contact or CONTACT_URL}")


class SearchError(Exception):
    """A search backend failed in a way worth telling the user. ``code`` is stable (UI translation)."""

    def __init__(self, code: str, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.code, self.retry_after = code, retry_after


def _status_error(r, label: str) -> SearchError:
    if r.status_code in (401, 403):
        return SearchError("search_unauthorized", f"{label} refused the API key (HTTP {r.status_code})")
    if r.status_code in (402, 432, 433):
        return SearchError("search_quota", f"{label}: search quota or plan limit reached (HTTP {r.status_code})")
    if r.status_code == 429:
        return SearchError("search_rate_limited", f"{label} is rate limiting searches (HTTP 429)")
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


# Engines a SearXNG instance can query without a key or a CAPTCHA, asked by name when its default engines answer
# nothing (``engines=`` reaches an engine even when the instance has it off). Probe of the production instance,
# 28/11/2026: duckduckgo (CAPTCHA) and google cse (suspended) answered 0 results; bing 10, brave 20, yahoo 7;
# qwant « access denied »; mojeek, startpage, wikipedia not installed. ``BIRD_SEARXNG_FALLBACK`` overrides the list.
FALLBACK_ENGINES = ("bing", "brave", "yahoo")
DEGRADED_S = 300.0  # once the default engines failed, the fallback engines are asked first for this long
_DEGRADED: dict[str, float] = {}


def fallback_engines() -> tuple[str, ...]:
    import os

    raw = os.environ.get("BIRD_SEARXNG_FALLBACK")
    if raw is None:
        return FALLBACK_ENGINES
    return tuple(e.strip() for e in raw.split(",") if re.fullmatch(r"[\w .-]{2,40}", e.strip()))


class SearxngBackend:
    """SearXNG JSON API (`/search?format=json`; the instance must enable the json format).

    The base URL is set by the operator, not by the model, so it may be a local address. An answer with no result
    while engines were unresponsive (CAPTCHA, suspended, timeout) is an outage, not « no results »: the keyless
    fallback engines are asked by name, and when they answer nothing either a ``search_unavailable`` error lets
    ``FallbackSearch`` answer from Wikipedia. ``last`` says which engines answered.
    """

    name, label = "searxng", "SearXNG"

    def __init__(self, base_url: str, http, timeout: float = 10.0, clock=None):
        import time

        self.url, self.http, self.timeout = base_url.rstrip("/") + "/search", http, timeout
        self.clock = clock or time.monotonic
        self.last: dict = {}

    def _ask(self, query: str, lang: str | None, engines: tuple[str, ...] = ()) -> dict:
        params = {"q": query, "format": "json", "safesearch": 2, **({"language": lang} if lang else {})}
        if engines:
            params["engines"] = ",".join(engines)
        r = self.http.get(self.url, params=params, timeout=self.timeout)
        return _json(r, self.label)

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        spare = fallback_engines()
        degraded = _DEGRADED.get(self.url, 0.0) > self.clock()
        data = self._ask(query, lang, spare if degraded and spare else ())
        down = [str(e[0]) for e in data.get("unresponsive_engines") or [] if isinstance(e, (list, tuple)) and e]
        used = "fallback" if degraded and spare else "default"
        if not data.get("results") and down and spare and not degraded:
            _DEGRADED[self.url] = self.clock() + DEGRADED_S
            data, used = self._ask(query, lang, spare), "fallback"
            down = [str(e[0]) for e in data.get("unresponsive_engines") or [] if isinstance(e, (list, tuple)) and e]
        results = data.get("results") or []
        if used == "fallback":  # bing and yahoo add broken links and their own pages: kept out; home pages go last
            results = [x for x in results if _link(x.get("url"))]
            results = [x for x in results if _article(x.get("url"))] + [x for x in results if not _article(x.get("url"))]
        if not results and down:
            raise SearchError("search_unavailable", f"{self.label}: no engine answered ({', '.join(down[:4])})")
        if results and used == "default":
            _DEGRADED.pop(self.url, None)
        self.last = {"engines": used, **({"down": down[:6]} if down else {})}
        return [
            {
                "title": x.get("title") or "",
                "url": x.get("url") or "",
                "snippet": x.get("content") or "",
                **_image(x.get("thumbnail") or x.get("img_src")),
            }
            for x in results[:n]
        ]

    def news(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        """Headlines of the last 24 hours: SearXNG's « news » category (``time_range=day``). Title, link, date and
        the engine's own source name only: the morning brief shows headlines and links, never article text."""
        params = {"q": query, "format": "json", "safesearch": 2, "categories": "news", "time_range": "day",
                  **({"language": lang} if lang else {})}  # fmt: skip
        data = _json(self.http.get(self.url, params=params, timeout=self.timeout), self.label)
        out = []
        for x in data.get("results") or []:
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


def _news_link(url) -> bool:
    """A headline's link: an article of an outlet, never a page of the search engine itself (« bing.com/news/… »)."""
    from urllib.parse import urlsplit

    try:
        host = urlsplit(str(url or "")).hostname or ""
    except ValueError:
        return False
    return _link(url) and not _ENGINE_HOSTS.search(host)


def _article(url) -> bool:
    """A result that points at a page: an http(s) URL with a host and a path (not a bare home page)."""
    from urllib.parse import urlsplit

    try:
        p = urlsplit(str(url or ""))
    except ValueError:
        return False
    return p.scheme in ("http", "https") and "." in p.netloc and (p.path.strip("/") != "" or bool(p.query))


def probe(base_url: str, http, *, query: str = "Paris", timeout: float = 4.0) -> dict:
    """The health of a SearXNG instance (``/api/health``): results on a canary query with its default engines, the
    engines that answered, the unresponsive ones and why, and whether the fallback engines answer. Never raises."""
    import time

    url = base_url.rstrip("/") + "/search"
    out: dict = {"backend": "searxng", "query": query}
    t0 = time.monotonic()
    for key, engines in (("default", ()), ("fallback", fallback_engines())):
        if key == "fallback" and (out.get("results") or not engines):
            break
        params = {"q": query, "format": "json", **({"engines": ",".join(engines)} if engines else {})}
        try:
            r = http.get(url, params=params, timeout=timeout)
            data = _json(r, "SearXNG")
        except Exception as e:  # noqa: BLE001 - the probe reports, never raises
            out[key] = {"ok": False, "error": e.code if isinstance(e, SearchError) else type(e).__name__}
            continue
        results = data.get("results") or []
        alive = sorted({str(en) for x in results for en in (x.get("engines") or [])})
        down = [{"engine": str(e[0]), "why": str(e[1])[:80] if len(e) > 1 else ""}
                for e in data.get("unresponsive_engines") or [] if isinstance(e, (list, tuple)) and e]  # fmt: skip
        out[key] = {"ok": bool(results), "results": len(results), "alive": alive, "unresponsive": down,
                    **({"engines": list(engines)} if engines else {})}  # fmt: skip
        out["results"] = out.get("results", 0) or len(results)
    out["ok"] = bool((out.get("default") or {}).get("ok"))
    out["degraded"] = not out["ok"] and bool((out.get("fallback") or {}).get("ok"))
    out["seconds"] = round(time.monotonic() - t0, 2)
    return out


class BraveBackend:
    """Brave Search API (web results). Docs: https://api-dashboard.search.brave.com/app/documentation."""

    name, label = "brave", "Brave Search"
    URL = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, api_key: str, http, timeout: float = 10.0, sleep=None, retries: int = 1):
        import time

        self.key, self.http, self.timeout = api_key, http, timeout
        self.sleep, self.retries = sleep or time.sleep, retries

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

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        params = {
            "q": query,
            "count": max(1, min(int(n), 20)),
            **({"search_lang": lang} if lang else {}),
            "extra_snippets": "true",
            "safesearch": "strict",
        }
        headers = {"Accept": "application/json", "X-Subscription-Token": self.key}
        r = self.http.get(self.URL, params=params, headers=headers, timeout=self.timeout)
        if r.status_code == 429:
            err = self.limit_error(r)
            if err.code == "search_rate_limited" and (err.retry_after or 0) <= 2 and self.retries:
                self.sleep(max(1.0, err.retry_after or 1.0))  # per-second window: one polite retry
                r = self.http.get(self.URL, params=params, headers=headers, timeout=self.timeout)
                if r.status_code == 429:
                    raise self.limit_error(r)
            else:
                raise err
        results = ((_json(r, self.label).get("web") or {}).get("results")) or []
        out = []
        for x in results[:n]:
            if not isinstance(x, dict):
                continue
            extra = " ".join(_clean(e) for e in (x.get("extra_snippets") or [])[:2] if isinstance(e, str))
            snippet = _clean(x.get("description")) + (" " + extra if extra else "")
            age = _clean(x.get("age") or x.get("page_age") or "")
            thumb = x.get("thumbnail") if isinstance(x.get("thumbnail"), dict) else {}
            image = _image(thumb.get("src")) if not thumb.get("logo") else {}  # Brave's own image proxy
            out.append(
                {"title": _clean(x.get("title")), "url": x.get("url") or "", "snippet": snippet, "date": age, **image}
            )
        return out

    NEWS_URL = "https://api.search.brave.com/res/v1/news/search"

    def news(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        """Brave's News Search (``freshness=pd``: the past day). Title, link, age and the outlet's host only."""
        params = {"q": query, "count": max(1, min(int(n), 20)), "freshness": "pd", "safesearch": "strict",
                  **({"search_lang": lang} if lang else {}), **({"country": "fr"} if lang == "fr" else {})}  # fmt: skip
        headers = {"Accept": "application/json", "X-Subscription-Token": self.key}
        r = self.http.get(self.NEWS_URL, params=params, headers=headers, timeout=self.timeout)
        if r.status_code == 429:
            raise self.limit_error(r)
        out = []
        for x in _json(r, self.label).get("results") or []:
            if isinstance(x, dict) and _news_link(x.get("url")):
                meta = x.get("meta_url") if isinstance(x.get("meta_url"), dict) else {}
                out.append({"title": _clean(x.get("title")), "url": str(x.get("url")),
                            "date": str(x.get("page_age") or "")[:32] or _clean(x.get("age"))[:32],
                            "outlet": _clean(meta.get("hostname") or "")[:60]})  # fmt: skip
        return out[:n]


class TavilyBackend:
    """Tavily Search API. Docs: https://docs.tavily.com/documentation/api-reference/endpoint/search."""

    name, label = "tavily", "Tavily"
    URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str, http, timeout: float = 15.0):
        self.key, self.http, self.timeout = api_key, http, timeout

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        body = {"query": query, "max_results": max(1, min(int(n), 20)), "search_depth": "basic"}
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        r = self.http.post(self.URL, json=body, headers=headers, timeout=self.timeout)
        return [
            {"title": _clean(x.get("title")), "url": x.get("url") or "", "snippet": _clean(x.get("content"))[:600]}
            for x in (_json(r, self.label).get("results") or [])[:n]
            if isinstance(x, dict)
        ]


class _Refused(Exception):
    """One Wikipedia API refused (429 / 403 / 503): its twin is asked next."""

    def __init__(self, status: int, wait: float | None):
        super().__init__(f"HTTP {status}")
        self.status, self.wait = status, wait


class WikipediaBackend:
    """Wikipedia full-text search with the intro of each page, from the MediaWiki Action API, else its twin.

    No key. Encyclopaedic, not news: fine for facts, definitions, organisations; weak for prices, rates or
    anything recent. The language follows the conversation (fr or en). Wikimedia asks API clients for a
    descriptive User-Agent with a contact (https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)
    and limits unauthenticated clients (https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits): 200 requests a
    minute, 3 at once, ``Retry-After`` honoured. Measured from a shared cloud address (29/11/2026): the Action API
    (``w/api.php``) and the REST API answer 200 and 429 independently, so when one refuses (429 / 403 / 503) the
    other one (``w/rest.php/v1/search/page``) is asked, then Wikimedia Enterprise when the server holds its
    credentials; a short ``Retry-After`` (≤ 3 s) is waited for once, a longer one keeps that API aside meanwhile.
    Answers are cached (``CACHE_TTL``); never more than 3 Wikimedia requests at once in the process.
    """

    name = "wikipedia"
    LANGS = ("fr", "en")

    def __init__(
        self, http, timeout: float = 10.0, contact: str | None = None, lang: str = "fr", sleep=None, retries: int = 1,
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

    def _get(self, url: str, params: dict):
        from urllib.parse import urlsplit

        from birds.harness import wikimedia

        with wikimedia.slot(urlsplit(url).hostname, error=lambda: _Refused(503, None)):
            r = self.http.get(url, params=params, headers=self.headers, timeout=self.timeout)
        if r.status_code in wikimedia.FAILOVER:
            raise _Refused(r.status_code, _retry_after(r))
        return r

    def _action(self, query: str, n: int, lang: str) -> list[dict]:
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
            "maxlag": 5,
        }
        r = self._get(f"https://{lang}.wikipedia.org/w/api.php", params)
        pages = ((_json(r, self.label_for(lang)).get("query") or {}).get("pages")) or []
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

    def _rest(self, query: str, n: int, lang: str) -> list[dict]:
        """The core REST API's page search: title, description and a highlighted excerpt per page."""
        from birds.harness import wikimedia

        r = self._get(f"https://{lang}.wikipedia.org/w/rest.php/v1/search/page", {"q": query, "limit": n})
        out = []
        for p in (_json(r, self.label_for(lang)).get("pages") or [])[:n]:
            if not isinstance(p, dict) or not p.get("title"):
                continue
            desc, excerpt = _clean(p.get("description")), _clean(p.get("excerpt"))
            thumb = str(((p.get("thumbnail") or {}) if isinstance(p.get("thumbnail"), dict) else {}).get("url") or "")
            out.append({"title": _clean(p.get("title")), "url": wikimedia.wiki_url(lang, p.get("key") or p["title"]),
                        "snippet": (f"{desc}. {excerpt}" if desc and excerpt else desc or excerpt)[:600],
                        **_image(_rest_thumb(thumb))})  # fmt: skip
        return out

    def _enterprise(self, query: str, n: int, lang: str) -> list[dict]:
        """Wikimedia Enterprise looks up one exact title, not a search: the query as a title (« Tour Eiffel »)."""
        from birds.harness import wikimedia

        title = " ".join(query.split())
        title = title[:1].upper() + title[1:]
        try:
            row = self.enterprise.article(self.http, title, lang)
        except Exception:  # noqa: BLE001 - the last route: its failure leaves the error of the first two
            return []
        if not row:
            return []
        return [{"title": _clean(row.get("name") or title), "url": wikimedia.wiki_url(lang, row.get("name") or title),
                 "snippet": _clean(row.get("abstract"))[:600]}]  # fmt: skip

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        from birds.harness import geo, wikimedia

        lang = lang if lang in self.LANGS else self.default_lang
        n = max(1, min(int(n), 10))
        key = geo.Policy.key("opendata", "wikipedia-search", lang, " ".join(str(query).split()), n)
        hit = geo.POLICY.get(key)
        if hit is not None:
            rows, via = (hit.get("rows") or [], hit.get("via") or "") if isinstance(hit, dict) else (hit, "")
            self.last = {"backend": self.name, "label": self._label(lang, via), "cached": True,
                         **({"via": via} if via and via != "action" else {})}  # fmt: skip
            return [dict(x) for x in rows]
        host = f"{lang}.wikipedia.org"
        order = [r for r in (("action", self._action), ("rest", self._rest)) if not wikimedia.COOL.hot((host, r[0]))]
        statuses, waits = [], []
        found, via = None, ""
        for kind, fetch in order:
            try:
                found, via = fetch(query, n, lang), kind
                break
            except _Refused as e:
                statuses.append(e.status)
                waits.append(e.wait)
                wikimedia.COOL.mark((host, kind), e.wait)
        # classic Wikipedia first, its short polite retry included; Wikimedia Enterprise only as the last resort
        wait = wikimedia.short_wait(waits)
        if found is None and wait is not None and order and self.retries:
            self.sleep(wait)
            try:
                found, via = order[0][1](query, n, lang), order[0][0]
            except _Refused as e:
                statuses.append(e.status)
                waits.append(e.wait)
        if found is None and self.enterprise is not None:
            found = self._enterprise(query, n, lang) or None
            via = "enterprise" if found else ""
        if found is None:
            err = wikimedia.error_for(statuses[-1] if statuses else 429, next((w for w in waits if w), None))
            raise SearchError(err.code, f"{self.label_for(lang)}: {err}", err.retry_after)
        if found:
            geo.POLICY.put(key, {"rows": found, "via": via}, CACHE_TTL)
        self.last = {"backend": self.name, "label": self._label(lang, via), **({"via": via} if via != "action" else {})}
        return found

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
    CC BY-SA 4.0. The URL is the operator's (it may be a private address), never the model's."""

    name = "kiwix"
    ISO3 = {"fr": "fra", "en": "eng"}

    def __init__(self, base_url: str, http, book: str | None = None, timeout: float = 8.0, lang: str = "fr"):
        self.base, self.http, self.timeout = base_url.rstrip("/"), http, timeout
        self.book = (book or "").strip() or None
        self.default_lang = lang if lang in self.ISO3 else "fr"
        self.last: dict = {}

    @property
    def label(self) -> str:
        return self.label_for(self.default_lang)

    @staticmethod
    def label_for(lang: str | None) -> str:
        return WikipediaBackend.label_for(lang)

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        from urllib.parse import unquote, urlsplit
        from xml.etree import ElementTree

        from birds.harness import wikimedia

        lang = lang if lang in self.ISO3 else self.default_lang
        n = max(1, min(int(n), 10))
        params = {"pattern": query, "format": "xml", "pageLength": n}
        params.update({"content": self.book} if self.book else {"books.filter.lang": self.ISO3[lang]})
        r = self.http.get(self.base + "/search", params=params, timeout=self.timeout)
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
            out.append({"title": title, "url": wikimedia.wiki_url(lang, m.group(1)),
                        "snippet": _clean("".join(item.find("description").itertext())
                                          if item.find("description") is not None else "")[:600]})  # fmt: skip
            if len(out) >= n:
                break
        self.last = {"backend": self.name, "label": self.label_for(lang), "via": "kiwix"}
        return out


class FallbackSearch:
    """A first backend; when it fails (quota, refused key, outage) or finds nothing, the next one of the chain.

    An HTTP 200 with an empty list is treated as a failure too: a meta search whose engines all refused answers
    ``results: []`` in a tenth of a second, and passing that on left every question about recent facts without
    sources. ``last`` says which backend answered the latest call and why the first one was skipped, for the UI
    (``fallback_code``: the SearchError code, ``"empty"`` for nothing found, ``"search_failed"`` otherwise).
    """

    def __init__(self, primary, fallback):
        self.primary, self.fallback = primary, fallback
        self.name, self.label = primary.name, primary.label
        self.last: dict = {}

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        try:
            results = self.primary.search(query, n, lang=lang)
        except Exception as e:  # noqa: BLE001 - any failure of the first backend: try the next one
            return self._fall_back(query, n, lang, e.code if isinstance(e, SearchError) else "search_failed")
        if not results:
            return self._fall_back(query, n, lang, "empty", keep_on_error=True)
        self.last = {"backend": self.primary.name, "label": self.primary.label,
                     **dict(getattr(self.primary, "last", None) or {})}  # fmt: skip
        return results

    def _fall_back(self, query: str, n: int, lang: str | None, code: str, keep_on_error: bool = False) -> list[dict]:
        try:
            results = self.fallback.search(query, n, lang=lang)
        except Exception:  # noqa: BLE001
            if not keep_on_error:
                raise
            # the first backend did answer (nothing found) and the next one failed: that answer stands
            self.last = {"backend": self.primary.name, "label": self.primary.label,
                         **dict(getattr(self.primary, "last", None) or {})}  # fmt: skip
            return []
        inner = dict(getattr(self.fallback, "last", None) or {})  # a chain (SearXNG → Brave → Wikipedia)
        self.last = {
            "backend": inner.get("backend") or self.fallback.name,
            "label": inner.get("label")
            or (self.fallback.label_for(lang) if hasattr(self.fallback, "label_for") else self.fallback.label),
            "fallback_from": self.primary.label,
            "fallback_code": code,
        }
        return results


def chain(search) -> list:
    """The backends of a search chain, in the order they are asked."""
    out = []
    while isinstance(search, FallbackSearch):
        out.append(search.primary)
        search = search.fallback
    return out + ([search] if search is not None else [])


def news(search, query: str, n: int, lang: str | None = None) -> tuple[list[dict], str, str]:
    """(headlines, label of the engine that answered, code) from the first backend of the chain that has a news
    search (SearXNG « news », Brave News). ``code``: '' (found), « empty » (asked, nothing in the past day),
    « unavailable » (every news backend failed), « none » (no backend of this deployment searches news)."""
    code = "none"
    for b in chain(search):
        fn = getattr(b, "news", None)
        if not callable(fn):
            continue
        try:
            got = fn(query, n, lang=lang)
        except Exception:  # noqa: BLE001 - a news backend down: the next one, then a calm « unavailable »
            code = "unavailable" if code == "none" else code
            continue
        if got:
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
    for backend in chain(search):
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


class RelayBackend:
    """The web search of Bird's hosted chat (``POST <site>/api/search/relay``), for a Bird local that has no search
    engine of its own: the person uses Bird from its web page, nothing to configure. Search only — pages are still
    read from this machine. The site is set by the launcher (an allowed origin), never by the model."""

    name, label = "relay", "Bird"

    def __init__(self, site: str, http, timeout: float = 15.0, token: str | None = None):
        self.url, self.http, self.timeout = site.rstrip("/") + "/api/search/relay", http, timeout
        self.token = token  # Bird local in closed beta: this installation's relay token (birds/web/local_beta.py)
        self.last: dict = {}

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        headers = {"X-Bird-Relay": self.token} if self.token else {}
        r = self.http.post(self.url, json={"q": query[:300], "n": max(1, min(int(n), 10)), "lang": lang},
                           headers=headers, timeout=self.timeout)  # fmt: skip
        if r.status_code == 403:  # the closed beta: no token, or a revoked installation; Wikipedia takes over
            raise SearchError("beta_closed", "Bird local · bêta fermée : la recherche relayée par Bird demande l'accès")
        data = _json(r, self.label)
        if data.get("error"):
            raise SearchError("search_unavailable", f"{self.label}: {str(data['error'])[:120]}")
        # the step says the real engine, reached through Bird's chat: « SearXNG · via Bird », never a bare « Bird »
        engine = str(data.get("label") or "").strip()[:40] or {"searxng": "SearXNG", "brave": "Brave", "tavily": "Tavily",
                                                                "wikipedia": "Wikipédia"}.get(str(data.get("via")), "")  # fmt: skip
        self.last = {"via": data.get("via") or "bird", "label": f"{engine} · via Bird" if engine else "Bird"}
        out = []
        for x in data.get("results") or []:
            if isinstance(x, dict) and str(x.get("url") or "").startswith(("https://", "http://")):
                out.append({"title": str(x.get("title") or "")[:300], "url": str(x["url"])[:2000],
                            "snippet": str(x.get("snippet") or "")[:1000]})  # fmt: skip
        return out[:n]


def make_search(cfg, http):
    """The search chain the configuration gives: SearXNG first (the default), then Brave, then Tavily, each one
    the backup of the one before, and the no-key Wikipedia search last (unless ``search_default="none"``).
    None when search is off."""
    import os

    contact = getattr(cfg, "search_contact", None)
    wiki = (
        WikipediaBackend(http, contact=contact) if getattr(cfg, "search_default", "wikipedia") == "wikipedia" else None
    )
    kiwix = getattr(cfg, "kiwix_url", None) or os.environ.get("BIRD_KIWIX_URL", "").strip()
    if wiki is not None and kiwix:  # a hosted copy of Wikipedia: asked first, Wikipedia itself as its backup
        book = getattr(cfg, "kiwix_book", None) or os.environ.get("BIRD_KIWIX_BOOK", "").strip()
        wiki = FallbackSearch(KiwixBackend(kiwix, http, book=book), wiki)
    chain = []
    if getattr(cfg, "searxng_url", None):
        chain.append(SearxngBackend(cfg.searxng_url, http))
    if getattr(cfg, "brave_api_key", None):
        chain.append(BraveBackend(cfg.brave_api_key, http))
    if getattr(cfg, "tavily_api_key", None):
        chain.append(TavilyBackend(cfg.tavily_api_key, http))
    if getattr(cfg, "search_relay_url", None):
        chain.append(RelayBackend(cfg.search_relay_url, http, token=getattr(cfg, "search_relay_token", None)))
    tail = wiki
    for backend in reversed(chain):
        tail = FallbackSearch(backend, tail) if tail else backend
    return tail
