"""Polite, resilient access to Wikimedia (Wikipedia, Wikidata, Commons, upload.wikimedia.org).

Wikimedia's rules for API clients (https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits, 2026, and
https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy): a descriptive User-Agent with
a contact (a URL or an e-mail; a generic ``python-httpx/…`` gets 403), at most 3 concurrent requests, and
``Retry-After`` honoured. Every request Bird sends to a Wikimedia host goes through this module's rules:

- ``ua_for(host, ua)``: the User-Agent actually sent; one without a contact is replaced by ``USER_AGENT`` (the
  guard applies it on every hop, so no path can send a generic one);
- ``slot(host)``: at most ``MAX_CONCURRENT`` requests to Wikimedia at once in this process;
- ``COOL``: an API that answered 429/503 with a long ``Retry-After`` is not asked again before that time (its twin
  API is asked instead: the Action API and the REST API are limited independently);
- ``Enterprise``: the optional Wikimedia Enterprise On-demand API, only when the server holds its credentials.

Whatever answered (Action API, REST API, Enterprise, a Kiwix copy), the source shown is Wikipedia, CC BY-SA 4.0.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from contextlib import contextmanager
from urllib.parse import quote

from birds.harness.guard import ToolError

CONTACT_URL = "https://www.askbird.io/a-propos/"
USER_AGENT = f"BirdS/1.0 (+{CONTACT_URL}; Wikimedia API client) httpx"
MAX_CONCURRENT = 3  # Wikimedia: no more than 3 concurrent requests per client
SLOT_WAIT = 10.0  # seconds a request waits for a free slot before giving up
MAX_RETRY_AFTER = 3.0  # a Retry-After up to this is waited for (once); a longer one switches API or fails
LICENSE = {"label": "CC BY-SA 4.0", "url": "https://creativecommons.org/licenses/by-sa/4.0/deed.fr"}

_DOMAINS = ("wikipedia.org", "wikimedia.org", "wikidata.org", "mediawiki.org", "wikimedia.com")
_GENERIC = re.compile(r"^\s*(python-httpx|python-requests|python-urllib|curl|wget|httpx|aiohttp|go-http-client|"
                      r"java|okhttp|node-fetch|undici|axios|mozilla/5\.0\s*$)", re.I)  # fmt: skip


def is_wikimedia(host: str | None) -> bool:
    host = (host or "").lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in _DOMAINS)


def conforming(ua: str | None) -> bool:
    """A User-Agent Wikimedia accepts: names a client and carries a contact (http(s) URL or e-mail)."""
    ua = str(ua or "")
    return bool(ua) and not _GENERIC.match(ua) and bool(re.search(r"https?://[\w.-]+\.\w+|[\w.+-]+@[\w-]+\.\w+", ua))


def ua_for(host: str | None, ua: str | None) -> str | None:
    """The User-Agent to send to ``host``: unchanged off Wikimedia, ``USER_AGENT`` when it would be non-conforming."""
    if not is_wikimedia(host) or conforming(ua):
        return ua
    return USER_AGENT


# ---------------------------------------------------------------- concurrency

_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT)


@contextmanager
def slot(host: str | None, wait: float = SLOT_WAIT, error=None):
    """Hold one of the ``MAX_CONCURRENT`` Wikimedia slots of the process while the block runs (no-op off Wikimedia).
    ``error``: the exception to raise when no slot frees up in ``wait`` seconds (default a ToolError)."""
    if not is_wikimedia(host):
        yield
        return
    if not _SLOTS.acquire(timeout=wait):
        raise (error() if error else ToolError("Wikipedia: too many requests at once, try again in a moment"))
    try:
        yield
    finally:
        _SLOTS.release()


# ---------------------------------------------------------------- errors, Retry-After, cooldown

CODES = {429: "wikipedia_rate_limited", 503: "wikipedia_unavailable", 403: "wikipedia_forbidden"}
MESSAGES = {
    "wikipedia_rate_limited": "Wikipedia is rate limiting this server (HTTP 429): try again in a minute",
    "wikipedia_unavailable": "Wikipedia is unavailable for now (HTTP 503): try again in a minute",
    "wikipedia_forbidden": "Wikipedia refused the request (HTTP 403): try again later",
    "wikipedia_failed": "Wikipedia did not answer",
}
FAILOVER = (429, 403, 503)  # statuses after which the twin API is asked


class WikimediaError(ToolError):
    """Wikipedia could not be reached by any route. ``code`` is stable (translated by the UI)."""

    def __init__(self, code: str, retry_after: float | None = None):
        super().__init__(MESSAGES.get(code, MESSAGES["wikipedia_failed"]))
        self.code, self.retry_after = code, retry_after


def error_for(status: int | None, retry_after: float | None = None) -> WikimediaError:
    return WikimediaError(CODES.get(int(status or 0), "wikipedia_failed"), retry_after)


def retry_after(headers) -> float | None:
    try:
        value = float((headers or {}).get("retry-after") or "")
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


class Cooldown:
    """Per (host, api) « not before » times set by a 429/503 with ``Retry-After``: the API is skipped meanwhile."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.until, self.lock = clock, {}, threading.Lock()

    def hot(self, key: tuple) -> bool:
        with self.lock:
            return self.until.get(key, 0.0) > self.clock()

    def mark(self, key: tuple, seconds: float | None) -> None:
        if seconds and seconds > MAX_RETRY_AFTER:
            with self.lock:
                self.until[key] = self.clock() + min(float(seconds), 600.0)

    def reset(self) -> None:
        with self.lock:
            self.until.clear()


COOL = Cooldown()


def short_wait(waits) -> float | None:
    """The smallest Retry-After of ``waits`` when it is short enough to wait for, else None."""
    ok = [w for w in waits if w is not None and w <= MAX_RETRY_AFTER]
    return max(1.0, min(ok)) if ok else None


# ---------------------------------------------------------------- Wikimedia Enterprise (optional)

ENTERPRISE_HOSTS = ("auth.enterprise.wikimedia.com", "api.enterprise.wikimedia.com")
ENTERPRISE_LOGIN = "https://auth.enterprise.wikimedia.com/v1/login"
ENTERPRISE_ARTICLE = "https://api.enterprise.wikimedia.com/v2/articles/{name}"
ENTERPRISE_FIELDS = ("name", "abstract", "url", "main_entity", "image", "is_part_of", "in_language")
TOKEN_TTL = 24 * 3600.0  # the access token lasts 24 h (docs: enterprise.wikimedia.com/docs/authentication/)
_TOKENS: dict[str, tuple[str, float]] = {}  # account -> (access token, expiry): in memory only, never logged
_TOKEN_LOCK = threading.Lock()


class Enterprise:
    """Wikimedia Enterprise On-demand API (free account: 50,000 lookups a month): article lookup by exact title,
    filtered on frwiki / enwiki. Used only after the Action API and the REST API both failed.

    Credentials come from the server's environment only: ``BIRD_WIKIMEDIA_ENTERPRISE_USER`` +
    ``BIRD_WIKIMEDIA_ENTERPRISE_PASSWORD`` (login → access token, cached 24 h) or ``BIRD_WIKIMEDIA_ENTERPRISE_TOKEN``.
    No value is ever put in a URL, a cache key, a log line or an error message. Each URL goes through the egress
    guard (``check_url``) when a config is given; only ``ENTERPRISE_HOSTS`` are ever contacted, no redirect followed.
    """

    def __init__(self, user: str = "", password: str = "", token: str = "", clock=time.time, timeout: float = 10.0):
        self.user, self._password, self._static = (user or "").strip().lower(), password or "", token or ""
        self.clock, self.timeout = clock, timeout

    def __repr__(self) -> str:  # never the secrets
        return f"Enterprise(user={'set' if self.user else 'unset'})"

    @property
    def configured(self) -> bool:
        return bool(self._static or (self.user and self._password))

    @staticmethod
    def _check(url: str, cfg) -> None:
        from urllib.parse import urlsplit

        from birds.harness import guard

        if (urlsplit(url).hostname or "").lower() not in ENTERPRISE_HOSTS:
            raise guard.Blocked("host not allowed for Wikimedia Enterprise")
        if cfg is not None:  # the operator's deny list applies; an allowlist gains these two fixed hosts
            from types import SimpleNamespace

            allow = tuple(cfg.allow_domains) + ENTERPRISE_HOSTS if cfg.allow_domains else ()
            guard.check_url(url, SimpleNamespace(allowed_ports=cfg.allowed_ports, deny_domains=cfg.deny_domains,
                                                 allow_domains=allow))  # fmt: skip

    def _timeout(self, deadline):
        """Its own timeout, cut to what is left of a web search's budget (tools/search_budget.Deadline)."""
        return self.timeout if deadline is None else deadline.timeout(self.timeout)

    def token(self, http, cfg=None, fresh: bool = False, deadline=None) -> str:
        if self._static:
            return self._static
        with _TOKEN_LOCK:
            held = _TOKENS.get(self.user)
            if held and not fresh and held[1] > self.clock():
                return held[0]
        self._check(ENTERPRISE_LOGIN, cfg)
        r = http.post(ENTERPRISE_LOGIN, json={"username": self.user, "password": self._password},
                      headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                      timeout=self._timeout(deadline), follow_redirects=False)  # fmt: skip
        if r.status_code != 200:
            raise WikimediaError(
                "wikipedia_enterprise_auth" if r.status_code in (400, 401, 403) else "wikipedia_failed"
            )
        try:
            data = r.json()
            tok = str(data["access_token"])
            ttl = min(float(data.get("expires_in") or TOKEN_TTL), TOKEN_TTL)
        except (ValueError, KeyError, TypeError):
            raise WikimediaError("wikipedia_failed") from None
        with _TOKEN_LOCK:
            _TOKENS[self.user] = (tok, self.clock() + max(60.0, ttl - 300.0))
        return tok

    def article(self, http, title: str, lang: str, cfg=None, deadline=None) -> dict | None:
        """The article ``title`` of ``{lang}wiki`` (``name``, ``abstract``, ``url``, ``main_entity``, ``image``) or
        None when there is no such article. Raises WikimediaError when the API refuses or fails. ``deadline``: a web
        search's budget; every request is cut to it and the login after a 401 is only retried when 2 s remain."""
        lang = lang if lang in ("fr", "en") else "fr"
        name = quote(" ".join(str(title).split()).replace(" ", "_"), safe="")
        if not name:
            return None
        url = ENTERPRISE_ARTICLE.format(name=name)
        params = [("fields", f) for f in ENTERPRISE_FIELDS] + [
            ("filters", json.dumps({"field": "is_part_of.identifier", "value": f"{lang}wiki"})),
            ("limit", "1"),
        ]
        self._check(url, cfg)
        for attempt in (0, 1):
            tok = self.token(http, cfg, fresh=attempt == 1, deadline=deadline)
            headers = {"Authorization": f"Bearer {tok}", "User-Agent": USER_AGENT, "Accept": "application/json"}
            with slot("api.enterprise.wikimedia.com"):
                r = http.get(url, params=params, headers=headers, timeout=self._timeout(deadline),
                             follow_redirects=False)  # fmt: skip
            room = deadline is None or deadline.left() > 2.0
            if r.status_code == 401 and attempt == 0 and not self._static and room:
                continue  # an expired token: log in again, once, when the budget allows it
            break
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise error_for(r.status_code, retry_after(r.headers)) if r.status_code in CODES else WikimediaError(
                "wikipedia_enterprise_auth" if r.status_code == 401 else "wikipedia_failed")  # fmt: skip
        if len(r.content) > 1_000_000:
            raise WikimediaError("wikipedia_failed")
        try:
            data = r.json()
        except ValueError:
            raise WikimediaError("wikipedia_failed") from None
        rows = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
        for row in rows:
            part = ((row or {}).get("is_part_of") or {}).get("identifier") if isinstance(row, dict) else None
            if isinstance(row, dict) and part in (None, f"{lang}wiki"):
                return row
        return None


MESSAGES["wikipedia_enterprise_auth"] = "Wikimedia Enterprise refused the server's credentials"


def enterprise(env=None) -> Enterprise | None:
    """The Enterprise client when the server's environment holds credentials, else None (the default)."""
    env = os.environ if env is None else env
    e = Enterprise(env.get("BIRD_WIKIMEDIA_ENTERPRISE_USER", ""), env.get("BIRD_WIKIMEDIA_ENTERPRISE_PASSWORD", ""),
                   env.get("BIRD_WIKIMEDIA_ENTERPRISE_TOKEN", ""))  # fmt: skip
    return e if e.configured else None


def wiki_url(lang: str, title: str) -> str:
    lang = lang if lang in ("fr", "en") else "fr"
    return f"https://{lang}.wikipedia.org/wiki/" + quote(str(title).strip().replace(" ", "_"), safe="()_,'-.:~!*")


def reset() -> None:
    """Forget cooldowns and tokens (tests)."""
    COOL.reset()
    with _TOKEN_LOCK:
        _TOKENS.clear()
