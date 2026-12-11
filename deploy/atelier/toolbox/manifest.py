"""The Atelier toolbox's manifest: what the golden machine holds, as one JSON object (versions only, never a
secret). Written at build time to /opt/bird-atelier/toolbox.json by install.sh; read by Bird's server for the
environment context a turn starts with (birds/workshop/workspace.py ``Workspace.facts``). Standard library only."""

import importlib.metadata
import json
import re
import shutil
import subprocess
import sys

COMMANDS = {
    "python": ["python3", "-V"], "node": ["node", "-v"], "npm": ["npm", "-v"], "pnpm": ["pnpm", "-v"],
    "git": ["git", "--version"], "sqlite3": ["sqlite3", "--version"], "postgres": ["bird-postgres-version"],
    "libreoffice": ["soffice", "--version"], "pandoc": ["pandoc", "--version"], "ffmpeg": ["ffmpeg", "-version"],
    "imagemagick": ["convert", "-version"], "chromium": ["/usr/bin/chromium", "--version"], "gcc": ["gcc", "--version"],
    "jq": ["jq", "--version"], "ripgrep": ["rg", "--version"], "jupyter": ["jupyter", "--version"],
}
PYTHON = ["pandas", "numpy", "scipy", "scikit-learn", "matplotlib", "plotly", "polars", "duckdb", "openpyxl",
          "python-docx", "python-pptx", "reportlab", "pillow", "ipykernel", "nbclient", "nbconvert", "psycopg",
          "sqlalchemy", "pyarrow", "playwright"]
COMMANDS_BIRD = ["bird-shot", "bird-convert", "bird-postgres", "bird-new"]


def version(cmd: list[str]) -> str:
    if cmd[0] == "bird-postgres-version":
        import glob

        found = sorted(glob.glob("/usr/lib/postgresql/*/bin/postgres"))
        cmd = [found[-1], "--version"] if found else ["false"]
    if not shutil.which(cmd[0]) and not cmd[0].startswith("/"):
        return ""
    try:
        got = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return ""
    text = (got.stdout or got.stderr or "").strip().splitlines()
    m = re.search(r"\d+(?:\.\d+)+", text[0] if text else "")
    return m.group(0) if m else ""


def main() -> int:
    out = {"commands": {k: version(v) for k, v in COMMANDS.items()}, "python_packages": {},
           "bird": [c for c in COMMANDS_BIRD if shutil.which(c)], "templates": ["vite-react"]}
    for name in PYTHON:
        try:
            out["python_packages"][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out["python_packages"][name] = ""
    sys.stdout.write(json.dumps(out, separators=(",", ":"), sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
