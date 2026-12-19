"""Local onboarding. Neither check needs a provider or a model credential."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import re
import subprocess
import tempfile
from pathlib import Path

from birds import terminal


def _workbook() -> bool:
    """Check that the chart requirement actually changes the verdict on disk."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference

    from birds import office_check

    path = Path("sales.xlsx")
    book = Workbook()
    sheet = book.active
    sheet.title = "Sales"
    sheet.append(["Month", "Revenue"])
    sheet.append(["April", 120])
    sheet.append(["May", 180])

    def check(code):
        book.save(path)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            result = office_check.main([str(path), "--sheet", "Sales", "--charts", "1"])
        return result == int(code != "ok") and json.loads(out.getvalue()).get("code") == code

    if not check("incomplete"):
        return False
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=3))
    sheet.add_chart(chart, "D2")
    return check("ok")


def demo(argv, plain):
    cli = terminal._Parser(prog="bird demo", description="Try a code comparison and an Office check offline.")
    args = cli.parse_args(argv)
    print(terminal._accent("Bird demo", plain or args.no_color) + "   Offline · No API key or Docker required")
    stage = "temporary workspace"
    try:
        # The real diff command operates relative to cwd. Restore it before removing the demo.
        with tempfile.TemporaryDirectory(prefix="bird-demo-") as tmp, contextlib.chdir(tmp):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                stage = "code comparison"
                folder = Path("bird-output-example")
                folder.mkdir()
                Path("sales.py").write_text("total = quantity + price\n", encoding="utf-8")
                (folder / "sales.py").write_text("total = quantity * price\n", encoding="utf-8")
                if terminal._diff([folder.name]) != 1:
                    raise ValueError
                stage = "spreadsheet check"
                if not _workbook():
                    raise ValueError
            stage = "temporary workspace cleanup"
    except (Exception, SystemExit):
        # Only the parser above may print a diagnostic. Exceptions can contain private paths.
        return terminal._failure(f"Demo stopped during {stage}. Check the installation and temporary folder access.")

    print("""
1. Review an exported change
   bird diff bird-output-example
   1 modified file · sales.py
   - total = quantity + price
   + total = quantity * price

2. Verify a saved spreadsheet
   bird check sales.xlsx --sheet Sales --charts 1
   Bird caught the missing chart. After adding a native chart, the saved workbook passed.

Demo files removed. To prepare your first model task, run bird doctor.""")
    return 0


_PROBE = b"""from pathlib import Path
import unittest

class Workspace(unittest.TestCase):
    def test_round_trip(self):
        values = Path("values.txt").read_text(encoding="ascii").split()
        self.assertEqual(values, ["12", "30"])
        result = Path("total.txt")
        result.write_text(str(sum(map(int, values))), encoding="ascii")
        self.assertEqual(result.read_bytes(), b"42")

unittest.main()
"""


def sandbox() -> tuple[str, str]:
    """Exercise the ordinary import, Python and collection paths on fixed data."""
    def entry(name, data):
        return [name, base64.b64encode(data).decode("ascii")]

    errors = (OSError, ValueError, TypeError, RecursionError, subprocess.SubprocessError)
    try:
        worker = terminal._worker()
    except errors:
        return "failed", "Could not start the test sandbox. Check Docker and the local image."

    stage = "file import"
    passed = False
    cleaned = False
    try:
        files = [entry("probe.py", _PROBE), entry("values.txt", b"12 30")]
        receipt = terminal._docker("exec", "-i", worker, "python3", "-IB", "-c", terminal._IMPORT,
                                   stdin=json.dumps(files).encode("ascii"))
        if receipt.strip() != b"2":
            raise ValueError
        stage = "Python execution"
        terminal._docker("exec", worker, "python3", "-IB", "probe.py")
        stage = "file collection"
        data = terminal._docker("exec", worker, "python3", "-IB", "-c", terminal._COLLECT)
        rows, skipped = json.loads(data)
        passed = type(skipped) is int and skipped == 0 and rows == [files[0], entry("total.txt", b"42"), files[1]]
    except errors:
        passed = False
    finally:
        try:
            terminal._docker("rm", "-f", worker)
            cleaned = True
        except errors:
            pass
    if not cleaned:
        outcome = "Test passed." if passed else f"Test failed during {stage}."
        target = f"container {worker[:12]}" if re.fullmatch(r"[a-f0-9]{64}", worker) else "containers"
        return "cleanup", f"{outcome} Cleanup not confirmed. Check Docker {target}."
    if not passed:
        return "failed", f"Sandbox test failed during {stage}. Container removed. Check Docker permissions and limits."
    return "ok", "Sandbox imported files, ran a Python test and returned the expected result. Container removed."
