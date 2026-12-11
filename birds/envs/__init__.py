"""Bird environments: the saved policy a piece of work runs under (docs/ENVIRONMENTS.md).

An environment is a policy (network level, non-secret variables, setup script, limits), never a machine: ``model``
holds the object, its validation and the signed confirmation that is the only way to change one; ``route`` says
which runner serves a call (today's shared runner by default); ``snapshot`` builds what the Session panel shows.
Decision of 11/12/2026: docs/audit/2026-12-11/env-DECISION.md.
"""

from . import model, route, snapshot

__all__ = ["model", "route", "snapshot"]
