"""Bird's agent harness: a small bounded tool loop with guardrails enforced in code (see docs/HARNESS.md)."""

from typing import TYPE_CHECKING

from birds.harness.config import Config, Context
from birds.harness.llm import CompletionsClient, FakeClient, LocalClient

if TYPE_CHECKING:
    from birds.harness.agent import Agent, Run, Step


def __getattr__(name: str):
    """Keep importing a config, guard or chat helper independent of the full planning and repair loop."""
    if name not in ("Agent", "Run", "Step"):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from birds.harness.agent import Agent, Run, Step

    globals().update(Agent=Agent, Run=Run, Step=Step)
    return globals()[name]


__all__ = ["Agent", "CompletionsClient", "Config", "Context", "FakeClient", "LocalClient", "Run", "Step"]
