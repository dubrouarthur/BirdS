"""Local regression gate. Run in an isolated checkout with the development dependencies.

    .venv/bin/python -I scripts/check_release.py --json /tmp/bird-release.json

Stops on the first failure. Never deploys, contacts a model, or accepts an earlier
report as evidence. Run check_chat_ux.py separately for UI changes. Before and after
a hosted rollout, also run check_runtime_delivery.py --production --live-one against
the authorized checkpoint. Only that probe provisions a real private machine.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify(report, manifest):
    """Match the complete set of scenario identities, including the underlying tests."""
    expected = dict(manifest)
    results = report["results"]
    if not (report["mode"] == "offline" and report["ok"] is True and report["pytest_exit"] == 0
            and report["selected"] == report["catalog_size"] == len(manifest) == len(expected) == len(results)
            and len(expected) >= 300 and len(set(expected.values())) == len(expected)
            and report["counts"] == {"passed": len(expected), "failed": 0, "incomplete": 0}):
        raise ValueError("Incomplete campaign")
    for result in results:
        if (result["status"] != "passed" or type(result["variants"]) is not int or result["variants"] < 1
                or result["id"] not in expected or expected.pop(result["id"]) != result["node"]):
            raise ValueError("Missing or inconsistent receipt")


def verify_js(tap):
    """Node exits zero even if a browser dependency made tests skip."""
    for metric in ("skipped", "todo", "fail", "cancelled", "pass", "tests"):
        values = re.findall(rf"^# {metric} (\d+)$", tap, re.MULTILINE)
        if len(values) != 1 or (int(values[0]) > 0) != (metric in ("pass", "tests")):
            raise ValueError(f"Incomplete Node test run ({metric})")


def check(output):
    js = sorted(str(f.relative_to(ROOT)) for f in (ROOT / "tests/js").glob("*.test.mjs"))
    if not js:
        raise ValueError("No JavaScript tests found")
    python = [sys.executable, "-IB"]
    steps = [
        [*python, "-m", "ruff", "check", "--no-cache", "birds", "scripts", "tests"],
        ["node", "--test", "--test-reporter=tap", "--test-concurrency=1", *js],
        [*python, "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short", "tests/test_check_release.py",
         "tests/test_bird_benchmark.py", "tests/test_web.py::test_static_payload_budget",
         "tests/test_check_runtime_delivery.py", "tests/test_factory_transport.py", "tests/test_provider_canvas.py",
         "tests/test_chat_page_continuation.py", "tests/test_chat_private_runner.py", "tests/test_canvas_handoff_plan.py",
         "tests/test_web_build_route.py", "tests/test_catalogue_propagation.py", "tests/test_catalogue_chat.py",
         "tests/test_session_workspace_status.py", "tests/test_pagecheck.py", "tests/test_work_page_failures.py",
         "tests/test_personal_google.py", "tests/test_personal_data.py", "tests/test_personal_brief.py", "tests/test_vault.py",
         "tests/test_connectors_chat.py",
         "tests/test_model_switch.py", "tests/test_birdcloud_metering.py", "tests/test_model_status.py",
         "tests/test_session_environment.py", "tests/test_atelier_api.py", "tests/test_atelier_api_secret.py",
         "tests/test_project_runner.py", "tests/test_atelier_command_receipts.py",
         "tests/test_atelier_steps.py", "tests/test_work_background.py", "tests/test_edit_failures.py",
         "tests/test_code_path.py::test_adjacent_identical_success_checks_reuse_one_browser_run_then_revalidate_after_edit",
         "tests/test_code_path.py::test_verified_check_is_local_to_the_browser_and_exact_project",
         "tests/test_code_path.py::test_failed_browser_script_does_not_displace_native_page_check",
         "tests/test_code_path.py::test_fallback_page_check_obeys_limits_and_only_probes_an_unchecked_revision",
         "tests/test_project_recovery.py", "tests/test_work_context_pressure.py", "tests/test_agent_call_compaction.py",
         "tests/test_workspace_api.py", "tests/test_account_history_store.py", "tests/test_code_library.py",
         "tests/test_compaction_activity.py", "tests/test_model_failover.py", "tests/test_gpt_oss.py",
         "tests/test_pagecheck_resilience.py", "tests/test_workshop_lease_recovery.py", "tests/test_runner_browser_guard.py",
         "tests/test_accounts.py", "tests/test_sso.py", "tests/test_sso_draft.py", "tests/test_bird_qa_login.py", "tests/test_account_access.py", "tests/test_subscription_terms.py",
         "tests/test_subscription_quote.py", "tests/test_subscription_routes.py",
         "tests/test_project_startup.py", "tests/test_account_vm.py", "tests/test_credit_catalogue_preview.py",
         "tests/test_credit_pricing.py", "tests/test_agent_reasoning_resume.py", "tests/test_code_project_reservations.py",
         "tests/test_codegit_store.py", "tests/test_quota_resume_receipts.py", "tests/test_quota_api.py",
         "tests/test_pdf_languages.py", "tests/test_pdf_cjk.py", "tests/test_runner_network_feedback.py",
         "tests/test_groundwater.py", "tests/test_station_traffic.py", "tests/test_runner_fixture.py",
         "tests/test_pdf_layout.py", "tests/test_pdf_plain_translation.py", "tests/test_pdf_translation.py",
         "tests/test_pdf_illustrated.py", "tests/test_pdf_translation_regroup.py", "tests/test_pdf_translation_retry.py",
         "tests/test_native_image.py", "tests/test_office_photo_selection.py",
         "tests/test_delivery_completion.py", "tests/test_partial_deliveries.py", "tests/test_batch_evidence.py",
         "tests/test_deck_workbook.py", "tests/test_deckcode.py::test_undated_sales_deck_repair",
         "tests/test_doccode.py::test_ratio_precision_is_scoped",
         "tests/test_doccode.py::test_percentage_precision_survives_revision_without_rounding_or_summing_ratios",
         "tests/test_chat_page_continuation.py::test_placeholder_asset_is_incomplete_even_with_a_csp",
         "tests/test_work_new_project.py::test_placeholders_cannot_get_a_browser_receipt_before_real_assets_arrive",
         "tests/test_birddeck.py::test_decision_with_a_named_meeting_is_not_a_placeholder",
         "tests/test_birddeck.py::test_decision_does_not_mask_missing_values",
         "tests/test_office_design_guidance.py::test_native_deck_limits_and_revision_target_match_the_writer",
         "tests/test_native_covers.py", "tests/test_native_chart_edit.py", "tests/test_deck_heritage.py",
         "tests/test_pptx_charts.py", "tests/test_mirror_notes.py", "tests/test_office_receipt.py",
         "tests/test_native_cover_metrics.py", "tests/test_live_turns.py", "tests/test_history_replay.py",
         "tests/test_detached_account.py", "tests/test_account_answer.py",
         "tests/test_pagecheck_geometry.py", "tests/test_pagecheck_recovery.py", "tests/test_runner_layout.py",
         "tests/test_hidden_overlays.py", "tests/test_project_aftershot.py", "tests/test_work_load_error.py",
         "tests/test_product_layout.py",
         "tests/test_factory_review.py", "tests/test_factory_review_budget.py",
         "tests/test_atelier_visual.py::test_review_only_accepts_bounded_observations_and_preserves_playwright_facts",
         "tests/test_deck_freeform.py", "tests/test_deckcode.py::test_repair_covered_label_before_delivery",
         "tests/test_atelier_resume.py",
         "tests/test_direct_page_repair.py", "tests/test_atelier_relay_gate.py", "tests/test_browser_boot.py"],
        [*python, "scripts/bird_benchmark.py", "--run", "all", "--json", str(output)],
    ]
    manifest = [line.split("\t")[:2] for line in
                (ROOT / "tests/data/bird_benchmark.tsv").read_text(encoding="utf-8").splitlines()[1:]]
    with tempfile.TemporaryDirectory(prefix="bird-release-") as home:
        env = {"HOME": home, "TMPDIR": home, "LANG": "C.UTF-8", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
               "PATH": os.environ.get("PATH", os.defpath)}
        browser = {key: os.environ[key] for key in ("NODE_PATH", "BROWSER_PATH", "PLAYWRIGHT_BROWSERS_PATH")
                   if key in os.environ}
        for step in steps:
            print("Checking", " ".join(step[:5]), flush=True)
            if step[0] == "node":
                result = subprocess.run(step, cwd=ROOT, env={**env, **browser}, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8")
                print(result.stdout, flush=True)
                result.check_returncode()
                verify_js(result.stdout)
                continue
            if "tests/test_runner_layout.py" in step:
                env["BIRD_TEST_PLAYWRIGHT"] = subprocess.check_output(
                    ["node", "-p", "require('path').dirname(require.resolve('playwright-core'))"],
                    cwd=ROOT, env={**env, **browser}, text=True).strip()
            subprocess.run(step, cwd=ROOT, env=env, check=True)
    verify(json.loads(output.read_text(encoding="utf-8")), manifest)
    print("Local gate passed. Browser, live service and deployment checks are separate.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, required=True, help="new benchmark output path")
    args = parser.parse_args(argv)
    if os.path.lexists(args.json) or not args.json.parent.is_dir():
        parser.error("Provide a new report path inside an existing directory")
    try:
        check(args.json.absolute())
    except subprocess.CalledProcessError as error:
        print("Release gate failed at", error.cmd[0], file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, ValueError) as error:
        print("Release gate failed:", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
