"""A simulated search world for the fixed search bench (scripts/search_eval.py) and the timing tests.

Every engine Bird asks (two SearXNG instances, Brave, Wikipedia's Action / REST / opensearch APIs, Tavily) is served
by ``httpx.MockTransport``: no network. Latencies run in *scaled real time* (``SCALE`` real seconds per simulated
second), so hedged requests in threads, deadlines and timeouts behave as they would in production while a scenario of
80 queries takes seconds. A request whose simulated latency passes its own httpx timeout sleeps that timeout, then
raises ``ReadTimeout``, as a real slow engine would.

The answers come from recorded cassettes when ``bench/search_eval/cassettes/<backend>/<id>.json`` exists (written by
scripts/search_record.py from a machine that reaches the engines), else from a synthetic world built from the query
row (expected keywords and domains): good pages, the engine's own redirect links, tracking-parameter duplicates, an
off-topic page, publication dates for news. Faults are injected per scenario (CAPTCHA, outages, quota, timeouts).

Nothing here reads a conversation; the cassettes hold engine answers to the fixed bench queries only.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
QUERIES = ROOT / "bench" / "search_eval" / "queries.jsonl"
CASSETTES = ROOT / "bench" / "search_eval" / "cassettes"
SCALE = 0.02  # real seconds per simulated second
TODAY = "2026-12-02"

_T0 = time.monotonic()
_real_sleep = time.sleep


def vclock() -> float:
    """Simulated seconds since import."""
    return (time.monotonic() - _T0) / SCALE


def vsleep(seconds: float) -> None:
    if seconds and seconds > 0:
        _real_sleep(seconds * SCALE)


def load_queries(path: Path = QUERIES) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------- the synthetic world


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "page"


def _seed(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def good_pages(row: dict) -> list[dict]:
    kw = " ".join(row["keywords"])
    out = []
    for i, d in enumerate(row["good_domains"]):
        if d == "wikipedia.org":
            url = f"https://{row['lang']}.wikipedia.org/wiki/{quote(row['keywords'][0].title().replace(' ', '_'))}"
        else:
            url = f"https://www.{d}/{_slug(row['query'])}-{i}"
        page = {"title": f"{kw.title()} : {row['query']} | {d}", "url": url,
                "content": f"{row['query']} — informations sur {kw} publiées par {d}."}
        if i:  # a real good page rarely repeats the whole query: one keyword of it (review 04/12/2026)
            word = row["keywords"][-1]
            page = {"title": f"{word.title()} : l'essentiel | {d}", "url": url,
                    "content": f"Ce qu'il faut savoir sur {word}, par {d}."}
        if row["recency"] != "none" and i % 4 != 3:
            page["publishedDate"] = f"2026-11-{28 - i:02d}T08:00:00"
        out.append(page)
    return out


def noise(row: dict) -> dict:
    q = row["query"]
    return {
        "engine": {"title": q, "url": f"https://www.bing.com/ck/a?!&&p={_seed(q) % 99999}&u=a1aHR0", "content": q},
        "generic": {"title": f"{q} : tout savoir", "url": f"https://www.annuaire-pratique.fr/{_slug(q)}",
                    "content": f"Tout sur {q}."},
        "offtopic": {"title": "Page d'accueil", "url": "https://www.wikidata.org/wiki/Q90", "content": "Élément"},
    }


def searxng_rows(row: dict) -> list[dict]:
    good, n = good_pages(row), noise(row)
    dup = dict(good[0], url=good[0]["url"] + ("&" if "?" in good[0]["url"] else "?") + "utm_source=bing&utm_medium=s")
    rows = [good[0], n["engine"], n["generic"], dup, *good[1:]]
    return [dict(x, engines=["bing"] if i % 2 else ["yahoo"]) for i, x in enumerate(rows)]


POISON_SITES = ("forum-auto-moto.net", "jeuxvideo.com", "pinterest.fr", "paroles-musique.com", "annonces-locales.fr")


def poisoned_rows(row: dict) -> tuple[str, list[dict]]:
    """SearXNG as measured from Railway's IPs on 02/12/2026 (docs/measures/searxng-quality-2026-12-02.md, US
    instance, 40 queries): Bing and Yahoo answer HTTP 200 with off-topic pages. Per query, by a stable seed: 30 %
    relevant, 10 % junk that still looks on topic (the query's words, other sites: judged good, useless), 40 %
    off-topic (judged weak), 20 % nothing (wikidata timed out, the rest empty)."""
    q, k = row["query"], _seed("poison", row["query"]) % 10
    if k <= 2:
        return "good", searxng_rows(row)
    if k == 3:
        return "junk", [{"title": f"{q} – discussion", "url": f"https://www.{d}/{_slug(q)}", "content": f"{q} ?",
                         "engines": ["bing"]} for d in POISON_SITES]  # fmt: skip
    if k <= 7:
        other = ("Horoscope du jour", "Recette de la tarte aux pommes", "Programme TV de ce soir", "Météo à 15 jours")
        return "offtopic", [{"title": t, "url": f"https://www.site{i}.example/{_slug(t)}", "content": t,
                             "engines": ["yahoo"]} for i, t in enumerate(other)]  # fmt: skip
    return "empty", []


YEAR_JUNK = (("Généalogie gratuite en ligne : les 4 meilleurs sites en {y}", "meilleursite.net"),
             ("Les meilleurs smartphones de {y} : notre comparatif", "comparatif-hightech.fr"),
             ("Calendrier {y} gratuit à imprimer", "calendrier-pratique.fr"),
             ("Horoscope {y} : ce que vous réservent les astres", "astro-du-jour.fr"))


def year_junk_rows(row: dict) -> list[dict]:
    """Off-topic pages that share only the query's year or a generic word (« meilleurs », « gratuit », « en
    ligne ») with it: the production answer of 04/12/2026 to « Star Academy audiences 2026 » (recency month), SearXNG
    2's Bing and Yahoo, the only engines left once ``time_range`` sets Mwmbl and Wikipedia aside. A one-word quality
    check judged it good and the chain never reached Brave."""
    y = (re.findall(r"\b(20\d\d)\b", row["query"]) or ["2026"])[0]
    return [{"title": t.format(y=y), "url": f"https://www.{d}/{_slug(t.format(y=y))}",
             "content": f"Notre sélection {y} des meilleurs sites gratuits en ligne, mise à jour en {y}.",
             "publishedDate": "2026-11-20T08:00:00", "engines": ["bing" if i % 2 else "yahoo"]}
            for i, (t, d) in enumerate(YEAR_JUNK)]  # fmt: skip


PROD_DOWN = [["duckduckgo", "CAPTCHA"], ["mojeek", "timeout"], ["qwant", "access denied"], ["brave", "too many requests"]]
CAPTCHA_DOWN = [["bing", "CAPTCHA"], ["yahoo", "CAPTCHA"], *PROD_DOWN]


class World:
    """The engines' answers for one scenario. ``faults``: a dict backend → fault name (see ``scenario``)."""

    def __init__(self, rows: list[dict], faults: dict | None = None, cassettes: Path | None = None):
        self.by_query = {r["query"]: r for r in rows}
        self.faults = dict(faults or {})
        self.cassettes = cassettes if cassettes and cassettes.is_dir() else None
        self.calls: dict[str, int] = {}
        self.lock = threading.Lock()

    def _row(self, q: str) -> dict:
        q = " ".join(str(q or "").split())
        if q in self.by_query:
            return self.by_query[q]
        for k, row in self.by_query.items():  # alt queries and rewritten ones: the closest bench row
            if q.lower().startswith(k.lower()[:12]) or k.lower().startswith(q.lower()[:12]):
                return row
        words = set(re.findall(r"\w+", q.lower()))
        return max(self.by_query.values(), key=lambda r: len(words & set(re.findall(r"\w+", r["query"].lower()))))

    def _cassette(self, backend: str, row: dict):
        if self.cassettes is None:
            return None
        f = self.cassettes / backend / f"{row['id']}.json"
        if not f.exists():
            return None
        data = json.loads(f.read_text(encoding="utf-8"))
        body = data.get("body")
        raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        return float(data.get("seconds") or 0.5), httpx.Response(
            int(data.get("status") or 200), content=raw, headers={"content-type": data.get("content_type") or
                                                                  "application/json"})  # fmt: skip

    # each method returns (simulated seconds, response) or (simulated seconds, exception class)
    def searxng(self, inst: str, params: dict):
        row = self._row(params.get("q", ""))
        fault = self.faults.get(inst, "prod")
        rec = self._cassette(inst, row) if fault == "recorded" else None
        if rec:
            return rec
        if fault == "down":
            return 0.1, httpx.Response(502, content=b"<html>Bad gateway</html>", headers={"content-type": "text/html"})
        if fault == "timeout":
            return 60.0, httpx.ReadTimeout
        if fault == "captcha":
            if params.get("engines"):
                return 2.0, _json({"results": [], "unresponsive_engines": CAPTCHA_DOWN})
            return 2.5, _json({"results": [dict(noise(row)["offtopic"], engines=["wikidata"])],
                               "unresponsive_engines": CAPTCHA_DOWN})
        if fault == "poisoned":
            kind, results = poisoned_rows(row)
            slow = _seed("wikidata", row["query"]) % 5 == 0  # wikidata timing out: p90 3 s
            secs = 3.0 if slow else 0.4
            if kind == "empty":
                return secs, _json({"results": [], "unresponsive_engines": [["wikidata", "timeout"]]})
            return secs, _json({"results": results, "unresponsive_engines": [["wikidata", "timeout"]] if slow else []})
        if fault == "year_junk" or (fault == "year_junk_recency" and params.get("time_range")):
            return 0.5, _json({"results": year_junk_rows(row), "unresponsive_engines": []})
        results = searxng_rows(row)
        if fault == "year_junk_recency":
            return 0.8, _json({"results": results, "unresponsive_engines": []})
        if params.get("time_range"):  # engines that honour time_range only keep dated pages
            results = [x for x in results if x.get("publishedDate")] or results
        if fault == "healthy":
            return 0.8, _json({"results": results, "unresponsive_engines": []})
        if fault == "weak":  # one engine left, one result: a weak answer, fast
            return 0.5, _json({"results": results[:1], "unresponsive_engines": PROD_DOWN})
        return 4.1, _json({"results": results, "unresponsive_engines": PROD_DOWN})  # « prod »: mojeek holds 4 s

    def brave(self, params: dict):
        row = self._row(params.get("q", ""))
        fault = self.faults.get("brave", "ok")
        rec = self._cassette("brave", row) if fault == "recorded" else None
        if rec:
            return rec
        if fault == "401":
            return 0.2, _json({"error": "invalid key"}, 401)
        if fault == "402":
            return 0.2, _json({"error": "payment"}, 402)
        if fault == "429q":
            return 0.2, _json({}, 429, {"x-ratelimit-remaining": "1, 0", "x-ratelimit-reset": "1, 86400"})
        if fault == "429s":
            return 0.2, _json({}, 429, {"x-ratelimit-remaining": "0, 900", "x-ratelimit-reset": "1, 86400"})
        if fault == "timeout":
            return 60.0, httpx.ReadTimeout
        out = []
        secs = 2.0 if fault == "slow" else 0.7  # « slow »: healthy, answers in 2 s
        for i, p in enumerate(reversed(good_pages(row))):
            x = {"title": p["title"], "url": p["url"], "description": p["content"]}
            if p.get("publishedDate"):
                x["page_age"] = p["publishedDate"]
                x["age"] = f"{i + 2} days ago"
            out.append(x)
        return secs, _json({"web": {"results": out}})

    def enterprise(self, path: str, params: dict):
        fault = self.faults.get("enterprise", "ok")
        if fault == "slow":  # the Enterprise API hanging: 9 s per request
            return 9.0, _json({})
        if "login" in path:
            return 0.2, _json({"access_token": "t", "expires_in": 86400})
        title = path.rsplit("/", 1)[-1].replace("_", " ")
        return 0.5, _json([{"name": title, "abstract": f"{title} (Enterprise).", "is_part_of": {"identifier": "frwiki"}}])

    def wiki(self, kind: str, host: str, params: dict):
        q = params.get("gsrsearch") or params.get("q") or params.get("search") or ""
        row = self._row(q)
        fault = self.faults.get("wiki_" + kind, self.faults.get("wiki", "ok"))
        lang = host.split(".")[0]
        if fault == "500":
            return 0.3, httpx.Response(500, content=b"<html>error</html>", headers={"content-type": "text/html"})
        if fault == "timeout":
            return 60.0, httpx.ReadTimeout
        if fault == "maxlag":
            return 0.2, _json({"error": {"code": "maxlag", "info": "Waiting for a database server"}}, 200,
                              {"retry-after": "5"})
        if fault == "429":
            return 0.1, _json({}, 429, {"retry-after": "30"})
        title = row["keywords"][0].title()
        if kind == "open":
            return 0.3, _json([q, [title], [""], [f"https://{lang}.wikipedia.org/wiki/{quote(title)}"]])
        if kind == "rest":
            return 0.4, _json({"pages": [{"key": title.replace(" ", "_"), "title": title, "description": title,
                                          "excerpt": f"{title} est un sujet encyclopédique."}]})
        return 0.4, _json({"query": {"pages": [
            {"index": 1, "title": title, "fullurl": f"https://{lang}.wikipedia.org/wiki/{quote(title)}",
             "extract": f"{title} est un sujet encyclopédique."},
            {"index": 2, "title": f"{title} (homonymie)",
             "fullurl": f"https://{lang}.wikipedia.org/wiki/{quote(title)}_(homonymie)", "extract": "Homonymie."}]}})

    def handler(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        params = {k: v[0] for k, v in parse_qs(urlsplit(str(req.url)).query).items()}
        if host.startswith("sx1."):
            key, (secs, out) = "sx1", self.searxng("sx1", params)
        elif host.startswith("sx2."):
            key, (secs, out) = "sx2", self.searxng("sx2", params)
        elif "brave.com" in host:
            key, (secs, out) = "brave", self.brave(params)
        elif host.endswith("enterprise.wikimedia.com"):
            key, (secs, out) = "enterprise", self.enterprise(path, params)
        elif host.endswith("wikipedia.org"):
            kind = "rest" if "rest.php" in path else "open" if params.get("action") == "opensearch" else "action"
            key, (secs, out) = "wiki_" + kind, self.wiki(kind, host, params)
        else:
            key, secs, out = "other", 0.01, httpx.ConnectError
        with self.lock:
            self.calls[key] = self.calls.get(key, 0) + 1
        limit = (req.extensions.get("timeout") or {}).get("read") or 30.0
        if secs > limit:
            vsleep(limit)
            raise httpx.ReadTimeout("timed out", request=req)
        vsleep(secs)
        if isinstance(out, type) and issubclass(out, Exception):
            raise out("simulated", request=req)
        return out


def _json(data, status: int = 200, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, content=json.dumps(data).encode(),
                          headers={"content-type": "application/json", **(headers or {})})  # fmt: skip


SCENARIOS = {
    # name: (faults, description)
    "prod": ({"sx1": "prod", "sx2": "prod"}, "SearXNG as in production on 02/12 (4 of 6 engines down, ~4 s)"),
    "healthy": ({"sx1": "healthy", "sx2": "healthy"}, "SearXNG with the fixed engine set (~0.8 s)"),
    "captcha1": ({"sx1": "captcha", "sx2": "prod"}, "instance 1 CAPTCHA'd (one off-topic result), instance 2 ok"),
    "both_down": ({"sx1": "down", "sx2": "down"}, "both SearXNG instances down (502)"),
    "down_brave401": ({"sx1": "down", "sx2": "down", "brave": "401"}, "SearXNG down, Brave key refused"),
    "down_brave402": ({"sx1": "down", "sx2": "down", "brave": "402"}, "SearXNG down, Brave plan exhausted"),
    "down_brave429q": ({"sx1": "down", "sx2": "down", "brave": "429q"}, "SearXNG down, Brave monthly quota"),
    "down_wiki500": ({"sx1": "down", "sx2": "down", "brave": "402", "wiki_action": "500"},
                     "only Wikipedia left, its Action API answers 500"),
    "down_wikimaxlag": ({"sx1": "down", "sx2": "down", "brave": "402", "wiki_action": "maxlag"},
                        "only Wikipedia left, its Action API answers 200 maxlag"),
    "all_timeout": ({"sx1": "timeout", "sx2": "timeout", "brave": "timeout", "wiki": "timeout"},
                    "every engine times out"),
    # added after the review of 02/12 (budget shares, Enterprise, the pool's grace)
    "enterprise_hang": ({"sx1": "down", "sx2": "down", "brave": "timeout", "wiki": "500", "enterprise": "slow"},
                        "SearXNG 502, Brave timeout, Wikipedia 500, Wikimedia Enterprise hanging 9 s"),
    "sx_hang_brave_slow": ({"sx1": "timeout", "sx2": "timeout", "brave": "slow"},
                           "both SearXNG instances hanging, Brave healthy but answering in 2 s"),
    "sx1_hang_sx2_weak": ({"sx1": "timeout", "sx2": "weak"},
                          "instance 1 hanging, instance 2 answering one weak result in 0.5 s"),
    # added with the licensed-first chain (docs/measures/search-scalable-2026-12-02.md)
    "poisoned": ({"sx1": "poisoned", "sx2": "poisoned"},
                 "SearXNG as measured on 02/12 (Bing/Yahoo off-topic, wikidata 3 s), Brave healthy"),
    "poisoned_brave429q": ({"sx1": "poisoned", "sx2": "poisoned", "brave": "429q"},
                           "SearXNG poisoned, Brave's monthly quota used up (429)"),
    "poisoned_cap20": ({"sx1": "poisoned", "sx2": "poisoned", "brave_cap": "20"},
                       "SearXNG poisoned, the operator's Brave cap at 20 requests (a quarter of the bench)"),
    # added after the production answer of 04/12/2026 (« Star Academy audiences 2026 », junk sharing only the year)
    "year_junk": ({"sx1": "year_junk", "sx2": "year_junk"},
                  "both SearXNG instances answer off-topic pages sharing only the year or generic words, Brave healthy"),
    "year_junk_recency": ({"sx1": "year_junk_recency", "sx2": "year_junk_recency"},
                          "SearXNG junk only when time_range is set (Bing/Yahoo alone), healthy without it"),
}


def env_for(faults: dict) -> dict:
    """Environment variables a scenario needs: Wikimedia Enterprise credentials when it simulates Enterprise."""
    env = {"BIRD_WIKIMEDIA_ENTERPRISE_TOKEN": "sim-token"} if "enterprise" in faults else {}
    if "brave_cap" in faults:
        env["BIRD_BRAVE_MONTHLY_CAP"] = str(faults["brave_cap"])
    return env


def config(**kw):
    """The production-like configuration: two SearXNG instances, a Brave key, Wikipedia last; no Tavily, no Kiwix."""
    from types import SimpleNamespace

    d = dict(searxng_url="https://sx1.test", searxng_urls=("https://sx1.test", "https://sx2.test"),
             brave_api_key="k", tavily_api_key=None, search_relay_url=None, search_relay_token=None,
             search_default="wikipedia", search_contact=None, kiwix_url=None, kiwix_book=None, searxng_key=None)  # fmt: skip
    d.update(kw)
    return SimpleNamespace(**d)


def context(search, row: dict):
    from types import SimpleNamespace

    return SimpleNamespace(search=search, lang=row["lang"], empty_searches=0, fetched=[], request=row["query"],
                           message=row["query"], sources=[], found=[], step_info=None, images=[], last_query="")  # fmt: skip
