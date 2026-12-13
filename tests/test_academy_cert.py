"""Bird Academy scoring and certificates (birds/web/academy.py, academy_cert.py, docs/ACADEMY.md § 6-7): answers stay on the
server until grading, the server grades from a signed ticket, receipts and certificates are HMAC-signed and bound to what
they say; a forged, altered, replayed or foreign token is refused. The certificates use the eight published courses
and their actual question banks."""

from __future__ import annotations

import base64
import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from birds.web import academy
from birds.web import academy_cert as cert
from birds.web.academy_content import ACADEMY_DIR, BANK_DIR, QUIZ_SIZE, Content
from birds.web.server import ApiError, RateLimiter, create_app
from tests.test_web import SECRET, settings


class S:
    def __init__(self, secret=SECRET, signing="configured"):
        self.signing_secret, self.signing = secret, signing


@pytest.fixture(scope="module")
def eight() -> Content:
    return Content()


def make(store: Content, s: S | None = None, per_minute: int = 0) -> TestClient:
    app = FastAPI()  # ApiError is an HTTPException: FastAPI answers {"detail": {code, message, …}} as the server does
    academy.register(app, s or S(), same_origin=lambda r: None, client_ip=lambda r: "203.0.113.7", api_error=ApiError,
                     limiter=RateLimiter(per_minute), store=lambda: store)  # fmt: skip
    return TestClient(app)


def payload(token: str) -> dict:
    head = token.split(".")[0]
    return json.loads(base64.urlsafe_b64decode(head + "=" * (-len(head) % 4)))


def right_answers(store: Content, served: dict) -> list[int]:
    index = {q["id"]: q for qs in store.banks.values() for q in qs}
    t = payload(served["ticket"])
    return [perm.index(index[qid]["answer"]) for qid, perm in zip(t["q"], t["o"], strict=True)]


def pass_quiz(client: TestClient, store: Content, cid: str) -> str:
    served = client.get(f"/api/academy/quiz/{cid}").json()
    r = client.post(
        f"/api/academy/quiz/{cid}", json={"ticket": served["ticket"], "answers": right_answers(store, served)}
    )
    assert r.status_code == 200 and r.json()["passed"], r.text
    return r.json()["receipt"]


# ------------------------------------------------------------------ tokens


def test_sign_verify_and_every_refusal():
    k = cert.derive_key(SECRET)
    tok = cert.sign({"k": "course", "c": "decouvrir", "s": 9, "n": 10, "iat": int(time.time())}, k)
    assert cert.verify(tok, k, kind="course")["c"] == "decouvrir"
    head, mac = tok.split(".")
    forged = base64.urlsafe_b64encode(json.dumps({**payload(tok), "s": 10}).encode()).decode().rstrip("=")
    cases = {
        "signature": [f"{forged}.{mac}", tok[:-2] + ("AA" if tok[-2:] != "AA" else "BB")],
        "format": ["", "nodot", "a.b.c", "x" * 5000],
    }
    for reason, tokens in cases.items():
        for bad in tokens:
            with pytest.raises(cert.BadToken) as e:
                cert.verify(bad, k, kind="course")
            assert e.value.reason in (reason, "format", "signature"), bad
    with pytest.raises(cert.BadToken) as e:
        cert.verify(tok, cert.derive_key(b"another-secret"), kind="course")
    assert e.value.reason == "signature"
    with pytest.raises(cert.BadToken) as e:
        cert.verify(tok, k, kind="exam")
    assert e.value.reason == "kind"
    old = cert.sign({"k": "ticket", "iat": int(time.time()) - cert.TICKET_TTL - 5}, k)
    with pytest.raises(cert.BadToken) as e:
        cert.verify(old, k, kind="ticket", ttl=cert.TICKET_TTL)
    assert e.value.reason == "expired"
    future = cert.sign({"k": "ticket", "iat": int(time.time()) + 3600}, k)
    with pytest.raises(cert.BadToken) as e:
        cert.verify(future, k, kind="ticket", ttl=cert.TICKET_TTL)
    assert e.value.reason == "future"


def test_short_id_is_stable_and_bound_to_the_key():
    k = cert.derive_key(SECRET)
    tok = cert.sign({"k": "cert", "n": "Camille", "iat": 1}, k)
    sid = cert.short_id(tok, k)
    assert sid == cert.short_id(tok, k) and sid.startswith("BA-") and len(sid) == 22
    assert sid != cert.short_id(tok, cert.derive_key(b"x" * 32))
    assert cert.normalize_id(sid.lower().replace("-", " ")) == sid
    assert sid in cert.revoked_ids(f"BA-0000-0000-0000-0000, {sid.lower()}")


@pytest.mark.parametrize(("raw", "out"), [("  Camille   Dupont ", "Camille Dupont"), ("Zoë Ångström", "Zoë Ångström"),
                                          ("Jean-Pierre O'Neil", "Jean-Pierre O'Neil")])  # fmt: skip
def test_name_normalization(raw, out):
    assert cert.normalize_name(raw) == out


@pytest.mark.parametrize("raw", ["", "A", "x" * 61, "12345", "Eve‮esreveR", "Bob​by", "Al\u0000ice", None, 42])
def test_names_refused(raw):
    with pytest.raises(ValueError):
        cert.normalize_name(raw)


# ------------------------------------------------------------------ quiz


def test_quiz_is_served_without_answers(eight):
    c = make(eight)
    served = c.get("/api/academy/quiz/decouvrir").json()
    assert len(served["questions"]) == QUIZ_SIZE and served["pass"] == 0.7
    text = json.dumps(served)
    assert '"answer"' not in text and '"why"' not in text and '"exam"' not in text
    t = payload(served["ticket"])  # the ticket holds ids and permutations, never the answers
    assert set(t) == {"k", "c", "q", "o", "iat", "x", "v", "bank"}
    assert len(t["bank"]) == 32  # opaque, per-ticket keyed digest, not a list of answers
    assert served["expires"] == t["iat"] + cert.TICKET_TTL


def test_quiz_grading_explanations_and_receipt(eight):
    c = make(eight)
    served = c.get("/api/academy/quiz/langage").json()
    good = right_answers(eight, served)
    bad = [(a + 1) % len(q["choices"]) for a, q in zip(good, served["questions"], strict=True)]
    r = c.post("/api/academy/quiz/langage", json={"ticket": served["ticket"], "answers": bad}).json()
    assert r["score"] == 0 and not r["passed"] and "receipt" not in r
    assert all(not e["ok"] and e["why"] for e in r["explanations"])
    served = c.get("/api/academy/quiz/langage").json()
    answers = right_answers(eight, served)
    answers[:3] = [None, -1, 99]  # 7 / 10 is exactly the pass mark
    r = c.post("/api/academy/quiz/langage", json={"ticket": served["ticket"], "answers": answers}).json()
    assert r["score"] == 7 and r["passed"]
    rec = cert.verify(r["receipt"], cert.derive_key(SECRET), kind="course")
    assert rec["c"] == "langage" and rec["s"] == 7 and rec["n"] == 10
    assert [e["answer"] for e in r["explanations"]] == right_answers(eight, served)


def test_ticket_replay_tamper_and_other_quiz(eight):
    c = make(eight)
    served = c.get("/api/academy/quiz/decouvrir").json()
    body = {"ticket": served["ticket"], "answers": right_answers(eight, served)}
    first = c.post("/api/academy/quiz/decouvrir", json=body).json()
    assert first["passed"] and first["receipt"]
    again = c.post("/api/academy/quiz/decouvrir", json=body).json()  # the same ticket gives no second receipt
    assert not again["passed"] and "receipt" not in again and again["note"] == "already_graded"
    r = c.post("/api/academy/quiz/usage", json=body)  # a ticket of another quiz
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_ticket"
    t = payload(served["ticket"])
    t["o"] = [[0, 1, 2, 3][: len(p)] for p in t["o"]]  # choose the permutation: the signature breaks
    forged = (
        base64.urlsafe_b64encode(json.dumps(t).encode()).decode().rstrip("=") + "." + served["ticket"].split(".")[1]
    )
    r = c.post("/api/academy/quiz/decouvrir", json={"ticket": forged, "answers": body["answers"]})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_ticket"
    r = c.post("/api/academy/quiz/decouvrir", json={"ticket": served["ticket"], "answers": [0, 1]})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_answers"
    other = make(eight, S(secret=b"another-secret"))  # another deployment's key
    r = other.post("/api/academy/quiz/decouvrir", json=body)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_ticket"


@pytest.mark.parametrize("passed", [True, False])
def test_recover_lost_quiz_response_only_for_exact_submission(eight, monkeypatch, passed):
    client = make(eight)
    url = "/api/academy/quiz/travail"
    served = client.get(url).json()
    right = right_answers(eight, served)
    wrong = [(i + 1) % len(q["choices"]) for i, q in zip(right, served["questions"], strict=True)]
    body = {"ticket": served["ticket"], "submission_id": "a" * 32, "answers": right if passed else wrong}
    issued = []
    sign = cert.sign

    def record(payload, key):
        issued.append(payload["k"])
        return sign(payload, key)

    monkeypatch.setattr(cert, "sign", record)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: client.post(url, json=body).json(), range(3)))
    assert results[0]["passed"] is passed
    assert results[0] == results[1] == results[2]
    assert issued == (["course"] if passed else [])
    for changed in (
        {**body, "submission_id": "b" * 32},
        {**body, "answers": wrong if passed else right},
        {"ticket": body["ticket"], "answers": body["answers"]},
    ):
        denied = client.post(url, json=changed)
        assert denied.status_code == 409 and denied.json()["detail"]["code"] == "already_graded"
        assert {"receipt", "explanations", "score"}.isdisjoint(denied.json())
    assert client.post(url, json=body).json() == results[0]
    assert issued == (["course"] if passed else [])


def test_submission_stays_with_original_quiz_account(eight, monkeypatch):
    client = make(eight)
    url = "/api/academy/quiz/usage"
    owner = SimpleNamespace(id="first")
    member = owner
    monkeypatch.setattr(academy.accounts, "current_user", lambda request: member)
    served = client.get(url).json()
    body = {"ticket": served["ticket"], "submission_id": "c" * 32, "answers": right_answers(eight, served)}
    assert client.post(url, json={**body, "submission_id": "invalid"}).status_code == 400
    first = None
    for _ in range(2):
        for other in (SimpleNamespace(id="other"), None):
            member = other
            refused = client.post(url, json=body)
            assert refused.status_code == 409 and refused.json()["detail"]["code"] == "account_changed"
            assert {"receipt", "explanations", "score"}.isdisjoint(refused.json())
        member = owner
        grade = client.post(url, json=body).json()
        assert payload(grade["receipt"])["u"] == payload(served["ticket"])["u"]
        if first is not None:
            assert grade == first
        else:
            first = grade


def test_stale_ticket_cannot_grade_fewer_questions_or_changed_choices(eight):
    client = make(eight)
    served = client.get("/api/academy/quiz/usage").json()
    original = payload(served["ticket"])
    answers = right_answers(eight, served)
    for fields in (
        {"q": original["q"][:1], "o": original["o"][:1]},
        {"q": [original["q"][0]] * QUIZ_SIZE},
        {"o": [original["o"][0][:-1], *original["o"][1:]]},
    ):
        ticket = cert.sign({**original, **fields}, cert.derive_key(SECRET))
        refused = client.post("/api/academy/quiz/usage", json={"ticket": ticket, "answers": answers})
        assert refused.status_code == 400 and refused.json()["detail"]["code"] == "bad_ticket"


def test_body_limits_and_unknown_quiz(eight):
    c = make(eight)
    assert (
        c.post(
            "/api/academy/quiz/decouvrir", content=b"x" * 20000, headers={"content-type": "application/json"}
        ).status_code
        == 413
    )
    assert c.post("/api/academy/quiz/decouvrir", content=b"[1,2]").json()["detail"]["code"] == "bad_json"
    assert c.get("/api/academy/quiz/inconnu").status_code == 404
    assert c.get("/api/academy/quiz/..%2F..").status_code == 404


def test_rate_limit(eight):
    c = make(eight, per_minute=3)
    codes = [c.get("/api/academy/quiz/decouvrir").status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]


# ------------------------------------------------------------------ course and final certificates


def test_published_programme_offers_eight_quizzes_and_no_separate_exam(eight):
    assert len(eight.plan_ids) == 8
    assert set(eight.plan_ids) == set(eight.courses) == set(eight.banks)
    assert sum(len(c["lessons"]) for c in eight.courses.values()) == 55
    assert eight.certificate_open and eight.catalog()["certificate"]["open"]
    assert "exam" not in eight.catalog()
    assert all(eight.quiz_open(cid) for cid in eight.plan_ids)
    client = make(eight)
    assert client.get("/api/academy/exam").status_code == 404
    assert client.post("/api/academy/exam", json={}).status_code == 404


def test_each_quiz_covers_every_lesson_once_or_more_without_duplicate_questions(eight):
    client = make(eight)
    for cid in eight.plan_ids:
        questions = {q["id"]: q["lesson"] for q in eight.banks[cid]}
        expected = {lesson["id"] for lesson in eight.courses[cid]["lessons"]}
        for _ in range(5):
            served = client.get(f"/api/academy/quiz/{cid}").json()
            ids = [q["id"] for q in served["questions"]]
            assert len(ids) == len(set(ids)) == QUIZ_SIZE
            assert {questions[qid] for qid in ids} == expected
            assert payload(served["ticket"])["q"] == ids


def test_missing_bank_blocks_only_that_course_and_final_certificate(eight, tmp_path):
    for cid in eight.plan_ids:
        if cid != "societe":
            shutil.copy(BANK_DIR / f"{cid}.json", tmp_path)
    partial = Content(ACADEMY_DIR, tmp_path)
    assert set(partial.courses) == set(eight.plan_ids)
    assert not partial.certificate_open and not partial.catalog()["certificate"]["open"]
    client = make(partial)
    assert client.get("/api/academy/quiz/societe").status_code == 404
    data = {"name": "Camille", "receipts": [pass_quiz(client, partial, "travail")]}
    assert client.post("/api/academy/certificate", json={**data, "course": "travail"}).status_code == 200
    assert client.post("/api/academy/certificate", json={**data, "course": "societe"}).status_code == 400
    blocked = client.post("/api/academy/certificate", json=data)
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "certificate_closed"


def test_eight_course_certificates_then_final_without_exhausting_real_rate_limit(eight):
    with TestClient(create_app(settings())) as c:
        receipts = []
        for i, cid in enumerate(eight.plan_ids):
            served = c.get(f"/api/academy/quiz/{cid}").json()
            answers = right_answers(eight, served)
            wrong = i % 4
            answers[:wrong] = [None] * wrong
            result = c.post(f"/api/academy/quiz/{cid}", json={"ticket": served["ticket"], "answers": answers})
            receipts.append(result.json()["receipt"])
            data = {"name": "Alex Taylor", "lang": "en", "course": cid, "receipts": [receipts[-1]]}
            issued = c.post("/api/academy/certificate", json=data)
            assert issued.status_code == 200, issued.text
            row = issued.json()
            assert row["scope"] == "course" and row["course"] == cid
            assert row["url"] == "/en/academy/certificate/" + row["token"]
            assert payload(row["token"])["scope"] == "course"
            check = c.get("/api/academy/certificate/" + row["token"]).json()
            assert check["valid"] and check["scope"] == "course" and not check["legacy_exam"]
            assert check["course"] == cid and [q["id"] for q in check["courses"]] == [cid]
            assert check["score"] == 10 - wrong and check["total"] == 10
        # The order in the browser need not be the order of the courses in the plan.
        final = c.post("/api/academy/certificate", json={"name": "Alex Taylor", "receipts": receipts[::-1]})
        assert final.status_code == 200, final.text
        check = c.get("/api/academy/certificate/" + final.json()["token"]).json()
        assert check["valid"] and check["scope"] == "final" and check["course"] is None
        assert [x["id"] for x in check["courses"]] == eight.plan_ids
        assert (check["score"], check["total"]) == (68, 80)


def test_old_anonymous_passes_and_issued_certificates_keep_their_meaning(eight):
    c = make(eight)
    key = cert.derive_key(SECRET)
    # The old format had no scope. Its final exam grade is not an aggregate quiz grade.
    legacy = cert.sign(
        {
            "k": "cert",
            "n": "Charlie Test",
            "l": "fr",
            "s": 24,
            "t": 30,
            "iat": 1600000000,
            "c": eight.plan_ids,
            "p": ["verifier"],
        },
        key,
    )
    verified = c.get("/api/academy/certificate/" + legacy).json()
    assert verified["valid"] and verified["legacy_exam"] and verified["scope"] == "final"
    assert (verified["score"], verified["total"]) == (24, 30)
    assert verified["id"] == cert.short_id(legacy, key) and verified["url"].endswith(legacy)
    receipts = [
        cert.sign({"k": "course", "c": cid, "s": 7, "n": 10, "iat": int(time.time()) - 86400}, key)
        for cid in eight.plan_ids
    ]
    final = c.post("/api/academy/certificate", json={"name": "Charlie Test", "receipts": receipts}).json()
    checked = c.get("/api/academy/certificate/" + final["token"]).json()
    assert not checked["legacy_exam"] and (checked["score"], checked["total"]) == (56, 80)
    one = {"name": "Charlie Test", "receipts": receipts[:1], "course": eight.plan_ids[0]}
    assert c.post("/api/academy/certificate", json=one).json()["scope"] == "course"


def test_lost_certificate_reply_keeps_one_id_and_rechecks_receipts(eight, monkeypatch):
    client = make(eight)
    cid = eight.plan_ids[0]
    receipt = pass_quiz(client, eight, cid)
    url = "/api/academy/certificate"
    body = {"submission_id": "d" * 32, "name": "Camille Test", "course": cid, "receipts": [receipt]}
    first = client.post(url, json=body).json()
    monkeypatch.setattr(academy, "time", SimpleNamespace(time=lambda: payload(first["token"])["iat"] + 5))
    assert client.post(url, json=body).json() == first
    assert client.post(url, json={**body, "receipts": ["bad"]}).status_code == 400
    renamed = client.post(url, json={**body, "name": "Sam Test"}).json()
    assert renamed["id"] != first["id"] and payload(renamed["token"])["n"] == "Sam Test"
    assert "submission_id" not in payload(first["token"])


def test_course_requires_one_matching_pass_and_cannot_be_upgraded(eight):
    c = make(eight)
    first, second = eight.plan_ids[:2]
    one, two = pass_quiz(c, eight, first), pass_quiz(c, eight, second)
    data = {"name": "Camille", "receipts": [one]}
    for fields in (
        {},
        {"course": None},
        {"course": ""},
        {"course": "unknown"},
        {"course": second},
        {"course": first, "receipts": [one, two]},
        {"course": first, "receipts": []},
        {"receipts": [one] * 8},
        {"scope": "final", "score": 80, "total": 80},
    ):
        assert c.post("/api/academy/certificate", json={**data, **fields}).status_code == 400
    issued = c.post("/api/academy/certificate", json={**data, "course": first}).json()
    p = payload(issued["token"])
    p.update(scope="final", c=eight.plan_ids)
    altered = (
        base64.urlsafe_b64encode(json.dumps(p).encode()).decode().rstrip("=") + "." + issued["token"].split(".")[1]
    )
    assert c.get("/api/academy/certificate/" + altered).json() == {"valid": False, "reason": "signature"}
    assert (
        c.post("/api/academy/certificate", json={**data, "course": first, "receipts": [issued["token"]]}).status_code
        == 400
    )


def test_certificate_issue_and_verify(eight):
    c = make(eight)
    receipts = [pass_quiz(c, eight, cid) for cid in eight.plan_ids]
    r = c.post("/api/academy/certificate", json={"name": "  Camille   Dupont", "lang": "fr", "receipts": receipts,
                                                 "pledges": ["verifier", "sobriete", "humain"]})  # fmt: skip
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["url"] == f"/academie/certificat/{out['token']}" and out["id"].startswith("BA-")
    v = c.get(f"/api/academy/certificate/{out['token']}").json()
    assert v["valid"] and v["name"] == "Camille Dupont" and v["score"] == 80 and v["total"] == 80
    assert v["id"] == out["id"] and [x["id"] for x in v["courses"]] == eight.plan_ids
    assert v["pledges"] == ["verifier", "sobriete", "humain"]
    assert v["url"].endswith(out["url"]) and v["qr"]["size"] >= 21 and v["qr"]["path"].startswith("M")
    # altered: another name in the payload, same signature
    p = payload(out["token"])
    p["n"] = "Mallory"
    alt = base64.urlsafe_b64encode(json.dumps(p).encode()).decode().rstrip("=") + "." + out["token"].split(".")[1]
    assert c.get(f"/api/academy/certificate/{alt}").json() == {"valid": False, "reason": "signature"}
    # another deployment's key does not vouch for it
    assert (
        make(eight, S(secret=b"another-secret")).get(f"/api/academy/certificate/{out['token']}").json()["valid"]
        is False
    )


def test_certificate_refusals(eight, monkeypatch):
    c = make(eight)
    receipts = [pass_quiz(c, eight, cid) for cid in eight.plan_ids]
    base = {"name": "Camille", "receipts": receipts}

    def post(**kw):
        return c.post("/api/academy/certificate", json={**base, **kw})

    r = post(receipts=receipts[1:])
    assert r.status_code == 400 and r.json()["detail"]["code"] == "courses_missing"
    assert r.json()["detail"]["missing"] == [eight.plan_ids[0]]
    k = cert.derive_key(SECRET)
    weak = cert.sign({"k": "course", "c": eight.plan_ids[0], "s": 6, "n": 10, "iat": int(time.time())}, k)
    assert post(receipts=[weak, *receipts[1:]]).json()["detail"]["code"] == "courses_missing"  # a failed quiz
    exam = cert.sign({"k": "exam", "s": 30, "n": 30, "iat": int(time.time())}, k)
    assert post(receipts=[exam, *receipts[1:]]).json()["detail"]["code"] == "bad_receipt"  # an exam receipt as a course
    foreign = cert.sign({"k": "course", "c": eight.plan_ids[0], "s": 10, "n": 10, "iat": int(time.time())},
                        cert.derive_key(b"another-secret"))  # fmt: skip
    assert post(receipts=[foreign, *receipts[1:]]).json()["detail"]["code"] == "bad_receipt"
    assert post(exam=exam, receipts=receipts[1:]).json()["detail"]["code"] == "courses_missing"
    expired = cert.sign({**payload(receipts[0]), "iat": int(time.time()) - cert.RECEIPT_TTL - 60}, k)
    assert post(receipts=[expired, *receipts[1:]]).json()["detail"]["code"] == "bad_receipt"
    for fields in ({"n": 1, "s": 1}, {"n": 10, "s": 11}, {"s": True}, {"s": "10"}):
        invalid = cert.sign({**payload(receipts[0]), **fields}, k)
        assert post(receipts=[invalid, *receipts[1:]]).json()["detail"]["code"] == "courses_missing"
    assert post(name="Eve‮esreveR").json()["detail"]["code"] == "name_chars"
    assert post(name="A").json()["detail"]["code"] == "name_length"
    assert post(pledges=["verifier", "verifier"]).json()["detail"]["code"] == "bad_pledges"
    assert post(pledges=["inconnu"]).json()["detail"]["code"] == "bad_pledges"
    assert post(receipts="nope").json()["detail"]["code"] == "bad_receipts"
    # revoked by its short ID (BIRD_ACADEMY_REVOKED)
    out = post().json()
    monkeypatch.setenv("BIRD_ACADEMY_REVOKED", out["id"])
    assert c.get(f"/api/academy/certificate/{out['token']}").json()["reason"] == "revoked"


def test_ephemeral_signing_turns_certificates_off(eight):
    c = make(eight, S(signing="ephemeral"))
    r = c.post("/api/academy/certificate", json={"name": "Camille"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "certificate_unavailable"
    r = c.get("/api/academy/certificate/abcdefgh.ijklmnop")
    assert r.status_code == 503 and r.json() == {"valid": False, "reason": "unavailable"}


def test_wired_in_the_real_server():
    with TestClient(create_app(settings())) as c:
        served = c.get("/api/academy/quiz/decouvrir")
        assert served.status_code == 200
        r = c.post("/api/academy/quiz/decouvrir", json={"ticket": served.json()["ticket"], "answers": [0] * QUIZ_SIZE},
                   headers={"origin": "https://evil.example"})  # fmt: skip
        assert r.status_code == 403  # cross-origin posts are refused, as everywhere in the API
        assert c.get("/api/academy/certificate/abcdefgh.ijklmnop").json() == {"valid": False, "reason": "signature"}
