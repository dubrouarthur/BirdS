"""Small IDE/terminal front end. Model calls remain on the host, project tools run in Docker."""
from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath

import httpx

from birds import standalone

IMAGE = "python:3.12-slim"
MAX_BYTES = 8 * 1024 * 1024
MAX_FILES = 128
# Read from the isolated image's interpreter, not an import from the generated project.
# A manifest of bytes avoids host-side archive extraction and preservation of modes/links.
_COLLECT = r"""
import base64, json, os, stat
out, used, skipped = [], 0, 0
for root, dirs, names in os.walk(".", followlinks=False):
    for d in dirs.copy():
        if d.startswith(".") or d in ("__pycache__", "node_modules") or os.path.islink(os.path.join(root, d)):
            dirs.remove(d)
            skipped += 1
    for name in sorted(names):
        path = os.path.join(root, name)
        try:
            if name.startswith(".") or len(out) >= 128:
                skipped += 1
                continue
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as f:
                s = os.fstat(fd)
                if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size > 8388608 - used:
                    skipped += 1
                    continue
                data = f.read(8388609 - used)
                if len(data) != s.st_size:
                    skipped += 1
                    continue
            used += len(data)
            out.append([os.path.relpath(path), base64.b64encode(data).decode("ascii")])
        except OSError:
            skipped += 1
print(json.dumps([out, skipped]))
"""


def _docker(*args):
    return subprocess.run(["docker", *args], check=True, capture_output=True, timeout=30).stdout


def _ready():
    return "BIRD_API_KEY" in os.environ or "HF_TOKEN" in os.environ


def _doctor():
    print(f"Bird {standalone.VERSION}  /  Python {sys.version.split()[0]}")
    if _ready():
        print("[ok] Model key variable present (not validated)")
    else:
        print("[--] Set HF_TOKEN or BIRD_API_KEY in this terminal.")
    try:
        _docker("info", "--format", "{{.ServerVersion}}")
    except (OSError, subprocess.SubprocessError):
        print("[--] Start Docker and check that 'docker info' works.")
        return 1
    print("[ok] Docker daemon reachable")
    try:
        _docker("image", "inspect", "--format", "{{.Id}}", IMAGE)
    except (OSError, subprocess.SubprocessError):
        print(f"[--] Image unavailable. Run: docker pull {IMAGE}")
        return 1
    print(f"[ok] Local image {IMAGE}")
    return 0 if _ready() else 1


def _worker():
    # Docker can otherwise inject proxy credentials from its client configuration.
    proxies = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "FTP_PROXY")
    clear = [arg for p in proxies for name in (p, p.lower()) for arg in ("--env", name + "=")]
    worker = _docker(
        "run", "--pull=never", "--detach", "--rm", "--network=none", "--read-only",
        "--user=65532:65532", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--pids-limit=128", "--memory=512m", "--cpus=1",
        "--tmpfs=/work:rw,nosuid,nodev,size=128m,mode=0700,uid=65532,gid=65532",
        "--tmpfs=/tmp:rw,nosuid,nodev,size=64m,mode=1777", "--workdir=/work",
        "--env", "HOME=/tmp", *clear, "--entrypoint=sleep", IMAGE, "1800",
    ).decode().strip()
    if not re.fullmatch("[a-f0-9]{64}", worker):
        raise ValueError("Invalid container ID")
    return worker


def _save(payload):
    rows, skipped = json.loads(payload)
    if not isinstance(rows, list) or len(rows) > MAX_FILES or type(skipped) is not int or skipped < 0:
        raise ValueError("Invalid file list")
    files, seen, size = [], set(), 0
    for name, encoded in rows:
        parts = name.split("/")
        if (len(name) > 240 or len(parts) > 12 or name.casefold() in seen or
                any(not re.fullmatch(r"[\w-][\w .-]*", p) or p.endswith((" ", "."))
                    or PureWindowsPath(p).is_reserved() for p in parts)):
            skipped += 1
            continue
        data = base64.b64decode(encoded, validate=True)
        size += len(data)
        if size > MAX_BYTES:
            raise ValueError("Export too large")
        files.append((parts, data))
        seen.add(name.casefold())
    if skipped:
        print(f"Skipped {skipped} entries (hidden, unsafe or over limit).", file=sys.stderr)
    if files:
        dest = Path(tempfile.mkdtemp(prefix="bird-output-", dir=Path.cwd()))
        print(f"Output directory: {dest}")
        for parts, data in files:
            path = dest.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        print(f"Saved {len(files)} files. Review generated code before running it.")
    else:
        print("No files to export.")


def _start(argv):
    cli = argparse.ArgumentParser(prog="bird start", description="One request in an empty, temporary Docker workspace.")
    source = cli.add_mutually_exclusive_group()
    source.add_argument("task", nargs="?")
    source.add_argument("--task-file", type=Path)
    cli.add_argument("--model", help="Hugging Face model ID, optionally with :provider")
    args = cli.parse_args(argv)
    if not _ready():
        cli.error("Set HF_TOKEN or BIRD_API_KEY. Run 'bird doctor' to check this terminal.")
    model, task = args.model, args.task
    if task is None and args.task_file is None:
        if not sys.stdin.isatty():
            cli.error("Supply a task or --task-file.")
        print(f"\n  Bird {standalone.VERSION}  /  new project")
        print("  Empty sandbox, offline. Your task and tool results go to the model provider.\n")
        if not model:
            model = input("Model [Enter for default] > ").strip()
        task = input("What should Bird build? > ").strip()
        if not task:
            return 0
    if model and not re.fullmatch(r"[\w][\w./:-]*", model):
        cli.error("Use a model ID such as organization/model:provider.")
    if args.task_file is not None:
        task = args.task_file.read_text(encoding="utf-8")
    if not task.strip():
        cli.error("The task is empty.")
    worker = _worker()
    print("Sandbox ready. The model provider may charge for inference.", file=sys.stderr)
    try:
        options = ["--model", model] if model else []
        with contextlib.redirect_stdout(io.StringIO()) as reply:
            status = standalone.main(["--container", worker, *options, "--", task])
        # Do not interpret terminal control sequences supplied by the model.
        print("".join(c for c in reply.getvalue() if c.isprintable() or c in "\n\t"), end="")
        _save(_docker("exec", worker, "python3", "-IB", "-c", _COLLECT))
        return status
    finally:
        try:
            _docker("rm", "-f", worker)
        except (OSError, subprocess.SubprocessError):
            print(f"Cleanup not confirmed. Check Docker container {worker[:12]}.", file=sys.stderr)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["doctor"]:
        return _doctor()
    if not argv or argv[0] == "start":
        try:
            return _start(argv[1:])
        except (KeyboardInterrupt, EOFError):
            print("\nCancelled.", file=sys.stderr)
            return 130
        except httpx.HTTPError:
            print("Model request failed. Check the provider, access key, credits and model ID.", file=sys.stderr)
            return 1
        except (OSError, ValueError, subprocess.SubprocessError):
            print("Sandbox or file operation failed. Run 'bird doctor' and check the task path.", file=sys.stderr)
            return 1
    if argv in (["-h"], ["--help"]):
        print("Quick start: bird doctor  |  bird start [--model ID] [TASK]\n")
    return standalone.main(argv)
