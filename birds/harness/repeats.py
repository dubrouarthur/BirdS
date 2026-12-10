"""The repetition ladder for Bird's stateful runner tools (``run_python``, ``run_command``): escalate, never one strike.

The chat loop's repeat guard (``Agent.run``) refuses a call already made with the same arguments, withdraws the tool and
stops the run with ``stop_reason="loop"`` at the second repeat. That is right for a search or a card (the same search
gives the same result), wrong for a program or a command on Bird Runner: the sandbox keeps files (and, with
``pystate``, Python variables) between calls, so the very same ``pytest`` or ``python check.py`` after a change is new
work, and a sampling program gives a new draw. Agentic models that lean on a sandbox (Kimi Code,
``toolDedupe/toolDedupeService.ts``, MIT; ideas only) let such calls run and escalate instead:

==========  ======================================================================================================
in a row    what the harness does (n = the same call written in n consecutive generations, the first one counted)
==========  ======================================================================================================
1-2         runs, nothing said
3-4         runs; its result ends with « say in one sentence what new information you expect from it »
5-7         runs; « choose: a different check that could prove the result wrong, ask the user, or conclude »
8-11        not run: « write the final answer now, in text, from the results above »
12          the run stops (``stop_reason="loop"``), as the one-strike guard did, but eleven calls later
==========  ======================================================================================================

A generation that does not write the call resets its count. The ladder only covers ``STATEFUL``; every other tool keeps
the one-strike guard. Off by default (Bird S 4B unchanged); ``Autonomy.repeat_ladder`` (``LOOSE``: the 35B) turns it
on, ``BIRD_REPEAT_LADDER=0|1`` overrides for a measure; production never sets it.

Coordination with the repeat guard of unsloth2 lot A (``RERUN_AFTER_WORK`` / ``Agent._mark``, which makes a read or a
test new work again *after a change*): that guard decides whether a call is a repeat at all; this ladder decides what
happens to a stateful runner call that *is* one. ``exempt(keys)`` is the only thing the guard needs from here: the keys
it must not refuse because the ladder owns them.
"""

from __future__ import annotations

import os

STATEFUL = frozenset({"run_python", "run_command"})
NOTE_AT, CHOOSE_AT, HOLD_AT, STOP_AT = 3, 5, 8, 12

_NOTE = (
    "Note: this is the {nth} identical {name} call in a row. Before running it again, write one sentence on what new "
    "information you expect from it; if none, use the results above."
)
_CHOOSE = (
    "Note: {n} identical {name} calls in a row. Choose now: run a different check that could prove the result wrong, "
    "ask the user for the missing input, or conclude with what the results above show."
)
_HOLD = (
    "Not run: {n} identical {name} calls in a row. Write the final answer now, in text, from the results above; no "
    "more calls of {name} with these arguments."
)


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def enabled(cfg) -> bool:
    """``BIRD_REPEAT_LADDER`` ('0'/'1') wins when set, else ``cfg.repeat_ladder``."""
    forced = {"0": False, "1": True}.get(os.environ.get("BIRD_REPEAT_LADDER", "").strip())
    return bool(getattr(cfg, "repeat_ladder", False)) if forced is None else forced


def tool_of(key: str) -> str:
    """The tool of a repeat-guard key (``repair.canonical``: « name {json} »)."""
    return key.split(" ", 1)[0]


class Ladder:
    """Consecutive identical calls of the stateful runner tools, per key (``repair.canonical``), for one run."""

    def __init__(self, on: bool, counts: dict | None = None):
        self.on = on
        self.counts: dict[str, int] = {str(k): int(v) for k, v in (counts or {}).items() if on}

    def step(self, keys: list[str]) -> dict[str, int]:
        """A generation wrote ``keys`` (deduplicated): the count of each stateful key in a row, others reset."""
        if not self.on:
            return {}
        mine = {k for k in keys if tool_of(k) in STATEFUL}
        self.counts = {k: self.counts.get(k, 0) + 1 for k in mine}
        return dict(self.counts)

    def exempt(self, keys: list[str]) -> set[str]:
        """The keys the one-strike guard must leave to the ladder."""
        return {k for k in keys if k in self.counts} if self.on else set()

    def stop(self) -> bool:
        """A call written STOP_AT times in a row: the run ends (``stop_reason="loop"``)."""
        return any(n >= STOP_AT for n in self.counts.values())

    def held(self, key: str) -> int:
        """> 0 when this call is not run (HOLD_AT or more in a row): its count."""
        n = self.counts.get(key, 0)
        return n if n >= HOLD_AT else 0

    def hold_text(self, key: str) -> str:
        return _HOLD.format(n=self.counts.get(key, 0), name=tool_of(key))

    def note(self, key: str) -> str:
        """What ends the result of a call that ran (3-7 in a row), '' otherwise."""
        n, name = self.counts.get(key, 0), tool_of(key)
        if n >= HOLD_AT or n < NOTE_AT:
            return ""
        return (_CHOOSE if n >= CHOOSE_AT else _NOTE).format(n=n, nth=_ordinal(n), name=name)

    def state(self) -> dict[str, int]:
        """For a paused run (``run.state``), restored by ``Ladder(on, counts)``."""
        return dict(self.counts)
