"""Download a public git repository over HTTPS (git's « smart HTTP » protocol, version 0/1, as ``git clone`` speaks
it), through Bird's egress guard, into a ``gitrepo.Repo``.

- **Only public HTTPS addresses**: the URL goes through ``guard.check_url`` (no private, loopback, link-local or
  metadata address; allowed ports only), the connection is pinned to the checked addresses, redirects are followed
  by hand on the same host only, and every answer is size- and time-capped.
- **One version, not the whole history** (``deepen 1``): what the canvas needs to read, edit, run and publish, and a
  hard bound on what a stranger's repository can make the server download.
- **Nothing of the repository is run**: no hook, no filter, no submodule (a submodule is a link in a tree: it is
  listed, never fetched), no LFS (a pointer file stays a small text file, said as such).
- No credential is sent unless the caller gives one (``auth``): only the person's own GitHub connection does, for
  a repository they attach to a conversation (``birds/web/codegit_web.py``, ``/api/code/github/attach``), and only
  to ``https://github.com`` (never to another host, never across a redirect to one).
"""

from __future__ import annotations

import re

import httpx

from birds.harness import guard

from . import gitrepo

MAX_ADVERT = 2_000_000  # the list of refs
MAX_PACK = 40_000_000  # the pack of one version
TIMEOUT_S = 25.0
AGENT = "git/bird-1.0"
_URL = re.compile(r"^https://[A-Za-z0-9.-]+(?::\d{1,5})?/[A-Za-z0-9._~%/+-]{1,300}$")
LFS_POINTER = re.compile(rb"^version https://git-lfs\.github\.com/spec/v1\n")


class CloneError(gitrepo.GitError):
    pass


def normalize_url(raw: object) -> str:
    """``https://host/owner/repo`` (``.git`` optional, a trailing slash or a « /tree/main » page address trimmed);
    anything else (ssh, git://, a user:password@, a query) is refused."""
    s = str(raw or "").strip().split("#", 1)[0].rstrip("/")  # http:// is refused, never upgraded silently
    m = re.match(r"^(https://(?:www\.)?(?:github\.com|gitlab\.com|codeberg\.org)/[^/]+/[^/]+?)(?:\.git)?/"
                 r"(?:tree|blob|-/tree)/.*$", s)  # fmt: skip
    if m:
        s = m.group(1)
    if not _URL.match(s) or ".." in s:  # the host part takes no « user:password@ », the path no « ? »
        raise CloneError("bad_url")
    return s


def pkt_lines(data: bytes) -> list[bytes | None]:
    """git's pkt-line framing: each line, None for a flush (``0000``) or a delimiter."""
    out, i = [], 0
    while i < len(data):
        try:
            n = int(data[i : i + 4], 16)
        except ValueError as e:
            raise CloneError("bad_answer", "pkt-line") from e
        if n in (0, 1, 2):
            out.append(None)
            i += 4
            continue
        if n < 4 or i + n > len(data):
            raise CloneError("bad_answer", "pkt-line")
        out.append(data[i + 4 : i + n])
        i += n
    return out


def pkt(line: str | bytes) -> bytes:
    b = line.encode() if isinstance(line, str) else line
    return f"{len(b) + 4:04x}".encode() + b


def parse_advert(data: bytes) -> tuple[dict[str, str], set[str], str | None]:
    """(refs {name: sha}, capabilities, the branch HEAD points to) from ``info/refs?service=git-upload-pack``."""
    lines = [x for x in pkt_lines(data)]
    if lines and lines[0] is not None and lines[0].startswith(b"# service="):
        lines = lines[1:]
    refs, caps, head = {}, set(), None
    for line in lines:
        if line is None:
            continue
        line = line.rstrip(b"\n")
        if b"\0" in line:
            line, c = line.split(b"\0", 1)
            caps = set(c.decode("utf-8", "replace").split())
        sha, _, name = line.decode("utf-8", "replace").partition(" ")
        if re.fullmatch(r"[0-9a-f]{40}", sha) and name:
            refs[name] = sha
    for c in caps:
        if c.startswith("symref=HEAD:refs/heads/"):
            head = c[len("symref=HEAD:refs/heads/") :]
    if head is None and "HEAD" in refs:
        head = next((n[len("refs/heads/") :] for n, s in refs.items()
                     if n.startswith("refs/heads/") and s == refs["HEAD"]), None)  # fmt: skip
    return refs, caps, head


def read_sideband(data: bytes) -> tuple[bytes, list[str]]:
    """(pack, shallow commits) from an ``upload-pack`` answer with side-band-64k."""
    pack, shallow = bytearray(), []
    for line in pkt_lines(data):
        if line is None:
            continue
        if line.startswith(b"shallow "):
            shallow.append(line[8:48].decode())
            continue
        if line.startswith((b"NAK", b"ACK", b"unshallow ")):
            continue
        band = line[0]
        if band == 1:
            pack += line[1:]
            if len(pack) > MAX_PACK:
                raise CloneError("too_large")
        elif band == 3:
            raise CloneError("remote_error", line[1:200].decode("utf-8", "replace").strip())
        elif band == 2:
            continue
        elif line.startswith(b"ERR "):
            raise CloneError("remote_error", line[4:200].decode("utf-8", "replace").strip())
    return bytes(pack), shallow


def _request(http, cfg, method: str, url: str, headers: dict, body: bytes | None, limit: int) -> tuple[int, bytes]:
    """One request through the guard: checked and pinned, redirects followed by hand on the same host (GitHub sends
    ``/repo`` to ``/repo.git``), size and time capped."""
    deadline = guard._Deadline(TIMEOUT_S)
    host = httpx.URL(url).host
    try:
        for _ in range(3):
            ips = guard.check_url(url, cfg)
            u = httpx.URL(url)
            hdrs = {"User-Agent": AGENT, **headers}
            kw = {"content": body} if body is not None else {}
            with guard.pinned_stream(http, method, u, ips, pin=cfg.pin_dns, headers=hdrs,
                                     extensions={"trace": deadline.trace}, timeout=TIMEOUT_S, deadline=deadline,
                                     **kw) as r:  # fmt: skip
                if r.status_code in (301, 302, 307, 308) and r.headers.get("location"):
                    nxt = str(u.join(r.headers["location"]))
                    if httpx.URL(nxt).host != host or not nxt.startswith("https://"):
                        raise CloneError("redirect_refused")
                    url = nxt
                    continue
                if r.status_code in (401, 403):
                    raise CloneError("private")  # git asks for a password: a private or missing repository
                if r.status_code == 404:
                    raise CloneError("not_found")
                if r.status_code >= 400:
                    raise CloneError("remote_error", f"HTTP {r.status_code}")
                if int(r.headers.get("content-length") or 0) > limit:
                    raise CloneError("too_large")
                out = bytearray()
                for chunk in r.iter_bytes():
                    out += chunk
                    if len(out) > limit:
                        raise CloneError("too_large")
                    if deadline.over:
                        raise CloneError("too_slow")
                return r.status_code, bytes(out)
        raise CloneError("redirect_refused")
    except guard.Blocked as e:
        raise CloneError("blocked", str(e)[:120]) from None
    except httpx.HTTPError as e:
        raise CloneError("too_slow" if deadline.over else "unreachable", type(e).__name__) from None
    finally:
        deadline.cancel()


def clone(url: str, repo: gitrepo.Repo, http, cfg, branch: str | None = None, auth: str | None = None) -> dict:
    """Fetch the newest version of ``branch`` (the default branch when None) into ``repo``. Returns {branch, head,
    objects, submodules, lfs, url}. ``auth``: a GitHub token (the person's own), sent to github.com only."""
    url = normalize_url(url)
    base = url if url.endswith(".git") else url + ".git"
    creds = {}
    if auth:
        m = re.fullmatch(r"https://github\.com/[A-Za-z0-9-]{1,39}/([A-Za-z0-9._-]{1,100})", url)
        if not m or not m.group(1).removesuffix(".git").strip("."):  # one repository on github.com, nothing else
            raise CloneError("blocked", "credentials go to a github.com repository only")
        import base64

        creds = {"Authorization": "Basic " + base64.b64encode(f"x-access-token:{auth}".encode()).decode()}
    _, advert = _request(http, cfg, "GET", base + "/info/refs?service=git-upload-pack",
                         {"Accept": "application/x-git-upload-pack-advertisement", **creds}, None,
                         MAX_ADVERT)  # fmt: skip
    refs, caps, head = parse_advert(advert)
    if not refs:
        raise CloneError("empty_repo")
    want_branch = gitrepo.clean_branch(branch) if branch else (head or "main")
    sha = refs.get(f"refs/heads/{want_branch}")
    if sha is None and branch is None and "HEAD" in refs:
        sha = refs["HEAD"]
    if sha is None:
        raise CloneError("no_branch", want_branch)
    mine = [c for c in ("side-band-64k", "ofs-delta", "shallow", "no-progress") if c in caps]
    if "side-band-64k" not in mine:
        raise CloneError("old_server")
    body = pkt(f"want {sha} {' '.join(mine)} agent={AGENT}\n")
    if "shallow" in mine:
        body += pkt("deepen 1\n")
    body += b"0000" + pkt("done\n")
    _, answer = _request(http, cfg, "POST", base + "/git-upload-pack",
                         {"Content-Type": "application/x-git-upload-pack-request",
                          "Accept": "application/x-git-upload-pack-result", **creds}, body,
                         MAX_PACK + 1_000_000)  # fmt: skip
    pack, shallow = read_sideband(answer)
    n = gitrepo.read_pack(pack, repo)
    if not repo.has(sha):
        raise CloneError("bad_answer", "missing head")
    if shallow:
        (repo.path / "shallow").write_text("".join(f"{s}\n" for s in sorted(set(shallow))))
    repo.set_ref(want_branch, sha)
    repo.set_head(want_branch)
    tree = repo.read_tree(repo.commit_of(sha).tree)
    submodules = sorted(p for p, (m, _) in tree.items() if m == gitrepo.MODE_GITLINK)
    lfs = sorted(p for p, (m, s) in tree.items() if m == gitrepo.MODE_FILE and _lfs(repo, s))
    return {"branch": want_branch, "head": sha, "objects": n, "submodules": submodules[:50], "lfs": lfs[:50],
            "url": url}  # fmt: skip


def _lfs(repo, sha: str) -> bool:
    kind, data = repo.get(sha)
    return len(data) < 400 and bool(LFS_POINTER.match(data))
