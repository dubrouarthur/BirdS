"""Encryption at rest of the synced workspace (birds/web/workspace/crypto.py): round trip, the associated data binds
owner / kind / id, unknown keys fail, rotation, no fallback without BIRD_DATA_KEY, nothing in clear in the logs."""

from __future__ import annotations

import base64

import pytest

pytest.importorskip("cryptography")

from birds.web.workspace import crypto


def key(seed: int) -> str:
    return base64.urlsafe_b64encode(bytes([seed]) * 32).decode().rstrip("=")  # fixed: test ids stay stable (xdist)


K1, K2 = key(1), key(2)


def test_round_trip_and_compact():
    ring = crypto.Keyring.parse(f"k1:{K1}")
    obj = {"title": "Plan de relance", "turns": [{"role": "user", "content": "é" * 2000}]}
    kid, blob = crypto.seal(ring, obj, uid="u1", kind="conv", rid="c1")
    assert kid == "k1" and blob[:1] == b"\x01" and b"relance" not in blob
    assert len(blob) < 600  # zlib before the cipher
    assert crypto.open_(ring, kid, blob, uid="u1", kind="conv", rid="c1") == obj
    assert crypto.open_(ring, kid, crypto.unb64(crypto.b64(blob)), uid="u1", kind="conv", rid="c1") == obj
    assert crypto.unb64("\\x" + blob.hex()) == blob  # PostgREST's hex form of bytea


@pytest.mark.parametrize("where", [{"uid": "u2"}, {"rid": "c2"}, {"kind": "meta"}])
def test_another_owner_id_or_kind_does_not_open(where):
    ring = crypto.Keyring.parse(f"k1:{K1}")
    kid, blob = crypto.seal(ring, {"a": 1}, uid="u1", kind="conv", rid="c1")
    args = {"uid": "u1", "kind": "conv", "rid": "c1", **where}
    with pytest.raises(crypto.SealError):
        crypto.open_(ring, kid, blob, **args)


def test_unknown_key_tampered_and_unknown_kind_fail():
    ring = crypto.Keyring.parse(f"k1:{K1}")
    kid, blob = crypto.seal(ring, {"a": 1}, uid="u", kind="prefs", rid="prefs")
    with pytest.raises(crypto.SealError):
        crypto.open_(ring, "k9", blob, uid="u", kind="prefs", rid="prefs")
    with pytest.raises(crypto.SealError):
        crypto.open_(ring, kid, blob[:-1] + bytes([blob[-1] ^ 1]), uid="u", kind="prefs", rid="prefs")
    with pytest.raises(crypto.SealError):
        crypto.open_(crypto.Keyring.parse(f"k1:{K2}"), kid, blob, uid="u", kind="prefs", rid="prefs")
    with pytest.raises(crypto.SealError):
        crypto.seal(ring, {}, uid="u", kind="other", rid="x")


def test_rotation_opens_with_k1_and_seals_with_k2():
    old = crypto.Keyring.parse(f"k1:{K1}")
    kid, blob = crypto.seal(old, {"t": "x"}, uid="u", kind="mem", rid="m1")
    ring = crypto.Keyring.parse(f"k2:{K2},k1:{K1}")
    assert ring.active_id == "k2" and ring.ids() == ("k2", "k1")
    got = crypto.open_(ring, kid, blob, uid="u", kind="mem", rid="m1")
    kid2, blob2 = crypto.seal(ring, got, uid="u", kind="mem", rid="m1")
    assert kid2 == "k2" and crypto.open_(ring, kid2, blob2, uid="u", kind="mem", rid="m1") == {"t": "x"}


@pytest.mark.parametrize("raw", ["", "  ", "k1", f"K1:{K1}", "k1:short", f"k1:{K1},k1:{K2}", f"toolongid9:{K1}",
                                 f"k1:{K1},bad"])  # fmt: skip
def test_invalid_or_missing_key_turns_the_workspace_off(raw):
    assert crypto.Keyring.parse(raw) is None


def test_no_key_logs_once_and_health_says_off(monkeypatch, capsys):
    from birds.web.server import create_app
    from birds.web.settings import Settings

    monkeypatch.delenv("BIRD_DATA_KEY", raising=False)
    app = create_app(Settings(demo_delay=0.0, sync_mode="1", memory_mode="1"))
    out = capsys.readouterr().out
    assert out.count('"error": "no_data_key"') == 1
    assert app.state.workspace.ring is None and app.state.workspace.deploy() == {"sync": False, "memory": False}


def test_nothing_in_clear_reaches_the_logs(capsys):
    ring = crypto.Keyring.parse(f"k1:{K1}")
    kid, blob = crypto.seal(ring, {"title": "Dossier Martin"}, uid="u", kind="meta", rid="c")
    with pytest.raises(crypto.SealError) as e:
        crypto.open_(ring, kid, blob, uid="u", kind="meta", rid="other")
    out = capsys.readouterr()
    assert "Martin" not in out.out + out.err + str(e.value) and K1 not in repr(ring)
