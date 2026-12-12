"""No live provider. PostgreSQL cases use the same explicit throwaway connection as test_workshop."""
import json
from types import SimpleNamespace

import httpx
import pytest

from birds.workshop import lifecycle, railway
from scripts import atelier_reconcile as maintenance
from tests import test_workshop as workshop


@pytest.mark.parametrize("body", [
    {"data": {}}, {"data": {"sandbox": {}}}, {"data": {"sandbox": False}},
    {"data": {"sandbox": {"id": "other", "status": "DESTROYED"}}},
    {"data": {"sandbox": {"id": "m"}}}, {"data": {"sandbox": {"id": "m", "status": "DESTROYING"}}},
    {"data": {"sandbox": {"id": "m", "status": "NEW_ENUM"}}},
    {"errors": [{"message": "environment not found"}], "data": {"sandbox": None}},
    {"errors": [{"message": "Sandbox not found"}, {"message": "Not Authorized"}]},
    {"errors": [{"message": "Sandbox not found"}], "data": {"sandbox": {"id": "m", "status": "RUNNING"}}},
    {"errors": None, "data": {"sandbox": None}},
])
def test_bad_or_ambiguous_status_is_never_gone(body):
    driver, seen = workshop.railway_rig({railway.GRAPHQL_URL: lambda _: httpx.Response(200, json=body)})
    with pytest.raises(lifecycle.DriverError) as exc:
        driver.status("m")
    assert exc.value.code in {"bad_answer", "refused"}
    assert len(seen) == 1 and seen[0][2]["query"] == railway.STATUS


@pytest.mark.parametrize("operation", ["keepalive", "destroy"])
def test_missing_mutation_result_is_not_confirmation(operation):
    driver, _ = workshop.railway_rig({railway.GRAPHQL_URL: lambda _: httpx.Response(200, json={"data": {}})})
    with pytest.raises(lifecycle.DriverError, match="bad_answer"):
        getattr(driver, operation)("m")


def configure(monkeypatch):
    monkeypatch.setenv(railway.TOKEN_VAR, "private_token")
    monkeypatch.setenv(railway.ENVIRONMENT_VAR, workshop.ENV_ID)
    monkeypatch.setenv("BIRD_ATELIER_IDLE_MIN", "15")
    monkeypatch.setenv("PGHOST", "/local/test")
    monkeypatch.setenv("PGDATABASE", "test")
    monkeypatch.setenv("PGUSER", "test")
    monkeypatch.setenv("PGPASSWORD", "private_password")


@pytest.mark.parametrize("apply", [False, True])
def test_operator_command_defaults_to_simulation_and_never_prints_details(monkeypatch, capsys, apply):
    configure(monkeypatch)
    if apply:
        monkeypatch.setenv("PGHOST", "db.example.invalid")
    calls = []

    def sql(argv, **kwargs):
        assert "private" not in repr(argv) and railway.TOKEN_VAR not in kwargs["env"]
        assert kwargs["env"].get("PGSSLMODE") == ("verify-full" if apply else None)
        calls.append(kwargs["input"])
        if "UPDATE" in calls[-1]:
            return SimpleNamespace(returncode=0, stdout="1")
        return SimpleNamespace(returncode=0, stdout=json.dumps([{"machine_id": "private_id", "revision": "b" * 64}]))

    driver, seen = workshop.railway_rig({railway.GRAPHQL_URL: lambda _: httpx.Response(200, json={"data": {"sandbox": None}})})
    monkeypatch.setattr(maintenance.subprocess, "run", sql)
    monkeypatch.setattr(railway, "RailwayDriver", lambda *a, **k: driver)
    assert maintenance.main(["--apply"] if apply else []) == 0
    out = capsys.readouterr().out
    assert "private" not in out and "b" * 64 not in out
    assert json.loads(out) == dict(simulation=not apply, candidates=1, absent=1, stored=int(apply), retained=0, changed=0)
    assert len(calls) == len(seen) == 1 + int(apply) and "READ ONLY" in calls[0]
    assert all(req[2]["query"] == railway.STATUS for req in seen)


def test_operator_never_echoes_database_errors(monkeypatch, capsys):
    configure(monkeypatch)
    monkeypatch.setattr(maintenance.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=1, stderr="private credentials"))
    assert maintenance.main([]) == 2
    assert json.loads(capsys.readouterr().out) == {"error": "check_configuration_and_database"}


@pytest.mark.parametrize("status", [401, 403, 429, 502])
def test_uncertain_second_answer_aborts_before_any_write(status):
    responses = iter([200, 200, 200, status])

    def respond(_):
        return httpx.Response(next(responses), json={"data": {"sandbox": None}})

    def query(sql):
        assert "UPDATE" not in sql
        return [{"machine_id": m, "revision": m * 64} for m in "ab"]

    driver, seen = workshop.railway_rig({railway.GRAPHQL_URL: respond})
    with pytest.raises(lifecycle.DriverError):
        maintenance.reconcile(driver, 15, query=query, apply=True)
    assert len(seen) == 4


def test_reappearing_machine_and_invalid_inputs_never_write():
    replies = iter([lifecycle.GONE, lifecycle.RUNNING])
    driver = SimpleNamespace(status=lambda mid: lifecycle.MachineInfo(mid, next(replies)))

    def query(sql):
        assert "UPDATE" not in sql
        return [{"machine_id": "m", "revision": "a" * 64}]

    assert maintenance.reconcile(driver, 15, apply=True, query=query)["retained"] == 1
    for bad in [{"limit": 26}, {"limit": -1}, {"apply": "False"}]:
        with pytest.raises(ValueError):
            maintenance.reconcile(driver, 15, query=query, **bad)


@pytest.mark.skipif(not workshop.PG, reason="no BIRD_TEST_PG")
@pytest.mark.parametrize("race", ["none", "heartbeat", "nonce", "replacement", "same_values"])
def test_postgres_reconciliation_checks_activity_identity_and_version(race):
    db = workshop.PgStore(workshop.PG)
    db.clean()
    acct = db.new_account()
    projects = {"vanished": "ready", "present": "ready", "starting": "preparing", "recent": "ready"}
    for i, (mid, state) in enumerate(projects.items()):
        args = {"ws": str(i) * 64, "nonce": "d" * 32, "cap": 5}
        assert db.call("machine_claim", acct, args)["claimed"]
        assert db.call("machine_update", acct, {**args, "machine_id": mid, "state": state,
                                                "url": "https://example.test"})["ok"]
    db.shift(1080)
    db.call("machine_touch", acct, {"ws": "3" * 64, "kept": True})

    def query(sql):
        return json.loads(db.sql(sql))

    def status(mid):
        assert mid in ("vanished", "present")
        return lifecycle.MachineInfo(mid, lifecycle.GONE if mid == "vanished" else lifecycle.RUNNING)

    driver = SimpleNamespace(status=status)
    report = maintenance.reconcile(driver, 15, query=query)
    assert report == dict(simulation=True, candidates=2, retained=1, absent=1, stored=0, changed=0)
    assert db.call("machine_get", acct, {"ws": "0" * 64})["machine"]["state"] == "ready"

    def concurrent(sql):
        if "UPDATE" in sql and race != "none":
            change = {"heartbeat": "last_used_at=now(), kept_at=now()", "nonce": "nonce=repeat('a',32)",
                      "replacement": "machine_id='replacement'", "same_values": "url=url"}[race]
            db.sql(f"update bird.environment_machines set {change} where machine_id='vanished'")
        return query(sql)

    report = maintenance.reconcile(driver, 15, apply=True, query=concurrent)
    assert report["stored"] == int(race == "none") and report["changed"] == int(race != "none")
    rows = {r["ws"][0]: r for r in db.call("machine_list", acct, {})["machines"]}
    assert [rows[i]["state"] for i in "123"] == ["ready", "preparing", "ready"]
    if race == "none":
        assert rows["0"]["state"] == "stored" and rows["0"]["machine_id"] is None and rows["0"]["url"] is None
        assert maintenance.reconcile(driver, 15, apply=True, query=query)["stored"] == 0
    else:
        assert rows["0"]["state"] == "ready"
    db.clean()
