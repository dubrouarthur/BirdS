"""The turn's reasoning gives way first near the model's window (docs/measures/
thinking-kimi-reasoning-trim-2026-12-10.md): the older tool steps' ``reasoning_content`` is cut to its end, then
dropped, before any tool result or anything the person wrote; checked before each generation, not only after a
refusal. Bird S 4B as served: its vendored template and 8 192 tokens. Also: a dropped connection asked again twice
with jitter, never a 429; ``preserve_thinking`` changes nothing across chat turns."""

from __future__ import annotations

import json
import math

import httpx
import pytest

from birds.harness import Config, guard, history, models
from birds.harness import agent as A
from birds.harness.extras import ExtraTool
from birds.harness.llm import CompletionsClient, EndpointError
from birds.harness.template import TemplateTokenizer
from birds.render import prompt as render_prompt


def _turn(n_steps: int, reason: int = 3000, result: int = 400) -> list[dict]:
    msgs = [{"role": "system", "content": "Tu es Bird."}, {"role": "user", "content": "Vérifie six références."}]
    for i in range(n_steps):
        msgs.append({"role": "assistant", "content": "", "reasoning_content": f"début {i} " + "r" * reason + f" fin {i}",
                     "tool_calls": [{"type": "function", "function": {"name": "stock_lookup",
                                                                      "arguments": {"sku": f"A-{i}"}}}]})  # fmt: skip
        msgs.append({"role": "tool", "content": f"résultat {i} " + "x" * result})
    return msgs


def test_older_reasoning_is_cut_to_its_end_then_dropped_the_last_two_steps_never():
    msgs = _turn(4)
    tools_before = [m["content"] for m in msgs if m["role"] == "tool"]
    steps = [m for m in msgs if m["role"] == "assistant"]
    assert A.trim_reasoning(msgs, 1)  # one message per call, oldest first
    assert steps[0]["reasoning_content"].startswith(A._THINK_MARK) and steps[0]["reasoning_content"].endswith("fin 0")
    assert len(steps[0]["reasoning_content"]) <= A.THINK_TAIL + len(A._THINK_MARK)
    assert steps[1]["reasoning_content"].startswith("début 1")
    assert A.trim_reasoning(msgs, 1) and steps[1]["reasoning_content"].startswith(A._THINK_MARK)
    assert A.trim_reasoning(msgs, 1) and steps[0]["reasoning_content"] == ""  # every older one cut: then dropped
    assert A.trim_reasoning(msgs, 1) and steps[1]["reasoning_content"] == ""
    assert not A.trim_reasoning(msgs, 1)  # nothing left to give up
    assert all(m["reasoning_content"].startswith("début") for m in steps[2:])  # the last two steps: whole
    assert [m["content"] for m in msgs if m["role"] == "tool"] == tools_before  # tool results untouched
    assert msgs[1]["content"] == "Vérifie six références."


def test_earlier_turns_are_never_the_current_turns_steps():
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "avant"},
            {"role": "assistant", "content": "réponse", "reasoning_content": "r" * 2000}] + _turn(3)[1:]  # fmt: skip
    turn_at = 3
    while A.trim_reasoning(msgs, turn_at):
        pass
    assert msgs[2]["reasoning_content"] == "r" * 2000  # not this turn's (the template does not replay it anyway)


def test_shrink_gives_up_reasoning_before_tool_results_and_the_persons_words():
    msgs = _turn(4, result=6000)
    assert A.shrink_messages(msgs, 1)  # the whole tier at once after a refusal
    older = [m for m in msgs if m["role"] == "assistant"][:2]
    assert all(m["reasoning_content"].startswith(A._THINK_MARK) for m in older)
    assert all(len(m["content"]) > 6000 for m in msgs if m["role"] == "tool")
    assert A.shrink_messages(msgs, 1) and all(m["reasoning_content"] == "" for m in older)
    assert all(len(m["content"]) > 6000 for m in msgs if m["role"] == "tool")
    assert A.shrink_messages(msgs, 1)  # then the tool results, as before
    results = [m["content"] for m in msgs if m["role"] == "tool"]
    assert all("characters cut" in r and r.endswith("x") and len(r) <= A.SHRUNK_RESULT for r in results[:-1])
    assert len(results[-1]) > 6000


def test_the_4b_template_replays_a_trimmed_reasoning_as_written():
    """chat_template.jinja replays every step's reasoning after the question: a cut one keeps its end, a dropped one
    renders an empty think block (« reasoned », not « no reasoning »), and the prompt is shorter."""
    tok = TemplateTokenizer()
    msgs = _turn(4)
    full = render_prompt(tok, msgs, None, True)
    assert full.count("début 0") == 1 and full.count("<think>") >= 4
    A.trim_reasoning(msgs, 1, whole=True)
    cut = render_prompt(tok, msgs, None, True)
    assert "début 0" not in cut and "fin 0" in cut and len(cut) < len(full) - 4000
    A.trim_reasoning(msgs, 1, whole=True)
    dropped = render_prompt(tok, msgs, None, True)
    assert "fin 0" not in dropped and "<think>\n\n</think>" in dropped and "début 3" in dropped


# ------------------------------------------------------------------ the check before generating (Bird S 4B, 8 192)

CPT = 3.4


def _call(name: str, args: dict) -> str:
    return f"<tool_call>\n<function={name}>\n" + "".join(
        f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in args.items()) + "</function>\n</tool_call>"  # fmt: skip


STOCK = {"type": "function", "function": {"name": "stock_lookup", "description": "Units on hand for one SKU.",
                                          "parameters": {"type": "object", "properties": {"sku": {"type": "string"}},
                                                         "required": ["sku"]}}}  # fmt: skip


class Vllm4B:
    """Bird S 4B behind vLLM with --max-model-len 8192: a prompt + max_tokens over the window is refused with
    vLLM's message; ~4 200 characters of reasoning (Faucon) then the next of ``n`` calls, then the answer."""

    def __init__(self, n: int, window: int = 8192):
        self.n, self.window, self.refusals, self.prompts = n, window, 0, []
        self.cut_steps = 0  # a step's generation stopped at its max_tokens (« length »)

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prompt, max_tokens = body["prompt"], int(body["max_tokens"])
        n_in = math.ceil(len(prompt) / CPT)
        if n_in + max_tokens > self.window:
            self.refusals += 1
            msg = (f"This model's maximum context length is {self.window} tokens. However, you requested "
                   f"{n_in + max_tokens} tokens ({n_in} in the messages, {max_tokens} in the completion).")
            return httpx.Response(400, json={"object": "error", "message": msg, "code": 400})
        self.prompts.append(n_in)
        k = prompt[prompt.rfind("Vérifie le stock"):].count("<tool_response>")
        tail = _call("stock_lookup", {"sku": f"A-{k}"}) if k < self.n else "Tout est vérifié : 42 unités."
        text = tail if prompt.rstrip().endswith("</think>") else \
            (f"Étape {k + 1}. " + "Je vérifie chaque chiffre avant d'aller plus loin. " * 90)[:4200] + "</think>\n\n" + tail  # fmt: skip
        n_out, finish = math.ceil(len(text) / CPT), "stop"
        if n_out > max_tokens:
            text, n_out, finish = text[: int(max_tokens * CPT)], max_tokens, "length"
            # a step asks for at least 500 tokens; the short calls around the turn (probes, routing, follow-ups) fewer
            self.cut_steps += max_tokens >= 500
        return httpx.Response(200, json={"choices": [{"text": text, "finish_reason": finish}],
                                         "usage": {"prompt_tokens": n_in, "completion_tokens": n_out}})  # fmt: skip


def _agent(tmp_path, server: Vllm4B, **cfg):
    llm = CompletionsClient("http://model.test/v1", "bird", stream=False, transport=httpx.MockTransport(server.handler),
                            sleep=lambda s: None)  # fmt: skip
    tool = ExtraTool(name="stock_lookup", schema=STOCK, read_only=True, origin="mcp:Stock",
                     run=lambda a: json.dumps({"sku": a.get("sku"), "on_hand": 42}) + " " + "journal " * 220)  # fmt: skip
    conf = {"max_tokens": 1536, "context_tokens": 8192, "audit_file": None, **cfg}
    return A.Agent(llm, TemplateTokenizer(), Config(workspace=tmp_path, **conf), extras=[tool])


@pytest.fixture(autouse=True)
def _dns(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])


@pytest.mark.parametrize("n", [3, 5, 6])
def test_a_faucon_turn_of_several_tool_steps_fits_the_4b_window(tmp_path, n):
    """Before: the reasoning of every step stayed whole, the prompt filled 8 192 tokens and the turn ended on an
    error card (« context_full ») after a few steps. Now the older steps' reasoning gives way before the request."""
    server = Vllm4B(n)
    run = _agent(tmp_path, server).run("Vérifie le stock des références une à une.", thinking=True, lang="fr",
                                       reflexion="faucon")  # fmt: skip
    assert run.stop_reason == "answer" and "42" in run.answer
    assert len(run.steps) == n
    # The tool results stay whole while the room left holds a step (3 steps). Under half the step's budget (5 and 6
    # steps: 889 tokens of room at the 6th call, for a 1 300-token step), the older results give way before the call
    # rather than the step being cut at the window's edge (before 17/12/2026: one step cut, « length », then two
    # more calls to recover)
    assert run.shrunk == 0 if n == 3 else run.shrunk >= 1
    assert server.cut_steps == 0
    assert run.think_trimmed >= (1 if n > 3 else 0)
    assert server.refusals <= 1  # the first request, before the client learnt the window (a fresh client)
    assert max(server.prompts) <= 8192


def test_nothing_is_trimmed_without_a_known_window_or_without_thinking(tmp_path):
    server = Vllm4B(3, window=10**6)
    run = _agent(tmp_path, server, context_tokens=0).run("Vérifie le stock des références une à une.", thinking=True,
                                                          lang="fr", reflexion="faucon")  # fmt: skip
    assert run.stop_reason == "answer" and run.think_trimmed == 0
    ag = _agent(tmp_path, Vllm4B(3))
    msgs = _turn(5)
    before = json.dumps(msgs)
    ag._fit_window(msgs, [STOCK], False, 1, A.Run())  # no reasoning replayed without thinking: nothing to trim
    assert json.dumps(msgs) == before


def test_the_check_trims_only_what_is_needed_and_stops_under_the_low_mark(tmp_path):
    ag = _agent(tmp_path, Vllm4B(3))
    ag._extra_tokens = 0
    msgs = _turn(6, reason=4200)
    run = A.Run()
    prompt = ag._fit_window(msgs, [STOCK], True, 1, run)
    est = len(prompt) / 3.0
    assert run.think_trimmed >= 1 and est <= A.LOW_AT * 8192 + 1
    steps = [m for m in msgs if m["role"] == "assistant"]
    assert all(m["reasoning_content"].startswith("début") for m in steps[-2:])
    small = _turn(2, reason=500)
    run = A.Run()
    assert ag._fit_window(small, [STOCK], True, 1, run) == render_prompt(ag.tok, small, [STOCK], True)
    assert run.think_trimmed == 0  # far from the window: the prompt is the same, byte for byte (prefix cache)


def test_the_engine_window_wins_over_the_profile(tmp_path):
    ag = _agent(tmp_path, Vllm4B(3), context_tokens=8192)
    assert ag._window() == 8192
    ag.llm.context_limit = 4096  # probed by Bird local or learnt from a refusal
    assert ag._window() == 4096
    assert models.BIRD_S_4B.config()["context_tokens"] == 8192
    Config(workspace=tmp_path, **models.BIRD_35B_FAST.config())  # a real Config field


# ------------------------------------------------------------------ change 7: one more retry, with jitter


def _client(handler, sleeps):
    return CompletionsClient("https://model.test/v1", "bird", "k", transport=httpx.MockTransport(handler),
                             stream=False, sleep=sleeps.append)  # fmt: skip


def test_a_dropped_connection_before_any_text_is_asked_twice_more_with_jitter():
    sleeps: list[float] = []
    n = {"calls": 0}

    def handler(r):
        n["calls"] += 1
        if n["calls"] <= 2:
            raise httpx.ConnectError("reset")
        return httpx.Response(200, json={"choices": [{"text": "ok", "finish_reason": "stop"}]})

    assert _client(handler, sleeps).generate("Bonjour", 16, [])["text"] == "ok" and n["calls"] == 3
    assert 1.0 <= sleeps[0] <= 1.5 and 2.0 <= sleeps[1] <= 3.0  # exponential, with jitter

    n["calls"], sleeps[:] = -10, []
    with pytest.raises(EndpointError) as e:
        _client(handler, sleeps).generate("Bonjour", 16, [])
    assert e.value.kind == "unreachable" and len(sleeps) == 2  # never an endless retry


def test_a_rate_limit_is_never_asked_again_at_once():
    sleeps: list[float] = []
    n = {"calls": 0}

    def handler(r):
        n["calls"] += 1
        return httpx.Response(429, json={"error": "busy"})

    with pytest.raises(EndpointError) as e:
        _client(handler, sleeps).generate("Bonjour", 16, [])
    assert e.value.status == 429 and n["calls"] == 1 and sleeps == []


# ------------------------------------------------------------------ change 6: preserve_thinking across chat turns


def test_preserve_thinking_changes_nothing_across_chat_turns():
    """``history`` keeps only what was said: no reasoning of an earlier turn reaches the next prompt, so the 35B's
    ``preserve_thinking`` (models.BIRD_35B.thinking_on) has nothing to preserve in the chat (docs/MODELS.md)."""
    past = [{"role": "user", "content": "Combien font 6 × 7 ?"},
            {"role": "assistant", "content": "42.", "reasoning_content": "SECRET-REASONING 6 fois 7"}]  # fmt: skip
    kept, _, _ = history.window(past, 6000, lang="fr")
    assert all("reasoning_content" not in m and "SECRET-REASONING" not in m["content"] for m in kept)
    tok = models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B, own=models.template_of(models.BIRD_35B))
    msgs = [{"role": "system", "content": "S"}, *kept, {"role": "user", "content": "Et 7 × 8 ?"}]
    on = render_prompt(tok.with_level("faucon"), msgs, None, True)
    assert "SECRET-REASONING" not in on and models.BIRD_35B.thinking_on["preserve_thinking"] is True
