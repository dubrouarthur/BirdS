"""scripts/build_tools_mix.py: the supervised set that teaches Bird its modules (router decisions, EXTRA calls)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import jsonschema
import pytest

from birds.harness import catalog, guard
from birds.harness import router as R
from birds.harness.template import TemplateTokenizer
from birds.render import expand, spans
from birds.schema import errors
from birds.tools import BIRD_TOOLS, PRODUCT_TOOL_NAMES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_tools_mix as M  # noqa: E402
import router_data as D  # noqa: E402


@pytest.fixture(scope="module")
def mix():
    return M.build(n=1500, seed=0)


def _user(rec) -> str:
    return next(m["content"] for m in reversed(rec["messages"]) if m["role"] == "user")


def test_records_are_valid_mix_records_with_one_thing_to_learn(mix):
    tok = TemplateTokenizer()
    for split in ("train", "eval", "bench_heldout"):
        assert mix[split]
        for r in mix[split][:400]:
            assert errors({k: v for k, v in r.items() if k not in ("family", "label", "template")}) == []
            assert r["source"] == "bird_tools" and r["thinking"] is False and r["lang"] in ("fr", "en")
            assert len(expand(r)) == 1  # a single assistant turn: the few-shot examples are never learnt
            full, sp = spans(tok, r)
            assert len(sp) == 1 and full[sp[0][0] : sp[0][1]].endswith("<|im_end|>")


def test_router_labels_are_schema_valid_grounded_decisions(mix):
    import file_job_data as FJ
    import look_at_site_data as LS

    def validator(*args, **kwargs):
        # jsonschema.validate checks the whole schema on each call. Check each
        # variant once, then keep validating every router decision against it.
        schema = catalog.decision_schema(*args, **kwargs)
        cls = jsonschema.validators.validator_for(schema)
        cls.check_schema(schema)
        return cls(schema)

    default, with_canvas = validator(), validator(canvas=True)
    with_jobs = validator(FJ.names())  # a turn that holds a file, with Bird's remote computer
    with_look = validator(LS.names())  # the model that codes freely: « inspire-toi de ce site »
    for r in (x for x in mix["train"] if x["task"] == "router"):
        d = json.loads(r["messages"][-1]["content"])
        opened = "Livrable ouvert" in _user(r) or "Open deliverable" in _user(r)
        jobs = str(r.get("template", "")).startswith("fj")
        look = str(r.get("template", "")).startswith("ls")
        assert jobs == ("\n- file_job(" in r["messages"][0]["content"])  # offered there and nowhere else
        assert look == ("\n- look_at_site(" in r["messages"][0]["content"])
        selected = with_jobs if jobs else with_look if look else with_canvas if opened else default
        selected.validate(d)
        words = _user(r).split("Message : ", 1)[-1].split("Message: ", 1)[-1]
        for m in d["modules"]:
            assert catalog.check_args(m["tool"], m["args"])[0] is not None
        assert r["messages"][0]["content"].startswith(catalog.text(r["lang"]))
        assert words


def test_canvas_records_teach_the_four_choices_and_never_the_bench(mix):
    import bench_canvas_followups as BC

    recs = [x for x in mix["train"] if x["task"] == "router" and ("Livrable ouvert" in _user(x)
                                                                  or "Open deliverable" in _user(x))]  # fmt: skip
    got = {json.loads(r["messages"][-1]["content"])["canvas"] for r in recs}
    # « redo » (review 04/12/2026): the deliverable is about the wrong subject, rebuilt as its next version
    assert got == {"edit", "new", "none", "redo"} and mix["stats"]["train"]["canvas"] == len(recs) > 150
    banned = {R.fold(t[0]) for t in BC.FOLLOWUPS + BC.MODEL_ONLY}
    assert not [r for r in recs if R.fold(_user(r).rsplit("Message", 1)[-1].lstrip(" :")) in banned]


def test_native_records_call_an_extra_tool_after_the_trained_block(mix):
    nat = [x for x in mix["train"] if x["task"] == "tool_call_extra"]
    assert len(nat) > 100
    names = {x["messages"][-1]["tool_calls"][0]["function"]["name"] for x in nat}
    assert {"get_weather", "find_places", "find_company", "convert_currency", "web_search"} <= names
    for x in nat:
        assert x["tools"][: len(BIRD_TOOLS)] == BIRD_TOOLS  # the trained block byte for byte, extras after
        assert [m["role"] for m in x["messages"]] == ["system", "user", "assistant"]


def test_negatives_follow_ups_and_both_languages_are_there(mix):
    st = mix["stats"]["train"]
    assert st["negatives"] / st["router"] > 0.25 and st["follow_ups"] > 50
    assert 0 < st["records"] - st["fr"] < st["records"]


def test_no_duplicate_and_no_bench_phrasing_in_train(mix):
    bench = {R.fold(it["text"]) for it in D.items() if not it["history"]}
    seen = set()
    for r in (x for x in mix["train"] if x["task"] == "router"):
        key = _user(r)
        assert key not in seen
        seen.add(key)
        if "Tour précédent" not in key:  # a follow-up is another request (« ok » after a forecast)
            assert R.fold(key.rsplit("Message : ", 1)[-1].rsplit("Message: ", 1)[-1]) not in bench


def test_held_out_templates_never_reach_train(mix):
    held = set(mix["stats"]["held_out_templates"])
    assert held and all(r["template"] not in held for r in mix["train"])
    assert all(r["template"] in held for r in mix["eval"])


def test_typos_never_touch_an_argument():
    import random

    label = {"modules": [{"tool": "get_weather", "args": {"place": "Strasbourg", "day": "demain"}}]}
    rng = random.Random(3)
    for _ in range(50):
        for v in M.variants("prévisions météo pour Strasbourg demain", "fr", label, rng):
            assert M.check(v, None, label)


def test_data_plan_records_teach_the_analysis_planner(mix):
    from birds.harness.analysis import planner as P

    rows = [r for r in mix["train"] if r["task"] == "data_plan"]
    assert len(rows) >= 100 and mix["stats"]["train"]["data_plan"] == len(rows)
    nulls = [r for r in rows if json.loads(r["messages"][-1]["content"])["analysis"] is None]
    assert 20 <= len(nulls) < len(rows) // 2  # negatives: requests that compute nothing
    for r in rows[:40]:
        assert r["messages"][0]["content"].startswith(P._HEAD[r["lang"]])  # the exact planner prompt
        obj = json.loads(r["messages"][-1]["content"])
        assert set(obj) == {"analysis", "chart"} and obj["chart"] in P.CHARTS
    assert any(r["template"] == "data_heat" for r in mix["eval"])


def test_reflexion_records_teach_the_level_decision(mix):
    from birds.harness import reflexion as RX

    rec = [x for x in mix["train"] if x["task"] == "reflexion"]
    assert len(rec) > 60 and mix["stats"]["train"]["reflexion"] == len(rec)
    assert {json.loads(x["messages"][-1]["content"])["level"] for x in rec} == set(RX.AUTO_LEVELS)
    evals = {R.fold(t) for t, _ in D.REFLEXION_LEVELS}
    for x in rec:
        assert x["messages"][0] == RX.messages("", x["lang"])[0]  # the exact static prompt of reflexion.decide
        assert R.fold(_user(x).split(":", 1)[-1]) not in evals


def test_selfcheck_records_teach_the_verdict_on_the_exact_prompt(mix):
    from birds.harness import selfcheck as SC

    rec = [x for x in mix["train"] + mix["eval"] if x["task"] == "selfcheck"]
    assert len(rec) >= 40 and mix["stats"]["train"]["selfcheck"] + mix["stats"]["eval"]["selfcheck"] == len(rec)
    verdicts = [SC.parse(x["messages"][-1]["content"]) for x in rec]
    assert all(v is not None for v in verdicts)  # every target passes the harness's own validation
    assert 0.25 < sum(v.ok for v in verdicts) / len(verdicts) < 0.6  # « ok » is taught as often as it should be said
    assert any(v.action == "search" for v in verdicts)
    assert any(len(v.missing) >= 2 and len(v.queries) >= 2 for v in verdicts)  # one search per missing year
    for x in rec:
        assert x["messages"][0] == SC.messages("", "", "", x["lang"])[0]  # the exact static guide of selfcheck.judge
        got = json.loads(x["messages"][-1]["content"])
        assert list(got) == ["points", "verdict", "issues", "action", "queries"]  # the schema's order
        # the verdict taught agrees with its own list (what the harness enforces: selfcheck.parse)
        assert got["verdict"] == "revise" or all(pt["answered"] for pt in got["points"])
        assert not got["queries"] or got["action"] == "search"
    import reasoning_data as RD

    asked = {R.fold(sc["user"]) for sc in RD.CHAT}  # the evaluation scenarios never reach train
    assert not any(R.fold(sc_user) in asked for x in rec for sc_user in [_user(x).split("<<<")[1].split(">>>")[0]])


def test_nextsteps_records_teach_the_users_voice(mix):
    from birds.harness import nextsteps as N

    rec = [x for x in mix["train"] if x["task"] == "nextsteps"]
    assert len(rec) >= 30 and mix["stats"]["train"]["nextsteps"] == len(rec)
    evals = {R.fold(c[2]) for c in D.NEXTSTEPS_CASES}
    empty = 0
    for x in rec:
        assert x["messages"][0] == N.messages("", "", x["lang"], N.capabilities(x["lang"], None, None))[0]
        obj = json.loads(x["messages"][-1]["content"])
        assert N.validate(obj, lang=x["lang"])[1] == []  # every target passes the validation of the live call
        assert all(list(it)[0] == "needs" and it["needs"] in N.all_ids() for it in obj["suggestions"])
        empty += not obj["suggestions"]
        req = _user(x).split("\n", 1)[0].split(":", 1)[-1]
        assert R.fold(req) not in evals
    assert 0 < empty < len(rec) // 2  # small talk teaches « nothing more »


def test_file_job_records_teach_the_job_and_the_content_apart(mix):
    """Every vetted job has router decisions and native calls; a task on the document's content is taught as no
    module and read_file; the bench phrases (scripts/bench_filejob.py) never reach train."""
    import bench_filejob as BF

    from birds.harness import filejobs

    recs = [x for x in mix["train"] if str(x.get("template", "")).startswith("fj")]
    assert mix["stats"]["train"]["file_job"] == len(recs) > 200
    routed = [json.loads(x["messages"][-1]["content"])["modules"] for x in recs if x["task"] == "router"]
    assert {m[0]["args"]["job"] for m in routed if m} == set(filejobs.JOBS)
    assert sum(not m for m in routed) >= 20  # the content, a how-to, the chat's own text: no job
    calls = [x["messages"][-1]["tool_calls"][0]["function"] for x in recs if x["task"] == "tool_call_extra"]
    assert {c["arguments"]["job"] for c in calls if c["name"] == "file_job"} == set(filejobs.JOBS)
    assert {c["name"] for c in calls} == {"file_job", "read_file"}
    for x in recs:
        if x["task"] == "tool_call_extra":
            assert "pieces-jointes/" in _user(x) and any(t["function"]["name"] == "file_job" for t in x["tools"])
    banned = {R.fold(q) for q, *_ in BF.FILEJOB_YES} | {R.fold(q) for q in (*BF.FILEJOB_NO, *BF.OFFERED)}
    for x in recs:
        words = _user(x).rsplit("Message : ", 1)[-1].rsplit("Message: ", 1)[-1].split("\n\n[")[0]
        assert R.fold(words) not in banned


def test_the_console_is_taught_on_turns_the_harness_offers_it(mix):
    """Each example is a first command on words that call for the console (turnchecks.console_wanted), with the
    tool in its block, a command that names the attached file only; the bench phrases never reach train."""
    import bench_console as BC

    from birds.harness import turnchecks

    recs = [x for x in mix["train"] if str(x.get("template", "")).startswith("cs_")]
    assert mix["stats"]["train"]["console"] == len(recs) >= 60
    banned = {R.fold(q) for q in (*BC.CONSOLE_YES, *BC.CONSOLE_NO)}
    for x in recs:
        call = x["messages"][-1]["tool_calls"][0]["function"]
        words = _user(x).split("\n\n[", 1)[0]
        assert call["name"] == "run_command" and call["arguments"]["command"].strip()
        assert turnchecks.console_wanted(words) and R.fold(words) not in banned
        assert [t["function"]["name"] for t in x["tools"]][-1] == "run_command"
        assert guard.validate_args("run_command", call["arguments"], PRODUCT_TOOL_NAMES)[1] is None
    assert {x["lang"] for x in recs} == {"fr", "en"}


def test_run_observe_fix_is_taught_on_real_runs(mix):
    """Task python_fix (scripts/python_fix_data.py): the first program really fails and the tool message is the
    harness's own diagnosis, the second call is the whole corrected program, the note of the harness is there
    exactly on a pasted program; whole templates are held out and nothing of the fixed sets reaches train."""
    import bench_python_verify as BV
    import python_fix_eval as PFE

    from birds.harness import turnchecks

    recs = [x for x in mix["train"] if x["task"] == "python_fix"]
    held = [x for x in mix["eval"] if x["task"] == "python_fix"]
    assert mix["stats"]["train"]["python_fix"] == len(recs) >= 30 and held
    assert not {x["template"] for x in recs} & {x["template"] for x in held}
    banned = {R.fold(q) for q in (*BV.VERIFY_YES, *BV.VERIFY_NO)} | {R.fold(c[1]) for c in PFE.CASES}
    codes = {c[2] for c in PFE.CASES}
    for x in recs:
        m = x["messages"]
        assert [r["role"] for r in m] == ["system", "user", "assistant", "tool", "assistant", "tool", "assistant"]
        first, fixed = (m[i]["tool_calls"][0]["function"]["arguments"]["code"] for i in (2, 4))
        assert first != fixed and first not in codes and fixed.strip()
        assert "Attempt 1 of 3 failed" in m[3]["content"] and "[error]" in m[3]["content"]
        assert "The corrected program ran" in m[5]["content"] and m[6]["content"].strip()
        note = turnchecks.VERIFY_NOTE[x["lang"]]
        words = m[1]["content"].replace(note, "").split("\n\n[", 1)[0]
        assert (note in m[1]["content"]) == turnchecks.verify_wanted(words) == ("```" in words)
        assert R.fold(words) not in banned
        assert guard.validate_args("run_python", {"code": fixed}, PRODUCT_TOOL_NAMES)[1] is None
    assert {x["lang"] for x in recs} == {"fr", "en"}
