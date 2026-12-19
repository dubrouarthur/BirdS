"""Noninteractive adapter checks. No request leaves this process."""

import json

import pytest

from birds import standalone as runner


def _response(*calls, reason="tool_calls"):
    return {"choices": [{"message": {"tool_calls": [
        {"function": {"name": "project_write", "arguments": args}} for args in calls
    ]}, "finish_reason": reason}]}


def test_truncated_batch_cannot_run_even_its_first_command():
    text, reason, recovery = runner.decode_response(_response('{"path":"safe","content":"a"}', '{"path":"cut"', reason="length"))
    assert not text and reason == "length"
    assert recovery == {"cut_call": {"name": "project_write"}}


@pytest.mark.parametrize("broken", ["{","[]", 3, None])
def test_bad_argument_is_an_atomic_error(broken):
    text, _, recovery = runner.decode_response(_response({"path": "p", "content": "ok"}, broken))
    assert not text and recovery.get("incomplete_tool_batch")


def test_both_argument_formats():
    good = {"path": "a", "content": "42"}
    for args in (good, json.dumps(good)):
        text, _, recovery = runner.decode_response(_response(args))
        assert not recovery and "42" in text and "project_write" in text


@pytest.mark.parametrize("endpoint", ["https://model.example.org/v1", "https://router.huggingface.co.other.example/v1"])
def test_hf_key_is_bound_to_router(monkeypatch, endpoint):
    monkeypatch.delenv("BIRD_API_KEY", raising=False)
    monkeypatch.setenv("HF_TOKEN", "test-token")
    with pytest.raises(SystemExit) as exc:
        runner.main(["--container", "box", "--base-url", endpoint, "test"])
    assert exc.value.code == 2


@pytest.mark.parametrize("offset", [6000, 9380, 9384, 9385])
def test_long_output_preserves_middle_failure_and_both_ends(monkeypatch, tmp_path, offset):
    import subprocess
    import sys

    monkeypatch.chdir(tmp_path)
    command = f"""python3 -c 'print("BEGIN" + "x"*{offset - 6});print("AssertionError: middle");print("z"*30000 + "END")'"""
    payload = json.dumps(["project_run", {"command": command}])
    result = subprocess.run([sys.executable, "-IB", "-c", runner.WORKER],
                            input=payload, capture_output=True, timeout=10, text=True, check=True)
    observed = json.loads(result.stdout)["output"]
    assert observed.startswith("BEGIN") and observed.endswith("END\n")
    assert "AssertionError: middle" in observed and "bytes omitted" in observed and len(observed) <= 12000


@pytest.mark.parametrize(("model", "effort"), [
    ("Qwen/Qwen4-35B-A3B-FP8", "high"),
    ("thinkingmachines/Inkling-2-Mini", "max"),
    ("RecursiveSI/flint", "default"),
    ("zai-org/GLM-5.3-Flash", "high"),
    ("zai-org/GLM-5.3-Flash", "low"),
    ("deepseek-ai/DeepSeek-V4.1-Flash", "low"),
    ("deepseek-ai/DeepSeek-V4.1-Flash", "high"),
])
def test_board_settings_reach_the_client_without_external_calls(monkeypatch, model, effort):
    requests = []

    def rpc(self, kind, args):
        assert kind == "head"
        return {"head": "r1"}

    def send(data, timeout):
        requests.append(data)
        return {"choices": [{"message": {"content": "ready"}, "finish_reason": "stop"}]}

    monkeypatch.setattr(runner.Project, "rpc", rpc)
    out = runner.session("Reply ready.", model=model, effort=effort, prefix=["unused"],
                         transport=send, max_output_tokens=4096, context_window=32768)
    assert out["stop"] == "answer" and len(requests) == 1
    data = requests[0]
    assert data["model"] == model and data["max_tokens"] == 4096
    if effort == "default":
        assert "reasoning_effort" not in data
    else:
        assert data["reasoning_effort"] == effort
    assert {schema["function"]["name"] for schema in data["tools"]} == {
        "project_run", "project_read", "project_edit", "project_write",
    }


@pytest.mark.parametrize("limit", [131072, 393216])
def test_external_supervisor_owns_task_budget(monkeypatch, limit):
    from birds.canvas import work

    requests = []
    observed = {}
    original = work.Loop.run

    def run(self, *args, **kwargs):
        observed.update(vars(self.policy))
        return original(self, *args, **kwargs)

    def send(data, timeout):
        requests.append((data["max_tokens"], timeout))
        return {"choices": [{"message": {"content": "ready"}, "finish_reason": "stop"}]}

    monkeypatch.setattr(work.Loop, "run", run)
    monkeypatch.setattr(runner.Project, "rpc", lambda *_: {"head": "r1"})
    runner.session("Reply ready.", model="fixture", effort="high", prefix=[], transport=send,
                   max_output_tokens=limit, context_window=1048576, external_limits=True)
    assert requests == [(limit, None)]
    assert min(observed[k] for k in ("max_steps", "execs", "writes", "tool_calls", "session_s",
                                     "segment_s", "out_tokens")) > 10**9
    assert observed["no_progress"] == 4 and observed["same_error"] == 3


def test_cannot_opt_out_of_local_limits(monkeypatch):
    monkeypatch.setenv("BIRD_API_KEY", "dummy")
    with pytest.raises(SystemExit) as exc:
        runner.main(["--external-limits", "--container", "box", "hello"])
    assert exc.value.code == 2


@pytest.mark.parametrize("enabled", [False, True])
def test_proactive_prompts_are_opt_in(monkeypatch, enabled):
    from birds.canvas import work_evidence

    events = []
    monkeypatch.setattr(work_evidence, "review", lambda *_: events.append(1) or "")
    monkeypatch.setattr(runner.Project, "rpc", lambda *_: {"head": "r1"})
    options = {"review_checkpoints": True} if enabled else {}
    runner.session("Reply ready.", model="fixture", effort="default", prefix=["unused"],
                   transport=lambda *_: {"choices": [{"message": {"content": "ready"}, "finish_reason": "stop"}]},
                   **options)
    assert bool(events) == enabled


def test_provider_text_blocks_preserve_order_without_reasoning():
    blocks = [
        {"type": "reasoning", "text": "hidden"},
        {"type": "text", "text": "Vérifié "},
        {"type": "output_text", "text": "à "},
        "Paris.",
    ]
    for content in [blocks, "Vérifié à Paris."]:
        data = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        assert runner.decode_response(data) == ("Vérifié à Paris.", "stop", {})


@pytest.mark.parametrize("choices", [None, [], {}, "text", [None], [{}], [{"message": "string"}],
                                     [{"message": {"role": "user", "content": "not a response"}}]])
def test_invalid_envelope_is_not_a_generation(choices):
    with pytest.raises(ValueError):
        runner.decode_response({"choices": choices})


@pytest.mark.parametrize("content", [None, "", "  ", [], [{"type": "thinking", "text": "hidden"}]])
def test_empty_generation_requests_bounded_recovery(content):
    result = runner.decode_response({"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})
    assert result == ("", "think_budget", {})


@pytest.mark.parametrize("bad", [
    '{"path":"a","path":"b","content":"x"}',
    '{"path":"a","\\u0070ath":"b","content":"x"}',
    '{"path":"a","content":Infinity}', '{"path":"a","content":-Infinity}',
    '{"path":"a","content":NaN}', '{"path":"a","content":1e999}',
    '{"path":"a","content":false}', '{"path":"a"}', '{"path":"a","content":"x"} extra',
    {"path": "a", "content": float("nan")}, {"path": "a", "content": "\ud800"},
])
def test_bad_argument_never_keeps_the_first_write(bad):
    data = _response({"path": "one", "content": "ok"}, bad)
    assert runner.decode_response(data) == ("", "tool_calls", {"incomplete_tool_batch": True})


def test_nested_edit_keys_must_be_unique():
    data = _response({"path": "a", "content": "x"}, '{"path":"a","edits":[{"old":"x","old":"y","new":"z"}]}')
    data["choices"][0]["message"]["tool_calls"][1]["function"]["name"] = "project_edit"
    assert runner.decode_response(data) == ("", "tool_calls", {"incomplete_tool_batch": True})


@pytest.mark.parametrize("change", [
    {"type": "unknown"}, {"index": 0}, {"index": True}, {"id": "call_1"}, {"id": []},
    {"function": None}, {"function": {"name": "unknown", "arguments": {}}},
    {"function": {"name": "project_read", "arguments": {}}},
])
def test_invalid_call_identity_invalidates_whole_batch(change):
    data = _response({"path": "a", "content": "x"}, {"path": "b", "content": "y"})
    calls = data["choices"][0]["message"]["tool_calls"]
    calls[0].update(id="call_1", index=0)
    calls[1].update(change)
    assert runner.decode_response(data) == ("", "tool_calls", {"incomplete_tool_batch": True})


@pytest.mark.parametrize("content", [
    {"not": "text"}, [{"type": "text", "text": False}],
    [{"type": "tool_use", "text": "ambiguous"}],
    "<tool_call><function=project_run></function></tool_call>",
])
def test_native_tool_with_invalid_or_ambiguous_prose_cannot_execute(content):
    data = _response({"path": "a", "content": "x"})
    data["choices"][0]["message"]["content"] = content
    assert runner.decode_response(data) == ("", "tool_calls", {"incomplete_tool_batch": True})


def test_native_batch_larger_than_loop_limit_cannot_be_silently_sliced():
    from birds.harness.config import Config

    data = _response(*[{"path": str(i), "content": "x"} for i in range(Config.max_calls_per_step + 1)])
    assert runner.decode_response(data) == ("", "tool_calls", {"incomplete_tool_batch": True})


@pytest.mark.parametrize("content", ['{"nested":true}\n', "42", "false", "null", "<tool_call>é</tool_call>"])
def test_native_strings_survive_round_trip_through_loop_parser(content):
    from birds.parse import parse_step

    args = {"path": "a.json", "content": content}
    data = _response(json.dumps(args), {"path": "ok", "content": "next"})
    data["choices"][0]["message"]["content"] = [{"type": "text", "text": "Saving."}]
    text, reason, recovery = runner.decode_response(data)
    parsed, broken = parse_step(text)
    assert not broken and not recovery and reason == "tool_calls"
    assert parsed["content"] == "Saving."
    assert parsed["tool_calls"] == [{"name": "project_write", "arguments": args},
                                    {"name": "project_write", "arguments": {"path": "ok", "content": "next"}}]


@pytest.mark.parametrize("reason", ["tool_calls", "max_tokens", "length", "max_output_tokens"])
def test_cut_native_tail_returns_length_even_when_provider_does_not(reason):
    data = _response({"path": "a", "content": "ok"}, '{"path":"b","content":"cut', reason=reason)
    assert runner.decode_response(data) == ("", "length", {"cut_call": {"name": "project_write"}})


@pytest.mark.parametrize("tail", ['{"path":"b","content":"cut', '{"path":"a","path":"b","content":"!"}'])
def test_loop_recovers_without_running_any_call_in_a_broken_batch(monkeypatch, tail):
    actions = []
    requests = []

    def rpc(self, kind, args):
        actions.append(kind)
        return {"head": "r1", "output": "", "exit": 0, "timed_out": False}

    def send(payload, timeout):
        requests.append(payload)
        if len(requests) == 1:
            response = _response({"command": "echo do-not-run"}, tail)
            response["choices"][0]["message"]["tool_calls"][0]["function"]["name"] = "project_run"
            return response
        return {"choices": [{"message": {"content": "Recovered."}, "finish_reason": "stop"}]}

    monkeypatch.setattr(runner.Project, "rpc", rpc)
    out = runner.session("Check this project.", model="fixture", effort="default", prefix=["unused"], transport=send)
    assert actions == ["head"] and out["calls"] == 0
    assert len(requests) == 2 and out["answer"] == "Recovered."


def test_http_context_refusal_recovers_without_replaying_edit(monkeypatch):
    import httpx

    seen, changes = [], []

    def rpc(self, kind, args):
        if kind == "project_write":
            changes.append(args["path"])
        return {"head": "before" if not changes else "after", "output": "written"}

    def serve(req):
        body = json.loads(req.content)
        seen.append(body)
        if len(seen) == 1:
            return httpx.Response(200, json=_response({"path": "result.py", "content": "x=1"}))
        if len(seen) == 2:
            message = "Model maximum context length is 8192 tokens. You sent 4000 input tokens. PRIVATE"
            return httpx.Response(400, json={"error": {"code": "context_length_exceeded", "message": message}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "Done"}, "finish_reason": "stop"}]})

    monkeypatch.setattr(runner.Project, "rpc", rpc)
    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        def send(body, timeout):
            return runner._post_completion(client, "https://meter.invalid/v1/chat/completions", body, timeout)
        result = runner.session("Create result.py", model="fixture", effort="high", prefix=["dummy"],
                                transport=send, context_window=32768, max_output_tokens=16384)
    assert changes == ["result.py"]
    assert seen[2]["max_tokens"] < seen[1]["max_tokens"] and seen[2]["max_tokens"] <= 8192
    assert "PRIVATE" not in json.dumps(seen) and "result.py" in json.dumps(seen[2])
    assert result["stop"] == "answer"


@pytest.mark.parametrize("status", [400, 401, 403, 413, 422, 429, 500, 503])
def test_unrelated_http_refusal_is_never_replayed(status):
    import httpx

    requests = []

    def refuse(req):
        requests.append(req)
        return httpx.Response(status, json={"error": {"message": "Service unavailable"}})

    with httpx.Client(transport=httpx.MockTransport(refuse)) as http, pytest.raises(httpx.HTTPStatusError):
        runner._post_completion(http, "https://meter.invalid/v1/chat/completions", {}, 5)
    assert len(requests) == 1


@pytest.mark.parametrize("payload", [
    b'{"choices":[],"choices":[{"message":{"content":"wrong"}}]}',
    b'{"choices":[{"message":{"content":"ok"},"logprobs":NaN}]}',
    b'{"choices":[{"message":{"content":"ok"},"logprobs":1e9999}]}',
    b'{"choices":[{"message":{"tool_calls":[{"function":{"name":"project_write","arguments":'
    b'{"path":"safe","path":"other","content":"bad"}}}]}}]}',
])
def test_ambiguous_wire_json_never_becomes_a_tool_call(payload):
    import httpx

    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=payload))) as http:
        reply = runner._post_completion(http, "https://meter.invalid/v1/chat/completions", {}, 5)
    assert runner.decode_response(reply) == ("", "tool_calls", {"incomplete_tool_batch": True})


def test_long_run_with_a_late_overflow_keeps_all_prior_actions(monkeypatch):
    from birds.harness.llm import EndpointError

    requests, writes = [], []

    def rpc(self, kind, args):
        if kind == "project_write":
            writes.append(args["path"])
        return {"head": str(len(writes)), "output": "saved"}

    def send(data, timeout):
        requests.append(data)
        assert len(requests) < 49
        if len(requests) == 42:
            raise EndpointError("context_too_long", "context length", 400, 65536, 18000)
        if len(writes) < 43:
            return _response({"path": f"part{len(writes)}.txt", "content": "ok"})
        return {"choices": [{"message": {"content": "Done"}, "finish_reason": "stop"}]}

    monkeypatch.setattr(runner.Project, "rpc", rpc)
    out = runner.session("Create the parts", model="fixture", effort="high", prefix=[],
                         transport=send, external_limits=True, max_output_tokens=131072,
                         context_window=1048576)
    assert out["stop"] == "answer"
    assert requests[42]["max_tokens"] <= 65536 - 18000
    assert writes == [f"part{i}.txt" for i in range(43)]


@pytest.mark.parametrize("outer", ["arguments", "parameters", "args", "input", "params", "kwargs"])
def test_unambiguous_tool_envelope_still_works(outer):
    from birds.parse import parse_step

    args = {"path": "ok.py", "content": "print('hello')"}
    for form in (args, json.dumps(args)):
        text, _, recovery = runner.decode_response(_response({outer: form}))
        assert not recovery
        parsed, _ = parse_step(text)
        assert parsed["tool_calls"] == [{"name": "project_write", "arguments": args}]
    for item in ({outer: args, "path": "other"}, {outer: '{"path":"x","path":"y","content":"z"}'}):
        assert runner.decode_response(_response(args, item))[2].get("incomplete_tool_batch")


@pytest.mark.parametrize(("model", "effort"), [
    ("Qwen/Qwen4-35B-A3B-FP8", "high"), ("thinkingmachines/Inkling-2-Mini", "max"),
    ("RecursiveSI/flint", "default"), ("zai-org/GLM-5.3-Flash", "high"),
    ("zai-org/GLM-5.3-Flash", "low"), ("deepseek-ai/DeepSeek-V4.1-Flash", "high"),
    ("deepseek-ai/DeepSeek-V4.1-Flash", "low"),
])
def test_multistep_adapter_faults_across_routes(monkeypatch, model, effort):
    import httpx

    seen, changes = [], []
    expected = {"path": "result.py", "content": 'v = {"code":42}'}

    def rpc(self, kind, args):
        if kind == "project_write":
            changes.append(args)
        return {"head": "after" if changes else "before", "output": "saved"}

    def serve(req):
        body = json.loads(req.content)
        assert body["model"] == model and body.get("reasoning_effort", "default") == effort
        seen.append(body)
        assert len(seen) < 8
        if len(seen) == 1:
            return httpx.Response(200, json=_response(expected, '{"path":"other","content":"cut'))
        if len(seen) == 2:
            return httpx.Response(200, json=_response({"arguments": expected}))
        if len(seen) == 3:
            return httpx.Response(422, json={"error": {"code": "context_length_exceeded"}})
        return httpx.Response(200, json={"choices": [{"message": {
            "content": [{"type": "text", "text": "Saved."}]}, "finish_reason": "stop"}]})

    monkeypatch.setattr(runner.Project, "rpc", rpc)
    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        def send(body, timeout):
            return runner._post_completion(client, "https://meter.invalid/v1/chat/completions", body, timeout)
        out = runner.session("Save result.py", model=model, effort=effort, prefix=[], transport=send)
    assert changes == [expected] and out["stop"] == "answer"
    assert seen[2]["max_tokens"] > seen[3]["max_tokens"] or seen[2]["messages"] != seen[3]["messages"]
