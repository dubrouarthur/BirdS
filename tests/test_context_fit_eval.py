"""Offline context comparison. No external tokenizer package, credentials or model server required."""

import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from birds.harness import models
from scripts import context_fit_eval as bench


@pytest.mark.parametrize(("name", "spec"), [("full", models.BIRD_35B), ("fast", models.BIRD_35B_FAST)])
def test_fit_uses_the_selected_model_and_its_own_context_variable(name, spec, monkeypatch):
    # The benchmark must not inherit either endpoint's actual settings.
    monkeypatch.setenv(spec.env_context, "65536")
    monkeypatch.setenv(spec.env_base, "https://ignored.invalid")
    configured = bench.backend(32768, name)
    baseline = bench.backend(None, name)
    assert configured.model_key == baseline.model_key == spec.key
    assert configured.llm.model_spec.key == spec.key
    assert configured.served_context == configured.llm.context_limit == 32768
    assert baseline.served_context is None
    assert baseline.history_tokens == spec.history_tokens
    assert (configured.history_tokens, configured.msg_cap_tokens) == models.fit_history(
        spec, 32768, configured.system_tokens
    )


@pytest.mark.parametrize(("options", "profiles"), [
    ([], ["fast"]), (["--profile", "full"], ["full"]), (["--profile", "both"], ["fast", "full"]),
])
def test_cli_replays_the_same_requests_with_independent_counters(options, profiles, tmp_path, monkeypatch, capsys):
    def offline(*args, **kwargs):
        pytest.fail("unexpected network call")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline)
    seen = []
    handle = bench.Fake.__call__

    def observe(fake, request):
        body = json.loads(request.content)
        assert "authorization" not in request.headers
        seen.append((body["model"], body["prompt"]))
        return handle(fake, request)

    monkeypatch.setattr(bench.Fake, "__call__", observe)
    # Use the real preparation and HTTP client, with deterministic local counts in place of a large vocabulary.
    toy = SimpleNamespace(encode=lambda s: SimpleNamespace(ids=range(1 + len(s) // 3)))
    tokenizer = SimpleNamespace(from_file=lambda _: toy)
    monkeypatch.setitem(sys.modules, "tokenizers", SimpleNamespace(Tokenizer=tokenizer))
    monkeypatch.setattr(bench, "conversations", lambda _: [
        {"lang": "fr", "turns": [{"user": "Exemple hors ligne", "assistant": "Réponse"}], "probes": ["Suite ?"]},
    ])
    report = tmp_path / "context.json"
    assert bench.main([*options, "--context", "160000", "--sets", "as-is", "--arms", "after",
                       "--tokenizer", __file__, "--json", str(report)]) == 0
    rows = json.loads(report.read_text(encoding="utf-8"))
    assert [json.loads(line) for line in capsys.readouterr().out.splitlines()] == rows
    assert [row["profile"] for row in rows] == profiles
    assert [model for model, _ in seen] == [bench.PROFILES[p].served for p in profiles for _ in range(2)]
    for row in rows:
        assert row["model"] == bench.PROFILES[row["profile"]].key
        assert row["served_context"] == row["context_limit"] == 160000
        assert row["turns"] == row["requests"] == row["answered"] == row["granted_full"] == 2
        assert row["refused"] == row["context_full"] == 0
    assert all("Exemple hors ligne" in prompt for _, prompt in seen)
    assert "Exemple hors ligne" not in report.read_text(encoding="utf-8")


@pytest.mark.parametrize("options", [["--profile", "invalid"], ["--context", "1000"], ["--every", "0"]])
def test_invalid_profile_or_sample_parameters_are_rejected(options):
    with pytest.raises(SystemExit) as exc:
        bench.main(options)
    assert exc.value.code == 2
