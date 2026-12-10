"""« Réglages sécurisés » (docs/ADMIN.md § Réglages sécurisés): the owner pastes, in the console, the value of a setting
Bird already knows (an OAuth app's client id and secret…), instead of handing it to anyone or editing the hosting's
environment. The value is sealed by this server and kept in Supabase; it never goes back to a browser.

- **A closed list.** Only the settings of ``CATALOG`` can be stored: each one declares its labels (FR/EN), its help,
  where to get it, its validation pattern, its maximum length, whether it is a secret, and its group (a group may
  have a « Tester » check). Adding a setting = one ``Spec`` in ``CATALOG`` (and reading it with ``setting(name)``).
- **Sealed at rest.** AES-256-GCM with ``BIRD_DATA_KEY`` (birds/web/workspace/crypto.py, docs/SYNC.md), associated
  data bound to the setting's name (a row copied under another name does not open). No key: nothing can be stored or
  read (no fallback). Table ``bird.vault`` (deploy/supabase/migrations/0015_vault.sql): row level security on, no
  policy, reached through three ``security definer`` functions executable by ``service_role`` only.
- **Never shown, never logged, never sent to a model.** The console sees « défini le <date> · •••• + the last 2
  characters » for a secret (the full value for a setting that is not one). The audit line names the setting only.
  A value is read by the server code that needs it (``setting(name)``), never by the model's tools or prompts.
- **Precedence.** The process environment first (a variable set on the hosting always wins), then the sealed value,
  then nothing. The sealed values are cached in this process for ``TTL_S`` seconds (refreshed at once after a write on
  this instance; the other instances follow within ``TTL_S``).
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field

from .workspace import crypto

TTL_S = 60.0  # the sealed values are read again from the database after this
RETRY_S = 10.0  # after a failed read, the next try (the database is not asked on every request)
RPC_TIMEOUT_S = 6.0
UID = "deployment"  # the sealed record's owner in its associated data: the deployment, not a person
_CONTROL = re.compile(r"[\x00-\x1f\x7f  ]")


@dataclass(frozen=True)
class Spec:
    """One setting the console can hold. ``pattern`` is checked (fullmatch) before a value is sealed."""

    name: str
    group: str
    secret: bool
    label: dict
    help: dict
    where: dict
    url: str | None
    pattern: str
    max_len: int
    placeholder: str = ""


@dataclass(frozen=True)
class Group:
    id: str
    label: dict
    test: bool  # a « Tester » check exists (``check_group``)


GROUPS: tuple[Group, ...] = (
    Group("github", {"fr": "GitHub · connexion OAuth", "en": "GitHub · OAuth sign-in"}, True),
)

CATALOG: tuple[Spec, ...] = (
    Spec(
        name="BIRD_GITHUB_CLIENT_ID",
        group="github",
        secret=False,
        label={"fr": "Identifiant client (Client ID)", "en": "Client ID"},
        help={
            "fr": "Identifie l'application GitHub de Bird. Il n'est pas secret : GitHub l'affiche dans l'adresse de connexion.",
            "en": "Identifies Bird's GitHub app. It is not a secret: GitHub shows it in the sign-in address.",
        },
        where={
            "fr": "GitHub → Settings → Developer settings → OAuth Apps (ou GitHub Apps) → votre application → Client ID.",
            "en": "GitHub → Settings → Developer settings → OAuth Apps (or GitHub Apps) → your app → Client ID.",
        },
        url="https://github.com/settings/developers",
        pattern=r"[A-Za-z0-9._-]{8,64}",
        max_len=64,
        placeholder="Ov23li…",
    ),
    Spec(
        name="BIRD_GITHUB_CLIENT_SECRET",
        group="github",
        secret=True,
        label={"fr": "Secret client (Client secret)", "en": "Client secret"},
        help={
            "fr": "Sert uniquement à l'échange du code de connexion contre un jeton, entre le serveur de Bird et GitHub.",
            "en": "Used only to exchange the sign-in code for a token, between Bird's server and GitHub.",
        },
        where={
            "fr": "Même page → « Generate a new client secret ». GitHub ne le montre qu'une fois : collez-le ici aussitôt.",
            "en": "Same page → “Generate a new client secret”. GitHub shows it once only: paste it here right away.",
        },
        url="https://github.com/settings/developers",
        pattern=r"[A-Za-z0-9._-]{20,128}",
        max_len=128,
    ),
)

SPECS: dict[str, Spec] = {s.name: s for s in CATALOG}
NAMES: tuple[str, ...] = tuple(SPECS)
VALUE_MAX = max(s.max_len for s in CATALOG)


class VaultError(Exception):
    """``code``: no_database | no_data_key | unavailable | unknown."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def clean(spec: Spec, raw) -> str | None:
    """The value to seal, or None when it does not fit the setting (never says what was typed)."""
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    if not value or len(value) > spec.max_len or _CONTROL.search(value):
        return None
    return value if re.fullmatch(spec.pattern, value) else None


def hint(spec: Spec, value: str | None) -> str | None:
    """What the console may show: the full value of a non-secret setting, « •••• » + the last 2 characters of a
    secret (nothing more, whatever its length)."""
    if not value:
        return None
    if not spec.secret:
        return value
    return "•••• " + value[-2:] if len(value) >= 12 else "••••"


class Vault:
    """The sealed settings of this deployment, cached in memory. ``rpc(name, args)`` calls a Supabase function with
    the secret key (birds/web/accounts.py), or is None when the database is not configured."""

    def __init__(self, rpc: Callable[[str, dict], object] | None, ring: crypto.Keyring | None, *, ttl: float = TTL_S,
                 clock: Callable[[], float] = time.monotonic):  # fmt: skip
        self.rpc, self.ring, self.ttl, self.clock = rpc, ring, ttl, clock
        self._lock = threading.Lock()
        self._cache: dict[str, dict] = {}  # name -> {"value", "at", "unreadable"}
        self._loaded = -1e18
        self._next_try = -1e18
        self.last_error: str | None = None

    def __repr__(self) -> str:  # never a value
        return f"Vault(names={sorted(self._cache)!r})"

    @property
    def reason(self) -> str | None:
        if self.rpc is None:
            return "no_database"
        if self.ring is None:
            return "no_data_key"
        return None

    @property
    def available(self) -> bool:
        return self.reason is None

    # --- reading
    def _load(self) -> None:
        got = self.rpc("bird_vault_list", {})  # type: ignore[misc]
        rows = got if isinstance(got, list) else []
        cache: dict[str, dict] = {}
        for row in rows:
            name = row.get("name") if isinstance(row, dict) else None
            if name not in SPECS:
                continue
            entry = {"value": None, "at": row.get("updated_at"), "unreadable": False}
            try:
                obj = crypto.open_(self.ring, str(row.get("key_id") or ""), crypto.unb64(row.get("blob")),
                                   uid=UID, kind="setting", rid=name)  # fmt: skip
                value = obj.get("v") if isinstance(obj, dict) else None
                entry["value"] = value if isinstance(value, str) and value else None
                entry["unreadable"] = entry["value"] is None
            except (crypto.SealError, ValueError):
                entry["unreadable"] = True  # another key (BIRD_DATA_KEY changed), or a row not written by Bird
            cache[name] = entry
        self._cache = cache

    def refresh(self, force: bool = False) -> None:
        if not self.available:
            return
        now = self.clock()
        with self._lock:
            if not force and (now - self._loaded < self.ttl or now < self._next_try):
                return
            try:
                self._load()
                self._loaded, self.last_error = now, None
            except Exception:  # noqa: BLE001 - the database away: the last values stay, the next try in RETRY_S
                self._next_try, self.last_error = now + RETRY_S, "unavailable"

    def entries(self) -> dict[str, dict]:
        self.refresh()
        return dict(self._cache)

    def get(self, name: str) -> str | None:
        if name not in SPECS or not self.available:
            return None
        self.refresh()
        entry = self._cache.get(name)
        return entry["value"] if entry else None

    # --- writing (the console only)
    def _need(self) -> None:
        if self.reason:
            raise VaultError(self.reason)

    def put(self, name: str, value: str) -> None:
        self._need()
        if name not in SPECS:
            raise VaultError("unknown")
        kid, blob = crypto.seal(self.ring, {"v": value}, uid=UID, kind="setting", rid=name)  # type: ignore[arg-type]
        try:
            got = self.rpc("bird_vault_put", {"n": name, "kid": kid, "b64": crypto.b64(blob)})  # type: ignore[misc]
        except Exception:  # noqa: BLE001 - never the value in an error
            raise VaultError("unavailable") from None
        if not (isinstance(got, dict) and got.get("ok") is True):
            raise VaultError("unavailable")
        self.refresh(force=True)

    def delete(self, name: str) -> bool:
        self._need()
        if name not in SPECS:
            raise VaultError("unknown")
        try:
            got = self.rpc("bird_vault_delete", {"n": name})  # type: ignore[misc]
        except Exception:  # noqa: BLE001
            raise VaultError("unavailable") from None
        self.refresh(force=True)
        return got is True


_VAULT: list[Vault | None] = [None]  # this process's vault (one app per process), set by ``install``


def install(vault: Vault | None) -> Vault | None:
    _VAULT[0] = vault
    return vault


def current() -> Vault | None:
    return _VAULT[0]


def env_value(name: str) -> str | None:
    return (os.environ.get(name) or "").strip() or None


def setting(name: str) -> str | None:
    """The value of a setting: the environment first, then the sealed value (only for a name of ``CATALOG``)."""
    got = env_value(name)
    if got is not None or name not in SPECS:
        return got
    v = _VAULT[0]
    return v.get(name) if v is not None else None


def source(name: str) -> str:
    """Where ``setting(name)`` comes from now: env | vault | none."""
    if env_value(name) is not None:
        return "env"
    v = _VAULT[0]
    return "vault" if v is not None and v.get(name) else "none"


# ---------------------------------------------------------------- the checks (« Tester »): nothing secret leaves


GITHUB_ID_FORMATS = re.compile(r"(?:Iv1\.[0-9a-f]{16}|(?:Iv|Ov)23[A-Za-z0-9]{16}|[0-9a-f]{20})")


def check_group(group: str, base_url: str) -> dict:
    """The checks of a group, run here without any call out (nothing is sent anywhere, the secret least of all)."""
    if group != "github":
        raise VaultError("unknown")
    from urllib.parse import urlencode

    cid, sec = setting("BIRD_GITHUB_CLIENT_ID"), setting("BIRD_GITHUB_CLIENT_SECRET")
    callback = (env_value("BIRD_PUBLIC_URL") or base_url).rstrip("/") + "/api/code/github/oauth/callback"
    checks = [
        {"id": "id_set", "ok": cid is not None},
        {"id": "id_format", "ok": bool(cid and GITHUB_ID_FORMATS.fullmatch(cid))},
        {"id": "secret_set", "ok": sec is not None},
    ]
    url = None
    if cid:
        url = "https://github.com/login/oauth/authorize?" + urlencode(
            {"client_id": cid, "redirect_uri": callback, "scope": "repo read:user"})  # fmt: skip
    checks.append({"id": "authorize_url", "ok": url is not None and url.startswith("https://github.com/login/oauth/")})
    # the format check is advice (GitHub may change its ids): the sign-in works with an id set, a secret set, a URL
    ok = all(c["ok"] for c in checks if c["id"] != "id_format")
    return {"ok": ok, "group": group, "checks": checks, "callback": callback, "authorize": url}


# ---------------------------------------------------------------- the console's routes (/api/admin/vault*)


def public_view(vault: Vault | None) -> dict:
    """What the console may know: the catalog, where each value comes from, when it was set and its hint. Never a
    secret's value."""
    entries = vault.entries() if vault is not None and vault.available else {}
    rows = []
    for spec in CATALOG:
        entry = entries.get(spec.name) or {}
        env = env_value(spec.name)
        stored = entry.get("value")
        src = "env" if env is not None else ("vault" if stored else "none")
        rows.append({
            "name": spec.name, "group": spec.group, "secret": spec.secret, "label": spec.label, "help": spec.help,
            "where": spec.where, "url": spec.url, "max": spec.max_len, "placeholder": spec.placeholder,
            "source": src, "hint": hint(spec, env if env is not None else stored),
            "stored": bool(entry), "set_at": entry.get("at"), "unreadable": bool(entry.get("unreadable")),
        })  # fmt: skip
    return {
        "available": vault is not None and vault.available,
        "reason": vault.reason if vault is not None else "no_database",
        "stale": bool(vault is not None and vault.last_error),
        "ttl_s": int(TTL_S),
        "groups": [{"id": g.id, "label": g.label, "test": g.test} for g in GROUPS],
        "settings": rows,
    }


class ValueBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(max_length=VALUE_MAX + 64)  # a 422 never repeats the input (server.invalid_body)


def register_admin(app, adm, *, api_error, client_ip, audit) -> None:
    """GET /api/admin/vault, POST /api/admin/vault/{name} (set or replace), …/{name}/delete, …/test/{group}. Every
    call behind the admin session; every write behind the same origin, the console's header and a rate limit."""
    from . import quota as quota_mod
    from .accounts import Window

    adm.vault_limits = (Window(10, 600), Window(30, 3600))  # writes: per network, and every address together

    def spec_of(name: str) -> Spec:
        spec = SPECS.get(name)
        if spec is None:
            raise api_error(404, "not_found", "no such setting")
        return spec

    def limited(request: Request) -> None:
        per_ip, overall = adm.vault_limits
        if not per_ip.allow(quota_mod.network(client_ip(request))) or not overall.allow("all"):
            raise api_error(429, "busy", "too many changes, wait a few minutes", headers={"Retry-After": "600"})

    def fail(e: VaultError):
        if e.code in ("no_database", "no_data_key"):
            return api_error(503, e.code, "the sealed settings are not available on this deployment")
        return api_error(503, "unavailable", "the database did not answer, try again shortly")

    def view_of(name: str) -> dict:
        return next(r for r in public_view(current())["settings"] if r["name"] == name)

    @app.get("/api/admin/vault", include_in_schema=False)
    def admin_vault(request: Request) -> dict:
        adm.gate(request)
        return public_view(current())

    @app.post("/api/admin/vault/test/{group}", include_in_schema=False)
    def admin_vault_test(group: str, request: Request) -> dict:
        p = adm.gate(request, write=True)
        if group not in {g.id for g in GROUPS if g.test}:
            raise api_error(404, "not_found", "no such check")
        got = check_group(group, str(request.base_url))
        audit("vault_test", p["via"], got["ok"], group=group)
        return got

    @app.post("/api/admin/vault/{name}", include_in_schema=False)
    def admin_vault_set(name: str, body: ValueBody, request: Request) -> dict:
        p = adm.gate(request, write=True)
        spec = spec_of(name)
        limited(request)
        value = clean(spec, body.value)
        if value is None:
            audit("vault_set", p["via"], False, setting=name)
            raise api_error(422, "bad_value", "this value does not have the expected form")
        v = current()
        try:
            if v is None:
                raise VaultError("no_database")
            replaced = bool(v.entries().get(name))
            v.put(name, value)
        except VaultError as e:
            audit("vault_set", p["via"], False, setting=name)
            raise fail(e) from None
        del value  # nothing here keeps the value past this point
        audit("vault_replace" if replaced else "vault_set", p["via"], True, setting=name)
        return {"ok": True, "setting": view_of(name)}

    @app.post("/api/admin/vault/{name}/delete", include_in_schema=False)
    def admin_vault_delete(name: str, request: Request) -> dict:
        p = adm.gate(request, write=True)
        spec_of(name)
        limited(request)
        v = current()
        try:
            if v is None:
                raise VaultError("no_database")
            ok = v.delete(name)
        except VaultError as e:
            audit("vault_delete", p["via"], False, setting=name)
            raise fail(e) from None
        audit("vault_delete", p["via"], ok, setting=name)
        if not ok:
            raise api_error(404, "not_found", "nothing stored for this setting")
        return {"ok": True, "setting": view_of(name)}
