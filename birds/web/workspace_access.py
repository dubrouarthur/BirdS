"""Private workspaces are granted by the account's current server-side plan only."""

from __future__ import annotations

from dataclasses import dataclass

_PRIVATE = frozenset({"essential", "plus", "pro", "max"})


def private_eligible(plan) -> bool:
    """Accept an authoritative plan ID, quota Limits or server-side BirdCloud offer.

    A session's tier, administrator status or a plan named in a request is not an entitlement.
    """
    key = plan if isinstance(plan, str) else (
        plan.get("plan_id") if isinstance(plan, dict) else getattr(plan, "id", None))
    return isinstance(key, str) and key in _PRIVATE


@dataclass(frozen=True)
class Grant:
    uid: str
    plan_id: str


def from_quota(member, usage) -> Grant | None:
    """Use the same assignment snapshot as the atomic charge, even on a continuation."""
    plan = getattr(usage, "plan", None)
    uid = getattr(member, "id", None)
    if not uid or not private_eligible(getattr(plan, "id", None)):
        return None
    return Grant(uid, plan.id)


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
