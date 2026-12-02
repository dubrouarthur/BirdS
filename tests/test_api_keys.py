"""API keys (birds/web/api_keys.py): format, HMAC with the pepper, cache TTL, the 5-key cap, beta required."""

from __future__ import annotations

import hashlib
import hmac

from birds.web.api_keys import (
    KEY_RE,
    KeyChecker,
    MemoryKeyStore,
    key_hash,
    mode_of,
    new_key,
    prefix_of,
)


def test_format_and_prefix():
    live, test = new_key(), new_key("test")
    assert KEY_RE.match(live) and live.startswith("bird_sk_live_") and len(live) == 13 + 43
    assert mode_of(test) == "test" and mode_of("sk-xyz") is None and mode_of(live + "x") is None
    assert prefix_of(live) == live[:17] and len({new_key() for _ in range(50)}) == 50


def test_hash_is_an_hmac_with_the_pepper():
    k = new_key()
    assert key_hash("p", k) == hmac.new(b"p", k.encode(), hashlib.sha256).hexdigest()
    assert key_hash("p", k) != key_hash("q", k) and key_hash("p", k) != hashlib.sha256(k.encode()).hexdigest()


def test_cache_ttl_and_revocation():
    store = MemoryKeyStore(beta={"u"})
    k = new_key()
    row = store.issue("u", key_hash("p", k), prefix_of(k), "x", "live", None)
    clock = [0.0]
    checker = KeyChecker(store, "p", clock=lambda: clock[0])
    assert checker.check(k).known and checker.check(k).owner == "u"
    store.revoke("u", row["id"])
    assert not checker.check(k).revoked  # cached for 60 s
    clock[0] = 61.0
    assert checker.check(k).revoked
    checker.forget_owner("u")
    assert checker.check(k).revoked


def test_no_pepper_or_malformed_key_is_unknown():
    store = MemoryKeyStore(beta={"u"})
    assert not KeyChecker(store, None).check(new_key()).known
    assert not KeyChecker(store, "p").check("bird_sk_live_short").known


def test_five_active_keys_and_beta_required():
    store = MemoryKeyStore(beta={"u"})
    ids = [store.issue("u", key_hash("p", new_key()), "bird_sk_live_x", None, "live", None) for _ in range(5)]
    assert all(r["ok"] for r in ids)
    assert store.issue("u", key_hash("p", new_key()), "bird_sk_live_x", None, "live", None)["code"] == "too_many_keys"
    store.revoke("u", ids[0]["id"])
    assert store.issue("u", key_hash("p", new_key()), "bird_sk_live_x", None, "live", None)["ok"]
    assert store.issue("v", key_hash("p", new_key()), "bird_sk_live_x", None, "live", None)["code"] == "beta_required"
    assert store.revoke("v", ids[1]["id"]) is False  # someone else's key


def test_static_test_hashes():
    k = new_key("test")
    checker = KeyChecker(None, "p", test_hashes=(key_hash("p", k), "not-a-hash"))
    info = checker.check(k)
    assert info.known and info.mode == "test" and info.beta
    assert not checker.check(new_key()).known
