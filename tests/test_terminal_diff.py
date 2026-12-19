"""Local export review against a disposable Git worktree. No credentials or external calls."""

import os
import shutil
import socket
import subprocess
from unittest.mock import Mock

import pytest

from birds import terminal

pytestmark = pytest.mark.skipif(os.name != "posix", reason="safe openat support required")


@pytest.fixture
def project(tmp_path, monkeypatch):
    folder = tmp_path / "bird-output-example"
    folder.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("BIRD_API_KEY", raising=False)
    monkeypatch.setattr(terminal, "_docker", lambda *_: pytest.fail("Docker must not be used"))
    monkeypatch.setattr(terminal.standalone, "main", lambda *_: pytest.fail("model must not be used"))
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("network must not be used"))
    return folder


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.mark.skipif(not shutil.which("git", path=os.defpath), reason="local Git required")
def test_git_diff_real_worktree_unchanged_and_no_external_filters(project, monkeypatch, capsys):
    root = project.parent

    def git(*args):
        env = {"HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1", "PATH": os.defpath}
        subprocess.run(["git", *args], env=env, check=True, capture_output=True, timeout=5)

    git("init", "--quiet")
    _write(root / "src/main.py", "print(1)\n")
    _write(root / "stay.md", "same\n")
    _write(root / "absent.md", "must never be treated as deleted\n")
    git("add", "src/main.py", "stay.md", "absent.md")
    git("config", "diff.external", "/missing/no-external-diff")
    index = (root / ".git/index").read_bytes()
    _write(project / "src/main.py", "print(2)\n")
    _write(project / "stay.md", "same\n")
    _write(project / "new data/café.txt", "added content\n")
    monkeypatch.setenv("GIT_EXTERNAL_DIFF", "/missing/no-external-diff")
    monkeypatch.setenv("GIT_DIR", str(root / ".git"))
    monkeypatch.setenv("HF_TOKEN", "private-credential")
    spy = Mock(wraps=subprocess.run)
    monkeypatch.setattr(subprocess, "run", spy)
    assert terminal.main(["diff", project.name]) == 1
    summary = capsys.readouterr().out
    assert "1 added, 1 modified, 1 identical" in summary
    assert "src/main.py" in summary and "new data/café.txt" in summary and "stay.md" in summary
    assert "print(" not in summary and "added content" not in summary and "absent.md" not in summary
    spy.assert_not_called()
    assert terminal.main(["diff", str(project), "--patch"]) == 1
    patch = capsys.readouterr().out
    assert "-print(1)" in patch and "+print(2)" in patch and "+added content" in patch
    assert "absent.md" not in patch and "private-credential" not in patch and "\033" not in patch
    assert spy.call_count == 2
    for call in spy.call_args_list:
        assert {"--no-index", "--no-ext-diff", "--no-textconv", "--no-color"} <= set(call.args[0])
        assert not {"HF_TOKEN", "GIT_EXTERNAL_DIFF", "GIT_DIR"}.intersection(call.kwargs["env"])
        assert not call.kwargs.get("shell")
    assert (root / ".git/index").read_bytes() == index
    assert (root / "src/main.py").read_text() == "print(1)\n"
    assert (project / "src/main.py").read_text() == "print(2)\n"
    assert not (root / "new data").exists()


def test_identical_export_does_not_infer_deleted_sources(project, capsys):
    _write(project.parent / "untouched.md", "original")
    _write(project.parent / "a.txt", "same")
    _write(project / "a.txt", "same")
    assert terminal.main(["diff", "./" + project.name, "--patch"]) == 0
    summary = capsys.readouterr().out
    assert "0 added, 0 modified, 1 identical" in summary and "untouched" not in summary


@pytest.mark.parametrize("kind", ["file", "parent", "export", "hardlink", "fifo", "root"])
def test_review_does_not_follow_links_or_special_files(project, capsys, kind):
    root = project.parent
    _write(root / "private.txt", "private material")
    _write(project / "src/app.py", "safe")
    if kind == "file":
        (root / "src").mkdir()
        (root / "src/app.py").symlink_to(root / "private.txt")
    elif kind == "parent":
        (root / "src").symlink_to(root, target_is_directory=True)
    elif kind == "export":
        (project / "link").symlink_to(root / "private.txt")
    elif kind == "hardlink":
        os.link(root / "private.txt", project / "alias.txt")
    elif kind == "fifo":
        os.mkfifo(project / "pipe")
    else:
        alias = root / "bird-output-alias"
        alias.symlink_to(project, target_is_directory=True)
        project = alias
    assert terminal.main(["diff", project.name, "--patch"]) == 2
    output = capsys.readouterr()
    assert not output.out and "private material" not in output.err


@pytest.mark.parametrize("name", [".", "../bird-output-example", "elsewhere", "bird-output-empty"])
def test_rejects_non_export_paths_or_empty_directory(project, capsys, name):
    (project.parent / "bird-output-empty").mkdir()
    assert terminal.main(["diff", name]) == 2
    assert not capsys.readouterr().out


@pytest.mark.parametrize("name", [".env", ".git/config", "private.pem", "a\nline.txt", "bird-output-nested/a.txt"])
def test_rejects_hidden_sensitive_or_unprintable_paths(project, name, capsys):
    _write(project / name, "PRIVATE")
    assert terminal.main(["diff", str(project)]) == 2
    assert not capsys.readouterr().out


def test_patch_omits_suspicious_content_in_either_version(project, monkeypatch, capsys):
    (project / "binary.dat").write_bytes(b"\xff\xfe")
    _write(project / "text.txt", "value\033[31m")
    _write(project.parent / "source.py", "password = 'PRIVATE'")
    _write(project / "source.py", "safe")
    monkeypatch.setattr(subprocess, "run", lambda *_: pytest.fail("Git should be skipped"))
    assert terminal.main(["diff", "--patch", project.name]) == 1
    text = capsys.readouterr().out
    assert text.count("omitted") == 3 and "PRIVATE" not in text and "\033" not in text


def test_git_error_does_not_echo_command_or_content(project, monkeypatch, capsys):
    _write(project / "fresh.txt", "PRIVATE")
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=FileNotFoundError("PRIVATE")))
    assert terminal.main(["diff", "--patch", project.name]) == 2
    output = capsys.readouterr()
    assert "Git patch unavailable" in output.err and "PRIVATE" not in output.err + output.out


def test_file_and_byte_caps_apply_without_output(project, monkeypatch, capsys):
    _write(project / "a", "123")
    _write(project / "b", "456")
    monkeypatch.setattr(terminal, "MAX_BYTES", 5)
    assert terminal.main(["diff", project.name]) == 2
    monkeypatch.setattr(terminal, "MAX_BYTES", 6)
    monkeypatch.setattr(terminal, "MAX_FILES", 1)
    assert terminal.main(["diff", project.name]) == 2
    assert not capsys.readouterr().out
