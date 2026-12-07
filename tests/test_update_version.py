"""A page loaded before a deployment (production report 03/12/2026: « Dessine un chat » showed « Outil » and no
drawing card on a page opened before the drawing tool was deployed). The server says its front-end version on
/api/health and on every chat response; the page compares it with the version its URLs carry (update.js)."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.web import assets
from birds.web.server import STATIC_DIR, create_app
from tests.test_web import parse_sse, settings

ROOT = Path(__file__).parent


@pytest.fixture
def client():
    with TestClient(create_app(settings())) as c:
        yield c


def test_health_says_the_deployed_version(client):
    body = client.get("/api/health").json()
    assert body["version"] == assets.version()
    assert re.fullmatch(r"[0-9a-f]{12}", body["version"])
    # the same version the page's URLs carry: a page loaded now is not stale
    assert f"/static/v/{body['version']}/app.js" in client.get("/").text


def test_the_chat_stream_carries_the_version(client):
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}], "lang": "fr"},
                    headers={"x-bird-mode": "demo"})  # fmt: skip
    assert r.status_code == 200 and r.headers["x-bird-version"] == assets.version()
    assert parse_sse(r.text)  # the stream itself is unchanged


def test_the_check_costs_the_first_screen_nothing():
    # update.js and its pure parts load only once a newer version was seen; the widgets' fallback with them
    first = assets.static_graph("app.js")
    assert "update.js" not in first and "update-data.js" not in first
    app = (STATIC_DIR / "app.js").read_text()
    assert 'import("./update.js")' in app
    # only this page's own server counts (a Bird local answering the hosted page runs another version)
    assert "origin === location.origin" in app
    # the reload is once per version (sessionStorage guard) and never while an answer streams
    data = (STATIC_DIR / "update-data.js").read_text()
    assert "sessionStorage" in (STATIC_DIR / "update.js").read_text() and "bird.reloadedFor" in data
    assert "s.busy" in data


def test_update_node_unit_tests():
    """tests/js/update.test.mjs: version compare, reload guard, what a reload would lose, unknown cards."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    result = subprocess.run(["node", "--test", str(ROOT / "js" / "update.test.mjs")], capture_output=True, text=True,
                            timeout=60)  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_api_answer_says_the_version_and_is_never_cached(client):
    # a page left open learns of a deployment at its next request, whatever it is
    for path in ("/api/health", "/api/does-not-exist"):
        r = client.get(path)
        assert r.headers["x-bird-version"] == assets.version(), path
        assert r.headers["cache-control"] == "no-store", path


def test_the_page_is_never_cached_and_its_files_are_cached_by_version(client):
    page = client.get("/")
    assert page.headers["cache-control"] == "no-cache"
    ver = assets.version()
    assert client.get(f"/static/v/{ver}/app.js").headers["cache-control"] == assets.IMMUTABLE
    # an older page asking for its own version gets today's file, never stored as if it were that version
    assert client.get("/static/v/000000000000/app.js").headers["cache-control"] == "no-cache"
    # an unversioned URL is revalidated at every use
    assert "max-age=0" in client.get("/static/app.js").headers["cache-control"]


def test_the_page_asks_again_when_it_comes_back():
    src = (assets.STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert 'addEventListener("pageshow"' in src and "e.persisted" in src  # back/forward cache
    assert 'addEventListener("online"' in src and "window.fetch = async" in src
