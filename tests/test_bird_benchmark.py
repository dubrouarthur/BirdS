"""Contract checks for the benchmark itself. Do not execute the benchmark from the test suite."""
from types import SimpleNamespace as Obj

import pytest

from scripts import bird_benchmark as benchmark


def test_catalogue_references_distinct_existing_tests_and_routes_each_selector_once():
    cases = benchmark.catalog()
    assert len(cases) >= 300
    assert {c.suite for c in cases} >= {
        "agent", "chat", "atelier", "web", "word", "pdf", "slides", "excel",
        "office", "images", "academie", "studio", "service",
    }
    selected = benchmark.select(cases, ["web.menu", "web", "web.menu", "excel.cycle"])
    assert selected == [case for case in cases if case.suite == "web" or case.id == "excel.cycle"]
    with pytest.raises(ValueError, match="unknown"):
        benchmark.select(cases, ["web.menu", "unknown"])


@pytest.mark.parametrize("bad", [
    "tests/test_compaction.py::test_removed",
    "../tests/test_compaction.py::test_invalid",
    "tests/test_compaction.py::test_name[only_one_variant]",
    "tests/test_unknown_module.py::test_unavailable",
])
def test_invalid_or_stale_references_are_rejected_without_import(tmp_path, bad):
    path = tmp_path / "cases.tsv"
    path.write_text(f"id\tnode\tgoal\nchat.stale\t{bad}\tRefus\n")
    with pytest.raises(ValueError):
        benchmark.catalog(path)


def test_same_test_under_a_new_name_does_not_inflate_coverage(tmp_path):
    path = tmp_path / "cases.tsv"
    node = "tests/test_preview_flow.py::test_gone_requires_both_presence_on_a_fresh_load_and_a_real_transition"
    path.write_text(f"id\tnode\tgoal\nweb.start\t{node}\tDémarrage\nweb.menu\t{node}\tMenu\n")
    with pytest.raises(ValueError, match="duplicate"):
        benchmark.catalog(path)


@pytest.mark.parametrize(("phase", "outcome", "expected"), [
    ("setup", "skipped", "incomplete"),
    ("call", "skipped", "incomplete"),
    ("call", "xpass", "incomplete"),
    ("call", "failed", "failed"),
    ("teardown", "failed", "failed"),
    ("teardown", "missing", "incomplete"),
    ("call", "passed", "passed"),
])
def test_a_case_requires_every_variant_and_phase(phase, outcome, expected):
    case = benchmark.Case("web.menu", "tests/test_example.py::test_menu", "Menu")
    receipts = benchmark.Receipts([case])
    assert receipts.result(case)["status"] == "incomplete"
    items = [Obj(nodeid=f"{case.node}[{language}]") for language in ("fr", "en")]
    receipts.pytest_collection_finish(Obj(items=items))
    for item in items:
        for step in ("setup", "call", "teardown"):
            status = outcome if item is items[-1] and step == phase else "passed"
            if status == "missing":
                continue
            report = Obj(nodeid=item.nodeid, when=step, outcome=status)
            if status == "xpass":
                report.wasxfail = "known problem"
                report.outcome = "passed"
            receipts.pytest_runtest_logreport(report)
    result = receipts.result(case)
    assert result["variants"] == 2 and result["status"] == expected


def test_running_everything_needs_explicit_selection():
    with pytest.raises(SystemExit) as exc:
        benchmark.main(["--run"])
    assert exc.value.code == 2
    with pytest.raises(ValueError, match="empty selection"):
        benchmark.run([], 100)


def test_macro_does_not_reward_more_variants_or_a_larger_suite():
    items = [{"id": name, "status": status, "variants": count} for name, status, count in [
        ("slides.cover", "passed", 1), ("slides.chart", "failed", 1), ("web.open", "passed", 100)]]
    scores = benchmark.scorecard(items, 3, 1)
    assert scores["macro_percent"] == 75
    assert scores["suites"]["slides"]["percent"] == 50
    assert scores["unresolved"] == ["slides.chart"]
    assert benchmark.scorecard(items[:1], 3, 0)["macro_percent"] is None
    assert benchmark.scorecard(items, 3, 2)["macro_percent"] is None
    with pytest.raises(ValueError):
        benchmark.scorecard(items + items, 6, 1)
    items[1]["status"] = "incomplete"
    assert benchmark.scorecard(items, 3, 0)["macro_percent"] is None
