"""Which of Bird's modes run on Bird's engine, and the budgets of one engine turn (DESIGN § 3.5, § 5.1).

``BIRD_ENGINE_MODES`` is the single switch: a comma-separated list taken from ``agent``, ``work`` (= ``work-code``
and ``work-docs``), ``work-code``, ``work-docs``, ``studio``, ``atelier`` and ``chat`` (every conversation, v2). Each
item may carry ``:owner``, which opens it to the owner's accounts only (the rule of ``birds/envs/route.allowed``).
The older ``BIRD_ATELIER_ENGINE=upstream`` counts as ``atelier``. Empty in production until a mode's bench and its
adversarial review pass (D11): an unknown word is ignored, never a mode switched on by mistake.

``BIRD_ENGINE_BUDGETS`` (JSON, per mode) changes the budgets below; a value outside its bounds keeps the default.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace

SWITCH = "BIRD_ENGINE_MODES"
LEGACY = "BIRD_ATELIER_ENGINE"
MODES = ("agent", "work-code", "work-docs", "studio", "atelier", "chat")
GROUPS = {"work": ("work-code", "work-docs")}


@dataclass(frozen=True)
class Budget:
    """One engine turn's ceilings: model generations, tool calls (Bird's tools through MCP and the engine's own),
    wall-clock seconds, and the bytes of files Bird's tools may store for the turn (DESIGN § 3.2: 25 MB)."""

    generations: int
    calls: int
    seconds: int
    file_bytes: int = 25_000_000
    per_minute: int = 60  # Bird's tool calls per minute of one turn (DESIGN § 3.2)


BUDGETS = {
    "agent": Budget(40, 60, 900),
    "work-code": Budget(60, 120, 1800),
    "work-docs": Budget(40, 60, 900),
    "studio": Budget(12, 12, 120),
    "atelier": Budget(60, 120, 1800),
    "chat": Budget(12, 16, 180),
}
_BOUNDS = {"generations": (1, 400), "calls": (1, 1000), "seconds": (10, 7200), "file_bytes": (0, 100_000_000),
           "per_minute": (1, 600)}  # fmt: skip


def parse(raw: str | None) -> dict[str, str]:
    """{mode: "1" | "owner"} of a ``BIRD_ENGINE_MODES`` value. « all » never opens anything: modes are named."""
    out: dict[str, str] = {}
    for part in str(raw or "").replace(";", ",").split(","):
        word, _, who = part.strip().lower().partition(":")
        if not word:
            continue
        level = "owner" if who.strip() == "owner" else "1" if not who.strip() else None
        if level is None:
            continue
        for mode in GROUPS.get(word, (word,)):
            if mode in MODES and out.get(mode) != "1":  # « agent:owner, agent »: the wider wins
                out[mode] = level
    return out


def modes(env=None) -> dict[str, str]:
    env = os.environ if env is None else env
    out = parse(env.get(SWITCH))
    if str(env.get(LEGACY) or "").strip().lower() == "upstream" and out.get("atelier") != "1":
        out["atelier"] = "1"
    return out


def on(mode: str, *, owner: bool = False, env=None) -> bool:
    level = modes(env).get(mode)
    return level == "1" or (level == "owner" and owner)


def any_on(env=None) -> bool:
    """At least one mode is switched on (for anyone): the MCP route answers only then."""
    return bool(modes(env))


def budget(mode: str, env=None) -> Budget:
    env = os.environ if env is None else env
    base = BUDGETS.get(mode, BUDGETS["agent"])
    try:
        raw = json.loads(env.get("BIRD_ENGINE_BUDGETS") or "{}")
    except ValueError:
        return base
    mine = raw.get(mode) if isinstance(raw, dict) else None
    if not isinstance(mine, dict):
        return base
    kept = {k: int(v) for k, v in mine.items() if k in _BOUNDS and isinstance(v, int) and not isinstance(v, bool)
            and _BOUNDS[k][0] <= v <= _BOUNDS[k][1]}  # fmt: skip
    return replace(base, **kept)


def context_tokens(env=None) -> int:
    """The engine's context window (D10): 65 536 by default, 32 768 to 262 144 accepted."""
    env = os.environ if env is None else env
    try:
        v = int(str(env.get("BIRD_ENGINE_CONTEXT") or "65536").strip())
    except ValueError:
        return 65536
    return v if 32768 <= v <= 262144 else 65536


def slots(env=None) -> int:
    """Engine generations at once over all machines (C4): 1 by default, so the chat keeps one of the 2 slots."""
    env = os.environ if env is None else env
    try:
        v = int(str(env.get("BIRD_ENGINE_SLOTS") or "1").strip())
    except ValueError:
        return 1
    return v if 1 <= v <= 16 else 1
