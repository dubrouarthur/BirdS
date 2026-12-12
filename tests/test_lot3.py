"""UX lot 3 (docs/UX.md, 28/11/2026): versioned assets and caching (SYS-03, SYS-04), honest demo widgets (TURN-09,
TURN-15)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from birds.web import assets
from birds.web.server import STATIC_DIR, create_app
from tests.test_web import parse_sse, settings


@pytest.fixture
def client():
    with TestClient(create_app(settings())) as c:
        yield c


def test_index_points_at_versioned_files_and_preloads_the_first_screen(client):
    r = client.get("/")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    html = r.text
    ver = assets.version()
    assert re.fullmatch(r"[0-9a-f]{12}", ver)
    assert f'src="/static/v/{ver}/app.js"' in html and f'href="/static/v/{ver}/first-screen.css"' in html
    assert not re.search(r'(?:href|src)="/static/(?!v/)', html)  # no unversioned asset left
    preloads = re.findall(r'rel="modulepreload" href="/static/v/[0-9a-f]{12}/([\w.-]+)"', html)
    assert "core.js" in preloads and "quick-actions.js" in preloads
    # the conversation's modules (turns, pages, Markdown, agents…) follow the first screen: named for app.js, never
    # preloaded with it (docs/measures/chat-mobile-perf-a11y-2026-12-02.md)
    later = re.search(r'<meta name="bird-engine" content="([^"]+)"', html).group(1).split()
    for name in ("turns.js", "views.js", "markdown.js", "footprint.js", "agents.js", "research.js", "delight.js"):
        assert name in later and name not in preloads, name
    assert not set(later) & set(preloads)
    # the canvas, the widgets, the charts and the editor wait for their first use (lazy.js)
    for lazy in ("canvas.js", "widgets.js", "chart.js", "editor.js", "datakit.js", "finance.js", "ics.js"):
        assert lazy not in preloads, lazy
    assert "canvas.css" not in html and "finance.css" not in html


def test_versioned_files_are_immutable_and_compressed(client):
    ver = assets.version()
    r = client.get(f"/static/v/{ver}/app.js", headers={"accept-encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers.get("content-encoding") == "gzip"
    assert r.text == (STATIC_DIR / "app.js").read_text()
    assert "content-security-policy" in r.headers  # the app's headers stay on every file
    # an older page asks for its version: today's file, never stored for a year under the old name
    old = client.get("/static/v/000000000000/app.js")
    assert old.status_code == 200 and old.headers["cache-control"] == "no-cache"
    # the unversioned path still works (manifest icons), revalidated
    plain = client.get("/static/app.js")
    assert plain.status_code == 200 and "must-revalidate" in plain.headers["cache-control"]


def test_the_chat_stream_is_never_compressed(client):
    # a gzipped SSE stream is buffered until the end: the answer would arrive all at once
    with client.stream("POST", "/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}], "lang": "fr"},
                       headers={"x-bird-mode": "demo", "accept-encoding": "gzip"}) as r:  # fmt: skip
        assert r.status_code == 200 and "content-encoding" not in r.headers
    big = client.get("/api/health", headers={"accept-encoding": "gzip"})
    assert "content-encoding" not in big.headers


def test_versioned_route_stays_inside_static(client):
    ver = assets.version()
    for bad in ("../server.py", "..%2Fserver.py", "%2e%2e/server.py", "nope.js"):
        assert client.get(f"/static/v/{ver}/{bad}").status_code == 404, bad


def test_version_follows_the_files(tmp_path):
    (tmp_path / "index.html").write_text('<head><script type="module" src="/static/app.js"></script></head>')
    (tmp_path / "app.js").write_text('import { a } from "./core.js";\nconst x = () => import("./lazy.js");\n')
    (tmp_path / "core.js").write_text("export const a = 1;\n")
    (tmp_path / "lazy.js").write_text("export const b = 2;\n")
    v1 = assets.version(tmp_path)
    html = assets.index_html(tmp_path)
    assert f'<link rel="modulepreload" href="/static/v/{v1}/core.js" />' in html
    assert "lazy.js" not in html  # import() is not preloaded
    (tmp_path / "core.js").write_text("export const a = 2;\n")
    assert assets.version(tmp_path) != v1


def test_no_unversioned_absolute_static_path_in_first_screen_code():
    # a "/static/x" in a module would skip the version and be revalidated at each visit (SYS-04)
    for name in assets.static_graph("app.js"):
        text = (STATIC_DIR / name).read_text()
        assert not re.search(r'["\'`]/static/(?!demo/)[\w./-]+\.(?:js|css|svg)', text), name


def chat(client, text: str) -> list[dict]:
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": text}], "lang": "fr"},
                    headers={"x-bird-mode": "demo"})  # fmt: skip
    assert r.status_code == 200
    return parse_sse(r.text)


def test_demo_company_never_answers_with_another_company(client):
    events = chat(client, "Donne-moi la fiche de l'entreprise Doctolib")
    answer = next(e for e in events if e["type"] == "answer")
    assert answer["widgets"] == [] and "AIRBUS" in answer["content"]
    chips = next(e for e in events if e["type"] == "suggestions")["items"]
    assert chips == [{"label": "Fiche Airbus", "prompt": "Donne-moi la fiche de l'entreprise Airbus"}]
    # the chip's request gives the card it names
    card = next(e for e in chat(client, chips[0]["prompt"]) if e["type"] == "answer")["widgets"][0]
    assert card["type"] == "company" and "AIRBUS" in card["name"]


def test_demo_places_say_what_is_recorded(client):
    events = chat(client, "Trouve des restaurants près de la tour Eiffel")
    answer = next(e for e in events if e["type"] == "answer")
    assert "gare de Lyon" in answer["content"] and "seuls quelques lieux" not in answer["content"]
    chips = next(e for e in events if e["type"] == "suggestions")["items"]
    card = next(e for e in chat(client, chips[0]["prompt"]) if e["type"] == "answer")["widgets"][0]
    assert card["type"] == "places" and "Gare de Lyon" in card["center"]["name"]


def test_demo_answers_say_demo_once(client):
    # the pill and the welcome note say it; not every scripted answer (TURN-15)
    for text in ("Écris une fonction Python qui vérifie un IBAN", "Crée une page web qui vérifie un IBAN"):
        answer = next(e for e in chat(client, text) if e["type"] == "answer")
        assert "Contenu scripté" not in answer["content"], text
        assert (answer.get("reflexion") or {}).get("source") in (None, "demo")


def test_demo_weather_shows_its_recorded_date(client):
    events = chat(client, "Quel temps fera-t-il demain à Lyon ?")
    card = next(e for e in events if e["type"] == "answer")["widgets"][0]
    assert card["type"] == "weather" and card["day_kind"] == "date" and card["day"].startswith("2026-11-2")


def test_first_screen_style_sheets_travel_as_one(client):
    html = client.get("/").text
    ver = assets.version()
    # the paint waits for the first screen's own rules only (first-screen.css, a copy of their rules: checked in
    # tests/js/first_screen_css.test.mjs); app.js adds the whole sheets right after it once the page is drawn
    links = re.findall(r"<link rel=\"stylesheet\"[^>]*>", html)
    assert len(links) == 1 and f'href="/static/v/{ver}/first-screen.css"' in links[0]
    assert f'data-all="/static/v/{ver}/all.css"' in links[0]
    names = assets.sheets()
    assert names[0] == "app.css" and "conversation.css" in names
    assert f'data-bundle="{" ".join(names)}"' in links[0]
    first = client.get(f"/static/v/{ver}/first-screen.css")
    assert first.status_code == 200 and first.headers["content-type"].startswith("text/css")
    css = client.get(f"/static/v/{ver}/all.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    assert css.headers["cache-control"] == "public, max-age=31536000, immutable"
    # in the cascade's order, each sheet whole
    at = [css.text.index((STATIC_DIR / n).read_text()[:200]) for n in names]
    assert at == sorted(at)
    # the first screen blocks on a fraction of it
    assert len(first.content) < len(css.content) / 4


def test_the_conversation_modules_load_after_the_first_screen():
    # measured 02/12/2026 (Pixel 7, 4G, CPU x4): the empty chat drew its composer at 4.0 s with 63 modules; the
    # turns, pages, Markdown, footprint, agents, research and next steps now come with import() (app.js engine())
    app = (STATIC_DIR / "app.js").read_text()
    eager = assets.static_graph("app.js")
    # Bird local's folder browser is not needed by either the hosted chat or its settings.
    for entry in ("app.js", "views.js"):
        assert {"folders.js", "folders-data.js"}.isdisjoint(assets.static_graph(entry))
    for name in assets.ENGINE:
        assert f'import("./{name}")' in app, name
        assert name not in eager, name
    assert len(eager) <= 45, eager
