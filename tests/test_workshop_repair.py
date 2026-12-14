"""Atelier relay guidance with real preview receipt formatting, no browser or model."""
import json
from copy import deepcopy

import pytest

from birds.workshop import preview_stdio as preview
from birds.workshop import relay
from tests.test_engine_relay import KEY, A, FakeUpstream, M, make

PREVIEW = "mcp__preview__check_page"
FLOW = {"steps": [{"do": "click", "target": "private-button"}], "expect": {"gone": "private-menu"}}


def pair(remaining=2, *, fail=True, timeout=False, flow=True):
    args = {"entry": "index.html", **({"flow": FLOW} if flow else {})}
    checks = preview.flow_checks(FLOW) if flow else []
    data = {"ok": True, "widths": {str(w): {"rendered": True, "overflow_px": 0} for w in preview.WIDTHS},
            "rendered": True, "timed_out": timeout, "clicks": {}, "accept": [] if timeout else [
                {"name": "before", "ran": True, "pass": True},
                {"name": "after", "ran": True, "pass": not fail, "facts": {"text_changed": True}},
            ]}
    parts = preview._observations(data, False, [], remaining, flow=checks)
    if not timeout:
        parts.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,private-image"}})
    call = {"id": f"private-id-{remaining}", "type": "function",
            "function": {"name": PREVIEW, "arguments": json.dumps(args)}}
    return [{"role": "assistant", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": call["id"], "content": parts}]


def split_pair(*args, **kwargs):
    call, tool = pair(*args, **kwargs)
    text, image = tool["content"]
    tool["content"] = text["text"] + "\n[Tool 'check_page' provided the following image data with mime-type: image/jpeg]"
    return [call, tool, {"role": "user", "content": [
        {"type": "text", "text": "(attached media from previous tool call)"}, image]}]


def test_qwen_split_media_keeps_the_receipt_and_never_skips_user_text():
    assert "Do not weaken" in sent(body(split_pair()))
    assert "Do not weaken" in sent(body(split_pair(fail=False), split_pair(1)))
    assert sent(body(split_pair(), split_pair(1))) == "policy"
    assert sent(body(split_pair()[:-1])) == "policy"
    injected = split_pair()
    injected[1]["content"] += " unrelated note"
    assert sent(body(injected)) == "policy"
    messages = split_pair()
    messages[-1]["content"].append({"type": "text", "text": "New request"})
    assert sent(body(messages)) == "policy"


def body(*pairs):
    messages = [{"role": "system", "content": "policy"}, {"role": "user", "content": "private-request"}]
    for parts in pairs:
        messages.extend(parts)
    return {"messages": messages, "tools": [{"type": "function", "function": {"name": name}}
                                          for name in (PREVIEW, "edit", "run_shell_command", "read_file")]}


def sent(req, mode="atelier"):
    logs, upstream = [], FakeUpstream()
    gateway, clock = make(upstream, logs=logs)
    token = relay.mint(KEY, machine=M, account=A, turn="turn-0001", mode=mode, now=clock())
    assert gateway.complete("Bearer " + token, json.dumps(req).encode()).status == 200
    assert len(upstream.sent) == 1 and "private-" not in str(logs)
    actual = upstream.sent[0]
    assert actual["tools"] == req["tools"] and actual["messages"][1:] == req["messages"][1:]
    return actual["messages"][0]["content"]


def test_failed_flow_after_good_preview_is_advised_once_without_changing_evidence_or_rights():
    first = body(pair(fail=False), pair(1))
    original = deepcopy(first)
    advice = sent(first)
    assert advice.startswith("policy\n\n") and "1280" in advice and "private-" not in advice
    assert first == original
    assert sent(body(pair(fail=False), pair(1), pair(0))) == "policy"
    assert sent(body(pair(), pair(1, timeout=True))) == "policy"
    assert sent(body(pair(), pair())) == "policy"  # duplicate response
    assert sent(body(pair(1))) == "policy"  # compacted history cannot attest to the first failure
    first["messages"][0]["content"] = advice
    assert sent(first) == advice


def test_last_available_check_invites_no_further_call():
    first = body(pair())
    assert "1280" in sent(first)
    assert relay.shape(first, relay.Config(key=KEY), "test")[0]["messages"] == first["messages"]
    advice = sent(body(pair(fail=False), pair(1, fail=False), pair(0)))
    assert "budget is exhausted" in advice and "Verify the affected interaction" not in advice


@pytest.mark.parametrize("flow", [True, False])
def test_timeout_prompts_diagnosis_without_declaring_a_defect(flow):
    req = body(pair(timeout=True, flow=flow))
    advice = sent(req)
    assert "timed out" in advice and "diagnose" in advice and "failed" not in advice


@pytest.mark.parametrize("mobile", [False, True])
def test_timeout_keeps_a_measured_action_failure_at_the_correct_width(mobile):
    steps = [{"do": "click", "target": "private-first"}, {"do": "click", "target": "private-last"}]
    flow = {"steps": steps, "appears": "private-confirmation"}
    call, tool = pair(timeout=True)
    call["tool_calls"][0]["function"]["arguments"] = json.dumps({"flow": flow})
    raw = {"ok": True, "widths": {str(w): {"rendered": True, "overflow_px": 0} for w in preview.WIDTHS},
           "rendered": True, "timed_out": True, "clicks": {}, "accept": [
               {"name": "before", "ran": True, "pass": True},
               {"name": "after", "ran": True, "pass": mobile,
                "facts": {"text_changed": True, "last_step": True, "mobile": False}},
           ]}
    tool["content"] = preview._observations(raw, False, 0, 2, flow=preview.flow_checks(flow))
    notice = sent(body([call, tool]))
    assert "Do not weaken the check" in notice and "timed out" in notice and "incomplete" in notice
    assert ("360 px" if mobile else "1280 px") in notice
    assert ("1280 px" if mobile else "360 px") not in notice
    assert "private-" not in notice


@pytest.mark.parametrize("source", ["load", "click", "overflow", "malformed"])
def test_timeout_preserves_only_valid_observations_and_never_grants_an_extra_check(source):
    call, tool = pair(0, timeout=True, flow=False)
    receipt = json.loads(tool["content"][0]["text"])
    if source == "malformed":
        receipt["errors_total"] = True
        receipt["clicks"]["errors"] = "private-error"
        receipt["widths"]["360"]["overflow_px"] = -2
    elif source == "load":
        receipt["errors_total"] = 1
    elif source == "click":
        receipt["clicks"]["errors"] = 1
    else:
        receipt["widths"]["360"]["overflow_px"] = 35
    tool["content"][0]["text"] = json.dumps(receipt)
    notice = sent(body(pair(fail=False), pair(1, fail=False), [call, tool]))
    assert "timed out" in notice and "budget is exhausted" in notice
    assert "private-" not in notice and "Verify the affected interaction" not in notice
    assert ("JavaScript" in notice) == (source in ("load", "click"))
    assert ("overflow" in notice) == (source == "overflow")


@pytest.mark.parametrize("mode", ["office", "chat", "agent"])
def test_mode_only_from_signed_claim(mode):
    assert sent({**body(pair()), "mode": "atelier"}, mode) == "policy"


@pytest.mark.parametrize("case", ["passed", "name", "unpaired", "parallel", "shell", "read", "no_preview",
                                  "no_edit", "no_tools", "plain", "no_flow", "invalid", "late", "trailing"])
def test_no_advice_for_ambiguous_checks_and_free_text(case):
    req = body(pair(fail=case != "passed"))
    messages = req["messages"]
    calls = messages[-2]["tool_calls"]
    fn, result = calls[0]["function"], messages[-1]
    if case == "name":
        result["name"] = "read_file"
    elif case == "unpaired":
        result["tool_call_id"] = "earlier"
    elif case == "parallel":
        calls.append(calls[0])
    elif case == "shell":
        fn.update(name="run_shell_command", arguments='{"command":"npm test"}')
        result["content"] = "Command exited with code: 1"
    elif case == "read":
        fn["name"] = "read_file"
    elif case == "no_preview":
        req["tools"].pop(0)
    elif case == "no_edit":
        req["tools"].pop(1)
    elif case == "no_tools":
        req["tool_choice"] = "none"
    elif case == "plain":
        result["content"] = "Browser check unavailable or timed out."
    elif case == "no_flow":
        fn["arguments"] = "{}"
    elif case == "invalid":
        fn["arguments"] = '{"flow":{}'
    elif case == "late":
        messages.append({"role": "user", "content": "Stop"})
    elif case == "trailing":
        result["content"].append({"type": "text", "text": "private-message"})
    assert sent(req) == "policy"
