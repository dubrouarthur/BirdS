"""The « Bird API » console (docs/API.md « Console »): the call log (metadata only, 90 days, deleted with the account),
its owner-only accessors (no IDOR through a key id or a cursor), the usage overview, the ledger and « Tester »."""

from __future__ import annotations

import re
import time
import types
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from api_helpers import OTHER, OWNER, Scripted, answer, auth, issue, make_app, usage
from fake_supabase import SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.web import api_calls, api_console, api_pricing
from birds.web.api_calls import Call, MemoryCallLog, SupabaseCallLog
from birds.web.wallet import SupabaseRpc

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "deploy" / "supabase" / "migrations" / "0009_api_calls.sql"
RUN = {"messages": [{"role": "user", "content": "Secret de la maison : 42"}], "metadata": {"client_ref": "dossier-77"},
       "reasoning": "faucon"}  # fmt: skip


class Who:
    email = "x@example.org"

    def __init__(self, uid):
        self.id = uid


def with_accounts(app, uid):
    app.state.account_of = lambda request: Who(uid[0]) if uid[0] else None
    app.state.accounts = types.SimpleNamespace(enabled=True)
    return app


# ------------------------------------------------------------------ the log, written at settle time


def test_a_billed_call_logs_metadata_only():
    app, key = make_app(Scripted([answer("ok", reflexion={"level": "faucon"}), usage(2000, 500)]))
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
    assert r.status_code == 200, r.text
    rows = app.state.api.calls.rows
    assert len(rows) == 1
    row = rows[0]
    assert row["owner"] == OWNER and row["ref"] == r.headers["x-request-id"] and row["route"] == "run"
    assert row["status"] == 200 and row["credits"] == r.json()["credits"]["charged"] > 0
    assert row["level"] == "faucon" and row["key_prefix"] == key[:17] and row["mode"] == "live"
    # nothing a caller sent: no message, no metadata, no key
    flat = repr(row)
    for secret in ("Secret de la maison", "dossier-77", "client_ref", key):
        assert secret not in flat
    assert set(row) <= {"id", "owner", "at_s", *api_calls.FIELDS}


def test_a_refused_call_is_logged_at_zero_and_a_log_outage_never_fails_a_call():
    app, key = make_app(Scripted([answer("ok"), usage()]), balance=0)
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        assert r.status_code == 402
        row = app.state.api.calls.rows[-1]
        assert row["status"] == 402 and row["credits"] == 0
        app.state.api.wallet.grant(OWNER, 1000)
        app.state.api.calls.down = True
        assert c.post("/api/v1/run", json=RUN, headers=auth(key)).status_code == 200
    assert len(app.state.api.calls.rows) == 1


def test_a_document_call_counts_pages_never_file_names():
    from api_helpers import INVOICE, b64, text_pdf

    body = {"files": [{"name": "bilan-confidentiel.pdf", "data": b64(text_pdf(INVOICE))}],
            "question": "Quel est le total TTC ?", "reasoning": "hirondelle"}  # fmt: skip
    app, key = make_app(Scripted([answer('{"answer": "", "found": false, "citations": []}',
                                         documents=[{"name": "bilan-confidentiel.pdf", "kind": "pdf", "pages_total": 3,
                                                     "pages_read": [1, 2, 3], "pages_ocr": [], "pages_unread": [],
                                                     "coverage": "complete"}]), usage()]))  # fmt: skip
    with TestClient(app) as c:
        r = c.post("/api/v1/documents/ask", json=body, headers=auth(key))
    assert r.status_code == 200, r.text
    row = app.state.api.calls.rows[-1]
    assert row["route"] == "documents.ask" and row["pages"] == 3 and row["ocr_pages"] == 0
    assert "bilan" not in repr(row) and "total" not in repr(row).lower()


def test_test_keys_log_at_zero_and_static_test_keys_are_not_logged():
    app, _ = make_app(Scripted())
    test_key = issue(app.state.api, OWNER, "test")
    with TestClient(app) as c:
        assert c.post("/api/v1/run", json=RUN, headers=auth(test_key)).status_code == 200
    row = app.state.api.calls.rows[-1]
    assert row["mode"] == "test" and row["credits"] == 0
    api = app.state.api
    caller = types.SimpleNamespace(logged=False, route="run", owner="test-static", rid="req_x", t0=0)
    api.log_call(caller, 200)  # no account behind a static test key: nothing to log
    assert len(api.calls.rows) == 1


# ------------------------------------------------------------------ the accessors: the owner only


def _console(balance=1000):
    uid = [OWNER]
    app, key = make_app(Scripted(*[[answer("ok"), usage()] for _ in range(6)]), balance=balance, beta=(OWNER, OTHER))
    with_accounts(app, uid)
    return app, key, uid


def test_accessors_need_accounts_a_session_and_the_beta():
    app, _ = make_app(Scripted())
    with TestClient(app) as c:
        assert c.get("/api/account/api/calls").status_code == 404
    uid = [None]
    app, _ = make_app(Scripted(), beta=(OWNER,))
    with_accounts(app, uid)
    with TestClient(app) as c:
        assert c.get("/api/account/api/usage").status_code == 401
        uid[0] = "33333333-3333-4333-8333-333333333333"  # signed in, not on the beta
        r = c.get("/api/account/api/calls")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "beta_required"
        uid[0] = OWNER
        assert c.get("/api/account/api/calls", headers={"Origin": "https://evil.test"}).status_code == 403
        assert c.get("/api/account/api/calls", headers={"Authorization": "Bearer bird_sk_live_x"}).status_code == 400


def test_calls_are_paged_filtered_and_never_someone_elses():
    app, key, uid = _console()
    other_key = issue(app.state.api, OTHER)
    with TestClient(app) as c:
        for _ in range(3):
            assert c.post("/api/v1/run", json=RUN, headers=auth(key)).status_code == 200
        app.state.api.wallet.grant(OTHER, 1000)
        assert c.post("/api/v1/run", json=RUN, headers=auth(other_key)).status_code == 200
        page = c.get("/api/account/api/calls", params={"limit": 2}).json()
        assert len(page["rows"]) == 2 and page["next"]
        rest = c.get("/api/account/api/calls", params={"limit": 2, "before": page["next"]}).json()
        assert len(rest["rows"]) == 1 and rest["next"] is None
        mine = page["rows"] + rest["rows"]
        assert {r["key_prefix"] for r in mine} == {key[:17]}
        assert set(mine[0]) == set(api_calls.FIELDS)
        # someone else's key id, or a cursor past their rows: nothing of theirs
        other_id = next(k["id"] for k in app.state.api.key_store.keys.values() if k["owner"] == OTHER)
        assert c.get("/api/account/api/calls", params={"key": other_id}).json()["rows"] == []
        assert c.get("/api/account/api/calls", params={"before": 10_000}).json()["rows"] == mine
        assert c.get("/api/account/api/calls", params={"key": "x' or 1=1"}).status_code == 422
        assert c.get("/api/account/api/calls", params={"route": "admin"}).status_code == 422
        assert c.get("/api/account/api/calls", params={"route": "documents.ocr"}).json()["rows"] == []
        uid[0] = OTHER
        theirs = c.get("/api/account/api/calls").json()["rows"]
        assert len(theirs) == 1 and theirs[0]["key_prefix"] == other_key[:17]


def test_usage_overview_windows_series_and_p50():
    app, key, _ = _console()
    with TestClient(app) as c:
        for _ in range(2):
            c.post("/api/v1/run", json=RUN, headers=auth(key))
        c.post("/api/v1/run", json={"messages": []}, headers=auth(key))  # 400: an error of the day
        u = c.get("/api/account/api/usage", params={"days": 7}).json()
        assert len(u["days"]) == 7 and u["days"][-1]["calls"] == 3 and u["days"][-1]["errors"] == 1
        assert u["windows"]["today"]["calls"] == 3 and u["windows"]["d30"]["errors"] == 1
        assert u["windows"]["d7"]["credits"] == sum(r["credits"] for r in app.state.api.calls.rows) > 0
        assert isinstance(u["p50_ms"], int) and u["routes"] == ["run"] and u["retention_days"] == 90
        key_id = app.state.api.calls.rows[0]["key_id"]
        assert c.get("/api/account/api/usage", params={"key": key_id}).json()["windows"]["today"]["calls"] == 3
        assert c.get("/api/account/api/usage", params={"route": "documents.ask"}).json()["windows"]["today"]["calls"] == 0


def test_status_shows_each_keys_cap_and_todays_spend_and_the_examples():
    app, key, _ = _console()
    kid = next(iter(app.state.api.key_store.keys))
    app.state.api.key_store.keys[kid]["daily_cap"] = 500
    with TestClient(app) as c:
        c.post("/api/v1/run", json=RUN, headers=auth(key))
        st = c.get("/api/account/api").json()
    k = st["keys"][0]
    assert k["daily_cap"] == 500 and k["spent_today"] == app.state.api.calls.rows[-1]["credits"]
    assert st["base_url"].endswith("/api/v1") and st["openapi_url"].endswith("bird-api-openapi.json")
    assert st["examples"] == api_console.examples() and all(v > 0 for v in st["examples"].values())
    assert set(st["samples"]) == {"chat", "extract", "ask"} and all(v > 0 for v in st["samples"].values())


def test_ledger_lists_refs_that_match_the_call_log():
    app, key, _ = _console()
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        led = c.get("/api/account/api/ledger").json()
    refs = {x["ref"] for x in led["ledger"]}
    assert r.headers["x-request-id"] in refs and led["balance"] == 1000 - r.json()["credits"]["charged"]


# ------------------------------------------------------------------ « Tester »


def test_try_needs_a_confirmation_runs_a_fixed_sample_and_is_billed():
    app, _, _ = _console()
    backend = app.state.server_backend
    with TestClient(app) as c:
        r = c.post("/api/account/api/try", json={"sample": "chat"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "no_confirm"
        assert c.post("/api/account/api/try", json={"sample": "chat", "confirm": True, "messages": []}).status_code == 422
        assert c.post("/api/account/api/try", json={"sample": "shell", "confirm": True}).status_code == 422
        r = c.post("/api/account/api/try", json={"sample": "chat", "confirm": True, "lang": "en"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["object"] == "chat.completion" and out["bird"]["credits"]["charged"] > 0
        assert backend.requests[-1].messages[-1]["content"].endswith(api_console.HELLO["en"])
        row = app.state.api.calls.rows[-1]
        assert row["route"] == "console.try" and row["key_prefix"] == "console" and row["key_id"] is None
        assert row["credits"] == out["bird"]["credits"]["charged"]
        assert r.headers.get("set-cookie") is None or "bird_sk" not in r.headers.get("set-cookie")


def test_try_without_credits_is_402_and_logged():
    app, _, _ = _console(balance=0)
    with TestClient(app) as c:
        r = c.post("/api/account/api/try", json={"sample": "extract", "confirm": True})
    assert r.status_code == 402 and r.json()["error"]["code"] == "insufficient_credits"
    assert app.state.api.calls.rows[-1]["status"] == 402


def test_examples_are_the_pricing_holds():
    ex = api_console.examples()
    assert ex["ocr"] == api_pricing.estimate(300, 2048, pages=1, scanned_pages=1, level="hirondelle")
    assert set(ex) == {"chat", "extract", "ask", "ocr"}


# ------------------------------------------------------------------ the store: Supabase contract, retention, forget


def test_supabase_log_through_the_fake_and_forget():
    fake = FakeSupabase()
    a, b = fake.add_user("a@example.org"), fake.add_user("b@example.org")
    log = SupabaseCallLog(SupabaseRpc(URL, SECRET, client=fake.client()))
    assert log.log(Call(owner=a, ref="req_1", route="documents.extract", status=200, credits=7, ms=900,
                        level="faucon", pages=2))  # fmt: skip
    assert not log.log(Call(owner=a, ref="req_1", route="documents.extract", status=200))  # once per ref
    assert log.log(Call(owner=b, ref="req_2", route="run", status=500))
    assert not log.log(Call(owner=a, ref="req_3", route="drop table", status=200))  # unknown route: not sent
    page = log.page(a)
    assert [r["ref"] for r in page["rows"]] == ["req_1"] and page["rows"][0]["credits"] == 7
    assert log.usage(a, 7)["windows"]["today"] == {"calls": 1, "errors": 0, "credits": 7}
    assert log.page(a, key=b)["rows"] == []  # a key filter never widens the owner
    sent = [p for _, p, _ in fake.calls if p.endswith("bird_api_call_log")]
    assert len(sent) == 3  # the unknown route never left the server
    fake.rpc("bird_forget", {"uid": a})
    assert log.page(a)["rows"] == [] and len(log.page(b)["rows"]) == 1


def test_retention_is_90_days():
    now = [time.time()]
    log = MemoryCallLog(clock=lambda: now[0])
    log.log(Call(owner=OWNER, ref="req_old", route="run", status=200))
    now[0] += 91 * 86400
    log.log(Call(owner=OWNER, ref="req_new", route="run", status=200))
    assert log.gc() == 1 and [r["ref"] for r in log.rows] == ["req_new"]
    assert len(log.usage(OWNER, 90)["days"]) == 90


def test_migration_is_metadata_only_owner_only_and_kept_90_days():
    sql = MIGRATION.read_text()
    table = re.search(r"create table if not exists bird\.api_calls \((.*?)\n\);", sql, re.S).group(1)
    cols = {m.group(1) for m in re.finditer(r"^\s+([a-z_]+) ", table, re.M)} - {"constraint"}
    assert cols == {"id", "owner", "ref", "key_id", "key_prefix", "mode", "route", "status", "credits", "ms", "level",
                    "pages", "ocr_pages", "images", "created_at"}  # fmt: skip
    assert "enable row level security" in sql and "create policy" not in sql
    assert "interval '90 days'" in sql.split("function public.bird_api_gc()")[1].split("$$;")[0]
    assert "bird.api_calls where owner" in sql.split("function public.bird_forget(uid uuid)")[1]
    assert "grant execute on function %s to service_role" in sql
    code = "\n".join(line.split("--")[0] for line in sql.splitlines())
    assert "to anon" not in code and "to authenticated" not in code
    for fn in ("bird_api_calls", "bird_api_usage"):
        body = sql.split(f"function public.{fn}(")[1].split("$$;")[0]
        assert "c.owner = uid" in body  # every read is the owner's


def test_migration_forget_is_a_superset_of_the_production_forget():
    """Redefining bird_forget must never drop another migration's deletions (prod: 0006 + 0008_workspace)."""
    body = MIGRATION.read_text().split("function public.bird_forget(uid uuid)")[1].split("$$;")[0]
    for table in ("ws_convs", "ws_prefs", "memory_items", "memory_snapshots", "memory_state", "consents",
                  "api_calls", "api_idempotency", "wallet_ledger", "wallets", "api_keys", "api_beta_requests",
                  "api_beta", "usage_daily", "beta_requests", "local_installs", "profiles"):  # fmt: skip
        assert re.search(rf"delete from bird\.{table} where", body), table
    assert "insert into bird.wallet_closures" in body
