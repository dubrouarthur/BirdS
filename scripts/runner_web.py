"""Bird's vendored three.js, copied into Bird Runner's build context (deploy/runner/web/vendor/three/).

The runner's page check (deploy/runner/check_page.cjs) runs a page of the code canvas the way the preview does: the
bundler and the preview frame come from Bird with each check (birds/web/static/canvas-code.js, canvas_web.FRAME_HTML),
but the three.js files a page imports are too large to send each time, so the image carries Bird's copies, read-only.
The runner's image is built from deploy/runner alone (Railway: root directory deploy/runner), hence this copy.
tests/test_runner_check.py fails when the two trees differ; this script makes them equal again (the Railway service
rebuilds when deploy/runner/** changes).

    .venv/bin/python scripts/runner_web.py            # copy
    .venv/bin/python scripts/runner_web.py --check    # exit 1 when the copy differs
"""

from __future__ import annotations

import filecmp
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "birds/web/static/vendor/three"
COPY = ROOT / "deploy/runner/web/vendor/three"


def differences() -> list[str]:
    """Relative paths that differ between Bird's tree and the runner's copy (missing on either side included)."""
    out: list[str] = []
    a = {p.relative_to(SOURCE).as_posix() for p in SOURCE.rglob("*") if p.is_file()}
    b = {p.relative_to(COPY).as_posix() for p in COPY.rglob("*") if p.is_file()} if COPY.is_dir() else set()
    out += sorted(a ^ b)
    out += sorted(n for n in a & b if not filecmp.cmp(SOURCE / n, COPY / n, shallow=False))
    return out


def sync() -> None:
    if COPY.exists():
        shutil.rmtree(COPY)
    shutil.copytree(SOURCE, COPY)


if __name__ == "__main__":
    if "--check" in sys.argv:
        diff = differences()
        print("in sync" if not diff else "differs: " + ", ".join(diff[:10]))
        sys.exit(1 if diff else 0)
    sync()
    print(f"copied {sum(1 for p in COPY.rglob('*') if p.is_file())} files to {COPY.relative_to(ROOT)}")
