"""A hosted failure, a model starting and a personal server have distinct messages. No network."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from birds.harness import FakeClient
from birds.harness.llm import EndpointError
from birds.web import endpoint as ep
from birds.web.backends import HarnessBackend
from birds.web.server import create_app
from birds.web.settings import Settings

ROOT = Path(__file__).parent


class Tok:
    def apply_chat_template(self, messages, tools=None, **_):
        return json.dumps({"messages": messages})


class Fails(FakeClient):
    def __init__(self, kind):
        super().__init__([])
        self.kind = kind

    def generate(self, prompt, max_tokens, stop, **kw):
        raise EndpointError(self.kind, "the endpoint is in error")


def _error(kind: str, lang: str) -> dict:
    """The error event of one turn; the sentence follows the language the person writes in."""
    app = create_app(Settings(rate_limit=0), server_backend=HarnessBackend(Fails(kind), Tok()))
    with TestClient(app) as c:
        said = "Bonjour, peux-tu m'aider ?" if lang == "fr" else "Hello, can you help me with my report?"
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": said}], "lang": lang})
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    return next(e for e in events if e["type"] == "error")


@pytest.mark.parametrize(
    ("lang", "said"),
    [
        ("fr", "Les modèles de Bird sont momentanément indisponibles."),
        ("en", "Bird’s models are temporarily unavailable."),
    ],
)
def test_the_hosted_model_failure_does_not_claim_a_voluntary_pause(lang, said):
    err = _error("endpoint_down", lang)
    assert err["code"] == "endpoint_down"  # the machine code is unchanged
    assert err["message"] == said
    assert not any(w in err["message"] for w in ("Hugging Face", "console", "GPU", "minutes"))
    ep.note_model_state("ready")  # leave the shared state as found


def test_a_model_waking_up_keeps_its_own_words():
    err = _error("waking", "fr")
    assert err["code"] == "waking" and "pause" not in err["message"] and "réveille" in err["message"]
    ep.note_model_state("ready")


def test_one_s_own_server_keeps_the_administrator_sentence():
    assert "administrateur" in ep.explain("endpoint_down", "fr")
    assert "administrator" in ep.explain("endpoint_down", "en")


def test_maintenance_node_unit_tests():
    """tests/js/maintenance.test.mjs: the strings FR/EN, waking apart, « Me prévenir » first on the card."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    result = subprocess.run(
        ["node", "--test", str(ROOT / "js" / "maintenance.test.mjs")],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "CI": "1"},
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-1000:]
