"""A hosted Bird with free accounts against a Supabase in memory, for tests/e2e/account.spec.js (loopback only).

  .venv/bin/python tests/fixtures/account_server.py --port 9464 [--messages 10] [--agent 2]

The real app (create_app) with a stable signing key: visitors without an account get ``--messages`` a day, then the
soft sign-up wall; the account calls go to tests/fake_supabase.py (no network, no email: the code is always 123456).
Test-only routes: POST /__test/clock {"add": 86400} | {"reset": true} moves the quota's clock; POST /__test/grant
{"email": …} puts an address on Bird local's beta list (with --beta closed); POST /__test/consent {"email",
"challenge", "provider"} plays the provider's consent screen and returns Supabase's authorization code
(tests/e2e/sso.spec.js, with ``--sso google,azure``). With ``--api``: « Clés API » in Réglages (memory key store and
wallet); POST /__test/api-beta {"email", "balance"} lets a signed-up address into the API beta with that many credits.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from birds.web.backends import usage_event  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402
from birds.web.studio.chat_store import MemoryStore as MemoryConnectors  # noqa: E402
from tests.fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase  # noqa: E402


class Model:
    kind, model, tools = "completions", "scripted", []

    def run(self, request, ctx) -> None:
        n = sum(1 for m in request.messages if m["role"] == "user")
        last = str(request.messages[-1].get("content") or "")
        widgets = []
        if request.personal:  # « Personnalisé · Pourquoi ? » (the real backend: prepare_turn's ``applied``)
            from birds.harness import personal

            applied = personal.applied(request.personal, "fr")
            if applied["voice"] or applied["n_notes"] or applied["hints"]:
                ctx.emit({"type": "personal", "applied": applied, "tokens": 60})
        if request.recall is not None and "retrouve" in last.lower():  # the recall card, from the real search
            from types import SimpleNamespace

            from birds.harness.tools import TOOLS

            c = SimpleNamespace(recall=request.recall, lang="fr", step_info=None, sources=[])
            TOOLS["recall"]({"query": last.lower().split(" sur ", 1)[-1].strip(" ?")}, c)
            widgets.append(c.step_info["widget"])
        if request.recall is not None and last.lower().startswith("oublie que"):
            from types import SimpleNamespace

            from birds.harness.tools import TOOLS

            c = SimpleNamespace(recall=request.recall, lang="fr", step_info=None, sources=[])
            TOOLS["memory_forget"]({"query": last[len("oublie que"):]}, c)
            widgets.append(c.step_info["widget"])
        ctx.emit({"type": "answer", "content": f"Réponse {n} : bien reçu.", "sources": [], "files": [],
                  "draft_email": None, "widgets": widgets})  # fmt: skip
        # counted tokens worth exactly 0.01 credit at the hosted model's rate: a visitor's day (in credits) is the
        # same from run to run
        ctx.emit(usage_event(model=self.model, thinking=False, prompt_tokens=20_000, completion_tokens=1_296))
        if getattr(request, "pref_candidate", ""):  # the model keeps the proposal among its next steps
            ctx.emit({"type": "suggestions", "items": [{"label": "Un exemple", "prompt": "Donne un exemple"}],
                      "source": "model", "pref": request.pref_candidate})  # fmt: skip


class ShareModel(Model):
    """« Lien de partage » (tests/e2e/share.spec.js): answers with what a shared page must draw again from the stored
    tool results: the weather and currency cards on recorded data (birds/web/demo_widgets.py), a chart, sources."""

    def run(self, request, ctx) -> None:
        last = str(request.messages[-1].get("content") or "").lower()
        if "lyon" not in last and "graphique" not in last:
            return super().run(request, ctx)
        from birds.web import demo_widgets

        widgets, charts, sources = [], [], []
        if "lyon" in last:
            _, info, _ = demo_widgets.run_tool("get_weather", {"place": "Lyon"}, "fr")
            widgets.append(info["widget"])
            _, info, _ = demo_widgets.run_tool("convert_currency", {"amount": 100, "from": "EUR", "to": "USD"}, "fr")
            widgets.append(info["widget"])
            sources = [{"n": 1, "title": "Prévisions MET Norway", "url": "https://api.met.no/", "kind": "web"},
                       {"n": 2, "title": "Taux de référence BCE", "url": "https://www.ecb.europa.eu/", "kind": "web"}]
            content = ("## Week-end à Lyon\n\nVoici la **météo à Lyon** [1] et le change pour votre budget [2].\n\n"
                       "- Prévoir un parapluie léger\n- 100 € couvrent un dîner pour deux\n\n"
                       "Je vous écris aussi à camille@example.org si besoin.")
        else:
            charts = [{"id": "c1", "title": "Ventes par trimestre", "type": "bar", "unit": "", "columns": ["Trimestre",
                       "Ventes"], "rows": [["T1", 120], ["T2", 150], ["T3", 170], ["T4", 210]], "source": "request"}]
            content = "Voici le graphique des ventes : la croissance est régulière, **+75 %** sur l'année."
        ctx.emit({"type": "answer", "content": content, "sources": sources, "files": [], "draft_email": None,
                  "widgets": widgets, "charts": charts})  # fmt: skip
        ctx.emit(usage_event(model=self.model, thinking=False, prompt_tokens=420, completion_tokens=96, seconds=1.4,
                             energy_wh=0.12, energy_kind="estimated"))


def share(app) -> None:
    """« Lien de partage » on: the fixed test key and the links in memory (birds/web/share_store.py)."""
    from birds.web.share_store import MemoryShares
    from birds.web.workspace import crypto

    cfg = app.state.share
    cfg.enabled, cfg.mode = True, "1"
    cfg.ring = crypto.Keyring.parse("k1:" + "QkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkI")
    cfg.store = MemoryShares()


def workspace(app) -> None:
    """The synced workspace on: a fixed test key, the store in memory, and a scripted memory run (the model's
    structured answer is played from the person's words: « tableau » → a format note, « tutoie » → a tone note)."""
    import json as _json

    from birds.harness import memory
    from birds.web.studio.store import MemoryStore
    from birds.web.workspace import crypto
    from birds.web.workspace.store import MemoryWorkspace

    app.state.studio.store = MemoryStore()
    cfg = app.state.workspace
    cfg.enabled, cfg.sync_mode, cfg.memory_mode = True, "1", "1"
    cfg.ring = crypto.Keyring.parse("k1:" + "QkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkI")
    cfg.store = MemoryWorkspace()
    cfg.backend = type("Scripted", (), {"llm": object(), "tok": object()})()

    def scripted(llm, tok, lang, items, quoted):
        ops = []
        low = quoted.lower()
        if "tableau" in low:
            ops.append({"op": "add", "kind": "format", "text": "Aime les tableaux comparatifs.", "sensitive": "none",
                        "instruction": False})  # fmt: skip
        if "tutoie" in low:
            ops.append({"op": "add", "kind": "tone", "text": "Tutoie Bird, ton direct.", "sensitive": "none",
                        "instruction": False})  # fmt: skip
        if "diabète" in low:
            ops.append({"op": "add", "kind": "work", "text": "A du diabète.", "sensitive": "health",
                        "instruction": False})  # fmt: skip
        return memory.validate(_json.loads(_json.dumps({"ops": ops})), items), {"seconds": 0.01}

    memory.extract = scripted


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9464)
    ap.add_argument("--messages", type=int, default=10)
    ap.add_argument("--agent", type=int, default=2)
    ap.add_argument("--beta", choices=("open", "closed"), default="open", help="Bird local's closed beta")
    ap.add_argument("--sso", default="", help="sign-in providers shown (docs/SSO.md), e.g. google,azure")
    ap.add_argument("--email", choices=("auto", "on", "off"), default="auto", help="the emailed code next to SSO")
    ap.add_argument("--workspace", action="store_true", help="the synced workspace and the memory (docs/SYNC.md)")
    ap.add_argument("--account-history", action="store_true", help="use hosted account defaults for chats and settings")
    ap.add_argument("--api", action="store_true", help="the Bird API beta: « Clés API » in Réglages")
    ap.add_argument("--personalize", action="store_true", help="BIRD_PERSONALIZE=1 (docs/PERSONALIZATION.md)")
    ap.add_argument("--share", action="store_true", help="« Lien de partage » (docs/SHARE.md)")
    args = ap.parse_args()
    s = Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"e2e-account-key-" * 3,
                 anon_daily_messages=args.messages, anon_daily_agent=args.agent, supabase_url=URL,
                 supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE, user_daily_messages=100,
                 user_daily_agent=10, local_beta=args.beta,
                 sso_providers=tuple(p.strip() for p in args.sso.split(",") if p.strip()),
                 auth_email={"auto": None, "on": True, "off": False}[args.email],
                 api_enabled=args.api, api_key_pepper="e2e-pepper" if args.api else None,
                 personalize_mode="1" if args.personalize else "0")  # fmt: skip
    app = create_app(s, server_backend=ShareModel() if args.share else Model())
    # Signed-in settings also list connectors. Their store uses its own
    # client, separate from the account auth client mocked below.
    app.state.connectors.store = MemoryConnectors()
    if args.share:
        share(app)
    if args.workspace or args.account_history:
        workspace(app)
        app.state.workspace.account_history = args.account_history
        app.state.workspace.personalize_mode = "1" if args.personalize else "0"
    fake = FakeSupabase(fixed_code="123456")
    app.state.accounts.auth._client = fake.client()
    for window in [*app.state.accounts.windows.values(), *app.state.sso.windows.values()]:  # all from 127.0.0.1
        window.n = 1000
    app.state.quota_shared = None  # the anonymous shared counter is not part of the fake
    offset = [0.0]
    app.state.quota_clock = lambda: time.time() + offset[0]

    async def clock(body: dict) -> dict:
        offset[0] = 0.0 if body.get("reset") else offset[0] + float(body.get("add") or 0)
        return {"offset": offset[0]}

    app.add_api_route("/__test/clock", clock, methods=["POST"])

    async def grant(body: dict) -> dict:  # the owner's « select bird_beta_grant(…) », for the spec
        fake.grant(str(body.get("email") or ""))
        app.state.local_beta.forget()
        return {"ok": True}

    app.add_api_route("/__test/grant", grant, methods=["POST"])

    async def consent(body: dict) -> dict:  # the provider's consent screen, accepted (tests/e2e/sso.spec.js)
        return {"code": fake.consent(str(body["email"]), str(body["challenge"]), str(body.get("provider") or "google"),
                                     verified=body.get("verified", True) is not False,
                                     name=body.get("name"))}  # fmt: skip

    app.add_api_route("/__test/consent", consent, methods=["POST"])

    if args.api:
        from birds.web.api_keys import MemoryKeyStore
        from birds.web.wallet import MemoryWallet

        app.state.api.key_store, app.state.api.wallet = MemoryKeyStore(), MemoryWallet()

        async def api_beta(body: dict) -> dict:  # the owner's « bird_api_grant » and a first credit, for the spec
            uid = fake.user_id(str(body.get("email") or "").lower())
            if uid is None:
                return {"ok": False}
            app.state.api.key_store.beta.add(uid)
            app.state.api.wallet.grant(uid, int(body.get("balance") or 0), "e2e")
            return {"ok": True}

        app.add_api_route("/__test/api-beta", api_beta, methods=["POST"])
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
