"""What a project's Atelier machine can do, as Bird's server reads it (docs/ATELIER.md « Boîte à outils »).

The golden image writes its manifest at build time from the real installed versions
(``deploy/atelier/toolbox/manifest.py`` -> ``/etc/bird/toolbox.json``, schema 2; schema 1 lived at
``/opt/bird-atelier/toolbox.json``, which now links to it). This module turns that JSON into:

- ``parse(raw) -> Toolbox``: validated, bounded, never raises (a missing or broken manifest is an empty toolbox);
- ``context(toolbox, lang) -> str``: the few lines a turn starts with, so that the model knows what the machine
  offers without spending calls to find out (Qwen Code's environment block at the start of a session);
- ``Toolbox.has(name)`` / ``Toolbox.version(name)``: a command, a Python package, a starter or a Bird command;
- ``summary(toolbox) -> dict``: counts and main versions, for a panel or a log;
- ``network_of(health) -> str``: the network sentence to use, from the runner's own ``/healthz`` (« registries »,
  « open » or « off »), so that the block never claims a network the machine does not have.

The manifest is read through a session's command (``READ_COMMAND``, absolute paths: a session puts its own
``.local/bin`` first on its PATH, so a plain ``cat`` could be the session's). Whatever it says is DATA: names and
versions must match strict patterns, the sentences the model reads are written HERE (never the manifest's own
texts), lists are capped, so that nothing a machine says can grow into instructions in the model's context.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

MANIFEST = "/etc/bird/toolbox.json"
LEGACY_MANIFEST = "/opt/bird-atelier/toolbox.json"
READ_COMMAND = f"/bin/cat {MANIFEST} 2>/dev/null || /bin/cat {LEGACY_MANIFEST} 2>/dev/null || echo '{{}}'"
PREVIEW_PORT = 5173  # the machine's preview port: every starter's dev server answers on 127.0.0.1:5173
WHEELHOUSE = "/opt/bird-atelier/wheels"
MAX_BYTES = 256_000
MAX_ITEMS = 160

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+._-]{0,47}$")
_VERSION = re.compile(r"^[0-9][0-9A-Za-z.+_~-]{0,31}$")
_OS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .()/_+-]{0,59}$")

# how a command's name reads in a sentence, and the order of the context lines
LABELS = {"python": "Python", "node": "Node.js", "typescript": "TypeScript", "bun": "Bun", "go": "Go",
          "rustc": "Rust", "cargo": "cargo", "java": "Java (JDK)", "gcc": "C/C++ (gcc)", "libreoffice": "LibreOffice",
          "pdflatex": "LaTeX (pdflatex)", "weasyprint": "WeasyPrint", "imagemagick": "ImageMagick",
          "rsvg-convert": "librsvg", "postgres": "PostgreSQL", "redis": "Redis", "duckdb": "DuckDB",
          "sqlite3": "SQLite", "sqlite-utils": "sqlite-utils", "chromium": "Chromium", "tesseract": "Tesseract (OCR)",
          "whisper.cpp": "whisper.cpp (transcription)", "mermaid": "Mermaid", "marp": "Marp", "graphviz": "Graphviz",
          "poppler": "Poppler", "jupyter": "Jupyter", "ripgrep": "ripgrep", "httpie": "HTTPie"}  # fmt: skip
LINES = (
    (("python", "uv", "pipx", "node", "npm", "pnpm", "yarn", "typescript", "tsx", "bun", "go", "rustc", "cargo",
      "java", "gcc", "cmake", "make"), "Langages", "Languages"),
    (("chromium", "libreoffice", "pandoc", "pdflatex", "weasyprint", "marp", "mermaid", "graphviz", "qpdf",
      "poppler"), "Documents et pages", "Documents and pages"),
    (("ffmpeg", "imagemagick", "rsvg-convert", "sox", "optipng", "jpegoptim", "tesseract", "whisper.cpp",
      "espeak-ng"), "Médias", "Media"),
    (("sqlite3", "sqlite-utils", "postgres", "redis", "duckdb"), "Bases de données", "Databases"),
    (("git", "ripgrep", "fd", "jq", "yq", "httpie", "shellcheck", "ruff", "black", "mypy", "pytest", "eslint",
      "prettier", "jupyter", "lsof"), "Outils", "Tools"),
)  # fmt: skip
VERSIONED = frozenset({"python", "node", "bun", "go", "rustc", "java", "postgres", "redis", "chromium"})
# the Python areas the manifest may name (any other is ignored), as they read in a sentence
AREAS = {"data": ("données", "data"), "ml": ("apprentissage", "ML"), "charts": ("graphiques", "charts"),
         "geo": ("cartes", "maps"), "documents": ("documents", "documents"), "apps": ("applications", "apps"),
         "notebooks": ("carnets", "notebooks"), "devtools": ("outils", "tools")}  # fmt: skip
BIRD_COMMANDS = ("bird-new", "bird-shot", "bird-check-page", "bird-convert", "bird-ocr", "bird-transcribe",
                 "bird-notebook", "bird-postgres", "bird-redis", "bird-toolbox")  # fmt: skip


def _name(value) -> str:
    s = str(value or "").strip()
    return s if _NAME.match(s) else ""


def _version(value) -> str:
    s = str(value or "").strip()
    return s if _VERSION.match(s) else ""


def _pairs(value) -> dict[str, str]:
    """{name: version} kept only where both are well-formed (schema 1 and 2 alike)."""
    out: dict[str, str] = {}
    if isinstance(value, dict):
        for k, v in list(value.items())[:MAX_ITEMS]:
            n, ver = _name(k), _version(v)
            if n and ver:
                out[n] = ver
    return out


def _list(value, cap: int = 40) -> list:
    return list(value[:cap]) if isinstance(value, list) else []


@dataclass(frozen=True)
class Toolbox:
    schema: int = 0
    os: str = ""
    preview_port: int = PREVIEW_PORT
    commands: dict = field(default_factory=dict)  # name -> version
    python: dict = field(default_factory=dict)  # package -> version
    python_areas: dict = field(default_factory=dict)  # area -> (package, …), areas of AREAS only
    bird: tuple = ()  # Bird's commands present on the machine (names of BIRD_COMMANDS only)
    templates: tuple = ()  # starters' names
    template_kinds: dict = field(default_factory=dict)  # starter -> node | python | static
    wheels: int = 0  # wheels in the machine's wheelhouse (installed offline into a project's environment)

    @property
    def empty(self) -> bool:
        return not (self.commands or self.python or self.bird or self.templates)

    def version(self, name: str) -> str:
        """The version of a command or a Python package, « 1 » for a starter or a Bird command, « » if absent."""
        n = str(name or "")
        return self.commands.get(n) or self.python.get(n) or ("1" if n in self.templates or n in self.bird else "")

    def has(self, name: str) -> bool:
        return bool(self.version(name))


def parse(raw) -> Toolbox:
    """The manifest (JSON text, bytes or an already parsed dict) as a ``Toolbox``; never raises."""
    data = raw
    if isinstance(raw, (bytes, bytearray)):
        raw = bytes(raw[:MAX_BYTES]).decode("utf-8", "replace")
    if isinstance(raw, str):
        try:
            data = json.loads(raw.strip()[:MAX_BYTES] or "{}")
        except ValueError:
            data = {}
    if not isinstance(data, dict):
        return Toolbox()
    schema = data.get("schema") if isinstance(data.get("schema"), int) and not isinstance(data.get("schema"), bool) else 1
    python = _pairs(data.get("python_packages"))
    areas: dict[str, tuple] = {}
    for g in _list(data.get("groups")):
        if isinstance(g, dict) and g.get("id") == "python":
            for item in _list(g.get("items"), MAX_ITEMS):
                if isinstance(item, dict) and item.get("area") in AREAS and _name(item.get("name")) in python:
                    areas[item["area"]] = (*areas.get(item["area"], ()), _name(item.get("name")))
    names = {_name(n) for n in _list(data.get("bird"))}
    bird = tuple(c for c in BIRD_COMMANDS if c in names)
    templates = tuple(dict.fromkeys(n for n in (_name(t) for t in _list(data.get("templates"))) if n))
    info = data.get("template_info") if isinstance(data.get("template_info"), dict) else {}
    kinds = {n: info[n]["kind"] for n in templates
             if isinstance(info.get(n), dict) and info[n].get("kind") in ("node", "python", "static")}  # fmt: skip
    wh = data.get("wheelhouse") if isinstance(data.get("wheelhouse"), dict) else {}
    wheels = wh.get("wheels") if isinstance(wh.get("wheels"), int) and not isinstance(wh.get("wheels"), bool) else 0
    try:
        port = int(data.get("preview_port") or PREVIEW_PORT)
    except (TypeError, ValueError):
        port = PREVIEW_PORT
    os_name = str(data.get("os") or "").strip()
    return Toolbox(schema=schema, os=os_name if _OS.match(os_name) else "",
                   preview_port=port if 1024 <= port <= 65535 else PREVIEW_PORT, commands=_pairs(data.get("commands")),
                   python=python, python_areas=areas, bird=bird, templates=templates, template_kinds=kinds,
                   wheels=max(0, min(wheels, 100_000)))  # fmt: skip


def _short(version: str) -> str:
    """« 3.14.4 » -> « 3.14 »: the model needs the line, not the patch."""
    parts = version.split(".")
    return ".".join(parts[:2]) if len(parts) > 2 else version


NETWORKS = {
    "registries": ("réseau limité aux registres de paquets (PyPI, npm)",
                   "network limited to package registries (PyPI, npm)"),
    "open": ("accès à internet ouvert (sauf les réseaux internes)", "Internet access open (internal networks excepted)"),
    "off": ("sans réseau : seulement ce qui est déjà sur la machine", "no network: only what is already on the machine"),
}


def network_of(health) -> str:
    """The network a machine's sessions have, from the runner's ``/healthz`` (``network``: « isolated » or « open »;
    ``packages``: the registries its gate lets through): « open », « registries » or « off ». Anything unknown reads
    as the narrowest that matches, never as more access than stated."""
    h = health if isinstance(health, dict) else {}
    if str(h.get("network") or "").lower() in ("open", "on", "internet"):
        return "open"
    pk = h.get("packages")
    return "registries" if isinstance(pk, list) and any(str(p) in ("pypi", "npm") for p in pk) else "off"


def context(tb, lang: str = "fr", *, max_chars: int = 2400, network: str = "registries") -> str:
    """The environment block of a turn on the Atelier: a handful of lines, French or English, at most ``max_chars``
    (whole lines: the last ones are left out first). ``tb``: a ``Toolbox`` or anything ``parse`` takes. ``network``:
    « registries » (today's machines: PyPI and npm through the gate), « open » or « off » (``network_of`` reads it
    from the runner). Empty string when the machine said nothing usable. Every sentence is written here; the
    manifest gives only names and versions, checked by ``parse``."""
    if not isinstance(tb, Toolbox):
        tb = parse(tb)
    if tb.empty:
        return ""
    fr = lang != "en"
    c = tb.commands
    net = NETWORKS.get(network, NETWORKS["off"])[0 if fr else 1]
    where = f", {tb.os}" if tb.os else ""
    lines = [f"Machine du projet (Atelier{where}) : {net}." if fr else f"The project's machine (Atelier{where}): {net}."]
    for names, label_fr, label_en in LINES:
        items = [f"{LABELS.get(n, n)} {_short(c[n])}" if n in VERSIONED else LABELS.get(n, n) for n in names if n in c]
        if items:
            lines.append((f"{label_fr} : " if fr else f"{label_en}: ") + ", ".join(items) + ".")
    if tb.python:
        if tb.python_areas:
            parts = [f"{AREAS[a][0 if fr else 1]} ({', '.join(ns)})" for a, ns in tb.python_areas.items()]
        else:
            parts = list(tb.python)[:60]
        lines.append(("Python, déjà installé (import direct) : " if fr else "Python, already installed (import as is): ")
                     + (" ; " if fr else "; ").join(parts) + ".")  # fmt: skip
    if tb.python:
        # a project's own environment: the system's packages seen at once (no copy: a session writes no file above
        # 50 MB, and polars, DuckDB, OpenCV, torch carry bigger ones), the machine's wheels offline, others fetched
        more = ("" if network == "off" else
                (" ; tout autre paquet s'installe dans le dossier du projet" if fr else
                 "; any other package installs into the project's folder"))  # fmt: skip
        wheels = (f" ; {tb.wheels} roues sur la machine, hors ligne : pip install --no-index --find-links {WHEELHOUSE} …"
                  if fr else f"; {tb.wheels} wheels on the machine, offline: pip install --no-index --find-links "
                  f"{WHEELHOUSE} …") if tb.wheels else ""  # fmt: skip
        lines.append(("Environnement propre d'un projet : python3 -m venv --system-site-packages .venv (garde ces "
                      "paquets, sans les recopier)" if fr else
                      "A project's own environment: python3 -m venv --system-site-packages .venv (keeps these "
                      "packages, without copying them)") + wheels + more + ".")  # fmt: skip
    if tb.templates:
        port = tb.preview_port
        lines.append(f"Démarrer un projet sans réseau : bird-new <modèle> <dossier> ({', '.join(tb.templates)}), puis "
                     f"sa commande dev en tâche de fond ; l'aperçu répond sur http://127.0.0.1:{port}/ (le vérifier "
                     "avec bird-check-page, le montrer avec bird-shot)." if fr else
                     f"Start a project without the network: bird-new <starter> <folder> ({', '.join(tb.templates)}), "
                     f"then its dev command as a background task; the preview answers on http://127.0.0.1:{port}/ "
                     "(check it with bird-check-page, show it with bird-shot).")  # fmt: skip
    if tb.bird:
        lines.append(("Commandes de Bird : " if fr else "Bird's commands: ") + ", ".join(tb.bird)
                     + (" (bird-toolbox : le détail de chacune)." if fr else " (bird-toolbox: what each one does)."))  # fmt: skip
    out, total = [], 0
    for ln in lines:
        if total + len(ln) + 1 > max_chars:
            break
        out.append(ln)
        total += len(ln) + 1
    return "\n".join(out)


def summary(tb) -> dict:
    """A compact, JSON-safe view (Session panel, logs): counts and the main versions, never paths."""
    if not isinstance(tb, Toolbox):
        tb = parse(tb)
    main = {k: tb.commands[k] for k in ("python", "node", "bun", "go", "rustc", "java", "postgres", "chromium")
            if k in tb.commands}  # fmt: skip
    return {"schema": tb.schema, "commands": len(tb.commands), "python": len(tb.python), "templates": list(tb.templates),
            "bird": list(tb.bird), "wheels": tb.wheels, "main": main, "preview_port": tb.preview_port}  # fmt: skip
