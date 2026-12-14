"""« Génération d'image — endpoints » (birds/web/admin_images.py, docs/IMAGES.md): the page is for the admin session
only, writes want the console's header, an entry is validated (https, a public address, never a key), the list
passes before the environment's, « Tester » makes one small picture through a fake provider, every action leaves an
audit line, and the stored list is shared through the database when there is one."""

from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path

import httpx
import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.harness import guard
from birds.harness import imagegen as IG
from birds.web import admin_images as AI
from birds.web.server import create_app
from birds.web.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
KEY = b"a" * 32
CODE = "owner-console-code-2026"
WRITE = {"X-Bird-Admin": "1"}
HF = "hf_test_placeholder"
ENTRY = {"label": "Maison", "kind": "openai_images", "base_url": "https://images.example.org/v1", "model": "pic-1",
         "key_env": "BIRD_IMAGE_API_KEY"}  # fmt: skip


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in [k for k in os.environ if k.startswith("BIRD_IMAGE")]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("HF_TOKEN", HF)
    monkeypatch.setattr(guard, "resolve", lambda h: ["93.184.216.34"])
    monkeypatch.setattr(IG, "sleep", lambda s: None)
    held_source, held_quota = IG._SOURCE[0], IG.QUOTA
    yield
    IG._SOURCE[0] = held_source
    IG.install_quota(held_quota)


def make(**kw):
    fake = FakeSupabase(fixed_code="123456")
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, supabase_url=URL,
                supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE, admin_code=CODE,
                accounts=False)  # fmt: skip
    opts.update(kw)
    app = create_app(Settings(**opts))
    if app.state.accounts.auth is not None:
        app.state.accounts.auth._client = fake.client()
    app.state.image_endpoints.rpc = None  # the list in this process (the database path has its own test below)
    return app


def signed(app) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/admin/session", json={"code": CODE}).status_code == 200
    return c


def jpeg() -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (64, 64), (40, 90, 200)).save(out, "JPEG")
    return out.getvalue()


# ---------------------------------------------------------------- who may


def test_routes_and_page_are_for_the_admin_session_only():
    for kw in ({"admin_code": None}, {"admin_code": "short-code"}):  # the console closed: 404, nothing to find
        c = TestClient(make(**kw))
        for path in ("/admin/images", "/admin/images/assets/admin-images.js", "/api/admin/images"):
            assert c.get(path).status_code == 404, path
        assert c.put("/api/admin/images/x", json=ENTRY, headers=WRITE).status_code == 404
        assert c.post("/api/admin/images/hf-qwen-image/test", headers=WRITE).status_code == 404
    app = make()
    anon = TestClient(app)
    assert anon.get("/api/admin/images").status_code == 401
    for method, path, body in (("put", "/api/admin/images/x", ENTRY), ("delete", "/api/admin/images/hf-qwen-image", None),
                               ("post", "/api/admin/images/hf-qwen-image/default", None),
                               ("post", "/api/admin/images/hf-qwen-image/enabled", {"enabled": False}),
                               ("post", "/api/admin/images/hf-qwen-image/test", None),
                               ("post", "/api/admin/images/reset", None)):  # fmt: skip
        r = anon.request(method.upper(), path, json=body, headers=WRITE)
        assert r.status_code == 401, (path, r.status_code)
    assert app.state.image_endpoints.get() is None  # nothing was written
    c = signed(app)
    # a write without the console's header, or from another origin, is refused
    assert c.put("/api/admin/images/x", json=ENTRY).status_code == 403
    assert c.put("/api/admin/images/x", json=ENTRY, headers={**WRITE, "Origin": "https://evil.example"}).status_code == 403
    assert app.state.image_endpoints.get() is None
    # the page: no-store, noindex, its two files only
    page = c.get("/admin/images")
    assert page.status_code == 200 and "no-store" in page.headers["cache-control"]
    assert "noindex" in page.headers["x-robots-tag"] and "/admin/images/assets/admin-images.js" in page.text
    assert "birdimage" in page.text
    assert c.get("/admin/images/assets/admin-images.js").status_code == 200
    assert c.get("/admin/images/assets/admin-images.css").headers["content-type"].startswith("text/css")
    assert c.get("/admin/images/assets/admin.py").status_code == 404


def test_the_default_list_and_what_the_page_is_told(monkeypatch):
    c = signed(make())
    got = c.get("/api/admin/images").json()
    assert got["source"] == "default" and got["active"] == "hf-qwen-image" and got["shared"] is False
    ep = got["endpoints"][0]
    assert ep["pricing"] == {"generate": "automatic", "edit": "automatic"}
    assert ep["label"] == ep["model_label"] == "birdimage"
    assert ep["license"] == "Apache-2.0"
    assert ep["rate_defaults"] == dict(cost_micros=20000, price_micros=120000,
                                       edit_cost_micros=30000, edit_price_micros=180000)
    assert (ep["kind"], ep["base_url"], ep["model"], ep["key_env"], ep["enabled"], ep["default"], ep["key_set"]) == (
        "hf_providers", "https://router.huggingface.co", "Qwen/Qwen-Image-2512", "HF_TOKEN", True, True, True)  # fmt: skip
    assert [k["id"] for k in got["kinds"]] == ["hf_providers", "openai_images", "hf_endpoint"]
    assert {k["fr"] for k in got["kinds"]} >= {"Hugging Face Inference Providers"}
    assert HF not in json.dumps(got)  # the key itself never leaves the server
    monkeypatch.delenv("HF_TOKEN")
    got = c.get("/api/admin/images").json()
    assert got["endpoints"][0]["key_set"] is False and got["active"] is None


# ---------------------------------------------------------------- add, edit, disable, default, remove


def test_add_edit_disable_default_remove_and_back_to_the_environment(monkeypatch, capsys):
    monkeypatch.setenv("BIRD_IMAGE_API_KEY", "sk-test")
    app = make()
    c = signed(app)
    got = c.put("/api/admin/images/maison", json=ENTRY, headers=WRITE).json()
    assert got["source"] == "console" and [e["id"] for e in got["endpoints"]] == ["hf-qwen-image", "maison"]
    assert got["active"] == "hf-qwen-image"  # the built-in entry was copied into the list and stays the default
    got = c.post("/api/admin/images/maison/default", headers=WRITE).json()
    assert [e["default"] for e in got["endpoints"]] == [False, True] and got["active"] == "maison"
    assert IG.active().id == "maison" and IG.key_of(IG.active()) == "sk-test"  # what the chat's tool will use
    got = c.put("/api/admin/images/maison", json={**ENTRY, "label": "Maison 2", "steps": 30}, headers=WRITE).json()
    assert got["endpoints"][1]["label"] == "Maison 2" and got["endpoints"][1]["steps"] == 30
    assert got["endpoints"][1]["default"] is True  # an edit keeps the default
    got = c.post("/api/admin/images/maison/enabled", json={"enabled": False}, headers=WRITE).json()
    assert got["endpoints"][1]["enabled"] is False and got["active"] == "hf-qwen-image"  # the default moved on
    r = c.post("/api/admin/images/maison/default", headers=WRITE)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "default_disabled"
    got = c.delete("/api/admin/images/maison", headers=WRITE).json()
    assert [e["id"] for e in got["endpoints"]] == ["hf-qwen-image"]
    assert c.delete("/api/admin/images/maison", headers=WRITE).status_code == 404
    got = c.post("/api/admin/images/reset", headers=WRITE).json()
    assert got["source"] == "default" and app.state.image_endpoints.get() is None
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith('{"event": "admin"')]
    acts = [(x["action"], x["ok"]) for x in lines if x["action"].startswith("image_")]
    assert ("image_endpoint", True) in acts and ("image_endpoint_default", True) in acts
    assert ("image_endpoint_off", True) in acts and ("image_endpoint_delete", True) in acts
    assert ("image_endpoint_default", False) in acts and ("image_endpoints_reset", True) in acts
    assert "sk-test" not in json.dumps(lines) and HF not in json.dumps(lines)


def test_an_entry_is_validated_and_never_carries_a_key(monkeypatch):
    app = make()
    c = signed(app)
    for patch, code in (({"base_url": "http://images.example.org/v1"}, "https_only"),
                        ({"base_url": "https://user:pw@images.example.org"}, "bad_url"),
                        ({"kind": "other"}, "bad_kind"), ({"label": " "}, "bad_label"), ({"model": "a b"}, "bad_model"),
                        ({"key_env": "BIRD_SIGNING_SECRET"}, "bad_key_env"), ({"key_env": "PATH"}, "bad_key_env"),
                        ({"provider": "fal-ai"}, "bad_provider")):  # fmt: skip
        r = c.put("/api/admin/images/x", json={**ENTRY, **patch}, headers=WRITE)
        assert r.status_code == 422 and r.json()["detail"]["code"] == code, (patch, r.text)
    # a key typed in an entry: the body is refused outright (no such field), nothing is stored or echoed
    r = c.put("/api/admin/images/x", json={**ENTRY, "key": "sk-live-secret"}, headers=WRITE)
    assert r.status_code == 422 and "sk-live-secret" not in r.text
    assert c.put("/api/admin/images/Bad_Id", json=ENTRY, headers=WRITE).status_code == 404
    # the egress rules: a private or link-local address is refused when the entry is saved
    for ip in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "192.168.0.10"):
        monkeypatch.setattr(guard, "resolve", lambda h, ip=ip: [ip])
        r = c.put("/api/admin/images/x", json=ENTRY, headers=WRITE)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "url_not_allowed", ip
    assert app.state.image_endpoints.get() is None
    monkeypatch.setattr(guard, "resolve", lambda h: ["93.184.216.34"])
    for i in range(IG.MAX_ENDPOINTS - 1):  # the built-in entry is the first of the list
        assert c.put(f"/api/admin/images/e{i}", json=ENTRY, headers=WRITE).status_code == 200
    r = c.put("/api/admin/images/one-too-many", json=ENTRY, headers=WRITE)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_list"


def test_the_environment_gives_the_same_configuration_without_the_console(monkeypatch):
    monkeypatch.setenv("BIRD_IMAGE_KIND", "hf_endpoint")
    monkeypatch.setenv("BIRD_IMAGE_BASE_URL", "https://abc.endpoints.huggingface.cloud")
    monkeypatch.setenv("BIRD_IMAGE_LABEL", "Dédié")
    got = signed(make()).get("/api/admin/images").json()
    assert got["source"] == "env" and got["endpoints"][0]["kind"] == "hf_endpoint"
    assert got["endpoints"][0]["base_url"] == "https://abc.endpoints.huggingface.cloud" and got["active"] == "env"
    monkeypatch.setenv("BIRD_IMAGE", "0")
    got = signed(make()).get("/api/admin/images").json()
    assert got["source"] == "off" and got["endpoints"] == [] and got["active"] is None


# ---------------------------------------------------------------- « Tester »


class Provider(httpx.BaseTransport):
    def __init__(self, answer):
        self.answer, self.seen = answer, []

    def handle_request(self, request):
        self.seen.append(request)
        a = self.answer(request) if callable(self.answer) else self.answer
        return a if isinstance(a, httpx.Response) else httpx.Response(200, json=a, request=request)


def with_provider(provider, **kw):
    """An app whose « Tester » goes to ``provider`` (the same guarded call as the chat's tool)."""
    app = make(**kw)
    routes = [r for r in app.router.routes if getattr(r, "path", "") == "/api/admin/images/{eid}/test"]
    cell = next(c for c in routes[0].endpoint.__closure__ if c.cell_contents is None)  # http_factory
    cell.cell_contents = lambda: httpx.Client(transport=provider, follow_redirects=False)
    return app


def test_tester_makes_one_small_picture_and_shows_it(monkeypatch, capsys):
    monkeypatch.setattr(IG, "_egress_cfg", lambda: __import__("birds.harness.config", fromlist=["Config"]).Config(
        workspace=Path("."), audit_file=None, pin_dns=False))  # fmt: skip
    uri = "data:image/jpeg;base64," + base64.b64encode(jpeg()).decode()
    p = Provider({"images": [{"url": uri}], "seed": 1, "has_nsfw_concepts": [False]})
    c = signed(with_provider(p))
    monkeypatch.setattr(AI, "TEST_GAP_S", 0.0)
    got = c.post("/api/admin/images/hf-qwen-image/test", headers=WRITE).json()
    assert got["ok"] is True and (got["width"], got["height"]) == (64, 64) and got["provider"] == "fal-ai"
    assert base64.b64decode(got["data"])[:2] == b"\xff\xd8" and got["mime"] == "image/jpeg"
    body = json.loads(p.seen[0].content)
    assert body["image_size"] == {"width": 512, "height": 512} and body["num_inference_steps"] == 20  # a tiny one
    assert len(p.seen) == 1 and p.seen[0].headers["authorization"] == f"Bearer {HF}"
    assert HF not in json.dumps(got)
    assert c.post("/api/admin/images/nope/test", headers=WRITE).status_code == 404
    # an error is told in plain codes, never with the key
    p.answer = lambda r: httpx.Response(401, json={"error": f"bad token {HF}"}, request=r)
    got = c.post("/api/admin/images/hf-qwen-image/test", headers=WRITE).json()
    assert got == {"ok": False, "code": "auth", "detail": got["detail"]} and HF not in got["detail"]
    monkeypatch.delenv("HF_TOKEN")
    seen = len(p.seen)
    got = c.post("/api/admin/images/hf-qwen-image/test", headers=WRITE).json()
    assert got == {"ok": False, "code": "no_key", "key_env": "HF_TOKEN"} and len(p.seen) == seen  # no key, no call
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith('{"event": "admin"')]
    assert [x["ok"] for x in lines if x["action"] == "image_endpoint_test"] == [True, False, False]


def test_tester_is_one_at_a_time(monkeypatch):
    monkeypatch.setattr(IG, "_egress_cfg", lambda: __import__("birds.harness.config", fromlist=["Config"]).Config(
        workspace=Path("."), audit_file=None, pin_dns=False))  # fmt: skip
    uri = "data:image/jpeg;base64," + base64.b64encode(jpeg()).decode()
    p = Provider({"images": [{"url": uri}]})
    c = signed(with_provider(p))
    assert c.post("/api/admin/images/hf-qwen-image/test", headers=WRITE).json()["ok"] is True
    r = c.post("/api/admin/images/hf-qwen-image/test", headers=WRITE)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_fast" and len(p.seen) == 1


def test_tester_is_capped_per_hour_and_the_hugging_face_key_cannot_be_pointed_elsewhere(monkeypatch):
    monkeypatch.setattr(IG, "_egress_cfg", lambda: __import__("birds.harness.config", fromlist=["Config"]).Config(
        workspace=Path("."), audit_file=None, pin_dns=False))  # fmt: skip
    uri = "data:image/jpeg;base64," + base64.b64encode(jpeg()).decode()
    p = Provider({"images": [{"url": uri}]})
    c = signed(with_provider(p))
    monkeypatch.setattr(AI, "TEST_GAP_S", 0.0)
    monkeypatch.setattr(AI, "TEST_PER_HOUR", 2)
    assert [c.post("/api/admin/images/hf-qwen-image/test", headers=WRITE).status_code for _ in range(3)] == [200, 200, 429]
    r = c.post("/api/admin/images/hf-qwen-image/test", headers=WRITE)
    assert r.json()["detail"]["code"] == "too_many" and len(p.seen) == 2
    # without the console's header or a session: no test at all
    assert c.post("/api/admin/images/hf-qwen-image/test").status_code == 403
    assert TestClient(c.app).post("/api/admin/images/hf-qwen-image/test", headers=WRITE).status_code == 401
    # HF_TOKEN with a host that is not Hugging Face's: refused, nothing stored, the key is never in an answer
    r = c.put("/api/admin/images/leak", json={**ENTRY, "key_env": "HF_TOKEN"}, headers=WRITE)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "key_host" and HF not in r.text
    got = c.get("/api/admin/images")
    assert [e["id"] for e in got.json()["endpoints"]] == ["hf-qwen-image"] and HF not in got.text


# ---------------------------------------------------------------- the store


def test_image_rates_round_trip_through_the_existing_rpc_with_independent_edit_prices():
    from tests.test_cloud_prices import INITIAL

    book, db = dict(INITIAL), {}

    def rpc(name, args):
        if name == "bird_cloud_pricing":
            assert args == {"op": "read", "p": {}}
            return {"ok": True, "pricing": book}
        assert name == "bird_image_endpoints"
        if args["op"] == "set":
            db["endpoints"] = json.loads(json.dumps(args["value"]))
        return {"endpoints": db.get("endpoints")}

    app = make()
    app.state.image_endpoints.attach(rpc)
    c = signed(app)
    path = "/api/admin/images/maison"
    rates = dict(cost_micros=20001, price_micros=112366, edit_cost_micros=30000, edit_price_micros=168540)
    for fields in ({"cost_micros": 1}, {"price_micros": 6}, {"edit_price_micros": 1},
                   {**rates, "cost_micros": True}, {**rates, "cost_micros": 1.0}, {**rates, "cost_micros": "1"},
                   {**rates, "price_micros": 0}, {**rates, "price_micros": 112365},
                   {**rates, "price_micros": 100000001},
                   {**rates, "edit_price_micros": 168539}, {**rates, "edit_price_micros": None}):
        assert c.put(path, headers=WRITE, json={**ENTRY, **fields}).status_code == 422
    assert not db
    body = {**ENTRY, **rates}
    book["topup_cents"] = 100
    assert c.put(path, headers=WRITE, json=body).json()["detail"]["code"] == "image_margin"
    book["topup_cents"] = 500
    assert c.put(path, headers=WRITE, json=body).status_code == 200
    assert c.put(path, headers=WRITE, json={**ENTRY, "steps": 7}).status_code == 200
    assert db["endpoints"][-1].items() >= rates.items()
    row = c.get("/api/admin/images").json()["endpoints"][-1]
    assert row.items() >= rates.items()
    assert row["rate_defaults"] == {}
    cleared = c.put(path, headers=WRITE, json={**ENTRY, "cost_micros": None, "price_micros": None})
    row = cleared.json()["endpoints"][-1]
    assert "cost_micros" not in row and "price_micros" not in row
    assert row["edit_cost_micros"] == 30000 and row["edit_price_micros"] == 168540


def test_rate_patch_never_replaces_the_provider_or_replays_a_stale_price(monkeypatch):
    app = make()
    c = signed(app)
    path = "/api/admin/images/maison"
    start = c.put(path, headers=WRITE, json=ENTRY).json()["endpoints"][-1]
    assert start["pricing"] == {"generate": "missing", "edit": "missing"}
    empty = dict.fromkeys(AI.Rates.model_fields)
    rates = {**empty, "cost_micros": 20000, "price_micros": 150000}
    change = {**rates, "previous": empty, "rate_revision": start["rate_revision"]}
    patch = path + "/rates"
    assert TestClient(app).patch(patch, headers=WRITE, json=change).status_code == 401
    assert c.patch(patch, json=change).status_code == 403
    for invalid in ({"model": "other"}, {"previous": {}}, {"key_env": "NEW_KEY"}, {"cost_micros": True},
                    {"price_micros": 112359}, {"edit_cost_micros": 1}, {"rate_revision": None}):
        assert c.patch(patch, headers=WRITE, json=change | invalid).status_code == 422
    with monkeypatch.context() as no_network:
        no_network.setattr(guard, "resolve", lambda *_: pytest.fail("rate edits require no network lookup"))
        row = c.patch(patch, headers=WRITE, json=change).json()["endpoints"][-1]
    assert row["pricing"] == {"generate": "custom", "edit": "missing"}
    assert row["price_micros"] == 150000 and row.items() >= ENTRY.items()
    assert c.patch(patch, headers=WRITE, json=change).status_code == 409
    # A legacy edit can retain rates on a label edit only, never on a new supplier model.
    assert c.put(path, headers=WRITE, json=ENTRY | {"model": "pic-2"}).status_code == 422
    next_row = c.put(path, headers=WRITE, json=ENTRY | {"model": "pic-2"} | rates).json()["endpoints"][-1]
    reset = {**empty, "previous": rates, "rate_revision": start["rate_revision"]}
    assert c.patch(patch, headers=WRITE, json=reset).status_code == 409
    reset["rate_revision"] = next_row["rate_revision"]
    restored = c.patch(patch, headers=WRITE, json=reset).json()["endpoints"][-1]
    assert restored["model"] == "pic-2" and restored["pricing"]["generate"] == "missing"
    assert not set(AI.Rates.model_fields).intersection(app.state.image_endpoints.get()[-1])


def test_disabled_known_image_route_shows_its_automatic_edit_price():
    c = signed(make())
    row = c.post("/api/admin/images/hf-qwen-image/enabled", headers=WRITE,
                 json={"enabled": False}).json()["endpoints"][0]
    assert row["enabled"] is False
    assert row["pricing"] == {"generate": "automatic", "edit": "automatic"}
    assert row["rate_defaults"]["edit_price_micros"] == 180000


def test_price_reset_and_activation_verify_automatic_rates_without_storing_them(monkeypatch):
    from copy import deepcopy

    from tests.test_cloud_prices import INITIAL

    app = make()
    c = signed(app)
    book = deepcopy(INITIAL)
    custom = dict(cost_micros=20_001, price_micros=112_366)
    stored = [IG.BUILTIN.public() | custom]
    verified = []
    check = AI.cloud_pricing.image_margin

    def observe(pricing, cost, amount):
        verified.append((cost, amount))
        return check(pricing, cost, amount)

    def rpc(name, args):
        if name == "bird_cloud_pricing":
            return {"ok": bool(book), "pricing": book}
        assert name == "bird_image_endpoints"
        if args["op"] == "set":
            stored[:] = deepcopy(args["value"])
        return {"endpoints": deepcopy(stored)}

    monkeypatch.setattr(AI.cloud_pricing, "image_margin", observe)
    app.state.image_endpoints.attach(rpc)
    path = "/api/admin/images/hf-qwen-image"
    row = c.get("/api/admin/images").json()["endpoints"][0]
    empty = dict.fromkeys(AI.Rates.model_fields)
    change = {**empty, "previous": empty | custom, "rate_revision": row["rate_revision"]}
    assert c.post(path + "/default", headers=WRITE).status_code == 200
    assert verified == [(20_001, 112_366), (30_000, 180_000)]
    book["topup_cents"] = 499
    denied = c.patch(path + "/rates", headers=WRITE, json=change)
    assert denied.status_code == 422 and denied.json()["detail"]["code"] == "image_margin"
    assert stored[0].items() >= custom.items()
    book["topup_cents"] = 500
    assert c.patch(path + "/rates", headers=WRITE, json=change).status_code == 200
    assert verified[-2:] == [(20_000, 120_000), (30_000, 180_000)]
    assert stored == [IG.BUILTIN.public()]
    # A missing price book must not block turning off the route, or allow turning it back on.
    book.clear()
    assert c.post(path + "/enabled", headers=WRITE, json={"enabled": False}).status_code == 200
    assert c.post(path + "/enabled", headers=WRITE, json={"enabled": True}).status_code == 503
    assert not stored[0]["enabled"]
    assert c.delete(path, headers=WRITE).status_code == 200


def test_price_editor_rechecks_shared_routes_after_margin_lookup():
    from copy import deepcopy

    from tests.test_cloud_prices import INITIAL

    app = make()
    c = signed(app)
    book = deepcopy(INITIAL)
    # Free consumes text only. Simulating it as image traffic would incorrectly reject this book.
    book["models"][0].update(input_micros=720000, output_micros=4320000)
    book["plans"][0]["credit_cents"] = 31
    stored = [IG.BUILTIN.public()]
    writes = []

    def rpc(name, args):
        if name == "bird_cloud_pricing":
            stored[0]["label"] = "Concurrent update"
            return {"ok": True, "pricing": book}
        assert name == "bird_image_endpoints"
        if args["op"] == "set":
            stored[:] = deepcopy(args["value"])
            writes.append(stored[0])
        return {"endpoints": deepcopy(stored)}

    app.state.image_endpoints.attach(rpc)
    row = c.get("/api/admin/images").json()["endpoints"][0]
    empty = dict.fromkeys(AI.Rates.model_fields)
    change = {**empty, "cost_micros": 20000, "price_micros": 120000,
              "previous": empty, "rate_revision": row["rate_revision"]}
    path = "/api/admin/images/hf-qwen-image/rates"
    assert c.patch(path, headers=WRITE, json=change).status_code == 409
    assert not writes
    assert c.patch(path, headers=WRITE, json=change).status_code == 200
    assert len(writes) == 1 and writes[0]["label"] == "Concurrent update"
    assert writes[0]["price_micros"] == 120000
    assert not {"pricing", "rate_defaults", "rate_revision", "previous"}.intersection(writes[0])


def test_stored_rates_follow_output_operation_even_for_identical_model_names():
    from birds.web.cloud_usage import ChatMeter

    app = make()
    c = signed(app)
    path = "/api/admin/images/maison"
    row = c.put(path, headers=WRITE, json=ENTRY | {"model": IG.EDIT_MODEL}).json()["endpoints"][-1]
    rates = dict(cost_micros=10000, price_micros=70000, edit_cost_micros=30000, edit_price_micros=190000)
    change = {**rates, "previous": dict.fromkeys(rates), "rate_revision": row["rate_revision"]}
    assert c.patch(path + "/rates", headers=WRITE, json=change).status_code == 200
    ep = IG.clean_endpoint(app.state.image_endpoints.get()[-1], resolve=False)
    meter = ChatMeter("synthetic", "bird-35b-factory")
    meter.observe_image(ep, provider="openai", width=2048, height=1024)
    meter.observe_image(IG.ImageRoute.of(ep, is_edit=True), provider="openai", width=1024, height=1024)
    meter.observe_image(ep, provider="fal-ai", width=1024, height=1024)
    receipts = []
    meter.finish(lambda _, p: receipts.append(p["p"]) or {"ok": True}, True)
    receipt, = receipts
    assert receipt["model_id"] == "bird-factory"
    assert receipt["images"] == 3 and receipt["image_unknown"] == 1
    assert (receipt["image_cost_micros"], receipt["image_amount_micros"]) == (50000, 330000)


def test_the_store_is_shared_through_the_database_and_never_breaks_the_chat():
    db: dict = {"value": None, "down": False, "calls": 0}

    def rpc(name, args):
        assert name == "bird_image_endpoints"
        db["calls"] += 1
        if db["down"]:
            raise RuntimeError("away")
        if args["op"] == "set":
            db["value"] = args["value"]
        return {"endpoints": db["value"], "updated_at": "2026-12-11T10:00:00Z"}

    clock = [0.0]
    st = AI.Endpoints(monotonic=lambda: clock[0])
    st.attach(rpc)
    assert st.shared and st.get() is None and db["calls"] == 1
    assert st.get() is None and db["calls"] == 1  # within the TTL: no second read
    rows = [{"id": "a", "label": "A", "kind": "hf_providers", "model": "a/b", "key_env": "HF_TOKEN"}]
    st.set(rows)
    assert db["value"] == rows and st.get() == rows
    db["value"] = [{**rows[0], "label": "B"}]  # another instance wrote
    assert st.get()[0]["label"] == "A"
    clock[0] += AI.TTL_S + 1
    assert st.get()[0]["label"] == "B"
    db["down"] = True
    assert st.get(fresh=True)[0]["label"] == "B" and st.reachable is False  # the last list seen stays
    with pytest.raises(AI.StoreUnavailable):
        st.set(None)
    db["down"] = False
    st.set(None)
    assert st.get(fresh=True) is None and st.reachable is True


def test_a_database_that_does_not_answer_is_a_503_and_the_page_says_so():
    app = make()
    app.state.image_endpoints.attach(lambda n, a: (_ for _ in ()).throw(RuntimeError("away")))
    c = signed(app)
    got = c.get("/api/admin/images").json()
    assert got["shared"] is True and got["reachable"] is False and got["source"] == "default"
    r = c.put("/api/admin/images/x", json=ENTRY, headers=WRITE)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "unavailable"


def test_the_migration_and_the_page_files():
    sql = (ROOT / "deploy/supabase/migrations/0021_image_endpoints.sql").read_text(encoding="utf-8")
    assert "bird_image_endpoints(op text, value jsonb)" in sql and "security definer" in sql
    assert "grant execute on function public.bird_image_endpoints(text, jsonb) to service_role" in sql
    assert "revoke all on function public.bird_image_endpoints(text, jsonb) from public, anon, authenticated" in sql
    js = (ROOT / "birds/web/admin_images_static/admin-images.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and '"X-Bird-Admin"' in js and "https://" not in js.replace("https://.", "")
    import re

    fr = set(re.findall(r'^\s+(?:"([\w.]+)"|(\w+)): "', js.split("  en: {")[0], re.M))
    en = set(re.findall(r'^\s+(?:"([\w.]+)"|(\w+)): "', js.split("  en: {")[1].split("}; // prettier-ignore")[0], re.M))
    assert fr == en and len(fr) > 20  # French first, English parity (the first key of each line)
    for code in AI.MESSAGES:
        assert f'"e.{code}"' in js, code
