"""Bird AI Studio déroulés: the data model (birds/web/studio/workflow.py, spec.py v2), docs/STUDIO_WORKFLOWS.md § 2."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.studio import spec, workflow_web
from birds.web.studio import store as store_mod
from birds.web.studio import workflow as wf

DATA = Path(__file__).parent / "data" / "studio_workflows"
CASES = json.loads((DATA / "cases.json").read_text(encoding="utf-8"))
V1 = json.loads((DATA / "agents_v1.json").read_text(encoding="utf-8"))["agents"]
SECRET = b"s" * 32


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_shared_cases(case):
    flow, notes = wf.clean_workflow(case["workflow"], tools=CASES["tools"], strict=False)
    codes = [p["code"] for p in notes["problems"]]
    assert (not codes) is case["ok"], codes
    for code in case.get("codes", []):
        assert code in codes


@pytest.mark.parametrize("agent", V1, ids=lambda a: a["id"])
def test_v1_agents_migrate_to_v2_and_nothing_else_changes(agent):
    once = spec.clean_agent(agent)
    assert once["v"] == 2 and once["workflow"] is None
    assert spec.clean_agent(once) == once  # idempotent
    for k, v in agent.items():
        assert once[k] == v  # nothing of a v1 agent changes
    assert spec.migrate_agent(spec.migrate_agent(agent)) == spec.migrate_agent(agent)


def test_every_template_is_valid_and_brings_its_output_tools():
    for t in workflow_web.templates()["templates"]:
        for lg in ("fr", "en"):
            a = spec.clean_agent({"id": "agent-tpl00001", "name": t[lg]["name"], "tools": t["tools"], "workflow": t[lg]["workflow"]})
            assert a["workflow"]["steps"], t["key"]
            for s in a["workflow"]["steps"]:
                forced = wf.FORCED_TOOL.get(s["output"]["kind"])
                if forced:
                    assert forced in s["tools"] and forced in a["tools"]
            assert 1 <= len(a["workflow"]["deliverable"]) <= 3
            # the French and English workflows have the same steps and outputs (parity)
        assert [s["output"]["kind"] for s in t["fr"]["workflow"]["steps"]] == [s["output"]["kind"] for s in t["en"]["workflow"]["steps"]]
    assert len(workflow_web.templates()["templates"]) == 7


def test_output_kind_adds_its_tool_and_mcp_step_gets_a_forced_check():
    agent = {"id": "agent-mcp00001", "name": "x", "tools": ["read_file"],
             "mcp": [{"server": "srv-aaaaaa01", "tools": ["create_note"]}],
             "workflow": {"steps": [
                 {"id": "s1", "title": "Doc", "instruction": "écris", "output": {"kind": "document"}},
                 {"id": "s2", "title": "Note", "instruction": "crée", "tools": ["mcp:srv-aaaaaa01:create_note"], "output": {"kind": "text"},
                  "check": {"kind": "none"}}]}}  # fmt: skip
    a = spec.clean_agent(agent)
    assert "make_document" in a["tools"]
    assert a["workflow"]["steps"][1]["check"] == {"kind": "human", "ask": "", "forced": True}


def test_json_schema_subset():
    ok = wf.check_schema({"type": "object", "properties": {"score": {"type": "integer"}, "go": {"type": "boolean"},
                                                            "items": {"type": "array", "items": {"type": "object", "properties": {"t": {"type": "string"}}}}}})  # fmt: skip
    assert ok["required"] == ["score", "go", "items"] and ok["additionalProperties"] is False
    probs = wf._Problems()
    deep = {"type": "object", "properties": {"a": {"type": "array", "items": {"type": "object", "properties": {"b": {"type": "array", "items": {"type": "string"}}}}}}}
    wf.check_schema(deep, probs=probs)
    assert any(p["code"] == "schema_depth" for p in probs.items)
    assert wf.check_schema({"type": "array"}) is None
    assert wf.validate({"score": "12", "go": "oui", "items": []}, ok) != []
    fixed = wf.coerce({"score": "12", "go": "oui", "items": []}, ok)
    assert fixed == {"score": 12, "go": True, "items": []} and wf.validate(fixed, ok) == []
    assert "unknown field" in " ".join(wf.validate({"score": 1, "go": True, "items": [], "x": 1}, ok))


def test_conditions_are_evaluated_in_code():
    outputs = {"s1": {"go": True, "score": 72}, "s2": {"rows": [{"niveau": "faible"}, {"niveau": "élevé"}]}, "s3": {"items": []}}
    assert wf.evaluate({"ref": "step:s1.go", "op": "eq", "value": True}, outputs)
    assert not wf.evaluate({"ref": "step:s1.score", "op": "lt", "value": 50}, outputs)
    assert wf.evaluate({"ref": "step:s2.rows", "op": "any", "value": {"field": "niveau", "op": "eq", "value": "élevé"}}, outputs)
    assert wf.evaluate({"ref": "step:s3.items", "op": "empty"}, outputs)
    assert not wf.evaluate({"ref": "step:s1.score", "op": "gt", "value": "50"}, outputs)  # never a text compared as a number
    assert wf.when_words({"ref": "step:s1.go", "op": "eq", "value": True}) == "go = oui"


def test_reordering_keeps_ids_and_flags_the_broken_reference():
    t = workflow_web.templates()["templates"][0]["fr"]["workflow"]
    moved = json.loads(json.dumps(t))
    moved["steps"][0], moved["steps"][1] = moved["steps"][1], moved["steps"][0]
    _, notes = wf.clean_workflow(moved, tools=["read_file", "search_knowledge", "make_document"], strict=False)
    assert any(p["code"] == "ref_forward" and p["path"].startswith("steps[0]") for p in notes["problems"])


def test_diff_step_by_step():
    t = workflow_web.templates()["templates"][0]["fr"]["workflow"]
    a, _ = wf.clean_workflow(t, tools=["read_file", "search_knowledge", "make_document"])
    b = json.loads(json.dumps(a))
    b["steps"][1]["check"] = {"kind": "none"}
    b["steps"].append({**b["steps"][-1], "id": "s6", "title": "Relire"})
    got = wf.diff(a, b)
    assert {"op": "added", "id": "s6", "title": "Relire"} in got
    assert any(d["op"] == "changed" and d["id"] == "s2" and d["fields"] == ["check"] for d in got)


def test_an_old_page_never_erases_a_stored_workflow():
    store = store_mod.MemoryStore()
    t = workflow_web.templates()["templates"][4]["fr"]
    v2 = spec.clean_agent({"id": "agent-keep0001", "name": "CR", "tools": t and ["read_file"], "workflow": t["workflow"]})
    store.call("agent_save", "u1", {"agent": v2})
    stored = store.call("library", "u1", {})["agents"][0]
    old_page = {k: v for k, v in v2.items() if k not in ("v", "workflow")}  # a v1 page rebuilt the agent field by field
    sent, kept = spec.keep_stored_workflow(old_page, stored)
    assert kept == ["workflow"] and spec.clean_agent(sent)["workflow"] == v2["workflow"]
    new_page = {**v2, "workflow": None}  # a v2 page removing the workflow: the person's choice stands
    sent, kept = spec.keep_stored_workflow(new_page, stored)
    assert kept == [] and spec.clean_agent(sent)["workflow"] is None


def test_api_check_templates_and_state():
    s = Settings(demo_delay=0.0, signing_secret=SECRET, signing="configured", rate_limit=0)
    with TestClient(create_app(s)) as c:
        st = c.get("/api/studio").json()
        assert st["workflows"] is True and st["workflow_limits"]["steps"] == 8
        tpl = c.get("/api/studio/templates").json()
        assert len(tpl["templates"]) == 7 and "outputs" not in json.dumps(tpl["templates"][0]["fr"]["demo"])
        bad = {"name": "x", "tools": ["read_file"], "workflow": CASES["cases"][1]["workflow"]}
        got = c.post("/api/studio/workflow/check", json={"agent": bad}).json()
        assert got["ok"] is False and got["errors"][0]["code"] == "ref_forward"


def test_flag_off(monkeypatch):
    assert workflow_web.enabled(raw="0") is False and workflow_web.enabled(raw="1") is True

    class S:
        base_url = "https://api.example.com/v1"

    assert workflow_web.enabled(S(), raw="") is False  # a hosted deployment: off until measured
    assert workflow_web.enabled(None, raw="") is True  # the demo
