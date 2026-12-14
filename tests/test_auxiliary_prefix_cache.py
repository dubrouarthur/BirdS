"""Model cache hits are a subset of input. A local reuse makes no model call at all."""

import json
from collections import OrderedDict
from types import SimpleNamespace

from birds.harness import FakeClient, compaction
from birds.harness.template import TemplateTokenizer
from birds.web.studio import chat_connectors, draft, runner

TOK = TemplateTokenizer()


class CachedModel(FakeClient):
    router_structured = "structured_outputs"
    url = "https://model.invalid/v1/completions"

    def generate(self, prompt, max_tokens, stop, **kw):
        answer = super().generate(prompt, max_tokens, stop, **kw)
        return dict(answer, prompt_tokens=3000, cached_tokens=2500, completion_tokens=40)


def test_saved_compaction_keeps_provider_cache_once_without_replaying_usage(monkeypatch):
    monkeypatch.setattr(compaction, "_cache", OrderedDict())
    model = CachedModel(['{"facts": []}'] * 2)
    blocks = [
        {"first": i, "turns": [[{"role": "user", "content": f"Document {i} à résumer."}]]}
        for i in (1, 2)
    ]
    first = compaction.facts_for(model, TOK, max_calls=2)
    again = compaction.facts_for(model, TOK, max_calls=2)
    first(blocks, "fr")
    again(blocks, "fr")
    assert len(model.prompts) == 2
    assert all(entry["source"] == "cache" and "usage" not in entry for entry in again.log)
    usages = [entry["usage"] for entry in first.log]
    assert sum(u["prompt_tokens"] - u["cached_tokens"] for u in usages) == 1000
    assert sum(u["completion_tokens"] for u in usages) == 80


def test_studio_preserves_cache_on_skills_connector_selection_and_drafting():
    model = CachedModel([
        '{"skills":["bilan"]}', '{"tools":["lire"]}',
        json.dumps({"name": "Bilan", "instructions": "Rédige un bilan."}),
    ])
    skills = [{"name": "bilan", "description": "Rédige un bilan"}]
    tools = [SimpleNamespace(name="lire", schema={"function": {"description": "Lit le bilan"}})]
    _, selection = runner.pick_skills(model, TOK, "Rédige le bilan", skills, "fr")
    _, connector = chat_connectors.pick(model, TOK, "Lis le bilan", tools, "fr", 1)
    _, creation = draft.with_model(model, TOK, "Rédige un bilan", available=[], current=None, lang="fr")
    for meta in (selection, connector, creation):
        assert meta["source"] == "model"
        assert meta["usage"]["prompt_tokens"] == 3000
        assert meta["usage"]["cached_tokens"] == 2500
        assert meta["usage"]["completion_tokens"] == 40


def test_rejected_compaction_output_still_reports_its_actual_cache_hits(monkeypatch):
    monkeypatch.setattr(compaction, "_cache", OrderedDict())
    result = compaction.propose(CachedModel(["invalid"]), TOK, [[{"role": "user", "content": "Le bilan."}]])
    assert result["reason"] == "invalid" and not compaction._cache
    assert result["usage"]["cached_tokens"] == 2500
