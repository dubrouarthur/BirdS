"""Fixed headless Qwen hooks. Never grant permissions or execute a tool.

Runs from system settings via /usr/bin/python3 -I -c. The preview process
shares empty markers with the hooks in this turn's private launcher
directory. No paths, prompts, tool arguments or command output are persisted.
"""
import hashlib
import json
import os
import stat
import sys
import time

REPAIR_TOOLS = frozenset({
    "read_file", "read_many_files", "glob", "grep_search", "list_directory",
    "write_file", "edit", "todo_write", "mcp__preview__check_page",
})
LIMIT = ("Bird preview repair only. Use local file tools and mcp__preview__check_page. "
         "If they are insufficient, stop and report what remains unverified.")

REASON = (
    "Bird repair check. An earlier browser check still needs attention on this draft. "
    "Continue only work authorized by the original request. If edits were requested, inspect the failing "
    "interaction or layout, fix its cause in the local project and repeat the same check_page on that page "
    "with the original steps and assertion. If already edited, retest first. Do not weaken the test, "
    "retry external actions or start additional tasks. If blocked, out of time, or asked only to inspect, "
    "finish with the specific limitation. State what was actually verified."
)
PREVIEW = (
    "Bird preview check. At least one edited web file still lacks a complete preview. "
    "Respect the user's scope and any instruction to skip checks. If appropriate, use check_page "
    "on the edited page with its linked files at both widths. For an interactive app, include the primary action "
    "and a specific result. "
    "Correct a confirmed defect, then repeat the same check. Do not retry commands or external actions. "
    "If blocked, finish with the specific limitation."
)


def _marked(folder, name):
    try:
        return stat.S_ISDIR(os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode)
    except FileNotFoundError:
        return False


def _mark(folder, name):
    try:
        os.mkdir(name, 0o700, dir_fd=folder)
        return True
    except FileExistsError:
        return False


def _web_asset(path):
    """Look only for an ancestor entry within the preview's four-component project limit."""
    parts = os.path.relpath(path).split(os.sep)
    if len(parts) > 4 or parts[0] == "..":
        return False
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    folder = os.open(".", flags)
    try:
        for i, part in enumerate(parts):
            for entry in ("index.html", "index.htm"):
                try:
                    if stat.S_ISREG(os.stat(entry, dir_fd=folder, follow_symlinks=False).st_mode):
                        return True
                except FileNotFoundError:
                    pass
            if i < len(parts) - 1:
                child = os.open(part, flags, dir_fd=folder)
                os.close(folder)
                folder = child
    except OSError:
        return False
    finally:
        os.close(folder)
    return False


def hook(event, folder, seconds, now):
    if not isinstance(event, dict):
        return
    kind = event.get("hook_event_name")
    if kind == "PreToolUse":
        # The same CLI process still knows its initial tools. A Stop continuation
        # may check and fix the local draft, never repeat a remote action or shell.
        # Return no decision on permitted tools so ordinary runtime policies apply.
        tool = event.get("tool_name")
        if _marked(folder, "preview-continued") and (not isinstance(tool, str) or tool not in REPAIR_TOOLS):
            return {"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny",
                                           "permissionDecisionReason": LIMIT}}
        return
    if kind == "PostToolUse" and event.get("tool_name") in ("edit", "write_file"):
        _mark(folder, "preview-edited")
        args = event.get("tool_input")
        path = args.get("file_path") if isinstance(args, dict) else None
        if isinstance(path, str) and path.lower().endswith((".html", ".htm", ".css", ".js", ".mjs")):
            if path.lower().endswith((".html", ".htm")) or _web_asset(path):
                # The standalone preview script matches this digest. A new edit while the
                # browser is running must survive even when it touches the same file.
                turn = os.fsencode(os.environ["QWEN_CODE_SYSTEM_SETTINGS_PATH"])
                key = hashlib.sha256(turn + b"\0" + os.fsencode(os.path.abspath(path))).hexdigest()
                _mark(folder, f"preview-dirty-{key}-{os.urandom(8).hex()}")
        return
    if kind != "Stop" or event.get("stop_hook_active") is not False or event.get("background_tasks"):
        return
    started = os.stat("system.json", dir_fd=folder, follow_symlinks=False)
    if not stat.S_ISREG(started.st_mode) or not 0 <= now - started.st_mtime < seconds - 60:
        return
    if not _marked(folder, "preview-edited") or _marked(folder, "preview-exhausted"):
        return
    failed = _marked(folder, "preview-pending")
    if not failed and not any(n.startswith("preview-dirty-") and _marked(folder, n) for n in os.listdir(folder)):
        return
    # One claim across batches, hook chains and concurrent invocations. Never relaunch the CLI.
    if _mark(folder, "preview-continued"):
        return {"decision": "block", "reason": REASON if failed else PREVIEW}


def main():
    try:
        event = json.loads(sys.stdin.buffer.read(2_000_000))
        folder = os.open(os.path.dirname(os.environ["QWEN_CODE_SYSTEM_SETTINGS_PATH"]),
                         os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            result = hook(event, folder, int(sys.argv[1]), time.time())
        finally:
            os.close(folder)
        if result:
            print(json.dumps(result))
    except (OSError, ValueError, RecursionError, KeyError, IndexError):
        pass  # A missing receipt cannot justify another generation.


if __name__ == "__main__":
    main()
