"""« Réglages sécurisés » (docs/ADMIN.md § Réglages sécurisés): the owner pastes, in the console, the value of a setting
Bird already knows (an OAuth app's client id and secret…), instead of handing it to anyone or editing the hosting's
environment. The value is sealed by this server and kept in Supabase; it never goes back to a browser.

- **A closed list.** Only the settings of ``CATALOG`` can be stored: each one declares its labels (FR/EN), its help,
  where to get it, its validation pattern, its maximum length, whether it is a secret, and its group (a group may
  have a « Tester » check). Adding a setting = one ``Spec`` in ``CATALOG`` (and reading it with ``setting(name)``).
- **Sealed at rest.** AES-256-GCM with ``BIRD_DATA_KEY`` (birds/web/workspace/crypto.py, docs/SYNC.md), associated
  data bound to the setting's name (a row copied under another name does not open). No key: nothing can be stored or
  read (no fallback). Table ``bird.vault`` (deploy/supabase/migrations/0018_vault.sql): row level security on, no
  policy, reached through three ``security definer`` functions executable by ``service_role`` only.
- **No replay.** Each write seals a revision WITH the value (``{"v", "rev"}``, milliseconds, always above the last
  one); the row's ``rev`` must match it, the database refuses a revision that is not above every one this name ever
  had (deletes included), and this process refuses a revision lower than one it has already seen (``rolled_back``:
  a restored backup).
- **Rotation.** A value sealed with a key that is not the active one is flagged ``reseal`` in the console;
  ``Vault.reseal_all`` (scripts/rekey_workspace.py) seals it again with the active key.
- **Never shown, never logged, never sent to a model.** The console sees « défini le <date> · •••• + the last 2
  characters » for a secret (the full value for a setting that is not one). The audit line names the setting only.
  A value is read by the server code that needs it (``setting(name)``), never by the model's tools or prompts.
- **Precedence.** The process environment first (a variable set on the hosting always wins), then the sealed value,
  then nothing. The sealed values are cached in this process for ``TTL_S`` seconds (refreshed at once after a write on
  this instance; the other instances follow within ``TTL_S``).
- **Never waits on the database.** A due cache is served while ONE background thread reads the database again
  (stale-while-revalidate); a reader never waits on another reader's lock, and nothing ever blocks the event loop
  (only the very first read of the process, off the event loop, waits for its answer). When the database cannot be
  read for ``MAX_STALE_S``, the cached values are dropped (fail closed: a deleted secret does not live on).
"""

from __future__ import annotations

import asyncio
import json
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
MAX_STALE_S = 10 * TTL_S  # past this without a good read, the cached values are dropped (fail closed)
RPC_TIMEOUT_S = 6.0
STEP_UP_S = 300.0  # a write through the admin CODE wants the code typed in these 5 minutes (not a stolen session)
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
    Group("google", {"fr": "Google · Brief du matin", "en": "Google · Morning brief"}, True),
    Group("catalogue", {"fr": "Modèles partenaires", "en": "Partner models"}, False),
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
    Spec(
        name="BIRD_GOOGLE_CLIENT_ID",
        group="google",
        secret=False,
        label={"fr": "Identifiant client Google", "en": "Google client ID"},
        help={
            "fr": "Chaque personne autorise séparément la lecture des en-têtes Gmail et des événements Google Agenda.",
            "en": "Each person grants separate read-only access to Gmail headers and Google Calendar events.",
        },
        where={
            "fr": "Dans Google Cloud, activez les API des services choisis. Créez un client OAuth de type Application Web et ajoutez l’URL de rappel indiquée par le test.",
            "en": "In Google Cloud, enable the APIs for your chosen services. Create a Web application OAuth client and add the callback URL shown by the check.",
        },
        url="https://console.cloud.google.com/auth/clients",
        pattern=r"[0-9]{1,32}(?:-[a-zA-Z0-9_-]{1,128})?\.apps\.googleusercontent\.com",
        max_len=192,
        placeholder="123456789-….apps.googleusercontent.com",
    ),
    Spec(
        name="BIRD_GOOGLE_CLIENT_SECRET",
        group="google",
        secret=True,
        label={"fr": "Secret client Google", "en": "Google client secret"},
        help={
            "fr": "Le serveur de Bird utilise ce secret pour obtenir et renouveler les autorisations du brief.",
            "en": "Bird’s server uses this secret to obtain and renew access for the brief.",
        },
        where={
            "fr": "Copiez le secret du même client OAuth depuis Google Cloud. Conservez-le hors des conversations.",
            "en": "Copy the secret for the same OAuth client from Google Cloud. Keep it out of conversations.",
        },
        url="https://console.cloud.google.com/auth/clients",
        pattern=r"[A-Za-z0-9._~-]{16,256}",
        max_len=256,
    ),
    Spec(
        name="BIRD_GOOGLE_BRIEF",
        group="google",
        secret=False,
        label={"fr": "Services à publier dans Connecteurs", "en": "Services to publish in Connectors"},
        help={
            "fr": "Par défaut, ces services sont masqués. Chaque service publié nécessite son API Google et les deux identifiants ci-dessus.",
            "en": "These services are hidden by default. Each published service requires its Google API and both credentials above.",
        },
        where={
            "fr": "Chaque personne choisit ensuite de le connecter à son compte.",
            "en": "Each person then chooses whether to connect it to their account.",
        },
        url=None,
        pattern=r"off|calendar|gmail|both",
        max_len=8,
    ),
    Spec(
        name="BIRD_CATALOGUE_HF_TOKEN", group="catalogue", secret=True,
        label={"fr": "Jeton Hugging Face", "en": "Hugging Face token"},
        help={"fr": "Autorise les modèles du catalogue servis par Hugging Face Inference Providers.",
              "en": "Enables catalogue models served by Hugging Face Inference Providers."},
        where={"fr": "Dans Hugging Face, créez un jeton limité aux appels Inference Providers.",
               "en": "In Hugging Face, create a token scoped to Inference Providers calls."},
        url="https://huggingface.co/settings/tokens",
        pattern=r"[A-Za-z0-9._~-]{16,256}", max_len=256,
    ),
    Spec(
        name="BIRD_CATALOGUE_OVH_TOKEN", group="catalogue", secret=True,
        label={"fr": "Clé OVHcloud AI Endpoints", "en": "OVHcloud AI Endpoints key"},
        help={"fr": "Autorise les modèles du catalogue servis par OVHcloud AI Endpoints.",
              "en": "Enables catalogue models served by OVHcloud AI Endpoints."},
        where={"fr": "Dans votre projet Public Cloud, créez une clé pour AI Endpoints.",
               "en": "In your Public Cloud project, create an AI Endpoints key."},
        url="https://www.ovhcloud.com/en/public-cloud/ai-endpoints/",
        pattern=r"[A-Za-z0-9._~+/-]{16,2048}={0,2}", max_len=2048,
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


def _on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _rev_now(after: int = 0) -> int:
    """A revision: milliseconds since the epoch, always above ``after``."""
    return max(int(time.time() * 1000), int(after) + 1)


def _alert(action: str, name: str) -> None:
    """One audit line (same shape as birds/web/admin.py's): the setting's name only, never a value."""
    print(json.dumps({"event": "admin", "action": action, "via": None, "ok": False, "setting": name}), flush=True)


class Vault:
    """The sealed settings of this deployment, cached in memory. ``rpc(name, args)`` calls a Supabase function with
    the secret key (birds/web/accounts.py), or is None when the database is not configured."""

    def __init__(self, rpc: Callable[[str, dict], object] | None, ring: crypto.Keyring | None, *, ttl: float = TTL_S,
                 max_stale: float = MAX_STALE_S, clock: Callable[[], float] = time.monotonic):  # fmt: skip
        self.rpc, self.ring, self.ttl, self.max_stale, self.clock = rpc, ring, ttl, max_stale, clock
        self._lock = threading.Lock()  # one read of the database at a time; only the first read ever waits on it
        self._cache: dict[str, dict] = {}  # name -> {"value", "at", "rev", "unreadable", "reseal", "rolled_back"}
        self._loaded = -1e18  # the last good read
        self._next_try = -1e18
        self._tried = False
        self._seen: dict[str, int] = {}  # the highest revision this process has seen per name
        self._thread: threading.Thread | None = None
        self._alerted: set[tuple[str, str, object]] = set()  # one audit line per anomaly, not one per read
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
    def _open(self, name: str, row: dict) -> dict:
        entry = {"value": None, "at": row.get("updated_at"), "rev": None, "unreadable": True, "reseal": False,
                 "rolled_back": False}  # fmt: skip
        rev = row.get("rev")
        kid = str(row.get("key_id") or "")
        try:
            obj = crypto.open_(self.ring, kid, crypto.unb64(row.get("blob")), uid=UID, kind="setting", rid=name)  # type: ignore[arg-type]
        except (crypto.SealError, ValueError):
            return entry  # another key (BIRD_DATA_KEY changed), or a row not written by Bird
        value = obj.get("v") if isinstance(obj, dict) else None
        sealed_rev = obj.get("rev") if isinstance(obj, dict) else None
        if not (isinstance(value, str) and value and isinstance(sealed_rev, int) and sealed_rev == rev):
            self._once("vault_mismatch", name, rev)  # the sealed revision is not the row's: a blob moved by hand
            return entry
        if rev < self._seen.get(name, 0):
            self._once("vault_rolled_back", name, rev)  # an older value put back (a restored backup): never used
            return {**entry, "rolled_back": True}
        self._seen[name] = rev
        return {**entry, "value": value, "rev": rev, "unreadable": False, "reseal": kid != self.ring.active_id}  # type: ignore[union-attr]

    def _once(self, action: str, name: str, rev) -> None:
        if (action, name, rev) not in self._alerted:
            self._alerted.add((action, name, rev))
            _alert(action, name)

    def _load(self) -> None:
        got = self.rpc("bird_vault_list", {})  # type: ignore[misc]
        rows = got if isinstance(got, list) else []
        cache: dict[str, dict] = {}
        for row in rows:
            name = row.get("name") if isinstance(row, dict) else None
            if name in SPECS:
                cache[name] = self._open(name, row)
        self._cache = cache

    def _reload_locked(self) -> None:
        """One read of the database; the caller holds ``_lock``, released here."""
        try:
            self._tried = True
            try:
                self._load()
                self._loaded, self.last_error = self.clock(), None
            except Exception:  # noqa: BLE001 - the database away: the last values stay, the next try in RETRY_S
                self._next_try, self.last_error = self.clock() + RETRY_S, "unavailable"
        finally:
            self._lock.release()

    def _due(self, now: float) -> bool:
        return now - self._loaded >= self.ttl and now >= self._next_try

    def refresh(self, force: bool = False) -> None:
        """Read the database again when the cache is due (or ``force``). ``force`` (after a write, in a worker
        thread) waits for its own read; otherwise a due cache is read again by ONE background thread and the caller
        goes on with what is cached. The very first read of the process waits too, except on the event loop."""
        if not self.available:
            return
        if not force and not self._due(self.clock()):
            return
        on_loop = _on_event_loop()
        if (force or not self._tried) and not on_loop:
            if self._lock.acquire(timeout=RPC_TIMEOUT_S + 1):
                if force or not self._tried or self._due(self.clock()):
                    self._reload_locked()
                else:
                    self._lock.release()  # another thread has just read it
            return
        if self._lock.acquire(blocking=False):  # never wait: someone else is reading already
            if not force and not self._due(self.clock()):
                self._lock.release()
                return
            self._thread = threading.Thread(target=self._reload_locked, name="bird-vault-refresh", daemon=True)
            self._thread.start()

    def join(self, timeout: float | None = None) -> None:
        """Wait for a background read (tests)."""
        t = self._thread
        if t is not None:
            t.join(timeout)

    def _fresh(self) -> dict[str, dict]:
        """The cache, or nothing when the last good read is older than ``max_stale`` (fail closed)."""
        if self.clock() - self._loaded > self.max_stale:
            return {}
        return self._cache

    def entries(self) -> dict[str, dict]:
        self.refresh()
        return dict(self._fresh())

    def get(self, name: str) -> str | None:
        if name not in SPECS or not self.available:
            return None
        self.refresh()
        entry = self._fresh().get(name)
        return entry["value"] if entry else None

    # --- writing (the console, and the rekey script)
    def _need(self) -> None:
        if self.reason:
            raise VaultError(self.reason)

    def put(self, name: str, value: str, *, expect: int | None = None) -> None:
        """Seal and store ``value`` with a new revision. ``expect``: the row's current revision must be this one
        (the rekey script's compare-and-swap; ``VaultError("changed")`` otherwise)."""
        self._need()
        if name not in SPECS:
            raise VaultError("unknown")
        known = max(self._seen.get(name, 0), (self._cache.get(name) or {}).get("rev") or 0)
        for _ in range(2):  # a revision below the database's high-water mark (another instance's clock): once more
            rev = _rev_now(known)
            kid, blob = crypto.seal(self.ring, {"v": value, "rev": rev}, uid=UID, kind="setting", rid=name)  # type: ignore[arg-type]
            args = {"n": name, "kid": kid, "b64": crypto.b64(blob), "r": rev}
            if expect is not None:
                args["expect"] = expect
            try:
                got = self.rpc("bird_vault_put", args)  # type: ignore[misc]
            except Exception:  # noqa: BLE001 - never the value in an error
                raise VaultError("unavailable") from None
            if isinstance(got, dict) and got.get("ok") is True:
                self._seen[name] = max(self._seen.get(name, 0), rev)
                break
            reason = got.get("reason") if isinstance(got, dict) else None
            if reason == "changed":
                raise VaultError("changed")
            if reason != "stale":
                raise VaultError("unavailable")
            known = rev + 3_600_000  # the high-water mark is ahead of this clock: jump an hour past it
        else:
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

    def reseal_all(self) -> dict:
        """Seal again, with the active key, every value sealed with another one (the rekey script, docs/SYNC.md §
        Rotation). ``left``: the values still not on the active key (an unreadable one must be pasted again)."""
        self._need()
        try:
            rows = self.rpc("bird_vault_list", {})  # type: ignore[misc]
        except Exception:  # noqa: BLE001
            raise VaultError("unavailable") from None
        done = left = changed = 0
        for row in rows if isinstance(rows, list) else []:
            name = row.get("name") if isinstance(row, dict) else None
            if name not in SPECS or row.get("key_id") == self.ring.active_id:  # type: ignore[union-attr]
                continue
            entry = self._open(name, row)
            if entry["value"] is None:
                left += 1
                continue
            try:
                self.put(name, entry["value"], expect=entry["rev"])
                done += 1
            except VaultError as e:
                if e.code != "changed":
                    raise
                changed += 1  # the owner wrote meanwhile: already sealed with the active key
        return {"resealed": done, "changed": changed, "left": left}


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


ADVICE = frozenset({"id_format", "callback_https"})  # checks shown as a warning, never a failure
GITHUB_ID_FORMATS = re.compile(r"(?:Iv1\.[0-9a-f]{16}|(?:Iv|Ov)23[A-Za-z0-9]{16}|[0-9a-f]{20})")


def check_group(group: str, base_url: str) -> dict:
    """The checks of a group, run here without any call out (nothing is sent anywhere, the secret least of all)."""
    if group == "google":
        from .studio.personal_google import callback_url

        callback = callback_url(os.getenv("BIRD_PUBLIC_URL", ""))
        checks = [
            {"id": check, "ok": clean(SPECS[name], setting(name)) is not None}
            for check, name in (("google_id", "BIRD_GOOGLE_CLIENT_ID"), ("google_secret", "BIRD_GOOGLE_CLIENT_SECRET"))
        ]
        checks.append({"id": "google_callback", "ok": callback is not None})
        return {"ok": all(c["ok"] for c in checks), "group": group, "checks": checks, "callback": callback,
                "local_only": True}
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
    # behind a proxy, the request's own address may be the internal http:// one: BIRD_PUBLIC_URL fixes it
    checks.append({"id": "callback_https", "ok": callback.startswith("https://")})
    # the format and https checks are advice (GitHub may change its ids; a local test runs in http): the sign-in works
    # with an id set, a secret set, a URL
    ok = all(c["ok"] for c in checks if c["id"] not in ADVICE)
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
            # a secret from the environment never leaves the server, not even its last characters
            "source": src, "hint": ("••••" if spec.secret else env) if env is not None else hint(spec, stored),
            "stored": bool(entry), "set_at": entry.get("at"), "unreadable": bool(entry.get("unreadable")),
            "reseal": bool(entry.get("reseal")), "rolled_back": bool(entry.get("rolled_back")),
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

    def step_up(p: dict) -> None:
        """A sealed setting steers every person's sign-in (the GitHub app they authorize): changing one wants more
        than a live session. With the account door on, the owner's account (checked again on every request); through
        the code, the code typed within ``STEP_UP_S`` (the console asks for it again, POST /api/admin/session)."""
        if adm.by_account and p.get("via") != "account":
            raise api_error(403, "account_door", "sign in with the owner's account to change a sealed setting")
        if p.get("via") == "code" and time.time() - float(p.get("t0") or 0) > STEP_UP_S:
            raise api_error(403, "reauth", "type the admin code again to change a sealed setting")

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
        step_up(p)
        limited(request)
        value = clean(spec, body.value)
        if value is None:
            audit("vault_set", p["via"], False, setting=name)
            raise api_error(422, "bad_value", "this value does not have the expected form")
        v = current()
        try:
            if v is None:
                raise VaultError("no_database")
            before = v.entries().get(name)
            v.put(name, value)
        except VaultError as e:
            audit("vault_set", p["via"], False, setting=name)
            raise fail(e) from None
        # a public value (the client id) is written old -> new, so an app swap can be seen and alerted on
        public = None if spec.secret else {"from": (before or {}).get("value"), "to": value}
        del value  # nothing here keeps the value past this point
        audit("vault_replace" if before else "vault_set", p["via"], True, setting=name, public=public)
        return {"ok": True, "setting": view_of(name)}

    @app.post("/api/admin/vault/{name}/delete", include_in_schema=False)
    def admin_vault_delete(name: str, request: Request) -> dict:
        p = adm.gate(request, write=True)
        spec_of(name)
        step_up(p)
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
