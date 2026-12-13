"""Two independent Academy instances using the shared Redis REST contract, with no external service."""

from __future__ import annotations

import copy
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web import academy, quota
from birds.web import academy_cert as cert
from birds.web.academy_content import Content
from birds.web.server import create_app
from tests.test_academy_cert import make, pass_quiz, payload, right_answers
from tests.test_web import SECRET, settings

QUIZ = "/api/academy/quiz/usage"
CERT = "/api/academy/certificate"


class RedisReplies:
    """An atomic insert and a read. Servers share only these rows, not an application cache."""

    def __init__(self):
        self.rows, self.calls = {}, []
        self.lock = threading.Lock()
        self.drop_ack = False

    def send(self, request):
        assert request.url == "https://store.invalid/pipeline"
        write, read = json.loads(request.content)
        with self.lock:
            self.calls.append((write, read))
            op, name, value, expiry, seconds, condition = write
            assert (op, expiry, condition) == ("SET", "EX", "NX")
            assert 0 < seconds <= cert.TICKET_TTL + cert.CLOCK_SKEW + 1
            assert read == ["GET", name]
            fresh = name not in self.rows
            self.rows.setdefault(name, value)
            if self.drop_ack:
                raise httpx.ReadTimeout("lost response after write")
            return httpx.Response(200, json=[{"result": "OK" if fresh else None}, {"result": self.rows[name]}])


@pytest.fixture
def cluster(monkeypatch):
    replies = RedisReplies()

    def shared(settings):
        return quota.UpstashStore("https://store.invalid", "test", client=transport)

    monkeypatch.setattr(quota, "store_from", shared)
    with httpx.Client(transport=httpx.MockTransport(replies.send)) as transport:
        yield replies, lambda: TestClient(create_app(settings()))


@pytest.fixture(scope="module")
def bank():
    return Content()


def attempt(client, bank):
    served = client.get(QUIZ).json()
    right = right_answers(bank, served)
    wrong = [(i + 1) % len(q["choices"]) for i, q in zip(right, served["questions"], strict=True)]
    return {"submission_id": "b" * 32, "ticket": served["ticket"], "answers": right}, wrong


def test_reconnect_after_losing_quiz_and_certificate_replies(cluster, bank, monkeypatch):
    shared, new = cluster
    member = SimpleNamespace(id="synthetic-owner")
    monkeypatch.setattr(academy.accounts, "current_user", lambda request: member)
    with new() as a:
        body, wrong = attempt(a, bank)
        grade = a.post(QUIZ, json=body).json()
        claim = {"name": "Camille Exemple", "submission_id": "d" * 32, "course": "usage", "receipts": [grade["receipt"]]}
        certificate = a.post(CERT, json=claim).json()
    now = int(time.time()) + 120
    monkeypatch.setattr(academy, "time", SimpleNamespace(time=lambda: now))
    with new() as b:
        assert b.post(QUIZ, json=body).json() == grade
        assert b.post(CERT, json=claim).json() == certificate
        assert b.post(CERT, json={**claim, "receipts": ["bad"]}).status_code == 400
        renamed = b.post(CERT, json={**claim, "name": "Robin Exemple"}).json()
        assert renamed["id"] != certificate["id"]
        for changed in ({**body, "answers": wrong}, {**body, "submission_id": "c" * 32},
                        {"ticket": body["ticket"], "answers": wrong}):
            refused = b.post(QUIZ, json=changed)
            assert refused.status_code == 409 and refused.json()["detail"]["code"] == "already_graded"
            assert {"score", "explanations", "receipt"}.isdisjoint(refused.json())
        count = len(shared.calls)
        member = SimpleNamespace(id="other")
        assert b.post(QUIZ, json=body).status_code == 409
        assert len(shared.calls) == count
    assert len(shared.rows) == 3
    decoded = [cert.verify(write[2], cert.derive_key(SECRET), kind="retry") for write, _ in shared.calls]
    assert all(set(record) == {"v", "k", "id", "iat", "d"} for record in decoded)
    wire = json.dumps([shared.calls, decoded])
    for secret in (body["ticket"], body["submission_id"], json.dumps(body["answers"]), "synthetic-owner",
                   payload(body["ticket"])["u"], claim["name"], claim["submission_id"], grade["receipt"], certificate["token"]):
        assert secret not in wire


def test_race_between_instances_keeps_only_the_first_submission(cluster, bank):
    shared, new = cluster
    with new() as a, new() as b:
        good, wrong = attempt(a, bank)
        bad = {**good, "answers": wrong}
        barrier = threading.Barrier(2)

        def submit(client, body):
            barrier.wait(5)
            return client.post(QUIZ, json=body)

        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(submit, a, good), workers.submit(submit, b, bad)]
            results = [f.result() for f in futures]
        assert sorted(r.status_code for r in results) == [200, 409]
        winner = next(i for i, r in enumerate(results) if r.status_code == 200)
        assert results[winner].json()["passed"] == (winner == 0)
        assert (b, a)[winner].post(QUIZ, json=(good, bad)[winner]).json() == results[winner].json()
    assert len(shared.rows) == 1


def test_missing_acknowledgement_preserves_the_original_grade_and_date(cluster, bank, monkeypatch):
    shared, new = cluster
    start = int(time.time())
    monkeypatch.setattr(academy, "time", SimpleNamespace(time=lambda: start))
    with new() as a:
        body, _ = attempt(a, bank)
        shared.drop_ack = True
        lost = a.post(QUIZ, json=body)
        assert lost.status_code == 502 and lost.json()["detail"]["code"] == "retry_unavailable"
        assert {"receipt", "score", "explanations"}.isdisjoint(lost.json())
    monkeypatch.setattr(academy, "time", SimpleNamespace(time=lambda: start + 40))
    with new() as b:
        shared.drop_ack = False
        grade = b.post(QUIZ, json=body).json()
        assert payload(grade["receipt"])["iat"] == start
        claim = {"name": "Robin Test", "submission_id": "a" * 32, "course": "usage", "receipts": [grade["receipt"]]}
        shared.drop_ack = True
        assert b.post(CERT, json=claim).status_code == 502
    monkeypatch.setattr(academy, "time", SimpleNamespace(time=lambda: start + 90))
    with new() as c:
        shared.drop_ack = False
        assert payload(c.post(CERT, json=claim).json()["token"])["iat"] == start + 40


def test_legacy_quiz_cannot_issue_twice_and_an_invalid_ticket_does_not_touch_redis(cluster, bank):
    shared, new = cluster
    with new() as a, new() as b:
        body, _ = attempt(a, bank)
        token = payload(body["ticket"])
        old = cert.sign({**token, "iat": int(time.time()) - cert.TICKET_TTL - 1}, cert.derive_key(SECRET))
        assert b.post(QUIZ, json={**body, "ticket": old}).status_code == 400
        assert b.post(QUIZ, json={**body, "answers": [None] * 10}).status_code == 400
        assert shared.calls == []
        legacy = {"ticket": body["ticket"], "answers": body["answers"]}
        assert a.post(QUIZ, json=legacy).json()["passed"]
        again = b.post(QUIZ, json=legacy).json()
        assert again["note"] == "already_graded" and "receipt" not in again
        assert b.post(QUIZ, json=body).status_code == 409


def test_signing_out_before_grading_preserves_the_original_attempt(cluster, bank, monkeypatch):
    shared, new = cluster
    member = SimpleNamespace(id="first")
    monkeypatch.setattr(academy.accounts, "current_user", lambda request: member)
    with new() as a, new() as b:
        body, wrong = attempt(a, bank)
        member = None
        for choices in (body["answers"], wrong):
            refused = b.post(QUIZ, json={**body, "answers": choices})
            assert refused.status_code == 409 and refused.json()["detail"]["code"] == "account_changed"
        assert not shared.calls
        member = SimpleNamespace(id="first")
        assert a.post(QUIZ, json=body).json()["score"] == 10


def test_no_redis_keeps_process_local_retries_and_tickets_from_before_the_update(bank, monkeypatch):
    counters = quota.MemoryStore()
    monkeypatch.setattr(quota, "store_from", lambda settings: counters)
    with TestClient(create_app(settings())) as local:
        body, _ = attempt(local, bank)
        old = payload(body["ticket"])
        del old["bank"]
        body["ticket"] = cert.sign(old, cert.derive_key(SECRET))
        graded = local.post(QUIZ, json=body).json()
        assert graded["passed"] and local.post(QUIZ, json=body).json() == graded
        assert not counters.data


def test_corrupt_or_substituted_cache_entries_are_not_signed(cluster, bank):
    shared, new = cluster
    with new() as a, new() as b:
        body, _ = attempt(a, bank)
        assert a.post(QUIZ, json=body).json()["passed"]
        key = next(iter(shared.rows))
        pass_quiz(b, bank, "usage")
        substitute = next(value for name, value in shared.rows.items() if name != key)
        for altered in ("", "garbage", substitute):
            shared.rows[key] = altered
            assert b.post(QUIZ, json=body).status_code == 502


@pytest.mark.parametrize("change", ("prompt", "order", "correct"))
def test_same_ids_and_choice_count_do_not_hide_a_changed_question(bank, change):
    a = make(bank)
    body, _ = attempt(a, bank)
    other = copy.deepcopy(bank)
    qid = payload(body["ticket"])["q"][0]
    q = next(question for question in other.banks["usage"] if question["id"] == qid)
    if change == "prompt":
        q["q"]["fr"] = "Question remplacée"
    elif change == "order":
        q["choices"].reverse()
    else:
        q["answer"] = (q["answer"] + 1) % len(q["choices"])
    b = make(other)
    refused = b.post(QUIZ, json=body)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "quiz_changed"
    assert a.post(QUIZ, json=body).json()["passed"]
