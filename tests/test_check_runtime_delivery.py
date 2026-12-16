"""No VM, no user account, no network. Exercise the real HTTP adapters with synthetic replies."""

import json
import re
from types import SimpleNamespace

import httpx
import pytest

from scripts import check_runtime_delivery as probe
from tests.test_pagecheck import SHOTS


def public(version="v1", **model):
    return {"version": version, "model_state": "ready",
            "models": [{"id": "bird-35b", "default": True, "available": True, **model}]}


@pytest.fixture
def vm(monkeypatch):
    state = SimpleNamespace(cleaned=0, ready=True, pooled=False, cleanup_failure=False)
    monkeypatch.setenv(probe.railway.TOKEN_VAR, "synthetic")
    monkeypatch.setenv(probe.railway.CHECKPOINT_VAR, "snapshot")

    class Driver:
        created = "test-vm"

        def __init__(self, *args, checkpoint, **kwargs):
            assert checkpoint == "snapshot"

        def cleanup(self):
            state.cleaned += 1
            if state.cleanup_failure:
                raise RuntimeError("private URL and token")

    class Manager:
        def __init__(self, db, driver, key, *, pool, **kwargs):
            assert pool == 0 and isinstance(db, probe.store.MemoryStore)

        def ensure(self, *args):
            return SimpleNamespace(ready=state.ready, packages=False, pooled=state.pooled,
                                   url="https://test-vm.invalid", token="temporary")

    monkeypatch.setattr(probe, "Disposable", Driver)
    monkeypatch.setattr(probe.lifecycle, "Manager", Manager)
    monkeypatch.setattr(probe.pagecheck, "_HEALTH", {})
    return state


def campaign(fault="", check=probe.check):
    versions = [public(), public("v2" if fault == "changed" else "v1")]
    if fault == "down_after":
        versions[1] = public(available=False)
    if fault == "http_after":
        versions[1] = None
    sessions, actions = set(), []
    marker = None

    def dispatch(request):
        nonlocal marker
        path = request.url.path
        if request.url.host == "bird.invalid":
            assert path == "/api/health" and request.method == "GET" and "authorization" not in request.headers
            response = versions.pop(0)
            if response is None:
                return httpx.Response(503, text="private provider details")
            return httpx.Response(200, json=response)
        assert request.url.host == "test-vm.invalid"
        if path == "/healthz":
            return httpx.Response(200, json={"ready": True, "ok": True, "browser": True, "sessions": "separated",
                "packages": ["npm"] if fault == "packages" else [],
                "network": "open" if fault == "isolation" else "isolated", "background": {"max": 1},
                "bird_relay": probe.atelier_turn.relay_gate.VERSION})
        assert request.headers["authorization"] == "Bearer temporary"
        body = json.loads(request.content)
        sessions.add(body["session"])
        actions.append(path)
        if path == "/v1/exec":
            if fault == "quota":
                return httpx.Response(429, json={"error": "session_quota"})
            if body.get("kind") == "shell":
                assert "5300" in body["code"] and "ATELIER_REGION" in body["code"]
                n = len(actions) - 2
                assert body["code"].endswith(f"echo {n}")
                receipt = "5300-centre\n" * (n if fault == "double_setup" else 1)
                return httpx.Response(200, json={"ok": True, "exit_code": 0, "stdout": receipt + str(n)})
            if marker is None:
                marker = re.search(r"BirdRuntime[0-9a-f]+", body["code"]).group()
            elif fault == "lost":
                marker = ""
            return httpx.Response(200, json={"ok": True, "exit_code": 0, "stdout": marker})
        assert path == "/v1/check-page" and body["widths"] == [360, 1280]
        files = {f["name"]: f["text"] for f in body["doc"]["code"]["files"]}
        assert set(files) == {"index.html", "script.js", "style.css"}
        assert "--probe" in files["style.css"] and "script.js" in files["index.html"]
        data = {"ok": True, "rendered": True, "widths": {w: {"overflow_px": 0, "rendered": True} for w in (360, 1280)}}
        if "accept" in body:
            assert "--probe" in files["script.js"]
            assert body["shots"] == [360, 1280] and body["after_shot"] and "@media" not in files["style.css"]
            data["timed_out"] = False
            data["shots"] = [dict(s) for s in SHOTS[:2]]
            if fault != "no_after":
                source = SHOTS[1] if fault == "duplicate" else SHOTS[2]
                data["shots"].append(dict(source, width=1280, scheme="light", phase="after"))
            data["accept"] = [
                {"name": "before", "ran": True, "pass": True},
                {"name": "after", "ran": True, "pass": True,
                 "facts": {"text_changed": True, "mobile": fault != "mobile", "last_step": fault != "inert",
                           "pixels_changed": fault != "unchanged"}},
            ]
            if fault == "width":
                del data["widths"][360]
        else:
            assert marker in files["script.js"]
            assert body["shots"] == [360, 1280] and "<h1>Chambord</h1><p>" in files["index.html"]
            assert "@media (max-width: 500px)" in files["style.css"]
            overlap = {"kind": "overlap", "tag": "h1", "other": "p", "x": 12, "y": 12, "px": 16}
            if fault != "no_layout":
                data["widths"][360]["layout"] = [{**overlap, "other": "li" if fault == "wrong_pair" else "p"}]
            if fault == "desktop_overlap":
                data["widths"][1280]["layout"] = [overlap]
            if fault == "control_timeout":
                data["timed_out"] = True
            data["shots"] = [dict(s) for s in SHOTS]
            if fault == "dark_only":
                data["shots"].pop(0)
            if fault == "broken_capture":
                data["shots"][1]["jpeg"] = data["shots"][1]["jpeg"][:32]
            data["errors"] = [{"text": "wrong" if fault == "other_error" else "Error: " + marker}]
            if fault == "false_green":
                data["errors"] = []
        return httpx.Response(200, json=data)

    with httpx.Client(transport=httpx.MockTransport(dispatch), base_url="https://bird.invalid") as client:
        result = check(client, client, "bird-35b")
    assert not versions and len(sessions) == 1
    assert actions == ["/v1/exec"] * 4 + ["/v1/check-page"] * 2
    return result


@pytest.mark.parametrize(("fault", "reason"), [("down_after", "default_unavailable"),
                                              ("http_after", "HTTPStatusError"), ("changed", "release_changed")])
def test_public_failure_after_verified_cleanup_still_fails_without_repeating_vm(vm, monkeypatch, capsys, fault, reason):
    monkeypatch.setattr(probe, "check", lambda *args: campaign(fault))
    assert probe.main(["--production", "--live-one"]) == 1
    assert vm.cleaned == 1
    assert json.loads(capsys.readouterr().out) == {"ok": False, "reason": reason, "stage": "health_after",
                                                   "private_vm": "tested_and_removed"}


def test_requires_both_browser_results_and_vm_cleanup(vm):
    result = campaign()
    assert result["setup"] == "once"
    assert result["after_capture"] is True
    assert result["widths"] == [360, 1280] and result["javascript_control"] == "detected"
    assert result["capture_widths"] == [360, 1280] and result["layout_control"] == "mobile_overlap_detected"
    assert result["profile"] == "bird-35b" and vm.cleaned == 1


@pytest.mark.parametrize(("fault", "reason"), [
    ("no_after", "after_screenshot_missing"), ("duplicate", "after_screenshot_missing"),
    ("unchanged", "after_screenshot_missing"),
    ("no_layout", "layout_control_missing"), ("wrong_pair", "layout_control_missing"),
    ("desktop_overlap", "layout_control_missing"), ("control_timeout", "control_incomplete"),
    ("dark_only", "screenshot_control_missing"), ("broken_capture", "screenshot_control_missing"),
    ("false_green", "javascript_control_missing"),
])
def test_joint_control_requires_each_independent_signal_and_cleanup(vm, fault, reason):
    with pytest.raises(probe.Failed, match=reason):
        campaign(fault)
    assert vm.cleaned == 1


@pytest.mark.parametrize("fault", ["lost", "double_setup", "isolation", "width", "inert", "mobile", "other_error", "false_green",
                                   "quota", "changed", "pooled", "unavailable", "cleanup", "packages"])
def test_fail_closed_even_if_one_stage_was_green(vm, fault):
    vm.ready = fault != "unavailable"
    vm.pooled = fault == "pooled"
    vm.cleanup_failure = fault == "cleanup"
    with pytest.raises((probe.Failed, probe.runner.RunnerError, RuntimeError)):
        campaign(fault)
    assert vm.cleaned == 1


@pytest.mark.parametrize("body", [public(default=False), public(available=False), public(id="other"),
                                  {**public(), "models": public()["models"] * 2}])
def test_check_profile_before_claiming_vm(vm, body):
    with httpx.Client(base_url="https://bird.invalid",
                      transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))) as site:
        with pytest.raises(probe.Failed):
            probe.check(site, None, "bird-35b")
    assert not vm.cleaned


def test_missing_config_or_driver_error_cannot_pass_or_expose_provider_details(vm, monkeypatch, capsys):
    monkeypatch.delenv(probe.railway.CHECKPOINT_VAR)
    with pytest.raises(probe.Failed, match="missing_vm_configuration"):
        campaign()
    assert not vm.cleaned

    def error(*args):
        raise RuntimeError("temporary private URL and token")

    monkeypatch.setattr(probe, "check", error)
    assert probe.main(["--production", "--live-one"]) == 1
    assert json.loads(capsys.readouterr().out) == {"ok": False, "reason": "RuntimeError"}
