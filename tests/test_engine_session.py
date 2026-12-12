"""The engine turn's MCP token and session (birds/engine/session.py, DESIGN § 3.2 / § 3.7): the token's shape,
signature, expiry, 2-hour ceiling and revocation; the session's scope (owner key, tools, mode, extras references);
the engine settings of Bird's gateway (Bird's tools always loaded, connectors deferred); the mode switch."""

from __future__ import annotations

import pytest

from birds.engine import extras as engine_extras
from birds.engine import modes
from birds.engine import session as S
from birds.engine import store as ST
from birds.web.workspace import crypto

SECRET = b"test-signing-secret-0123456789abcdef"
RING = crypto.Keyring([("k1", b"\x07" * 32)])
NOW = 1_800_000_000.0


def _store() -> ST.EngineStore:
    return ST.EngineStore(ST.MemoryCalls(clock=lambda: NOW), RING)


def _open(store, **kw):
    args = {"owner": S.owner_key(SECRET, "acct-1"), "cid": "conv-1", "turn": "turn-1", "mode": "agent",
            "machine": "m-1", "lang": "fr", "request": "Bonjour", "tools": ["calculate", "make_chart"], "now": NOW}  # fmt: skip
    args.update(kw)
    return S.open_session(store, SECRET, **args)


def test_token_shape_and_signature():
    key = S.token_key(SECRET)
    tid = S.new_tid()
    tok = S.mint(key, tid, int(NOW) + 600)
    assert tok.startswith("bm1.") and S.tid_of(tok) == tid
    assert S.verify(key, tok, now=NOW) == (tid, int(NOW) + 600)
    # another key (another deployment, or the relay's tokens): nothing opens
    with pytest.raises(S.TokenError) as e:
        S.verify(S.token_key(b"another-secret-0123456789abcdef"), tok, now=NOW)
    assert e.value.code == "signature"
    # one character changed in the signature, the turn id or the expiry: refused
    for bad in (tok[:-1] + ("A" if tok[-1] != "A" else "B"), tok.replace(tid, S.new_tid()),
                tok.replace(str(int(NOW) + 600), str(int(NOW) + 601))):  # fmt: skip
        with pytest.raises(S.TokenError):
            S.verify(key, bad, now=NOW)
    for junk in ("", "Bearer x", "bm1.abc", "bm2." + tok[4:], tok + "x"):
        with pytest.raises(S.TokenError) as e:
            S.verify(key, junk, now=NOW)
        assert e.value.code == "malformed"


def test_token_expiry_and_two_hour_ceiling():
    key = S.token_key(SECRET)
    tid = S.new_tid()
    with pytest.raises(S.TokenError) as e:
        S.verify(key, S.mint(key, tid, int(NOW) - 1), now=NOW)
    assert e.value.code == "expired"
    with pytest.raises(S.TokenError) as e:
        S.verify(key, S.mint(key, tid, int(NOW) + S.MAX_TTL + 3600), now=NOW)
    assert e.value.code == "too_long"


def test_the_token_key_is_its_own():
    assert S.token_key(SECRET) != SECRET and len(S.token_key(SECRET)) == 32
    with pytest.raises(ValueError):
        S.token_key(b"")


def test_owner_key_is_never_the_account():
    k = S.owner_key(SECRET, "user@example.com")
    assert k.startswith("u-") and "user" not in k and ST.OWNER.match(k)
    assert S.owner_key(SECRET, "user@example.com", visitor=True).startswith("v-")
    assert S.owner_key(SECRET, "a") != S.owner_key(b"other-secret-0123456789", "a")


def test_session_scope_and_budget_expiry():
    store = _store()
    tok, rec = _open(store, tools=["calculate", "make_chart", "BAD NAME", "../x"], tz="Europe/Paris", model="m 1",
                     mode="studio")  # fmt: skip
    assert rec["tools"] == ["calculate", "make_chart"]  # names that are not tool names are dropped
    assert rec["tz"] == "Europe/Paris" and rec["model"] is None
    # the turn's budget plus 10 minutes, never more than 2 hours
    assert rec["exp"] == int(NOW + modes.budget("studio").seconds + S.GRACE)
    _, long = _open(store, mode="atelier")
    assert long["exp"] <= NOW + S.MAX_TTL
    got = S.authenticate(store, S.token_key(SECRET), tok, now=NOW + 1)
    assert got["tid"] == rec["tid"] and got["owner"] == rec["owner"] and got["mode"] == "studio"
    assert got["limits"] == {"calls": 12, "per_minute": 60, "file_bytes": 25_000_000}


def test_session_refuses_bad_inputs():
    store = _store()
    with pytest.raises(ValueError):
        _open(store, mode="everything")
    with pytest.raises(ValueError):
        _open(store, owner="alice@example.com")
    with pytest.raises(ValueError):
        _open(store, cid="../../etc")


def test_revocation_closes_the_token_at_once():
    store = _store()
    tok, rec = _open(store)
    key = S.token_key(SECRET)
    assert S.authenticate(store, key, tok, now=NOW)["tid"] == rec["tid"]
    S.revoke(store, S.tid_of(tok))
    with pytest.raises(S.TokenError) as e:
        S.authenticate(store, key, tok, now=NOW)
    assert e.value.code == "revoked"


def test_a_token_minted_for_another_expiry_or_an_unknown_turn_opens_nothing():
    store = _store()
    tok, rec = _open(store)
    key = S.token_key(SECRET)
    forged = S.mint(key, rec["tid"], rec["exp"] - 5)  # valid signature, but not the session's own expiry
    with pytest.raises(S.TokenError) as e:
        S.authenticate(store, key, forged, now=NOW)
    assert e.value.code == "unknown"
    with pytest.raises(S.TokenError) as e:
        S.authenticate(store, key, S.mint(key, S.new_tid(), int(NOW) + 600), now=NOW)
    assert e.value.code == "unknown"


def test_an_account_wiped_takes_its_sessions():
    store = _store()
    tok, rec = _open(store)
    store.wipe_owner(rec["owner"])
    with pytest.raises(S.TokenError):
        S.authenticate(store, S.token_key(SECRET), tok, now=NOW)


def test_bearer_header():
    assert S.bearer("Bearer bm1.x") == "bm1.x" and S.bearer("bearer  bm1.y ") == "bm1.y"
    assert S.bearer("Basic abc") == "" and S.bearer(None) == ""


def test_extras_are_references_never_a_secret_in_clear():
    account = {"items": [{"id": "c-0123456789abcdef", "label": "Carnet", "url": "https://carnet.example.com/mcp",
                          "auth": {"kind": "bearer"}, "sealed": "sealed-value"}], "owner": "o1", "storage": "account",
               "user": "uid-1", "cfg": object()}  # fmt: skip
    r = engine_extras.refs(account, off=["c-1111111111111111"])
    assert r == {"connectors": {"storage": "account", "user": "uid-1", "owner": "o1", "ids": ["c-0123456789abcdef"],
                                "off": ["c-1111111111111111"]}}  # fmt: skip
    browser = {**account, "storage": "browser"}
    rb = engine_extras.refs(browser)
    assert rb["connectors"]["storage"] == "browser" and rb["connectors"]["items"][0]["sealed"] == "sealed-value"
    assert "cfg" not in rb["connectors"]  # a config object never enters the session
    store = _store()
    _, rec = _open(store, extras={**rb, "junk": {"x": 1}, "studio": "not a dict"})
    assert set(rec["extras"]) == {"connectors"}


def test_gateway_settings_core_always_loaded_connectors_deferred():
    one = S.mcp_settings("https://bird.example/api/engine/mcp", "bm1.tok")
    assert list(one["mcpServers"]) == ["bird"] and one["mcpServers"]["bird"]["alwaysLoadTools"] is True
    assert one["mcp"] == {"allowed": ["bird"]} and one["tools"]["toolSearch"]["enabled"] is False
    assert one["mcpServers"]["bird"]["headers"] == {"Authorization": "Bearer bm1.tok"}
    two = S.mcp_settings("https://bird.example/api/engine/mcp", "bm1.tok", more=True)
    more = two["mcpServers"][S.MORE]
    assert more["httpUrl"] == "https://bird.example/api/engine/mcp/more" and more["alwaysLoadTools"] is False
    assert two["mcp"]["allowed"] == ["bird", S.MORE] and two["tools"]["toolSearch"]["enabled"] is True
    with pytest.raises(ValueError):
        S.mcp_settings("file:///etc/passwd", "bm1.tok")


def test_driver_writes_the_gateway_settings():
    from birds.workshop import engine as driver

    out = driver.settings(65536, mcp={"url": "https://bird.example/api/engine/mcp", "token": "bm1.t", "more": True})
    assert set(out["mcpServers"]) == {"bird", S.MORE} and out["tools"]["toolSearch"]["enabled"] is True
    assert out["tools"]["shell"] == {"enableInteractiveShell": False}  # the rest of the driver's tools block stays
    plain = driver.settings(65536, mcp={"url": "https://bird.example/api/engine/mcp", "token": "bm1.t"})
    assert list(plain["mcpServers"]) == ["bird"] and plain["tools"]["toolSearch"]["enabled"] is False


@pytest.mark.parametrize("raw,want", [
    ("", {}), ("all", {}), ("agent", {"agent": "1"}), ("work", {"work-code": "1", "work-docs": "1"}),
    ("agent:owner, studio", {"agent": "owner", "studio": "1"}), ("agent:owner,agent", {"agent": "1"}),
    ("agent:anyone", {}), ("bogus, atelier", {"atelier": "1"}),
])  # fmt: skip
def test_mode_switch(raw, want):
    assert modes.parse(raw) == want


def test_mode_switch_legacy_and_owner_rule():
    assert modes.modes({"BIRD_ATELIER_ENGINE": "upstream"}) == {"atelier": "1"}
    env = {"BIRD_ENGINE_MODES": "agent:owner"}
    assert not modes.on("agent", env=env) and modes.on("agent", owner=True, env=env)
    assert not modes.any_on({}) and modes.any_on(env)


def test_budgets_override_within_bounds_only():
    env = {"BIRD_ENGINE_BUDGETS": '{"agent": {"calls": 30, "seconds": 5, "generations": true}}'}
    b = modes.budget("agent", env)
    assert b.calls == 30 and b.seconds == 900 and b.generations == 40
    assert modes.budget("agent", {"BIRD_ENGINE_BUDGETS": "not json"}) == modes.BUDGETS["agent"]
    assert modes.context_tokens({"BIRD_ENGINE_CONTEXT": "1000000"}) == 65536
    assert modes.context_tokens({"BIRD_ENGINE_CONTEXT": "131072"}) == 131072
    assert modes.slots({}) == 1
