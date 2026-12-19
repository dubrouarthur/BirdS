"""One local prompt. Only a submitted task returns control to the model launcher."""
from __future__ import annotations

import os
import re
import shutil
import unicodedata

_NAME = r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*"
_MODEL = re.compile(rf"(?:{_NAME}/)?{_NAME}(?::{_NAME})?")
_CREDENTIAL = re.compile(r"(?i)(?<![a-z0-9])(?:hf_|gh[pousr]_|github_pat_|sk-|xox[baprs]-)[\w-]{10,}"
                         r"|(?:AKIA|ASIA)[A-Z0-9]{16}")
_HELP = """Enter a task to run it. Enter alone cancels.

  /model [id]  Show or change the model
  /add path    Attach one relative text file
  /files       List selected files
  /clear       Remove all attachments
  /doctor      Check local setup
  /quit        Leave without a request

Spaces are fine, e.g. /add data/May sales.csv
Try bird demo in your shell without a key."""


def _sensitive(text):
    return bool(_CREDENTIAL.search(text) or any(
        value and value in text for value in (os.getenv("HF_TOKEN", "").strip(), os.getenv("BIRD_API_KEY", "").strip())
    ))


def _valid_model(model):
    return bool(model and len(model) <= 256 and ".." not in model and _MODEL.fullmatch(model)
                and not _sensitive(model))


def _fit(text, width):
    """Keep long identifiers and wide filenames within one terminal row."""
    used = 0
    for i, char in enumerate(text):
        used += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if used > width:
            return text[:i - 1] + "…"
    return text


def prompt(*, plain: bool, model: str, attachments: list[str], doctor, validate, accent) -> tuple[str, str, list[str]] | None:
    """Collect options in memory. The launcher handles EOF and interrupts, and reads fresh file bytes."""
    def checked(paths):
        try:
            if any(not p.isprintable() or _sensitive(p) for p in paths):
                raise ValueError
            validate(paths)
        except (ValueError, OSError):
            print("Attachment refused. Check file or use /clear.")
            return False
        return True

    def count():
        return f"{len(files)} file" + ("" if len(files) == 1 else "s") + " selected"

    width = max(24, shutil.get_terminal_size().columns)
    files = list(attachments)
    valid = _valid_model(model)
    print(accent("Bird", plain) + "  ·  " + (_fit(model, width - 9) if valid else "Choose a model with /model id"))
    print("Docker tools run offline. Local exports go\nto a new bird-output-* folder here.")
    print("Your provider receives the task, filenames\nand tool output, which may include file data.")
    print("Inference may incur charges.\n")
    if files and checked(files):
        print(count() + "  ·  /files to review")
    print("Type a task  ·  /help  ·  Enter cancels")
    while True:
        line = input(accent("› ", plain)).strip()
        if not line:
            return None
        if not line.startswith("/"):
            if not valid:
                print("Choose a model with /model org/name:provider.")
            elif _sensitive(line):
                print("Remove possible keys before sending a task.")
            elif not files or checked(files):
                return line, model, files
            continue

        command, *args = line.split(maxsplit=1)
        if command == "/model":
            if args:
                if not _valid_model(args[0]):
                    print("Invalid model. Try /model org/name:provider.")
                    continue
                model, valid = args[0], True
            if valid:
                print(_fit(model, width))
            else:
                print("Choose a model with /model org/name:provider.")
        elif command == "/add":
            if not args:
                print("Use /add path, e.g. /add data/May sales.csv")
                continue
            path = args[0]
            if len(path) >= 2 and path[0] == path[-1] and path[0] in ("\"", "'"):
                path = path[1:-1]
            if checked([*files, path]):
                files.append(path)
                print(count())
        elif args:
            print("Unexpected argument. See /help.")
        elif command == "/files":
            if not files:
                print("No files selected. Use /add path.")
            elif checked(files):
                for path in files:
                    print("  " + _fit(path, width - 2))
        elif command == "/clear":
            files.clear()
            print("Selection cleared. Files on disk are intact.")
        elif command == "/doctor":
            doctor()
        elif command == "/help":
            print(_HELP)
        elif command == "/quit":
            return None
        else:
            print("Unknown command. See /help.")
