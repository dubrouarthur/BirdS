"""Bird local « Mon ordinateur »: the real windows of the person's system (docs/LOCAL.md, lot 7 of the audit).

A folder joins the list only through the person, on this machine: the system's own folder chooser (the choice is the
consent), or a native « Autoriser Bird à lire ce dossier ? » (Oui / Non) for a shortcut or a typed path, or
``--folder`` at launch. A call to the API alone never adds a folder, even from the paired hosted chat.

- Windows: PowerShell, the modern Explorer chooser (IFileOpenDialog, FOS_PICKFOLDERS) with FolderBrowserDialog as a
  fallback, MessageBox for the question. Under WSL the same through ``powershell.exe``, the answer turned back into a
  WSL path with ``wslpath -u``.
- macOS: ``osascript -l JavaScript`` (choose folder, display dialog).
- Linux: ``zenity``, else ``kdialog``, else tkinter; the terminal of Bird local answers the question when no window
  can be shown and it runs in one.

Never a shell, and never a word from the page in the command line: every command is a constant list; the only
variable text (the title, the question and the folder's name, chosen by this process, in FR or EN) travels in
environment variables the dialog reads. One window at a time; two minutes, then it is closed.
"""

from __future__ import annotations

import base64
import os
import select
import shutil
import subprocess
import sys
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

TIMEOUT = 120.0  # seconds a window stays open before Bird closes it
ENV_TITLE = "BIRD_DLG_TITLE"
ENV_TEXT = "BIRD_DLG_TEXT"
ENV_YES = "BIRD_DLG_YES"
ENV_NO = "BIRD_DLG_NO"
_ENV_KEYS = (ENV_TITLE, ENV_TEXT, ENV_YES, ENV_NO)

TEXTS = {
    "pick_title": ("Choisir un dossier pour Bird", "Choose a folder for Bird"),
    "confirm_title": ("Bird", "Bird"),
    "confirm_text": (
        "Autoriser Bird à lire ce dossier ?\n\n{label}\n\nLecture seule : Bird ne modifie, ne déplace ni ne supprime"
        " aucun fichier, et rien ne quitte votre ordinateur.",
        "Allow Bird to read this folder?\n\n{label}\n\nRead only: Bird never changes, moves or deletes a file, and"
        " nothing leaves your computer.",
    ),
    "yes": ("Autoriser", "Allow"),
    "no": ("Non", "No"),
    "terminal": ("Autoriser Bird à lire {label} ? [o/N] ", "Allow Bird to read {label}? [y/N] "),
}


def text(key: str, lang: str, **kw) -> str:
    fr, en = TEXTS[key]
    return (en if lang == "en" else fr).format(**kw)


def one_line(label: str) -> str:
    """A folder's name as the person may safely read it: one line, left to right. A name is text from the disk (an
    archive, a download): its line breaks, control characters (a terminal escape), invisible and direction-changing
    characters become « ? », so that it can never rewrite the question around it."""
    return "".join("?" if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") else c for c in label)


class DialogBusy(RuntimeError):
    """Another window of Bird is already open on this computer."""


class DialogTimeout(RuntimeError):
    """The window stayed open longer than ``TIMEOUT``: Bird closed it."""


class DialogUnavailable(RuntimeError):
    """No window can be shown on this computer (no desktop, no terminal)."""


Runner = Callable[..., subprocess.CompletedProcess]


def _run(argv: list[str], *, env: dict, timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603 — a constant argv, never a shell
        argv, env=env, timeout=timeout, capture_output=True, text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL, check=False,
    )  # fmt: skip


# ---------------------------------------------------------------- the scripts (constants: nothing from the page)

_PS_PICK = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true; $owner.ShowInTaskbar = $false; $owner.Opacity = 0
$owner.StartPosition = 'CenterScreen'; $owner.Show(); $owner.Activate()
$title = $env:BIRD_DLG_TITLE
$picked = $null
try {
  Add-Type -Language CSharp -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public static class BirdPick {
  [ComImport, Guid("DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7")] class FileOpenDialogRCW {}
  [ComImport, Guid("42f85136-db7e-439c-85f1-e4075d135fc8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IFileOpenDialog {
    [PreserveSig] int Show(IntPtr hwndOwner);
    void SetFileTypes(uint c, IntPtr spec); void SetFileTypeIndex(uint i); void GetFileTypeIndex(out uint i);
    void Advise(IntPtr e, out uint cookie); void Unadvise(uint cookie);
    void SetOptions(uint fos); void GetOptions(out uint fos);
    void SetDefaultFolder(IShellItem si); void SetFolder(IShellItem si); void GetFolder(out IShellItem si);
    void GetCurrentSelection(out IShellItem si);
    void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string n); void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string n);
    void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string t);
    void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string t);
    void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string t);
    void GetResult(out IShellItem si);
  }
  [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IShellItem {
    void BindToHandler(IntPtr pbc, ref Guid bhid, ref Guid riid, out IntPtr ppv); void GetParent(out IShellItem si);
    void GetDisplayName(uint sigdn, [MarshalAs(UnmanagedType.LPWStr)] out string name);
  }
  public static string Pick(IntPtr owner, string title) {
    IFileOpenDialog d = (IFileOpenDialog)new FileOpenDialogRCW();
    uint o; d.GetOptions(out o); d.SetOptions(o | 0x20u | 0x40u | 0x800u);
    if (!String.IsNullOrEmpty(title)) d.SetTitle(title);
    if (d.Show(owner) != 0) return "";
    IShellItem item; d.GetResult(out item);
    string path; item.GetDisplayName(0x80058000u, out path);
    return path;
  }
}
'@
  $picked = [BirdPick]::Pick($owner.Handle, $title)
} catch {
  $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
  $dlg.Description = $title; $dlg.ShowNewFolderButton = $false
  if ($dlg.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { $picked = $dlg.SelectedPath } else { $picked = '' }
}
$owner.Close()
if ([string]::IsNullOrEmpty($picked)) { exit 1 }
[Console]::Out.Write($picked)
exit 0
"""

_PS_CONFIRM = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true; $owner.ShowInTaskbar = $false; $owner.Opacity = 0
$owner.StartPosition = 'CenterScreen'; $owner.Show(); $owner.Activate()
$r = [System.Windows.Forms.MessageBox]::Show($owner, $env:BIRD_DLG_TEXT, $env:BIRD_DLG_TITLE,
  [System.Windows.Forms.MessageBoxButtons]::YesNo, [System.Windows.Forms.MessageBoxIcon]::Question,
  [System.Windows.Forms.MessageBoxDefaultButton]::Button2)
$owner.Close()
if ($r -eq [System.Windows.Forms.DialogResult]::Yes) { exit 0 } else { exit 1 }
"""

_JXA_PICK = """
ObjC.import('stdlib');
var app = Application.currentApplication(); app.includeStandardAdditions = true; app.activate();
var out = '';
try { out = app.chooseFolder({withPrompt: $.getenv('BIRD_DLG_TITLE')}).toString(); } catch (e) { $.exit(1); }
out;
"""

_JXA_CONFIRM = """
ObjC.import('stdlib');
var app = Application.currentApplication(); app.includeStandardAdditions = true; app.activate();
var yes = $.getenv('BIRD_DLG_YES'), no = $.getenv('BIRD_DLG_NO');
try {
  var r = app.displayDialog($.getenv('BIRD_DLG_TEXT'), {withTitle: $.getenv('BIRD_DLG_TITLE'), buttons: [no, yes],
    cancelButton: no, withIcon: 'note'});
  r.buttonReturned === yes ? 'yes' : $.exit(1);
} catch (e) { $.exit(1); }
"""

_TK = """
import os, sys
import tkinter
from tkinter import filedialog, messagebox
root = tkinter.Tk(); root.withdraw(); root.attributes('-topmost', True)
if sys.argv[1] == 'pick':
    p = filedialog.askdirectory(parent=root, title=os.environ.get('BIRD_DLG_TITLE', ''), mustexist=True)
    sys.stdout.write(p or ''); sys.exit(0 if p else 1)
ok = messagebox.askyesno(os.environ.get('BIRD_DLG_TITLE', ''), os.environ.get('BIRD_DLG_TEXT', ''), parent=root,
                         default='no')
sys.exit(0 if ok else 1)
"""


def _ps_argv(exe: str, script: str) -> list[str]:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return [exe, "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded]


# ---------------------------------------------------------------- the dialogs of this machine


@dataclass
class Backend:
    name: str  # "windows", "wsl", "mac", "zenity", "kdialog", "tk"
    exe: str


class Dialogs:
    """The native windows Bird local may open. ``run``, ``which`` and ``env`` are the machine (the tests give theirs).

    ``choose(lang)`` → the folder the person chose (a path of this system), or None when they closed the window.
    ``confirm(label, lang)`` → True only when the person answered « Autoriser ». Both raise ``DialogBusy`` while
    another window is open, ``DialogTimeout`` after ``TIMEOUT``, ``DialogUnavailable`` when nothing can be shown."""

    def __init__(
        self,
        system: str,
        *,
        run: Runner | None = None,
        which: Callable[[str], str | None] | None = None,
        env: dict | None = None,
        terminal: Callable[[], bool] | None = None,
        timeout: float | None = None,
    ):
        self.system = system
        self._run = run or _run
        self._which = which or shutil.which
        self._env = dict(os.environ if env is None else env)
        self._terminal = terminal or _stdin_is_terminal
        self.timeout = TIMEOUT if timeout is None else timeout
        self._lock = threading.Lock()

    # -- what this machine has

    def backend(self) -> Backend | None:
        s = self.system
        if s == "windows":
            exe = self._which("powershell.exe") or self._which("powershell")
            return Backend("windows", exe) if exe else None
        if s == "wsl":
            exe = self._which("powershell.exe") or _first_file(
                "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
            )
            if exe:
                return Backend("wsl", exe)
        if s == "mac":
            exe = self._which("osascript")
            return Backend("mac", exe) if exe else None
        # Linux (and WSL without Windows' PowerShell): a desktop is needed for a window
        if not (self._env.get("DISPLAY") or self._env.get("WAYLAND_DISPLAY")):
            return None
        for name in ("zenity", "kdialog"):
            exe = self._which(name)
            if exe:
                return Backend(name, exe)
        if _has_tk():
            return Backend("tk", sys.executable)
        return None

    def capabilities(self) -> dict:
        """What the panel may offer: the chooser (a window), and how a shortcut or a typed path is confirmed."""
        b = self.backend()
        if b:
            return {"picker": True, "confirm": "dialog"}
        if self.system != "windows" and self._terminal():
            return {"picker": False, "confirm": "terminal"}
        return {"picker": False, "confirm": None}

    # -- the windows

    def choose(self, lang: str = "fr") -> str | None:
        b = self.backend()
        if not b:
            raise DialogUnavailable("no folder chooser on this computer")
        env = self._dialog_env(b, {ENV_TITLE: text("pick_title", lang)})
        with self._one():
            if b.name in ("windows", "wsl"):
                argv = _ps_argv(b.exe, _PS_PICK)
            elif b.name == "mac":
                argv = [b.exe, "-l", "JavaScript", "-e", _JXA_PICK]
            elif b.name == "zenity":
                argv = [b.exe, "--file-selection", "--directory", "--title=" + text("pick_title", lang)]
            elif b.name == "kdialog":
                argv = [b.exe, "--title", text("pick_title", lang), "--getexistingdirectory", _home_dir()]
            else:
                argv = [b.exe, "-I", "-c", _TK, "pick"]
            r = self._call(argv, env)
        if r.returncode != 0:
            return None
        out = (r.stdout or "").strip().strip("\x00").rstrip("\r\n")
        if not out:
            return None
        if b.name == "wsl":
            return self._from_windows(out)
        return out

    def confirm(self, label: str, lang: str = "fr") -> bool:
        label = one_line(label)
        b = self.backend()
        if not b:
            if self.system != "windows" and self._terminal():
                with self._one():
                    return _ask_terminal(text("terminal", lang, label=label), self.timeout)
            raise DialogUnavailable("no window and no terminal to ask on this computer")
        body = text("confirm_text", lang, label=label)
        env = self._dialog_env(
            b,
            {ENV_TITLE: text("confirm_title", lang), ENV_TEXT: body, ENV_YES: text("yes", lang),
             ENV_NO: text("no", lang)},
        )  # fmt: skip
        with self._one():
            if b.name in ("windows", "wsl"):
                argv = _ps_argv(b.exe, _PS_CONFIRM)
            elif b.name == "mac":
                argv = [b.exe, "-l", "JavaScript", "-e", _JXA_CONFIRM]
            elif b.name == "zenity":
                # one argv element each, glued to its option (never read as another option), markup off
                argv = [b.exe, "--question", "--no-markup", "--default-cancel", "--title=" + text("confirm_title", lang),
                        "--text=" + body, "--ok-label=" + text("yes", lang), "--cancel-label=" + text("no", lang)]  # fmt: skip
            elif b.name == "kdialog":
                argv = [b.exe, "--title", text("confirm_title", lang), "--yesno", body]
            else:
                argv = [b.exe, "-I", "-c", _TK, "confirm"]
            r = self._call(argv, env)
        return r.returncode == 0

    # -- helpers

    def _one(self):
        if not self._lock.acquire(blocking=False):
            raise DialogBusy("a window of Bird is already open")
        return _Release(self._lock)

    def _call(self, argv: list[str], env: dict) -> subprocess.CompletedProcess:
        try:
            return self._run(argv, env=env, timeout=self.timeout)
        except subprocess.TimeoutExpired as e:
            raise DialogTimeout("the window stayed open too long") from e
        except OSError as e:
            raise DialogUnavailable(str(e)) from e

    def _dialog_env(self, b: Backend, values: dict) -> dict:
        env = {k: v for k, v in self._env.items() if k not in _ENV_KEYS}
        env.update(values)
        if b.name == "wsl":  # Windows programs started from WSL see only the variables WSLENV names
            names = [x for x in (env.get("WSLENV") or "").split(":") if x and x.split("/")[0] not in _ENV_KEYS]
            env["WSLENV"] = ":".join(names + [k + "/u" for k in values])
        return env

    def _from_windows(self, win: str) -> str | None:
        """A path the Windows chooser gave → the same folder seen from WSL (``wslpath -u``); network paths: None."""
        if win.startswith(("\\\\", "//", "-")):
            return win if win.startswith(("\\\\", "//")) else None  # a share: refused by the checks, said clearly
        exe = self._which("wslpath")
        if exe:
            try:
                r = self._run([exe, "-u", win], env=self._env, timeout=10)
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout.strip()
            except (subprocess.TimeoutExpired, OSError):
                pass
        if len(win) >= 2 and win[1] == ":" and win[0].isalpha():
            return f"/mnt/{win[0].lower()}/" + win[3:].replace("\\", "/")
        return None


class _Release:
    def __init__(self, lock: threading.Lock):
        self._lock = lock

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._lock.release()
        return False


def _first_file(path: str) -> str | None:
    return path if os.path.isfile(path) else None


def _home_dir() -> str:
    return os.path.realpath(os.path.expanduser("~"))


def _has_tk() -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec("tkinter") is not None
    except (ImportError, ValueError):
        return False


def _stdin_is_terminal() -> bool:
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (ValueError, OSError):
        return False


def _ask_terminal(prompt: str, timeout: float) -> bool:
    """The question in the terminal Bird local runs in (no desktop): « o » / « y » within ``timeout``, else no."""
    try:
        sys.stdout.write("\n  " + prompt)
        sys.stdout.flush()
        ready, _, _ = select.select([sys.stdin], [], [], timeout)
        if not ready:
            sys.stdout.write("\n")
            raise DialogTimeout("no answer in the terminal")
        answer = sys.stdin.readline().strip().lower()
    except (OSError, ValueError) as e:
        raise DialogUnavailable(str(e)) from e
    return answer in ("o", "oui", "y", "yes")
