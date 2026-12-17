"""« Publier » through the person's GitHub repository (docs/PUBLISH.md § Par le dépôt GitHub).

When the code project is linked to one of the person's repositories (``meta["github"]``: « Connecter un dépôt » or an
earlier « Publier sur GitHub ») and their GitHub connection works, the version being published is first pushed to
that repository, then put online by Vercel from it when the repository holds that version. The push is the existing
one (GitHub's MCP ``push_files``, ``codegit_github.py``): a commit **on top of** the branch, never a forced one.

What this module adds is what Bird must know before it writes there:

- **The branch's last commit is one Bird knows**: the commit Bird copied (« Connecter un dépôt ») or the one its own
  last push made (``meta["github"]["sha"]``). Anything else means someone committed there meanwhile: nothing is sent
  (``git_diverged``), the publication goes on by direct upload. A record written before Bird kept that commit (no
  ``sha``) is not taken in charge here at all (``git_legacy``): the dialog keeps its own « Garder le code » push.
- **What the repository holds after the push**. ``push_files`` writes text files and deletes nothing, so the
  repository may hold more than the version (a file deleted in Bird, the README GitHub made with the repository) or
  less (a binary file). ``exact`` says the repository holds every file of the version as it is; ``extra`` lists what
  it holds besides. Vercel deploys from the repository only when ``deployable``: the version as it is, at most
  ``MAX_EXTRA`` files online besides the published ones (the hidden files of the version and ``extra``, all named on
  the card), none of them a key, and nothing that would make Vercel build.
- **What the push did.** The commit GitHub made must sit right on the one Bird read (``list_commits``); otherwise,
  or when Bird cannot read it, the record says it no longer knows the whole content (``exact: False``). A push whose
  answer is lost (a timeout) is checked against the branch: unchanged means nothing was written; Bird's own commit
  on the commit it read is taken as done; anything else is said as « not confirmed ».

Nothing here decides for the person: the route is on the signed card, and every refusal is a sentence
(``publish_web.MESSAGES``), never a failed publication.
"""

from __future__ import annotations

import logging
import re
import time

from birds.canvas import gitrepo
from birds.canvas.gitrepo import GitError

from . import codegit_github as gh
from . import publish_vercel as pv

_LOG = logging.getLogger("birds.publish")
_REPO = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
# files online besides the published ones (the version's hidden files and what the repository holds besides): beyond
# that the card could no longer name them all, so Vercel does not deploy from the repository
MAX_EXTRA = 20
# What makes Vercel build something else than the files as they are (publish_vercel.needs_pinning): when the
# repository holds one of these besides the version, Vercel does not deploy from it.
_BUILD_FILES = ("package.json", "vercel.json")


class Skip(Exception):
    """The repository step does not happen, for a reason said to the person (``code``: a key of MESSAGES)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def hidden(path: str) -> bool:
    """A file « Publier » never sends to Vercel itself (a part of its path starts with a dot): ``.env``, ``.github/…``."""
    return any(part.startswith(".") for part in path.split("/"))


def linked(meta: dict) -> dict | None:
    """The repository and branch this project goes to, or None: {"repo": "owner/name", "branch"}."""
    g = meta.get("github") if isinstance(meta.get("github"), dict) else None
    if not g or not isinstance(g.get("full_name"), str) or not _REPO.match(g["full_name"]):
        return None
    if not g["full_name"].split("/", 1)[1].strip("."):
        return None
    try:
        branch = gitrepo.clean_branch(g.get("branch") or "main")
    except GitError:
        return None
    return {"repo": g["full_name"], "branch": branch}


def _text(data: bytes) -> bool:
    if gitrepo.is_binary(data):
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _is_commit(repo, sha: str) -> bool:
    try:
        return bool(sha) and repo.has(sha) and bool(repo.commit_of(sha).tree)
    except (GitError, ValueError, KeyError):
        return False


def outlook(repo, g: dict, tip: str | None, head: str) -> dict:
    """What pushing ``head`` to a branch whose last commit is ``tip`` would leave in the repository.

    {"known": False, "legacy"} when Bird does not know ``tip`` (``legacy``: the record predates the commit Bird
    keeps). Else {"known", "push": a commit is needed, "exact", "extra", "texts": the files a push sends, "all":
    every file of the version with its mode, "hidden": the version's hidden files, "held": the files of ``extra``
    whose content Bird holds (to check them), "beside": every file online besides the published ones}."""
    tree = repo.read_tree(repo.commit_of(head).tree)
    files = {p: (m, repo.get(s)[1]) for p, (m, s) in tree.items() if m in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)}
    if tip and _is_commit(repo, tip):
        base, extra0 = tip, []  # a commit Bird holds: the repository is exactly that tree
    elif tip and tip == g.get("sha"):
        ok = g.get("exact") is True and _is_commit(repo, str(g.get("head") or ""))
        base = g["head"] if ok else None
        extra0 = [p for p in g.get("extra") or [] if isinstance(p, str)] if ok else []
    else:
        return {"known": False, "legacy": "sha" not in g}
    pushed_already = base == head or (base is None and g.get("head") == head)
    texts = {p: d for p, (_, d) in files.items() if _text(d)}
    held: dict[str, tuple[str, bytes]] = {}
    if base is None:
        exact, extra = False, []
    else:
        was = repo.read_tree(repo.commit_of(base).tree)
        extra = sorted((set(was) | set(extra0)) - set(files))
        # what Bird can still read of them: the files of the commit it builds on (the others were read, and checked,
        # when an earlier push left them there)
        held = {p: (was[p][0], repo.get(was[p][1])[1]) for p in extra
                if p in was and was[p][0] in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)}  # fmt: skip
        # a file push_files cannot carry is right in the repository only if it was already there, unchanged
        stale = [p for p in files if p not in texts and (p not in was or was[p][1] != tree[p][1])]
        exact = not stale and len(extra) <= MAX_EXTRA
    secret = sorted(p for p in files if hidden(p))
    return {"known": True, "push": not pushed_already, "exact": exact, "extra": extra[:MAX_EXTRA], "texts": texts,
            "all": files, "hidden": secret, "held": held, "beside": sorted(set(extra) | set(secret))}  # fmt: skip


def deployable(o: dict) -> bool:
    """Vercel may deploy from the repository: it holds the version as it is, every file it would serve besides the
    published ones is named on the card and was checked for keys, and nothing would make Vercel build instead of
    serving the files."""
    return (bool(o.get("exact")) and not o.get("unsafe") and len(o.get("beside") or []) <= MAX_EXTRA
            and not any(p in _BUILD_FILES or p.startswith("public/") for p in o.get("extra") or []))  # fmt: skip


def why_not(o: dict) -> str:
    """The sentence for a version that is pushed but put online by direct upload."""
    return "git_repo_secret" if o.get("unsafe") else "git_moved" if o.get("moved") else "git_inexact"


def _keys(files: dict[str, tuple[str, bytes]]) -> bool:
    """A file that looks like a key, by the same two checks as the published files (gh.scan, pv.hard_secrets)."""
    return bool(gh.scan(files)["secrets"] or pv.hard_secrets({p: d for p, (_, d) in files.items()}))


def _why(e: gh.GithubError, otherwise: str) -> str:
    return "git_lost" if e.code in ("credentials", "unauthorized", "token_lost") else otherwise


def look(client: gh.Github, repo, meta: dict, link: dict, head: str) -> dict:
    """Read the branch at GitHub and say what a push of ``head`` would do (``outlook``), or raise ``Skip``. Nothing
    is written. The result also carries ``tip``, ``unsafe`` (a file the repository already holds besides the version
    looks like a key: pushed, never deployed from there) and ``executables`` (those Vercel would serve from the
    repository besides the published files: the card asks for the same tick as for the published ones)."""
    owner, name = link["repo"].split("/", 1)
    try:
        tip = client.tip(owner, name, link["branch"])
    except gh.GithubError as e:
        raise Skip(_why(e, "git_unreachable")) from None
    if not tip:
        raise Skip("git_branch")
    o = outlook(repo, meta.get("github") or {}, tip, head)
    if not o["known"]:
        raise Skip("git_legacy" if o.get("legacy") else "git_diverged")
    if _keys(o["all"]):
        # a visible one already blocks the whole publication: this is a hidden file. Bird neither pushes it nor
        # lets Vercel deploy a repository that holds it.
        raise Skip("git_secret")
    if o["push"] and (len(o["texts"]) > gh.MAX_PUSH_FILES
                      or sum(len(d) for d in o["texts"].values()) > gh.MAX_PUSH_BYTES):  # fmt: skip
        raise Skip("git_large")
    online = {**{p: o["all"][p] for p in o["hidden"]}, **o["held"]}
    return {**o, "tip": tip, "unsafe": _keys(o["held"]), "executables": gh.scan(online)["executables"]}


def _parent(client: gh.Github, owner: str, name: str, sha: str) -> tuple[str | None, str]:
    """The commit ``sha`` was made on and its message, as GitHub lists the history (``list_commits``); (None, "")
    when GitHub does not say it plainly (an error, a merge, an answer of another shape)."""
    try:
        hist = client.history(owner, name, sha, 2)
    except gh.GithubError:
        return None, ""
    if not hist or hist[0]["sha"] != sha:
        return None, ""
    parents = hist[0]["parents"]
    if parents is None:  # the short form of a commit: its parent is the next one of a linear history
        parent = hist[1]["sha"] if len(hist) > 1 else None
    else:
        parent = parents[0] if len(parents) == 1 else None
    return parent, hist[0]["message"]


def _landed(client: gh.Github, owner: str, name: str, branch: str, tip: str, message: str) -> str | None:
    """After a push whose answer was lost: None when the branch did not move (nothing was written); the commit when
    it is Bird's own (made on ``tip``, with this version's message); else ``Skip("git_unsure")``."""
    try:
        now = client.tip(owner, name, branch)
    except gh.GithubError:
        raise Skip("git_unsure") from None
    if now == tip:
        return None
    if now:
        parent, said = _parent(client, owner, name, now)
        if parent == tip and said.strip() == message.strip():
            return now
    raise Skip("git_unsure")


def push(client: gh.Github, store, token: str, repo, link: dict, head: str) -> dict:
    """The version in the repository: what ``look`` says, with ``commit`` and ``pushed``. One commit on top of the
    branch when the repository does not hold this version yet; the project's record then remembers the commit GitHub
    made and what the repository holds. Raises ``Skip`` when nothing was (or could be known to be) written."""
    o = look(client, repo, store.meta(token), link, head)
    if not o["push"]:
        return {**o, "commit": o["tip"], "pushed": False}
    owner, name = link["repo"].split("/", 1)
    message = (repo.commit_of(head).message.strip() or "Bird")[:4000]
    try:
        sha = client.push(owner, name, link["branch"], o["texts"], message)["sha"]
    except gh.GithubError as e:
        if _why(e, "") == "git_lost":
            raise Skip("git_lost") from None
        sha = _landed(client, owner, name, link["branch"], o["tip"], message)
        if sha is None:
            raise Skip("git_push") from None  # the branch did not move: nothing was written
        _LOG.warning("publish: the push's answer was lost; the branch holds Bird's commit")
    else:
        parent, _ = _parent(client, owner, name, sha)
        if parent != o["tip"]:
            # someone committed between Bird's reading and its push (or GitHub does not say): Bird's commit sits on
            # content it never read, so it no longer claims to know what the repository holds
            o = {**o, "exact": False, "extra": [], "moved": True}
    try:
        with store.lock(token):
            meta = store.meta(token)
            meta["github"] = {"full_name": link["repo"], "branch": link["branch"], "at": int(time.time()),
                              "url": f"https://github.com/{link['repo']}/tree/{link['branch']}", "head": head,
                              "sha": sha, "exact": o["exact"], "extra": o["extra"]}  # fmt: skip
            store.write_meta(token, meta)
    except GitError:
        # pushed all the same; Bird no longer knows the branch's last commit, so the next publication says so
        _LOG.warning("publish: the pushed commit was not recorded on the project")
    _LOG.info("publish: %d files pushed to the linked repository", len(o["texts"]))  # no name, no URL
    return {**o, "commit": sha, "pushed": True}


def after_standalone_push(repo, head: str, sha: str, texts, *, new: bool) -> dict:
    """What « Publier sur GitHub » (codegit_web) adds to the project's record: the commit GitHub made and, for a
    repository Bird just created (GitHub's own README beside the files, nothing else), what it holds. A push to an
    existing repository was made on top of a commit Bird did not read: ``exact`` stays unknown (False)."""
    out = {"sha": sha, "exact": False, "extra": []}
    if not new or not _SHA.match(sha or ""):
        return out
    tree = repo.read_tree(repo.commit_of(head).tree)
    files = [p for p, (m, _) in tree.items() if m in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)]
    out["exact"] = all(p in texts for p in files)
    out["extra"] = [] if "README.md" in files else ["README.md"]
    return out
