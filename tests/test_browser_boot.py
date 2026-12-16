"""An old pilot can be migrated once, before the first job, with no external resources."""

import subprocess
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.workshop import browser_boot as boot
from birds.workshop import lifecycle, railway


@pytest.mark.parametrize("strict,relay", [(True, True), (True, False), (False, True), (False, False)])
def test_command_size_and_artifact(strict, relay):
    commands = []
    spec = lifecycle.MachineSpec("test", {"RUNNER_TOKEN": "must-never-appear", "RUNNER_STRICT": str(int(strict)),
                                         "RUNNER_BIRD_RELAY": str(int(relay))})

    def capture(mid, cmd, timeout):
        commands.append(cmd)
        return {"exit_code": 0}

    railway.RailwayDriver.start(SimpleNamespace(exec=capture), "machine", spec)
    cmd, = commands
    assert len(cmd.encode()) < 15_000 and "must-never-appear" not in cmd
    assert ("BIRD_BROWSER" in cmd) == strict
    assert ("BIRD_GATE" in cmd) == relay
    assert cmd.count(railway.START) == 1
    assert sha256(boot.CHECKER.read_bytes()).hexdigest() == boot.NEW
    assert sha256(boot.CHECKER.with_name("page_probe.cjs").read_bytes()).hexdigest() == boot.PROBE
    assert "!deploy/runner/check_page.cjs" in (Path(__file__).parents[1] / ".vercelignore").read_text()


@pytest.mark.parametrize("case", ["old", "other", "missing", "new", "probe", "broken", "symlink"])
@pytest.mark.parametrize("name,ranges", [("OLD", "_COPY"), ("PREVIOUS", "_PREVIOUS_COPY"),
                                         ("GEOMETRY", "_GEOMETRY_COPY"), ("CONTRAST", "_CONTRAST_COPY")])
def test_only_known_pair_is_patched_atomically(tmp_path, monkeypatch, case, name, ranges):
    # Construct a preimage for the copy ranges, without depending on a Git checkout.
    goal = boot.CHECKER.read_bytes()
    lines = goal.splitlines(True)
    spans = getattr(boot, ranges)
    before = [b"\n"] * max(i + n for i, _, n in spans)
    for i, j, n in spans:
        before[i:i+n] = lines[j:j+n]
    raw = b"".join(before)
    monkeypatch.setattr(boot, name, sha256(raw).hexdigest())
    pilot = tmp_path / "check_page.cjs"
    if case == "symlink":
        pilot.symlink_to(tmp_path / "other")
    if case != "missing":
        pilot.write_bytes(goal if case == "new" else raw + (b"// future" if case == "other" else b""))
        pilot.chmod(0o644)
    probe = tmp_path / "page_probe.cjs"
    probe.write_bytes(b"other" if case == "probe" else boot.CHECKER.with_name(probe.name).read_bytes())
    if case == "broken":
        monkeypatch.setattr(boot, ranges, spans[1:] + ((1, len(lines), 1),))
    cmd = boot.prepare.__wrapped__("echo started").replace("/opt/bird-runner/check_page.cjs", str(pilot))

    def run():
        return subprocess.run(["/bin/sh", "-c", cmd], capture_output=True, text=True, timeout=4)

    prior = pilot.read_bytes() if pilot.exists() else None
    result = run()
    if case == "broken":
        assert result.returncode != 0 and not result.stdout
        assert "unexpected browser checker revision" in result.stderr
    else:
        assert result.returncode == 0 and result.stdout == "started\n"
    if case == "old":
        assert pilot.read_bytes() == goal and pilot.stat().st_mode & 0o777 == 0o644
        inode = pilot.stat().st_ino
        assert run().returncode == 0 and pilot.stat().st_ino == inode
    elif case == "missing":
        assert not pilot.exists()
    else:
        assert pilot.read_bytes() == prior
