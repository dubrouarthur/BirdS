"""« Garder les données » (docs/PUBLISH.md): the Supabase connection of « Publier » and its data step.

When an app has a valid data plan (``bird.data.json``, ``publish_data.py``) and Bird's Supabase OAuth app is set
(``BIRD_SUPABASE_OAUTH_CLIENT_ID`` / ``_SECRET``), the dialog shows a second line: the person connects **their own**
Supabase account, picks one of their projects or lets Bird create one, and the signed card lists exactly the tables
that will be created. At publication the data step runs first: the tables (row level security on every one), Bird's
own check that they are there, then a small file with the project's address and its publishable key added to the
published files. If it fails, nothing is put online and the page says what was done and what was not.

Rules this module holds, beside those of ``publish_web.py`` (same-origin, a Bird account, the person's click only):

- **Dormant by default.** Without the two settings every route here answers 404 and no answer of « Publier »
  mentions data: the dialog is exactly the one without this module.
- **Tokens sealed.** One record of the account's connector store (``publish-supabase``), renewed with the refresh
  token when the access token ends. No token, no key but the publishable one, no password in any answer or event.
- **SQL from the plan only.** No text of the model, of the page or of the person reaches the database: the
  statements are ``publish_data.table_sql`` of the validated plan.
- **Never a destructive change**, and never a table Bird did not create (``conflict``: nothing is done).
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import re
import secrets as pysecrets
import threading
import time
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from birds.canvas.gitrepo import GitError

from . import codegit_account, tokens
from . import publish_data as pdata
from . import publish_supabase as ps
from . import publish_vercel as pv
from .studio import seal

_LOG = logging.getLogger("birds.publish")
OAUTH_PATH = "/api/publish/supabase/oauth"
COOKIE = "bird_sb_oauth"  # the nonce the signed state is bound to
COOKIE_PKCE = "bird_sb_pkce"  # the PKCE verifier (HttpOnly, on the callback's path only)
TERMS = "https://supabase.com/pricing"

MESSAGES = {
    "supabase_required": {"fr": "Connectez Supabase et choisissez un projet pour les données de cette app.",
                          "en": "Connect Supabase and choose a project for this app's data."},
    "supabase_lost": {"fr": "La connexion à Supabase a expiré.", "en": "The Supabase connection has expired."},
    "supabase_forbidden": {"fr": "Supabase a refusé cette action sur ce projet. Rien n'a été modifié.",
                           "en": "Supabase refused this action on this project. Nothing was changed."},
    "supabase_plan": {"fr": "Votre offre Supabase ne permet pas cette action (un projet de plus, par exemple).",
                      "en": "Your Supabase plan does not allow this action (one more project, for example)."},
    "supabase_gone": {"fr": "Ce projet Supabase est introuvable dans votre compte. Choisissez-en un autre.",
                      "en": "This Supabase project was not found in your account. Choose another one."},
    "supabase_rate": {"fr": "Supabase demande d'attendre un peu avant de réessayer.",
                      "en": "Supabase asks to wait a little before trying again."},
    "supabase_unreachable": {"fr": "Supabase ne répond pas.", "en": "Supabase is not responding."},
    "supabase_refused": {"fr": "Supabase a refusé cette demande.", "en": "Supabase refused this request."},
    "supabase_egress": {"fr": "Cette adresse n'est pas autorisée.", "en": "This address is not allowed."},
    "supabase_paused": {"fr": "Ce projet Supabase est en pause ou indisponible. Réactivez-le dans Supabase, ou choisissez-en un autre.",
                        "en": "This Supabase project is paused or unavailable. Restore it in Supabase, or choose another one."},
    "supabase_starting": {"fr": "Votre projet Supabase démarre encore. Réessayez dans un instant.",
                          "en": "Your Supabase project is still starting. Try again in a moment."},
    "supabase_slow": {"fr": "Le projet Supabase met plus de temps que prévu à démarrer.",
                      "en": "The Supabase project is taking longer than expected to start."},
    "supabase_sql": {"fr": "La base de données a refusé la création d'une table.",
                     "en": "The database refused to create a table."},
    "supabase_conflict": {"fr": "Une table du même nom existe déjà dans ce projet et n'a pas été créée par Bird. Bird n'y touche pas : choisissez un autre projet.",
                          "en": "A table of the same name already exists in this project and was not created by Bird. Bird does not touch it: choose another project."},
    "supabase_verify": {"fr": "Bird n'a pas retrouvé les tables comme prévu après leur création.",
                        "en": "Bird did not find the tables as expected after creating them."},
    "supabase_key": {"fr": "Bird n'a pas trouvé la clé publique de ce projet Supabase.",
                     "en": "Bird did not find this Supabase project's public key."},
    "supabase_bad_target": {"fr": "Choisissez un projet Supabase, ou une organisation et une région pour un nouveau projet.",
                            "en": "Choose a Supabase project, or an organization and a region for a new project."},
    "git_data": {"fr": "Cette version est enregistrée dans {repo}. Le fichier de configuration de la base est ajouté à la publication, pas au dépôt : l'app est mise en ligne par envoi direct.",
                 "en": "This version is saved to {repo}. The database's configuration file is added to the publication, not to the repository: the app goes online by direct upload."},
    "data_kept": {"fr": "Les tables sont prêtes dans votre projet Supabase « {name} ». L'app, elle, n'a pas été mise en ligne.",
                  "en": "The tables are ready in your Supabase project “{name}”. The app itself was not put online."},
    # the same, when a previous version of the app answers at its address (the error that follows may say it stays)
    "data_kept_live": {"fr": "Les tables sont prêtes dans votre projet Supabase « {name} ». Cette version de l'app, elle, n'a pas été mise en ligne.",
                       "en": "The tables are ready in your Supabase project “{name}”. This version of the app itself was not put online."},
}
# What the failed data step adds to its sentence: what exists now, what does not.
DONE_TEXT = {
    "created": {"fr": "Le projet Supabase « {name} » a été créé dans votre compte.",
                "en": "The Supabase project “{name}” was created in your account."},
    "made": {"fr": "Tables prêtes : {list}.", "en": "Tables ready: {list}."},
    "missing": {"fr": "Non créées : {list}.", "en": "Not created: {list}."},
    "none": {"fr": "Aucune table n'a été créée.", "en": "No table was created."},
    "offline": {"fr": "L'app n'a pas été mise en ligne.", "en": "The app was not put online."},
    "previous": {"fr": "L'app n'a pas été mise à jour : la version précédente reste en ligne.",
                 "en": "The app was not updated: the previous version stays online."},
}


class DataTarget(BaseModel):
    """Where the data goes: one of the person's projects (``ref``), or a new one (``org`` + ``region``)."""

    ref: str = Field(default="", max_length=20)
    org: str = Field(default="", max_length=80)
    region: str = Field(default="", max_length=24)


class OrgBody(BaseModel):
    org: str = Field(default="", max_length=80)
    lang: str = "fr"


class ConfirmBody(BaseModel):
    confirm: bool = False
    lang: str = "fr"


class Stop(Exception):
    """The data step stops here, with a code for the page."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def view(data) -> dict | None:
    """A publication's data for the page: the project's name and ref (the ref is in the app's public address),
    the tables, whether they are ready. Nothing else is kept."""
    if not isinstance(data, dict) or not pdata.valid_ref(data.get("ref")):
        return None
    return {"provider": "supabase", "name": str(data.get("name") or "")[:60], "ref": data["ref"],
            "region": str(data.get("region") or "")[:24], "state": "ready" if data.get("state") == "ready" else "pending",
            "tables": [t for t in data.get("tables") or [] if pdata.ident(t)][: pdata.MAX_TABLES]}  # fmt: skip


def register(app: FastAPI, k: SimpleNamespace) -> SimpleNamespace:
    """``k``: what ``publish_web.register`` already holds (``secret``, ``on``, ``gate``, ``member``, ``http``,
    ``egress``, ``guard_request``, ``rate_allow``, ``fail``, ``msg``, ``page``, ``store``). Returns what the card and
    the publication use: ``offered()``, ``connection()``, ``card()``, ``step()``."""
    locks: dict[str, threading.Lock] = {}
    locks_guard = threading.Lock()

    def lock_for(owner: str) -> threading.Lock:
        with locks_guard:
            return locks.setdefault(owner, threading.Lock())

    def cfg_or_404(request: Request, lang: str = "fr") -> dict:
        k.on(request, lang)
        cfg = ps.settings()
        if cfg is None:
            raise k.fail(404, "publish_off", lang)
        return cfg

    def gate(request: Request, lang: str = "fr") -> dict:
        k.gate(request, lang)
        return cfg_or_404(request, lang)

    def sfail(e: ps.SupabaseError, lang: str) -> HTTPException:
        status = {"lost": 401, "forbidden": 403, "plan": 402, "gone": 404, "rate": 429}.get(e.code, 502)
        code = "supabase_" + (e.code if "supabase_" + e.code in MESSAGES else "refused")
        return k.fail(status, code, lang)

    # ---- the account's sealed record

    def record_of(me, account) -> dict | None:
        try:
            records = account.store.call("list", me.user_id, {})["connectors"]
        except Exception:  # noqa: BLE001 - never a database error to the page
            raise k.fail(503, "store") from None
        return next((r for r in records if r.get("id") == ps.RECORD_ID and r.get("url") == ps.RECORD_URL
                     and r.get("has_secret") is True), None)  # fmt: skip

    def connection(me, account) -> dict:
        rec = record_of(me, account)
        if rec is None:
            return {"offered": True, "connected": False}
        about = rec.get("about") if isinstance(rec.get("about"), dict) else {}
        return {"offered": True, "connected": True, "org": str(about.get("org") or "")[:60]}

    def spec_of(about: dict) -> dict:
        return {"id": ps.RECORD_ID, "url": ps.RECORD_URL, "label": "Supabase", "auth": {"kind": "oauth"}, "tools": [],
                "about": about}  # fmt: skip

    def sealed_of(me, account, lang: str) -> tuple[dict, dict, str]:
        rec = record_of(me, account)
        if rec is None:
            raise k.fail(409, "supabase_required", lang)
        try:
            sealed = account.store.call("secrets", me.user_id, {"ids": [ps.RECORD_ID]})["secrets"].get(ps.RECORD_ID)
        except Exception:  # noqa: BLE001
            raise k.fail(503, "store", lang) from None
        if not sealed:
            raise k.fail(409, "supabase_required", lang)
        try:
            return rec, ps.unpack(seal.open_sealed(account.key, sealed, owner=me.owner, url=ps.RECORD_URL)), sealed
        except (seal.SealError, ps.SupabaseError):
            raise k.fail(401, "supabase_lost", lang) from None

    def client(cfg: dict, me, account, lang: str) -> ps.Supabase:
        """The Management API with a token that works now: the kept one, or a new one from the refresh token (the
        record is then sealed again with both new tokens). One renewal at a time per account in this process; if
        another one renewed meanwhile, its record is the one read."""
        with lock_for(me.owner):
            rec, cred, sealed = sealed_of(me, account, lang)
            h = k.http()
            if not ps.stale(cred):
                return ps.Supabase(cred["a"], h, k.egress)
            try:
                got = ps.refresh(cfg, cred["r"], h, k.egress)
            except ps.SupabaseError:
                h.close()
                raise
            try:
                new = seal.seal(account.key, ps.pack(got), owner=me.owner, url=ps.RECORD_URL)
                about = dict(rec.get("about") or {})
                if account.store.call("save", me.user_id, {"connector": spec_of(about), "token_sealed": new}).get("ok") is not True:
                    raise RuntimeError("save failed")
            except Exception:  # noqa: BLE001 - this operation still has its token; the next one asks to reconnect
                _LOG.warning("publish: the renewed Supabase connection was not saved")
            return ps.Supabase(got["access_token"], h, k.egress)

    # ---- OAuth 2.0 with PKCE, in a tab the person opened

    def binding(nonce: str, owner: str) -> str:
        return hmac.new(k.secret, f"sb_oauth:{nonce}:{owner}".encode(), "sha256").hexdigest()

    def callback_url(request: Request) -> str:
        base = (os.environ.get("BIRD_PUBLIC_URL") or str(request.base_url)).rstrip("/")
        return base + OAUTH_PATH + "/callback"

    def page(org: str, error: str):
        return k.page(org, error, provider="supabase", cookies=((COOKIE, OAUTH_PATH), (COOKIE_PKCE, OAUTH_PATH)))

    @app.get(OAUTH_PATH + "/start")
    def supabase_oauth_start(request: Request):
        cfg = cfg_or_404(request)
        k.guard_request(request)
        # only Bird's own page may start a connection (publish_web: the same rule as for Vercel)
        if (request.headers.get("sec-fetch-site") or "same-origin").lower() not in ("same-origin", "none"):
            return page("", "origin")
        me, account = codegit_account.current(request)
        if account is None:
            return page("", "account")
        nonce = pysecrets.token_urlsafe(18)
        verifier, challenge = ps.pkce()
        state = tokens.sign({"k": "sb_oauth", "n": binding(nonce, me.owner), "c": challenge}, k.secret, 600)
        r = RedirectResponse(ps.authorize_url(cfg, callback_url(request), state, challenge), status_code=302)
        for name, value in ((COOKIE, nonce), (COOKIE_PKCE, verifier)):
            r.set_cookie(name, value, max_age=600, httponly=True, samesite="lax",
                         secure=request.url.scheme == "https", path=OAUTH_PATH)  # fmt: skip
        return r

    @app.get(OAUTH_PATH + "/callback")
    async def supabase_oauth_callback(request: Request, code: str = "", state: str = "", error: str = ""):
        cfg = await asyncio.to_thread(cfg_or_404, request)
        if not k.rate_allow(request):
            return page("", "rate")
        nonce = request.cookies.get(COOKIE) or ""
        verifier = request.cookies.get(COOKIE_PKCE) or ""
        me, account = await asyncio.to_thread(codegit_account.current, request)
        if error or not code:
            return page("", "declined")
        if account is None or not nonce or not verifier or not state:
            return page("", "state")
        try:
            st = tokens.verify(state, k.secret)
        except tokens.TokenError:
            return page("", "state")
        if st.get("k") != "sb_oauth" or not hmac.compare_digest(str(st.get("n") or ""), binding(nonce, me.owner)):
            return page("", "state")
        # the verifier of this browser is the one whose challenge went to Supabase with this state
        if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", verifier) or not hmac.compare_digest(str(st.get("c") or ""), ps.challenge_of(verifier)):
            return page("", "state")
        if not re.fullmatch(r"[A-Za-z0-9_.~-]{8,512}", code):
            return page("", "code")

        def work() -> str:
            h = k.http()
            try:
                got = ps.exchange(cfg, code, verifier, callback_url(request), h, k.egress)
                try:
                    orgs = ps.Supabase(got["access_token"], h, k.egress).organizations()
                except ps.SupabaseError:
                    orgs = []  # the connection itself is good: the line says « Connecté » without a name
            finally:
                h.close()
            org = orgs[0]["name"] if len(orgs) == 1 else ""
            sealed = seal.seal(account.key, ps.pack(got), owner=me.owner, url=ps.RECORD_URL)
            about = {"publisher": "Supabase", "source": "bird", "publish": "supabase", "org": org}
            if account.store.call("save", me.user_id, {"connector": spec_of(about), "token_sealed": sealed}).get("ok") is not True:
                raise RuntimeError("save failed")
            return org

        try:
            org = await asyncio.to_thread(work)
        except ps.SupabaseError:
            return page("", "exchange")
        except Exception:  # noqa: BLE001 - the store refused or is away: the page says so, no detail
            return page("", "store")
        _LOG.info("publish: a Supabase connection was saved")  # no name, no id
        return page(org, "")

    @app.post("/api/publish/supabase/disconnect")
    async def supabase_disconnect(body: ConfirmBody, request: Request) -> dict:
        """« Déconnecter »: Bird's access is revoked at Supabase (best effort) and the sealed record deleted. The
        person's projects, tables and published apps are untouched."""
        lang = k.lang_of(body.lang)
        cfg = await asyncio.to_thread(gate, request, lang)
        me, account = await asyncio.to_thread(k.member, request, lang)
        if body.confirm is not True:
            raise k.fail(422, "confirm_required", lang)

        def work() -> bool:
            revoked = False
            try:
                _, cred, _ = sealed_of(me, account, lang)
                h = k.http()
                try:
                    revoked = ps.revoke(cfg, cred["r"], h, k.egress)
                finally:
                    h.close()
            except HTTPException:
                pass  # nothing to revoke: the record goes all the same
            try:
                account.store.call("delete", me.user_id, {"id": ps.RECORD_ID})
            except Exception:  # noqa: BLE001
                raise k.fail(503, "store", lang) from None
            return revoked

        return {"ok": True, "revoked": await asyncio.to_thread(work)}

    @app.post("/api/publish/supabase/projects")
    async def supabase_projects(body: ConfirmBody, request: Request) -> dict:
        """The person's organizations and projects, for the chooser: names, refs, regions, whether each can be
        used now. No key, no token."""
        lang = k.lang_of(body.lang)
        cfg = await asyncio.to_thread(gate, request, lang)
        me, account = await asyncio.to_thread(k.member, request, lang)

        def work() -> dict:
            try:
                api = client(cfg, me, account, lang)
                try:
                    orgs = api.organizations()
                    projects = api.projects()
                finally:
                    api.close()
            except ps.SupabaseError as e:
                raise sfail(e, lang) from None
            names = {o["slug"]: o["name"] for o in orgs}
            return {"orgs": orgs, "projects": [{"ref": p["ref"], "name": p["name"], "region": p["region"],
                                                "org": names.get(p["org"], ""), "usable": p["status"] == "ACTIVE_HEALTHY"}
                                               for p in projects if p["status"] != "REMOVED"]}  # fmt: skip

        return await asyncio.to_thread(work)

    @app.post("/api/publish/supabase/regions")
    async def supabase_regions(body: OrgBody, request: Request) -> dict:
        """Where a new project of this organization may live (Supabase's own list, read now)."""
        lang = k.lang_of(body.lang)
        cfg = await asyncio.to_thread(gate, request, lang)
        me, account = await asyncio.to_thread(k.member, request, lang)
        if not ps.valid_org(body.org):
            raise k.fail(422, "supabase_bad_target", lang)

        def work() -> dict:
            try:
                api = client(cfg, me, account, lang)
                try:
                    return api.regions(body.org)
                finally:
                    api.close()
            except ps.SupabaseError as e:
                raise sfail(e, lang) from None

        return await asyncio.to_thread(work)

    # ---- the card

    def linked(meta: dict) -> dict | None:
        pub = meta.get("publish") if isinstance(meta.get("publish"), dict) else {}
        data = pub.get("data")
        return data if isinstance(data, dict) and pdata.valid_ref(data.get("ref")) else None

    def card(target: DataTarget | None, meta: dict, plan: dict, name: str, me, account, lang: str) -> tuple[dict, dict | None]:
        """The « Données » part of the card and what the confirmation signs for it (None when a table blocks).
        Reads Supabase (the project, the tables that exist); writes nothing."""
        cfg = ps.settings()
        if record_of(me, account) is None:
            raise k.fail(409, "supabase_required", lang)
        cur = linked(meta)
        ref = org = region = ""
        if target is not None and target.ref:
            ref = target.ref
        elif target is not None and (target.org or target.region):
            org, region = target.org, target.region
        elif cur is not None:
            ref = cur["ref"]
        else:
            raise k.fail(409, "supabase_required", lang)
        if (ref and not pdata.valid_ref(ref)) or (not ref and not (ps.valid_org(org) and ps.valid_region(region))):
            raise k.fail(422, "supabase_bad_target", lang)
        if not ref and cur is not None and cur.get("made") is True and cur.get("state") == "pending":
            # Bird already created a project for this app in a publication that did not finish: that one is used
            # (never a second one), and the card says what it holds now
            ref, org, region = cur["ref"], "", ""
        tables = pdata.summary(plan)
        try:
            api = client(cfg, me, account, lang)
            try:
                if ref:
                    project = api.project(ref)
                    if project["status"] == "COMING_UP":
                        raise k.fail(409, "supabase_starting", lang)
                    if project["status"] != "ACTIVE_HEALTHY":
                        raise k.fail(409, "supabase_paused", lang)
                    acts = pdata.actions(plan, pdata.seen(api.query(ref, pdata.look_sql(plan), read_only=True)))
                else:
                    found = next((o for o in api.organizations() if o["slug"] == org), None)
                    where = next((r for r in api.regions(org)["regions"] if r["code"] == region), None) if found else None
                    if found is None or where is None:
                        raise k.fail(422, "supabase_bad_target", lang)
                    # the region as Supabase names it (« Europe »), the organization by its name
                    project = {"ref": "", "name": name, "region": where["name"], "org": org, "org_name": found["name"]}
                    acts = pdata.actions(plan, {})
            finally:
                api.close()
        except ps.SupabaseError as e:
            raise sfail(e, lang) from None
        by = {a["name"]: a for a in acts}
        blocked = [a["name"] for a in acts if a["action"] == "conflict"]
        out = {"mode": "existing" if ref else "new", "file": pdata.CONFIG_FILE, "terms": TERMS,
               "project": {"name": project["name"], "ref": ref, "region": project["region"],
                           **({"org": project["org_name"]} if not ref else {})},
               "tables": [{**t, "action": by[t["name"]]["action"], "add": by[t["name"]]["add"],
                           **({"reaccess": True} if by[t["name"]].get("reaccess") else {})} for t in tables],
               "blocked": blocked,
               **({"message": k.msg("supabase_conflict", lang)} if blocked else {})}  # fmt: skip
        signed = None if blocked else {"m": out["mode"], "ref": ref, "org": org, "region": region,
                                       "d": pdata.digest(ref, plan, acts)}  # fmt: skip
        return out, signed

    # ---- the publication's first step

    def save_link(token: str, link: dict) -> None:
        with k.store.lock(token):
            m = k.store.meta(token)
            pub = m.get("publish") if isinstance(m.get("publish"), dict) else {}
            m["publish"] = {**pub, "data": link}
            k.store.write_meta(token, m)

    def step(signed: dict, plan: dict, token: str, name: str, me, account, lang: str, line, result: dict, *, live: bool):
        """The data step of a publication, as a stream of lines: the project (created when the card said so), the
        tables one by one, Bird's own check, the publishable key. ``result`` gets ``ok`` and, when it is True,
        ``file`` (the bytes of ``bird.supabase.json``) and ``name``. On a failure the lines end with the error and
        what exists now; the caller stops there: nothing is put online."""
        names = [t["name"] for t in plan["tables"]]
        made: list[str] = []
        created = ""
        api = None
        result["ok"] = False
        try:
            yield line(step="data", state="run", done=0, total=len(names))
            cfg = ps.settings()
            if cfg is None:
                raise Stop("supabase_required")
            try:
                api = client(cfg, me, account, lang)
            except HTTPException as e:
                raise Stop(str((e.detail or {}).get("code") or "supabase_lost")) from None
            ref = signed.get("ref") or ""
            if signed.get("m") == "new":
                cur = linked(k.store.meta(token))
                if cur is not None and cur.get("made") is True and cur.get("state") == "pending":
                    ref = cur["ref"]  # the project Bird created for this app in a publication that did not finish
                    pname = str(cur.get("name") or name)
                else:
                    p = api.create_project(name, signed["org"], signed["region"], ps.db_password())
                    ref, pname, created = p["ref"], p["name"], p["name"]
                    # kept at once: a retry reuses this project, never a second one
                    save_link(token, {"ref": ref, "name": pname, "org": signed["org"], "region": p["region"],
                                      "state": "pending", "made": True})  # fmt: skip
                project = api.wait_ready(ref)
            else:
                project = api.project(ref)
                if project["status"] != "ACTIVE_HEALTHY":
                    raise Stop("supabase_starting" if project["status"] == "COMING_UP" else "supabase_paused")
                pname = project["name"]
            acts = pdata.actions(plan, pdata.seen(api.query(ref, pdata.look_sql(plan), read_only=True)))
            if any(a["action"] == "conflict" for a in acts):
                raise Stop("supabase_conflict")
            if signed.get("m") != "new" and pdata.digest(ref, plan, acts) != signed.get("d"):
                raise Stop("confirm_stale")  # the project's tables changed since the card
            for i, t in enumerate(plan["tables"], 1):
                api.query(ref, pdata.table_sql(t))
                made.append(t["name"])
                yield line(step="data", state="run", done=i, total=len(names))
            after = pdata.seen(api.query(ref, pdata.look_sql(plan), read_only=True))
            for t in plan["tables"]:
                have = after.get(t["name"])
                if (have is None or not have["ours"] or not have["rls"] or have.get("reader") != t["access"]
                        or any(c["name"] not in have["columns"] for c in t["columns"])):  # fmt: skip
                    raise Stop("supabase_verify")  # who may read is checked too, not only that the table is there
            key = api.public_key(ref)
            if not key:
                raise Stop("supabase_key")
            file = pdata.config_file(ref, key, plan)
            if pv.hard_secrets({pdata.CONFIG_FILE: file}):
                raise Stop("supabase_key")  # never a secret key on a public page, whatever Supabase answered
            prev = linked(k.store.meta(token)) or {}
            save_link(token, {"ref": ref, "name": pname, "region": project["region"], "state": "ready",
                              "tables": names, "at": int(time.time()),
                              **({"made": True} if prev.get("ref") == ref and prev.get("made") is True else {})})  # fmt: skip
            _LOG.info("publish: %d tables ready (row level security on)", len(names))  # no name, no ref
            yield line(step="data", state="done", done=len(names), total=len(names))
            result.update(ok=True, file=file, name=pname)
        except (ps.SupabaseError, Stop, GitError) as e:
            code = e.code if isinstance(e, Stop) else "busy" if isinstance(e, GitError) else "supabase_" + e.code
            if code not in MESSAGES and code not in ("confirm_stale", "busy"):
                code = "supabase_refused"
            said = [k.msg(code, lang)]
            if created:
                said.append(DONE_TEXT["created"][lang].format(name=created))
            missing = [n for n in names if n not in made]
            said.append(DONE_TEXT["made"][lang].format(list=", ".join(made)) if made else DONE_TEXT["none"][lang])
            if made and missing:
                said.append(DONE_TEXT["missing"][lang].format(list=", ".join(missing)))
            said.append(DONE_TEXT["previous" if live else "offline"][lang])
            yield line(step="data", state="failed")
            yield line(error={"code": code, "step": "data", "message": " ".join(said),
                              "data": {"made": made, "missing": missing, "project_created": bool(created)}})  # fmt: skip
        except Exception:  # noqa: BLE001 - never a stack or a provider message on the page
            _LOG.exception("publish: unexpected failure in the data step")
            missing = [n for n in names if n not in made]
            yield line(step="data", state="failed")
            yield line(error={"code": "supabase_refused", "step": "data",
                              "message": " ".join([k.msg("supabase_refused", lang), DONE_TEXT["previous" if live else "offline"][lang]]),
                              "data": {"made": made, "missing": missing, "project_created": bool(created)}})  # fmt: skip
        finally:
            if api is not None:
                api.close()

    return SimpleNamespace(offered=ps.enabled, connection=connection, card=card, step=step, linked=linked)
