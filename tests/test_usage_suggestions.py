"""Late suggestions are a second generation. A missing receipt is not a measured zero."""

from threading import Event
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web.backends import HarnessBackend
from birds.web.cloud_usage import ChatMeter
from tests.test_accounts import EMAIL, events, make, sign_in
from tests.test_birdcloud_metering import DB, FULL
from tests.test_nextsteps import Probeable, Tok


def test_separate_generation_with_missing_usage_keeps_chat_tokens_without_a_daily_message(monkeypatch):
    class MissingUsage(Probeable):
        def generate(self, *args, **kwargs):
            result = super().generate(*args, **kwargs)
            if self.calls[-1][0] == "next":
                result.pop("completion_tokens")
            return result

    class Receipts(DB):
        def rpc(self, name, args):
            result = super().rpc(name, args)
            if name == "bird_cloud_usage" and args["op"] == "record":
                if len(self.records) == 2:
                    received.set()
                return httpx.Response(200, json={"ok": True, "recorded": True})
            return result

    received = Event()
    monkeypatch.setenv("BIRD_ROUTER", "regex")
    monkeypatch.setenv("BIRD_NEXTSTEPS", "on")
    llm = MissingUsage(["Voici le plan du séminaire à Annecy. Voulez-vous le budget ou l'invitation ?"])
    app, db = make(Receipts(), monthly_tracking=True, accounts=True)
    backend = HarnessBackend(llm, Tok())
    backend.model_key = FULL
    app.state.hosted.default.model_key = FULL
    app.state.hosted.default.run = backend.run
    with TestClient(app) as client:
        sign_in(client)
        response = client.post("/api/chat", json={"messages": [{"role": "user", "content": "prépare un séminaire à Annecy"}]})
        assert response.status_code == 200
        first, last = [e for e in events(response) if e["type"] == "usage"]
        assert first["tokens_kind"] == "counted" and last["tokens_kind"] == "estimated"
        assert last["nextsteps"]["prompt_tokens"] == 900
        assert [kind for kind, *_ in llm.calls].count("next") == 1
        assert db.sent.wait(2)
        assert db.records[0].get("prompt_tokens") == first["prompt_tokens"]
        assert received.wait(2)
        main, partial = db.records
        assert main["completion_tokens"] == first["completion_tokens"]
        assert partial.keys() == {"uid", "ref", "model_id", "started_at"}
        assert partial["model_id"] == main["model_id"] == "bird35"
        assert main["started_at"] == partial["started_at"] and UUID(main["ref"]) != UUID(partial["ref"])
        assert db.usage[db.user_id(EMAIL), "2026-12-02"] == [0, 0]
        assert client.get("/api/chat/resume", params={"turn": response.headers["x-bird-turn"]}).status_code == 200
        assert len(db.records) == 2


ANSWER = dict(type="usage", tokens_kind="counted", model_id=FULL,
              prompt_tokens=90000, completion_tokens=3000, cached_tokens=2300)
SUGGESTIONS = dict(ANSWER, tokens_kind="estimated", prompt_tokens=90900,
                   nextsteps={"prompt_tokens": 900, "completion_tokens": 0, "seconds": .3})


def complete(meter, finished=True):
    receipts = []

    def record(name, body):
        assert name == "bird_cloud_usage" and body["op"] == "record"
        receipts.append(body["p"])
        return {"ok": True, "recorded": True}

    meter.finish(record, finished)
    return receipts


def test_signed_resume_reuses_both_references_and_only_the_measured_call_has_image_data():
    from birds.harness.imagegen import BUILTIN

    first = ChatMeter("demo", FULL)
    previous = first.signed_fields()
    assert not complete(first)
    attempts = []
    for _ in range(2):
        resumed = ChatMeter("demo", FULL, previous)
        resumed.observe_image(BUILTIN, provider="fal-ai", width=1024, height=1024)
        for event in (ANSWER, SUGGESTIONS, SUGGESTIONS):
            resumed.observe(event)
        attempts.append(complete(resumed))
    assert attempts[0] == attempts[1]
    measured, partial = attempts[0]
    assert measured["ref"] == previous["cloud_ref"]["ref"]
    assert measured["images"] == 1 and measured["cached_tokens"] == 2300
    assert partial.keys() == {"uid", "ref", "model_id", "started_at"}


@pytest.mark.parametrize("reason", ["switch", "different", "ordinary", "cancel", "error", "no_primary"])
def test_uncertain_main_turn_never_reuses_previous_counters(reason):
    meter = ChatMeter("demo", FULL)
    if reason != "no_primary":
        meter.observe(ANSWER)
    patch = {"switch": {"model_switched": True}, "different": {"model_id": "ext-other"},
             "ordinary": {"nextsteps": None}}.get(reason, {})
    meter.observe(SUGGESTIONS | patch)
    if reason == "error":
        meter.observe({"type": "error"})
    entry, = complete(meter, reason != "cancel")
    assert set(entry) == {"uid", "ref", "model_id", "started_at"}


def test_late_exact_cumulative_counts_supersede_the_partial_receipt():
    meter = ChatMeter("demo", FULL)
    for event in (ANSWER, SUGGESTIONS, dict(SUGGESTIONS, tokens_kind="counted", completion_tokens=3080)):
        meter.observe(event)
    entry, = complete(meter)
    assert entry["prompt_tokens"] == 90900 and entry["completion_tokens"] == 3080


def test_retry_after_interrupted_second_write_marks_partial_once():
    ledger = {}
    attempts = []

    def record(name, body):
        entry = body["p"]
        attempts.append(entry)
        if len(attempts) == 2:
            raise TimeoutError
        key = entry["uid"], entry["ref"]
        if key in ledger:
            return {"ok": ledger[key] == entry, "recorded": False, "reason": "duplicate"}
        ledger[key] = entry
        return {"ok": True, "recorded": True}

    previous = ChatMeter("demo", FULL).signed_fields()
    for _ in range(3):
        meter = ChatMeter("demo", FULL, previous)
        meter.observe(ANSWER)
        meter.observe(SUGGESTIONS)
        meter.finish(record, True)
    assert attempts[:2] == attempts[2:4] == attempts[4:6]
    assert len(ledger) == 2
    assert sum("prompt_tokens" not in p for p in ledger.values()) == 1
    assert sum(p.get("prompt_tokens", 0) for p in ledger.values()) == ANSWER["prompt_tokens"]
    assert sum(p.get("completion_tokens", 0) for p in ledger.values()) == ANSWER["completion_tokens"]


@pytest.mark.parametrize("reply", [{"ok": True, "recorded": False, "reason": "unpublished"},
                                   {"ok": False, "code": "conflict"}, None])
def test_no_orphan_partial_receipt_when_first_write_is_not_confirmed(reply):
    seen = []
    meter = ChatMeter("demo", FULL)
    meter.observe(ANSWER)
    meter.observe(SUGGESTIONS)
    meter.finish(lambda name, body: seen.append(body) or reply, True)
    assert len(seen) == 1
