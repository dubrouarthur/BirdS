import pytest

from scripts import check_release


@pytest.mark.parametrize("problem", ["duplicate", "absent", "renamed", "unrun", "short", "partial", "crash", "ok"])
def test_release_requires_all_references_and_matching_successful_results(problem):
    cases = [(f"a.{i}", f"test_{i}") for i in range(300)]
    rows = [{"id": key, "node": node, "status": "passed", "variants": 2} for key, node in cases]
    report = {"ok": True, "mode": "offline", "pytest_exit": 0, "selected": 300, "catalog_size": 300,
              "counts": {"passed": 300, "failed": 0, "incomplete": 0}, "results": rows}
    if problem == "ok":
        check_release.verify(report, cases)
        return
    if problem == "duplicate":
        rows[-1] = rows[0]
    elif problem == "absent":
        rows.pop()
    elif problem == "renamed":
        rows[-1]["node"] = "new_test"
    elif problem == "unrun":
        rows[0]["variants"] = 0
    elif problem == "short":
        report["selected"] = 1
    elif problem == "partial":
        rows[-1]["status"] = "incomplete"
    else:
        report["pytest_exit"] = 1
    with pytest.raises(ValueError):
        check_release.verify(report, cases)


def test_refuse_a_stale_report_before_starting_any_check(tmp_path, monkeypatch):
    monkeypatch.setattr(check_release, "check", lambda _: pytest.fail("stale report"))
    old = tmp_path / "old.json"
    old.write_text("{}")
    with pytest.raises(SystemExit) as exc:
        check_release.main(["--json", str(old)])
    assert exc.value.code == 2


@pytest.mark.parametrize("line", ["# skipped 1", "# todo 1", "# fail 1", "# cancelled 1", "# tests 0", "# pass 0"])
def test_missing_browser_or_incomplete_js_summary_blocks_release(line):
    complete = "# tests 2\n# pass 2\n# skipped 0\n# todo 0\n# fail 0\n# cancelled 0\n"
    check_release.verify_js(complete)
    key = line.rsplit(" ", 1)[0]
    with pytest.raises(ValueError):
        check_release.verify_js(complete.replace(key + " 0", line).replace(key + " 2", line))
    with pytest.raises(ValueError):
        check_release.verify_js(complete + line + "\n")
