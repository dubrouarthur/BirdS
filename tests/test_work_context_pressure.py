"""Work-loop compaction on oversized project overviews and smaller-than-advertised providers."""

import json

import pytest

from birds.canvas import turn, work
from birds.harness.llm import EndpointError
from birds.web import canvas_work
from tests.test_work_new_project import Ctx, Req, agent_for, plan, store  # noqa: F401
from tests.test_work_qwen import Model, Tok, _no_background, call, loop_for, one_result_per_call, project, results  # noqa: F401

ASK = "Crée un site accessible. " + "Conserve la palette. " * 390 + "Ne supprime jamais les données du client."


@pytest.mark.parametrize("create", [True, False])
def test_canvas_handoff_distinguishes_the_complete_request_from_the_project(create, store, tmp_path, monkeypatch):  # noqa: F811
    token, repo = store.new("Carte", {"kind": "zip"})
    repo.commit({"index.html": b"<h1>Carte originale</h1>"}, "Import")
    request = Req()
    request.canvas = {"project": {"id": token, "head": repo.ref()}}
    if create:
        monkeypatch.setattr(canvas_work, "_target_repo", lambda *a: (token, True))
        route, p = canvas_work.run_new, plan()
    else:
        doc = {"kind": "code", "code": {"files": [{"name": "index.html", "text": "<h1>Carte originale</h1>"}]}}
        route, p = canvas_work.run_work, turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base=doc, version=1)
    monkeypatch.setattr(canvas_work, "_page_prompt", lambda *a, **k: "")

    def pressure(loop, ctx, lg, messages):
        body = messages[-1]["content"]
        assert ASK in body and "Carte originale" in body
        messages[-1]["content"] += " " * 30000
        loop.agent.cfg.context_tokens = 11000
        loop.agent.cfg.max_tokens = 2000
        loop.agent.tok = Tok()
        loop.agent.llm = llm = Model(["</think>Lu."], window=11000)
        run = loop.run(messages)
        assert run.stop_reason == "answer"
        assert run.messages[1]["content"].endswith(ASK + work.REQUEST_CUT)
        assert len(llm.seen) == 1 and ASK in llm.seen[0]["prompt"] and "Carte originale" not in llm.seen[0]["prompt"]
        assert "index.html" not in loop.project["seen"]
        return run

    monkeypatch.setattr(canvas_work, "_run_loop", pressure)
    route(agent_for(tmp_path, []), p, request, Ctx(), user_sent=ASK, words=ASK, system=None,
          history=[], lang="fr")


def test_unknown_request_boundary_never_cuts_a_users_last_instructions(project, tmp_path):  # noqa: F811
    repo_store, token, _ = project
    loop, messages, llm = loop_for(repo_store, token, [call("project_read", path="js/data.js"), "Lu."], tmp_path,
                                    window=8000, max_tokens=2000, ask=ASK)
    run = loop.run(messages)
    assert run.report["work"]["compactions"]
    assert run.messages[1]["content"] == ASK
    assert all(ASK in g["prompt"] and g["tokens"] + g["max_tokens"] <= 8000 for g in llm.seen)
    assert run.stop_reason == "answer"


def test_an_impossible_request_never_becomes_a_different_job(project, tmp_path):  # noqa: F811
    repo_store, token, _ = project
    ask = ASK * 4
    loop, messages, llm = loop_for(repo_store, token, ["Fait."], tmp_path, window=8000, max_tokens=2000,
                                    ask=ask + "\n\nOverview", extra={"ask_chars": len(ask)})
    run = loop.run(messages)
    assert run.stop_reason == "budget" and not llm.seen and not run.steps
    assert run.messages[1]["content"].startswith(ask)


def test_an_overview_cleared_before_the_first_call_does_not_count_as_read(project, tmp_path):  # noqa: F811
    repo_store, token, repo = project
    ask = "Ne supprime aucun fichier."
    body = ask + "\n\n" + canvas_work._overview(repo, "fr", []) + " " * 26000
    loop, messages, llm = loop_for(repo_store, token, ["Lu."], tmp_path, window=8000, max_tokens=2000,
                                    ask=body, extra={"ask_chars": len(ask)})
    run = loop.run(messages)
    assert run.stop_reason == "answer" and len(llm.seen) == 1
    assert ask in llm.seen[0]["prompt"] and "renderScore" not in llm.seen[0]["prompt"]
    assert "js/app.js" not in loop.project["seen"]


def test_measured_overflow_after_the_first_read_can_recover_and_resume(project, tmp_path):  # noqa: F811
    repo_store, token, _ = project
    limit = 3000

    def reject(prompt):
        used = len(prompt) // 3
        assert used > limit
        raise EndpointError("context_full", "too long", context=limit, input_tokens=used)

    def interrupted(prompt):
        raise EndpointError("timeout", "temporary")

    ask = "Lis la table. Aucune modification."
    read = call("project_read", path="js/data.js", from_line=1, to_line=159)
    loop, messages, llm = loop_for(repo_store, token, [read, reject, interrupted, "Lu."], tmp_path,
                                    ask=ask, max_tokens=2000)
    first = loop.run(messages)
    assert first.stop_reason == "continue" and first.shrunk == 1
    resumed = loop.run(resume=json.loads(json.dumps(first.state)))
    assert resumed.stop_reason == "answer" and resumed.answer == "Lu."
    assert len(llm.seen) == 4 and len(resumed.steps) == 1
    assert all(g["tokens"] + g["max_tokens"] <= limit for g in llm.seen[2:])
    assert resumed.messages[1]["content"] == ask and one_result_per_call(resumed.messages)
    result, = results(resumed)
    assert "value_0" in result and "value_158" in result and "characters cut" in result


@pytest.mark.parametrize("count", [2, 3])
def test_failed_handoff_summary_keeps_all_parallel_reads(project, tmp_path, count):  # noqa: F811
    repo_store, token, repo = project
    data = repo.files_at()["js/data.js"]
    names = ("value", "other", "third")[:count]
    repo.commit({f"js/{name}.js": data.replace(b"value_", name.encode() + b"_") for name in names}, "Import")
    calls = "\n".join(call("project_read", path=f"js/{name}.js", from_line=1, to_line=159) for name in names)

    def missing_summary(prompt):
        return "" if "400 mots" in prompt else "Lu."

    loop, messages, llm = loop_for(repo_store, token, [calls, missing_summary, "Lu."], tmp_path,
                                    window=8000, max_tokens=2000)
    run = loop.run(messages)
    assert run.stop_reason == "answer" and run.report["work"]["compactions"] == 1
    assert len(run.steps) == count and one_result_per_call(run.messages)
    assert "Pas de résumé" in llm.seen[-1]["prompt"]
    assert all(g["tokens"] + g["max_tokens"] <= 8000 for g in llm.seen)
    assert len(results(run)) == count
    for name, result in zip(names, results(run), strict=True):
        assert f"{name}_0" in result and f"{name}_158" in result and "characters cut" in result


def test_numbered_file_restoration_counts_the_actual_text_before_marking_it_seen(project, tmp_path):  # noqa: F811
    repo_store, token, repo = project
    path = "js/dense.js"
    repo.commit({path: b";\n" * 550}, "Import")
    loop, _, _ = loop_for(repo_store, token, [], tmp_path)
    assert loop.live["reread"](path, 1200) is None
    assert path not in loop.project["seen"]
    assert "550" in loop.live["reread"](path, 6000)
    assert path in loop.project["seen"]


def test_reusing_a_handoff_does_not_make_an_old_summary_permanent(project, tmp_path):  # noqa: F811
    repo_store, token, repo = project
    repo.commit({**repo.files_at(), "js/next.js": repo.files_at()["js/data.js"]}, "Import")
    pairs = iter("\n".join(call("project_read", path=p, from_line=i, to_line=145 + i)
                           for p in ("js/data.js", "js/next.js")) for i in range(1, 8))
    summaries = []

    def step(prompt):
        if "400 mots" in prompt[-3000:]:
            summaries.append(len(summaries) + 1)
            return f"Mémo {len(summaries)}. Les deux fichiers sont présents. Vérifier leurs valeurs et les comparer avant de conclure."
        return next(pairs, "Lu.")

    loop, messages, llm = loop_for(repo_store, token, [step] * 20, tmp_path, window=8000, max_tokens=2000)
    run = loop.run(messages)
    assert run.stop_reason == "answer" and len(run.steps) == 14
    assert run.report["work"]["compactions"] == 7
    assert len(summaries) == 3  # generations 1, 4 and 7, with two bounded reuses after each
    assert "Mémo 3." in llm.seen[-1]["prompt"] and "Mémo 1." not in llm.seen[-1]["prompt"]
    assert all(g["tokens"] + g["max_tokens"] <= 8000 for g in llm.seen)


def test_retry_for_missing_file_remembers_the_measured_window(project, tmp_path):  # noqa: F811
    repo_store, token, _ = project

    def reject(prompt):
        raise EndpointError("context_full", "too long", context=3000, input_tokens=len(prompt) // 3)

    read = call("project_read", path="js/data.js", from_line=1, to_line=159)
    loop, messages, llm = loop_for(repo_store, token, [read, reject, "Lu.", "", "Suite."], tmp_path,
                                    max_tokens=2000, extra={"turn_at": 1})
    first = loop.run(messages)
    split = len(llm.seen)
    assert first.stop_reason == "answer" and first.shrunk == 1
    second = canvas_work._reask(first, loop, "new", "fr")
    assert second.stop_reason == "answer" and len(second.steps) == 1
    assert llm.seen[split:] and all(g["tokens"] + g["max_tokens"] <= 3000 for g in llm.seen[split:])
