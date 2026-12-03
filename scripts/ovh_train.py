"""OVHcloud train launcher: ``scripts/ovh_pipeline.py train`` with the same options (dry run, budget guard).

    .venv/bin/python scripts/ovh_train.py --help
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ovh_pipeline  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(ovh_pipeline.main(["train", *sys.argv[1:]]))
