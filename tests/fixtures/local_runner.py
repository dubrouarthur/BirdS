"""One real local runner per test module, with an isolated workspace and bounded startup."""

import os
import shutil
import socket
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from subprocess import DEVNULL, Popen

import httpx
import pytest

from birds.harness.config import Config
from tests.runner_workdir import runner_workdir

RUNNER = Path(__file__).resolve().parents[2] / "deploy/runner/runner.py"
TOKEN = "test-token-0123456789abcdefgh"


def _wait_ready(child, url):
    with httpx.Client(trust_env=False, timeout=1) as client:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if child.poll() is not None:
                pytest.fail(f"local runner exited during startup (status {child.returncode})")
            try:
                response = client.get(url + "/healthz")
                if response.status_code == 200 and response.json().get("ok") is True:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
    pytest.fail("local runner did not become healthy within 10 seconds")


@contextmanager
def local_runner(*, volume=None, stderr=DEVNULL, **settings):
    """A supplied volume belongs to the caller, so it can survive runner restarts."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    work = runner_workdir() if volume is None else volume
    try:
        # Never bind a profile's production port or write to its deployment mount.
        env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, **settings,
               "RUNNER_WORK": str(work), "PORT": str(port)}
        command = [sys.executable, "-I", "-B", str(Path(__file__).with_name("serve_local.py")), str(RUNNER)]
        with Popen(command, env=env, stdout=DEVNULL, stderr=stderr) as child:
            try:
                _wait_ready(child, url)
                yield url, work
            finally:
                # Popen.__exit__ waits for the process before we remove its workspace.
                child.kill()
    finally:
        if volume is None:
            shutil.rmtree(work, ignore_errors=True)


@pytest.fixture(scope="module")
def office_runner(tmp_path_factory):
    with local_runner() as (url, _):
        yield Config(workspace=tmp_path_factory.mktemp("ws"), audit_file=None, runner_url=url, runner_token=TOKEN)
