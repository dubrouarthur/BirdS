"""Public web tools and sources for one isolated Atelier turn."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from birds.harness import guard

# These are opt-ins, not topic routing. Never obtain a permission or a URL from a project,
# an earlier turn, a system instruction or the browser's persisted source preferences.
_ASK_WEB = re.compile(
    r"^(?:please |merci de |peux-tu |pourrais-tu |tu peux |can you |could you )?"
    r"(?:(?:(?:re)?cherche(?:r|z)?|(?:faire|fais) une recherche|consult(?:e|er)|v[ée]rifi(?:e|er)) "
    r"(?:en ligne|sur (?:le web|internet))|(?:(?:faire|fais) une )?recherche web|"
    r"(?:utilise|utiliser|consulte|consulter) (?:le web|internet)|search (?:the web|online|the internet)|"
    r"use the web|look up online)\b", re.I
)
_NO_WEB = re.compile(
    r"\b(?:hors ligne|offline|sans (?:le )?(?:web|internet|recherche|accès)|ne (?:cherche|consulte|va|fais) "
    r"(?:pas|rien)|no (?:web|internet|search)|do not|don['’]t)\b", re.I
)


def web_access(request, offered: set[str]) -> tuple[str, set[str]]:
    messages = getattr(request, "messages", None) or []
    last = messages[-1] if messages and isinstance(messages[-1], dict) else {}
    words = last.get("content") if last.get("role") == "user" else None
    if not isinstance(words, str) or not words.strip() or _NO_WEB.search(words):
        return "", set()
    words = " ".join(words.split())
    tools = set()
    if getattr(request, "redo", None) == "web" or _ASK_WEB.match(words):
        tools.update(("web_search", "read_page"))
    elif re.search(r"https?://[^\s]+", words, re.I):
        tools.add("read_page")
    return words, tools & offered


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


def read_sources(db, record) -> list[str]:
    """Only sources retained by Bird's tools, before the MCP session is closed. Never parse model output."""
    try:
        row, _, revoked = db.load_session(record["tid"])
        if revoked or any(row[k] != record[k] for k in ("tid", "turn", "owner", "cid")):
            return []
        urls = []
        for url in row["state"]["sources"]:
            # Keep source numbering intact. Never renumber a later reference after filtering an address.
            if not publishable_source(url):
                break
            urls.append(url)
        return urls
    except Exception:  # an unavailable source list cannot turn a completed project into a failed run
        return []
