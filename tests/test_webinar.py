"""Webinar sign-ups (birds/web/webinar.py, docs/WEBINAR.md): validation, consent, honeypot, no enumeration, the store
called with clean values only, the key never in an answer, same origin and rate limit, the site's form."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.web import webinar as W
from birds.web.server import create_app
from birds.web.settings import Settings

SITE = Path(__file__).resolve().parents[1] / "site"


class FakeStore:
    def __init__(self, fail=False):
        self.calls, self.seen, self.fail = [], set(), fail

    def register(self, reg):
        if self.fail:
            raise RuntimeError("store answered 500 with sb_secret_XYZ")
        self.calls.append(reg)
        new = reg["email"] not in self.seen
        self.seen.add(reg["email"])
        return new


def client(store=None):
    app = create_app(Settings(demo_delay=0.0, rate_limit=0))
    app.state.webinar_store = store
    return TestClient(app)


OK = {"email": "  Claire@Exemple.FR ", "name": "Claire\nMartin", "organisation": "  Atelier   Lumière ", "consent": True}


def test_closed_without_a_store():
    with client() as c:
        assert c.get("/api/webinar").json() == {"open": False}
        r = c.post("/api/webinar", json=OK)
        assert r.status_code == 503 and r.json()["detail"]["code"] == "closed"


def test_a_sign_up_reaches_the_store_cleaned():
    store = FakeStore()
    with client(store) as c:
        assert c.get("/api/webinar").json() == {"open": True}
        r = c.post("/api/webinar", json={**OK, "lang": "en"})
        assert r.status_code == 200 and r.json() == {"ok": True}
    reg = store.calls[0]
    assert reg["email"] == "claire@exemple.fr"
    assert reg["name"] == "Claire Martin" and reg["organisation"] == "Atelier Lumière"
    assert reg["lang"] == "en" and reg["consent"] is True and reg["webinar"] == "lancement"


def test_the_same_answer_for_a_known_address():
    store = FakeStore()
    with client(store) as c:
        a = c.post("/api/webinar", json=OK).json()
        b = c.post("/api/webinar", json=OK).json()
    assert a == b == {"ok": True} and len(store.calls) == 2


@pytest.mark.parametrize("email", ["pas-un-mail", "a@b", "@exemple.fr", "a b@exemple.fr"])
def test_bad_addresses_are_refused(email):
    store = FakeStore()
    with client(store) as c:
        r = c.post("/api/webinar", json={**OK, "email": email})
    assert r.status_code in (422,) and not store.calls


def test_consent_is_required():
    store = FakeStore()
    with client(store) as c:
        r = c.post("/api/webinar", json={**OK, "consent": False})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_consent" and not store.calls


def test_the_honeypot_stores_nothing_and_says_ok():
    store = FakeStore()
    with client(store) as c:
        r = c.post("/api/webinar", json={**OK, "website": "http://spam.example"})
    assert r.json() == {"ok": True} and not store.calls


def test_a_store_failure_never_leaks_its_words():
    with client(FakeStore(fail=True)) as c:
        r = c.post("/api/webinar", json=OK)
    assert r.status_code == 503 and "sb_secret" not in r.text and "500" not in r.json()["detail"]["message"]


def test_cross_origin_and_rate_limit():
    store = FakeStore()
    with client(store) as c:
        assert c.post("/api/webinar", json=OK, headers={"Origin": "https://evil.example"}).status_code == 403
        codes = [c.post("/api/webinar", json={**OK, "email": f"p{i}@exemple.fr"}).status_code for i in range(7)]
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_store_needs_https_and_a_key():
    with pytest.raises(ValueError):
        W.SupabaseWebinar("http://x.supabase.co", "k")
    with pytest.raises(ValueError):
        W.SupabaseWebinar("https://x.supabase.co", "")
    assert W.store_from(Settings()) is None


def test_the_store_calls_the_rpc_with_the_secret_key_only_in_headers():
    seen = {}

    class Http:
        def post(self, url, json, headers, timeout):
            seen.update(url=url, json=json, headers=headers)

            class R:
                status_code = 200

                @staticmethod
                def json():
                    return {"ok": True, "new": True}

            return R()

    st = W.SupabaseWebinar("https://abc.supabase.co/", "sb_secret_k", client=Http())
    assert st.register({"email": "a@b.fr"}) is True
    assert seen["url"] == "https://abc.supabase.co/rest/v1/rpc/bird_webinar_register"
    assert seen["headers"]["apikey"] == "sb_secret_k" and seen["json"] == {"reg": {"email": "a@b.fr"}}


def test_the_site_has_the_form_in_french_and_english():
    for page in (SITE / "index.html", SITE / "en" / "index.html"):
        html = page.read_text(encoding="utf-8")
        assert 'id="webinaire"' in html and "data-webinar" in html, page
        assert 'name="website"' in html and 'name="consent"' in html, page
        assert "style=" not in html.split('id="webinaire"', 1)[1].split("</section>", 1)[0]
