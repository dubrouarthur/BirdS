"""The trace « Réflexion » of Bird 35B (docs/measures/thinking-35b-2026-12-10.md): every reasoning of a run kept where
it happened among the steps (``Run.thoughts``, ``Hooks.on_thought``), with its duration; tool markup in either of
the model's forms never reaching the page; a user's MCP connector tool called natively by the 35B's template."""

from __future__ import annotations

from birds.harness import Config, FakeClient, models
from birds.harness import agent as A
from birds.harness.extras import ExtraTool, needs_confirm, validate
from birds.harness.template import TemplateTokenizer
from birds.parse import parse_output
from birds.render import prompt as render_prompt

NOTES = {"type": "function", "function": {
    "name": "carnet_search_notes", "description": "Search the user's notes by words.",
    "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}  # fmt: skip
EVENT = {"type": "function", "function": {
    "name": "agenda_create_event", "description": "Create a calendar event.",
    "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "start": {"type": "string"},
                                                    "attendees": {"type": "array", "items": {"type": "string"}}},
                   "required": ["title", "start"]}}}  # fmt: skip


def _tok35():
    return models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B, own=models.template_of(models.BIRD_35B))


def _call(name: str, **args) -> str:
    body = "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in args.items())
    return f"<tool_call>\n<function={name}>\n{body}</function>\n</tool_call>"


def _stream(text: str, chunk: int = 5) -> tuple[str, str, A.AnswerStream]:
    shown, thought = [], []
    s = A.AnswerStream(shown.append, True, None, thought.append)
    for i in range(0, len(text), chunk):
        s.feed(text[i : i + chunk])
    s.finish()
    return "".join(shown), "".join(thought), s


def test_a_bare_function_call_never_reaches_the_page():
    """The 35B's format without its « <tool_call> » wrapper (birds/parse.py reads it): held back like the wrapped one,
    in the answer and in the live reasoning; the text before it still goes out."""
    bare = "<function=web_search>\n<parameter=query>\nprix\n</parameter>\n</function>"
    shown, thought, s = _stream("Je cherche le prix.</think>Je regarde. " + bare)
    assert shown.strip() == "Je regarde." and "<function" not in shown and "<parameter" not in shown
    assert thought == "Je cherche le prix." and s.think_s is not None and s.think_s >= 0
    shown, thought, _ = _stream("Je vais chercher. " + bare + "</think>Réponse.")
    assert "<function" not in thought and thought.startswith("Je vais chercher.")
    # the wrapped form, unchanged; a call in the answer's own words between backticks stays text
    shown, _, _ = _stream("ok</think>Voici. " + _call("web_search", query="x"))
    assert shown.strip() == "Voici."
    shown, _, s = _stream("ok</think>La balise `<function=x>` ouvre un appel. ")
    s.finish(whole=True)
    assert "La balise" in shown


def test_each_reasoning_is_kept_where_it_happened(tmp_path):
    """Two generations around an MCP tool: two thoughts, before the step and after it, with their durations; the
    old « reasoning » kept only the last one (here: none, the 35B often answers a tool result without thinking)."""
    seen: list[dict] = []
    calls: list[dict] = []
    tool = ExtraTool(name="carnet_search_notes", schema=NOTES, read_only=True, label="Chercher · Carnet",
                     origin="mcp:Carnet", info={"server": "Carnet", "tool": "search_notes"},
                     run=lambda args: calls.append(args) or '[{"title": "Budget 2027", "excerpt": "+4 %"}]')  # fmt: skip
    llm = FakeClient([
        "Je dois chercher dans ses notes, avec le mot budget.</think>" + _call("carnet_search_notes", query="budget 2027"),
        "</think>Votre note « Budget 2027 » prévoit une hausse de 4 %.",
    ])  # fmt: skip
    ag = A.Agent(llm, _tok35(), Config(workspace=tmp_path), extras=[tool],
                 hooks=A.Hooks(on_token=lambda _t: None, on_thought=seen.append))  # fmt: skip
    run = ag.run("Qu'ai-je écrit dans mes notes sur le budget 2027 ?", thinking=True, lang="fr")
    assert run.stop_reason == "answer" and "4 %" in run.answer
    assert calls == [{"query": "budget 2027"}]
    assert [s.tool for s in run.steps] == ["carnet_search_notes"]
    assert run.thoughts == seen and len(seen) == 1
    assert seen[0]["at"] == 0 and seen[0]["text"] == "Je dois chercher dans ses notes, avec le mot budget."
    assert seen[0]["seconds"] >= 0
    assert run.reasoning == ""  # what the page kept before the trace: nothing of this turn's reasoning


def test_the_thought_is_redacted_cut_and_never_holds_a_call(tmp_path):
    seen: list[dict] = []
    ag = A.Agent(FakeClient([]), _tok35(), Config(workspace=tmp_path), hooks=A.Hooks(on_thought=seen.append))
    run = A.Run()
    key = "sk-ant-api03-" + "A" * 40
    ag._thought(run, f"Clé vue : {key}. " + "Je pèse le pour et le contre. " * 400, None, 0.0)
    assert key not in seen[0]["text"] and len(seen[0]["text"]) == A.THOUGHT_CHARS and seen[0]["text"].endswith("…")
    ag._thought(run, "Je lance la recherche. <function=web_search>\n<parameter=query>\nx\n</parameter>", None, 0.0)
    assert seen[1]["text"] == "Je lance la recherche."
    ag._thought(run, "   ", None, 0.0)  # nothing to show: no row
    assert len(seen) == 2 and run.thoughts == seen
    for _ in range(A.MAX_THOUGHTS + 3):
        ag._thought(run, "encore", None, 0.0)
    assert len(run.thoughts) == A.MAX_THOUGHTS


def test_the_35b_template_offers_an_mcp_tool_and_reads_its_call_back():
    """A user's connector tool in the 35B's own tool block, its call in the trained format read back, checked against
    the tool's schema; a tool with side effects asks before it runs (birds/harness/extras.py)."""
    msgs = [{"role": "system", "content": "Tu es Bird."}, {"role": "user", "content": "Crée un rendez-vous lundi."}]
    p = render_prompt(_tok35().with_level("faucon"), msgs, [NOTES, EVENT], True)
    assert '"name": "agenda_create_event"' in p and '"name": "carnet_search_notes"' in p
    out = "Je crée l'événement.</think>" + _call("agenda_create_event", title="Point Marie",
                                                start="2026-12-15T10:00", attendees='["marie@example.org"]')  # fmt: skip
    parsed = parse_output(out)
    assert parsed["reasoning"] == "Je crée l'événement." and parsed["content"] == ""
    [call] = parsed["tool_calls"]
    tool = ExtraTool(name="agenda_create_event", schema=EVENT, run=lambda a: "ok", read_only=False)
    args, err = validate(tool, call["arguments"])
    assert err is None and args["attendees"] == ["marie@example.org"]
    assert needs_confirm(tool, tainted=False)  # an action with side effects: the person says yes first
    assert not needs_confirm(ExtraTool(name="n", schema=NOTES, run=lambda a: "", read_only=True), tainted=False)


# ---- « Réflexion · 4 s · 310 jetons » (docs/measures/thinking-kimi-trace-tokens-2026-12-10.md)


def test_think_tokens_share_the_generations_counted_tokens():
    """The server's count of one generation, shared by the characters written before the reasoning closed; the
    scaffold's opener (sent with the prompt) is not the model's; characters / 4 when the server said nothing."""
    # a live Bird 35B Fast stream (10/12/2026): 48 characters of reasoning, 14 of answer, 52 tokens counted
    out = {"text": "r" * 48 + "a" * 14, "completion_tokens": 52, "completion_chars": 62}
    assert A.think_tokens(out, "r" * 48) == 40
    assert A.think_tokens({**out, "text": "o" * 20 + out["text"]}, "o" * 20 + "r" * 48, "o" * 20) == 40
    assert A.think_tokens({"text": "r" * 400, "completion_tokens": 120}, "r" * 400) == 120  # all reasoning
    # no count: characters / 4 as meter.report says it, shared the same way
    assert A.think_tokens({"text": "r" * 400, "completion_chars": 400}, "r" * 300) == 75
    assert A.think_tokens({"text": "abc", "completion_tokens": 9}, "") == 0
    assert A.think_tokens({"text": "", "completion_tokens": 0}, "x") == 0
    assert A.think_tokens({"text": "ab", "completion_tokens": 3}, "abcdef") == 3  # never more than the generation


def test_the_trace_tokens_add_up_to_the_reports_reasoning_tokens(tmp_path):
    """Two reasonings around a tool: each « thought » says its tokens; their sum is the report's reasoning_tokens,
    the panel's « dont réflexion », within the completion tokens."""
    seen: list[dict] = []
    tool = ExtraTool(name="carnet_search_notes", schema=NOTES, read_only=True, label="Chercher · Carnet",
                     origin="mcp:Carnet", info={"server": "Carnet", "tool": "search_notes"},
                     run=lambda args: '[{"title": "Budget 2027", "excerpt": "+4 %"}]')  # fmt: skip
    llm = FakeClient([
        "Je dois chercher dans ses notes, avec le mot budget.</think>" + _call("carnet_search_notes", query="budget"),
        "La note dit +4 %, je réponds en une phrase.</think>Votre note « Budget 2027 » prévoit +4 %.",
    ])  # fmt: skip
    ag = A.Agent(llm, _tok35(), Config(workspace=tmp_path), extras=[tool],
                 hooks=A.Hooks(on_token=lambda _t: None, on_thought=seen.append))  # fmt: skip
    run = ag.run("Qu'ai-je écrit dans mes notes sur le budget 2027 ?", thinking=True, lang="fr")
    assert run.stop_reason == "answer" and len(seen) == 2
    assert all(t["tokens"] > 0 for t in seen)
    assert sum(t["tokens"] for t in seen) == run.report["reasoning_tokens"]
    assert 0 < run.report["reasoning_tokens"] < run.report["completion_tokens"]


class _CutClient(FakeClient):
    """The reasoning runs out of room (« length », no « </think> »): the harness closes it and the model answers."""

    def generate(self, prompt, max_tokens, stop, **kw):
        out = super().generate(prompt, max_tokens, stop, **kw)
        return {**out, "finish_reason": "length"} if "</think>" not in out["text"] else out


def test_a_reasoning_closed_by_its_budget_counts_its_whole_generation(tmp_path):
    seen: list[dict] = []
    llm = _CutClient(["Je pèse chaque hypothèse une à une, longuement. " * 8, "</think>Réponse courte."])
    ag = A.Agent(llm, _tok35(), Config(workspace=tmp_path),
                 hooks=A.Hooks(on_token=lambda _t: None, on_thought=seen.append))  # fmt: skip
    run = ag.run("Pourquoi le ciel est bleu ?", thinking=True, lang="fr")
    assert run.think_cut and len(seen) == 1
    cut = run.usage[0]
    assert seen[0]["tokens"] == cut["completion_tokens"] == cut["think_tokens"] > 0
    assert run.report["reasoning_tokens"] == seen[0]["tokens"]  # the closing note and the answer are not reasoning


def test_the_web_turn_sends_the_tokens_with_each_thought_and_their_sum_in_usage(tmp_path):
    """Through the page's stream (birds/web/backends.py): « thought » events carry ``tokens``; the « usage » event's
    reasoning_tokens is their sum (the trace and the Consumption panel say the same figure)."""
    from fastapi.testclient import TestClient

    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import chat, settings

    llm = FakeClient(["Je réfléchis à la question posée, simplement.</think>Bonjour, voici la réponse."])
    backend = HarnessBackend(llm, _tok35(), kind="completions", model="bird-test", config={})
    with TestClient(create_app(settings(), server_backend=backend)) as client:
        events = chat(client, "Bonjour", thinking=True)
    thoughts = [e for e in events if e["type"] == "thought"]
    usage = next(e for e in events if e["type"] == "usage")
    assert thoughts and all(isinstance(e["tokens"], int) and e["tokens"] > 0 for e in thoughts)
    assert usage["reasoning_tokens"] == sum(e["tokens"] for e in thoughts) < usage["completion_tokens"]
