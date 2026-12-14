"""Bird 35B's own ``run_python`` description: compute, don't guess (docs/measures/runner-agent-2026-12-10.md).

The trained schema (``birds/tools.py``) says « calculations that are not trivial to do mentally », which invites the
model to work interest, dates and statistics out in its head. The 35B (``Autonomy.py_prompt``, ``LOOSE``) is offered
the same tool, same name, same place in the list, same parameters, with this description instead: Python for every
figure beyond simple mental arithmetic and to check a total or a claim. Only the description text changes, so the
tool list and the prompt prefix keep their shape; Bird S 4B's prompt stays byte-identical (``tests/test_pytool.py``).

``BIRD_PY_PROMPT=0|1`` overrides the profile (the before/after measure, ``scripts/runner_agent_eval.py``);
production never sets it.
"""

from __future__ import annotations

import copy
import os

DESCRIPTION = (
    "Run Python 3 in Bird's sandbox and return what it prints. No network; numpy, pandas, scipy, sympy and "
    "matplotlib are available. Use it for every figure beyond simple mental arithmetic (percentages, interest and "
    "loans, dates and weekdays, unit conversions, statistics, sums of a table) and to check a total or a claim by "
    "computing it. Print each result with a label. Save plots as PNG. "
    "On Bird Runner create ./work/ for intermediate files. /tmp can disappear between calls. "
    "Not for what another tool already answers."
)
STATE_SENTENCE = (
    "Variables, functions and imports are kept between calls in this conversation for 30 minutes, as in a notebook."
)


def _env(name: str) -> bool | None:
    return {"0": False, "1": True}.get(os.environ.get(name, "").strip())


def enabled(cfg) -> bool:
    """The 35B's description is offered: ``BIRD_PY_PROMPT`` ('0'/'1') wins when set, else ``cfg.py_prompt``."""
    forced = _env("BIRD_PY_PROMPT")
    return bool(getattr(cfg, "py_prompt", False)) if forced is None else forced


def state_on(cfg) -> bool:
    """Python state really is kept between calls (``birds/harness/pystate.py``): only then is it said."""
    try:
        from birds.harness import pystate
    except ImportError:  # the state wrapper is not in this build: never promise it
        return False
    return bool(pystate.enabled(cfg))


def description(cfg) -> str:
    return f"{DESCRIPTION} {STATE_SENTENCE}" if state_on(cfg) else DESCRIPTION


def schema_for(cfg, schema: dict) -> dict:
    """A deep copy of the trained ``run_python`` schema with only ``function.description`` replaced."""
    out = copy.deepcopy(schema)
    out["function"]["description"] = description(cfg)
    return out


def tools_for(cfg, tools: list[dict]) -> list[dict]:
    """``tools`` with run_python's schema swapped when the description is on: same order, same names; neither the
    list given nor any schema in it is mutated."""
    if not enabled(cfg):
        return tools
    return [schema_for(cfg, t) if t["function"]["name"] == "run_python" else t for t in tools]
