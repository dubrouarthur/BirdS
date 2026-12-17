"""Acceptance checks of a page, stated by the model that wrote it and run by the harness in a real browser.

Why (live journeys of 11/12/2026 on Bird 35B, docs/measures/code-path-2026-12-11.md): the page check (pagecheck.py)
says whether a page renders, throws or overflows; it cannot say whether it does what was asked. « Page vérifiée » was
shown for a Tetris with no score, a snake whose Start button did nothing, a to-do list whose Enter key added nothing.
No hand-written rule can know what a snake or a to-do list owes (CLAUDE.md: the model decides, not regexes). So the
model that builds or changes a page also states 3 to 5 checks, each the steps a person would do (press a key, click,
type) and the visible change expected; Bird Runner plays them in Chromium (deploy/runner/check_page.cjs ``acceptOne``,
runner v10) and reports what the browser observed. A failure goes back to the model as a tool result: it fixes the
page, or the check when the check was wrong. Nothing here judges a page by its words or its kind.

``SCHEMA`` is what the model fills (the ``checks`` argument of ``check_page``, birds/web/canvas_work.py);
``clean`` keeps what the runner accepts; ``run`` plays them; ``Result.lines()`` are the facts for the model.
A runner older than v10 (no ``check.accept`` in /healthz) gives ``status="unavailable"``: said, never guessed.
"""

from __future__ import annotations

import dataclasses
import logging
import re
import time
from dataclasses import dataclass, field

import httpx

from birds.canvas import pagecheck
from birds.harness import runner

_LOG = logging.getLogger("birds.acceptance")
MIN, MAX = 3, 5  # checks asked of the model; the runner takes up to 6
STEPS = 8
RUN_S = 15.0
_KEY = re.compile(r"[A-Za-z0-9]|F[0-9]{1,2}|Arrow(?:Up|Down|Left|Right)|Enter|Space|Escape|Tab|Backspace|Delete|Home|End|"
                  r"PageUp|PageDown|Shift|Control|Alt|Key[A-Z]|Digit[0-9]|[-+=,./;'\[\]]")  # = runner.py _KEY

SCHEMA = {
    "type": "array", "maxItems": MAX + 1,
    "items": {
        "type": "object", "additionalProperties": False, "required": ["name", "steps", "expect"],
        "properties": {
            "name": {"type": "string", "minLength": 1, "maxLength": 80},
            "page": {"type": "string", "maxLength": 80},
            "at": {"type": "string", "enum": ["phone"]},
            "steps": {"type": "array", "maxItems": STEPS, "items": {
                "type": "object", "additionalProperties": False, "required": ["do"],
                "properties": {
                    "do": {"type": "string", "enum": ["press", "click", "type", "wait"]},
                    "key": {"type": "string", "maxLength": 12},
                    "times": {"type": "integer", "minimum": 1, "maximum": 20},
                    "target": {"type": "string", "maxLength": 120},
                    "text": {"type": "string", "maxLength": 200},
                    "enter": {"type": "boolean"},
                    "ms": {"type": "integer", "minimum": 0, "maximum": 1500}}}},
            "expect": {"type": "object", "additionalProperties": False, "properties": {
                "text": {"type": "string", "maxLength": 120},
                "gone": {"type": "string", "maxLength": 120},
                "changed": {"type": "boolean"},
                "moving": {"type": "boolean"}}}}},
}  # fmt: skip

HOW = ("checks: 3 to 5 acceptance checks for what the user asked, each {name, steps, expect}. steps, in order: "
       "{\"do\":\"press\",\"key\":\"ArrowRight\",\"times\":3} (key names: ArrowUp/Down/Left/Right, Enter, Space, "
       "Escape, a letter or a digit), {\"do\":\"click\",\"target\":\"Start\"} (the visible text of a button, or a CSS "
       "selector), {\"do\":\"type\",\"target\":\"#task\",\"text\":\"Buy bread\",\"enter\":true} (a field by selector, "
       "placeholder or label; on a <select> it picks the option with that label), {\"do\":\"wait\",\"ms\":500}. expect, what a person must then see: {\"text\":\"Buy "
       "bread\"} (text now on the page: DOM text, not text drawn in a <canvas>), {\"gone\":\"…\"} (text no longer "
       "there), {\"changed\":true} (the page visibly reacted: use it for a <canvas> game), {\"moving\":true} / "
       "{\"moving\":false} (after the steps the page keeps moving by itself, or is at rest: a game running, paused, "
       "over; a timer counting or stopped). Each check starts from a fresh load of the page. For the initial state "
       "use a wait of 0 ms. To verify a reset, first test the changed value, then repeat the exact same input and "
       "click reset: expect the initial text back and the changed text gone. Cover the main actions "
       "of the request (keyboard and buttons), not the layout; when an action switches a state (pause, a mode, a "
       "filter), check the way back too (paused: at rest; resumed: moving again). A site of several pages: a check "
       "plays on the entry page unless it names another one, {\"page\":\"order.html\", \"name\":…, \"steps\":…, "
       "\"expect\":…}; links between pages are not followed during a check, so state one check per page that has "
       "something to do. A check plays on a wide screen (1280 px) unless it says {\"at\":\"phone\", …}: then it "
       "plays on a phone (360 px, touch). State \"at\":\"phone\" for whatever only a phone shows (a burger menu "
       "that opens and closes, touch buttons, a layout that changes below a breakpoint): on a wide screen those "
       "controls are hidden and the check would fail for no defect. A check must fail when the feature is broken: end on a result only that feature produces "
       "({\"text\"} / {\"gone\"}); {\"changed\":true} passes as soon as anything reacts, so keep it for a "
       "<canvas>, and name each check for what its steps really do. A check describes what the person asked "
       "for, as they would want it: never something no player or user wants. A game: the first check proves it "
       "plays, start it as a person would (the first key or the start button), then two or three "
       "{\"do\":\"wait\",\"ms\":1500} with no other input and expect {\"moving\":true, \"gone\":\"<your "
       "game-over text>\"}: it runs by itself and a player who does nothing for several seconds has not lost "
       "(one shorter wait only when the rules themselves end an idle game sooner, a snake reaching its wall); a "
       "second one plays for a few seconds (keys between waits) and the game is still not over. Never expect "
       "the end of the game after a wait alone: a game lost that fast is a defect, not a feature; check the "
       "end only through steps that cause it for sure (steering into a wall), else leave it out and say in "
       "your answer that it was not checked. A change to an existing page: one check uses the new feature from "
       "start to finish, beginning with what it needs (create the category before filtering by it) and ending on "
       "what only it produces (the other item gone); one check replays something that worked before.")  # fmt: skip


# What the page showed at load, with no input. Owner's report, 11/12/2026 (« Mini GTA 3D », production): the game
# opened on « COLLISION », speed 0, and no check said so: the model's checks pressed keys and waited for texts. The
# fact is given with every played set of checks; what it means is the model's to judge (a title and a score are fine,
# an end state is not). Where it comes from: a check of the model's that only waits, else one check of the
# harness's own, ``AT_LOAD_CHECK``, sent alone (no input, no expectation: the runner, v10 as deployed, plays it on a
# fresh load like any other and reports the page's text, ``text_after``). Nothing in Bird Runner changes for it.
# What that costs against a
# runner-side fact read just before the first step: the text is cut at 240 characters (the runner's ``text_after``),
# the values of form fields and the title are not in it, it is read about a second after load rather than at the
# first step of each check, and the probe is one more runner call (a few seconds; see ``run``). A runner that does send
# ``text_before`` / ``text_at_start`` per check (a later version) is read first.
AT_LOAD_CHECK = {"name": "__bird_at_load", "steps": [{"do": "wait", "ms": 0}], "expect": {}}
AT_LOAD = ("Page text at load, before any input: « {text} ». A page must not open on an end or a failure (game "
           "over, collision, lost, an error): if this text shows one, the start is the defect to fix (where the "
           "player and the obstacles are placed, the state the game begins in), before anything else.")
VACUOUS = ("the text « {text} » was already on the page before the first step, so this check passes whatever the "
           "steps do. If that text is a state the steps should cause (an end, a collision, a result), the page "
           "starts in it with no input: fix the page's start. Otherwise correct the check: expect something only "
           "the steps produce")
PREMATURE = ("the final action did not produce the expected visible result. Check whether an earlier step "
             "already showed it. If this action should produce it, fix the interaction and replay the same "
             "steps and assertion. Otherwise test an outcome specific to the final action")

_PAGE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,79}\.html?")  # the runner's own rule (runner.py ``_PAGE``)


def clean(raw) -> list[dict]:
    """The model's checks as the runner takes them: wrong steps dropped, a check with no step or no expectation
    dropped, at most MAX + 1. Never raises."""
    out: list[dict] = []
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict):
            continue
        steps = []
        for st in c.get("steps") if isinstance(c.get("steps"), list) else []:
            if not isinstance(st, dict):
                continue
            do = st.get("do")
            if do == "press":
                key = "Space" if st.get("key") in (" ", "Spacebar") else st.get("key")
                if isinstance(key, str) and len(key) == 1:
                    key = key.lower() if key.isalpha() else key
                times = st.get("times", 1)
                times = times if isinstance(times, int) and not isinstance(times, bool) else 1
                if isinstance(key, str) and _KEY.fullmatch(key):
                    steps.append({"do": "press", "key": key, "times": max(1, min(20, times))})
            elif do == "wait":
                ms = st.get("ms", 300)
                ms = ms if isinstance(ms, int) and not isinstance(ms, bool) else 300
                steps.append({"do": "wait", "ms": max(0, min(1500, ms))})
            elif do == "click" and str(st.get("target") or "").strip():
                steps.append({"do": "click", "target": str(st["target"])[:120]})
            elif do == "type":
                steps.append({"do": "type", "target": str(st.get("target") or "")[:120],
                              "text": str(st.get("text") or "")[:200], "enter": st.get("enter") is True})
        ex = c.get("expect") if isinstance(c.get("expect"), dict) else {}
        expect = {k: str(ex[k])[:120] for k in ("text", "gone") if isinstance(ex.get(k), str) and ex[k].strip()}
        if ex.get("changed") is True:
            expect["changed"] = True
        if isinstance(ex.get("moving"), bool):
            expect["moving"] = ex["moving"]
        if not steps[:STEPS] or not expect:
            continue
        page = str(c.get("page") or "").strip().removeprefix("./")
        page = page if _PAGE.fullmatch(page) and ".." not in page else ""
        out.append({"name": " ".join(str(c.get("name") or "").split())[:80] or f"check {len(out) + 1}",
                    "steps": steps[:STEPS], "expect": expect, **({"page": page} if page else {}),
                    **({"at": "phone"} if c.get("at") == "phone" else {})})
        if len(out) > MAX:
            break
    return out


@dataclass(frozen=True)
class Outcome:
    name: str
    passed: bool
    ran: bool
    why: str = ""
    facts: dict = field(default_factory=dict)
    timed: bool = False  # unfinished or missing receipt: no verdict about the page
    vacuous: bool = False  # its steps act on the page, yet the text it waits for was there before the first one
    not_started: bool = False  # only an explicit pre-action timeout may be retried
    # stated for a phone, and the runner plays at 1280 px only: never sent, so no verdict, nothing that may have
    # started, nothing to resume on this runner (``_NO_PHONE``)
    unplayable: bool = False


_MISSING = "no receipt returned"
_NOT_STARTED = "not run: the check's time was spent"  # check_page.cjs runCheck, before opening the page
# A check stated for a phone and a browser that only plays at 1280 px (a runner whose /healthz lists no
# ``check.accept.at``): a burger menu is hidden on a wide screen, so a failure there says nothing of the page, and a
# pass there says nothing of a phone. Owner's report, 17/12/2026 (a mini-site): « le menu mobile s'ouvre et se ferme »
# failed at desktop width and the model « fixed » a menu that worked. Such a check is not played (review 17/12/2026:
# played and marked « timed », it read as an action that may have started, and blocked every replay of the revision).
_NO_PHONE = "stated for a phone; this browser plays at 1280 px only: not played"
PHONE_W = 360


@dataclass(frozen=True)
class Result:
    """What the browser observed for each check. ``status``: « ran », or « unavailable » with ``reason``
    (runner_off | runner_down | no_browser | runner_old | busy | quota | failed | none | no_results | timeout)."""

    status: str
    reason: str = ""
    outcomes: tuple[Outcome, ...] = ()
    seconds: float = 0.0
    # Request-local pixels. Never include these in lines(), as_dict() or the saved suite.
    after: pagecheck.Shot | None = field(default=None, repr=False, compare=False)

    @property
    def ran(self) -> bool:
        return self.status == "ran"

    @property
    def played(self) -> tuple[Outcome, ...]:
        return tuple(o for o in self.outcomes if not o.timed and not o.unplayable)

    @property
    def phone_only(self) -> tuple[Outcome, ...]:
        """The checks stated for a phone that this runner could not play there (never sent)."""
        return tuple(o for o in self.outcomes if o.unplayable)

    @property
    def skipped(self) -> int:
        return sum(o.timed for o in self.outcomes)

    @property
    def passed(self) -> int:
        return sum(o.passed for o in self.played)

    @property
    def ok(self) -> bool:
        return self.ran and bool(self.played) and all(o.passed for o in self.played)

    def failures(self, limit: int = 6) -> list[str]:
        """One factual line per failed check, for the model and the end gate (English, like pagecheck.problems).
        A check the browser had no time to finish is not one: live 11/12/2026, a three.js game (software WebGL, slow
        captures) had 4 of its 5 checks cut at the 15 s ceiling, reported as failures, and the model spent 14
        check_page calls and 348,000 tokens « fixing » a pause that worked."""
        out = []
        for o in self.played:
            if o.passed:
                continue
            if o.vacuous:
                out.append(f"acceptance check « {o.name} » proves nothing: {o.why}")
                continue
            line = f"acceptance check « {o.name} » failed{_where(o)}: {o.why or 'not run'}"
            seen = o.facts.get("controls")
            if seen:
                line += f" (controls on the page: {', '.join(str(x) for x in seen[:8])})"
            elif o.ran and o.facts.get("text_after"):
                line += f" (page text then: « {str(o.facts['text_after'])[:160]} »)"
            out.append(line)
        return out[:limit]

    def lines(self) -> str:
        """The whole report as the tool result shows it."""
        if not self.outcomes and (self.reason in ("no_results", "timeout") or self.ran):
            why = "the browser request timed out" if self.reason == "timeout" else "the browser returned no results"
            return (f"Acceptance checks unverified: {why}. Actions may have started. "
                    "Do not replay them or infer a page defect from this.")
        if not self.ran:
            return f"Acceptance checks not run ({self.reason})."
        rows = [f"Acceptance checks: {self.passed}/{len(self.played)} passed." if self.played
                else "Acceptance checks unverified: no completed result."]
        rows += [f"- ok{_where(o)}: {o.name}" for o in self.played if o.passed]
        rows += [f"- {x}" for x in self.failures()]
        if self.skipped:
            rows.append("- Incomplete checks are NOT a defect to fix. Do not replay actions that may have started.")
            for o in self.outcomes:
                if o.timed:
                    why = ("no result returned" if o.why == _MISSING else
                           "timed out before starting" if o.not_started else "timed out, action state uncertain")
                    rows.append(f"- {why}: « {o.name} »")
        rows += [f"- not checked on a phone (this browser plays at 1280 px only, where a control only a phone shows is "
                 f"hidden; not played, not a defect: say in your answer that it was not checked): « {o.name} »"
                 for o in self.phone_only]  # fmt: skip
        start = next((o.facts["text_before"] for o in self.played if o.facts.get("text_before")), "")
        if start:
            rows.append(AT_LOAD.format(text=start))
        return "\n".join(rows)

    def as_dict(self) -> dict:
        out = {"status": self.status, "reason": self.reason, "passed": self.passed, "total": len(self.played),
               "failed": [o.name for o in self.played if not o.passed][:6], "skipped": self.skipped}  # fmt: skip
        if self.phone_only:
            out["phone_only"] = [o.name for o in self.phone_only][:6]
        return out


def _where(o: Outcome) -> str:
    """« on a phone (360 px, touch) » for a check the browser played there, so a result is read where it was seen."""
    return f" on a phone ({PHONE_W} px, touch)" if o.facts.get("width") == PHONE_W else ""


def phone(cfg, client=None) -> bool:
    """The runner plays a check at phone width when asked (``check.accept.at`` in /healthz)."""
    accept = ((pagecheck.health(cfg, client) or {}).get("check") or {}).get("accept")
    return isinstance(accept, dict) and "phone" in (accept.get("at") or ())


def unavailable(reason: str) -> Result:
    return Result(status="unavailable", reason=reason)


def offered(cfg, client=None) -> tuple[bool, str]:
    """(the runner plays acceptance checks, why not)."""
    ok, why = pagecheck.available(cfg, client)
    if not ok:
        return False, why
    h = pagecheck.health(cfg, client) or {}
    if not isinstance((h.get("check") or {}).get("accept"), dict):
        return False, "runner_old"  # a runner from before v10
    return True, ""


def parse(got: dict, seconds: float = 0.0, checks: list[dict] | None = None) -> Result:
    """The runner's answer as outcomes. ``checks``: the checks that were sent, in order (the runner answers in
    that order): with them, a check that acts and passed on a text already on the page at load is not a pass."""
    if isinstance(got, dict) and got.get("timed_out") is True and not got.get("accept"):
        return unavailable("timeout")  # the runner can reach its deadline before serialising any rows
    if not isinstance(got, dict) or not got.get("ok") or not isinstance(got.get("accept"), list):
        return unavailable("failed")
    out = []
    for at, row in enumerate(got["accept"][: MAX + 1]):
        if not isinstance(row, dict):
            continue
        sent = checks[at] if checks and at < len(checks) and isinstance(checks[at], dict) else {}
        facts = row.get("facts") if isinstance(row.get("facts"), dict) else {}
        keep = {k: facts[k] for k in ("text_changed", "pixels_changed", "animated", "moving_after", "self_changing",
                                      "text_at_start", "last_step") if isinstance(facts.get(k), bool)}  # fmt: skip
        if isinstance(facts.get("text_before"), str) and facts["text_before"].strip():
            keep["text_before"] = pagecheck._quote(facts["text_before"], 240)
        for k in ("handlers", "width"):
            if isinstance(facts.get(k), int) and not isinstance(facts[k], bool):
                keep[k] = facts[k]
        if isinstance(facts.get("text_after"), str):
            keep["text_after"] = pagecheck._quote(facts["text_after"], 240)
        if isinstance(facts.get("controls"), list):
            keep["controls"] = [pagecheck._quote(x, 40) for x in facts["controls"][:10] if isinstance(x, str)]
        why = pagecheck._quote(row.get("why"), 300)
        # A Playwright timeout while loading can precede the runner's first step and its timeout flag.
        # A timed-out click, however, can indicate a covered or inaccessible control: keep that failure.
        load_timeout = row.get("ran") is False and why.startswith("the check could not run:") and bool(
            re.search(r"\b(?:timeout|timed out)\b", why, re.I))
        o = Outcome(name=pagecheck._quote(row.get("name"), 80), passed=row.get("pass") is True,
                    ran=row.get("ran") is True, why=why, facts=keep,
                    timed=row.get("timeout") is True or load_timeout,
                    not_started=(row.get("timeout") is True and row.get("ran") is False and row.get("pass") is False
                                 and row.get("why") == _NOT_STARTED and row.get("facts") == {}))  # fmt: skip
        out.append(_judged(o, sent))
    if not out:
        return unavailable("no_results")
    return Result(status="ran", outcomes=tuple(out), seconds=float(got.get("duration_ms") or 0) / 1000 or seconds)


def _norm(text) -> str:
    """The runner's ``norm`` (check_page.cjs): lower case, spaces collapsed."""
    return " ".join(str(text or "").lower().split())


def _judged(o: Outcome, sent: dict) -> Outcome:
    """A check that acts (a key, a click, a text typed) and passed on a text that stood on the page before its first
    step: it would pass with the feature broken, and when that text is an end or a failure the page opens on it. Not
    a pass. A check that only waits (« the score is shown ») states what the page shows: it stays as it is; so does
    one that also expects something the steps must cause (changed, gone, moving)."""
    expect = sent.get("expect") if isinstance(sent.get("expect"), dict) else {}
    steps = sent.get("steps") or []
    acted = [x for x in steps if isinstance(x, dict) and x.get("do") != "wait"]
    if not (o.passed and acted and set(expect) == {"text"}):
        return o
    if o.facts.get("text_at_start"):
        return dataclasses.replace(o, passed=False, vacuous=True,
                                   why=VACUOUS.format(text=pagecheck._quote(expect.get("text"), 80)))  # fmt: skip
    # A click after a live preview must produce its own result. Don't treat a
    # final wait as an action, or a legitimate return to the start as broken.
    # _verified_returns can still prove a reset with a separate intermediate state.
    if len(acted) > 1 and steps[-1].get("do") == "click" and o.facts.get("last_step") is False:
        return dataclasses.replace(o, passed=False, vacuous=True, why=PREMATURE)
    return o


def _at_load(o: Outcome, sent: dict, text: str) -> Outcome:
    """``o`` with the page's text at load (``AT_LOAD_CHECK``'s) as its facts, unless the runner sent its own."""
    if not text or "text_before" in o.facts or "text_at_start" in o.facts:
        return o
    want = (sent.get("expect") or {}).get("text") if isinstance(sent.get("expect"), dict) else None
    facts = {**o.facts, "text_before": text}
    if isinstance(want, str) and want.strip():
        facts["text_at_start"] = _norm(want) in _norm(text)
    return _judged(dataclasses.replace(o, facts=facts), sent)


def _before_observation(steps: list[dict]) -> list[dict]:
    """Keep the original action sequence, excluding only waits after its final action for prefix matching."""
    end = len(steps)
    while end and steps[end - 1]["do"] == "wait":
        end -= 1
    return steps[:end]


def _intermediate_probe(checks: list[dict], done: dict[int, Outcome], here: list[bool]) -> tuple[int, dict] | None:
    """Include one missing intermediate state in the existing fresh-page probe, never a new HTTP call."""
    for i, current in done.items():
        sent = checks[i]["steps"]
        steps = _before_observation(sent)
        expected = checks[i]["expect"]
        # last_step measures the literal final step, which can be a wait rather than Submit.
        if (not here[i] or current.timed or not current.ran or not (current.passed or current.vacuous)
                or (len(steps) == len(sent) and current.facts.get("last_step") is True)
                or set(expected) != {"text"} or len(steps) != 2 or steps[0]["do"] != "type"
                or steps[0].get("enter") or steps[1]["do"] != "click"):
            continue
        if any(here[j] and c["steps"] == steps[:1] for j, c in enumerate(checks)):
            continue
        return i, {"name": "__bird_after_input", "steps": steps[:1], "expect": {"gone": expected["text"]}}
    return None


def _verified_returns(checks: list[dict], results: dict[int, Outcome], probe: tuple[int, Outcome] | None) -> None:
    """A reset can legitimately end on the starting text. Require two observed executions.

    On the same page, typing must replace that text with a distinct expected result.
    Repeating the identical input and clicking must restore the whole initial text.
    Never infer absence from the runner's 240-character excerpts or a timed-out check.
    """
    for i, current in results.items():
        steps = _before_observation(checks[i]["steps"])
        if (not current.vacuous or current.timed or not current.ran or len(steps) != 2
                or steps[0]["do"] != "type" or steps[1]["do"] != "click"):
            continue
        initial = current.facts.get("text_before", "")
        final = current.facts.get("text_after", "")
        want = _norm(checks[i]["expect"].get("text"))
        if (not want or want not in _norm(initial) or _norm(initial) != _norm(final)
                or max(len(initial), len(final)) >= 240):
            continue
        if probe and probe[0] == i:
            middle = probe[1]
            typed = middle.facts.get("text_after", "")
            if (middle.ran and middle.passed and not middle.timed and middle.name == "__bird_after_input"
                    and middle.facts.get("text_changed") is True and 0 < len(typed) < 240
                    and want not in _norm(typed) and _norm(middle.facts.get("text_before", initial)) == _norm(initial)):
                results[i] = dataclasses.replace(current, passed=True, why="", vacuous=False,
                                                 facts={**current.facts, "return_verified": True})
            continue
        for j, prior in results.items():
            if (not prior.passed or prior.timed or not prior.ran or checks[j].get("page") != checks[i].get("page")
                    or checks[j].get("at") != checks[i].get("at")
                    or checks[j]["steps"] != steps[:-1] or prior.facts.get("text_changed") is not True
                    or _norm(prior.facts.get("text_before")) != _norm(initial)):
                continue
            intermediate = prior.facts.get("text_after", "")
            other = _norm(checks[j]["expect"].get("text"))
            if (len(intermediate) < 240 and other and other in _norm(intermediate)
                    and other not in _norm(initial) and want not in _norm(intermediate)):
                results[i] = dataclasses.replace(current, passed=True, why="", vacuous=False,
                                                 facts={**current.facts, "return_verified": True})
                break


ROUNDS = 3  # runner calls for one set of checks: the ones a call had no time for are played in the next
LOAD_WAIT_MS = 500  # a check of the model's that only waits this long in all still reads the page as it opened


def _untouched(check: dict) -> bool:
    """A check (``clean``'s) that leaves the page as it opened: waits only, LOAD_WAIT_MS at most in all, and no
    « changed » expected (the runner then watches the page for a second before the first step)."""
    steps = check.get("steps") or []
    return (all(st.get("do") == "wait" for st in steps) and sum(int(st.get("ms") or 0) for st in steps) <= LOAD_WAIT_MS
            and not (check.get("expect") or {}).get("changed"))  # fmt: skip


def _preview_pair(batch: list[dict]) -> list[dict]:
    """Pair the existing first action with a passive baseline, without changing its assertion."""
    from birds.workshop.preview_stdio import flow_checks, launch_with_waits

    first = batch[0]
    # The runner groups two loads at a time (an ordinary two-item batch is serial).
    # Never add a scheduling group, replace an action or trigger its separate touch replay.
    launch = launch_with_waits(first)
    if (len(batch) not in (1, 2, 3, 5) or first.get("page") or first.get("at") or (not launch and len(first["steps"]) != 1)
            or any(c["name"] in ("before", "after") for c in batch[1:])):
        return []
    step = dict(first["steps"][0])
    if step["do"] not in ("click", "press") or step.pop("times", 1) != 1 or step.get("key") == "Tab":
        return []
    if re.search(r"password|passcode|secret|credential|token|mot de passe|api[_-]?key|e-?mail|@", step.get("target", ""), re.I):
        return []
    try:
        before, _ = flow_checks({"steps": [step], "expect": {"changed": True} if launch else first["expect"]})
    except ValueError:
        return []
    return [before, {**first, "name": "after"}, *batch[1:]]


def run(cfg, doc: dict, frame: tuple[str, str], checks: list[dict], *, session: str = "", client=None, ctx=None,
        preview: bool = False) -> Result:
    """Play ``checks`` (``clean``'s) on ``doc`` in Bird Runner's browser. Never raises. The checks a call's 15 s had
    no time even to start can be sent again, up to ``ROUNDS`` calls. Missing results never authorize a replay."""
    checks = clean(checks)
    if not checks:
        return unavailable("none")
    if getattr(cfg, "runner_lease", None):
        if not pagecheck.previewable(doc):
            return unavailable("not_page")
        session = session or runner.session_of(cfg)
        try:
            cfg = runner.endpoint(cfg)
        except runner.RunnerError:
            return unavailable("runner_down")
    ok, why = offered(cfg, client)
    if not ok:
        return unavailable(why)
    if not pagecheck.previewable(doc):
        return unavailable("not_page")
    # « at »: sent only to a runner that says it plays there. Otherwise the check is not played (``_NO_PHONE``):
    # neither a defect nor a pass invented by the width, and never an action whose state is uncertain.
    narrow = {i for i, c in enumerate(checks) if c.get("at")}
    unplayable = narrow if narrow and not phone(cfg, client) else set()
    t0 = time.monotonic()
    done: dict[int, Outcome] = {i: Outcome(checks[i]["name"], passed=False, ran=False, why=_NO_PHONE, unplayable=True)
                                for i in unplayable}  # fmt: skip
    todo = [i for i in range(len(checks)) if i not in unplayable]
    # The page with no input. A check of the model's own that only waits already shows it (« the game runs by
    # itself »): its text is used, nothing is added. An optional paired preview can supply the same baseline.
    # Otherwise ``AT_LOAD_CHECK`` is played ALONE, in a call of its
    # own after the model's checks, when they left a call of ``ROUNDS`` unused: the runner shares a call's 15 s out
    # evenly between the checks it is sent, and on a heavy page (three.js in software WebGL) one more check in the
    # same call left none of them time to finish (micro measure 11/12/2026: probe first, 5 checks sent, 0 played;
    # probe last, never played). Alone, it costs nothing to the model's checks: one more runner call, a few seconds.
    # Only a short wait counts (review 12/12/2026): after three waits of 1.5 s an idle snake has reached its wall,
    # and « GAME OVER » read then is not what the page opened on. The text is the entry page's: a check that plays
    # on another page of a site is not judged by it, nor is a check played on a phone (review 17/12/2026: « Contact »
    # stands in the wide page's nav, a phone shows it once the burger opened it). Those keep the runner's own facts.
    entry = str(((doc or {}).get("code") or {}).get("entry") or "")
    here = [(not c.get("page") or c["page"] == entry) and not c.get("at") for c in checks]
    idle = next((i for i, c in enumerate(checks) if here[i] and _untouched(c)), None)
    # Forms have their own intermediate-state probe, and no typed value belongs in a preview.
    preview = preview and idle is None and not any(s["do"] == "type" for c in checks for s in c["steps"])
    # Software WebGL can spend almost the entire runner deadline on a single action.
    # Split up front within the same request cap, preserving the original order and receipts.
    files = (doc.get("code") or {}).get("files") or []
    animated = bool(files) and pagecheck._animated(files)
    calls = 0
    reason = ""
    after = None
    load_text = ""
    for _ in range(ROUNDS if todo else 0):
        if ctx is not None and not pagecheck._can_check(ctx, retry=True):
            reason = "time"
            break
        size = (len(todo) + ROUNDS - calls - 1) // (ROUNDS - calls) if animated else len(todo)
        sent, later = todo[:size], todo[size:]
        batch = [checks[i] for i in sent]
        paired = _preview_pair(batch) if preview and not calls else []
        if paired:
            got = _post(cfg, doc, frame, paired, session, client, preview=True)
            if got.outcomes:
                baseline, *outcomes = got.outcomes
                if baseline.ran and not baseline.timed and baseline.facts.get("text_changed") is not True:
                    load_text = str(baseline.facts.get("text_after") or "")
                if outcomes:
                    outcomes[0] = dataclasses.replace(outcomes[0], name=batch[0]["name"])
                    after = got.after
                got = dataclasses.replace(got, outcomes=tuple(outcomes))
        else:
            got = _post(cfg, doc, frame, batch, session, client)
        calls += 1
        if not got.ran:
            if all(o.unplayable for o in done.values()) and not later:  # nothing played yet: as it is
                return got
            reason = got.reason
        progress = False
        for i, o in zip(sent, got.outcomes, strict=False):
            done[i] = o
            progress = progress or not o.timed
        # A missing receipt on a retry invalidates any earlier "not started" evidence.
        for i in sent[len(got.outcomes):]:
            done[i] = Outcome(checks[i]["name"], passed=False, ran=False, why=_MISSING, timed=True)
        todo = later + [i for i in sent if done[i].not_started]
        if not todo or (not progress and not later) or (not got.ran and reason != "timeout"):
            break
    for i in todo:
        done.setdefault(i, Outcome(checks[i]["name"], passed=False, ran=False, why=_NOT_STARTED, timed=True,
                                   not_started=True))
    probe = None
    if idle is not None and idle in done and done[idle].ran and not done[idle].timed:
        load_text = str(done[idle].facts.get("text_after") or "")
    elif (idle is None and not load_text and calls and calls < ROUNDS and not any(o.timed for o in done.values())
          and (ctx is None or pagecheck._can_check(ctx, retry=True))):
        candidate = _intermediate_probe(checks, done, here)
        probes = [AT_LOAD_CHECK] + ([candidate[1]] if candidate else [])
        mine = _post(cfg, doc, frame, probes, session, client)
        o = mine.outcomes[0] if mine.ran and mine.outcomes else None
        if o is not None and o.ran and not o.timed:
            load_text = str(o.facts.get("text_after") or "")
            if candidate and len(mine.outcomes) == 2:
                probe = (candidate[0], mine.outcomes[1])
    judged = {i: _at_load(done[i], checks[i], load_text if here[i] else "") for i in sorted(done)}
    # Older runners have no last_step. The existing pre-click probe can still
    # disprove a submission, but a truncated excerpt can never prove absence.
    if probe:
        index, middle = probe
        outcome = judged[index]
        if (outcome.passed and middle.name == "__bird_after_input" and middle.ran and not middle.timed
                and not middle.passed and _norm(checks[index]["expect"]["text"]) in _norm(middle.facts.get("text_after"))):
            judged[index] = dataclasses.replace(outcome, passed=False, vacuous=True, why=PREMATURE)
    _verified_returns(checks, judged, probe)
    first = judged[0]
    out = Result(status="ran", reason=reason, outcomes=tuple(judged.values()), seconds=time.monotonic() - t0,
                 after=after if first.ran and first.passed and not first.timed and not first.vacuous else None)
    _LOG.info("acceptance: %d passed, %d completed, %d unverified, %.1fs",
              out.passed, len(out.played), out.skipped, out.seconds)
    return out


def _post(cfg, doc: dict, frame: tuple[str, str], checks: list[dict], session: str, client, *,
          preview: bool = False) -> Result:
    t0 = time.monotonic()
    try:
        body = pagecheck.request_body(doc, frame, session or runner.session_of(cfg), 0, RUN_S)
    except OSError:
        return unavailable("failed")
    body.update(widths=[1280], shot=0, clicks=False, accept=checks)
    if preview:
        body.update(shots=[1280], after_shot=True)
    post = client.post if client is not None else httpx.post
    kw = {} if client is not None else {"follow_redirects": False}
    try:
        r = post(str(cfg.runner_url).rstrip("/") + "/v1/check-page", json=body,
                 headers={"Authorization": f"Bearer {cfg.runner_token}"},
                 timeout=httpx.Timeout(RUN_S + 10.0, connect=runner.CONNECT_S), **kw)  # fmt: skip
    except httpx.TimeoutException:
        return unavailable("timeout")
    except httpx.HTTPError as e:
        _LOG.info("acceptance: runner unreachable (%s)", type(e).__name__)
        return unavailable("runner_down")
    try:
        got = r.json()
    except ValueError:
        got = None
    if r.status_code in (408, 504) or (isinstance(got, dict) and got.get("timed_out") is True and not got.get("accept")):
        return unavailable("timeout")
    if r.status_code != 200 or not isinstance(got, dict) or not got.get("ok"):
        code = (got or {}).get("error") if isinstance(got, dict) else ""
        return unavailable({"busy": "busy", "session_quota": "quota", "no_browser": "no_browser"}.get(code or "", "failed"))
    # The runner can return a prefix if its budget expired. Never zip back a
    # missing, shifted or reordered row onto the wrong action or its probe.
    rows = got.get("accept")
    if (not isinstance(rows, list) or len(rows) > len(checks)
            or any(not isinstance(row, dict) or row.get("name") != check["name"]
                   or (row.get("pass") is True and row.get("ran") is not True)
                   for row, check in zip(rows, checks, strict=False))):
        return unavailable("failed")
    result = parse(got, time.monotonic() - t0, checks)
    if preview and len(rows) == len(checks) and not result.skipped:
        # Enforce the same before/after evidence and image checks as Atelier, using
        # only the receipts from this HTTP response. An old runner may supply none.
        measured = pagecheck.parse(got, checks=checks)
        if measured.checked and measured.rendered and not measured.errors_total:
            result = dataclasses.replace(result, after=next((s for s in measured.shots if s.after), None))
    return result
