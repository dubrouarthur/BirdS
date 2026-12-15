"""One unsent draft before a sign-in redirect. Never store conversation history here."""
import secrets
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.test_sso import BASE, make

PATH = "/api/auth/sso/draft"


def test_unsent_question_is_temporary_confidential_and_isolated_between_tabs():
    app, fake = make()
    one, two = str(uuid4()), str(uuid4())
    with TestClient(app, base_url=BASE, headers={"Origin": BASE}) as c:
        for i, tab in enumerate([one, two]):
            r = c.post(PATH, json={"tab": tab, "text": f"Message privé {i}"})
            assert r.json() == {"ok": True}
            cookie = r.headers["set-cookie"]
            assert all(flag in cookie for flag in ("HttpOnly", "Secure", "Max-Age=600", "SameSite=strict", f"Path={PATH}"))
            assert "Message" not in cookie and tab not in cookie
            assert "no-store" in r.headers["cache-control"]
            assert "bird_pending" not in c.build_request("GET", "/api/auth/me").headers.get("cookie", "")
        for i, tab in [(1, two), (0, one)]:
            r = c.post(PATH + "/take", json={"tab": tab})
            assert r.json() == {"text": f"Message privé {i}"} and "no-store" in r.headers["cache-control"]
            assert c.post(PATH + "/take", json={"tab": tab}).json() == {"text": ""}
        assert not fake.calls


@pytest.mark.parametrize("event", ["tamper", "expiry", "another_tab", "different_instance"])
def test_failed_recovery_is_empty_and_never_accepted_as_another_draft(monkeypatch, event):
    from birds.web.sso_draft import Tab

    original = time.time()
    app, _ = make()
    with TestClient(app, base_url=BASE, headers={"Origin": BASE}) as c:
        tab = Tab(tab=str(uuid4()))
        assert c.post(PATH, json={"tab": tab.tab, "text": "Question A"}).status_code == 200
        value = c.cookies[tab.cookie()].strip('"')
        if event == "expiry":
            monkeypatch.setattr(time, "time", lambda: original + 620)
        if event == "tamper":
            value = ("A" if value[0] != "A" else "B") + value[1:]
        if event == "another_tab":
            tab = Tab(tab=str(uuid4()))
        if event == "different_instance":
            app, _ = make(signing_secret=secrets.token_bytes(32))
        with TestClient(app, base_url=BASE, headers={"Origin": BASE}) as other:
            response = other.post(PATH + "/take", headers={"cookie": f"{tab.cookie()}={value}"}, json=tab.model_dump())
            assert response.json() == {"text": ""}


def test_draft_rejects_cross_origin_and_large_message_without_truncating_the_previous_one():
    app, fake = make()
    tab = str(uuid4())
    with TestClient(app, base_url=BASE) as c:
        body = {"tab": tab, "text": "Question B"}
        assert c.post(PATH, json=body).status_code == 403
        assert c.post(PATH, headers={"Origin": "https://other.invalid"}, json=body).status_code == 403
        c.headers.update({"Origin": BASE})
        assert c.post(PATH, json=body).is_success
        assert c.post(PATH, json={**body, "tab": "bad"}).status_code == 422
        assert c.post(PATH, json={**body, "text": secrets.token_hex(4096)}).status_code == 413
        assert c.post(PATH + "/take", json={"tab": tab}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert c.post(PATH + "/take", json={"tab": tab}).json() == {"text": "Question B"}
        assert not fake.calls
