"""A local Bird for tests/e2e/canvas_sources.spec.js: the real chat turn and progressive pipeline (research, plan,
write, check, citations, layouts), with the fixed cases of scripts/deck_quality_bench.py (the model's outputs
scripted, the research tools and the picture search answered from evals/decks/quality_cases.json). Nothing is
fetched.
    .venv/bin/python tests/e2e/canvas_sources_server.py 9263 &"""

import os
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ["BIRD_CANVAS_PROGRESSIVE"] = "1"

import deck_quality_bench as bench  # noqa: E402

from birds.web.backends import HarnessBackend  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from tests.test_web import _Tok, settings  # noqa: E402

Scripted = bench._install({c["id"]: c for c in bench.CASES["cases"]})
backend = HarnessBackend(Scripted([]), _Tok(), kind="completions", model="bird-test")
app = create_app(settings(), server_backend=backend)
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
