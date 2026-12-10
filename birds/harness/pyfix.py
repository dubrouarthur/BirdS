"""Run → observe → fix: what Bird's model reads when the program it ran on its computer failed.

``run_python`` used to hand the model the last 1 500 characters of stderr and nothing else. A small model then
re-sent the same program, guessed at the line, re-imported a package that cannot be installed, or gave up. Here the
harness reads the REAL traceback the runner returned (never the model's text) and gives the model what a developer
looks at first:

- the error, the line of ITS program where it happened (the last frame in ``.bird_run.py``, or ``<string>`` for the
  local mode), that line and its neighbours quoted from the code it sent;
- one hint grounded in facts the harness holds: the packages installed on the runner, the files really in the
  working folder, the columns of a CSV the person attached, that every call starts a new Python process, that the
  computer has no network;
- how many attempts are left (``MAX_FAILURES``): the loop is bounded, and after the last one the model is told to stop
  and say what failed.

A syntax error is found before anything is sent (``preflight``: ``compile`` only, the code is never executed on the
application's machine), with the same feedback and the same count.

Pure functions; no I/O except ``csv_columns`` (the first line of a file of the conversation). The hints are hints:
the model decides how to fix its program.
"""

from __future__ import annotations

import csv
import difflib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

MAX_FAILURES = 3  # failed runs in one request before run_python refuses to run again (the model then explains)
SCRIPT_NAMES = (".bird_run.py", "<string>")  # the program as the runner (and the local mode) names it in a traceback

# what Bird Runner's image installs (deploy/runner/Dockerfile): said to the model when an import fails
INSTALLED = ("numpy", "pandas", "matplotlib", "scipy", "sympy", "seaborn", "scikit-learn (sklearn)", "statsmodels",
             "openpyxl", "xlsxwriter", "python-docx (docx)", "python-pptx (pptx)", "pypdf", "pymupdf (fitz)",
             "pypdfium2", "pillow (PIL)", "reportlab", "img2pdf", "pdf2image", "qrcode", "beautifulsoup4 (bs4)",
             "lxml")  # fmt: skip
# the usual aliases: « name 'np' is not defined » means « import numpy as np » is missing
ALIASES = {"np": "import numpy as np", "pd": "import pandas as pd", "plt": "import matplotlib.pyplot as plt",
           "sns": "import seaborn as sns", "sp": "import scipy as sp", "stats": "from scipy import stats",
           "math": "import math", "random": "import random", "datetime": "import datetime", "os": "import os",
           "json": "import json", "re": "import re", "csv": "import csv", "statistics": "import statistics",
           "Path": "from pathlib import Path", "sym": "import sympy as sym", "sympy": "import sympy",
           "Counter": "from collections import Counter", "defaultdict": "from collections import defaultdict",
           "date": "from datetime import date", "timedelta": "from datetime import timedelta"}  # fmt: skip
# APIs that moved or were removed in the versions the runner installs (a model trained on older code writes them)
MOVED = (
    (re.compile(r"'DataFrame' object has no attribute 'append'|'Series' object has no attribute 'append'"),
     "pandas 2 removed DataFrame.append: build a list of rows and call pd.concat([df, pd.DataFrame(rows)]) once."),
    (re.compile(r"has no attribute 'iteritems'"), "pandas 2 renamed iteritems to items()."),
    (re.compile(r"module 'numpy' has no attribute '(?:float|int|bool|object|str)'"),
     "numpy removed np.float, np.int, np.bool: use the built-in float, int, bool (or np.float64)."),
    (re.compile(r"'seaborn' is not a valid package style|style .?seaborn"),
     "matplotlib renamed the seaborn styles: use plt.style.use('seaborn-v0_8') or sns.set_theme()."),
    (re.compile(r"unexpected keyword argument 'line_terminator'"), "pandas 2 renamed line_terminator to lineterminator."),
    (re.compile(r"has no attribute 'get_cmap'"), "matplotlib 3.9 moved get_cmap: use matplotlib.colormaps['viridis']."),
    (re.compile(r"Could not interpret value `[^`]*` for parameter|Could not interpret input"),
     "seaborn could not find that column: check the exact column names (print(df.columns.tolist()))."),
)  # fmt: skip
_NETWORK = re.compile(
    r"(?:ConnectionError|URLError|gaierror|NameResolutionError|MaxRetryError|ConnectTimeout|"
    r"Temporary failure in name resolution|Network is unreachable|Name or service not known|"
    r"Failed to establish a new connection|nodename nor servname)",
)
_TRACE = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+)(?:, in (?P<fn>.+))?$')
_LAST = re.compile(r"^(?P<type>(?:[A-Za-z_]\w*\.)*(?:[A-Z]\w*(?:Error|Exception|Exit|Interrupt|Warning)|StopIteration))"
                   r"(?::\s?(?P<msg>.*))?$")


@dataclass
class Diag:
    """One failure of a program, as the harness read it."""

    kind: str  # syntax | import | name | file | key | attribute | type | value | index | zero | encoding |
    # network | memory | recursion | input | timeout | other
    error: str  # the exception's name (« NameError »), or « Timeout »
    message: str  # its message, as Python wrote it
    line: int | None = None  # the line of the person's program (1-based), when the traceback names one
    hint: str = ""  # one sentence for the model, grounded in what the harness knows
    where: str = ""  # the library the error was raised in, when it is not the program itself
    context: list[tuple[int, str]] = field(default_factory=list)  # the line and its neighbours, from the code sent

    def card(self) -> dict:
        """What the « Exécution » card shows about it (terminal.js): the kind (its label in the person's language),
        the error and its line, the message as Python wrote it."""
        out = {"kind": self.kind, "error": self.error[:60], "message": self.message[:240]}
        if self.line:
            out["line"] = self.line
        return out


def _context(code: str, line: int | None, around: int = 1) -> list[tuple[int, str]]:
    lines = str(code or "").split("\n")
    if not line or not 1 <= line <= len(lines):
        return []
    lo, hi = max(1, line - around), min(len(lines), line + around)
    # the neighbours that say something (a blank line is left out)
    return [(n, lines[n - 1][:160]) for n in range(lo, hi + 1) if n == line or lines[n - 1].strip()]


def preflight(code: str) -> Diag | None:
    """A syntax error in ``code``, found by compiling it here (never executing it), or None. ``compile`` is what
    the runner itself does first; finding it here spares a round trip and names the line the same way."""
    try:
        compile(str(code or ""), SCRIPT_NAMES[0], "exec", dont_inherit=True)
    except SyntaxError as e:  # IndentationError and TabError are SyntaxErrors
        line = int(e.lineno) if e.lineno else None
        msg = str(e.msg or "invalid syntax")
        kind = type(e).__name__
        d = Diag("syntax", kind, msg, line, context=_context(code, line))
        d.hint = _syntax_hint(kind, msg, e)
        return d
    except (ValueError, MemoryError, RecursionError) as e:  # null bytes, a program too deep to compile
        return Diag("syntax", type(e).__name__, str(e)[:200],
                    hint="The program cannot be compiled: write it again, simpler and in plain text.")  # fmt: skip
    return None


def _syntax_hint(kind: str, msg: str, e: SyntaxError) -> str:
    col = f" (column {e.offset})" if e.offset else ""
    if kind in ("IndentationError", "TabError"):
        return f"Fix the indentation{col}: 4 spaces per level, no tabs, every block after a ':' indented."
    if "was never closed" in msg or "unterminated" in msg or "EOF" in msg:
        return f"Close the bracket, quote or string that opens here{col}."
    if "f-string" in msg:
        return "Inside an f-string, use the other kind of quotes for strings and double {{ }} for a literal brace."
    if "print" in msg and "Missing parentheses" in msg:
        return "This is Python 3: print(...) takes parentheses."
    return f"Correct the syntax of this line{col}; Python says: {msg}."


def _frames(stderr: str) -> tuple[list[dict], str, str]:
    """(frames of the LAST traceback, exception name, message) read from ``stderr``."""
    text = str(stderr or "").replace("\r\n", "\n")
    start = text.rfind("Traceback (most recent call last):")
    block = text[start:] if start >= 0 else text
    frames, etype, emsg = [], "", ""
    lines = block.split("\n")
    for i, raw in enumerate(lines):
        m = _TRACE.match(raw)
        if m:
            frames.append({"file": m.group("file"), "line": int(m.group("line")), "fn": (m.group("fn") or "").strip()})
            continue
        s = raw.rstrip()
        if not s or s.startswith(" "):
            continue
        m = _LAST.match(s)
        if m:
            etype, emsg = m.group("type"), (m.group("msg") or "").strip()
            rest = [x for x in lines[i + 1 :] if x.strip() and not x.startswith(" ") and not _LAST.match(x.strip())]
            if rest and not emsg:
                emsg = rest[0].strip()
    return frames, etype.rsplit(".", 1)[-1] if etype else "", emsg


def _library(path: str) -> str:
    """« pandas » for …/site-packages/pandas/core/frame.py."""
    m = re.search(r"(?:site|dist)-packages/([A-Za-z_][\w]*)", path)
    if m:
        return m.group(1)
    m = re.search(r"/lib/python3\.\d+/([A-Za-z_][\w]*)", path)
    return m.group(1) if m else ""


def csv_columns(path: Path, limit: int = 40) -> tuple[list[str], str]:
    """(the header of a CSV / TSV file of the conversation (its first line), its separator), or ([], "")."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
            head = f.read(4096)
    except OSError:
        return [], ""
    first = head.split("\n", 1)[0].rstrip("\r")
    if not first.strip():
        return [], ""
    try:
        dialect = csv.Sniffer().sniff(first, delimiters=",;\t|")
        delim = dialect.delimiter
    except csv.Error:
        delim = "\t" if "\t" in first else ";" if first.count(";") > first.count(",") else ","
    row = next(csv.reader(io.StringIO(first), delimiter=delim), [])
    return [c.strip()[:40] for c in row if c.strip()][:limit], delim


def _quoted(msg: str) -> str:
    m = re.search(r"""['"]([^'"]{1,80})['"]""", msg or "")
    return m.group(1) if m else ""


def diagnose(code: str, stderr: str, *, exit_code: int = 1, files: dict[str, Path] | None = None,
             timed_out: bool = False, wall: float = 0.0, state: bool = False) -> Diag | None:  # fmt: skip
    """The failure of one run, read from the runner's real result. ``files``: the files of the conversation in the
    working folder ({name: local path}), for a FileNotFoundError or a missing column. ``state``: the runs of the
    conversation keep their variables (birds/harness/pystate.py), which a NameError hint says. None when nothing
    failed."""
    files = files or {}
    if timed_out:
        return Diag("timeout", "Timeout", f"stopped after {wall:g} s" if wall else "time limit reached",
                    hint="The program ran past the time limit: make it faster (vectorise with numpy or pandas, fewer "
                         "iterations or a smaller sample, no infinite loop, no input()).")  # fmt: skip
    frames, etype, emsg = _frames(stderr)
    if not etype:
        if int(exit_code or 0) in (-9, 137) or "Killed" in str(stderr or ""):
            return Diag("memory", "MemoryError", "the program was stopped: memory limit reached",
                        hint="It used more memory than the computer allows: process the data in chunks "
                             "(pd.read_csv(..., chunksize=...)), use smaller arrays or fewer points.")  # fmt: skip
        if int(exit_code or 0) == 0:
            return None
        last = [x for x in str(stderr or "").strip().split("\n") if x.strip()]
        return Diag("other", f"exit code {exit_code}", (last[-1] if last else "")[:200],
                    hint="The program ended with an error code: read the output above and fix the cause.")  # fmt: skip
    # the program's own frames: « .bird_run.py » on the runner (whose launcher frames are « <string> », never the
    # program's), « <string> » only for the local mode, where the program itself is the -c argument
    own = [f for f in frames if f["file"] == SCRIPT_NAMES[0]]
    if not own and not any(f["fn"] == "_watch" for f in frames):
        own = [f for f in frames if f["file"] == SCRIPT_NAMES[1]]
    line = own[-1]["line"] if own else None
    where = ""
    if frames and frames[-1] not in own:
        where = _library(frames[-1]["file"])
    d = Diag("other", etype, emsg, line, where=where, context=_context(code, line))
    _classify(d, stderr, files, state)
    return d


def _classify(d: Diag, stderr: str, files: dict[str, Path], state: bool = False) -> None:
    e, msg = d.error, d.message
    names = sorted(files)
    if _NETWORK.search(f"{e}: {msg}") or _NETWORK.search(str(stderr or "")[-600:]):
        d.kind = "network"
        d.hint = ("This computer has no network: nothing can be downloaded or fetched. Use the conversation's files "
                  + (f"({', '.join(names[:8])}) " if names else "")
                  + "or data written in the program, and tell the user that live data cannot be fetched here.")
        return
    if e == "SyntaxError" or e in ("IndentationError", "TabError"):
        d.kind, d.hint = "syntax", f"Correct the syntax of this line; Python says: {msg}."
        return
    if e in ("ModuleNotFoundError", "ImportError"):
        d.kind = "import"
        mod = _quoted(msg).split(".")[0]
        if e == "ImportError" and "cannot import name" in msg:
            d.hint = f"That name does not exist in this version of the library: {msg}. Use another function."
            return
        d.hint = ("No package can be installed here (no network, no pip)" + (f": '{mod}' is not available" if mod else "")
                  + ". Installed: " + ", ".join(INSTALLED) + ", and the standard library. Rewrite with one of these.")
        return
    if e == "NameError":
        d.kind = "name"
        name = _quoted(msg)
        mean = re.search(r"Did you mean: '([^']{1,60})'", msg)
        if name in ALIASES:  # before Python's guess: « name 'pd' is not defined. Did you mean: 'id'? »
            d.hint = f"Add `{ALIASES[name]}` at the top of the program."
        elif mean:
            d.hint = f"A typo: Python suggests '{mean.group(1)}' instead of '{name}'."
        elif name and state:
            d.hint = (f"'{name}' is not defined: no line of this program and no earlier kept run created it (earlier "
                      "runs keep variables for 30 min in this conversation; files stay in the folder). Define or load "
                      "it in this program.")  # fmt: skip
        else:
            d.hint = (f"'{name}' is not defined in this program. Every run_python call starts a NEW Python process: "
                      "variables, functions and imports of an earlier call are gone (files written earlier are still "
                      "in the folder). Define or load it again in this program.") if name else (
                      "A name is used before it is defined: define it (or import it) earlier in the program.")  # fmt: skip
        return
    if e in ("FileNotFoundError", "IsADirectoryError", "NotADirectoryError"):
        d.kind = "file"
        d.hint = (("Files in the working folder: " + ", ".join(names[:12])
                   + ". Open them by these exact names, relative to the current folder (no /mnt/data, no ~).")
                  if names else "No file was given in this conversation: put the data in the program, or ask the "
                                "user to attach the file.")  # fmt: skip
        return
    if e == "KeyError":
        d.kind = "key"
        cols = {n: csv_columns(p) for n, p in files.items() if n.lower().endswith((".csv", ".tsv", ".txt"))}
        cols = {n: c for n, c in cols.items() if c[0]}
        if cols:
            said = []
            for n, (c, sep) in list(cols.items())[:3]:
                read = f", read it with sep={sep!r}" if sep != "," else ""
                said.append(f"{n} (separator {sep!r}{read}): {', '.join(c[:20])}")
            d.hint = "This key does not exist. Columns of " + "; ".join(said) + (
                ". Use the exact names (case, accents, spaces).")
        else:
            d.hint = ("This key or column does not exist: print the available ones first (print(df.columns.tolist()) "
                      "or print(list(d.keys()))) and use the exact name.")  # fmt: skip
        return
    for pat, hint in MOVED:
        if pat.search(msg) or pat.search(f"{e}: {msg}"):
            d.kind = "attribute" if e == "AttributeError" else "value" if e == "ValueError" else d.kind
            d.kind = "moved" if d.kind == "other" else d.kind
            d.hint = hint
            return
    if e in ("UnicodeDecodeError", "UnicodeError"):
        d.kind, d.hint = "encoding", ("The file is not UTF-8: open it with encoding='utf-8-sig' or 'latin-1' (pandas: "
                                      "pd.read_csv(..., encoding='latin-1', sep=None, engine='python')).")
        return
    if e == "EOFError":
        d.kind, d.hint = "input", "The program cannot read input() (no keyboard here): write the values in the program."
        return
    if e == "MemoryError":
        d.kind, d.hint = "memory", "Too much memory: process the data in chunks, use smaller arrays or fewer points."
        return
    if e == "RecursionError":
        d.kind, d.hint = "recursion", "The recursion never ends or is too deep: write it as a loop, or check the base case."
        return
    if e == "ZeroDivisionError":
        d.kind, d.hint = "zero", "A division by zero: check the value (an empty list, a zero count) before dividing."
        return
    if e == "IndexError":
        d.kind, d.hint = "index", "An index past the end: check the length first (len(...)), indices start at 0."
        return
    if e == "AttributeError":
        d.kind = "attribute"
        d.hint = ("This object has no such attribute or method: check its type (print(type(x))) and the name; "
                  "a None means a function returned nothing.")  # fmt: skip
        return
    if e == "TypeError":
        d.kind = "type"
        d.hint = ("A value has the wrong type for this operation: convert it (int(), float(), str(), "
                  "pd.to_numeric(..., errors='coerce')) or check the arguments of the call.")  # fmt: skip
        return
    if e == "ValueError" and re.search(r"(?:float|int).*'-?\d+(?:[  .]\d{3})*,\d+'", msg):
        d.kind = "value"
        d.hint = ("A French decimal comma: replace ',' with '.' before converting (s.replace(',', '.')); with pandas, "
                  "read the file with decimal=',' (and thousands=' ' when needed).")  # fmt: skip
        return
    if e == "ValueError":
        d.kind = "value"
        d.hint = ("A value has the right type but a wrong content (a number written as text, shapes or lengths that "
                  "differ, a date format): print it and convert or clean it before using it.")  # fmt: skip
        return
    d.hint = "Read the error and the line above, fix the cause, and run the whole program again."


def failure_text(d: Diag, failures: int, limit: int = MAX_FAILURES) -> str:
    """The feedback the model reads after a failed run: the error located in its own code, one hint, the attempts
    left. Plain English, like every tool message the model reads."""
    where = f" at line {d.line} of your program" if d.line else ""
    lib = f" (raised inside {d.where})" if d.where and d.line else ""
    out = [f"[error] {d.error}{where}{lib}: {d.message}".rstrip(": ")]
    for n, text in d.context:
        out.append(f"{'>' if n == d.line else ' '} {n:>4} | {text}")
    if d.hint:
        out.append("How to fix: " + d.hint)
    if failures < limit:
        out.append(f"Attempt {failures} of {limit} failed. Fix the cause and call run_python again with the WHOLE "
                   "corrected program (not only the changed line). Do not answer the user before it runs.")  # fmt: skip
    else:
        out.append(f"Attempt {failures} of {limit} failed: do NOT run it again. Answer the user now: say in one or two "
                   "sentences what failed (the error above) and what would make it work; never claim a result.")  # fmt: skip
    return "\n".join(out)


ERR_KEEP = 500  # characters of the raw stderr kept above the diagnosis (the located error says the rest)
_HOST_PATH = re.compile(r'File "/[^"]*?/((?:site|dist)-packages/|lib/python3\.\d+/(?!(?:site|dist)-packages/))')


def short_paths(trace: str) -> str:
    """A traceback with the machine's library paths cut to « site-packages/pandas/… »: the same frames, read faster,
    and nothing said about where the computer keeps its libraries; the runner's own launcher frame is left out."""
    return _LAUNCHER.sub("", _HOST_PATH.sub(r'File "\1', trace))


# the runner's own import watch (deploy/runner/runner.py, _LAUNCH): its frame is not the program's
_LAUNCHER = re.compile(r'^ *File "<string>", line \d+, in _watch\n(?: {4,}.*\n)?', re.M)


def result_text(stdout: str, stderr: str, exit_code: int, d: Diag | None, failures: int, out_cap: int = 4000) -> str:
    """What run_python returns to the model after a run that failed: what it printed, the end of the raw error
    (the paths of the machine shortened), then the error located in its program, the hint and the attempts left."""
    out = str(stdout or "")[-out_cap:].rstrip()
    # a located, recognised error says what the raw traceback says: only an unrecognised one keeps its end
    err = "" if d is not None and d.kind != "other" and d.line else str(stderr or "")
    err = short_paths(err)[-ERR_KEEP:].strip("\n")
    parts = [out] if out else []
    parts.append(f"[exit code {exit_code}]" + (f"\n{err}" if err else ""))
    if d is not None:
        parts.append(failure_text(d, failures))
    return "\n".join(parts)


def syntax_stderr(d: Diag) -> str:
    """A syntax error found before running, written as Python writes it (the « Exécution » card shows it)."""
    lines = [f'  File "{SCRIPT_NAMES[0]}", line {d.line}' if d.line else ""]
    lines += [f"    {text}" for n, text in d.context if n == d.line]
    lines.append(f"{d.error}: {d.message}")
    return "\n".join(x for x in lines if x)


STOP_TEXT = ("run_python already failed {n} times in this request: it will not run again. Answer the user now from "
             "the errors above: what failed and what would make it work. Never claim a result.")  # fmt: skip


def changes(before: str, after: str, limit: int = 40) -> dict:
    """What a fix changed, for the « Exécution » card's history: {lines: changed line numbers of the new program,
    diff: a short unified diff}. Computed from the two programs the model sent, never from its text."""
    a, b = str(before or "").split("\n"), str(after or "").split("\n")
    lines: list[int] = []
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("replace", "insert"):
            lines.extend(range(j1 + 1, j2 + 1))
    diff = list(difflib.unified_diff(a, b, "avant", "après", n=1, lineterm=""))[2:]
    cut = len(diff) > limit
    return {"lines": lines[:30], "diff": "\n".join(x[:160] for x in diff[:limit]), "cut": cut}
