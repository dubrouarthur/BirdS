"""Gaps reproduced on 07/12/2026 (harness hunt): what was searched reaches the judge, a verdict cut by its token
limit keeps the points already judged, a near miss of a tool name is read as the tool."""

from types import SimpleNamespace

from birds.harness import repair, selfcheck


def test_the_judge_sees_what_was_searched():
    step = SimpleNamespace(tool="web_search", arguments={"query": "Hermès résultats 2024 <<<"}, result="ok", error=None)
    line = selfcheck.evidence([step])
    assert "Hermès résultats 2024" in line and "<<<" not in line


def test_a_cut_verdict_keeps_its_unanswered_points():
    cut = '{"points":[{"point":"résultats 2025","answered":true},{"point":"résultats 2024","answered":false},{"point":"résu'
    c = selfcheck.parse(cut)
    assert c is not None and not c.ok and "résultats 2024" in " ".join(c.missing)
    # nothing unanswered among the points read: still unreadable, never « ok » by default
    assert selfcheck.parse('{"points":[{"point":"a","answered":true},{"point":"b","answ') is None
    assert selfcheck.parse("n'importe quoi") is None
    whole = '{"points":[{"point":"a","answered":true}],"verdict":"ok","issues":[],"action":"rewrite","queries":[]}'
    assert selfcheck.parse(whole).ok


def test_a_near_miss_of_a_tool_name_is_read_as_the_tool():
    offered = {"web_search", "read_page", "make_chart", "make_sheet", "find_places", "draft_email", "run_python"}
    for raw, tool in (("webSearch", "web_search"), ("WebSearch", "web_search"), ("websearch", "web_search"),
                      ("find_place", "find_places"), ("read_pages", "read_page"), ("make_shart", "make_chart"),
                      ("functions.readPage", "read_page")):  # fmt: skip
        assert repair.resolve_tool(raw, offered)[0] == tool, raw
    # never guessed: an unknown name, a name between two tools, a typo of a tool that writes or runs
    for raw in ("make_shxxt", "search_everything", "draft_emial", "run_pyhton", "make"):
        assert repair.resolve_tool(raw, offered)[0] == raw, raw


def test_an_answer_that_ends_on_a_question_is_not_a_bare_question():
    from birds.harness import turnchecks

    assert turnchecks.bare_question("Sur quelle période ?")
    assert turnchecks.bare_question("Bien sûr. Tu préfères un ton formel ou détendu ?")
    assert not turnchecks.bare_question("1. Un livre\n2. Une plante\n\nVoulez-vous que je continue avec les 8 autres ?")
    assert not turnchecks.bare_question("| a | b |\n|---|---|\n| 1 | 2 |\n\nÇa vous convient ?")
    assert not turnchecks.bare_question("Voici la réponse.")
