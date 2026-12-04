"""A shared second level (L2) under ``geo.POLICY``: the raw answers of fixed public APIs, shared by every instance.

On Vercel each instance has its own memory, and a cold start begins empty: the process-wide cache of the open-data
tools (``geo.POLICY``: geocoders, MET weather, ECB rates, Wikipedia, Eurostat, INSEE…) rarely serves a second person.
This module adds a level in the shared store (Upstash Redis first, else Bird's Supabase with migration 0008):

- **where**: at the HTTP level, under ``geo.Policy.get/put``, never on the text a tool returns. The tool runs again
  on a hit (a few milliseconds): its widget, its signed image URLs, its « il y a x min » and its language are made
  anew, and the harness applies ``guard.redact``, ``scan_injection`` and ``wrap_untrusted`` to its result as usual;
- **what**: only the answers of the hosts in ``SHARED_HOSTS`` (a closed list of public APIs, URLs built by the server
  from fixed bases), and never an empty or failed answer (no oracle « someone looked X up »), never an answer marked
  ``no-store`` (the callers never ``put`` one), never a call made inside ``private()`` (the morning brief located by
  « Utiliser ma position »), never VIES (``store=False``) nor the companies register (not in the list);
- **keys**: ``tc:v1:<epoch>:<HMAC(server key, normalized request)>``: the store never sees a URL nor a query, and
  ``BIRD_CACHE_EPOCH`` purges everything at once;
- **values**: zlib + base64 + an HMAC of integrity: a value altered in the store is refused (no injection through the
  store); more than ``MAX_VALUE`` compressed bytes stays in L1;
- **time**: 150 ms at most per read, a 60 s pause after a failure (the quota store's breaker): a slow or broken store
  never slows a turn; writes go in the background.

docs/CACHES.md. Counters (``STATS``, no host-free detail, never a query) feed birds/web/repeat_stats.py.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
import zlib
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

VERSION = "v1"
MAX_VALUE = 256 * 1024  # compressed bytes; larger answers stay in the instance's memory
READ_TIMEOUT_S = 0.15
PAUSE_S = 60.0
MAX_NOTES = 4096
LATE_S, LATE_TTL_S = 2 * 3600.0, 900.0  # the two hours after the ECB's usual publication: rates kept 15 min at most

# the closed list of public hosts whose raw answers may be shared between people (docs/CACHES.md)
SHARED_HOSTS = frozenset({
    "calendrier.api.gouv.fr", "date.nager.at",
    "fr.wikipedia.org", "en.wikipedia.org", "www.wikidata.org", "commons.wikimedia.org",
    "ec.europa.eu", "api.worldbank.org", "api.insee.fr", "api.openalex.org", "api.crossref.org",
    "geo.api.gouv.fr", "data.geopf.fr", "data.education.gouv.fr", "hubeau.eaufrance.fr",
    "odre.opendatasoft.com",
    "boamp-datadila.opendatasoft.com",
    "www.ecb.europa.eu", "data-api.ecb.europa.eu", "api.coingecko.com",
    "api.met.no", "api-adresse.data.gouv.fr", "nominatim.openstreetmap.org", "photon.komoot.io",
})  # fmt: skip
# never shared even on a listed host: VIES (a VAT number's holder) lives under ec.europa.eu
PRIVATE_PATHS = ("/taxation_customs/",)
# hosts whose name searches ignore case and spacing: one shared entry for « Paris », « paris » and « PARIS »
FOLD_HOSTS = frozenset({"fr.wikipedia.org", "en.wikipedia.org", "nominatim.openstreetmap.org", "photon.komoot.io",
                        "geo.api.gouv.fr"})  # fmt: skip
FOLD_PARAMS = frozenset({"q", "srsearch", "search", "name", "nom"})
# a person's own places are never shared, even on a listed host: a postal address (a house number or a postcode in
# what a geocoder is asked), a search around a point, a reverse lookup, a route between two points. Who looked up
# « 12 rue des Lilas » or a route from given coordinates must not become an oracle shared by every instance, nor sit
# readable in the store. MET's forecast (lat/lon by design, a geocoded town) is the one point-based request shared.
GEOCODER_HOSTS = frozenset({"api-adresse.data.gouv.fr", "data.geopf.fr", "nominatim.openstreetmap.org",
                            "photon.komoot.io"})  # fmt: skip
POINT_PARAMS = frozenset({"lat", "lon", "lng", "latitude", "longitude", "viewbox", "point", "geofilter.distance"})
POINT_PATHS = ("/reverse", "/navigation/", "/isochrone")

STATS: Counter = Counter()  # "<layer>:<host>:<event>" -> n (flushed by birds/web/repeat_stats.py)
_STATS_LOCK = threading.Lock()
_PRIVATE: ContextVar[bool] = ContextVar("bird_tool_cache_private", default=False)


def count(layer: str, host: str, event: str, n: int = 1) -> None:
    with _STATS_LOCK:
        STATS[f"{layer}:{host or '-'}:{event}"] += n


@contextmanager
def private(on: bool = True):
    """Calls made inside stay in the instance's memory (L1): the morning brief located from the person's position."""
    token = _PRIVATE.set(True) if on else None
    try:
        yield
    finally:
        if token is not None:
            _PRIVATE.reset(token)


def is_private() -> bool:
    return _PRIVATE.get()


# ---------------------------------------------------------------- what a cache key stands for


def _fold(value: str) -> str:
    return " ".join(str(value).split()).casefold()


def normalized_url(url: str) -> tuple[str, str] | None:
    """(host, the URL as the shared key sees it): name parameters folded on the hosts that ignore case."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return None
    query = parts.query
    if host in FOLD_HOSTS and query:
        query = urlencode(
            [(k, _fold(v) if k in FOLD_PARAMS else v) for k, v in parse_qsl(query, keep_blank_values=True)]
        )
    return host, urlunsplit(("https", host, parts.path, query, ""))


def describe(parts: tuple) -> tuple[str, str] | None:
    """(host, normalized request) for the ``geo.Policy.key`` parts that stand for one public HTTP request, else None
    (a key this module does not know is never shared)."""
    if len(parts) == 2 and parts[0] in ("get", "opendata", "met") and isinstance(parts[1], str):
        got = normalized_url(parts[1])
        if got is None:
            return None
        host, url = got
        if any(p in urlsplit(url).path for p in PRIVATE_PATHS) or personal_place(host, url):
            return None
        return host, f"{parts[0]}|{url}"
    if len(parts) == 5 and parts[:2] == ("opendata", "wikipedia-search") and parts[2] in ("fr", "en"):
        return f"{parts[2]}.wikipedia.org", f"wsearch|{parts[2]}|{_fold(parts[3])}|{parts[4]}"
    return None


def personal_place(host: str, url: str) -> bool:
    """A request that stands for a place of the person's own (an address, a point, a route): never shared."""
    if host == "api.met.no":
        return False
    parts = urlsplit(url)
    if any(p in parts.path for p in POINT_PATHS):
        return True
    params = parse_qsl(parts.query, keep_blank_values=True)
    if any(k.lower() in POINT_PARAMS for k, _ in params):
        return True
    return host in GEOCODER_HOSTS and any(k in ("q", "text", "address") and any(c.isdigit() for c in v)
                                          for k, v in params)  # fmt: skip


def empty(value) -> bool:
    """An answer that found nothing: never shared (it would tell that someone looked for it)."""
    if value in (None, "", [], {}):
        return True
    if isinstance(value, dict):
        if "data" in value and "exp" in value:  # MET's entry: {"data", "exp", "lm"}
            return empty(value.get("data"))
        for k in ("features", "results", "rows", "hits"):
            if k in value and not value[k]:
                return True
        q = value.get("query")
        if isinstance(q, dict) and "search" in q and not q["search"]:
            return True
    return False


# ---------------------------------------------------------------- the ECB's next publication


def easter(year: int) -> date:
    """Gregorian Easter Sunday (anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month = (h + m - 7 * n + 114) // 31
    day = (h + m - 7 * n + 114) % 31 + 1
    return date(year, month, day)


def target_open(d: date) -> bool:
    """A TARGET2 business day: not a weekend, not 1/1, Good Friday, Easter Monday, 1/5, 25/12, 26/12."""
    if d.weekday() >= 5:
        return False
    e = easter(d.year)
    closed = {date(d.year, 1, 1), e - timedelta(days=2), e + timedelta(days=1), date(d.year, 5, 1),
              date(d.year, 12, 25), date(d.year, 12, 26)}  # fmt: skip
    return d not in closed


def fx_ttl(now: float | None = None, *, low: float = 300.0, high: float = 86400.0) -> float:
    """Seconds until the next euro reference rates (16:05 Europe/Berlin on a TARGET business day), kept within
    [low, high]: the rates of the day are kept until the next ones exist, never an hour of stale rates after them."""
    zone = ZoneInfo("Europe/Berlin")
    t = datetime.fromtimestamp(time.time() if now is None else now, UTC).astimezone(zone)
    d = t.date()
    published = datetime(d.year, d.month, d.day, 16, 5, tzinfo=zone)
    if target_open(d) and published <= t < published + timedelta(seconds=LATE_S):
        # the ECB is sometimes late: the file read just after 16:05 may still hold yesterday's rates, and keeping it
        # until tomorrow's publication would serve them a whole day; a short life until the late window is over
        return max(low, min(high, LATE_TTL_S))
    for _ in range(10):
        at = datetime(d.year, d.month, d.day, 16, 5, tzinfo=zone)
        if target_open(d) and at > t:
            return max(low, min(high, (at - t).total_seconds()))
        d += timedelta(days=1)
    return high


# ---------------------------------------------------------------- stores


class MemoryCacheStore:
    """The cache store in this process (tests, benches): GET, SET … EX, DEL, INCRBY, EXPIREAT, like Redis."""

    def __init__(self, now=time.time):
        self.clock, self.data, self._lock = now, {}, threading.Lock()
        self.commands: list[list] = []  # every command received, for the privacy tests
        self.fail = False

    def pipeline(self, commands: list[list]) -> list:
        if self.fail:
            raise RuntimeError("store down")
        out: list = []
        with self._lock:
            now = self.clock()
            self.commands += [list(c) for c in commands]
            for key in [k for k, (_, exp) in self.data.items() if exp is not None and exp <= now]:
                del self.data[key]
            for name, *args in commands:
                if name == "GET":
                    out.append(None if args[0] not in self.data else str(self.data[args[0]][0]))
                elif name == "SET":
                    exp = now + float(args[3]) if len(args) >= 4 and str(args[2]).upper() == "EX" else None
                    self.data[args[0]] = (args[1], exp)
                    out.append("OK")
                elif name == "DEL":
                    out.append(1 if self.data.pop(args[0], None) is not None else 0)
                elif name == "INCRBY":
                    value, exp = self.data.get(args[0], (0, None))
                    self.data[args[0]] = (int(value) + int(args[1]), exp)
                    out.append(int(value) + int(args[1]))
                elif name == "EXPIREAT":
                    if args[0] in self.data:
                        self.data[args[0]] = (self.data[args[0]][0], float(args[1]))
                    out.append(1 if args[0] in self.data else 0)
                else:
                    raise ValueError(f"unsupported command: {name}")
        return out


def store_from(s, *, timeout: float = 0.5):
    """The shared cache store the settings name (``tool_cache_store``: auto | upstash | supabase | off), or None.
    Auto: Upstash first (a real cache, LRU eviction), else Bird's Supabase (migration 0008, ``public.bird_cache``).
    None without a stable signing key: keys made with an ephemeral one would differ on every instance."""
    from birds.web import quota

    choice = (getattr(s, "tool_cache_store", "auto") or "auto").lower()
    if choice == "off" or getattr(s, "signing", "ephemeral") == "ephemeral":
        return None
    try:
        if choice in ("auto", "upstash") and s.quota_store_url and s.quota_store_token:
            return quota.UpstashStore(s.quota_store_url, s.quota_store_token, timeout=timeout)
        if (
            choice in ("auto", "supabase")
            and getattr(s, "supabase_url", None)
            and getattr(s, "supabase_secret_key", None)
        ):
            return SupabaseCacheStore(s.supabase_url, s.supabase_secret_key, timeout=timeout)
    except ValueError:
        return None
    return None


class SupabaseCacheStore:
    """Bird's Postgres through ``public.bird_cache(cmds jsonb)`` (migration 0008): GET, SET … EX, DEL, INCRBY,
    EXPIREAT on the private table ``bird.kv_cache``; only the server's secret key may call it."""

    def __init__(self, url: str, key: str, *, client=None, timeout: float = 0.5):
        from birds.web.quota import SupabaseStore

        self._inner = SupabaseStore(url, key, client=client, timeout=timeout)

    def pipeline(self, commands: list[list]) -> list:
        inner = self._inner
        r = inner._http().post(inner.url + "/rest/v1/rpc/bird_cache", json={"cmds": commands},
                               headers={"apikey": inner._key, "Authorization": f"Bearer {inner._key}"},
                               timeout=inner.timeout)  # fmt: skip
        if r.status_code != 200:
            raise RuntimeError(f"store answered {r.status_code}")
        rows = r.json()
        if not isinstance(rows, list) or len(rows) != len(commands):
            raise RuntimeError("unexpected store answer")
        return rows


class Breaker:
    """One store, a time limit per call (the store's own client), and a pause after a failure."""

    def __init__(self, store, *, pause: float = PAUSE_S, monotonic=time.monotonic):
        self.store, self.pause, self._monotonic = store, pause, monotonic
        self._paused_until = -1e18

    @property
    def open(self) -> bool:
        return self._monotonic() < self._paused_until

    def run(self, commands: list[list]) -> list | None:
        if self.store is None or self.open:
            return None
        try:
            return self.store.pipeline(commands)
        except Exception:  # noqa: BLE001 - network, timeout, odd answer: L1 alone for a while
            self._paused_until = self._monotonic() + self.pause
            print(json.dumps({"event": "cache_store", "ok": False}), flush=True)  # no key, no value
            return None


# ---------------------------------------------------------------- the shared level


class L2:
    """Plugged into ``geo.POLICY.l2`` by the web server (``BIRD_TOOL_CACHE=1`` and a cache store)."""

    def __init__(self, store, secret: bytes, *, epoch: str = "0", wall=time.time, monotonic=time.monotonic,
                 background: bool = True, pause: float = PAUSE_S):  # fmt: skip
        self.breaker = Breaker(store, pause=pause, monotonic=monotonic)
        self._k_key = hmac.new(secret, b"bird|toolcache|key", hashlib.sha256).digest()
        self._k_mac = hmac.new(secret, b"bird|toolcache|mac", hashlib.sha256).digest()
        self.epoch, self.wall = str(epoch or "0")[:16], wall
        self.notes: OrderedDict[str, tuple[str, str, str]] = OrderedDict()  # key -> (host, normalized, kind)
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bird-l2") if background else None

    # what a geo.Policy key stands for (recorded when the key is made: no caller changes)
    def note(self, key: str, parts: tuple) -> None:
        got = describe(parts)
        if got is None:
            return
        from birds.harness import cachepolicy

        with self._lock:
            self.notes[key] = (*got, cachepolicy.kind_of_parts(parts))
            self.notes.move_to_end(key)
            while len(self.notes) > MAX_NOTES:
                self.notes.popitem(last=False)

    def _desc(self, key: str) -> tuple[str, str, str] | None:
        with self._lock:
            return self.notes.get(key)

    def host_of(self, key: str) -> str | None:
        got = self._desc(key)
        return got[0] if got else None

    def store_key(self, normalized: str, kind: str = "other") -> str:
        """``tc:v1:<BIRD_CACHE_EPOCH>:<kind>.<the kind's purge epoch>:<HMAC>``: « Vider le cache » of one kind bumps
        its epoch (birds/harness/cachepolicy.py) and the old entries are never read again."""
        from birds.harness import cachepolicy

        h = hmac.new(self._k_key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()[:40]
        return f"tc:{VERSION}:{self.epoch}:{cachepolicy.EPOCHS.tag(kind)}:{h}"

    def _mac(self, payload: bytes) -> str:
        return hmac.new(self._k_mac, payload, hashlib.sha256).hexdigest()[:32]

    def encode(self, value, exp: float, born: float | None = None) -> str | None:
        rec = {"v": value, "exp": round(exp, 1), **({"t": round(born, 1)} if born is not None else {})}
        raw = json.dumps(rec, ensure_ascii=False, separators=(",", ":"), default=str)
        packed = zlib.compress(raw.encode("utf-8"), 6)
        if len(packed) > MAX_VALUE:
            return None
        b64 = base64.b64encode(packed)
        return self._mac(b64) + "." + b64.decode("ascii")

    def decode(self, blob) -> tuple[object, float, float | None] | None:
        if not isinstance(blob, str) or "." not in blob:
            return None
        mac, b64 = blob.split(".", 1)
        if not hmac.compare_digest(mac, self._mac(b64.encode("ascii", "replace"))):
            return None  # altered in the store: never served
        try:
            rec = json.loads(zlib.decompress(base64.b64decode(b64), bufsize=MAX_VALUE * 8))
            return rec["v"], float(rec["exp"]), (float(rec["t"]) if rec.get("t") is not None else None)
        except (ValueError, KeyError, TypeError, zlib.error):
            return None

    def eligible(self, key: str) -> tuple[str, str, str] | None:
        got = self._desc(key)
        if got is None or got[0] not in SHARED_HOSTS:
            return None
        return got

    def get(self, key: str):
        """(value, absolute expiry, when it was written or None) from the shared store, or None."""
        got = self.eligible(key)
        if got is None:
            return None
        host, normalized, kind = got
        if is_private():
            count("l2", host, "skip_private")
            return None
        rows = self.breaker.run([["GET", self.store_key(normalized, kind)]])
        hit = self.decode(rows[0]) if rows else None
        if hit is None or hit[1] <= self.wall():
            count("l2", host, "miss")
            return None
        count("l2", host, "hit_l2")
        return hit

    def put(self, key: str, value, exp: float, shared: bool = True, *, born: float | None = None) -> None:
        from birds.harness import cachepolicy

        got = self.eligible(key)
        if got is None:
            return
        host, normalized, kind = got
        if not shared or empty(value):
            count("l2", host, "skip_empty")
            return
        if is_private():
            count("l2", host, "skip_private")
            return
        ttl = int(exp - self.wall())
        if ttl < 1:
            return
        blob = self.encode(value, exp, born)
        if blob is None:
            count("l2", host, "skip_size")
            return
        cmd = [["SET", self.store_key(normalized, kind), blob, "EX", ttl], cachepolicy.note_write(kind)]

        def write() -> None:
            if self.breaker.run(cmd) is not None:
                count("l2", host, "write")

        if self._pool is None:
            write()
        else:
            self._pool.submit(write)

    def flush(self) -> None:
        """Wait for the background writes (tests, benches)."""
        if self._pool is not None:
            self._pool.shutdown(wait=True)
            self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bird-l2")


def install(s, *, store=None) -> L2 | None:
    """Plug the shared level into ``geo.POLICY`` when the settings ask for it and a cache store exists."""
    from birds.harness import geo

    if not getattr(s, "tool_cache", False):
        geo.POLICY.l2 = None
        return None
    store = store if store is not None else store_from(s, timeout=READ_TIMEOUT_S)
    if store is None:
        geo.POLICY.l2 = None
        return None
    geo.POLICY.l2 = L2(store, s.signing_secret, epoch=getattr(s, "cache_epoch", "0"))
    from birds.harness import cachepolicy

    cachepolicy.EPOCHS.attach(geo.POLICY.l2.breaker.run)  # the purge epochs live in the same store
    return geo.POLICY.l2
