"""Git scope is evaluated on actual committed blobs, independently of model claims."""

import os
import subprocess

import pytest

from birds import standalone


@pytest.mark.parametrize(("task", "expected"), [
    ("Update only src/Time.py and commit your changes.", {"path": "src/Time.py", "only": True}),
    ('Crée le fichier "sortie" contenant "prêt" et crée un commit.',
     {"path": "sortie", "only": False, "contains": "prêt"}),
    ("Please create the file `./doc/My report.md` containing `Done`. Commit it.",
     {"path": "doc/My report.md", "only": False, "contains": "Done"}),
    ("Modifie uniquement tests/essai.py puis crée un commit.", {"path": "tests/essai.py", "only": True}),
    ("Modify the file Makefile and commit.", {"path": "Makefile", "only": False}),
])
def test_direct_file_contract(task, expected):
    assert standalone.git_target(task) == expected


@pytest.mark.parametrize("task", [
    "Explain how to update a.py and commit.",
    "Update a.py and b.py and commit.",
    "Update a.py or b.py and commit.",
    "Create a chart containing sales and commit.",
    "Update the docs about a.py and commit.",
    "Create a.py if it does not exist and commit.",
    "Update only a.py but do not commit.",
    "Fix it. Commit your changes.",
    "Update ../a.py and commit.",
    "Update https://example.com and commit.",
    "Create a directory named src/test.py and commit.",
    "Update a.py and commit. Actually change b.py instead.",
    "Rename old.md to new.md and commit.",
    "Delete old.md and commit.",
])
def test_ambiguous_or_different_obligation(task):
    assert standalone.git_target(task) is None


@pytest.mark.parametrize("contract", [
    {"path": "src/../other"}, {"path": ""}, {"path": "/tmp/x"}, {"path": "C:/file"},
    {"path": "a\nb"}, {"path": ".git/index"}, {"path": "x", "only": "0"},
    {"path": "x", "contains": ""}, {"path": "x", "push": True}, {"path": "x", "contains": "é" * 2049},
])
def test_reject_invalid_contract_before_worker_start(contract):
    with pytest.raises(ValueError):
        standalone.session("Make a commit.", model="fixture", effort="default", prefix=["unused"],
                           transport=None, git_contract=contract)


def test_contract_is_not_permission():
    with pytest.raises(ValueError):
        standalone.session("Do not commit.", model="fixture", effort="default", prefix=["unused"],
                           transport=None, git_contract={"path": "file.txt"})


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            text=True, capture_output=True, timeout=10, check=True,
        ).stdout.strip()

    git("init", "--quiet", "-b", "main")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("before\n", encoding="utf-8")
    git("add", "--", "src/app.py")
    git("commit", "-m", "Base")
    return tmp_path, git


@pytest.mark.parametrize(("case", "notice"), [
    ("valid", ""),
    ("same_name", "regular file"),
    ("permission", "regular file"),
    ("link", "regular file"),
    ("removed", "regular file"),
    ("extra", "additional paths"),
    ("missing_text", "required literal"),
    ("large", "Cannot verify"),
    ("reverted_target", "regular file"),
    ("binary_name", "additional paths"),
])
def test_delivery_uses_final_committed_blobs(checkout, case, notice):
    root, git = checkout
    target = root / "src" / "app.py"
    calls = []

    def send(payload, timeout):
        if not calls:
            if case == "same_name":
                (root / "app.py").write_text("ready")
            elif case == "permission":
                target.chmod(0o755)
            elif case == "link":
                target.unlink()
                target.symlink_to("ready")
            elif case == "removed":
                target.unlink()
            else:
                target.write_text({"missing_text": "wrong", "large": "ready" * 210000}.get(case, "ready"))
                if case == "extra":
                    (root / "unrelated.txt").write_text("PRIVATE")
                if case == "binary_name":
                    (root / "odd\n\tPRIVATE").write_text("ready")
            git("add", "-A")
            git("commit", "-m", "Candidate")
            if case == "reverted_target":
                target.write_text("before\n")
                (root / "other").write_text("unrelated")
                git("add", "-A")
                git("commit", "-m", "Revert file only")
        calls.append(git("rev-parse", "HEAD"))
        return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}

    result = standalone.session("Update only src/app.py containing `ready` and commit.", model="fixture",
                                effort="default", transport=send, prefix=[])
    if notice:
        assert notice in result["outstanding"] == result["answer"]
        assert "PRIVATE" not in result["answer"]
        assert len(calls) == 2
    else:
        assert result["answer"] == "Done."
        assert not result["outstanding"]
        assert len(calls) == 1
    assert len(set(calls)) == 1 and calls[0] == git("rev-parse", "HEAD")
    assert not git("status", "--porcelain")


@pytest.mark.parametrize(("path", "only", "other", "accepted"), [
    ("a[1].txt", True, None, True),
    ("a[1].txt", True, "a1.txt", False),
    ("Résumé du jour", False, "notes", True),
    ("--help", True, None, True),
    (":(glob)**", True, "notes", False),
])
def test_explicit_contract_uses_literal_paths(checkout, path, only, other, accepted):
    root, git = checkout

    def send(payload, timeout):
        if not (root / path).exists():
            (root / path).write_text("café", encoding="utf-8")
            if other:
                (root / other).write_text("trace")
            git("add", "-A")
            git("commit", "-m", "Fixture")
        return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}

    result = standalone.session("Apply the agreed change. Commit your changes.", model="fixture", effort="default",
                                transport=send, prefix=[], git_contract={"path": path, "only": only, "contains": "café"})
    assert bool(result["outstanding"]) is not accepted


def test_exclusive_target_cannot_replace_directory_contents(checkout):
    root, git = checkout

    def send(payload, timeout):
        folder = root / "src"
        if folder.is_dir():
            (folder / "app.py").unlink()
            folder.rmdir()
            folder.write_text("replacement")
            git("add", "-A")
            git("commit", "-m", "Replace a directory")
        return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}

    result = standalone.session("Modify only the file src and commit.", model="fixture",
                                effort="default", transport=send, prefix=[])
    assert "additional paths" in result["outstanding"]
