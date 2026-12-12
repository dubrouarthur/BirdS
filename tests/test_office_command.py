"""The copied one-liners run only the verified interactive installer. No Office state or external requests."""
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

from birds.web.ms365 import _archive

MODULE = Path(__file__).resolve().parents[1] / "birds/web/static/office-command.js"
BASE = "https://www.askbird.io/microsoft365/"
PWSH = shutil.which("pwsh") or shutil.which("powershell.exe")


@pytest.fixture(scope="module")
def commands():
    if not shutil.which("node"):
        pytest.skip("Node is required to exercise the clipboard module")
    source = MODULE.read_text() + """
    const get=installCommand;
    console.log(JSON.stringify({mac:get("mac"), windows:get("windows"), other:get("linux"), unsafe:get("mac;more")}));
    """
    output = subprocess.check_output(["node", "--input-type=module", "-e", source],
                                     cwd=MODULE.parent, timeout=10)
    return json.loads(output)


def test_fixed_sources_and_artifact_digests(commands):
    assert not commands["other"] and not commands["unsafe"]
    for platform, label in (("mac", "Bird-Mac.command"), ("windows", "Bird-Windows.ps1")):
        command = commands[platform]
        archive = _archive(platform + ".zip")
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            script = z.read(label)
        assert f"{BASE}{platform}.zip" in command and command.count("https://") == 1
        assert hashlib.sha256(archive).hexdigest() in command and hashlib.sha256(script).hexdigest() in command
        assert len(command.splitlines()) == 1
        for prohibited in ("iex ", "invoke-expression", "executionpolicy", "unblock-file", "sudo ", "xattr", "spctl",
                           "runas", "start-process", " -recurse", "rm -r", "| sh", "| bash", "eval "):
            assert prohibited not in command.lower()
    assert "curl -q --proto =https" in commands["mac"] and "--max-redirs 0" in commands["mac"]
    assert "-MaximumRedirection 0" in commands["windows"]
    assert "-PassThru" not in commands["windows"] and "$ErrorActionPreference='Stop'" in commands["windows"]


def _environment(tmp_path, key, case):
    home = tmp_path / "Test de Zoé"
    home.mkdir()
    (home / "keep").write_text("unchanged")
    data = _archive(key + ".zip")
    (home / "response.zip").write_bytes(data + b"!" if case == "bad_archive" else data)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
    env.update(HOME=str(home), TMP=str(home), TEMP=str(home), TMPDIR=str(home), CASE=case,
               POWERSHELL_TELEMETRY_OPTOUT="1", POWERSHELL_UPDATECHECK="Off")
    return home, env


def _checks(home, case, result):
    output = result.stdout + result.stderr
    assert (home / "keep").read_text() == "unchanged"
    assert not list(home.glob("Bird*")), output
    assert (home / "downloaded").is_file(), output
    assert (home / "extracted").is_file() == (case in {"ok", "bad_script"}), output
    if case == "ok":
        assert "Microsoft 365" in output and "Quitter" in output and "Bird non lancé" not in output, output
        assert result.returncode == 0, output
    else:
        assert "Bird non lancé" in output and "Quitter" not in output, output


@pytest.mark.skipif(os.name == "nt" or not shutil.which("unzip"), reason="POSIX shell and unzip required")
@pytest.mark.parametrize("case", ["ok", "redirect", "bad_archive", "bad_script"])
def test_terminal_download_check_interactive_launch_and_cleanup(tmp_path, commands, case):
    home, env = _environment(tmp_path, "mac", case)
    # macOS-specific utilities and HTTP are simulated. Extract and run the actual distributed script.
    stubs = home / "mocks"
    stubs.write_text(r"""
uname() { echo Darwin; }
defaults() { echo fr_FR; }
curl() {
    [ "$1" = -q ] && [ "${!#}" = https://www.askbird.io/microsoft365/mac.zip ] || return 1
    touch "$HOME/downloaded"
    while [ "$#" -gt 0 ]; do
        if [ "$1" = -o ]; then cp "$HOME/response.zip" "$2"; fi
        shift
    done
    if [ "$CASE" = redirect ]; then echo 302; else echo 200; fi
}
ditto() {
    [ "$1 $2 $3" = "-x -k --qtn" ] || return 1
    touch "$HOME/extracted"
    unzip -q "$4" -d "$5" || return 1
    if [ "$CASE" = bad_script ]; then echo '# changed' >> "$5/Bird-Mac.command"; fi
}
""")
    env["BASH_ENV"] = str(stubs)
    shell = shutil.which("zsh") or "/bin/bash"
    result = subprocess.run([shell, "-c", commands["mac"]], cwd=home, env=env, input="0\n", text=True,
                            capture_output=True, timeout=15)
    _checks(home, case, result)


@pytest.mark.skipif(not PWSH, reason="PowerShell required")
@pytest.mark.parametrize("case", ["ok", "redirect", "bad_archive", "bad_script"])
def test_powershell_download_check_interactive_launch_and_cleanup(tmp_path, commands, case):
    home, env = _environment(tmp_path, "windows", case)
    harness = home / "harness.ps1"
    harness.write_text(r"""
function Invoke-WebRequest {
    param([switch]$UseBasicParsing, $Uri, $MaximumRedirection, $TimeoutSec, $OutFile)
    if ($Uri -ne 'https://www.askbird.io/microsoft365/windows.zip' -or
        $MaximumRedirection -ne 0 -or !$UseBasicParsing -or $ErrorActionPreference -ne 'Stop') { throw 'Unexpected request' }
    [IO.File]::WriteAllText("$env:HOME/downloaded", 'yes')
    if ($env:CASE -eq 'redirect') { Write-Error 'Maximum redirection count exceeded' }
    [IO.File]::Copy("$env:HOME/response.zip", $OutFile)
}
function Expand-Archive {
    param($LiteralPath, $DestinationPath)
    [IO.File]::WriteAllText("$env:HOME/extracted", 'yes')
    Microsoft.PowerShell.Archive\Expand-Archive -LiteralPath $LiteralPath -DestinationPath $DestinationPath
    if ($env:CASE -eq 'bad_script') { [IO.File]::AppendAllText("$DestinationPath/Bird-Windows.ps1", '# changed') }
}
""" + commands["windows"], encoding="utf-8-sig")
    result = subprocess.run([PWSH, "-NoProfile", "-NoLogo", "-File", str(harness)], cwd=home, env=env, input="0\n",
                            text=True, capture_output=True, timeout=25)
    _checks(home, case, result)
