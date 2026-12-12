"""The project's files between Bird's git and a machine's working copy (birds/envs/sync.py, docs/ATELIER.md
« Synchronisation »). The machine's half runs here for real (the same shell code a runner session gets, in a
folder of its own); the server's half against a real repository. The runner itself is exercised in
tests/test_workshop_workspace.py."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from birds.canvas import gitrepo
from birds.envs import sync

pytestmark = pytest.mark.skipif(shutil.which("python3") is None, reason="the machine's half needs python3")


class Machine:
    """A session folder and the runner's answer to a command run in it (exit code, streams, top-level files)."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def put(self, name: str, data: bytes) -> None:
        (self.root / name).write_bytes(data)

    def run(self, code: str) -> dict:
        p = subprocess.run(["sh", "-c", code], cwd=self.root, capture_output=True, text=True, timeout=60)
        files = [{"name": f.name, "bytes": f.stat().st_size} for f in self.root.iterdir() if f.is_file()]
        return {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr, "files": files}

    def project(self) -> dict[str, bytes]:
        base = self.root / sync.PROJECT
        return {str(f.relative_to(base)): f.read_bytes() for f in sorted(base.rglob("*")) if f.is_file()
                and "node_modules" not in f.parts}  # fmt: skip


class Copy:
    """The server's side of one machine's copy: what ``birds/workshop/workspace.py`` does, without the runner."""

    def __init__(self, repo: gitrepo.Repo, machine: Machine, name: str = "m1"):
        self.repo, self.m, self.name, self.state = repo, machine, name, sync.new_state()

    def command(self, command: str, harvest: bool = True) -> tuple[dict, sync.Accepted | None, sync.Push | None]:
        for attempt in (0, 1):
            head = self.repo.ref()
            push = sync.plan_push(self.repo, self.state, head, self.name)
            if push is not None:
                self.m.put(sync.PUSH_NAME, push.data)
            got = self.m.run(sync.shell(command, push=push, mark=push.mark if push else self.state["mark"],
                                        harvest=harvest))  # fmt: skip
            if sync.stale(got) and attempt == 0:
                self.state = sync.new_state()
                continue
            break
        assert not sync.failed(got), got["stderr"]
        if push is not None:
            self.state.update(machine=self.name, mark=push.mark, commit=push.head, pending="", resend=[])
        acc = None
        if harvest and sync.harvested(got):
            meta = json.loads((self.m.root / sync.HARVEST_JSON).read_bytes())
            data = (self.m.root / sync.HARVEST_ZIP).read_bytes()
            acc = sync.accept(self.repo, meta, data, base=self.state["commit"] or None, message=f"Commande : `{command}`")
            self.state["pending"] = acc.id
            if acc.sha:
                self.state["commit"] = acc.sha
            self.state["resend"] = sorted(set(self.state["resend"]) | set(acc.resend))
        return got, acc, push


def files_of(repo: gitrepo.Repo) -> dict:
    """The head's files with their modes (to commit them again unchanged but for the test's edit)."""
    tree = repo.read_tree(repo.commit_of(repo.ref()).tree)
    return {p: (m, repo.get(s)[1]) for p, (m, s) in tree.items()}


@pytest.fixture
def repo(tmp_path):
    r = gitrepo.Repo.init(tmp_path / "repo.git")
    r.commit({"main.py": b"print('bonjour')\n", "data/a.csv": b"x\n1\n2\n", "run.sh": (gitrepo.MODE_EXEC, b"echo ok\n")},
             "Importe")  # fmt: skip
    return r


@pytest.fixture
def copy(repo, tmp_path):
    return Copy(repo, Machine(tmp_path / "session"))


def test_the_first_command_gets_the_whole_project_then_only_what_changed(copy, repo):
    got, acc, push = copy.command("python3 main.py")
    assert got["exit_code"] == 0 and got["stdout"].strip() == "bonjour" and acc is None
    assert push.full and push.files == 3 and copy.m.project() == {"main.py": b"print('bonjour')\n",
                                                                   "data/a.csv": b"x\n1\n2\n", "run.sh": b"echo ok\n"}
    assert os.access(copy.m.root / "project/run.sh", os.X_OK)  # the mode travels
    # nothing changed in git: no push at all, the copy's label is only checked
    got, _, push = copy.command("sh run.sh")
    assert push is None and got["stdout"].strip() == "ok"
    # one file changed and one removed in git: only those
    files = files_of(repo)
    files["main.py"] = b"print('salut')\n"
    files.pop("data/a.csv")
    repo.commit(files, "Change")
    got, _, push = copy.command("python3 main.py; ls data 2>&1 | head -1")
    assert not push.full and push.files == 1 and push.removed == 1 and len(push.data) < 600
    assert got["stdout"].splitlines()[0] == "salut" and "data/a.csv" not in copy.m.project()


def test_what_a_command_writes_comes_back_as_one_commit(copy, repo):
    before = repo.ref()
    got, acc, _ = copy.command("echo 42 > out.txt && mkdir -p src && printf 'x' > src/new.py && rm data/a.csv && "
                               "printf 'print(1)\\n' > main.py")  # fmt: skip
    assert got["exit_code"] == 0 and acc.sha and acc.sha != before
    assert acc.changed == ["main.py", "out.txt", "src/new.py"] and acc.removed == ["data/a.csv"]
    c = repo.commit_of(acc.sha)
    assert c.parents == [before] and c.subject.startswith("Commande : `echo 42") and "Bird · commande" in c.author
    assert repo.files_at(None)["out.txt"] == b"42\n" and "data/a.csv" not in repo.files_at(None)
    # the next command acknowledges it: nothing is harvested twice
    got, acc2, push = copy.command("cat out.txt")
    assert push is not None and not push.full and push.files == 0 and acc2 is None and got["stdout"] == "42\n"
    assert "Fichiers du projet enregistrés par la commande (4)" in acc.note("fr") and acc.sha[:7] in acc.note("en")


def test_ignored_folders_links_and_large_files_stay_on_the_machine(copy, repo):
    files = files_of(repo)
    files[".gitignore"] = b"secret/\n*.tmpdata\n"
    repo.commit(files, "Ignore")
    big = "python3 -c \"open('big.bin','wb').write(b'0' * " + str(gitrepo.MAX_FILE_BYTES + 1) + ")\""
    got, acc, _ = copy.command("mkdir -p node_modules/x .venv/bin dist secret && echo a > node_modules/x/i.js && "
                               "echo b > .venv/bin/p && echo c > dist/app.js && echo d > secret/k && echo e > f.tmpdata && "
                               "ln -s main.py link.py && echo f > kept.txt && " + big)  # fmt: skip
    assert got["exit_code"] == 0 and acc.changed == ["kept.txt"]
    why = {s["path"]: s["why"] for s in acc.skipped}
    assert why == {"link.py": "link", "big.bin": "large"}
    tree = repo.files_at(None)
    assert not any(p.startswith(("node_modules", ".venv", "dist", "secret")) or p.endswith(".tmpdata") for p in tree)
    assert "Sur la machine seulement (non enregistrés) : big.bin (trop gros pour l'historique), link.py (lien)" in acc.note("fr")
    assert "link.py (link)" in acc.note("en")


def test_a_copy_that_is_not_the_expected_one_is_sent_again_whole(copy):
    copy.command("true")
    got = copy.m.run(sync.check_line("someone-else"))
    assert sync.stale(got) and got["exit_code"] == sync.STALE_CODE
    (copy.m.root / ".bird/head").write_text("tampered")
    got, _, push = copy.command("cat main.py")  # stale once (97), then the whole project
    assert push.full and got["stdout"] == "print('bonjour')\n"


def test_git_wins_a_conflict_and_the_machines_version_goes_to_a_side_branch(copy, repo):
    copy.command("true")
    copy.command("echo machine > main.py", harvest=False)  # written on the machine, not taken yet
    files = files_of(repo)
    files["main.py"] = b"print('git')\n"
    repo.commit(files, "Edit by the model")
    got, acc, push = copy.command("cat main.py")
    assert got["stdout"] == "print('git')\n"  # the push replaced it: git's version stands
    assert acc.conflicts == ["main.py"] and acc.branch == "bird/machine/1" and acc.sha is None
    side = next(b for b in repo.branches() if b["name"] == "bird/machine/1")
    assert repo.files_at(side["head"])["main.py"] == b"machine\n"
    assert "branche bird/machine/1" in acc.note("fr")


def test_a_person_commit_during_a_command_keeps_gits_version(copy, repo):
    copy.command("true")
    base = repo.ref()
    files = files_of(repo)
    files["data/a.csv"] = b"x\n9\n"
    repo.commit(files, "Person")  # meanwhile, on the server
    meta = {"v": 1, "id": "abcd1234", "mark": "", "removed": [], "skipped": [], "conflicts": [],
            "changed": [{"path": "data/a.csv", "sha": gitrepo.object_sha("blob", b"machine\n"), "mode": "100644", "bytes": 8},
                        {"path": "new.txt", "sha": gitrepo.object_sha("blob", b"n\n"), "mode": "100644", "bytes": 2}]}  # fmt: skip
    import io

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("f/data/a.csv", b"machine\n")
        z.writestr("f/new.txt", b"n\n")
    acc = sync.accept(repo, meta, buf.getvalue(), base=base, message="Commande : `x`")
    assert acc.changed == ["new.txt"] and acc.conflicts == ["data/a.csv"] and acc.resend == ["data/a.csv"]
    assert repo.files_at(None)["data/a.csv"] == b"x\n9\n" and repo.files_at(None)["new.txt"] == b"n\n"


def test_the_server_trusts_nothing_the_machine_sends(repo):
    import io

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p, d in (("../escape", b"x"), (".git/config", b"x"), ("ok.txt", b"ok"), ("lie.txt", b"real"),
                     ("node_modules/a.js", b"x")):  # fmt: skip
            z.writestr("f/" + p, d)
    rows = [{"path": p, "sha": gitrepo.object_sha("blob", d), "mode": "100644"} for p, d in
            (("../escape", b"x"), (".git/config", b"x"), ("ok.txt", b"ok"), ("node_modules/a.js", b"x"))]  # fmt: skip
    rows.append({"path": "lie.txt", "sha": gitrepo.object_sha("blob", b"claimed"), "mode": "100644"})
    acc = sync.accept(repo, {"v": 1, "id": "x", "changed": rows, "removed": ["../../etc/passwd", "main.py"]},
                      buf.getvalue(), base=repo.ref(), message="m")  # fmt: skip
    tree = repo.files_at(None)
    assert acc.changed == ["ok.txt"] and acc.removed == ["main.py"] and "lie.txt" not in tree
    assert {"path": "lie.txt", "why": "unreadable"} in acc.skipped and not any(p.startswith((".git", "..")) for p in tree)
    with pytest.raises(gitrepo.GitError):
        sync.accept(repo, {"v": 2}, b"", base=None, message="m")
    with pytest.raises(gitrepo.GitError):
        sync.accept(repo, {"v": 1, "changed": []}, b"not a zip", base=None, message="m")


def test_the_machines_own_failure_is_said_and_its_lines_never_reach_the_model(copy):
    copy.command("true")
    copy.m.put(sync.PUSH_NAME, b"not a zip")
    st = dict(copy.state, mark=copy.state["mark"])
    push = sync.Push(b"not a zip", "m-x", "", False, 0, 0, 0)
    got = copy.m.run(sync.shell("echo never", push=push, mark=st["mark"]))
    assert got["exit_code"] == sync.FAILED_CODE and sync.failed(got) and "never" not in got["stdout"]
    assert sync.clean_output(got["stderr"]).strip() == "" or sync.FAILED_MARK not in sync.clean_output(got["stderr"])


def test_files_dated_before_1980_come_back_and_a_failed_harvest_is_said(copy, repo):
    # seen live 12/12/2026: « bird-new » copies a starter with its dates (1970); a ZIP cannot hold them, and the whole
    # harvest failed in silence, for that command and every later one
    copy.command("true")
    got, acc, _ = copy.command("mkdir -p app && echo '<div id=root>' > app/index.html && touch -d @0 app/index.html")
    assert got["exit_code"] == 0 and acc is not None and acc.changed == ["app/index.html"]
    assert repo.files_at(None)["app/index.html"] == b"<div id=root>\n" and not sync.harvest_failed(got)
    # a harvest that fails after the command: the command's exit code stays its own, the failure is said, and its
    # line never reaches the model
    (copy.m.root / ".bird/manifest.json").write_text("[]")  # a manifest the machine cannot use
    got = copy.m.run(sync.shell("echo done > b.txt; exit 3", push=None, mark=copy.state["mark"]))
    assert got["exit_code"] == 3 and "AttributeError" in sync.harvest_failed(got) and not sync.failed(got)
    assert sync.FAILED_MARK not in sync.clean_output(got["stderr"])


def test_a_push_too_large_for_one_transfer_is_refused(repo, monkeypatch):
    monkeypatch.setattr(sync, "MAX_PUSH", 50)
    with pytest.raises(gitrepo.GitError):
        sync.plan_push(repo, None, repo.ref(), "m")


def test_the_ignore_rules():
    assert sync.ignored("node_modules/a/b.js") and sync.ignored("src/__pycache__/x.pyc") and sync.ignored("a.log")
    assert sync.ignored("build/x", ["build/"]) and sync.ignored("x.tmpdata", ["*.tmpdata"])
    assert not sync.ignored("src/app.py") and not sync.ignored("docs/building.md")
    assert sync.gitignore({".gitignore": b"# c\nsecret/\n!keep\n\n*.bak\n"}) == ["secret/", "*.bak"]


def test_explicit_harvest_distinguishes_a_clean_turn_from_a_lost_copy(copy):
    copy.command("true")
    command = sync.harvest_only(copy.state["mark"])
    clean = copy.m.run(command)
    assert clean["exit_code"] == 0 and clean["stdout"].strip() == sync.CLEAN_MARK
    assert not sync.harvested(clean)
    assert sync.stale(copy.m.run(sync.harvest_only("other-copy")))
    (copy.m.root / ".bird/manifest.json").unlink()
    assert sync.failed(copy.m.run(command))


def test_a_scan_stopped_by_its_limit_never_removes_unvisited_tracked_files(copy, repo):
    copy.command("true")
    # Exercise the same cutoff on the first two files, without writing 5001 files in the test.
    command = sync.harvest_only(copy.state["mark"]).replace("if seen > 5000:", "if seen > 2:")
    before = repo.ref()
    got = copy.m.run(command)
    assert "scan limit" in sync.failed(got) and not sync.harvested(got)
    assert repo.ref() == before and "data/a.csv" in repo.files_at(None)


def test_an_initially_empty_project_also_keeps_a_concurrent_user_edit(tmp_path):
    repo = gitrepo.Repo.init(tmp_path / "empty.git")
    copy = Copy(repo, Machine(tmp_path / "turn"))
    copy.command("echo engine > main.py", harvest=False)
    first, _ = repo.commit({"main.py": b"user\n"}, "User")
    got = copy.m.run(sync.harvest_only(copy.state["mark"]))
    assert sync.harvested(got)
    acc = sync.accept(repo, json.loads((copy.m.root / sync.HARVEST_JSON).read_bytes()),
                      (copy.m.root / sync.HARVEST_ZIP).read_bytes(), base=None, message="Engine")
    assert repo.ref() == first and repo.files_at(None)["main.py"] == b"user\n"
    assert acc.sha is None and acc.conflicts == ["main.py"]
    assert repo.files_at(acc.branch)["main.py"] == b"engine\n"


def test_an_unsaved_file_is_reported_even_when_nothing_else_changed(copy):
    _, acc, _ = copy.command("ln -s main.py link.py")
    assert acc and not acc.sha and acc.skipped == [{"path": "link.py", "why": "link"}]
