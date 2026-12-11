"""Documents are code (Bird 35B): a .docx, .pptx or .xlsx whose SOURCE is a Python script the model writes with
python-docx / python-pptx / openpyxl, run on the Bird Runner (docs/RUNNER.md), never on Bird's own machine
(docs/CANVAS.md § 21). The same idea as Claude's file creation, ChatGPT's sandbox files and Unsloth's canvas, written
here for Bird: shapes, diagrams, arrows, charts, any layout the libraries can draw.

    make(cfg, ask_model, request, kind, lang, attached=None) -> Made

1. the model writes the script (``prompt``): it saves ``out.<ext>`` in its folder; an attached file is there as
   ``in.<ext>``, and the model was shown its outline with ids (``officemap.outline``) to open and change it, keeping
   its styles;
2. the harness checks the script before it runs (``check_code``: only the office, drawing and standard modules a
   document needs; no process, socket, network or file outside its folder), runs it on the runner, takes the file
   back and validates it (``validate``: opens with its library, size, no macros, an outline that reads);
3. an error (the run's last lines, or what validation refused) goes back to the model ONCE to fix its script;
4. the source stays with the file (shown in a « Code » tab, patched on a follow-up, run again: a new version).

Nothing here decides what to write: the model does. Bird S 4B never comes here (its DSL path is unchanged)."""

from __future__ import annotations

import ast
import io
import re
import zipfile
from dataclasses import dataclass, field

EXT = {"doc": "docx", "deck": "pptx", "sheet": "xlsx", "docx": "docx", "pptx": "pptx", "xlsx": "xlsx"}
MAX_FILE = 20 * 1024 * 1024
MAX_CODE = 60_000
RUN_SECONDS = 60.0
# what a document's script may import: the three office libraries, drawing and data helpers, the standard library's
# harmless parts. Anything else (subprocess, socket, urllib, requests, os.system, ctypes…) is refused before it runs.
ALLOWED = {"docx", "pptx", "openpyxl", "lxml", "PIL", "matplotlib", "numpy", "pandas", "io", "math", "datetime",
           "re", "json", "collections", "itertools", "functools", "copy", "string", "textwrap", "typing",
           "dataclasses", "decimal", "fractions", "statistics", "random", "enum", "calendar", "colorsys", "pathlib",
           "__future__"}  # fmt: skip
BANNED_CALLS = {"exec", "eval", "compile", "__import__", "open_url", "system", "popen", "remove", "unlink", "rmtree",
                "chmod", "chown", "kill", "fork", "spawn"}  # fmt: skip

SYSTEM_PATH = re.compile(r"^\s*(/(etc|proc|sys|dev|home|root|tmp|var|usr|bin|sbin|opt|mnt|run|srv|boot|lib\w*|app|"
                         r"workspace|data)(/|$)|~/|\.\./|[a-zA-Z][\w+.-]*://)")

PROMPT = {
    "fr": (
        "Tu écris le CODE SOURCE d'un fichier {ext} : un script Python complet qui utilise {lib} (et si besoin "
        "matplotlib pour un graphique en image, PIL) et enregistre le résultat sous « out.{ext} » dans le dossier "
        "courant. Tu es libre de la structure, de la mise en page et du contenu : formes, flèches, schémas, "
        "couleurs, tableaux, graphiques natifs, colonnes, styles. Règles : aucun accès réseau, aucun autre "
        "fichier que « in.{ext} » (s'il existe) et « out.{ext} » ; n'invente aucun chiffre ni aucun nom qui ne "
        "soit dans la demande ; texte lisible (contraste suffisant, taille ≥ 10 pt). Réponds par un seul bloc "
        "```python```, sans texte autour.{attached}"
    ),
    "en": (
        "You write the SOURCE CODE of a {ext} file: one complete Python script that uses {lib} (and matplotlib "
        'for a chart as a picture, PIL, if needed) and saves the result as "out.{ext}" in the current folder. '
        "You are free in structure, layout and content: shapes, arrows, diagrams, colours, tables, native "
        'charts, columns, styles. Rules: no network, no file other than "in.{ext}" (if there) and '
        '"out.{ext}"; invent no figure and no name that is not in the request; readable text (enough contrast, '
        "size ≥ 10 pt). Answer with one ```python``` block, no text around it.{attached}"
    ),
}
ATTACHED = {
    "fr": (
        "\nLe fichier de la personne est « in.{ext} » : ouvre-le, modifie seulement ce qui est demandé en gardant "
        "ses styles, et enregistre « out.{ext} ». Son plan (identifiants entre crochets) :\n{outline}"
    ),
    "en": (
        '\nThe person\'s file is "in.{ext}": open it, change only what is asked, keeping its styles, and save '
        '"out.{ext}". Its outline (ids in brackets):\n{outline}'
    ),
}
FIX = {
    "fr": "Le script a échoué :\n{error}\nCorrige-le. Réponds par le script complet corrigé, un seul bloc ```python```.",
    "en": "The script failed:\n{error}\nFix it. Answer with the whole fixed script, one ```python``` block.",
}
LIB = {"docx": "python-docx (import docx)", "pptx": "python-pptx (import pptx)", "xlsx": "openpyxl"}


@dataclass
class Made:
    kind: str
    ok: bool = False
    data: bytes | None = None
    code: str = ""
    outline: str = ""
    attempts: int = 0
    errors: list[str] = field(default_factory=list)
    seconds: float = 0.0


def prompt(kind: str, lang: str, outline: str = "") -> str:
    ext = EXT[kind]
    lg = "en" if lang == "en" else "fr"
    att = ATTACHED[lg].format(ext=ext, outline=outline[:12000]) if outline else ""
    return PROMPT[lg].format(ext=ext, lib=LIB[ext], attached=att)


def extract(answer: str) -> str:
    """The script of the model's answer: its ```python``` block (the longest), else the whole answer."""
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", answer or "", re.S)
    code = max(blocks, key=len) if blocks else (answer or "")
    return code.strip()[:MAX_CODE]


def check_code(code: str) -> list[str]:
    """Why this script may not run ([] = it may): it must parse, import only ``ALLOWED`` modules, call nothing in
    ``BANNED_CALLS``, and name no path outside its folder. The runner's own isolation is the real wall; this refuses
    early and says why, so the model can fix it."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"syntax error line {exc.lineno}: {exc.msg}"]
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            names = []
        for n in names:
            if n.split(".")[0] not in ALLOWED:
                bad.append(f"import {n} is not allowed")
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            if name in BANNED_CALLS:
                bad.append(f"{name}() is not allowed")
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            # a system path, a home, a parent folder or an address; never a formula piece such as « /B10 »
            if SYSTEM_PATH.match(node.value):
                bad.append(f"path or address {node.value[:40]!r} is not allowed")
    return list(dict.fromkeys(bad))


def validate(data: bytes | None, kind: str) -> list[str]:
    """Why this file is refused ([] = it is good): it must be a real Office file of its kind that opens with its
    library and reads as an outline, ≤ 20 MB, with no macro."""
    from . import officemap

    ext = EXT[kind]
    if not data:
        return [f"no out.{ext} was saved"]
    if len(data) > MAX_FILE:
        return ["the file is larger than 20 MB"]
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            types = z.read("[Content_Types].xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError):
        return [f"out.{ext} is not an Office file"]
    if any("vbaproject" in n.lower() for n in names) or "macroEnabled" in types:
        return ["the file holds macros: refused"]
    try:
        officemap.outline(data, f"out.{ext}")
    except ValueError as exc:
        return [str(exc)]
    return []


def _tail(text: str, n: int = 1200) -> str:
    text = str(text or "").strip()
    return text[-n:]


def make(cfg, ask_model, request: str, kind: str, lang: str = "fr", attached: bytes | None = None,
         session: str = "officecode", heal: bool = True) -> Made:  # fmt: skip
    """The file the model's script makes (see the module). ``ask_model(system, user) -> str`` is the model call;
    ``cfg`` the harness config with the runner (``runner.configured``)."""
    import time

    from birds.harness import runner

    from . import officemap

    ext = EXT[kind]
    t0 = time.monotonic()
    made = Made(kind=ext)
    outline = officemap.outline(attached, f"in.{ext}")["text"] if attached else ""
    system = prompt(kind, lang, outline)
    if attached:
        runner.put_file(cfg, session, f"in.{ext}", attached)
    user = request
    for attempt in (1, 2) if heal else (1,):
        made.attempts = attempt
        code = extract(ask_model(system, user))
        made.code = code
        problems = check_code(code)
        if not problems:
            try:
                res = runner.execute(cfg, code, timeout=RUN_SECONDS, session=session)
            except runner.RunnerError as exc:
                made.errors.append(f"runner: {exc}")
                break  # the computer itself failed: nothing for the model to fix
            if res.get("exit_code") != 0 or res.get("timed_out"):
                problems = [("timed out" if res.get("timed_out") else "error") + ":\n" + _tail(res.get("stderr"))]
            else:
                try:
                    data = runner.get_file(cfg, session, f"out.{ext}")
                except runner.RunnerError:
                    data = None
                problems = validate(data, kind)
                if not problems:
                    made.ok, made.data = True, data
                    made.outline = officemap.outline(data, f"out.{ext}")["text"]
                    break
        made.errors.append("; ".join(problems)[:1500])
        user = f"{request}\n\n```python\n{code}\n```\n\n" + FIX["en" if lang == "en" else "fr"].format(
            error="\n".join(problems)[:1500]
        )
    made.seconds = round(time.monotonic() - t0, 1)
    return made
