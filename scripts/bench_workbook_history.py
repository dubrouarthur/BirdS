"""Measure CPU spent reopening an XLSX with saved edits, including validation and formula evaluation.

Run from the checkout with .venv/bin/python -I scripts/bench_workbook_history.py.
Only synthetic data and a temporary directory. No account, external server or inference calls.
"""

from __future__ import annotations

import gc
import statistics
import sys
import tempfile
import time
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness.workbook import hooks, ops  # noqa: E402
from birds.harness.workbook.model import open_book  # noqa: E402

ROWS = 50_000


def _source(path):
    book = openpyxl.Workbook(write_only=True)
    sheet = book.create_sheet("Suivi")
    sheet.append(["Site", "Visites", "Tarif"])
    for n in range(1, ROWS + 1):
        sheet.append([n, n * 11 % 197, n * 0.02])
    sheet.append(["Total", f"=SUM(B2:B{ROWS + 1})"])
    book.save(path)


def _sample(path, patches, report):
    gc.collect()
    start = time.process_time()
    if report:
        state = ops.State(open_book(path))
        for patch in patches:
            ops.apply(state, ops.validate(patch, state))
    else:
        state, error = hooks.load(path, path.name, patches)
        assert not error, error
    elapsed = time.process_time() - start
    cells = state.book.sheet("Suivi").cells
    assert len(cells) == 3 * ROWS + 5
    assert state.version == 1 + len(patches)
    assert cells[ROWS + 1, 2] == 777
    total = sum(cells[r, 2] for r in range(2, ROWS + 2))
    assert state.book.value("Suivi", ROWS + 2, 2) == total
    return elapsed, (total, state.history)


def main():
    patches = [{"ops": [{"op": "set_values", "range": f"Suivi!B{r}", "values": [[777]]}]}
               for r in (2, ROWS // 4, ROWS // 2, ROWS + 1)]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sites.xlsx"
        _source(path)
        times = {True: [], False: []}
        baseline = None
        for report in (True, False, False, True, True, False):
            elapsed, result = _sample(path, patches, report)
            if baseline is None:
                baseline = result
            assert result == baseline
            times[report].append(elapsed)
            print(f"with_diff={report}  {elapsed:.3f} CPU s", flush=True)
        reference, current = (statistics.median(times[mode]) for mode in (True, False))
        print(f"Median CPU {reference:.3f} to {current:.3f} s, {(1-current/reference):.1%} reduction")


if __name__ == "__main__":
    main()
