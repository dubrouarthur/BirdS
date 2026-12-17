"""« Publier » in a real browser (docs/PUBLISH.md): the real app on a local port with a FAKE Vercel
(scripts/publish_demo.py), walked by Playwright (scripts/publish_e2e.js): the button, the dialog, the connection in
another tab, the signed card, the real steps, « En ligne », Réglages. Skipped where node or Playwright is missing."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _has_playwright() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    try:
        return subprocess.run([node, "-e", "require('playwright')"], cwd=ROOT, capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.mark.skipif(not _has_playwright(), reason="node with Playwright is not installed here")
def test_publish_end_to_end_in_a_browser(tmp_path):
    _walk(tmp_path, "publish_e2e.js")


@pytest.mark.skipif(not _has_playwright(), reason="node with Playwright is not installed here")
def test_publish_through_the_persons_repository_in_a_browser(tmp_path):
    """A project linked to a GitHub repository (a fake one): the route on the card, the repository step first, the
    fallback to the upload when Vercel cannot read it, a direct upload when the repository moved outside Bird."""
    _walk(tmp_path, "publish_e2e_git.js")


@pytest.mark.skipif(not _has_playwright(), reason="node with Playwright is not installed here")
def test_publish_an_app_that_keeps_data_in_a_browser(tmp_path):
    """« Garder les données » with a FAKE Supabase: line 2 and its connection, the person's project or a new one, the
    card's tables, the data step first, a table of the person's that blocks, a refused table said plainly, Réglages."""
    _walk(tmp_path, "publish_e2e_data.js", "--github", "--data")


def _walk(tmp_path, script: str, *flags: str) -> None:
    port = _free_port()
    env = {**os.environ, "BIRD_DATA_DIR": str(tmp_path), "PYTHONPATH": str(ROOT)}
    env.pop("PUBLISH_DEMO_DECLINE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "publish_demo.py"), "--port", str(port), *(flags or ("--github",))],
                              cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)  # fmt: skip
    try:
        for _ in range(120):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                break
            except OSError:
                if server.poll() is not None:
                    pytest.fail("the demo server stopped: " + (server.stdout.read().decode(errors="replace")[-800:]))
                time.sleep(0.25)
        else:
            pytest.fail("the demo server did not start")
        walk = subprocess.run(["node", str(ROOT / "scripts" / script)], cwd=ROOT, capture_output=True, text=True,
                              timeout=240, env={**env, "BIRD_URL": f"http://127.0.0.1:{port}/", "SHOTS": ""})  # fmt: skip
        assert walk.returncode == 0, walk.stdout[-2000:] + walk.stderr[-800:]
        assert walk.stdout.strip().endswith("ok")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
