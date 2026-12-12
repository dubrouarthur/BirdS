"""Concurrent Atelier admission against memory and a disposable Postgres (migrations 0022, 0023).

Only the provider is simulated. Each PgStore call opens its own psql connection as service_role.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from birds.workshop.lifecycle import FakeDriver, Manager
from tests import test_workshop

FLEET = 30
db = test_workshop.db


class _Provider(FakeDriver):
    """Protect the fake's ID counter and iteration over its machines, never the database calls."""

    def __init__(self):
        super().__init__()  # deliberately no provider cap: an extra create must fail the test
        self.lock = threading.Lock()

    def create(self, spec):
        with self.lock:
            return super().create(spec)

    def health(self, url, token):
        with self.lock:
            return super().health(url, token)


@pytest.fixture
def fleet(db, request):
    provider = _Provider()
    pool = getattr(request, "param", 2)
    return Manager(db, provider, test_workshop.SECRET, cap=2, fleet_cap=FLEET, pool=pool, health=provider.health,
                   runner_env={"RUNNER_BIRD_RELAY": "1"}, clock=getattr(db, "now", time.time))


def _simultaneous(fleet, requests):
    gate = threading.Barrier(len(requests), timeout=15)

    def open_project(pair):
        gate.wait()
        return fleet.ensure(*pair)

    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        return dict(zip(requests, pool.map(open_project, requests), strict=True))


@pytest.mark.parametrize("fleet", [0, 2], indirect=True, ids=["pool-0", "pool-2"])
def test_thirty_accounts_and_a_race_for_the_last_released_slot(fleet):
    assert fleet.refill()["ready"] == fleet.driver.n == fleet.pool
    owners = ["user:" + fleet.store.new_account() for _ in range(FLEET + 1)]
    # Identical project keys must not share a machine or credentials across accounts.
    machines = _simultaneous(fleet, [(owner, "site") for owner in owners[:-1]])
    assert all(m.ready for m in machines.values())
    assert sum(m.pooled for m in machines.values()) == fleet.pool
    assert len({m.url for m in machines.values()}) == len({m.token for m in machines.values()}) == FLEET
    assert fleet.store.call("pool_list", None, {})["pool"] == []
    denied = fleet.ensure(owners[-1], "site")
    assert (denied.state, denied.reason, denied.url, denied.token) == ("queued", "fleet", None, None)
    assert len(fleet.driver.machines) == fleet.driver.n == FLEET

    # One free slot, eight new claims. The transaction must count preparing machines as well as ready ones.
    retired = machines[owners[0], "site"]
    assert fleet.destroy(owners[0], "site")
    assert fleet.driver.health(retired.url, retired.token) is None
    contenders = [(owners[-1], "site")] + [("user:" + fleet.store.new_account(), "site") for _ in range(7)]
    results = _simultaneous(fleet, contenders)
    winner, = [pair for pair, m in results.items() if m.ready]
    assert all((m.state, m.reason) == ("queued", "fleet") for pair, m in results.items() if pair != winner)
    assert results[winner].url not in {m.url for m in machines.values()}
    assert results[winner].token not in {m.token for m in machines.values()}
    assert len(fleet.driver.machines) == FLEET and fleet.driver.n == FLEET + 1
    assert fleet.ensure(*winner).url == results[winner].url
    assert fleet.driver.n == FLEET + 1


def test_concurrent_projects_respect_the_per_account_quota(fleet):
    owner = "user:" + fleet.store.new_account()
    results = _simultaneous(fleet, [(owner, f"project-{i}") for i in range(8)])
    ready = [pair for pair, m in results.items() if m.ready]
    assert len(ready) == fleet.driver.n == 2
    rejected = [pair for pair, m in results.items() if (m.state, m.reason) == ("queued", "cap")]
    assert len(rejected) == 6
    assert fleet.destroy(*ready[0])
    assert fleet.ensure(*rejected[0]).ready
    assert fleet.ensure(*rejected[1]).reason == "cap"
    assert len(fleet.driver.machines) == 2 and fleet.driver.n == 3
