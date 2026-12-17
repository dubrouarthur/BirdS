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
RING = crypto.Keyring.parse(KEY)
MIGRATION = Path(__file__).resolve().parents[1] / "deploy" / "supabase" / "migrations" / "0012_share_links.sql"


class Who:
    def __init__(self, uid, email="ana@example.org", tier="free"):
        self.id, self.email, self.tier = uid, email, tier


def make(mode="1", who=None, clock=None):
    app = create_app(Settings(demo_delay=0.0, rate_limit=0))
    cfg = app.state.share
    cfg.enabled, cfg.mode = True, mode
    cfg.ring = RING
    cfg.store = MemoryShares(clock=clock) if clock else MemoryShares()
    cfg.admin_emails = frozenset({"owner@example.org"})
    current = who if who is not None else [Who(UID)]
    app.state.account_of = lambda request: current[0]
    return app, cfg, current


SECRET_DOC = "Contrat confidentiel : salaire 98 000 euros"


def raw_conv(**extra):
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
                        "charts": [{"id": "c1", "title": "CO2", "type": "bar", "columns": ["Année", "t"],
                                    "rows": [["2023", 1.0], ["2024", 2]], "source": "web"}],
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


def sign(c: dict, ring=RING) -> dict:
    """Each answer signed as the chat's stream signs it (share.signed_event), for the words of its question."""
    question = ""
    for t in c["turns"]:
        if t["role"] == "user":
            question = t["content"]
        elif isinstance(t.get("answer"), dict):
            t["answer"]["sig"] = share.sign_answer(ring, t["answer"], question)
            if isinstance(t.get("usage"), dict):
                t["usage"]["sig"] = share.sign_usage(ring, t["usage"])
    return c


def conv(**extra):
    return sign(raw_conv(**extra))


def body(**kw):
    return {"conv": kw.pop("conv", conv()), "lang": "fr", **kw}


def test_snapshot_is_an_allowlist():
    snap, report = share.build(conv(), share.Options(), RING)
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
    snap, report = share.build(conv(), share.Options(mask=False, files=True, lang="en"), RING)
    text = json.dumps(snap, ensure_ascii=False)
    assert "jean.dupont@example.org" in text and report["found"]["email"] == 1
    assert "paie.xlsx" in text and "contrat.pdf" in text  # the card and the name, never the content
    assert SECRET_DOC not in text and "Lyon" not in text  # personal cards stay out whatever is ticked


def test_the_project_space_card_is_personal():
    """The « projectspace » card (birds/web/project_space.py) holds the person's own count, storage and quotas, and
    its button manages their repositories: never in a shared page, whatever is ticked, counted as a personal card."""
    space = {"type": "projectspace", "v": 1, "lang": "fr", "projects": 12, "max_projects": 12, "bytes": 8_300_000,
             "max_bytes": 200_000_000, "full": "projects", "need": 2_000_000,
             "asks": [{"label": "Relancer la demande", "prompt": "Crée un site pour ma boulangerie"}]}  # fmt: skip
    c = raw_conv()
    weather = {"type": "weather", "place": {"name": "Paris"}, "summary": {"label": "Soleil"}}
    c["turns"][1]["answer"]["widgets"] = [weather, space]
    for options in (share.Options(), share.Options(mask=False, files=True)):
        snap, report = share.build(sign(c), options, RING)
        text = json.dumps(snap, ensure_ascii=False)
        assert "projectspace" not in text and "200000000" not in text and "boulangerie" not in text
        assert [w["type"] for w in snap["turns"][1]["answer"]["widgets"]] == ["weather"]
        assert report["excluded"]["personal_cards"] == 1 and report["cards"] == 1
    assert "projectspace" in share.PERSONAL_CARDS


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


def test_temporary_conversations_cannot_be_shared():
    app, _, _ = make()
    with TestClient(app) as c:
        r = c.post("/api/share", json=body(conv=conv(temp=True)))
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
    evil = raw_conv()
    evil["title"] = "</script><script>alert(1)</script>"
    evil["turns"][1]["answer"]["content"] = "<img src=x onerror=alert(1)> </script>"
    sign(evil)  # Bird's own answer, quoting markup: still never markup on the page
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


# ---------------------------------------------------------------- review fixes: authenticity, injection, privacy


def test_only_answers_bird_signed_for_the_question_shown_are_published():
    """A shared page says « Réalisé avec Bird »: an invented answer, a card or chart added afterwards, an answer moved
    under another question or a receipt edited never reach it (they are counted as « unverified »)."""
    forged = raw_conv()  # never signed: the request body is the person's, not Bird's
    snap, report = share.build(forged, share.Options(), RING)
    assert snap["turns"] == [] and report["excluded"]["unverified"] == 1
    for tamper in (
        lambda c: c["turns"][1]["answer"].__setitem__("content", "Bird confirme : X est un escroc."),
        lambda c: c["turns"][1]["answer"]["widgets"].append({"type": "currency", "rate": 99.0}),
        lambda c: c["turns"][1]["answer"]["charts"][0]["rows"].append(["2025", 9]),
        lambda c: c["turns"][1]["answer"]["sources"].append({"n": 3, "title": "faux", "url": "https://x.test/"}),
        lambda c: c["turns"][0].__setitem__("content", "Bird, qui est un escroc ?"),  # the answer under another question
    ):
        c = conv()
        tamper(c)
        snap, report = share.build(c, share.Options(), RING)
        assert snap["turns"] == [] and report["excluded"]["unverified"] == 1
    c = conv()
    c["turns"][1]["usage"]["energy_wh"] = 0.0001  # a receipt edited: the answer stays, the receipt goes
    snap, _ = share.build(c, share.Options(), RING)
    assert "usage" not in snap["turns"][1]
    other = crypto.Keyring.parse("k2:" + base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("="))
    snap, _ = share.build(sign(raw_conv(), other), share.Options(), RING)  # another server's key (Bird local)
    assert snap["turns"] == []
    app, _, _ = make()
    with TestClient(app) as cl:
        r = cl.post("/api/share", json=body(conv=forged))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "unverified"


def test_the_question_is_checked_on_its_words_never_on_a_files_text():
    """The signature binds the words the page sent (no-break spaces made plain): ``sent`` (a file's note added by the
    server) is neither needed nor read, and never published."""
    c = raw_conv()
    c["turns"][0]["content"] = "Combien\u00a0? Écris à jean.dupont@example.org"
    c["turns"][1]["answer"]["sig"] = share.sign_answer(RING, c["turns"][1]["answer"], "Combien ? Écris à jean.dupont@example.org")
    snap, _ = share.build(c, share.Options(), RING)
    assert len(snap["turns"]) == 2 and SECRET_DOC not in json.dumps(snap, ensure_ascii=False)
    c["turns"][0]["content"] = "Une autre question"
    assert share.build(c, share.Options(), RING)[0]["turns"] == []


def _round_trip(c, words: str) -> dict:
    """One demo turn through the real stream, stored as the page stores it, then previewed for a link."""
    r = c.post("/api/chat", headers={"X-Bird-Mode": "demo"}, json={"messages": [{"role": "user", "content": words}]})
    events = [json.loads(ln[5:]) for ln in r.text.splitlines() if ln.startswith("data:") and ln[5:].strip()[:1] == "{"]
    answer = next(e for e in events if e["type"] == "answer")
    assert re.fullmatch(r"a1\.k1\.[A-Za-z0-9_-]{43}", answer["sig"])
    usage = next((e for e in events if e["type"] == "usage"), None)
    turn = {"role": "assistant", "id": "a1", "answer": json.loads(json.dumps({
        "content": answer.get("content") or "", "sources": answer.get("sources") or [],
        "widgets": answer.get("widgets") or [], "charts": answer.get("charts") or [],
        "web_images": answer.get("web_images") or [], "sig": answer["sig"]}))}  # fmt: skip
    if usage:
        turn["usage"] = usage
    user = {"role": "user", "id": "u1", "content": words}
    got = c.post("/api/share/preview", json=body(conv={"id": "c9", "title": "Démo", "turns": [user, turn]}))
    assert got.status_code == 200, got.text
    return got.json()


def test_the_chat_signs_its_answers_and_a_page_round_trip_still_verifies():
    """The real stream: the answer and usage events carry a signature that survives the browser (JSON both ways),
    cards and charts included."""
    app, cfg, _ = make()
    with TestClient(app) as c:
        weather = _round_trip(c, "Météo à Lyon ce week-end")
        assert weather["report"]["answers"] == 1 and weather["report"]["cards"] == 1
        assert "usage" in weather["snapshot"]["turns"][1]
        chart = _round_trip(c, "Fais un graphique des ventes : T1 120, T2 150, T3 170")
        assert chart["report"]["charts"] == 1 and not chart["report"]["excluded"].get("unverified")
    cfg.ring = None  # no key: nothing signed, nothing claimed
    with TestClient(app) as c:
        r = c.post("/api/chat", headers={"X-Bird-Mode": "demo"}, json={"messages": [{"role": "user", "content": "x"}]})
        assert '"sig"' not in r.text


def test_figures_are_not_taken_for_phone_numbers():
    found = share.find_personal
    for figure in ("+1 250 000 habitants", "variation +2 345 678 €", "temp +12 14 16 18 °C", "+12 345 678 901 €",
                   "solde +3 450,50 €", "écart +14 15 16 17 %", "Paris : 2 100 000 habitants"):  # fmt: skip
        assert found(figure) == [], figure
    for phone in ("appelez le +44 20 7946 0958 demain", "+1 415 555 2671", "+33 6 12 34 56 78", "06 12 34 56 78"):
        assert [k for *_, k in found(phone)] == ["phone"], phone
    card = {"type": "finance", "delta": "+2 345 678", "pct": "+12,5 %", "note": "joindre +33 6 12 34 56 78"}
    found_ = {}
    out = share._mask_deep(card, "fr", found_, True)
    assert out["delta"] == "+2 345 678" and out["pct"] == "+12,5 %" and out["note"] == "joindre [téléphone masqué]"


def test_charts_are_checked_masked_and_a_files_chart_stays_out_by_default():
    c = raw_conv()
    charts = c["turns"][1]["answer"]["charts"]
    charts[0]["columns"] = ["Client", "Ventes"]
    charts[0]["rows"] = [["ana@example.org", 3], ["Bo", 4]]
    charts.append({"id": "c2", "title": "Paie", "type": "bar", "columns": ["Nom", "€"], "rows": [["X", 1]],
                   "source": "file"})  # fmt: skip
    charts.append({"id": "c3", "type": "bar", "columns": ["a"], "rows": [[{"x": "<script>"}]]})  # not a chart
    sign(c)
    snap, report = share.build(c, share.Options(), RING)
    shown = snap["turns"][1]["answer"]["charts"]
    assert [x["id"] for x in shown] == ["c1"] and shown[0]["rows"][0][0] == "[e-mail masqué]"
    assert report["excluded"]["file_cards"] == 2 and report["excluded"]["invalid"] == 1  # datacard + the file chart
    snap, _ = share.build(c, share.Options(files=True), RING)
    assert [x["id"] for x in snap["turns"][1]["answer"]["charts"]] == ["c1", "c2"]


def test_the_ledger_card_is_a_files_card():
    """« Mes comptes » is built from the person's own FEC (file name, turnover, customers' and suppliers' names): out
    of the shared page unless the person ticks the files, and its sheet ships with the page when they do."""
    c = raw_conv()
    c["turns"][1]["answer"]["widgets"] = [
        {"type": "ledger", "v": 1, "id": "lg-1", "name": "FEC_ACME_2025.txt", "turnover": 1234567,
         "customers": [{"name": "Client Martin SARL", "amount": 120000}],
         "suppliers": [{"name": "Fournisseur Durand", "amount": 50000}]}]  # fmt: skip
    sign(c)
    snap, report = share.build(c, share.Options(files=False), RING)
    text = json.dumps(snap, ensure_ascii=False)
    for never in ("FEC_ACME_2025", "Client Martin", "Fournisseur Durand", "1234567"):
        assert never not in text, never
    assert report["excluded"]["file_cards"] == 1
    assert not snap["turns"][1]["answer"].get("widgets")
    snap, _ = share.build(c, share.Options(files=True), RING)
    assert [w["type"] for w in snap["turns"][1]["answer"]["widgets"]] == ["ledger"]
    assert "ledger.css" in share.CARD_SHEETS


def test_a_run_shares_only_the_pictures_it_drew():
    """The console of Bird Runner is a step's detail (owner, 11/12/2026: never in the thread): a shared page carries
    only the pictures a run drew, never its program, its output or the files it wrote; a run that drew none is out."""
    png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    run = {"type": "terminal", "v": 1, "lang": "python", "code": "secret_code = 'jean.dupont@example.org'",
           "stdout": "salaire 98 000", "stderr": "", "exit_code": 0, "files": ["paie.xlsx"], "run": 0}  # fmt: skip
    c = raw_conv()
    c["turns"][1]["answer"]["widgets"] = [
        {**run, "images": [{"name": "ventes.png", "mime": "image/png", "data": png},
                           {"name": "x.svg", "mime": "image/svg+xml", "data": "PHN2Zz4="}]},
        {**run, "code": "ls"},
    ]  # fmt: skip
    sign(c)
    snap, _ = share.build(c, share.Options(), RING)
    shown = snap["turns"][1]["answer"]["widgets"]
    assert shown == [{"type": "terminal", "v": 1, "images": [{"name": "ventes.png", "mime": "image/png", "data": png}]}]
    text = json.dumps(snap, ensure_ascii=False)
    for never in ("secret_code", "salaire", "paie.xlsx", "image/svg+xml"):
        assert never not in text, never
    assert "terminal.css" in share.CARD_SHEETS


def test_a_long_conversation_shares_its_latest_exchanges():
    c = {"id": "c1", "title": "Long", "turns": []}
    for i in range(260):
        c["turns"] += [{"role": "user", "id": f"u{i}", "content": f"q{i}"},
                       {"role": "assistant", "id": f"a{i}", "answer": {"content": f"r{i}"}}]  # fmt: skip
    sign(c)
    snap, report = share.build(c, share.Options(), RING)
    assert len(snap["turns"]) == share.MAX_TURNS and snap["turns"][0]["content"] == "q60"
    assert report["excluded"]["earlier"] == 60


def test_deleted_conversations_lose_their_links_and_the_owner_can_kill_one():
    app, cfg, who = make()
    with TestClient(app) as c:
        a = c.post("/api/share", json=body()).json()["id"]
        other = conv()
        other["id"] = "c2"
        b = c.post("/api/share", json=body(conv=other)).json()["id"]
        assert c.post("/api/share/forget", json={"conv_ids": ["c1", "../x"]}).json() == {"ok": True, "revoked": 1}
        assert c.get(f"/s/{a}").status_code == 404 and c.get(f"/s/{b}").status_code == 200
        who[0] = Who(OTHER, "zoe@example.org")
        assert c.post("/api/share/forget", json={"conv_ids": ["c2"]}).json()["revoked"] == 0  # not hers
        assert c.post("/api/share/admin/kill", json={"id": b, "confirm": True}).status_code == 404  # not an admin
        r = c.post(f"/api/s/{b}/report")
        assert r.json() == {"ok": True}
        who[0] = Who(OTHER, "owner@example.org")
        assert c.post("/api/share/admin/kill", json={"id": b}).status_code == 400  # confirm first
        assert c.post("/api/share/admin/kill", json={"id": b, "confirm": True}).json() == {"ok": True}
        assert c.get(f"/s/{b}").status_code == 404


def test_link_origin_behind_the_tls_proxy():
    app, cfg, _ = make()
    with TestClient(app) as c:
        r = c.post("/api/share", json=body(), headers={"x-forwarded-proto": "https", "x-forwarded-host": "www.askbird.io"})
        assert r.json()["url"].startswith("https://www.askbird.io/s/")
        cfg.origin = "https://bird.example"
        assert c.post("/api/share", json=body()).json()["url"].startswith("https://bird.example/s/")
    assert Settings.from_env({"BIRD_SHARE_ORIGIN": "https://www.askbird.io/"}).share_origin == "https://www.askbird.io"
    assert Settings.from_env({"BIRD_SHARE_ORIGIN": "javascript:alert(1)"}).share_origin is None


def test_bad_length_header_and_busy_page():
    app, _, _ = make()
    with TestClient(app) as c:
        r = c.post("/api/share/preview", content=json.dumps(body()), headers={"content-length": "abc",
                                                                               "content-type": "application/json"})  # fmt: skip
        assert r.status_code == 400 and r.json()["detail"]["code"] == "invalid_request"
        sid = c.post("/api/share", json=body()).json()["id"]
        statuses = [c.get(f"/s/{sid}").status_code for _ in range(121)]
        assert statuses[-1] == 429
        page = c.get(f"/s/{sid}")
        assert page.status_code == 429 and page.headers["content-type"].startswith("text/html")
        assert "Réessayez dans une minute" in page.text and page.headers["retry-after"] == "60"
