"""Shared helpers of the Bird API tests: an app with the API on (memory key store and wallet), keys, documents made
in the test (text PDFs written by hand, scans, Office files), a scripted backend. No network, no live model."""

from __future__ import annotations

import base64
import io
import json

from birds.web.api_calls import MemoryCallLog
from birds.web.api_keys import KeyChecker, MemoryKeyStore, key_hash, new_key, prefix_of
from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.wallet import MemoryWallet

PEPPER = "pepper-for-tests"
OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"


def settings(**kw) -> Settings:
    base = {"rate_limit": 0, "demo_delay": 0.0, "signing": "configured", "signing_secret": b"s" * 32,
            "api_enabled": True, "api_key_pepper": PEPPER}  # fmt: skip
    base.update(kw)
    return Settings(**base)


def make_app(backend=None, *, balance: int = 1000, beta=(OWNER,), s: Settings | None = None, **kw):
    """(app, key) with the API on, the memory stores in place and one live key for OWNER."""
    app = create_app(s or settings(**kw), server_backend=backend)
    api = app.state.api
    api.key_store = MemoryKeyStore(beta=set(beta))
    api.wallet = MemoryWallet({OWNER: balance})
    api.calls = MemoryCallLog()
    api.checker = KeyChecker(api.key_store, PEPPER)
    key = issue(api, OWNER) if OWNER in beta else new_key()
    return app, key


def issue(api, owner: str, mode: str = "live", **row) -> str:
    key = new_key(mode)
    got = api.key_store.issue(owner, key_hash(PEPPER, key), prefix_of(key), "test", mode, None)
    assert got["ok"], got
    api.key_store.keys[got["id"]].update(row)
    return key


def auth(key: str, **more) -> dict:
    return {"Authorization": f"Bearer {key}", **more}


class Scripted:
    """A backend that replays recorded events (the shape HarnessBackend emits)."""

    kind, model, tools, images = "completions", "fake-4b", ["read_file"], True

    def __init__(self, *turns, raise_exc=None):
        self.turns = [list(t) for t in turns]
        self.requests = []
        self.raise_exc = raise_exc

    def run(self, request, ctx) -> None:
        self.requests.append(request)
        if self.raise_exc is not None:
            raise self.raise_exc
        events = self.turns.pop(0) if self.turns else []
        for ev in events:
            if ev == "WAIT_CANCEL":
                ctx.cancel.wait(5)
                ctx.check()
                continue
            ctx.emit(json.loads(json.dumps(ev)))


def answer(content: str, **more) -> dict:
    return {"type": "answer", "content": content, "sources": [], "widgets": [], "files": [], "images": [],
            "stop_reason": "answer", **more}  # fmt: skip


def usage(tin: int = 1000, tout: int = 1000) -> dict:
    return {"type": "usage", "prompt_tokens": tin, "completion_tokens": tout, "cached_tokens": 0, "seconds": 1.0}


# ------------------------------------------------------------------ documents


def text_pdf(pages: list[str]) -> bytes:
    """A real PDF with a text layer, one ASCII line per page (no PDF library needed)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 11 Tf 40 700 Td ({esc}) Tj ET"
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        content = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {content} 0 R "
                    "/Resources << /Font << /F1 3 0 R >> >> >>")  # fmt: skip
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def blank_pdf(pages: int) -> bytes:
    import pypdf

    w = pypdf.PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=300, height=400)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def docx_bytes(paragraphs: list[str]) -> bytes:
    import docx

    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def xlsx_bytes(sheets: dict[str, list[list]]) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def pptx_bytes(slides: list[str]) -> bytes:
    from pptx import Presentation

    prs = Presentation()
    for t in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = t
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def png(w: int = 960, h: int = 540) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


INVOICE = [
    "FACTURE F-2026-042 du 3 novembre 2026. Client : Atelier Morel SARL, 12 rue des Lilas, Lyon.",
    "Prestations : conseil 3 jours. Total HT 1 033,33 EUR. TVA 20 % 206,67 EUR. Total TTC 1 240,00 EUR.",
    "Conditions : paiement a 30 jours. IBAN FR76 3000 6000 0112 3456 7890 189. Merci de votre confiance.",
]


def sse(response) -> list[dict]:
    out = []
    for block in response.text.split("\n\n"):
        for line in block.split("\n"):
            if line.startswith("data: ") and line[6:] != "[DONE]":
                out.append(json.loads(line[6:]))
    return out
