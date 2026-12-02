"""The signed-in person, for the « Clés API » routes, whether or not the accounts system is installed.

Bird's accounts (``birds/web/accounts.py``: Supabase e-mail codes, session cookie ``bird_s``) live on their own
branch. This adapter tries, in order: ``accounts.current_user(request)``, then ``app.state.account_of(request)``
(the hook the accounts module registers), and answers ``None`` when neither exists. Without accounts the key
routes answer 404: nothing to sign in to, nothing to show.
"""

from __future__ import annotations

try:  # pragma: no cover - depends on the accounts branch being merged
    from . import accounts  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover
    accounts = None


def enabled(app) -> bool:
    """Is there an accounts system on this deployment."""
    acc = getattr(app.state, "accounts", None)
    if acc is not None:  # the accounts module (merged): it always registers account_of, so its own flag decides
        return bool(getattr(acc, "enabled", False))
    return getattr(app.state, "account_of", None) is not None


def member(request):
    """The signed-in person (with ``id`` = auth.users.id and ``email``), or None."""
    fn = getattr(accounts, "current_user", None) if accounts is not None else None
    if fn is not None:
        try:
            got = fn(request)
        except Exception:  # noqa: BLE001 - a broken session reads as signed out
            got = None
        if got is not None:
            return got
    resolve = getattr(request.app.state, "account_of", None)
    if resolve is None:
        return None
    try:
        return resolve(request)
    except Exception:  # noqa: BLE001
        return None


def member_id(m) -> str | None:
    uid = getattr(m, "id", None) if not isinstance(m, dict) else m.get("id")
    return str(uid) if uid else None
