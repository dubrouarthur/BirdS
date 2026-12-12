"""No real endpoint, socket, token or model needed for the A/B bench."""

import json
import threading
from collections import Counter
from types import SimpleNamespace

import httpx
import pytest

from scripts import bench_inference as bench

BASE = "https://private-name.endpoints.huggingface.cloud"
ARGS = ["--live", "--words", "64", "--tokens", "32"]


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setenv("BIRD_MODEL_35B_FAST_BASE_URL", BASE + "/v1")
    monkeypatch.setenv("BIRD_MODEL_35B_FAST_API_KEY", "fake-secret")
    monkeypatch.setenv("BIRD_MODEL_35B_FAST", "server-alias")
    monkeypatch.setenv("BIRD_MODEL_35B_FAST_CONTEXT", "65536")
    monkeypatch.setenv("BIRD_MODEL_35B_FAST_ROUTE", "chat")


def stream(*items):
    body = "".join(f"data: {json.dumps(item)}\n\n" for item in items)
    return httpx.Response(200, text=body + "data: [DONE]\n\n", headers={"Content-Type": "text/event-stream"})


def test_default_plan_never_contacts_an_endpoint(monkeypatch, capsys):
    monkeypatch.setattr(bench.models, "endpoint", lambda *_: pytest.fail("unnecessary credential access"))
    assert bench.main([]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["live"] is False and plan["planned_generations"] == 12 and plan["rows"] == []


@pytest.mark.parametrize(
    "flag",
    [
        ["--words", "8193"],
        ["--tokens", "513"],
        ["--words", "100", "100"],
        ["--rounds", "0"],
        ["--rounds", "3", "--words", "10", "20", "30"],
        ["--expect-context", "0"],
    ],
)
def test_load_is_bounded_before_config(monkeypatch, flag):
    monkeypatch.setattr(bench.models, "endpoint", lambda *_: pytest.fail("invalid load"))
    with pytest.raises(SystemExit) as exc:
        bench.main(["--live", *flag])
    assert exc.value.code == 2


def test_stream_clocks_on_first_real_delta_not_role_or_usage(monkeypatch):
    clock = SimpleNamespace(now=0)
    monkeypatch.setattr(bench, "time", SimpleNamespace(monotonic=lambda: clock.now))
    response = stream(
        {"choices": [{"delta": {"role": "assistant"}}]},
        {"choices": [{"delta": {"reasoning_content": "word"}}]},
        {"choices": [{"delta": {"content": "answer"}}], "timings": {"prompt_ms": 32, "predicted_ms": 112}},
        {"choices": [], "usage": {"completion_tokens": 23, "prompt_tokens": 100}},
    )

    class Events(httpx.SyncByteStream):
        def __iter__(self):
            events = response.content.split(b"\n\n")[:-1]
            for clock.now, event in zip((0.01, 0.10, 0.20, 0.21, 0.25), events, strict=True):
                yield event + b"\n\n"

    def serve(_):
        clock.now = 0.005
        return httpx.Response(200, stream=Events(), headers={"Content-Type": "text/event-stream"})

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        start, first, end, stats = bench._stream(client, BASE, threading.Barrier(1), {"messages": []})
    assert (start, first, end) == (0, 0.10, 0.25)
    assert stats["headers_ms"] == 5 and stats["event_ms"] == 10
    assert stats["outside_compute_ms"] == 106 and "queue_ms" not in stats
    assert stats["output_tokens"] == 23 and stats["prompt_tokens"] == 100


def test_aggregate_uses_actual_tokens_over_overlapping_wall_time():
    a = (0, 0.25, 1, {"output_tokens": 14, "queue_ms": 2})
    b = (0.25, 1.25, 2, {"output_tokens": 18, "queue_ms": 680})
    c = (3, 3.25, 4, {"output_tokens": 16})
    d = (3, 3.5, 5, {"output_tokens": 32})
    result = bench._aggregate([[a, b], [c, d]])
    assert result["batch_ms"] == 2000 and result["aggregate_tokens_s"] == 20
    assert result["ttft_ms"] == 500 and result["max_ttft_ms"] == 1000
    assert result["queue_ms"] is None
    assert bench._aggregate([[a, b]])["queue_ms"] == 341
    assert bench._aggregate([[a, (0, 1, 2, {})]])["aggregate_tokens_s"] is None


def test_hf_chat_flow_replays_pairs_and_excludes_all_content(tmp_path):
    prompts = Counter()
    lock = threading.Lock()
    pair = threading.Barrier(2)
    calls = []

    def serve(request):
        assert request.headers["authorization"] == "Bearer fake-secret"
        if request.url.path == "/props":
            return httpx.Response(
                200,
                json={"default_generation_settings": {"n_ctx": 8192}, "total_slots": 2, "model_path": "private-path"},
            )
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": []})
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert body["stream_options"] == {"include_usage": True} and body["max_tokens"] == 32
        assert body["model"] == "server-alias" and body["chat_template_kwargs"]["enable_thinking"] is False
        msg = body["messages"][0]["content"]
        with lock:
            cached = prompts[msg] == 1
            prompts[msg] += 1
            calls.append(msg)
            simultaneous = len(calls) > 2
        if simultaneous:
            pair.wait(timeout=3)  # proves that two real requests overlap
        return stream(
            {"choices": [{"delta": {"content": "private-content"}}]},
            {
                "timings": {
                    "prompt_ms": 2.5,
                    "predicted_ms": 4.7,
                    "queue_ms": 1.2,
                    "predicted_n": 17,
                    "prompt_n": 1 if cached else 89,
                    "cache_n": 88 if cached else 0,
                    "private-field": 404,
                }
            },
        )

    out = tmp_path / "bench.json"
    assert bench.main(ARGS + ["--out", str(out), "--expect-context", "8192"], transport=httpx.MockTransport(serve)) == 0
    raw = out.read_text()
    assert len(prompts) == 3 and set(prompts.values()) == {2}
    assert not any(word in raw for word in ["private", "fake-secret", "server-alias", "Recopie", *prompts])
    report = json.loads(raw)
    assert report["served_context"] == 8192 and report["configured_context"] == 65536 and report["slots"] == 2
    assert [(r["concurrent"], r["phase"], r["cached_tokens"]) for r in report["rows"]] == [
        (1, "cold", 0),
        (1, "warm", 88),
        (2, "cold", 0),
        (2, "warm", 88),
    ]
    for row in report["rows"]:
        assert row["output_tokens"] == 17 and row["prompt_tokens"] == 89
        assert row["prompt_ms"] == 2.5 and row["predicted_ms"] == 4.7 and row["queue_ms"] == 1.2


def test_raw_route_reads_model_context_no_fabricated_timing(monkeypatch, capsys):
    monkeypatch.setenv("BIRD_MODEL_35B_FAST_ROUTE", "raw")

    def serve(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "server-alias", "max_model_len": 4096}]})
        if request.method == "GET":
            return httpx.Response(404)
        assert request.url.path == "/v1/completions" and "Recopie" in json.loads(request.content)["prompt"]
        return stream({"choices": [{"text": "test"}]}, {"usage": {"completion_tokens": 4}})

    assert bench.main(ARGS, transport=httpx.MockTransport(serve)) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["served_context"] == 4096 and report["context_source"] == "vllm"
    assert all(r["outside_compute_ms"] is None and r["output_tokens"] == 4 for r in report["rows"])


@pytest.mark.parametrize(
    "base", ["https://example.com", "http://private-name.endpoints.huggingface.cloud", BASE + "/?secret=hidden", ""]
)
def test_failed_config_keeps_key_local(monkeypatch, capsys, base):
    monkeypatch.setenv("BIRD_MODEL_35B_FAST_BASE_URL", base)
    assert bench.main(ARGS, transport=httpx.MockTransport(lambda _: pytest.fail("sent key"))) == 1
    assert "secret" not in capsys.readouterr().out


@pytest.mark.parametrize("served_context", [None, 4096])
def test_context_mismatch_or_missing_aborts_before_any_generation(capsys, served_context):
    def metadata_only(request):
        assert request.method == "GET"
        return httpx.Response(200, json={"n_ctx": served_context})

    assert bench.main(ARGS + ["--expect-context", "8192"], transport=httpx.MockTransport(metadata_only)) == 1
    assert "context" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, text="private"),
        httpx.Response(302, headers={"location": "https://private.test"}),
        httpx.Response(200, text='data: {"choices":[{"delta":{"content":"private"}}]}\n\n'),
        stream({"error": {"message": "private"}}),
        stream({"usage": {"completion_tokens": 123}}),
    ],
)
def test_failure_never_retries_or_leaks_details(capsys, response):
    calls = []

    def serve(request):
        if request.method == "GET":
            return httpx.Response(404)
        calls.append(request)
        return response

    assert bench.main(ARGS, transport=httpx.MockTransport(serve)) == 1
    result = capsys.readouterr().out
    assert len(calls) == 1 and "error" in json.loads(result) and "private" not in result


def test_pinned_fast_requires_its_own_secret_and_never_uses_an_alternate(monkeypatch, capsys):
    monkeypatch.delenv("BIRD_MODEL_35B_FAST_API_KEY")
    monkeypatch.setenv("BIRD_API_KEY", "different-service-secret")
    monkeypatch.setattr(bench.httpx, "Client", lambda *a, **k: pytest.fail("request without bound secret"))
    assert bench.main([*ARGS, "--bird-fast"]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "missing_bird_fast_secret"


def test_pinned_fast_checks_only_the_fixed_origin_without_exposing_credentials(monkeypatch, capsys):
    from scripts.code_arms_eval import ENDPOINT

    monkeypatch.setenv("BIRD_MODEL_35B_FAST_BASE_URL", "https://other.invalid")
    calls = []

    def serve(req):
        assert str(req.url).startswith(ENDPOINT + "/")
        assert req.headers["authorization"] == "Bearer fake-secret"
        calls.append(req.url.path)
        if req.method == "GET":
            return httpx.Response(200, json={"total_slots": 2})
        assert req.url.path == "/v1/chat/completions"
        assert json.loads(req.content)["model"] == "bird-35b-fast"
        return stream({"choices": [{"delta": {"content": "response-marker"}}]})

    assert bench.main([*ARGS, "--bird-fast"], transport=httpx.MockTransport(serve)) == 0
    report = capsys.readouterr().out
    assert all(value not in report for value in (ENDPOINT, "response-marker", "fake-secret"))
    assert calls.count("/v1/chat/completions") == 6 and len(calls) == 8
