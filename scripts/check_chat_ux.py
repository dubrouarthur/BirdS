"""Run the chat's visual and interaction checks against a disposable local demo.

Requires Node, Playwright and Chromium. Use --shots DIR to review the screenshots afterwards.
"""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
SUITES = (
    "model_picker", "reflexion_slider", "repo_picker", "session_web", "model_capabilities", "home_quick",
    "chat_recovery", "native_office_review", "native_coedit", "native_upload", "native_table", "native_size", "office_keep",
    "native_structure", "workbook_delivered_edit", "workbook_retry", "workbook_address", "image_progress", "chat_image_edit",
    "office_install", "workbook_chart_move", "native_reading", "workbook_add_sheet", "native_target",
    "native_guides", "workbook_selection", "ms365", "native_filmstrip", "native_alignment", "composer_split",
    "github_connector", "office_tabs", "native_mobile_text", "workbook_draft", "pagecheck", "admin_contacts",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="bird-ux-") as tmp:
        # Do not inherit provider credentials, BIRD_URL or a production database.
        keep = ("PATH", "HOME", "NODE_PATH", "LANG", "PLAYWRIGHT_BROWSERS_PATH", "BROWSER_PATH", "SystemRoot")
        env = {k: os.environ[k] for k in keep if k in os.environ}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        url = f"http://127.0.0.1:{port}/"
        shots = args.shots.resolve() if args.shots else Path(tmp)
        env.update(BIRD_URL=url, TMPDIR=tmp, BIRD_RATE_LIMIT="0", BIRD_IMG_RATE_LIMIT="0")
        server = subprocess.Popen(
            [sys.executable, "-I", "scripts/serve.py", "--demo", "--port", port], cwd=ROOT, env=env,
        )
        try:
            http = build_opener(ProxyHandler({}))
            for _ in range(150):
                if server.poll() is not None:
                    raise RuntimeError("The demo stopped during startup")
                try:
                    with http.open(url + "api/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.2)
            else:
                raise TimeoutError("The demo did not start")
            for name in SUITES:
                print(f"\n--- {name} ---", flush=True)
                folder = shots / name
                folder.mkdir(parents=True, exist_ok=True)
                subprocess.run(
                    ["node", f"tests/e2e/{name}.spec.js"], cwd=ROOT, env={**env, "SHOTS": str(folder)},
                    timeout=240, check=True,
                )
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
    print(f"All {len(SUITES)} chat UX suites passed.")


if __name__ == "__main__":
    main()
