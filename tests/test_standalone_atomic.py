"""Exercise the actual Python sandbox worker, including a failed staged write."""
import os
import stat

import pytest

from birds import standalone
from birds.harness.guard import ToolError


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return standalone.Project([], [])


@pytest.mark.parametrize("eol", [b"\r\n", b"\n"])
def test_edit_retains_line_endings_and_mode(project, tmp_path, eol):
    path = tmp_path / "script"
    path.write_bytes(eol.join([b"#!/bin/sh", b"one", b"two", b"three", b""]))
    path.chmod(0o751)
    before = project.rpc("head", {})["head"]
    project.execute("project_edit", {"path": "script", "edits": [
        {"old": "one\ntwo", "new": "four\nfive"}, {"old": "three", "new": "six\nété"},
    ]})
    assert path.read_bytes() == eol.join([b"#!/bin/sh", b"four", b"five", b"six", "été".encode(), b""])
    assert stat.S_IMODE(path.stat().st_mode) == 0o751
    assert project.state["made"] == [project.rpc("head", {})["head"]]
    assert project.state["head"] != before


def test_edit_keeps_unrelated_mixed_newlines(project, tmp_path):
    path = tmp_path / "mixed"
    path.write_bytes(b"one\r\ntwo\nthree\r\n")
    project.execute("project_edit", {"path": "mixed", "edits": [{"old": "two", "new": "TWO"}]})
    assert path.read_bytes() == b"one\r\nTWO\nthree\r\n"


def test_rejects_external_newline_change_and_updates_head(project, tmp_path, monkeypatch):
    path = tmp_path / "target"
    path.write_bytes(b"before\r\n")
    original = project.rpc

    def intervening_write(name, args):
        if name == "project_write":
            path.write_bytes(b"before\n")
        return original(name, args)

    monkeypatch.setattr(project, "rpc", intervening_write)
    with pytest.raises(ToolError, match="file changed"):
        project.execute("project_edit", {"path": "target", "edits": [{"old": "before", "new": "after"}]})
    assert path.read_bytes() == b"before\n"
    assert project.state["head"] == original("head", {})["head"]
    assert project.state["made"] == []


@pytest.mark.parametrize("append", [False, True])
def test_interrupted_write_preserves_original_and_head(project, tmp_path, monkeypatch, append):
    project.execute("project_write", {"path": "file", "content": "original"})
    before = project.state["head"]
    monkeypatch.setattr(standalone, "WORKER", standalone.WORKER.replace(
        "os.fsync(fd)", "raise OSError('simulated flush failure')"
    ))
    with pytest.raises(ToolError, match="simulated flush failure"):
        project.execute("project_write", {"path": "file", "content": "extra", "append": append})
    assert list(tmp_path.iterdir()) == [tmp_path / "file"]
    assert (tmp_path / "file").read_text() == "original"
    assert project.state["head"] == project.rpc("head", {})["head"] == before


def test_append_and_overwrite_preserve_mode(project, tmp_path):
    path = tmp_path / "dir/demo"
    project.execute("project_write", {"path": "dir/demo", "content": "first\r\n", "append": True})
    path.chmod(0o600)
    project.execute("project_write", {"path": "dir/demo", "content": "next", "append": True})
    assert path.read_bytes() == b"first\r\nnext"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    project.execute("project_write", {"path": "dir/demo", "content": "only"})
    assert path.read_bytes() == b"only"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("kind", ["file_link", "dir_link", "hard_link", "fifo"])
def test_write_rejects_links_and_special_files(project, tmp_path, kind):
    original = tmp_path / "dir"
    original.mkdir()
    target = original / "data"
    target.write_text("unchanged")
    link = tmp_path / "alias"
    if kind == "file_link":
        link.symlink_to(target)
    elif kind == "dir_link":
        link.symlink_to(original, target_is_directory=True)
        link = link / "data"
    elif kind == "hard_link":
        link.hardlink_to(target)
    else:
        os.mkfifo(link)
    with pytest.raises(ToolError):
        project.execute("project_write", {"path": str(link.relative_to(tmp_path)), "content": "oops"})
    assert target.read_text() == "unchanged"
    assert link.exists()


def test_rejects_intervening_change_during_staging(project, tmp_path, monkeypatch):
    target = tmp_path / "file"
    target.write_text("old")
    monkeypatch.setattr(standalone, "WORKER", standalone.WORKER.replace(
        "os.fsync(fd)", "P('file').write_text('external change')"
    ))
    with pytest.raises(ToolError, match="file changed"):
        project.execute("project_write", {"path": "file", "content": "oops"})
    assert target.read_text() == "external change"
    assert list(tmp_path.iterdir()) == [target]


def test_competing_appends_do_not_overwrite_one_another(project, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    def append(letter):
        return project.rpc("project_write", {"path": "letters", "content": letter, "append": True})

    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(append, "ABCD"))
    assert sorted((tmp_path / "letters").read_text()) == list("ABCD")


def test_atomic_new_file_cannot_overwrite_concurrent_creation(project, tmp_path, monkeypatch):
    monkeypatch.setattr(standalone, "WORKER", standalone.WORKER.replace(
        "os.fsync(fd)", "P('file').write_text('external change')"
    ))
    with pytest.raises(ToolError):
        project.execute("project_write", {"path": "file", "content": "oops"})
    assert (tmp_path / "file").read_text() == "external change"
    assert list(tmp_path.iterdir()) == [tmp_path / "file"]
