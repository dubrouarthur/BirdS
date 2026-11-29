"""Bird local « Mon ordinateur »: the folders the person allows Bird to read (docs/LOCAL.md, docs/ROADMAP.md).

Only Bird local (``scripts/bird_local.py`` → ``local.install``) has this; the hosted deployment never imports it.

- Read only: this module keeps a list of folders, nothing in it writes, moves or deletes a file of the person.
- The list lives in ``~/.bird/folders.json`` (``$BIRD_HOME`` like the installers, file mode 0600, written atomically).
- A folder is accepted only as its real path (symbolic links resolved) that exists and is a directory, never the root
  of a disk, a folder that holds whole homes (``/home``, ``C:\\Users``) or the home itself (too broad: it holds the
  keys), a system folder (``/etc``, ``/usr``, ``C:\\Windows``, ``Program Files``…), a secrets folder (``~/.ssh``,
  ``~/.gnupg``, ``~/.aws``, ``~/.config/gh``, keyrings, ``~/.bird`` itself) or a hidden folder of the home.
- Under WSL, Windows paths (``C:\\Users\\x\\Documents``) are accepted and read as ``/mnt/c/Users/x/Documents``.
- The person's Documents folder is suggested (under WSL, the Windows one), never granted without a click.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

MAX_FOLDERS = 20
MAX_PATH = 1024

# folders where the operating system and the programs live: refused, and everything inside them too
_POSIX_SYSTEM = (
    "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/boot", "/dev", "/proc", "/sys", "/run",
    "/var", "/opt", "/snap", "/srv", "/root", "/lost+found", "/system", "/library", "/private", "/cores", "/applications",
    "/mnt/wsl", "/mnt/wslg", "/usr/local",
)  # fmt: skip
# folders that hold other people's homes or whole disks: refused as such (a folder inside them may be fine)
_POSIX_BROAD = ("/", "/home", "/users", "/mnt", "/media", "/volumes", "/run/media", "/tmp", "/var/tmp")
# the same on a Windows drive (C:\… natively, /mnt/c/… under WSL), relative to the drive's root
_WIN_SYSTEM = (
    "/windows", "/program files", "/program files (x86)", "/programdata", "/$recycle.bin", "/system volume information",
    "/recovery", "/$windows.~bt", "/$windows.~ws", "/msocache", "/perflogs", "/intel", "/amd", "/nvidia",
)  # fmt: skip
_WIN_BROAD = ("", "/users", "/users/public", "/users/default")
# secrets wherever they are: keys, tokens, password stores, keyrings, Bird's own pairing code and settings
_SECRET_NAMES = frozenset(
    {
        ".ssh", ".gnupg", ".gpg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".bird", ".pki", ".gcloud",
        ".terraform.d", ".vault-token", ".netrc", "keyrings", "keychains", ".local", ".config", ".mozilla",
        "appdata", "credentials", ".secrets",
    }
)  # fmt: skip
_DRIVE = re.compile(r"^(?:/mnt/([a-z])|([a-z]):)(/.*)?$")
_WIN_INPUT = re.compile(r"^([A-Za-z]):(?:[\\/](.*))?$")

REASONS = {
    "empty": ("Indiquez le chemin d'un dossier.", "Enter the path of a folder."),
    "too_long": ("Ce chemin est trop long.", "This path is too long."),
    "relative": (
        "Indiquez le chemin complet du dossier, par exemple {example}.",
        "Enter the full path of the folder, for example {example}.",
    ),
    "windows_path": (
        "Ce chemin Windows n'existe pas sur ce système : indiquez un chemin comme {example}.",
        "This Windows path does not exist on this system: enter a path like {example}.",
    ),
    "missing": ("Ce dossier n'existe pas : {path}", "This folder does not exist: {path}"),
    "not_dir": ("C'est un fichier, pas un dossier : {path}", "This is a file, not a folder: {path}"),
    "root": (
        "Bird n'ouvre pas un disque entier : choisissez un dossier, par exemple {example}.",
        "Bird does not open a whole disk: choose a folder, for example {example}.",
    ),
    "too_broad": (
        "Ce dossier est trop large (il contient vos clés et réglages) : choisissez un sous-dossier, par exemple {example}.",
        "This folder is too broad (it holds your keys and settings): choose a subfolder, for example {example}.",
    ),
    "system": (
        "Bird n'ouvre pas les dossiers du système ni des programmes : {path}",
        "Bird does not open system or program folders: {path}",
    ),
    "secret": (
        "Ce dossier contient des clés, des mots de passe ou des réglages : Bird ne l'ouvre jamais.",
        "This folder holds keys, passwords or settings: Bird never opens it.",
    ),
    "already": ("Ce dossier est déjà autorisé.", "This folder is already allowed."),
    "inside": (
        "Ce dossier est déjà couvert par un dossier autorisé : {parent}",
        "This folder is already covered by an allowed folder: {parent}",
    ),
    "too_many": (
        "Vous avez déjà {max} dossiers autorisés : retirez-en un d'abord.",
        "You already have {max} allowed folders: remove one first.",
    ),
    "not_found": ("Ce dossier n'est pas dans la liste.", "This folder is not in the list."),
    "store": (
        "La liste des dossiers n'a pas pu être enregistrée sur ce disque.",
        "The list of folders could not be saved on this disk.",
    ),
}


class FolderRefused(ValueError):
    def __init__(self, code: str, **kw):
        super().__init__(code)
        self.code = code
        self.kw = kw

    def message(self, lang: str = "fr", example: str = "") -> str:
        fr, en = REASONS[self.code]
        return (en if lang == "en" else fr).format(
            example=example, max=MAX_FOLDERS, **{"path": "", "parent": "", **self.kw}
        )


# ---------------------------------------------------------------- the system and its homes


def is_wsl() -> bool:
    if sys.platform != "linux":
        return False
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True
    try:
        return "microsoft" in Path("/proc/sys/kernel/osrelease").read_text(encoding="ascii", errors="ignore").lower()
    except OSError:
        return False


def system_kind() -> str:
    """ "wsl", "windows", "mac" or "linux": the example path and the Windows translation follow it."""
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "mac"
    return "wsl" if is_wsl() else "linux"


def windows_home(system: str | None = None) -> str | None:
    """Under WSL, the Windows home of the person (/mnt/c/Users/<name>), or None when it cannot be told."""
    if (system or system_kind()) != "wsl":
        return None
    prof = os.environ.get("USERPROFILE") or ""
    m = _WIN_INPUT.match(prof.strip())
    if m:
        cand = f"/mnt/{m.group(1).lower()}/" + (m.group(2) or "").replace("\\", "/")
        if os.path.isdir(cand):
            return cand.rstrip("/")
    users = Path("/mnt/c/Users")
    try:
        names = [
            p.name
            for p in users.iterdir()
            if p.is_dir() and p.name.lower() not in ("public", "default", "default user", "all users", "defaultapppool")
        ]
    except OSError:
        return None
    me = (os.environ.get("USER") or "").lower()
    for n in names:
        if n.lower() == me:
            return str(users / n)
    return str(users / names[0]) if len(names) == 1 else None


def _home() -> str:
    return os.path.realpath(os.path.expanduser("~"))


def example_path(system: str | None = None) -> str:
    system = system or system_kind()
    if system == "wsl":
        win = windows_home(system)
        return to_windows(win + "/Documents") if win else "C:\\Users\\vous\\Documents"
    if system == "windows":
        return os.path.join(_home(), "Documents")
    return "~/Documents"  # accepted as typed (~ is the home of the person)


def to_windows(path: str) -> str:
    """/mnt/c/Users/x → C:\\Users\\x (how a WSL path is shown to the person); other paths unchanged."""
    m = re.match(r"^/mnt/([a-z])(/.*)?$", path)
    if not m:
        return path
    return f"{m.group(1).upper()}:" + (m.group(2) or "/").replace("/", "\\")


def display(path: str, system: str | None = None) -> str:
    system = system or system_kind()
    if system == "wsl" and path.startswith("/mnt/"):
        return to_windows(path)
    home = _home()
    if system != "windows" and (path == home or path.startswith(home + "/")):
        return "~" + path[len(home) :]
    return path


# ---------------------------------------------------------------- validation


def _norm(path: str) -> str:
    """Lower case, forward slashes, no trailing slash: the form the refusal lists are compared with."""
    p = path.replace("\\", "/").lower()
    p = re.sub(r"/+", "/", p)
    return p.rstrip("/") or "/"


def _under(p: str, roots) -> str | None:
    for r in roots:
        if p == r or p.startswith(r.rstrip("/") + "/"):
            return r
    return None


def from_input(raw: str, system: str | None = None) -> str:
    """What the person typed or pasted → an absolute path on this system (quotes, ~ and WSL drive letters)."""
    system = system or system_kind()
    s = (raw or "").strip().strip("\"'").strip()
    if not s:
        raise FolderRefused("empty")
    if len(s) > MAX_PATH or "\x00" in s:
        raise FolderRefused("too_long")
    m = _WIN_INPUT.match(s)
    if m:
        if system == "wsl":
            s = f"/mnt/{m.group(1).lower()}/" + (m.group(2) or "").replace("\\", "/")
        elif system != "windows":
            raise FolderRefused("windows_path")
    elif s.startswith("\\\\"):
        raise FolderRefused("windows_path" if system != "windows" else "system", path=s)  # network shares: not here
    s = os.path.expanduser(s)
    if not os.path.isabs(s):
        raise FolderRefused("relative")
    return s


def refusal(real: str, system: str | None = None, home: str | None = None) -> FolderRefused | None:
    """Why a real (resolved) path may not be allowed, or None. Pure: the tests give it any path."""
    system = system or system_kind()
    p = _norm(real)
    h = _norm(home or _home())
    parts = [x for x in p.split("/") if x]
    # a drive of Windows (natively C:/…, under WSL /mnt/c/…): its own system folders and its homes
    d = _DRIVE.match(p)
    if d and (system in ("wsl", "windows") or d.group(2)):
        rest = d.group(3) or ""
        rest = rest.rstrip("/")
        if rest == "":
            return FolderRefused("root")
        if _under(rest, _WIN_SYSTEM):
            return FolderRefused("system", path=real)
        if rest in _WIN_BROAD:
            return FolderRefused("too_broad")
        rparts = [x for x in rest.split("/") if x]
        if len(rparts) >= 2 and rparts[0] == "users":
            if len(rparts) == 2:
                return FolderRefused("too_broad")  # C:\Users\<name>: the Windows home
            if rparts[2] in _SECRET_NAMES or rparts[2].startswith("."):
                return FolderRefused("secret")
    else:
        if p == "/":
            return FolderRefused("root")
        if p in _POSIX_BROAD:
            return FolderRefused("too_broad")
        if _under(p, _POSIX_SYSTEM) and not (p == h or p.startswith(h + "/")):
            return FolderRefused("system", path=real)
    if any(x in _SECRET_NAMES for x in parts) or "/.config/gh" in p:
        return FolderRefused("secret")
    # the home itself, or a folder that holds it, is too broad: it holds ~/.ssh and the settings of every program
    if p == h or h.startswith(p.rstrip("/") + "/"):
        return FolderRefused("too_broad")
    if p.startswith(h + "/"):
        first = p[len(h) + 1 :].split("/", 1)[0]
        if first.startswith(".") or (system == "mac" and first == "library"):
            return FolderRefused("secret")
    return None


def validate(raw: str, system: str | None = None) -> str:
    """The real path of a folder that may be allowed, or raise ``FolderRefused`` with the reason."""
    system = system or system_kind()
    path = from_input(raw, system)
    early = refusal(os.path.abspath(path), system)  # the typed path first: never even look inside a refused one
    if early is not None and early.code in ("system", "secret", "root"):
        raise early
    real = os.path.realpath(path)
    if not os.path.exists(real):
        raise FolderRefused("missing", path=path)
    if not os.path.isdir(real):
        raise FolderRefused("not_dir", path=path)
    why = refusal(real, system)
    if why is not None:
        raise why
    return real


def secret_path(path: str, system: str | None = None) -> bool:
    """A file or folder that must stay closed even inside an allowed folder (for the file tools to come)."""
    why = refusal(os.path.realpath(path), system)
    return why is not None and why.code in ("secret", "system")


# ---------------------------------------------------------------- the list, kept between runs


def bird_home() -> Path:
    return Path(os.environ.get("BIRD_HOME") or (Path.home() / ".bird"))


def folders_file() -> Path:
    return bird_home() / "folders.json"


@dataclass
class Folder:
    path: str
    added: str

    def public(self, system: str) -> dict:
        ok = os.path.isdir(self.path)
        return {
            "path": self.path,
            "label": display(self.path, system),
            "name": os.path.basename(self.path.rstrip("/\\")) or self.path,
            "added": self.added,
            "available": ok,
        }


class FolderStore:
    """The allowed folders. ``path`` None keeps them in memory only (tests, a Bird local that cannot write)."""

    def __init__(self, path: Path | None = None, *, system: str | None = None):
        self.file = path
        self.system = system or system_kind()
        self._lock = threading.Lock()
        self._items: list[Folder] = self._load()

    def _load(self) -> list[Folder]:
        if not self.file:
            return []
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        out: list[Folder] = []
        for it in data.get("folders", []) if isinstance(data, dict) else []:
            if not isinstance(it, dict) or not isinstance(it.get("path"), str):
                continue
            p = it["path"]
            # a hand-edited file is checked like a typed path: a refused folder is never kept
            if not os.path.isabs(p) or refusal(p, self.system) is not None or any(f.path == p for f in out):
                continue
            out.append(Folder(p, str(it.get("added") or "")))
        return out[:MAX_FOLDERS]

    def _save(self) -> None:
        if not self.file:
            return
        self.file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.file.with_name(self.file.name + f".{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "read_only": True, "folders": [vars(x) for x in self._items]}, f, indent=1)
        os.replace(tmp, self.file)
        os.chmod(self.file, stat.S_IRUSR | stat.S_IWUSR)

    def paths(self) -> list[str]:
        with self._lock:
            return [f.path for f in self._items]

    def add(self, raw: str) -> Folder:
        real = validate(raw, self.system)
        with self._lock:
            for f in self._items:
                if f.path == real:
                    raise FolderRefused("already")
                if real.startswith(f.path.rstrip("/\\") + os.sep):
                    raise FolderRefused("inside", parent=display(f.path, self.system))
            if len(self._items) >= MAX_FOLDERS:
                raise FolderRefused("too_many")
            item = Folder(real, time.strftime("%Y-%m-%dT%H:%M:%S%z"))
            before = list(self._items)
            # a parent folder replaces the folders it holds (one line, the same access)
            self._items = [f for f in self._items if not f.path.startswith(real.rstrip("/\\") + os.sep)] + [item]
            try:
                self._save()
            except OSError as e:
                self._items = before
                raise FolderRefused("store") from e
            return item

    def remove(self, raw: str) -> bool:
        s = (raw or "").strip()
        with self._lock:
            keep = [f for f in self._items if f.path != s]
            if len(keep) == len(self._items):
                return False
            before, self._items = self._items, keep
            try:
                self._save()
            except OSError as e:
                self._items = before
                raise FolderRefused("store") from e
            return True

    def allows(self, path: str) -> bool:
        """``path`` (resolved) is inside an allowed folder and is not a secret: for the file tools to come."""
        real = os.path.realpath(path)
        if secret_path(real, self.system):
            return False
        return any(real == p or real.startswith(p.rstrip("/\\") + os.sep) for p in self.paths())

    def suggestion(self) -> dict | None:
        """The Documents folder of the person (the Windows one under WSL), if it exists and is not allowed yet."""
        cand = documents_folder(self.system)
        if not cand or cand in self.paths() or any(cand.startswith(p.rstrip("/\\") + os.sep) for p in self.paths()):
            return None
        return {"path": cand, "label": display(cand, self.system), "name": os.path.basename(cand)}

    def public(self) -> dict:
        with self._lock:
            items = [f.public(self.system) for f in self._items]
        return {
            "folders": items,
            "suggestion": self.suggestion(),
            "system": self.system,
            "example": example_path(self.system),
            "max": MAX_FOLDERS,
            "read_only": True,
        }


def documents_folder(system: str | None = None) -> str | None:
    system = system or system_kind()
    cands: list[str] = []
    if system == "wsl":
        win = windows_home(system)
        if win:
            cands += [win + "/Documents", win + "/OneDrive/Documents"]
    home = Path(_home())
    try:  # the XDG name of the folder (« Documents », « Mes documents »…)
        for line in (home / ".config" / "user-dirs.dirs").read_text(encoding="utf-8").splitlines():
            if line.startswith("XDG_DOCUMENTS_DIR="):
                v = line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home))
                if v.rstrip("/") != str(home):
                    cands.append(v)
    except OSError:
        pass
    cands.append(str(home / "Documents"))
    for c in cands:
        try:
            return validate(c, system)
        except FolderRefused:
            continue
    return None
