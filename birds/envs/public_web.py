"""Project owner's public documentation policy. Never gives a VM network access."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from birds.harness import guard

from . import model

MAX_HOSTS = 8
KEY = "atelier_public_web"


def enabled() -> bool:
    """Emergency switch, checked on grant and on every MCP call. No implicit grant when enabled."""
    return os.getenv("BIRD_ATELIER_PUBLIC_WEB", "1").strip().lower() in {"1", "yes", "on", "true"}


@dataclass(frozen=True)
class Policy:
    mode: str = "ask"
    hosts: tuple[str, ...] = ()

    def public(self):
        return {"mode": self.mode, "hosts": list(self.hosts), "max_hosts": MAX_HOSTS}

    def permits(self, url) -> bool:
        if self.mode == "off" or not publishable_source(url):
            return False
        if self.mode == "ask":
            return True
        parts = urlsplit(url)
        # Compare the entire authority. No implicit subdomains, trailing dot, alternate port or userinfo.
        authority = parts.netloc.lower().removesuffix(":443")
        return parts.scheme == "https" and authority in self.hosts


def validate(mode, hosts) -> Policy:
    if mode not in ("ask", "off", "hosts") or not isinstance(hosts, list) or len(hosts) > MAX_HOSTS:
        raise ValueError("invalid policy")
    if (mode == "hosts") != bool(hosts):
        raise ValueError("unexpected hosts")
    return Policy(mode, tuple(dict.fromkeys(model.clean_host(h) for h in hosts)))


def load(meta) -> Policy:
    """Read from private project metadata or the sealed server-side turn. Invalid records fail closed."""
    if not enabled() or not isinstance(meta, dict):
        return Policy("off")
    if KEY not in meta:
        return Policy()
    value = meta[KEY]
    if isinstance(value, dict):
        try:
            return validate(value.get("mode"), value.get("hosts"))
        except ValueError:
            pass
    return Policy("off")


# A source card is also an outbound link. Never expose a signed download, an OAuth redirect or
# a sharing credential. Values may be short or numeric, so secret detection on the value alone is not enough.
_PRIVATE_FIELDS = {
    "sig", "signature", "xamzsignature", "xgoogsignature", "xamzcredential", "xgoogcredential",
    "xamzsecuritytoken", "awsaccesskeyid", "googleaccessid", "keypairid", "signedurl",
    "token", "accesstoken", "idtoken", "refreshtoken", "oauthtoken", "auth", "authorization", "jwt",
    "apikey", "xapikey", "key", "accesskey", "authkey", "secret", "clientsecret", "password", "code",
    "xsignature", "oauthsignature", "hmac", "sas", "sastoken", "xaccesstoken",
}


def publishable_source(url: str) -> bool:
    if not isinstance(url, str) or not re.fullmatch(r"https?://[^\s\\]{1,2040}", url):
        return False
    try:
        parts = urlsplit(url)
        if not parts.hostname or parts.username is not None:
            return False
    except ValueError:
        return False
    # Inspect the query and fragment, including encoded keys and a nested redirect URL. Never rewrite a
    # link (dropping a signature might turn it into a different or unusable resource).
    for _ in range(4):
        if guard.redact(url) != url or re.search(r"[\x00-\x1f\x7f]", url):
            return False
        for field in re.split(r"[?#&;]", url)[1:]:
            name, sep, _value = field.partition("=")
            if sep and re.sub(r"[+\s_.-]", "", name.lstrip("/").casefold()) in _PRIVATE_FIELDS:
                return False
        decoded = unquote(url)
        if decoded == url:
            return True
        url = decoded
    return False
