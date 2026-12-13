"""Exercise the actual v10 gate from an Atelier checkpoint, without contacting any provider."""

import runpy
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.workshop import lifecycle, railway, store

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


@pytest.mark.parametrize("enabled,packages", [(True, True), (False, True), (True, False)])
def test_only_the_enabled_bird_host_gets_the_model_allowance(checkpoint, monkeypatch, tmp_path, enabled, packages):
    runner, boot = checkpoint
    assert boot().returncode == 0
    monkeypatch.setenv("RUNNER_PACKAGES", "pypi,npm" if packages else "")
    monkeypatch.setenv("RUNNER_BIRD_RELAY", "1" if enabled else "0")
    monkeypatch.setenv("RUNNER_WORK", str(tmp_path))
    module = runpy.run_path(str(runner))
    assert (HOST in module["PKG_HOSTS"]) == (enabled and packages)
    if not (enabled and packages):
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
