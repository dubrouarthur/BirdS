"""Harvest the connector library of Bird AI Studio from authoritative sources, check every address, write the catalogue.

Sources (docs/MCP.md, docs/measures/connectors-harvest-2026-12-11.md):

1. the official MCP registry, https://registry.modelcontextprotocol.io/v0/servers (every page, by cursor): a server is a
   candidate when it is active, in its latest version, and offers a remote of type ``streamable-http`` or ``sse`` on
   an https address with a domain name (no IP, no port other than 443, no ``{template}``). Its namespace must prove
   who published it: a reverse-DNS namespace (``com.notion``) is verified by the registry against the domain, so the
   remote host must sit under that domain; an ``io.github.<org>`` namespace is verified against the GitHub
   organisation. Anything else (personal accounts, hosting sub-domains such as ``*.vercel.app``) is dropped.
2. official vendor endpoints absent from the registry, each confirmed on the vendor's own documentation page (kept
   in ``scripts/connectors_curation.json`` → ``vendor_docs`` with that page as ``docs_url``). Never a guessed URL.

Then a human review (``connectors_curation.json`` → ``registry``) picks the servers of known publishers, gives each
our own short French and English description, a name, a publisher and a category. Registry text is never copied
into the catalogue: it is untrusted data, used only to find candidates.

Every kept address is checked with a real MCP handshake (``initialize``, then ``tools/list`` when the server lets an
anonymous client in). A 401 with ``WWW-Authenticate`` or an OAuth protected-resource document counts as « reachable,
needs sign-in ». A host refused by the local egress proxy is **unverified**, never « dead »: the entry stays « soon ».

    .venv/bin/python -I scripts/connectors_harvest.py fetch            # download the registry (cached in out/)
    .venv/bin/python -I scripts/connectors_harvest.py probe            # handshake every kept address
    .venv/bin/python -I scripts/connectors_harvest.py write            # connectors.json + the harvest report
    .venv/bin/python -I scripts/connectors_harvest.py all --date 2026-12-11

Rerunnable: ``fetch`` refreshes the cache, ``probe`` refreshes the observations, ``write`` is pure (same inputs, same
file). The catalogue is validated by ``birds/web/studio/connectors.py`` before it is written.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from birds.web.studio import connectors, mcp  # noqa: E402

REGISTRY = "https://registry.modelcontextprotocol.io/v0/servers"
CURATION = ROOT / "scripts" / "connectors_curation.json"
CACHE = ROOT / "out" / "connectors-harvest"
REPORT = ROOT / "docs" / "measures"
TRANSPORTS = ("streamable-http", "sse")
PROTOCOL = "2025-06-18"
CLIENT = {"name": "bird-catalogue-check", "version": "1"}
OFFICIAL = "io.modelcontextprotocol.registry/official"
# hosting platforms: a sub-domain there proves nothing about who runs the server
HOSTING = ("vercel.app", "netlify.app", "workers.dev", "pages.dev", "onrender.com", "railway.app", "fly.dev",
           "herokuapp.com", "supabase.co", "replit.app", "repl.co", "glitch.me", "deno.dev", "modal.run",
           "azurewebsites.net", "run.app", "smithery.ai", "apify.actor", "mcp-use.com", "lovable.app")  # fmt: skip


# ---------------------------------------------------------------- fetch


def fetch(cache: Path, http: httpx.Client) -> list[dict]:
    """Every server of the registry, page by page (the cursor of each page leads to the next)."""
    out, cursor, pages = [], None, 0
    while True:
        params = {"limit": 100, "version": "latest"}
        if cursor:
            params["cursor"] = cursor
        r = http.get(REGISTRY, params=params, timeout=30)
        r.raise_for_status()
        data = r.json()
        out += data.get("servers") or []
        pages += 1
        cursor = (data.get("metadata") or {}).get("nextCursor")
        if not cursor or not data.get("servers"):
            break
        time.sleep(0.05)  # polite
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "registry.json").write_text(json.dumps(out), encoding="utf-8")
    print(f"registry: {len(out)} servers in {pages} pages → {cache / 'registry.json'}")
    return out


# ---------------------------------------------------------------- select


def _domain(namespace: str) -> str:
    return ".".join(reversed(namespace.split(".")))


def _host_ok(url: str) -> tuple[str | None, str]:
    """(host, "") when the address is one Bird's egress rules could accept, else (None, why)."""
    if "{" in url or "}" in url:
        return None, "templated URL (per-tenant or per-region)"
    try:
        u = httpx.URL(url)
    except Exception:
        return None, "not a URL"
    if u.scheme != "https":
        return None, "not https"
    if u.userinfo or u.port not in (None, 443):
        return None, "credentials or non-standard port"
    host = (u.host or "").lower()
    if not host or "." not in host or re.fullmatch(r"[\d.:\[\]]+", host):
        return None, "IP address or bare host"
    if any(k in str(u.params).lower() for k in ("key", "token", "secret")):
        return None, "a secret in the query string"
    return host, ""


def remote_of(server: dict) -> tuple[dict | None, str]:
    """The remote Bird would use (streamable HTTP first), or the reason there is none."""
    remotes = [r for r in server.get("remotes") or [] if isinstance(r, dict) and r.get("type") in TRANSPORTS]
    if not remotes:
        return None, "no remote (local install only)" if not server.get("remotes") else "unsupported transport"
    remotes.sort(key=lambda r: TRANSPORTS.index(r["type"]))
    why = ""
    for r in remotes:
        host, why = _host_ok(str(r.get("url", "")))
        if host:
            return r, ""
    return None, why


def authentic(name: str, url: str) -> str:
    """How the registry proves the publisher: « domain », « github-org », or "" when nothing ties name and host."""
    ns = name.split("/")[0]
    if ns.startswith("io.github."):
        return "github-org"
    host = (httpx.URL(url).host or "").lower()
    if any(host == h or host.endswith("." + h) for h in HOSTING):
        return ""
    dom = _domain(ns)
    return "domain" if host == dom or host.endswith("." + dom) else ""


def select(servers: list[dict], cur: dict) -> tuple[list[dict], dict]:
    """The reviewed candidates, and counts of what was dropped and why (for the report)."""
    counts: Counter = Counter()
    kept, seen = [], set()
    excluded = cur.get("excluded", {})
    for item in servers:
        s, meta = item.get("server") or {}, (item.get("_meta") or {}).get(OFFICIAL) or {}
        name = s.get("name", "")
        counts["registry"] += 1
        if meta.get("status") != "active":
            counts["dropped: deprecated or deleted"] += 1
            continue
        if meta.get("isLatest") is False:
            counts["dropped: older version"] += 1
            continue
        remote, why = remote_of(s)
        if not remote:
            counts[f"dropped: {why}"] += 1
            continue
        counts["remote https candidates"] += 1
        proof = authentic(name, remote["url"])
        if proof:
            counts[f"publisher proven ({proof})"] += 1
        if name in excluded:
            counts["dropped by review: " + excluded[name]] += 1
            continue
        review = cur["registry"].get(name)
        if not review:
            counts["dropped: not reviewed (unknown, personal, demo or duplicate publisher)"] += 1
            continue
        if not proof:  # a vendor's second domain (neon.com serving on neon.tech), vouched for by the review
            counts["kept, host outside the namespace domain (reviewed)"] += 1
        if name in seen:
            continue
        seen.add(name)
        headers = [h for h in remote.get("headers") or [] if isinstance(h, dict) and h.get("name")]
        kept.append({"source": "registry", "registry": name, "url": remote["url"], "transport": remote["type"],
                     "headers": [str(h["name"]) for h in headers], "website": s.get("websiteUrl"),
                     "proof": proof or "reviewed", **review})  # fmt: skip
    for v in cur.get("vendor_docs", []):
        kept.append({"source": "vendor-docs", "registry": None, "transport": "streamable-http", "headers": [],
                     "website": None, "proof": "vendor documentation", **v})  # fmt: skip
    counts["kept"] = len(kept)
    return kept, dict(counts)


# ---------------------------------------------------------------- probe


def _messages(r: httpx.Response) -> list[dict]:
    if r.headers.get("content-type", "").startswith("text/event-stream"):
        return [m for m in mcp.sse_messages(r.text.splitlines()) if isinstance(m, dict)]
    try:
        body = r.json()
    except ValueError:
        return []
    return body if isinstance(body, list) else [body]


def probe(url: str, http: httpx.Client) -> dict:
    """One real handshake. result: open | unauthorized | refused_by_proxy | unreachable | not_mcp | error."""
    head = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": CLIENT}}  # fmt: skip
    try:
        r = http.post(url, json=init, headers=head)
    except httpx.ProxyError as e:
        return {"result": "refused_by_proxy", "detail": str(e)[:120]}
    except httpx.HTTPError as e:
        return {"result": "unreachable", "detail": type(e).__name__}
    if r.status_code in (401, 403):
        out = {"result": "unauthorized", "status": r.status_code, "www_authenticate": r.headers.get("www-authenticate", "")[:300]}
        meta = re.search(r'resource_metadata="([^"]+)"', out["www_authenticate"])
        out["oauth"] = bool(meta) or "bearer" in out["www_authenticate"].lower()
        return out
    if r.status_code >= 300:
        return {"result": "not_mcp", "status": r.status_code}
    info = next((m.get("result") for m in _messages(r) if m.get("id") == 1 and isinstance(m.get("result"), dict)), None)
    if not info:
        return {"result": "not_mcp", "status": r.status_code}
    server = info.get("serverInfo") or {}
    sid = r.headers.get("mcp-session-id")
    head2 = {**head, "MCP-Protocol-Version": str(info.get("protocolVersion") or PROTOCOL), **({"Mcp-Session-Id": sid} if sid else {})}
    out = {"result": "open", "server": f"{server.get('name', '')} {server.get('version', '')}".strip()[:80]}
    try:
        http.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=head2)
        r2 = http.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=head2)
        if r2.status_code in (401, 403):  # the handshake is open, the tools are behind a sign-in
            return {"result": "unauthorized", "status": r2.status_code, "server": out["server"],
                    "www_authenticate": r2.headers.get("www-authenticate", "")[:300], "oauth": True}  # fmt: skip
        tools = next((m["result"].get("tools") for m in _messages(r2) if m.get("id") == 2 and isinstance(m.get("result"), dict)), None)
    except httpx.HTTPError:
        tools = None
    if isinstance(tools, list):
        tools = tools[: mcp.MAX_TOOLS]
        out["tools"] = len(tools)
        out["read_only"] = sum(1 for t in tools if isinstance(t, dict) and (t.get("annotations") or {}).get("readOnlyHint") is True)
    return out


def probe_all(kept: list[dict], workers: int = 8) -> dict:
    http = httpx.Client(timeout=httpx.Timeout(8.0, connect=6.0), follow_redirects=False, trust_env=True)
    results: dict[str, dict] = {}
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(probe, k["url"], http): k["url"] for k in kept}
        for f in cf.as_completed(futures):
            results[futures[f]] = f.result()
    http.close()
    return results


# ---------------------------------------------------------------- write


def _what(kind: str, p: dict, entry: dict) -> dict:
    src_fr = ("publiée par l'éditeur dans le registre MCP officiel" if entry["source"] == "registry"
              else "donnée par la documentation officielle de l'éditeur")  # fmt: skip
    src_en = ("published by the vendor in the official MCP registry" if entry["source"] == "registry"
              else "given by the vendor's official documentation")  # fmt: skip
    if kind == "open" and entry.get("listing_only"):
        return {"fr": f"initialize et tools/list réussis sans compte ({p['tools']} outils, {p['read_only']} en lecture seule) ; les appels agissent sur votre compte de l'éditeur et n'ont pas été essayés.",
                "en": f"initialize and tools/list succeeded without an account ({p['tools']} tools, {p['read_only']} read-only); the calls act on your account with the vendor and were not tried."}  # fmt: skip
    if kind == "open":
        return {"fr": f"initialize et tools/list réussis sans compte ; {p['tools']} outils dont {p['read_only']} déclarés en lecture seule.",
                "en": f"initialize and tools/list succeeded without an account; {p['tools']} tools, {p['read_only']} declared read-only."}  # fmt: skip
    if kind == "unauthorized":
        return {"fr": f"Le serveur répond et demande une connexion à votre compte (HTTP {p.get('status')}). Adresse {src_fr}.",
                "en": f"The server answers and asks for a sign-in to your account (HTTP {p.get('status')}). Address {src_en}."}  # fmt: skip
    return {"fr": f"Adresse {src_fr} ; pas encore contrôlée par Bird (poignée de main MCP à faire avant de la proposer).",
            "en": f"Address {src_en}; not yet checked by Bird (an MCP handshake is due before it is offered)."}  # fmt: skip


def _auth(entry: dict, p: dict) -> dict:
    declared = entry.get("auth")
    if declared in ("none", "oauth", "bearer"):
        return {"kind": declared}
    names = entry.get("headers") or []
    if any(n.lower() == "authorization" for n in names):
        return {"kind": "bearer"}
    for n in names:
        try:
            return {"kind": "header", "header": mcp.check_header_name(n)}
        except mcp.McpError:
            continue
    if p.get("result") == "open":
        return {"kind": "unknown" if entry.get("listing_only") else "none"}
    if p.get("result") == "unauthorized" and p.get("oauth"):
        return {"kind": "oauth"}
    return {"kind": "unknown"}


def _https(url) -> str | None:
    try:
        u = httpx.URL(str(url))
    except Exception:
        return None
    ok = u.scheme == "https" and u.host and "." in u.host and not u.userinfo and not u.fragment and u.port in (None, 443)
    return str(u) if ok and not re.fullmatch(r"[\d.:\[\]]+", u.host) else None


def build(kept: list[dict], probes: dict, cur: dict, old: dict, day: str) -> dict:
    previous = {e["id"]: e for e in old.get("connectors", [])}
    entries = []
    for k in kept:
        p = probes.get(k["url"], {"result": "not_probed"})
        website = f"https://{k['domain']}/"
        # an entry checked before: its verified block and texts stay, enriched; one still waiting for its check is
        # built again from today's probe (so an address that answers now flips to verified, or available)
        if k["id"] in previous and previous[k["id"]]["verified"]["result"] != "unverified":
            e = dict(previous[k["id"]])
            # the review stays the source of the words (a description rewritten there reaches the catalogue too)
            e.update(name=k["name"], publisher=k["publisher"], description=k["description"], category=k["category"],
                     website=website, transport=k["transport"])  # fmt: skip
            same = p.get("result") == e["verified"]["result"] == "open" and p.get("tools") is not None
            if same and httpx.URL(k["url"]).host == httpx.URL(e["url"]).host:  # re-observed today: the new figures
                e["verified"] = {**e["verified"], "date": day, "server": p["server"], "tools": p["tools"], "read_only": p["read_only"]}
            entries.append(e)
            continue
        auth = _auth(k, p)
        result = p["result"] if p["result"] in ("open", "unauthorized") else "unverified"
        if result == "open" and auth["kind"] not in ("none", "unknown"):
            result = "unverified"  # a declared token on an open listing: a reviewer decides
        verified = {"date": day, "result": result, "server": p.get("server", "") if result != "unverified" else "",
                    "tools": p.get("tools") if result == "open" else None,
                    "read_only": p.get("read_only") if result == "open" else None,
                    "what": _what(result, p, k)}  # fmt: skip
        if result == "open" and verified["tools"] is None:
            verified.update(result="unverified", server="", read_only=None, what=_what("unverified", p, k))
        available = result == "open" and auth["kind"] == "none" and k["transport"] == "streamable-http"
        e = {"id": k["id"], "name": k["name"], "publisher": k["publisher"], "monogram": _monogram(k["name"]),
             "category": k["category"], "description": k["description"], "url": k["url"],
             "transport": k["transport"], "status": "available" if available else "soon", "auth": auth,
             "registry": k["registry"], "website": website, "verified": verified}  # fmt: skip
        if previous.get(k["id"], {}).get("icon"):  # its logo (scripts/connector_icons.py), kept across harvests
            e = {**{x: e[x] for x in ("id", "name", "publisher", "monogram")}, "icon": previous[k["id"]]["icon"], **e}
        docs = _https(k.get("docs_url") or k.get("website"))
        if docs:
            e["docs_url"] = docs
        if available:
            e["sends"] = k.get("sends") or {"fr": "votre demande et les paramètres des outils que vous autorisez",
                                            "en": "your request and the arguments of the tools you allow"}  # fmt: skip
        entries.append(e)
    # what can be connected first, then what answered (sign-in), then the addresses waiting for their check
    rank = {"unauthorized": 0, "open": 1, "unverified": 2}
    entries.sort(key=lambda e: (e["status"] != "available", rank[e["verified"]["result"]], e["name"].casefold()))
    ids = {e["id"] for e in entries}
    featured = [x for x in old.get("featured", []) if x in ids]  # « À la une », an editorial choice, kept
    return {"version": 1, "reviewed": day, "categories": cur["categories"], "featured": featured, "connectors": entries}


def _monogram(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", name)
    if not words:
        return "MC"
    if len(words) == 1:
        return words[0][:2].capitalize() if len(words[0]) > 1 else words[0].upper()
    return (words[0][0] + words[1][0]).upper()


def report(path: Path, counts: dict, kept: list[dict], probes: dict, catalogue: dict, day: str) -> None:
    res = Counter(p.get("result", "not_probed") for p in probes.values())
    refused = sorted({httpx.URL(u).host for u, p in probes.items() if p.get("result") == "refused_by_proxy"})
    st = Counter(e["status"] for e in catalogue["connectors"])
    cats = Counter(e["category"] for e in catalogue["connectors"])
    lines = [f"# Bibliothèque de connecteurs : moisson du {day}", "",
             "Script : `scripts/connectors_harvest.py` (fetch → probe → write). Revue humaine : `scripts/connectors_curation.json`.", "",
             "## Sources", "", "| Étape | Nombre |", "|---|---:|"]  # fmt: skip
    for key, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {key} | {n} |")
    src = Counter(k["source"] for k in kept)
    lines += ["", f"Retenus : {len(kept)} ({src['registry']} du registre, {src['vendor-docs']} de la documentation des éditeurs).", "",
              "## Vérification (poignée de main MCP depuis la machine de moisson)", "", "| Résultat | Nombre |", "|---|---:|"]  # fmt: skip
    for key, n in res.most_common():
        lines.append(f"| {key} | {n} |")
    lines += ["", f"Catalogue écrit : {len(catalogue['connectors'])} entrées, {st['available']} disponibles, {st['soon']} « bientôt ».", ""]
    lines += ["## Catégories", "", "| Catégorie | Entrées |", "|---|---:|"]
    for c in catalogue["categories"]:
        if cats[c["id"]]:
            lines.append(f"| {c['fr']} / {c['en']} | {cats[c['id']]} |")
    outside = [k for k in kept if k["source"] == "registry" and k["proof"] == "reviewed"]
    vendor = [k for k in kept if k["source"] == "vendor-docs"]
    lines += ["", "## Adresses hors registre, confirmées par la documentation de l'éditeur", ""]
    lines += [f"- {k['name']} : `{k['url']}` ({k['docs_url']})" for k in vendor]
    lines += ["", "## Hôte hors du domaine de l'espace de noms (accepté à la revue)", ""]
    lines += [f"- `{k['registry']}` → `{httpx.URL(k['url']).host}`" for k in outside] or ["Aucun."]
    listing = [e["id"] for e in catalogue["connectors"] if e["verified"]["result"] == "open" and e["auth"]["kind"] != "none"]
    lines += ["", "## Listes d'outils ouvertes, appels sur compte (restent « bientôt »)", "", ", ".join(listing) or "Aucun."]
    lines += ["", f"## Hôtes refusés par le proxy de sortie ({len(refused)})", "",
              "Non vérifiés (jamais déclarés morts) : l'entrée reste « bientôt » tant qu'une poignée de main n'a pas réussi.", ""]  # fmt: skip
    lines.append(", ".join(f"`{h}`" for h in refused) if refused else "Aucun.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["fetch", "select", "probe", "write", "all"])
    ap.add_argument("--cache", type=Path, default=CACHE)
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--report", type=Path, default=None, help="the harvest report (default docs/measures/connectors-harvest-<date>.md)")
    a = ap.parse_args()
    cur = json.loads(CURATION.read_text(encoding="utf-8"))
    if a.step in ("fetch", "all"):
        with httpx.Client(trust_env=True) as http:
            fetch(a.cache, http)
    servers = json.loads((a.cache / "registry.json").read_text(encoding="utf-8"))
    kept, counts = select(servers, cur)
    (a.cache / "selection.json").write_text(json.dumps({"counts": counts, "kept": kept}, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.step == "select":
        print(json.dumps(counts, ensure_ascii=False, indent=1))
        return 0
    probes_path = a.cache / "probes.json"
    if a.step in ("probe", "all"):
        probes = probe_all(kept, a.workers)
        probes_path.write_text(json.dumps(probes, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(Counter(p["result"] for p in probes.values()), indent=1))
    if a.step in ("write", "all"):
        probes = json.loads(probes_path.read_text(encoding="utf-8")) if probes_path.exists() else {}
        old = json.loads(connectors.PATH.read_text(encoding="utf-8"))
        cat = build(kept, probes, cur, old, a.date)
        connectors.validate(cat)  # never write a catalogue the product would refuse
        connectors.PATH.write_text(json.dumps(cat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        rep = a.report or REPORT / f"connectors-harvest-{a.date}.md"
        report(rep, counts, kept, probes, cat, a.date)
        print(f"{len(cat['connectors'])} entries → {connectors.PATH}; report → {rep}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
