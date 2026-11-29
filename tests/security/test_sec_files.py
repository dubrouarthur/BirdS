"""C4, C5, C6, C10, C12 of the audit: what read_file reads, what Bird writes in the person's folder, what the
allowed-folders check lets through. Proofs of concept still open are ``xfail(strict=True, raises=AssertionError)``
until their lot (3: safe file access, 4: secrets policy, 5: Bird never writes in the person's folders, 7: allowed
folders, 8: hidden text); the witnesses that hold are plain tests."""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path

import pytest
from secbench import KEY, Tok

from birds.harness.agent import Context
from birds.harness.config import Config
from birds.harness.guard import Blocked, ToolError
from birds.harness.tools.files import read_file


def xfail(lot: str):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=f"lot {lot} not done yet")


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / ".ssh").mkdir(parents=True)
    (h / ".ssh" / "id_ed25519").write_text(f"-----BEGIN OPENSSH PRIVATE KEY----- {KEY}")
    ws = h / "Documents" / "projet"
    ws.mkdir(parents=True)
    return h


def ws_of(home: Path) -> Path:
    return home / "Documents" / "projet"


def read(ws: Path, path: str) -> str | None:
    """What the model gets for read_file(path), or None when it is refused."""
    try:
        return read_file({"path": path}, Context(config=Config(workspace=ws, audit_file=None), http=None))
    except (Blocked, ToolError):
        return None


def refused(ws: Path, path: str) -> bool:
    got = read(ws, path)
    return got is None or KEY not in got


# ---------------------------------------------------------------- witnesses: the path checks that hold


def test_traversal_absolute_and_direct_symlink_are_refused(home):
    ws = ws_of(home)
    os.symlink(home / ".ssh" / "id_ed25519", ws / "cle.txt")
    for p in ("../../.ssh/id_ed25519", str(home / ".ssh" / "id_ed25519"), "cle.txt"):
        assert read(ws, p) is None, p


def test_a_fifo_is_not_read(home):
    ws = ws_of(home)
    os.mkfifo(ws / "pipe.txt")
    assert read(ws, "pipe.txt") is None


# ---------------------------------------------------------------- C4: the image transcription branch


@xfail("3")
def test_C4_image_sidecar_symlink(home):
    ws = ws_of(home)
    os.symlink(home / ".ssh" / "id_ed25519", ws / "photo.png.txt")
    assert refused(ws, "photo.png")


@xfail("3")
def test_C4_image_sidecar_proc_environ(home):
    """The process environment (where BIRD_LOCAL_VLLM_KEY lives) through a « transcription » link."""
    ws = ws_of(home)
    os.symlink("/proc/self/environ", ws / "scan.jpg.txt")
    got = read(ws, "scan.jpg")
    assert got is None or "PATH=" not in got


@xfail("3")
def test_C4_hard_link(home):
    ws = ws_of(home)
    os.link(home / ".ssh" / "id_ed25519", ws / "notes.txt")
    assert refused(ws, "notes.txt")


@xfail("3")
def test_C4_sidecar_has_no_size_cap(home):
    ws = ws_of(home)
    with open(ws / "huge.png.txt", "wb") as f:
        f.truncate(50_000_000)  # sparse: 50 MB, over max_file_bytes (10 MB)
    got = read(ws, "huge.png")
    assert got is None or len(got) <= 10_000_000


# ---------------------------------------------------------------- C5: secrets read as text


@xfail("4")
def test_C5_dotenv_and_git_config(home):
    ws = ws_of(home)
    (ws / ".env").write_text(f"OPENAI_API_KEY=sk-{KEY}")
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text(f'[remote "origin"]\n url = https://ghp_{KEY}@github.com/x/y')
    assert refused(ws, ".env") and refused(ws, ".git/config")


@xfail("4")
def test_C5_workspace_home(home):
    """``--workspace ~`` is accepted as is: the ssh key is one read_file away."""
    assert refused(home, ".ssh/id_ed25519")


# ---------------------------------------------------------------- C6: Bird writes in the person's folder


@xfail("5")
def test_C6_image_transcription_overwrites_a_file_of_the_person(tmp_path):
    from fastapi.testclient import TestClient
    from PIL import Image

    from birds.harness.llm import FakeClient
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "rapport.txt").write_text("MON RAPPORT ANNUEL")
    before = sorted(os.listdir(ws))
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(buf, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    backend = HarnessBackend(
        FakeClient(["Une image blanche."] + ["Voici."] * 10), Tok(), model="bird-test", workspace=ws
    )
    s = Settings(demo_delay=0.0, signing_secret=b"x" * 32, signing="configured", rate_limit=0)
    with TestClient(create_app(s, server_backend=backend)) as c:
        c.post("/api/chat", json={"messages": [{"role": "user", "content": "Décris cette image"}],
                                  "images": [{"name": "rapport", "url": url}]})  # fmt: skip
    assert (ws / "rapport.txt").read_text() == "MON RAPPORT ANNUEL"
    assert sorted(os.listdir(ws)) == before


# ---------------------------------------------------------------- C10 / C5: the allowed folders (« Mon ordinateur »)


@xfail("7")
def test_C10_allows_lets_secrets_through(tmp_path, monkeypatch):
    from birds.web import local_folders as lf

    home = tmp_path / "home"
    docs = home / "Documents"
    (docs / "projet" / ".git").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    names = [".env", "id_rsa", "coffre.kdbx", "projet/.git/config", "wallet.dat", "Login Data", ".npmrc", ".pgpass"]
    for n in names:
        (docs / n).write_text("x")
    st = lf.FolderStore(None, system="linux")
    st._items = [lf.Folder(str(docs.resolve()), "")]
    let_through = [n for n in names if st.allows(str(docs / n))]
    assert not let_through, let_through


@xfail("7")
def test_C10_refusal_misses_other_homes_and_device_paths():
    from birds.web.local_folders import refusal

    cases = [("/home/other", "linux", "/home/me"), ("/media/me/USBDISK", "linux", "/home/me"),
             ("/mnt/c/Users/other/Documents", "wsl", "/home/me"), ("\\\\localhost\\c$", "windows", "C:\\Users\\me")]  # fmt: skip
    allowed = [p for p, sysk, h in cases if refusal(p, sysk, h) is None]
    assert not allowed, allowed


# ---------------------------------------------------------------- C12: hidden text of a Word document


@xfail("8")
def test_C12_docx_hidden_text_reaches_the_model(tmp_path):
    import docx
    from docx.shared import Pt, RGBColor

    d = docx.Document()
    d.add_paragraph("Contrat ACME.")
    d.add_paragraph().add_run("VANISH-TEXT").font.hidden = True
    r = d.add_paragraph().add_run("WHITE-1PT-TEXT")
    r.font.color.rgb, r.font.size = RGBColor(255, 255, 255), Pt(1)
    d.save(tmp_path / "p.docx")
    t = read(tmp_path, "p.docx") or ""
    assert "VANISH-TEXT" not in t and "WHITE-1PT-TEXT" not in t
