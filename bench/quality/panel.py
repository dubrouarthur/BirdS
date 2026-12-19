"""Read-only scoring of trusted, synthetic, offline fixtures and their fresh exports."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from . import briefs, render, slides, word
else:
    import briefs
    import render
    import slides
    import word

SOURCES = {k: m for m in (word, slides, briefs) for k in m.TASKS}
TASKS = {k: m.TASKS[k] for k, m in SOURCES.items()}


def package(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 2 * 1024**2:
        return False
    try:
        with ZipFile(path) as z:
            parts = z.infolist()
            if len(parts) != len(set(z.namelist())) or len(parts) > 400 or sum(p.file_size for p in parts) > 20*1024**2:
                return False
            for part in parts:
                name = part.filename.lower()
                # Fixed default printer blob from the python-pptx blank template.
                if (name == "ppt/printersettings/printersettings1.bin" and hashlib.sha256(z.read(part)).hexdigest()
                        == "d7768f87e07d29634782e448ece1cddd05a52b9499254222b1190bc8f6dc579e"):
                    continue
                if (name.startswith("/") or ".." in name.split("/") or "\\" in name or part.flag_bits & 1
                        or name.endswith((".bin", ".exe", ".js", ".vbs", ".scr"))):
                    return False
                if name.endswith((".xml", ".rels")):
                    data = z.read(part).lower()
                    if any(s in data for s in (b"\x00", b"<!doctype", b"<!entity", b'ddeauto', b'includetext')):
                        return False
                    if name.endswith(".rels") and b"external" in data:
                        return False
            return z.testzip() is None
    except Exception:
        return False


def measure(task, path, pdf=None):
    if task not in TASKS:
        raise KeyError(task)
    if not package(path):
        return {"valid_package": False}
    try:
        checks = SOURCES[task].grade(task, path)
        if len(checks) < 8 or any(type(v) is not bool for v in checks.values()):
            raise RuntimeError("invalid rubric")
    except (ValueError, KeyError, OSError, TypeError, IndexError, AttributeError):
        return {"native_readable": False}
    if pdf is not None:
        checks.update({"pdf_" + k: v for k, v in render.review(task, pdf).items()})
    return checks


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("task", choices=sorted(TASKS))
    cli.add_argument("file", type=Path)
    cli.add_argument("--pdf", type=Path, help="fresh PDF export, scored separately from the native rubric")
    args = cli.parse_args()
    checks = measure(args.task, args.file, args.pdf)
    print(json.dumps(checks, sort_keys=True))
    raise SystemExit(0 if all(checks.values()) else 1)
