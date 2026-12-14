"""Exercise the installed CLI's model protocol, harness, document tools and privacy with local fixtures."""
from __future__ import annotations

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from birds import agent_cli


def answer(content=None, *, tool=None, args=None):
    msg = {"role": "assistant", "content": content}
    if tool:
        msg["tool_calls"] = [{"type": "function", "id": "t1",
                              "function": {"name": tool, "arguments": json.dumps(args)}}]
    return {"choices": [{"message": msg, "finish_reason": "tool_calls" if tool else "stop"}],
            "usage": {"prompt_tokens": 400, "completion_tokens": 75}}


@pytest.fixture(autouse=True)
def isolate_credentials(monkeypatch):
    monkeypatch.delenv("BIRD_AGENT_KEY", raising=False)
    monkeypatch.delenv("BIRD_AGENT_KEY_URL", raising=False)
    monkeypatch.setenv("BIRD_API_KEY", "never-forward-hosted-credentials")
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HF_TOKEN_URL", raising=False)


HF_REPO = "Qwen/Qwen3-Coder-480B-A35B-Instruct"
HF_ROUTE = HF_REPO + ":deepinfra"
HF_FLAGS = ["--provider", "hf", "--model", HF_ROUTE]


@pytest.fixture
def hf_router(monkeypatch, tmp_path):
    """Intercept the HTTP transport, including discovery, even if a test accidentally selects another host."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HF_TOKEN", "hf_synthetic")
    monkeypatch.setenv("BIRD_AGENT_KEY", "never-use-bird")
    monkeypatch.setenv("HF_ENDPOINT", "https://ignored.invalid")
    provider = {"provider": "deepinfra", "status": "live", "supports_tools": True, "context_length": 16384,
                "max_completion_tokens": 4096, "url": "https://ignored.invalid"}
    router = SimpleNamespace(provider=provider, calls=[], replies=[], catalogue_status=200)

    def handle(self, request):
        body = json.loads(request.content) if request.content else None
        router.calls.append((request.method, body))
        origin = "https://router.huggingface.co/v1"
        if request.method == "GET":
            assert str(request.url) == origin + "/models"
            assert "authorization" not in request.headers
            data = [{"id": HF_REPO, "providers": [provider, {"provider": "stale", "status": "offline"}]}]
            status, reply = router.catalogue_status, {"data": data}
        else:
            assert str(request.url) == origin + "/chat/completions" and request.method == "POST"
            assert request.headers["authorization"] == "Bearer hf_synthetic"
            assert body["model"] == HF_ROUTE and not body["stream"]
            assert "hf_synthetic" not in str(body) and "never-use-bird" not in str(body)
            assert router.replies, "unexpected generation"
            status, reply = router.replies.pop(0)
        headers = {"Location": "https://elsewhere.invalid/secret"} if status == 307 else {}
        return agent_cli.httpx.Response(status, json=reply, headers=headers)

    monkeypatch.setattr(agent_cli.httpx.HTTPTransport, "handle_request", handle)
    return router


def test_hf_read_only_catalogue_never_uses_credentials(hf_router, monkeypatch, capsys):
    monkeypatch.setattr(agent_cli, "_credential", lambda *_: pytest.fail("credential lookup"))
    assert agent_cli.main(["models", "--provider", "hf"]) == 0
    assert capsys.readouterr().out.splitlines() == [HF_ROUTE]
    assert agent_cli.main(["doctor", *HF_FLAGS]) == 0
    out = capsys.readouterr().out
    assert "16384" in out and "advertised" in out and HF_ROUTE in out
    assert agent_cli.main(["doctor", *HF_FLAGS, "--check-tools"]) == 1
    assert hf_router.calls == [("GET", None)] * 2


@pytest.mark.parametrize("command", ["run", "chat"])
def test_hf_dry_run_needs_no_network_token_or_input(command, hf_router, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(agent_cli, "_credential", lambda *_: pytest.fail("credential lookup"))
    monkeypatch.setattr(agent_cli.httpx, "Client", lambda **_: pytest.fail("network"))
    monkeypatch.setattr(agent_cli.tempfile, "TemporaryDirectory", lambda **_: pytest.fail("workspace"))
    src = tmp_path / "calcul.py"
    src.write_text("hidden-content")
    monkeypatch.setattr(agent_cli.Path, "open", lambda *a, **k: pytest.fail("content read"))
    assert agent_cli.main([command, *HF_FLAGS, "--dry-run", "--file", src.name, "--tools", "read"]) == 0
    out = capsys.readouterr().out
    assert "router.huggingface.co" in out and HF_ROUTE in out and "Tools · read" in out
    assert "hidden-content" not in out and "hf_synthetic" not in out and not hf_router.calls


@pytest.mark.parametrize("options", [
    ["--provider", "hf"], ["--provider", "hf", "--model", HF_REPO],
    ["--provider", "hf", "--model", HF_REPO + ":fastest"], [*HF_FLAGS, "--local-only"],
    [*HF_FLAGS, "--base-url", "https://router.huggingface.co.example.org/v1"],
    [*HF_FLAGS, "--key-env", "BIRD_AGENT_KEY"],
    ["--base-url", "https://example.org/v1", "--key-env", "HF_TOKEN"],
    ["--base-url", "https://router.huggingface.co/tenant/v1", "--key-env", "hf_token"],
])
def test_hf_requires_an_explicit_destination_and_route(hf_router, options, capsys):
    assert agent_cli.main(["run", *options, "private"]) == 1
    assert not hf_router.calls
    captured = capsys.readouterr()
    assert "hf_synthetic" not in captured.err + captured.out


def test_hf_no_ambient_key_or_attachment_opt_in(hf_router, monkeypatch):
    monkeypatch.delenv("HF_TOKEN")
    assert agent_cli.main(["run", *HF_FLAGS, "private"]) == 1
    with pytest.raises(SystemExit) as exc:
        agent_cli.main(["run", *HF_FLAGS, "--file", "document.txt", "question"])
    assert exc.value.code == 2 and not hf_router.calls


def test_hf_text_only_by_default_does_not_send_tools(hf_router, capsys):
    hf_router.replies.append((200, {"model": HF_REPO, **answer("Bonjour.")}))
    assert agent_cli.main(["run", *HF_FLAGS, "Bonjour"]) == 0
    assert [m for m, _ in hf_router.calls] == ["GET", "POST"]
    assert "tools" not in hf_router.calls[-1][1]
    assert "Bonjour." in capsys.readouterr().out


def test_hf_proxy_only_for_anonymous_discovery(hf_router, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    transport = agent_cli.httpx.HTTPTransport
    original = transport.handle_request
    policies = []

    def observe(self, request):
        policies.append((request.method, type(self._pool).__name__))
        return original(self, request)

    monkeypatch.setattr(transport, "handle_request", observe)
    hf_router.replies.append((200, {"model": HF_REPO, **answer("Bonjour.")}))
    assert agent_cli.main(["run", *HF_FLAGS, "Bonjour"]) == 0
    assert policies == [("GET", "HTTPProxy"), ("POST", "ConnectionPool")]


@pytest.mark.parametrize("options", [["--tools", "read"], ["--context", "65536"], ["--max-tokens", "4097"]])
def test_hf_refuses_unsupported_capabilities_before_inference(hf_router, options):
    hf_router.provider["supports_tools"] = False
    assert agent_cli.main(["run", *HF_FLAGS, *options, "private"]) == 1
    assert hf_router.calls == [("GET", None)]


def test_hf_only_reads_the_named_source_and_never_executes_or_edits_it(hf_router, tmp_path, capsys):
    src = tmp_path / "calcul.py"
    code = "raise AssertionError('example-marker')\n"
    src.write_text(code)
    (tmp_path / "omit.py").write_text("another-marker")
    hf_router.replies += [(200, {"model": HF_REPO, **answer(tool="read_file", args={"path": src.name})}),
                          (200, {"model": HF_ROUTE, **answer("Le test déclenche une exception.")})]
    assert agent_cli.main(["run", *HF_FLAGS, "--tools", "read", "--file", src.name,
                           "Lis calcul.py et explique ce que fait le test."]) == 0
    assert [m for m, _ in hf_router.calls] == ["GET", "POST", "POST"]
    offered = {t["function"]["name"] for _, b in hf_router.calls if b for t in b.get("tools", [])}
    assert offered == {"read_file"}
    transcript = str(hf_router.calls[-1])
    assert "example-marker" in transcript and "another-marker" not in transcript
    assert src.read_text() == code and not (tmp_path / "bird_out").exists()
    assert "une exception" in capsys.readouterr().out


def test_hf_office_opt_in_keeps_the_previous_version_and_native_document_checks(hf_router, tmp_path):
    from docx import Document

    doc = Document()
    doc.add_paragraph("Budget de mai", style="Heading 1")
    doc.add_paragraph("Total hors taxes")
    src = tmp_path / "rapport.docx"
    doc.save(src)
    before = src.read_bytes()
    _edit_replies(hf_router, src.name, {"op": "replace_text", "find": "mai", "replace": "juin"},
                  "Le mois a été corrigé.")
    for _, reply in hf_router.replies:
        reply["model"] = HF_REPO
    assert agent_cli.main(["run", *HF_FLAGS, "--tools", "office", "--file", src.name,
                           "Remplace mai par juin dans rapport.docx."]) == 0
    assert src.read_bytes() == before
    result = Document(tmp_path / "bird_out" / "rapport-v2.docx")
    assert [p.text for p in result.paragraphs] == ["Budget de juin", "Total hors taxes"]
    assert result.paragraphs[0].style.name == "Heading 1"
    offered = {t["function"]["name"] for _, b in hf_router.calls if b for t in b.get("tools", [])}
    assert {"read_file", "edit_office_file"} <= offered <= set(agent_cli.OFFICE)


@pytest.mark.parametrize("declared", [{}, {"model": "other"}, {"model": HF_REPO, "provider": "other"},
                                     {"model": HF_REPO + ":other"}])
def test_hf_unconfirmed_reply_cannot_write_files(hf_router, tmp_path, declared):
    args = {"title": "Budget", "columns": ["Mai"], "rows": [[120]]}
    hf_router.replies.append((200, {**declared, **answer(tool="make_sheet", args=args)}))
    assert agent_cli.main(["run", *HF_FLAGS, "--tools", "office", "Crée un tableur Excel."]) == 1
    assert len(hf_router.calls) == 2 and not list(tmp_path.iterdir())


@pytest.mark.parametrize("failure", ["catalogue", "chat", "unavailable"])
def test_hf_never_follows_redirects_or_changes_provider(hf_router, failure, capsys):
    if failure == "catalogue":
        hf_router.catalogue_status = 307
    elif failure == "unavailable":
        hf_router.provider["provider"] = "other"
    else:
        hf_router.replies.append((307, {"error": "hf_synthetic"}))
    assert agent_cli.main(["run", *HF_FLAGS, "private"]) == 1
    assert len(hf_router.calls) == (2 if failure == "chat" else 1)
    captured = capsys.readouterr()
    assert "hf_synthetic" not in captured.err + captured.out
    if failure == "catalogue":
        assert "public Hugging Face model catalogue" in captured.err


@pytest.fixture
def model_server(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.server.calls.append((self.path, self.headers.get("Authorization"), None))
            self.reply(getattr(self.server, "status", 200),
                       {"data": [{"id": name, "max_model_len": 4096} for name in self.server.names]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.calls.append((self.path, self.headers.get("Authorization"), body))
            self.reply(*self.server.replies.pop(0) if self.server.replies else (500, {"error": "extra call"}))

        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            if status == 307:
                self.send_header("Location", "/different-model")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.names, server.calls, server.replies = ["small"], [], []
        server.flags = ["--base-url", f"http://127.0.0.1:{server.server_port}"]
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .025}, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def test_doctor_is_read_only_and_drives_no_tool(model_server, capsys, tmp_path):
    s = model_server
    assert agent_cli.main(["doctor", *s.flags]) == 0
    assert s.calls == [("/v1/models", None, None)]
    s.replies += [(200, answer(tool="report_code", args={"code": "BIRD-42"})),
                  (200, answer(tool="make_sheet", args={})), (200, answer("BIRD-42"))]
    for status in (0, 1, 1):
        assert agent_cli.main(["doctor", *s.flags, "--check-tools"]) == status
    calls = [body for _, _, body in s.calls if body]
    assert len(calls) == 3 and all(c["model"] == "small" for c in calls)
    assert not list(tmp_path.iterdir())
    assert "No valid structured tool call" in capsys.readouterr().err


def test_several_models_require_an_explicit_choice(model_server):
    s = model_server
    s.names += ["other"]
    assert agent_cli.main(["run", *s.flags, "bonjour"]) == 1
    assert agent_cli.main(["doctor", *s.flags, "--model", "absent"]) == 1
    assert all(not body for _, _, body in s.calls)


@pytest.mark.parametrize(("provider", "port"), [("vllm", 8000), ("ollama", 11434)])
def test_local_provider_defaults(monkeypatch, provider, port, capsys):
    seen = []

    def fake_models(client, base):
        seen.append(base)
        return {"tiny:latest": 0, "other": 4096}

    monkeypatch.setattr(agent_cli, "_models", fake_models)
    assert agent_cli.main(["models", "--provider", provider]) == 0
    assert seen == [f"http://127.0.0.1:{port}/v1"]
    assert capsys.readouterr().out.splitlines() == ["tiny:latest", "other"]


def test_openai_requires_explicit_destination():
    assert agent_cli.main(["models", "--provider", "openai"]) == 1


@pytest.mark.parametrize("command", ["models", "doctor", "run", "chat"])
def test_local_only_rejects_remote_before_any_connection(monkeypatch, command):
    def unexpected_connection(*args, **kwargs):
        pytest.fail("A remote request was attempted")

    monkeypatch.setattr(agent_cli.httpx.Client, "send", unexpected_connection)
    args = ["--model", "tiny", "Private request"] if command == "run" else []
    assert agent_cli.main([command, "--local-only", "--base-url", "https://localhost.example.org", *args]) == 1


def test_ambient_key_is_never_sent_outside_pinned_api(model_server, monkeypatch, capsys):
    s = model_server
    monkeypatch.setenv("BIRD_AGENT_KEY", "test-token")
    assert agent_cli.main(["models", *s.flags]) == 0
    assert "BIRD_AGENT_KEY_URL" in capsys.readouterr().err
    monkeypatch.setenv("BIRD_AGENT_KEY_URL", s.flags[1] + "/tenant/v1/")
    s.replies += [(200, answer("Bonjour."))]
    assert agent_cli.main(["run", *s.flags, "--local-only", "Bonjour"]) == 0
    assert all(not auth for _, auth, _ in s.calls)
    assert agent_cli.main(["doctor", *s.flags, "--key-env", "BIRD_AGENT_KEY"]) == 1
    assert len(s.calls) == 3  # a scoped key cannot be explicitly forced onto a different API
    assert agent_cli.main(["doctor", "--base-url", s.flags[1] + "/tenant"]) == 0
    assert s.calls[-1] == ("/tenant/v1/models", "Bearer test-token", None)
    captured = capsys.readouterr()
    assert "test-token" not in captured.err + captured.out
    assert "tenant" not in captured.out
    assert "(local)" in captured.out and "bearer key" in captured.out


def test_named_key_used_for_both_catalogue_and_chat(model_server, monkeypatch, capsys):
    s = model_server
    monkeypatch.setenv("BIRD_AGENT_KEY", "never-use-ambient")
    monkeypatch.setenv("BIRD_TEST_OFFICE_KEY", "test-token")
    monkeypatch.delenv("BIRD_TEST_OFFICE_KEY_URL", raising=False)
    s.replies += [(200, answer("Bonjour."))]
    assert agent_cli.main(["run", *s.flags, "--key-env", "BIRD_TEST_OFFICE_KEY", "Bonjour"]) == 0
    assert [auth for _, auth, _ in s.calls] == ["Bearer test-token", "Bearer test-token"]
    s.status = 307
    assert agent_cli.main(["doctor", *s.flags, "--key-env", "BIRD_TEST_OFFICE_KEY"]) == 1
    assert [p for p, _, _ in s.calls] == ["/v1/models", "/v1/chat/completions", "/v1/models"]
    captured = capsys.readouterr()
    assert "test-token" not in captured.err + captured.out


def test_invalid_credentials_do_not_connect_or_echo_values(model_server, monkeypatch, capsys):
    s = model_server
    for key in ["", "invalid-test-value\n", "bébé-test-value"]:
        monkeypatch.setenv("BIRD_AGENT_KEY", key)
        assert agent_cli.main(["doctor", *s.flags, "--key-env", "BIRD_AGENT_KEY"]) == 1
    assert agent_cli.main(["doctor", *s.flags, "--key-env", "raw-test-value"]) == 1
    assert not s.calls
    captured = capsys.readouterr()
    assert "test-value" not in captured.err + captured.out


def test_doctor_remote_output_omits_private_path(monkeypatch, capsys):
    monkeypatch.setattr(agent_cli, "_models", lambda client, base: {"small": 4096})
    assert agent_cli.main(["doctor", "--base-url", "https://models.example.org/private-tenant/v1"]) == 0
    out = capsys.readouterr().out
    assert "(remote)" in out and "https://models.example.org" in out and "none" in out
    assert "private-tenant" not in out


@pytest.mark.parametrize("name", ["tiny:cloud", "tiny:4b-cloud", "vendor/model-cloud:latest"])
def test_local_server_must_not_forward_to_cloud_model(model_server, name):
    s = model_server
    s.names = [name]
    flags = ["--provider", "ollama", *s.flags]
    assert agent_cli.main(["doctor", *flags, "--check-tools"]) == 1
    assert agent_cli.main(["run", *flags, "Un message privé"]) == 1
    assert agent_cli.main(["run", *flags, "--model", name, "Un message privé"]) == 1
    assert [path for path, _, _ in s.calls] == ["/v1/models", "/v1/models"]


@pytest.mark.parametrize("provider", ["ollama", "vllm", "openai"])
def test_custom_url_overrides_provider(model_server, provider, capsys):
    s = model_server
    s.names = ["tiny:latest", "other"]
    options = ["--provider", provider, *s.flags]
    assert agent_cli.main(["models", *options]) == 0
    assert capsys.readouterr().out.splitlines() == s.names
    s.replies += [(200, answer("Un message."))]
    assert agent_cli.main(["run", *options, "--model", "tiny:latest", "Bonjour"]) == 0
    assert [path for path, _, _ in s.calls] == ["/v1/models", "/v1/chat/completions"]
    assert s.calls[-1][-1]["model"] == "tiny:latest"


@pytest.mark.parametrize("url", ["http://models.example", "https://user:key@example.org/v1",
                                 "http://localhost:8000/v1?key=test", "http://localhost:8000/v1#token"])
def test_endpoint_validation(url):
    with pytest.raises(agent_cli.CliError):
        agent_cli._endpoint(url)


def test_no_tool_probe_on_external_host():
    with pytest.raises(agent_cli.CliError):
        agent_cli._check_tools(None, "https://models.example/v1", "tiny")


@pytest.mark.parametrize("status", [307, 401, 404, 503])
def test_failure_never_changes_route_or_model(model_server, capsys, monkeypatch, status):
    s = model_server
    monkeypatch.setenv("BIRD_AGENT_KEY", "test-token")
    monkeypatch.setenv("BIRD_AGENT_KEY_URL", s.flags[1])
    s.replies.append((status, {"error": "The model small does not exist. Valid aliases: big. test-token"}))
    assert agent_cli.main(["run", *s.flags, "--model", "small", "bonjour"]) == 1
    assert [(p, auth, b["model"]) for p, auth, b in s.calls] == [
        ("/v1/chat/completions", "Bearer test-token", "small")]
    captured = capsys.readouterr()
    assert "test-token" not in captured.err + captured.out


def test_wrong_model_does_not_execute_tools(model_server, tmp_path, capsys):
    s = model_server
    args = {"title": "Budget", "columns": ["Mai"], "rows": [[120]]}
    s.replies += [(200, {**answer(tool="make_sheet", args=args), "model": "other"})]
    assert agent_cli.main(["run", *s.flags, "--model", "small", "Crée un tableur Excel."]) == 1
    assert "different model" in capsys.readouterr().err
    assert len(s.calls) == 1
    assert not list(tmp_path.iterdir())


def test_plain_chat_retains_context_without_tools(model_server, capsys, monkeypatch, tmp_path):
    s = model_server
    monkeypatch.setattr("sys.stdin", io.StringIO("Bonjour !\nPeux-tu répéter ?\n\n"))
    s.replies += [(200, answer("Bonjour du modèle.")), (200, answer("Bonjour à nouveau."))]
    assert agent_cli.main(["chat", *s.flags, "--text-only"]) == 0
    assert [path for path, _, _ in s.calls] == ["/v1/models", "/v1/chat/completions", "/v1/chat/completions"]
    assert all(not auth and "tools" not in (body or {}) for _, auth, body in s.calls)
    assert any("Bonjour du modèle" in m["content"] for m in s.calls[-1][2]["messages"])
    assert "Bonjour à nouveau." in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


def test_document_round_trip(model_server, capsys, tmp_path):
    from docx import Document

    s = model_server
    args = {"title": "Budget", "sections": [{"heading": "Mai", "content": "Le budget de mai atteint 120 euros."}]}
    s.replies += [(200, answer(tool="make_document", args=args)), (200, answer("Votre document est prêt."))]
    assert agent_cli.main(["run", *s.flags, "Crée un document Word sur le budget de mai de 120 euros."]) == 0
    assert len(s.calls) == 3
    assert {t["function"]["name"] for t in s.calls[1][2]["tools"]} <= set(agent_cli.OFFICE)
    assert s.calls[2][2]["messages"][-1]["role"] == "tool"
    output, = list((tmp_path / "bird_out").glob("*.docx"))
    assert output.name in capsys.readouterr().out
    assert any("120 euros" in p.text for p in Document(output).paragraphs)


def _edit_replies(server, name, operation, reply):
    edit = {"path": name, "operations": [operation]}
    server.replies += [(200, answer(tool="read_file", args={"path": name})),
                       (200, answer(tool="edit_office_file", args=edit)),
                       (200, answer(reply)), (200, answer('{"unsupported":[]}'))]


def test_native_edits_follow_latest_version_without_other_tools(model_server, monkeypatch, tmp_path):
    from docx import Document

    s = model_server
    src = tmp_path / "rapport.docx"
    original = Document()
    original.add_paragraph("Budget de mai", style="Heading 1")
    original.add_paragraph("Total hors taxes")
    original.save(src)
    before = src.read_bytes()
    monkeypatch.setattr("sys.stdin", io.StringIO(
        "Remplace Budget par Frais dans rapport.docx.\nDans le même document, remplace mai par juin.\n\n"))
    for find, replace in [("Budget", "Frais"), ("mai", "juin")]:
        _edit_replies(s, src.name, {"op": "replace_text", "find": find, "replace": replace},
                      f"{find} est remplacé par {replace}.")
    assert agent_cli.main(["chat", *s.flags, "--file", "rapport.docx", "--context", "16384"]) == 0
    assert src.read_bytes() == before
    for n, title in [(2, "Frais de mai"), (3, "Frais de juin")]:
        version = Document(tmp_path / "bird_out" / f"rapport-v{n}.docx")
        assert [p.text for p in version.paragraphs] == [title, "Total hors taxes"]
        assert version.paragraphs[0].style.name == "Heading 1"
    offered = {t["function"]["name"] for _, _, b in s.calls if b for t in b.get("tools", [])}
    assert {"read_file", "edit_office_file"} <= offered <= set(agent_cli.OFFICE)
    assert not offered.intersection({"run_office_script", "run_python", "web_search"})


@pytest.mark.parametrize("interrupt", [False, True])
def test_chat_uses_saved_names_without_leaking_output_directory(tmp_path, monkeypatch, capsys, interrupt):
    from types import SimpleNamespace

    from docx import Document

    src = tmp_path / "rapport.docx"
    original = Document()
    original.add_paragraph("Budget de mai")
    original.save(src)
    before = src.read_bytes()
    saved = tmp_path / "private-directory"
    saved.mkdir()
    for version in (2, 3):
        (saved / f"rapport-v{version}.docx").write_bytes(b"earlier session")
    s = SimpleNamespace(replies=[], calls=[])
    _edit_replies(s, src.name, {"op": "replace_text", "find": "Budget", "replace": "Frais"},
                  "Ouvrez rapport-v2.docx.")
    _edit_replies(s, "rapport-v2.docx", {"op": "replace_text", "find": "mai", "replace": "juin"},
                  "Ouvrez bird_out/rapport-v3.docx. La version précédente est rapport-v2.docx.")

    def reply(request):
        s.calls.append(json.loads(request.content))
        if interrupt and len(s.replies) == 2:
            raise KeyboardInterrupt
        code, data = s.replies.pop(0)
        return agent_cli.httpx.Response(code, json=data)

    monkeypatch.setattr(agent_cli.httpx, "HTTPTransport", lambda **_: agent_cli.httpx.MockTransport(reply))
    monkeypatch.setattr("sys.stdin", io.StringIO(
        "Remplace Budget par Frais dans rapport.docx.\nDans rapport-v2-1.docx, remplace mai par juin.\n\n"))
    status = agent_cli.main(["chat", "--model", "tiny", "--file", str(src), "--output-dir", str(saved),
                             "--context", "16384"])
    assert status == (130 if interrupt else 0)
    assert src.read_bytes() == before
    for version, title in [(2, "Frais de mai"), (3, "Frais de juin")]:
        assert (saved / f"rapport-v{version}.docx").read_bytes() == b"earlier session"
        assert Document(saved / f"rapport-v{version}-1.docx").paragraphs[0].text == title
    capture = capsys.readouterr()
    out = capture.out
    assert "Ouvrez rapport-v2.docx" not in out and "Ouvrez bird_out/rapport-v3.docx" not in out
    assert "Ouvrez rapport-v2-1.docx" in out and str(saved / "rapport-v3-1.docx") in out
    if interrupt:
        assert "interrupted" in capture.err
    else:
        assert "Ouvrez rapport-v3-1.docx" in out and "précédente est rapport-v2-1.docx" in out
    assert saved.name not in json.dumps(s.calls)
    prompt = s.calls[4]["messages"][-1]["content"]
    assert "rapport-v2-1.docx" in prompt and "rapport-v2.docx" in prompt


def test_saved_names_only_rewrite_the_exact_session_reference_once():
    renamed = {"Mai + juin.xlsx": "Mai + juin-1.xlsx", "Mai + juin-1.xlsx": "Mai + juin-1-1.xlsx"}
    text = "Voir **Mai + juin.xlsx** ou bird_out/Mai + juin-1.xlsx."
    assert agent_cli._saved_names(text, renamed) == "Voir **Mai + juin-1.xlsx** ou Mai + juin-1-1.xlsx."
    assert agent_cli._saved_names(r".\bird_out\Mai + juin.xlsx", renamed) == "Mai + juin-1.xlsx"
    unrelated = "autre/Mai + juin.xlsx Budget-Mai + juin.xlsx Mai + juin.xlsx.bak"
    assert agent_cli._saved_names(unrelated, renamed) == unrelated


def test_model_disconnect_after_second_edit_saves_only_new_file(model_server, monkeypatch, tmp_path, capsys):
    from docx import Document

    s = model_server
    src = tmp_path / "rapport.docx"
    original = Document()
    original.add_paragraph("Budget de mai")
    original.save(src)
    monkeypatch.setattr("sys.stdin", io.StringIO(
        "Remplace Budget par Frais dans rapport.docx.\nDans le même document, remplace mai par juin.\n"))
    _edit_replies(s, src.name, {"op": "replace_text", "find": "Budget", "replace": "Frais"}, "Titre modifié.")
    _edit_replies(s, src.name, {"op": "replace_text", "find": "mai", "replace": "juin"}, "Titre modifié.")
    s.replies[-2:] = [(401, {"error": "access revoked"})]  # the file already exists when the final answer fails
    assert agent_cli.main(["chat", *s.flags, "--file", src.name, "--context", "16384", "--output-dir", "saved"]) == 1
    outputs = sorted((tmp_path / "saved").iterdir())
    assert [p.name for p in outputs] == ["rapport-v2.docx", "rapport-v3.docx"]
    assert [Document(p).paragraphs[0].text for p in (src, *outputs)] == ["Budget de mai", "Frais de mai", "Frais de juin"]
    captured = capsys.readouterr()
    assert "rapport-v3.docx" in captured.out and "interrupted" in captured.err


@pytest.mark.parametrize("interrupt, code", [(KeyboardInterrupt(), 130), (agent_cli.EndpointError("timeout", ""), 1)])
def test_interrupted_generation_preserves_workbook(model_server, tmp_path, monkeypatch, interrupt, code):
    from openpyxl import load_workbook

    s = model_server
    args = {"title": "Budget", "columns": ["Mois", "Montant"], "rows": [["Mai", 120], ["Juin", 200]]}
    s.replies += [(200, answer(tool="make_sheet", args=args))]
    generate = agent_cli._ChatClient.generate

    def interrupt_after_write(self, *args, **kwargs):
        if not s.replies:
            raise interrupt
        return generate(self, *args, **kwargs)

    monkeypatch.setattr(agent_cli._ChatClient, "generate", interrupt_after_write)
    assert agent_cli.main(["run", *s.flags, "Crée un tableur Excel du budget, mai 120 et juin 200."]) == code
    workbook, = (tmp_path / "bird_out").glob("*.xlsx")
    wb = load_workbook(workbook)
    assert {"Mai", "Juin", 120, 200} <= {cell.value for row in wb.active for cell in row}
    wb.close()


@pytest.mark.parametrize("resume", [False, True])
def test_chat_timeout_keeps_completed_edits_for_next_turn(model_server, tmp_path, monkeypatch, resume):
    from docx import Document

    s = model_server
    src = Document()
    src.add_paragraph("Mai 2030")
    src.save(tmp_path / "rapport.docx")
    _edit_replies(s, "rapport.docx", {"op": "replace_text", "find": "Mai", "replace": "Juin"}, "")
    del s.replies[2:]
    generate = agent_cli._ChatClient.generate

    def timeout_after_edit(self, *args, **kwargs):
        if not s.replies:
            raise agent_cli.EndpointError("timeout", "")
        return generate(self, *args, **kwargs)

    def questions():
        yield "Remplace Mai par Juin dans rapport.docx."
        if resume:
            s.replies.append((200, answer("La dernière version est la version 2.")))
            yield "Quelle version est la plus récente ?"
        yield ""

    inputs = questions()
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    monkeypatch.setattr(agent_cli._ChatClient, "generate", timeout_after_edit)
    assert agent_cli.main(["chat", *s.flags, "--file", "rapport.docx", "--context", "16384"]) == (0 if resume else 1)
    if resume:
        assert any(m["role"] == "assistant" and "rapport-v2.docx" in m["content"] for m in s.calls[-1][2]["messages"])


@pytest.mark.parametrize("fixed", [False, True])
def test_exit_status_reflects_final_delivery_after_retry(model_server, tmp_path, fixed):
    s = model_server
    args = {"title": "Budget", "sections": []}
    s.replies += [(200, answer(tool="make_document", args=args))]
    if fixed:
        args["sections"] = [{"heading": "Mai", "content": "Le budget de mai atteint 120 euros."}]
        s.replies += [(200, answer(tool="make_document", args=args)), (200, answer("Voici le document."))]
    else:
        s.replies += [(200, answer("Impossible de produire ce document."))] * 3
    code = agent_cli.main(["run", *s.flags, "Crée un document Word sur le budget de mai de 120 euros."])
    assert code == (0 if fixed else 1)
    assert len(list((tmp_path / "bird_out").glob("*.docx"))) == int(fixed)


@pytest.mark.parametrize("retry, expected", [(None, 1), ("notes.docx", 1), ("rapport-v2.docx", 0)])
def test_partial_edit_only_cleared_by_delivery_on_same_file(model_server, tmp_path, retry, expected):
    from docx import Document

    s = model_server
    src = Document()
    src.add_paragraph("Mai 2030")
    src.add_paragraph("Montant en attente")
    src.save(tmp_path / "rapport.docx")
    src.save(tmp_path / "notes.docx")
    ops = [{"op": "replace_text", "find": "Mai", "replace": "Juin"},
           {"op": "set_text", "id": "p99", "text": "250 euros"}]
    s.replies += [(200, answer(tool="read_file", args={"path": "rapport.docx"})),
                  (200, answer(tool="edit_office_file", args={"path": "rapport.docx", "operations": ops}))]
    if retry:
        corrected = {"path": retry, "operations": [{"op": "set_text", "id": "p2", "text": "250 euros"}]}
        s.replies += [(200, answer(tool="edit_office_file", args=corrected))]
    s.replies += [(200, answer("Voici le bilan.")), (200, answer('{"unsupported":[]}'))]
    code = agent_cli.main(["run", *s.flags, "--context", "16384", "--file", "rapport.docx", "--file", "notes.docx",
                           "Remplace Mai par Juin et renseigne 250 euros dans le second paragraphe de rapport.docx."])
    assert code == expected
    assert Document(tmp_path / "bird_out" / "rapport-v2.docx").paragraphs[0].text == "Juin 2030"
    if not expected:
        assert Document(tmp_path / "bird_out" / "rapport-v3.docx").paragraphs[1].text == "250 euros"


def test_native_workbook_edit_keeps_other_sheets_and_formulas(model_server, tmp_path):
    from openpyxl import Workbook, load_workbook

    s = model_server
    src = tmp_path / "budget.xlsx"
    wb = Workbook()
    wb.active.title = "Sales"
    wb.active.append(["Month", "Total"])
    wb.active.append(["May", 100])
    wb.active.append(["June", 125])
    wb.create_sheet("Summary")["A1"] = "=SUM(Sales!B2:B3)"
    wb.save(src)
    wb.close()
    _edit_replies(s, src.name, {"op": "set_value", "id": "Sales!C3", "value": "=B3/B2-1", "format": "0%"},
                  "Added the change as a percentage.")
    assert agent_cli.main(["run", *s.flags, "--file", src.name, "--context", "16384",
                           "In budget.xlsx, add the June percentage change in Sales!C3."]) == 0
    wb = load_workbook(tmp_path / "bird_out" / "budget-v2.xlsx")
    assert wb["Sales"]["C3"].value == "=B3/B2-1"
    assert wb["Sales"]["C3"].number_format == "0%"
    assert wb["Summary"]["A1"].value == "=SUM(Sales!B2:B3)"
    wb.close()


def test_native_slide_edit_preserves_notes_without_duplicating(model_server, tmp_path):
    from pptx import Presentation

    s = model_server
    src = tmp_path / "budget.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    slide.shapes.title.text = "Mai"
    slide.notes_slide.notes_text_frame.text = "Notes"
    deck.save(src)
    _edit_replies(s, src.name, {"op": "replace_text", "find": "Mai", "replace": "Juin"}, "Titre modifié.")
    assert agent_cli.main(["run", *s.flags, "--file", src.name, "--context", "16384",
                           "Dans budget.pptx, remplace Mai par Juin dans le titre."]) == 0
    deck = Presentation(tmp_path / "bird_out" / "budget-v2.pptx")
    assert len(deck.slides) == 1
    assert deck.slides[0].shapes.title.text == "Juin"
    assert deck.slides[0].notes_slide.notes_text_frame.text == "Notes"


def test_workbook_via_stdin(model_server, monkeypatch, tmp_path):
    from openpyxl import load_workbook

    s = model_server
    args = {"title": "Budget", "columns": ["Mois", "Montant"], "rows": [["Mai", 120], ["Juin", 200]]}
    s.replies += [(200, answer(tool="make_sheet", args=args)), (200, answer("Voici le classeur."))]
    monkeypatch.setattr("sys.stdin", io.StringIO("Crée un tableur Excel du budget, mai 120 et juin 200."))
    assert agent_cli.main(["run", *s.flags, "--output-dir", "result", "-"]) == 0
    output, = list((tmp_path / "result").glob("*.xlsx"))
    wb = load_workbook(output)
    assert {"Mai", "Juin", 120, 200} <= {cell.value for row in wb.active for cell in row}
    wb.close()


def test_deck_round_trip(model_server, tmp_path):
    from pptx import Presentation

    s = model_server
    args = {"title": "Budget", "slides": [
        {"title": "Budget de mai", "bullets": ["Le budget atteint 120 euros en mai."]},
        {"title": "Budget de juin", "bullets": ["Le budget atteint 200 euros en juin."]},
    ]}
    s.replies += [(200, answer(tool="make_slides", args=args)), (200, answer("Voici la présentation."))]
    assert agent_cli.main(["run", *s.flags, "Crée un PowerPoint du budget, mai 120 et juin 200."]) == 0
    output, = list((tmp_path / "bird_out").glob("*.pptx"))
    deck = Presentation(output)
    text = " ".join(shape.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame)
    assert "120" in text and "200" in text


def test_attachment_exposes_only_named_copy(model_server, tmp_path, capsys):
    s = model_server
    (tmp_path / "private.txt").write_text("private-data-42")
    (tmp_path / "public.txt").write_text("public-data-84")
    s.replies += [(200, answer(tool="read_file", args={"path": "public.txt"})), (200, answer("public-data-84"))]
    assert agent_cli.main(["run", *s.flags, "--file", "public.txt", "Lis le fichier joint."]) == 0
    assert len(s.calls) == 3
    transcript = json.dumps(s.calls[-1])
    assert "public-data-84" in transcript and "private" not in transcript
    assert "public-data-84" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["chat", "run"])
def test_dry_run_shows_only_file_metadata_before_discovery(model_server, tmp_path, monkeypatch, capsys, command):
    s = model_server
    src = tmp_path / "ventes.csv"
    src.write_bytes(b"private-data")
    (tmp_path / "budget.xlsx").write_bytes(b"123")
    (tmp_path / "other.txt").write_bytes(b"not attached")
    monkeypatch.setattr(agent_cli, "_credential", lambda *_: pytest.fail("looked up a credential"))
    monkeypatch.setattr(agent_cli.shutil, "copyfileobj", lambda *_: pytest.fail("read an attachment"))
    monkeypatch.setattr(agent_cli.tempfile, "TemporaryDirectory", lambda **_: pytest.fail("created workspace"))
    args = [command, *s.flags, "--dry-run", "--file", src.name, "--file", "budget.xlsx", "--output-dir", "result"]
    assert agent_cli.main(args) == 0
    out = capsys.readouterr().out
    assert s.flags[1] in out and "(local)" in out and "discovery" in out
    assert src.name in out and "12 bytes" in out and "budget.xlsx" in out and "3 bytes" in out
    assert tmp_path.name in out and "15 bytes" in out and "result" in out
    assert "private-data" not in out and "other.txt" not in out
    assert not s.calls and not (tmp_path / "result").exists()


def test_dry_run_remote_hides_prompt_and_api_path(monkeypatch, capsys):
    monkeypatch.setattr(agent_cli.httpx, "Client", lambda **_: pytest.fail("created HTTP client"))
    args = ["run", "--dry-run", "--model", "tiny", "--base-url", "https://example.test/tenant-secret",
            "my-private-prompt"]
    assert agent_cli.main(args) == 0
    out = capsys.readouterr().out
    assert "(remote)" in out and "https://example.test" in out and "tiny" in out
    assert "tenant-secret" not in out and "my-private-prompt" not in out
    assert agent_cli.main([*args, "--local-only"]) == 1
    assert agent_cli.main(["chat", "--dry-run", "--provider", "ollama", "--model", "tiny:cloud"]) == 1


def test_dry_run_shows_symlink_target_and_alias_only_locally(model_server, tmp_path, capsys):
    s = model_server
    src = tmp_path / "source-private.txt"
    src.write_bytes(b"ABCD")
    link = tmp_path / "public.txt"
    try:
        link.symlink_to(src)
    except OSError:
        pytest.skip("Symlinks not supported here")
    args = ["run", *s.flags, "--file", link.name]
    assert agent_cli.main([*args, "--dry-run", "-"]) == 0
    out = capsys.readouterr().out
    assert link.name in out and src.name in out and "4 bytes" in out and not s.calls
    s.replies += [(200, answer(tool="read_file", args={"path": link.name})), (200, answer("ABCD"))]
    assert agent_cli.main([*args, "Lis le fichier joint."]) == 0
    transcript = json.dumps(s.calls[-1])
    assert link.name in transcript and "ABCD" in transcript and src.name not in transcript


def test_replaced_attachment_after_discovery_never_reaches_model(model_server, tmp_path, monkeypatch, capsys):
    s = model_server
    src, replacement = tmp_path / "report.txt", tmp_path / "private.txt"
    src.write_bytes(b"public1")
    replacement.write_bytes(b"private")
    discover = agent_cli._models

    def swap_file(client, base):
        names = discover(client, base)
        replacement.replace(src)
        return names

    monkeypatch.setattr(agent_cli, "_models", swap_file)
    assert agent_cli.main(["run", *s.flags, "--file", src.name, "Read the file."]) == 1
    assert "changed" in capsys.readouterr().err
    assert s.calls == [("/v1/models", None, None)]
    assert not (tmp_path / "bird_out").exists()


def test_incomplete_copy_does_not_send_partial_data(model_server, tmp_path, monkeypatch, capsys):
    s = model_server
    (tmp_path / "report.txt").write_bytes(b"partial report")
    monkeypatch.setattr(agent_cli.shutil, "copyfileobj", lambda src, dst: dst.write(src.read(3)))
    assert agent_cli.main(["run", *s.flags, "--model", "tiny", "--file", "report.txt", "Read the file."]) == 1
    assert "Incomplete" in capsys.readouterr().err and not s.calls


def test_run_still_requires_a_message_outside_dry_run(model_server):
    with pytest.raises(SystemExit) as exc:
        agent_cli.main(["run", *model_server.flags])
    assert exc.value.code == 2 and not model_server.calls


@pytest.mark.parametrize("dry", [True, False])
def test_invalid_attachments_rejected_before_discovery(model_server, tmp_path, dry):
    s = model_server
    (tmp_path / "out").mkdir()
    for path in ["a.txt", "out/a.txt", "a.unknown"]:
        (tmp_path / path).write_bytes(b"x")
    with (tmp_path / "large.txt").open("wb") as fd:
        fd.truncate(agent_cli.Config.max_file_bytes + 1)
    for extra in [["--file", "missing.txt"], ["--file", "out"], ["--file", "large.txt"],
                  ["--file", "a.txt", "--file", "out/a.txt"], ["--file", "a.unknown"]]:
        args = ["run", *s.flags, *extra, "Lis le fichier."]
        assert agent_cli.main(args + (["--dry-run"] if dry else [])) == 1
        assert not s.calls


def test_export_never_overwrites(tmp_path):
    src = tmp_path / "bird_out"
    src.mkdir()
    (src / "test.xlsx").write_bytes(b"new")
    output = tmp_path / "files"
    output.mkdir()
    (output / "test.xlsx").write_bytes(b"old")
    dest = agent_cli._deliver(tmp_path, "bird_out/test.xlsx", output)
    assert dest.read_bytes() == b"new"
    assert (output / "test.xlsx").read_bytes() == b"old"


def test_export_failure_removes_only_the_unfinished_copy(tmp_path, monkeypatch):
    src = tmp_path / "bird_out"
    src.mkdir()
    (src / "test.xlsx").write_bytes(b"new")
    output = tmp_path / "files"
    output.mkdir()
    (output / "test.xlsx").write_bytes(b"old")

    def broken_copy(source, dest):
        dest.write(source.read(1))
        raise OSError("disk full")

    monkeypatch.setattr(agent_cli.shutil, "copyfileobj", broken_copy)
    with pytest.raises(OSError):
        agent_cli._deliver(tmp_path, "bird_out/test.xlsx", output)
    existing, = output.iterdir()
    assert existing.read_bytes() == b"old"
