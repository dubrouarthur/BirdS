"""Exercise the actual v10 gate from an Atelier checkpoint, without contacting any provider."""

import base64
import runpy
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.workshop import lifecycle, policy, railway, relay_gate, store

ROOT = Path(__file__).resolve().parents[1]
HOST = "www.askbird.io"


@pytest.fixture
def checkpoint(tmp_path):
    runner = tmp_path / "runner.py"
    shutil.copyfile(ROOT / "deploy/runner/runner.py", runner)
    runpy.run_path(str(ROOT / "deploy/atelier/engine/relay_gate.py"))["install"](runner)
    # Capture the exact command the driver would send, substituting only the two absolute paths.
    commands = []
    def record(mid, command, timeout):
        commands.append(command)
        return {"exit_code": 0}
    driver = SimpleNamespace(exec=record)
    spec = lifecycle.MachineSpec("test", {"RUNNER_TOKEN": "private-token", "RUNNER_BIRD_RELAY": "1"})
    railway.RailwayDriver.start(driver, "machine", spec)
    assert "private-token" not in commands[0] and len(commands[0]) < 15_000
    cmd = commands[0].replace("/opt/bird-runner/runner.py", str(runner)).replace(railway.START, "echo started")

    def boot():
        return subprocess.run(["/bin/sh", "-c", cmd], capture_output=True, text=True, timeout=5)

    return runner, boot


def test_unknown_checkpoint_is_not_rewritten(checkpoint):
    runner, boot = checkpoint
    unapproved = runner.read_bytes() + b"# unknown revision\n"
    runner.write_bytes(unapproved)
    result = boot()
    assert result.returncode != 0 and "unexpected Atelier runner revision" in result.stderr
    assert runner.read_bytes() == unapproved


def test_on_boot_upgrade_is_atomic_pinned_and_repeatable(checkpoint):
    runner, boot = checkpoint
    assert boot().stdout == "started\n"
    upgraded = runner.read_bytes()
    assert boot().stdout == "started\n"
    assert runner.read_bytes() == upgraded
    runner.write_bytes(upgraded + b"# other image\n")
    assert boot().returncode != 0
    assert runner.read_bytes() == upgraded + b"# other image\n"


@pytest.mark.parametrize("old,current", [(1, 0), (2, 3)])
@pytest.mark.parametrize("broken", [False, True])
def test_legacy_request_forwards_only_opted_in_after_frame(tmp_path, monkeypatch, old, current, broken):
    # Representative fragment with separate intermediate and final pins. No Git
    # checkout needed. A nonmatching result must leave the old file untouched.
    prefix = '''if PACKAGES and SEPARATE and not PKG_HOSTS:
    pass
def check_request(req, shots):
    dark = req.get("dark", False)
'''
    old_code = prefix + '''    if not isinstance(dark, bool):
        raise ValueError
    return {"dark": dark,
            "accept": accept_request(req.get("accept"))}
'''
    target = prefix + '''    after_shot = req.get("after_shot", False)
    if not isinstance(dark, bool) or not isinstance(after_shot, bool):
        raise ValueError
    return {"dark": dark,
            **({"after_shot": True} if after_shot and 1280 in shots else {}),
            "accept": accept_request(req.get("accept"))}
'''
    def final(source):
        return source.replace("if PACKAGES and SEPARATE and not", "if PKG_HOSTS and SEPARATE and not")

    def pin(source):
        return sha256(source.encode()).hexdigest()

    pins = list(relay_gate._PINS)
    pins[old] = (pins[old][0], pin(old_code), pin(final(old_code)))
    pins[current] = (*pins[current][:2], pin(final(target) + (" " if broken else "")))
    encoded = base64.b85encode(b"".join(bytes.fromhex(h) for triple in pins for h in triple)).decode()
    monkeypatch.setattr(relay_gate, "PREPARE", relay_gate.PREPARE.replace(relay_gate._DATA, encoded))
    runner = tmp_path / "runner.py"
    runner.write_text(old_code)
    command = relay_gate.prepare("echo ready").replace("/opt/bird-runner/runner.py", str(runner))
    result = subprocess.run(["/bin/sh", "-c", command], capture_output=True, text=True, timeout=5)
    if broken:
        assert result.returncode and not result.stdout and runner.read_text() == old_code
        return
    assert result.stdout == "ready\n" and runner.read_text() == final(target)
    validate = runpy.run_path(str(runner), init_globals={"PKG_HOSTS": (), "accept_request": lambda v: v})["check_request"]
    assert validate({"after_shot": True}, [1280])["after_shot"]
    assert "after_shot" not in validate({}, [360, 1280])
    assert "after_shot" not in validate({"after_shot": True}, [360])
    with pytest.raises(ValueError):
        validate({"after_shot": "true"}, [1280])


class Pipe:
    def __init__(self, chunks=0):
        self.chunks, self.sent = chunks, 0

    def recv(self, size):
        if self.chunks == 0:
            return b""
        self.chunks -= 1
        return b"x" * size

    def sendall(self, data):
        self.sent += len(data)

    def settimeout(self, seconds):
        self.timeout = seconds

    def shutdown(self, *_):
        pass

    def close(self):
        pass


@pytest.mark.parametrize("enabled,packages", [(True, True), (False, True), (True, False), (False, False)])
def test_only_the_enabled_bird_host_gets_the_model_allowance(checkpoint, monkeypatch, tmp_path, enabled, packages):
    runner, boot = checkpoint
    assert boot().returncode == 0
    monkeypatch.setenv("RUNNER_PACKAGES", "pypi,npm" if packages else "")
    monkeypatch.setenv("RUNNER_BIRD_RELAY", "1" if enabled else "0")
    monkeypatch.setenv("RUNNER_WORK", str(tmp_path))
    module = runpy.run_path(str(runner))
    allowed = {"pypi.org", "files.pythonhosted.org", "registry.npmjs.org"} if packages else set()
    assert module["PKG_HOSTS"] == (allowed | ({HOST} if enabled else set()))
    if not enabled:
        return
    gate = module["Gate"](tmp_path / "project")
    state = module["usage"](gate.name)
    source, target = Pipe(20), Pipe()
    gate._pipe(source, target, HOST, True, [0, 0])
    assert source.timeout == 360 and target.sent == 20 * 65536
    assert not state["blocked"] and state["up"] == 0 and state["relay_up"] == target.sent
    # The registry still gets its 256 KiB limit, within the same session.
    packages, target = Pipe(5), Pipe()
    gate._pipe(packages, target, "pypi.org", True, [0, 0])
    assert packages.timeout == 60 and state["blocked"] and target.sent == 256 * 1024
    other = module["Gate"](tmp_path / "second")
    session = module["usage"](other.name)
    session["relay_up"] = 32 * 1024 * 1024
    other._pipe(Pipe(1), Pipe(), HOST, True, [0, 0])
    assert session["blocked"] == "model upload quota spent"


def test_private_project_without_packages_uses_only_the_relay(checkpoint, monkeypatch, tmp_path):
    from birds.harness import runner
    from birds.web import atelier_turn, project_runner

    path, boot = checkpoint
    assert boot().returncode == 0
    offline = policy.project_policy({policy.PROJECT_PACKAGES: False})
    provider = lifecycle.FakeDriver(boot_polls=0)
    manager = lifecycle.Manager(store.MemoryStore(), provider, b"s" * 32, pool=0,
                                runner_env={"RUNNER_BIRD_RELAY": "1", "RUNNER_PACKAGES": "pypi,npm"})
    spec = manager._make_spec("test", "test-token", offline)
    assert spec.env["RUNNER_PACKAGES"] == "" and not spec.packages
    for key, value in spec.env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("RUNNER_WORK", str(tmp_path))
    module = runpy.run_path(str(path))
    env = module["_execute"].__globals__
    env.update(NETWORK="isolated", REFUSE=False, SEPARATE=["separated"])

    def health(*_):
        response = {}
        handler = SimpleNamespace(path="/healthz", _send=lambda status, data: response.update(data))
        module["Handler"].do_GET(handler)
        return response

    monkeypatch.setattr(runner, "health", health)
    assert health()["bird_relay"] == relay_gate.VERSION and health()["packages"] == []
    assert lifecycle.serving(health()) and not atelier_turn.runner_issue(health())
    owner = "user:" + store.new_account()
    ctx = SimpleNamespace(check=lambda: None, seconds_left=lambda: 155)
    target = project_runner._target(manager, owner, "project", ctx, policy=offline)
    assert target and project_runner._target(manager, owner, "project", ctx, policy=offline).runner_url == target.runner_url
    assert len(provider.machines) == 1

    # No sockets or subprocesses. Check the real CONNECT guard before even resolving a hostname.
    gate = module["Gate"](tmp_path)
    env["_resolve"] = lambda *_: pytest.fail("unexpected DNS lookup")
    denied = []
    gate._refuse = lambda connection, host, why: denied.append(host)
    for host in ("pypi.org", "files.pythonhosted.org", "registry.npmjs.org", "example.org"):
        conn = Pipe()
        conn.recv = lambda _, h=host: f"CONNECT {h}:443 HTTP/1.1\r\n\r\n".encode()
        gate._tunnel(conn)
        assert denied[-1] == host

    # The proxy must be wired for actual commands and background jobs, never browser checks.
    class BeforeLaunch(Exception):
        pass

    def capture(*args, env, **kwargs):
        raise BeforeLaunch("HTTPS_PROXY" in env)

    monkeypatch.setattr(module["Gate"], "start", lambda self: True)
    monkeypatch.setattr(subprocess, "Popen", capture)
    usage = module["usage"](tmp_path.name)

    def proxy(kind):
        with pytest.raises(BeforeLaunch) as stop:
            if kind == "background":
                module["BgTask"](tmp_path, usage, "", 1).start()
            else:
                module["_execute"](tmp_path, usage, kind, "", 1)
        return stop.value.args[0]

    assert proxy("shell") and proxy("background")
    assert not proxy("check") and not proxy("look")
    usage["blocked"] = "quota"
    assert not proxy("shell") and not proxy("background")
    usage["blocked"] = ""
    env["SEPARATE"] = []
    assert health()["bird_relay"] == 0 and not lifecycle.serving(health())
    assert not proxy("shell") and not proxy("background")


def test_relay_policy_upgrades_existing_machines_and_filters_the_pool():
    db = store.MemoryStore()
    driver = lifecycle.FakeDriver(boot_polls=0)
    manager = lifecycle.Manager(db, driver, b"s" * 32, health=driver.health, pool=2, cap=3, poll_s=0.01)
    owner = "user:" + store.new_account()
    assert manager.refill()["ready"] == 2
    old = manager.ensure(owner, "project")
    assert old.ready and old.pooled
    manager.runner_env["RUNNER_BIRD_RELAY"] = "1"
    new = manager.ensure(owner, "project")
    assert new.ready and not new.pooled and new.url != old.url
    assert not any(call[0] == "destroy" for call in driver.calls)
    assert manager.ensure(owner, "project").url == new.url
    assert len(db.pool) == 1
    assert manager.refill()["ready"] == 2
    assert manager.ensure(owner, "another").pooled
