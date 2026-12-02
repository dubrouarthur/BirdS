"""The official opening (docs/LAUNCH.md): BIRD_LAUNCH_AT, /api/health « launch », the page's card and its strings."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.web.server import STATIC_DIR, create_app
from birds.web.settings import DEFAULT_LAUNCH, Settings

ROOT = Path(__file__).parent
OPENING = datetime.fromisoformat("2026-12-15T19:00:00+01:00").timestamp()


class Model:
    kind, model, tools = "completions", "fake-4b", []

    def run(self, request, ctx) -> None:  # pragma: no cover - never called here
        ctx.emit({"type": "answer", "content": "ok"})


def health(settings: Settings, server=True) -> dict:
    app = create_app(settings, server_backend=Model() if server else None)
    with TestClient(app) as c:
        return c.get("/api/health").json()


def test_the_launch_card_is_off_unless_asked():
    # owner decision 02/12/2026: no opening card by default; BIRD_LAUNCH_AT turns it on explicitly
    assert DEFAULT_LAUNCH == "2026-12-15T19:00:00+01:00"
    assert Settings.from_env({}).launch_at is None
    assert Settings.from_env({"BIRD_LAUNCH_AT": DEFAULT_LAUNCH}).launch_at == OPENING
    assert Settings.from_env({"BIRD_LAUNCH_AT": "2027-01-05T09:30:00+01:00"}).launch_at == datetime.fromisoformat(
        "2027-01-05T09:30:00+01:00"
    ).timestamp()


@pytest.mark.parametrize("value", ["off", "OFF", "0", "none", "pas une date", "2026-12-15T19:00:00"])
def test_off_garbage_or_a_naive_instant_announce_nothing(value):
    # a naive instant would be read in the server's zone (UTC on Vercel): an hour off, so it is refused
    assert Settings.from_env({"BIRD_LAUNCH_AT": value}).launch_at is None


def test_health_announces_the_opening_while_it_is_ahead():
    at = time.time() + 3600
    got = health(Settings(demo_delay=0.0, rate_limit=0, launch_at=at))
    assert got["launch"] == {"at": int(at), "until": int(at), "tz": "Europe/Paris"}


def test_withdrawn_from_the_14th_by_default_and_never_after_the_opening():
    s = Settings.from_env({})
    assert s.launch_hide_at == datetime.fromisoformat("2026-12-14T00:00:00+01:00").timestamp()
    at = time.time() + 7200
    got = health(Settings(demo_delay=0.0, rate_limit=0, launch_at=at, launch_hide_at=time.time() + 3600))
    assert abs(got["launch"]["until"] - (got["launch"]["at"] - 3600)) <= 1
    gone = health(Settings(demo_delay=0.0, rate_limit=0, launch_at=at, launch_hide_at=time.time() - 1))
    assert gone["launch"] is None
    later = health(Settings(demo_delay=0.0, rate_limit=0, launch_at=at, launch_hide_at=at + 86400))
    assert later["launch"]["until"] == int(at)


def test_nothing_once_open_without_a_hosted_model_or_by_default():
    assert health(Settings(demo_delay=0.0, rate_limit=0, launch_at=time.time() - 1))["launch"] is None
    assert health(Settings(demo_delay=0.0, rate_limit=0, launch_at=time.time() + 3600), server=False)["launch"] is None
    assert health(Settings(demo_delay=0.0, rate_limit=0))["launch"] is None  # a Settings built in code has none


def test_the_page_wires_the_card_only_in_the_chat():
    index = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="/static/launch.css" />' in index
    app = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert 'from "./launch.js"' in app and "renderLaunch();" in app
    # the corporate site (served under /a-propos/) never announces it: the owner's rule
    site = ROOT.parent / "site"
    for page in site.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert "data-launch" not in text and "15 décembre à 19" not in text, page


def test_launch_node_unit_tests():
    """tests/js/launch.test.mjs: shown only when down before the instant, countdown, Paris hour, .ics, parity."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    result = subprocess.run(
        ["node", "--test", str(ROOT / "js" / "launch.test.mjs")],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "CI": "1"},
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-1000:]


def test_the_about_site_versions_its_stylesheet_and_scripts():
    """New HTML never meets a cached old site.css (02/12/2026): assets carry ?v=<content hash>, cached for a year."""
    app = create_app(Settings(demo_delay=0.0, rate_limit=0))
    with TestClient(app) as c:
        html = c.get("/a-propos/").text
        import re

        links = re.findall(r'(?:href|src)="(/a-propos/assets/site\.(?:css|js)\?v=[0-9a-f]{10})"', html)
        assert len(links) >= 2, links
        r = c.get(links[0])
        assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
        assert "immutable" not in c.get("/a-propos/assets/site.css").headers["cache-control"]
