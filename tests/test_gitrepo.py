"""The pure-Python git of the code projects (birds/canvas/gitrepo.py, gitremote.py), checked against the real git
when it is installed: what Bird writes, git reads (fsck, log, clone of a bundle); what git writes (packs with deltas,
bundles, upload-pack answers), Bird reads."""

from __future__ import annotations

import io
import shutil
import subprocess
import zipfile
import zlib

import httpx
import pytest

from birds.canvas import gitremote, gitrepo
from birds.canvas.gitrepo import GitError, Repo

GIT = shutil.which("git")
need_git = pytest.mark.skipif(GIT is None, reason="git is not installed")


def git(*args, cwd=None, input=None) -> bytes:
    env = {"GIT_CONFIG_NOSYSTEM": "1", "HOME": "/nonexistent", "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@e",
           "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@e", "PATH": "/usr/bin:/bin"}  # fmt: skip
    return subprocess.run([GIT, "-c", "protocol.file.allow=always", *args], cwd=cwd, input=input, env=env,
                          check=True, capture_output=True).stdout  # fmt: skip


def make(tmp_path) -> Repo:
    return Repo.init(tmp_path / "r.git")


def test_paths_and_branches_are_checked():
    assert gitrepo.clean_path("src/app.js") == "src/app.js"
    for bad in ("", "/etc/passwd", "../x", "a/../b", ".git/config", "a/.GIT/x", "a\\b", "a//b", "x\0y", "a/", "c:x",
                "a/ b", "dir./x"):  # fmt: skip
        with pytest.raises(GitError):
            gitrepo.clean_path(bad)
    assert gitrepo.clean_branch("feature/login-2") == "feature/login-2"
    for bad in ("", "-x", "a..b", "a.lock", "a/", "a@{1}", "a b", "x" * 120):
        with pytest.raises(GitError):
            gitrepo.clean_branch(bad)
    assert gitrepo.clean_message("  Ajoute\x07 la page\r\n\r\n\r\n\r\ncorps ") == "Ajoute la page\n\ncorps\n"
    with pytest.raises(GitError):
        gitrepo.clean_message(" \n ")


def test_commit_log_changes_patch_restore(tmp_path):
    r = make(tmp_path)
    s1, made = r.commit({"index.html": b"<h1>Bonjour</h1>\n", "src/app.js": b"let a = 1;\n"}, "Premier jet", when=1)
    assert made and r.ref("main") == s1
    s2, made = r.commit({"index.html": b"<h1>Bonjour</h1>\n<p>Tarifs</p>\n", "src/app.js": b"let a = 2;\n",
                         "README.md": b"# Projet\n"}, "Ajoute la section Tarifs\n\nUn paragraphe.", when=2)  # fmt: skip
    same, made = r.commit(r.files_at(), "rien")
    assert not made and same == s2
    log = r.log()
    assert [c.subject for c in log] == ["Ajoute la section Tarifs", "Premier jet"]
    assert log[0].body == "Un paragraphe." and log[0].parents == [s1]
    ch = {c["path"]: c for c in r.changes(s1, s2)}
    assert ch["README.md"]["status"] == "added" and ch["index.html"]["plus"] == 1 and ch["index.html"]["minus"] == 0
    assert ch["src/app.js"] == {"path": "src/app.js", "status": "changed", "plus": 1, "minus": 1, "binary": False}
    text, cut = r.patch(s1, s2, "src/app.js")
    assert not cut and "-let a = 1;" in text and "+let a = 2;" in text and text.startswith("diff --git a/src/app.js")
    s3 = r.restore(s1, "Restaure la version du début")
    assert r.files_at() == r.files_at(s1) and r.log()[0].parents == [s2] and len(r.log()) == 3
    assert r.resolve(s3[:8]) == s3 and r.resolve("main") == s3
    with pytest.raises(GitError):
        r.commit({"x.txt": b"x"}, "m", expect=s1)  # someone committed since: conflict, never a lost commit


def test_branches(tmp_path):
    r = make(tmp_path)
    base, _ = r.commit({"a.txt": b"a\n"}, "a")
    r.create_branch("essai")
    r.set_head("essai")
    r.commit({"a.txt": b"b\n"}, "b")
    assert r.files_at("main") == {"a.txt": b"a\n"} and r.files_at() == {"a.txt": b"b\n"}
    assert [b["name"] for b in r.branches()] == ["essai", "main"]
    with pytest.raises(GitError):
        r.create_branch("essai")
    assert r.ref("main") == base


def test_limits(tmp_path):
    r = make(tmp_path)
    with pytest.raises(GitError) as e:
        r.commit({"big.bin": b"x" * (gitrepo.MAX_FILE_BYTES + 1)}, "m")
    assert e.value.code == "file_too_large"
    with pytest.raises(GitError):
        r.commit({"../escape.txt": b"x"}, "m")
    with pytest.raises(GitError):
        r.commit({f"f{i}.txt": b"" for i in range(gitrepo.MAX_FILES + 1)}, "m")


def test_zip_keeps_modes_and_skips_links(tmp_path):
    r = make(tmp_path)
    r.commit({"run.sh": (gitrepo.MODE_EXEC, b"#!/bin/sh\necho hi\n"), "link": (gitrepo.MODE_LINK, b"run.sh"),
              "a/b.txt": b"b"}, "m")  # fmt: skip
    data, skipped = r.zip(root="Mon projet")
    z = zipfile.ZipFile(io.BytesIO(data))
    assert sorted(z.namelist()) == ["Mon-projet/a/b.txt", "Mon-projet/run.sh"] and skipped == ["link"]
    assert (z.getinfo("Mon-projet/run.sh").external_attr >> 16) & 0o111


@need_git
def test_git_reads_what_bird_writes(tmp_path):
    r = make(tmp_path)
    r.commit({"index.html": b"<p>v1</p>\n", "src/x/y.py": b"print(1)\n"}, "v1")
    r.commit({"index.html": b"<p>v2</p>\n", "src/x/y.py": b"print(2)\n", "bin/t": (gitrepo.MODE_EXEC, b"#!x\n")},
             "v2\n\ncorps")  # fmt: skip
    git("--git-dir", str(r.path), "fsck", "--strict", "--no-dangling")
    assert git("--git-dir", str(r.path), "log", "--format=%s").decode().split() == ["v2", "v1"]
    assert git("--git-dir", str(r.path), "cat-file", "-p", "HEAD:src/x/y.py") == b"print(2)\n"
    bundle = tmp_path / "p.bundle"
    bundle.write_bytes(r.bundle())
    (tmp_path / "v").mkdir()
    git("init", "-q", cwd=tmp_path / "v")
    git("bundle", "verify", str(bundle), cwd=tmp_path / "v")  # exits 1 on a bundle git cannot read
    git("clone", "-q", str(bundle), str(tmp_path / "out"))
    assert (tmp_path / "out" / "index.html").read_bytes() == b"<p>v2</p>\n"
    assert (tmp_path / "out" / "bin" / "t").stat().st_mode & 0o111


@need_git
def test_bird_reads_what_git_writes(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    git("init", "-q", "-b", "main", cwd=src)
    big = "".join(f"ligne {i}\n" for i in range(400))
    (src / "a.txt").write_text(big)
    git("add", ".", cwd=src)
    git("commit", "-q", "-m", "un", cwd=src)
    (src / "a.txt").write_text(big.replace("ligne 200\n", "ligne deux cents\n"))
    (src / "sub").mkdir()
    (src / "sub" / "b.md").write_text("# b\n")
    git("add", ".", cwd=src)
    git("commit", "-q", "-m", "deux", cwd=src)
    git("gc", "-q", "--aggressive", cwd=src)  # deltas (ofs-delta) in the pack
    git("bundle", "create", str(tmp_path / "x.bundle"), "--all", cwd=src)
    refs, head, pack, pre = gitrepo.read_bundle((tmp_path / "x.bundle").read_bytes())
    assert set(refs) == {"main"} and not pre
    r = make(tmp_path)
    assert gitrepo.read_pack(pack, r) >= 6
    r.set_ref("main", refs["main"])
    assert [c.subject for c in r.log()] == ["deux", "un"]
    assert r.files_at()["a.txt"].decode().count("deux cents") == 1 and r.files_at()["sub/b.md"] == b"# b\n"


def test_pack_refuses_garbage_and_bombs(tmp_path):
    r = make(tmp_path)
    with pytest.raises(GitError):
        gitrepo.read_pack(b"PACK" + b"\0" * 40, r)
    # one blob that says 10 bytes but inflates to a megabyte: stopped at 11
    import hashlib

    body = bytearray(b"PACK" + (2).to_bytes(4, "big") + (1).to_bytes(4, "big"))
    body += bytes([(3 << 4) | 10]) + zlib.compress(b"\0" * 1_000_000)
    body += hashlib.sha1(body).digest()
    with pytest.raises(GitError):
        gitrepo.read_pack(bytes(body), r)
    with pytest.raises(GitError):
        gitrepo.read_pack(bytes(body), r, max_objects=0)


# ------------------------------------------------------------------ clone over smart HTTP, against git itself


class Cfg:
    allowed_ports = (443,)
    deny_domains = ()
    allow_domains = ()
    pin_dns = False


def upload_pack_transport(repo_dir, seen: list):
    """A fake HTTPS git host whose answers are git's own (``git upload-pack --stateless-rpc``)."""

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        if request.url.path.endswith("/info/refs"):
            body = git("upload-pack", "--stateless-rpc", "--advertise-refs", str(repo_dir))
            return httpx.Response(200, content=gitremote.pkt("# service=git-upload-pack\n") + b"0000" + body)
        if request.url.path.endswith("/git-upload-pack"):
            return httpx.Response(200, content=git("upload-pack", "--stateless-rpc", str(repo_dir),
                                                   input=request.content))  # fmt: skip
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@need_git
def test_clone_a_public_repository_one_version(tmp_path, monkeypatch):
    src = tmp_path / "up"
    src.mkdir()
    git("init", "-q", "-b", "trunk", cwd=src)
    for i in range(3):
        (src / "README.md").write_text(f"# v{i}\n")
        (src / "lfs.bin").write_text("version https://git-lfs.github.com/spec/v1\noid sha256:ab\nsize 9\n")
        git("add", ".", cwd=src)
        git("commit", "-q", "-m", f"c{i}", cwd=src)
    git("-c", "core.hooksPath=/dev/null", "update-index", "--add", "--cacheinfo",
        "160000,1111111111111111111111111111111111111111,vendor/lib", cwd=src)  # fmt: skip
    git("commit", "-q", "-m", "submodule", cwd=src)
    monkeypatch.setattr("birds.harness.guard.resolve", lambda host: ["140.82.121.3"])
    seen = []
    http = httpx.Client(transport=upload_pack_transport(src, seen))
    r = make(tmp_path)
    got = gitremote.clone("https://github.com/someone/up", r, http, Cfg())
    assert got["branch"] == "trunk" and got["submodules"] == ["vendor/lib"] and got["lfs"] == ["lfs.bin"]
    assert r.files_at()["README.md"] == b"# v2\n" and len(r.log()) == 1  # one version (deepen 1)
    assert r.shallow() == {got["head"]}
    assert seen[0] == ("GET", "https://github.com/someone/up.git/info/refs?service=git-upload-pack")
    git("--git-dir", str(r.path), "log", "--oneline")  # git reads the shallow clone
    # and the bundle of it goes back in (its cut-off is a prerequisite, read as shallow)
    r2 = Repo.init(tmp_path / "r2.git")
    refs, head, pack, pre = gitrepo.read_bundle(r.bundle())
    gitrepo.read_pack(pack, r2)
    r2.set_ref("trunk", refs["trunk"])
    r2.set_head("trunk")
    assert gitrepo.mark_shallow(r2) == [got["head"]] and r2.files_at() == r.files_at()


def test_clone_refuses_private_addresses_and_bad_urls(tmp_path, monkeypatch):
    for bad in ("http://github.com/a/b", "ssh://git@github.com/a/b", "https://user:pw@github.com/a/b",
                "https://github.com/a/b?x=1", "file:///etc", "https://github.com"):  # fmt: skip
        with pytest.raises(GitError):
            gitremote.normalize_url(bad)
    assert gitremote.normalize_url("https://github.com/a/b/tree/main/src") == "https://github.com/a/b"
    monkeypatch.setattr("birds.harness.guard.resolve", lambda host: ["10.0.0.5"])
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    with pytest.raises(GitError) as e:
        gitremote.clone("https://intranet.example/a/b", make(tmp_path), http, Cfg())
    assert e.value.code == "blocked"


def test_clone_refuses_a_redirect_to_another_host(tmp_path, monkeypatch):
    monkeypatch.setattr("birds.harness.guard.resolve", lambda host: ["140.82.121.3"])
    http = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(302, headers={"location": "https://evil.example/x"})))  # fmt: skip
    with pytest.raises(GitError) as e:
        gitremote.clone("https://github.com/a/b", make(tmp_path), http, Cfg())
    assert e.value.code == "redirect_refused"
