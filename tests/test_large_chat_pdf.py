"""Large original uploads through Bird's actual readers. No live model or remote service."""

import base64
import hashlib
import threading
import time
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from birds.attachment_limits import MAX_ATTACHMENT_BYTES
from birds.canvas import pdf_text
from birds.engine import execute
from birds.harness import Config, Context, FakeClient
from birds.harness.guard import ToolError
from birds.harness.tools import files
from birds.web import pdf_background, pdf_layout, pdf_plain_background, pdf_verify
from birds.web.backends import ChatRequest, HarnessBackend, RunContext
from tests.test_pdf_layout import TITLE, _pdf
from tests.test_pdf_verify import HEADING
from tests.test_web import _Tok, _tool_call


def _large_pdf(size):
    """Grow a valid synthetic PDF with comments before xref. Keep the final reference accurate."""
    source = _pdf(TITLE)
    body, end = source.split(b"startxref\n")
    old = int(end.splitlines()[0])
    new = old + size - len(source) - (len(str(size)) - len(str(old)))
    lines, tail = divmod(new - old, 200)
    pad = (b"%" + b"-" * 198 + b"\n") * lines + b" " * tail
    data = b"".join((body[:old], pad, body[old:], b"startxref\n", end.replace(str(old).encode(), str(new).encode())))
    assert len(data) == size and data[new:].startswith(b"xref")
    return data


@pytest.mark.parametrize(("size", "persistent"), [(5_000_001, False), (12_000_001, True), (20_000_000, False)])
def test_chat_read_file_gets_the_entire_original(size, persistent, monkeypatch):
    raw = _large_pdf(size)
    expected = hashlib.sha256(raw).digest()
    fingerprints = []
    reader = files.READERS[".pdf"]

    def inspect(path):
        with path.open("rb") as stream:
            fingerprints.append(hashlib.file_digest(stream, "sha256").digest())
        return reader(path)

    monkeypatch.setitem(files.READERS, ".pdf", inspect)
    doc = {"name": "grand.pdf", "encoding": "base64", "content": base64.b64encode(raw).decode("ascii")}
    request = ChatRequest(messages=[{"role": "user", "content": "Quel est le titre de ce rapport ?"}],
                          attachments=[doc], agent="off")
    llm = FakeClient([_tool_call("read_file", path="grand.pdf"), "Identifié."])
    events = []
    ctx = RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 120)
    with TemporaryDirectory() as root:
        backend = HarnessBackend(llm, _Tok(), kind="completions", model="bird-test", workspace=Path(root) if persistent else None)
        backend.run(request, ctx)
    assert fingerprints == [expected]
    assert "Law on equal pay" in llm.prompts[-1]
    assert any(e.get("tool") == "read_file" and e.get("status") == "done" for e in events)


def test_sealed_engine_restores_the_original_for_read_attachment():
    from tests.test_engine_execute import world

    store, executor, _, rec = world(["read_file"], "Lis cette pièce jointe.")
    rec = execute.attach(store, rec, "grand.pdf", _large_pdf(12_000_001))
    result = executor.call(rec, "read_attachment", {"path": "grand.pdf"}, "read1")
    assert result.status == "done" and "Law on equal pay" in result.text


def test_native_pdf_tools_accept_large_sources_only():
    assert MAX_ATTACHMENT_BYTES == 20_000_000
    data = _large_pdf(MAX_ATTACHMENT_BYTES)
    mapping = pdf_text.map_text(data)
    assert list(mapping.values()) == ["Law on equal pay"]
    pages = pdf_layout.extract(data)
    assert pages[0].blocks[0].text == "Law on equal pay"
    assert pdf_background.background(data, pages).startswith(b"%PDF-")
    assert pdf_plain_background.background(data, pages).startswith(b"%PDF-")
    pdf_verify.verify(data, _pdf(TITLE), [[HEADING]])
    with pytest.raises(ValueError, match="oversized"):
        pdf_verify.verify(_pdf(TITLE), data, [[HEADING]])
    with pytest.raises(ValueError, match="oversized"):
        pdf_text.replace_text(data, mapping)
    oversize = data + b" "
    for reader in (pdf_text.map_text, pdf_layout.extract):
        with pytest.raises(ValueError, match="oversized"):
            reader(oversize)


def test_read_limits_still_apply_to_other_files_and_oversize_uploads():
    with TemporaryDirectory() as root:
        work = Path(root).resolve()
        source = work / "original.pdf"
        local = work / "local.pdf"
        cfg = Config(workspace=work, upload_paths=frozenset({source}))
        ctx = Context(config=cfg, http=None)
        for path, limit in ((source, MAX_ATTACHMENT_BYTES), (local, cfg.max_file_bytes)):
            with path.open("wb") as stream:
                stream.truncate(limit + 1)
            with pytest.raises(ToolError, match=f"file too large .*limit {limit}"):
                files.read_file({"path": path.name}, ctx)


def test_office_structural_reader_uses_the_same_input_limit_as_plain_text():
    from docx import Document

    with TemporaryDirectory() as root:
        work = Path(root).resolve()
        source = work / "bilan.docx"
        word = Document()
        word.add_paragraph("Projection annuelle")
        word.save(source)
        # A stored part avoids inflating the compression ratio or weakening any ZIP protections.
        with zipfile.ZipFile(source, "a", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("word/media/extra.bin", bytes(Config.max_file_bytes))
        cfg = Config(workspace=work, upload_paths=frozenset({source}))
        ctx = Context(config=cfg, http=None)
        ctx.agent_first = True
        mapped = files.read_file({"path": source.name}, ctx)
        assert "[p1]" in mapped and "Projection annuelle" in mapped
        ctx.agent_first = False
        assert "Projection annuelle" in files.read_file({"path": source.name}, ctx)
        ctx.agent_first = True
        ctx.config.upload_paths = frozenset()
        with pytest.raises(ToolError, match="file too large"):
            files.read_file({"path": source.name}, ctx)


def test_explicit_chat_read_limit_still_applies():
    raw = _pdf(TITLE)
    doc = {"name": "limit.pdf", "encoding": "base64", "content": base64.b64encode(raw).decode("ascii")}
    request = ChatRequest(messages=[{"role": "user", "content": "Lis ce titre."}], attachments=[doc], agent="off")
    llm = FakeClient([_tool_call("read_file", path="limit.pdf"), "Lecture impossible."])
    backend = HarnessBackend(llm, _Tok(), kind="completions", model="bird-test", config={"max_file_bytes": 100})
    events = []
    backend.run(request, RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 120))
    assert "file too large" in llm.prompts[-1] and "Law on equal pay" not in llm.prompts[-1]
