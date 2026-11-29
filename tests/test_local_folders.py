"""Bird local « Mon ordinateur »: the allowed folders (birds/web/local_folders.py, /api/local/folders in
birds/web/local.py, --folder of scripts/bird_local.py). Read only, this machine only; the hosted deployment has none."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.web import local
from birds.web import local_folders as F
from birds.web.server import create_app
from birds.web.settings import Settings

PORT = 8765
HOSTED = "https://bird-s.vercel.app"
CODE = "K7QMW4XD23456789ABCDEFGHJKM"  # the pairing secret (local.new_secret's shape)
LOCAL_URL = f"http://127.0.0.1:{PORT}"
# the hosted chat paired by the installer's link: its origin and the secret (the origin alone is nothing)
FROM_CHAT = {"Origin": HOSTED, "Sec-Fetch-Site": "cross-site", "X-Bird-Pair": CODE}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home of its own (the refusals look at ~), with Documents, a project and the usual secrets."""
    h = tmp_path / "home" / "ana"
    for d in ("Documents", "Projets/rapport", ".ssh", ".config/gh", ".gnupg", ".bird", "Library/Keychains"):
        (h / d).mkdir(parents=True)
    (h / "notes.txt").write_text("x")
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("BIRD_HOME", str(h / ".bird"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return h


@pytest.fixture
def app(home):
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT))
    local.install(a, local.LocalConfig(CODE, port=PORT, origins=(HOSTED,), folders_file=F.folders_file()))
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
        ("/home", "too_broad"),
        ("/tmp", "too_broad"),
        ("C:\\Users\\ana\\Documents", "windows_path"),
        ("\\\\serveur\\partage", "windows_path"),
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
        ("/mnt/c/Users/ana", "wsl", "too_broad"),
        ("/mnt/c/Users/ana/AppData/Roaming", "wsl", "secret"),
        ("/mnt/c/Users/ana/.ssh", "wsl", "secret"),
        ("/mnt/c/Users/ana/Documents", "wsl", None),
        ("/mnt/d/Photos", "wsl", None),
        ("/mnt/wsl", "wsl", "system"),
        ("C:/Windows", "windows", "system"),
        ("C:/Program Files/App", "windows", "system"),
        ("C:/", "windows", "root"),
        ("C:/Users/ana/Documents", "windows", None),
        ("/System/Library", "mac", "system"),
        ("/Users", "mac", "too_broad"),
        ("/Volumes", "mac", "too_broad"),
        ("/Volumes/Disque/Photos", "mac", None),
    ],
)
def test_system_folders_of_each_system(path, system, code):
    why = F.refusal(path, system, home="/home/ana")
    assert (why.code if why else None) == code


def test_wsl_reads_windows_paths_as_mnt():
    assert F.from_input("C:\\Users\\ana\\Documents", "wsl") == "/mnt/c/Users/ana/Documents"
    assert F.from_input('"D:\\Mes photos\\"', "wsl") == "/mnt/d/Mes photos/"
    assert F.from_input("c:/Users/ana", "wsl") == "/mnt/c/Users/ana"
    assert F.to_windows("/mnt/c/Users/ana/Documents") == "C:\\Users\\ana\\Documents"
    assert F.display("/mnt/c/Users/ana/Documents", "wsl") == "C:\\Users\\ana\\Documents"
    assert F.example_path("linux") == "~/Documents"


def test_wsl_windows_home_and_documents(tmp_path, monkeypatch):
    win = tmp_path / "Users" / "Ana"
    (win / "Documents").mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\Ana")
    monkeypatch.setattr(
        F.os.path, "isdir", lambda p, _real=os.path.isdir: _real(str(p).replace("/mnt/c", str(tmp_path)))
    )
    assert F.windows_home("wsl") == "/mnt/c/Users/Ana"
    assert F.windows_home("linux") is None


# ---------------------------------------------------------------- the store


def test_store_persists_with_mode_600_and_drops_what_it_should_not_keep(home):
    path = F.folders_file()
    s = F.FolderStore(path, system="linux")
    item = s.add(str(home / "Documents"))
    assert item.path == os.path.realpath(home / "Documents")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    data = json.loads(path.read_text())
    assert data["read_only"] is True and [f["path"] for f in data["folders"]] == [item.path]
    with pytest.raises(F.FolderRefused) as e:
        s.add(str(home / "Documents"))
    assert e.value.code == "already"
    # a hand-edited file never smuggles a refused folder in
    data["folders"] += [{"path": str(home / ".ssh")}, {"path": "/etc"}, {"path": "relative"}, "x"]
    path.write_text(json.dumps(data))
    again = F.FolderStore(path, system="linux")
    assert again.paths() == [item.path]
    assert again.remove(item.path) and not again.remove(item.path)
    assert F.FolderStore(path, system="linux").paths() == []


def test_a_folder_inside_an_allowed_one_is_already_covered_a_parent_replaces_children(home):
    s = F.FolderStore(None, system="linux")
    s.add(str(home / "Projets/rapport"))
    s.add(str(home / "Projets"))  # the parent replaces the child: one line, the same access
    assert s.paths() == [os.path.realpath(home / "Projets")]
    with pytest.raises(F.FolderRefused) as e:
        s.add(str(home / "Projets/rapport"))
    assert e.value.code == "inside"


def test_too_many_folders(home, monkeypatch):
    monkeypatch.setattr(F, "MAX_FOLDERS", 2)
    s = F.FolderStore(None, system="linux")
    for n in ("a", "b", "c"):
        (home / "Documents" / n).mkdir()
    s.add(str(home / "Documents/a"))
    s.add(str(home / "Documents/b"))
    with pytest.raises(F.FolderRefused) as e:
        s.add(str(home / "Documents/c"))
    assert e.value.code == "too_many" and "2" in e.value.message("fr")


def test_allows_is_inside_and_never_a_secret(home):
    s = F.FolderStore(None, system="linux")
    s.add(str(home / "Projets"))
    (home / "Projets" / ".ssh").mkdir()
    assert s.allows(str(home / "Projets/rapport"))
    assert not s.allows(str(home / "Projets/.ssh"))
    assert not s.allows(str(home / "Documents"))
    (home / "Projets" / "fuite").symlink_to(home / ".gnupg")
    assert not s.allows(str(home / "Projets/fuite"))


def test_documents_is_suggested_never_granted(home):
    s = F.FolderStore(None, system="linux")
    sug = s.public()["suggestion"]
    assert sug["path"] == os.path.realpath(home / "Documents") and sug["label"] == "~/Documents"
    assert s.paths() == []
    s.add(sug["path"])
    assert s.public()["suggestion"] is None


def test_messages_fr_en():
    for code, (fr, en) in F.REASONS.items():
        assert fr.strip() and en.strip(), code
        e = F.FolderRefused(code, path="/x", parent="/y")
        assert e.message("fr", example="~/Documents") and e.message("en", example="~/Documents")


# ---------------------------------------------------------------- the API, behind the guard


def test_api_list_add_remove_from_the_hosted_chat(client, home):
    r = client.get("/api/local/folders", headers=FROM_CHAT)
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == HOSTED
    body = r.json()
    assert body["folders"] == [] and body["read_only"] is True and body["suggestion"]["name"] == "Documents"
    r = client.post("/api/local/folders", json={"path": str(home / "Projets")}, headers=FROM_CHAT)
    assert r.status_code == 200, r.text
    assert [f["name"] for f in r.json()["folders"]] == ["Projets"] and r.json()["folders"][0]["available"]
    assert json.loads(F.folders_file().read_text())["folders"][0]["path"] == os.path.realpath(home / "Projets")
    r = client.request(
        "DELETE", "/api/local/folders", json={"path": os.path.realpath(home / "Projets")}, headers=FROM_CHAT
    )
    assert r.status_code == 200 and r.json()["folders"] == []
    r = client.request("DELETE", "/api/local/folders", json={"path": "/nope"}, headers=FROM_CHAT)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_found"


def test_api_refusal_is_clear_in_the_page_language(client, home):
    r = client.post("/api/local/folders", json={"path": str(home / ".ssh")}, headers=FROM_CHAT)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "secret"
    assert "jamais" in r.json()["detail"]["message"]
    r = client.post("/api/local/folders", json={"path": "/etc"}, headers={**FROM_CHAT, "X-Bird-Lang": "en"})
    assert r.json()["detail"]["code"] == "system" and "system" in r.json()["detail"]["message"]
    r = client.post("/api/local/folders", json={"path": "Documents"}, headers=FROM_CHAT)
    assert r.json()["detail"]["code"] == "relative" and "Documents" in r.json()["detail"]["message"]
    r = client.post("/api/local/folders", json=["x"], headers=FROM_CHAT)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "empty"


def test_api_behind_the_guard(client, home):
    """Same guard as the chat: other sites, blind cross-site calls and anything without the secret get nothing (the
    hosted origin or the page's own origin alone, forged by any program, included); a change is a JSON call (a CORS
    preflight for any other origin), never a plain form post."""
    body = {"path": str(home / "Documents")}
    evil = {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}
    assert client.get("/api/local/folders", headers=evil).status_code == 403
    assert client.post("/api/local/folders", json=body, headers=evil).status_code == 403
    assert client.post("/api/local/folders", json=body, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/local/folders").status_code == 401  # no origin, no secret
    for forged in (
        {"Origin": HOSTED, "Sec-Fetch-Site": "cross-site"},
        {"Origin": LOCAL_URL, "Sec-Fetch-Site": "same-origin"},
    ):
        assert client.get("/api/local/folders", headers=forged).status_code == 401
        assert client.post("/api/local/folders", json=body, headers=forged).status_code == 401
    form = client.post("/api/local/folders", data={"path": str(home)}, headers=FROM_CHAT)
    assert form.status_code == 415
    assert client.post("/api/local/folders", json=body, headers={"X-Bird-Pair": CODE}).status_code == 200
    own = {"Origin": LOCAL_URL, "Sec-Fetch-Site": "same-origin", "X-Bird-Pair": CODE}
    assert client.get("/api/local/folders", headers=own).json()["folders"][0]["name"] == "Documents"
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
    for method in ("GET", "POST", "DELETE"):
        r = c.request(method, "/api/local/folders", json={"path": str(home / "Documents")})
        assert r.status_code in (404, 405), (method, r.status_code)
        assert "folders" not in r.text
    health = c.get("/api/health").json()
    assert "bird_local" not in health and "folders" not in json.dumps(health)
    assert not hasattr(app.state, "bird_local_folders")
    assert not F.folders_file().exists()
    assert "local_folders" not in " ".join(m for m in sys.modules if m.startswith("birds.harness"))


# ---------------------------------------------------------------- scripts/bird_local.py --folder


def test_cli_folder_option(home, capsys):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import bird_local

    args = bird_local.parse_args(["--folder", str(home / "Documents"), "--folder", str(home / "Projets")])
    assert args.folder == [str(home / "Documents"), str(home / "Projets")]
    assert bird_local.grant_folders(args.folder, "fr")
    assert bird_local.grant_folders(args.folder, "fr")  # again at the next start: nothing to say
    assert len(F.FolderStore(F.folders_file()).paths()) == 2
    assert "2 dossier(s)" in bird_local.folders_line("fr")
    assert not bird_local.grant_folders([str(home / ".ssh")], "en")
    assert "never opens" in capsys.readouterr().out
