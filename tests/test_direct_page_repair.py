"""Direct code-canvas checks with a scripted model and browser, including partial measurements."""

from dataclasses import replace

import pytest

from birds.canvas import pagecheck
from tests.test_pagecheck import _script, _turn, checked

PAGE = '<!doctype html><title>Loire</title><link rel="stylesheet" href="style.css"><h1>Chambord</h1>'
MARKUP = f"```html index.html\n{PAGE}\n```"
STYLE = "```css style.css\nh1 {color: navy}\n```"
SCRIPT = "<script>function visit() { alert('Loire')</script>"
PARSE = pagecheck.PageError(text="SyntaxError: Unexpected end of input", file="index.html")


def files(final):
    return {f["name"]: f["text"] for f in final["doc"]["code"]["files"]}


def receipts(events):
    return [e["info"]["pagecheck"] for e in events if e["type"] == "step"
            and e["tool"] == "check_page" and e["status"] == "done"]


@pytest.mark.parametrize("extra", [
    "```html contact.html\n<!doctype html><h1>Nous joindre</h1>\n```\n",
    "```css style.css\n/* mise en page à compléter */\n```\n",
])
def test_actual_entry_and_stylesheet_content_are_checked_before_a_clean_receipt(monkeypatch, extra):
    calls = _script(monkeypatch, [checked(), checked()])
    llm, events, final, cards = _turn([extra + MARKUP, STYLE])
    assert len(calls) == len(llm.prompts) == 2
    assert "missing local files" in llm.prompts[-1] and "style.css" in llm.prompts[-1]
    first, last = receipts(events)
    assert first["source_incomplete"] and first["status"] == "issues"
    assert cards[0]["status"] == last["status"] == "verified"
    assert "navy" in files(final)["style.css"]


@pytest.mark.parametrize("cut", ["Réparation en cours", "```css style.css\nh1 { display:"])
def test_truncated_last_retry_does_not_replace_or_discredit_the_last_complete_sources(monkeypatch, cut):
    from birds.web import canvas_web

    retry = canvas_web.retry_rejected_patch

    def shorten_last(*args, **kwargs):
        run, text, doc = retry(*args, **kwargs)
        if text == cut:
            run.stop_reason = "length"
        return run, text, doc

    monkeypatch.setattr(canvas_web, "retry_rejected_patch", shorten_last)
    last = checked(overflow=5)
    calls = _script(monkeypatch, [checked(overflow=8), last, checked()])
    llm, events, final, cards = _turn([MARKUP, STYLE, cut])
    assert len(llm.prompts) == 3 and len(calls) == len(receipts(events)) == 2
    assert "navy" in files(final)["style.css"]
    assert cards == [last.card("fr", rounds=2)]
    assert "coupée" not in next(e["content"] for e in events if e["type"] == "answer")


@pytest.mark.parametrize("width", [360, 1280])
def test_only_missing_stylesheet_kept_with_partial_browser_receipt(monkeypatch, width):
    partial = pagecheck.parse({"ok": True, "timed_out": True, "rendered": False,
                               "widths": {str(width): {"rendered": True, "overflow_px": 0}}})
    calls = _script(monkeypatch, [checked(), partial])
    llm, events, final, cards = _turn([MARKUP, STYLE])
    assert len(llm.prompts) == len(calls) == 2
    assert "navy" in files(final)["style.css"]
    assert receipts(events)[0]["source_incomplete"]
    assert cards == [partial.card("fr", rounds=1)]
    assert cards[0]["status"] == "issues" and cards[0]["widths"] == [width]


@pytest.mark.parametrize("case", ["markup", "script", "no-width", "no-timeout", "overflow", "blank",
                                  "javascript", "prior-error", "blocked"])
def test_partial_browser_does_not_accept_other_edits_or_hide_measured_problems(monkeypatch, case):
    original, edit = MARKUP, STYLE
    first = checked()
    partial = replace(checked(), timed_out=True, overflow={360: 0})
    if case == "markup":
        edit += "\n" + MARKUP.replace("Chambord", "Blois")
    elif case == "script":
        original = MARKUP.replace('<link rel="stylesheet" href="style.css">', '<script src="logic.js"></script>')
        edit = "```js logic.js\ndocument.title = 'Loire'\n```"
    elif case == "prior-error":
        first = checked(overflow=15)
    else:
        partial = replace(partial, **{
            "no-width": {"overflow": {}}, "no-timeout": {"timed_out": False},
            "overflow": {"overflow": {360: 5}}, "blank": {"blank": (360,), "rendered": False},
            "javascript": {"errors": (PARSE,), "errors_total": 1}, "blocked": {"csp_blocked": ("style-src",)},
        }[case])
    calls = _script(monkeypatch, [first, partial])
    llm, events, final, cards = _turn([original, edit])
    assert len(llm.prompts) == len(calls) == 2
    assert list(files(final)) == ["index.html"] and "Chambord" in files(final)["index.html"]
    assert cards[0]["source_incomplete"] and cards[0]["status"] == "issues"
    assert cards[0]["overflow_360"] == first.overflow[360]


def test_supplying_script_but_dropping_missing_stylesheet_cannot_pass(monkeypatch):
    html = PAGE + '<script src="logic.js"></script>'
    dropped = '<!doctype html><title>Loire</title><h1>Chambord</h1><script src="logic.js"></script>'
    pretend = f"```html index.html\n{dropped}\n```\n```js logic.js\ndocument.title='La Loire'\n```"
    calls = _script(monkeypatch, [checked()])
    llm, events, final, cards = _turn([f"```html index.html\n{html}\n```", pretend, "never asked"])
    assert len(llm.prompts) == 2 and len(calls) == 1
    assert "style.css" in files(final)["index.html"]
    assert all(c["source_incomplete"] and c["status"] == "issues" for c in [*receipts(events), *cards])


def test_real_parser_error_can_be_repaired_even_if_second_viewport_timed_out(monkeypatch):
    first = replace(checked([PARSE]), timed_out=True, overflow={360: 0})
    calls = _script(monkeypatch, [first, checked()])
    html = "<!doctype html><h1>Chambord</h1>" + SCRIPT
    fixed = html.replace("</script>", "}</script>")
    llm, events, final, cards = _turn([f"```html\n{s}\n```" for s in [html, fixed]])
    assert len(llm.prompts) == len(calls) == 2
    assert "Unexpected end" in llm.prompts[-1] and "Quoted file excerpt" in llm.prompts[-1]
    assert "at 360 and 1280 px" not in llm.prompts[-1]
    assert receipts(events)[0]["timed_out"] and cards[0]["status"] == "verified"
    assert cards[0]["fixed"] == 1  # the timeout and missing viewport were not defects in the code
    assert "}</script>" in files(final)["index.html"]


@pytest.mark.parametrize("placeholder", [
    "", "<script>/* TODO */</script>", "<script>\n// TODO\n</script>", "<script>// TODO</script><p>Suite</p>",
    "<!-- <script>visit()</script> -->", "<template><script>visit()</script></template>",
    '<script type="application/json">{"name":"visit"}</script>',
])
def test_removing_the_whole_failed_script_is_not_a_repair(monkeypatch, placeholder):
    calls = _script(monkeypatch, [checked([PARSE]), checked()])
    body = "<!doctype html><h1>Chambord</h1>"
    llm, events, final, cards = _turn([f"```html\n{s}\n```" for s in [body + SCRIPT, body + placeholder, body, body]])
    assert len(llm.prompts) <= 3 and len(calls) == 1
    assert "function visit" in files(final)["index.html"]
    assert all(c["status"] == "issues" for c in [*receipts(events), *cards])


@pytest.mark.parametrize("reply,restored", [
    (STYLE, True),
    (STYLE + "\n```html index.html\n<h1>Remplacé</h1>\n```", False),
    ("```css style.css\n/* TODO */\n```", False),
])
def test_browser_quota_only_allows_a_bounded_missing_file_fix_without_claiming_a_render(monkeypatch, reply, restored):
    calls = _script(monkeypatch, [pagecheck.unavailable("quota")])
    llm, events, final, cards = _turn([MARKUP, reply, "never asked"])
    assert len(calls) == 1 and len(llm.prompts) == 2
    assert "missing local files" in llm.prompts[-1] and "Bird ran the page" not in llm.prompts[-1]
    result = files(final)
    assert ("style.css" in result) is restored and "Chambord" in result["index.html"]
    unavailable = pagecheck.unavailable("quota").card("fr")
    incomplete = {**unavailable, "source_incomplete": True}
    assert receipts(events) == [incomplete]
    assert cards == [unavailable if restored else incomplete]


def test_full_project_storage_still_repairs_and_checks_the_actual_canvas(monkeypatch):
    from birds.web import canvas_work

    attempts = []

    def storage_full(agent, plan, *args, **kwargs):
        attempts.append(plan.aid)
        plan.storage_full = True

    monkeypatch.setattr(canvas_work, "new_wanted", lambda *_: True)
    monkeypatch.setattr(canvas_work, "run_new", storage_full)
    calls = _script(monkeypatch, [checked(), checked()])
    llm, events, final, cards = _turn([MARKUP, STYLE])
    assert len(attempts) == 1 and len(calls) == len(llm.prompts) == 2
    assert "missing local files" in llm.prompts[-1] and "navy" in files(final)["style.css"]
    answer = next(e["content"] for e in events if e["type"] == "answer")
    assert "Aucun nouveau dépôt" in answer and "canevas" in answer
    assert [c["status"] for c in receipts(events)] == ["issues", "verified"]
    assert cards[0]["status"] == "verified"
