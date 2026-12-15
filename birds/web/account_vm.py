"""Private chat and Office registry settings. Each project keeps its own policy."""
from __future__ import annotations

import hashlib
from dataclasses import replace

from birds.workshop import policy, store


def _record(owner, enabled):
    account = store.account_id(owner)
    if not account:
        raise store.StoreError("not_found")
    # Account-scoped stable ID, not tied to signing-key rotation. No global
    # default flag: this preference must never override a code project.
    key = hashlib.sha256(("chat-packages-v1:" + account).encode()).hexdigest()[:16]
    return replace(policy.BUILTIN["atelier"], id="env_" + key, name="Chat & Office",
                   network="packages" if enabled else "none")


def read(manager, owner):
    db = getattr(manager, "store", None)
    if db is None:  # standalone runners with no persistent settings
        return policy.BUILTIN["atelier"]
    default = _record(owner, True)
    rows = db.call("list", store.account_id(owner), {}).get("environments")
    if not isinstance(rows, list) or not all(isinstance(row, dict) and row.get("id") for row in rows):
        raise store.StoreError("store_error")
    matches = [row for row in rows if row["id"] == default.id]
    if not matches:
        return default
    current = matches[0]
    expected = _record(owner, current.get("network") == "packages")
    if len(matches) != 1 or any(current.get(k) != v for k, v in policy.to_record(expected).items()):
        raise store.StoreError("store_error")
    return expected


def save(manager, owner, enabled):
    if type(enabled) is not bool:
        raise ValueError("packages")
    store.save_policy(manager.store, owner, _record(owner, enabled))
    if read(manager, owner).packages != enabled:
        raise store.StoreError("conflict")
