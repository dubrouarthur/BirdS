"""Exercise the Finder installer under bash with temporary Office containers, no network or Mac required."""

import hashlib
import io
import os
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from birds.web.ms365 import _archive, _manifest

INSTALLER = Path(__file__).resolve().parents[1] / "microsoft365" / "install-mac.command"
GUID = "0264b839-7b44-42ac-b713-61cc3600fe69"
NAME = f"{GUID}.bird-microsoft365.xml"
ORIGIN = "https://www.askbird.io/microsoft365/"

# Keep the script's fixed system PATH. These functions only replace platform detection,
# the open-app check and curl, all in the child shell. Other commands use real local files.
STUBS = r"""
uname() { echo Darwin; }
defaults() { echo "$TEST_LANG"; }
pgrep() {
    case "$*" in
        *Word*) if [ -f "$HOME/open" ]; then rm "$HOME/open"; return 0; fi ;;
    esac
    return 1
}
curl() {
    printf '%s\n' "$@" >> "$HOME/requests"
    while [ "$#" -gt 0 ]; do
        if [ "$1" = --output ]; then cat "$HOME/response" > "$2"; fi
        shift
    done
    printf '%s' "$STATUS"
}
"""


@pytest.fixture
def mac(tmp_path):
    home = tmp_path / "Léa Martin"
    home.mkdir()
    (home / "response").write_bytes(_manifest())
    return home


def folder(home, app="Word"):
    docs = home / f"Library/Containers/com.microsoft.{app}/Data/Documents"
    docs.mkdir(parents=True, exist_ok=True)
    return docs / "wef"


def run(home, keys, *, lang="fr_FR", status=200, code=0):
    env = {"HOME": str(home), "TMPDIR": str(home), "TEST_LANG": lang, "STATUS": str(status), "BASH_COMPAT": "3.2"}
    script = INSTALLER.read_text()
    if os.getuid() == 0:  # Linux CI can run as root. The test only has synthetic user folders.
        script = script.replace('[ "$UID" = 0 ]', '[ 501 = 0 ]')
    result = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", STUBS + script],
                            cwd=home, env=env, input=keys, text=True, capture_output=True, timeout=8)
    assert result.returncode == code, (result.stdout, result.stderr)
    assert not list(home.rglob("BirdOffice.*")) and not list(home.rglob(".bird.*"))
    return result.stdout


def test_finder_archive_contains_the_executable_bash_script():
    with zipfile.ZipFile(io.BytesIO(_archive("mac.zip"))) as z:
        target = z.getinfo("Bird-Mac.command")
        script = z.read(target)
        assert target.external_attr >> 16 & 0o111 and script.startswith(b"#!/bin/bash\n")
        assert script == INSTALLER.read_text().encode() and b"\r" not in script
        subprocess.run(["/bin/bash", "-n"], input=script, check=True, timeout=5)


def test_review_public_manifest_pin_before_shipping():
    raw = _manifest()
    assert hashlib.sha256(raw).hexdigest() in INSTALLER.read_text()
    root = ElementTree.fromstring(raw)
    assert root.findtext("{*}Id") == GUID
    assert root.findtext("{*}ProviderName") == "Bird"
    assert root.findtext("{*}Permissions") == "ReadWriteDocument"
    assert {node.get("Name") for node in root.find("{*}Hosts")} == {"Document", "Workbook", "Presentation"}
    assert root.find(".//{*}SourceLocation").get("DefaultValue") == ORIGIN
    urls = [v for node in root.iter() for v in node.attrib.values() if "://" in v]
    assert all(url.startswith(ORIGIN) or url == "https://www.askbird.io/a-propos/#contact" for url in urls)
    assert not any(token in INSTALLER.read_text() for token in ("sudo ", "xattr ", "spctl ", "killall ", "rm -r"))


@pytest.mark.parametrize("ppt", ["Powerpoint", "PowerPoint"])
def test_install_check_and_remove_only_the_verified_file(mac, ppt):
    paths = [folder(mac, app) for app in ("Word", "Excel", ppt)]
    paths[0].mkdir()
    unrelated = paths[0] / "personal.xml"
    unrelated.write_text("unchanged")
    (mac / "open").touch()
    output = run(mac, "1\no\n\n")
    assert "⌘Q" in output and output.count("Bird installé.") == 3
    assert all((path / NAME).read_bytes() == _manifest() for path in paths)
    files = [(path / NAME).stat().st_ino for path in paths]
    assert run(mac, "1\nO\n").count("déjà installé") == 3
    assert [(path / NAME).stat().st_ino for path in paths] == files
    assert run(mac, "2\n", lang="en_US").count("already installed") == 3
    assert run(mac, "E\n3\nY\n").count("Bird removed.") == 3
    assert run(mac, "3\nO\n").count("Bird absent.") == 3
    assert unrelated.read_text() == "unchanged" and not any((path / NAME).exists() for path in paths)
    assert "Ouvrir Bird" not in run(mac, "2\n")
    requests = (mac / "requests").read_text().splitlines()
    assert [r for r in requests if "://" in r] == [ORIGIN + "manifest.xml"]
    assert requests[0] == "-q" and "=https" in requests and "--location" not in requests and "-L" not in requests


def test_no_consent_or_diagnostic_never_writes_or_downloads(mac):
    path = folder(mac)
    for keys in ("", "0\n", "1\n", "1\nn\n", "1\no\n0\n", "2\n", "3\nn\n"):
        (mac / "open").touch()
        run(mac, keys)
    assert not path.exists() and not (mac / "requests").exists()


def test_never_create_office_profiles(mac):
    assert "Aucune application" in run(mac, "1\nO\n", code=1)
    assert not (mac / "Library").exists() and not (mac / "requests").exists()


@pytest.mark.parametrize("status,original,replacement", [
    (302, b"", b""), (500, b"", b""), (200, GUID.encode(), b"other"),
    (200, ORIGIN.encode(), b"https://untrusted.invalid/"),
    (200, b"</OfficeApp>", b'<Extra DefaultValue="https://untrusted.invalid"/></OfficeApp>'),
    (200, b"ReadWriteDocument", b"ReadAll"), (200, b"</OfficeApp>", b"x" * 32769),
])
def test_reject_modified_manifest_or_redirect_before_writing(mac, status, original, replacement):
    target = folder(mac)
    if original:
        assert original in _manifest()
        (mac / "response").write_bytes(_manifest().replace(original, replacement))
    assert "impossible" in run(mac, "1\no\n", status=status, code=1)
    assert not target.exists()


def test_foreign_file_and_links_never_replaced_or_removed(mac):
    word, excel, ppt = [folder(mac, app) for app in ("Word", "Excel", "Powerpoint")]
    word.mkdir()
    (word / NAME).write_text("another add-in")
    excel.mkdir()
    (excel / NAME).symlink_to(mac / "response")
    ppt.symlink_to(mac, target_is_directory=True)
    for action in ("1", "3"):
        run(mac, action + "\nO\n", code=1)
        assert not (mac / "requests").exists() and not (mac / NAME).exists()
        assert (word / NAME).read_text() == "another add-in" and (excel / NAME).is_symlink() and ppt.is_symlink()
        assert (mac / "response").read_bytes() == _manifest()
