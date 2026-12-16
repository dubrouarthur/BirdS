"""Daily usage quota for visitors without an account (docs/QUOTAS.md): the signed counter, the day and its reset,
the cost of a request, adjustment tickets, the daily address fingerprint and the optional shared store. No network."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from birds.web import quota as Q
from birds.web import tokens
from birds.web.settings import Settings

KEY = Q.quota_key(b"s" * 32)
TZ = "Europe/Paris"


def at(text: str, tz: str = TZ) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(tz)).timestamp()


NOON = at("2026-11-30T12:00:00")


# ---------------------------------------------------------------- policy and settings


def test_settings_defaults_from_env_and_off_switches():
    s = Settings.from_env({"VERCEL": "1"})  # the hosted deployment
    assert (s.anon_daily_messages, s.anon_daily_agent, s.anon_ip_factor, s.quota_tz) == (2, 2, 10, TZ)
    own = Settings.from_env({"BIRD_BASE_URL": "http://127.0.0.1:8080/v1", "BIRD_API_KEY": "k"})
    assert (own.anon_daily_messages, own.anon_daily_agent) == (0, 0)  # one's own server: no cap unless asked for
    own = Settings.from_env({"BIRD_ANON_DAILY_MESSAGES": "30"})
    assert (own.anon_daily_messages, own.anon_daily_agent) == (30, 0)
    assert s.relay_daily == 300 and s.quota_store_url is None
    s = Settings.from_env({"BIRD_ANON_DAILY_MESSAGES": "0", "BIRD_ANON_DAILY_AGENT": "0", "BIRD_QUOTA_TZ": "Mars/Base"})
    assert (s.anon_daily_messages, s.anon_daily_agent, s.quota_tz) == (0, 0, TZ)  # an unknown zone keeps Paris
    assert Q.policy_from(s) is None  # both caps at 0: off
    s = Settings.from_env({"VERCEL": "1", "BIRD_ANON_DAILY_MESSAGES": "-3", "BIRD_ANON_DAILY_AGENT": "abc"})
    assert (s.anon_daily_messages, s.anon_daily_agent) == (2, 2)  # unusable values keep the defaults
    # a Settings built in code (tests, embedders) has no quota until it asks for one
    assert Settings().anon_daily_messages == 0 and Q.policy_from(Settings()) is None


def test_the_store_is_configured_by_either_pair_of_variables_and_https_only():
    a = Settings.from_env({"KV_REST_API_URL": "https://eu1.upstash.io", "KV_REST_API_TOKEN": "s3cr3t-kv"})
    b = Settings.from_env({"UPSTASH_REDIS_REST_URL": "https://eu2.upstash.io/", "UPSTASH_REDIS_REST_TOKEN": "t2"})
    assert (a.quota_store_url, a.quota_store_token) == ("https://eu1.upstash.io", "s3cr3t-kv")
    assert (b.quota_store_url, b.quota_store_token) == ("https://eu2.upstash.io", "t2")
    assert "s3cr3t-kv" not in repr(a)
    for env in ({"KV_REST_API_URL": "http://plain.example", "KV_REST_API_TOKEN": "s3cr3t-kv"},
                {"KV_REST_API_URL": "https://eu1.upstash.io"}):  # fmt: skip
        assert Settings.from_env(env).quota_store_url is None


def test_policy_is_off_with_an_ephemeral_key_and_on_with_a_stable_one():
    caps = {"anon_daily_messages": 50, "anon_daily_agent": 5}
    assert Q.policy_from(Settings(**caps)) is None  # ephemeral: every instance would sign with its own key
    for signing in ("configured", "derived"):
        p = Q.policy_from(Settings(signing=signing, **caps))
        # a visitor's allowance is in credits: the legacy count of messages at 0.01 credit each, never a message cap
        assert (p.tier, p.credits, p.messages, p.agent, p.ip_factor, p.tz) == ("anon", 500_000, 0, 0, 10, TZ)
    # credits are the only limit: the old count of Mode Agent missions no longer makes a policy of its own
    assert Q.policy_from(Settings(signing="configured", anon_daily_messages=0, anon_daily_agent=5)) is None


def test_guest_credits_come_from_the_new_variable_or_from_the_legacy_message_count():
    hosted = Settings.from_env({"VERCEL": "1"})
    assert hosted.anon_daily_credits is None and Q.guest_credits(hosted) == 20_000  # 0.02 credit a day by default
    # an environment that only sets the old variable keeps a sane allowance: 0.01 credit per message
    assert Q.guest_credits(Settings.from_env({"VERCEL": "1", "BIRD_ANON_DAILY_MESSAGES": "10"})) == 100_000
    assert Q.guest_credits(Settings.from_env({"BIRD_ANON_DAILY_MESSAGES": "0"})) == 0  # still « no cap »
    # the new variable is written in credits and wins over the old one
    both = Settings.from_env({"VERCEL": "1", "BIRD_ANON_DAILY_CREDITS": "0,05", "BIRD_ANON_DAILY_MESSAGES": "10"})
    assert both.anon_daily_credits == 50_000 and Q.guest_credits(both) == 50_000 and Q.guest_cents(both) == 5
    assert Q.guest_credits(Settings.from_env({"VERCEL": "1", "BIRD_ANON_DAILY_CREDITS": "0"})) == 0  # off
    # the administration's visitor profile (hundredths of a credit) wins over both once it differs from the default
    assert Q.plan_credits(hosted, 5) == Q.plan_credits(both, 7) - 20_000 == 50_000
    assert Q.plan_credits(both, 0) == 0 and Q.plan_credits(hosted, 2) == 20_000
    fine = Settings.from_env({"VERCEL": "1", "BIRD_ANON_DAILY_CREDITS": "0.025"})
    assert Q.guest_cents(fine) == 3 and Q.plan_credits(fine, 3) == 25_000  # the default keeps its exact value
    for bad in ("-1", "abc", "nan", "1e9", ""):
        assert Settings.from_env({"VERCEL": "1", "BIRD_ANON_DAILY_CREDITS": bad}).anon_daily_credits is None
    assert Q.policy_from(Settings(signing="configured", anon_daily_credits=30_000)).credits == 30_000


def test_a_turn_costs_its_tokens_at_the_rate_of_a_free_account():
    # the price book's first revision: 0.36 credit per million input tokens, 2.16 per million output tokens
    assert Q.turn_micros({"prompt_tokens": 8000, "completion_tokens": 1000}) == 2880 + 2160
    assert Q.turn_micros({"prompt_tokens": 20_000, "completion_tokens": 2_000}) == 11_520  # the site's « synthèse »
    assert Q.turn_micros({"prompt_tokens": 1, "completion_tokens": 0}) == 1  # rounded up, never free
    rates = (400_000, 2_000_000, 20_000)  # a published book with a cached rate
    assert Q.turn_micros({"prompt_tokens": 10_000, "completion_tokens": 500, "cached_tokens": 8_000}, rates) == 1960
    assert Q.turn_micros({}) is None and Q.turn_micros({"prompt_tokens": 5, "completion_tokens": None}) is None
    assert Q.turn_micros({"prompt_tokens": 10**15, "completion_tokens": 0}) == Q.MAX_TICKET_MICROS


def test_credits_admit_until_the_allowance_is_used_up_then_refuse():
    p = Q.Policy(credits=20_000, agent=1)
    st = Q.fresh(NOON, TZ)
    assert Q.hold(p, st) == Q.HOLD_MICROS  # every part of a turn, the next segment of a mission too
    assert Q.hold(Q.Policy(messages=5, tier="free"), st) == 0  # members are not counted here
    st.c = 19_999  # as for a member, a partial rest never refuses the last turn
    assert Q.refusal(p, st, 1, 0, Q.HOLD_MICROS) is None
    st.c = 20_000
    assert Q.refusal(p, st, 1, 0, Q.HOLD_MICROS) == "credits"
    assert Q.refusal(p, st, 0, 0, 0) is None  # the next part of a turn already counted still runs
    pub = Q.public(p, st, NOON)
    assert pub["credits"] == {"limit": 20_000, "remaining": 0, "warn_at": 10_000} and pub["messages"] is None
    assert Q.headers(p, st, NOON)["RateLimit-Limit"] == "20000"
    assert Q.Policy(credits=1_000_000).credits_warn_at == 200_000 and Q.Policy().credits_warn_at == 0


def test_the_cookie_carries_the_credits_and_reads_an_older_counter_at_its_value():
    key = Q.quota_key(b"s" * 32)
    st = Q.fresh(NOON, TZ)
    st.m, st.c = 2, 12_345
    assert Q.read(Q.write(st, key, NOON, TZ), key, NOON, TZ).c == 12_345
    old = tokens.sign({"k": "quota", "v": 1, "d": st.d, "id": st.id, "m": 2, "a": 0, "adj": []}, key, 3600, NOON)
    assert Q.read(old, key, NOON, TZ).c == 2 * Q.LEGACY_MESSAGE_MICROS  # written before the credits: not a fresh day


def test_a_ticket_settles_the_credits_held_once():
    key = Q.quota_key(b"s" * 32)
    st = Q.fresh(NOON, TZ)
    st.m, st.c = 1, Q.HOLD_MICROS
    ticket = Q.make_ticket(st, key, 0, 0, NOON, c=-4_960)  # the turn measured 5 040 micro-credits
    assert Q.apply_ticket(st, ticket, key, NOON) and st.c == 5_040
    assert not Q.apply_ticket(st, ticket, key, NOON) and st.c == 5_040
    assert Q.apply_ticket(st, Q.make_ticket(st, key, 0, 0, NOON, c=30_000), key, NOON) and st.c == 35_040
    assert Q.apply_ticket(st, Q.make_ticket(st, key, -1, 0, NOON, c=-10**8), key, NOON) and st.c == 0  # never negative
    assert not Q.apply_ticket(st, Q.make_ticket(st, key, 0, 0, NOON, c=10**9), key, NOON)  # not a turn's


def test_the_store_counts_credits_per_counter_and_per_address():
    clock = [NOON]
    shared = Q.Shared(Q.MemoryStore(now=lambda: clock[0]), Q.quota_key(b"s" * 32))
    p = Q.Policy(credits=20_000, ip_factor=2)
    a, b, c = (Q.fresh(NOON, TZ) for _ in range(3))
    counts = shared.charge(a, "203.0.113.7", 1, 0, NOON, TZ, Q.HOLD_MICROS)
    assert (counts["c"], counts["ic"]) == (10_000, 10_000) and Q.store_refusal(p, counts, 1, 0, Q.HOLD_MICROS) is None
    shared.adjust(a, "203.0.113.7", 0, 0, NOON, TZ, 15_000)  # settled at 25 000: the allowance is used up
    counts = shared.charge(a, "203.0.113.7", 1, 0, NOON, TZ, Q.HOLD_MICROS)
    assert Q.store_refusal(p, counts, 1, 0, Q.HOLD_MICROS) == "credits"
    Q.realign(a, counts)
    assert a.c == 35_000
    shared.adjust(a, "203.0.113.7", -1, 0, NOON, TZ, -Q.HOLD_MICROS)  # a refusal costs nothing
    counts = shared.charge(b, "203.0.113.7", 1, 0, NOON, TZ, Q.HOLD_MICROS)
    assert Q.store_refusal(p, counts, 1, 0, Q.HOLD_MICROS) is None  # another browser: 25 000 of the address's 40 000
    shared.adjust(b, "203.0.113.7", 0, 0, NOON, TZ, 10_000)
    counts = shared.charge(c, "203.0.113.7", 1, 0, NOON, TZ, Q.HOLD_MICROS)
    assert Q.store_refusal(p, counts, 1, 0, Q.HOLD_MICROS) == "address"  # 45 000 before this one
    assert Q.store_refusal(Q.Policy(messages=5), {"t": 1, "ta": 0, "i": 1, "ia": 0}, 1, 0, 0) is None  # no credits drawn


def test_warn_threshold():
    assert Q.Policy(messages=50).warn_at == 5
    assert Q.Policy(messages=10).warn_at == 3  # an account's daily cap on an installation without credits
    assert Q.Policy(messages=6).warn_at == 2
    assert Q.Policy(messages=100).warn_at == 5
    assert Q.Policy(messages=3).warn_at == 1
    assert Q.Policy(messages=0).warn_at == 0


# ---------------------------------------------------------------- the day and its reset


def test_day_and_reset_follow_the_civil_day_of_the_zone():
    assert Q.day_of(NOON, TZ) == "2026-11-30"
    assert Q.day_of(at("2026-11-30T23:59:59"), TZ) == "2026-11-30"
    assert Q.day_of(at("2026-12-01T00:00:00"), TZ) == "2026-12-01"
    assert Q.reset_at(NOON, TZ) == int(at("2026-12-01T00:00:00"))
    assert Q.reset_at(NOON, TZ) - NOON == 12 * 3600
    # the same instant is another day elsewhere: one reset for everyone, the server's
    assert (
        Q.day_of(at("2026-11-30T23:30:00"), "UTC") == "2026-11-30"
        and Q.day_of(NOON, "Pacific/Auckland") == "2026-12-01"
    )


def test_days_of_23_and_25_hours():
    spring, autumn = at("2026-03-29T00:00:00"), at("2026-10-25T00:00:00")  # the two clock changes in Paris
    assert Q.reset_at(spring, TZ) - spring == 23 * 3600
    assert Q.reset_at(autumn, TZ) - autumn == 25 * 3600
    assert Q.day_of(spring + 22 * 3600, TZ) == "2026-03-29" and Q.day_of(autumn + 24 * 3600, TZ) == "2026-10-25"


# ---------------------------------------------------------------- the signed counter


def test_token_round_trip_and_size():
    st = Q.fresh(NOON, TZ)
    assert (st.d, st.m, st.a, st.adj) == ("2026-11-30", 0, 0, [])
    assert len(st.id) >= 13 and st.id != Q.fresh(NOON, TZ).id
    st.m, st.a, st.adj = 12, 1, ["x3f9", "b81c"]
    token = Q.write(st, KEY, NOON, TZ)
    assert len(token) < 300 and Q.read(token, KEY, NOON, TZ) == st
    assert tokens.expiry(token) == Q.reset_at(NOON, TZ)


@pytest.mark.parametrize("damage", ["", "garbage", "a.b", None, "x" * 5000])
def test_an_unreadable_cookie_is_a_new_counter_never_an_error(damage):
    st = Q.read(damage, KEY, NOON, TZ)
    assert (st.m, st.a, st.d) == (0, 0, "2026-11-30")


def test_forged_truncated_other_key_other_day_and_expired_tokens_start_again():
    st = Q.fresh(NOON, TZ)
    st.m = 49
    token = Q.write(st, KEY, NOON, TZ)
    body, sig = token.split(".")
    zero = tokens.sign(
        {"k": "quota", "v": 1, "d": st.d, "id": st.id, "m": 0, "a": 0, "adj": []}, b"other" * 8, 3600, NOON
    )
    for bad in (zero, zero.split(".")[0] + "." + sig, token[:-3], body, token + "A"):
        assert Q.read(bad, KEY, NOON, TZ).m == 0
    assert Q.read(token, Q.quota_key(b"t" * 32), NOON, TZ).m == 0  # a new deployment's key: fresh, no error
    assert Q.read(token, KEY, NOON + 13 * 3600, TZ).m == 0  # the next day
    # a token of another kind signed with the same key is not a counter
    other = tokens.sign({"k": "quota_adj", "d": st.d, "id": st.id, "m": 0, "a": 0}, KEY, 3600, NOON)
    assert Q.read(other, KEY, NOON, TZ).id != st.id
    # odd values inside a validly signed token never go negative or crash
    odd = tokens.sign({"k": "quota", "v": 1, "d": st.d, "id": st.id, "m": -4, "a": "x", "adj": "no"}, KEY, 3600, NOON)
    assert (Q.read(odd, KEY, NOON, TZ).m, Q.read(odd, KEY, NOON, TZ).a) == (0, 0)


def test_the_quota_key_is_derived_never_the_signing_secret_itself():
    assert KEY != b"s" * 32 and len(KEY) == 32 and Q.quota_key(b"s" * 32) == KEY
    st = Q.fresh(NOON, TZ)
    with pytest.raises(tokens.TokenError):
        tokens.verify(Q.write(st, KEY, NOON, TZ), b"s" * 32, NOON)


# ---------------------------------------------------------------- units


def test_costs():
    cost = Q.cost
    assert cost(agent="auto") == (1, 0)  # a message, a regeneration, an edited message
    assert cost(agent="off") == (1, 0)
    assert cost(agent="on") == (1, 1)
    assert cost(agent="auto", plan=True) == (1, 1)  # « Lancer »
    assert cost(agent="on", continuation=True) == (0, 0)  # agent_slice, approved / denied: already counted
    assert cost(agent="auto", plan=True, continuation=True) == (0, 0)


def test_refusal_scopes():
    p = Q.Policy(messages=3, agent=1)
    st = Q.fresh(NOON, TZ)
    assert Q.refusal(p, st, 1, 1) is None
    st.m, st.a = 2, 1
    assert Q.refusal(p, st, 1, 0) is None and Q.refusal(p, st, 1, 1) == "agent"
    st.m = 3
    assert Q.refusal(p, st, 1, 0) == "messages" and Q.refusal(p, st, 1, 1) == "messages"
    assert Q.refusal(p, st, 0, 0) is None  # the next part of a turn already counted always passes
    assert Q.refusal(Q.Policy(messages=0, agent=1), st, 1, 0) is None  # no message cap


def test_public_state_and_headers():
    p = Q.Policy(messages=50, agent=5, tier="free")  # the message caps of an account on a legacy installation
    st = Q.fresh(NOON, TZ)
    st.m, st.a = 12, 5
    pub = Q.public(p, st, NOON)
    assert pub == {
        "messages": {"limit": 50, "remaining": 38},
        "agent": {"limit": 5, "remaining": 0},
        "warn_at": 5,
        "reset_at": int(at("2026-12-01T00:00:00")),
        "reset_in": 43200,
        "tier": "free",
    }
    assert Q.headers(p, st, NOON) == {"RateLimit-Limit": "50", "RateLimit-Remaining": "38", "RateLimit-Reset": "43200"}
    st.m = 70  # never negative
    assert Q.public(p, st, NOON)["messages"]["remaining"] == 0
    only_agent = Q.public(Q.Policy(messages=0, agent=5, tier="free"), st, NOON)
    assert only_agent["messages"] is None and only_agent["agent"] == {"limit": 5, "remaining": 0}
    assert Q.public(Q.Policy(messages=50, agent=0, tier="free"), st, NOON)["agent"] is None
    assert "RateLimit-Limit" not in Q.headers(Q.Policy(messages=0, agent=5), st, NOON)


def test_cookie_attributes():
    c = Q.cookie_header("tok.en", NOON, TZ, secure=True)
    assert c.startswith("bird_q=tok.en; ")
    for part in ("HttpOnly", "SameSite=Strict", "Path=/api", "Max-Age=43200", "Secure"):
        assert part in c.split("; "), part
    assert "Secure" not in Q.cookie_header("tok.en", NOON, TZ, secure=False)
    assert "Domain" not in c


# ---------------------------------------------------------------- adjustment tickets


def test_a_refund_ticket_applies_once_and_never_below_zero():
    st = Q.fresh(NOON, TZ)
    st.m, st.a = 1, 1
    ticket = Q.make_ticket(st, KEY, -1, -1, NOON)
    assert Q.apply_ticket(st, ticket, KEY, NOON + 5) is True and (st.m, st.a) == (0, 0)
    assert Q.apply_ticket(st, ticket, KEY, NOON + 6) is False  # replayed
    st.m = 0
    again = Q.make_ticket(st, KEY, -1, 0, NOON)
    assert Q.apply_ticket(st, again, KEY, NOON) is True and st.m == 0  # floor
    extra = Q.make_ticket(st, KEY, 0, 1, NOON)
    assert Q.apply_ticket(st, extra, KEY, NOON) is True and st.a == 1  # the team decided in « auto »
    assert len(st.adj) == 3


def test_tickets_are_bound_to_the_counter_the_day_and_their_15_minutes():
    st, other = Q.fresh(NOON, TZ), Q.fresh(NOON, TZ)
    st.m = other.m = 5
    ticket = Q.make_ticket(st, KEY, -1, 0, NOON)
    assert Q.apply_ticket(other, ticket, KEY, NOON) is False and other.m == 5  # another browser's counter
    assert Q.apply_ticket(st, ticket, KEY, NOON + 901) is False  # expired
    assert Q.apply_ticket(st, ticket + "x", KEY, NOON) is False and Q.apply_ticket(st, "", KEY, NOON) is False
    assert Q.apply_ticket(st, Q.write(st, KEY, NOON, TZ), KEY, NOON) is False  # a counter is not a ticket
    forged = tokens.sign({"k": "quota_adj", "id": st.id, "d": st.d, "t": "n1", "m": -50, "a": 0}, b"k" * 32, 900, NOON)
    assert Q.apply_ticket(st, forged, KEY, NOON) is False and st.m == 5
    big = tokens.sign({"k": "quota_adj", "id": st.id, "d": st.d, "t": "n2", "m": -50, "a": 9}, KEY, 900, NOON)
    assert Q.apply_ticket(st, big, KEY, NOON) is False  # only one unit either way is ever issued


def test_only_the_last_twelve_nonces_are_kept():
    st = Q.fresh(NOON, TZ)
    for _ in range(15):
        st.m = 1
        assert Q.apply_ticket(st, Q.make_ticket(st, KEY, -1, 0, NOON), KEY, NOON)
    assert len(st.adj) == 12 and len(Q.write(st, KEY, NOON, TZ)) < 400


# ---------------------------------------------------------------- the daily fingerprint of an address


def test_fingerprint_is_stable_in_the_day_changes_overnight_and_never_shows_the_address():
    ip = "203.0.113.57"
    a = Q.fingerprint(KEY, "2026-11-30", ip)
    assert a == Q.fingerprint(KEY, "2026-11-30", ip) and len(a) == 16 and int(a, 16) >= 0
    assert a != Q.fingerprint(KEY, "2026-12-01", ip)
    assert a != Q.fingerprint(KEY, "2026-11-30", "203.0.113.58")
    assert a != Q.fingerprint(Q.quota_key(b"t" * 32), "2026-11-30", ip)
    assert ip not in a and "203" not in a[:3]


def test_ipv6_addresses_count_by_their_64_prefix():
    fp = lambda ip: Q.fingerprint(KEY, "2026-11-30", ip)  # noqa: E731
    assert fp("2001:db8:1:2:aaaa:bbbb:cccc:dddd") == fp("2001:db8:1:2::1")
    assert fp("2001:db8:1:2::1") != fp("2001:db8:1:3::1")
    assert fp("::ffff:203.0.113.57") == fp("203.0.113.57")  # an IPv4 address written as IPv6
    assert fp("not an address") == fp("not an address")  # whatever the proxy wrote: still a stable key


# ---------------------------------------------------------------- the shared store


def shared(store, **kw):
    return Q.Shared(store, KEY, **kw)


def test_memory_store_speaks_the_commands_the_real_one_gets():
    m = Q.MemoryStore(now=lambda: 1000.0)
    assert m.pipeline([["INCRBY", "k", 2], ["EXPIREAT", "k", 2000], ["INCRBY", "k", 1], ["GET", "k"]]) == [2, 1, 3, "3"]
    m.clock = lambda: 2001.0
    assert m.pipeline([["GET", "k"], ["INCRBY", "k", 1]]) == [None, 1]  # expired, gone
    with pytest.raises(ValueError):
        m.pipeline([["FLUSHALL"]])


def test_charge_counts_by_counter_and_by_address_with_a_48_hour_life():
    m = Q.MemoryStore(now=lambda: NOON)
    sh = shared(m)
    st = Q.fresh(NOON, TZ)
    got = sh.charge(st, "203.0.113.57", 1, 1, NOON, TZ)
    fp = Q.fingerprint(KEY, st.d, "203.0.113.57")
    assert got == {"t": 1, "ta": 1, "i": 1, "ia": 1}
    assert sh.charge(st, "203.0.113.57", 1, 0, NOON, TZ) == {"t": 2, "ta": 1, "i": 2, "ia": 1}
    assert set(m.data) == {f"bq:{st.d}:t:{st.id}", f"bq:{st.d}:ta:{st.id}", f"bq:{st.d}:i:{fp}", f"bq:{st.d}:ia:{fp}"}
    assert {v[1] for v in m.data.values()} == {Q.reset_at(NOON, TZ) + 86400}  # gone at most 48 h after creation
    assert "203.0.113" not in json.dumps(list(m.data))
    other = Q.fresh(NOON, TZ)  # cookies cleared: a new counter, the same address
    assert sh.charge(other, "203.0.113.57", 1, 0, NOON, TZ) == {"t": 1, "ta": 0, "i": 3, "ia": 1}
    sh.adjust(st, "203.0.113.57", -1, -1, NOON, TZ)  # a refunded turn
    assert sh.charge(st, "203.0.113.57", 0, 0, NOON, TZ) is None  # nothing to count: no call
    assert m.data[f"bq:{st.d}:t:{st.id}"][0] == 1 and m.data[f"bq:{st.d}:ia:{fp}"][0] == 0


def test_store_refusals_and_realignment():
    p = Q.Policy(messages=3, agent=1, ip_factor=2)
    assert Q.store_refusal(p, {"t": 3, "ta": 1, "i": 6, "ia": 2}) is None
    assert Q.store_refusal(p, {"t": 4, "ta": 0, "i": 4, "ia": 0}) == "messages"  # an old cookie played again
    assert Q.store_refusal(p, {"t": 1, "ta": 0, "i": 7, "ia": 0}) == "address"
    assert Q.store_refusal(p, {"t": 1, "ta": 2, "i": 1, "ia": 2}) == "agent"
    assert Q.store_refusal(p, {"t": 1, "ta": 1, "i": 1, "ia": 3}) == "address"
    assert Q.store_refusal(Q.Policy(messages=3, agent=1, ip_factor=0), {"t": 1, "ta": 1, "i": 999, "ia": 99}) is None
    st = Q.fresh(NOON, TZ)
    st.m, st.a = 1, 0
    Q.realign(st, {"t": 3, "ta": 1, "i": 9, "ia": 9})  # two tabs: the store's count wins when it is higher
    assert (st.m, st.a) == (3, 1)
    Q.realign(st, {"t": 1, "ta": 0, "i": 9, "ia": 9})
    assert (st.m, st.a) == (3, 1)


def test_upstash_store_sends_one_pipeline_call_and_reads_its_results():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        n = len(json.loads(request.content))
        return httpx.Response(200, json=[{"result": i + 1} for i in range(n)])

    store = Q.UpstashStore(
        "https://eu1.upstash.io", "s3cret-token", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    sh = shared(store)
    st = Q.fresh(NOON, TZ)
    got = sh.charge(st, "203.0.113.57", 1, 0, NOON, TZ)
    assert len(seen) == 1
    r = seen[0]
    assert (r.method, str(r.url)) == ("POST", "https://eu1.upstash.io/pipeline")
    assert r.headers["authorization"] == "Bearer s3cret-token"
    fp, exp = Q.fingerprint(KEY, st.d, "203.0.113.57"), Q.reset_at(NOON, TZ) + 86400
    assert json.loads(r.content) == [
        ["INCRBY", f"bq:{st.d}:t:{st.id}", 1], ["EXPIREAT", f"bq:{st.d}:t:{st.id}", exp],
        ["INCRBY", f"bq:{st.d}:ta:{st.id}", 0], ["EXPIREAT", f"bq:{st.d}:ta:{st.id}", exp],
        ["INCRBY", f"bq:{st.d}:i:{fp}", 1], ["EXPIREAT", f"bq:{st.d}:i:{fp}", exp],
        ["INCRBY", f"bq:{st.d}:ia:{fp}", 0], ["EXPIREAT", f"bq:{st.d}:ia:{fp}", exp],
    ]  # fmt: skip
    assert got == {"t": 1, "ta": 3, "i": 5, "ia": 7}
    assert b"203.0.113" not in r.content
    with pytest.raises(ValueError):
        Q.UpstashStore("http://plain.example", "t")


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500, text="oops"),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=[{"error": "ERR wrong type"}] * 8),
        httpx.Response(200, json=[{"result": 1}]),  # fewer results than commands
        httpx.Response(200, json={"result": 1}),
        httpx.ConnectTimeout("slow"),
    ],
)
def test_a_failing_store_lets_the_turn_through_and_is_left_alone_for_30_seconds(answer, capsys):
    calls = []

    def handler(request):
        calls.append(1)
        if isinstance(answer, Exception):
            raise answer
        return answer

    clock = [100.0]
    store = Q.UpstashStore(
        "https://eu1.upstash.io", "s3cret-token", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    sh = shared(store, monotonic=lambda: clock[0])
    st = Q.fresh(NOON, TZ)
    assert sh.charge(st, "203.0.113.57", 1, 0, NOON, TZ) is None  # None: the first stage alone decides
    assert sh.charge(st, "203.0.113.57", 1, 0, NOON, TZ) is None and len(calls) == 1  # circuit open: no second wait
    assert sh.relay(st.d, "203.0.113.57", NOON, TZ) is None and len(calls) == 1
    clock[0] += 31
    sh.charge(st, "203.0.113.57", 1, 0, NOON, TZ)
    assert len(calls) == 2
    out = capsys.readouterr().out
    assert '{"event": "quota_store", "ok": false}' in out
    assert "203.0.113" not in out and st.id not in out and "s3cret-token" not in out


def test_relay_counter_in_the_store():
    m = Q.MemoryStore(now=lambda: NOON)
    sh = shared(m)
    assert [sh.relay("2026-11-30", "203.0.113.57", NOON, TZ) for _ in range(3)] == [1, 2, 3]
    assert sh.relay("2026-11-30", "203.0.113.58", NOON, TZ) == 1
    (key,) = [k for k in m.data if k.endswith(Q.fingerprint(KEY, "2026-11-30", "203.0.113.57"))]
    assert key.startswith("bq:2026-11-30:r:")


def test_daily_counter_in_memory_for_the_relay():
    c = Q.DailyCounter(max_keys=3)
    assert [c.add("2026-11-30", "a") for _ in range(3)] == [1, 2, 3]
    assert c.add("2026-12-01", "a") == 1  # a new day drops the old one
    assert c.add("2026-12-01", "b") == 1 and c.add("2026-12-01", "c") == 1
    assert c.add("2026-12-01", "d") == 1 and len(c.counts) <= 3  # bounded


def test_an_unknown_address_is_never_a_shared_address():
    """No peer address (a Unix socket, an odd proxy): « ? » is not one network, so its cap never refuses anyone."""
    store = Q.MemoryStore(now=lambda: NOON)
    shared = Q.Shared(store, KEY)
    policy = Q.Policy(messages=1, agent=0, ip_factor=1)
    for ip in ("?", ""):
        for _ in range(3):
            counts = shared.charge(Q.fresh(NOON, TZ), ip, 1, 0, NOON, TZ)
            assert counts["i"] == 0 and Q.store_refusal(policy, counts, 1, 0) is None
    a = shared.charge(Q.fresh(NOON, TZ), "203.0.113.7", 1, 0, NOON, TZ)
    b = shared.charge(Q.fresh(NOON, TZ), "203.0.113.7", 1, 0, NOON, TZ)
    assert (a["i"], b["i"]) == (1, 2) and Q.store_refusal(policy, b, 1, 0) == "address"


def test_supabase_store_calls_the_rpc_with_the_secret_key_and_no_address():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        n = len(json.loads(request.content)["cmds"])
        return httpx.Response(200, json=[i + 1 for i in range(n)])

    store = Q.SupabaseStore(
        "https://ref.supabase.co/", "sb_secret_x", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    sh = shared(store)
    st = Q.fresh(NOON, TZ)
    got = sh.charge(st, "203.0.113.57", 1, 0, NOON, TZ)
    r = seen[0]
    assert (r.method, str(r.url)) == ("POST", "https://ref.supabase.co/rest/v1/rpc/bird_quota")
    assert r.headers["apikey"] == "sb_secret_x" and r.headers["authorization"] == "Bearer sb_secret_x"
    assert json.loads(r.content)["cmds"][0] == ["INCRBY", f"bq:{st.d}:t:{st.id}", 1]
    assert got == {"t": 1, "ta": 3, "i": 5, "ia": 7}
    assert b"203.0.113" not in r.content  # a daily fingerprint, never the address
    with pytest.raises(ValueError):
        Q.SupabaseStore("http://plain.example", "k")
    with pytest.raises(ValueError):
        Q.SupabaseStore("https://ref.supabase.co", "")


def test_supabase_store_failure_lets_the_turn_through():
    bad = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"message": "no"})))
    sh = shared(Q.SupabaseStore("https://ref.supabase.co", "k", client=bad))
    assert sh.charge(Q.fresh(NOON, TZ), "203.0.113.57", 1, 0, NOON, TZ) is None  # ignored, never a refusal


def test_the_supabase_database_comes_before_upstash_and_the_key_is_never_printed():
    from birds.web.settings import Settings

    s = Settings(supabase_url="https://ref.supabase.co", supabase_secret_key="sb_secret_x",
                 quota_store_url="https://eu1.upstash.io", quota_store_token="t")  # fmt: skip
    assert isinstance(Q.store_from(s), Q.SupabaseStore) and "sb_secret_x" not in repr(s)
    assert isinstance(Q.store_from(Settings(quota_store_url="https://eu1.upstash.io", quota_store_token="t")),
                      Q.UpstashStore)  # fmt: skip
    assert Q.store_from(Settings()) is None
