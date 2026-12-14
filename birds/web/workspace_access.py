"""Private workspaces are granted by the account's current server-side plan only."""

from __future__ import annotations

from dataclasses import dataclass

_PRIVATE = frozenset({"essential", "plus", "pro", "max"})


def private_eligible(plan, *, addin=False) -> bool:
    """Accept an authoritative plan ID, quota Limits or server-side BirdCloud offer.

    A session's tier, administrator status or a plan named in a request is not an entitlement.
    """
    key = plan if isinstance(plan, str) else (
        plan.get("plan_id") if isinstance(plan, dict) else getattr(plan, "id", None))
    if not isinstance(key, str) or not key or key in ("anon", "free"):
        return False
    # The plan is a validated server-side snapshot, never a request dictionary.
    # Explicitly disabled always wins, including for previously dedicated projects.
    access = getattr(plan, "access", None)
    if getattr(access, "sandbox", None) is False:
        return False
    # A linked Microsoft 365 pane has its own entitlement. Never turn it into chat access.
    if addin and getattr(access, "office", None) is not True:
        return False
    if not addin and not getattr(access, "chat", True):
        return False
    if getattr(plan, "tier", None) == "anon":
        return False
    if not hasattr(plan, "price_cents"):
        return key in _PRIVATE
    return type(plan.price_cents) is int and plan.price_cents > 0


@dataclass(frozen=True)
class Grant:
    uid: str
    plan_id: str
    paid: bool = False  # custom plan confirmed by from_quota, not by a client or a cached tier
    required: bool = False  # an explicitly dedicated plan must never execute on a shared runner
    limit: int | None = None  # a verified offer only, never supplied by a chat client

    @property
    def eligible(self):
        return private_eligible(self.plan_id) or (self.paid and self.plan_id not in ("free", "anon", ""))


def private_capacity(plan, *, addin=False) -> int:
    """Concurrent private workspaces permitted by this plan, independent of fleet availability."""
    if not private_eligible(plan, addin=addin):
        return 0
    limit = getattr(getattr(plan, "access", None), "sandbox_limit", None)
    if limit is None:
        limit = {"pro": 4, "max": 6}.get(plan.id, 2)
    return limit if type(limit) is int and 1 <= limit <= 10 else 1


def from_quota(member, usage, *, addin=False) -> Grant | None:
    """Use the same assignment snapshot as the atomic charge, even on a continuation."""
    plan = getattr(usage, "plan", None)
    uid = getattr(member, "id", None)
    if not uid or not (limit := private_capacity(plan, addin=addin)):
        return None
    access = getattr(plan, "access", None)
    return Grant(uid, plan.id, paid=plan.id not in _PRIVATE, limit=limit,
                 required=getattr(access, "sandbox", None) is True)


def for_panel(request, uid) -> Grant | None:
    """The panel has no charge. Refresh the plan with a zero-unit read before any project lock."""
    if not uid:
        return None
    state = request.app.state
    try:
        accounts = state.accounts
        member = state.account_of(request)
        if not accounts.enabled or member is None or member.id != uid:
            return None
        policy = accounts.policy(member)
        if policy is None:
            return None
        return from_quota(member, accounts.usage(member, policy, state.quota_clock(), fresh=True))
    except Exception:  # noqa: BLE001 - a plan outage must not disclose a private VM or hide the Git history
        return None
