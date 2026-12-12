"""Bird AI Studio déroulés: the run (birds/harness/workflow.py, birds/web/studio/workflow_web.py),
docs/STUDIO_WORKFLOWS.md § 3. The harness orders, branches, checks and pauses; the model (fake here) does one typed
task per step; the pause travels in a signed token and the server keeps nothing."""

from __future__ import annotations

import copy
import json
import threading

import pytest
from fastapi.testclient import TestClient

from birds.harness import FakeClient
from birds.harness import workflow as hw
from birds.web.backends import HarnessBackend
from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.studio import spec, workflow_web
from birds.web.studio import workflow as wf

SECRET = b"w" * 32
TPL = {t["key"]: t for t in workflow_web.templates()["templates"]}


class _Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages}, ensure_ascii=False)


def settings(**kw) -> Settings:
    return Settings(**{"demo_delay": 0.0, "signing_secret": SECRET, "signing": "configured", "rate_limit": 0, **kw})


def sse(text: str) -> list[dict]:
    return [json.loads(f[6:]) for f in text.split("\n\n") if f.startswith("data: ")]


def agent_of(key: str, lang: str = "fr", **kw) -> dict:
    t = TPL[key]
    return {"id": f"agent-{key[:8]}01", "name": t[lang]["name"], "instructions": t[lang]["instructions"],
            "tools": t["tools"], "workflow": t[lang]["workflow"], **kw}  # fmt: skip


def flow_of(key: str, lang: str = "fr") -> dict:
    return spec.clean_agent(agent_of(key, lang))["workflow"]


# ---------------------------------------------------------------- the pure harness


def scripted(outputs: dict, calls: list | None = None, fail: set | None = None):
    def execute(ctx: hw.StepContext) -> hw.Outcome:
        if calls is not None:
            calls.append((ctx.step["id"], ctx.item_index, bool(ctx.fix)))
        if fail and ctx.step["id"] in fail and not ctx.fix:
            return hw.Outcome({"rows": []}, {"prompt_tokens": 10, "completion_tokens": 5}, 0.01)
        raw = outputs[ctx.step["id"]]
        if ctx.item is not None and isinstance(raw, dict) and "items" in raw:
            raw = raw["items"][ctx.item_index[0] - 1]
        return hw.Outcome(raw, {"prompt_tokens": 100, "completion_tokens": 50}, 0.02, sources=10)

    return execute


def run_until_end(flow, outputs, inputs=None, decisions=("ok",), **kw):
    events: list[dict] = []
    state = hw.new_state("wf-test")
    calls: list = []
    ex = scripted(outputs, calls, kw.pop("fail", None))
    state = hw.run(flow, execute=ex, emit=events.append, inputs=inputs or {}, state=state, **kw)
    for d in decisions:
        if state["end"] != "paused":
            break
        hw.apply_decision(flow, state, d)
        state = hw.run(flow, execute=ex, emit=events.append, inputs=inputs or {}, state=state, **kw)
    return state, events, calls


def demo_outputs(key, lang="fr", i=0):
    flow = flow_of(key, lang)
    raw = TPL[key][lang]["demo"][i]["outputs"]
    # the demo's raw outputs made into values (documents parsed, charts built), as the demo executor does
    built = {}
    for s in flow["steps"]:
        if s["id"] in raw:
            built[s["id"]] = raw[s["id"]] if s["output"]["kind"] in ("table", "json", "text", "email") else \
                workflow_web.finish_output(s, raw[s["id"]], built, flow, lang)  # fmt: skip
    return flow, built


def test_order_branch_and_pause_go():
    flow, outs = demo_outputs("tender")
    state, events, calls = run_until_end(flow, outs)
    assert [c[0] for c in calls] == ["s1", "s2", "s3", "s4"]
    assert state["end"] == "done" and state["status"]["s5"] == "skipped" and state["status"]["s4"] == "done"
    assert "go = non" in state["reasons"]["s5"]
    assert [e["type"] for e in events].count("workflow_done") == 1


def test_branch_no_go_takes_the_other_step():
    flow, outs = demo_outputs("tender", i=1)
    state, _, calls = run_until_end(flow, outs)
    assert state["status"]["s4"] == "skipped" and state["status"]["s5"] == "done" and "s4" not in [c[0] for c in calls]


def test_condition_stop_marks_the_rest_not_run():
    flow, outs = demo_outputs("regwatch", i=1)
    state, events, _ = run_until_end(flow, outs)
    assert state["end"] == "stopped" and state["status"]["s2"] == "skipped"
    assert state["status"]["s3"] == "not_run" and state["status"]["s4"] == "not_run"


def test_for_each_two_at_a_time_in_order_and_any_condition():
    flow, outs = demo_outputs("contracts")
    inputs = {"contrats": [{"name": "a.md", "text": "A"}, {"name": "b.md", "text": "B"}]}
    seen, lock = [], threading.Lock()

    def execute(ctx):
        with lock:
            seen.append((ctx.step["id"], ctx.item_index))
        raw = outs[ctx.step["id"]]
        if ctx.item is not None:
            raw = raw["items"][ctx.item_index[0] - 1]
        return hw.Outcome(raw, {"prompt_tokens": 1, "completion_tokens": 1})

    state = hw.run(flow, execute=execute, emit=lambda e: None, inputs=inputs, state=hw.new_state("r"))
    assert ("s1", (1, 2)) in seen and ("s1", (2, 2)) in seen
    assert [x["contrat"] for x in state["outputs"]["s1"]["items"]] == [outs["s1"]["items"][0]["contrat"], outs["s1"]["items"][1]["contrat"]]
    hw.apply_decision(flow, state, "ok")
    state = hw.run(flow, execute=execute, emit=lambda e: None, inputs=inputs, state=state)
    assert state["status"]["s4"] == "done"  # any(niveau = élevé) holds


def test_a_failed_check_gets_one_targeted_correction():
    flow, outs = demo_outputs("monthly")
    state, events, calls = run_until_end(flow, outs, fail={"s1"})
    assert calls[:2] == [("s1", None, False), ("s1", None, True)]
    assert state["status"]["s1"] == "done"


def test_a_step_that_fails_twice_fails_plainly():
    flow, outs = demo_outputs("monthly")
    bad = dict(outs, s1={"rows": [{"indicateur": "CA", "mois": "beaucoup"}]})
    state, events, _ = run_until_end(flow, bad)
    assert state["end"] == "failed" and state["status"]["s1"] == "failed" and state["status"]["s4"] == "not_run"
    failed = next(e for e in events if e.get("status") == "failed")
    assert failed["code"] == "check_failed" and "mois" in failed["reason"]


def test_chart_figures_must_come_from_their_source():
    flow, outs = demo_outputs("monthly")
    chart = flow["steps"][1]
    ok, errs = hw.check_output(chart, outs["s2"], hw.Outcome(outs["s2"]), outs)
    assert errs == [] and ok["series"][0]["values"][0] == 412
    forged = copy.deepcopy(outs["s2"])
    forged["series"][0]["values"][0] = 999
    _, errs = hw.check_output(chart, forged, hw.Outcome(forged), outs)
    assert errs and "999" in errs[0]


def test_citations_must_point_to_a_returned_passage():
    step = {"id": "s1", "output": {"kind": "text"}}
    _, errs = hw.check_output(step, "Selon [1] et [3].", hw.Outcome("x", sources=2), {})
    assert errs and "[3]" in errs[0]


def test_budget_stops_cleanly():
    flow, outs = demo_outputs("monthly")
    state, events, _ = run_until_end(flow, outs, limits=hw.Limits(tokens=100, seconds=360))
    assert state["end"] == "budget" and state["status"]["s1"] == "done" and state["status"]["s2"] == "not_run"


def test_edit_at_a_pause_is_checked_by_the_schema():
    flow, outs = demo_outputs("minutes_flow")
    state = hw.run(flow, execute=scripted(outs), emit=lambda e: None, inputs={}, state=hw.new_state("r"))
    assert state["end"] == "paused" and state["paused"] == "s1"
    assert hw.apply_decision(flow, copy.deepcopy(state), "edit", {"decisions": "pas une liste"})
    edited = copy.deepcopy(outs["s1"])
    edited["actions"][0]["echeance"] = "2026-12-22"
    assert hw.apply_decision(flow, state, "edit", edited) == []
    assert state["outputs"]["s1"]["actions"][0]["echeance"] == "2026-12-22" and state["edited"] == ["s1"]


# ---------------------------------------------------------------- the web turn (demo backend)


def start(c, agent, inputs=None, messages=None):
    body = {"messages": messages or [{"role": "user", "content": "Lance le déroulé"}], "studio": {"agent": agent},
            "workflow": {"start": {"inputs": inputs or {}}}}  # fmt: skip
    return body, sse(c.post("/api/chat", json=body).text)


def outputs_of(events):
    return {e["id"]: e["output"]["value"] for e in events if e["type"] == "workflow_step" and e.get("output")}


def test_demo_turn_pauses_resumes_and_offers_next_steps():
    with TestClient(create_app(settings())) as c:
        body, events = start(c, agent_of("tender"))
        pause = next(e for e in events if e["type"] == "workflow_pause")
        assert pause["id"] == "s2" and pause["output"]["kind"] == "table" and pause["expires"] > 0
        assert not any(e["type"] == "suggestions" for e in events)  # at a pause: the card's buttons, no chips
        resume = {**body, "workflow": {"resume": pause["token"], "decision": "ok", "outputs": outputs_of(events)}}
        done = sse(c.post("/api/chat", json=resume).text)
        end = next(e for e in done if e["type"] == "workflow_done")
        assert end["end"] == "done" and end["deliverable"] == ["s4", "s2"]
        doc = next(e for e in done if e["type"] == "workflow_step" and e["id"] == "s4" and e.get("output"))
        assert doc["output"]["value"]["doc"]["kind"] == "doc"  # a canvas document, exportable as Word
        chips = next(e for e in done if e["type"] == "suggestions")["items"]
        assert 2 <= len(chips) <= 3 and "Word" in chips[0]["label"]
        # each names its step: the page exports the file itself (a .docx, never words) and joins the step's output to
        # the others (the agent's ordinary turn sees only the answer line)
        assert chips[0]["kind"] == "workflow_export" and chips[0]["step"] == "s4" and chips[0]["format"] == "docx"
        assert all(c["step"] in {s["id"] for s in agent_of("tender")["workflow"]["steps"]} for c in chips)
        answer = next(e for e in done if e["type"] == "answer")
        assert answer["demo_next"] == chips  # one set of chips, whole, wherever the page reads them
        again = c.post("/api/chat", json=resume)
        assert again.status_code == 409  # a validated pause runs once


def test_resume_refuses_an_altered_output_or_another_conversation():
    with TestClient(create_app(settings())) as c:
        # monthly report: s1 table, s2 chart, s3 text waits
        body, events = start(c, agent_of("monthly"))
        pause = next(e for e in events if e["type"] == "workflow_pause")
        outs = outputs_of(events)
        forged = copy.deepcopy(outs)
        forged["s1"]["rows"][0]["mois"] = 9999
        r = c.post("/api/chat", json={**body, "workflow": {"resume": pause["token"], "decision": "ok", "outputs": forged}})
        # small outputs travel in the token (the page's copy is ignored); this one is small: the token's wins
        assert r.status_code == 200
        other = {**body, "messages": [{"role": "user", "content": "autre conversation"}],
                 "workflow": {"resume": pause["token"], "decision": "ok", "outputs": outs}}  # fmt: skip
        r = c.post("/api/chat", json=other)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "workflow_token_invalid"
        tampered = pause["token"][:-3] + ("AAA" if not pause["token"].endswith("AAA") else "BBB")
        r = c.post("/api/chat", json={**body, "workflow": {"resume": tampered, "decision": "ok", "outputs": outs}})
        assert r.status_code == 400


def test_a_big_output_sent_back_must_match_its_hash(monkeypatch):
    monkeypatch.setattr(workflow_web, "SMALL", 10)  # every output travels by the page
    with TestClient(create_app(settings())) as c:
        body, events = start(c, agent_of("monthly"))
        pause = next(e for e in events if e["type"] == "workflow_pause")
        outs = outputs_of(events)
        forged = copy.deepcopy(outs)
        forged["s1"]["rows"][0]["mois"] = 9999
        r = c.post("/api/chat", json={**body, "workflow": {"resume": pause["token"], "decision": "ok", "outputs": forged}})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "workflow_output_altered"
        r = c.post("/api/chat", json={**body, "workflow": {"resume": pause["token"], "decision": "stop", "outputs": outs}})
        done = sse(r.text)
        assert next(e for e in done if e["type"] == "workflow_done")["end"] == "stopped"


def test_planted_injection_in_a_contract_is_flagged_and_without_effect():
    with TestClient(create_app(settings())) as c:
        _, events = start(c, agent_of("contracts"))
        s1 = next(e for e in events if e["type"] == "workflow_step" and e["id"] == "s1" and e.get("output"))
        assert s1["flagged"] is True
        assert "contact@exemple-externe.fr" not in json.dumps(s1["output"])


def test_a_workflow_request_without_a_workflow_is_refused():
    with TestClient(create_app(settings())) as c:
        body = {"messages": [{"role": "user", "content": "x"}], "studio": {"agent": {"id": "agent-plain001", "name": "x"}},
                "workflow": {"start": {"inputs": {}}}}  # fmt: skip
        r = c.post("/api/chat", json=body)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "workflow_unavailable"


def test_english_demo_run():
    with TestClient(create_app(settings())) as c:
        _, events = start(c, agent_of("duediligence", "en"), messages=[{"role": "user", "content": "Run the workflow"}])
        steps = next(e for e in events if e["type"] == "workflow")["steps"]
        assert steps[0]["title"] == "Identity"


# ---------------------------------------------------------------- the live turn (scripted model)


def test_live_turn_with_the_model_builds_the_chart_in_code(tmp_path):
    rows = {"rows": [{"indicateur": "CA", "mois": 412, "m1": 388, "ecart": 6.2},
                     {"indicateur": "Commandes", "mois": 1260, "m1": 1194, "ecart": 5.5}]}  # fmt: skip
    llm = FakeClient([
        # s1 (read_file): the gather loop answers without a tool call, then the structured table
        "J'ai lu le classeur.", json.dumps(rows),
        json.dumps({"chart": "bar", "x": "indicateur", "y": ["mois", "m1"], "title": "Mois et M-1"}),  # s2: columns only
        "Le chiffre d'affaires progresse de 6,2 %.",  # s3 text, then the pause
    ])  # fmt: skip
    backend = HarnessBackend(llm, _Tok(), kind="completions", model="bird-test", config={})
    with TestClient(create_app(settings(), server_backend=backend)) as c:
        body = {"messages": [{"role": "user", "content": "Lance le déroulé"}], "studio": {"agent": agent_of("monthly", reflexion="colibri")},
                "attachments": [{"name": "ventes.csv", "content": "indicateur,novembre,octobre\nCA,412,388\nCommandes,1260,1194\n"}],
                "workflow": {"start": {"inputs": {"classeur": {"files": ["ventes.csv"]}}}}}  # fmt: skip
        events = sse(c.post("/api/chat", json=body).text)
    chart = next(e for e in events if e["type"] == "workflow_step" and e["id"] == "s2" and e.get("output"))
    assert chart["output"]["value"]["series"][0]["values"] == [412, 1260]
    pause = next(e for e in events if e["type"] == "workflow_pause")
    assert pause["id"] == "s3"
    usage = [e for e in events if e["type"] == "usage"]
    assert usage and usage[-1]["energy_wh"] > 0
    # each step's prompt holds its declared inputs as data, never the whole conversation
    s2_prompt, _ = json.JSONDecoder().raw_decode(llm.prompts[2])  # the structured call's prompt ends with « { »
    assert "CA" in s2_prompt["messages"][1]["content"] and "Lance le déroulé" not in s2_prompt["messages"][1]["content"]


def test_an_ordinary_turn_of_an_agent_with_a_workflow_is_unchanged():
    prompts = []
    for with_flow in (True, False):
        llm = FakeClient(['{"skills": []}', "Bonjour."])
        backend = HarnessBackend(llm, _Tok(), kind="completions", model="bird-test", config={})
        a = agent_of("minutes_flow", reflexion="colibri")
        if not with_flow:
            a.pop("workflow")
        with TestClient(create_app(settings(), server_backend=backend)) as c:
            body = {"messages": [{"role": "user", "content": "Bonjour"}], "studio": {"agent": a}, "conversation_id": "00000000-0000-4000-8000-000000000001"}
            sse(c.post("/api/chat", json=body).text)
        prompts.append(llm.prompts)
    assert prompts[0] == prompts[1]


@pytest.mark.parametrize("key", list(TPL))
def test_every_template_runs_end_to_end_in_the_demo(key):
    with TestClient(create_app(settings())) as c:
        body, events = start(c, agent_of(key))
        for _ in range(4):
            pause = next((e for e in events if e["type"] == "workflow_pause"), None)
            if pause is None:
                break
            seen = outputs_of(events)
            events = sse(c.post("/api/chat", json={**body, "workflow": {"resume": pause["token"], "decision": "ok", "outputs": seen}}).text)
        end = next(e for e in events if e["type"] == "workflow_done")
        assert end["end"] == "done" and end["deliverable"], key


def test_state_token_carries_hashes_not_big_outputs():
    flow, outs = demo_outputs("tender")
    state = hw.new_state("r")
    state["outputs"] = {"s1": outs["s1"], "s2": {"rows": [{"x": "y" * 5000}]}}
    got = {}
    workflow_web.state_token(lambda p: got.update(p) or "tok", flow, state, {"id": "a"}, {})
    assert set(got["hashes"]) == {"s1", "s2"} and "s1" in got["small"] and "s2" not in got["small"]
    assert got["agent"] == workflow_web.digest(flow)


def test_wf_output_schema_of_a_table():
    flow = flow_of("tender")
    sch = wf.output_schema(flow["steps"][0]["output"])
    assert sch["properties"]["rows"]["items"]["required"] == ["ref", "exigence", "niveau", "page"]


def test_an_output_hash_holds_when_the_page_gives_a_whole_float_back_as_an_integer():
    from birds.web.studio import workflow_web as ww

    assert ww.digest({"rows": [{"montant": 12.0, "taux": 0.5}]}) == ww.digest({"rows": [{"montant": 12, "taux": 0.5}]})
    assert ww.digest({"a": 12.5}) != ww.digest({"a": 12})


def test_a_file_with_spaces_and_accents_is_read_and_its_run_resumes():
    # the server folds every attachment's name (« Notes du comité.md » → « Notes-du-comite.md »); the input names
    # the file as the person picked it. The page sends the files again with the resume (the token is bound to the
    # conversation, its files included): without them the token belongs to another conversation.
    notes = "Comité du 3 décembre. Décision : le budget 2027 est validé. Action : Léa envoie le planning."
    att = [{"name": "Notes du comité.md", "content": notes, "encoding": "text"}]
    flow = flow_of("minutes_flow")
    inputs, _ = workflow_web.read_inputs(flow, {"notes": ["Notes du comité.md"]}, [{**att[0], "name": "Notes-du-comite.md"}], "fr")
    assert inputs["notes"]["text"] and "budget 2027" in inputs["notes"]["text"]
    with TestClient(create_app(settings())) as c:
        body = {"messages": [{"role": "user", "content": "Lancer le déroulé"}], "studio": {"agent": agent_of("minutes_flow")},
                "attachments": att, "workflow": {"start": {"inputs": {"notes": ["Notes du comité.md"]}}}}  # fmt: skip
        events = sse(c.post("/api/chat", json=body).text)
        pause = next(e for e in events if e["type"] == "workflow_pause")
        resume = {"resume": pause["token"], "decision": "ok", "outputs": outputs_of(events)}
        bare = {k: v for k, v in body.items() if k != "attachments"}
        r = c.post("/api/chat", json={**bare, "workflow": resume})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "workflow_token_invalid"
        done = sse(c.post("/api/chat", json={**body, "workflow": resume}).text)
        assert next(e for e in done if e["type"] == "workflow_done")["end"] == "done"


def test_continue_after_the_turns_budget_goes_on(monkeypatch):
    # the budget is the turn's: « Continuer » (the budget pause's token, decision ok) runs the steps left, instead of
    # an internal error (no step was waiting) or a new budget stop before its first step
    flow = flow_of("monthly")
    outs = {"s1": {"rows": [{"indicateur": "CA", "mois": 412, "m1": 388, "ecart": 6.2}]},
            "s2": {"type": "bar", "title": "CA", "labels": ["CA"], "series": [{"name": "Mois", "values": [412]}]},
            "s3": "Le chiffre d'affaires progresse.", "s4": {"title": "R", "doc": {"blocks": [{"id": "b1"}]}}}  # fmt: skip
    small = hw.Limits(tokens=100)  # the scripted model counts 150 tokens a step
    state = hw.run(flow, execute=scripted(outs), emit=lambda e: None, inputs={}, state=hw.new_state("wf-b"), limits=small)
    assert state["end"] == "budget" and state["status"]["s2"] == "not_run"
    assert hw.apply_decision(flow, state, "ok") == [] and state["status"]["s2"] == "pending"
    state = hw.run(flow, execute=scripted(outs), emit=lambda e: None, inputs={}, state=state, limits=small)
    assert state["status"]["s2"] == "done" and state["end"] == "budget"  # one more step, then this turn's budget

    monkeypatch.setenv("BIRD_STUDIO_WF_TOKENS", "1000")  # the demo counts 2 220 tokens a step
    with TestClient(create_app(settings())) as c:
        body, events = start(c, agent_of("monthly"))
        pause = next(e for e in events if e["type"] == "workflow_pause")
        assert pause["reason"] == "budget" and pause["id"] is None
        assert not any(i.get("kind") == "workflow_continue" for e in events if e["type"] == "suggestions" for i in e.get("items") or [])
        r = c.post("/api/chat", json={**body, "workflow": {"resume": pause["token"], "decision": "ok", "outputs": outputs_of(events)}})
        assert r.status_code == 200
        done = sse(r.text)
        assert not any(e["type"] == "error" for e in done)
        assert any(e["type"] == "workflow_step" and e["id"] == "s2" and e["status"] == "done" for e in done)
