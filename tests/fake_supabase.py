"""A Supabase project in memory, for the account tests and tests/fixtures/account_server.py: the Auth endpoints Bird
calls (OTP, verify, refresh, user, logout, admin delete) and the three SQL functions of
deploy/supabase/migrations/0003_accounts.sql, with the same answers and status codes. No network, no email: the code
sent to an address is kept in ``codes`` (or is ``fixed_code`` when one is given)."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import uuid

import httpx

URL = "https://fake-project.supabase.co"
SECRET = "sb_secret_fake"
PUBLISHABLE = "sb_publishable_fake"


def _jwt(sub: str, exp: int) -> str:
    def part(obj) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'HS256', 'typ': 'JWT'})}.{part({'sub': sub, 'exp': exp, 'role': 'authenticated'})}.sig"


class FakeSupabase:
    def __init__(self, *, fixed_code: str | None = None, ttl: int = 3600, clock=time.time):
        self.fixed_code, self.ttl, self.clock = fixed_code, ttl, clock
        self.users: dict[str, dict] = {}  # id -> {"id", "email"}
        self.codes: dict[str, str] = {}  # email -> code
        self.access: dict[str, str] = {}  # access token -> user id
        self.refresh: dict[str, str] = {}  # refresh token -> user id
        self.profiles: dict[str, dict] = {}
        self.usage: dict[tuple[str, str], list[int]] = {}
        # Bird local's closed beta (0004_local_beta.sql)
        self.beta: dict[str, bool] = {}  # email -> granted (False: revoked)
        self.requests: dict[str, str | None] = {}  # user id -> message
        self.installs: dict[str, dict] = {}  # token hash -> {"owner", "ticket", "revoked"}
        # the owner's console (0007_admin.sql) and the API beta (0006): created_at per user, the webinar list, keys
        self.created: dict[str, str] = {}  # user id -> ISO instant
        self.webinar: list[dict] = []
        self.api_available = True
        self.api_beta: dict[str, bool] = {}  # email -> granted
        self.api_requests: dict[str, dict] = {}  # user id -> {"use_case", "lang", "created_at"}
        self.api_keys: dict[str, dict] = {}  # key id -> {"owner", "prefix", "label", "mode", "revoked_at", ...}
        self.request_at: dict[str, str] = {}  # user id -> when the Bird local request was made
        self.calls: list[tuple[str, str, dict]] = []  # (method, path, headers)
        self.outbound: dict[tuple[str, str, str], list] = {}  # (day, kind, name) -> [calls, errors, ms buckets]
        self.outbound_available = True
        self.down = False  # every call fails like an unreachable service
        # the hosted models switched on (0016_models_enabled.sql): None until the console chose
        self.models_enabled: list[str] | None = None
        # the agent system chosen per model (0020_agent_systems.sql): None until the console chose
        self.agent_systems: dict[str, str] | None = None
        # « Nous écrire » (0017_contact_messages.sql): newest last, as inserted
        self.contact: list[dict] = []
        # usage-policy incidents (20261218090000_policy_incidents.sql): newest last, created_at as epoch seconds
        self.incidents: list[dict] = []
        self.incident_available = True
        self.model_reads = 0
        # « Réglages sécurisés » (0018_vault.sql): name -> {"key_id", "blob" (base64), "rev", "updated_at"}, and the
        # highest revision ever written per name (kept after a delete, like bird.vault_rev)
        self.vault: dict[str, dict] = {}
        self.vault_rev: dict[str, int] = {}
        # sign-in with Google / Microsoft (birds/web/sso.py): the codes Supabase hands back to redirect_to
        self.flows: dict[str, dict] = {}  # auth code -> {"uid", "challenge", "provider"}
        # user id -> {provider: verified}: the identities Supabase returns in user.identities (identity_data)
        self.identities: dict[str, dict[str, bool]] = {}
        self.otp_status = 200
        self.otp_error = "over_email_send_rate_limit"  # Supabase's stable error code with otp_status
        # the API console's call log (0009_api_calls.sql): the same contract as the SQL functions
        from birds.web.api_calls import MemoryCallLog

        self.api_calls = MemoryCallLog(clock=clock)

    # --- helpers for the tests
    def grant(self, email: str) -> None:
        self.beta[email.lower()] = True

    def revoke(self, email: str) -> None:  # bird_beta_revoke: the access and that person's installations
        self.beta[email.lower()] = False
        uid = self.user_id(email.lower())
        for row in self.installs.values():
            if row["owner"] == uid:
                row["revoked"] = True

    def add_user(self, email: str, created_at: str = "2026-12-01T09:00:00+00:00") -> str:
        uid = str(uuid.uuid4())
        self.users[uid] = {"id": uid, "email": email.lower()}
        self.created[uid] = created_at
        return uid

    def user_id(self, email: str) -> str | None:
        return next((u for u, d in self.users.items() if d["email"] == email), None)

    def consent(self, email: str, challenge: str, provider: str = "google", verified: bool = True,
                name: str | None = None) -> str:
        """The person accepted on the provider's screen: the authorization code Supabase appends to redirect_to.
        A verified address already known is the same user (Supabase's automatic identity linking). An address the
        provider does not vouch for (an Entra tenant's unverified « mail », no ``xms_edov``) is never linked: a user
        of its own, the worst case of a project that auto-confirms (« Confirm email » off) - it still gets a session."""
        uid = self.user_id(email.lower()) if verified else None
        if uid is None:
            uid = str(uuid.uuid4())
            self.users[uid] = {"id": uid, "email": email.lower(), "app_metadata": {"provider": provider}}
        if name is not None:  # the name the provider gives (GoTrue: user_metadata.full_name and .name)
            self.users[uid]["user_metadata"] = {"full_name": name, "name": name}
        self.identities.setdefault(uid, {})[provider] = verified
        code = str(uuid.uuid4())
        self.flows[code] = {"uid": uid, "challenge": challenge, "provider": provider}
        return code

    def session_for(self, uid: str) -> dict:
        at = _jwt(uid, int(self.clock()) + self.ttl) + "." + secrets.token_hex(4)
        rt = secrets.token_urlsafe(9)
        self.access[at], self.refresh[rt] = uid, uid
        user = dict(self.users[uid])
        user["identities"] = [
            {"provider": p, "identity_data": {"email": user["email"], **({"email_verified": True} if ok else {})}}
            for p, ok in self.identities.get(uid, {}).items()
        ]  # like GoTrue: « email_verified » omitted when false
        return {"access_token": at, "token_type": "bearer", "expires_in": self.ttl, "refresh_token": rt,
                "user": user}  # fmt: skip

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=self.transport())

    # --- the API
    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path + ("?" + request.url.query.decode() if request.url.query else ""),
                           dict(request.headers)))  # fmt: skip
        if self.down:
            raise httpx.ConnectError("down", request=request)
        key = request.headers.get("apikey")
        if key not in (SECRET, PUBLISHABLE):
            return httpx.Response(401, json={"message": "Invalid API key"})
        body = json.loads(request.content or b"{}") if request.content else {}
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
        if path == "/auth/v1/otp":
            if self.otp_status != 200:
                return httpx.Response(self.otp_status, json={"msg": "refused", "error_code": self.otp_error})
            email = body["email"]
            if body.get("create_user") and self.user_id(email) is None:
                uid = str(uuid.uuid4())
                self.users[uid] = {"id": uid, "email": email}
                self.created[uid] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(self.clock()))
            self.codes[email] = self.fixed_code or f"{secrets.randbelow(10**6):06d}"
            return httpx.Response(200, json={})
        if path == "/auth/v1/verify":
            email, code = body.get("email"), body.get("token")
            if body.get("type") != "email" or self.codes.get(email) != code:
                return httpx.Response(403, json={"code": 403, "error_code": "otp_expired",
                                                 "msg": "Token has expired or is invalid"})  # fmt: skip
            del self.codes[email]
            return httpx.Response(200, json=self.session_for(self.user_id(email)))
        if path == "/auth/v1/token" and request.url.params.get("grant_type") == "refresh_token":
            uid = self.refresh.pop(body.get("refresh_token"), None)
            if uid is None or uid not in self.users:
                return httpx.Response(400, json={"error_code": "refresh_token_not_found"})
            return httpx.Response(200, json=self.session_for(uid))
        if path == "/auth/v1/token" and request.url.params.get("grant_type") == "pkce":
            flow = self.flows.pop(body.get("auth_code") or "", None)  # a code is good once
            verifier = (body.get("code_verifier") or "").encode()
            got = base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).rstrip(b"=").decode()
            if flow is None or not verifier or got != flow["challenge"]:
                return httpx.Response(400, json={"error_code": "flow_state_not_found", "msg": "invalid flow state"})
            return httpx.Response(200, json=self.session_for(flow["uid"]))
        if path == "/auth/v1/user":
            uid = self.access.get(bearer)
            if uid is None or uid not in self.users:
                return httpx.Response(401, json={"msg": "invalid JWT"})
            return httpx.Response(200, json=dict(self.users[uid], aud="authenticated"))
        if path == "/auth/v1/logout":
            uid = self.access.pop(bearer, None)
            for rt in [r for r, u in self.refresh.items() if u == uid]:
                del self.refresh[rt]
            return httpx.Response(204)
        if path.startswith("/auth/v1/admin/users/") and request.method == "DELETE":
            if key != SECRET or bearer != SECRET:
                return httpx.Response(403, json={"msg": "not admin"})
            uid = path.rsplit("/", 1)[1]
            if uid not in self.users:
                return httpx.Response(404, json={"msg": "User not found"})
            del self.users[uid]
            self.profiles.pop(uid, None)  # on delete cascade
            for k in [k for k in self.usage if k[0] == uid]:
                del self.usage[k]
            return httpx.Response(200, json={})
        if path.startswith("/rest/v1/rpc/"):
            if key != SECRET:
                return httpx.Response(401, json={"message": "permission denied"})
            if path.endswith("/bird_account_access"):
                return self.account_access(body)
            return self.rpc(path.rsplit("/", 1)[1], body)

        return httpx.Response(404, json={"msg": "not found"})

    def account_access(self, body):
        """By default no exception has been stored. Preserve the plan fixture for each operation."""
        if body["op"] == "usage":
            return self.rpc("bird_plan_usage", body["p"])
        if body["op"] == "offer":
            return self.rpc("bird_cloud_usage", body)
        if body["op"] == "history":
            return self.rpc("bird_subscriptions", body)
        return self.rpc("bird_account_access", body)

    def rpc(self, name: str, a: dict) -> httpx.Response:
        if name == "bird_member":
            if a["uid"] not in self.users:
                return httpx.Response(409, json={"message": "foreign key violation"})
            p = self.profiles.setdefault(a["uid"], {"tier": "free", "created_at": "2026-12-02T08:00:00+00:00",
                                                    "display_name": None})  # fmt: skip
            return httpx.Response(200, json=p)
        if name == "bird_usage":
            if a["uid"] not in self.users:
                return httpx.Response(409, json={"message": "foreign key violation"})
            row = self.usage.setdefault((a["uid"], a["d"]), [0, 0])
            m, ag, dm, da = row[0], row[1], a["dm"], a["da"]
            if dm > 0 and a["cap_m"] > 0 and m + dm > a["cap_m"]:
                return httpx.Response(200, json={"m": m, "a": ag, "ok": False, "scope": "messages"})
            if da > 0 and a["cap_a"] > 0 and ag + da > a["cap_a"]:
                return httpx.Response(200, json={"m": m, "a": ag, "ok": False, "scope": "agent"})
            row[0], row[1] = max(0, m + dm), max(0, ag + da)
            return httpx.Response(200, json={"m": row[0], "a": row[1], "ok": True, "scope": None})
        if name == "bird_beta_status":
            user = self.users.get(a["uid"])
            if user is None:
                return httpx.Response(200, json={"email": None, "allowed": False, "requested": False})
            mail = user["email"].lower()
            return httpx.Response(200, json={"email": mail, "allowed": self.beta.get(mail, False),
                                             "requested": a["uid"] in self.requests})  # fmt: skip
        if name == "bird_beta_request":
            self.requests[a["uid"]] = a.get("msg")
            self.request_at.setdefault(a["uid"], "2026-12-02T10:00:00+00:00")
            return httpx.Response(200, json={"ok": True})
        if name == "bird_outbound_add":  # 0008_outbound_daily.sql
            n = 0
            for r in a["rows"]:
                if r.get("kind") not in ("service", "tool"):
                    continue
                row = self.outbound.setdefault((a["d"], r["kind"], r["name"]), [0, 0, [0] * 8])
                row[0] += int(r.get("calls") or 0)
                row[1] += int(r.get("errors") or 0)
                row[2] = [x + int(y or 0) for x, y in zip(row[2], (list(r.get("ms") or []) + [0] * 8)[:8], strict=True)]
                n += 1
            return httpx.Response(200, json=n)
        if name == "bird_admin_outbound":
            if not self.outbound_available:
                return httpx.Response(404, json={"message": "no function"})
            agg: dict = {}
            daily: dict = {}
            for (day, kind, nm), (c, e, ms) in self.outbound.items():
                cur = agg.setdefault((kind, nm), [0, 0, [0] * 8])
                cur[0] += c
                cur[1] += e
                cur[2] = [x + y for x, y in zip(cur[2], ms, strict=True)]
                if kind == "service":
                    daily[day] = daily.get(day, 0) + c
            rows = [{"kind": k, "name": nm, "calls": c, "errors": e, "ms": ms} for (k, nm), (c, e, ms) in agg.items()]
            return httpx.Response(200, json={"available": True, "rows": rows,
                                             "daily": [{"day": d, "calls": c} for d, c in sorted(daily.items())]})
        if name == "bird_models_enabled":  # 0016_models_enabled.sql
            self.model_reads += a.get("op") == "get"
            if a.get("op") == "set":
                keys = a.get("keys")
                if not isinstance(keys, list) or len(keys) > 20:
                    return httpx.Response(400, json={"message": "bad keys"})
                self.models_enabled = sorted(set(keys))
            elif a.get("op") != "get":
                return httpx.Response(400, json={"message": "bad op"})
            return httpx.Response(200, json={"enabled": self.models_enabled, "updated_at": None})
        if name == "bird_agent_systems":  # 0020_agent_systems.sql
            if a.get("op") == "set":
                key, choice = a.get("model_key"), a.get("choice")
                if not isinstance(key, str) or not (choice is None or isinstance(choice, str)):
                    return httpx.Response(400, json={"message": "bad choice"})
                cur = dict(self.agent_systems or {})
                cur.pop(key, None)
                if choice is not None:
                    cur[key] = choice
                self.agent_systems = cur
            elif a.get("op") != "get":
                return httpx.Response(400, json={"message": "bad op"})
            return httpx.Response(200, json={"systems": self.agent_systems, "updated_at": None})
        if name == "bird_incident":
            if not self.incident_available:
                return httpx.Response(404, json={"message": "no function"})
            return self.incident_rpc(a.get("op"), a.get("args") or {})
        if name == "bird_contact" and a.get("op") in ("read", "add", "mailed"):
            return self.contact_rpc(a.get("op"), a.get("args") or {})
        if name == "bird_contact_inbox" and a.get("op") in (
                "reminder", "message_newsletter", "list", "count", "contacted", "unsubscribe"):
            return self.contact_rpc(a.get("op"), a.get("args") or {})
        if name.startswith("bird_admin_") or name in ("bird_beta_grant", "bird_beta_revoke", "bird_api_beta_grant",
                                                      "bird_api_beta_revoke"):
            return self.admin_rpc(name, a)
        if name == "bird_relay_issue":
            if any(r["ticket"] == a["tkt"] for r in self.installs.values()):
                return httpx.Response(200, json={"ok": False, "why": "ticket_used"})
            self.installs[a["hash"]] = {"owner": a["uid"], "ticket": a["tkt"], "label": a.get("lbl"), "revoked": False}
            return httpx.Response(200, json={"ok": True})
        if name == "bird_relay_check":
            row = self.installs.get(a["hash"])
            if row is None:
                return httpx.Response(200, json={"known": False})
            mail = self.users.get(row["owner"], {}).get("email")
            return httpx.Response(200, json={"known": True, "owner": row["owner"], "email": mail,
                                             "revoked": row["revoked"], "allowed": self.beta.get(mail or "", False)})  # fmt: skip
        if name == "bird_vault_list":
            return httpx.Response(200, json=[{"name": k, **v} for k, v in sorted(self.vault.items())])
        if name == "bird_vault_put":
            r, expect = int(a["r"]), a.get("expect")
            if r <= self.vault_rev.get(a["n"], 0):
                return httpx.Response(200, json={"ok": False, "reason": "stale"})
            if expect is not None and (self.vault.get(a["n"]) or {}).get("rev") != expect:
                return httpx.Response(200, json={"ok": False, "reason": "changed"})
            n = len(self.vault) + 1
            at = f"2026-12-10T09:{n:02d}:00+00:00"
            self.vault[a["n"]] = {"key_id": a["kid"], "blob": a["b64"], "rev": r, "updated_at": at}
            self.vault_rev[a["n"]] = max(self.vault_rev.get(a["n"], 0), r)
            return httpx.Response(200, json={"ok": True, "updated_at": at})
        if name == "bird_vault_delete":
            return httpx.Response(200, json=self.vault.pop(a["n"], None) is not None)
        if name in ("bird_api_call_log", "bird_api_calls", "bird_api_usage"):
            return self.calls_rpc(name, a)
        if name == "bird_forget":
            self.api_calls.forget(a["uid"])
            self.requests.pop(a["uid"], None)
            self.api_requests.pop(a["uid"], None)
            for k in [k for k, r in self.api_keys.items() if r["owner"] == a["uid"]]:
                del self.api_keys[k]
            for h in [h for h, r in self.installs.items() if r["owner"] == a["uid"]]:
                del self.installs[h]
            self.profiles.pop(a["uid"], None)
            for k in [k for k in self.usage if k[0] == a["uid"]]:
                del self.usage[k]
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={"message": "no function"})

    def contact_rpc(self, op, a: dict) -> httpx.Response:
        """public.bird_contact: the same checks and answers as the SQL function."""
        ok = lambda body: httpx.Response(200, json=body)  # noqa: E731
        bad = httpx.Response(400, json={"message": "bad request"})
        now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(self.clock()))
        find = lambda: next((m for m in self.contact if m["id"] == a.get("id")), None)  # noqa: E731
        if op in ("add", "reminder", "message_newsletter"):
            reminder = op == "reminder"
            if reminder and (set(a) != {"email", "lang", "newsletter"} or not isinstance(a["newsletter"], bool)):
                return bad
            if op == "message_newsletter" and a.get("newsletter") is not True:
                return bad
            msg = (a.get("message") or "").strip()
            if reminder:
                msg = ("Please contact me by email when Bird is back." if a["lang"] == "en"
                       else "Je souhaite être recontacté par e-mail au retour de Bird.")
            email = (a.get("email") or "").strip().lower() or None
            if op != "add" and not email:
                return bad
            if not 10 <= len(msg) <= 4000 or (email and ("@" not in email or len(email) > 254)):
                return bad
            opted = op != "add" and a["newsletter"]
            if opted:
                for existing in self.contact:
                    if existing["email"] == email:
                        existing["newsletter_at"] = None
            row = {"id": str(uuid.uuid4()), "created_at": now, "lang": "en" if a.get("lang") == "en" else "fr",
                   "name": (a.get("name") or "").strip()[:120] or None, "email": email, "message": msg,
                   "read_at": None, "mailed_at": None, "kind": "reminder" if reminder else "message",
                   "contacted_at": None, "newsletter_at": now if opted else None}
            if reminder:
                for existing in self.contact:
                    if existing.get("kind") == "reminder" and existing["email"] == email:
                        row["id"] = existing["id"]
                        row["newsletter_at"] = row["newsletter_at"] or existing["newsletter_at"]
                        self.contact.remove(existing)
                        break
            self.contact.append(row)
            return ok({"ok": True, "id": row["id"], **({"newsletter": True} if op == "message_newsletter" else {})})
        if op in ("contacted", "unsubscribe"):
            m = find()
            if m is None or (op == "contacted" and m["kind"] != "reminder"):
                return ok({"ok": False})
            if op == "contacted":
                m["contacted_at"] = (m["contacted_at"] or now) if a["contacted"] else None
                if a["contacted"]:
                    m["read_at"] = m["read_at"] or now
            elif m["newsletter_at"]:
                m["newsletter_at"] = None
            else:
                return ok({"ok": False})
            return ok({"ok": True})
        if op in ("mailed", "read"):
            m = find()
            if m is not None and op == "mailed":
                m["mailed_at"] = m["mailed_at"] or now
            elif m is not None:
                m["read_at"] = (m["read_at"] or now) if a.get("read", True) else None
            return ok({"ok": m is not None})
        unread = [m for m in self.contact if m["read_at"] is None]
        if op == "list":
            rows = unread if a.get("unread") else self.contact
            if a.get("kind") == "newsletter":
                rows = [m for m in rows if m.get("newsletter_at")]
            elif a.get("kind") in ("message", "reminder"):
                rows = [m for m in rows if m.get("kind", "message") == a["kind"]]
            rows = sorted(rows[::-1], key=lambda m: m["created_at"], reverse=True)  # newest first, ties too
            lim, off = max(1, min(int(a.get("lim") or 50), 200)), max(0, int(a.get("off") or 0))
            return ok({"total": len(rows), "unread": len(unread), "rows": [dict(m) for m in rows[off:off + lim]]})
        if op == "count":
            return ok({"unread": len(unread)})
        if op == "purge":
            return ok({"deleted": 0})
        return bad

    def incident_rpc(self, op, a: dict) -> httpx.Response:
        """public.bird_incident: the same checks, receipts, hourly dedupe and retention horizons as the SQL."""
        ok = lambda body: httpx.Response(200, json=body)  # noqa: E731
        bad = httpx.Response(400, json={"message": "bad request"})
        now = self.clock()
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))  # noqa: E731
        find = lambda: next((r for r in self.incidents if r["id"] == a.get("id")), None)  # noqa: E731
        if op in ("add", "purge"):
            before = len(self.incidents)
            self.incidents = [r for r in self.incidents if r["created_at"] >= now - 90 * 86400]
            visitors = excerpts = 0
            for r in self.incidents:
                if r["visitor"] is not None and r["created_at"] < now - 48 * 3600:
                    r["visitor"], visitors = None, visitors + 1
                if r["subject"] is not None and r["created_at"] < now - 2 * 3600:
                    r["subject"] = None
                if r["excerpt"] is not None and r["created_at"] < now - 30 * 86400:
                    r["excerpt"], r["key_id"], excerpts = None, None, excerpts + 1
            if op == "purge":
                return ok({"deleted": before - len(self.incidents), "visitors": visitors, "excerpts": excerpts})
            cat = a.get("category")
            severity = "grave" if cat in ("child_exploitation", "severe_weapons") else "notice"
            try:
                rid = str(uuid.UUID(str(a.get("id"))))
            except ValueError:
                return bad
            if cat not in ("attack", "child_exploitation", "severe_weapons") or a.get("severity", severity) != severity:
                return bad
            if a.get("surface") not in ("chat", "api", "ms365", "steer", "note") or a.get("mode") not in (
                    "server", "user", "demo") or a.get("detector") not in ("model", "net"):
                return bad
            subject = a.get("subject") or None
            if subject is not None:
                for r in reversed(self.incidents):
                    if r["subject"] == subject and r["category"] == cat and r["created_at"] > now - 3600:
                        r["hits"] += 1
                        return ok({"ok": True, "id": r["id"], "hits": r["hits"], "new": False})
            grave = severity == "grave"
            self.incidents.append({
                "id": rid, "created_at": now, "category": cat, "severity": severity, "surface": a["surface"],
                "mode": a["mode"], "detector": a["detector"], "lang": "en" if a.get("lang") == "en" else "fr",
                "user_id": a.get("user_id") or None, "api_key_id": a.get("api_key_id") or None,
                "visitor": a.get("visitor") or None, "subject": subject, "hits": 1,
                "key_id": (a.get("key_id") or None) if grave else None,
                "excerpt": (a.get("excerpt") or None) if grave else None,
                "status": "open", "reviewed_at": None, "mailed_at": None})  # fmt: skip
            return ok({"ok": True, "id": rid, "hits": 1, "new": True})
        if op == "mailed":
            r = find()
            if r is not None:
                r["mailed_at"] = r["mailed_at"] or iso(now)
            return ok({"ok": r is not None})
        if op == "review":
            if a.get("status") not in ("open", "reviewed", "actioned", "dismissed"):
                return bad
            r = find()
            if r is not None:
                r["status"] = a["status"]
                r["reviewed_at"] = None if a["status"] == "open" else iso(now)
            return ok({"ok": r is not None})
        if op == "excerpt":
            r = find()
            if r is None or r["excerpt"] is None:
                return ok({"ok": False})
            return ok({"ok": True, "key_id": r["key_id"], "excerpt": r["excerpt"], "user_id": r["user_id"]})
        open_rows = [r for r in self.incidents if r["status"] == "open"]
        counts = {"open": len(open_rows), "open_grave": sum(r["severity"] == "grave" for r in open_rows)}
        if op == "count":
            return ok(counts)
        if op == "list":
            rows = [r for r in self.incidents if (not a.get("status") or r["status"] == a["status"])
                    and (not a.get("category") or r["category"] == a["category"])]  # fmt: skip
            rows = sorted(rows[::-1], key=lambda r: r["created_at"], reverse=True)
            lim, off = max(1, min(int(a.get("lim") or 50), 200)), max(0, int(a.get("off") or 0))
            public = [{"id": r["id"], "created_at": iso(r["created_at"]), "category": r["category"],
                       "severity": r["severity"], "surface": r["surface"], "mode": r["mode"],
                       "detector": r["detector"], "lang": r["lang"], "user_id": r["user_id"],
                       "api_key_id": r["api_key_id"], "has_visitor": r["visitor"] is not None, "hits": r["hits"],
                       "has_excerpt": r["excerpt"] is not None, "status": r["status"],
                       "reviewed_at": r["reviewed_at"], "mailed_at": r["mailed_at"]}
                      for r in rows[off:off + lim]]  # fmt: skip
            return ok({"available": True, "total": len(rows), **counts, "rows": public})
        return bad

    def calls_rpc(self, name: str, a: dict) -> httpx.Response:
        from birds.web.api_calls import Call

        log = self.api_calls
        if name == "bird_api_call_log":
            if a["uid"] not in self.users:
                return httpx.Response(409, json={"message": "foreign key violation"})
            fields = {k: a.get(k) for k in ("ref", "route", "status", "credits", "ms", "level", "key_id", "key_prefix",
                                            "mode", "pages", "ocr_pages", "images")}  # fmt: skip
            return httpx.Response(200, json=log.log(Call(owner=a["uid"], **fields)))
        if name == "bird_api_calls":
            return httpx.Response(200, json=log.page(a["uid"], a.get("lim") or 50, a.get("before"), a.get("key"),
                                                     a.get("route")))  # fmt: skip
        return httpx.Response(200, json=log.usage(a["uid"], a.get("days") or 30, a.get("key"), a.get("route")))

    # --- the owner's console (deploy/supabase/migrations/0007_admin.sql), same shapes as the SQL functions
    def _pending(self, kind: str) -> list[tuple[str, dict]]:
        out = []
        if kind == "beta":
            for uid, msg in self.requests.items():
                mail = self.users.get(uid, {}).get("email")
                if mail and not self.beta.get(mail):
                    out.append((uid, {"id": uid, "email": mail, "created_at": self.request_at.get(uid, ""), "text": msg,
                                      "lang": None}))
        else:
            for uid, r in self.api_requests.items():
                mail = self.users.get(uid, {}).get("email")
                if mail and not self.api_beta.get(mail):
                    out.append((uid, {"id": uid, "email": mail, "created_at": r.get("created_at", ""),
                                      "text": r.get("use_case"), "lang": r.get("lang", "fr")}))
        return sorted(out, key=lambda x: x[1]["created_at"])

    @staticmethod
    def _match(q, *values) -> bool:
        q = (q or "").strip().lower()
        return not q or any(q in (v or "").lower() for v in values)

    def admin_rpc(self, name: str, a: dict) -> httpx.Response:
        ok = lambda body: httpx.Response(200, json=body)  # noqa: E731
        if name == "bird_admin_overview":
            d = a["today"]
            active = {u for (u, day), (m, ag) in self.usage.items() if day == d and (m or ag)}
            out = {"users": len(self.users), "new_7d": len(self.users), "active_today": len(active),
                   "active_7d": len({u for (u, _), (m, ag) in self.usage.items() if m or ag}),
                   "pro": sum(1 for p in self.profiles.values() if p.get("tier") == "pro"),
                   "beta": sum(1 for v in self.beta.values() if v), "beta_pending": len(self._pending("beta")),
                   "webinar": len(self.webinar), "api": {"available": False}}
            if self.api_available:
                out["api"] = {"available": True, "beta": sum(1 for v in self.api_beta.values() if v),
                              "pending": len(self._pending("api")),
                              "keys": sum(1 for k in self.api_keys.values() if not k.get("revoked_at"))}
            return ok(out)
        if name == "bird_admin_users":
            rows = []
            for uid, u in self.users.items():
                if not self._match(a.get("q"), u["email"]):
                    continue
                days = [day for (x, day), (m, ag) in self.usage.items() if x == uid and (m or ag)]
                m, ag = self.usage.get((uid, a["today"]), [0, 0])
                mail = u["email"].lower()
                rows.append({"id": uid, "email": mail, "created_at": self.created.get(uid, ""), "last_sign_in_at": None,
                             "tier": self.profiles.get(uid, {}).get("tier", "free"), "last_day": max(days) if days else None,
                             "today_m": m, "today_a": ag, "beta": bool(self.beta.get(mail)),
                             "beta_requested": uid in self.requests,
                             "api": bool(self.api_available and self.api_beta.get(mail)),
                             "api_requested": uid in self.api_requests,
                             "keys": sum(1 for k in self.api_keys.values() if k["owner"] == uid and not k.get("revoked_at"))})
            rows.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
            n, off = max(1, min(a["lim"], 200)), max(0, a["off"])
            return ok({"total": len(rows), "rows": rows[off:off + n], "api": self.api_available})
        if name == "bird_admin_email":
            u = self.users.get(a["uid"])
            return ok(u["email"].lower() if u else None)
        if name == "bird_admin_set_tier":
            if a["t"] not in ("free", "pro"):
                return httpx.Response(400, json={"message": "bad tier"})
            if a["uid"] not in self.users:
                return ok({"ok": False, "code": "unknown_user"})
            p = self.profiles.setdefault(a["uid"], {"tier": "free", "created_at": "2026-12-02T08:00:00+00:00",
                                                    "display_name": None})
            p["tier"] = a["t"]
            return ok({"ok": True, "tier": a["t"]})
        if name == "bird_admin_requests":
            if a["kind"] == "api" and not self.api_available:
                return ok({"available": False, "total": 0, "rows": []})
            rows = [r for _, r in self._pending(a["kind"])]
            return ok({"available": True, "total": len(rows), "rows": rows[a["off"]:a["off"] + a["lim"]]})
        if name == "bird_admin_request_drop":
            table = self.requests if a["kind"] == "beta" else self.api_requests
            return ok(table.pop(a["uid"], "missing") != "missing")
        if name == "bird_admin_keys":
            if not self.api_available:
                return ok({"available": False, "total": 0, "rows": []})
            rows = [dict(k, id=kid, email=self.users.get(k["owner"], {}).get("email"),
                         live=not k.get("revoked_at")) for kid, k in self.api_keys.items()
                    if self._match(a.get("q"), self.users.get(k["owner"], {}).get("email"), k["prefix"])]
            rows.sort(key=lambda r: (r["live"], r.get("created_at", "")), reverse=True)
            return ok({"available": True, "total": len(rows), "rows": rows[a["off"]:a["off"] + a["lim"]]})
        if name == "bird_admin_key_revoke":
            k = self.api_keys.get(a["key_id"])
            if k is None:
                return ok({"ok": False, "owner": None})
            k["revoked_at"] = k.get("revoked_at") or "2026-12-02T12:00:00+00:00"
            return ok({"ok": True, "owner": k["owner"]})
        if name == "bird_admin_webinar":
            rows = [w for w in self.webinar if self._match(a.get("q"), w["email"], w.get("name"), w.get("organisation"))]
            rows = sorted(rows, key=lambda w: w["created_at"], reverse=True)
            n = max(1, min(a["lim"], 5000))
            return ok({"total": len(rows), "rows": rows[a["off"]:a["off"] + n]})
        if name == "bird_beta_grant":
            self.grant(a["addr"].strip().lower())
            return ok({"ok": True, "email": a["addr"].strip().lower()})
        if name == "bird_beta_revoke":
            self.revoke(a["addr"].strip().lower())
            return ok({"ok": True, "installs_revoked": 0})
        if not self.api_available:
            return httpx.Response(404, json={"message": "no function"})
        if name == "bird_api_beta_grant":
            self.api_beta[a["addr"].strip().lower()] = True
            return ok({"ok": True, "email": a["addr"].strip().lower()})
        if name == "bird_api_beta_revoke":
            mail = a["addr"].strip().lower()
            self.api_beta[mail] = False
            n = 0
            for k in self.api_keys.values():
                if self.users.get(k["owner"], {}).get("email") == mail and not k.get("revoked_at"):
                    k["revoked_at"], n = "2026-12-02T12:00:00+00:00", n + 1
            return ok({"ok": True, "keys_revoked": n})
        return httpx.Response(404, json={"message": "no function"})
