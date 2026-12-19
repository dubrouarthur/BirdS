"""Run the chat's visual and interaction checks against a disposable local demo.

Requires Node, Playwright and Chromium. Use --shots DIR to review the screenshots afterwards.
"""

import argparse
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
SUITES = (
    "home_stability", "model_picker", "model_oss", "cloud_arena", "studio_cloud", "reflexion_slider", "repo_picker", "session_web", "model_capabilities", "home_quick",
    "chat_recovery", "chat_resume", "native_office_review", "native_coedit", "native_upload", "native_table", "native_size", "office_keep",
    "native_structure", "native_chart", "native_image", "attachment_slides", "native_recovery", "workbook_single", "workbook_delivered_edit", "workbook_retry",
    "workbook_address", "workbook_resume", "image_progress", "chat_image_edit",
    "office_install", "workbook_chart_move", "native_reading", "workbook_add_sheet", "native_target",
    "native_guides", "workbook_selection", "ms365_pair", "ms365", "native_filmstrip", "native_alignment", "composer_split",
    "github_connector", "office_tabs", "native_mobile_text", "workbook_draft", "pagecheck", "pagecheck_steps", "admin_contacts",
    "project_recovery", "studio_draft_recovery", "studio_conflicts", "chat_file_batch", "chat_large_pdf", "chat_upload_flow", "chat_storage_failure", "chat_quota",
    "chat_pptx_preview", "kpi", "kpi_trend", "kpi_compare", "native_covers",
    "native_find", "native_layers", "native_themes", "native_arrange", "workbook_entry", "code_refresh", "canvas_public_resources", "atelier_game_touch", "canvas_three_zip",
    "chat_slice_resume", "chat_plan", "chat_duplicate_files", "chat_entity_cards", "consumption", "monthly_badge", "upgrade",
    "admin_access", "admin_model_controls", "cloud_pricing", "admin_accounts", "sso",
    "admin_subscriptions", "admin_quality", "admin_overview", "cloud_center", "account_history_tabs", "chat_reload",
    "atelier_resume", "atelier_completion", "repo_manager", "chat_compaction", "workspace_live",
    "factory_notice", "admin_factory", "admin_model_profiles", "admin_image_name", "admin_cloud_pricing", "admin_plan_models",
    "personal_brief", "welcome",
)


ACADEMY = (
    "academy_network", "academy_courses", "academy_energy", "academy_prompt",
    "academy_orientation", "academy_explore", "academy_interactions", "academy_simulations",
    "academy_practice", "academy_glossary", "academy_account",
)


def run(suites, output, *, exam=None, programme=False, account=False, energy=False):
    with tempfile.TemporaryDirectory(prefix="bird-ux-") as tmp:
        # Do not inherit provider credentials, BIRD_URL or a production database.
        keep = ("PATH", "HOME", "NODE_PATH", "LANG", "PLAYWRIGHT_BROWSERS_PATH", "BROWSER_PATH", "SystemRoot")
        env = {k: os.environ[k] for k in keep if k in os.environ}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        url = f"http://127.0.0.1:{port}/"
        shots = output.resolve() if output else Path(tmp)
        env.update(BIRD_URL=url, TMPDIR=tmp, BIRD_RATE_LIMIT="0", BIRD_IMG_RATE_LIMIT="0")
        script = ["tests/fixtures/academy_program_server.py"] if programme else ["scripts/serve.py", "--demo"]
        if energy:
            script.append("--demo-energy")
        if account:
            script = ["tests/fixtures/account_server.py", "--workspace", "--messages", "100"]
        server_env = {**env, "BIRD_SIGNING_SECRET": secrets.token_hex(32)} if exam else env
        server = subprocess.Popen(
            [sys.executable, "-I", *script, "--port", port], cwd=ROOT, env=server_env,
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
            for name in suites:
                label = f"{name}-{exam}" if exam else name
                print(f"\n--- {label} ---", flush=True)
                folder = shots / label
                folder.mkdir(parents=True, exist_ok=True)
                subprocess.run(
                    ["node", f"tests/e2e/{name}.spec.js"], cwd=ROOT,
                    env={**env, "SHOTS": str(folder), "LANG_TEST": exam or "fr"},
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--academy", action="store_true", help="Check the Academy, exams and programmes instead.")
    suites = (*SUITES, "workspace_studio", "footprint")
    group.add_argument("--only", choices=suites, nargs="+", metavar="SUITE",
                       help="Replay named chat suites on their usual fixtures. Default: all.")
    args = parser.parse_args()
    if args.academy:
        run(ACADEMY, args.shots)
        for language in ("fr", "en"):
            run(("academy_exam",), args.shots, exam=language)
        for name in ("academy_program", "academy_creator"):
            run((name,), args.shots, programme=True)
        print("All Academy UX suites passed.")
    else:
        selected = set(args.only or suites)
        regular = tuple(name for name in SUITES if name in selected)
        if regular:
            run(regular, args.shots)
        if "workspace_studio" in selected:
            run(("workspace_studio",), args.shots, account=True)
        if "footprint" in selected:
            run(("footprint",), args.shots, energy=True)
        print(f"Passed {len(selected)} of {len(suites)} chat UX suites selected for this run.")


if __name__ == "__main__":
    main()
