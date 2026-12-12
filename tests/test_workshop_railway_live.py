"""The Railway driver against what Railway really answered (11/12/2026), and, on demand, against Railway itself.

1. RECORDED: answers copied from real calls on the project « bird-atelier » (environment « sandboxes »), with nothing
   secret in them (ids of machines destroyed since; no token: the project token was injected by a proxy and never
   seen, the runner tokens were random and are not here). They pin the names ``railway.py`` relies on.
2. LIVE (``BIRD_ATELIER_LIVE=1``, network, a project token in ``BIRD_ATELIER_RAILWAY_TOKEN`` or a proxy that injects
   it, ``BIRD_ATELIER_CHECKPOINT``): the Manager creates a real machine from the golden checkpoint, starts the runner,
   waits for « ready » (runner says ready, network isolated, sessions separated), loses it as the idle timeout would,
   gets a new one at the next call, puts it away. ``/healthz`` is read FROM INSIDE the machine on its own public
   domain (out through Railway's NAT, back through Railway's edge): a development session may not reach
   ``*.up.railway.app`` itself.
"""

from __future__ import annotations

import json
import os
import time

import httpx
import pytest

from birds.workshop import lifecycle, policy, railway, store
from birds.workshop.lifecycle import MachineSpec, Manager

ENV = "7c63619a-f7e4-4c9e-8883-63dd4fafd923"
SID = "0d1a0b1e-2e2b-4336-b467-178896a27c7b"

# ---------------------------------------------------------------- recorded answers (real, 11/12/2026, no secret)
REC = {
    "create": {"data": {"sandboxCreate": {"id": SID, "status": "CREATING", "region": "europe-west4-drams3a",
                                          "failureReason": None, "domains": []}}},
    "status_running": {"data": {"sandbox": {"id": SID, "status": "RUNNING", "region": "europe-west4-drams3a",
                                            "failureReason": None,
                                            "domains": [{"domain": "bird-atelier-88e1fde776039033.up.railway.app",
                                                         "port": 8080}]}}},
    "status_unknown": {"data": {"sandbox": None}},
    "status_destroyed": {"data": {"sandbox": {"id": SID, "status": "DESTROYED", "region": "", "failureReason": None,
                                              "domains": []}}},
    "exec_start": {"data": {"sandboxExec": {"exitCode": 0, "stdout": (
        '{"ok": true, "version": 10, "network": "isolated", "user": "per_session", "sessions": "separated", '
        '"ready": true, "stream": true, "loopback": true, "tmp": "private", "packages": ["pypi", "npm"]}'),
        "stderr": "", "timedOut": False, "truncated": False}}},
    "heartbeat": {"data": {"sandboxHeartbeat": {"id": SID, "status": "RUNNING"}}},
    "heartbeat_destroyed": {"data": {"sandboxHeartbeat": {"id": SID, "status": "DESTROYED"}}},
    "destroy": {"data": {"sandboxDestroy": {"id": SID, "status": "RUNNING"}}},
    "destroy_unknown": {"data": {"sandboxDestroy": None}},
    "other_environment": {"errors": [{"message": "Not Authorized", "path": ["sandbox"],
                                      "extensions": {"code": "INTERNAL_SERVER_ERROR"}}], "data": {"sandbox": None}},
    "too_long_command": {"errors": [{"message": "Problem processing request"}]},
    "exec_destroyed": {"errors": [{"message": "Sandbox is destroyed, cannot exec"}]},
    "session": {"baseUrl": "https://ssh.railway.com:2226", "expiresInSec": 300, "token": "<session token>"},
}  # fmt: skip
# the runner's /healthz in a Railway Sandbox, read from inside the machine on its public domain
HEALTH = {"ok": True, "version": 10, "network": "isolated", "user": "per_session", "sessions": "separated",
          "ready": True, "packages": ["pypi", "npm"]}  # fmt: skip
# what the same runner answered in an ordinary Railway service (a container that refuses user namespaces)
HEALTH_CONTAINER = {"ok": True, "version": 10, "network": "open", "user": "per_session", "sessions": "shared",
                    "ready": False, "packages": []}  # fmt: skip


def replay(answers: dict):
    """A transport that answers each operation with the recorded answer named in ``answers``."""
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        seen.append((str(request.url), dict(request.headers), body))
        if str(request.url) == railway.SESSIONS_URL:
            return httpx.Response(200, json=REC[answers["session"]])
        if str(request.url) != railway.GRAPHQL_URL:
            return httpx.Response(404, json={"message": "no gateway in a replay"})
        op = body["query"].split("(", 1)[0].split()[-1]  # « mutation sandboxCreate(… » -> sandboxCreate
        return httpx.Response(200, json=REC[answers[op]])

    return httpx.Client(transport=httpx.MockTransport(handle)), seen


def driver(answers, **kw):
    client, seen = replay(answers)
    return railway.RailwayDriver("project-token-of-the-test", ENV, client=client, **kw), seen


SPEC = MachineSpec("bird-0123456789ab", {"PORT": "8080", "RUNNER_TOKEN": "t" * 64, "RUNNER_PACKAGES": "pypi,npm"},
                   idle_min=30, packages=True)  # fmt: skip


def test_names_are_the_confirmed_ones():
    assert railway.FIELDS["env"] == "variables" and railway.FIELDS["checkpoint"] == ("template", "name")
    assert railway.FIELDS["destroy"] == "sandboxDestroy" and railway.FIELDS["heartbeat"] == "sandboxHeartbeat"
    assert railway.FIELDS["session_token"] == ("token",) and railway.FIELDS["session_url"] == ("baseUrl",)
    drv, _ = driver({}, checkpoint="bird-runner-v10-73b191ec")
    body = drv.create_input(SPEC)
    assert body["template"] == {"name": "bird-runner-v10-73b191ec"} and "region" not in body  # a checkpoint boots where captured
    assert body["networkIsolation"] == "PRIVATE" and body["publicDomains"] == [{"port": 8080}]
    assert body["idleTimeoutMinutes"] == 30 and body["variables"]["RUNNER_TOKEN"] == "t" * 64
    assert "env" not in body and "checkpoint" not in body
    fresh, _ = driver({})
    assert fresh.create_input(SPEC)["region"] == "europe-west4-drams3a" and "template" not in fresh.create_input(SPEC)


def test_a_machine_from_create_to_destroy_on_the_recorded_answers():
    drv, seen = driver({"sandboxCreate": "create", "sandbox": "status_running", "sandboxExec": "exec_start",
                        "sandboxHeartbeat": "heartbeat", "sandboxDestroy": "destroy"}, checkpoint="golden")  # fmt: skip
    info = drv.create(SPEC)
    assert (info.id, info.status, info.url) == (SID, lifecycle.CREATING, None)
    st = drv.status(SID)
    assert (st.status, st.url) == (lifecycle.RUNNING, "https://bird-atelier-88e1fde776039033.up.railway.app")
    drv.start(SID, SPEC)
    sent = seen[2][2]["variables"]
    assert sent["command"] == "/opt/bird-atelier/start.sh" and sent["timeoutSec"] == railway.START_TIMEOUT_S
    assert "t" * 64 not in json.dumps(seen[2][2])  # the start carries no value: the token is a machine variable
    drv.keepalive(SID)
    assert "sandboxHeartbeat" in seen[3][2]["query"]
    drv.destroy(SID)
    assert "sandboxDestroy" in seen[4][2]["query"] and seen[4][2]["variables"] == {"environmentId": ENV, "id": SID}
    for _, headers, _ in seen:
        assert headers["project-access-token"] == "project-token-of-the-test" and "authorization" not in headers


def test_gone_machines_unknown_ids_and_errors_as_railway_gives_them():
    drv, _ = driver({"sandbox": "status_unknown", "sandboxDestroy": "destroy_unknown",
                     "sandboxHeartbeat": "heartbeat_destroyed"})  # fmt: skip
    assert drv.status(SID).status == lifecycle.GONE
    drv.destroy(SID)  # null: already gone is a success
    with pytest.raises(lifecycle.DriverError) as e:
        drv.keepalive(SID)  # a heartbeat on a destroyed machine answers DESTROYED: it is gone, not kept
    assert e.value.code == "gone"
    done, _ = driver({"sandbox": "status_destroyed"})
    assert done.status(SID).status == lifecycle.GONE
    other, _ = driver({"sandbox": "other_environment"})
    with pytest.raises(lifecycle.DriverError) as e:
        other.status(SID)
    assert e.value.code == "refused" and "project-token" not in str(e.value)
    dead, _ = driver({"sandboxExec": "exec_destroyed"})
    with pytest.raises(lifecycle.DriverError) as e:
        dead.exec(SID, "true")
    assert e.value.code == "gone"
    long, _ = driver({"sandboxExec": "too_long_command"})
    with pytest.raises(lifecycle.DriverError):
        long.exec(SID, "x" * 34000)


def test_the_http_exec_path_uses_the_project_token_header_and_the_base_url():
    drv, seen = driver({"session": "session"}, exec_via="http")
    with pytest.raises(lifecycle.DriverError):
        drv.exec(SID, "true")  # the replay has no gateway; the request is what is checked
    url, headers, body = seen[0]
    assert url == railway.SESSIONS_URL and headers["project-access-token"] == "project-token-of-the-test"
    assert body == {"environmentId": ENV, "instanceId": SID, "kind": "sandbox", "scope": "shell"}
    assert seen[1][0] == "https://ssh.railway.com:2226/http/exec" and seen[1][1]["authorization"] == "Bearer <session token>"


def test_ready_means_isolated_and_separated_as_a_sandbox_answers_and_a_container_does_not():
    assert lifecycle.serving(HEALTH)
    assert not lifecycle.serving(HEALTH_CONTAINER)
    assert not lifecycle.serving({k: v for k, v in HEALTH.items() if k != "sessions"})  # silence is not « separated »


def test_keepalive_comes_well_inside_the_idle_limit():
    # traffic on the published domain does not reset Railway's idle timer: only commands and heartbeats do
    m = Manager(store.MemoryStore(), lifecycle.FakeDriver(), b"k" * 32, idle_min=5, keepalive_s=600)
    assert m.keepalive_s == 100
    assert Manager(store.MemoryStore(), lifecycle.FakeDriver(), b"k" * 32, idle_min=30).keepalive_s == 600


# ---------------------------------------------------------------- live
LIVE = os.environ.get("BIRD_ATELIER_LIVE") == "1"


def _client():
    def drop_placeholder(request):  # « proxy-injected »: the session's proxy adds the real header
        if request.headers.get("project-access-token") == "proxy-injected":
            del request.headers["project-access-token"]

    return httpx.Client(timeout=120, trust_env=True, event_hooks={"request": [drop_placeholder]})


@pytest.mark.skipif(not LIVE, reason="BIRD_ATELIER_LIVE=1 creates real Railway machines (and destroys them)")
def test_live_a_real_machine_from_the_golden_checkpoint():
    checkpoint = os.environ.get(railway.CHECKPOINT_VAR) or pytest.skip("no BIRD_ATELIER_CHECKPOINT")
    drv = railway.RailwayDriver(os.environ.get(railway.TOKEN_VAR) or "proxy-injected",
                                os.environ.get(railway.ENVIRONMENT_VAR) or ENV, checkpoint=checkpoint,
                                client=_client())  # fmt: skip
    by_url: dict[str, str] = {}
    status = drv.status

    def remember(machine_id):
        info = status(machine_id)
        if info.url:
            by_url[info.url] = machine_id
        return info

    drv.status = remember

    def health(url, token):  # the machine's own public domain, read from inside the machine
        try:
            got = drv.exec(by_url[url], f"curl -fsS -m 5 {url}/healthz", 15)
        except lifecycle.DriverError:
            return None  # destroyed: over HTTP its domain answers 404 « Application not found »
        return json.loads(got["stdout"]) if got["exit_code"] == 0 else None

    db = store.MemoryStore()
    owner = "user:" + store.new_account()
    m = Manager(db, drv, os.urandom(32), idle_min=2, wait_s=60, check_s=0, health=health)
    pol = policy.BUILTIN["atelier"]
    made = []
    try:
        t = time.monotonic()
        got = m.ensure(owner, "project-live", pol)
        first_s = time.monotonic() - t
        assert got.ready, got
        made.append(next(iter(by_url.values())))
        assert lifecycle.serving(health(got.url, got.token))
        drv.destroy(made[0])  # what Railway's idle timeout does
        t = time.monotonic()
        again = m.ensure(owner, "project-live", pol)
        assert again.ready and again.url != got.url, again
        made.append(by_url[again.url])
        print(f"\nATELIER-LIVE first_ready_s={first_s:.1f} after_loss_ready_s={time.monotonic() - t:.1f}")
        assert m.sleep(owner, "project-live")
        assert drv.status(made[-1]).status == lifecycle.GONE
    finally:
        for mid in made:
            drv.destroy(mid)
