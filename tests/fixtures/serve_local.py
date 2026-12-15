"""Run the deployed runner's main on loopback only, with its usual handlers and startup checks."""

import importlib.util
import os
import shutil
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace


def local_server(address, handler):
    return ThreadingHTTPServer(("127.0.0.1", address[1]), handler)


def orphaned_zombies(proc=Path("/proc")):
    """Linux charges dead processes to the test user's NPROC until PID 1 reaps them."""
    if sys.platform != "linux" or os.getuid() == 0:
        return 0
    count = 0
    for status in proc.glob("[0-9]*/status"):
        try:
            fields = dict(line.split(":", 1) for line in status.read_text(errors="replace").splitlines() if ":" in line)
            if (fields["PPid"].strip() == "1" and fields["State"].split()[0] == "Z"
                    and fields["Uid"].split()[0] == str(os.getuid())):
                count += 1
        except (OSError, KeyError, IndexError):
            continue
    return count


def local_limits(resource, zombies):
    # Only for the local fixture sharing the test user's UID. Leave all live
    # processes charged, including every child of this test and of the runner.
    def limit(kind, values):
        if kind == resource.RLIMIT_NPROC:
            values = tuple(n + zombies for n in values)
        return resource.setrlimit(kind, values)

    return SimpleNamespace(**{**vars(resource), "setrlimit": limit})


if __name__ == "__main__":
    spec = importlib.util.spec_from_file_location("bird_test_runner", sys.argv[1])
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.ThreadingHTTPServer = local_server
    # Only for this local test process. Portable LibreOffice needs its
    # installation directory (its launcher locates libraries beside itself).
    # Never copy the developer's entire PATH to the runner.
    office = shutil.which("soffice")
    if office and os.path.isabs(office) and not shutil.which("soffice", path=runner.ENV["PATH"]):
        runner.ENV["PATH"] += os.pathsep + os.path.dirname(office)
    if runner.ids_for(None) is None and (zombies := orphaned_zombies()):
        # Do not change the process-wide resource module, or the deployed runner.
        runner.resource = local_limits(runner.resource, zombies)
    runner.main()
