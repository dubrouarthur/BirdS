"""« Bases de connaissances » and « Bird sur mesure » (docs/KNOWLEDGE.md): the routes, and the model of what a chat
turn carries.

The bases live on the person's device (the browser's IndexedDB): the server keeps nothing. It only

- reads one document into passages (POST /api/knowledge/index): PDF, Word, Excel, CSV, Markdown or text, read with
  a deadline, never stored nor logged, the passages returned to the page that indexes them;
- searches the passages a turn carries (``KnowledgeIn`` on /api/chat → birds/harness/tools/knowledge.Library);
- proposes training examples grounded in passages (POST /api/knowledge/dataset/propose: the model, or an extraction
  labelled as such when no model is at hand), checks them (…/check) and exports them with their manifest (…/export).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
from typing import Annotated, Literal

from fastapi import Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from birds.harness import knowledge as K
from birds.harness import knowledge_dataset as D

_ID = r"^[A-Za-z0-9_-]{1,40}$"
_PID = r"^\d{1,5}\.\d{1,4}$"
MAX_TURN_BASES = 8  # bases attached to one turn
MAX_FILE_B64 = 3_400_000  # one document sent to be read (base64): about 2.5 MB, like an attachment (Vercel's 4.5 MB)
Name = Annotated[str, Field(min_length=1, max_length=160)]


class PassageIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    base: str = Field(pattern=_ID)
    doc: str = Field(pattern=_ID)
    id: str = Field(pattern=_PID)
    part: int = Field(default=0, ge=0, le=100_000)
    label: str = Field(default="", max_length=120)
    head: str = Field(default="", max_length=240)
    at: int = Field(default=0, ge=0, le=10_000_000)
    text: str = Field(min_length=1, max_length=2_000)


class DocIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(pattern=_ID)
    name: Name
    kind: Literal["pdf", "docx", "xlsx", "csv", "md", "txt"] = "txt"
    parts: int = Field(default=0, ge=0, le=100_000)


class BaseIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(pattern=_ID)
    name: str = Field(min_length=1, max_length=60)
    docs: list[DocIn] = Field(default_factory=list, max_length=K.MAX_DOCS)


class TotalsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    docs: int = Field(default=0, ge=0, le=K.MAX_BASES * K.MAX_DOCS)
    passages: int = Field(default=0, ge=0, le=10_000_000)


class KnowledgeIn(BaseModel):
    """What a chat turn carries: the bases attached (with « # » or by the project), their documents' names, and the
    passages the browser preselected from its own index for this message (the tool reranks them with the model's
    query). Untrusted like any attachment: shapes and sizes checked here, the text quoted as data by the tool."""

    model_config = ConfigDict(extra="ignore")

    bases: list[BaseIn] = Field(min_length=1, max_length=MAX_TURN_BASES)
    passages: list[PassageIn] = Field(default_factory=list, max_length=K.MAX_TURN_PASSAGES)
    explicit: bool = False  # attached with « # » to this very message
    totals: TotalsIn | None = None

    @model_validator(mode="after")
    def _within(self):
        if sum(len(p.text) for p in self.passages) > K.MAX_TURN_CHARS:
            raise ValueError("the passages are too long together")
        return self

    def chars(self) -> int:
        return sum(len(p.text) for p in self.passages)


def library(kin: KnowledgeIn | None):
    """The turn's ``Library`` (birds/harness/tools/knowledge.py), or None."""
    if kin is None:
        return None
    from birds.harness.tools.knowledge import Library

    bases = [{"id": b.id, "name": " ".join(b.name.split()), "docs": [d.model_dump() for d in b.docs]} for b in kin.bases]
    return Library(bases, [p.model_dump() for p in kin.passages], kin.explicit,
                   kin.totals.model_dump() if kin.totals else None)  # fmt: skip


# ------------------------------------------------------------------ routes


class IndexBody(BaseModel):
    name: Name
    data: str = Field(min_length=1, max_length=MAX_FILE_B64)  # base64
    lang: Literal["fr", "en"] = "fr"


class SourceIn(PassageIn):
    base_name: str = Field(default="", max_length=60)
    doc_name: str = Field(default="", max_length=160)


class ProposeBody(BaseModel):
    passages: list[SourceIn] = Field(min_length=1, max_length=D.MAX_BATCH)
    per: int = Field(default=2, ge=1, le=D.MAX_PER)
    kind: Literal["qa", "instruction"] = "qa"
    lang: Literal["fr", "en"] = "fr"
    extract: bool = False  # the person chose the extraction (no model)


class PairIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    q: str = Field(default="", max_length=2 * K.MAX_Q)
    a: str = Field(default="", max_length=2 * K.MAX_A)
    source: str = Field(default="", max_length=140)


class CheckBody(BaseModel):
    pairs: list[PairIn] = Field(min_length=1, max_length=D.MAX_PAIRS)
    sources: list[SourceIn] = Field(min_length=1, max_length=D.MAX_PAIRS)
    lang: Literal["fr", "en"] = "fr"


class ExportBody(CheckBody):
    name: str = Field(min_length=1, max_length=80)
    holder: str = Field(min_length=1, max_length=120)
    licence: Literal[D.LICENCES] = "own"  # type: ignore[valid-type]
    owns: bool = False  # the person ticked the ownership statement
    system: str = Field(default="", max_length=1_000)
    generator: Literal["model", "extraction", "person"] = "model"


def _safe_name(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._ -]+", "", name).strip(" .") or "bird-dataset"
    return re.sub(r"\s+", "-", base)[:60]


def register(app, guard_request, check_access, api_error, backend_of) -> None:
    """Adds the knowledge routes to ``app`` (birds.web.server.create_app). ``backend_of()``: the hosted model's
    backend (``.llm``, ``.tok``), or None (the demo): « Bird sur mesure » then proposes by extraction."""

    @app.post("/api/knowledge/index")
    async def knowledge_index(body: IndexBody, request: Request) -> dict:
        """One document read into passages; nothing kept on the server."""
        guard_request(request)
        check_access(request)
        if not K.kind_of(body.name):
            raise api_error(415, "kb_type", "PDF, Word, Excel, CSV, Markdown or text only")
        try:
            data = base64.b64decode(body.data, validate=True)
        except (binascii.Error, ValueError):
            raise api_error(422, "kb_damaged", "the file could not be read") from None
        try:
            doc = await asyncio.wait_for(asyncio.to_thread(K.read_document, body.name, data, body.lang),
                                         K.READ_SECONDS + 5)  # fmt: skip
        except K.KnowledgeError as e:
            why = str(e) if str(e) in ("type", "empty", "scanned", "damaged", "timeout") else "damaged"
            raise api_error(422, f"kb_{why}", "the file could not be read") from None
        except TimeoutError:
            raise api_error(422, "kb_timeout", "the file took too long to read") from None
        except Exception:  # noqa: BLE001 - a crafted or broken file: refused, never a 500
            raise api_error(422, "kb_damaged", "the file could not be read") from None
        ps = K.passages(doc)
        return {
            "ok": True, "name": doc.name, "kind": doc.kind, "chars": doc.chars, "truncated": doc.truncated,
            "scanned": doc.scanned[:50], "parts": [{"n": p.n, "label": p.label, "head": p.head} for p in doc.parts],
            "passages": ps,
        }  # fmt: skip

    @app.post("/api/knowledge/dataset/propose")
    async def dataset_propose(body: ProposeBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        passages = [p.model_dump() for p in body.passages]
        backend = None if body.extract else backend_of()
        llm, tok = getattr(backend, "llm", None), getattr(backend, "tok", None)
        if llm is None or tok is None:
            pairs, generator = D.extractive(passages, body.lang, 1), {"name": "Bird", "mode": "extraction"}
        else:
            try:
                pairs, _meta = await asyncio.to_thread(D.propose, llm, tok, body.lang, passages, body.per, body.kind)
            except Exception:  # noqa: BLE001 - endpoint down, invalid JSON, cut off: the page offers the extraction
                print(json.dumps({"event": "kb_propose", "ok": False}), flush=True)
                raise api_error(502, "kb_model", "the model could not propose examples, try again") from None
            generator = {"name": "Bird", "mode": "model"}
        by_key = {D.source_key(p): p["text"] for p in passages}
        issues = K.check_dataset(pairs, by_key, body.lang)
        return {"ok": True, "generator": generator,
                "pairs": [{**p, "issues": i} for p, i in zip(pairs, issues, strict=True)]}  # fmt: skip

    @app.post("/api/knowledge/dataset/check")
    def dataset_check(body: CheckBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        pairs = [p.model_dump() for p in body.pairs]
        by_key = {D.source_key(s.model_dump()): s.text for s in body.sources}
        issues = K.check_dataset(pairs, by_key, body.lang)
        ready = sum(1 for i in issues if not i)
        return {"ok": True, "issues": issues, "readiness": D.readiness(ready, body.lang)}

    @app.post("/api/knowledge/dataset/export")
    def dataset_export(body: ExportBody, request: Request) -> Response:
        guard_request(request)
        check_access(request)
        if not body.owns:
            raise api_error(422, "kb_ownership", "confirm that you may use these documents")
        try:
            data, _man = D.export(
                name=" ".join(body.name.split()), lang=body.lang, pairs=[p.model_dump() for p in body.pairs],
                sources=[s.model_dump() for s in body.sources], holder=" ".join(body.holder.split()),
                licence=body.licence, system=body.system.strip(),
                generator={"name": "Bird", "mode": body.generator},
            )  # fmt: skip
        except ValueError:
            raise api_error(422, "kb_nothing_ready", "no example is ready to export") from None
        fname = _safe_name(body.name) + ".zip"
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"',
                                 "Cache-Control": "no-store"})  # fmt: skip
