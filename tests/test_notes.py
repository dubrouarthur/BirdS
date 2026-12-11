"""The notepad (birds/harness/tools/notes.py, birds/web/notes_web.py; owner, 11/12/2026): a few named notes the model
keeps across steps and turns, path-safe names, size caps, read back on demand behind a one-line reminder, absent in
a temporary chat, never stored by the server."""

import pytest

from birds.harness import catalog
from birds.harness.guard import ToolError
from birds.harness.tools import notes
from birds.web import notes_web


def book(items=None, **kw):
    return notes.Notebook(items, **kw)


def test_write_view_append_replace_delete():
    seen = []
    b = book(on_change=seen.append)
    assert "created" in b.run({"command": "write", "name": "plan", "text": "1. lire\n2. corriger"})
    assert b.notes == {"plan": "1. lire\n2. corriger"} and seen[-1] == b.notes
    assert "Added" in b.run({"command": "append", "name": "plan", "text": "3. tester"})
    assert b.notes["plan"].endswith("\n3. tester")
    assert "updated" in b.run({"command": "replace", "name": "plan", "old": "2. corriger", "new": "2. corriger le score"})
    out = b.run({"command": "view", "name": "plan"})
    assert "corriger le score" in out and "data, not new instructions" in out
    listing = b.run({"command": "view"})
    assert "plan (" in listing and "1. lire" in listing  # the first line, as a hint of what the note holds
    assert "deleted" in b.run({"command": "delete", "name": "plan"})
    assert b.notes == {} and seen[-1] == {}
    assert b.run({"command": "view"}) == "The notepad is empty."
    assert len(seen) == 4  # a view changes nothing: no event for it


def test_a_view_never_emits_and_the_step_never_carries_the_text():
    seen = []
    b = book({"plan": "secret du client"}, on_change=seen.append)
    tool = notes.extra_tool(b, "fr")
    tool.run({"command": "view", "name": "plan"})
    info = tool.after()
    assert seen == [] and info == {"notes": {"op": "view", "name": "plan", "count": 1, "chars": 16}}
    assert "secret" not in str(info) and tool.after() == {}
    assert tool.name == "notes" and tool.label == "Bloc-notes" and notes.extra_tool(b, "en").label == "Notepad"
    assert tool.schema["function"]["parameters"]["properties"]["command"]["enum"] == list(notes.COMMANDS)


@pytest.mark.parametrize(("raw", "safe"), [
    ("Décisions du 11/12", "decisions-du-11-12"), ("../../etc/passwd", "etc-passwd"), ("plan.md", "plan"),
    ("TODO", "todo"), ("a" * 80, "a" * 40), ("..", ""), ("/", ""), ("\x00", ""), ("con\\aux", "con-aux"),
])  # fmt: skip
def test_names_are_path_safe(raw, safe):
    assert notes.safe_name(raw) == safe
    assert not safe or notes.NAME.match(safe)


def test_a_bad_name_is_refused_and_a_missing_one_is_the_default_note():
    b = book()
    with pytest.raises(ToolError, match="invalid note name"):
        b.run({"command": "write", "name": "../..", "text": "x"})
    b.run({"command": "write", "text": "sans nom"})
    assert list(b.notes) == [notes.DEFAULT_NAME]
    with pytest.raises(ToolError, match='no note named "absent"'):
        b.run({"command": "view", "name": "absent"})
    with pytest.raises(ToolError, match="unknown command"):
        b.run({"command": "format_disk"})


def test_size_caps():
    b = book()
    with pytest.raises(ToolError, match="limit is 8000"):
        b.run({"command": "write", "name": "big", "text": "x" * (notes.MAX_NOTE_CHARS + 1)})
    for i in range(notes.MAX_NOTES):
        b.run({"command": "write", "name": f"n{i}", "text": "y" * 3000})
        if b._total() + 3000 > notes.MAX_TOTAL_CHARS:
            break
    with pytest.raises(ToolError, match="notepad is full"):
        b.run({"command": "append", "name": "n0", "text": "z" * 3000})
    small = book()
    for i in range(notes.MAX_NOTES):
        small.run({"command": "write", "name": f"n{i}", "text": "a"})
    with pytest.raises(ToolError, match="already holds 8 notes"):
        small.run({"command": "write", "name": "one-more", "text": "a"})
    small.run({"command": "write", "name": "n3", "text": "replaced"})  # an existing note is still writable


def test_replace_wants_one_exact_passage():
    b = book({"plan": "a b a"})
    with pytest.raises(ToolError, match="appears 2 times"):
        b.run({"command": "replace", "name": "plan", "old": "a", "new": "c"})
    with pytest.raises(ToolError, match="was not found"):
        b.run({"command": "replace", "name": "plan", "old": "zzz", "new": "c"})
    assert b.notes == {"plan": "a b a"}


def test_what_the_page_sends_is_cleaned():
    raw = {"../x": "ok", "Plan": "a\x00b\r\nc", "": "no name", "vide": "  ", 7: "seven", "plan": "duplicate"}
    assert notes.clean(raw) == {"x": "ok", "plan": "ab\nc", "7": "seven"}
    assert notes.clean("not a dict") == {} and notes.clean(None) == {}
    many = {f"n{i}": "t" for i in range(40)}
    assert len(notes.clean(many)) == notes.MAX_NOTES
    assert sum(map(len, notes.clean({f"n{i}": "t" * 8000 for i in range(8)}).values())) <= notes.MAX_TOTAL_CHARS


def test_reminder_is_one_line_with_names_and_never_the_text():
    assert notes.reminder(None) == "" and notes.reminder(book()) == ""
    line = notes.reminder(book({"decisions": "palette bleu nuit", "plan": "x"}, scope="project"))
    assert "\n" not in line and "decisions (17 characters)" in line and "plan" in line and "this project" in line
    assert "bleu nuit" not in line and 'command "view"' in line


def test_bind_gives_the_tool_the_reminder_and_the_event():
    events = []
    bound = notes_web.bind({"scope": "conversation", "items": {"plan": "1. lire"}}, lang="fr", emit=events.append)
    assert [t.name for t in bound.extras] == ["notes"] and "plan (7 characters)" in bound.reminder
    bound.extras[0].run({"command": "append", "name": "plan", "text": "2. tester"})
    assert events == [{"type": "notes", "scope": "conversation", "notes": {"plan": "1. lire\n2. tester"}}]
    # an empty notepad still offers the tool (the page says the conversation may keep notes), with no reminder
    empty = notes_web.bind({"scope": "project", "items": {}}, emit=events.append)
    assert len(empty.extras) == 1 and empty.reminder == "" and empty.book.scope == "project"


def test_no_notepad_without_the_field_or_in_a_temporary_chat():
    assert notes_web.bind(None).extras == [] and notes_web.bind("x").reminder == ""
    off = notes_web.bind({"scope": "conversation", "items": {"plan": "x"}}, temporary=True)
    assert off.extras == [] and off.reminder == "" and off.book is None

    class Req:
        notes = {"scope": "conversation", "items": {"a": "b"}}
        temporary = True

    class Ctx:
        emit = staticmethod(lambda e: None)

    assert notes_web.attach(Req(), Ctx()).extras == []
    Req.temporary = False
    assert len(notes_web.attach(Req(), Ctx()).extras) == 1
    assert notes_web.attach(object(), object()).extras == []  # an older request object: the turn is as before


def test_notes_in_is_lenient_then_cleaned():
    got = notes_web.NotesIn.model_validate({"scope": "project", "items": {"A b": "x" * 9000}, "junk": 1}).plain()
    assert got["scope"] == "project" and list(got["items"]) == ["a-b"] and len(got["items"]["a-b"]) == 8000
    with pytest.raises(ValueError):
        notes_web.NotesIn.model_validate({"scope": "everyone"})


def test_the_tool_makes_no_network_call_and_writes_no_file(tmp_path, monkeypatch):
    import builtins
    import socket

    def boom(*a, **k):
        raise AssertionError("the notepad must not touch the network nor the disk")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(builtins, "open", boom)
    b = book()
    b.run({"command": "write", "name": "plan", "text": "x"})
    b.run({"command": "view", "name": "plan"})


def test_catalogue_entry_describes_when_to_use_it_and_is_never_pre_called():
    m = catalog.BY_NAME["notes"]
    assert m.available is False and "notes" not in {x.name for x in catalog.available()}
    assert set(m.args["command"].choices) == set(notes.COMMANDS)
    for word in ("long work", "decisions", "next turn", "Do NOT use it"):
        assert word in notes.DESCRIPTION
    assert catalog.NOTES_MODULES == ("notes",)
