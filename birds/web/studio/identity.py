"""Who is using Bird AI Studio: a signed-in person (Bird accounts, ``birds/web/accounts.py``) or a visitor.

The accounts module is built on another branch; this adapter codes against its interface
(``current_user(request) -> User | None`` with ``id``, ``email``, ``tier``) and falls back to the anonymous, local
mode when the module is absent or fails: the Studio then keeps everything in the visitor's browser.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@dataclass(frozen=True)
class Identity:
    user_id: str | None = None
    email: str | None = None
    tier: str | None = None

    @property
    def signed_in(self) -> bool:
        return self.user_id is not None

    @property
    def owner(self) -> str:
        """The owner a sealed secret is bound to: the account, or « browser » for a visitor (seal.py)."""
        return f"user:{self.user_id}" if self.user_id else "browser"


ANONYMOUS = Identity()


def _accounts():
    try:
        from birds.web import accounts  # noqa: PLC0415 - optional: another branch provides it
    except ImportError:
        return None
    return accounts if hasattr(accounts, "current_user") else None


def accounts_available() -> bool:
    return _accounts() is not None


def current(request) -> Identity:
    """The signed-in person, or ANONYMOUS (no accounts module, no session, or an error while reading it)."""
    mod = _accounts()
    if mod is None:
        return ANONYMOUS
    try:
        user = mod.current_user(request)
    except Exception:  # noqa: BLE001 - an accounts failure never breaks the Studio: it falls back to local mode
        return ANONYMOUS
    uid = str(getattr(user, "id", "") or "").lower() if user is not None else ""
    if not _UUID.match(uid):
        return ANONYMOUS
    email = getattr(user, "email", None)
    tier = getattr(user, "tier", None)
    return Identity(uid, str(email) if email else None, str(tier) if tier else None)
