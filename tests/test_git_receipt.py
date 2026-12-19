"""The requested Git deliverable must survive transfer to a fresh checkout."""

import json
import os
import subprocess
import sys

import pytest

from birds import standalone

BRANCH_TASK = "Please work on this in a new branch from main and commit everything when you are done."


@pytest.mark.parametrize("task", [BRANCH_TASK, "Fix it and commit your changes.", "Corrige et crée un commit."])
def test_explicit_git_delivery(task):
    assert standalone.commit_requested(task)


@pytest.mark.parametrize(
    "task",
    [
        "Fix this bug and run the tests.",
        "Explain how to commit your changes.",
        "Fix the problem but do not commit your changes.",
        "Don't commit anything.",
        "Corrige sans créer de commit.",
        "Pas de commit.",
        "Show the last commit.",
        "Draft a commit message.",
        "Create a commit message.",
        "Fix this and commit your changes. Do not commit after all.",
    ],
)
def test_no_incidental_git_delivery(task):
    assert not standalone.commit_requested(task)


def test_git_receipt_observes_without_staging_or_committing(tmp_path):
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CEILING_DIRECTORIES": str(tmp_path.parent)}

    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=tmp_path, env=env, text=True, capture_output=True, timeout=10, check=True,
        ).stdout.strip()

    def receipt(**args):
        reply = subprocess.run(
            [sys.executable, "-IB", "-c", standalone.WORKER],
            input=json.dumps(["git_receipt", args]), text=True, cwd=tmp_path, env=env,
            capture_output=True, timeout=10, check=True,
        )
        return json.loads(reply.stdout)

    assert receipt()["status"] == "unknown"
    git("init", "-b", "main")
    git("commit", "--allow-empty", "-m", "Base")
    base = git("rev-parse", "HEAD")
    result = receipt()
    assert result["status"] == "clean"
    assert result["oid"] == base
    assert result["branch"] == "main"

    git("checkout", "-b", "feature")
    git("commit", "--allow-empty", "-m", "Empty")
    assert receipt(base=base)["changed"] is False
    assert receipt(base="not a hash")["status"] == "unknown"
    empty = git("rev-parse", "HEAD")
    (tmp_path / "result.txt").write_text("delivered\n", encoding="utf-8")
    assert receipt()["status"] == "dirty"
    assert git("status", "--porcelain") == "?? result.txt"
    git("add", "--", "result.txt")
    assert receipt()["status"] == "dirty"
    assert git("rev-parse", "HEAD") == empty
    git("commit", "-m", "Deliver")
    result = receipt(base=base)
    assert result["changed"] is True
    assert result["status"] == "clean"
    assert result["oid"] == git("rev-parse", "HEAD") != base
    assert result["branch"] == "feature"
    (tmp_path / "result.txt").write_text("draft\n", encoding="utf-8")
    assert receipt()["status"] == "dirty"
    assert git("diff", "--cached", "--name-only") == ""
    assert git("rev-parse", "HEAD") == result["oid"]


def test_empty_delivery_gets_one_retry_and_no_success_claim(monkeypatch):
    messages = []
    observed = []

    def rpc(self, name, args):
        if name == "head":
            return {"head": "a"}
        assert name == "git_receipt"
        observed.append(name)
        return {"head": "a", "status": "clean", "oid": "1" * 40, "branch": "main"}

    def send(payload, timeout):
        messages.append(json.dumps(payload["messages"]))
        return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    result = standalone.session(BRANCH_TASK, model="test", effort="default", transport=send, prefix=[])
    assert len(observed) >= 2
    assert len(messages) == 2
    assert "commit" in messages[1].lower()
    assert result["outstanding"] and result["answer"] == result["outstanding"]

@pytest.mark.parametrize("branch,dirty,expected", [
    ("main", False, "separate branch"), ("topic", True, "outside the commit"), ("topic", False, ""),
])
def test_final_receipt_requires_branch_and_clean_tree(monkeypatch, branch, dirty, expected):
    def rpc(self, name, args):
        if name == "head":
            return {"head": "a"}
        assert name == "git_receipt"
        if not args:
            return {"head": "a", "status": "clean", "oid": "1" * 40, "branch": "main"}
        assert args == {"base": "1" * 40}
        return {"head": "a", "status": "dirty" if dirty else "clean", "changed": True,
                "oid": "2" * 40, "branch": branch}

    def send(payload, timeout):
        return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    result = standalone.session(BRANCH_TASK, model="test", effort="default", transport=send, prefix=[])
    if expected:
        assert expected in result["outstanding"]
    else:
        assert not result["outstanding"]
        assert result["answer"] == "Done."
