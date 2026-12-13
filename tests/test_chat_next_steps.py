"""Follow-up choices never trigger a write or replay an unverified command."""
from types import SimpleNamespace

import pytest

from birds.web import atelier_plan, atelier_turn, canvas_work, settings


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_timeout_before_first_save_has_no_ready_to_send_or_fake_resume(lang):
    run = SimpleNamespace(report={"engine_failure": "timeout"}, answer="timeout")
    extra = {"new": True, "words": "Demande originale"}
    atelier_turn._finalize(run, [], None, None, extra, lang)
    retry, review = run.chips
    assert retry["prompt"] == extra["words"] and retry["kind"] == review["kind"] == "fill"
    assert review == atelier_plan.timeout_choices(lang)[1]
    run.report["atelier_recovery_pending"] = True
    atelier_turn._finalize(run, [], None, None, extra, lang)
    assert run.chips == []


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("office", [False, True])
def test_review_does_not_repeat_a_write(lang, office):
    items = atelier_plan.timeout_choices(lang, office=office)
    assert len(items) == 2 and len({i["label"] for i in items}) == 2
    assert all(c["kind"] == "fill" and 0 < len(c["prompt"]) <= 200 for c in items)
    assert ("document" in items[0]["prompt"] or "fichier disponible" in items[0]["prompt"]) == office
    assert ("Sans rien modifier" if lang == "fr" else "Without changing") in items[1]["prompt"]


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_failed_transport_never_implies_execution_or_repeats_a_command(lang):
    project = {"last_run": {"unverified": True, "command": "private example", "head": "abc"}}
    lines = canvas_work.verified_lines(project, "abc", lang, page=False)
    chips = canvas_work.chips(project, lang)
    assert ("indisponible" if lang == "fr" else "no result available") in " ".join(lines)
    assert "private example" not in repr([chips, lines])
    assert len(chips) == 1 and chips[0]["kind"] == "fill"


def test_default_request_keeps_time_for_final_delivery():
    limits = settings.Settings()
    assert 240 < limits.max_seconds and limits.max_seconds + limits.chat_overrun_seconds <= 275


def test_slow_admission_and_custom_budgets_leave_room_to_close_on_vercel():
    limits = settings.Settings.from_env({"VERCEL": "1"})
    assert limits.chat_deadline(100, 103) == 363
    assert limits.chat_deadline(100, 150) + limits.chat_overrun_seconds == 385
    custom = settings.Settings.from_env({"VERCEL": "1", "BIRD_MAX_SECONDS": "450"})
    assert custom.chat_deadline(100, 102) + custom.chat_overrun_seconds == 385
    own = settings.Settings.from_env({"BIRD_MAX_SECONDS": "450"})
    assert own.chat_deadline(100, 150) == 600
