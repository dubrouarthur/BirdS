"""Verify the Microsoft 365 Windows pilot without touching a real user hive, network or Office app."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest

from birds.web.ms365 import _manifest

SOURCE = Path(__file__).resolve().parents[1] / "microsoft365" / "install-windows.ps1"
SCRIPT = SOURCE.read_text(encoding="utf-8-sig")
PWSH = shutil.which("pwsh") or shutil.which("powershell.exe")


def test_only_the_published_office_xml_and_user_registration_are_allowed():
    assert SOURCE.read_bytes().startswith(b"\xef\xbb\xbf#requires -Version 5.1")
    manifest = _manifest()
    xml = ElementTree.fromstring(manifest)
    assert f"$BirdSha = '{hashlib.sha256(manifest).hexdigest()}'" in SCRIPT
    assert f"$BirdId = '{xml.findtext('{*}Id')}'" in SCRIPT
    assert "$BirdUrl = 'https://www.askbird.io/microsoft365/manifest.xml'" in SCRIPT
    assert "$request.AllowAutoRedirect = $false" in SCRIPT
    assert r"$BirdKey = 'SOFTWARE\Microsoft\Office\16.0\Wef\Developer'" in SCRIPT
    assert "[Microsoft.Win32.Registry]::CurrentUser" in SCRIPT
    assert "$key.SetValue($BirdId, $Path, [Microsoft.Win32.RegistryValueKind]::String)" in SCRIPT
    assert "$key.DeleteValue($BirdId)" in SCRIPT
    for token in ("ExecutionPolicy", "Unblock-File", "Invoke-Expression", "Start-Process", "RunAs", "LocalMachine",
                  "DeleteSubKey", "TrustedCatalogs", "SmbShare", "Firewall", "ServerCertificateValidationCallback"):
        assert token.lower() not in SCRIPT.lower()


@pytest.fixture
def offline(tmp_path):
    if not PWSH:
        pytest.skip("PowerShell unavailable")
    shutil.copyfile(SOURCE, tmp_path / "Bird-Windows.ps1")
    (tmp_path / "public.xml").write_bytes(_manifest())
    local = tmp_path / "Profil de Zoé"
    local.mkdir()
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
    env.update(HOME=str(tmp_path), POWERSHELL_TELEMETRY_OPTOUT="1", POWERSHELL_UPDATECHECK="Off")

    def run(body):
        test = tmp_path / "test.ps1"
        test.write_text(r"""
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/Bird-Windows.ps1"
$script:registration = $null
$script:downloads = $script:writes = $script:removals = 0
$script:xml = [IO.File]::ReadAllBytes("$PSScriptRoot/public.xml")
function Get-BirdHome { return "$PSScriptRoot/Profil de Zoé" }
function Assert-BirdUser {}
function Receive-BirdManifest { $script:downloads++; return ,$script:xml }
function Get-BirdRegistration { return $script:registration }
function Set-BirdRegistration($Path) { $script:writes++; $script:registration = $Path }
function Remove-BirdRegistration($Path) {
    if ($script:registration -ne $Path) { throw 'Wrong value' }
    $script:removals++
    $script:registration = $null
}
function Check($ok) { if (!$ok) { throw "Check failed at line $($MyInvocation.ScriptLineNumber)" } }
function Refuses($action) {
    try { Invoke-BirdSetup $action } catch { return }
    throw "Unexpected success for $action"
}
""" + body + '\nWrite-Output "checks complete"\n', encoding="utf-8-sig")
        result = subprocess.run([PWSH, "-NoProfile", "-NoLogo", "-NonInteractive", "-File", str(test)],
                                cwd=tmp_path, env=env, capture_output=True, timeout=20)
        assert result.returncode == 0 and b"checks complete" in result.stdout, result.stderr.decode(errors="replace")

    return run, local


def test_powershell_install_diagnose_repair_and_targeted_uninstall(offline):
    run, local = offline
    run(r"""
$file = Get-BirdPath
Invoke-BirdSetup Diagnose
Check (!(Test-Path -LiteralPath (Split-Path $file)) -and !$downloads -and !$writes)
Invoke-BirdSetup Install
Check (($registration -eq $file) -and (Test-Path -LiteralPath $file))
Check ((Get-FileHash -LiteralPath $file).Hash -eq $BirdSha)
[IO.File]::WriteAllText("$file.keep", "unrelated")
Invoke-BirdSetup Install
Invoke-BirdSetup Diagnose
Check ($downloads -eq 1 -and $writes -eq 1)
$script:registration = $null
Invoke-BirdSetup Install
Check ($downloads -eq 1 -and $writes -eq 2)
[IO.File]::Delete($file)
Invoke-BirdSetup Install
Check ($downloads -eq 2 -and $writes -eq 2)
Invoke-BirdSetup Uninstall
Invoke-BirdSetup Uninstall
Check (!(Test-Path -LiteralPath $file) -and !$registration -and $removals -eq 1)
""")
    folder = local / "Bird" / "Microsoft365"
    assert [p.name for p in folder.iterdir()] == ["bird-microsoft365.xml.keep"]


def test_powershell_rejects_changed_download_foreign_registration_and_modified_local_file(offline):
    run, _ = offline
    run(r"""
$file = Get-BirdPath
$script:registration = "$PSScriptRoot/Another.xml"
Refuses Install
Refuses Uninstall
Check (!$downloads -and !$writes -and !$removals)
$script:registration = $null
$original = $script:xml
foreach ($change in @($BirdId, 'ShowTaskpane', 'https://www.askbird.io/', 'ReadWriteDocument')) {
    $script:xml = [Text.Encoding]::UTF8.GetBytes([Text.Encoding]::UTF8.GetString($original).Replace($change, 'other'))
    Refuses Install
}
Check (!(Test-Path -LiteralPath $file) -and !$writes)
$script:xml = $original
Invoke-BirdSetup Install
[IO.File]::WriteAllText($file, "unrelated")
Refuses Install
Refuses Diagnose
Refuses Uninstall
Check ([IO.File]::ReadAllText($file) -eq 'unrelated' -and !$removals)
""")


def test_powershell_refuses_redirected_directory(offline, tmp_path):
    run, local = offline
    outside = tmp_path / "Elsewhere"
    outside.mkdir()
    try:
        (local / "Bird").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Directory links unavailable")
    run("Refuses Install\nRefuses Uninstall\nCheck (!$downloads -and !$writes -and !$removals)")
    assert not list(outside.iterdir())
