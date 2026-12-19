"""A missing Git subject should never make a model rewrite an otherwise valid page."""
import pytest

from birds.harness import extras, guard
from birds.web import codegit_tools
from tests.test_work_loop import project  # noqa: F401


@pytest.mark.parametrize("language,add,change", [("fr", "Ajoute", "Modifie"), ("en", "Add", "Update")])
def test_subject_comes_from_the_actual_change(project, language, add, change):  # noqa: F811
    store, token, repo = project
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, lang=language)}
    before = len(repo.log())
    content = "<!doctype html><h1>Calcul</h1>" + " " * 7800
    args, error = extras.validate(tools["project_write"], {"path": "calculator.html", "content": content})
    assert error is None
    tools["project_write"].run(args)
    assert repo.files_at()["calculator.html"] == content.encode()
    assert repo.log()[0].message.strip() == f"{add} calculator.html"
    args, error = extras.validate(tools["project_edit"], {"path": "calculator.html",
                                                        "edits": [{"old": "Calcul", "new": "Marge"}]})
    assert error is None
    tools["project_edit"].run(args)
    assert repo.log()[0].message.strip() == f"{change} calculator.html"
    assert len(repo.log()) == before + 2


def test_only_the_subject_is_optional(project):  # noqa: F811
    store, token, repo = project
    head = repo.ref()
    tools = {t.name: t for t in codegit_tools.work_tools(store, token)}
    for name, args in [("project_write", {"path": "calculator.html"}),
                       ("project_write", {"content": "text"}),
                       ("project_edit", {"path": "calc.py"}),
                       ("project_delete", {"paths": ["calc.py"]}),
                       ("project_move", {"from": "calc.py", "to": "app.py"})]:
        assert extras.validate(tools[name], args)[1] is not None
    with pytest.raises(guard.ToolError, match="not_read|read.*first"):
        tools["project_write"].run({"path": "calc.py", "content": "overwrite"})
    assert repo.ref() == head
