"""Offline route checks. All credentials are synthetic and all requests are intercepted."""
import httpx
import pytest

from birds import standalone as runner

ROUTER = "https://router.huggingface.co/v1"
CUSTOM = "https://provider.invalid/api/v1"
METER = "http://127.0.0.1:8787/v1"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("BIRD_API_KEY", raising=False)
    monkeypatch.setattr(httpx.Client, "send", lambda *_a, **_kw: pytest.fail("No network allowed"))
    monkeypatch.setattr(runner.Project, "rpc", lambda *_a, **_kw: pytest.fail("No worker allowed"))


@pytest.mark.parametrize(("route", "hf", "dedicated", "expected", "base"), [
    (ROUTER, "model-test", "custom-test", "model-test", ROUTER),
    (ROUTER+"/", "model-test", "", "model-test", ROUTER),
    ("https://ROUTER.HUGGINGFACE.CO:443/v1/", "model-test", "custom-test", "model-test", ROUTER),
    (ROUTER, "  ", "legacy-test", "legacy-test", ROUTER),
    (CUSTOM, "model-test", "  custom-test ", "custom-test", CUSTOM),
    (CUSTOM+"/", "", "custom-test", "custom-test", CUSTOM),
    (METER, "", "meter-test", "meter-test", METER),
])
def test_route_and_header(monkeypatch, capsys, route, hf, dedicated, expected, base):
    monkeypatch.setenv("HF_TOKEN", hf)
    monkeypatch.setenv("BIRD_API_KEY", dedicated)
    requests = []

    def send(self, request, **kwargs):
        assert self.trust_env is False
        assert self.follow_redirects is False
        requests.append((str(request.url), request.headers["authorization"]))
        return httpx.Response(200, request=request, json={"result": "ok"})

    def fake_session(task, *, transport, **kwargs):
        assert transport({"test": True}, 3) == {"result": "ok"}
        return {"stop": "answer", "answer": "done", "outstanding": ""}

    monkeypatch.setattr(httpx.Client, "send", send)
    monkeypatch.setattr(runner, "session", fake_session)
    mode = ["--isolated"] if route == METER else ["--container", "box"]
    assert runner.main([*mode, "--base-url", route, "test"]) == 0
    assert requests == [(base+"/chat/completions", "Bearer "+expected)]
    streams = capsys.readouterr()
    assert expected not in streams.out + streams.err


@pytest.mark.parametrize("route", [
    CUSTOM, "https://router.huggingface.co.provider.invalid/v1", "https://router.huggingface.co:8443/v1",
    "https://router.huggingface.co./v1", "https://router.huggingface.co/other", "http://router.huggingface.co/v1",
])
def test_hf_token_never_falls_back_to_another_route(monkeypatch, route):
    monkeypatch.setenv("HF_TOKEN", "model-test")
    with pytest.raises(ValueError):
        runner._resolve_auth(route, isolated=False)


@pytest.mark.parametrize(("route", "hf", "key", "isolated"), [
    (ROUTER, "  ", "\t", False),
    (ROUTER, "model-test\nx", "custom-test", False),
    (ROUTER, "", "meter-test", True),
    (CUSTOM, "model-test", "model-test ", False),
    (CUSTOM, "model-test", " ", False),
    (CUSTOM, "", "custom-test\nx", False),
    (METER, "", "custom-test", False),
    (METER, "model-test", "meter-test", True),
    (METER, "", "hf_dummy", True),
    (METER, "", "", True),
    ("https://model-test@provider.invalid/v1", "model-test", "custom-test", False),
    (CUSTOM+"?token=model-test", "", "custom-test", False),
    (CUSTOM+"#model-test", "", "custom-test", False),
    ("https://provider.invalid:broken/v1", "", "custom-test", False),
    ("file:///v1", "", "meter-test", True),
])
def test_invalid_credentials_do_not_open_a_worker_or_leak(monkeypatch, capsys, route, hf, key, isolated):
    monkeypatch.setenv("HF_TOKEN", hf)
    monkeypatch.setenv("BIRD_API_KEY", key)
    mode = ["--isolated"] if isolated else ["--container", "box"]
    with pytest.raises(SystemExit) as exc:
        runner.main([*mode, "--base-url", route, "test"])
    assert exc.value.code == 2
    streams = capsys.readouterr()
    for secret in ("model-test", "custom-test", "meter-test", "hf_dummy"):
        assert secret not in streams.out + streams.err
