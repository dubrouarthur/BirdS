"""Image rights at the web boundary, with in-memory accounts and no external image provider."""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from birds.harness import imagegen as ig
from birds.harness.tools.image import generate_image
from birds.web import images_web
from birds.web.accounts import Member
from birds.web.settings import Settings
from birds.web.subscriptions import Limits
from tests.test_account_plan_quota import PLAN, Plans
from tests.test_accounts import Model, make, sign_in


@pytest.mark.parametrize("plan_id,price", [
    ("essential", 100), ("plus", 500), ("pro", 1999), ("max", 10000), ("custom", 77),
])
def test_paid_assignments_use_their_own_cap_not_the_cached_free_tier(plan_id, price):
    member = Member("m1", "m1@example.invalid", "free")
    plan = Limits.model_validate({**PLAN, "id": plan_id, "tier": "free", "price_cents": price})
    for cap, expected in ((None, 3), (0, 0), (12, 12)):
        plan.access.images = cap
        assert images_web.limit_for(Settings(pro_daily_images=3), member, plan) == (expected, "pro")
    assert images_web.limit_for(Settings(), None, plan) == (0, "anon")


def test_missing_or_zero_price_never_upgrades_a_member_even_with_admin_email_or_a_stale_pro_cookie():
    member = Member("m1", "owner@example.invalid", "pro")
    settings = Settings(user_daily_images=9, admin_emails=(member.email,))
    for name, price in (("free", 0), ("free", 5), ("custom", None), ("custom", 0)):
        plan = Limits.model_validate({**PLAN, "id": name, "price_cents": price, "access": {"images": 20}})
        assert images_web.limit_for(settings, member, plan) == (0, "free")
    assert images_web.limit_for(settings, member, require_plan=True) == (0, "free")
    assert images_web.limit_for(settings, replace(member, tier="free")) == (0, "free")
    assert images_web.limit_for(Settings(anon_daily_images=2), None) == (0, "anon")
    assert images_web.limit_for(Settings(anon_daily_images=2), None, standalone=True) == (2, "anon")


def test_health_and_atomic_chat_grants_cover_implicit_tools_and_edits(monkeypatch):
    calls = []

    def run(self, request, ctx):
        who = ig.caller()
        if who.closed:
            for args in ({"prompt": "cover illustration"}, {"prompt": "red background", "edit": "change"}):
                tool = SimpleNamespace(lang="en")
                generate_image(args, tool)  # simulate an out-of-date tool call from the model
                assert tool.step_info["quota"] == "closed"
            assert not who.references and not who.edit_requested
        calls.append((who.closed, who.limit))
        ctx.emit({"type": "answer", "content": "OK"})

    monkeypatch.setattr(Model, "tools", ["read_file", "generate_image"])
    monkeypatch.setattr(Model, "images", True, raising=False)
    monkeypatch.setattr(Model, "run", run)
    app, db = make(Plans(), anon_daily_images=5, user_daily_images=5)
    db.plan = {**PLAN, "id": "essential", "tier": "free", "price_cents": 100, "access": {"images": 4}}
    endpoint = replace(ig.BUILTIN, label="private-label", model="private/model", base_url="https://private.invalid")
    monkeypatch.setattr(ig, "active", lambda: endpoint)
    posted = {"messages": [{"role": "user", "content": "Crée un Word et illustre la couverture."}]}

    with TestClient(app) as c:
        def verify(eligible, enabled):
            health = c.get("/api/health").json()
            state = health["image_generation"]
            assert state == {"eligible": eligible, "enabled": enabled,
                             "model_label": ig.IMAGE_BRAND if enabled else None}
            assert "private" not in str(state) and health["images"] is True
            assert ("generate_image" in health["tools"]) == enabled
            tools = {row["name"]: row["state"] for row in health["tools_info"]["tools"]}
            assert tools["generate_image"] == ("on" if enabled else "off")

        verify(False, False)
        assert c.post("/api/chat", json=posted).status_code == 200
        assert sign_in(c).status_code == 200
        verify(True, True)
        assert c.post("/api/chat", json=posted).status_code == 200
        # A stale UI and an authenticated cookie must not outlive a plan change.
        db.plan["access"] = {"images": 0}
        assert c.post("/api/chat", json=posted).status_code == 200
        verify(True, False)
        db.plan.update(id="free", price_cents=0, access={"images": 1000})
        assert c.post("/api/chat", json=posted).status_code == 200
        verify(False, False)
    assert calls == [(True, 0), (False, 4), (True, 0), (True, 0)]
    assert ig.caller() is None
