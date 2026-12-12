"""No live service, credentials, existing chat logs or private fixtures needed."""

import base64
import io
import json
import shutil

import httpx
import pytest
from docx import Document
from PIL import Image
from pptx import Presentation

from scripts import bench_office_chat as bench


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def delivered(case, defect=""):
    word = case == "word"
    sources = bench.payload(case)["made"]
    raw = base64.b64decode(sources[-1 if defect == "wrong_source" else 0]["content"])
    if word:
        doc = Document(io.BytesIO(raw))
        if defect != "unchanged":
            doc.paragraphs[1].text = "Acme progresse de 17 % cette année."
        if defect == "header":
            doc.sections[0].header.paragraphs[0].text = ""
    else:
        doc = Presentation(io.BytesIO(raw))
        slide = doc.slides[2]
        table = next(s for s in slide.shapes if s.has_table).table
        table.cell(1, 0).text = "Operations"
        if defect == "table":
            table.cell(1, 1).text = "0"
        if defect == "notes":
            slide.notes_slide.notes_text_frame.text = ""
    media, pages = {}, []
    for i in range(1 if word else 3):
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), (20, 40, i * 80)).save(buf, format="JPEG")
        media[str(i)] = encoded(buf.getvalue()) if defect != "broken_preview" else "invalid"
        alt = "17 % AZUR" if word else "Operations"
        shot = {"img": str(i), "alt": "stale" if defect == "stale_preview" else alt}
        pages.append(shot if word else {"shapes": [shot]})
    preview = {"rendered": True, "total": len(pages), "media": media, "pages" if word else "slides": pages}
    name = "wrong" if defect == "version" else bench.EXPECTED[case]
    return {"name": name, "data": encoded(bench._save(doc)), "preview": preview}


def events(case, defect=""):
    return [
        {"type": "step", "index": 0, "status": "running", "seconds": 0},
        {"type": "step", "index": 0, "status": "done", "seconds": 0.4},
        {"type": "delta", "content": "synthetic-private-marker"},
        {"type": "answer", "content": "Success", "files": [delivered(case, defect)]},
        {"type": "usage", "model_id": "bird-35b-fast", "first_token_seconds": 0.23, "seconds": 2.5},
        {"type": "usage", "model_id": "bird-35b-fast", "first_token_seconds": 0.23, "seconds": 2.5},
        {"type": "done"},
    ]


def response(rows):
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        text="".join("data: " + json.dumps(row) + "\n\n" for row in rows),
    )


@pytest.mark.parametrize("model, reason", [(None, "model_unverified"), ("other-private-model", "model_mismatch")])
def test_model_is_checked_from_the_response(model, reason):
    rows = events("word")
    for row in rows:
        if row["type"] == "usage":
            row["model_id"] = model
    result = bench.run("word", live=True, transport=httpx.MockTransport(lambda req: response(rows)))
    assert result["error"] == reason and "other-private-model" not in json.dumps(result)


def test_two_temporary_anonymous_calls_and_redacted_metrics(monkeypatch, tmp_path, capsys):
    requests = []

    def send(req):
        assert str(req.url) == bench.BASE + "/api/chat" and req.method == "POST"
        assert req.headers["x-bird-mode"] == "server"
        assert not {"authorization", "cookie", "x-api-key"}.intersection(req.headers)
        data = json.loads(req.content)
        assert data["temporary"] is True and data["model"] == "bird-35b-fast"
        case = bench.CASES[len(requests)]
        assert len(data["made"]) == (2 if case == "word" else 1)
        requests.append(data)
        return response(events(case))

    real_client = httpx.Client

    def client(**kw):
        assert kw["trust_env"] is True and kw["follow_redirects"] is False
        return real_client(**{**kw, "transport": httpx.MockTransport(send)})

    monkeypatch.setattr(bench.httpx, "Client", client)
    report = tmp_path / "counters.json"
    assert bench.main(["--live", "--out", str(report)]) == 0
    assert len(requests) == 2
    raw = report.read_text()
    assert capsys.readouterr().out == raw
    assert all(
        value not in raw
        for value in ("synthetic-private-marker", "AZUR", "NACRE", "Acme", "Operations", "docx", "pptx")
    )
    for item in json.loads(raw)["results"].values():
        assert item["headers_s"] <= item["first_delta_s"] <= item["answer_s"] <= item["done_s"]
        assert item["steps"] == 1 and item["steps_s"] == 0.4 and item["first_token_s"] == 0.23
        assert item["server_s"] == 2.5 and all(item["checks"].values())


@pytest.mark.parametrize(
    ("case", "defect", "key"),
    [
        ("word", "wrong_source", "target"),
        ("word", "unchanged", "edit"),
        ("word", "version", "version"),
        ("word", "header", "header"),
        ("word", "broken_preview", "preview"),
        ("slides", "stale_preview", "preview"),
        ("slides", "table", "table"),
        ("slides", "notes", "notes"),
    ],
)
def test_success_claim_cannot_hide_a_damaged_or_wrong_file(case, defect, key):
    result = bench.run(case, live=True, transport=httpx.MockTransport(lambda req: response(events(case, defect))))
    assert result["error"] == "verification" and not result["checks"][key]


@pytest.mark.parametrize("reason", ["timeout", "http", "incomplete", "stream_error", "missing_answer"])
def test_stream_failure_is_safe_and_not_retried(reason):
    count = 0

    def send(request):
        nonlocal count
        count += 1
        if reason == "timeout":
            raise httpx.ReadTimeout("private-error")
        if reason == "http":
            return httpx.Response(429, text="private-error")
        if reason == "stream_error":
            return response([{"type": "error", "message": "private-error"}])
        return response([{"type": "done"}] if reason == "missing_answer" else events("word")[:-1])

    result = bench.run("word", live=True, transport=httpx.MockTransport(send))
    assert count == 1 and result["error"] == reason and "private-error" not in str(result)


def test_replay_never_contacts_a_server_or_invents_timestamps(monkeypatch, tmp_path):
    monkeypatch.setattr(bench.httpx, "Client", lambda **kw: pytest.fail("unexpected network"))
    path = tmp_path / "fixture.jsonl"
    path.write_text("\n".join(map(json.dumps, events("word"))))
    result = bench.run("word", replay=path)
    assert result["error"] is None and result["first_token_s"] == 0.23
    assert result["headers_s"] is result["answer_s"] is result["done_s"] is None
    with pytest.raises(SystemExit):
        bench.main(["--replay", str(path), str(path), "--out", str(path)])
    assert bench.run("word", replay=path)["error"] is None


@pytest.mark.skipif(
    not (
        (shutil.which("soffice") or shutil.which("libreoffice"))
        and all(shutil.which(x) for x in ("pdfinfo", "pdftoppm", "pdftotext"))
    ),
    reason="needs LibreOffice and Poppler",
)
def test_default_uses_only_the_local_editor_and_real_renders(monkeypatch, capsys):
    monkeypatch.setattr(bench.httpx, "Client", lambda **kw: pytest.fail("unexpected network"))
    assert bench.main([]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "offline"
    assert all(result["checks"]["preview"] for result in report["results"].values())
