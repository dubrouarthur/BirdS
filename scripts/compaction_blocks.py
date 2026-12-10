"""Lists the blocks of dropped turns of the compaction set (scripts/compaction_eval.py), with the turns' first words:
the keys a recorded facts file uses (« id@budget#first-last »)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.harness import history as H  # noqa: E402
from scripts.compaction_eval import BUDGETS, SET, messages  # noqa: E402


def main() -> None:
    for c in json.loads(SET.read_text(encoding="utf-8"))["cases"]:
        for budget in BUDGETS:
            seen: list[str] = []

            def grab(blocks, lang, _seen=seen, _id=c["id"], _b=budget):
                for b in blocks:
                    _seen.append(f"{_id}@{_b}#{b['first']}-{b['first'] + len(b['turns']) - 1}")
                return [[] for _ in blocks]

            H.window(messages(c), budget, lang=c["lang"], facts_for=grab)
            print(" ".join(seen))


if __name__ == "__main__":
    main()
