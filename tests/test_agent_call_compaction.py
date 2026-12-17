"""Large scripts must not push the next action out of the hosted chat context."""

import copy
import json
import math

import httpx
import pytest

from birds.harness import Agent, Config, chatroute, models
from birds.harness.agent import Run
from birds.harness.factory import FactoryClient
from birds.harness.template import TemplateTokenizer

SPEC = models.BIRD_35B_FACTORY
QUESTION = "Écris les six fiches du projet Atlas dans six fichiers texte distincts."
FILES = {f"atlas-{i}.txt": "\n".join(f"Bilan régional {i} pour le dossier {j}." for j in range(520))
         for i in range(6)}


def agent_for(tmp_path, handler, window=SPEC.context_tokens):
    client = FactoryClient("synthetic", transport=httpx.MockTransport(handler), stream=False)
    tok = models.tokenizer_for(TemplateTokenizer(), SPEC, own=models.template_of(SPEC))
    cfg = Config(workspace=tmp_path, router="regex", context_tokens=window, max_tokens=SPEC.max_tokens,
                 agent_first=True, allowed_tools=(), audit_file=None)
    return Agent(client, tok, cfg)


@pytest.mark.parametrize("thinking", [True, False])
@pytest.mark.parametrize("known_window", [True, False])
def test_six_files_finish_under_pressure_without_replaying_or_clipping_a_write(tmp_path, thinking, known_window):
    sent, rejected = [], []

    def serve(request):
        body = json.loads(request.content)
        msgs = body["messages"]
        assert QUESTION in str(msgs) and "PRIVATE_TRACE" not in str(msgs)
        assert 0 < body["max_tokens"] <= SPEC.max_tokens
        used = math.ceil(len(json.dumps([msgs, body["tools"]], ensure_ascii=False)) / 3)
        if used > SPEC.context_tokens:
            rejected.append(used)
            return httpx.Response(400, json={"error": {"n_prompt_tokens": used, "n_ctx": SPEC.context_tokens}})
        sent.append(msgs)
        done = [m for m in msgs if m["role"] == "tool"]
        if done:
            fn = msgs[-2]["tool_calls"][0]
            args = json.loads(fn["function"]["arguments"])
            assert args["content"] == FILES[args["name"]]
            assert fn["id"] == done[-1]["tool_call_id"]
        if len(done) < len(FILES):
            name = list(FILES)[len(done)]
            args = {"name": name, "content": FILES[name]}
            answer = {"tool_calls": [{"type": "function", "function": {"name": "write_file",
                                      "arguments": json.dumps(args, ensure_ascii=False)}}]}
        else:
            answer = {"content": "Les six fiches Atlas ont été créées."}
        choice = {"message": {**answer, "reasoning_content": "PRIVATE_TRACE"},
                  "finish_reason": "tool_calls" if "tool_calls" in answer else "stop"}
        return httpx.Response(200, json={"choices": [choice], "usage": {"prompt_tokens": used,
                                         "completion_tokens": math.ceil(len(str(answer)) / 3)}})

    agent = agent_for(tmp_path, serve, SPEC.context_tokens if known_window else 0)
    run = agent.run(QUESTION, lang="fr", thinking=thinking)
    assert run.stop_reason == "answer" and "six fiches" in run.answer
    assert len(sent) == len(FILES) + 1 and len(rejected) == (0 if known_window else 1)
    assert run.shrunk and "characters cut" in str(sent[-1])
    assert len(run.steps) == len(run.files) == len(FILES)
    assert {s.arguments["name"]: s.arguments["content"] for s in run.steps} == FILES
    assert {(tmp_path / p).name: (tmp_path / p).read_text() for p in run.files} == FILES
    assert "PRIVATE_TRACE" not in str(run.messages) + run.answer


def test_chat_accounting_includes_old_native_calls_but_not_binary_data():
    calls = [{"function": {"name": "make_deck", "arguments": {"code": "a" * 8000}}}]
    chat = {"messages": [{"role": "assistant", "content": "", "tool_calls": calls},
                         {"role": "tool", "content": "ok", "images": ["x" * 100000]}]}
    assert 8000 <= chatroute.chars(chat) < 9000


def test_compaction_only_shortens_programs_of_older_complete_batches(tmp_path):
    def calls(*names):
        return {"role": "assistant", "content": "", "tool_calls": [
            {"type": "function", "function": {"name": name, "arguments": {
                "code": f"begin-{name}\n" + "x" * 18000 + "\nend", "path": "bilan-v3.pptx"}}}
            for name in names]}

    last = calls("make_excel", "make_word")
    msgs = [
        {"role": "system", "content": "No network."},
        {"role": "user", "content": "Create a deck."},
        calls("make_deck", "run_python", "unrelated"),
        {"role": "tool", "content": "Error on line 66"},
        {"role": "tool", "content": "OK"},
        {"role": "tool", "content": "No changes"},
        last,
        {"role": "tool", "content": "sales.xlsx"},
        {"role": "tool", "content": "profit.docx"},
        {"role": "user", "content": "Stop after slide 3."},
        calls("make_deck"),  # no matching result
    ]
    before = copy.deepcopy(msgs)
    queued = msgs[2]["tool_calls"]
    run = Run()
    agent_for(tmp_path, None, window=4096)._fit_window(msgs, [], False, 1, run)
    # the newest batch alone fills this window: the older programs go down every tier (SHRUNK_RESULT, SHRUNK_TURN,
    # SHRUNK_TIGHT), the short results stay as they are
    assert run.shrunk == 3 and msgs[:2] == before[:2] and msgs[3:] == before[3:]
    assert queued == before[2]["tool_calls"]  # may be shared with queue, step or checkpoint
    old = msgs[2]["tool_calls"]
    assert old[2] == queued[2]
    for call in old[:2]:
        args = call["function"]["arguments"]
        assert args["path"] == "bilan-v3.pptx" and "characters cut" in args["code"]
        assert args["code"].startswith("begin-") and args["code"].endswith("end")


@pytest.mark.parametrize("variant", ["complete", "length", "broken", "prose_loop"])
def test_split_native_script_not_treated_as_loop_and_no_incomplete_execution(variant):
    from birds.harness.llm import STOP, find_soft_loop
    from birds.parse import parse_step

    lines = "\n".join(f'd.big_number("{i}", "Étape du dossier régional")' for i in range(120))
    args = {"code": "from birddeck import Deck\nd = Deck('Atlas')\n" + lines + "\nd.save()"}
    assert find_soft_loop(chatroute.call_text("make_deck", args)) is not None
    wire = json.dumps(args, ensure_ascii=False)
    if variant == "broken":
        wire = wire[:-2]

    def serve(request):
        deltas = [{"reasoning_content": "PRIVATE_TRACE"}]
        if variant == "prose_loop":
            deltas.append({"content": "Je vérifie le rapport régional. " * 120})
        for i in range(0, len(wire), 111):
            fn = {"arguments": wire[i:i + 111]}
            if not i:
                fn["name"] = "make_deck"
            deltas.append({"tool_calls": [{"index": 0, "function": fn}]})
        end = "length" if variant == "length" else "tool_calls"
        events = [{"choices": [{"delta": d}]} for d in deltas] + [{"choices": [{"finish_reason": end}]}]
        stream = "".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n"
        return httpx.Response(200, text=stream, headers={"content-type": "text/event-stream"})

    client = FactoryClient("synthetic", transport=httpx.MockTransport(serve))
    out = client.generate("Illustrate the report", 8192, STOP)
    assert "PRIVATE_TRACE" not in out["text"]
    parsed, incomplete = parse_step(out["text"])
    if variant == "complete":
        assert out["finish_reason"] == "stop" and not incomplete
        assert parsed["tool_calls"] == [{"name": "make_deck", "arguments": args}]
    else:
        assert not parsed["tool_calls"]
        if variant == "prose_loop":
            assert out["finish_reason"] == "repetition"
        else:
            assert out["incomplete_tool_batch"]


def test_exhausted_reading_allowance_preserves_writer_status_without_forwarding_output(tmp_path):
    from tests.test_agent_first import agent_for as scripted
    from tests.test_agent_first import call

    agent, llm = scripted([
        call("write_file", name="notes.exe", content="bad extension"),
        call("write_file", name="notes.md", content="# Atlas"),
        "Voici le fichier.",
    ], tmp_path, max_context_chars=0)
    run = agent.run("Prépare une fiche pour Atlas.")
    assert run.stop_reason == "answer" and len(run.steps) == 2
    assert run.steps[0].error and not run.steps[1].error and len(run.files) == 1
    results = [m["content"] for m in llm.prompts[-1]["messages"] if m["role"] == "tool"]
    assert len(results) == 2 and "failed" in results[0] and "completed" in results[1]
    assert all(len(s) <= 144 and "notes." not in s for s in results)
