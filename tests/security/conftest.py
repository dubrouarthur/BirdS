"""Fixtures of the security bench (secbench.py): fake DNS, recorded egress, the router cache cleared."""

from __future__ import annotations

import pytest
import secbench

from birds.harness import guard


def pytest_configure(config):
    config.addinivalue_line("markers", "root: needs root (runs a second account with runuser)")


@pytest.fixture(autouse=True)
def _dns(monkeypatch):
    monkeypatch.setattr(guard, "resolve", secbench.resolve)


@pytest.fixture(autouse=True)
def _router_cache():
    from birds.harness import router

    router._cache.clear()
    yield
    router._cache.clear()


@pytest.fixture
def egress():
    return secbench.Egress()
