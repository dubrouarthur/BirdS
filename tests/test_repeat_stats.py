"""The repeat counters (birds/web/repeat_stats.py, docs/CACHES.md): normalization, salts that change every day,
histograms, no text in clear in what leaves the process, one flush a minute, a broken store never in the way."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from birds.harness import answer_cache, toolcache
from birds.web import quota, repeat_stats
from birds.web.quota import MemoryStore

SECRET = b"r" * 32
DAY1 = datetime.fromisoformat("2026-12-02T10:00:00+01:00").timestamp()
DAY2 = DAY1 + 86400


class Recording(MemoryStore):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.sent: list[list] = []
        self.fail = False

    def pipeline(self, commands):
        if self.fail:
            raise RuntimeError("down")
        assert len(commands) <= 32
        self.sent += [list(c) for c in commands]
        return super().pipeline(commands)


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(toolcache, "STATS", toolcache.Counter())
    monkeypatch.setattr(answer_cache, "STATS", answer_cache.Counter())
    repeat_stats.reset()
    repeat_stats.configure(SECRET, "Europe/Paris", enabled=True)
    repeat_stats.observe_turn(True)
    yield
    repeat_stats.reset()
    repeat_stats.configure(None)


def get(store, name):
    v = store.pipeline([["GET", name]])[0]
    return int(v) if v is not None else 0


@pytest.mark.parametrize(
    "a,b",
    [
        ("Météo   Paris ?", "meteo paris"),
        ("Qui est Marie Curie ?!", "qui est marie curie"),
        ("１００ dollars en euros", "100 dollars en euros"),  # NFKC: full-width digits
        ("L'ÉTÉ à Nîmes…", "l ete a nimes"),
    ],
)
def test_normalization(a, b):
    assert repeat_stats.normalize(a) == repeat_stats.normalize(b) == b
    assert len(repeat_stats.normalize("x " * 1000)) == 500


def test_repetition_people_and_histograms():
    store = Recording(now=lambda: DAY1)
    for who in ("alice", "alice", "bob", "carol", "carol", "dave", "erin"):
        repeat_stats.observe_question("Météo Paris ?", "fr", who, True, DAY1)
    repeat_stats.observe_question("100 dollars en euros", "fr", "alice", False, DAY1)
    assert repeat_stats.flush(store, DAY1, force=True) > 0
    d = "2026-12-02"
    assert get(store, f"rs:{d}:first") == 2 and get(store, f"rs:{d}:repeat") == 6
    assert get(store, f"rs:{d}:self_repeat") == 2  # alice and carol asked twice
    assert get(store, f"rs:{d}:eligible") == 7 and get(store, f"rs:{d}:eligible_repeat") == 6
    assert get(store, f"rs:{d}:n2") == 1 and get(store, f"rs:{d}:n3_5") == 1 and get(store, f"rs:{d}:n6_20") == 1
    rk = [c for c in store.sent if c[0] == "INCRBY" and c[1].startswith(f"rk:{d}:")]
    assert len(rk) == 6  # five distinct people for the weather, one for the currency
    summary = repeat_stats.summary(store, [d])
    assert summary[d]["repeat_rate"] == 0.75 and summary[d]["self_repeat_rate"] == 0.25


def test_salt_changes_every_day():
    store = Recording(now=lambda: DAY1)
    repeat_stats.observe_question("météo Paris", "fr", "alice", True, DAY1)
    repeat_stats.observe_question("météo Paris", "fr", "alice", True, DAY2)
    repeat_stats.flush(store, DAY2, force=True)
    keys = [c[1] for c in store.sent if c[0] == "INCRBY" and c[1].startswith("rq:")]
    assert len(keys) == 2
    assert keys[0].split(":")[2] != keys[1].split(":")[2]  # the same question, unlinkable across days
    exp = [c for c in store.sent if c[0] == "EXPIREAT" and c[1].startswith("rq:")]
    assert all(int(c[2]) <= DAY2 + 2 * 86400 for c in exp)  # individual keys: D+2


def test_nothing_in_clear_leaves_the_process():
    store = Recording(now=lambda: DAY1)
    text = "Quelle est la météo à Valenciennes pour Jean-Baptiste ?"
    repeat_stats.observe_question(text, "fr", "203.0.113.7", True, DAY1)
    steps = [SimpleNamespace(tool="get_weather", arguments={"place": "Valenciennes", "day": "demain"}, error=None),
             SimpleNamespace(tool="web_search", arguments={"query": "Jean-Baptiste Valenciennes"}, error=None),
             SimpleNamespace(tool="check_identifier", arguments={"value": "FR7630006000011234567890189"}, error=None),
             SimpleNamespace(tool="read_file", arguments={"path": "salaires.xlsx"}, error=None),
             SimpleNamespace(tool="get_brief", arguments={"day": "today"}, error=None)]  # fmt: skip
    repeat_stats.observe_steps(steps, DAY1)
    repeat_stats.flush(store, DAY1, force=True)
    dump = json.dumps(store.sent, ensure_ascii=False).lower()
    for word in ("valenciennes", "jean", "baptiste", "météo", "meteo", "203.0.113", "fr76", "salaires", "demain"):
        assert word not in dump
    tools = {c[1].split(":")[2] for c in store.sent if c[1].startswith("ta:")}
    assert tools == {"get_weather", "web_search"}  # never check_identifier, files, nor the brief « here »


def test_tool_repeats_are_counted():
    store = Recording(now=lambda: DAY1)
    for place in ("Paris", "paris ", "Lyon"):
        repeat_stats.observe_steps([SimpleNamespace(tool="get_weather", arguments={"place": place}, error=None)], DAY1)
    repeat_stats.flush(store, DAY1, force=True)
    assert get(store, "ts:2026-12-02:get_weather:first") == 2 and get(store, "ts:2026-12-02:get_weather:repeat") == 1


def test_steps_of_turns_not_hosted_are_not_observed():
    repeat_stats.observe_turn(False)
    store = Recording(now=lambda: DAY1)
    repeat_stats.observe_steps([SimpleNamespace(tool="get_weather", arguments={"place": "Paris"}, error=None)], DAY1)
    repeat_stats.flush(store, DAY1, force=True)
    assert not [c for c in store.sent if c[1].startswith("ta:")]


def test_cache_layer_counters_are_flushed_as_deltas():
    store = Recording(now=lambda: DAY1)
    toolcache.count("l2", "api.met.no", "hit_l2", 3)
    answer_cache.count("hit_potential")
    repeat_stats.flush(store, DAY1, force=True)
    toolcache.count("l2", "api.met.no", "hit_l2", 2)
    repeat_stats.flush(store, DAY1 + 61)
    assert get(store, "cs:2026-12-02:l2:api.met.no:hit_l2") == 5
    assert get(store, "cs:2026-12-02:memo:-:hit_potential") == 1


def test_flush_at_most_once_a_minute():
    store = Recording(now=lambda: DAY1)
    repeat_stats.observe_question("bonjour", "fr", "a", True, DAY1)
    assert repeat_stats.flush(store, DAY1) > 0
    repeat_stats.observe_question("bonjour", "fr", "b", True, DAY1 + 10)
    assert repeat_stats.flush(store, DAY1 + 10) == 0
    assert repeat_stats.flush(store, DAY1 + 61) > 0


def test_a_broken_store_never_raises():
    store = Recording(now=lambda: DAY1)
    store.fail = True
    repeat_stats.observe_question("bonjour", "fr", "a", True, DAY1)
    assert repeat_stats.flush(store, DAY1, force=True) == 0
    assert repeat_stats.summary(store, ["2026-12-02"]) == {"error": "store_unavailable"}
    repeat_stats.flush_soon(None)


def test_off_without_a_stable_key():
    repeat_stats.configure(None)
    store = Recording(now=lambda: DAY1)
    repeat_stats.observe_question("bonjour", "fr", "a", True, DAY1)
    assert repeat_stats.flush(store, DAY1, force=True) == 0 and store.sent == []


def test_works_with_the_counters_only_store():
    """The quota store's commands (INCRBY, EXPIREAT, GET) are enough: Supabase's bird_quota needs no migration."""
    store = quota.MemoryStore(now=lambda: DAY1)
    repeat_stats.observe_question("bonjour", "fr", "a", True, DAY1)
    assert repeat_stats.flush(store, DAY1, force=True) > 0
