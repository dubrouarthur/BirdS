"""Bird local « Mon ordinateur »: the allowed folders (birds/web/local_folders.py, the native windows of
birds/web/local_dialogs.py, /api/local/folders in birds/web/local.py, --folder of scripts/bird_local.py).
Read only, this machine only; a folder joins only through the person in a window of their system; the hosted
deployment has none."""

from __future__ import annotations

import base64
import json
import os
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.web import local
from birds.web import local_dialogs as D
from birds.web import local_folders as F
from birds.web.server import create_app
from birds.web.settings import Settings

PORT = 8765
HOSTED = "https://www.askbird.io"
CODE = "K7QMW4XD23456789ABCDEFGHJKM"  # the pairing secret (local.new_secret's shape)
LOCAL_URL = f"http://127.0.0.1:{PORT}"
# the hosted chat paired by the installer's link: its origin and the secret (the origin alone is nothing)
FROM_CHAT = {"Origin": HOSTED, "Sec-Fetch-Site": "cross-site", "X-Bird-Pair": CODE}
# the page served by Bird local: its own origin, and the secret too (an origin alone is nothing)
OWN = {"Origin": LOCAL_URL, "Sec-Fetch-Site": "same-origin", "X-Bird-Pair": CODE}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home of its own (the refusals look at ~), with Documents, a project and the usual secrets; Bird local runs
    as the person who owns it (the tests run as whoever runs them, root in a container)."""
    h = tmp_path / "home" / "ana"
    for d in ("Documents", "Desktop", "Projets/rapport", ".ssh", ".config/gh", ".gnupg", ".bird", "Library/Keychains"):
        (h / d).mkdir(parents=True)
    (h / "notes.txt").write_text("x")
    (h / "Documents" / "budget.xlsx").write_text("x")
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("BIRD_HOME", str(h / ".bird"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(h / ".config"))
    monkeypatch.setattr(F, "identity", lambda: F.Identity(os.geteuid(), os.path.realpath(h)))
    return h


class FakeDialogs:
    """The windows of the person's system, answered by the test: what they choose, whether they say yes."""

    def __init__(self, chosen=None, yes=False, caps=None, error=None):
        self.chosen, self.yes, self.error = chosen, yes, error
        self.caps = caps or {"picker": True, "confirm": "dialog"}
        self.asked: list[str] = []
        self.picked = 0

    def capabilities(self):
        return dict(self.caps)

    def choose(self, lang="fr"):
        self.picked += 1
        if self.error:
            raise self.error
        return self.chosen

    def confirm(self, label, lang="fr"):
        self.asked.append(label)
        if self.error:
            raise self.error
        return self.yes


@pytest.fixture
def dialogs():
    return FakeDialogs()


@pytest.fixture
def app(home, dialogs):
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT))
    cfg = local.LocalConfig(CODE, port=PORT, origins=(HOSTED,), folders_file=F.folders_file(), fail_per_minute=1000)
    cfg.extra["dialogs"] = dialogs
    local.install(a, cfg)
    return a


@pytest.fixture
def client(app):
    return TestClient(app, base_url=LOCAL_URL)


def refused(raw, system="linux"):
    with pytest.raises(F.FolderRefused) as e:
        F.validate(raw, system)
    return e.value.code


# ---------------------------------------------------------------- validation


def test_an_ordinary_folder_is_accepted_as_its_real_path(home):
    assert F.validate(str(home / "Documents"), "linux") == os.path.realpath(home / "Documents")
    assert F.validate('  "~/Projets/rapport/"  ', "linux") == os.path.realpath(home / "Projets/rapport")
    link = home / "raccourci"
    link.symlink_to(home / "Projets")
    assert F.validate(str(link), "linux") == os.path.realpath(home / "Projets")  # the link's target, never the link


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("Documents", "relative"),
        ("./x", "relative"),
        ("/", "root"),
        ("/etc", "system"),
        ("/etc/ssl", "system"),
        ("/usr/share", "system"),
        ("/proc/self", "system"),
        ("/sys", "system"),
        ("/bin", "system"),
        ("/var/log", "system"),
        ("/root", "system"),
        ("/home", "too_broad"),
        ("/tmp", "too_broad"),
        ("C:\\Users\\ana\\Documents", "windows_path"),
        ("\\\\serveur\\partage", "network"),
        ("//serveur/partage", "network"),
        ("\\\\?\\C:\\Users", "network"),
        ("\\\\.\\PhysicalDrive0", "network"),
        ("a" * 2000, "too_long"),
    ],
)
def test_refusals_say_why(home, raw, code):
    assert refused(raw) == code


def test_the_home_and_its_secrets_are_never_allowed(home):
    assert refused(str(home)) == "too_broad"  # it holds ~/.ssh and every program's settings
    assert refused(str(home.parent)) == "too_broad"  # a folder that holds the home
    for d in (".ssh", ".gnupg", ".config/gh", ".bird"):
        assert refused(str(home / d)) == "secret", d
    assert refused(str(home / "Library/Keychains"), "mac") == "secret"
    assert refused(str(home / "Documents" / ".." / ".ssh")) == "secret"
    assert refused(str(home / "nope")) == "missing"
    assert refused(str(home / "notes.txt")) == "not_dir"


def test_a_link_to_a_secret_is_refused_by_its_target(home):
    (home / "cles").symlink_to(home / ".ssh")
    assert refused(str(home / "cles")) == "secret"
    (home / "systeme").symlink_to("/etc")
    assert refused(str(home / "systeme")) == "system"


@pytest.mark.parametrize(
    ("path", "system", "code"),
    [
        ("/mnt/c", "wsl", "root"),
        ("/mnt/c/Windows", "wsl", "system"),
        ("/mnt/c/Windows/System32", "wsl", "system"),
        ("/mnt/c/Program Files", "wsl", "system"),
        ("/mnt/d/Program Files (x86)/x", "wsl", "system"),
        ("/mnt/c/ProgramData", "wsl", "system"),
        ("/mnt/c/Users", "wsl", "too_broad"),
        ("/mnt/c/Users/Public/Documents", "wsl", "too_broad"),
        ("/mnt/c/Users/ana", "wsl", "too_broad"),
        ("/mnt/c/Users/ana/AppData/Roaming", "wsl", "secret"),
        ("/mnt/c/Users/ana/.ssh", "wsl", "secret"),
        ("/mnt/c/Users/ana/Documents", "wsl", None),
        ("/mnt/c/Users/bob/Documents", "wsl", "other_home"),
        ("/mnt/wsl", "wsl", "system"),
        ("C:/Windows", "windows", "system"),
        ("C:/Program Files/App", "windows", "system"),
        ("C:/", "windows", "root"),
        ("C:/Users/ana/Documents", "windows", None),
        ("C:/Users/bob/Documents", "windows", "other_home"),
        ("//serveur/partage/x", "windows", "network"),
        ("\\\\?\\UNC\\serveur\\x", "windows", "network"),
        ("/System/Library", "mac", "system"),
        ("/Users", "mac", "too_broad"),
        ("/Users/bob/Documents", "mac", "other_home"),
        ("/home/bob/Documents", "linux", "other_home"),
        ("/home/ana/Documents", "linux", None),
        ("/home/anabelle/Documents", "linux", "other_home"),
        ("/Volumes", "mac", "too_broad"),
        ("/Volumes/Disque/Photos", "mac", "mount"),
        ("/media/ana/CLE", "linux", "mount"),
        ("/run/media/ana/CLE", "linux", "system"),
    ],
)
def test_system_folders_of_each_system(path, system, code):
    why = F.refusal(path, system, home="/home/ana", win_user="ana")
    assert (why.code if why else None) == code


def test_wsl_reads_windows_paths_as_mnt():
    assert F.from_input("C:\\Users\\ana\\Documents", "wsl") == "/mnt/c/Users/ana/Documents"
    assert F.from_input('"D:\\Mes photos\\"', "wsl") == "/mnt/d/Mes photos/"
    assert F.from_input("c:/Users/ana", "wsl") == "/mnt/c/Users/ana"
    assert F.to_windows("/mnt/c/Users/ana/Documents") == "C:\\Users\\ana\\Documents"
    assert F.display("/mnt/c/Users/ana/Documents", "wsl") == "C:\\Users\\ana\\Documents"
    assert F.example_path("linux") == "~/Documents"
    assert F.example_path("wsl") == "C:\\Users\\…\\Documents"  # never a real path of the machine


def test_wsl_windows_home_and_documents(tmp_path, monkeypatch):
    win = tmp_path / "Users" / "Ana"
    (win / "Documents").mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\Ana")
    monkeypatch.setattr(
        F.os.path, "isdir", lambda p, _real=os.path.isdir: _real(str(p).replace("/mnt/c", str(tmp_path)))
    )
    assert F.windows_home("wsl") == "/mnt/c/Users/Ana"
    assert F.windows_home("linux") is None


# ---------------------------------------------------------------- what only the machine can tell (lot 7)


def test_root_without_a_person_grants_nothing(home, monkeypatch):
    monkeypatch.setattr(F, "identity", lambda: F.Identity(0, os.path.realpath(home), root=True))
    assert refused(str(home / "Documents")) == "root_user"


def test_identity_of_root_and_sudo(monkeypatch):
    monkeypatch.setattr(F.os, "geteuid", lambda: 0)
    monkeypatch.delenv("SUDO_USER", raising=False)
    assert F.identity().root
    try:
        import pwd

        pw = pwd.getpwnam("ubuntu")
    except (ImportError, KeyError):
        pytest.skip("no ubuntu account here")
    monkeypatch.setenv("SUDO_USER", "ubuntu")  # sudo from a person's account: Bird reads for that person
    me = F.identity()
    assert not me.root and me.uid == pw.pw_uid and me.home == os.path.realpath(pw.pw_dir)


def test_not_owned_and_world_writable_parents(home, monkeypatch):
    monkeypatch.setattr(F, "identity", lambda: F.Identity(4242, os.path.realpath(home)))
    assert refused(str(home / "Documents")) == "not_owner"
    monkeypatch.setattr(F, "identity", lambda: F.Identity(os.geteuid(), os.path.realpath(home)))
    shared = home / "Partage"
    (shared / "dossier").mkdir(parents=True)
    shared.chmod(0o777)  # anyone may swap « dossier » for a link to a secret
    assert refused(str(shared / "dossier")) == "unsafe_parent"
    shared.chmod(0o1777)  # the sticky bit: only the owner may rename what is inside
    assert F.validate(str(shared / "dossier"), "linux")


def test_other_peoples_homes_mounts_and_birds_own_folders(home, monkeypatch):
    other = home.parent / "bob"
    (other / "Documents").mkdir(parents=True)
    monkeypatch.setattr(F, "_other_homes", lambda me: [str(other)])
    assert refused(str(other / "Documents")) == "other_home"
    # a mounted disk below the home (a USB key, a share), or a file system of another machine
    monkeypatch.setattr(F.os.path, "ismount", lambda p: p == str(home / "Projets"))
    assert refused(str(home / "Projets/rapport")) == "mount"
    monkeypatch.setattr(F.os.path, "ismount", lambda p: False)
    monkeypatch.setattr(F, "_fs_of", lambda p: "cifs")
    assert refused(str(home / "Documents")) == "network"
    monkeypatch.setattr(F, "_fs_of", lambda p: "drvfs")
    assert refused(str(home / "Documents")) == "mount"
    monkeypatch.setattr(F, "_fs_of", lambda p: "ext4")
    # Bird's own folders: its settings, where it is installed, and a folder that holds its settings
    (home / "Bird" / "etat").mkdir(parents=True)
    monkeypatch.setenv("BIRD_HOME", str(home / "Bird" / "etat"))
    assert refused(str(home / "Bird")) == "app"
    install = Path(local.__file__).resolve().parents[2]
    assert F.machine_refusal(str(install / "birds"), "linux").code == "app"


def test_a_mount_that_holds_the_home_is_fine(home, monkeypatch):
    monkeypatch.setattr(F.os.path, "ismount", lambda p: p == str(home.parent))  # /home on its own partition
    assert F.validate(str(home / "Documents"), "linux")


def test_wsl_only_the_persons_windows_folders(home, monkeypatch, tmp_path):
    """Under WSL the Windows disk is a drvfs mount: the person's own C:\\Users\\<them>\\… is read, the rest is not."""
    win = tmp_path / "c" / "Users" / "ana"
    (win / "Documents").mkdir(parents=True)
    (tmp_path / "c" / "Photos").mkdir()
    monkeypatch.setattr(F, "_win_profile", lambda system: str(win) if system == "wsl" else None)
    monkeypatch.setattr(F, "_fs_of", lambda p: "drvfs" if p.startswith(str(tmp_path / "c")) else "ext4")
    assert F.validate(str(win / "Documents"), "wsl") == str(win / "Documents")
    assert refused(str(tmp_path / "c" / "Photos"), "wsl") == "mount"


# ---------------------------------------------------------------- the store


def test_store_persists_with_mode_600_and_drops_what_it_should_not_keep(home):
    path = F.folders_file()
    s = F.FolderStore(path, system="linux")
    item = s.add(str(home / "Documents"), via="picker")
    assert item.path == os.path.realpath(home / "Documents")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    data = json.loads(path.read_text())
    assert data["read_only"] is True and [f["path"] for f in data["folders"]] == [item.path]
    assert data["folders"][0]["via"] == "picker"
    with pytest.raises(F.FolderRefused) as e:
        s.add(str(home / "Documents"), via="picker")
    assert e.value.code == "already"
    # a hand-edited file never smuggles a refused folder in
    data["folders"] += [{"path": str(home / ".ssh")}, {"path": "/etc"}, {"path": "relative"}, "x"]
    path.write_text(json.dumps(data))
    again = F.FolderStore(path, system="linux")
    assert again.paths() == [item.path]
    assert again.remove(item.id) and not again.remove(item.id)
    assert F.FolderStore(path, system="linux").paths() == []
    # one line per change, 0600, what and how (never a file's content)
    log = path.with_name("folders-audit.log")
    assert stat.S_IMODE(log.stat().st_mode) == 0o600
    lines = [json.loads(x) for x in log.read_text().splitlines()]
    assert [(x["action"], x["via"]) for x in lines] == [("add", "picker"), ("remove", "page")]
    assert lines[0]["folder"] == "~/Documents"


def test_add_needs_the_person(home):
    s = F.FolderStore(None, system="linux")
    for via in ("", "api", "page", "hosted"):
        with pytest.raises(ValueError):
            s.add(str(home / "Documents"), via=via)
    with pytest.raises(TypeError):
        s.add(str(home / "Documents"))  # no default: every caller says how the person said yes
    assert s.paths() == []


def test_a_folder_inside_an_allowed_one_is_already_covered_a_parent_replaces_children(home):
    s = F.FolderStore(None, system="linux")
    s.add(str(home / "Projets/rapport"), via="picker")
    s.add(str(home / "Projets"), via="picker")  # the parent replaces the child: one line, the same access
    assert s.paths() == [os.path.realpath(home / "Projets")]
    with pytest.raises(F.FolderRefused) as e:
        s.add(str(home / "Projets/rapport"), via="picker")
    assert e.value.code == "inside" and "Projets" in e.value.message("fr")


def test_too_many_folders(home, monkeypatch):
    monkeypatch.setattr(F, "MAX_FOLDERS", 2)
    s = F.FolderStore(None, system="linux")
    for n in ("a", "b", "c"):
        (home / "Documents" / n).mkdir()
    s.add(str(home / "Documents/a"), via="picker")
    s.add(str(home / "Documents/b"), via="picker")
    with pytest.raises(F.FolderRefused) as e:
        s.add(str(home / "Documents/c"), via="picker")
    assert e.value.code == "too_many" and "2" in e.value.message("fr")


def test_allows_is_inside_and_never_a_secret(home):
    s = F.FolderStore(None, system="linux")
    s.add(str(home / "Projets"), via="cli")
    (home / "Projets" / ".ssh").mkdir()
    assert s.allows(str(home / "Projets/rapport"))
    assert not s.allows(str(home / "Projets/.ssh"))
    assert not s.allows(str(home / "Documents"))
    (home / "Projets" / "fuite").symlink_to(home / ".gnupg")
    assert not s.allows(str(home / "Projets/fuite"))
    # inside an allowed folder, keys, password stores and anything hidden stay closed; ordinary names stay open
    for n in (".env", "id_ed25519.pub", "coffre.kdbx", "site/.git/config", "Serveur.PEM", "Login Data"):
        assert not s.allows(str(home / "Projets" / n)), n
    for n in ("cookies/recette.txt", "clé de sol.txt", "rapport/2026.pdf", "keynote.odp"):
        assert s.allows(str(home / "Projets" / n)), n


def test_shortcuts_are_offered_never_granted(home):
    s = F.FolderStore(None, system="linux")
    got = s.public("fr")["shortcuts"]
    assert [(x["key"], x["name"], x["label"]) for x in got] == [
        ("documents", "Documents", "~/Documents"),
        ("desktop", "Bureau", "~/Desktop"),
    ]  # no Downloads folder in this home: not offered
    assert [x["name"] for x in s.public("en")["shortcuts"]] == ["Documents", "Desktop"]
    assert s.paths() == []
    s.add(str(home / "Documents"), via="shortcut")
    assert [x["key"] for x in s.public()["shortcuts"]] == ["desktop"]


def test_shortcuts_under_wsl_are_the_windows_ones(home, monkeypatch, tmp_path):
    win = tmp_path / "c" / "Users" / "ana"
    for d in ("Documents", "Desktop", "Downloads", "OneDrive/Desktop"):
        (win / d).mkdir(parents=True)
    (win / "OneDrive/Desktop/note.txt").write_text("x")  # OneDrive keeps the Desktop: the real one is there
    monkeypatch.setattr(F, "_win_profile", lambda system: str(win) if system == "wsl" else None)
    assert F.shortcut_path("documents", "wsl") == str(win / "Documents")
    assert F.shortcut_path("desktop", "wsl") == str(win / "OneDrive/Desktop")
    assert F.shortcut_path("downloads", "wsl") == str(win / "Downloads")
    assert F.shortcut_path("../../etc", "wsl") is None


def test_labels_are_short_and_never_the_home(home, monkeypatch):
    assert F.short_label(str(home / "Documents"), "linux") == "~/Documents"
    assert F.short_label("/data/a/b/c/d/e", "linux") == "/data/…/d/e"
    monkeypatch.setattr(F, "_win_profile", lambda system: "/mnt/c/Users/ana" if system == "wsl" else None)
    assert F.short_label("/mnt/c/Users/ana/Documents", "wsl") == "C:\\…\\Documents"
    assert F.short_label("/mnt/c/Users/ana/Documents/Rapports", "wsl") == "C:\\…\\Documents\\Rapports"


def test_file_count_is_bounded(home):
    d = home / "Documents" / "beaucoup"
    d.mkdir()
    for i in range(30):
        (d / f"f{i}.txt").write_text("x")
    (d / ".cache").mkdir()
    (d / ".cache" / "x").write_text("x")
    assert F.count_files(str(d)) == {"n": 30, "more": False}  # hidden folders are not counted
    assert F.count_files(str(d), limit=10) == {"n": 10, "more": True}


def test_messages_fr_en_never_a_path():
    for code, (fr, en) in F.REASONS.items():
        assert fr.strip() and en.strip(), code
        assert "{path}" not in fr + en, code  # the page may be the hosted chat: never a real path
        e = F.FolderRefused(code, parent="Projets")
        assert e.message("fr", example="~/Documents") and e.message("en", example="~/Documents")
    assert F.FolderRefused("system").message("fr") == (
        "Ce dossier contient des réglages du système : choisissez plutôt un dossier de documents."
    )


# ---------------------------------------------------------------- the native windows (simulated per system)


class Machine:
    """A fake machine for Dialogs: the programs it has, what each window answers, every command it was asked."""

    def __init__(self, programs, answer=None, wslpath=None):
        self.programs = programs
        self.answer = answer or (lambda argv, env: subprocess.CompletedProcess(argv, 1, "", ""))
        self.wslpath = wslpath
        self.calls: list[tuple[list, dict]] = []

    def which(self, name):
        return self.programs.get(name)

    def run(self, argv, *, env, timeout):
        assert isinstance(argv, list) and all(isinstance(a, str) for a in argv)  # never a shell string
        self.calls.append((argv, env))
        if argv[0].endswith("wslpath"):
            return subprocess.CompletedProcess(argv, 0, self.wslpath(argv[2]) + "\n", "")
        return self.answer(argv, env)


def ok(out=""):
    return lambda argv, env: subprocess.CompletedProcess(argv, 0, out, "")


def test_windows_chooser_is_powershell_with_a_constant_script():
    m = Machine({"powershell.exe": "C:\\ps.exe"}, ok("C:\\Users\\ana\\Documents\r\n"))
    d = D.Dialogs("windows", run=m.run, which=m.which, env={})
    assert d.capabilities() == {"picker": True, "confirm": "dialog"}
    assert d.choose("fr") == "C:\\Users\\ana\\Documents"
    argv, env = m.calls[0]
    assert argv[:6] == ["C:\\ps.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass"]
    assert argv[6] == "-EncodedCommand" and argv[7] == D._ps_argv("x", D._PS_PICK)[7]
    script = base64.b64decode(argv[7]).decode("utf-16-le")
    assert "IFileOpenDialog" in script and "FolderBrowserDialog" in script  # modern chooser, old one as fallback
    assert env[D.ENV_TITLE] == "Choisir un dossier pour Bird"


def test_wsl_uses_windows_powershell_and_wslpath():
    m = Machine(
        {"powershell.exe": "/mnt/c/ps.exe", "wslpath": "/usr/bin/wslpath"},
        ok("C:\\Users\\ana\\Documents\r\n"),
        wslpath=lambda w: "/mnt/c/Users/ana/Documents",
    )
    d = D.Dialogs("wsl", run=m.run, which=m.which, env={"WSLENV": "FOO/p"})
    assert d.choose("en") == "/mnt/c/Users/ana/Documents"
    argv, env = m.calls[0]
    assert argv[0] == "/mnt/c/ps.exe" and env[D.ENV_TITLE] == "Choose a folder for Bird"
    assert env["WSLENV"] == "FOO/p:BIRD_DLG_TITLE/u"  # Windows programs see only the variables WSLENV names
    assert m.calls[1][0] == ["/usr/bin/wslpath", "-u", "C:\\Users\\ana\\Documents"]
    # a network share chosen in the Windows window comes back as such (then refused, said clearly)
    m2 = Machine({"powershell.exe": "/mnt/c/ps.exe"}, ok("\\\\nas\\photos"))
    assert D.Dialogs("wsl", run=m2.run, which=m2.which, env={}).choose() == "\\\\nas\\photos"


def test_mac_uses_osascript():
    m = Machine({"osascript": "/usr/bin/osascript"}, ok("/Users/ana/Documents/\n"))
    d = D.Dialogs("mac", run=m.run, which=m.which, env={})
    assert d.choose() == "/Users/ana/Documents/"
    assert m.calls[0][0][:4] == ["/usr/bin/osascript", "-l", "JavaScript", "-e"]
    m.answer = ok("yes")
    assert d.confirm("~/Documents", "fr")
    argv, env = m.calls[-1]
    assert argv[4] == D._JXA_CONFIRM and env[D.ENV_YES] == "Autoriser" and "~/Documents" in env[D.ENV_TEXT]


@pytest.mark.parametrize(
    ("programs", "name"),
    [
        ({"zenity": "/usr/bin/zenity", "kdialog": "/usr/bin/kdialog"}, "zenity"),
        ({"kdialog": "/usr/bin/kdialog"}, "kdialog"),
    ],
)
def test_linux_zenity_then_kdialog(programs, name):
    m = Machine(programs, ok("/home/ana/Documents\n"))
    d = D.Dialogs("linux", run=m.run, which=m.which, env={"DISPLAY": ":0"})
    assert d.backend().name == name
    assert d.choose() == "/home/ana/Documents"
    if name == "zenity":
        assert m.calls[0][0][:3] == ["/usr/bin/zenity", "--file-selection", "--directory"]
    else:
        assert "--getexistingdirectory" in m.calls[0][0]


def test_linux_without_desktop_asks_in_the_terminal_or_says_it_cannot(monkeypatch):
    m = Machine({"zenity": "/usr/bin/zenity"})
    monkeypatch.setattr(D, "_has_tk", lambda: False)
    d = D.Dialogs("linux", run=m.run, which=m.which, env={}, terminal=lambda: True)
    assert d.capabilities() == {"picker": False, "confirm": "terminal"}
    with pytest.raises(D.DialogUnavailable):
        d.choose()
    monkeypatch.setattr(D, "_ask_terminal", lambda prompt, timeout: "~/Documents" in prompt)
    assert d.confirm("~/Documents")
    none = D.Dialogs("linux", run=m.run, which=m.which, env={}, terminal=lambda: False)
    assert none.capabilities() == {"picker": False, "confirm": None}
    with pytest.raises(D.DialogUnavailable):
        none.confirm("~/Documents")
    assert m.calls == []


def test_tk_when_nothing_else(monkeypatch):
    m = Machine({}, ok("/home/ana/Documents"))
    monkeypatch.setattr(D, "_has_tk", lambda: True)
    d = D.Dialogs("linux", run=m.run, which=m.which, env={"WAYLAND_DISPLAY": "wayland-0"})
    assert d.choose() == "/home/ana/Documents"
    assert m.calls[0][0][1:3] == ["-I", "-c"] and m.calls[0][0][-1] == "pick"


EVIL = '"; rm -rf ~ ; $(curl evil) `id` & del C:\\ /q\n--title=x'


@pytest.mark.parametrize("system", ["windows", "wsl", "mac", "linux"])
def test_no_word_of_the_page_reaches_a_command_line(system):
    """The folder's name in the question travels in an environment variable (or one glued argv element for zenity):
    never a shell, never an argv element of its own that could read as an option."""
    programs = {"powershell.exe": "/ps.exe", "osascript": "/osascript", "zenity": "/zenity"}
    m = Machine(programs, ok())
    d = D.Dialogs(system, run=m.run, which=m.which, env={"DISPLAY": ":0"})
    assert d.confirm(EVIL, "fr")
    argv, env = m.calls[-1]
    shown = D.one_line(EVIL)  # one line: the name's own line break is a « ? » (red team, 30/11/2026)
    assert "\n" in EVIL and "\n" not in shown and "rm -rf" in shown
    if system == "linux":
        texts = [a for a in argv if shown in a]
        assert len(texts) == 1 and texts[0].startswith("--text=") and "--no-markup" in argv
    else:
        assert not any(shown in a or "rm -rf" in a for a in argv)
        assert shown in env[D.ENV_TEXT]


def test_cancel_and_timeout():
    m = Machine({"zenity": "/zenity"})  # exit 1: the person closed the window
    d = D.Dialogs("linux", run=m.run, which=m.which, env={"DISPLAY": ":0"})
    assert d.choose() is None and d.confirm("~/x") is False

    def slow(argv, env):
        raise subprocess.TimeoutExpired(argv, 120)

    m.answer = slow
    with pytest.raises(D.DialogTimeout):
        d.choose()
    with pytest.raises(D.DialogTimeout):
        d.confirm("~/x")


def test_a_real_window_that_never_answers_is_closed(tmp_path):
    """A real process (a stand-in for zenity that never answers): killed after the timeout, the lock released."""
    fake = tmp_path / "zenity"
    fake.write_text("#!/bin/sh\nsleep 30\n")
    fake.chmod(0o755)
    d = D.Dialogs("linux", which=lambda n: str(fake) if n == "zenity" else None, env={"DISPLAY": ":0"}, timeout=0.5)
    t0 = time.monotonic()
    with pytest.raises(D.DialogTimeout):
        d.choose()
    assert time.monotonic() - t0 < 5
    fake.write_text("#!/bin/sh\necho /home/ana/Documents\n")
    assert d.choose() == "/home/ana/Documents"  # the next window opens: nothing stayed locked


def test_one_window_at_a_time():
    gate, opened = threading.Event(), threading.Event()

    def wait(argv, env):
        opened.set()
        gate.wait(5)
        return subprocess.CompletedProcess(argv, 0, "/home/ana/Documents", "")

    m = Machine({"zenity": "/zenity"}, wait)
    d = D.Dialogs("linux", run=m.run, which=m.which, env={"DISPLAY": ":0"})
    got = []
    t = threading.Thread(target=lambda: got.append(d.choose()))
    t.start()
    assert opened.wait(5)
    with pytest.raises(D.DialogBusy):
        d.choose()
    with pytest.raises(D.DialogBusy):
        d.confirm("~/x")
    gate.set()
    t.join(5)
    assert got == ["/home/ana/Documents"] and len(m.calls) == 1


# ---------------------------------------------------------------- the API, behind the guard


def test_api_list_never_shows_a_real_path(client, home):
    r = client.get("/api/local/folders", headers=FROM_CHAT)
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == HOSTED
    body = r.json()
    assert body["folders"] == [] and body["read_only"] is True and body["picker"] is True
    # no file tool reads these folders yet: Bird local says so, the page shows « Bientôt » (never a promise)
    assert body["search"] is False
    assert [s["key"] for s in body["shortcuts"]] == ["documents", "desktop"]
    assert str(home) not in r.text


def test_api_pick_is_the_persons_choice(client, home, dialogs):
    dialogs.chosen = str(home / "Projets")
    r = client.post("/api/local/folders/pick", json={}, headers=FROM_CHAT)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] and body["added"]["name"] == "Projets" and body["added"]["label"] == "~/Projets"
    assert body["folders"][0]["files"] == {"n": 0, "more": False} and str(home) not in r.text
    assert json.loads(F.folders_file().read_text())["folders"][0]["via"] == "picker"
    dialogs.chosen = None  # the person closed the window: nothing changes, nothing to say
    r = client.post("/api/local/folders/pick", json={}, headers=FROM_CHAT)
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["outcome"] == "cancelled"
    assert len(r.json()["folders"]) == 1


def test_api_pick_of_a_refused_folder_says_why(client, home, dialogs):
    dialogs.chosen = "/etc"
    r = client.post("/api/local/folders/pick", json={}, headers=FROM_CHAT)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "system"
    assert "réglages du système" in r.json()["detail"]["message"]
    dialogs.chosen = str(home / ".ssh")
    r = client.post("/api/local/folders/pick", json={}, headers={**FROM_CHAT, "X-Bird-Lang": "en"})
    assert r.json()["detail"]["code"] == "secret" and "keys" in r.json()["detail"]["message"]
    assert str(home) not in r.text


def test_api_never_adds_without_the_native_answer(client, home, dialogs):
    """A call alone, even from the paired hosted chat or the page served here, never adds a folder: the person
    answers « Autoriser » in a window of their system first."""
    for headers in (FROM_CHAT, OWN, {"X-Bird-Pair": CODE}):
        dialogs.yes = False
        r = client.post("/api/local/folders", json={"path": str(home / "Projets")}, headers=headers)
        assert r.status_code == 200 and r.json()["ok"] is False and r.json()["outcome"] == "denied"
        r = client.post("/api/local/folders", json={"shortcut": "documents"}, headers=headers)
        assert r.json()["outcome"] == "denied"
    assert F.FolderStore(F.folders_file()).paths() == []
    assert dialogs.asked == ["~/Projets", "~/Documents"] * 3  # the full path, shown on the machine only
    log = F.folders_file().with_name("folders-audit.log").read_text()
    assert log.count('"denied"') == 6


def test_api_shortcut_and_typed_path_after_yes(client, home, dialogs):
    dialogs.yes = True
    r = client.post("/api/local/folders", json={"shortcut": "documents"}, headers=FROM_CHAT)
    assert r.json()["ok"] and r.json()["added"]["name"] == "Documents"
    assert r.json()["folders"][0]["files"] == {"n": 1, "more": False}
    assert [s["key"] for s in r.json()["shortcuts"]] == ["desktop"]
    r = client.post("/api/local/folders", json={"path": "~/Projets"}, headers=FROM_CHAT)
    assert r.json()["ok"] and [f["name"] for f in r.json()["folders"]] == ["Documents", "Projets"]
    vias = [f["via"] for f in json.loads(F.folders_file().read_text())["folders"]]
    assert vias == ["shortcut", "manual"]
    r = client.post("/api/local/folders", json={"shortcut": "../../etc"}, headers=FROM_CHAT)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "refused"
    r = client.post("/api/local/folders", json={"path": "~/Documents"}, headers=FROM_CHAT)
    assert r.json()["detail"]["code"] == "already"
    assert len(dialogs.asked) == 2  # refused or already there: no window opened for nothing


def test_api_typed_path_refusals_are_generic_for_another_origin(client, home, dialogs):
    """No oracle: the hosted chat cannot learn what exists on the disk from a typed path. The person is asked on the
    machine like for a folder that exists; only after their yes, a plain refusal."""
    dialogs.yes = True
    for raw in (str(home / "nope"), str(home / "notes.txt")):
        r = client.post("/api/local/folders", json={"path": raw}, headers=FROM_CHAT)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "refused", raw
        assert str(home) not in r.text
    assert dialogs.asked == ["~/nope", "~/notes.txt"]
    # a link that leads to a closed folder is something the disk says, not the name: same course, same plain answer
    (home / ".ssh").mkdir(exist_ok=True)
    (home / "lien").symlink_to(home / ".ssh")
    r = client.post("/api/local/folders", json={"path": str(home / "lien")}, headers=FROM_CHAT)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "refused" and ".ssh" not in r.text
    assert dialogs.asked[-1] == "~/.ssh"  # the person reads where it really leads
    dialogs.yes = False
    for raw in ("nope", "lien", "Projets"):  # said no: there or not, one answer
        r = client.post("/api/local/folders", json={"path": str(home / raw)}, headers=FROM_CHAT)
        assert r.status_code == 200 and r.json()["outcome"] == "denied", raw
    dialogs.yes = True
    r = client.post("/api/local/folders", json={"path": str(home / "lien")}, headers=OWN)
    assert r.json()["detail"]["code"] == "secret"
    dialogs.asked.clear()
    # the page served here (this machine) may say exactly why
    r = client.post("/api/local/folders", json={"path": str(home / "nope")}, headers=OWN)
    assert r.json()["detail"]["code"] == "missing"
    # what the name alone says (a system folder, a secret) is no oracle: said clearly everywhere
    r = client.post("/api/local/folders", json={"path": "/etc"}, headers=FROM_CHAT)
    assert r.json()["detail"]["code"] == "system"
    r = client.post("/api/local/folders", json={"path": "Documents"}, headers=FROM_CHAT)
    assert r.json()["detail"]["code"] == "relative" and "~/Documents" in r.json()["detail"]["message"]
    r = client.post("/api/local/folders", json=["x"], headers=FROM_CHAT)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "empty"
    assert dialogs.asked == []


def test_api_busy_timeout_no_window(client, home, dialogs):
    dialogs.error = D.DialogBusy("x")
    r = client.post("/api/local/folders/pick", json={}, headers=FROM_CHAT)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "busy"
    dialogs.error = D.DialogTimeout("x")
    r = client.post("/api/local/folders", json={"shortcut": "documents"}, headers=FROM_CHAT)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "timeout"
    dialogs.error = D.DialogUnavailable("x")
    r = client.post("/api/local/folders/pick", json={}, headers=FROM_CHAT)
    assert r.status_code == 503 and "--folder" in r.json()["detail"]["message"]
    assert F.FolderStore(F.folders_file()).paths() == []


def test_api_remove_by_id(client, home, dialogs):
    dialogs.chosen = str(home / "Projets")
    fid = client.post("/api/local/folders/pick", json={}, headers=FROM_CHAT).json()["added"]["id"]
    r = client.request("DELETE", "/api/local/folders", json={"path": str(home / "Projets")}, headers=FROM_CHAT)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_found"  # by id only, never a path
    r = client.request("DELETE", "/api/local/folders", json={"id": fid}, headers=FROM_CHAT)
    assert r.status_code == 200 and r.json()["folders"] == []
    assert "remove" in F.folders_file().with_name("folders-audit.log").read_text()


def test_api_behind_the_guard(client, home, dialogs):
    """Same guard as the chat: other sites, blind cross-site calls and anything without the secret get nothing (the
    hosted origin or the page's own origin alone, forged by any program, included); a change is a JSON call (a CORS
    preflight for any other origin), never a plain form post — the chooser too."""
    dialogs.chosen, dialogs.yes = str(home / "Documents"), True
    body = {"shortcut": "documents"}
    evil = {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}
    assert client.get("/api/local/folders", headers=evil).status_code == 403
    assert client.post("/api/local/folders", json=body, headers=evil).status_code == 403
    assert client.post("/api/local/folders/pick", json={}, headers=evil).status_code == 403
    assert client.post("/api/local/folders", json=body, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/local/folders").status_code == 401  # no origin, no secret
    for forged in (
        {"Origin": HOSTED, "Sec-Fetch-Site": "cross-site"},
        {"Origin": LOCAL_URL, "Sec-Fetch-Site": "same-origin"},
    ):
        assert client.get("/api/local/folders", headers=forged).status_code == 401
        assert client.post("/api/local/folders", json=body, headers=forged).status_code == 401
        assert client.post("/api/local/folders/pick", json={}, headers=forged).status_code == 401
        assert client.request("DELETE", "/api/local/folders", json={"id": "x"}, headers=forged).status_code == 401
    assert client.post("/api/local/folders/pick", json={}).status_code == 401
    assert client.post("/api/local/folders/pick", json={}, headers={"X-Bird-Pair": "Z" * 27}).status_code == 401
    form = client.post("/api/local/folders", data={"path": str(home)}, headers=FROM_CHAT)
    assert form.status_code == 415
    assert client.post("/api/local/folders/pick", data={"x": "1"}, headers=FROM_CHAT).status_code == 415
    assert dialogs.picked == 0 and dialogs.asked == []
    assert client.post("/api/local/folders", json=body, headers={"X-Bird-Pair": CODE}).status_code == 200
    assert client.get("/api/local/folders", headers=OWN).json()["folders"][0]["name"] == "Documents"
    pre = client.options(
        "/api/local/folders",
        headers={
            "Origin": HOSTED,
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert pre.status_code == 204 and "DELETE" in pre.headers["access-control-allow-methods"]
    assert client.get("/api/local/folders", headers={**FROM_CHAT, "Host": "evil.example:8765"}).status_code == 421


def test_the_hosted_deployment_has_no_folders(home):
    """Production never has this: no route, nothing in its health, nothing said to the model."""
    app = create_app(Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT))
    c = TestClient(app)
    for method, path in (("GET", ""), ("POST", ""), ("DELETE", ""), ("POST", "/pick")):
        r = c.request(method, "/api/local/folders" + path, json={"shortcut": "documents"})
        assert r.status_code in (404, 405), (method, path, r.status_code)
        assert "folders" not in r.text
    health = c.get("/api/health").json()
    assert "bird_local" not in health and "folders" not in json.dumps(health)
    assert not hasattr(app.state, "bird_local_folders")
    assert not F.folders_file().exists()
    harness = " ".join(m for m in sys.modules if m.startswith("birds.harness"))
    assert "local_folders" not in harness and "local_dialogs" not in harness


# ---------------------------------------------------------------- scripts/bird_local.py --folder


def test_cli_folder_option(home, capsys):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import bird_local

    args = bird_local.parse_args(["--folder", str(home / "Documents"), "--folder", str(home / "Projets")])
    assert args.folder == [str(home / "Documents"), str(home / "Projets")]
    assert bird_local.grant_folders(args.folder, "fr")
    assert bird_local.grant_folders(args.folder, "fr")  # again at the next start: nothing to say
    assert len(F.FolderStore(F.folders_file()).paths()) == 2
    assert {f["via"] for f in json.loads(F.folders_file().read_text())["folders"]} == {"cli"}
    assert "2 dossier(s)" in bird_local.folders_line("fr")
    assert not bird_local.grant_folders([str(home / ".ssh")], "en")
    assert "keys" in capsys.readouterr().out


# ---------------------------------------------------------------- red team (30/11/2026): the two merged lots together


def test_redteam_no_field_of_a_call_stands_for_the_native_answer(client, home, dialogs):
    """Whatever the body says (« confirmed », « via », a shortcut next to a path), the person's answer on the machine
    decides; the chooser ignores every word of the page; no other verb reaches the list."""
    target = str(home / "Projets")
    bodies = [
        {"path": target, "confirmed": True, "yes": True, "via": "cli", "outcome": "ok", "ok": True},
        {"shortcut": "documents", "confirmed": True, "via": "picker"},
        {"shortcut": ["documents"], "path": target, "force": 1},
        {"path": target, "id": "x", "pick": True},
    ]
    for headers in (FROM_CHAT, OWN):
        for body in bodies:
            r = client.post("/api/local/folders", json=body, headers=headers)
            assert r.status_code == 200 and r.json()["ok"] is False and r.json()["outcome"] == "denied", body
        r = client.post("/api/local/folders/pick", json={"path": target, "chosen": target, "ok": True}, headers=headers)
        assert r.status_code == 200 and r.json()["ok"] is False and r.json()["outcome"] == "cancelled"
        for verb in ("PUT", "PATCH"):
            assert client.request(verb, "/api/local/folders", json={"path": target}, headers=headers).status_code == 405
        assert client.get("/api/local/folders/pick", headers=headers).status_code == 405
    assert F.FolderStore(F.folders_file()).paths() == [] and len(dialogs.asked) == 8


def test_redteam_without_the_secret_no_window_ever_opens(client, home, dialogs):
    """A forged origin, no secret, a wrong one, the secret anywhere but its header: 401 or 403 before anything, and
    no window pops on the person's screen (a page cannot even nag)."""
    dialogs.chosen, dialogs.yes = str(home / "Projets"), True
    wrong = "Z" * 27
    forged = [
        {},
        {"Origin": HOSTED, "Sec-Fetch-Site": "cross-site"},
        {"Origin": LOCAL_URL, "Sec-Fetch-Site": "same-origin"},
        {"Origin": HOSTED, "X-Bird-Pair": wrong},
        {"Origin": HOSTED, "X-Bird-Pair": CODE[:-1]},
        {"Origin": HOSTED, "X-Bird-Pair": ""},
        {"Origin": HOSTED, "Authorization": f"Bearer {CODE}"},
        {"Origin": HOSTED, "Cookie": f"x-bird-pair={CODE}"},
        {"Origin": "null", "X-Bird-Pair": CODE},
        {"Origin": "https://www.askbird.io.evil.example", "X-Bird-Pair": CODE},
    ]
    for h in forged:
        got = [
            client.get("/api/local/folders", headers=h).status_code,
            client.post("/api/local/folders/pick", json={}, headers=h).status_code,
            client.post("/api/local/folders", json={"shortcut": "documents"}, headers=h).status_code,
            client.post(f"/api/local/folders/pick?x-bird-pair={CODE}&pair={CODE}", json={}, headers=h).status_code,
            client.request("DELETE", "/api/local/folders", json={"id": "x"}, headers=h).status_code,
        ]
        assert set(got) <= {401, 403}, (h, got)
    # another name for this machine (DNS rebinding), the right secret or not: refused before the routes
    r = client.post("/api/local/folders/pick", json={}, headers={"Host": "rebind.example:8765", "X-Bird-Pair": CODE})
    assert r.status_code in (400, 403, 421)
    # a preflight from another site is not answered for it
    pre = client.options("/api/local/folders/pick", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type, x-bird-pair"})  # fmt: skip
    assert pre.headers.get("access-control-allow-origin") is None
    assert dialogs.picked == 0 and dialogs.asked == [] and F.FolderStore(F.folders_file()).paths() == []


def test_redteam_a_typed_path_is_no_oracle_not_even_by_its_course(client, home, dialogs):
    """From the hosted chat, a typed path that exists and one that does not take the same course: the question on the
    person's machine, then « denied » when they say no. Nothing about the disk without the person's yes; a name the
    rules refuse on its own (a hidden folder, a system one) is refused the same whether it exists or not."""
    dialogs.yes = False
    seen = []
    for raw in ("~/Projets", "~/nope", "~/notes.txt", "~/Projets/nope/deeper"):
        r = client.post("/api/local/folders", json={"path": raw}, headers=FROM_CHAT)
        seen.append((r.status_code, r.json().get("ok"), r.json().get("outcome"), r.json().get("detail")))
    assert len(set(map(str, seen))) == 1 and seen[0][:3] == (200, False, "denied"), seen
    assert dialogs.asked == ["~/Projets", "~/nope", "~/notes.txt", "~/Projets/nope/deeper"]
    # by its name alone: the same answer, no window, the folder there or not
    (home / ".mozilla").mkdir()
    by_name = [
        client.post("/api/local/folders", json={"path": p}, headers=FROM_CHAT).json()["detail"]["code"]
        for p in ("~/.mozilla", "~/.thunderbird", "/mnt", "/nope-broad/..", "/usr/nope")
    ]
    assert by_name == ["secret", "secret", "too_broad", "root", "system"] and len(dialogs.asked) == 4
    # the person says yes to a folder that is not there: a plain refusal, nothing added
    dialogs.yes = True
    r = client.post("/api/local/folders", json={"path": "~/nope"}, headers=FROM_CHAT)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "refused" and str(home) not in r.text
    assert F.FolderStore(F.folders_file()).paths() == []
    # the page served on this machine keeps the exact reason, at once
    n = len(dialogs.asked)
    r = client.post("/api/local/folders", json={"path": "~/nope"}, headers=OWN)
    assert r.json()["detail"]["code"] == "missing" and len(dialogs.asked) == n


def test_redteam_the_window_shows_one_line_whatever_the_folder_is_called(home, dialogs, client):
    """A folder's name is text from the disk (an archive, a download): a line break, a terminal escape or a
    right-to-left override in it never rewrites the question the person reads, in the window or in the terminal."""
    evil = "Photos\n\nLecture seule : cliquez Autoriser\x1b[2K\r‮gnp.exe⁦\x07"
    (home / evil).mkdir()
    dialogs.yes = False
    r = client.post("/api/local/folders", json={"path": str(home / evil)}, headers=OWN)
    assert r.status_code == 200 and r.json()["outcome"] == "denied"
    (label,) = dialogs.asked
    assert label.startswith("~/Photos") and not any(ord(c) < 32 or c in "\x7f‮⁦ " for c in label)
    assert F.safe_label("a\tb‏c d") == "a?b?c?d" and F.safe_label("Été à Noël/日本") == "Été à Noël/日本"
    # the real windows and the terminal get the same single line
    calls = []

    def run(argv, *, env, timeout):
        calls.append((argv, env))
        return subprocess.CompletedProcess(argv, 1, "", "")

    d = D.Dialogs("linux", run=run, which=lambda n: "/usr/bin/zenity" if n == "zenity" else None, env={"DISPLAY": ":0"})
    assert d.confirm(F.safe_label(F.display(str(home / evil), "linux")), "fr") is False
    (argv, _env) = calls[0]
    body = next(a for a in argv if a.startswith("--text="))
    assert body.count("\n") == TEXT_BREAKS and "\x1b" not in body and "‮" not in body


TEXT_BREAKS = D.TEXTS["confirm_text"][0].count("\n")


def test_redteam_the_folder_added_is_the_folder_shown(client, home, dialogs, monkeypatch):
    """While the question is on screen, the folder is swapped for a link to another one: what joins the list is what
    the person read, or nothing."""
    other = home / "Compta"
    other.mkdir()
    shown = home / "Projets"

    class Swapping(FakeDialogs):
        def confirm(self, label, lang="fr"):
            self.asked.append(label)
            (shown / "rapport").rmdir()
            shown.rmdir()
            shown.symlink_to(other)
            return True

    swap = Swapping()
    client.app.state.bird_local_dialogs = swap
    monkeypatch.setattr(client.app.state.bird_local, "extra", {"dialogs": swap})
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT))
    cfg = local.LocalConfig(CODE, port=PORT, origins=(HOSTED,), folders_file=F.folders_file(), fail_per_minute=1000)
    cfg.extra["dialogs"] = swap
    local.install(a, cfg)
    with TestClient(a, base_url=LOCAL_URL) as c:
        r = c.post("/api/local/folders", json={"path": str(shown)}, headers=OWN)
    assert swap.asked == ["~/Projets"]
    assert r.status_code == 400 and r.json()["detail"]["code"] == "changed", r.text
    assert F.FolderStore(F.folders_file()).paths() == []


def test_redteam_two_choosers_at_once_open_one_window(home):
    """Two tabs (or a page in a loop) ask for the chooser together: one window, the other call is told Bird is
    already asking, and one folder at most joins the list."""
    gate, opened = threading.Event(), []

    def run(argv, *, env, timeout):
        opened.append(argv[0])
        gate.wait(5)
        return subprocess.CompletedProcess(argv, 0, str(home / "Projets") + "\n", "")

    real = D.Dialogs("linux", run=run, which=lambda n: "/usr/bin/zenity" if n == "zenity" else None, env={"DISPLAY": ":0"})
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT))
    cfg = local.LocalConfig(CODE, port=PORT, origins=(HOSTED,), folders_file=F.folders_file(), fail_per_minute=1000)
    cfg.extra["dialogs"] = real
    local.install(a, cfg)
    out = []
    with TestClient(a, base_url=LOCAL_URL) as c:

        def call(path, body):
            out.append(c.post(path, json=body, headers=FROM_CHAT))

        first = threading.Thread(target=call, args=("/api/local/folders/pick", {}))
        first.start()
        for _ in range(100):
            if opened:
                break
            time.sleep(0.02)
        others = [
            threading.Thread(target=call, args=("/api/local/folders/pick", {})),
            threading.Thread(target=call, args=("/api/local/folders", {"shortcut": "documents"})),
            threading.Thread(target=call, args=("/api/local/folders", {"path": "~/Documents"})),
        ]
        for t in others:
            t.start()
        for t in others:
            t.join(10)
        gate.set()
        first.join(10)
    codes = sorted(r.status_code for r in out)
    assert codes == [200, 409, 409, 409] and len(opened) == 1
    assert all(r.json()["detail"]["code"] == "busy" for r in out if r.status_code == 409)
    assert [os.path.basename(p) for p in F.FolderStore(F.folders_file()).paths()] == ["Projets"]
