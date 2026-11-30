"""Bird local « Mon ordinateur »: the folders the person allows Bird to read (docs/LOCAL.md, docs/ROADMAP.md).

Only Bird local (``scripts/bird_local.py`` → ``local.install``) has this; the hosted deployment never imports it.

- Read only: this module keeps a list of folders, nothing in it writes, moves or deletes a file of the person.
- A folder joins the list only through the person on this machine (``via``): the system's folder chooser, a native
  « Autoriser Bird à lire ce dossier ? » for a shortcut or a typed path (birds/web/local_dialogs.py), or ``--folder``
  at launch. The API layer (birds/web/local.py) never adds one on a call alone.
- The list lives in ``~/.bird/folders.json`` (``$BIRD_HOME`` like the installers, file mode 0600, written atomically);
  each change leaves one line in ``~/.bird/folders-audit.log`` (0600, what and how, never a file's content).
- A folder is accepted only as its real path (symbolic links resolved) that exists, is a directory owned by the
  person, under no folder anyone may write in (without the sticky bit), on this computer's own disk (no network
  share, no mounted or removable disk), and never: the root of a disk, a folder that holds whole homes or the home
  itself (it holds the keys), another person's home, a system folder, a secrets folder (``~/.ssh``, ``~/.gnupg``,
  ``~/.aws``, keyrings…), a hidden folder of the home, Bird's own folders (``$BIRD_HOME``, its settings, where it is
  installed). Bird local run as root (without ``sudo`` from a person's account) grants nothing.
- Under WSL, the Windows folders of the person (``C:\\Users\\<them>\\…``, read as ``/mnt/c/Users/<them>/…``) are
  accepted; the rest of the Windows drives are not.
- Documents, Bureau and Téléchargements are offered as shortcuts (the Windows ones under WSL), never granted without
  the person's answer in the native window.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .local_dialogs import one_line as safe_label

MAX_FOLDERS = 20
MAX_PATH = 1024
COUNT_LIMIT = 2000  # files counted in a folder for the list (« plus de 2 000 fichiers » beyond)
COUNT_BUDGET = 0.15  # seconds spent counting one folder, at most
VIAS = ("picker", "shortcut", "manual", "cli")  # how the person said yes, on this machine

# folders where the operating system and the programs live: refused, and everything inside them too
_POSIX_SYSTEM = (
    "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/boot", "/dev", "/proc", "/sys", "/run",
    "/var", "/opt", "/snap", "/srv", "/root", "/lost+found", "/system", "/library", "/private", "/cores", "/applications",
    "/mnt/wsl", "/mnt/wslg", "/usr/local", "/nix", "/gnu",
)  # fmt: skip
# folders that hold other people's homes or whole disks: refused as such (a folder inside them may be fine)
_POSIX_BROAD = ("/", "/home", "/users", "/mnt", "/media", "/volumes", "/run/media", "/tmp", "/var/tmp")
# removable and mounted disks: refused, and everything inside them
_POSIX_MOUNTS = ("/media", "/run/media")
# the same on a Windows drive (C:\… natively, /mnt/c/… under WSL), relative to the drive's root
_WIN_SYSTEM = (
    "/windows", "/program files", "/program files (x86)", "/programdata", "/$recycle.bin", "/system volume information",
    "/recovery", "/$windows.~bt", "/$windows.~ws", "/msocache", "/perflogs", "/intel", "/amd", "/nvidia",
)  # fmt: skip
_WIN_BROAD = ("", "/users", "/users/public", "/users/default")
_WIN_NOT_PEOPLE = frozenset({"public", "default", "default user", "all users", "defaultapppool"})
# secrets wherever they are: keys, tokens, password stores, keyrings, Bird's own pairing code and settings
_SECRET_NAMES = frozenset(
    {
        ".ssh", ".gnupg", ".gpg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".bird", ".pki", ".gcloud",
        ".terraform.d", ".vault-token", ".netrc", "keyrings", "keychains", ".local", ".config", ".mozilla",
        "appdata", "credentials", ".secrets",
    }
)  # fmt: skip
# file systems of another machine, or of a disk that comes and goes: never read through Bird
_REMOTE_FS = frozenset({"nfs", "nfs4", "cifs", "smb3", "smbfs", "fuse.sshfs", "sshfs", "afpfs", "webdav", "davfs",
                        "fuse.rclone"})  # fmt: skip
_MOUNTED_FS = frozenset({"drvfs", "9p", "vboxsf", "fuseblk", "vfat", "exfat", "msdos", "iso9660", "udf"})
_DRIVE = re.compile(r"^(?:/mnt/([a-z])|([a-z]):)(/.*)?$")
_WIN_INPUT = re.compile(r"^([A-Za-z]):(?:[\\/](.*))?$")
_UNC = ("//", "\\\\", "/\\", "\\/")  # \\server\share, //server/share, and the device paths \\?\ and \\.\

# what the person reads (FR, EN): never a real path (the page may be the hosted chat), always what to do instead
REASONS = {
    "empty": ("Indiquez le chemin d'un dossier.", "Enter the path of a folder."),
    "too_long": ("Ce chemin est trop long.", "This path is too long."),
    "relative": (
        "Indiquez le chemin complet du dossier, par exemple {example}.",
        "Enter the full path of the folder, for example {example}.",
    ),
    "windows_path": (
        "Ce chemin Windows n'existe pas sur ce système : choisissez plutôt le dossier avec « Choisir un dossier… ».",
        "This Windows path does not exist on this system: choose the folder with « Choose a folder… » instead.",
    ),
    "missing": (
        "Ce dossier est introuvable : vérifiez le chemin, ou choisissez-le avec « Choisir un dossier… ».",
        "This folder cannot be found: check the path, or choose it with « Choose a folder… ».",
    ),
    "not_dir": (
        "C'est un fichier, pas un dossier : choisissez le dossier qui le contient.",
        "This is a file, not a folder: choose the folder that holds it.",
    ),
    "root": (
        "Bird n'ouvre pas un disque entier : choisissez plutôt un dossier de documents.",
        "Bird does not open a whole disk: choose a folder of documents instead.",
    ),
    "too_broad": (
        "Ce dossier est trop large (il contient vos clés et vos réglages) : choisissez un de ses sous-dossiers, comme"
        " Documents.",
        "This folder is too broad (it holds your keys and settings): choose one of its subfolders, like Documents.",
    ),
    "system": (
        "Ce dossier contient des réglages du système : choisissez plutôt un dossier de documents.",
        "This folder holds system settings: choose a folder of documents instead.",
    ),
    "secret": (
        "Ce dossier contient des clés, des mots de passe ou des réglages : choisissez plutôt un dossier de documents.",
        "This folder holds keys, passwords or settings: choose a folder of documents instead.",
    ),
    "app": (
        "C'est un dossier de Bird lui-même : choisissez plutôt un dossier de documents.",
        "This is one of Bird's own folders: choose a folder of documents instead.",
    ),
    "other_home": (
        "Ce dossier appartient à une autre personne de cet ordinateur : choisissez un de vos dossiers.",
        "This folder belongs to another person on this computer: choose one of your own folders.",
    ),
    "not_owner": (
        "Ce dossier ne vous appartient pas : choisissez un de vos dossiers.",
        "This folder is not yours: choose one of your own folders.",
    ),
    "unsafe_parent": (
        "Ce dossier se trouve dans un dossier que tout le monde peut modifier : rangez plutôt vos fichiers dans vos"
        " Documents.",
        "This folder is inside a folder anyone may change: keep your files in your Documents instead.",
    ),
    "mount": (
        "Ce dossier est sur un disque externe ou monté : Bird n'ouvre que les dossiers de votre propre disque.",
        "This folder is on an external or mounted disk: Bird only opens folders on your own disk.",
    ),
    "network": (
        "Ce dossier est sur le réseau : Bird n'ouvre que les dossiers de cet ordinateur.",
        "This folder is on the network: Bird only opens folders of this computer.",
    ),
    "root_user": (
        "Bird local tourne avec le compte administrateur : relancez-le avec votre compte habituel pour lui ouvrir"
        " des dossiers.",
        "Bird local runs as the administrator: start it again with your usual account to open folders to it.",
    ),
    "refused": (
        "Bird ne peut pas ouvrir ce dossier : choisissez-le plutôt avec « Choisir un dossier… ».",
        "Bird cannot open this folder: choose it with « Choose a folder… » instead.",
    ),
    "already": ("Ce dossier est déjà dans la liste.", "This folder is already in the list."),
    "inside": (
        "Ce dossier est déjà couvert par « {parent} », qui est dans la liste.",
        "This folder is already covered by « {parent} », which is in the list.",
    ),
    "too_many": (
        "Vous avez déjà {max} dossiers : retirez-en un d'abord.",
        "You already have {max} folders: remove one first.",
    ),
    "not_found": ("Ce dossier n'est plus dans la liste.", "This folder is no longer in the list."),
    "store": (
        "La liste des dossiers n'a pas pu être enregistrée sur ce disque.",
        "The list of folders could not be saved on this disk.",
    ),
    "busy": (
        "Une fenêtre de Bird est déjà ouverte sur votre ordinateur : répondez-y d'abord.",
        "A window of Bird is already open on your computer: answer it first.",
    ),
    "timeout": (
        "La fenêtre est restée ouverte plus de deux minutes : Bird l'a fermée. Recommencez quand vous voulez.",
        "The window stayed open more than two minutes: Bird closed it. Try again whenever you like.",
    ),
    "changed": (
        "Ce dossier a changé pendant que Bird posait la question : rien n'a été ajouté. Recommencez.",
        "This folder changed while Bird was asking: nothing was added. Try again.",
    ),
    "no_window": (
        "Bird local ne peut pas ouvrir de fenêtre sur cet ordinateur : relancez-le avec --folder CHEMIN.",
        "Bird local cannot open a window on this computer: start it again with --folder PATH.",
    ),
}
# refusals that would tell a page what exists on the disk: the network gets the generic one (lot 7: no oracle)
ORACLE_CODES = frozenset({"missing", "not_dir", "mount", "network", "not_owner", "unsafe_parent", "other_home", "app"})


class FolderRefused(ValueError):
    def __init__(self, code: str, **kw):
        super().__init__(code)
        self.code = code
        self.kw = kw

    def message(self, lang: str = "fr", example: str = "") -> str:
        fr, en = REASONS[self.code]
        return (en if lang == "en" else fr).format(
            example=example or "~/Documents", max=MAX_FOLDERS, **{"parent": "", **self.kw}
        )


# ---------------------------------------------------------------- the system, the person and their homes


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


@dataclass(frozen=True)
class Identity:
    """Who Bird local reads for: their user id (None on Windows) and home; ``root`` when it runs as the administrator
    without a person behind it (then nothing is granted)."""

    uid: int | None
    home: str
    root: bool = False


def identity() -> Identity:
    if not hasattr(os, "geteuid"):
        return Identity(None, os.path.realpath(os.path.expanduser("~")))
    uid = os.geteuid()
    if uid != 0:
        return Identity(uid, os.path.realpath(os.path.expanduser("~")))
    sudo = os.environ.get("SUDO_USER") or ""
    if sudo and sudo != "root":
        try:
            import pwd

            pw = pwd.getpwnam(sudo)
            if pw.pw_uid != 0:
                return Identity(pw.pw_uid, os.path.realpath(pw.pw_dir))
        except (KeyError, ImportError):
            pass
    return Identity(0, os.path.realpath(os.path.expanduser("~")), root=True)


def _home() -> str:
    return identity().home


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
        names = [p.name for p in users.iterdir() if p.is_dir() and p.name.lower() not in _WIN_NOT_PEOPLE]
    except OSError:
        return None
    me = (os.environ.get("USER") or "").lower()
    for n in names:
        if n.lower() == me:
            return str(users / n)
    return str(users / names[0]) if len(names) == 1 else None


def _win_profile(system: str) -> str | None:
    """The person's Windows home in the form paths take on this system (/mnt/c/Users/x, C:\\Users\\x), or None."""
    if system == "wsl":
        return windows_home(system)
    if system == "windows":
        return os.environ.get("USERPROFILE") or os.path.realpath(os.path.expanduser("~"))
    return None


def _win_user(system: str) -> str | None:
    prof = _win_profile(system)
    return os.path.basename(prof.replace("\\", "/").rstrip("/")).lower() if prof else None


def example_path(system: str | None = None) -> str:
    """The placeholder of the typed path (never a real path: the page may be the hosted chat)."""
    system = system or system_kind()
    return "C:\\Users\\…\\Documents" if system in ("wsl", "windows") else "~/Documents"


def to_windows(path: str) -> str:
    """/mnt/c/Users/x → C:\\Users\\x (how a WSL path is shown to the person); other paths unchanged."""
    m = re.match(r"^/mnt/([a-z])(/.*)?$", path)
    if not m:
        return path
    return f"{m.group(1).upper()}:" + (m.group(2) or "/").replace("/", "\\")


def display(path: str, system: str | None = None) -> str:
    """The full path as the person knows it (the native window, the terminal): C:\\… under WSL, ~/… in the home."""
    system = system or system_kind()
    if system == "wsl" and path.startswith("/mnt/"):
        return to_windows(path)
    home = _home()
    if system != "windows" and (path == home or path.startswith(home + "/")):
        return "~" + path[len(home) :]
    return path


def short_label(path: str, system: str | None = None) -> str:
    """The short form the page shows: ~/Documents/Rapports, C:\\…\\Documents (the Windows home folded away)."""
    system = system or system_kind()
    prof = _win_profile(system)
    if prof:
        sep = "/" if system == "wsl" else os.sep
        base = prof.rstrip("/\\")
        if path == base or path.startswith(base + sep):
            drive = (to_windows(base) if system == "wsl" else base)[:2]
            rest = path[len(base) :].strip("/\\").replace("/", "\\")
            return f"{drive}\\…\\{rest}" if rest else f"{drive}\\…"
        if system == "wsl" and path.startswith("/mnt/"):
            return to_windows(path)
        if system == "windows":
            return path
    shown = display(path, system)
    parts = shown.split("/")
    if len(parts) > 5:  # /data/a/b/c/d → /data/…/c/d
        shown = "/".join(parts[:2] + ["…"] + parts[-2:])
    return shown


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


def _inside(path: str, root: str) -> bool:
    a, b = _norm(path), _norm(root)
    return a == b or a.startswith(b.rstrip("/") + "/")


def is_unc(path: str) -> bool:
    """A network path (\\\\server\\share, //server/share) or a device path (\\\\?\\, \\\\.\\)."""
    return (path or "").lstrip().startswith(_UNC)


def from_input(raw: str, system: str | None = None) -> str:
    """What the person typed or pasted → an absolute path on this system (quotes, ~ and WSL drive letters)."""
    system = system or system_kind()
    s = (raw or "").strip().strip("\"'").strip()
    if not s:
        raise FolderRefused("empty")
    if len(s) > MAX_PATH or "\x00" in s:
        raise FolderRefused("too_long")
    if is_unc(s):
        raise FolderRefused("network")  # network shares and device paths: never, before anything is looked at
    m = _WIN_INPUT.match(s)
    if m:
        if system == "wsl":
            s = f"/mnt/{m.group(1).lower()}/" + (m.group(2) or "").replace("\\", "/")
        elif system != "windows":
            raise FolderRefused("windows_path")
    s = os.path.expanduser(s)
    if not os.path.isabs(s):
        raise FolderRefused("relative")
    return s


def refusal(
    real: str, system: str | None = None, home: str | None = None, win_user: str | None = None
) -> FolderRefused | None:
    """Why a real (resolved) path may not be allowed, by its name alone, or None. Pure: the tests give it any path."""
    system = system or system_kind()
    if is_unc(real):
        return FolderRefused("network")
    p = _norm(real)
    h = _norm(home or _home())
    if win_user is None and system in ("wsl", "windows"):
        win_user = _win_user(system)
    parts = [x for x in p.split("/") if x]
    # a drive of Windows (natively C:/…, under WSL /mnt/c/…): its own system folders and its homes
    d = _DRIVE.match(p)
    if d and (system in ("wsl", "windows") or d.group(2)):
        rest = (d.group(3) or "").rstrip("/")
        if rest == "":
            return FolderRefused("root")
        if _under(rest, _WIN_SYSTEM):
            return FolderRefused("system")
        if rest in _WIN_BROAD:
            return FolderRefused("too_broad")
        rparts = [x for x in rest.split("/") if x]
        if len(rparts) >= 2 and rparts[0] == "users":
            if rparts[1] in _WIN_NOT_PEOPLE:
                return FolderRefused("too_broad")
            if rparts[1] != win_user:  # another account, or an account Bird cannot tell is the person's: closed
                return FolderRefused("other_home")
            if len(rparts) == 2:
                return FolderRefused("too_broad")  # C:\Users\<name>: the Windows home
            if rparts[2] in _SECRET_NAMES or rparts[2].startswith("."):
                return FolderRefused("secret")
    else:
        if p == "/":
            return FolderRefused("root")
        if p in _POSIX_BROAD:
            return FolderRefused("too_broad")
        if _under(p, _POSIX_SYSTEM) and not _inside(p, h):
            return FolderRefused("system")
        if _under(p, _POSIX_MOUNTS) or (system == "mac" and len(parts) >= 2 and parts[0] == "volumes"):
            return FolderRefused("mount")
        # /home/<someone else>, /Users/<someone else>: another person's home
        if len(parts) >= 2 and parts[0] in ("home", "users") and not _inside(h, f"/{parts[0]}/{parts[1]}"):
            return FolderRefused("other_home")
    if any(x in _SECRET_NAMES for x in parts) or "/.config/gh" in p:
        return FolderRefused("secret")
    # the home itself, or a folder that holds it, is too broad: it holds ~/.ssh and the settings of every program
    if _inside(h, p):
        return FolderRefused("too_broad")
    if p.startswith(h + "/"):
        first = p[len(h) + 1 :].split("/", 1)[0]
        if first.startswith(".") or (system == "mac" and first == "library"):
            return FolderRefused("secret")
    return None


# -- what only this machine can tell: mounts, owners, other people, Bird's own folders

_mounts_cache: list = [0.0, []]


def _mounts() -> list[tuple[str, str]]:
    """(mount point, file system) from /proc/mounts, longest first; cached a few seconds."""
    now = time.monotonic()
    if now - _mounts_cache[0] < 5 and _mounts_cache[1]:
        return _mounts_cache[1]
    out: list[tuple[str, str]] = []
    try:
        for line in Path("/proc/mounts").read_text(encoding="utf-8", errors="replace").splitlines():
            f = line.split()
            if len(f) >= 3:
                out.append((f[1].replace("\\040", " "), f[2].lower()))
    except OSError:
        pass
    out.sort(key=lambda m: -len(m[0]))
    _mounts_cache[0], _mounts_cache[1] = now, out
    return out


def _fs_of(path: str) -> str:
    for mp, fs in _mounts():
        if path == mp or path.startswith(mp.rstrip("/") + "/"):
            return fs
    return ""


def _other_homes(me: Identity) -> list[str]:
    try:
        import pwd
    except ImportError:
        return []
    out = []
    for pw in pwd.getpwall():
        if me.uid is not None and pw.pw_uid == me.uid:
            continue
        h = os.path.realpath(pw.pw_dir or "/")
        n = _norm(h)
        if n in _POSIX_BROAD or _under(n, _POSIX_SYSTEM) or _inside(me.home, h) or not os.path.isdir(h):
            continue
        out.append(h)
    return out


def _bird_folders() -> list[tuple[str, bool]]:
    """Bird's own folders: (real path, refused also when a granted folder would hold it)."""
    from . import local

    install = Path(__file__).resolve().parents[2]
    out = [(str(bird_home()), True), (str(local.code_file().parent), True), (str(install), False), (sys.prefix, False)]
    return [(os.path.realpath(p), holds) for p, holds in out]


def machine_refusal(real: str, system: str | None = None, me: Identity | None = None) -> FolderRefused | None:
    """Why this real folder may not be allowed, by what this machine says of it, or None."""
    system = system or system_kind()
    me = me or identity()
    if me.root:
        return FolderRefused("root_user")
    for path, holds in _bird_folders():
        if _inside(real, path) or (holds and _inside(path, real)):
            return FolderRefused("app")
    if system == "windows":
        return None  # a drive letter is the person's disk; network paths were refused by name
    prof = _win_profile(system) if system == "wsl" else None
    if prof and _inside(real, prof):
        return None  # the person's Windows folders, on the Windows disk WSL mounts (drvfs: no owners to read)
    for h in _other_homes(me):
        if _inside(real, h):
            return FolderRefused("other_home")
    fs = _fs_of(real)
    if fs in _REMOTE_FS:
        return FolderRefused("network")
    if fs in _MOUNTED_FS:
        return FolderRefused("mount")
    a = real
    while True:  # a mount point at or above the folder, except those that hold the home (a /home partition)
        if a not in ("/", "") and os.path.ismount(a) and not _inside(me.home, a):
            return FolderRefused("mount")
        parent = os.path.dirname(a)
        if parent == a:
            break
        a = parent
    try:
        st = os.stat(real)
        if me.uid is not None and st.st_uid != me.uid:
            return FolderRefused("not_owner")
        a = real
        while True:  # anyone may change a folder above it (no sticky bit): the folder could be swapped
            sa = os.stat(a)
            if sa.st_mode & stat.S_IWOTH and not sa.st_mode & stat.S_ISVTX:
                return FolderRefused("unsafe_parent")
            parent = os.path.dirname(a)
            if parent == a:
                break
            a = parent
    except OSError:
        return FolderRefused("missing")
    return None


def validate(raw: str, system: str | None = None) -> str:
    """The real path of a folder that may be allowed, or raise ``FolderRefused`` with the reason."""
    system = system or system_kind()
    path = from_input(raw, system)
    # the typed path first, by its name alone: never even look inside a refused one, and the same answer whether it
    # exists or not (no oracle on what is on the disk)
    early = refusal(os.path.abspath(path), system)
    if early is not None:
        raise early
    real = os.path.realpath(path)
    if is_unc(real):
        raise FolderRefused("network")
    if not os.path.exists(real):
        raise FolderRefused("missing")
    if not os.path.isdir(real):
        raise FolderRefused("not_dir")
    why = refusal(real, system) or machine_refusal(real, system)
    if why is not None:
        raise why
    return real


def secret_path(path: str, system: str | None = None) -> bool:
    """A file or folder that must stay closed even inside an allowed folder (for the file tools to come)."""
    why = refusal(os.path.realpath(path), system)
    return why is not None and why.code in ("secret", "system", "network", "other_home", "mount")


# files that hold keys, passwords or sessions, whatever folder they sit in: closed even inside an allowed folder
_SECRET_FILES = frozenset({"wallet.dat", "login data", "key3.db", "key4.db", "logins.json", "credentials.json",
                           "secrets.json", "secrets.yaml", "secrets.yml", "authorized_keys", "known_hosts",
                           "master.key", "ntuser.dat"})  # fmt: skip
_SECRET_ENDS = (".kdbx", ".kdb", ".pem", ".key", ".p12", ".pfx", ".ppk", ".jks", ".keystore", ".keychain",
                ".keychain-db", ".agekey", ".ovpn", ".gpg", ".pgp", ".asc", ".wallet")  # fmt: skip
_SECRET_STARTS = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")


def secret_name(name: str) -> bool:
    """One name of a path, below an allowed folder, that stays closed: anything hidden (.env, .git, .npmrc, .pgpass), a
    key, a password store, a browser's saved logins."""
    n = name.lower()
    return n.startswith(".") or n in _SECRET_FILES or n.endswith(_SECRET_ENDS) or n.startswith(_SECRET_STARTS)


# ---------------------------------------------------------------- shortcuts: Documents, Bureau, Téléchargements

SHORTCUTS = {
    "documents": ("Documents", "Documents"),
    "desktop": ("Bureau", "Desktop"),
    "downloads": ("Téléchargements", "Downloads"),
}
_XDG = {"documents": "XDG_DOCUMENTS_DIR", "desktop": "XDG_DESKTOP_DIR", "downloads": "XDG_DOWNLOAD_DIR"}
_PLAIN = {"documents": ("Documents",), "desktop": ("Desktop", "Bureau"), "downloads": ("Downloads", "Téléchargements")}


def _nonempty(path: str) -> bool:
    try:
        with os.scandir(path) as it:
            return any(True for _ in it)
    except OSError:
        return False


def shortcut_candidates(key: str, system: str | None = None) -> list[str]:
    """Where the person's Documents / Desktop / Downloads are on this machine, best first (the Windows ones under
    WSL; OneDrive's when Windows keeps them there)."""
    system = system or system_kind()
    out: list[str] = []
    prof = _win_profile(system)
    if prof:
        if system == "wsl":
            base = prof.rstrip("/")

            def join(*a):
                return "/".join((base, *a))
        else:

            def join(*a):
                return os.path.join(prof, *a)

        plain = join(_PLAIN[key][0])
        if key != "downloads":  # OneDrive moves Documents and the Desktop (not Downloads) when its backup is on
            onedrive = join("OneDrive", _PLAIN[key][0])
            if _nonempty(onedrive) and not _nonempty(plain):
                out.append(onedrive)
        out.append(plain)
        if system == "windows":
            return out
    home = Path(_home())
    try:  # the XDG name of the folder (« Documents », « Bureau »…)
        for line in (home / ".config" / "user-dirs.dirs").read_text(encoding="utf-8").splitlines():
            if line.startswith(_XDG[key] + "="):
                v = line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home))
                if v.rstrip("/") != str(home):
                    out.append(v)
    except OSError:
        pass
    out += [str(home / n) for n in _PLAIN[key]]
    return out


def shortcut_path(key: str, system: str | None = None) -> str | None:
    """The real path of a shortcut that may be allowed, or None."""
    if key not in SHORTCUTS:
        return None
    for c in shortcut_candidates(key, system):
        try:
            return validate(c, system)
        except FolderRefused:
            continue
    return None


def count_files(path: str, limit: int = COUNT_LIMIT, budget: float = COUNT_BUDGET) -> dict:
    """{"n": files Bird could read here, "more": True when it stopped at ``limit`` or after ``budget`` seconds}.
    Hidden folders and secrets are not counted (they stay closed); links are not followed."""
    n, end, stack = 0, time.monotonic() + budget, [path]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    name = e.name
                    if name.startswith(".") or name.lower() in _SECRET_NAMES:
                        continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            n += 1
                    except OSError:
                        continue
                    if n >= limit or time.monotonic() > end:
                        return {"n": n, "more": True}
        except OSError:
            continue
    return {"n": n, "more": False}


# ---------------------------------------------------------------- the list, kept between runs


def bird_home() -> Path:
    return Path(os.environ.get("BIRD_HOME") or (Path.home() / ".bird"))


def folders_file() -> Path:
    return bird_home() / "folders.json"


def folder_id(path: str) -> str:
    """What the page names a folder by (never its real path): a short hash of it."""
    return hashlib.sha256(path.encode("utf-8", "surrogatepass")).hexdigest()[:16]


@dataclass
class Folder:
    path: str
    added: str
    via: str = ""

    @property
    def id(self) -> str:
        return folder_id(self.path)

    def public(self, system: str, files: dict | None = None) -> dict:
        ok = os.path.isdir(self.path)
        out = {
            "id": self.id,
            "label": safe_label(short_label(self.path, system)),
            "name": safe_label(os.path.basename(self.path.rstrip("/\\")) or short_label(self.path, system)),
            "added": self.added,
            "available": ok,
        }
        if ok and files is not None:
            out["files"] = files
        return out


class FolderStore:
    """The allowed folders. ``path`` None keeps them in memory only (tests, a Bird local that cannot write)."""

    def __init__(self, path: Path | None = None, *, system: str | None = None):
        self.file = path
        self.system = system or system_kind()
        self._lock = threading.Lock()
        self._counts: dict[str, tuple[float, dict]] = {}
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
            out.append(Folder(p, str(it.get("added") or ""), str(it.get("via") or "")))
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

    def audit(self, action: str, via: str, outcome: str, path: str | None = None, origin: str = "") -> None:
        """One line per change or refusal in folders-audit.log (0600): when, what, how; never a file's content."""
        if not self.file:
            return
        line = {"t": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "action": action, "via": via, "outcome": outcome}
        if origin:
            line["origin"] = origin
        if path:
            line["folder"] = display(path, self.system)
        try:
            log = self.file.with_name("folders-audit.log")
            self.file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, stat.S_IRUSR | stat.S_IWUSR)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
            os.chmod(log, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass

    def paths(self) -> list[str]:
        with self._lock:
            return [f.path for f in self._items]

    def check(self, real: str) -> None:
        """Raise ``FolderRefused`` when ``real`` cannot join the list as it is now (already there, covered, full)."""
        with self._lock:
            self._check(real)

    def _check(self, real: str) -> None:
        for f in self._items:
            if f.path == real:
                raise FolderRefused("already")
            if real.startswith(f.path.rstrip("/\\") + os.sep):
                raise FolderRefused("inside", parent=f.public(self.system)["name"])
        if len(self._items) >= MAX_FOLDERS:
            raise FolderRefused("too_many")

    def add(self, raw: str, *, via: str, exact: bool = False) -> Folder:
        """Add a folder the person chose or confirmed on this machine (``via``: one of ``VIAS``). ``exact``: ``raw``
        is the real path the person was shown in the question; if it resolves elsewhere now (swapped for a link while
        the window was open), nothing is added."""
        if via not in VIAS:
            raise ValueError(f"a folder is added only through the person on this machine, not {via!r}")
        real = validate(raw, self.system)
        if exact and real != raw:
            self.audit("add", via, "changed", raw)
            raise FolderRefused("changed")
        with self._lock:
            self._check(real)
            item = Folder(real, time.strftime("%Y-%m-%dT%H:%M:%S%z"), via)
            before = list(self._items)
            # a parent folder replaces the folders it holds (one line, the same access)
            self._items = [f for f in self._items if not f.path.startswith(real.rstrip("/\\") + os.sep)] + [item]
            try:
                self._save()
            except OSError as e:
                self._items = before
                raise FolderRefused("store") from e
        self.audit("add", via, "ok", real)
        return item

    def remove(self, fid: str) -> Folder | None:
        s = (fid or "").strip()
        with self._lock:
            gone = [f for f in self._items if f.id == s]
            if not gone:
                return None
            before, self._items = self._items, [f for f in self._items if f.id != s]
            try:
                self._save()
            except OSError as e:
                self._items = before
                raise FolderRefused("store") from e
        self.audit("remove", "page", "ok", gone[0].path)
        return gone[0]

    def allows(self, path: str) -> bool:
        """``path`` (resolved) is inside an allowed folder and is not a secret: for the file tools to come."""
        real = os.path.realpath(path)
        if secret_path(real, self.system):
            return False
        for p in self.paths():
            root = p.rstrip("/\\")
            if real == p or real.startswith(root + os.sep):
                # below the folder the person chose: nothing hidden, no key, no password store
                return not any(secret_name(x) for x in re.split(r"[/\\]+", real[len(root) :]) if x)
        return False

    def _files(self, path: str) -> dict:
        now = time.monotonic()
        got = self._counts.get(path)
        if got and now - got[0] < 30:
            return got[1]
        res = count_files(path)
        self._counts[path] = (now, res)
        return res

    def shortcuts(self, lang: str = "fr") -> list[dict]:
        """Documents, Bureau, Téléchargements: those that exist here and are not in the list (or covered) yet."""
        have = self.paths()
        out = []
        for key, names in SHORTCUTS.items():
            p = shortcut_path(key, self.system)
            if not p or any(p == q or p.startswith(q.rstrip("/\\") + os.sep) for q in have):
                continue
            name = names[1] if lang == "en" else names[0]
            out.append({"key": key, "name": name, "label": short_label(p, self.system)})
        return out

    def public(self, lang: str = "fr") -> dict:
        with self._lock:
            items = list(self._items)
        return {
            "folders": [f.public(self.system, self._files(f.path) if os.path.isdir(f.path) else None) for f in items],
            "shortcuts": self.shortcuts(lang),
            "system": self.system,
            "example": example_path(self.system),
            "max": MAX_FOLDERS,
            "read_only": True,
            # no tool reads these folders yet (the file search of the secure mode, docs/SECURE_MODE.md): the page
            # says « Bientôt », never that Bird reads them. True the day the tool exists, here and nowhere else
            "search": False,
        }
