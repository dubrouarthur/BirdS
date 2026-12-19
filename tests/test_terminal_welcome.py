"""Script the TTY only, without credentials, Docker, or a provider."""
import os
import unicodedata
from unittest.mock import Mock

import pytest

from birds import terminal_welcome as welcome

DEFAULT = "Qwen/Qwen4-35B-A3B:pearl-research"
PRIVATE = "not-for-display"


@pytest.fixture
def tty(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BIRD_API_KEY", PRIVATE)
    monkeypatch.setenv("HF_TOKEN", "another-local-fixture")
    monkeypatch.setattr(welcome.shutil, "get_terminal_size", lambda: os.terminal_size((48, 20)))

    def run(*lines, model=DEFAULT, files=None, doctor=None, validate=None, plain=True):
        source = iter(lines)

        def read(label):
            assert label == ("› " if plain else "[› ]")
            return next(source)

        monkeypatch.setattr("builtins.input", read)
        return welcome.prompt(plain=plain, model=model, attachments=[] if files is None else files,
                              doctor=doctor or Mock(return_value=0), validate=validate or Mock(return_value=None),
                              accent=lambda label, off: label if off else f"[{label}]")

    return run


def test_task_first_without_storage(tty, capsys, tmp_path):
    task = "Fix report.py and run the tests."
    assert tty("  " + task + "  ") == (task, DEFAULT, [])
    output = capsys.readouterr().out
    assert "Bird" in output.splitlines()[0] and DEFAULT in output.splitlines()[0]
    assert all(term in output for term in ("/help", "charges", "bird-output-", "provider"))
    assert not list(tmp_path.iterdir())
    assert task not in output and "\033" not in output


@pytest.mark.parametrize("line", ["", "   ", "/quit"])
def test_help_and_local_commands_can_cancel(tty, capsys, line):
    doctor = Mock(return_value=1)
    assert tty("/help", "/files", "/doctor", "/unknown", "/doctor private", "/add", line, doctor=doctor) is None
    doctor.assert_called_once_with()
    text = capsys.readouterr().out
    assert all(word in text for word in ("bird demo", "/quit", "/model", "/doctor", "/clear", "Unknown"))
    assert "private" not in text
    assert max(map(len, text.splitlines())) <= 48


def test_model_change_and_local_file_selection(tty, capsys):
    original = ["notes.txt"]
    model = "team/Qwen4-35B-A3B:fastest"
    task = "Summarize"
    result = tty("/files", "/clear", "/add data/May sales.csv", '/add "June sales.csv"', "/files",
                 "/model " + model, "/model", task, files=original, plain=False)
    assert original == ["notes.txt"]
    assert result == (task, model, ["data/May sales.csv", "June sales.csv"])
    text = capsys.readouterr().out
    assert "[Bird]" in text and text.count(model) == 2
    assert all(path in text for path in (*original, *result[2]))


@pytest.mark.parametrize("error", [ValueError, OSError])
def test_declined_paths_and_exceptions_are_private(tty, capsys, error):
    def validate(paths):
        if "declined.csv" in paths:
            raise error("diagnostic with " + PRIVATE)

    assert tty("/add ok.csv", "/add declined.csv", "/files", "Run", validate=validate) == ("Run", DEFAULT, ["ok.csv"])
    assert tty("/files", "Attempt", "/clear", "Retry", files=["declined.csv"], validate=validate) == (
        "Retry", DEFAULT, [])
    output = capsys.readouterr()
    assert "ok.csv" in output.out and "refused" in output.out
    assert not output.err and PRIVATE not in output.out and "declined.csv" not in output.out


def test_revalidate_selection_before_display_and_submit(tty, capsys):
    check = Mock(side_effect=[None, OSError(PRIVATE), ValueError(PRIVATE)])
    assert tty("/add changed.csv", "/files", "Run", "/quit", validate=check) is None
    text = capsys.readouterr().out
    assert check.call_count == 3 and "changed.csv" not in text and PRIVATE not in text


@pytest.mark.parametrize("invalid", [
    "../model", "org/name\033[31m", "bad id", "org/name:provider:extra", "url://server",
    "another-local-fixture", "org/" + PRIVATE, "hf_" + "Z" * 17,
])
def test_invalid_model_never_echoed_or_submitted(tty, capsys, invalid):
    assert tty("/model", "Task", "/model " + invalid, "/model team/name", "Retry", model=invalid) == (
        "Retry", "team/name", [])
    assert invalid not in capsys.readouterr().out


def test_refuse_possible_key_without_echo(tty, capsys):
    assert tty("/add " + PRIVATE, PRIVATE, "/files", "Run") == ("Run", DEFAULT, [])
    assert PRIVATE not in capsys.readouterr().out


def test_wide_names_fit_but_are_not_shortened_for_the_launcher(tty, capsys):
    name = "売上" * 30 + ".csv"
    model = "org/" + "a" * 64
    assert tty("/files", "/model", "Run", files=[name], model=model) == ("Run", model, [name])
    for line in capsys.readouterr().out.splitlines():
        assert sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in line) <= 48


@pytest.mark.parametrize("exc", [EOFError, KeyboardInterrupt])
def test_cancel_signals_propagate_to_launcher(monkeypatch, exc):
    monkeypatch.setattr("builtins.input", Mock(side_effect=exc))
    with pytest.raises(exc):
        welcome.prompt(plain=True, model=DEFAULT, attachments=[], doctor=Mock(), validate=Mock(),
                       accent=lambda label, plain: label)
