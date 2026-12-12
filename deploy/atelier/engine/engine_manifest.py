"""The engine's manifest in the Atelier image: what was installed, and the seal checked at every boot.

    python3 -I engine_manifest.py write  --lib /opt/bird-engine/lib --entry <file> --build bird|standin
                                         --version <v> [--source <text>] [--feature <name> …] > manifest.json
    python3 -I engine_manifest.py verify                  # as root, at boot (verify.sh): writes or removes the seal

``sha256`` is the digest of the whole installed tree (every file's relative path and its own sha256, a link's
target), so a changed byte anywhere — a patched chunk, an added file — breaks the seal. ``verify`` recomputes it:
equal, ``/opt/bird-engine/.verified`` holds it (read-only for a session); different or unreadable, the seal is
removed and the launcher refuses to start the engine (Bird's own loop then runs the turn). Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

ROOT = "/opt/bird-engine"
MANIFEST = ROOT + "/manifest.json"
SEAL = ROOT + "/.verified"
ENV = {"api_key": "OPENAI_API_KEY", "base_url": "OPENAI_BASE_URL", "model": "OPENAI_MODEL", "home": "QWEN_HOME",
       "system_settings": "QWEN_CODE_SYSTEM_SETTINGS_PATH", "max_output": "QWEN_CODE_MAX_OUTPUT_TOKENS",
       "quiet": "QWEN_CODE_SUPPRESS_YOLO_WARNING", "no_relaunch": "QWEN_CODE_NO_RELAUNCH",
       "no_lsp": "QWEN_CODE_DISABLE_LSP", "no_cron": "QWEN_CODE_DISABLE_CRON",
       "catalog": "QWEN_CODE_MODELS_DEV_REFRESH"}  # fmt: skip


def tree_digest(lib: str) -> tuple[str, int, int]:
    """(sha256 of the tree, files, bytes): sorted relative paths, each with its content's sha256 or its link."""
    lines, files, size = [], 0, 0
    for top, dirs, names in os.walk(lib, followlinks=False):
        dirs.sort()
        for name in sorted(names + [d for d in dirs if os.path.islink(os.path.join(top, d))]):
            path = os.path.join(top, name)
            rel = os.path.relpath(path, lib)
            if os.path.islink(path):
                lines.append(f"{rel}\0link:{os.readlink(path)}\n")
                continue
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
                    size += len(block)
            files += 1
            lines.append(f"{rel}\0{h.hexdigest()}\n")
    return hashlib.sha256("".join(lines).encode()).hexdigest(), files, size


def write(a) -> int:
    digest, files, size = tree_digest(a.lib)
    entry = a.entry if os.path.isabs(a.entry) else os.path.join(a.lib, a.entry)
    if not os.path.isfile(entry):
        sys.stderr.write("no entry file\n")
        return 1
    man = {"name": "bird-engine", "build": a.build, "version": a.version, "source": a.source, "entry": entry,
           "lib": a.lib, "sha256": digest, "files": files, "bytes": size, "features": sorted(set(a.feature or [])),
           "env": dict(ENV, **json.loads(a.env or "{}")), "node": "/usr/bin/node", "heap_mb": 768}  # fmt: skip
    sys.stdout.write(json.dumps(man, indent=1, sort_keys=True) + "\n")
    return 0


def verify(_a) -> int:
    """At boot, as root: the seal holds the tree's digest when it matches the manifest, else it is removed."""
    try:
        with open(MANIFEST, encoding="utf-8") as f:
            man = json.load(f)
        ok = tree_digest(str(man["lib"]))[0] == man["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        man, ok = {}, False
    if ok:
        tmp = SEAL + ".tmp"
        with open(tmp, "w", encoding="ascii") as f:
            f.write(man["sha256"] + "\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, SEAL)
    else:
        try:
            os.unlink(SEAL)
        except FileNotFoundError:
            pass
    sys.stdout.write("engine-verified\n" if ok else "engine-NOT-verified\n")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("--lib", required=True)
    w.add_argument("--entry", required=True)
    w.add_argument("--build", required=True, choices=("bird", "standin"))
    w.add_argument("--version", required=True)
    w.add_argument("--source", default="")
    w.add_argument("--feature", action="append")
    w.add_argument("--env", default="", help="JSON: the build's own names of the engine's environment variables")
    sub.add_parser("verify")
    a = ap.parse_args(argv)
    return write(a) if a.cmd == "write" else verify(a)


if __name__ == "__main__":
    sys.exit(main())
