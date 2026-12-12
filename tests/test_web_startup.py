"""The first ordinary chat request should not build the page or warm up specialized tools."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

from birds.web import assets


def test_studio_greeting_is_independent_of_spreadsheet_and_agent_imports():
    # A fresh interpreter: importing other test modules would mask any regressions.
    code = """
import sys
from fastapi.testclient import TestClient
from birds.web.server import create_app
from birds.web.settings import Settings

app = create_app(Settings(demo_delay=0, rate_limit=0, signing_secret=b'studio-demo', signing='configured'))
agent = dict(id='agent-0001', name='Aide', description='Aide', instructions='Explique.', tools=['web_search'],
             skills=[], mcp=[])
with TestClient(app) as c:
    r = c.post('/api/chat', json={'messages': [{'role': 'user', 'content': 'Bonjour'}],
                                  'studio': {'agent': agent, 'skills': [], 'servers': []}})
    assert r.is_success and '"delta"' in r.text, r.text[:200]
for name in ('birds.harness.agent', 'birds.harness.analysis.hooks', 'openpyxl'):
    assert name not in sys.modules, name
from birds.harness import Agent, Run, Step, agent
assert (Agent, Run, Step) == (agent.Agent, agent.Run, agent.Step)
"""
    subprocess.run([sys.executable, "-c", code], check=True, cwd=Path(__file__).resolve().parents[1], timeout=60)


def test_api_asset_version_preserves_digest_and_avoids_page_work(tmp_path, monkeypatch):
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "other.js").write_text("export const n = 1;")
    (tmp_path / "nested.js").write_text("export const a = 1;")
    (tmp_path / "app.js").write_text('import "./nested.js";')
    (tmp_path / "a.css").write_text("body {}")
    (tmp_path / "index.html").write_text('<head>\n<link rel="stylesheet" href="/static/a.css" />\n</head>')
    digest = hashlib.sha256()
    for path in sorted(p for p in tmp_path.rglob("*") if p.is_file()):
        digest.update(path.relative_to(tmp_path).as_posix().encode() + b"\0" + path.read_bytes())
    # No rendering or concatenation on cold API requests, even if they reach the app before the homepage.
    with monkeypatch.context() as patch:
        patch.setattr(assets, "_render", None)
        patch.setattr(assets, "_bundle", None)
        version = assets.current(tmp_path)
        assert version == digest.hexdigest()[:12] == assets.version(tmp_path)
        assert assets.served(version, tmp_path)
    assert f"/static/v/{version}/nested.js" in assets.index_html(tmp_path)
    assert "body {}" in assets.bundle_css(tmp_path)
    (tmp_path / "a.css").write_text("body { color: red }")
    changed = assets.version(tmp_path)
    assert changed != version and not assets.served(version, tmp_path)
    assert f"/static/v/{changed}/nested.js" in assets.index_html(tmp_path)
    assert "color: red" in assets.bundle_css(tmp_path)


def test_no_data_in_a_chat_skips_fec_and_workbook_planning(tmp_path, monkeypatch):
    from birds.harness.analysis import hooks
    from birds.harness.workbook import hooks as workbook

    planner = Mock(return_value=None)
    monkeypatch.setattr(workbook, "prepare", planner)
    assert hooks.prepare(tmp_path, [], "Comment écrire un poème ?") is None
    planner.assert_not_called()
    for marker in hooks.MARKERS:
        assert hooks.strip_note("Bonjour" + marker + "données") == "Bonjour"
    assert hooks.strip_note("Bonjour\n\n[Référence]") == "Bonjour\n\n[Référence]"


def test_plain_chat_never_probes_an_unused_data_planner(monkeypatch):
    from fastapi.testclient import TestClient

    from birds.web.backends import HarnessBackend
    from tests.test_web import harness_app, post_chat

    app, _ = harness_app(["Bonjour !", "Le total est de 45."])
    planner = Mock(return_value={})
    monkeypatch.setattr(HarnessBackend, "_data_planner", planner)
    with TestClient(app) as client:
        events = post_chat(client, {"messages": [{"role": "user", "content": "Bonjour !"}]})
        assert any(e["type"] == "answer" for e in events)
        planner.assert_not_called()
        text = "Client;Total\nPaul;10\nLéa;20\nAnge;15\n\nQuel est le total ?"
        post_chat(client, {"messages": [{"role": "user", "content": text}]})
        planner.assert_called_once()
