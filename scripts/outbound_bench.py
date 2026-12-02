"""How many outside calls a turn costs, per service (docs/measures/outbound-2026-12-02.md).

Two parts, both on a fake web (no site is ever contacted: SearXNG, Wikipedia, Openverse, pages, Supabase answered in
memory, one site answering 403 like a Cloudflare challenge), counted by birds/harness/outbound.py:

- ``--fixed``: deterministic scenarios with no model (page opens and messages of a signed-in person against the
  in-memory Supabase, health probes, read_page on a blocked site across turns, a deck's pictures with repeated
  queries, the alternative search query). Same numbers at every run.
- ``--live``: 15 representative turns in 7 conversations through the real app (/api/health, /api/auth/me,
  /api/chat, /api/title as the page sends them), on the hosted model (BIRD_BASE_URL, BIRD_MODEL, BIRD_API_KEY from
  the environment; never printed). The model decides its tools, so two runs can differ by a call or two.

  .venv/bin/python scripts/outbound_bench.py --fixed OUT.json
  BIRD_BASE_URL=… .venv/bin/python scripts/outbound_bench.py --live OUT.json [--only 3]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

SEARX = "https://searx.bench.test"
BLOCKED_HOSTS = ("www.toureiffel.paris", "toureiffel.paris", "www.louvre.fr")  # a Cloudflare challenge (403)
_PNG: dict[str, bytes] = {}


def png() -> bytes:
    if "x" not in _PNG:
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (800, 500), (90, 120, 160)).save(buf, "PNG")
        _PNG["x"] = buf.getvalue()
    return _PNG["x"]


def _words(q: str) -> list[str]:
    return [w for w in re.findall(r"[\wÀ-ÿ'-]{3,}", q.lower())][:6]


def searx_json(q: str) -> dict:
    """Five results for any query: an encyclopedia page, two news pages, an official site (blocked for the Eiffel
    Tower and the Louvre), a blog."""
    slug = quote("_".join(w.capitalize() for w in _words(q)[:3]) or "Sujet")
    words = " ".join(_words(q))
    official = "https://www.toureiffel.paris/fr/horaires" if "eiffel" in q.lower() else \
        "https://www.louvre.fr/visiter" if "louvre" in q.lower() else f"https://www.service-public.fr/{slug}"  # fmt: skip
    res = [
        {"url": f"https://fr.wikipedia.org/wiki/{slug}", "title": f"{words} — Wikipédia",
         "content": f"Article encyclopédique sur {words}, son histoire, ses chiffres et son contexte.", "engines": ["google"]},
        {"url": official, "title": f"{words} — site officiel", "content": f"Informations officielles sur {words} : "
         "horaires, tarifs, accès et actualités.", "engines": ["google", "bing"]},
        {"url": f"https://www.lemonde.fr/economie/article/2026/12/01/{slug}.html", "title": f"{words} : ce qui change",
         "content": f"Le point sur {words} en décembre 2026, avec les chiffres clés et les réactions.", "engines": ["bing"]},
        {"url": f"https://www.francetvinfo.fr/{slug}.html", "title": f"{words}, l'essentiel",
         "content": f"Tout comprendre sur {words} en cinq points et en chiffres.", "engines": ["google"]},
        {"url": f"https://blog.example-voyages.fr/{slug}", "title": f"Notre guide : {words}",
         "content": f"Guide pratique de {words}, conseils et adresses.", "engines": ["duckduckgo"]},
    ]
    for i, site in enumerate(("www.liberation.fr", "www.ouest-france.fr", "www.20minutes.fr", "www.lefigaro.fr",
                              "www.la-croix.com", "www.sudouest.fr", "www.leparisien.fr")):  # a real instance: 10-30
        res.append({"url": f"https://{site}/actualite/{slug}-{i}", "title": f"{words} : notre dossier ({i + 1})",
                    "content": f"Analyse de {words} : contexte, chiffres de 2026 et témoignages.", "engines": ["bing"]})
    res = res[:12]
    return {"results": res, "unresponsive_engines": []}


def page_html(url: str) -> str:
    name = urlsplit(url).path.rsplit("/", 1)[-1].replace("_", " ").replace(".html", "") or "le sujet"
    para = (f"<p>{name} est un sujet documenté depuis longtemps. En 2025, les chiffres publiés indiquaient une "
            f"progression de 12 % par rapport à l'année précédente, selon les sources officielles. Les spécialistes "
            f"rappellent que {name} attire chaque année plusieurs millions de personnes.</p>")  # fmt: skip
    return (f"<!doctype html><html lang=fr><head><title>{name}</title><meta name='date' content='2026-11-30'></head>"
            f"<body><article><h1>{name}</h1>{para * 8}</article></body></html>")  # fmt: skip


def openverse_json(q: str) -> dict:
    rows = []
    for i in range(6):
        rows.append({"id": f"ov{i}", "title": f"{q} {i}", "url": f"https://live.staticflickr.example/{quote(q)}/{i}.png",
                     "thumbnail": f"https://api.openverse.org/v1/images/ov{i}/thumb/",
                     "foreign_landing_url": f"https://www.flickr.example/photos/{quote(q)}/{i}",
                     "creator": "Photographe", "license": "by", "license_version": "2.0", "provider": "flickr",
                     "filetype": "png", "tags": [{"name": w} for w in _words(q)]})  # fmt: skip
    return {"results": rows, "result_count": len(rows)}


class FakeWeb:
    """Every non-model request of the process, answered in memory; the model endpoint goes to the real network."""

    def __init__(self, model_host: str = "", supabase=None):
        self.model_host, self.supabase = model_host, supabase
        self.real = httpx.HTTPTransport.handle_request

    def __call__(self, transport, request: httpx.Request) -> httpx.Response:
        host = (request.headers.get("host") or request.url.host or "").split(":")[0].lower()
        if self.model_host and host == self.model_host:
            return self.real(transport, request)
        return self.answer(request, host)

    def answer(self, request: httpx.Request, host: str) -> httpx.Response:
        url, path = str(request.url), request.url.path
        if self.supabase is not None and host.endswith("supabase.co"):
            return self.supabase.handle(request)
        if host == "model.bench.test":
            if path.endswith("/models"):
                return httpx.Response(200, json={"object": "list", "data": [{"id": "bench"}]})
            return httpx.Response(503, json={"error": "no generation in the fixed bench"})
        if host == urlsplit(SEARX).hostname:
            q = (parse_qs(urlsplit(url).query).get("q") or [""])[0]
            return httpx.Response(200, json=searx_json(q))
        if host in BLOCKED_HOSTS:
            return httpx.Response(403, headers={"content-type": "text/html", "cf-mitigated": "challenge",
                                                "server": "cloudflare"}, text="<html>Just a moment...</html>")  # fmt: skip
        if host == "api.openverse.org":
            if "/thumb/" in path:
                return httpx.Response(200, headers={"content-type": "image/png"}, content=png())
            q = (parse_qs(urlsplit(url).query).get("q") or [""])[0]
            return httpx.Response(200, json=openverse_json(q))
        if host.endswith("staticflickr.example") or path.endswith((".png", ".jpg")):
            return httpx.Response(200, headers={"content-type": "image/png"}, content=png())
        if host.endswith(("wikipedia.org", "wikidata.org", "wikimedia.org")):
            return httpx.Response(404, json={"title": "Not found"})
        if path.endswith("favicon.ico"):
            return httpx.Response(404)
        if host.endswith(("lemonde.fr", "francetvinfo.fr", "example-voyages.fr", "service-public.fr", "liberation.fr",
                          "ouest-france.fr", "20minutes.fr", "lefigaro.fr", "la-croix.com", "sudouest.fr",
                          "leparisien.fr")):  # fmt: skip
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=page_html(url))
        return httpx.Response(404, text="not found")


def install_fake_web(model_host: str = "", supabase=None) -> FakeWeb:
    from birds.harness import guard, outbound

    outbound.install()
    outbound.register(f"https://{model_host}" if model_host else None, "model")
    from birds.harness import agent as agent_mod

    if not hasattr(agent_mod, "outbound"):  # a tree from before the tool counters (the « before » arm)
        call = agent_mod.Agent._call

        def counted(self, name, *a, **k):
            step, text = call(self, name, *a, **k)
            outbound.count_tool(name, bool(getattr(step, "error", None)))
            return step, text

        agent_mod.Agent._call = counted
    fake = FakeWeb(model_host, supabase)
    httpx.HTTPTransport.handle_request = lambda self, request: fake(self, request)  # type: ignore[method-assign]
    real_resolve = guard.resolve

    def resolve(host: str):
        if model_host and host == model_host:
            return real_resolve(host)
        return ["93.184.216.34"]  # a public address: the egress policy runs as in production

    guard.resolve = resolve
    return fake


def delta(before: dict, after: dict) -> dict:
    out = {}
    for name, row in after["services"].items():
        n = row["calls"] - before["services"].get(name, {}).get("calls", 0)
        if n:
            out[name] = n
    return out


def tool_delta(before: dict, after: dict) -> dict:
    out = {}
    for name, row in after["tools"].items():
        n = row["calls"] - before["tools"].get(name, {}).get("calls", 0)
        e = row["errors"] - before["tools"].get(name, {}).get("errors", 0)
        if n:
            out[name] = {"calls": n, "errors": e}
    return out


# ---------------------------------------------------------------------------------------------- fixed scenarios


def _server(fake_sb, *, base_url: str | None = None):
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings
    from tests.fake_supabase import PUBLISHABLE, SECRET, URL

    s = Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"bench-outbound-key-" * 3,
                 supabase_url=URL, supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE,
                 user_daily_messages=100, user_daily_agent=10, base_url=base_url, model="bench")  # fmt: skip
    app = create_app(s, server_backend=_ScriptedModel())
    app.state.accounts.auth._client = fake_sb.client()
    for window in app.state.accounts.windows.values():
        window.n = 1000
    app.state.quota_shared = None
    return app, TestClient(app, base_url="https://testserver")


class _ScriptedModel:
    kind, model, tools = "completions", "scripted", []
    images = False

    def run(self, request, ctx) -> None:
        from birds.web.backends import usage_event

        ctx.emit({"type": "answer", "content": "Réponse.", "sources": [], "files": [], "draft_email": None})
        ctx.emit(usage_event(model=self.model, thinking=False, prompt_tokens=20, completion_tokens=6))


def _sign_in(client, fake_sb) -> None:
    fake_sb.fixed_code = "123456"
    h = {"origin": "https://testserver"}
    client.post("/api/auth/start", json={"email": "bench@example.org"}, headers=h)
    r = client.post("/api/auth/verify", json={"email": "bench@example.org", "code": "123456"}, headers=h)
    assert r.status_code == 200, r.text


def fixed_supabase(clock) -> dict:
    """A signed-in person: 3 page opens (health + me) and 6 messages over 10 minutes, on one instance."""
    from birds.harness import outbound
    from birds.web import accounts as accounts_mod
    from tests.fake_supabase import FakeSupabase

    fake_sb = FakeSupabase(fixed_code="123456")
    app, client = _server(fake_sb)
    app.state.accounts._monotonic = clock.mono
    _sign_in(client, fake_sb)
    before = outbound.snapshot()
    h = {"origin": "https://testserver", "x-bird-mode": "server"}
    calls_after_signin = len(fake_sb.calls)
    timeline = []
    for minute in range(10):
        clock.advance(60)
        if minute in (0, 4, 8):  # a page open: the page asks both at once
            client.get("/api/health")
            client.get("/api/auth/me")
            timeline.append("open")
        if minute in (1, 2, 3, 5, 6, 9):
            r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}]}, headers=h)
            assert r.status_code == 200, r.text[:200]
            timeline.append("msg")
    after = outbound.snapshot()
    paths: dict[str, int] = {}
    for _method, path, _ in fake_sb.calls[calls_after_signin:]:
        key = path.split("?")[0]
        key = key.rsplit("/", 1)[-1] if "/rpc/" in key else key
        paths[key] = paths.get(key, 0) + 1
    del accounts_mod
    return {"supabase_calls": delta(before, after).get("supabase", 0), "by_call": paths,
            "page_opens": timeline.count("open"), "messages": timeline.count("msg")}  # fmt: skip


def fixed_health(clock) -> dict:
    """/api/health every 10 s for 5 minutes (a tab open, the waiting sheet's poll): /v1/models probes. Time passes by
    moving the cache's own timestamp back 10 s per poll (no clock patched under httpx)."""
    from birds.harness import CompletionsClient, outbound
    from birds.web import endpoint as ep

    outbound.register("https://model.bench.test/v1", "model")
    llm = CompletionsClient("https://model.bench.test/v1", "bench", "x", timeout=5)
    ep._STATE.update(at=-1e9, value=None, running=False, since=None)
    before = outbound.snapshot()
    for _ in range(30):
        ep.model_state(llm)
        for _ in range(200):
            if not ep._STATE["running"]:
                break
            time.sleep(0.01)
        ep._STATE["at"] -= 10.0
    after = outbound.snapshot()
    del clock
    return {"health_calls": 30, "model_probes": delta(before, after).get("model", 0)}


def _ctx():
    from birds.harness.config import Config, Context

    cfg = Config(workspace=Path("/tmp"), audit_file=None)
    cfg.pin_dns = False
    return Context(config=cfg, http=httpx.Client(follow_redirects=False), search=None, lang="fr",
                   request="horaires de la tour Eiffel", message="horaires de la tour Eiffel", found=[], sources=[],
                   images=[])  # fmt: skip


def fixed_blocked_pages() -> dict:
    """Three turns that each try to read the official site (403, Cloudflare), then a news page."""
    from birds.harness import guard, outbound
    from birds.harness.tools import web

    before = outbound.snapshot()
    errors = 0
    for _ in range(3):
        ctx = _ctx()
        for url in ("https://www.toureiffel.paris/fr/horaires", "https://www.toureiffel.paris/fr/tarifs",
                    "https://www.lemonde.fr/economie/article/2026/12/01/Tour_Eiffel.html"):  # fmt: skip
            try:
                web.read_page({"url": url}, ctx)
            except guard.ToolError:
                errors += 1
    after = outbound.snapshot()
    return {"read_page_calls": 9, "read_page_errors": errors, "requests": delta(before, after)}


def fixed_deck_images() -> dict:
    """A deck whose cover and two slides ask the same picture (« Eiffel Tower Paris »), plus one other: four
    find_image calls in parallel, as the progressive deck runs them."""
    from concurrent.futures import ThreadPoolExecutor

    from birds.canvas import images
    from birds.harness import office_media as om
    from birds.harness import outbound

    images.CACHE.clear() if hasattr(images.CACHE, "clear") else None
    cfg = _ctx().config
    fetch = om.Fetcher(httpx.Client(follow_redirects=False), cfg)
    used: list[str] = []
    before = outbound.snapshot()
    queries = ["Eiffel Tower Paris", "Eiffel Tower Paris", "Eiffel Tower Paris", "Champ de Mars"]

    def one(i_q):
        i, q = i_q
        m = images.search_openverse(q, fetch, exclude=list(used), mid=f"w{i}")
        if m is not None:
            used.append(m.source)
        return m is not None

    with ThreadPoolExecutor(max_workers=4) as pool:
        found = list(pool.map(one, enumerate(queries)))
    after = outbound.snapshot()
    return {"find_image": len(queries), "found": sum(found), "requests": delta(before, after)}


def fixed_alt_query() -> dict:
    """web_search with an alternative query, on a SearXNG that answers 5 good results to the first one."""
    from birds.harness import outbound
    from birds.harness.tools import search as S

    S.reset_state()
    backend = S.make_search(type("C", (), {"searxng_url": SEARX, "search_default": "wikipedia"})(), S.shared_client())
    before = outbound.snapshot()
    for q, alt in (("prix électricité France 2026", "tarif réglementé électricité 2026"),
                   ("tour Eiffel hauteur", "Eiffel Tower height"),
                   ("métro parisien histoire", "histoire du métro de Paris")):  # fmt: skip
        S.search_many(backend, [q, alt], 5, "fr")
    after = outbound.snapshot()
    return {"searches": 3, "requests": delta(before, after)}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def mono(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


def run_fixed() -> dict:
    from birds.harness.tools import web

    install_fake_web(supabase=None)
    if hasattr(web, "BLOCKED"):
        web.BLOCKED.clear()
    out = {}
    from tests.fake_supabase import FakeSupabase

    holder = {"sb": None}

    class Router(FakeWeb):
        def answer(self, request, host):
            if host.endswith("supabase.co") and holder["sb"] is not None:
                return holder["sb"].handle(request)
            return super().answer(request, host)

    router = Router()
    httpx.HTTPTransport.handle_request = lambda self, request: router(self, request)  # type: ignore[method-assign]
    del FakeSupabase
    out["supabase"] = fixed_supabase(Clock())
    out["health"] = fixed_health(Clock())
    out["blocked_pages"] = fixed_blocked_pages()
    out["deck_images"] = fixed_deck_images()
    out["alt_query"] = fixed_alt_query()
    return out


# ---------------------------------------------------------------------------------------------- live turns

CONVERSATIONS = [
    ["Qui était Gustave Eiffel ?", "Et quelle est la hauteur de la tour Eiffel aujourd'hui ?"],
    ["Quelles sont les dernières actualités sur le prix de l'électricité en France ?", "Et pour le gaz ?"],
    ["Quels sont les horaires d'ouverture de la tour Eiffel ? Lis le site officiel.", "Et les tarifs ?"],
    ["Fais une présentation de 5 diapositives sur la tour Eiffel"],
    ["Rédige un document d'une page sur l'histoire du métro parisien"],
    ["Écris un mail à mon propriétaire pour signaler une fuite sous l'évier", "Rends-le plus formel"],
    ["Combien font 15 % de 2 340 € ?", "Convertis 100 dollars en euros", "Merci !"],
    ["Compare la tour Eiffel et l'Empire State Building", "Cherche des infos sur le musée du Louvre et lis le site "
     "officiel"],
]


def _stream(client, body: dict, headers: dict) -> dict:
    answer: dict = {}
    meta: dict = {}
    with client.stream("POST", "/api/chat", json=body, headers=headers, timeout=400) as r:
        if r.status_code != 200:
            return {"error": r.status_code}
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            ev = json.loads(line[6:])
            kind = ev.get("type")
            if kind == "answer":
                answer = ev
            elif kind == "canvas" and isinstance(ev.get("doc"), dict) and ev["doc"].get("kind") in ("deck", "doc"):
                meta["_doc_title"] = str(ev["doc"].get("title") or "")  # the page keeps it (conv.canvas.list)
            elif kind == "suggestions":
                meta.setdefault("_suggestions", []).append(ev.get("source"))
    return {**answer, **meta}


def run_live(only: int | None, arm: str) -> dict:
    from fastapi.testclient import TestClient

    from birds.harness import outbound
    from birds.web.server import create_app
    from birds.web.settings import Settings
    from tests.fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase

    base = os.environ["BIRD_BASE_URL"]
    model_host = urlsplit(base).hostname or ""
    fake_sb = FakeSupabase(fixed_code="123456")
    install_fake_web(model_host, fake_sb)
    env = {k: v for k, v in os.environ.items()}
    env.update(BIRD_SEARXNG_URL=SEARX, BIRD_PIN_DNS="0", BIRD_SUPABASE_URL=URL, BIRD_SUPABASE_SECRET_KEY=SECRET,
               BIRD_SUPABASE_PUBLISHABLE_KEY=PUBLISHABLE, BIRD_SIGNING_SECRET="bench-outbound-signing-secret-0123456789",
               BIRD_RATE_LIMIT="0", BIRD_BRAVE_API_KEY="bench-brave-key", BIRD_MODEL=os.environ.get("BIRD_MODEL", "adubrou/Bird-S-4B"),
               BIRD_API_KEY=os.environ.get("BIRD_API_KEY", "proxy-injected"), BIRD_MAX_SECONDS="240")  # fmt: skip
    s = Settings.from_env(env)
    app = create_app(s)
    app.state.quota_shared = None
    for window in app.state.accounts.windows.values():
        window.n = 1000
    client = TestClient(app, base_url="https://testserver")
    _sign_in(client, fake_sb)
    h = {"origin": "https://testserver", "x-bird-mode": "server"}
    rows = []
    convs = CONVERSATIONS if only is None else CONVERSATIONS[:only]
    for ci, conv in enumerate(convs):
        before = outbound.snapshot()
        client.get("/api/health")
        client.get("/api/auth/me")
        after = outbound.snapshot()
        rows.append({"conv": ci, "kind": "open", "calls": delta(before, after)})
        messages: list[dict] = []
        for ti, text in enumerate(conv):
            messages.append({"role": "user", "content": text})
            before = outbound.snapshot()
            t0 = time.monotonic()
            ans = _stream(client, {"messages": messages, "lang": "fr", "reflexion": "auto", "agent": "auto"}, h)
            content = str(ans.get("content") or "")
            if ti == 0 and content:  # the page's title call after the first answer (static/app.js proposeTitle)
                subject = str((ans.get("draft_email") or {}).get("subject") or "")
                if arm == "after" and not subject:
                    subject = str(((ans.get("canvas") or {}).get("doc") or {}).get("title") or ans.get("_doc_title") or "")
                client.post("/api/title", json={"question": text, "answer": content[:1500], "lang": "fr",
                                                "subject": subject[:300]}, headers=h)  # fmt: skip
            seconds = time.monotonic() - t0
            after = outbound.snapshot()
            messages.append({"role": "assistant", "content": content[:4000] or "…"})
            rows.append({"conv": ci, "turn": ti, "text": text, "kind": "turn", "seconds": round(seconds, 1),
                         "calls": delta(before, after), "tools": tool_delta(before, after),
                         "suggestions": ans.get("_suggestions") or [], "answered": bool(content)})  # fmt: skip
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    return {"rows": rows, "supabase_by_call": _sb_paths(fake_sb)}


def _sb_paths(fake_sb) -> dict:
    paths: dict[str, int] = {}
    for _, path, _ in fake_sb.calls:
        key = path.split("?")[0]
        key = key.rsplit("/", 1)[-1] if "/rpc/" in key else key
        paths[key] = paths.get(key, 0) + 1
    return paths


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixed", help="write the deterministic scenarios to this JSON file")
    ap.add_argument("--live", help="write the live turns to this JSON file")
    ap.add_argument("--only", type=int, default=None, help="the first N conversations only")
    ap.add_argument("--arm", choices=("before", "after"), default="after", help="the page's title rule (app.js)")
    args = ap.parse_args()
    if args.fixed:
        got = run_fixed()
        Path(args.fixed).write_text(json.dumps(got, ensure_ascii=False, indent=1))
        print(json.dumps(got, ensure_ascii=False, indent=1))
    if args.live:
        got = run_live(args.only, args.arm)
        Path(args.live).write_text(json.dumps(got, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
