"""The copied one-liners verify the actual interactive scripts. No Office state or external requests."""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.web.server import create_app
from birds.web.settings import Settings

MODULE = Path(__file__).resolve().parents[1] / "birds/web/static/office-command.js"
BASE = "https://www.askbird.io"
PATHS = {"mac": "/office/mac", "windows": "/office/windows.ps1"}
PWSH = shutil.which("pwsh") or shutil.which("powershell.exe")


@pytest.fixture(scope="module")
def commands():
    if not shutil.which("node"):
        pytest.skip("Node is required to exercise the clipboard module")
    source = MODULE.read_text() + """
    const get=installCommand;
    console.log(JSON.stringify({mac:get("mac"), windows:get("windows"), other:get("linux"), unsafe:get("mac;more")}));
    """
    output = subprocess.check_output(["node", "--input-type=module", "-e", source], cwd=MODULE.parent, timeout=10)
    return json.loads(output)


@pytest.fixture(scope="module")
def scripts():
    files = {}
    with TestClient(create_app(Settings(rate_limit=0, demo_delay=0))) as client:
        for key, label in (("mac", "Bird-Mac.command"), ("windows", "Bird-Windows.ps1")):
            r = client.get(PATHS[key], headers={"X-Forwarded-Host": "invalid.invalid"}, follow_redirects=False)
            assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream"
            assert r.headers["content-disposition"] == f'attachment; filename="{label}"'
            assert r.headers["x-content-type-options"] == "nosniff"
            assert r.headers["cache-control"] == "no-store"
            archive = client.get(f"/microsoft365/{key}.zip", follow_redirects=False)
            assert archive.status_code == 200 and archive.headers["content-type"] == "application/zip"
            with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
                assert z.read(label) == r.content
            files[key] = r.content
        for path in ("/office/README.md", "/office/launch-windows.cmd", "/office/install-mac.command"):
            assert client.get(path).status_code == 404
    return files


def test_fixed_sources_and_artifact_digests(commands, scripts):
    assert not commands["other"] and not commands["unsafe"]
    for key in PATHS:
        command = commands[key]
        assert BASE + PATHS[key] in command and command.count("https://") == 1
        assert hashlib.sha256(scripts[key]).hexdigest() in command
        assert len(command.splitlines()) == 1 and len(command) < 400
        for prohibited in ("iex ", "invoke-expression", "executionpolicy", "unblock-file", "sudo ", "xattr", "spctl",
                           "runas", "start-process", " -recurse", "rm -r", "| sh", "| bash", "eval ", ".zip", "-Mode "):
            assert prohibited.lower() not in command.lower()
    assert "curl -q" in commands["mac"] and "--location" not in commands["mac"] and "-L" not in commands["mac"]
    assert "-MaximumRedirection 0" in commands["windows"]
    assert "-PassThru" not in commands["windows"] and "-ErrorAction Stop" in commands["windows"]


def _environment(tmp_path, script, case):
    home = tmp_path / "Test de Zoé"
    home.mkdir()
    (home / "keep").write_text("unchanged")
    # Keep a valid script on a simulated redirect to exercise the status check independently.
    (home / "response").write_bytes(script + b"# changed" if case == "bad_script" else script)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
    env.update(HOME=str(home), TMP=str(home), TEMP=str(home), TMPDIR=str(home), CASE=case,
               POWERSHELL_TELEMETRY_OPTOUT="1", POWERSHELL_UPDATECHECK="Off")
    return home, env


def _checks(home, case, result):
    output = result.stdout + result.stderr
    assert (home / "keep").read_text() == "unchanged"
    assert not list(home.glob("Bird*")), output
    assert (home / "downloaded").is_file(), output
    if case == "ok":
        assert "Microsoft 365" in output and "Quitter" in output and result.returncode == 0, output
    else:
        assert result.returncode != 0 and "Quitter" not in output, output


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell required")
@pytest.mark.parametrize("shell", ["bash", "zsh"])
@pytest.mark.parametrize("case", ["ok", "redirect", "bad_script"])
def test_terminal_download_check_interactive_launch_and_cleanup(tmp_path, commands, scripts, case, shell):
    if not shutil.which(shell):
        pytest.skip(f"{shell} is unavailable")
    home, env = _environment(tmp_path, scripts["mac"], case)
    # Only platform detection and HTTP are simulated. Run the exact downloaded menu in bash.
    for name, body in {
        "defaults": "echo fr_FR",
        "uname": "echo Darwin",
        "curl": r"""
[ "$1" = -qfsS ] && [ "${!#}" = https://www.askbird.io/office/mac ] || exit 1
touch "$HOME/downloaded"
while [ "$#" -gt 0 ]; do
    if [ "$1" = -o ]; then cp "$HOME/response" "$2"; fi
    shift
done
if [ "$CASE" = redirect ]; then echo 302; else echo 200; fi
""",
    }.items():
        tool = home / name
        tool.write_text("#!/bin/bash\n" + body)
        tool.chmod(0o700)
    env["PATH"] = str(home) + os.pathsep + env["PATH"]
    # The installer restores the OS PATH. Replace macOS-only probes in its child shell.
    stubs = home / "mocks"
    stubs.write_text("uname() { echo Darwin; }\ndefaults() { echo fr_FR; }\n")
    env["BASH_ENV"] = str(stubs)
    result = subprocess.run([shell, "-c", commands["mac"]], cwd=home, env=env, input="0\n", text=True,
                            capture_output=True, timeout=15)
    _checks(home, case, result)


@pytest.mark.skipif(not PWSH, reason="PowerShell required")
@pytest.mark.parametrize("case", ["ok", "redirect", "bad_script"])
def test_powershell_download_check_interactive_launch_and_cleanup(tmp_path, commands, scripts, case):
    home, env = _environment(tmp_path, scripts["windows"], case)
    harness = home / "harness.ps1"
    harness.write_text(r"""
function Invoke-WebRequest {
    [CmdletBinding()]
    param([string]$Uri, [switch]$UseBasicParsing, $MaximumRedirection, $TimeoutSec, $OutFile)
    if ($Uri -ne 'https://www.askbird.io/office/windows.ps1' -or
        $MaximumRedirection -ne 0 -or !$UseBasicParsing -or $ErrorActionPreference -ne 'Stop') { throw 'Unexpected request' }
    [IO.File]::WriteAllText("$env:HOME/downloaded", 'yes')
    [IO.File]::Copy("$env:HOME/response", $OutFile)
    if ($env:CASE -eq 'redirect') { Write-Error 'Maximum redirection count exceeded' }
}
""" + commands["windows"], encoding="utf-8-sig")
    result = subprocess.run([PWSH, "-NoProfile", "-NoLogo", "-File", str(harness)], cwd=home, env=env, input="0\n",
                            text=True, capture_output=True, timeout=25)
    _checks(home, case, result)
