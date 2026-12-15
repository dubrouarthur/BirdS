"""Private, project-scoped HTTP credentials. Never put a credential in the VM or in a prompt."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from urllib.parse import urlsplit

from birds.canvas.gitrepo import GitError
from birds.envs import model, public_web
from birds.workshop import project_env
from birds.workshop.policy import PROJECT_PACKAGES, project_policy, secret_looking

from .workspace import crypto

KEY = "atelier_http"
_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_ENDPOINT = re.compile(r"https://[a-z0-9.-]+(?:/[a-zA-Z0-9_.~-]+)*/?")
_VALUE = re.compile(r"[!-~]{1,1500}")


def _valid(url):
    if not isinstance(url, str) or len(url) > 400 or not _ENDPOINT.fullmatch(url):
        return False
    try:
        parts = urlsplit(url)
        model.clean_host(parts.netloc)
        return (not any(part in (".", "..") or secret_looking(part) for part in parts.path.split("/"))
                and public_web.publishable_source(url, automatic=True))
    except ValueError:
        return False


def _rid(token, name, url, auth):
    return "http-v1:" + hashlib.sha256(json.dumps([token, name, url, auth]).encode()).hexdigest()


def changes(meta, patch, token, owner):
    if not isinstance(patch, dict) or len(patch) > 16:
        raise ValueError("invalid_secret")
    ring = crypto.Keyring.from_env()
    updated = dict(meta.get(KEY, {}))
    for name, row in patch.items():
        if not _NAME.fullmatch(name):
            raise ValueError("invalid_secret")
        if row is None:
            updated.pop(name, None)
            continue
        if not ring:
            raise ValueError("secret_storage")
        if not isinstance(row, dict) or set(row) != {"url", "auth", "value"}:
            raise ValueError("invalid_secret")
        url, auth, value = row["url"], row["auth"], row["value"]
        if (not _valid(url) or auth not in ("bearer", "x-api-key")
                or not isinstance(value, str) or not _VALUE.fullmatch(value) or value in url or value == name):
            raise ValueError("invalid_secret")
        kid, box = crypto.seal(ring, value, uid=owner, kind="setting", rid=_rid(token, name, url, auth))
        updated[name] = {"url": url, "auth": auth, "kid": kid, "box": crypto.b64(box)}
    if len(updated) > 8 or len({row["url"] for row in updated.values()}) != len(updated):
        raise ValueError("invalid_secret")
    return updated


def view(meta, key):
    """Opaque optimistic concurrency tag. The client only receives the names of variables and HTTP destinations."""
    current = [meta.get(k) for k in (KEY, project_env.KEY, PROJECT_PACKAGES, public_web.KEY)]
    digest = hmac.new(key, b"cloud-settings-v1:" + json.dumps(current, sort_keys=True).encode(), "sha256").hexdigest()
    runtime = project_env.runtime(meta)
    entries = [{"name": name, "url": row["url"], "auth": row["auth"]}
               for name, row in sorted(meta.get(KEY, {}).items())]
    data = {"revision": digest, "ports": list(runtime.ports), "variables": sorted(runtime.variables),
            "setup": runtime.setup, "instructions": runtime.instructions,
            "secrets": entries, "secret_storage": crypto.Keyring.from_env() is not None,
            "package_access": project_policy(meta).packages}
    if public_web.enabled():
        data["public_web"] = public_web.load(meta).public()
    return data


def resolve(projects, token, owner, url):
    """Resolve just before a consented, pinned GET. Missing key, stale storage or revocation always denies."""
    if not owner or not owner.startswith("user:") or not token or not _valid(url) or not public_web.enabled():
        return None
    try:
        if hasattr(projects, "published_settings"):
            meta = projects.published_settings(token, owner)
        else:
            projects.open(token)
            meta = projects.meta(token)
        if not meta or meta.get("owner") != owner or not public_web.load(meta).permits(url):
            return None
        matches = [(k, row) for k, row in meta.get(KEY, {}).items() if row["url"] == url]
        ring = crypto.Keyring.from_env()
        if len(matches) != 1 or not ring:
            return None
        name, row = matches[0]
        auth = row["auth"]
        if not _NAME.fullmatch(name) or auth not in ("bearer", "x-api-key"):
            return None
        value = crypto.open_(ring, row["kid"], crypto.unb64(row["box"]), uid=owner, kind="setting",
                             rid=_rid(token, name, url, auth))
        if not isinstance(value, str) or not _VALUE.fullmatch(value):
            return None
        return ("Authorization", "Bearer " + value) if auth == "bearer" else ("X-API-Key", value)
    except (GitError, ValueError, TypeError, KeyError, OSError, AttributeError):
        return None
