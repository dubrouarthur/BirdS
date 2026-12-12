"""Bird Academy: validate the course files and write the two files the browser reads (docs/ACADEMY.md § 10).

    .venv/bin/python -I scripts/academy_build.py          # validate, then write catalog.json and prompts.json
    .venv/bin/python -I scripts/academy_build.py --check  # validate and check both files are up to date (CI, tests)

catalog.json: the plan with, for each written course, its lessons (id, title, minutes, illustration) and whether its
quiz and the final exam are open. prompts.json: the « Essayer dans Bird » prompt of every lesson, read by the chat
(/?academie=<course>.<lesson>). Neither file carries an answer: the quiz banks stay on the server (birds/web/academy_bank).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from birds.web.academy_content import ACADEMY_DIR, Content  # noqa: E402


def render(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"


def outputs(c: Content) -> dict[Path, str]:
    return {ACADEMY_DIR / "catalog.json": render(c.catalog()), ACADEMY_DIR / "prompts.json": render(c.prompts())}


def main(argv: list[str]) -> int:
    c = Content()
    problems = c.problems()
    for p in problems:
        print(f"  ✗ {p}")
    if problems:
        print(f"{len(problems)} problem(s): fix the course files before building.")
        return 1
    stale = [p for p, text in outputs(c).items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    if "--check" in argv:
        for p in stale:
            print(f"  ✗ {p.relative_to(ROOT)} is out of date: run scripts/academy_build.py")
        return 1 if stale else 0
    for p, text in outputs(c).items():
        p.write_text(text, encoding="utf-8")
    written = [cid for cid in c.plan_ids if cid in c.courses]
    print(
        f"✓ {len(written)}/{len(c.plan_ids)} courses written ({', '.join(written)}); catalog.json and prompts.json up to date."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
