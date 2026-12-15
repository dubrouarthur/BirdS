"""The one HTTP path of the open-data tools: fixed hosts, the egress guard, polite spacing, caching, one retry.

Every URL here is built by the server from a fixed base (never a URL the model or a page wrote) and must belong to
``HOSTS``; redirects may not leave the host. Requests go through ``guard.fetch_bytes`` (deny lists, private
addresses refused, DNS pinning, size and time caps), with a generic User-Agent naming the application and its site
(Wikimedia, Crossref and OpenAlex etiquette) and nothing about the person: only the query itself leaves.

Caching: answers are kept in the process-wide ``geo.POLICY`` cache (optionally mirrored on disk, file names are
hashes) for the life of their kind (birds/harness/cachepolicy.py: encyclopedia 7 days, places 30 days…, within what
each provider's terms make reasonable; the second column of ``HOSTS`` is the fallback of an unlisted kind); an
answer marked ``no-store`` is never kept.
At most ``MAX_CALLS`` upstream requests per answer. A 429 or 5xx is a calm "try again later", never a crash.
"""

from __future__ import annotations

import json
import re
import zlib
from urllib.parse import urlencode, urlsplit

from birds.harness import cachepolicy, geo, guard
from birds.harness.guard import Blocked, ToolError

USER_AGENT = "BirdS/1.0 (+https://www.askbird.io; open data client) httpx"
MAX_CALLS = 6  # upstream requests per answer, all open-data providers together
# the 35B's agent loop gathering a document's material (an entry and its article, a series, a commune: 8 requests or so
# with Wikimedia's fallbacks): the live bench of 11/12/2026 saw the series refused after one entry (« lookup limit of
# this answer reached »), so the document lost its chart. Still a cap per answer, cached answers not counted
MAX_CALLS_AGENT = 12
MAX_BYTES = 2_500_000
TIMEOUT = 12.0
RETRY_AFTER = 1.2
DAY = 86400.0

# host -> (seconds between two requests, process-wide; cache TTL in seconds)
HOSTS: dict[str, tuple[float, float]] = {
    "calendrier.api.gouv.fr": (0.1, 30 * DAY),  # static tables (Etalab 2.0)
    "date.nager.at": (0.5, 30 * DAY),  # single maintainer, donation-funded: cache hard
    "fr.wikipedia.org": (0.2, DAY),
    "en.wikipedia.org": (0.2, DAY),
    "www.wikidata.org": (0.2, DAY),
    "commons.wikimedia.org": (0.2, 7 * DAY),  # picture licence and author (extmetadata)
    "ec.europa.eu": (0.3, DAY),  # Eurostat dissemination API
    "api.worldbank.org": (0.3, DAY),
    "api.insee.fr": (2.1, DAY),  # Melodi anonymous quota: about 30 requests a minute
    "boamp-datadila.opendatasoft.com": (0.3, 3600.0),  # new notices all day long: 1 hour
    "api.openalex.org": (0.2, DAY),
    "api.crossref.org": (0.3, DAY),
    "geo.api.gouv.fr": (0.05, 7 * DAY),
    "data.geopf.fr": (0.05, 7 * DAY),
    # markets (finance.py): end-of-day closes, a few minutes for crypto, the ECB's daily reference rates
    "api.twelvedata.com": (0.3, 900.0),  # licensed feed, behind BIRD_TWELVEDATA_API_KEY (8 requests/min on Basic)
    "api.coingecko.com": (1.0, 300.0),  # keyless public API: IP-based quota, attribution required
    "data-api.ecb.europa.eu": (0.2, 6 * 3600.0),  # ECB Data Portal (EXR), free reuse with the source quoted
    # school holidays (school.py) and the schools' directory (schools.py, kept one day: its own ttl): Opendatasoft
    # Explore v2.1 of the Ministry of Education, keyless (Etalab 2.0); the calendar changes a few times a year at most
    "data.education.gouv.fr": (0.3, 7 * DAY),
    # SNCF Gares & Connexions. Anonymous quota 10,000/day, no-store responses, no retries.
    "ressources.data.sncf.com": (9.0, 0.0),
    # tap water (water.py): Hub'Eau, the sanitary checks of the regional health agencies, keyless (Etalab 2.0);
    # new results arrive a few times a month: one day
    "hubeau.eaufrance.fr": (0.3, DAY),
    # the electricity mix now (energy.py): RTE éCO2mix as ODRÉ publishes it (Opendatasoft Explore v2.1), keyless
    # (Licence Ouverte 2.0); a new point every quarter of an hour: 15 minutes
    "odre.opendatasoft.com": (0.3, 900.0),
    # the air and the pollens (air.py): Open-Meteo Air Quality API, keyless (CAMS forecasts, CC BY 4.0); hourly
    # values, the forecast itself is refreshed a few times a day: one hour
    "air-quality-api.open-meteo.com": (0.2, 3600.0),
    # known risks of a place (risks.py): Géorisques (ministère de la Transition écologique, BRGM), keyless (Licence
    # Ouverte 2.0); its answers say « no-store », so none is kept whatever this life says
    "georisques.gouv.fr": (0.5, 3600.0),
    # energy labels of a commune or postcode (dpe.py): ADEME's data-fair API, keyless (Licence Ouverte 2.0), 600
    # anonymous requests a minute; the dataset is refreshed about once a week: one day
    "data.ademe.fr": (0.3, 86400.0),
    # fuel prices near a place (fuel.py): « Prix des carburants en France - flux instantané » on the Ministry of the
    # Economy's Opendatasoft portal, keyless (Licence Ouverte 2.0); the feed is refreshed every ten minutes: ten minutes
    "data.economie.gouv.fr": (0.3, 600.0),
    # MCP connectors asked in the chat (birds/harness/tools/connectors.py): the official MCP registry's public API,
    # keyless; a server's entry changes rarely: one day
    "registry.modelcontextprotocol.io": (0.3, DAY),
}
for _host, (_gap, _) in HOSTS.items():
    geo.INTERVALS.setdefault(_host, _gap)


def life_of(u: str) -> float | None:
    """How long an answer from ``u`` is kept: the life of its kind (birds/harness/cachepolicy.py, overridable with
    ``BIRD_CACHE_TTL_<KIND>``), else the host's own line of ``HOSTS``."""
    host = host_of(u)
    return cachepolicy.ttl(cachepolicy.kind_of_url(u), HOSTS.get(host, (0, DAY))[1])


def url(base: str, params: dict | list | None = None) -> str:
    if not params:
        return base
    return base + ("&" if "?" in base else "?") + urlencode(params, doseq=True)


def host_of(u: str) -> str:
    try:
        return (urlsplit(u).hostname or "").lower()
    except ValueError:
        return ""


def _no_store(headers: dict) -> bool:
    cc = str({str(k).lower(): v for k, v in (headers or {}).items()}.get("cache-control", "")).lower()
    return bool(re.search(r"\bno-store\b", cc))


def get(ctx, u: str, *, ttl: float | None = None, text: bool = False, accept: str = "application/json",
        types: tuple[str, ...] = ("application/json", "application/geo+json", "text/json", "application/vnd.api+json"),
        miss_ttl: float = 3600.0, max_bytes: int = MAX_BYTES, headers: dict | None = None, retry: bool = True, lane: str = "",
        store: bool = True):  # fmt: skip
    """JSON (or text) at ``u``, a URL built by the caller from a fixed base. Recorded answers when ``ctx.recorded``
    is set (the scripted demo and the tests): no network at all. ``headers``: an API key header (never in the URL,
    so neither the cache key nor a log line carries it). ``retry=False``: no second try on 429/5xx (the caller has
    another route, e.g. Wikipedia's twin API); the error then carries ``status`` and ``retry_after``.
    ``lane``: a rate lane of its own on a shared host (the IGN route service allows fewer requests a second than
    the geocoder of the same host), spaced as ``geo.INTERVALS`` says for that lane. ``store=False``: the answer is
    neither read from nor written to the cache (a VAT number's holder: nothing about it is kept on disk)."""
    host = host_of(u)
    if host not in HOSTS:
        raise Blocked(f"host not allowed for open data: {host or '?'}")
    recorded = getattr(ctx, "recorded", None)
    if recorded is not None:
        data = recorded(u)
        if data is None:
            raise ToolError("the service could not be reached (recorded)")
        return data
    cfg = ctx.config
    disk = getattr(cfg, "geo_cache_dir", None)
    key = geo.Policy.key("opendata", u)
    hit = geo.POLICY.get(key, disk) if store else None
    if hit is not None:
        return hit
    used = getattr(ctx, "opendata_calls", 0)
    if used >= (MAX_CALLS_AGENT if getattr(ctx, "agent_first", False) else MAX_CALLS):
        raise ToolError("lookup limit of this answer reached")
    ctx.opendata_calls = used + 1
    geo.POLICY.wait_turn(lane or host)
    body, hdrs = b"", {}
    for attempt in (0, 1):
        try:
            _, _, body, hdrs = guard.fetch_bytes(
                ctx.http, cfg, u, accept=accept, types=types, max_bytes=max_bytes, user_agent=USER_AGENT, headers=headers,
                timeout=min(TIMEOUT, cfg.http_timeout), redirect_ok=lambda nxt: host_of(nxt) == host,
            )  # fmt: skip
            break
        except ToolError as e:
            msg = str(e)
            m = re.match(r"HTTP (\d{3})", msg)
            wait = getattr(e, "retry_after", None)
            if not retry and m:
                err = ToolError(f"HTTP {m.group(1)}")
                err.status, err.retry_after = int(m.group(1)), wait
                raise err from None
            if msg.startswith("HTTP 429"):
                # Wikimedia and Crossref say « Retry-After: 1 »: one polite wait, once (their own, up to 3 s)
                if attempt == 0 and (wait is None or wait <= 3.0):
                    geo.POLICY.sleep(max(RETRY_AFTER, wait or 0.0))
                    continue
                err = ToolError("the service is busy (HTTP 429): try again in a minute")
                err.status, err.retry_after = 429, wait
                raise err from None
            if msg.startswith("HTTP 404"):
                raise ToolError("HTTP 404") from None
            # a reset connection or a 5xx: one more try, then a calm failure
            # (not after a timeout: it already spent the latency budget of the answer)
            if attempt == 0 and retry and (("could not be reached" in msg and "Timeout" not in msg)
                                           or re.match(r"HTTP 5\d\d", msg)):
                continue
            if m:
                e.status, e.retry_after = int(m.group(1)), wait
            raise
    ctx.bytes_fetched = getattr(ctx, "bytes_fetched", 0) + len(body)
    body = gunzip(body, max_bytes)
    if text:
        data = body.decode("utf-8", errors="replace")
    else:
        try:
            data = json.loads(body)
        except ValueError as e:
            raise ToolError("the service returned invalid JSON") from e
    if store and not _no_store(hdrs):
        empty = data in (None, "", [], {})
        life = ttl or life_of(u)
        geo.POLICY.put(key, data, min(miss_ttl, life or 0) if empty else life, disk, shared=not empty)
    return data


def gunzip(body: bytes, max_bytes: int = MAX_BYTES) -> bytes:
    """A gzip body the transport left compressed (Opendatasoft serves gzip; httpx decodes it only when the
    Content-Encoding header says so), inflated with the same size cap as the download: a bomb is refused."""
    if body[:2] != b"\x1f\x8b":
        return body
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        out = d.decompress(body, max_bytes + 1)
    except zlib.error as e:
        raise ToolError("the service returned a damaged compressed answer") from e
    if len(out) > max_bytes or d.unconsumed_tail:
        raise ToolError("the service's answer is too large")
    return out


def cite(ctx, link: str) -> int:
    """Add ``link`` to the run's sources (once) and return its number."""
    if link not in ctx.sources:
        ctx.sources.append(link)
    return ctx.sources.index(link) + 1


def link(u) -> str:
    """An https link the browser's ``safeUrl`` accepts: quotes, brackets and spaces percent-encoded (« l'éducation »
    in a Wikipedia title made the link plain text); anything that is not https is dropped."""
    u = str(u or "").strip()
    if not u.startswith("https://"):
        return ""
    for a, b in (("'", "%27"), ('"', "%22"), ("<", "%3C"), (">", "%3E"), (" ", "%20"), ("`", "%60"), ("\\", "%5C")):
        u = u.replace(a, b)
    return u


def lang_of(ctx) -> str:
    return ctx.lang if getattr(ctx, "lang", "fr") in ("fr", "en") else "fr"


def clean(text, n: int = 200) -> str:
    """One line of plain text, at most ``n`` characters (provider text is data: no markup survives)."""
    s = re.sub(r"<[^>]{0,200}>", "", str(text or ""))
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"
