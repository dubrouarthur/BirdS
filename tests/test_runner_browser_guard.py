"""Use the actual runner and its request handler, substituting only the browser process."""

import io
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests import test_runner

machine = test_runner.machine
SESSION = "session-not-in-logs"
SECRET = "private-source-and-label"


def request_body(label):
    return {"session": SESSION, "frame": {"html": label, "csp": ""},
            "doc": {"code": {"files": [{"name": "index.html", "text": label}]}}, "shots": [360],
            "accept": [{"name": label, "steps": []}, {"name": label, "steps": [{"do": "click", "target": label}]},
                       {"name": label, "steps": [{"do": "press", "key": "Enter"}]}]}


def post(machine, body, *, token=None, route="/v1/check-page"):
    """Drive the stdlib handler in memory, including the status and the access log."""
    handler = machine.Handler.__new__(machine.Handler)
    handler.request_version, handler.command, handler.path = "HTTP/1.1", "POST", route
    handler.requestline = f"POST {route} HTTP/1.1"
    encoded = json.dumps(body).encode()
    handler.rfile, handler.wfile = io.BytesIO(encoded), io.BytesIO()
    handler.headers = {"Content-Length": str(len(encoded)), "Authorization": "Bearer " + (token or machine.TOKEN)}
    handler.do_POST()
    head, raw = handler.wfile.getvalue().split(b"\r\n\r\n")
    return int(head.split()[1]), json.loads(raw)


@pytest.fixture
def browser(machine, monkeypatch):
    monkeypatch.setattr(machine, "BROWSER", True)
    monkeypatch.setattr(machine, "LOOK", True)
    monkeypatch.setattr(machine, "REFUSE", False)
    monkeypatch.setattr(machine, "TOKEN", "runner-token-hidden")
    return machine


def invoke(machine, kind, session=SESSION, label=SECRET):
    if kind == "check":
        return machine.check_page(session, machine.check_request(request_body(label)))
    return machine.look_site(session, machine.look_request({"html": label}))


def simulate(machine, monkeypatch, *, while_running=None):
    calls = []

    def execute(session, kind, path, timeout):
        d = machine.session_dir(session)
        spec = json.loads((d / path).read_text())
        data = spec["frame"]["html"] if kind == "check" else spec["html"]
        calls.append((kind, data))
        temp = d / ".bird_check_tmp"
        temp.mkdir(exist_ok=True)
        (temp / "state").write_text(data)
        if kind == "check":
            (d / machine.CHECK_IMAGES).write_text(json.dumps({"shots": [{"jpeg": data}]}))
            out = {"ok": True, "rendered": True}
        else:
            (d / machine.LOOK_OUTPUT).write_text(json.dumps({"ok": True, "shots": [{"jpeg": data}]}))
            out = {"file": True}
        if while_running:
            while_running(session, data)
        return {"ok": True, "stdout": json.dumps(out), "duration_ms": 8, "timed_out": False}

    monkeypatch.setattr(machine, "execute", execute)
    return calls


@pytest.mark.parametrize("first,second", [("check", "check"), ("look", "look"), ("check", "look"), ("look", "check")])
def test_overlapping_browser_jobs_do_not_steal_inputs_or_results(browser, monkeypatch, first, second):
    active, release = threading.Event(), threading.Event()

    def hold(session, data):
        if session == SESSION and data == SECRET:
            active.set()
            assert release.wait(5)

    calls = simulate(browser, monkeypatch, while_running=hold)
    d = browser.session_dir(SESSION)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first_reply = pool.submit(invoke, browser, first)
        try:
            assert active.wait(5)
            refused = pool.submit(invoke, browser, second, SESSION, "second").result(2)
            assert not refused["ok"] and refused["error"] == "busy"
            assert len(browser.usage(d.name)["checks"]) == 1
            assert (d / ".bird_check_tmp/state").read_text() == SECRET
            assert SECRET in (d / (browser.CHECK_INPUT if first == "check" else browser.LOOK_INPUT)).read_text()
            other = pool.submit(invoke, browser, second, "another", "independent").result(2)
            assert other["ok"] and other["shots"] == [{"jpeg": "independent"}]
            # Test janitor during result collection, after execute() has already freed its own slot.
            browser._expire_sessions(time.time() + browser.SESSION_TTL + 60)
            assert d.exists()
        finally:
            release.set()
        result = first_reply.result(3)
    assert result["ok"] and result["shots"] == [{"jpeg": SECRET}]
    assert calls == [(first, SECRET), (second, "independent")]
    assert not list(d.glob(".bird_*"))
    assert invoke(browser, second)["ok"]


@pytest.mark.parametrize("kind", ["check", "look"])
@pytest.mark.parametrize("failure", ["write", "launch", "quota", "timed_out"])
def test_failed_job_releases_guard_and_removes_all_staging_files(browser, monkeypatch, kind, failure):
    d = browser.session_dir(SESSION)
    (d / "index.html").write_text("unchanged")
    write = browser._write
    calls = simulate(browser, monkeypatch)
    with monkeypatch.context() as broken:
        if failure == "write":
            def partial(*args):
                write(*args)
                raise OSError("write failed")
            broken.setattr(browser, "_write", partial)
        else:
            def failed(*args):
                if failure == "launch":
                    raise OSError("cannot launch")
                if failure == "quota":
                    return {"ok": False, "error": "session_quota"}
                return {"ok": True, "timed_out": True, "stdout": '{"ok":true,"timed_out":false}'}
            broken.setattr(browser, "execute", failed)
        if failure in ("write", "launch"):
            with pytest.raises(OSError):
                invoke(browser, kind)
        else:
            partial_result = invoke(browser, kind)
            if failure == "quota":
                assert partial_result["error"] == "session_quota"
            else:
                assert partial_result["timed_out"] is True
    assert not list(d.glob(".bird_*")) and (d / "index.html").read_text() == "unchanged"
    assert invoke(browser, kind)["ok"] and calls == [(kind, SECRET)]


def test_browser_rate_limit_is_shared_and_expires_normally(browser, monkeypatch):
    calls = simulate(browser, monkeypatch)
    monkeypatch.setattr(browser, "CHECK_RATE", 1)
    assert invoke(browser, "look")["ok"]
    assert invoke(browser, "check")["error"] == "busy"
    browser.usage(browser.session_dir(SESSION).name)["checks"][0] -= 61
    assert invoke(browser, "check")["ok"]
    assert calls == [("look", SECRET), ("check", SECRET)]


def metric(capsys):
    line, = capsys.readouterr().err.splitlines()
    for hidden in (SESSION, SECRET, "runner-token-hidden"):
        assert hidden not in line
    item = json.loads(line)
    assert item.pop("event") == "check_page"
    assert 0 <= item.pop("ms") < 60000
    return item


def test_one_private_aggregate_per_check_request(browser, monkeypatch, capsys):
    def execute(*args):
        result = {"ok": True, "widths": {"360": {"rendered": True}, "1280": {"error": SECRET}},
                  "clicks": {"tried": 4, "clicked": 2, "errors": 1}, "errors_total": 3,
                  "errors": [{"text": SECRET}], "timed_out": False,
                  "accept": [{"ran": True}, {"name": SECRET, "ran": True, "pass": False},
                             {"ran": False, "timeout": True, "why": SECRET}]}
        return {"ok": True, "stdout": json.dumps(result), "timed_out": False}
    monkeypatch.setattr(browser, "execute", execute)
    status, data = post(browser, request_body(SECRET))
    assert status == 200 and data["errors"][0]["text"] == SECRET
    assert metric(capsys) == {"status": 200, "widths": 1, "timeout": True, "action_checks": 1, "clicks": 2, "js_errors": 3}


@pytest.mark.parametrize("case,status", [("auth", 401), ("bad_request", 400), ("no_browser", 503), ("busy", 429),
                                         ("timeout", 200), ("malformed", 200), ("exception", 500)])
def test_no_identifiers_or_page_data_in_telemetry_even_on_failures(browser, monkeypatch, capsys, case, status):
    def execute(*args):
        if case == "exception":
            raise OSError(SECRET)
        if case == "malformed":
            return {"ok": True, "stdout": json.dumps({"ok": True, "widths": [SECRET], "errors_total": SECRET,
                                                      "clicks": {"clicked": SECRET}, "accept": SECRET})}
        return {"ok": True, "timed_out": True, "stdout": ""}
    monkeypatch.setattr(browser, "execute", execute)
    monkeypatch.setattr(browser, "BROWSER", case != "no_browser")
    if case == "busy":
        monkeypatch.setattr(browser, "CHECK_RATE", 0)
    body = {} if case == "bad_request" else request_body(SECRET)
    assert post(browser, body, token=SECRET if case == "auth" else None)[0] == status
    assert metric(capsys) == {"status": status, "widths": 0, "timeout": case == "timeout", "action_checks": 0,
                              "clicks": 0, "js_errors": 0}


def test_http_busy_is_explicit_and_never_replays_browser_actions(browser, monkeypatch, capsys):
    active, release = threading.Event(), threading.Event()

    def hold(session, data):
        if data == SECRET:
            active.set()
            assert release.wait(5)

    calls = simulate(browser, monkeypatch, while_running=hold)
    with ThreadPoolExecutor(max_workers=2) as pool:
        running = pool.submit(post, browser, request_body(SECRET))
        try:
            assert active.wait(5)
            status, refused = pool.submit(post, browser, request_body("competing")).result(2)
            assert status == 429 and refused["error"] == "busy"
            assert metric(capsys)["status"] == 429
        finally:
            release.set()
        status, success = running.result(3)
    assert status == 200 and success["shots"] == [{"jpeg": SECRET}]
    assert metric(capsys)["status"] == 200
    assert calls == [("check", SECRET)]


def test_a_dropped_connection_does_not_duplicate_the_event(browser, monkeypatch, capsys):
    calls = simulate(browser, monkeypatch)
    original = browser.Handler.send_response

    def send(self, status):
        original(self, status)
        if status == 200:
            raise BrokenPipeError

    monkeypatch.setattr(browser.Handler, "send_response", send)
    assert post(browser, request_body(SECRET))[0] == 200
    assert metric(capsys)["status"] == 200
    assert calls == [("check", SECRET)]
