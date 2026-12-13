"""connect_mcp: add, remove or list the person's MCP connectors from the chat, shown as a card (docs/MCP.md).

The router (or the model natively) decides THAT the person wants a connector and which one; this tool only looks it
up and draws the card. **Nothing is connected here**: the card offers « Connecter », and only the person's click
reaches the server (``/api/connectors/connect``, a token signed by Bird names the exact address shown). The card
comes from this tool's result, never from the model's text.

Where a connector is looked up, in order:

1. **Bird's checked catalogue** (``birds/web/studio/connectors.json``: every entry observed with Bird's own client);
2. **the official MCP registry** (``registry.modelcontextprotocol.io``, read on the server through the open-data
   egress path: fixed host, guard, cache of a day): remote servers only (Streamable HTTP, https), published and
   active; marked « registre officiel, non vérifié par Bird »;
3. **an address the person wrote** (``https://…``): checked against the egress rules before the card is drawn (a
   private or local network is refused in words, no connection is made); marked « adresse donnée ».

``remove`` and ``list`` read the person's own connectors (``ctx.connectors``, sent with the turn: label and host,
never a secret).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

from birds.harness.connector_intents import public_docs_name

from .opendata import http

REGISTRY = "https://registry.modelcontextprotocol.io/v0/servers"
MAX_CANDIDATES = 3
ACTIONS = ("add", "remove", "list")
_URL = re.compile(r"\bhttps?://[^\s<>\"'`]{3,300}", re.I)
_WORD = re.compile(r"[a-z0-9]+")


def connector_id(url: str) -> str:
    """The same address is the same connector (connecting it again replaces the old one)."""
    return "c-" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def _fold(text: str) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(_WORD.findall(s))


def _t(lang: str, fr: str, en: str) -> str:
    return en if lang == "en" else fr


def url_in(text: str) -> str:
    """The first web address in the person's words, without trailing punctuation, or ''."""
    m = _URL.search(str(text or ""))
    return m.group(0).rstrip(".,;:!?)»]") if m else ""


def _policy():
    import os

    from birds.web.studio import mcp

    return mcp.Policy(dev_origin=mcp.dev_origin(os.environ.get("BIRD_STUDIO_DEV_MCP")))


def _host(url: str) -> str:
    return http.host_of(url)


GENERIC_SENDS = {
    "fr": "ce que Bird transmet aux outils de ce connecteur quand vous les utilisez (vos mots de recherche, le contenu "
    "à créer), depuis le serveur de Bird",
    "en": "what Bird passes to this connector's tools when you use them (your search words, the content to create), "
    "from Bird's server",
}


# ---------------------------------------------------------------- Bird's checked catalogue


def _catalogue(*, linked_docs: bool = False) -> list[dict]:
    try:
        from birds.web.studio import connectors as catalogue
    except ImportError:  # the harness alone (no web package): the registry and addresses only
        return []
    try:
        # A previously connected public guide can still be removed by its exact
        # URL-derived id after it leaves the allowlist. Never offer it for addition.
        if linked_docs:
            return catalogue.load()
        shown, only = catalogue.setting()
        if not shown:
            return []
        return [e for e in catalogue.load() if only is None or e["id"] in only]
    except Exception:  # noqa: BLE001 - an invalid catalogue is an empty one, never a crash of the turn
        return []


def _from_catalogue(e: dict, lang: str) -> dict:
    from birds.harness.mcp_github import GITHUB_MCP

    v = e["verified"]
    # The chat and project picker use the dedicated GitHub app, not the Studio's static server setup.
    github = e["url"] == GITHUB_MCP
    auth = "oauth" if github else e["auth"]["kind"]
    return {
        "name": e["name"],
        "publisher": e["publisher"],
        "monogram": e["monogram"],
        "url": e["url"],
        "host": _host(e["url"]),
        "auth": auth,
        **({"header": e["auth"]["header"]} if e["auth"].get("header") else {}),
        **({"token_url": e["auth"]["token_url"], "token_note": e["auth"]["token_note"][lang]}
           if not github and e["auth"].get("token_url") else {}),  # fmt: skip
        "optional_token": bool(e["auth"].get("optional_token")),
        "description": e["description"][lang],
        "sends": (e.get("sends") or {}).get(lang) or GENERIC_SENDS[lang],
        "source": "bird",
        "verified": v["date"],
        "tools": v["tools"],
        "read_only": v["read_only"],
        "registry": e.get("registry") or "",
        "docs": e.get("docs_url") or "",
        "catalogue_id": e["id"],
    }


def _score(query: str, *names: str) -> int:
    """How well a name matches what the person said: the whole name (3), all its words (2), one word (1)."""
    q = _fold(query)
    if not q:
        return 0
    best = 0
    for n in names:
        f = _fold(n)
        if not f:
            continue
        if f == q or q == f.replace(" ", ""):
            best = max(best, 3)
        elif q in f.split() or f in q.split() or (len(q) >= 4 and q in f):
            best = max(best, 2)
        elif set(q.split()) & set(f.split()) - {"mcp", "server", "serveur", "the", "le", "la"}:
            best = max(best, 1)
    return best


# ---------------------------------------------------------------- the official registry


def _publisher(name: str) -> str:
    """« com.notion/mcp » → « notion.com », « io.github.upstash/context7 » → « github.com/upstash »: the namespace
    the registry verified (a reversed domain, or a GitHub account)."""
    ns = (name or "").split("/", 1)[0]
    parts = [p for p in ns.split(".") if p]
    if len(parts) >= 3 and parts[0] == "io" and parts[1] == "github":
        return "github.com/" + ".".join(parts[2:])
    return ".".join(reversed(parts))[:60]


def _remote(srv: dict) -> tuple[str, str, str] | None:
    """(url, auth kind, header) of a server's Streamable HTTP remote on https, without a template, or None."""
    for r in srv.get("remotes") or []:
        if not isinstance(r, dict) or r.get("type") != "streamable-http":
            continue
        u = str(r.get("url") or "")
        if not u.startswith("https://") or "{" in u or len(u) > 300:
            continue
        kind, header = "unknown", ""
        for h in r.get("headers") or []:
            if not isinstance(h, dict) or not (h.get("isSecret") or h.get("isRequired")):
                continue
            name = str(h.get("name") or "")
            if name.lower() == "authorization":
                kind = "bearer"
            elif re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,39}", name):
                kind, header = "header", name
            break
        return u, kind, header
    return None


def _from_registry(item: dict, lang: str) -> dict | None:
    srv = item.get("server") if isinstance(item, dict) else None
    if not isinstance(srv, dict):
        return None
    meta = ((item.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {})
    if meta.get("status", "active") != "active":
        return None
    got = _remote(srv)
    if got is None:
        return None
    url, kind, header = got
    name = str(srv.get("name") or "")
    title = http.clean(srv.get("title") or name.split("/")[-1] or _host(url), 40)
    repo = srv.get("repository") if isinstance(srv.get("repository"), dict) else {}
    return {
        "name": title,
        "publisher": _publisher(name),
        "monogram": "".join(w[:1] for w in title.split()[:2]).upper()[:2] or "M",
        "url": url,
        "host": _host(url),
        "auth": kind,
        **({"header": header} if header else {}),
        "description": http.clean(srv.get("description"), 160),
        "sends": GENERIC_SENDS[lang],
        "source": "registry",
        "registry": name[:120],
        "repo": http.link(repo.get("url"))[:200],
        "docs": http.link(srv.get("websiteUrl"))[:200],
    }


def search_registry(ctx, query: str, lang: str) -> list[dict] | None:
    """Remote servers of the official registry matching ``query``, best first; None when it cannot be read."""
    q = " ".join(str(query or "").split())[:60]
    if len(q) < 2 or getattr(ctx, "http", None) is None and getattr(ctx, "recorded", None) is None:
        return []
    try:
        data = http.get(ctx, http.url(REGISTRY, {"search": q, "version": "latest", "limit": 30}))
    except Exception:  # noqa: BLE001 - the registry is down or refused: Bird's catalogue and addresses still answer
        return None
    out = []
    for item in (data or {}).get("servers") or [] if isinstance(data, dict) else []:
        c = _from_registry(item, lang)
        if c is None:
            continue
        # the namespace names the publisher the registry verified: « com.notion » for « notion » first
        c["_score"] = _score(q, c["name"], c["registry"].split("/")[-1]) * 2 + _score(q, c["publisher"].split(".")[0])
        if c["_score"] > 0:
            out.append(c)
    out.sort(key=lambda c: -c["_score"])
    for c in out:
        c.pop("_score", None)
    return out


# ---------------------------------------------------------------- an address the person wrote


def from_address(url: str, lang: str) -> dict:
    """A candidate from a pasted address, checked against the egress rules (no connection is made)."""
    from birds.web.studio import mcp

    policy = _policy()
    try:
        clean = mcp.normalize_url(url, policy)
        probe = mcp.McpClient.__new__(mcp.McpClient)
        probe.policy = policy
        probe._check(clean)  # https, 443, every address public (or the operator's development origin)
    except mcp.McpError as e:
        return {"refused": True, "code": mcp.public_code(e.code), "why": mcp.message(e.code, lang),
                "host": _host(url)[:80], "url": ""}  # fmt: skip
    host = _host(clean)
    return {
        "name": host[:40],
        "publisher": host[:60],
        "monogram": (host.split(".")[-2] if host.count(".") else host)[:2].upper() or "M",
        "url": clean,
        "host": host,
        "auth": "unknown",
        "description": _t(lang, "Serveur MCP à l'adresse que vous avez donnée.", "MCP server at the address you gave."),
        "sends": GENERIC_SENDS[lang],
        "source": "address",
    }


# ---------------------------------------------------------------- the tool


def _mine(ctx) -> list[dict]:
    out = []
    for c in getattr(ctx, "connectors", None) or []:
        if isinstance(c, dict) and isinstance(c.get("id"), str) and isinstance(c.get("label"), str):
            out.append({"id": c["id"][:64], "label": c["label"][:40], "host": str(c.get("host") or "")[:80],
                        "auth": str(c.get("auth") or "none")[:10]})  # fmt: skip
    return out


def _asks(mode: str, name: str, lang: str) -> list[str]:
    if mode == "add" and name:
        return [_t(lang, "Mes connecteurs", "My connectors"),
                _t(lang, f"Que peut faire {name} ?", f"What can {name} do?")]  # fmt: skip
    if mode in ("remove", "list"):
        return [_t(lang, "Ajoute un connecteur", "Add a connector")]
    return [_t(lang, "Ajoute le connecteur Context7", "Add the Context7 connector"),
            _t(lang, "Mes connecteurs", "My connectors")]  # fmt: skip


def connect_mcp(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    action = str(args.get("action") or "add")
    if action not in ACTIONS:
        action = "add"
    request = " ".join(str(getattr(ctx, "request", "") or "").split())
    name = " ".join(str(args.get("name") or "").split())[:120]
    address = url_in(name) or url_in(request)
    docs = "" if address or action == "list" else public_docs_name(request) or public_docs_name(name)
    name = docs or name
    mine = _mine(ctx)
    w: dict = {"type": "connector", "mode": action, "query": (address or name)[:120], "mine": mine}
    if action in ("remove", "list"):
        if action == "remove":
            # A host may serve several distinct connectors, e.g. Wix and Wixel.
            ids = {connector_id(e["url"]) for e in _catalogue(linked_docs=bool(docs))
                   if _score(name, e["name"], e["id"]) == 3}
            hits = [c for c in mine if c["id"] in ids]
            if docs:
                # The UI otherwise offers all linked accounts when there is no match.
                w["mine"] = hits
            elif not hits:
                hits = [c for c in mine if _score(name, c["label"]) >= (3 if ids else 2)]
            if not docs and not hits and not ids:
                hits = [c for c in mine if _score(name, c["host"].split(".")[-2] if "." in c["host"] else c["host"]) >= 2]
            w["match"] = hits if len(hits) == 1 else []
        w["asks"] = _asks(action, name, lang)
        ctx.step_info = {"widget": w, "action": action}
        return _result(w, lang)
    found: list[dict] = []
    if address:
        found.append(from_address(address, lang))
    else:
        # A product name takes precedence over another product from the same publisher.
        cat = [(max(_score(name, e["name"], e["id"]), min(2, _score(name, e["publisher"]))), e) for e in _catalogue()]
        # An exact product is enough. Never pair "Notion Docs" with access to private Notion pages.
        threshold = 3 if docs or any(s == 3 for s, _ in cat) else 2
        cat = [(s, e) for s, e in cat if s >= threshold]
        cat.sort(key=lambda x: -x[0])
        found += [_from_catalogue(e, lang) for _, e in cat[:2]]
        if docs and not found:
            w["docs_unavailable"] = True
        elif name and not any(s == 3 or _score(name, e["publisher"]) == 3 for s, e in cat):
            hosts = {c["host"] for c in found}
            got = search_registry(ctx, name, lang)
            if got is None:
                w["registry_down"] = True  # said on the card and to the model: never « nothing exists »
            found += [c for c in got or [] if c["host"] not in hosts][: MAX_CANDIDATES - len(found)]
        if not name:  # « ajoute un connecteur »: the checked catalogue, as suggestions
            found = [_from_catalogue(e, lang) for e in _catalogue() if e["status"] == "available"][:MAX_CANDIDATES]
            w["suggest"] = True
    linked = {c["id"] for c in mine}
    for c in found:
        if c.get("url") and connector_id(c["url"]) in linked:
            c["linked"] = True  # already one of the person's connectors: the card says so, no second « Connecter »
    w["candidates"] = found[:MAX_CANDIDATES]
    w["asks"] = _asks("add", found[0]["name"] if found and not found[0].get("refused") else "", lang)
    ctx.step_info = {"widget": w, "action": action, "found": len(w["candidates"])}
    if found and found[0].get("source") == "registry":
        http.cite(ctx, "https://registry.modelcontextprotocol.io")
    return _result(w, lang)


def _result(w: dict, lang: str) -> str:
    """What the model reads: the card is shown, the person decides; never « it is connected »."""
    fr = lang != "en"
    mode = w["mode"]
    if mode == "list":
        names = ", ".join(c["label"] for c in w["mine"]) or ("aucun" if fr else "none")
        return (f"Carte « Mes connecteurs » affichée sous ta réponse : {names}. Présente-la en une phrase ; la personne "
                "peut en retirer un sur la carte ou dans Réglages › Connecteurs." if fr else
                f"« My connectors » card shown under your answer: {names}. Present it in one sentence; the person can "
                "remove one on the card or in Settings › Connectors.")  # fmt: skip
    if mode == "remove":
        if not w.get("match"):
            if not w["mine"]:
                return _t(lang, "Aucun connecteur correspondant à retirer.", "No matching connector to remove.")
            return ("Aucun connecteur de la personne ne correspond : la carte montre ceux qu'elle a. Dis-le en une "
                    "phrase." if fr else "None of the person's connectors matches: the card shows the ones they "
                    "have. Say so in one sentence.")  # fmt: skip
        label = w["match"][0]["label"]
        return (f"Carte affichée : « Retirer {label} ». Rien n'est retiré tant que la personne n'a pas cliqué ; dis-lui "
                "en une phrase de confirmer sur la carte." if fr else f"Card shown: « Remove {label} ». Nothing is "
                "removed until the person clicks; tell them in one sentence to confirm on the card.")  # fmt: skip
    cands = w.get("candidates") or []
    if not cands:
        if w.get("docs_unavailable"):
            return _t(lang, "Cette documentation publique est indisponible dans le catalogue. Rien n'est connecté.",
                      "This public documentation is unavailable in the catalogue. Nothing is connected.")
        if w.get("registry_down"):
            status = ("Le registre MCP officiel ne répond pas et le catalogue vérifié de Bird n'a pas ce nom. "
                      "Propose de réessayer." if fr else
                      "The official MCP registry is unavailable and Bird's checked catalogue has no such name. "
                      "Suggest trying again.")  # fmt: skip
        else:
            status = ("Aucun connecteur MCP trouvé pour ce nom dans le catalogue vérifié de Bird ou le registre MCP "
                      "officiel." if fr else
                      "No MCP connector found for this name in Bird's checked catalogue or the official MCP registry.")  # fmt: skip
        return (f"{status} Demande à la personne l'adresse https officielle du serveur si elle la connaît. "
                "N'invente ni adresse ni outil et ne dis pas que le serveur est connecté." if fr else
                f"{status} Ask the user for the server's official HTTPS address if they know it. "
                "Do not invent an address or tools, or say the server is connected.")  # fmt: skip
    first = cands[0]
    if first.get("refused"):
        return (f"Adresse refusée par la garde de sortie de Bird ({first['why']}). Aucune connexion n'a été faite. "
                "Explique-le en une phrase." if fr else f"Address refused by Bird's egress guard ({first['why']}). No "
                "connection was made. Explain it in one sentence.")  # fmt: skip
    names = "; ".join(f"{c['name']} ({c['host']}, {c['source']})" for c in cands)
    return (f"Carte de connecteur affichée sous ta réponse : {names}. RIEN N'EST CONNECTÉ : la personne doit cliquer "
            "« Connecter » sur la carte (puis donner un jeton ou autoriser l'accès chez l'éditeur). Présente la carte "
            "en une ou deux phrases, sans dire que c'est connecté, sans inventer d'outils." if fr else
            f"Connector card shown under your answer: {names}. NOTHING IS CONNECTED: the person must click « Connect » "
            "on the card (then give a token or authorize access at the publisher). Present the card in one or two "
            "sentences, without saying it is connected, without inventing tools.")  # fmt: skip

