"""Public preview imports use a separate, pinned HTTP client. No live network."""
import base64
import io
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from birds.canvas.codekit.sources import APIS
from birds.harness import guard
from birds.web import preview_resources as pr
from birds.web.studio import identity

POST = "/api/canvas/resource"
GEO = APIS["geo-api-gouv"]["call"]
WEATHER = APIS["open-meteo"]["call"]
PHOTO = "https://images.unsplash.com/photo-1502602898657-3e91760cbb34?w=800&auto=format&fit=crop&q=80"
PIN = "93.184.216.34"


def png():
    out = io.BytesIO()
    Image.new("RGB", (850, 150), "navy").save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def api(monkeypatch):
    state = SimpleNamespace(user="test-member", addresses=[PIN], dns=[], calls=[], pin_dns=True, headers={},
                            status=200, mime="application/json", raw=b'[{"nom":"Lyon"}]')
    monkeypatch.setattr(guard, "resolve", lambda host: state.dns.append(host) or state.addresses)
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "1")
    monkeypatch.setattr(identity, "current", lambda _: identity.Identity(state.user))

    def guard_request(request):
        if request.headers.get("origin") == "https://other.invalid":
            raise HTTPException(403)

    def check_access(request):
        if request.headers.get("x-bird-access") != "test-code":
            raise HTTPException(401)

    def handler(req):
        state.calls.append(req)
        if state.status == "timeout":
            raise httpx.ReadTimeout("do not echo the upstream message")
        return httpx.Response(state.status, headers={"Content-Type": state.mime, **state.headers}, content=state.raw)

    app, router = FastAPI(), APIRouter()
    pr.install(router, state, guard_request, check_access, lambda _: httpx.Client(transport=httpx.MockTransport(handler)))
    app.include_router(router)
    with TestClient(app, headers={"x-bird-access": "test-code"}) as client:
        state.post = lambda url=GEO, kind="json", **kwargs: client.post(POST, json={"kind": kind, "url": url}, **kwargs)
        yield state


@pytest.mark.parametrize("url", [
    GEO, WEATHER, "https://geo.api.gouv.fr/communes/75056?fields=nom,population",
    "https://api.open-meteo.com/v1/forecast?latitude=-20&longitude=57.6&current_weather=true",
    "https://www.data.gouv.fr/api/1/datasets/?q=eau&page_size=5",
    "https://data.gouv.fr/api/1/organizations/ministere-de-la-culture/",
])
def test_public_json_is_a_snapshot_well_separated_from_the_session(api, url):
    api.raw = b'{"value":"</script><img src=x>"}'
    r = api.post(url, headers={"Cookie": "bird=session", "Authorization": "Bearer example",
                               "X-API-Key": "example", "Referer": "https://private.invalid/"})
    assert r.status_code == 200 and r.json()["kind"] == "json"
    assert json.loads(r.json()["text"]) == json.loads(api.raw) and "<" not in r.json()["text"]
    assert "no-store" in r.headers["cache-control"] and r.headers["x-content-type-options"] == "nosniff"
    req, = api.calls
    host = httpx.URL(url).host
    assert api.dns == [host] and req.method == "GET" and req.url.host == PIN and req.headers["host"] == host
    assert req.extensions["sni_hostname"] == host
    assert not set(req.headers) & {"authorization", "cookie", "x-bird-access", "referer", "x-api-key"}


@pytest.mark.parametrize("url", [
    PHOTO, "https://images.pexels.com/photos/45678/pexels-photo-45678.jpeg?auto=compress&cs=tinysrgb&w=800",
    "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Paris.jpg/640px-Paris.jpg",
])
def test_image_is_reencoded_and_small(api, url):
    api.mime, api.raw = "image/png", png() + b"<script>not a picture</script>"
    r = api.post(url, "image")
    assert r.status_code == 200 and r.json()["kind"] == "image"
    prefix, data = r.json()["src"].split(",")
    raw = base64.b64decode(data, validate=True)
    assert prefix == "data:image/webp;base64" and b"<script>" not in raw
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        assert im.format == "WEBP" and max(im.size) <= 640


@pytest.mark.parametrize("url,kind", [
    (GEO, "image"), (PHOTO, "json"), ("http://geo.api.gouv.fr/regions", "json"),
    ("https://geo.api.gouv.fr.other.test/regions", "json"), ("https://sub.geo.api.gouv.fr/regions", "json"),
    ("https://guest@geo.api.gouv.fr/regions", "json"), ("https://geo.api.gouv.fr:8443/regions", "json"),
    ("https://geo.api.gouv.fr/communes?nom=A&nom=B", "json"), ("https://geo.api.gouv.fr/regions#frag", "json"),
    ("https://geo.api.gouv.fr/regions?token=short", "json"), ("https://geo.api.gouv.fr/communes?nom=a%40b.fr", "json"),
    ("https://geo.api.gouv.fr/communes?nom=A%2526auth%253Dpass", "json"),
    ("https://geo.api.gouv.fr/communes?nom=Alice%0A", "json"), ("https://data.gouv.fr/api/1/me/", "json"),
    ("https://data.gouv.fr/api/1/datasets/abc/../../me", "json"), ("https://www.data.gouv.fr/api/1/reuses", "json"),
    ("https://data.gouv.fr/api/1/datasets/?q=abc&callback=evil", "json"),
    ("https://api.open-meteo.com/v1/forecast?latitude=93&longitude=10", "json"),
    (PHOTO + "&ixid=tracking", "image"), ("https://images.pexels.com/photos/1234/file.svg", "image"),
    ("https://upload.wikimedia.org/wikipedia/commons/a/ab/evil%2fother.jpg", "image"),
    ("https://images.unsplash.com/photo-1502602898657-3e91760cbb34?sig=private", "image"),
])
def test_blocked_before_dns(api, url, kind):
    r = api.post(url, kind)
    assert r.status_code == 403 and url not in r.text and not api.calls and not api.dns


def test_private_addresses_and_redirects_never_receive_requests(api):
    api.addresses = [PIN, "127.0.0.1"]
    assert api.post().status_code == 403 and not api.calls
    api.addresses, api.status, api.headers = [PIN], 302, {"location": WEATHER, "set-cookie": "unsafe=1"}
    assert api.post().status_code == 403 and len(api.calls) == 1
    assert api.dns == ["geo.api.gouv.fr", "geo.api.gouv.fr"]
    api.status, api.headers = 200, {}
    assert api.post().status_code == 200 and "cookie" not in api.calls[-1].headers


def test_caller_access_switch_and_dns_policy(api, monkeypatch):
    assert api.post(headers={"x-bird-access": "wrong"}).status_code == 401
    assert api.post(headers={"Origin": "https://other.invalid"}).status_code == 403
    assert api.post(headers={"Origin": "null"}).status_code == 403
    assert api.post(headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    api.user = None
    assert api.post().status_code == 401
    api.user, api.pin_dns = "member", False
    assert api.post().status_code == 403
    api.pin_dns = True
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "0")
    assert api.post().status_code == 403 and not api.calls and not api.dns


def test_throttle_is_per_signed_in_account(api):
    for _ in range(pr._PER_MINUTE):
        assert api.post().status_code == 200
    assert api.post().status_code == 429 and len(api.calls) == pr._PER_MINUTE
    api.user = "another"
    assert api.post().status_code == 200


@pytest.mark.parametrize("mime,raw,status", [
    ("text/javascript", b"call({})", 415), ("application/jsonp", b"{}", 415),
    ("application/json", b'{"a":NaN}', 415), ("application/json", b'{"a":1e9999}', 415),
    ("application/json", b'{"broken":', 415), ("application/json", b"<html>not json</html>", 415),
    ("application/json", b"[" * 1500 + b"]" * 1500, 415), ("application/json", b" " * (pr._JSON_LIMIT + 1), 413),
])
def test_invalid_or_large_data_never_echoed(api, mime, raw, status):
    api.mime, api.raw = mime, raw
    r = api.post()
    assert r.status_code == status and "text" not in r.json() and "src" not in r.json()


@pytest.mark.parametrize("mime,raw,status", [
    ("image/svg+xml", b"<svg></svg>", 415), ("image/png", b"<html>invalid</html>", 415),
    ("image/png", b"a" * (pr._IMAGE_LIMIT + 1), 413),
])
def test_active_or_invalid_images_are_rejected(api, mime, raw, status):
    api.mime, api.raw = mime, raw
    r = api.post(PHOTO, "image")
    assert r.status_code == status and "src" not in r.json()


def test_timeout_and_upstream_http_errors_are_generic(api):
    for value in ("timeout", 500):
        api.status = value
        r = api.post()
        assert r.status_code == 502 and "echo" not in r.text and "Lyon" not in r.text


def test_real_canvas_router_honors_login_origin_and_access_code(monkeypatch, tmp_path):
    from birds.web import server
    from birds.web.settings import Settings

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "1")
    monkeypatch.setattr(guard, "resolve", lambda _: [PIN])
    calls = []

    def fixture(req):
        calls.append(req)
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(server, "image_client", lambda _: httpx.Client(transport=httpx.MockTransport(fixture)))
    monkeypatch.setattr(identity, "current", lambda _: identity.ANONYMOUS)
    app = server.create_app(Settings(access_code="test-only", signing_secret=b"test-only"))
    with TestClient(app) as client:
        body = {"url": GEO, "kind": "json"}
        access = {"X-Bird-Access": "test-only"}
        assert client.post(POST, json=body, headers=access).status_code == 401
        monkeypatch.setattr(identity, "current", lambda _: identity.Identity("signed-in"))
        assert client.post(POST, json=body).status_code == 401
        denied = {**access, "Origin": "https://other.invalid"}
        assert client.post(POST, json=body, headers=denied).status_code == 403
        assert client.post(POST, json={**body, "headers": {}}, headers=access).status_code == 422
        assert not calls
        r = client.post(POST, json=body, headers=access)
        assert r.status_code == 200 and r.json() == {"kind": "json", "text": '{"ok":true}'}
        assert len(calls) == 1 and calls[0].url.host == PIN
