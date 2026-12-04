"""« Lien de partage » (birds/web/share.py, docs/SHARE.md) against MemoryShares: who may share, the snapshot's
allowlist (no attachment content, no personal card, no model name, no steps), the personal data masked by default,
expiry and revocation, the public page (noindex, strict CSP, no store, embedded JSON that cannot close its tag), the
rate limits, and that nothing readable reaches the « database »."""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.web import share
from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.share_store import MemoryShares
from birds.web.workspace import crypto

UID = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
KEY = "k1:" + base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
MIGRATION = Path(__file__).resolve().parents[1] / "deploy" / "supabase" / "migrations" / "0012_share_links.sql"


class Who:
    def __init__(self, uid, email="ana@example.org", tier="free"):
        self.id, self.email, self.tier = uid, email, tier


def make(mode="1", who=None, clock=None):
    app = create_app(Settings(demo_delay=0.0, rate_limit=0))
    cfg = app.state.share
    cfg.enabled, cfg.mode = True, mode
    cfg.ring = crypto.Keyring.parse(KEY)
    cfg.store = MemoryShares(clock=clock) if clock else MemoryShares()
    cfg.admin_emails = frozenset({"owner@example.org"})
    current = who if who is not None else [Who(UID)]
    app.state.account_of = lambda request: current[0]
    return app, cfg, current


SECRET_DOC = "Contrat confidentiel : salaire 98 000 euros"


def conv(**extra):
    return {
        "id": "c1", "title": "Plan de mobilité",
        "turns": [
            {"role": "user", "id": "u1", "content": "Écris à jean.dupont@example.org, tél. 06 12 34 56 78",
             "sent": SECRET_DOC, "attachments": [{"name": "contrat.pdf"}], "images": [{"name": "photo.jpg"}]},
            {"role": "assistant", "id": "a1", "mode": "server", "reasoning": "je pense…",
             "steps": [{"tool": "web_search", "arguments": {"q": "secret query"}}],
             "answer": {"content": "Voici le plan [1]. IBAN FR76 3000 6000 0112 3456 7890 189.",
                        "sources": [{"n": 1, "title": "ADEME", "url": "https://ademe.fr/x"},
                                    {"n": 2, "title": "bad", "url": "javascript:alert(1)"}],
                        "widgets": [{"type": "weather", "place": {"name": "Paris"}, "summary": {"label": "Soleil"}},
                                    {"type": "brief", "city": "Lyon"}, {"type": "recall", "items": ["old chat"]},
                                    {"type": "datacard", "name": "paie.xlsx"}, {"type": "<script>", "x": 1}],
                        "charts": [{"title": "CO2", "series": [{"name": "a", "values": [1, 2]}]}],
                        "web_images": [{"src": "/api/img?u=x&s=y", "title": "Vélo", "page": "https://w.org/p"},
                                       {"src": "https://evil.test/a.png", "title": "tiers"}],
                        "draft_email": {"to": ["boss@corp.fr"], "subject": "x", "body": "y"},
                        "canvas": {"kind": "doc"}},
             "files": [{"name": "plan.docx", "data": "AAAA"}],
             "usage": {"energy_wh": 0.42, "energy_kind": "estimated", "seconds": 3.1, "prompt_tokens": 100,
                       "completion_tokens": 50, "model": "base-model-xyz", "endpoint": "https://gpu.internal"}},
            {"role": "user", "id": "u2", "content": "auto", "hidden": True},
        ],
        **extra,
    }  # fmt: skip


def body(**kw):
    return {"conv": kw.pop("conv", conv()), "lang": "fr", **kw}


def test_snapshot_is_an_allowlist():
    snap, report = share.build(conv(), share.Options())
    text = json.dumps(snap, ensure_ascii=False)
    for never in (SECRET_DOC, "contrat.pdf", "photo.jpg", "secret query", "je pense", "base-model-xyz", "gpu.internal",
                  "Lyon", "old chat", "paie.xlsx", "boss@corp.fr", "plan.docx", "javascript:", "evil.test", "<script>",
                  "jean.dupont@example.org", "06 12 34 56 78", "FR76 3000"):  # fmt: skip
        assert never not in text, never
    user, bird = snap["turns"]
    assert user == {"role": "user", "id": "u1", "content": "Écris à [e-mail masqué], tél. [téléphone masqué]",
                    "att": 1, "img": 1}  # fmt: skip
    assert "[IBAN masqué]" in bird["answer"]["content"]
    assert [w["type"] for w in bird["answer"]["widgets"]] == ["weather"]
    assert bird["answer"]["sources"] == [{"n": 1, "title": "ADEME", "url": "https://ademe.fr/x"}]
    assert bird["answer"]["web_images"] == [{"src": "/api/img?u=x&s=y", "title": "Vélo", "page": "https://w.org/p"}]
    assert bird["usage"] == {"energy_wh": 0.42, "seconds": 3.1, "prompt_tokens": 100, "completion_tokens": 50,
                             "energy_kind": "estimated"}  # fmt: skip
    assert report["found"] == {"email": 1, "phone": 1, "iban": 1}
    ex = report["excluded"]
    assert ex["attachments"] == 1 and ex["images"] == 1 and ex["personal_cards"] == 2 and ex["file_cards"] == 1
    assert ex["files"] == 1 and ex["drafts"] == 1 and ex["canvas"] == 1
    assert report["messages"] == 1 and report["answers"] == 1 and report["cards"] == 1 and report["charts"] == 1


def test_options_unmask_and_files_are_the_persons_choice():
    snap, report = share.build(conv(), share.Options(mask=False, files=True, lang="en"))
    text = json.dumps(snap, ensure_ascii=False)
    assert "jean.dupont@example.org" in text and report["found"]["email"] == 1
    assert "paie.xlsx" in text and "contrat.pdf" in text  # the card and the name, never the content
    assert SECRET_DOC not in text and "Lyon" not in text  # personal cards stay out whatever is ticked


def test_personal_data_finder_is_careful():
    found = share.find_personal
    assert [k for *_, k in found("IBAN FR76 3000 6000 0112 3456 7890 189")] == ["iban"]
    assert found("Code FR76 3000 6000 0112 3456 7890 180") == []  # bad checksum: not an IBAN
    assert [k for *_, k in found("carte 4970 1012 3456 7890")] == []  # Luhn fails
    assert [k for *_, k in found("carte 4111 1111 1111 1111")] == ["card"]
    assert [k for *_, k in found("+33 6 12 34 56 78 ou 01.23.45.67.89")] == ["phone", "phone"]
    assert found("En 2024, 12 345 678 tonnes ; version 1.2.3") == []
    masked = share.mask_text("a@b.co", "en", {}, True)
    assert masked == "[email hidden]"


def test_who_may_share():
    app, cfg, who = make(mode="owner")
    with TestClient(app) as c:
        r = c.post("/api/share/preview", json=body())
        assert r.status_code == 404 and r.json()["detail"]["code"] == "share_off"
        assert c.get("/api/share/state").json()["available"] is False
        who[0] = Who(UID, "owner@example.org")
        assert c.get("/api/share/state").json()["available"] is True
        assert c.post("/api/share/preview", json=body()).status_code == 200
        who[0] = None
        assert c.post("/api/share/preview", json=body()).status_code == 401
        who[0] = Who(UID, "owner@example.org")
        r = c.post("/api/share", json=body(), headers={"Origin": "https://evil.test"})
        assert r.status_code == 403
        cfg.ring = None  # no BIRD_DATA_KEY: off
        assert c.post("/api/share/preview", json=body()).status_code == 404
        assert c.get("/api/health").json()["share"] is False


def test_temporary_and_secure_conversations_cannot_be_shared():
    app, _, _ = make()
    with TestClient(app) as c:
        for extra in ({"temp": True}, {"secure": True}):
            r = c.post("/api/share", json=body(conv=conv(**extra)))
            assert r.status_code == 422 and r.json()["detail"]["code"] == "not_shareable"
        r = c.post("/api/share", json=body(conv={"id": "c2", "turns": []}))
        assert r.json()["detail"]["code"] == "empty"
        r = c.post("/api/share", json=body(conv={"id": "c2", "turns": [{"role": "user", "content": "x"}]}))
        assert r.json()["detail"]["code"] == "empty"  # no answer: nothing worth a page


def test_bird_local_page_never_shares():
    app, cfg, _ = make()
    app.state.bird_local = object()
    with TestClient(app) as c:
        assert c.post("/api/share/preview", json=body()).status_code == 404
        assert cfg.deploy(app) is False


def test_make_list_view_revoke_and_nothing_clear_in_the_database():
    app, cfg, _ = make()
    with TestClient(app) as c:
        r = c.post("/api/share", json=body(expires="30d"))
        assert r.status_code == 200
        got = r.json()
        sid = got["id"]
        assert re.fullmatch(r"[A-Za-z0-9_-]{22}", sid) and got["url"].endswith(f"/s/{sid}")
        for op, args in cfg.store.calls:
            dump = json.dumps(args, ensure_ascii=False)
            assert "Plan de mobilité" not in dump and "Voici le plan" not in dump, op
        mine = c.get("/api/share").json()["items"]
        assert [(m["id"], m["title"], m["views"], m["conv_id"]) for m in mine] == [(sid, "Plan de mobilité", 0, "c1")]
        page = c.get(f"/s/{sid}", headers={"accept-language": "fr"})
        assert page.status_code == 200
        h = page.headers
        assert "noindex" in h["x-robots-tag"] and h["cache-control"] == "private, no-store"
        assert "frame-src 'none'" in h["content-security-policy"] and "script-src 'self'" in h["content-security-policy"]
        assert '<meta name="robots" content="noindex' in page.text
        assert "Reprendre dans Bird" in page.text and f"/?partage={sid}" in page.text
        assert c.get("/api/share").json()["items"][0]["views"] == 1
        # « Reprendre dans Bird » reads the snapshot (not a view)
        snap = c.get(f"/api/s/{sid}").json()["snapshot"]
        assert snap["title"] == "Plan de mobilité" and len(snap["turns"]) == 2
        assert c.get("/api/share").json()["items"][0]["views"] == 1
        # another person cannot revoke it
        app.state.account_of = lambda request: Who(OTHER, "zoe@example.org")
        assert c.delete(f"/api/share/{sid}").status_code == 404
        assert c.get("/api/share").json()["items"] == []
        app.state.account_of = lambda request: Who(UID)
        assert c.delete(f"/api/share/{sid}").json() == {"ok": True}
        gone = c.get(f"/s/{sid}")
        assert gone.status_code == 404 and "plus disponible" in gone.text and "Voici le plan" not in gone.text
        assert c.get(f"/api/s/{sid}").status_code == 404


def test_snapshot_is_taken_at_share_time():
    app, _, _ = make()
    with TestClient(app) as c:
        sid = c.post("/api/share", json=body()).json()["id"]
        later = conv()
        later["turns"].append({"role": "user", "id": "u9", "content": "message écrit après"})
        c.post("/api/share/preview", json=body(conv=later))
        assert "message écrit après" not in c.get(f"/s/{sid}").text
        assert len(c.get(f"/api/s/{sid}").json()["snapshot"]["turns"]) == 2


def test_expiry():
    now = [1_800_000_000.0]
    app, cfg, _ = make(clock=lambda: now[0])
    with TestClient(app) as c:
        sid = c.post("/api/share", json=body(expires="1d")).json()["id"]
        row = cfg.store.rows[sid]
        row["expires"] = now[0] + 86400  # the clock of the store
        assert c.get(f"/s/{sid}").status_code == 200
        now[0] += 86401
        assert c.get(f"/s/{sid}").status_code == 404
        assert sid not in cfg.store.rows  # deleted when asked once expired
        never = c.post("/api/share", json=body(expires="never")).json()
        assert never["expires"] is None


def test_embedded_json_cannot_break_out_of_its_tag():
    app, _, _ = make()
    evil = conv()
    evil["title"] = "</script><script>alert(1)</script>"
    evil["turns"][1]["answer"]["content"] = "<img src=x onerror=alert(1)> </script>"
    with TestClient(app) as c:
        sid = c.post("/api/share", json=body(conv=evil)).json()["id"]
        page = c.get(f"/s/{sid}").text
        data = page.split('<script type="application/json" id="sh-data">')[1].split("</script>")[0]
        assert "<" not in data and ">" not in data
        assert json.loads(data)["snap"]["title"] == evil["title"]
        assert "<script>alert" not in page and "&lt;/script&gt;" in page  # the title in the shell is escaped


def test_rate_limits_and_daily_cap():
    app, cfg, _ = make()
    with TestClient(app) as c:
        codes = [c.post("/api/share", json=body()).status_code for _ in range(11)]
        assert codes[:10] == [200] * 10 and codes[10] == 429
    app, cfg, _ = make()
    cfg.store.daily[(UID, __import__("datetime").datetime.now(__import__("datetime").UTC).date().isoformat())] = 30
    with TestClient(app) as c:
        r = c.post("/api/share", json=body())
        assert r.status_code == 429 and r.json()["detail"]["code"] == "limit_day"


def test_revoke_all_needs_confirmation():
    app, cfg, _ = make()
    with TestClient(app) as c:
        c.post("/api/share", json=body())
        c.post("/api/share", json=body())
        assert c.post("/api/share/revoke-all", json={}).status_code == 400
        assert c.post("/api/share/revoke-all", json={"confirm": True}).json() == {"ok": True, "revoked": 2}
        assert cfg.store.rows == {}


def test_bad_ids_never_reach_the_store():
    app, cfg, _ = make()
    with TestClient(app) as c:
        for sid in ("short", "x" * 23, "a/../b"):
            r = c.get(f"/s/{sid}")
            assert r.status_code == 404
        assert all(op != "get" for op, _ in cfg.store.calls)


def test_sealed_row_opens_only_for_its_link():
    ring = crypto.Keyring.parse(KEY)
    kid, blob = crypto.seal(ring, {"t": 1}, uid=UID, kind="share", rid="A" * 22)
    with pytest.raises(crypto.SealError):
        crypto.open_(ring, kid, blob, uid=UID, kind="share", rid="B" * 22)
    with pytest.raises(crypto.SealError):
        crypto.open_(ring, kid, blob, uid=OTHER, kind="share", rid="A" * 22)


def test_migration_is_private_sealed_and_owner_bound():
    sql = MIGRATION.read_text()
    code = "\n".join(line.split("--")[0] for line in sql.splitlines())
    assert "alter table bird.share_links enable row level security" in code
    assert "alter table bird.share_daily enable row level security" in code
    assert "create policy" not in code  # no client role reads it: the server's function only
    assert "to anon" not in code and "to authenticated" not in code
    assert "grant execute on function public.bird_share(text, uuid, jsonb) to service_role" in code
    assert "security definer" in code and "set search_path = ''" in code
    assert "on delete cascade" in code
    fn = code.split("function public.bird_share(")[1]
    for op in ("revoke", "list"):
        assert f"if op = '{op}'" in fn or op == "list"
    assert "where user_id = uid and id = args->>'id'" in fn  # a revoke is the owner's
    assert "check (id ~ '^[A-Za-z0-9_-]{22}$')" in code
