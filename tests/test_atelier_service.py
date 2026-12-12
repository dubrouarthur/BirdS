"""The Atelier machine (deploy/atelier, docs/ATELIER.md): one private Bird Runner per account + project.

Three things are held here: the profile (which variables and settings make a runner an Atelier machine), the calls
that create, stop and remove one machine on Railway (against a fake API: nothing here touches Railway), and the
machine itself: the real runner started on a local port with the profile's variables, then the proof run
(selftest.py) against it. The package gate's own guards are tested in tests/test_runner_v5.py."""

import base64
import gzip
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "0123456789abcdef" * 4  # the shape Railway generates: 64 lowercase hex
KEY = "w" * 43  # a workspace key as Bird derives it (an HMAC, base64)


def _load(name):
    spec = importlib.util.spec_from_file_location("atelier_" + name, ROOT / "deploy/atelier" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


atelier = _load("atelier")


# ---------------------------------------------------------------- the profile


def test_the_profile_opens_the_registries_and_nothing_else():
    v = atelier.variables()
    assert v["RUNNER_PACKAGES"] == "pypi,npm" and v["RUNNER_WORK"] == atelier.MOUNT == "/work" and v["PORT"] == "8080"
    assert "RUNNER_NETWORK" not in v and "RUNNER_STRICT" not in v  # never « open »; the image's strict mode is kept
    assert atelier.variables("none")["RUNNER_PACKAGES"] == ""
    for level in ("hosts", "open", "full", ""):
        with pytest.raises(ValueError):
            atelier.variables(level)


def test_the_token_is_generated_by_the_platform_or_derived_never_short():
    assert atelier.variables()["RUNNER_TOKEN"] == '${{secret(64, "abcdef0123456789")}}'
    assert atelier.variables(token=TOKEN)["RUNNER_TOKEN"] == TOKEN
    with pytest.raises(ValueError):
        atelier.variables(token="short")


def test_the_settings_are_the_runner_image_with_a_volume_and_sleep():
    s = atelier.settings("owner/repo", "main", "a" * 40)
    assert s["rootDirectory"] == "/deploy/runner" and s["healthcheckPath"] == "/healthz" and s["sleepApplication"] is True
    assert s["volume"]["mountPath"] == atelier.variables()["RUNNER_WORK"] and s["source"]["commitSha"] == "a" * 40
    assert s["startCommand"].endswith("exec python -I /opt/bird-runner/runner.py'")
    assert "commitSha" not in atelier.settings("owner/repo", "main")["source"]


def test_a_machine_name_says_nothing_of_the_account_or_the_project():
    a, b = atelier.machine_name(KEY), atelier.machine_name(KEY[:-1] + "x")
    assert atelier.NAME.fullmatch(a) and a == atelier.machine_name(KEY) and a != b and KEY[:8] not in a
    with pytest.raises(ValueError):
        atelier.machine_name("short")


def test_the_proof_run_is_packed_whole():
    packed = atelier.pack_selftest()
    assert gzip.decompress(base64.b64decode(packed)) == (ROOT / "deploy/atelier/selftest.py").read_bytes()
    assert "\n" not in packed and atelier.variables(selftest_gz=packed)["ATELIER_SELFTEST_GZ"] == packed


# ---------------------------------------------------------------- the fleet, against a fake Railway API


class FakeRailway:
    """Answers the operations ``Fleet`` uses; records each call (operation name, variables)."""

    def __init__(self, fail_on=""):
        self.services: dict[str, str] = {}
        self.calls: list[tuple[str, dict]] = []
        self.fail_on, self.status = fail_on, "SUCCESS"

    def send(self, query, variables):
        op = next(k for k, v in atelier.Q.items() if v == query)
        self.calls.append((op, variables))
        if op == self.fail_on:
            raise atelier.RailwayError("Railway API refused: no")
        if op == "find":
            return {"project": {"services": {"edges": [{"node": {"id": i, "name": n}} for i, n in self.services.items()]}}}
        if op == "create":
            self.services["svc-1"] = variables["input"]["name"]
            return {"serviceCreate": {"id": "svc-1", "name": variables["input"]["name"]}}
        if op == "domain":
            return {"serviceDomainCreate": {"domain": "machine.example"}}
        if op == "status":
            return {"deployments": {"edges": [{"node": {"id": "dep-1", "status": self.status}}] if self.status else []}}
        if op == "remove":
            self.services.pop(variables["id"], None)
        return {"deploymentStop": True} if op == "stop" else {}


def _fleet(fake):
    api = atelier.Railway("railway-api-token-not-a-real-one", send=fake.send)
    return api, atelier.Fleet(api, "proj", "env", "owner/repo", "main", "b" * 40)


def test_ensure_creates_one_machine_in_order_and_only_once():
    fake = FakeRailway()
    api, fleet = _fleet(fake)
    got = fleet.ensure(KEY, token=TOKEN)
    assert got == {"service": "svc-1", "name": atelier.machine_name(KEY), "created": True, "domain": "machine.example"}
    assert [op for op, _ in fake.calls] == ["find", "create", "variables", "instance", "limits", "volume", "domain", "connect"]
    by = dict(fake.calls)
    assert by["variables"]["input"]["variables"]["RUNNER_TOKEN"] == TOKEN and by["variables"]["input"]["skipDeploys"] is True
    assert by["variables"]["input"]["serviceId"] == "svc-1" and by["instance"]["service"] == "svc-1"
    assert by["instance"]["input"]["sleepApplication"] is True and by["volume"]["input"]["mountPath"] == "/work"
    assert by["connect"] == {"id": "svc-1", "input": {"repo": "owner/repo", "branch": "main", "commitSha": "b" * 40}}
    # the source is connected last: the first build starts with the variables, the volume and the settings in place
    again = fleet.ensure(KEY, token=TOKEN)
    assert again["created"] is False and again["service"] == "svc-1" and api.calls == 9


def test_a_machine_that_cannot_be_finished_is_removed():
    fake = FakeRailway(fail_on="volume")
    _, fleet = _fleet(fake)
    with pytest.raises(atelier.RailwayError):
        fleet.ensure(KEY, token=TOKEN)
    assert fake.calls[-1] == ("remove", {"id": "svc-1"}) and fake.services == {}


def test_status_speaks_birds_words_and_stop_targets_the_live_deployment():
    fake = FakeRailway()
    _, fleet = _fleet(fake)
    for status, word in (("SUCCESS", "ready"), ("SLEEPING", "asleep"), ("BUILDING", "preparing"), ("CRASHED", "unavailable"),
                         ("REMOVED", "stopped"), ("SOMETHING_NEW", "unavailable"), ("", "none")):  # fmt: skip
        fake.status = status
        assert fleet.status("svc-1")["state"] == word
    fake.status = "SUCCESS"
    assert fleet.stop("svc-1") is True and fake.calls[-1] == ("stop", {"id": "dep-1"})
    fleet.start("svc-1")
    assert fake.calls[-1] == ("deploy", {"service": "svc-1", "environment": "env"})
    fleet.remove("svc-1")
    assert fake.calls[-1] == ("remove", {"id": "svc-1"})


def test_no_token_in_a_plan_a_repr_or_an_error():
    fake = FakeRailway(fail_on="create")
    api, fleet = _fleet(fake)
    plan = json.dumps(fleet.plan(KEY, token=TOKEN))
    assert TOKEN not in plan and "<hidden>" in plan and "railway-api-token" not in plan + repr(api) + repr(fleet.__dict__)
    assert '${{secret(64' in json.dumps(fleet.plan(KEY))  # the generator is not a secret: it stays readable
    with pytest.raises(atelier.RailwayError) as e:
        fleet.ensure(KEY, token=TOKEN)
    assert TOKEN not in str(e.value) and "railway-api-token" not in str(e.value)


def test_the_command_line_prints_a_plan_and_calls_nothing():
    r = subprocess.run([sys.executable, "-I", str(ROOT / "deploy/atelier/atelier.py"), "plan", KEY],
                       capture_output=True, text=True, timeout=20, check=False)  # fmt: skip
    got = json.loads(r.stdout)
    assert r.returncode == 0 and got["name"] == atelier.machine_name(KEY) and len(got["steps"]) == 7


# ---------------------------------------------------------------- the machine: the real runner with the profile


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(work: Path):
    """The runner with the Atelier profile; its volume is ``work``. (url, process, log file)"""
    port = _port()
    env = {**atelier.variables(token=TOKEN), "PATH": os.environ.get("PATH", ""), "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_STRICT": "1"}  # fmt: skip  (the image sets RUNNER_STRICT=1)
    log = work.with_suffix(f".{port}.log")
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=log.open("wb"))  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                return url, p, log
        except httpx.HTTPError:
            time.sleep(0.1)
    p.kill()
    pytest.skip("the runner did not start here")


@pytest.fixture(scope="module")
def volume():
    work = Path(tempfile.mkdtemp(prefix="bird-atelier-", dir="/var/tmp" if os.access("/var/tmp", os.W_OK) else None))
    os.chmod(work, 0o711)
    yield work
    shutil.rmtree(work, ignore_errors=True)
    for f in work.parent.glob(work.name + ".*.log"):
        f.unlink(missing_ok=True)


def _first_start(volume):
    url, p, log = _start(volume)
    if not httpx.get(url + "/healthz", timeout=5).json().get("loopback"):
        p.kill()
        p.wait()
        pytest.skip("no separate namespaces on this kernel: the machine needs them")
    return url, p, log


@pytest.fixture(scope="module")
def machine(volume):
    url, p, log = _first_start(volume)
    yield url, log
    p.kill()
    p.wait()


def _sh(url, code, session="projet", token=TOKEN, timeout=30):
    r = httpx.post(url + "/v1/exec", json={"session": session, "kind": "shell", "code": code, "timeout": timeout},
                   headers={"Authorization": f"Bearer {token}"} if token else {}, timeout=timeout + 30)  # fmt: skip
    return r.status_code, r.json()


def test_the_machine_keeps_the_runner_contract_with_the_gate_on(machine):
    url, _ = machine
    h = httpx.get(url + "/healthz", timeout=5).json()
    assert h["ok"] and h["ready"] and h["network"] == "isolated" and h["sessions"] == "separated"
    assert h["packages"] == ["pypi", "npm"] and h["limits"]["timeout_s"] == 600 and h["limits"]["session_mb"] == 1500
    assert h["background"]["max_s"] == 7200


def test_the_machine_answers_its_own_token_only(machine):
    url, log = machine
    assert _sh(url, "true", token="")[0] == 401 and _sh(url, "true", token="f" * 64)[0] == 401
    assert _sh(url, "echo ok")[1]["stdout"] == "ok\n"
    assert TOKEN not in log.read_text()


def test_a_run_reaches_the_registries_gate_and_nothing_else(machine):
    """Without the Internet: the gate refuses another host before any connection, and the run has no interface."""
    url, log = machine
    code = ("echo \"proxy=$HTTPS_PROXY scripts=$NPM_CONFIG_IGNORE_SCRIPTS\"; curl -sS -m 5 https://example.com 2>&1 | tail -1; "
            "curl -sS -m 4 --noproxy '*' https://pypi.org/ >/dev/null 2>&1 && echo DIRECT-REACHED; "
            "env | grep -c RUNNER_ ; echo end")  # fmt: skip
    status, got = _sh(url, code)
    out = got["stdout"]
    assert status == 200 and got["packages"] is True and got["network"] == "isolated"
    assert "proxy=http://127.0.0.1:3128 scripts=true" in out and "DIRECT-REACHED" not in out
    assert "\n0\nend" in out  # the machine's token and settings are not in the run's environment
    assert {e["host"]: e["denied"] for e in got["egress"]}.get("example.com") == 1
    assert "DENIED example.com" in log.read_text()


def test_the_work_folder_outlives_the_machine(volume):
    """The volume: what a session wrote is there when the service starts again (a restart, a wake after sleep)."""
    url, p, _ = _first_start(volume)
    try:
        assert _sh(url, "mkdir -p site && echo bonjour > site/index.html && echo fait", session="garde")[1]["stdout"] == "fait\n"
    finally:
        p.kill()
        p.wait()
    url, p, _ = _start(volume)
    try:
        assert _sh(url, "cat site/index.html", session="garde")[1]["stdout"] == "bonjour\n"
        assert _sh(url, "test -e site && echo vu || echo rien", session="autre")[1]["stdout"] == "rien\n"  # another session
    finally:
        p.kill()
        p.wait()


def test_the_proof_run_reads_the_machine_and_prints_no_secret(machine):
    """selftest.py against the local machine. Installs need the Internet: where this computer has none, the run
    still reports the token's shape, the 401s, the folder and the refusals; the installs are then not asserted."""
    url, _ = machine
    env = {"PATH": os.environ.get("PATH", ""), "ATELIER_URL": url, "RUNNER_TOKEN": TOKEN,
           "ATELIER_SELFTEST_SESSION": "preuve", "ATELIER_SELFTEST_NPM": "is-odd"}  # fmt: skip
    r = subprocess.run([sys.executable, "-I", str(ROOT / "deploy/atelier/selftest.py")], env=env, capture_output=True,
                       text=True, timeout=400, check=False)  # fmt: skip
    line = next(x for x in r.stdout.splitlines() if x.startswith("ATELIER-SELFTEST "))
    got = json.loads(line.split(" ", 1)[1])
    assert TOKEN not in r.stdout + r.stderr and got["token"] == {"length": 64, "hex64": True}
    assert got["auth"] == {"no_token": 401, "wrong_token": 401}
    assert got["health"]["network"] == "isolated" and got["health"]["packages"] == ["pypi", "npm"]
    assert got["folder"]["boots"] >= 1
    assert got["egress"]["other_host_refused"] and got["egress"]["direct_refused"] and got["egress"]["denied"] == ["example.com"]
    assert got["pip"]["gate"] is True and got["npm"]["gate"] is True
    reached = any(e.get("down", 0) > 10_000 for e in got["pip"]["egress"] or [])
    if reached:  # the registry answered through the gate: the package must have been installed and imported
        assert got["pip"]["ok"], got["pip"]
