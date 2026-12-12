"""Revisions from the chat's native editor keep the selected source even if the model drops -v1."""

import io
from types import SimpleNamespace

import pytest
from docx import Document
from pptx import Presentation

from birds.harness import deckcode, doccode, guard, officetools, runner
from birds.harness.config import Config, Context
from birds.harness.tools import files
from birds.harness.tools.actions import MADE_DIR

RUN = SimpleNamespace(lang="fr", flagged=False)


def request_for(name, lang="fr"):
    if lang == "en":
        return f"Please check this.\n\nEdit « {name} ».\nSlide 1 — Update.\nPreserve the rest and return a new editable version."
    return f"Modifie « {name} ».\nPage 1 — Corrige.\nConserve le reste et fournis une nouvelle version modifiable."


def package(kind, marker):
    body = io.BytesIO()
    if kind == "docx":
        doc = Document()
        doc.add_paragraph(marker).runs[0].bold = True
        doc.save(body)
        data = body.getvalue()
        return doccode.embed(data, "# " + marker, {"fp": doccode.fingerprint(data)}, kind)
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = marker
    deck.save(body)
    data = body.getvalue()
    return deckcode.embed(data, "# " + marker, {"fp": deckcode.fingerprint(data)})


@pytest.fixture(params=["docx", "pptx"])
def selection(request, tmp_path):
    kind = request.param
    old = tmp_path / MADE_DIR / "0001" / f"Plan-v1.{kind}"
    new = tmp_path / MADE_DIR / "0003" / f"Plan-v2.{kind}"
    for path, marker in ((old, "Original 2024"), (new, "Other 2025")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(package(kind, marker))
    config = Config(workspace=tmp_path, audit_file=None, runner_url="http://127.0.0.1:1", runner_token="test")
    ctx = Context(config=config, http=None, request=request_for(old.name, "fr" if kind == "docx" else "en"))
    ctx.agent_first = True
    return ctx, old, new, f"Plan.{kind}"


def test_read_write_and_follow_up_on_the_branch_not_the_newest_copy(selection):
    ctx, old, latest, bare = selection
    a, b = old.read_bytes(), latest.read_bytes()
    # Collision with a previous output in a kept project, plus a reference file.
    out = ctx.workspace / files.OUT_DIR
    out.mkdir()
    (out / old.name).write_bytes(b)
    reference = ctx.workspace / ("Reference" + old.suffix)
    reference.write_bytes(b)
    assert officetools.review_target(ctx) == old.name
    assert "Original 2024" in files.read_file({"path": bare}, ctx)
    assert "Other 2025" in files.read_file({"path": latest.name}, ctx)
    assert "Other 2025" in files.read_file({"path": reference.name}, ctx)
    assert "Original 2024" in files.read_file({"path": bare, "pages": "1"}, ctx)
    for wrong in (latest.name, reference.name):
        with pytest.raises(guard.ToolError, match=old.name):
            officetools.edit(None, {"path": wrong, "operations": []}, RUN, ctx)
        with pytest.raises(guard.ToolError, match=old.name):
            officetools.script(None, {"path": wrong, "code": ""}, RUN, ctx)
    assert not ctx.files
    for target, before, after in ((bare, "2024", "2026"), ("Plan-v3" + old.suffix, "2026", "2027")):
        args = {"path": target, "operations": [{"op": "replace_text", "find": before, "replace": after}]}
        officetools.edit(None, args, RUN, ctx)
        assert f"Original {after}" in files.read_file({"path": bare}, ctx)
        assert officetools.review_target(ctx) == old.name
        assert "Original 2024" in files.read_file({"path": old.name}, ctx)
    assert [e["from"] for e in ctx.office_reports] == [1, 3]
    assert [e["version"] for e in ctx.office_reports] == [3, 4]
    assert old.read_bytes() == a and latest.read_bytes() == b
    assert (out / old.name).read_bytes() == b
    current = ctx.workspace / ctx.files[-1]
    if old.suffix == ".docx":
        line = Document(current).paragraphs[0]
        assert line.text == "Original 2027" and line.runs[0].bold
    else:
        assert Presentation(current).slides[0].shapes.title.text == "Original 2027"


def test_original_script_context_and_refusal_to_rebuild(selection):
    ctx, old, latest, bare = selection
    word = old.suffix == ".docx"
    module = doccode if word else deckcode
    args = ("docx",) if word else ()
    line = module.context_line(ctx, "en")
    assert old.name in line and "# Original 2024" in line and "Other 2025" not in line
    base = module._base(ctx, bare, *args)
    assert base[:2] == (old, 1) and base[3] == "# Original 2024" and base[5] == old.read_bytes()
    assert module._next_version(ctx, old, base[2])[1] == 3
    with pytest.raises(guard.ToolError, match=old.name):
        module._base(ctx, latest.name, *args)
    with pytest.raises(guard.ToolError, match=old.name):
        module.run(None, {"code": "new()"}, RUN, ctx, *args)
    with pytest.raises(guard.ToolError, match=old.name):
        (files.make_document if word else files.make_slides)({"title": "New"}, ctx)
    assert not ctx.files


def test_script_receives_the_exact_original(selection, monkeypatch):
    ctx, old, latest, bare = selection
    sent = {}
    monkeypatch.setattr(runner, "put_file", lambda cfg, session, name, data: sent.update({name: data}))
    monkeypatch.setattr(runner, "execute", lambda *a, **k: {"exit_code": 1, "stderr": "fixture stop"})
    with pytest.raises(guard.ToolError, match="fixture stop"):
        officetools.script(None, {"path": bare, "code": "print(1)"}, RUN, ctx)
    assert sent["in" + old.suffix] == old.read_bytes() != latest.read_bytes()


def test_missing_original_never_falls_back_to_newest_or_same_named_attachment(selection):
    ctx, old, latest, bare = selection
    old.unlink()
    (ctx.workspace / old.name).write_bytes(latest.read_bytes())
    assert not officetools.review_target(ctx)
    assert not doccode.context_line(ctx, "fr") and not deckcode.context_line(ctx, "en")
    with pytest.raises(guard.ToolError, match=old.name):
        files.read_file({"path": bare}, ctx)
    with pytest.raises(guard.ToolError, match=old.name):
        officetools.edit(None, {"path": bare, "operations": []}, RUN, ctx)
    assert not ctx.files


def test_ordinary_follow_up_and_bare_card_are_distinct(selection):
    ctx, old, latest, bare = selection
    original = old.rename(old.with_name(bare))
    ctx.request = request_for(bare)
    assert officetools.review_target(ctx) == bare
    assert officetools.resolve_for(ctx, bare)[0] == original
    ctx.request = "Summarize these changes. Edit « " + bare + " »."
    assert not officetools.review_target(ctx)
    assert "Other 2025" in files.read_file({"path": bare}, ctx)
    assert officetools.resolve_for(ctx, bare, write=True)[0] == latest


def test_review_header_does_not_match_an_example_or_truncate_a_version_suffix(tmp_path):
    base = "N" * 110
    name = base + "-v98.docx"
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    for text in (
        f"Voici un exemple.\nModifie « {name} ».\nTraduis la phrase.",
        f"Quote:\n\nEdit « {name} ».\nSlide 1 — Example.",
        request_for("../" + name),
        request_for("X" + name),
        request_for("Budget.xlsx"),
    ):
        ctx.request = text
        assert not officetools.review_request(ctx)
    root = tmp_path / MADE_DIR / "0001"
    root.mkdir(parents=True)
    (root / name).write_bytes(package("docx", "Older 2024"))
    ctx.request = "  " + request_for(name)
    assert officetools.review_target(ctx) == name and name in officetools.context_line(ctx, "fr")
    args = {"path": base + ".docx", "operations": [{"op": "replace_text", "find": "2024", "replace": "2025"}]}
    officetools.edit(None, args, RUN, ctx)
    assert ctx.files == ["bird_out/" + base + "-v99.docx"]
    assert "Older 2025" in files.read_file({"path": base + ".docx"}, ctx)
    with pytest.raises(guard.ToolError, match="99 versions"):
        officetools.edit(None, {**args, "path": name}, RUN, ctx)
