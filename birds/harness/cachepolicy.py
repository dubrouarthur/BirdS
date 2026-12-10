"""How long each kind of cached answer lives, what a freshness ask changes, and the purge of one kind (docs/CACHES.md).

One table (``KINDS``) for every cache of the harness: the process-wide ``geo.POLICY`` (L1, its disk mirror and the
shared L2 of birds/harness/toolcache.py), the web search results (birds/harness/tools/search_budget.py), the news
headlines of the morning brief, the pictures of decks and documents, and the memo of the model's calls
(birds/harness/answer_cache.py). Each kind has:

- **a life** (``ttl``): seconds, or a rule (« until the year's end », « until the ECB's next publication », « until
  midnight in Paris »). ``BIRD_CACHE_TTL_<KIND>`` overrides it without a code change (« 90 », « 30m », « 6h », « 7d »;
  « 0 » keeps nothing). The upstream's own ``Cache-Control: no-store`` always wins (the callers never keep such an
  answer), and MET Norway's ``Expires`` is never shortened (its terms: no new request before it);
- **a freshness rule** (``fresh_age``): when the turn asks for fresh data (« Régénérer », the model's ``recency``, or
  as a safety net words such as « aujourd'hui », « en ce moment », « latest »), an entry older than this is not
  served (0: never served, the source is asked again). ``None``: a freshness ask changes nothing, because the data
  cannot be fresher (a commune's code, a licence, the day's ECB rates, MET's forecast until its ``Expires``);
- **an epoch** in the shared store (``tc:ep:<kind>``): the console's « Vider le cache » bumps it. The shared keys
  carry it (an old entry is never read again, it expires on its own), and every instance notices the new value
  within ``CHECK_S`` and empties its own memory of that kind (lazily: at its next cache read).

Nothing here sees a query, a URL in clear in the store, or a person.
"""

from __future__ import annotations

import os
import re
import threading
import time
import unicodedata
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

MIN, HOUR, DAY = 60.0, 3600.0, 86400.0
MAX_TTL = 365 * DAY
CHECK_S = 30.0  # an instance reads the epochs of the shared store at most this often (purge seen within 30 s)
ZONE = "Europe/Paris"


@dataclass(frozen=True)
class Kind:
    ttl: float | str  # seconds, or a rule: "year_end", "ecb", "midnight", "deploy" (shipped with the code)
    fresh_age: float | None  # a freshness ask: the oldest entry still served (0: none), None: no change
    fr: str
    en: str
    sources: str  # who answers (shown in the console)
    terms: str = ""  # what the provider's terms say about keeping its answers, when they say something
    purge: bool = True


KINDS: dict[str, Kind] = {
    "weather": Kind("expires", None, "Météo", "Weather", "MET Norway",
                    "MET Norway : jamais redemandé avant son en-tête Expires (conditions d'usage) ; 30 min sans "
                    "Expires"),
    "encyclopedia": Kind(7 * DAY, 0, "Encyclopédie", "Encyclopedia", "Wikipédia, Wikidata"),
    "papers": Kind(7 * DAY, 0, "Articles scientifiques", "Research papers", "OpenAlex, Crossref"),
    "companies": Kind(7 * DAY, 0, "Entreprises", "Companies", "Annuaire des entreprises (INSEE, INPI)",
                      "VIES (numéro de TVA) : jamais gardé"),
    "places": Kind(30 * DAY, None, "Communes et adresses", "Towns and addresses",
                   "API Géo, Géoplateforme, BAN, Nominatim, Photon",
                   "Nominatim (OSMF) demande de garder les réponses ; une adresse ou un point ne sont jamais "
                   "partagés"),
    # points of interest (Overpass: shops, pharmacies, opening hours): they open, close and change hours, so they
    # keep the 7 days they had and a freshness ask (« ouvert en ce moment ») asks again; not the 30 days of a commune
    "pois": Kind(7 * DAY, 0, "Lieux et commerces", "Points of interest", "OpenStreetMap (Overpass)"),
    "statistics": Kind(7 * DAY, 0, "Statistiques", "Statistics", "Eurostat, Banque mondiale, INSEE"),
    "images": Kind(30 * DAY, None, "Images libres et licences", "Free images and licences", "Wikimedia Commons"),
    "holidays": Kind("year_end", None, "Jours fériés et vacances", "Public and school holidays",
                     "calendrier.api.gouv.fr, Nager.Date, Éducation nationale"),
    "water": Kind(DAY, 0, "Qualité de l'eau", "Tap water", "Hub'Eau (ARS)"),
    # RTE publishes a point every quarter of an hour: never fresher than that, so a freshness ask changes nothing
    "energy": Kind(15 * MIN, None, "Mix électrique", "Electricity mix", "RTE éCO2mix (ODRÉ)"),
    # the air (Open-Meteo): hourly values of a forecast refreshed a few times a day, never fresher than the hour
    "air": Kind(HOUR, None, "Qualité de l'air et pollens", "Air quality and pollens", "Open-Meteo (CAMS)",
                "Open-Meteo : données CC BY 4.0, source citée sur la fiche"),
    # known risks (Géorisques): a register that moves slowly; its answers say « no-store », so none is kept today
    "risks": Kind(DAY, None, "Risques naturels et technologiques", "Natural and technological risks", "Géorisques",
                  "Géorisques : réponses marquées no-store, jamais gardées"),
    # energy labels (ADEME's DPE open data): aggregates of a dataset refreshed about once a week
    "dpe": Kind(DAY, None, "Étiquettes énergie (DPE)", "Energy labels (DPE)", "ADEME"),
    # fuel prices (the government's instant feed): refreshed every ten minutes, never fresher than that
    "fuel": Kind(10 * MIN, None, "Prix des carburants", "Fuel prices", "prix-carburants.gouv.fr (data.economie.gouv.fr)"),
    # the schools' directory (Annuaire de l'éducation): refreshed daily by the Ministry
    "schools": Kind(DAY, None, "Annuaire des établissements scolaires", "Schools directory", "Éducation nationale"),
    # the official MCP registry (connect_mcp, docs/MCP.md): servers published or updated a few times a day at most
    "connectors": Kind(DAY, None, "Registre des connecteurs MCP", "MCP connector registry", "Registre officiel MCP"),
    "fx": Kind("ecb", None, "Taux de change", "Exchange rates", "BCE",
               "BCE : gardés jusqu'à la publication suivante (16 h 05, jours TARGET)"),
    "routes": Kind(DAY, None, "Itinéraires", "Routes", "IGN Géoplateforme"),
    "tenders": Kind(HOUR, 0, "Marchés publics", "Public tenders", "BOAMP"),
    "search": Kind(6 * HOUR, 3 * MIN, "Recherche web", "Web search", "SearXNG, Brave, Tavily, Wikipédia",
                   "Brave Search API : le droit de stocker les résultats dépend de l'offre ; ici en mémoire de l'instance "
                   "seulement, jamais dans le stockage partagé"),
    "news": Kind(15 * MIN, None, "Actualités du brief", "Brief headlines", "Recherche d'actualités"),
    "quotes": Kind(MIN, 0, "Cours de bourse et crypto", "Quotes", "Twelve Data, CoinGecko",
                   "Twelve Data : flux sous licence, jamais partagé entre instances"),
    "about_bird": Kind("deploy", None, "À propos de Bird", "About Bird", "Livré avec le code", purge=False),
    "answers": Kind("midnight", None, "Mémo des réponses", "Answers memo", "Modèle Bird (mémo exact)"),
}
# the console in English: the sources and the terms (the French lines above are the reference)
EN = {
    "weather": ("MET Norway", "MET Norway: never asked again before its Expires header (terms of use); 30 min "
                "without Expires"),
    "encyclopedia": ("Wikipedia, Wikidata", ""),
    "papers": ("OpenAlex, Crossref", ""),
    "companies": ("French company register (INSEE, INPI)", "VIES (VAT number): never kept"),
    "places": ("API Géo, Géoplateforme, BAN, Nominatim, Photon", "Nominatim (OSMF) asks for answers to be kept; an "
               "address or a point is never shared"),
    "pois": ("OpenStreetMap (Overpass)", ""),
    "statistics": ("Eurostat, World Bank, INSEE", ""),
    "images": ("Wikimedia Commons", ""),
    "holidays": ("calendrier.api.gouv.fr, Nager.Date, French Ministry of Education", ""),
    "water": ("Hub'Eau (regional health agencies)", ""),
    "energy": ("RTE éCO2mix (ODRÉ)", ""),
    "air": ("Open-Meteo (CAMS)", "Open-Meteo: CC BY 4.0 data, the source is credited on the card"),
    "risks": ("Géorisques", "Géorisques: answers marked no-store, never kept"),
    "dpe": ("ADEME", ""),
    "fuel": ("prix-carburants.gouv.fr (data.economie.gouv.fr)", ""),
    "schools": ("French Ministry of Education", ""),
    "connectors": ("Official MCP registry", ""),
    "fx": ("ECB", "ECB: kept until the next publication (16:05, TARGET days)"),
    "routes": ("IGN Géoplateforme", ""),
    "tenders": ("BOAMP", ""),
    "search": ("SearXNG, Brave, Tavily, Wikipedia", "Brave Search API: the right to store results depends on the "
               "plan; here in the instance's memory only, never in the shared store"),
    "news": ("News search", ""),
    "quotes": ("Twelve Data, CoinGecko", "Twelve Data: licensed feed, never shared between instances"),
    "about_bird": ("Ships with the code", ""),
    "answers": ("Bird model (exact memo)", ""),
}  # fmt: skip
PURGEABLE = tuple(k for k, v in KINDS.items() if v.purge)
assert len(PURGEABLE) <= 32, "one store call reads or bumps every epoch (32 commands at most)"

HOST_KIND = {
    "api.met.no": "weather",
    "fr.wikipedia.org": "encyclopedia", "en.wikipedia.org": "encyclopedia", "www.wikidata.org": "encyclopedia",
    "api.openalex.org": "papers", "api.crossref.org": "papers",
    "recherche-entreprises.api.gouv.fr": "companies",
    "geo.api.gouv.fr": "places", "data.geopf.fr": "places", "api-adresse.data.gouv.fr": "places",
    "nominatim.openstreetmap.org": "places", "photon.komoot.io": "places", "overpass-api.de": "pois",
    "ec.europa.eu": "statistics", "api.worldbank.org": "statistics", "api.insee.fr": "statistics",
    "commons.wikimedia.org": "images",
    "calendrier.api.gouv.fr": "holidays", "date.nager.at": "holidays", "data.education.gouv.fr": "holidays",
    "hubeau.eaufrance.fr": "water",
    "odre.opendatasoft.com": "energy",
    "air-quality-api.open-meteo.com": "air",
    "georisques.gouv.fr": "risks",
    "data.ademe.fr": "dpe",
    "data.economie.gouv.fr": "fuel",
    "registry.modelcontextprotocol.io": "connectors",
    "www.ecb.europa.eu": "fx", "data-api.ecb.europa.eu": "fx",
    "boamp-datadila.opendatasoft.com": "tenders",
    "api.twelvedata.com": "quotes", "api.coingecko.com": "quotes",
}  # fmt: skip
ROUTE_PATHS = ("/navigation/", "/isochrone")

# ---------------------------------------------------------------- what a cached thing is


def kind_of_url(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return "other"
    host = (parts.hostname or "").lower()
    if host == "data.geopf.fr" and any(p in parts.path for p in ROUTE_PATHS):
        return "routes"
    if host == "data.education.gouv.fr" and "/fr-en-annuaire-education/" in parts.path:
        return "schools"  # the directory, not the holidays the same portal publishes
    return HOST_KIND.get(host, "other")


def kind_of_parts(parts: tuple) -> str:
    """The kind of a ``geo.Policy.key`` (its parts: ("get" | "opendata" | "met", url), ("opendata", "wikipedia-
    search", …), ("opendata", "enterprise", …))."""
    if len(parts) >= 2 and parts[0] == "met":
        return "weather"
    if len(parts) == 2 and parts[0] in ("get", "opendata") and isinstance(parts[1], str):
        return kind_of_url(parts[1])
    if len(parts) >= 2 and parts[0] == "opendata" and parts[1] in ("wikipedia-search", "enterprise"):
        return "encyclopedia"
    return "other"


# ---------------------------------------------------------------- lives


def _env_name(kind: str) -> str:
    return "BIRD_CACHE_TTL_" + kind.upper()


_DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(s|m|min|h|d|j)?\s*$", re.I)
_UNITS = {"": 1.0, "s": 1.0, "m": MIN, "min": MIN, "h": HOUR, "d": DAY, "j": DAY}


def parse_duration(text: str | None) -> float | None:
    """« 90 », « 30m », « 6h », « 7d » (or « 7j ») -> seconds, else None (an unreadable value is ignored)."""
    m = _DURATION.match(str(text or ""))
    if not m:
        return None
    return max(0.0, min(MAX_TTL, float(m.group(1)) * _UNITS[(m.group(2) or "").lower()]))


def override(kind: str) -> float | None:
    return parse_duration(os.environ.get(_env_name(kind)))


def until_year_end(now: float) -> float:
    """Seconds to the next 1 January in Paris (a day at least: the last evening of the year keeps next year's)."""
    t = datetime.fromtimestamp(now, ZoneInfo(ZONE))
    nxt = datetime(t.year + 1, 1, 1, tzinfo=ZoneInfo(ZONE))
    return max(DAY, nxt.timestamp() - now)


def ttl(kind: str, default: float | None = None, *, now: float | None = None) -> float | None:
    """The life of an entry of ``kind`` written now (seconds), the environment's override first. None: not kept
    by a cache of the harness (``about_bird`` ships with the code). ``default``: an unknown kind's life."""
    spec = KINDS.get(kind)
    got = override(kind) if spec is not None else None
    if got is not None:
        return got
    if spec is None:
        return default
    t = time.time() if now is None else now
    rule = spec.ttl
    if isinstance(rule, (int, float)):
        return float(rule)
    if rule == "expires":  # MET's own Expires decides (birds/harness/tools/weather.py); this is the life without one
        return 30 * MIN
    if rule == "year_end":
        return until_year_end(t)
    if rule == "ecb":
        from birds.harness import toolcache

        return toolcache.fx_ttl(t)
    if rule == "midnight":
        from birds.harness import answer_cache

        return float(answer_cache.ttl_to_midnight(t))
    return None


def describe(kind: str, lang: str = "fr", *, now: float | None = None) -> str:
    """The life as the console says it: « 7 j », « 30 min », « jusqu'au 1er janvier »…"""
    spec = KINDS[kind]
    en = lang == "en"
    if override(kind) is None and isinstance(spec.ttl, str):
        return {
            "expires": "MET's Expires (else 30 min)" if en else "Expires de MET (sinon 30 min)",
            "year_end": "until 1 January" if en else "jusqu'au 1er janvier",
            "ecb": "until the ECB's next rates" if en else "jusqu'aux taux BCE suivants",
            "midnight": "until midnight (Paris)" if en else "jusqu'à minuit (Paris)",
            "deploy": "until the next deployment" if en else "jusqu'au prochain déploiement",
        }[spec.ttl]
    secs = ttl(kind, now=now) or 0.0
    if secs <= 0:
        return "not kept" if en else "non gardé"
    for unit, size in (("d" if en else "j", DAY), ("h", HOUR), ("min", MIN)):
        if secs >= size and secs % size == 0:
            return f"{int(secs // size)} {unit}"
    return f"{int(secs)} s"


# ---------------------------------------------------------------- freshness asks

_FRESH: ContextVar[bool] = ContextVar("bird_cache_fresh", default=False)

# A safety net only: the model decides recency (web_search's ``recency``), « Régénérer » says it too. These words
# make a turn ask for fresh data when the model did not say so; a false trigger costs one upstream request.
FRESH_WORDS = re.compile(
    r"\b(?:aujourd'?hui|en ce moment|actuellement|a l'instant|a cette heure|maintenant|en direct|tout juste|"
    r"derniere?s?|dernier|ce matin|ce soir|cet apres-midi|mis a jour|a jour|"
    r"today|tonight|right now|currently|at the moment|just now|latest|live|breaking|this morning|up to date)\b",
    re.I,
)


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).replace("’", "'")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def asks_fresh(text: str | None) -> bool:
    return bool(FRESH_WORDS.search(_fold(text or "")[:2000]))


@contextmanager
def fresh(on: bool = True):
    """Cache reads inside follow the freshness rule of each kind (the turn asked for fresh data)."""
    token = _FRESH.set(True) if on else None
    try:
        yield
    finally:
        if token is not None:
            _FRESH.reset(token)


def is_fresh() -> bool:
    return _FRESH.get()


def carry(fn: Callable) -> Callable:
    """``fn`` with this thread's freshness ask and private mode (toolcache.private), for a worker thread: a
    ContextVar does not follow ``ThreadPoolExecutor.submit``, so a search hedge or a research lane would otherwise
    serve a cached answer to a « Régénérer » (or write a private call to the shared store)."""
    from birds.harness import toolcache

    fresh_on, private_on = is_fresh(), toolcache.is_private()
    if not fresh_on and not private_on:
        return fn

    def run(*args, **kwargs):
        with fresh(fresh_on), toolcache.private(private_on):
            return fn(*args, **kwargs)

    return run


def max_age(kind: str, *, recency: str | None = None) -> float | None:
    """The oldest entry of ``kind`` that may be served now: None (any live entry), or seconds. ``recency``: the
    model's own freshness for this call (web_search « day »)."""
    spec = KINDS.get(kind)
    if spec is None or spec.fresh_age is None:
        return None
    if is_fresh() or recency == "day":
        return spec.fresh_age
    return None


def too_old(kind: str, born: float | None, now: float, *, recency: str | None = None) -> bool:
    age = max_age(kind, recency=recency)
    if age is None:
        return False
    return born is None or now - born > age


# ---------------------------------------------------------------- epochs and the purge


def epoch_key(kind: str) -> str:
    return f"tc:ep:{kind}"


def count_key(kind: str) -> str:
    return f"tc:n:{kind}"


class StoreUnavailable(RuntimeError):
    """A purge whose shared store did not answer (timeout, breaker open): nothing was purged anywhere."""


class Epochs:
    """The purge epoch of each kind, as this instance knows it, and what to empty here when one changes."""

    def __init__(self, *, monotonic=time.monotonic, check_s: float = CHECK_S):
        self.lock = threading.Lock()
        self.values: dict[str, int] = dict.fromkeys(PURGEABLE, 0)
        self.listeners: dict[str, list[Callable[[], int]]] = {k: [] for k in PURGEABLE}
        self.runner: Callable[[list], list | None] | None = None  # a toolcache.Breaker.run on the shared store
        self.monotonic, self.check_s = monotonic, check_s
        self._checked = -1e18

    def attach(self, runner) -> None:
        with self.lock:
            self.runner = runner
            self._checked = -1e18

    def on_purge(self, kind: str, fn: Callable[[], int]) -> None:
        """``fn`` empties this instance's memory of ``kind`` and returns how many entries it dropped."""
        self.listeners.setdefault(kind, []).append(fn)

    def of(self, kind: str) -> int:
        return self.values.get(kind, 0)

    def tag(self, kind: str) -> str:
        """What a shared key carries: the kind and its epoch."""
        return f"{kind}.{self.of(kind)}"

    def _clear(self, kind: str) -> int:
        n = 0
        for fn in list(self.listeners.get(kind, ())):
            try:
                n += int(fn() or 0)
            except Exception:  # noqa: BLE001 - one cache that cannot be emptied never stops the others
                pass
        return n

    def refresh(self, *, force: bool = False) -> None:
        """Read the epochs of the shared store (at most every ``check_s``) and empty what changed here."""
        runner = self.runner
        if runner is None:
            return
        now = self.monotonic()
        with self.lock:
            if not force and now - self._checked < self.check_s:
                return
            self._checked = now
        rows = runner([["GET", epoch_key(k)] for k in PURGEABLE])
        if not rows or len(rows) != len(PURGEABLE):
            return
        changed = []
        with self.lock:
            for k, raw in zip(PURGEABLE, rows, strict=True):
                try:
                    v = int(raw or 0)
                except (TypeError, ValueError):
                    continue
                if v != self.values.get(k, 0):
                    self.values[k] = v
                    changed.append(k)
        for k in changed:
            self._clear(k)

    def purge(self, kinds: list[str] | tuple[str, ...]) -> dict:
        """Empty ``kinds`` everywhere: their epochs bumped in the shared store (every instance follows within
        ``check_s``), this instance's memory now. Returns what was dropped, per kind: ``local`` (entries in this
        instance's memory), ``shared`` (entries written to the shared store since the last purge, some of which may
        already have expired; None without a shared store). Raises ``StoreUnavailable`` when there is a shared store
        and it did not answer."""
        kinds = [k for k in dict.fromkeys(kinds) if k in PURGEABLE]
        out: dict[str, dict] = {}
        runner = self.runner
        shared: dict[str, int | None] = dict.fromkeys(kinds)
        if runner is not None and kinds:
            # one call bumps every epoch (32 commands at most per call: the Supabase function), so a store that
            # fails mid-way never leaves half of « Vider tous les caches » done; the counts come after, best effort
            bumped = runner([["INCRBY", epoch_key(k), 1] for k in kinds])
            if bumped is None or len(bumped) != len(kinds):
                # the shared store did not answer: nothing is bumped here either (the next refresh would read the
                # old epoch back and serve the old shared entries again); the console says so and the owner retries
                raise StoreUnavailable("the shared cache store did not answer")
            with self.lock:
                for k, raw in zip(kinds, bumped, strict=True):
                    try:
                        self.values[k] = int(raw)
                    except (TypeError, ValueError):
                        self.values[k] = self.values.get(k, 0) + 1
            for j in range(0, len(kinds), 15):
                part = kinds[j : j + 15]
                got = runner([c for k in part for c in (["GET", count_key(k)], ["DEL", count_key(k)])])
                for i, k in enumerate(part):
                    try:
                        shared[k] = int((got or [])[2 * i] or 0)
                    except (IndexError, TypeError, ValueError):
                        shared[k] = None  # purged, the count is unknown
        if runner is None:
            with self.lock:  # no shared store: this instance only
                for k in kinds:
                    self.values[k] = self.values.get(k, 0) + 1
        for k in kinds:
            out[k] = {"local": self._clear(k), "shared": shared.get(k)}
        return out

    def counts(self) -> dict[str, int | None]:
        """Entries written to the shared store since the last purge, per kind (None without a store)."""
        runner = self.runner
        if runner is None:
            return dict.fromkeys(PURGEABLE)
        rows = runner([["GET", count_key(k)] for k in PURGEABLE])
        if not rows or len(rows) != len(PURGEABLE):
            return dict.fromkeys(PURGEABLE)
        out: dict[str, int | None] = {}
        for k, raw in zip(PURGEABLE, rows, strict=True):
            try:
                out[k] = int(raw or 0)
            except (TypeError, ValueError):
                out[k] = 0
        return out


EPOCHS = Epochs()


def note_write(kind: str) -> list:
    """The command that counts one entry of ``kind`` written to the shared store (sent with the write)."""
    return ["INCRBY", count_key(kind), 1]
