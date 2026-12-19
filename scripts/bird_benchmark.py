"""Bird Benchmark — check a catalogue or run a subset of offline regression tests.

    .venv/bin/python -I scripts/bird_benchmark.py --check
    .venv/bin/python -I scripts/bird_benchmark.py --list web
    .venv/bin/python -I scripts/bird_benchmark.py --run web.menu excel.cycle --json report.json

A scenario owns one pytest function and all of its variants. Merely finding or
collecting a test never counts as a pass. No calls to the live evaluation scripts.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "tests/data/bird_benchmark.tsv"
NODE = re.compile(r"(tests/test_[a-z0-9_]+\.py)::(test_[a-zA-Z0-9_]+)")


@dataclass(frozen=True)
class Case:
    id: str
    node: str
    goal: str

    @property
    def suite(self):
        return self.id.split(".")[0]


def catalog(path=CATALOG):
    """Check all references without importing tests or starting a service."""
    header, *lines = path.read_text(encoding="utf-8").splitlines() or [""]
    if header != "id\tnode\tgoal" or not lines:
        raise ValueError(f"{path}: empty or invalid catalogue")
    functions, cases, ids, nodes, goals = {}, [], set(), set(), set()
    for line, row in enumerate(lines, start=2):
        fields = row.split("\t")
        where = f"{path}:{line}"
        if len(fields) != 3 or not all(v and v == v.strip() for v in fields):
            raise ValueError(f"{where}: expected three nonempty fields")
        case = Case(*fields)
        if not re.fullmatch(r"[a-z]+\.[a-z][a-z0-9-]*", case.id):
            raise ValueError(f"{where}: invalid scenario id {case.id}")
        if case.id in ids or case.node in nodes or case.goal.casefold() in goals:
            raise ValueError(f"{where}: duplicate id, test or goal for {case.id}")
        match = NODE.fullmatch(case.node)
        if not match:
            raise ValueError(f"{where}: expected tests/test_file.py::test_function")
        file, name = match.groups()
        if file not in functions:
            source = ROOT / file
            if not source.is_file() or source.is_symlink():
                raise ValueError(f"{where}: missing or indirect test file {file}")
            tree = ast.parse(source.read_bytes(), filename=file)
            functions[file] = Counter(f.name for f in tree.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)))
        if functions[file][name] != 1:
            raise ValueError(f"{where}: missing or ambiguous {case.node}")
        cases.append(case)
        ids.add(case.id)
        nodes.add(case.node)
        goals.add(case.goal.casefold())
    return cases


def select(cases, selectors):
    keys = set(selectors)
    unknown = keys - {c.id for c in cases} - {c.suite for c in cases} - {"all"}
    if unknown:
        raise ValueError("unknown scenario or suite: " + ", ".join(sorted(unknown)))
    if not keys or "all" in keys:
        return cases
    return [c for c in cases if c.id in keys or c.suite in keys]


class Receipts:
    """Summarize all collected variants, including setup and teardown failures."""

    def __init__(self, cases):
        self.by_node = {c.node: {} for c in cases}

    def pytest_collection_finish(self, session):
        for item in session.items:
            node = item.nodeid.split("[", 1)[0]
            if node not in self.by_node or item.nodeid in self.by_node[node]:
                raise ValueError(f"unexpected or duplicate test: {item.nodeid}")
            self.by_node[node][item.nodeid] = {}

    def pytest_runtest_logreport(self, report):
        phases = self.by_node[report.nodeid.split("[", 1)[0]][report.nodeid]
        phases[report.when] = "xfail" if hasattr(report, "wasxfail") else report.outcome

    def result(self, case):
        variants = self.by_node[case.node]
        complete = {"setup": "passed", "call": "passed", "teardown": "passed"}
        if any("failed" in phases.values() for phases in variants.values()):
            status = "failed"
        elif not variants or any(phases != complete for phases in variants.values()):
            status = "incomplete"
        else:
            status = "passed"
        return {"id": case.id, "node": case.node, "status": status, "variants": len(variants)}


def scorecard(results, total, exit_code):
    """Equal weight per named case within a suite, regardless of parametrization."""
    groups = {}
    seen = set()
    for row in results:
        case = row["id"]
        if case in seen or row["status"] not in ("passed", "failed", "incomplete"):
            raise ValueError(f"Invalid receipt for {case}")
        seen.add(case)
        group = groups.setdefault(case.split(".")[0], Counter())
        group[row["status"]] += 1
    if not groups or len(seen) > total:
        raise ValueError("Invalid sample size")
    suites = {}
    rates = []
    for name, group in sorted(groups.items()):
        n = sum(group.values())
        rate = 100 * group["passed"] / n
        rates.append(rate)
        suites[name] = {"cases": n, "passed": group["passed"], "failed": group["failed"],
                        "incomplete": group["incomplete"], "percent": round(rate, 2)}
    # A missing receipt is never silently discarded, and a partial run has no overall score.
    complete = (len(seen) == total and exit_code in (0, 1)
                and not any(g["incomplete"] for g in suites.values())
                and bool(exit_code) == any(g["failed"] for g in suites.values()))
    return {"scope": "offline_regression", "suites": suites,
            "macro_percent": round(sum(rates) / len(rates), 2) if complete else None,
            "unresolved": [r["id"] for r in results if r["status"] != "passed"]}


def run(cases, total):
    import pytest

    if not cases:
        raise ValueError("empty selection would trigger pytest discovery")
    receipts = Receipts(cases)
    args = ["-q", "--tb=short", "-p", "no:cacheprovider", *(case.node for case in cases)]
    # Only the local fixtures are wanted. Do not pass account credentials, endpoint
    # settings, global pytest plugins, a developer's home or their local Bird data.
    with tempfile.TemporaryDirectory(prefix="bird-benchmark-") as home:
        env = {"HOME": home, "TMPDIR": home, "LANG": "C.UTF-8", "PATH": os.defpath,
               "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        with patch.dict(os.environ, env, clear=True):
            code = pytest.main(args, plugins=[receipts])
    results = [receipts.result(case) for case in cases]
    counts = Counter(r["status"] for r in results)
    return {"schema": 1, "mode": "offline", "catalog_size": total, "selected": len(cases),
            "scorecard": scorecard(results, total, int(code)),
            "pytest_exit": int(code), "ok": code == 0 and counts["passed"] == len(cases),
            "counts": {key: counts[key] for key in ("passed", "failed", "incomplete")}, "results": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="check references only (default)")
    modes.add_argument("--list", action="store_true", help="show the objectives and pytest selectors")
    modes.add_argument("--run", action="store_true", help="execute a selection or explicitly request all")
    parser.add_argument("--json", type=Path, help="new report file, only for --run")
    parser.add_argument("selectors", nargs="*", help="one or more exact scenario or suite names, or all")
    args = parser.parse_args(argv)
    if args.run and not args.selectors:
        parser.error("--run requires at least one selector (or all)")
    if args.json and (not args.run or args.json.exists() or not args.json.parent.is_dir()):
        parser.error("--json requires --run and a new file in an existing directory")
    try:
        all_cases = catalog()
        cases = select(all_cases, args.selectors)
    except (OSError, ValueError, SyntaxError) as error:
        parser.error(str(error))
    if args.list:
        for case in cases:
            print(case.id, case.goal, case.node, sep="\t")
    if not args.run:
        print(f"{len(cases)} references checked. No tests run.")
        return 0
    # Pytest node ids are relative to the repository, even when called from elsewhere.
    previous = Path.cwd()
    try:
        os.chdir(ROOT)
        report = run(cases, len(all_cases))
    finally:
        os.chdir(previous)
    for result in report["results"]:
        print(f"{result['status']:10} {result['id']} ({result['variants']} collected)")
    print(f"Bird Benchmark · offline · {len(cases)} of {len(all_cases)} selected · {report['counts']}")
    scores = report["scorecard"]
    for name, row in scores["suites"].items():
        print(f"{name:16} {row['passed']}/{row['cases']} ({row['percent']:.2f}%) · {row['incomplete']} incomplete")
    if scores["macro_percent"] is not None:
        print(f"Offline regression · macro across suites {scores['macro_percent']:.2f}%")
    else:
        print("Partial or incomplete run. No global score.")
    if args.json:
        with args.json.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.exit(main())
