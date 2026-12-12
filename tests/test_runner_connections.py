"""A local keep-alive gateway, like the HTTPS frontend in front of the runner."""

import base64
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import httpx
import pytest

from birds.harness import runner


class Gateway(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.reply({})

    def do_POST(self):
        self.reply(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

    def reply(self, body):
        session = body.get("session")
        self.server.calls.append((self.client_address, self.path, session, self.headers.get("Authorization"),
                                  self.headers.get("Cookie")))
        if session == "interrupted":  # body accepted, response lost
            self.close_connection = True
            return
        out = {"ok": True, "session": session}
        if self.path == "/v1/file":
            out["data"] = base64.b64encode(str(len(self.server.calls)).encode()).decode()
        data = json.dumps(out).encode()
        self.send_response(307 if session == "redirect" else 200)
        if session == "redirect":
            self.send_header("Location", "/unexpected")
        self.send_header("Set-Cookie", "runner=private; Path=/")
        if body.get("stream"):
            self.send_header("Content-Type", "application/x-ndjson")
            data = b'{"stream":"stdout","text":"ok"}\n' + data + b"\n"
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def gateway(monkeypatch):
    # Leave unrelated clients alone if the rest of the suite has already contacted its own runner.
    monkeypatch.setattr(runner, "_HTTP", None)
    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server:
        server.calls = []
        server.url = f"http://127.0.0.1:{server.server_port}"
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        try:
            yield server
        finally:
            runner._close_client()
            server.shutdown()
            worker.join()


def cfg(url, token):
    return SimpleNamespace(runner_url=url, runner_token=token)


def test_revision_reuses_connection_without_credentials_cookies_or_cached_reads(gateway):
    first, second = cfg(gateway.url, "first"), cfg(gateway.url, "second")
    output = []
    runner.put_file(first, "one", "doc.txt", b"sample")
    assert runner.execute(first, "pass", session="one")["session"] == "one"
    assert runner.get_file(first, "one", "doc.txt") == b"3"
    assert runner.execute(second, "pass", session="two", on_output=output.append)["session"] == "two"
    assert output == [{"stream": "stdout", "text": "ok"}]
    assert runner.get_file(second, "two", "doc.txt") == b"5"
    assert runner.get_file(first, "one", "doc.txt") == b"6"
    assert runner.health(second)["ok"]
    assert len({address for address, *_ in gateway.calls}) == 1
    assert [auth for _, _, _, auth, _ in gateway.calls] == ["Bearer first"] * 3 + ["Bearer second"] * 2 + [
        "Bearer first", None
    ]
    assert not any(cookie for *_, cookie in gateway.calls)
    pool = runner._client()
    assert not pool.cookies and "authorization" not in pool.headers
    runner._close_client()
    assert pool.is_closed and runner._client() is not pool


def test_parallel_turns_do_not_share_request_state(gateway):
    def read(session):
        return runner.background(cfg(gateway.url, session), session, "list")["session"]

    sessions = [f"chat-{i}" for i in range(24)]
    with ThreadPoolExecutor(max_workers=4) as threads:
        assert list(threads.map(read, sessions)) == sessions
    assert len(gateway.calls) == len(sessions)
    assert all(auth == f"Bearer {session}" and cookie is None for _, _, session, auth, cookie in gateway.calls)


def test_no_redirect_or_replay_after_delivery(gateway):
    settings = cfg(gateway.url, "test")
    assert runner.health(settings)["ok"]
    with pytest.raises(runner.RunnerError):
        runner.put_file(settings, "redirect", "doc.txt", b"test")
    with pytest.raises(runner.RunnerDown):
        runner.execute(settings, "pass", session="interrupted")
    assert [route for _, route, *_ in gateway.calls] == ["/healthz", "/v1/files", "/v1/exec"]


@pytest.mark.parametrize("status", [502, 503, 504])
def test_ambiguous_gateway_failure_does_not_repeat_writes_or_own_injected_transport(monkeypatch, status):
    paths = []

    def failed(request):
        paths.append(request.url.path)
        return httpx.Response(status, text="gateway timeout")

    monkeypatch.setattr(runner, "_sleep", lambda _: pytest.fail("unexpected retry"))
    monkeypatch.setattr(runner, "_client", lambda: pytest.fail("an injected client must bypass the shared pool"))
    settings = cfg("https://runner.invalid", "test")
    with httpx.Client(transport=httpx.MockTransport(failed)) as client:
        with pytest.raises(runner.RunnerError):
            runner.put_file(settings, "one", "doc.txt", b"sample", client=client)
        with pytest.raises(runner.RunnerError):
            runner.execute(settings, "pass", session="one", client=client)
        with pytest.raises(runner.RunnerError):
            runner.background(settings, "one", "start", code="pass", client=client)
        assert not client.is_closed
    assert paths == ["/v1/files", "/v1/exec", "/v1/bg"]

def test_python_then_shell_then_native_office_share_only_the_connection(gateway, tmp_path):
    from birds.harness.config import Config, Context
    from birds.harness.tools.actions import runner_run

    def turn(key):
        config = Config(workspace=tmp_path, audit_file=None, runner_url=gateway.url, runner_token=key, cache_salt=key)
        return Context(config=config, http=None)

    a, b = turn("first"), turn("second")
    runner_run(a, "print(42)")
    runner_run(b, "echo hello", kind="shell")
    runner.get_file(a.config, runner.session_of(a.config, a), "report.xlsx")
    assert len({addr for addr, *_ in gateway.calls}) == 1
    assert [(path, token, cookie) for _, path, _, token, cookie in gateway.calls] == [
        ("/v1/exec", "Bearer first", None), ("/v1/exec", "Bearer second", None),
        ("/v1/file", "Bearer first", None)]
    first, second, last = (call[2] for call in gateway.calls)
    assert first == last and first != second
