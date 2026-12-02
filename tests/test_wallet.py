"""The credits wallet (birds/web/wallet.py): the memory implementation keeps the SQL contract of
deploy/supabase/migrations/0006_api_beta_keys_wallet.sql; the Supabase one fails closed."""

from __future__ import annotations

import threading
from pathlib import Path

import httpx
import pytest

from birds.web import api_pricing
from birds.web.wallet import BillingUnavailable, MemoryWallet, SupabaseRpc, SupabaseWallet

SQL = Path(__file__).resolve().parents[1] / "deploy/supabase/migrations/0006_api_beta_keys_wallet.sql"


def test_hold_settle_refund_and_idempotent_ref():
    w = MemoryWallet({"u": 100})
    assert w.hold("u", 30, "r1") == {"ok": True, "balance": 70, "replay": False}
    assert w.hold("u", 30, "r1") == {"ok": True, "balance": 70, "replay": True}  # the same ref: held once
    assert w.settle("u", "r1", 12) == {"balance": 88, "charged": 12}
    assert w.settle("u", "r1", 0) == {"balance": 88, "charged": 12}  # settled once
    assert [x["reason"] for x in w.ledger] == ["hold", "settle_refund"]


def test_settle_debits_an_overrun_up_to_the_balance_never_below_zero():
    w = MemoryWallet({"u": 100})
    w.hold("u", 10, "r")
    assert w.settle("u", "r", 25) == {"balance": 75, "charged": 25}  # the real cost, above the estimate
    assert w.ledger[-1]["reason"] == "settle_refund" and w.ledger[-1]["delta"] == -15
    w.hold("u", 10, "r2")
    assert w.settle("u", "r2", 500) == {"balance": 0, "charged": 75}  # capped by what is left
    assert w.settle("u", "unknown", 5) == {"balance": 0, "charged": 0}
    assert w.balances["u"] == 100 + sum(x["delta"] for x in w.ledger)  # the balance is the ledger's sum


def test_a_settled_ref_is_never_held_again():
    w = MemoryWallet({"u": 100})
    w.hold("u", 8, "req_1")
    w.settle("u", "req_1", 0)  # a failed attempt, refunded
    got = w.hold("u", 8, "req_1")
    assert got["ok"] is False and got["code"] == "ref_used" and w.balances["u"] == 100


def test_daily_cap_counts_what_the_key_spent_today():
    now = [86400 * 1000 + 10.0]
    w = MemoryWallet({"u": 1000}, clock=lambda: now[0])
    for i in range(2):
        assert w.hold("u", 3, f"r{i}", key_id="k1", daily_cap=7)["ok"]
        w.settle("u", f"r{i}", 3)
    assert w.hold("u", 3, "r2", key_id="k1", daily_cap=7) == {"ok": False, "balance": 994, "replay": False,
                                                                  "code": "daily_cap"}  # fmt: skip
    assert w.hold("u", 3, "r3", key_id="k2", daily_cap=7)["ok"]  # another key has its own cap
    w.settle("u", "r3", 0)
    now[0] += 86400  # the next UTC day
    assert w.hold("u", 3, "r4", key_id="k1", daily_cap=7)["ok"]


def test_stale_holds_are_refunded():
    now = [1000.0]
    w = MemoryWallet({"u": 50}, clock=lambda: now[0])
    w.hold("u", 20, "crashed")
    w.idem[("u", "key-12345")] = {"hash": "h", "state": "running", "run_id": None, "charged": None, "at": now[0]}
    w.hold("u", 5, "settled")
    w.settle("u", "settled", 5)
    assert w.settle_stale(3600) == 0
    now[0] += 4000
    assert w.settle_stale(3600) == 1 and w.balances["u"] == 45 and not w.idem
    assert w.settle_stale(3600) == 0


def test_insufficient_balance_and_no_negative():
    w = MemoryWallet({"u": 5})
    assert w.hold("u", 6, "r") == {"ok": False, "balance": 5, "replay": False}
    assert w.balances["u"] == 5 and w.ledger == []
    assert w.grant("u", -50, "correction") == 0  # an admin debit never goes below 0
    assert w.ledger[-1]["reason"] == "admin_debit" and w.ledger[-1]["delta"] == -5


def test_two_threads_one_credit_exactly_one_wins():
    for _ in range(20):
        w = MemoryWallet({"u": 1})
        got, barrier = [], threading.Barrier(2)

        def go(ref, w=w, got=got, barrier=barrier):
            barrier.wait()
            got.append(w.hold("u", 1, ref)["ok"])

        ts = [threading.Thread(target=go, args=(f"r{i}",)) for i in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert sorted(got) == [False, True] and w.balances["u"] == 0


def test_store_down_raises():
    w = MemoryWallet({"u": 1})
    w.down = True
    with pytest.raises(BillingUnavailable):
        w.hold("u", 1, "r")


def _rpc(handler):
    return SupabaseRpc("https://db.example.supabase.co", "secret", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_supabase_wallet_fails_closed():
    sw = SupabaseWallet(_rpc(lambda req: httpx.Response(500, json={"message": "boom"})))
    with pytest.raises(BillingUnavailable):
        sw.hold("u", 1, "r")
    sw = SupabaseWallet(_rpc(lambda req: httpx.Response(200, json=[1, 2])))
    with pytest.raises(BillingUnavailable):
        sw.get("u")

    def down(req):
        raise httpx.ConnectError("no route", request=req)

    sw = SupabaseWallet(_rpc(down))
    with pytest.raises(BillingUnavailable) as e:
        sw.settle("u", "r", 1)
    assert "secret" not in str(e.value)


def test_supabase_wallet_calls_the_sql_functions():
    seen = []

    def handler(req):
        seen.append((req.url.path, req.headers["authorization"], req.content))
        return httpx.Response(200, json={"ok": True, "balance": 7, "replay": False})

    out = SupabaseWallet(_rpc(handler)).hold("u", 3, "req_x", "bird_sk_live_Ab3x")
    assert out == {"ok": True, "balance": 7, "replay": False}
    assert seen[0][0] == "/rest/v1/rpc/bird_wallet_hold" and seen[0][1] == "Bearer secret"


def test_sql_contract():
    """The migration holds the guarantees the code relies on."""
    sql = SQL.read_text(encoding="utf-8")
    for fn in ("bird_wallet_hold", "bird_wallet_settle", "bird_wallet_get", "bird_wallet_grant", "bird_api_key_issue",
               "bird_api_key_check", "bird_api_key_revoke", "bird_api_status", "bird_api_request_access",
               "bird_api_beta_grant", "bird_api_beta_revoke", "bird_api_idem_claim", "bird_api_idem_finish",
               "bird_api_gc", "bird_forget"):  # fmt: skip
        assert f"function public.{fn}(" in sql, fn
        assert f"public.{fn}(" in sql.split("grant execute", 1)[0] or fn == "bird_forget"
    assert "check (balance >= 0)" in sql and "unique (owner, reason, ref)" in sql
    assert "for update" in sql and "append-only" in sql
    assert sql.count("security definer") >= 15 and sql.count("set search_path = ''") >= 16
    assert "grant execute on function %s to service_role" in sql and "to anon" not in sql.split("$$", 1)[1]
    assert "to authenticated" not in sql.split("$$", 1)[1]
    assert "on delete cascade" in sql
    # the hold refuses a settled ref and checks the daily cap; settle debits an overrun; open holds are swept
    assert "'ref_used'" in sql and "'daily_cap'" in sql and "held + bal" in sql
    assert "function public.bird_wallet_settle_stale(" in sql and "bird_wallet_settle_stale(3600)" in sql
    # the ledger cannot be truncated, the balance moves through the functions only, service_role writes neither
    assert "before truncate on bird.wallet_ledger" in sql and "bird.wallets_guard()" in sql
    assert "revoke insert, update, delete, truncate on bird.wallets, bird.wallet_ledger" in sql
    assert "insert into bird.wallet_closures (balance_left)" in sql


def test_pricing_formula_and_estimate():
    assert api_pricing.credits(0, 0, level="colibri")[0] == 1
    n, b = api_pricing.credits(4000, 2000, ocr_pages=2, images=1, level="faucon")
    assert n == 11 and b["level_multiplier"] == 1.5  # ceil((1 + 1 + 2 + 2 + 1) * 1.5) = ceil(10.5)
    assert api_pricing.level_of("auto") == "albatros"
    est = api_pricing.estimate(3000, 1536, pages=3, scanned_pages=10, level="auto", repair=True)
    real = api_pricing.credits(4000, 1536, ocr_pages=6, level="albatros")[0]
    assert est >= real
    pub = api_pricing.public()
    assert pub["status"] == "beta" and pub["note"] == "tarif bêta, susceptible d'évoluer"
    assert "€" not in str(pub) and "eur" not in str(pub).lower()
