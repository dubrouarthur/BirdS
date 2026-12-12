"""Temporary work roots for the local Bird Runner integration tests."""

import errno
import tempfile
from pathlib import Path


def runner_workdir(prefix: str = "bird-runner-") -> Path:
    # Prefer a shared parent outside /tmp, which the runner can mount privately per command.
    # An existing /var/tmp may be read-only. Try the mkdir itself, then let tempfile choose
    # a writable location (including TMPDIR). Keep unrelated failures, e.g. a full disk, visible.
    try:
        work = Path(tempfile.mkdtemp(prefix=prefix, dir="/var/tmp"))
    except OSError as exc:
        if exc.errno not in (errno.EROFS, errno.EACCES, errno.EPERM, errno.ENOENT, errno.ENOTDIR):
            raise
        work = Path(tempfile.mkdtemp(prefix=prefix))
    work.chmod(0o711)  # session users can traverse the root but cannot list one another's files
    return work
