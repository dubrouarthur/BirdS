"""The ``run_command`` tool (birds/harness/tools/actions.py, docs/RUNNER.md): Bird works in the console of its remote
computer. Offered only with Bird Runner, and only on a turn that calls for it (the person's words, or a program Bird
already ran this turn); a whole turn through a real local runner, command by command, in one working folder."""

import json
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from birds import console_schemas
from birds.harness import Agent, Config, FakeClient, guard, turnchecks
from birds.harness.config import Context
from birds.harness.tools import TOOLS, actions
from birds.tools import BIRD_TOOL_NAMES, EXTRA_TOOL_NAMES, PRODUCT_TOOL_NAMES
from birds.web.widgets import build_widgets
from tests.test_runner import TOKEN, cfg_for, service  # noqa: F401 - the real runner service, started once

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_console as BC  # noqa: E402

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Europe/Paris"))


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages},
                          ensure_ascii=False)  # fmt: skip


def agent(cfg, outputs):
    return Agent(FakeClient(outputs), Tok(), cfg, search=None)


def call(command):
    return '<tool_call>\n' + json.dumps({"name": "run_command", "arguments": {"command": command}}) + '\n</tool_call>'


def test_the_tool_is_declared_like_the_other_tools_of_the_remote_computer():
    assert "run_command" in EXTRA_TOOL_NAMES and "run_command" in PRODUCT_TOOL_NAMES and "run_command" in TOOLS
    assert "run_command" not in BIRD_TOOL_NAMES  # the trained block is unchanged
    assert "run_command" in guard.SIDE_EFFECT_TOOLS and "run_command" in guard.EXTERNAL_TOOLS
    assert guard.needs_approval("run_command", {"command": "ls"}, "liste les fichiers")  # after a page that gave orders
    _, err = guard.validate_args("run_command", json.loads(console_schemas.CONSOLE_EXAMPLES["run_command"]),
                                 PRODUCT_TOOL_NAMES)  # fmt: skip
    assert err is None
    _, err = guard.validate_args("run_command", {}, PRODUCT_TOOL_NAMES)
    assert err and "command" in err


@pytest.mark.parametrize("words", BC.CONSOLE_YES)
def test_the_hint_offers_the_console(words):
    assert turnchecks.console_wanted(words)


@pytest.mark.parametrize("words", BC.CONSOLE_NO)
def test_the_hint_stays_silent(words):
    assert not turnchecks.console_wanted(words)


def test_offered_only_with_the_remote_computer_and_on_a_turn_that_calls_for_it(tmp_path):
    with_runner = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    a = agent(Config(workspace=tmp_path, audit_file=None, allow_python=True), ["ok"])  # Python on this machine only
    a.run("exécute la commande ls -la")
    assert "run_command" not in a._allowed() and "run_command" not in json.loads(a.llm.prompts[0])["tools"]
    a = agent(with_runner, ["Bonjour."])
    a.run("Écris un mail de relance à Paul")  # an ordinary turn: the trained tools only
    tools = json.loads(a.llm.prompts[0])["tools"]
    assert "run_command" in a._allowed() and tools == [n for n in BIRD_TOOL_NAMES if n in tools]
    a = agent(with_runner, ["grep cherche un motif dans un texte."])
    a.run("comment utiliser grep ?")  # a question about a command: nothing to run
    assert "run_command" not in json.loads(a.llm.prompts[0])["tools"]
    a = agent(with_runner, ["ok"])
    a.run("exécute la commande ls -la")
    assert "run_command" in json.loads(a.llm.prompts[0])["tools"]
    no_python = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN,
                       allowed_tools=[t for t in with_runner.allowed_tools if t != "run_python"])  # fmt: skip
    assert "run_command" not in agent(no_python, ["ok"])._allowed()


def test_bird_works_in_its_console_command_after_command(service, tmp_path):  # noqa: F811
    url, _ = service
    (tmp_path / "pieces-jointes").mkdir()
    with zipfile.ZipFile(tmp_path / "pieces-jointes" / "releves.zip", "w") as z:
        z.writestr("janvier.csv", "jour,montant\n1,10\n2,20\n")
        z.writestr("fevrier.csv", "jour,montant\n1,5\n")
    a = agent(cfg_for(url, tmp_path, cache_salt="console-1"), [
        call("unzip -o releves.zip && ls"),
        call("wc -l *.csv | tail -1 > total.txt && cat total.txt"),
        "L'archive contient deux relevés, 5 lignes en tout.",
    ])  # fmt: skip
    run = a.run("dézippe cette archive et compte les lignes\n\n[Fichier joint : pieces-jointes/releves.zip]",
                request_text="dézippe cette archive et compte les lignes", attached=True, lang="fr")  # fmt: skip
    assert [s.tool for s in run.steps] == ["run_command", "run_command"] and not any(s.error for s in run.steps)
    first = json.loads(a.llm.prompts[1])["messages"][-1]["content"]
    assert "janvier.csv" in first and "fevrier.csv" in first and "releves.zip" in first
    second = json.loads(a.llm.prompts[2])["messages"][-1]["content"]
    assert "5 total" in second  # the second command found what the first one left in the working folder
    assert "bird_out/runner/total.txt" in run.files and run.answer.startswith("L'archive contient")
    cards = [w for w in build_widgets(run.steps, "x", "fr", NOW, b"secret") if w["type"] == "terminal"]
    assert [c["lang"] for c in cards] == ["sh", "sh"] and cards[0]["code"] == "unzip -o releves.zip && ls"
    assert cards[1]["exit_code"] == 0 and "total.txt" in cards[1]["downloads"]


def test_scratch_files_survive_python_and_shell_without_becoming_deliveries(service, tmp_path):  # noqa: F811
    url, _ = service
    ctx = Context(config=cfg_for(url, tmp_path, cache_salt="console-scratch"), http=None)
    first = actions.run_command({"command": "printf source > draft.txt; printf /tmp/draft.txt"}, ctx)
    assert "./work/" in first and "/tmp" in first
    draft = "bird_out/runner/draft.txt"
    assert ctx.files == [draft]
    actions.run_command({"command": "mkdir work && mv draft.txt work/draft.txt"}, ctx)
    assert not ctx.files and not ctx._runner_made and (tmp_path / draft).read_text() == "source"
    actions.run_python({"code": "open('work/page.txt','w').write(open('work/draft.txt').read().upper())"}, ctx)
    actions.run_command({"command": "cat work/page.txt > final.txt"}, ctx)
    assert ctx.files == ["bird_out/runner/final.txt"] and (tmp_path / ctx.files[0]).read_text() == "SOURCE"


def test_late_writer_output_reaches_console_without_overwriting_existing_files(service, tmp_path):  # noqa: F811
    url, _ = service
    ctx = Context(config=cfg_for(url, tmp_path, cache_salt="console-late"), http=None)
    actions.run_command({"command": "printf remote > existing.txt"}, ctx)
    for name in ("late.txt", "existing.txt"):
        rel = "bird_out/" + name
        (tmp_path / rel).write_text("local")
        ctx.files.append(rel)
    second = actions.run_command({"command": "cat late.txt existing.txt"}, ctx)
    assert second.startswith("localremote") and "available in the working folder: late.txt" in second
    actions.run_command({"command": "printf edited > late.txt"}, ctx)
    assert actions.run_command({"command": "cat late.txt"}, ctx).startswith("edited")
    assert (tmp_path / "bird_out/late.txt").read_text() == "local"


def test_ambiguous_runner_listing_never_retires_a_previous_download(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path), http=None)
    ctx.files = ["bird_out/runner/draft.txt"]
    ctx._runner_made = ["draft.txt"]
    moved = [{"name": "work/draft.txt", "changed": True, "bytes": 6}]
    actions._runner_back(ctx.config, ctx, "test", [], complete=False)
    actions._runner_back(ctx.config, ctx, "test", [])  # a session could have expired
    actions._runner_back(ctx.config, ctx, "test", moved, failed=True)
    actions._runner_back(ctx.config, ctx, "test", moved + [{"name": f"{i}.txt"} for i in range(50)])
    assert ctx.files == ["bird_out/runner/draft.txt"] and ctx._runner_made == ["draft.txt"]


def test_greek_filenames_never_mask_each_other_or_a_real_fallback_name(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path), http=None)
    for name in ("Μέρος.pdf", "Νόμος.pdf", "fichier.pdf"):
        (tmp_path / name).write_text(name)
    files = actions.conversation_files(ctx)
    assert set(files) == {"fichier.pdf", "fichier-2.pdf", "fichier-3.pdf"}
    assert files["fichier.pdf"].name == "fichier.pdf"
    assert {f.name for f in files.values()} == {"Μέρος.pdf", "Νόμος.pdf", "fichier.pdf"}


def test_a_failing_command_is_a_result_bird_can_act_on(service, tmp_path):  # noqa: F811
    url, _ = service
    a = agent(cfg_for(url, tmp_path, cache_salt="console-2"), [
        call("cat absent.txt"),
        "Ce fichier n'existe pas dans le dossier de travail.",
    ])  # fmt: skip
    run = a.run("dans ta console, affiche absent.txt")
    step = run.steps[0]
    result = json.loads(a.llm.prompts[1])["messages"][-1]["content"]
    assert step.tool == "run_command" and "[exit code 1]" in result and "absent.txt" in result
    card = build_widgets(run.steps, "x", "fr", NOW, b"secret")[0]
    assert card["type"] == "terminal" and card["exit_code"] == 1 and card["lang"] == "sh"
    a = agent(cfg_for(url, tmp_path, cache_salt="console-5"), [call("cat absent.txt; echo fini"), "Le fichier manque."])
    a.run("dans ta console, affiche absent.txt")  # exit code 0, yet the command complained: the model is told
    result = json.loads(a.llm.prompts[1])["messages"][-1]["content"]
    assert "fini" in result and "[stderr]" in result and "absent.txt" in result and "[exit code" not in result
    a = agent(cfg_for(url, tmp_path, cache_salt="console-3"), [call("   "), "Je n'ai rien à lancer."])
    run = a.run("ouvre ta console")
    assert run.steps and (run.steps[0].error or run.steps[0].decision == "rejected")


def test_after_a_program_bird_may_go_on_in_the_console(service, tmp_path):  # noqa: F811
    url, _ = service
    a = agent(cfg_for(url, tmp_path, cache_salt="console-4"), [
        '<tool_call>\n{"name": "run_python", "arguments": {"code": "open(\'notes.txt\', \'w\').write(\'a\\\\nb\\\\n\')"}}\n</tool_call>',
        call("wc -l notes.txt"),
        "Le fichier compte 2 lignes.",
    ])  # fmt: skip
    run = a.run("écris en Python un fichier notes.txt de deux lignes et vérifie-le")
    first, second = (json.loads(p)["tools"] for p in a.llm.prompts[:2])
    assert "run_command" not in first and "run_python" in first  # the words did not ask for the console
    assert "run_command" in second  # Bird ran a program: the console is there for the rest of the turn
    assert [s.tool for s in run.steps] == ["run_python", "run_command"] and not run.steps[1].error
    assert "2 notes.txt" in json.loads(a.llm.prompts[2])["messages"][-1]["content"]


def test_a_turn_another_tool_answers_keeps_the_console_out(tmp_path):
    assert turnchecks.native_first("get_weather", False, False, False, "météo à Lyon")
    assert not turnchecks.native_first("get_weather", False, False, False, "météo à Lyon, et lance `ls` dans ta console")


def test_the_tool_text_says_when_it_is_on():
    from types import SimpleNamespace

    from birds.web.server import tools_info
    from birds.web.settings import Settings

    def state(settings, backend):
        return next(t for t in tools_info(settings, backend)["tools"] if t["name"] == "run_command")

    on = Settings(runner_url="https://r.example", runner_token=TOKEN)
    live = SimpleNamespace(tools=["read_file"], search_info=None, kind="harness")
    got = state(on, live)
    assert got["state"] == "on" and "console" in got["fr"] and "console" in got["en"]
    assert state(Settings(), live)["state"] == "off" and "Désactivé" in state(Settings(), live)["fr"]


def test_console_commands_do_not_use_the_turn_s_actions_up(service, tmp_path):  # noqa: F811
    url, _ = service
    cfg = cfg_for(url, tmp_path, cache_salt="console-6", max_side_effects=2, max_console_commands=3, max_steps=10)
    a = agent(cfg, [*(call(f"echo {i}") for i in range(6)), "Voilà."])
    run = a.run("dans ta console, lance six commandes echo")
    done = [s.decision for s in run.steps if s.tool == "run_command"]
    # three free commands, then two counted like any action, then the cap
    assert done[:5] == ["allow"] * 5 and done[5] == "denied_cap"


def test_the_router_may_choose_the_console(tmp_path, monkeypatch):
    """The catalogue entry: the model's routing decision puts run_command on the table, without the words' hint."""
    from birds.harness import catalog, router

    with_runner = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    a = agent(with_runner, ["ok"])
    assert "console" in router.available_names(with_runner, a)
    assert "- console(" in catalog.text("fr", router.available_names(with_runner, a))
    plain = agent(Config(workspace=tmp_path, audit_file=None), ["ok"])
    assert "console" not in router.available_names(plain.cfg, plain)  # no remote computer: not in the catalogue
    words = "donne-moi la taille de chaque fichier du dossier"
    assert not turnchecks.console_wanted(words)  # the words' hint does not see it: the router's choice alone
    a.run(words)
    assert "run_command" not in json.loads(a.llm.prompts[0])["tools"]
    decision = router.Decision([router.Call("console", {})], "off", False, "model")
    monkeypatch.setattr(router, "plan_turn", lambda *a, **k: router.Plan(decision))
    a = agent(with_runner, ["ok"])
    a.run(words)
    assert "run_command" in json.loads(a.llm.prompts[0])["tools"]


def test_the_quick_actions_know_the_same_computer_files_as_the_harness():
    import re

    from birds.harness import runner

    js = (Path(__file__).resolve().parents[1] / "birds/web/static/quick-actions.js").read_text(encoding="utf-8")
    listed = re.search(r"COMPUTER_FILE = /\\\.\(([a-z0-9|]+)\)\$/i", js).group(1).split("|")
    assert sorted("." + e for e in listed) == sorted(runner.COMPUTER_FILES)


def test_later_turns_about_a_computer_file_keep_the_console_at_hand(tmp_path):
    with_runner = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    words = "et les tables de la base, il y en a combien ?"
    a = agent(with_runner, ["ok"])
    a.run(words)  # no such file in the conversation: an ordinary turn
    assert "run_command" not in json.loads(a.llm.prompts[0])["tools"]
    (tmp_path / "clients.sqlite").write_bytes(b"SQLite format 3\x00")
    a = agent(with_runner, ["ok"])
    a.run(words)
    assert "run_command" in json.loads(a.llm.prompts[0])["tools"]
    a = agent(with_runner, ["Bonjour."])
    a.run("Écris un mail de relance à Paul")  # the words do not point at it
    assert "run_command" not in json.loads(a.llm.prompts[0])["tools"]
