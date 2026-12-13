"""Contract, safety and real offline Qwen CLI exercise for native Office action proposals."""

import json

import httpx
import pytest

from birds.web import ms365_plan as plans
from birds.web import ms365_turn as ms
from birds.web import office_turn
from tests import test_atelier_qwen_cli as cli
from tests.test_atelier_qwen_cli import local_machine  # noqa: F401
from tests.test_atelier_turn import _stream, scenario  # noqa: F401
from tests.test_ms365_api import CODE, LINK, USER, office  # noqa: F401
from tests.test_ms365_turn import _closed, selection_turn  # noqa: F401
from tests.test_office_turn_cli import _narrated

SHEET = dict(op="add_sheet", name="Budget")
TABLE = dict(op="write_table", sheet="Budget", address="A1", rows=[["Poste", "Euros"], ["Coût", 12], ["Autre", 5.5]])
SUM = dict(op="sum", sheet="Budget", address="B4", source="B2:B3")
FORMAT = dict(op="format_range", sheet="Budget", address="B2:B4", style="currency")
EXCEL = [SHEET, TABLE, SUM, FORMAT]
PARAGRAPH = dict(op="append_text", text="Bonjour", style="body")
STYLE = dict(op="format_selection", style="title")
GRID = dict(op="append_table", rows=TABLE["rows"])
WORD = [STYLE, dict(STYLE, style="bold"), PARAGRAPH, GRID]
SLIDE = dict(op="add_slide", title="Bilan", body="Un budget en hausse", style="cover")
BOX = dict(op="add_textbox", text="Budget 2026", style="caption")
ALIGN = dict(op="align_shape", position="left")
PPT = [SLIDE, BOX, ALIGN]


def _plan_args(args, host="excel"):
    return {k: v for k, v in (args | {"host": host}).items() if k != "selection"}


@pytest.mark.skipif(not cli.CLI, reason="set BIRD_TEST_QWEN_CLI to the pinned Qwen Code entry")
def test_real_cli_instructions_only(office, tmp_path, local_machine, monkeypatch):  # noqa: F811
    machine = local_machine
    cli._isolated_project(machine, monkeypatch)
    # Match the local MCP server's test key. The Office fixture stubs account lookup and readiness.
    monkeypatch.setattr(office.settings, "signing_secret", cli.SECRET)
    office.state.engine_profile = machine.gateway.cfg.profile
    office.state.engine_relay = lambda: machine.gateway
    office.state.engine = {"store": machine.db}
    code = office.send(LINK).json()["code"]
    office.state.account_of.return_value = None
    machine.home = tmp_path / "scratch"
    machine.home.mkdir()
    machine.actions = [("mcp__bird__calculate", {"question": "Combien font 12 + 5,50 ?"}), None]
    monkeypatch.setattr(cli, "stream_reply", _narrated(cli.stream_reply, json.dumps({"actions": EXCEL})))
    instruction = "Crée une feuille Budget avec les postes Coût à 12 € et Autre à 5,50 €, puis ajoute leur somme."
    original = office_turn.OfficeWorkspace
    with httpx.Client(transport=httpx.MockTransport(lambda req: cli.local_request(machine, req))) as client:

        def workspace(*a, **kw):
            ws = original(*a, **kw)
            ws._client = client
            return ws

        monkeypatch.setattr(office_turn, "OfficeWorkspace", workspace)
        result = office.send(
            "/api/microsoft365/plan",
            headers={CODE: code},
            json={"host": "excel", "instruction": instruction, "lang": "fr"},
        )
        assert result.status_code == 200 and result.json() == {"actions": EXCEL, "engine": "qwen-code"}
        office.accounts.charge.assert_called_once()
        office.accounts.adjust.assert_not_called()
    assert len(machine.requests) == 2 and not machine.actions
    assert instruction in str(machine.requests[0])
    for request in machine.requests:
        assert {t["function"]["name"] for t in request["tools"]} == {"todo_write", "mcp__bird__calculate"}
        assert USER.id not in str(request) and USER.email not in str(request) and code not in str(request)
    assert not machine.db.raw.files and not (machine.home / ".bird/engine").exists()
    (tid,) = machine.db.raw.sessions
    record, _, revoked = machine.db.load_session(tid)
    assert revoked and not record["request"] and not record["extras"] and not record["tools"]


@pytest.mark.parametrize(("host", "actions"), [("word", WORD), ("powerpoint", PPT), ("excel", EXCEL)])
def test_host_specific_input_does_not_send_selection_or_previous_messages(selection_turn, host, actions):  # noqa: F811
    args = _plan_args(selection_turn.args, host)
    _stream(selection_turn.ws, [], json.dumps({"actions": actions}, indent=2))
    assert ms.plan(**args) == actions
    spec = selection_turn.spec
    assert json.loads(spec["prompt"]) == {"host": host, "instruction": args["instruction"]}
    assert actions[0]["op"] in spec["system_prompt"]
    assert spec["settings"]["mcpServers"]["bird"]["includeTools"] == ["calculate"]
    assert not spec["skills"] and not spec["resume"]
    _closed(selection_turn)


@pytest.mark.parametrize(
    "bad",
    [
        {"instruction": " "},
        {"instruction": "📊" * 251},
        {"instruction": "hi\nthere"},
        {"instruction": "\u200bhello"},
        {"host": "outlook"},
    ],
)
def test_bad_request_does_not_start_a_vm(selection_turn, bad):  # noqa: F811
    with pytest.raises(ms.Unavailable) as exc:
        ms.plan(**(_plan_args(selection_turn.args) | bad))
    assert exc.value.code == "invalid" and not selection_turn.spec and not selection_turn.db.raw.sessions


@pytest.mark.parametrize(
    "answer",
    [
        '[{"op":"add_sheet","name":"Budget"}]',
        '{"actions":[{"op":"add_sheet","name":"Budget"}],"note":"bonjour"}',
        '{"actions":[{"op":"add_sheet","name":"Budget"}],"actions":[{"op":"add_sheet","name":"Plan"}]}',
        '{"actions":[{"op":"remove","op":"add_sheet","name":"Budget"}]}',
        '{"actions":[{"op":"add_sheet","name":"Plan","extra":0}]}',
        '{"actions":[{"op":"add_sheet","name":"Budget"}',
        '{"actions":[{"op":"add_sheet","name":"Budget"}]} à confirmer',
        '{"actions":[{"op":"add_sheet","name":"Budget"}]}{}',
        '{"actions":[{"op":"write_table","sheet":"","address":"A1","rows":[[NaN]]}]}',
        '{"actions":[{"op":"write_table","sheet":"","address":"A1","rows":[[Infinity]]}]}',
        '{"actions":[{"op":"write_table","sheet":"","address":"A1","rows":[[1e9999]]}]}',
        '~~~json\n{"actions":[{"op":"add_sheet","name":"Budget"}]}\n~~~',
        '```json\n{"actions":[{"op":"add_sheet","name":"Budget"}]}\n```',
        "Office.context.document.setSelectedDataAsync('X')",
        "[]",
        "null",
        '{"actions": []}',
        "[" * 1400 + "]" * 1400,
    ],
)
def test_reject_entire_noncanonical_response(selection_turn, answer):  # noqa: F811
    _stream(selection_turn.ws, [], answer)
    with pytest.raises(ms.Unavailable) as err:
        ms.plan(**_plan_args(selection_turn.args))
    assert err.value.code == "invalid" and answer not in str(err.value)
    _closed(selection_turn)


@pytest.mark.parametrize(
    "actions",
    [
        [SHEET, TABLE, dict(SUM, source="B2:B4")],
        [SHEET, TABLE, dict(SUM, source="A2:A3")],
        [SHEET, TABLE, dict(SUM, source="D2:D3")],
        [SHEET, TABLE, dict(SUM, address="B2")],
        [SHEET, TABLE, dict(TABLE, address="B3")],
        [SHEET, TABLE, dict(TABLE, address="AZ1")],
        [SHEET, TABLE, dict(TABLE, address="A9999")],
        [SHEET, dict(TABLE, sheet="budget")],
        [SHEET, dict(TABLE, address="A1:B2")],
        [SHEET, dict(SHEET, name="BUDGET")],
        [SHEET, dict(SHEET, name="Ｂｕｄｇｅｔ")],
        [TABLE, SHEET],
        [SUM],
        [FORMAT],
        [dict(SUM, sheet="", address="A1", source="B1"), dict(SUM, sheet="", address="B1", source="A1")],
        [dict(FORMAT, sheet="", style="delete")],
        [dict(SHEET, name="History")],
        [dict(SHEET, name="[1]")],
        [dict(SHEET, name="n" * 32)],
        [dict(SHEET, name="Titre'")],
        [dict(SHEET, name=" Titre")],
        [dict(SHEET, script="bad")],
        [dict(SHEET, name={})],
        [dict(TABLE, sheet={})],
        [dict(SHEET, op="delete_sheet")],
        [SHEET, SLIDE],
        [SHEET, None],
        [SHEET, {}],
    ],
)
def test_excel_no_overlap_no_forward_reference_or_unverified_operation(actions):
    assert not plans.validate(actions, "excel")


@pytest.mark.parametrize(
    "address",
    [
        "A0",
        "X01",
        "BA1",
        "AZ10001",
        "A1:C0",
        "A2:A1",
        "A1:M2",
        "A1:A51",
        "A1:AZ1",
        "B1:A1",
        "$A$1",
        "sheet!A1",
        "A1:",
        "a1",
        "A1\n",
        "Ａ1",
        "A1:B1:C1",
        None,
    ],
)
def test_excel_bounded_ranges(address):
    assert not plans.validate([dict(FORMAT, address=address, sheet="")], "excel")


def test_excel_bounds_and_existing_sheet():
    for style in ["bold", "header", "currency", "percent", "autofit"]:
        assert plans.validate([dict(FORMAT, sheet="", address="AO9951:AZ10000", style=style)], "excel")
    assert plans.validate([dict(SUM, sheet="", address="AZ10000", source="A1:A50")], "excel")
    assert plans.validate([dict(TABLE, sheet="", address="AO9951", rows=[[1] * 12] * 50)], "excel")
    assert plans.validate([SHEET, TABLE, SUM, dict(SUM, address="B5", source="B2:B4")], "excel")


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [[]],
        ["not rows"],
        [["X", 1], [2]],
        [[None]],
        [[True]],
        [[False]],
        [[{}]],
        [[[5]]],
        [[float("nan")]],
        [[float("inf")]],
        [[10**500]],
        [[1] * 13],
        [[1]] * 51,
        [[""]],
        [[" "]],
        [[" =SUM(A1)"]],
        [["' ＝1"]],
        [["\ufe0f+1"]],
        [["＠A"]],
        [["-1"]],
        [["\u200b1"]],
        [["📊" * 81]],
        [["a" * 161]],
        [["a\tb"]],
        [["a\u2028b"]],
        [["`x`"]],
        [["<script>run()</script>"]],
    ],
)
def test_tables_require_plain_rectangular_rows_and_finite_numbers(rows):
    assert not plans.validate([dict(GRID, rows=rows)], "word")
    assert not plans.validate([SHEET, dict(TABLE, rows=rows)], "excel")


@pytest.mark.parametrize(
    "text",
    [
        "x\ny",
        " ",
        "\u200f",
        "```",
        "javascript:alert(1)",
        "Excel.run(ctx => 1)",
        "<b>Budget</b>",
        "window.alert(1)",
        "const a = 1",
        "fetch('x')",
        "console.log(1)",
        "~~~",
        "**code**",
    ],
)
def test_no_executable_text_or_markup(text):
    assert not plans.validate([dict(PARAGRAPH, text=text)], "word")
    assert not plans.validate([dict(BOX, text=text)], "powerpoint")


def test_powerpoint_detail_is_optional_and_round_trips_without_truncating():
    body = " • ".join(["Données collectées sur six sites", "Analyse par quartier", "Décision documentée"])
    detail = dict(SLIDE, style="content", body=body.ljust(557, "x") + " 📊")
    actions = [detail, dict(SLIDE, style="content", body="Une phrase suffit ici.")]
    assert plans.parse(json.dumps({"actions": actions}), "powerpoint") == actions
    for bad in (detail["body"] + "x", "première ligne\nseconde ligne", body + " <script>"):
        assert not plans.validate([SLIDE, dict(detail, body=bad)], "powerpoint")
    for style in ("cover", "highlight"):
        assert not plans.validate([dict(detail, style=style)], "powerpoint")


def test_host_styles_and_sizes():
    assert not plans.validate([PARAGRAPH], "powerpoint")
    assert not plans.validate([SLIDE], "word")
    assert not plans.validate([ALIGN], "excel")
    assert not plans.validate([SLIDE], "other")
    assert not plans.validate([SLIDE] * 9, "powerpoint")
    assert plans.validate([SLIDE] * 8, "powerpoint")
    assert plans.validate([dict(PARAGRAPH, text="📊" * 1000)], "word")
    assert plans.validate([dict(GRID, rows=[["📊" * 80, -12.5]])], "word")
    for action in (
        dict(PARAGRAPH, text="📊" * 1001),
        dict(PARAGRAPH, style="italic"),
        dict(STYLE, style="body"),
        dict(STYLE, style="heading2"),
        dict(GRID, code="eval"),
    ):
        assert not plans.validate([STYLE, action], "word")
    for action in (
        dict(SLIDE, title="📊" * 36),
        dict(SLIDE, body="x" * 281),
        dict(BOX, text="x" * 141),
        dict(SLIDE, style="heading"),
        dict(BOX, style="cover"),
        dict(ALIGN, position="top"),
        dict(ALIGN, script="x"),
        dict(SLIDE, op=[]),
    ):
        assert not plans.validate([action], "powerpoint")
    for action in (ALIGN, BOX):
        assert not plans.validate([action, action], "powerpoint")
