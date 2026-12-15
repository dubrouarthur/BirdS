"""Which outside services Bird calls, how often, how fast: counters per service and per tool, in memory per process.

Every HTTP request this process sends goes through ``httpx.Client.send`` / ``httpx.AsyncClient.send`` (model
endpoint, Supabase, SearXNG, Wikipedia, Openverse, pages read…). ``install`` wraps both once: each request is put in
a **service class** from its host (``classify``), then counted (calls, errors, a latency histogram). What is kept is
the class alone: never a URL, a host, a query, a header or a person (a page read on any site counts as « pages »).
Tools are counted the same way by the harness (``count_tool``: calls and errors per tool name).

The web app sends the deltas to Bird's database once a minute at most (``birds/web/outbound_stats.py``, table
``bird.outbound_daily``) and the owner's console shows them (« Services appelés », docs/ADMIN.md).
"""

from __future__ import annotations

import functools
import threading
import time
from urllib.parse import urlsplit

# latency buckets (upper bounds, ms); the last one is open: ≥ 10 s
BUCKETS_MS = (100, 250, 500, 1000, 2500, 5000, 10000)
N_BUCKETS = len(BUCKETS_MS) + 1

# what a call costs, for the console: gpu (the hosted model), paid (a quota we pay for), own (Bird's own services:
# its database, its SearXNG), free (public APIs with fair-use limits), web (any site, pages and pictures)
SERVICES: dict[str, str] = {
    "model": "gpu",
    "supabase": "own",
    "upstash": "own",
    "searxng": "own",
    "kiwix": "own",
    "brave": "paid",
    "tavily": "paid",
    "twelvedata": "paid",
    "coingecko": "paid",
    "resend": "paid",
    "wikipedia": "free",
    "wikidata": "free",
    "wikimedia": "free",
    "openverse": "free",
    "geo": "free",
    "weather": "free",
    "fx": "free",
    "opendata": "free",
    "favicons": "free",
    "mcp": "web",
    "pages": "web",
    "local": "own",  # this machine (a test client, a local model server not registered as « model »)
}

# host suffix -> service (checked in order: the first that matches)
_SUFFIXES: tuple[tuple[str, str], ...] = (
    ("endpoints.huggingface.cloud", "model"),
    ("supabase.co", "supabase"),
    ("upstash.io", "upstash"),
    ("api.search.brave.com", "brave"),
    ("api.tavily.com", "tavily"),
    ("twelvedata.com", "twelvedata"),
    ("coingecko.com", "coingecko"),
    ("api.resend.com", "resend"),
    ("wikidata.org", "wikidata"),
    ("wikipedia.org", "wikipedia"),
    ("wikimedia.org", "wikimedia"),
    ("openverse.org", "openverse"),
    ("openverse.engineering", "openverse"),
    ("nominatim.openstreetmap.org", "geo"),
    ("overpass-api.de", "geo"),
    ("photon.komoot.io", "geo"),
    ("tile.openstreetmap.org", "geo"),
    ("api.met.no", "weather"),
    ("open-meteo.com", "weather"),
    ("frankfurter.app", "fx"),
    ("frankfurter.dev", "fx"),
    ("ecb.europa.eu", "fx"),
    ("data.gouv.fr", "opendata"),
    ("api.gouv.fr", "opendata"),
    ("insee.fr", "opendata"),
    ("hubeau.eaufrance.fr", "opendata"),
    ("ressources.data.sncf.com", "opendata"),
    ("georisques.gouv.fr", "opendata"),
    ("data.ademe.fr", "opendata"),
    ("data.economie.gouv.fr", "opendata"),
    ("odre.opendatasoft.com", "opendata"),
    ("eurostat.ec.europa.eu", "opendata"),
    ("google.com/s2/favicons", "favicons"),
    ("icons.duckduckgo.com", "favicons"),
)

_LOCK = threading.Lock()
_HOSTS: dict[str, str] = {}  # exact host -> service, registered from the settings (SearXNG, the model, Kiwix)
_SERVICES: dict[str, list] = {}  # service -> [calls, errors, [bucket counts]]
_TOOLS: dict[str, list] = {}  # tool -> [calls, errors]
_INSTALLED = {"on": False}
MAX_TOOLS = 120  # tool names come from the catalogue; a bound all the same


def register(url_or_host: str | None, service: str) -> None:
    """Name the service behind a host this deployment configures (its SearXNG, its model endpoint, its Kiwix)."""
    if not url_or_host or service not in SERVICES:
        return
    raw = str(url_or_host).strip()
    host = (urlsplit(raw).hostname if "://" in raw else raw.split("/")[0].split(":")[0]) or ""
    if host:
        with _LOCK:
            _HOSTS[host.lower()] = service


def classify(host: str | None, path: str = "") -> str:
    """The service class of a request, from its host (and its path for a few shared hosts); « pages » otherwise."""
    h = (host or "").lower().split(":")[0].rstrip(".")
    if not h:
        return "pages"
    got = _HOSTS.get(h)
    if got:
        return got
    if h in ("localhost", "127.0.0.1", "::1", "[::1]", "testserver"):
        return "local"
    if "searx" in h:
        return "searxng"
    if "kiwix" in h:
        return "kiwix"
    hp = h + (path or "")
    for suffix, service in _SUFFIXES:
        if "/" in suffix:
            if hp.startswith(suffix) or hp.endswith(suffix) or ("." + suffix) in hp:
                return service
        elif h == suffix or h.endswith("." + suffix):
            return service
    if "favicon" in (path or "").lower():
        return "favicons"
    return "pages"


def _bucket(ms: float) -> int:
    for i, bound in enumerate(BUCKETS_MS):
        if ms < bound:
            return i
    return len(BUCKETS_MS)


def count(service: str, ms: float, error: bool) -> None:
    service = service if service in SERVICES else "pages"
    with _LOCK:
        row = _SERVICES.get(service)
        if row is None:
            row = _SERVICES[service] = [0, 0, [0] * N_BUCKETS]
        row[0] += 1
        row[1] += 1 if error else 0
        row[2][_bucket(ms)] += 1


@functools.lru_cache(maxsize=1)
def _catalogue() -> frozenset[str]:
    from birds.tools import PRODUCT_TOOL_NAMES

    return frozenset(PRODUCT_TOOL_NAMES)


def count_tool(name: str, error: bool = False) -> None:
    """A tool call. Only a name of Bird's catalogue is kept: the model may write any name (a made-up tool can carry
    words of the conversation), and these counters go to the database: anything else counts as « unknown »."""
    name = str(name or "")
    if not name:
        return
    if name not in _catalogue():
        name = "unknown"
    with _LOCK:
        row = _TOOLS.get(name)
        if row is None:
            if len(_TOOLS) >= MAX_TOOLS:
                return
            row = _TOOLS[name] = [0, 0]
        row[0] += 1
        row[1] += 1 if error else 0


def snapshot() -> dict:
    """{"services": {name: {"calls", "errors", "buckets"}}, "tools": {name: {"calls", "errors"}}} (copies)."""
    with _LOCK:
        return {
            "services": {k: {"calls": v[0], "errors": v[1], "buckets": list(v[2])} for k, v in _SERVICES.items()},
            "tools": {k: {"calls": v[0], "errors": v[1]} for k, v in _TOOLS.items()},
        }


def reset() -> None:
    with _LOCK:
        _SERVICES.clear()
        _TOOLS.clear()


def percentile(buckets: list[int], q: float) -> int | None:
    """The upper bound (ms) of the bucket that holds the q-th quantile; None without calls. The open last bucket
    reads as its lower bound (10 000 ms: « 10 s or more »)."""
    total = sum(buckets)
    if not total:
        return None
    need, seen = q * total, 0
    for i, n in enumerate(buckets):
        seen += n
        if seen >= need:
            return BUCKETS_MS[i] if i < len(BUCKETS_MS) else BUCKETS_MS[-1]
    return BUCKETS_MS[-1]


def _target(request) -> tuple[str, str]:
    """(host, path) of a request: the Host header first (a pinned connection's URL holds the IP), then the URL."""
    try:
        host = request.headers.get("host") or request.url.host or ""
        return str(host), str(request.url.path or "")
    except Exception:  # noqa: BLE001 - never a failure of the request for a counter
        return "", ""


def _done(request, t0: float, error: bool) -> None:
    try:
        host, path = _target(request)
        count(classify(host, path), (time.monotonic() - t0) * 1000.0, error)
    except Exception:  # noqa: BLE001 - counters never break a call
        pass


def install() -> bool:
    """Wrap ``httpx.Client.send`` and ``httpx.AsyncClient.send`` once (idempotent). Returns True when installed."""
    import httpx

    with _LOCK:
        if _INSTALLED["on"]:
            return True
        _INSTALLED["on"] = True
    sync_send, async_send = httpx.Client.send, httpx.AsyncClient.send

    def send(self, request, *args, **kwargs):
        t0 = time.monotonic()
        try:
            r = sync_send(self, request, *args, **kwargs)
        except BaseException:
            _done(request, t0, True)
            raise
        _done(request, t0, r.status_code >= 400)
        return r

    async def asend(self, request, *args, **kwargs):
        t0 = time.monotonic()
        try:
            r = await async_send(self, request, *args, **kwargs)
        except BaseException:
            _done(request, t0, True)
            raise
        _done(request, t0, r.status_code >= 400)
        return r

    send.__wrapped__ = sync_send  # type: ignore[attr-defined]
    asend.__wrapped__ = async_send  # type: ignore[attr-defined]
    httpx.Client.send = send  # type: ignore[method-assign]
    httpx.AsyncClient.send = asend  # type: ignore[method-assign]
    return True
