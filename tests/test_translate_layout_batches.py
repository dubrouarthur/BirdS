"""Reconstructed PDF translations. All generations are local deterministic doubles."""

import json
import threading
import time
from types import SimpleNamespace

import pytest

from birds.harness.agent import Run
from birds.harness.llm import Cancelled, EndpointError
from birds.web import translate_turn as translate
from birds.web.backends import RunContext


def _setup(transform, *, limit=3, profile="bird-35b-factory"):
    calls, events = [], []
    ctx = RunContext(events.append, threading.Event(), lambda _: "", time.monotonic() + 180)
    run = Run(lang="fr")

    def chat(messages, max_tokens, *, extra, thinking, deadline, cancel):
        batch = json.loads(messages[-1]["content"])
        calls.append(batch)
        assert not thinking and max_tokens == 4096 and cancel is ctx.cancel
        assert deadline <= ctx.deadline - 20
        assert "tools" not in extra and extra["cache_salt"] == "private"
        assert extra["structured_outputs"]["json"]["required"] == list(batch)
        repaired = "Correct only" in messages[0]["content"]
        result = transform(batch, repaired)
        return dict(text=json.dumps(result), prompt_tokens=21, completion_tokens=13,
                    cached_tokens=2, busy_seconds=0.25, finish_reason="stop") | result.get("_meta", {})

    client = SimpleNamespace(chat=chat, router_structured="structured_outputs",
                             model_spec=SimpleNamespace(key=profile))
    agent = SimpleNamespace(llm=client, cfg=SimpleNamespace(cache_salt="private", max_calls_per_step=limit))

    def submit(mapping, lang="English", kept=None):
        return translate._translate(agent, ctx, run, mapping, lang, pdf=True, recompose=True, kept=kept)

    return submit, ctx, run, calls, events


def _body(n):
    return {f"p1_b{i+5}": f"Άρθρο {i}" for i in range(n)}


def _english(batch):
    return {key: value.replace("Άρθρο", "Article") for key, value in batch.items()}


@pytest.mark.parametrize(("limit", "profile", "workers"), [
    (8, "bird-35b-factory", 3), (2, "bird-35b", 2), (3, "bird-35b-fast", 1),
])
def test_bounded_parallelism_and_progress_do_not_leak_text(limit, profile, workers):
    barrier = threading.Barrier(workers, timeout=4)
    lock = threading.Lock()
    active = peak = 0

    def transform(batch, retry):
        nonlocal active, peak
        assert not retry
        with lock:
            active += 1
            peak = max(active, peak)
        barrier.wait()
        with lock:
            active -= 1
        return _english(batch)

    # Six complete batches make each wave independent of thread scheduling.
    submit, _, run, calls, events = _setup(transform, limit=limit, profile=profile)
    source = _body(192)
    assert submit(source) == _english(source)
    assert peak == workers and len(run.usage) == len(calls) == 6
    assert run.report == dict(prompt_tokens=126, completion_tokens=78, cached_tokens=12, busy_seconds=1.5)
    assert all(e["index"] == 0 and e["tool"] == "edit_office_file" for e in events)
    assert "Άρθρο" not in str(events) and "6/6" in events[-1]["summary"]


def test_repeated_headers_reused_but_body_and_non_text_unchanged():
    submit, _, _, calls, _ = _setup(lambda batch, _: _english(batch))
    source = {"p1_b1": "Άρθρο 7 ", "p2_b2": " Άρθρο 7", "p2_b5": "Άρθρο 7",
              "p2_b6": "Άρθρο 7", "p3_b1": "2026", "p3_b2": "https://example.org"}
    assert submit(source) == {"p1_b1": "Article 7 ", "p2_b2": " Article 7",
                              "p2_b5": "Article 7", "p2_b6": "Article 7"}
    assert list(calls[0]) == ["p1_b1", "p2_b5", "p2_b6"]


def test_only_invalid_keys_or_values_are_repaired_once_and_accounted():
    source = {"p1_b1": "Άρθρο 7", "p1_b2": "Άρθρο 12/34", "p1_b3": "Άρθρο 56Α",
              "p1_b4": "Άρθρο 20", "p1_b5": "α) Άρθρο 77", "p1_b6": "Άρθρο 15", "p1_b7": "Άρθρο 36"}

    def transform(batch, retry):
        if retry:
            return _english(batch)
        return {"p1_b1": "Article 7", "p1_b2": "Article 1/234", "p1_b3": "Article 56A",
                "p1_b4": "Άρθρο 20", "p1_b5": "a) Article 77", "p1_b6": "Article 14", "other": "Article 36"}

    submit, _, run, calls, _ = _setup(transform)
    assert submit(source) == _english(source)
    assert len(calls) == 2 and list(calls[1]) == list(source)[1:]
    assert len(run.usage) == 2 and run.report["prompt_tokens"] == 42


@pytest.mark.parametrize("bad", [
    "Άρθρο 11", "Article 12", "Article 11 with additional data at https://unknown.example",
    "Article 11, les dispositions de la loi sont dans le texte et les règles les plus importantes.",
])
def test_repeated_failure_keeps_the_source_wording_of_that_block_only(bad):
    # Owner decision of 16 December 2026: one block that cannot be confirmed no longer withholds
    # the document. It is asked again once, then stays as it was and is reported.
    submit, _, run, calls, _ = _setup(lambda batch, _: _english(batch) | {"p1_b6": bad})
    kept = set()
    assert submit({"p1_b5": "Άρθρο 10", "p1_b6": "Άρθρο 11", "p1_b7": "Άρθρο 12"}, kept=kept) == {
        "p1_b5": "Article 10", "p1_b7": "Article 12"}
    assert kept == {"p1_b6"}
    assert calls[1] == {"p1_b6": "Άρθρο 11"} and len(calls) == len(run.usage) == 2


@pytest.mark.parametrize("meta", [
    {"finish_reason": "content_filter"}, {"finish_reason": "length"}, {"refusal": "blocked"},
    {"text": "not JSON"}, {"text": '{"p1_b5":"Article 0","p1_b5":"Article 0"}'},
])
def test_unusable_batch_is_asked_again_once_then_keeps_its_wording(meta):
    def transform(batch, retry):
        return {"_meta": meta} if "p1_b5" in batch else _english(batch)

    submit, _, run, calls, _ = _setup(transform)
    source = _body(130)
    kept = set()
    result = submit(source, kept=kept)
    assert kept == set(list(source)[:32]) and result == _english({k: v for k, v in source.items() if k not in kept})
    assert len(calls) == len(run.usage) == 6 and list(calls[5]) == list(source)[:32]
    assert run.report["completion_tokens"] == 78


def test_unusable_answer_for_most_of_the_document_is_still_a_refusal():
    submit, _, run, calls, _ = _setup(lambda batch, _: {"_meta": {"text": "not JSON"}})
    with pytest.raises(translate.Incomplete):
        submit(_body(40))
    assert len(calls) == len(run.usage) == 4  # two batches, asked again once, never a third time


def test_one_failed_request_is_never_resubmitted_and_keeps_its_wording():
    source = _body(128)
    last = list(source)[-1]

    def transform(batch, retry):
        if last in batch:
            raise EndpointError("timeout", "timeout")
        return _english(batch)

    submit, _, run, calls, _ = _setup(transform)
    kept = set()
    result = submit(source, kept=kept)
    assert kept == set(list(source)[96:]) and len(result) == 96
    assert len(calls) == 4 and len(run.usage) == 3
    assert run.report["completion_tokens"] == 39 and not run.report["tokens_exact"]


def test_endpoint_failure_that_leaves_most_of_the_document_untranslated_is_a_connection_error():
    def transform(batch, retry):
        if "p1_b5" not in batch:
            raise EndpointError("timeout", "timeout")
        return _english(batch)

    submit, _, run, calls, _ = _setup(transform)
    with pytest.raises(EndpointError):
        submit(_body(32 * 40))
    assert len(calls) == 3 and len(run.usage) == 1  # one wave, not forty requests


def test_first_request_failing_before_any_answer_is_reported_as_a_connection_error():
    def transform(batch, retry):
        raise EndpointError("timeout", "timeout")

    submit, _, run, calls, _ = _setup(transform, limit=1)
    with pytest.raises(EndpointError):
        submit(_body(40))
    assert len(calls) == 1 and not run.usage


def test_timeout_or_cancellation_prevents_continuation_after_a_wave(monkeypatch):
    def slow(batch, retry):
        monkeypatch.setattr(translate, "time", SimpleNamespace(monotonic=lambda: ctx.deadline))
        return batch

    submit, ctx, run, calls, _ = _setup(slow, limit=1)
    with pytest.raises(translate.Incomplete):
        submit(_body(64))
    assert len(calls) == len(run.usage) == 1
    ctx.cancel.set()
    with pytest.raises(Cancelled):
        submit(_body(64))
    assert len(calls) == 1


def test_excessive_work_rejected_before_first_call_and_bad_bulk_never_replayed():
    submit, _, _, calls, _ = _setup(lambda batch, _: batch)
    with pytest.raises(translate.TooLong):
        submit(_body(64 * 32 + 1))
    with pytest.raises(translate.TooLong):
        submit({"p1_b5": "A" * 4001})  # a single passage too long for one request, and nothing else
    assert not calls
    with pytest.raises(translate.CopiedPassage):
        submit(_body(97))
    assert len(calls) == 3


@pytest.mark.parametrize(("greek", "english"), [
    ("παρ. 1 άρθρου 3 Οδηγίας 2023/970", "Article 3(1) of Directive 2023/970"),
    ("παρ. 2 και 3 του άρθρου 28", "Article 28(2) and (3)"),
    ("παρ. 1 άρθρου 28 και παρ. 2 άρθρου 29", "Articles 28(1) and 29(2)"),
    ("παρ. 2 έως 5 του άρθρου 36", "Article 36(2) to (5)"),
    ("περ. β’ της παρ. 3 του άρθρου 37", "point (β) of Article 37(3)"),
    ("άρθρο 3 παράγραφος 1 και παράγραφο 7 του άρθρου 5", "Article 3(1) and paragraph 7 of Article 5"),
    ("παρ. 2Α του άρθρου 17", "Article 17(2Α)"),
])
def test_greek_paragraph_and_article_have_the_same_meaning_in_english(greek, english):
    submit, _, run, _, _ = _setup(lambda batch, _: dict.fromkeys(batch, english))
    assert submit({"p1_b5": greek}) == {"p1_b5": english}
    assert len(run.usage) == 1


@pytest.mark.parametrize(("greek", "wrong"), [
    ("παρ. 1 άρθρου 3", "Article 1(3)"),  # Flat digit order is identical, the law is not.
    ("παρ. 1 άρθρου 3", "Article 3(2)"),
    ("παρ. 1 άρθρου 3", "Article 3 paragraph 1"),  # ambiguous unsupported grammar, fail safely
    ("παρ. 1 άρθρου 3 Οδηγίας 2023/970", "Article 3(1) of Directive 970/2023"),
    ("παρ. 2 και 3 του άρθρου 28", "Article 28(3) and (2)"),
    ("παρ. 2 έως 5 του άρθρου 36", "Article 36(2) and (5)"),
    ("παρ. 2Α του άρθρου 17", "Article 17(2A)"),  # Latin A instead of Greek alpha
    ("παρ. 1 άρθρου 3 και 12/34", "Article 3(1) and 1/234"),
    ("Άρθρο 7", "7"),
])
def test_greek_legal_citations_do_not_allow_arbitrary_reordering(greek, wrong):
    with pytest.raises(translate.Incomplete):
        translate._translated_value(greek, wrong, "English", {}, pdf=True, recompose=True)


def test_native_documents_still_require_the_original_digit_order():
    with pytest.raises(translate.Incomplete):
        translate._translated_value("παρ. 1 άρθρου 3", "Article 3(1)", "English", {}, pdf=True, recompose=False)
