"""Bird local (birds/web/local.py, scripts/bird_local.py): the loopback guard, CORS and Private Network Access,
the pairing code, the vLLM probe (mocked), the hosted page's narrow CSP exception. docs/LOCAL.md."""

from __future__ import annotations

import json
import stat

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import router
from birds.web import local
from birds.web.server import create_app, csp_for
from birds.web.settings import Settings

PORT = 8765
HOSTED = "https://www.askbird.io"
SECRET = "K7QMW4XD23456789ABCDEFGHJKM"  # the shape of local.new_secret(): 27 symbols, 132 bits
CODE = SECRET  # the pairing secret, in the tests that only need « the right one »
LOCAL_URL = f"http://127.0.0.1:{PORT}"


@pytest.fixture
def app():
    s = Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT)
    a = create_app(s)
    local.install(a, local.LocalConfig(SECRET, port=PORT, origins=(HOSTED,), fail_per_minute=1000))
    return a


@pytest.fixture
def client(app):
    return TestClient(app, base_url=LOCAL_URL)


def test_the_secret_and_nothing_else_opens_the_api(client):
    """C3 (audit): trust never rests on a header a program can forge. The hosted chat's Origin, the page's own Origin,
    Sec-Fetch-Site: same-origin, or nothing: 401 without the secret. With it, the hosted chat (sent in X-Bird-Pair
    by local.js, from the #bird-local=PORT:SECRET link the installer opens), the page served here and a script work."""
    for forged in ({"Origin": HOSTED, "Sec-Fetch-Site": "cross-site"}, {"Origin": HOSTED}, {"Origin": LOCAL_URL},
                   {"Sec-Fetch-Site": "same-origin"}, {"Origin": LOCAL_URL, "Sec-Fetch-Site": "same-origin"}, {}):  # fmt: skip
        r = chat(client, forged)
        assert r.status_code == 401 and r.json()["detail"]["code"] == "pair_required", forged
    r = chat(client, {"Origin": HOSTED})
    assert r.headers["access-control-allow-origin"] == HOSTED  # the hosted page can read why (and say it)
    ok = chat(client, {"Origin": HOSTED, "Sec-Fetch-Site": "cross-site", "X-Bird-Pair": SECRET})
    assert (
        ok.status_code == 200 and ok.headers["access-control-allow-origin"] == HOSTED and '"type": "answer"' in ok.text
    )
    assert chat(client, {"Origin": LOCAL_URL, "X-Bird-Pair": SECRET}).status_code == 200
    assert chat(client, {"X-Bird-Pair": SECRET.lower()}).status_code == 200  # case and separators do not matter
    assert chat(client, {"Origin": "https://evil.example", "X-Bird-Pair": SECRET}).status_code == 403
    assert chat(client, {"Sec-Fetch-Site": "cross-site", "X-Bird-Pair": SECRET}).status_code == 403  # a form post


def chat(client, headers):
    body = {"messages": [{"role": "user", "content": "Bonjour"}], "lang": "fr"}
    return client.post("/api/chat", json=body, headers={"X-Bird-Mode": "demo", **headers})


# ---------------------------------------------------------------- pure checks


def test_secret_shape_and_constant_time_compare():
    s = local.new_secret()
    assert len(s) == local.SECRET_LEN == 27 and all(c in local.CODE_ALPHABET for c in s)
    assert len(local.CODE_ALPHABET) ** local.SECRET_LEN >= 2**128  # at least 128 bits
    assert len({local.new_secret() for _ in range(50)}) == 50
    assert local.secret_ok(SECRET, SECRET) and local.secret_ok(SECRET.lower(), SECRET)
    assert local.secret_ok(f" {SECRET[:9]}-{SECRET[9:18]}-{SECRET[18:]} ", SECRET)
    for bad in (SECRET[:-1], SECRET[:-1] + "2", "", None, "ABCD-EFGH", SECRET + "X"):
        assert not local.secret_ok(bad, SECRET), bad
    assert not local.secret_ok("ABCDEFGH", "ABCD-EFGH")  # an old 8-character code is never a secret
    with pytest.raises(ValueError):
        local.install(create_app(Settings()), local.LocalConfig("ABCD-EFGH"))


def test_host_header_must_name_the_loopback_port():
    assert local.host_ok("127.0.0.1:8765", 8765) and local.host_ok("LOCALHOST:8765", 8765)
    for bad in (
        "evil.example:8765",
        "127.0.0.1",
        "127.0.0.1:8000",
        "rebind.example",
        "",
        None,
        "127.0.0.1.nip.io:8765",
    ):
        assert not local.host_ok(bad, 8765), bad


def test_origins_are_exact_and_https_except_the_loopback():
    assert local.clean_origins(["https://www.askbird.io/", " HTTPS://WWW.AskBird.io"]) == (HOSTED,)
    assert local.clean_origins(["http://127.0.0.1:9300"]) == ("http://127.0.0.1:9300",)
    for bad in ("*", "https://*.vercel.app", "http://www.askbird.io", "https://www.askbird.io/path", "null"):
        with pytest.raises(ValueError):
            local.clean_origins([bad])
    assert local.origin_kind(None, PORT, (HOSTED,)) == ""
    assert local.origin_kind(LOCAL_URL, PORT, (HOSTED,)) == "self"
    assert local.origin_kind(HOSTED, PORT, (HOSTED,)) == "allowed"
    assert local.origin_kind("https://www.askbird.io.evil.example", PORT, (HOSTED,)) is None
    assert local.origin_kind("null", PORT, (HOSTED,)) is None


# ---------------------------------------------------------------- the guard in front of the app


def test_dns_rebinding_host_is_refused(app):
    c = TestClient(app, base_url=f"http://rebind.example:{PORT}")
    assert c.get("/api/health").status_code == 421
    assert c.get("/").status_code == 421
    assert TestClient(app, base_url=f"http://localhost:{PORT}").get("/api/health").status_code == 200


def test_preflight_answers_the_hosted_origin_only_with_private_network(client):
    pre = {
        "Origin": HOSTED,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-bird-pair",
    }
    r = client.options("/api/chat", headers={**pre, "Access-Control-Request-Private-Network": "true"})
    assert r.status_code == 204
    assert r.headers["access-control-allow-origin"] == HOSTED
    assert r.headers["access-control-allow-private-network"] == "true"
    assert "x-bird-pair" in r.headers["access-control-allow-headers"]
    assert "access-control-allow-credentials" not in r.headers  # no cookie ever crosses
    assert "Origin" in r.headers["vary"]
    plain = client.options("/api/chat", headers=pre)  # no PNA request: no PNA grant
    assert plain.status_code == 204 and "access-control-allow-private-network" not in plain.headers
    evil = client.options("/api/chat", headers={**pre, "Origin": "https://evil.example",
                                                "Access-Control-Request-Private-Network": "true"})  # fmt: skip
    assert evil.status_code == 403 and "access-control-allow-origin" not in evil.headers
    assert "access-control-allow-private-network" not in evil.headers


def test_other_origins_are_refused_without_cors_headers(client):
    for origin in ("https://evil.example", "http://127.0.0.1:9999", "null"):
        r = chat(client, {"Origin": origin, "X-Bird-Pair": SECRET})
        assert r.status_code == 403 and "access-control-allow-origin" not in r.headers, origin
        r = client.get("/api/health", headers={"Origin": origin})
        assert r.status_code == 403 and "access-control-allow-origin" not in r.headers, origin


def test_every_api_route_needs_the_secret(client):
    hosted = {"Origin": HOSTED, "Sec-Fetch-Site": "cross-site"}
    r = chat(client, hosted)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "pair_required"
    assert chat(client, {**hosted, "X-Bird-Pair": "WXYZ-WXYZ"}).json()["detail"]["code"] == "pair_invalid"
    for path in ("/api/endpoint/test", "/api/tool", "/api/export", "/api/canvas/check", "/api/local/pair",
                 "/api/title", "/api/agent/note", "/api/agent/steer", "/api/health/full"):  # fmt: skip
        for h in (hosted, {"Origin": LOCAL_URL}, {"Sec-Fetch-Site": "same-origin"}):
            assert client.post(path, json={}, headers=h).status_code == 401, (path, h)
    for method in ("GET", "POST", "DELETE"):
        r = client.request(method, "/api/local/folders", json={"path": "/tmp"}, headers={"Origin": LOCAL_URL})
        assert r.status_code == 401, method


def test_wrong_secrets_are_throttled_without_locking_out_the_person():
    """Requests without the right secret have their own limit (3 a minute here): beyond, 429 for them only. The
    person, who holds the secret, is never locked out by someone flooding wrong ones (a local DoS); with 132 bits
    there is nothing to guess, so the right secret answers at once. The hosted origin gets no exception."""
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT))
    local.install(a, local.LocalConfig(SECRET, port=PORT, origins=(HOSTED,), fail_per_minute=3))
    client = TestClient(a, base_url=LOCAL_URL)
    hosted = {"Origin": HOSTED}
    codes = [client.post("/api/local/pair", headers={**hosted, "X-Bird-Pair": f"WRNG-000{i}"}).status_code
             for i in range(5)]  # fmt: skip
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
    r = client.post("/api/local/pair", headers=hosted)  # no secret at all: the same limit
    assert r.status_code == 429 and r.json()["detail"]["code"] == "pair_locked"
    assert r.headers["access-control-allow-origin"] == HOSTED  # the page can say « wait a minute »
    r = client.post("/api/local/pair", headers={**hosted, "X-Bird-Pair": SECRET})
    assert r.status_code == 200 and r.json()["paired"]
    assert client.get("/api/health").status_code == 200  # the health check still answers


def test_the_paired_client_has_its_own_rate_limit():
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0))
    local.install(a, local.LocalConfig(SECRET, port=PORT, origins=(HOSTED,), rate_per_minute=3, fail_per_minute=100))
    c = TestClient(a, base_url=LOCAL_URL)
    got = [c.post("/api/local/pair", headers={"X-Bird-Pair": SECRET}).status_code for _ in range(5)]
    assert got == [200, 200, 200, 429, 429]
    # a flood without the secret does not eat the paired client's budget, and the other way round
    assert c.post("/api/local/pair").status_code == 401


def test_pair_and_health(client):
    h = client.get("/api/health", headers={"Origin": HOSTED}).json()
    assert h["bird_local"] == {"version": 1, "port": PORT, "paired": False, "pair_header": "X-Bird-Pair"}
    assert h["local_bird"] is None  # Bird local does not look for another Bird local
    assert SECRET not in json.dumps(h) and "8000" not in json.dumps(h["bird_local"])  # never the secret, never vLLM
    # the hosted origin alone, or the page's own origin, is not « paired »
    assert client.get("/api/health", headers={"Origin": LOCAL_URL}).json()["bird_local"]["paired"] is False
    r = client.post("/api/local/pair", headers={"Origin": HOSTED, "X-Bird-Pair": SECRET})
    assert r.status_code == 200 and r.json()["ok"] and r.json()["paired"] and r.json()["model"]
    assert SECRET not in r.text
    assert client.get("/api/health", headers={"X-Bird-Pair": SECRET}).json()["bird_local"]["paired"] is True


def test_cross_site_blind_calls_are_refused_but_signed_pictures_load(client):
    # a form post or a no-cors call from another site has no readable answer, and is refused before the route
    r = client.post("/api/chat", headers={"Sec-Fetch-Site": "cross-site", "X-Bird-Pair": CODE}, json={})
    assert r.status_code == 403
    pic = client.get("/api/icon?d=example.org&s=bad", headers={"Sec-Fetch-Site": "cross-site"})
    assert pic.status_code != 403 or pic.headers.get("cross-origin-resource-policy") == "cross-origin"
    assert pic.headers["cross-origin-resource-policy"] == "cross-origin"  # the hosted page may show local pictures
    page = client.get("/", headers={"Sec-Fetch-Site": "cross-site"})  # a link to the app opens it
    assert page.status_code == 200


def test_rate_limit(app):
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0))
    local.install(a, local.LocalConfig(SECRET, port=PORT, origins=(HOSTED,), rate_per_minute=3))
    c = TestClient(a, base_url=LOCAL_URL)
    got = [c.get("/api/health").status_code for _ in range(5)]
    assert got == [200, 200, 200, 429, 429]


# ---------------------------------------------------------------- the hosted page: narrow CSP exception


def test_hosted_csp_names_exactly_the_two_loopback_origins_of_the_port():
    csp = csp_for(8765)
    assert "connect-src 'self' http://127.0.0.1:8765 http://localhost:8765;" in csp
    assert "img-src 'self' blob: http://127.0.0.1:8765 http://localhost:8765;" in csp
    assert csp.count("http://") == 4 and "*" not in csp and ":8000" not in csp
    off = csp_for(None)
    assert "http" not in off and "connect-src 'self';" in off
    hosted = TestClient(create_app(Settings(local_bird_port=None)))
    assert "127.0.0.1" not in hosted.get("/").headers["content-security-policy"]
    assert hosted.get("/api/health").json()["local_bird"] is None
    on = TestClient(create_app(Settings()))
    assert on.get("/api/health").json()["local_bird"] == {"offered": True}  # the port stays out of the public health
    assert "bird_local" not in on.get("/api/health").json()


def test_local_port_setting_from_env():
    assert Settings.from_env({}).local_bird_port == 8765
    assert Settings.from_env({"BIRD_LOCAL_BIRD_PORT": "off"}).local_bird_port is None
    assert Settings.from_env({"BIRD_LOCAL_BIRD_PORT": "9876"}).local_bird_port == 9876
    assert Settings.from_env({"BIRD_LOCAL_BIRD_PORT": "80"}).local_bird_port == 8765  # privileged: refused


def test_hosted_server_still_refuses_cross_origin_calls():
    c = TestClient(create_app(Settings(demo_delay=0.0)))
    r = chat(c, {"Origin": "http://127.0.0.1:8765", "X-Bird-Pair": CODE})
    assert r.status_code == 403  # the guard's exception exists only inside a Bird local


# ---------------------------------------------------------------- the vLLM probe (mocked)


def fake_vllm(models=("adubrou/Bird-S-4B",), structured=True, status=200):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/v1/models":
            if status != 200:
                return httpx.Response(status, json={"error": "no"})
            return httpx.Response(200, json={"data": [{"id": m} for m in models]})
        body = json.loads(request.content)
        if "structured_outputs" in body and structured:
            return httpx.Response(200, json={"choices": [{"text": '{"probe": "bird-router-ok"}'}]})
        if "structured_outputs" not in body and any(k in body for k in router.STRUCTURED_KINDS):
            return httpx.Response(400, json={"error": "unknown field"})
        return httpx.Response(200, json={"choices": [{"text": "bonjour"}]})

    return httpx.MockTransport(handler), seen


@pytest.fixture(autouse=True)
def _router_cache():
    router._cache.clear()
    yield
    router._cache.clear()


def test_probe_picks_the_served_model_and_detects_structured_outputs():
    transport, seen = fake_vllm(models=("other/model", "adubrou/Bird-S-4B"))
    st = local.probe_vllm("http://127.0.0.1:8000", transport=transport)
    assert st.ok and st.model == "adubrou/Bird-S-4B" and st.structured == "structured_outputs"
    assert st.base_url == "http://127.0.0.1:8000/v1" and "/v1/models" in seen and "/v1/completions" in seen


def test_probe_without_structured_outputs_still_ok():
    router._cache.clear()
    transport, _ = fake_vllm(models=("my-bird",), structured=False)
    st = local.probe_vllm("http://127.0.0.1:8000/v1", transport=transport)
    assert st.ok and st.model == "my-bird" and st.structured == ""


def test_probe_explicit_model_must_be_served():
    transport, _ = fake_vllm(models=("a", "b"))
    assert (
        local.probe_vllm("http://127.0.0.1:8000/v1", model="b", transport=transport, check_structured=False).model
        == "b"
    )
    st = local.probe_vllm("http://127.0.0.1:8000/v1", model="c", transport=transport)
    assert not st.ok and st.status == "no_models" and st.models == ["a", "b"]
    assert local.pick_model([]) is None and local.pick_model(["x", "y"]) == "x"


def test_probe_down_and_unauthorized():
    def refuse(request):
        raise httpx.ConnectError("refused")

    st = local.probe_vllm("http://127.0.0.1:8000/v1", transport=httpx.MockTransport(refuse))
    assert not st.ok and st.status == "down"
    transport, _ = fake_vllm(status=401)
    assert local.probe_vllm("http://127.0.0.1:8000/v1", transport=transport).status == "unauthorized"
    bad = httpx.MockTransport(lambda r: httpx.Response(200, text="<html>"))
    assert local.probe_vllm("http://127.0.0.1:8000/v1", transport=bad).status == "error"


def test_vllm_command_is_loopback_and_has_no_secret():
    cmd = local.vllm_command()
    assert cmd == "vllm serve adubrou/Bird-S-4B --host 127.0.0.1 --port 8000"
    assert "key" not in cmd.lower() and "token" not in cmd.lower()


def test_pairing_secret_is_kept_with_owner_only_permissions(tmp_path):
    path = tmp_path / "bird" / "local.json"
    a = local.load_or_create_secret(path)
    assert local.secret_shape_ok(a) and local.load_or_create_secret(path) == a
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert json.loads(path.read_text()) == {"secret": a}
    b = local.load_or_create_secret(path, rotate=True)
    assert b != a and local.load_or_create_secret(path) == b
    assert [p.name for p in path.parent.iterdir()] == ["local.json"]  # no temporary file left


def test_a_secret_others_could_read_is_replaced(tmp_path):
    path = tmp_path / "local.json"
    path.write_text(json.dumps({"secret": SECRET}))
    path.chmod(0o644)  # readable by every account: it may be known
    got = local.load_or_create_secret(path)
    assert got != SECRET and stat.S_IMODE(path.stat().st_mode) == 0o600
    old = tmp_path / "old.json"  # an 8-character code of an earlier Bird local: replaced by a secret
    old.write_text(json.dumps({"code": "ABCD-EFGH"}))
    old.chmod(0o600)
    assert local.secret_shape_ok(local.load_or_create_secret(old))


def test_a_link_in_place_of_the_secret_file_is_not_followed(tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text(json.dumps({"secret": SECRET}))
    target.chmod(0o600)
    path = tmp_path / "local.json"
    path.symlink_to(target)
    got = local.load_or_create_secret(path)
    assert got != SECRET and not path.is_symlink()  # replaced by a file of its own (rename over the link)
    assert json.loads(target.read_text()) == {"secret": SECRET}  # the link's target is untouched


# ---------------------------------------------------------------- the command


def test_command_refuses_wide_origins_and_prints_the_vllm_command(capsys, monkeypatch):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("bird_local", Path(__file__).parents[1] / "scripts" / "bird_local.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(SystemExit):
        mod.parse_args(["--allow-origin", "*"])
    args = mod.parse_args([])
    assert args.origins == local.DEFAULT_ORIGINS and args.origins[0] == "https://www.askbird.io" and args.port == 8765 and args.vllm_url == "http://127.0.0.1:8000/v1"
    monkeypatch.setattr(
        local, "probe_vllm", lambda *a, **k: local.VllmStatus(False, "down", "http://127.0.0.1:8000/v1")
    )
    assert mod.main(["--no-browser"]) == 2
    out = capsys.readouterr().out
    assert "vllm serve adubrou/Bird-S-4B --host 127.0.0.1 --port 8000" in out and "Aucun serveur" in out


def test_command_output_never_crashes_on_a_cp1252_console():
    """Windows: a console or redirected output in cp1252 has no « ─ »; the banner is printed with replacements."""
    import importlib.util
    import io
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("bird_local", Path(__file__).parents[1] / "scripts" / "bird_local.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(UnicodeEncodeError):
        "─".encode("cp1252")
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252")
    mod.safe_console(out)
    print("─" * 4 + " → Réglages", file=out, flush=True)
    assert raw.getvalue().endswith("???? ? Réglages\n".encode("cp1252"))


def test_command_says_when_the_served_model_is_not_bird(capsys, monkeypatch):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("bird_local", Path(__file__).parents[1] / "scripts" / "bird_local.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ok = local.VllmStatus(True, "ok", "http://127.0.0.1:8000/v1", models=["meta/llama"], model="meta/llama")
    monkeypatch.setattr(local, "probe_vllm", lambda *a, **k: ok)
    monkeypatch.setattr(mod, "port_free", lambda port: False)  # stop before serving
    assert mod.main(["--no-browser"]) == 3
    assert "pas un modèle Bird" in capsys.readouterr().out
    assert mod.main(["--no-browser", "--model", "meta/llama"]) == 3  # chosen on purpose: no warning
    assert "pas un modèle Bird" not in capsys.readouterr().out


def load_command():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("bird_local", Path(__file__).parents[1] / "scripts" / "bird_local.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_an_origin_added_with_allow_origin_pairs_like_the_hosted_chat():
    """A dev server added with --allow-origin, like the hosted chat: the secret, never an exception."""
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT))
    dev = "http://localhost:3000"
    local.install(a, local.LocalConfig(SECRET, port=PORT, origins=local.clean_origins([HOSTED, dev])))
    c = TestClient(a, base_url=LOCAL_URL)
    assert chat(c, {"Origin": dev, "Sec-Fetch-Site": "same-site"}).status_code == 401
    assert chat(c, {"Origin": dev, "X-Bird-Pair": SECRET}).status_code == 200
    assert chat(c, {"Origin": HOSTED, "Sec-Fetch-Site": "cross-site"}).status_code == 401


def test_the_links_carry_the_secret_in_their_fragment_only():
    mod = load_command()
    args = mod.parse_args([])
    hosted, here = mod.links(args, SECRET)
    assert hosted == f"{HOSTED}/#bird-local=8765:{SECRET}" and here == f"{LOCAL_URL}/#pair={SECRET}"
    other = mod.parse_args(["--port", "9876"])
    assert mod.links(other, SECRET)[0] == f"http://127.0.0.1:9876/#pair={SECRET}"  # the hosted chat: port 8765 only


def test_link_never_makes_a_secret_of_its_own(capsys, monkeypatch, tmp_path):
    """``--link`` only reads: with no stored secret (the running Bird local could not write it), it never writes a
    new one that the running Bird local would not know. The link it prints then carries no secret (the page asks
    for it), and nothing is created."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    mod = load_command()
    assert mod.main(["--link"]) == 0
    line = capsys.readouterr().out.strip()
    assert line == f"{HOSTED}/#bird-local=8765" and not local.code_file().exists()
    assert mod.main(["--link", "--open-local"]) == 0
    assert capsys.readouterr().out.strip() == f"{LOCAL_URL}/"
    # a stored file others can read is not used, and not replaced either (Bird local replaces it when it starts)
    local.code_file().parent.mkdir(parents=True, exist_ok=True)
    local.code_file().write_text(json.dumps({"secret": SECRET}))
    local.code_file().chmod(0o644)
    assert mod.main(["--link"]) == 0
    assert SECRET not in capsys.readouterr().out and json.loads(local.code_file().read_text()) == {"secret": SECRET}


def test_link_prints_the_stored_secret_and_nothing_else(capsys, monkeypatch, tmp_path):
    """``bird_local.py --link``: what install.sh / install.ps1 open at the end, read from the 0600 file (never
    from bird.log): one line, no server started, no model checked."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    mod = load_command()
    monkeypatch.setattr(local, "probe_vllm", lambda *a, **k: pytest.fail("--link checks no model server"))
    secret = local.load_or_create_secret()  # what Bird local wrote when it started
    assert mod.main(["--link"]) == 0
    line = capsys.readouterr().out.strip()
    assert line == f"{HOSTED}/#bird-local=8765:{secret}"
    assert mod.main(["--link", "--open-local"]) == 0
    assert capsys.readouterr().out.strip() == f"{LOCAL_URL}/#pair={secret}"


def test_the_secret_never_goes_to_a_log_or_the_command_line(capsys, monkeypatch, tmp_path):
    """Started by the installer, the output goes to bird.log: the links are printed without their secret (the
    installer reads it with --link). There is no option to pass a secret on the command line."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    mod = load_command()
    with pytest.raises(SystemExit):
        mod.parse_args(["--pairing-code", SECRET])
    ok = local.VllmStatus(
        True, "ok", "http://127.0.0.1:8000/v1", models=["adubrou/Bird-S-4B"], model="adubrou/Bird-S-4B"
    )
    monkeypatch.setattr(local, "probe_vllm", lambda *a, **k: ok)
    monkeypatch.setattr(mod, "port_free", lambda port: True)
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    assert mod.main(["--no-browser", "--skip-structured-check"]) == 0  # stdout is not a terminal here
    out = capsys.readouterr().out
    secret = local.load_or_create_secret()
    assert secret not in out and "#bird-local=8765" in out and "--link" in out
