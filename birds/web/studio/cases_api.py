"""The routes of the Studio's « Cas d'usage » (docs/STUDIO_WORKFLOWS.md § 14): use cases (account), the cadrage
(draft by the model, readiness and energy, the note), the POC (mini-version), the evaluation (SSE run, import, CSV).

Switch ``BIRD_STUDIO_CASES``: 1 / 0; unset, on in the demo and on a local model, off on a hosted deployment until
the C1-C3 measures are noted (like the workflows). Off: 404 ``cases_off`` and the tab is hidden. A visitor's use
cases stay in their browser; a signed-in person's are sealed in the database (``cases_store``).
"""

from __future__ import annotations

import asyncio
import base64
import json
import math
import os
import secrets
import time

from fastapi import Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from birds.web.workspace import crypto

from . import cadrage as C
from . import cadrage_draft, evals, identity, poc, spec
from . import cases_store as store_mod
from . import draft as draft_mod
from .api import fail, lang_of

MAX_IMPORT = 2_000_000  # bytes of a CSV / XLSX of cases
CASES_PER_MISSION = 5  # an evaluation counts one mission of the daily quota per 5 cases (and per started 5)


def enabled(settings=None, raw: str | None = None) -> bool:
    v = ((os.environ.get("BIRD_STUDIO_CASES") if raw is None else raw) or "").strip().lower()
    if v in ("1", "on", "true", "account"):
        return True
    if v in ("0", "off", "false"):
        return False
    base = getattr(settings, "base_url", None) if settings is not None else None
    return not base or any(h in str(base) for h in ("localhost", "127.0.0.1", "[::1]"))


class CaseSaveBody(BaseModel):
    case: dict
    expected_version: int | None = Field(default=None, ge=0)


class CadrageDraftBody(BaseModel):
    description: str = Field(min_length=1, max_length=C.MAX_DESCRIPTION)
    current: dict | None = None
    answers: list[dict] | None = Field(default=None, max_length=C.MAX_QUESTIONS * 2)
    lang: str = "fr"


class CadrageBody(BaseModel):
    case: dict
    metrics: dict | None = None
    flow: dict | None = None
    lang: str = "fr"


class PocDraftBody(BaseModel):
    case: dict
    lang: str = "fr"


class EvalRunBody(BaseModel):
    evals: dict
    studio: dict  # the agent's payload, as a chat request carries it
    case_id: str | None = Field(default=None, pattern=r"^uc-[a-z0-9]{8,24}$")
    knowledge: dict | None = None  # {case id: the passages its question needs}, preselected by the page
    lang: str = "fr"
    label: str = Field(default="", max_length=40)


class RunSaveBody(BaseModel):
    run: dict


class ImportBody(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    data: str = Field(max_length=MAX_IMPORT * 4 // 3 + 8)  # base64


class CsvBody(BaseModel):
    evals: dict
    results: list[dict] = Field(default_factory=list, max_length=200)
    lang: str = "fr"


def register(app, settings, *, guard_request, client_ip, studio_cfg, backend=None, quota_gate=None, ring=None,
             store=None) -> dict:
    """Add the routes. ``quota_gate(request, m, a)``: the daily quota of the hosted model (a model call: a message;
    an evaluation: one mission per 5 cases)."""
    ring = ring if ring is not None else crypto.Keyring.from_env()
    store = store if store is not None else store_mod.from_settings(settings)
    state = {"ring": ring, "store": store}
    app.state.studio_cases = state
    drafts = draft_mod.Limiter()
    runs_window = draft_mod.Limiter()

    def model_on() -> bool:
        return getattr(backend, "llm", None) is not None and getattr(backend, "tok", None) is not None

    def gate(request: Request) -> None:
        guard_request(request)
        if not enabled(settings):
            raise fail(404, "cases_off")

    def account(request: Request) -> identity.Identity:
        me = identity.current(request)
        if not me.signed_in or state["store"] is None or state["ring"] is None:
            raise fail(409, "browser_storage", "this Studio keeps its use cases in the browser")
        return me

    async def call(op: str, owner: str, args: dict) -> dict:
        try:
            return await asyncio.to_thread(state["store"].call, op, owner, args)
        except store_mod.CasesError as e:
            status = 404 if e.code == "not_found" else 409 if e.code in ("limit_cases", "version_conflict") else 502
            raise fail(status, e.code) from None
        except Exception:  # noqa: BLE001 - never the details to the browser
            raise fail(502, "store_unreachable") from None

    async def charge(request: Request, m: int, a: int = 0) -> tuple[dict, object]:
        if not model_on() or quota_gate is None:
            return {}, None
        headers = dict(await asyncio.to_thread(quota_gate, request, m, a))
        return headers, headers.pop("_undo", None)

    async def refund(undo) -> None:
        if undo is not None:
            await asyncio.to_thread(undo)

    def access(request: Request) -> None:
        import hmac

        if settings.access_code and model_on():
            given = request.headers.get("x-bird-access") or ""
            if not hmac.compare_digest(given.encode("utf-8"), settings.access_code.encode("utf-8")):
                raise fail(401, "access_code", "a valid access code is required")

    # ------------------------------------------------------------ use cases (account)

    @app.get("/api/studio/cases")
    async def cases_list(request: Request) -> dict:
        gate(request)
        me = account(request)
        got = await call("list", me.user_id, {})
        items = []
        for row in got.get("items") or []:
            try:
                rec = store_mod.open_case(state["ring"], me.user_id, row)
            except (crypto.SealError, spec.SpecError, KeyError):
                continue  # unreadable (a rotated key): left out, never an error page
            items.append(rec)
        return {"items": items, "limit": store_mod.MAX_CASES}

    @app.get("/api/studio/cases/{case_id}")
    async def case_get(case_id: str, request: Request) -> dict:
        gate(request)
        me = account(request)
        if not store_mod.CASE_ID.match(case_id):
            raise fail(404, "not_found")
        row = await call("get", me.user_id, {"id": case_id})
        try:
            return {"case": store_mod.open_case(state["ring"], me.user_id, row)}
        except (crypto.SealError, spec.SpecError, KeyError):
            raise fail(404, "not_found") from None

    @app.put("/api/studio/cases/{case_id}")
    async def case_put(case_id: str, body: CaseSaveBody, request: Request) -> dict:
        gate(request)
        me = account(request)
        try:
            rec = store_mod.clean_record({**body.case, "id": case_id})
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        sealed = store_mod.seal_case(state["ring"], me.user_id, rec)
        got = await call("put", me.user_id, {**sealed, "expected_version": body.expected_version})
        return {"case": {**rec, "version": got.get("version")}}

    @app.delete("/api/studio/cases/{case_id}")
    async def case_delete(case_id: str, request: Request) -> dict:
        gate(request)
        me = account(request)
        if not store_mod.CASE_ID.match(case_id):
            raise fail(404, "not_found")
        await call("delete", me.user_id, {"id": case_id})
        pshare = getattr(app.state, "poc_share", None)  # its trial links go with it
        if pshare is not None and pshare.store is not None:
            try:
                await asyncio.to_thread(pshare.store.call, "revoke_case", me.user_id, {"case_id": case_id})
            except Exception:  # noqa: BLE001 - the links expire anyway; the case is gone
                pass
        return {"ok": True}

    @app.get("/api/studio/cases/{case_id}/runs")
    async def runs_list(case_id: str, request: Request) -> dict:
        gate(request)
        me = account(request)
        if not store_mod.CASE_ID.match(case_id):
            raise fail(404, "not_found")
        got = await call("runs_list", me.user_id, {"case_id": case_id})
        return {"items": [store_mod.open_run(state["ring"], me.user_id, case_id, r) for r in got.get("items") or []]}

    @app.put("/api/studio/cases/{case_id}/runs")
    async def run_put(case_id: str, body: RunSaveBody, request: Request) -> dict:
        """An evaluation's figures and grades (thumbs included): figures in clear, grades sealed, never an output."""
        gate(request)
        me = account(request)
        if not store_mod.CASE_ID.match(case_id):
            raise fail(404, "not_found")
        try:
            run = store_mod.clean_run(body.run)
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        await call("run_put", me.user_id, store_mod.seal_run(state["ring"], me.user_id, case_id, run))
        return {"run": run}

    # ------------------------------------------------------------ cadrage

    @app.post("/api/studio/cadrage/draft")
    async def cadrage_draft_route(body: CadrageDraftBody, request: Request):
        """« Décrivez votre projet » / the answers to Bird's questions: the model fills the note under a schema
        (cadrage_draft.py), the numbers checked against the person's words, their own fields never touched."""
        gate(request)
        lang = lang_of(body.lang)
        if model_on():
            access(request)
        if not drafts.allow(client_ip(request)):
            raise fail(429, "rate_limited", "too many drafts: wait a minute")
        text, _ = draft_mod.clean_input(body.description)
        if not text.strip():
            raise fail(422, "cadrage_flagged", cadrage_draft.MESSAGES["cadrage_flagged"][lang])
        current = None
        if body.current is not None:
            try:
                current = C.clean(body.current)
            except spec.SpecError as e:
                raise fail(422, e.code, e.field) from None
        headers, undo = await charge(request, 1)
        try:
            got = await asyncio.to_thread(cadrage_draft.draft, backend, body.description, current=current,
                                          answers=body.answers, lang=lang)  # fmt: skip
        except draft_mod.DraftFlagged:
            await refund(undo)
            raise fail(422, "cadrage_flagged", cadrage_draft.MESSAGES["cadrage_flagged"][lang]) from None
        except cadrage_draft.DraftFailed:
            await refund(undo)
            raise fail(502 if model_on() else 422, "cadrage_failed", cadrage_draft.MESSAGES["cadrage_failed"][lang]) from None
        c = got["cadrage"]
        out = {**got, "score": C.score(c), "energy": C.energy(c), "blocked": C.poc_blocked(c)}
        return JSONResponse(out, headers=headers or None)

    @app.get("/api/studio/cadrage/examples")
    def cadrage_examples(request: Request) -> dict:
        """The three example projects: their name and description (the demo fills their note)."""
        gate(request)
        return {"examples": [{"key": e["key"], "template": e["template"],
                              **{lg: {"name": e[lg]["name"], "description": e[lg]["description"]} for lg in ("fr", "en")}}
                             for e in cadrage_draft.examples()["examples"]]}  # fmt: skip

    @app.post("/api/studio/cadrage/score")
    def cadrage_score(body: CadrageBody, request: Request) -> dict:
        """Readiness (mirrored in the page), the energy and credit estimate (Bird's measured figures), the AI Act
        rules: all computed from the validated fields."""
        gate(request)
        try:
            c = C.with_forced(C.clean(body.case.get("cadrage") or {}), lang_of(body.lang))
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        tpr = (body.metrics or {}).get("tokens_per_run") if isinstance(body.metrics, dict) else None
        return {"cadrage": c, "score": C.score(c), "energy": C.energy(c, body.flow, tpr if isinstance(tpr, dict) else None),
                "blocked": C.poc_blocked(c), "forced": C.forced_criteria(c, lang_of(body.lang))}  # fmt: skip

    @app.post("/api/studio/cadrage/note")
    def cadrage_note(body: CadrageBody, request: Request) -> dict:
        """The Note de cadrage as a canvas document, built from the validated data (no generation): the page exports
        it to Word (``/api/canvas/export``) or prints it."""
        gate(request)
        lang = lang_of(body.lang)
        try:
            rec = {"name": str(body.case.get("name") or "")[:80], "cadrage": C.clean(body.case.get("cadrage") or {})}
            date = time.strftime("%d/%m/%Y") if lang == "fr" else time.strftime("%Y-%m-%d")
            metrics = store_mod.clean_metrics(body.metrics) if body.metrics else None
            if metrics is not None and isinstance((body.metrics or {}).get("tokens_per_run"), dict):
                metrics["tokens_per_run"] = {k: int(store_mod._num(body.metrics["tokens_per_run"].get(k), 0, 1e8) or 0)
                                             for k in ("tokens_in", "tokens_out")}  # fmt: skip
            doc = C.note_doc(rec, lang, metrics, body.flow, None, date)
            md = C.note_markdown(rec, lang, metrics, body.flow, None, date)
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        return {"doc": doc, "markdown": md}

    # ------------------------------------------------------------ POC

    @app.post("/api/studio/poc/draft")
    async def poc_draft(body: PocDraftBody, request: Request):
        gate(request)
        lang = lang_of(body.lang)
        if model_on():
            access(request)
        if not drafts.allow(client_ip(request)):
            raise fail(429, "rate_limited", "too many drafts: wait a minute")
        try:
            case = {"cadrage": C.clean(body.case.get("cadrage") or {}), "example": body.case.get("example"),
                    "agent_id": body.case.get("agent_id")}  # fmt: skip
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        if C.poc_blocked(case["cadrage"]):
            raise fail(422, "poc_blocked", poc.MESSAGES["poc_blocked"][lang])
        example = poc.example_of(case) is not None
        headers, undo = await charge(request, 1) if not example else ({}, None)
        try:
            got = await asyncio.to_thread(poc.draft, backend, case, lang=lang, available=list(studio_cfg.tools))
        except poc.POCBlocked:
            await refund(undo)
            raise fail(422, "poc_blocked", poc.MESSAGES["poc_blocked"][lang]) from None
        except poc.POCIncomplete:
            await refund(undo)
            raise fail(422, "poc_incomplete", poc.MESSAGES["poc_incomplete"][lang]) from None
        return JSONResponse(got, headers=headers or None)

    # ------------------------------------------------------------ evaluation

    @app.post("/api/studio/eval/run")
    async def eval_run(body: EvalRunBody, request: Request):
        """Each case through the chat path (the same turn as the chat and the Tester), 2 at a time, code checks
        first, then the grader (the model) for the rest; SSE: eval_start, eval_case, eval_done. Counted on the daily
        quota as one mission per 5 cases."""
        gate(request)
        lang = lang_of(body.lang)
        if not runs_window.allow(client_ip(request)):
            raise fail(429, "rate_limited", "one evaluation at a time: wait a minute")
        try:
            eval_set = evals.clean_set(body.evals)
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        n = sum(1 for c in eval_set["cases"] if evals.runnable(c))
        if not n:
            raise fail(422, "eval_empty")
        from .api import resolve_chat

        studio_in = await resolve_chat(request, body.studio, studio_cfg)  # validated, its secrets resolved once
        turn = getattr(app.state, "studio_turn", None)
        if turn is None:
            raise fail(503, "eval_unavailable")
        headers, undo = await charge(request, 0, math.ceil(n / CASES_PER_MISSION))
        llm, tok = getattr(backend, "llm", None), getattr(backend, "tok", None)
        grader = None
        if llm is not None and tok is not None:
            def grader(case, text, criteria):  # noqa: E306 - the model grades what the code could not check
                return evals.grade_with_model(llm, tok, case, text, criteria, lang)
        run_id = store_mod.new_run_id()
        payload = studio_in["payload"]
        knowledge = body.knowledge if isinstance(body.knowledge, dict) else None
        preset = {"studio_in": studio_in, "paid": True}
        gone = {"v": False}

        async def one_turn(raw: dict) -> list[dict]:
            return await turn(request, raw, preset)

        async def stream():
            done = None
            try:
                async for ev in evals.run_eval(one_turn, eval_set, payload, lang=lang, run=run_id, grader=grader,
                                               knowledge=knowledge, cancel=lambda: gone["v"]):  # fmt: skip
                    if ev["type"] == "eval_done":
                        done = ev
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    if await request.is_disconnected():
                        gone["v"] = True
            finally:
                if done is None or not done["metrics"]["cases"]:
                    await refund(undo)  # nothing ran: nothing counted

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={**(headers or {}), "Cache-Control": "no-store", "X-Accel-Buffering": "no",
                                          "X-Bird-Run": run_id})  # fmt: skip

    @app.post("/api/studio/eval/import")
    def eval_import(body: ImportBody, request: Request) -> dict:
        gate(request)
        try:
            data = base64.b64decode(body.data, validate=True)
        except ValueError:
            raise fail(422, "import_invalid") from None
        if len(data) > MAX_IMPORT:
            raise fail(413, "too_large")
        try:
            rows = evals.import_rows(body.name, data)
            got = evals.clean_set({"cases": [{**r, "source": "import"} for r in rows]})
        except (ValueError, spec.SpecError):
            raise fail(422, "import_invalid") from None
        return {"cases": got["cases"], "n": len(got["cases"])}

    @app.post("/api/studio/eval/csv")
    def eval_csv(body: CsvBody, request: Request) -> Response:
        gate(request)
        try:
            eval_set = evals.clean_set(body.evals)
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        text = evals.csv_text(eval_set, body.results, lang_of(body.lang))
        name = "evaluation-" + secrets.token_hex(3) + ".csv"
        return Response("﻿" + text, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return state

