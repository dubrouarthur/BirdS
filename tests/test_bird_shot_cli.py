"""Offline checks for the Atelier bird-shot command. Serve synthetic HTML on loopback only."""

import json
import os
import shutil
import stat
import struct
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy/atelier/toolbox/bird-shot.cjs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node.js unavailable")


def run_shot(url, dest, *flags):
    run = subprocess.run([NODE, SCRIPT, url, dest, *map(str, flags)], capture_output=True, timeout=50, text=True)
    assert run.stdout.startswith("BIRD-SHOT "), run.stderr
    info = json.loads(run.stdout.removeprefix("BIRD-SHOT "))
    assert info["ok"] == (run.returncode == 0)
    return info


@pytest.fixture
def site(monkeypatch):
    chromium = os.getenv("BIRD_CHROMIUM") or shutil.which("chromium")
    if not chromium:
        pytest.skip("no local Chromium")
    monkeypatch.setenv("BIRD_CHROMIUM", chromium)
    if not os.getenv("BIRD_PLAYWRIGHT"):
        module = subprocess.run([NODE, "-p", "require.resolve('playwright-core')"], capture_output=True, text=True)
        if module.returncode:
            pytest.skip("no local playwright-core")
        monkeypatch.setenv("BIRD_PLAYWRIGHT", module.stdout.strip())
    hits = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.server.server_port)
            if self.path == "/stalled":
                threading.Event().wait(12)
                return
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", other + "/")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f"""<!doctype html><title>Projet Bird</title>
            <style>body{{margin:0;height:1000px}}@media(prefers-color-scheme:dark){{body{{width:1400px}}}}</style>
            <h1>Bonjour</h1><img src="{other}/image">
            <script>console.error('x'); throw Error('boom')</script>""".encode())

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as app, ThreadingHTTPServer(("127.0.0.1", 0), Site) as trap:
        other = f"http://127.0.0.1:{trap.server_port}"
        for server in (app, trap):
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{app.server_port}"
        finally:
            app.shutdown()
            trap.shutdown()
        assert trap.server_port not in hits


@pytest.mark.parametrize("target", ["file:///etc/hosts", "http://127.0.0.1:80/", "http://localhost:5000@host/"])
def test_invalid_target_writes_nothing(tmp_path, target):
    assert not run_shot(target, tmp_path / "out.png")["ok"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("dark", [False, True])
def test_machine_preview(site, tmp_path, dark):
    dest = tmp_path / "bird_shot.png"
    flags = ["--dark", "--full", "--wait", "30"] if dark else []
    width, height = (1280, 800) if dark else (360, 640)
    url = site.replace("127.0.0.1", "localhost") if dark else site
    info = run_shot(url + "/", dest, "--width", width, "--height", height, *flags)
    assert info["ok"], info
    assert (info["status"], info["title"], info["overflow_px"]) == (200, "Projet Bird", 120 if dark else 0)
    assert "x" in info["console_errors"] and "boom" in info["page_errors"]
    assert "Bonjour" in info["text"] and info["blocked"] >= 1
    assert struct.unpack(">II", dest.read_bytes()[16:24]) == (width, info["doc_height"] if dark else height)
    assert stat.S_IMODE(dest.stat().st_mode) == 0o600


def test_redirect_does_not_contact_other_port(site, tmp_path):
    assert not run_shot(site + "/redirect", tmp_path / "out.png")["ok"]
    assert not list(tmp_path.iterdir())


def test_stalled_local_server_fails_without_png(site, tmp_path):
    info = run_shot(site + "/stalled", tmp_path / "out.png")
    assert not info["ok"] and info["ms"] < 30000
    assert not list(tmp_path.iterdir())


def test_existing_destination_untouched(site, tmp_path):
    target = tmp_path / "original"
    target.write_bytes(b"untouched")
    dest = tmp_path / "shot.png"
    dest.symlink_to(target)
    assert not run_shot(site + "/", dest)["ok"]
    assert target.read_bytes() == b"untouched" and dest.is_symlink() and len(list(tmp_path.iterdir())) == 2
