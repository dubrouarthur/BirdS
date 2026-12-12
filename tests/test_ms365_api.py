"""Authenticated Office pane API. No real user, model, database or VM."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from birds.web import atelier_turn, ms365_api, ms365_turn, tokens
from birds.web.accounts import Member
from birds.web.backends import DemoBackend
from birds.web.server import create_app
from tests.test_web import settings

HOST = "https://www.askbird.io"
PATH = "/api/microsoft365/agent"
LINK = "/api/microsoft365/link"
HEADERS = {"Origin": HOST, "X-Bird-Office": "1"}
CODE = "X-Bird-Office-Code"
DATA = {"host": "word", "lang": "fr", "selection": "Budget inchangé à 40 €", "instruction": "Raccourcis."}
USER = Member("12345678-2222-2222-2222-111111111111", "member@example.test")


@pytest.fixture
def office(monkeypatch):
    cfg = settings()
    app = create_app(cfg, server_backend=DemoBackend(delay=0))
    state = app.state
    state.accounts.enabled = True
    state.account_of = Mock(return_value=USER)
    state.quota_clock = Mock(return_value=1024)
    state.accounts.policy = Mock(return_value=True)
    state.accounts.charge = Mock(return_value=({}, None))
    state.accounts.adjust = Mock()
    runner = Mock(return_value="Budget de 40 €")
    ready = Mock(return_value=None)
    monkeypatch.setattr(ms365_turn, "propose", runner)
    monkeypatch.setattr(ms365_api, "_ready", ready)
    with TestClient(app, base_url=HOST, headers=HEADERS) as client:
        yield SimpleNamespace(state=state, accounts=state.accounts, send=client.post,
                              runner=runner, ready=ready, settings=cfg)
    assert state.chat_streams.held() == 0


@pytest.mark.parametrize("host", ["word", "powerpoint", "excel"])
def test_scoped_delegation_when_third_party_cookies_are_unavailable(office, host):
    r = office.send(LINK)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    code = r.json()["code"]
    assert code.startswith("bo1_") and len(code) < 512 and r.json()["expires_in"] == 900
    with pytest.raises(tokens.TokenError):
        tokens.verify(code[4:], office.settings.signing_secret, 1024)
    office.state.account_of.return_value = None
    h = {CODE: code}
    assert office.send(LINK, headers=h).status_code == 401  # no renewal by the pane
    proposal = office.send(PATH, headers=h, json={**DATA, "host": host})
    assert proposal.status_code == 200 and proposal.headers["cache-control"] == "no-store"
    assert proposal.json() == {"proposal": "Budget de 40 €", "engine": "qwen-code"}
    args = office.runner.call_args.kwargs
    assert args["host"] == host and args["owner"] == "user:" + USER.id
    assert args["selection"] == DATA["selection"] and args["instruction"] == DATA["instruction"]
    assert "code" not in args and "email" not in args
    office.accounts.charge.assert_called_once()
    office.accounts.adjust.assert_not_called()
    office.state.quota_clock.return_value += 901
    assert office.send(PATH, json=DATA, headers=h).status_code == 401
    office.runner.assert_called_once()


def test_code_tampering_conflict_and_missing_account(office):
    code = office.send(LINK).json()["code"]
    office.state.account_of.return_value = Member("22222222-2222-2222-2222-111111111111", "other@example.test")
    assert office.send(PATH, json=DATA, headers={CODE: code}).status_code == 401
    office.state.account_of.return_value = None
    for h in [{}, {CODE: code[:8]+"x"+code[10:]}, {CODE: "a"*513}]:
        assert office.send(PATH, json=DATA, headers=h).status_code == 401
    for route in [LINK, PATH]:
        assert office.send(route, headers={"Origin": "https://other.invalid"}, json=DATA).status_code == 403
        assert office.send(route, headers={"X-Bird-Office": ""}, json=DATA).status_code == 403
    office.runner.assert_not_called()
    office.accounts.charge.assert_not_called()


@pytest.mark.parametrize("extra", [
    {"owner": "other"}, {"tools": ["search"]}, {"host": "outlook"}, {"selection": "A\nB"},
    {"instruction": "a"*501}, {"selection": "🚲"*1001}, {"selection": "  "},
    {"host": "excel", "selection": "  '=SUM(A1)"}, {"host": "excel", "selection": "＝A1+1"},
])
def test_plain_selection_only(office, extra):
    r = office.send(PATH, json={**DATA, **extra})
    assert r.status_code == 422 and DATA["selection"] not in r.text
    office.runner.assert_not_called()
    office.accounts.charge.assert_not_called()


def test_paused_no_work_and_real_quota_refusal(office):
    office.ready.return_value = "paused"
    assert office.send(PATH, json=DATA).json()["detail"]["code"] == "paused"
    office.accounts.charge.assert_not_called()
    office.ready.return_value = None
    office.accounts.charge.return_value = ({}, "messages")
    assert office.send(PATH, json=DATA).status_code == 429
    office.accounts.charge.return_value = None
    assert office.send(PATH, json=DATA).status_code == 503
    office.accounts.adjust.assert_not_called()
    office.runner.assert_not_called()


@pytest.mark.parametrize(("reply", "status"), [
    ("=A1", 422), ("X\nY", 422), (ms365_turn.Unavailable("limited"), 429),
    (RuntimeError("private content"), 503),
])
def test_no_proposal_refunds_at_original_date(office, reply, status):
    if isinstance(reply, Exception):
        office.runner.side_effect = reply
    else:
        office.runner.return_value = reply
    r = office.send(PATH, json={**DATA, "host": "excel"})
    assert r.status_code == status and "private content" not in r.text
    office.accounts.adjust.assert_called_once_with(USER, -1, 0, 1024)


def test_rollout_and_disabled_model_do_not_probe(monkeypatch):
    from birds.engine import modes

    selector = SimpleNamespace(on=Mock(return_value=False), local=False, why_not=Mock())
    state = SimpleNamespace(engine_profile="bird-35b")
    monkeypatch.setattr(atelier_turn, "allowed", lambda admin: admin)
    monkeypatch.setattr(modes, "on", lambda mode, owner: mode == "work-docs" and owner)
    assert ms365_api._ready(state, selector, False) == "access"
    assert ms365_api._ready(state, selector, True) == "paused"
    selector.why_not.assert_not_called()


@pytest.mark.parametrize(("host", "actions"), [
    ("excel", [
        {"op": "add_sheet", "name": "Budget"},
        {"op": "write_table", "sheet": "Budget", "address": "A1", "rows": [["Poste", "EUR"], ["A", 12], ["B", 15]]},
        {"op": "sum", "sheet": "Budget", "address": "B4", "source": "B2:B3"},
        {"op": "format_range", "sheet": "Budget", "address": "A1:B1", "style": "header"},
    ]),
    ("word", [{"op": "append_text", "style": "heading1", "text": "Dépenses"},
              {"op": "append_table", "rows": [["Poste", "EUR"], ["A", 12]]}]),
    ("powerpoint", [{"op": "add_slide", "title": "Budget", "body": "Dépenses par poste", "style": "cover"}]),
])
def test_plan_has_no_document_or_selection_and_cannot_execute_itself(office, monkeypatch, host, actions):
    endpoint = "/api/microsoft365/plan"
    data = {"host": host, "instruction": "Prépare le budget", "lang": "fr"}
    planner = Mock(return_value=actions)
    monkeypatch.setattr(ms365_turn, "plan", planner)
    assert office.send(endpoint, json={**data, "selection": "private"}).status_code == 422
    planner.assert_not_called()
    code = office.send(LINK).json()["code"]
    office.state.account_of.return_value = None
    h = {CODE: code}
    response = office.send(endpoint, json=data, headers=h)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json() == {"actions": actions, "engine": "qwen-code"}
    assert "selection" not in planner.call_args.kwargs
    assert planner.call_args.kwargs["owner"] == "user:" + USER.id
    office.runner.assert_not_called()
    planner.return_value = [*actions, {"op": "delete_all"}]
    assert office.send(endpoint, json=data, headers=h).status_code == 422
    office.accounts.adjust.assert_called_once()
