"""The daily quota of visitors without an account, through the API (docs/QUOTAS.md): admission of /api/chat, the
429 and its headers, refunds and agent supplements by ticket, /api/health, where the quota never applies, the
optional shared store and the relay's daily cap. Scripted model, no network."""

from __future__ import annotations

import json
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.harness.llm import EndpointError
from birds.web import assets
from birds.web import quota as Q
from birds.web.server import create_app
from birds.web.settings import Settings

H = Q.HOLD_MICROS  # what a turn costs a visitor when nothing was measured (0.01 credit)
SECRET = b"q" * 32
NOON = datetime(2026, 11, 30, 12, 0, tzinfo=ZoneInfo("Europe/Paris")).timestamp()
MIDNIGHT = int(NOON) + 12 * 3600
MSG = {"messages": [{"role": "user", "content": "bonjour"}]}


class Model:
    """A hosted model that answers; « panne » fails like a sleeping endpoint, « bug » like a crash, « équipe »
    starts a Mode Agent team when the request lets it."""

    kind, model, tools = "completions", "fake-4b", []

    def __init__(self):
        self.requests = []

    def run(self, request, ctx) -> None:
        self.requests.append(request)
        text = request.messages[-1]["content"]
        if "panne" in text:
            raise EndpointError("waking", "the endpoint is waking up")
        if "bug" in text:
            raise RuntimeError("boom")
        if "équipe" in text and request.agent != "off":
            ctx.emit({"type": "agent_start", "run": "r1", "plan": []})
        ctx.emit({"type": "answer", "content": "ok", "sources": [], "files": [], "draft_email": None})
        if "seul" in text:  # the real backends end with « final » (the page stops its main read there)
            ctx.emit({"type": "final", "pending": []})


def make(messages=3, agent=1, **kw):
    kw.setdefault("signing", "configured")
    s = Settings(demo_delay=0.0, rate_limit=0, signing_secret=SECRET, anon_daily_messages=messages,
                 anon_daily_agent=agent, **kw)  # fmt: skip
    model = Model()
    app = create_app(s, server_backend=model)
    clock = [NOON]
    app.state.quota_clock = lambda: clock[0]
    return app, model, clock


def events(response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def chat(client, text="bonjour", **body):
    return client.post("/api/chat", json={"messages": [{"role": "user", "content": text}], **body})


def left(client) -> dict:
    return client.get("/api/health").json()["quota"]


# ---------------------------------------------------------------- admission and the 429


def test_turns_are_counted_then_refused_with_a_stable_code_and_headers(capsys):
    app, model, _ = make(messages=3)
    with TestClient(app) as c:
        assert left(c) == {"credits": {"limit": 3 * H, "remaining": 3 * H, "warn_at": H}, "messages": None,
                           "agent": None,  # no count of missions: Mode Agent uses credits like any turn
                           "warn_at": 0, "reset_at": MIDNIGHT, "reset_in": 43200, "tier": "anon"}  # fmt: skip
        for i in range(3):
            r = chat(c)
            assert r.status_code == 200
            # the day's credits, in micro-credits: a turn holds 0.01 credit, kept when nothing was measured
            # while the turn runs the page reads the balance without the hold still pending (the first message
            # never says « half of your credits left »); the cookie already holds it
            assert r.headers["ratelimit-limit"] == str(3 * H) and r.headers["ratelimit-remaining"] == str((3 - i) * H)
            assert r.headers["ratelimit-reset"] == "43200"
            ev = events(r)
            assert ev[0]["quota"]["credits"]["remaining"] == (3 - i) * H and "ticket" not in ev[0]
            assert [e["type"] for e in ev[1:]] == ["answer", "quota", "done"]
            # nothing measured: the hold is the turn's cost, said at the end without a ticket
            assert ev[2] == {"type": "quota", "quota": {**left(c)}} and left(c)["credits"]["remaining"] == (2 - i) * H
        r = chat(c)
        assert r.status_code == 429
        assert r.headers["retry-after"] == "43200"
        assert (r.headers["ratelimit-limit"], r.headers["ratelimit-remaining"], r.headers["ratelimit-reset"]) == (
            str(3 * H),
            "0",
            "43200",
        )
        detail = r.json()["detail"]
        assert detail["code"] == "quota_reached" and "account" in detail["message"]
        assert detail["quota"] == {"scope": "credits", **left(c)} and detail["quota"]["credits"]["remaining"] == 0 * H
        assert len(model.requests) == 3  # the model was not called for the refused turn
        assert r.headers["cache-control"] == "no-store"
    out = capsys.readouterr().out
    assert '{"event": "quota", "scope": "credits", "refused": true}' in out
    assert "testclient" not in out  # no address in the log


def test_the_cookie_is_httponly_strict_api_only_and_secure_on_https():
    app, _, _ = make()
    with TestClient(app) as c:
        cookie = chat(c).headers["set-cookie"]
        parts = cookie.split("; ")
        assert parts[0].startswith("bird_q=") and {"HttpOnly", "SameSite=Strict", "Path=/api", "Max-Age=43200"} <= set(
            parts
        )
        assert "Secure" not in parts and len(parts[0]) < 320
        assert "set-cookie" not in c.get("/api/health").headers  # reading the state never writes
        assert "set-cookie" not in c.get("/").headers
    with TestClient(app, base_url="https://www.askbird.io") as c:
        assert "Secure" in chat(c).headers["set-cookie"].split("; ")
    with TestClient(app) as c:
        assert "Secure" in c.post("/api/chat", json=MSG, headers={"X-Forwarded-Proto": "https"}).headers["set-cookie"]


def test_the_next_day_starts_again():
    app, _, clock = make(messages=2)
    with TestClient(app) as c:
        assert [chat(c).status_code for _ in range(3)] == [200, 200, 429]
        clock[0] = NOON + 12 * 3600 + 1
        q = left(c)
        assert q["credits"]["remaining"] == 2 * H and q["reset_at"] == MIDNIGHT + 86400
        assert chat(c).status_code == 200


def test_rate_limited_keeps_its_own_code_and_costs_nothing():
    s = Settings(demo_delay=0.0, rate_limit=2, signing="configured", signing_secret=SECRET, anon_daily_messages=5)
    with TestClient(create_app(s, server_backend=Model())) as c:
        assert chat(c).status_code == 200
        assert c.get("/api/health").status_code == 200  # health is not rate limited
        assert chat(c).status_code == 200
        r = chat(c)
        assert r.status_code == 429 and r.json()["detail"]["code"] == "rate_limited"
        assert "quota" not in r.json()["detail"]
        assert 0 < int(r.headers["retry-after"]) == r.json()["detail"]["retry_after"] <= 60
        assert left(c)["credits"]["remaining"] == 3 * H


def test_a_request_refused_by_a_validation_costs_nothing():
    app, model, _ = make(messages=3)
    with TestClient(app) as c:
        assert c.post("/api/chat", json={"messages": []}).status_code == 422
        assert c.post("/api/chat", json={"messages": [{"role": "assistant", "content": "x"}]}).status_code == 422
        long = [{"role": "user", "content": "x" * 200_000}]  # too long (a long conversation is trimmed, not refused)
        assert c.post("/api/chat", json={"messages": long}).status_code == 413
        assert chat(c, approved=["forged.token"]).status_code == 400
        assert chat(c, agent_slice="forged.token-forged").status_code == 400
        assert left(c)["credits"]["remaining"] == 3 * H and not model.requests


def test_a_cookie_that_cannot_be_read_never_refuses_anyone():
    app, _, _ = make(messages=1)
    with TestClient(app) as c:
        assert [chat(c).status_code for _ in range(2)] == [200, 429]
        c.cookies.clear()
        forged = c.post("/api/chat", json=MSG, headers={"Cookie": "bird_q=tampered.value"})
        assert forged.status_code == 200  # forged: a new counter, never an error
    with TestClient(app) as c:  # cookies blocked: every turn starts from a new counter (bounded only by stage 2)
        for _ in range(4):
            c.cookies.clear()
            assert chat(c).status_code == 200


# ---------------------------------------------------------------- refunds and the Mode Agent


def test_a_turn_that_fails_on_the_server_is_refunded_by_ticket():
    app, _, _ = make(messages=3)
    with TestClient(app) as c:
        for word in ("panne", "bug"):
            ev = events(chat(c, word))
            assert [e["type"] for e in ev] == ["quota", "error", "quota", "done"]
            ticket = ev[2]["ticket"]
            assert left(c)["credits"]["remaining"] == 2 * H  # counted until the page posts the ticket
            r = c.post("/api/quota", json={"ticket": ticket})
            assert r.status_code == 200 and r.json()["applied"] is True
            assert r.json()["quota"]["credits"]["remaining"] == 3 * H == left(c)["credits"]["remaining"]
            assert "bird_q=" in r.headers["set-cookie"]
            again = c.post("/api/quota", json={"ticket": ticket})  # played again: nothing more
            assert again.json()["applied"] is False and again.json()["quota"]["credits"]["remaining"] == 3 * H
        assert c.post("/api/quota", json={"ticket": "nonsense"}).json()["applied"] is False
        assert c.post("/api/quota", json={}).json()["quota"] == left(c)
        assert c.post("/api/quota", json={"ticket": "x"}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_a_ticket_of_another_browser_changes_nothing():
    app, _, _ = make(messages=3)
    with TestClient(app) as a, TestClient(app) as b:
        ticket = events(chat(a, "panne"))[2]["ticket"]
        chat(b)
        assert b.post("/api/quota", json={"ticket": ticket}).json()["applied"] is False
        assert left(b)["credits"]["remaining"] == 2 * H


@pytest.mark.parametrize("crew", [False, True], ids=["work_continue", "agent_slice"])
def test_automatic_checkpoint_before_close_timeout_keeps_one_charge(crew):
    app, model, _ = make(messages=3, agent=1, max_seconds=0.5, chat_overrun_seconds=0.1)
    run_id = uuid4().hex

    def run(request, ctx):
        if request.resume or request.agent_slice:
            ctx.emit({"type": "answer", "content": "ok"})
            return
        if crew:
            ctx.emit({"type": "agent_start", "run": run_id})
            token = ctx.sign({"k": "crew_slice", "run": run_id, "slice": 1})
            ctx.emit({"type": "agent_slice", "auto": True, "token": token})
        else:
            token = ctx.sign({"k": "work", "tool": "", "arguments": {}, "state": {"gen": 1}})
            ctx.emit({"type": "work_continue", "token": token})
        ctx.cancel.wait(5)  # the handoff reached the page, only cleanup stalled

    model.run = run
    with TestClient(app) as c:
        assets.version()
        agent = "on" if crew else "auto"
        first = events(chat(c, agent=agent))
        assert first[-1]["type"] == "done"
        assert not any(e["type"] == "error" or "ticket" in e for e in first)
        token = next(e["token"] for e in first if "token" in e)
        continuation = {"agent_slice": token} if crew else {"approved": [token]}
        resumed = events(chat(c, agent=agent, **continuation))
        assert [e["type"] for e in resumed] == ["quota", "answer", "quota", "done"]
        assert chat(c, agent=agent, **continuation).status_code == 409
        quota = left(c)
        # each part of the turn held its credits once (nothing measured here), the refused replay nothing
        assert quota["credits"]["remaining"] == 1 * H and quota["agent"] is None


@pytest.mark.parametrize("checkpoint", ["none", "manual", "invalid"])
def test_close_timeout_without_automatic_checkpoint_still_refunds(checkpoint):
    app, model, _ = make(messages=1, agent=1, max_seconds=0.5, chat_overrun_seconds=0.1)

    def run(request, ctx):
        ctx.emit({"type": "agent_start"})
        if checkpoint == "manual":
            token = ctx.sign({"k": "crew_slice", "run": uuid4().hex, "slice": 1})
            ctx.emit({"type": "agent_slice", "auto": False, "token": token})
        elif checkpoint == "invalid":
            ctx.emit({"type": "work_continue", "token": "invalid"})
        ctx.cancel.wait(5)

    model.run = run
    with TestClient(app) as c:
        assets.version()
        ev = events(chat(c, agent="on"))
        assert [e["type"] for e in ev[-3:]] == ["error", "quota", "done"]
        assert ev[-3]["code"] == "timeout"
        refund = c.post("/api/quota", json={"ticket": ev[-2]["ticket"]}).json()
        assert refund["applied"] is True
        quota = left(c)
        assert quota["credits"]["remaining"] == H and quota["agent"] is None


def test_agent_mode_has_no_cap_of_its_own_only_the_credits():
    app, model, _ = make(messages=3, agent=1)  # the old « one mission a day » no longer refuses anything
    with TestClient(app) as c:
        for used in (1, 2, 3):
            r = chat(c, "équipe", agent="on")
            assert r.status_code == 200 and model.requests[-1].agent == "on"
            assert "agent_start" in [e["type"] for e in events(r)] and "ticket" not in r.text
            assert left(c)["agent"] is None and left(c)["credits"]["remaining"] == (3 - used) * H
        r = chat(c, "équipe", agent="on")
        d = r.json()["detail"]
        assert r.status_code == 429 and d["code"] == "quota_reached" and d["quota"]["scope"] == "credits"
        assert "mission" not in r.text


def test_the_next_segment_of_a_mission_stops_cleanly_when_the_credits_are_used_up():
    app, model, _ = make(messages=1, agent=0)
    run_id = uuid4().hex

    def run(request, ctx):
        model.requests.append(request)
        if not request.agent_slice:
            ctx.emit({"type": "agent_start", "run": run_id})
            ctx.emit({"type": "agent_slice", "auto": True, "token": ctx.sign({"k": "crew_slice", "run": run_id, "slice": 1})})
        ctx.emit({"type": "answer", "content": "ok"})

    model.run = run
    with TestClient(app) as c:
        first = events(chat(c, agent="on"))
        token = next(e["token"] for e in first if "token" in e)
        r = chat(c, agent="on", agent_slice=token)
        d = r.json()["detail"]
        assert r.status_code == 429 and d["code"] == "quota_reached" and d["quota"]["scope"] == "credits"
        assert len(model.requests) == 1  # the model is not called; the work done so far stays in the conversation
        # the segment's state was not spent by the refusal: with credits again, the mission goes on
        app.state.quota_clock = lambda: MIDNIGHT + 1
        assert chat(c, agent="on", agent_slice=token).status_code == 200 and len(model.requests) == 2


def test_a_team_decided_in_auto_uses_the_credits_of_its_turn():
    app, model, _ = make(messages=10, agent=2)
    with TestClient(app) as c:
        ev = events(chat(c, "équipe"))
        assert [e["type"] for e in ev] == ["quota", "agent_start", "answer", "quota", "done"]
        assert model.requests[-1].agent == "auto"
        assert not any("ticket" in e for e in ev)  # no mission to count: the team uses the turn's credits
        assert left(c)["agent"] is None and left(c)["credits"]["remaining"] == 9 * H


def test_a_mission_refunded_after_a_solo_answer_reaches_the_page_before_final():
    # audit of the chat systems (P1): Mode Agent « Activé », no team needed, the agent answers alone and the
    # mission is given back; the ticket used to come after « final », when the page no longer reads the stream
    app, _, _ = make(messages=10, agent=1)
    with TestClient(app) as c:
        ev = events(chat(c, "seul", agent="on"))
        kinds = [e["type"] for e in ev]
        assert kinds == ["quota", "answer", "quota", "final", "done"], kinds
        # no mission to give back any more: the balance of the turn, said before « final »
        assert "ticket" not in ev[2] and ev[2]["quota"]["credits"]["remaining"] == 9 * H and ev[2]["quota"]["agent"] is None
        # a turn that ends without « final » (an error) still gets its refund at the end, once
        ev = events(chat(c, "panne"))
        assert [e["type"] for e in ev] == ["quota", "error", "quota", "done"]


def test_no_agent_cap_means_no_agent_accounting():
    app, _, _ = make(messages=5, agent=0)
    with TestClient(app) as c:
        assert left(c)["agent"] is None
        ev = events(chat(c, "équipe"))
        assert [e["type"] for e in ev] == ["quota", "agent_start", "answer", "quota", "done"]
        assert [chat(c, "équipe", agent="on").status_code for _ in range(3)] == [200, 200, 200]


# ---------------------------------------------------------------- where the quota never applies


def no_quota(client, n=4) -> None:
    assert client.get("/api/health").json()["quota"] is None
    for _ in range(n):
        r = chat(client)
        assert r.status_code == 200 and "set-cookie" not in r.headers and "ratelimit-limit" not in r.headers
        assert "quota" not in [e["type"] for e in events(r)]
    assert client.post("/api/quota", json={}).json() == {"quota": None, "applied": False}


def test_never_in_the_demo():
    s = Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=SECRET, anon_daily_messages=1,
                 anon_daily_agent=1)  # fmt: skip
    with TestClient(create_app(s)) as c:
        no_quota(c)
    app, _, _ = make(messages=1)  # a hosted model beside the demo: the demo stays free
    with TestClient(app) as c:
        for _ in range(3):
            r = c.post("/api/chat", json=MSG, headers={"X-Bird-Mode": "demo"})
            assert r.status_code == 200 and "set-cookie" not in r.headers
        assert left(c)["credits"]["remaining"] == 1 * H


def test_never_with_an_ephemeral_key_and_it_is_said_once_in_the_log(capsys):
    app, _, _ = make(messages=1, signing="ephemeral")
    with TestClient(app) as c:
        no_quota(c)
    out = capsys.readouterr().out
    assert out.count('{"event": "quota", "state": "off", "why": "ephemeral_signing"}') == 1


def test_never_when_both_caps_are_zero_and_never_by_default():
    app, _, _ = make(messages=0, agent=0)
    with TestClient(app) as c:
        no_quota(c)
    s = Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=SECRET)
    with TestClient(create_app(s, server_backend=Model())) as c:
        no_quota(c)


def test_never_on_bird_local():
    app, _, _ = make(messages=1)
    app.state.bird_local = type("Local", (), {"capacity": None, "public": lambda self, paired: {"paired": paired}})()
    with TestClient(app) as c:
        no_quota(c)


def test_never_on_the_endpoint_of_the_user(monkeypatch):
    app, _, _ = make(messages=1, allow_user_endpoint=True)
    # never the network in a test: the endpoint's host resolves to a public documentation address
    monkeypatch.setattr("birds.harness.guard.resolve", lambda host: ["93.184.216.34"])
    seen = []
    monkeypatch.setattr("birds.web.server.HarnessBackend", lambda *a, **k: type("B", (), {
        "kind": "completions", "model": "m", "tools": [],
        "run": lambda self, request, ctx: seen.append(1) or ctx.emit({"type": "answer", "content": "ok"})})())  # fmt: skip
    mine = {"X-Bird-Mode": "user", "X-Bird-Endpoint": "https://abc.endpoints.huggingface.cloud"}
    with TestClient(app) as c:
        for _ in range(3):
            r = c.post("/api/chat", json=MSG, headers=mine)
            assert r.status_code == 200 and "set-cookie" not in r.headers
        assert len(seen) == 3 and left(c)["credits"]["remaining"] == 1 * H


def test_health_stays_public_and_free_of_infrastructure():
    app, _, _ = make(quota_store_url="https://eu1.upstash.io", quota_store_token="s3cr3t-kv")
    with TestClient(app) as c:
        text = c.get("/api/health").text
        for leak in ("upstash", "s3cr3t-kv", "bird_q", "Europe/Paris"):
            assert leak not in text


# ---------------------------------------------------------------- stage 2: the shared store


def with_store(**kw):
    app, model, clock = make(**kw)
    store = Q.MemoryStore(now=lambda: clock[0])
    app.state.quota_shared = Q.Shared(store, Q.quota_key(SECRET))
    return app, store, clock


def test_clearing_cookies_is_bounded_by_the_address_with_the_store(capsys):
    app, store, _ = with_store(messages=2, agent=0, anon_ip_factor=2)
    with TestClient(app) as c:
        codes = []
        for _ in range(6):
            c.cookies.clear()
            codes.append(chat(c).status_code)
        assert codes == [200, 200, 200, 200, 429, 429]  # 2 x 2 messages for the address
        r = chat(c)
        assert r.json()["detail"]["quota"]["scope"] == "address" and r.headers["retry-after"] == "43200"
    assert "testclient" not in json.dumps(list(store.data)) and "testclient" not in capsys.readouterr().out


def test_an_older_cookie_played_again_is_caught_by_the_store():
    app, _, _ = with_store(messages=2, agent=0)
    with TestClient(app) as c:
        chat(c)
        saved = c.cookies.get("bird_q")
        chat(c)
        c.cookies.clear()
        r = c.post("/api/chat", json=MSG, headers={"Cookie": f"bird_q={saved}"})  # says 1 used; the store knows 2
        assert r.status_code == 429 and r.json()["detail"]["quota"]["scope"] == "credits"
        assert left(c)["credits"]["remaining"] == 0 * H  # the cookie was realigned


def test_the_cookie_refuses_first_without_asking_the_store():
    app, store, _ = with_store(messages=1, agent=0)
    with TestClient(app) as c:
        chat(c)
        before = dict(store.data)
        assert chat(c).status_code == 429 and store.data == before


def test_a_refund_reaches_the_store_when_it_happens():
    app, store, _ = with_store(messages=3, agent=0)
    with TestClient(app) as c:
        chat(c, "panne")
        assert sorted(v[0] for v in store.data.values()) == [0, 0, 0, 0, 0, 0]  # messages, missions, credits


def test_a_store_that_fails_lets_every_turn_through(capsys):
    class Down:
        calls = 0

        def pipeline(self, commands):
            Down.calls += 1
            raise TimeoutError("slow")

    app, _, _ = make(messages=2)
    app.state.quota_shared = Q.Shared(Down(), Q.quota_key(SECRET))
    with TestClient(app) as c:
        assert [chat(c).status_code for _ in range(3)] == [200, 200, 429]  # stage 1 still counts
    assert Down.calls == 1  # then left alone for 30 s
    assert '{"event": "quota_store", "ok": false}' in capsys.readouterr().out


# ---------------------------------------------------------------- the search relay of Bird local


@pytest.fixture
def relay(monkeypatch):
    from birds.harness.tools import search as S

    class Stub:
        last = {"backend": "searxng"}

        def search(self, q, n, lang=None):
            return [{"title": "r", "url": "https://example.org/1", "snippet": "s"}]

    monkeypatch.setattr(S, "make_search", lambda cfg, http: Stub())

    def build(**kw):
        app = create_app(Settings(rate_limit=0, demo_delay=0.0, **kw))
        clock = [NOON]
        app.state.quota_clock = lambda: clock[0]
        return app, clock

    return build


def test_the_relay_has_a_daily_cap_per_address_and_no_cookie(relay):
    app, clock = relay(relay_daily=3)
    with TestClient(app) as c:
        ask = lambda: c.post("/api/search/relay", json={"q": "lyon"})  # noqa: E731
        got = [ask() for _ in range(4)]
        assert [r.status_code for r in got] == [200, 200, 200, 429]
        assert all("set-cookie" not in r.headers for r in got)
        assert got[3].json()["detail"]["code"] == "quota_reached" and got[3].headers["retry-after"] == "43200"
        clock[0] += 12 * 3600 + 5  # the next day
        assert ask().status_code == 200


def test_the_relay_cap_can_be_switched_off_and_uses_the_store_when_there_is_one(relay):
    app, _ = relay(relay_daily=0)
    with TestClient(app) as c:
        assert [c.post("/api/search/relay", json={"q": "lyon"}).status_code for _ in range(5)] == [200] * 5
    app, clock = relay(relay_daily=2, signing="configured", signing_secret=SECRET)
    store = Q.MemoryStore(now=lambda: clock[0])
    app.state.quota_shared = Q.Shared(store, Q.quota_key(SECRET))
    day = Q.day_of(NOON, "Europe/Paris")
    store.pipeline(
        [["INCRBY", f"bq:{day}:r:{Q.fingerprint(Q.quota_key(SECRET), day, 'testclient')}", 2]]
    )  # another instance
    with TestClient(app) as c:
        assert c.post("/api/search/relay", json={"q": "lyon"}).status_code == 429


# ---------------------------------------------------------------- red team (2026-11-30)


def test_a_request_the_store_refuses_is_not_left_counted():
    """A refused request costs nothing in the store either: an old cookie played again in a loop must not use up
    the cap of everyone behind the same address."""
    app, store, _ = with_store(messages=2, agent=0)
    with TestClient(app) as c:
        chat(c)
        saved = c.cookies.get("bird_q")
        chat(c)
        for _ in range(5):
            c.cookies.clear()
            assert c.post("/api/chat", json=MSG, headers={"Cookie": f"bird_q={saved}"}).status_code == 429
    # this counter and the address: 2 turns, their credits held
    assert sorted(v[0] for v in store.data.values()) == [0, 0, 2, 2, 2 * H, 2 * H]


def test_the_store_is_asked_off_the_event_loop():
    """A slow store never freezes the other streams of the instance."""
    import asyncio

    seen = []

    class Watching(Q.MemoryStore):
        def pipeline(self, commands):
            try:
                asyncio.get_running_loop()
                seen.append("loop")
            except RuntimeError:
                seen.append("thread")
            return super().pipeline(commands)

    app, _, clock = make(messages=3, agent=0)
    app.state.quota_shared = Q.Shared(Watching(now=lambda: clock[0]), Q.quota_key(SECRET))
    with TestClient(app) as c:
        assert chat(c).status_code == 200 and chat(c, "panne").status_code == 200
    assert seen and set(seen) == {"thread"}


def test_an_agent_step_already_running_costs_nothing():
    """409 « agent_state_used » comes before the debit: neither the cookie nor the store counts it."""
    from birds.harness import crew_plan
    from birds.web import tokens

    class Planner(Model):
        def run(self, request, ctx) -> None:
            ctx.emit({"type": "agent_plan", "token": ctx.sign({"k": "crew_plan"}), "plan": {}})

    store = Q.MemoryStore(now=lambda: NOON)
    s = Settings(demo_delay=0.0, rate_limit=0, signing_secret=SECRET, signing="configured", anon_daily_messages=10,
                 anon_daily_agent=3)  # fmt: skip
    app = create_app(s, server_backend=Planner())
    app.state.quota_clock = lambda: NOON
    app.state.quota_shared = Q.Shared(store, Q.quota_key(SECRET))
    with TestClient(app) as c:
        token = next(e["token"] for e in events(chat(c, "un plan")) if e["type"] == "agent_plan")
        before, cookie = dict(store.data), c.cookies.get("bird_q")
        claim = crew_plan.ONCE.claim("plan:" + tokens.digest(token))
        assert claim is not None
        try:
            r = chat(c, "un plan", agent_plan={"token": token, "edits": {}})
        finally:
            crew_plan.ONCE.release("plan:" + tokens.digest(token), claim, False)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "agent_state_used"
        assert store.data == before and c.cookies.get("bird_q") == cookie


def test_title_calls_the_hosted_model_once_per_admitted_turn_never_past_the_cap(monkeypatch):
    """Audit 4: /api/title reached the hosted model with no quota, 8,000 characters a call, after the daily cap.
    A first turn's « final » carries a title ticket, good for one call; without one, no model call."""
    from birds.harness import titles

    app, model, _ = make(messages=1)
    calls = []

    def propose(llm, tok, q, a, lang="fr"):
        calls.append((len(q), len(a)))
        return {"title": "t", "source": "model"}

    monkeypatch.setattr(titles, "propose", propose)
    answer = model.run

    def run(request, ctx):  # as HarnessBackend: the answer, then « final »
        answer(request, ctx)
        ctx.emit({"type": "final", "pending": []})

    model.run = run
    with TestClient(app) as c:
        r = c.post("/api/chat", json=MSG)
        events = [json.loads(x[6:]) for x in r.text.splitlines() if x.startswith("data: ")]
        ticket = next(e["title_ticket"] for e in events if e.get("type") == "final")
        assert c.post("/api/chat", json=MSG).status_code == 429  # the day's cap is reached
        body = {"question": "x" * 4000, "answer": "y" * 4000}
        for _ in range(5):
            assert c.post("/api/title", json=body).json() == {"title": "", "source": "none"}
        assert calls == []
        assert c.post("/api/title", json={**body, "ticket": ticket}).json()["title"] == "t"
        assert c.post("/api/title", json={**body, "ticket": ticket}).json()["source"] == "none"  # once
        assert calls == [(600, 600)]  # what a title needs, never 8,000 characters of prefill


def test_the_hosted_models_probe_has_its_own_small_rate(monkeypatch):
    model = Model()
    model.llm = type("L", (), {"probe": lambda self: None})()
    probes = []
    monkeypatch.setattr("birds.web.server.ep.probe", lambda llm, lang: probes.append(1) or {"ok": True, "status": "ok"})
    app = create_app(Settings(demo_delay=0.0, rate_limit=50, signing_secret=SECRET, signing="configured"),
                     server_backend=model)  # fmt: skip
    with TestClient(app) as c:
        codes = [c.post("/api/endpoint/test", json={"lang": "fr"}).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429] and len(probes) == 3


def test_a_studio_draft_that_fails_on_the_server_costs_nothing(monkeypatch):
    """Audit 4: « Décrivez votre agent » was charged before the model; a failed draft kept the charge in the store
    while the visitor's cookie (never sent on a 502) stayed behind. Refunded, as a failed chat turn."""
    from birds.web.studio import draft as D

    app, model, clock = make(messages=3, agent=0)
    model.llm, model.tok = object(), object()  # the hosted model: the draft is counted
    store = Q.MemoryStore(now=lambda: clock[0])
    app.state.quota_shared = Q.Shared(store, Q.quota_key(SECRET))

    def failed(*a, **k):
        raise D.DraftFailed("invalid JSON")

    monkeypatch.setattr(D, "draft", failed)
    with TestClient(app) as c:
        r = c.post("/api/studio/draft", json={"description": "Un agent de veille", "lang": "fr"})
        assert r.status_code == 502 and r.json()["detail"]["code"] == "draft_failed"
        assert "set-cookie" not in r.headers and left(c)["credits"]["remaining"] == 3 * H
        assert store.data and all(value == 0 for value, _ in store.data.values())  # charged, then given back
        monkeypatch.setattr(D, "draft", lambda *a, **k: {"name": "Veille", "source": "model"})
        assert c.post("/api/studio/draft", json={"description": "Un agent de veille"}).status_code == 200
        assert max(value for value, _ in store.data.values()) == H  # a draft that worked still counts


def test_hosted_visitors_get_a_few_credits_then_sign_in_or_wait_for_midnight():
    config = Settings.from_env({"VERCEL": "1", "VERCEL_ENV": "production"})
    assert Q.guest_credits(config) == 20_000  # 0.02 credit a day: clearly less than a free account's month
    app, model, clock = make(config.anon_daily_messages, config.anon_daily_agent)
    with TestClient(app) as c:
        assert left(c)["credits"] == {"limit": 20_000, "remaining": 20_000, "warn_at": 10_000}
        assert left(c)["messages"] is None  # never a number of messages
        assert [chat(c).status_code for _ in range(3)] == [200, 200, 429]
        assert len(model.requests) == 2 and left(c)["credits"]["remaining"] == 0 * H
        clock[0] = MIDNIGHT + 1
        assert left(c)["credits"]["remaining"] == 2 * H
        assert chat(c).status_code == 200


# ---------------------------------------------------------------- credits: the hold, then the measured cost


def metered(app, model, tin: int, tout: int) -> None:
    """The hosted model reports the turn's counted tokens before « final », as the real backends do."""

    def run(request, ctx):
        model.requests.append(request)
        ctx.emit({"type": "answer", "content": "ok", "sources": [], "files": [], "draft_email": None})
        ctx.emit({"type": "usage", "tokens_kind": "counted", "prompt_tokens": tin, "completion_tokens": tout})
        ctx.emit({"type": "final", "pending": []})

    model.run = run


def test_a_measured_turn_is_settled_at_its_real_cost_like_a_free_account():
    app, model, _ = make(messages=2, agent=0)  # 0.02 credit a day
    metered(app, model, 8000, 1000)  # 0.00504 credit at the hosted model's rate
    with TestClient(app) as c:
        r = chat(c)
        assert r.headers["ratelimit-remaining"] == str(2 * H)  # the hold is pending: not shown as spent yet
        ev = events(r)
        assert [e["type"] for e in ev] == ["quota", "answer", "usage", "quota", "final", "done"]
        assert ev[3]["quota"]["credits"]["remaining"] == 20_000 - 5_040 and ev[3]["ticket"]
        assert left(c)["credits"]["remaining"] == H  # the cookie keeps the hold until the page posts the ticket
        assert c.post("/api/quota", json={"ticket": ev[3]["ticket"]}).json()["quota"]["credits"]["remaining"] == 14_960
        # three such exchanges fit where two « messages » did; the fourth starts with 0.00488 credit left
        for _ in range(3):
            ev = events(chat(c))
            c.post("/api/quota", json={"ticket": ev[3]["ticket"]})
        assert left(c)["credits"]["remaining"] == 0 and chat(c).status_code == 429
        assert len(model.requests) == 4


def test_a_heavy_turn_uses_more_than_its_hold_and_a_page_that_keeps_the_ticket_gains_nothing():
    app, model, clock = make(messages=2, agent=0)
    app.state.quota_shared = Q.Shared(Q.MemoryStore(now=lambda: clock[0]), Q.quota_key(SECRET))
    metered(app, model, 40_000, 3_000)  # a document turn: 0.02088 credit, more than the day's 0.02
    with TestClient(app) as c:
        first = events(chat(c))
        assert first[3]["quota"]["credits"]["remaining"] == 0
        # the ticket is never posted: the cookie still says 0.01 left, the shared counter knows better
        assert left(c)["credits"]["remaining"] == H
        r = chat(c)
        assert r.status_code == 429 and r.json()["detail"]["quota"]["scope"] == "credits"
        assert left(c)["credits"]["remaining"] == 0 and len(model.requests) == 1  # realigned, the model not called


def test_estimated_tokens_keep_the_hold_and_a_failed_turn_gives_it_back():
    app, model, _ = make(messages=2, agent=0)

    def run(request, ctx):
        model.requests.append(request)
        if "panne" in request.messages[-1]["content"]:
            raise EndpointError("waking", "the endpoint is waking up")
        ctx.emit({"type": "answer", "content": "ok", "sources": [], "files": [], "draft_email": None})
        ctx.emit({"type": "usage", "tokens_kind": "estimated", "prompt_tokens": 90_000, "completion_tokens": 9_000})
        ctx.emit({"type": "final", "pending": []})

    model.run = run
    with TestClient(app) as c:
        ev = events(chat(c))
        assert not any("ticket" in e for e in ev) and left(c)["credits"]["remaining"] == H  # an estimate never bills
        ev = events(chat(c, "panne"))
        refund = next(e for e in ev if "ticket" in e)
        assert c.post("/api/quota", json={"ticket": refund["ticket"]}).json()["quota"]["credits"]["remaining"] == H


def test_a_turn_that_counted_no_token_is_never_free_and_a_tiny_one_has_a_floor():
    """A clarification question or a fixed answer reports 0 / 0 counted tokens: the hold stays the turn's cost, or
    such turns would be unlimited. A turn that measured almost nothing costs 0.001 credit at least."""
    app, model, _ = make(messages=2, agent=0)
    metered(app, model, 0, 0)
    with TestClient(app) as c:
        for used in (1, 2):
            ev = events(chat(c))
            assert not any("ticket" in e for e in ev)
            assert left(c)["credits"]["remaining"] == (2 - used) * H
        assert [chat(c).status_code for _ in range(10)] == [429] * 10 and len(model.requests) == 2
    assert Q.settlement(H, 0) == Q.settlement(H, None) == 0
    app, model, _ = make(messages=2, agent=0)
    metered(app, model, 10, 1)  # 0.000006 credit measured
    with TestClient(app) as c:
        ev = events(chat(c))
        assert c.post("/api/quota", json={"ticket": ev[3]["ticket"]}).json()["quota"]["credits"]["remaining"] == 2 * H - Q.MIN_TURN_MICROS
    assert Q.settlement(H, 6) == Q.MIN_TURN_MICROS - H and Q.settlement(H, 25_000) == 15_000


def test_light_turns_from_one_address_stop_at_its_turn_ceiling():
    # 0.0012 credit a turn: the credits of the address (2 × 0.02) would let some thirty of them through
    app, model, clock = make(messages=2, agent=0, anon_ip_factor=2)
    store = Q.MemoryStore(now=lambda: clock[0])
    app.state.quota_shared = Q.Shared(store, Q.quota_key(SECRET))
    metered(app, model, 2000, 200)
    with TestClient(app) as c:
        codes = []
        for _ in range(7):
            c.cookies.clear()
            codes.append(chat(c).status_code)
        assert codes == [200, 200, 200, 200, 429, 429, 429]  # ip_factor × the allowance in hundredths
        r = chat(c)
        detail = r.json()["detail"]
        assert detail["quota"]["scope"] == "address" and "messages" not in json.dumps(detail["quota"]["credits"])
    assert all(value[0] >= 0 for value in store.data.values())


def test_a_store_that_missed_the_admission_is_never_debited_at_settlement():
    app, model, clock = make(messages=2, agent=0)

    class Flaky(Q.MemoryStore):
        fail = True

        def pipeline(self, commands):
            if self.fail:
                raise TimeoutError
            return super().pipeline(commands)

    store = Flaky(now=lambda: clock[0])
    shared = app.state.quota_shared = Q.Shared(store, Q.quota_key(SECRET))
    metered(app, model, 8000, 1000)  # 0.00504 credit: less than the hold

    def run(request, ctx, inner=model.run):
        store.fail, shared._paused_until = False, 0  # the store is back while the turn runs
        inner(request, ctx)

    model.run = run
    with TestClient(app) as c:
        ev = events(chat(c))
        assert ev[3]["quota"]["credits"]["remaining"] == 20_000 - 5_040  # the cookie's ticket is still right
        assert all(value[0] >= 0 for value in store.data.values())  # nothing taken from a hold never recorded
        store.fail = True
        metered(app, model, 40_000, 3_000)  # a heavy turn, the store back again before its end
        model.run = lambda request, ctx, inner=model.run: (setattr(store, "fail", False), setattr(shared, "_paused_until", 0), inner(request, ctx))
        events(chat(c))
        assert all(value[0] >= 0 for value in store.data.values())
        assert any(key.split(":")[2] == "c" and value[0] == 20_880 - H for key, value in store.data.items())  # what exceeded the hold


def test_two_tabs_admitted_on_the_same_cookie_are_both_counted_by_the_store():
    app, store, _ = with_store(messages=2, agent=0)
    with TestClient(app) as c:
        assert chat(c).status_code == 200
        first = dict(c.cookies)
        assert chat(c).status_code == 200
        c.cookies.clear()
        for name, value in first.items():  # the other tab still holds the cookie of the first turn
            c.cookies.set(name, value)
        r = chat(c)
        assert r.status_code == 429 and r.json()["detail"]["quota"]["scope"] == "credits"
        assert r.json()["detail"]["quota"]["credits"]["remaining"] == 0  # realigned on the store
