"""A failed tool of Bird's own code project says why, in the person's words (owner, 11/12/2026: four failed
``project_edit`` read « L'outil a répondu par une erreur : rien d'autre n'a été fait. » on a card titled « serveur
MCP »). The reasons are produced by the real refusals (``exactedit.apply``, ``gitrepo.GitError``) so that a change
of their wording shows here; the step event is the one the page receives (``HarnessBackend._step_event``)."""

from __future__ import annotations

import pytest

from birds.canvas import exactedit, gitrepo
from birds.harness.agent import Step
from birds.web import project_errors
from birds.web.backends import HarnessBackend
from birds.web.studio import mcp as studio_mcp

FILE = "\n".join(["function place() {", "  for (let i = 0; i < 6; i++) {", "    car(i);", "  }", "}"] * 3) + "\n"
STUDIO = {"server": "Projet · Mini GTA 3D", "tool": "project_edit", "title": "Modifier (commit)", "project": True,
          "label": "Modification", "read_only": False}  # fmt: skip


def refusal(edits, text=FILE) -> str:
    """The step's error exactly as codegit_tools raises it for a failed edit (``wrap``: « code: detail »)."""
    with pytest.raises(exactedit.EditError) as e:
        exactedit.apply(text, edits)
    return str(gitrepo.GitError("edit_failed", str(e.value)))


def event(error: str, *, decision="allow", lang="fr", failed=True, tool="project_edit", path="src/index.html"):
    step = Step(generation=0, tool=tool, arguments={"path": path, "edits": [{"old": "a", "new": "b"}], "message": "m"})
    step.decision, step.error = decision, error
    step.info = {"studio": {**STUDIO, "tool": tool, **({"failed": {"code": "tool_error", "detail": ""}} if failed else {})}}
    return HarnessBackend._step_event(3, step, lang)


@pytest.mark.parametrize(
    ("edits", "code", "fr", "en"),
    [
        ([{"old": " for (let i = -2; i < 14; i++) {", "new": " for (let i = 0; i < 4; i++) {"}], "edit_not_found",
         "Le texte à remplacer n'a pas été trouvé dans index.html.",
         "The text to replace was not found in index.html."),
        ([{"old": "une ligne qui n'existe nulle part ici 12345", "new": "x"}], "edit_not_found",
         "Le texte à remplacer n'a pas été trouvé dans index.html.",
         "The text to replace was not found in index.html."),
        ([{"old": "    car(i);", "new": "    car(i + 1);"}], "edit_many",
         "Le texte à remplacer apparaît 3 fois dans index.html : Bird ne sait pas lequel changer.",
         "The text to replace appears 3 times in index.html: Bird cannot tell which one to change."),
        ([{"old": "    car(j);", "new": "    car(i);"}], "edit_done",
         "Le texte à remplacer n'est pas dans index.html, mais le texte de remplacement s'y trouve déjà.",
         "The text to replace is not in index.html, but the replacement text is already there."),
        ([{"old": "  ", "new": "x"}], "edit_empty",
         "Aucun texte à remplacer n'a été indiqué pour index.html.", "No text to replace was given for index.html."),
        ([{"old": "function place() {", "new": "function place() {"}], "edit_same",
         "Le texte de remplacement est identique à l'original : rien ne changerait dans index.html.",
         "The replacement is the same as the original: nothing would change in index.html."),
        ([], "edit_empty",
         "Aucun texte à remplacer n'a été indiqué pour index.html.", "No text to replace was given for index.html."),
    ],
)  # fmt: skip
def test_a_failed_edit_says_why_from_the_real_refusal(edits, code, fr, en):
    error = refusal(edits)
    for lang, want in (("fr", fr), ("en", en)):
        ev = event(error, lang=lang)
        assert ev["status"] == "error"
        assert ev["summary"] == want
        assert ev["info"]["studio"]["failed"]["code"] == code
        # the English text written for the model never reaches the page, nor the sentence of a remote server
        assert ev["preview"] == ""
        assert "detail" not in ev["info"]["studio"]["failed"]
        assert "old" not in ev["summary"] and "project_read" not in str(ev["info"])
        assert ev["summary"] != studio_mcp.message("tool_error", lang)


def test_an_ambiguous_replacement_carries_its_count_and_lines():
    ev = event(refusal([{"old": "    car(i);", "new": "    car(i + 1);"}]))
    assert ev["info"]["studio"]["failed"] == {"code": "edit_many", "n": 3, "lines": [3, 8, 13]}
    many = "x = 1\n" * 12
    got = event(refusal([{"old": "x = 1", "new": "x = 2"}], many))["info"]["studio"]["failed"]
    assert got["n"] == 12 and got["lines"] == [1, 2, 3, 4, 5, 6, 7, 8]  # a few lines, never the whole list
    over = event(refusal([{"old": "x", "new": "y"}], "x\n" * (exactedit.MAX_MATCHES + 5)))
    assert over["info"]["studio"]["failed"] == {"code": "edit_many", "n": exactedit.MAX_MATCHES + 5}


def test_overlapping_edits_and_too_many_have_their_own_sentence():
    text = "alpha beta gamma\n"
    ev = event(refusal([{"old": "alpha beta", "new": "A"}, {"old": "beta gamma", "new": "B"}], text))
    assert ev["info"]["studio"]["failed"]["code"] == "edit_overlap"
    ev = event(refusal([{"old": f"l{i}", "new": "x"} for i in range(exactedit.MAX_EDITS + 1)], text))
    assert ev["info"]["studio"]["failed"]["code"] == "edit_too_many"


@pytest.mark.parametrize(
    ("code", "detail", "fr"),
    [
        ("changed_since_read", "index.html changed since you read it (it is another version now): nothing was changed.",
         "index.html a changé depuis sa lecture."),
        ("not_read", "index.html exists and you have not read it in this turn", "Bird doit relire index.html avant de le modifier."),
        ("not_found", "index.html does not exist: create it with project_write", "index.html n'existe pas dans le projet."),
        ("binary", "index.html", "index.html n'est pas un fichier texte."),
        ("conflict", "main", "Le projet a changé pendant l'enregistrement : rien n'a été écrasé."),
        ("bad_edit", "the search text is not in the file: read it again first",
         "Le texte à remplacer n'a pas été trouvé dans index.html."),
        ("bad_edit", "the search text appears several times: quote more lines",
         "Le texte à remplacer apparaît plusieurs fois dans index.html : Bird ne sait pas lequel changer."),
        ("some_new_code", "whatever the harness says", "L'action n'a pas abouti dans le projet."),
    ],
)  # fmt: skip
def test_the_project_refusals_read_as_sentences(code, detail, fr):
    ev = event(str(gitrepo.GitError(code, detail)))
    assert ev["summary"] == fr
    assert detail == "index.html" or detail not in str(ev)  # (« binary » only names the file)


def test_every_code_has_both_languages_and_names_the_file_or_stands_alone():
    for code, (fr, en) in project_errors.MESSAGES.items():
        assert fr and en and fr[-1] == "." == en[-1], code
        assert ("{file}" in fr) == ("{file}" in en) and ("{n}" in fr) == ("{n}" in en), code
    # with no file named by the call: a whole sentence all the same
    got = project_errors.explain("changed_since_read: x", None, path="", lang="fr")
    assert got == {"code": "changed_since_read", "summary": "Le fichier a changé depuis sa lecture."}
    assert project_errors.explain("not_found: output r3", None, lang="en")["summary"] == "The action did not go through in the project."


def test_a_code_carried_by_the_harness_wins_over_the_text():
    """When the tool's error carries its code (``failed.code``), nothing needs to be read in the message."""
    got = project_errors.explain("whatever", {"code": "changed_since_read", "detail": ""}, path="a/b.css", lang="en")
    assert got == {"code": "changed_since_read", "summary": "b.css has changed since it was read."}
    got = project_errors.explain("x", {"code": "edit_failed", "detail": "edit 1: `old` matches 2 times (lines 4, 9): add"}, path="b.css")
    assert got["code"] == "edit_many" and got["n"] == 2 and got["lines"] == [4, 9]


def test_other_failures_of_a_project_tool_never_show_text_written_for_the_model():
    ev = event("invalid arguments (KeyError)")
    assert ev["summary"] == "La demande était mal formée."
    ev = event("KeyError: 'boom'", failed=False)  # a bug in the tool: no trace on the page
    assert ev["summary"] == "L'action n'a pas abouti dans le projet." and "KeyError" not in str(ev)
    ev = event("egress denied: example.com", decision="blocked", failed=False, tool="project_run")
    assert ev["info"]["studio"]["failed"]["code"] == "blocked"


def test_the_consent_badge_follows_the_real_decision_and_a_done_step_is_not_a_servers_answer():
    assert "asked" not in event(refusal([{"old": "zz9", "new": "x"}]))["info"]["studio"]
    assert event(refusal([{"old": "zz9", "new": "x"}]), decision="confirmed")["info"]["studio"]["asked"] is True
    step = Step(generation=0, tool="project_edit", arguments={"path": "index.html"})
    step.decision, step.result, step.chars = "allow", "Saved as version abc1234", 24
    step.info = {"studio": dict(STUDIO)}
    ev = HarnessBackend._step_event(0, step, "fr")
    assert ev["status"] == "done" and "reçu de" not in ev["summary"]
    assert step.info["studio"] == STUDIO  # the step itself is left as the harness wrote it


def test_an_mcp_servers_failure_keeps_its_own_sentence():
    step = Step(generation=0, tool="mcp_carnet_search", arguments={"q": "x"})
    step.decision, step.error = "allow", "MCP server: tool_error (boom)"
    step.info = {"studio": {"server": "Carnet", "tool": "search", "failed": {"code": "tool_error", "detail": "boom"}}}
    ev = HarnessBackend._step_event(0, step, "fr")
    assert ev["summary"] == studio_mcp.message("tool_error", "fr") and ev["preview"] == "boom"
    assert "asked" not in ev["info"]["studio"]


# ------------------------------------------------------------------ the whole path, as production ran it


def test_the_report_sequence_reaches_the_page_with_its_code_through_the_real_loop(tmp_path, monkeypatch):
    """The owner's run end to end: the real tool (``codegit_tools``), the real loop (``Agent`` + ``work.Loop``, whose
    extras turn the refusal into ``guard.ToolError`` and record ``studio.failed``), then the event the page reads.
    The code comes from the harness's own refusal; nothing written for the model reaches the page."""
    import json

    from birds.canvas import work as workmod
    from birds.harness import runner
    from birds.harness.agent import Agent, Hooks
    from birds.harness.config import Config
    from birds.web import codegit_tools, codegit_web

    monkeypatch.setattr(runner, "background_offered", lambda cfg, client=None: None)
    monkeypatch.delenv("BIRD_WORK_READ_FIRST", raising=False)
    loop_line = "  for (let i = -2; i < 14; i++) {"
    body = [f"  const v{i} = {i};" for i in range(100)] + ["function buildCars() {", loop_line, "    road(i);", "  }",
                                                            loop_line, "    car(i);", "  }", "}"]  # fmt: skip
    text = "\n".join(["<!doctype html>", "<script>", *body, "</script>", ""])
    store = codegit_web.Store(tmp_path / "p", b"s" * 32)
    token, repo = store.new("Mini GTA 3D", {"kind": "bird"})
    repo.commit({"index.html": text.encode()}, "Crée le jeu")

    def call(name, **args):
        params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n"
                         for k, v in args.items())  # fmt: skip
        return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"

    class Tok:
        def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
            return json.dumps(msgs, ensure_ascii=False, default=str)

    class Model:
        def __init__(self, texts):
            self.texts = list(texts)

        def generate(self, prompt, max_tokens, stop=None, **kw):
            out = self.texts.pop(0) if self.texts else "Fini."
            return {"text": out, "completion_tokens": 1, "prompt_tokens": 1, "finish_reason": "stop"}

    same = call("project_edit", path="index.html", message="Corriger la boucle des voitures",
                edits=[{"old": " for (let i = -2; i < 14; i++) {", "new": " for (let i = 0; i < 6; i++) {"}])  # fmt: skip
    cfg = Config(workspace=tmp_path, audit_file=None, context_tokens=0, max_tokens=1024, max_calls_per_step=6,
                 max_result_chars=24000)  # fmt: skip
    st, live = {}, {}
    tools = codegit_tools.work_tools(store, token, lang="fr", cfg=cfg, state=st, live=live)
    agent = Agent(Model([call("project_read", path="index.html"), same, same, "Bloqué."]), Tok(), cfg,
                  confirm=lambda tool, args: True, hooks=Hooks(), extras=tools)  # fmt: skip
    loop = workmod.Loop(agent, {t.name: t for t in tools}, workmod.WorkPolicy(no_progress=99, end_gates=0), "fr",
                        False, st, {"token": token}, live, head=lambda: store.open(token).ref())  # fmt: skip
    run = loop.run([{"role": "system", "content": "sys"}, {"role": "user", "content": "Corrige les voitures."}])
    failed = [s for s in run.steps if s.tool == "project_edit" and s.error]
    assert len(failed) == 2
    for lang, want in (("fr", "Le texte à remplacer apparaît 2 fois dans index.html : Bird ne sait pas lequel changer."),
                       ("en", "The text to replace appears 2 times in index.html: Bird cannot tell which one to change.")):  # fmt: skip
        for i, step in enumerate(failed):
            ev = HarnessBackend._step_event(i, step, lang)
            assert ev["status"] == "error" and ev["summary"] == want
            got = ev["info"]["studio"]
            assert got["project"] is True and "asked" not in got  # nobody was asked: the policy allowed the write
            assert got["failed"] == {"code": "edit_many", "n": 2, "lines": [104, 107]}
            assert ev["preview"] == "" and "project_read" not in str(ev) and "matches" not in str(ev)
