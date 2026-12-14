"""Exercise the installed CLI's model protocol, harness, document tools and privacy with local fixtures."""
from __future__ import annotations

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from birds import agent_cli


def answer(content=None, *, tool=None, args=None):
    msg = {"role": "assistant", "content": content}
    if tool:
        msg["tool_calls"] = [{"type": "function", "id": "t1",
                              "function": {"name": tool, "arguments": json.dumps(args)}}]
    return {"choices": [{"message": msg, "finish_reason": "tool_calls" if tool else "stop"}],
            "usage": {"prompt_tokens": 400, "completion_tokens": 75}}


@pytest.fixture
def model_server(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BIRD_AGENT_KEY", raising=False)
    monkeypatch.setenv("BIRD_API_KEY", "never-forward-hosted-credentials")
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.server.calls.append((self.path, self.headers.get("Authorization"), None))
            self.reply(200, {"data": [{"id": name, "max_model_len": 4096} for name in self.server.names]})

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
