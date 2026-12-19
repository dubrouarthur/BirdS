"""Write native Harbor ATIF traces outside the working copy. POSIX host only."""

from __future__ import annotations

import json
import os
import re
import stat
import threading
import uuid
from pathlib import Path

_PRIVATE = {"reasoning", "reasoning_content", "thinking", "chain_of_thought"}
_SECRET = re.compile(r"(?:^|[_-])(?:token|secret|password|api[_-]?key|authorization|cookie)$", re.I)
_TOKEN = re.compile(r"(?i)\b(?:bearer\s+[^\s'\"]+|(?:hf_|sk-)[a-z0-9_-]{12,})")
_HIDDEN = "[redacted]"


def _clean(value, keys):
    if isinstance(value, dict):
        return {_clean(k, keys): _HIDDEN if _SECRET.search(k) else _clean(v, keys)
                for k, v in value.items() if k.lower() not in _PRIVATE}
    if isinstance(value, list):
        return [_clean(v, keys) for v in value]
    if isinstance(value, str):
        for key in keys:
            value = value.replace(key, _HIDDEN)
        return _TOKEN.sub(_HIDDEN, value)
    return value


def _identity(parent, info):
    return (parent.st_dev, parent.st_ino, info.st_dev, info.st_ino, info.st_ctime_ns,
            info.st_size, info.st_mode, info.st_nlink)


def _write(path, payload, previous):
    if not path.is_absolute() or ".." in path.parts or path.is_relative_to(Path.cwd()):
        raise ValueError("use an absolute log destination outside the task directory")
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open("/", flags)
    try:
        for part in path.parent.parts[1:]:
            child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        info = os.fstat(directory)
        if info.st_uid not in (0, os.geteuid()) or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise PermissionError("use a private log directory")
        # Work only in this trusted directory. Publish complete JSON, never truncate in place.
        temp = ".bird-" + uuid.uuid4().hex
        fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        with os.fdopen(fd, "wb") as stream:
            try:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
                if previous is None:
                    # Exclusive creation, even when the existing target is a dangling symlink.
                    os.link(temp, path.name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
                else:
                    current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
                    if _identity(info, current) != previous:
                        raise PermissionError("trajectory destination changed")
                    os.replace(temp, path.name, src_dir_fd=directory, dst_dir_fd=directory)
                    temp = None
            finally:
                if temp is not None:
                    os.unlink(temp, dir_fd=directory)
            return _identity(info, os.fstat(stream.fileno()))
    finally:
        os.close(directory)


class Trajectory:
    """Persist each observed action without needing a shutdown hook or a resumed session."""

    def __init__(self, path, task, model, records=()):
        if not isinstance(task, str) or not isinstance(model, str):
            raise ValueError("the task and model must be strings")
        names = ("OPENAI_API_KEY", "BIRD_API_KEY", "HF_TOKEN", "HLB_SANDBOX_KEY")
        self._keys = [os.environ[k] for k in names if os.environ.get(k)]
        self._path = Path(path)
        self._trace = {"schema_version": "ATIF-v1.8", "session_id": str(uuid.uuid4()),
                       "agent": {"name": "bird", "version": "0.1.0", "model_name": _clean(model, self._keys)},
                       "steps": [{"step_id": 1, "source": "user", "message": _clean(task, self._keys)}]}
        self._previous = None
        self._closed = False
        self._lock = threading.Lock()
        for record in records:
            self._add(record)
        self._checkpoint()

    def __len__(self):
        return len(self._trace["steps"]) - 1

    def _add(self, record):
        if self._closed:
            raise ValueError("trajectory already ended")
        index = len(self) + 2
        step = {"step_id": index, "source": "agent", "message": ""}
        if "answer" in record:
            if not isinstance(record["answer"], str):
                raise ValueError("expected one terminal answer")
            step["message"] = _clean(record["answer"], self._keys)
            self._closed = True
        else:
            tool, args, result = record["tool"], record["arguments"], record["result"]
            if not isinstance(tool, str) or not tool or not isinstance(args, dict) or not isinstance(result, str):
                raise ValueError("invalid tool record")
            call = f"call_{index}"
            step["tool_calls"] = [{"tool_call_id": call, "function_name": _clean(tool, self._keys),
                                   "arguments": _clean(args, self._keys)}]
            step["observation"] = {"results": [{"source_call_id": call, "content": _clean(result, self._keys)}]}
        self._trace["steps"].append(step)

    def _checkpoint(self):
        try:
            data = json.dumps(self._trace, allow_nan=False, ensure_ascii=False).encode()
            self._previous = _write(self._path, data, self._previous)
        except Exception:
            self._closed = True
            raise

    def append(self, record):
        # Project reads may finish concurrently. Keep their step IDs and snapshots in lockstep.
        with self._lock:
            self._add(record)
            self._checkpoint()


def write_trajectory(path, task, model, records):
    """Validate a complete trace before exclusively creating the destination."""
    Trajectory(path, task, model, records)
