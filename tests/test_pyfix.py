"""Run → observe → fix (birds/harness/pyfix.py, run_python in birds/harness/tools/actions.py, docs/RUNNER.md): a
failed program comes back to the model located in its own code, with one hint grounded in what the harness knows and
the attempts left; the loop is bounded; the « Exécution » card keeps the history of the fix. Real tracebacks from a
real local Bird Runner; nothing here needs a network."""

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from birds.harness import Agent, FakeClient, pyfix
from birds.harness.config import Config, Context
from birds.harness.guard import ToolError
from birds.harness.tools.actions import run_python
from birds.web.widgets import build_widgets
from tests.test_runner import TOKEN, cfg_for, service  # noqa: F401 - the real runner service, started once

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import python_fix_eval as PFE  # noqa: E402

NOW = datetime(2026, 12, 10, 10, 0, tzinfo=ZoneInfo("Europe/Paris"))

RUNNER_TRACE = """Traceback (most recent call last):
  File ".bird_run.py", line 3, in <module>
    print(df.groupby('region')['montant'].sum())
  File "/usr/local/lib/python3.13/site-packages/pandas/core/frame.py", line 9183, in groupby
    return DataFrameGroupBy(
  File "/usr/local/lib/python3.13/site-packages/pandas/core/groupby/grouper.py", line 925, in get_grouper
    raise KeyError(gpr)
KeyError: 'region'"""
IMPORT_TRACE = """Traceback (most recent call last):
  File ".bird_run.py", line 2, in <module>
    import plotly.express as px
  File "<string>", line 5, in _watch
    m = _import(*a, **k)
ModuleNotFoundError: No module named 'plotly'"""
LOCAL_TRACE = """Traceback (most recent call last):
  File "<string>", line 2, in <module>
ZeroDivisionError: division by zero"""
CHAINED = """Traceback (most recent call last):
  File ".bird_run.py", line 1, in <module>
    x = int('a')
ValueError: invalid literal for int() with base 10: 'a'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File ".bird_run.py", line 4, in <module>
    print(y)
NameError: name 'y' is not defined"""
CODE5 = "import pandas as pd\ndf = pd.read_csv('ventes.csv')\nprint(df.groupby('region')['montant'].sum())\n"


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages},
                          ensure_ascii=False)  # fmt: skip


def py_call(code: str) -> str:
    return "<tool_call>\n" + json.dumps({"name": "run_python", "arguments": {"code": code}}) + "\n</tool_call>"


# ---------------------------------------------------------------- reading a failure


def test_a_syntax_error_is_found_without_running_anything():
    d = pyfix.preflight("total = sum([1, 2]\nprint(total)")
    assert d.kind == "syntax" and d.line == 1 and "never closed" in d.message and "Close" in d.hint
    assert pyfix.preflight("for i in range(3):\nprint(i)").error == "IndentationError"
    assert "parentheses" in pyfix.preflight("print 'x'").hint
    assert pyfix.preflight("print('ok')") is None
    assert pyfix.preflight("x = '\x00'") is None or pyfix.preflight("x = 1\x00").kind == "syntax"
    # compile only: a program that would do harm is never executed here
    assert pyfix.preflight("import os\nos.remove('/nonexistent/bird')") is None


def test_the_line_is_the_program_s_own_never_the_runner_s_launcher():
    d = pyfix.diagnose(CODE5, RUNNER_TRACE)
    assert (d.error, d.line, d.where, d.kind) == ("KeyError", 3, "pandas", "key")
    assert d.context[-1] == (3, "print(df.groupby('region')['montant'].sum())")
    d = pyfix.diagnose("x = 1\nimport plotly.express as px\n", IMPORT_TRACE)  # the launcher's « <string> » frame
    assert d.line == 2 and d.kind == "import" and "plotly" in d.hint and "matplotlib" in d.hint
    assert pyfix.diagnose("a = 1\nprint(1 / 0)", LOCAL_TRACE).line == 2  # the local mode runs it as « <string> »
    d = pyfix.diagnose("x = int('a')\n\n\nprint(y)", CHAINED)  # the last exception is the one that stopped it
    assert (d.error, d.line) == ("NameError", 4)
    assert pyfix.diagnose("print(1)", "", exit_code=0) is None


def test_hints_come_from_facts_the_harness_holds(tmp_path):
    f = tmp_path / "ventes.csv"
    f.write_text("Région;Mois;Montant\nNord;janvier;1200\n", encoding="utf-8")
    d = pyfix.diagnose(CODE5, RUNNER_TRACE, files={"ventes.csv": f})
    assert "Région, Mois, Montant" in d.hint and "sep=';'" in d.hint
    d = pyfix.diagnose("open('/mnt/data/x.csv')", 'Traceback (most recent call last):\n  File ".bird_run.py", line 1,'
                       " in <module>\nFileNotFoundError: [Errno 2] No such file or directory: '/mnt/data/x.csv'",
                       files={"ventes.csv": f})  # fmt: skip
    assert d.kind == "file" and "ventes.csv" in d.hint
    no = pyfix.diagnose("open('x.csv')", 'Traceback (most recent call last):\n  File ".bird_run.py", line 1, in '
                        "<module>\nFileNotFoundError: [Errno 2] No such file or directory: 'x.csv'")  # fmt: skip
    assert "No file was given" in no.hint
    alias = pyfix.diagnose("df = pd.DataFrame()", 'Traceback (most recent call last):\n  File ".bird_run.py", line 1,'
                           " in <module>\nNameError: name 'pd' is not defined. Did you mean: 'id'?")  # fmt: skip
    assert "import pandas as pd" in alias.hint  # never Python's guess « id »
    gone = pyfix.diagnose("print(t)", 'Traceback (most recent call last):\n  File ".bird_run.py", line 1, in '
                          "<module>\nNameError: name 't' is not defined")  # fmt: skip
    assert "NEW Python process" in gone.hint
    comma = pyfix.diagnose("float('12,5')", 'Traceback (most recent call last):\n  File ".bird_run.py", line 1, in '
                           "<module>\nValueError: could not convert string to float: '12,5'")  # fmt: skip
    assert "decimal comma" in comma.hint
    net = pyfix.diagnose("import urllib.request", 'Traceback (most recent call last):\n  File ".bird_run.py", line 1,'
                         " in <module>\nurllib.error.URLError: <urlopen error [Errno -3] Temporary failure in name "
                         "resolution>")  # fmt: skip
    assert net.kind == "network" and net.error == "URLError" and "no network" in net.hint
    moved = pyfix.diagnose("df.append(x)", 'Traceback (most recent call last):\n  File ".bird_run.py", line 1, in '
                           "<module>\nAttributeError: 'DataFrame' object has no attribute 'append'")  # fmt: skip
    assert "pd.concat" in moved.hint
    assert pyfix.diagnose("", "", exit_code=-9).kind == "memory"
    assert pyfix.diagnose("", "", timed_out=True, wall=30).kind == "timeout"


def test_the_feedback_counts_the_attempts_and_says_when_to_stop():
    d = pyfix.preflight("print(")
    first = pyfix.failure_text(d, 1)
    assert "[error] SyntaxError at line 1" in first and "Attempt 1 of 3" in first and "WHOLE corrected" in first
    last = pyfix.failure_text(d, pyfix.MAX_FAILURES)
    assert "do NOT run it again" in last and "never claim a result" in last
    text = pyfix.result_text("12\n", RUNNER_TRACE, 1, pyfix.diagnose(CODE5, RUNNER_TRACE), 1)
    assert text.startswith("12\n[exit code 1]") and "site-packages" not in text  # the located error replaces it
    other = pyfix.result_text("", 'File "/usr/lib/python3.13/site-packages/x.py", line 1\nweird', 2,
                              pyfix.diagnose("", "weird", exit_code=2), 1)  # fmt: skip
    assert "/usr/lib" not in other and "weird" in other


def test_what_a_fix_changed_is_computed_from_the_two_programs():
    c = pyfix.changes("a = 1\nprint(b)\n", "a = 1\nb = 2\nprint(b)\n")
    assert c["lines"] == [2] and "+b = 2" in c["diff"] and not c["cut"]


def test_the_card_trace_is_the_programs_own():
    t = pyfix.short_paths(IMPORT_TRACE + "\n" + RUNNER_TRACE)
    assert "_watch" not in t and "<string>" not in t and 'File ".bird_run.py", line 2' in t
    assert 'File "site-packages/pandas/core/frame.py"' in t and "/usr/local" not in t


# ---------------------------------------------------------------- run_python on a real runner


def ctx_for(url, tmp_path, salt):
    return Context(config=cfg_for(url, tmp_path, cache_salt=salt), http=None)


def test_a_failed_run_comes_back_located_and_the_card_keeps_the_fix(service, tmp_path):  # noqa: F811
    url, _ = service
    ctx = ctx_for(url, tmp_path, "pyfix-1")
    text = run_python({"code": "total = sum(ventes)\nprint(total)"}, ctx)
    assert "[error] NameError at line 1" in text and "NEW Python process" in text and "Attempt 1 of 3" in text
    card = ctx.step_info["widget"]
    assert card["diag"] == {"kind": "name", "error": "NameError", "message": "name 'ventes' is not defined", "line": 1}
    assert card["attempt"] == 1 and card["fails"] == 1 and "fix" not in card
    ctx.step_info = None
    text = run_python({"code": "ventes = [1, 2]\ntotal = sum(ventes)\nprint(total)"}, ctx)
    assert text.startswith("3") and "corrected program ran after 1 failed attempt" in text
    card = ctx.step_info["widget"]
    assert card["attempt"] == 2 and "diag" not in card and card["fix"]["after"]["error"] == "NameError"
    assert card["fix"]["lines"] == [1] and "+ventes = [1, 2]" in card["fix"]["diff"]


def test_a_syntax_error_never_reaches_the_runner(service, tmp_path, monkeypatch):  # noqa: F811
    url, _ = service
    from birds.harness import runner

    sent = []
    monkeypatch.setattr(runner, "execute", lambda *a, **k: sent.append(a) or {})
    ctx = ctx_for(url, tmp_path, "pyfix-2")
    text = run_python({"code": "for i in range(3)\n    print(i)"}, ctx)
    assert not sent and text.startswith("Not run: the program does not compile.") and "line 1" in text
    card = ctx.step_info["widget"]
    assert card["checked"] == "syntax" and card["exit_code"] == 1 and "SyntaxError" in card["stderr"]


def test_the_loop_is_bounded(service, tmp_path):  # noqa: F811
    url, _ = service
    ctx = ctx_for(url, tmp_path, "pyfix-3")
    for n in range(1, pyfix.MAX_FAILURES + 1):
        text = run_python({"code": f"raise ValueError('essai {n}')"}, ctx)
        assert f"Attempt {n} of {pyfix.MAX_FAILURES}" in text
        assert "fix" not in ctx.step_info["widget"]  # a new attempt that fails again is not « corrigé »
    assert "do NOT run it again" in text
    with pytest.raises(ToolError, match="will not run again"):
        run_python({"code": "print('encore')"}, ctx)


def test_a_timeout_is_a_failure_with_its_hint(service, tmp_path):  # noqa: F811
    url, _ = service
    ctx = Context(config=cfg_for(url, tmp_path, cache_salt="pyfix-4", python_wall_s=2), http=None)
    with pytest.raises(ToolError) as e:
        run_python({"code": "while True:\n    pass"}, ctx)
    assert "ran longer" in str(e.value) and "faster" in str(e.value) and ctx._py_failures == 1


def test_the_local_mode_reads_its_failures_too(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None, allow_python=True), http=None)
    text = run_python({"code": "x = [1]\nprint(x[3])"}, ctx)
    assert "[error] IndexError at line 2" in text and "Attempt 1 of 3" in text


# ---------------------------------------------------------------- the whole turn: run, observe, fix, answer


def test_bird_fixes_its_program_from_the_real_error(service, tmp_path):  # noqa: F811
    url, _ = service
    (tmp_path / "pieces-jointes").mkdir()
    (tmp_path / "pieces-jointes" / "ventes.csv").write_text(PFE.VENTES, encoding="utf-8")
    first = "import pandas as pd\ndf = pd.read_csv('ventes.csv')\nprint(df.groupby('region')['montant'].sum())"
    fixed = "import pandas as pd\ndf = pd.read_csv('ventes.csv', sep=';')\nprint(df.groupby('Région')['Montant'].sum())"
    cfg = cfg_for(url, tmp_path, cache_salt="pyfix-5", max_steps=2)  # the fix gets its generation all the same
    a = Agent(FakeClient([py_call(first), py_call(fixed), "Le Nord totalise 2 550 €, le Sud 1 990 €."]), Tok(), cfg,
              search=None)  # fmt: skip
    run = a.run("en Python, total des montants par région\n\n[Fichier joint : pieces-jointes/ventes.csv]",
                request_text="en Python, total des montants par région", attached=True, lang="fr")  # fmt: skip
    assert [s.tool for s in run.steps] == ["run_python", "run_python"] and run.stop_reason == "answer"
    seen = json.loads(a.llm.prompts[1])["messages"][-1]["content"]
    assert "KeyError at line 3" in seen and "Région, Mois, Montant" in seen and "sep=';'" in seen
    assert "2550" in json.loads(a.llm.prompts[2])["messages"][-1]["content"]
    cards = [w for w in build_widgets(run.steps, "x", "fr", NOW, b"secret") if w["type"] == "terminal"]
    assert [c["attempt"] for c in cards] == [1, 2] and cards[0]["diag"]["error"] == "KeyError"
    assert 'File "site-packages/pandas/' in cards[0]["stderr"] and 'File "/' not in cards[0]["stderr"]
    assert cards[1]["exit_code"] == 0 and cards[1]["fix"]["after"]["line"] == 3 and cards[1]["fix"]["lines"] == [2, 3]


def test_the_offline_measure_holds(service, monkeypatch):  # noqa: F811
    url, _ = service
    monkeypatch.setattr(PFE, "TOKEN", TOKEN)
    s = PFE.summary(PFE.evaluate(url)["cases"])
    assert s["fix_valid"] == s["cases"] == len(PFE.CASES)
    assert s["after"]["complete"] == s["cases"] and s["after"]["round_trips"] < s["before"]["round_trips"]
