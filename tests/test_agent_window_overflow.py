"""A long run of sandbox commands must keep room for the next step's output in the hosted window.

Production, 17/12/2026: a visitor asked for a program that puts shredded strips back in order. Bird ran 26 commands in
the sandbox (Python heredocs of 1-2.5k characters, results of up to 6k), the prompt reached the 32k window, the client
lowered ``max_tokens`` to the few tokens left (llm.py) and the provider, which never refuses such a prompt, stopped
the output at its edge: three empty generations, then « La génération s'est interrompue sans réponse exploitable ».
The commands were never shortened (``_PROGRAM_FIELDS`` had no ``run_command``) and the window fitting never touched
older results. The provider here behaves like the real ones: it serves exactly the window, reasons before it calls,
and labels a call the window cut « tool_calls »."""

import copy
import json
import math

import httpx
import pytest

from birds.harness import Agent, Config, models
from birds.harness.agent import SHRUNK_TIGHT, Run, _compact_programs
from birds.harness.factory import FactoryClient
from birds.harness.template import TemplateTokenizer
from birds.harness.tools import TOOLS

SPEC = models.BIRD_35B_FACTORY
WINDOW = SPEC.context_tokens
ASK = "Voici les bandes de la recette broyée : écris un programme qui les remet dans l'ordre et reconstitue la page."
STEPS = 30
THINK = 600  # tokens the model reasons before each call


def command(k: int) -> str:
    body = "".join(f"cost[{k}][{j}] = abs(right[{k}] - left[{j}]).mean()\n" for j in range(48))
    return f"python3 << 'EOF'\n# étape {k}\nimport numpy as np\n{body}print('ordre', {k})\nEOF"


def result(k: int) -> str:
    return f"[étape {k}] " + " ".join(f"{j}->{(j * 7 + k) % 24}({j % 5}.{k % 9})" for j in range(160))


def agent_for(tmp_path, serve, monkeypatch):
    monkeypatch.setitem(TOOLS, "run_command", lambda args, ctx: result(int(args["command"].split("# étape ")[1]
                                                                               .split("\n")[0])))
    client = FactoryClient("synthetic", transport=httpx.MockTransport(serve), stream=False)
    client.context_limit = WINDOW  # what build_extra sets in production (models_web.py)
    tok = models.tokenizer_for(TemplateTokenizer(), SPEC, own=models.template_of(SPEC))
    cfg = Config(workspace=tmp_path, router="regex", context_tokens=WINDOW, max_tokens=SPEC.max_tokens,
                 agent_first=True, allowed_tools=("run_python", "run_command"), audit_file=None)
    cfg.runner_url, cfg.runner_token = "https://runner.invalid", "synthetic"  # the sandbox is configured
    cfg.max_steps = cfg.max_side_effects = cfg.max_console_commands = STEPS + 10
    return Agent(client, tok, cfg)


@pytest.mark.parametrize("thinking", [False, True])
def test_thirty_sandbox_commands_keep_room_for_the_next_step(tmp_path, monkeypatch, thinking):
    sent, cut = [], []

    def serve(request):
        body = json.loads(request.content)
        msgs = body["messages"]
        used = math.ceil(len(json.dumps([msgs, body.get("tools")], ensure_ascii=False)) / 3)
        if used > WINDOW:
            return httpx.Response(400, json={"error": {"n_prompt_tokens": used, "n_ctx": WINDOW}})
        room = min(body["max_tokens"], WINDOW - used)
        sent.append({"used": used, "room": room, "msgs": msgs})
        done = sum(m["role"] == "tool" for m in msgs)
        if done < STEPS:
            args = json.dumps({"command": command(done)}, ensure_ascii=False)
            need = THINK + math.ceil(len(args) / 3)
            if room < need:  # the provider stops at its window: what fits, labelled as if it were whole
                cut.append((done, used, room))
                keep = max(0, (room - THINK) * 3)
                message = {"content": "", "reasoning_content": "Je compare les bords." if room > 50 else ""}
                if keep:
                    message["tool_calls"] = [{"id": f"c{done}", "type": "function", "function": {
                        "name": "run_command", "arguments": args[:keep]}}]
                choice = {"message": message, "finish_reason": "tool_calls" if keep else "length"}
                return httpx.Response(200, json={"choices": [choice], "usage": {
                    "prompt_tokens": used, "completion_tokens": room}})
            message = {"content": "", "reasoning_content": "Je compare les bords.", "tool_calls": [
                {"id": f"c{done}", "type": "function", "function": {"name": "run_command", "arguments": args}}]}
            choice = {"message": message, "finish_reason": "tool_calls"}
            return httpx.Response(200, json={"choices": [choice], "usage": {"prompt_tokens": used,
                                                                            "completion_tokens": need}})
        choice = {"message": {"content": "La page est reconstituée : l'ordre des 24 bandes est trouvé."},
                  "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [choice], "usage": {"prompt_tokens": used,
                                                                        "completion_tokens": 30}})

    run = agent_for(tmp_path, serve, monkeypatch).run(ASK, lang="fr", thinking=thinking)
    assert not cut, cut[:3]
    assert run.stop_reason == "answer" and "reconstituée" in run.answer
    assert [s.tool for s in run.steps] == ["run_command"] * STEPS and not any(s.error for s in run.steps)
    assert run.shrunk > 0
    last = sent[-1]["msgs"]
    assert ASK in str(last)
    # the newest batch is whole: its command as written, its result as returned
    newest = [m for m in last if m.get("tool_calls")][-1]
    assert json.loads(newest["tool_calls"][0]["function"]["arguments"])["command"] == command(STEPS - 1)
    assert last[-1]["role"] == "tool" and last[-1]["content"].endswith(result(STEPS - 1)[-200:])
    # an older step keeps both ends of its command, so the model still reads what it ran
    oldest = [m for m in last if m.get("tool_calls")][0]
    old = json.loads(oldest["tool_calls"][0]["function"]["arguments"])["command"]
    assert old.startswith("python3 << 'EOF'") and old.endswith("EOF") and "characters cut" in old


def test_sandbox_commands_of_older_batches_are_shortened_like_programs():
    def step(k):
        return [{"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
                    "name": "run_command", "arguments": {"command": command(k)}}}]},
                {"role": "tool", "content": result(k)}]

    msgs = [{"role": "system", "content": "Bird."}, {"role": "user", "content": ASK}, *step(0), *step(1), *step(2)]
    before = copy.deepcopy(msgs)
    freed = _compact_programs(msgs, 1, 0, keep=SHRUNK_TIGHT)
    assert freed > 2 * (len(command(0)) - 2 * SHRUNK_TIGHT)
    for i in (2, 4):  # the two older batches
        got = msgs[i]["tool_calls"][0]["function"]["arguments"]["command"]
        assert len(got) <= SHRUNK_TIGHT and got.startswith("python3") and got.endswith("EOF")
    assert msgs[6] == before[6] and msgs[7] == before[7]  # the newest batch, untouched
    assert before[2]["tool_calls"][0]["function"]["arguments"]["command"] == command(0)  # never the step's own copy
    assert all(m["content"] == b["content"] for m, b in zip(msgs, before, strict=True) if m["role"] == "tool")


def test_the_last_answer_is_asked_in_a_window_that_fits(tmp_path, monkeypatch):
    """The salvage after a loop that ended on a full window is fitted too, never sent into the same full window."""
    seen = []

    def serve(request):
        body = json.loads(request.content)
        used = math.ceil(len(json.dumps([body["messages"], body.get("tools")], ensure_ascii=False)) / 3)
        seen.append((used, body["max_tokens"], bool(body.get("tools"))))
        choice = {"message": {"content": "Voici l'ordre trouvé jusqu'ici."}, "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [choice], "usage": {"prompt_tokens": used,
                                                                        "completion_tokens": 12}})

    agent = agent_for(tmp_path, serve, monkeypatch)
    msgs = [{"role": "system", "content": "Bird."}, {"role": "user", "content": ASK}]
    for k in range(60):
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
                     "name": "run_command", "arguments": {"command": command(k)}}}]},
                 {"role": "tool", "content": result(k)}]
    run = Run()
    text, used = agent._last_answer(msgs, "fr", 1e12, turn_at=1, run=run)
    assert text == "Voici l'ordre trouvé jusqu'ici." and run.shrunk > 0
    prompt_tokens, max_tokens, tools = seen[-1]
    assert not tools and prompt_tokens + SPEC.max_tokens <= WINDOW and max_tokens == SPEC.max_tokens
