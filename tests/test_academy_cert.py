"""Bird Academy scoring and certificates (birds/web/academy.py, academy_cert.py, docs/ACADEMY.md § 6-7): answers never
reach the browser, the server grades from a signed ticket, receipts and certificates are HMAC-signed and bound to what
they say; a forged, altered, replayed or foreign token is refused. The exam and certificate need eight written courses:
a fixture catalogue copies course 1 under the eight ids of the plan."""

from __future__ import annotations

import base64
import json
import shutil
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from birds.web import academy
from birds.web import academy_cert as cert
from birds.web.academy_content import ACADEMY_DIR, BANK_DIR, EXAM_SIZE, QUIZ_SIZE, Content
from birds.web.server import ApiError, RateLimiter, create_app
from tests.test_web import SECRET, settings


class S:
    def __init__(self, secret=SECRET, signing="configured"):
        self.signing_secret, self.signing = secret, signing


@pytest.fixture(scope="module")
def eight(tmp_path_factory) -> Content:
    root = tmp_path_factory.mktemp("academy")
    site, bank = root / "academy", root / "bank"
    (site / "courses").mkdir(parents=True)
    bank.mkdir()
    shutil.copy(ACADEMY_DIR / "plan.json", site / "plan.json")
    shutil.copy(ACADEMY_DIR / "sources.json", site / "sources.json")
    plan = json.loads((ACADEMY_DIR / "plan.json").read_text(encoding="utf-8"))
    course = json.loads((ACADEMY_DIR / "courses" / "decouvrir.json").read_text(encoding="utf-8"))
    questions = json.loads((BANK_DIR / "decouvrir.json").read_text(encoding="utf-8"))["questions"]
    for entry in plan["courses"]:
        cid = entry["id"]
        c = {**course, "id": cid, "order": entry["order"], "hero": entry["hero"]}
        (site / "courses" / f"{cid}.json").write_text(json.dumps(c), encoding="utf-8")
        qs = [{**q, "id": q["id"].replace("decouvrir", cid)} for q in questions]
        (bank / f"{cid}.json").write_text(json.dumps({"questions": qs}), encoding="utf-8")
    return Content(site, bank)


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


def test_work_course_quiz_does_not_unlock_the_incomplete_programme():
    store = Content()
    client = make(store)
    receipt = pass_quiz(client, store, "travail")
    assert payload(receipt)["c"] == "travail"
    if set(store.plan_ids) - set(store.courses):
        assert not store.exam_open
        assert client.get("/api/academy/exam").json()["detail"]["code"] == "exam_closed"


def pass_exam(client: TestClient, store: Content, wrong: int = 0) -> dict:
    served = client.get("/api/academy/exam").json()
    answers = right_answers(store, served)
    for i in range(wrong):
        answers[i] = (answers[i] + 1) % len(served["questions"][i]["choices"])
    return client.post("/api/academy/exam", json={"ticket": served["ticket"], "answers": answers}).json()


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
    assert set(t) == {"k", "c", "q", "o", "iat", "x", "v"}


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


# ------------------------------------------------------------------ exam and certificate


def test_exam_closed_until_every_course_is_written():
    real = Content()
    if real.exam_open:
        pytest.skip("every course is written")
    c = make(real)
    r = c.get("/api/academy/exam")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "exam_closed"
    assert c.post("/api/academy/certificate", json={"name": "Camille"}).status_code == 409


def test_exam_draws_from_every_course_and_needs_80_percent(eight):
    c = make(eight)
    served = c.get("/api/academy/exam").json()
    assert len(served["questions"]) == EXAM_SIZE and served["pass"] == 0.8
    courses = {q["id"].rsplit("-q", 1)[0] for q in served["questions"]}
    assert courses == set(eight.plan_ids)
    assert pass_exam(c, eight, wrong=7)["passed"] is False  # 23 / 30
    r = pass_exam(c, eight, wrong=6)  # 24 / 30 = 80 %
    assert r["passed"] and r["score"] == 24 and cert.verify(r["receipt"], cert.derive_key(SECRET), kind="exam")


def test_certificate_issue_and_verify(eight):
    c = make(eight)
    receipts = [pass_quiz(c, eight, cid) for cid in eight.plan_ids]
    exam = pass_exam(c, eight)["receipt"]
    r = c.post("/api/academy/certificate", json={"name": "  Camille   Dupont", "lang": "fr", "receipts": receipts,
                                                 "exam": exam, "pledges": ["verifier", "sobriete", "humain"]})  # fmt: skip
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["url"] == f"/academie/certificat/{out['token']}" and out["id"].startswith("BA-")
    v = c.get(f"/api/academy/certificate/{out['token']}").json()
    assert v["valid"] and v["name"] == "Camille Dupont" and v["score"] == 30 and v["total"] == 30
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
    exam = pass_exam(c, eight)["receipt"]
    base = {"name": "Camille", "receipts": receipts, "exam": exam}

    def post(**kw):
        return c.post("/api/academy/certificate", json={**base, **kw})

    r = post(receipts=receipts[1:])
    assert r.status_code == 400 and r.json()["detail"]["code"] == "courses_missing"
    assert r.json()["detail"]["missing"] == [eight.plan_ids[0]]
    k = cert.derive_key(SECRET)
    weak = cert.sign({"k": "course", "c": eight.plan_ids[0], "s": 6, "n": 10, "iat": int(time.time())}, k)
    assert post(receipts=[weak, *receipts[1:]]).json()["detail"]["code"] == "courses_missing"  # a failed quiz
    assert post(receipts=[exam, *receipts[1:]]).json()["detail"]["code"] == "bad_receipt"  # an exam receipt as a course
    foreign = cert.sign({"k": "course", "c": eight.plan_ids[0], "s": 10, "n": 10, "iat": int(time.time())},
                        cert.derive_key(b"another-secret"))  # fmt: skip
    assert post(receipts=[foreign, *receipts[1:]]).json()["detail"]["code"] == "bad_receipt"
    low = cert.sign({"k": "exam", "s": 23, "n": 30, "iat": int(time.time())}, k)
    assert post(exam=low).json()["detail"]["code"] == "bad_exam"
    assert post(exam=receipts[0]).json()["detail"]["code"] == "bad_exam"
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
