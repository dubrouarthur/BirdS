"""Errors and waits (audit « errors-waits », 02/12/2026): a turn that cannot reach a full answer stays calm,
confident and actionable; text already shown is never thrown away; a cold start never eats the whole budget."""

from __future__ import annotations

import time

import httpx
import pytest

from birds.harness import Agent, Config, FakeClient, giveup
from birds.harness.agent import FALLBACK, LOOPED, NO_FILE, OUT_OF_TIME, Hooks, Step
from birds.harness.llm import STOP, CompletionsClient, EndpointError


class Tok:
    def apply_chat_template(self, messages, tools=None, tokenize=False, add_generation_prompt=True, **kw):
        return "\n".join(str(m.get("content")) for m in messages)


BAD = "<tool_call>\n<function=web_search>\n<parameter=query>\n\n</parameter>\n</function>\n</tool_call>"


# ---- 1 / 8: the give-up lines


def test_no_give_up_sentence_carries_jargon_blame_or_self_deprecation():
    sentences = [d[lg] for d in (FALLBACK, OUT_OF_TIME, LOOPED, NO_FILE) for lg in ("fr", "en")]
    steps = [Step(0, "web_search", {}), Step(1, "read_page", {}), Step(1, "read_page", {})]
    sentences += [giveup.answer(k, steps, lg) for k in ("max_steps", "timeout", "repetition") for lg in ("fr", "en")]
    for s in sentences:
        low = s.lower()
        for word in giveup.BANNED:
            assert word not in low, (word, s)


def test_the_give_up_line_names_what_was_really_done():
    steps = [Step(0, "web_search", {}), Step(0, "web_search", {}), Step(1, "read_page", {}),
             Step(2, "read_page", {}, error="403")]  # fmt: skip
    fr = giveup.answer("max_steps", steps, "fr")
    assert fr.startswith("J'ai déjà avancé : 2 recherches web, 1 page lue.") and "ci-dessous" in fr
    en = giveup.answer("timeout", steps, "en")
    assert en.startswith("Already done: 2 web searches, 1 page read.") and "more time" in en
    assert giveup.answer("max_steps", [], "fr") == FALLBACK["fr"]  # nothing done: nothing claimed


def test_give_up_chips_are_concrete_and_localised():
    fr = giveup.chips("fr", searched=True, missing=["graphique"])
    assert [c["label"] for c in fr] == ["Relancer", "Réponse courte, sans recherche", "Étape par étape"]
    assert "graphique" in fr[2]["prompt"]
    en = giveup.chips("en")
    assert [c["label"] for c in en] == ["Try again", "Short answer", "One step at a time"]
    for c in fr + en:  # within the page's chip limits (followups.js LABEL_MAX 60, PROMPT_MAX 200)
        assert len(c["label"]) < 60 and 4 <= len(c["prompt"]) <= 200


def test_a_failed_tool_loop_ends_on_the_calm_line_not_on_reformulez(tmp_path):
    run = Agent(FakeClient([BAD, BAD, ""]), Tok(), Config(workspace=tmp_path, max_steps=2, search_default="none")).run("Question ?", lang="fr")
    assert run.stop_reason in ("max_steps", "invalid_tool_calls") and run.answer == giveup.GIVE_UP["fr"]
    assert "reformul" not in run.answer.lower()


# ---- 1: a timeout keeps the text already streamed


class CutMidStream:
    """Streams the start of an answer, then the endpoint times out."""

    def __init__(self, pieces, then=None):
        self.pieces, self.then, self.prompts = pieces, list(then or []), []

    def generate(self, prompt, max_tokens, stop, *, on_token=None, deadline=None, **_):
        self.prompts.append(prompt)
        if self.then and len(self.prompts) > 1:
            return {"text": self.then.pop(0), "prompt_tokens": 1, "completion_tokens": 1, "seconds": 0.01}
        for p in self.pieces:
            if on_token:
                on_token(p)
        raise EndpointError("timeout", "the endpoint did not answer in time")


def test_a_timeout_mid_stream_keeps_the_text_shown_as_a_cut_answer(tmp_path):
    shown = []
    llm = CutMidStream(["Voici les trois points clés. ", "Premier point : la trésorerie ", "reste solide "])
    agent = Agent(llm, Tok(), Config(workspace=tmp_path), hooks=Hooks(on_token=shown.append))
    run = agent.run("Résume la situation.", lang="fr")
    assert run.stop_reason == "timeout" and run.partial
    assert run.answer.startswith("Voici les trois points clés.") and "trésorerie" in run.answer
    assert run.answer not in (OUT_OF_TIME["fr"], FALLBACK["fr"])


def test_a_timeout_with_nothing_shown_gets_the_last_chance_answer_when_time_is_left(tmp_path):
    llm = CutMidStream([], then=["Réponse directe : la trésorerie reste solide."])
    run = Agent(llm, Tok(), Config(workspace=tmp_path, timeout_s=120)).run("Résume la situation.", lang="fr")
    assert run.salvaged and run.stop_reason == "answer" and "trésorerie" in run.answer


# ---- 4: the reset says why


def test_on_reset_gets_its_reason_and_an_old_hook_still_works(tmp_path):
    from birds.harness.agent import Agent as A

    got = []
    agent = A(
        FakeClient([]), Tok(), Config(workspace=tmp_path), hooks=Hooks(on_reset=lambda why="tool": got.append(why))
    )
    agent._reset("check")
    assert got == ["check"]
    calls = []
    old = A(FakeClient([]), Tok(), Config(workspace=tmp_path), hooks=Hooks(on_reset=lambda: calls.append(1)))
    old._reset("check")
    assert calls == [1]


def test_an_announced_action_reset_is_sent_as_a_check(tmp_path):
    (tmp_path / "facture.jpg.txt").write_text("Total TTC : 1 250,00 €")
    call = "<tool_call>\n<function=read_file>\n<parameter=path>\nfacture.jpg\n</parameter>\n</function>\n</tool_call>"
    resets = []
    llm = FakeClient(["Je reviens sur l'image pour récupérer les totaux.", call, "Le total TTC est de 1 250,00 €."])
    hooks = Hooks(on_token=lambda t: None, on_reset=lambda why="tool": resets.append(why))
    run = Agent(llm, Tok(), Config(workspace=tmp_path), hooks=hooks).run("Il manque les totaux", lang="fr")
    assert "1 250,00" in run.answer and resets and resets[0] == "check"


# ---- 5: a cold start never eats the whole budget


def test_the_wake_wait_stops_once_most_of_the_budget_is_gone():
    waits = []
    client = CompletionsClient("https://ep.example/v1", "bird", "t", transport=httpx.MockTransport(
        lambda r: httpx.Response(503)), sleep=waits.append)  # fmt: skip
    with pytest.raises(EndpointError) as err:
        client.generate("x", 8, STOP, deadline=time.monotonic() + 240)
    assert err.value.kind == "waking"
    # 240 s budget: waiting stops before 60 % of it (144 s), so the real work keeps ~100 s once the page re-sends
    assert sum(waits) <= 0.6 * 240 and sum(waits) >= 0.6 * 240 - 15
