"""Check the connector library against the real servers, with Bird's own MCP client (birds/web/studio/mcp.py).

For every entry of ``birds/web/studio/connectors.json`` (or the URLs given): one ``initialize`` and, when the
server lets an anonymous client in, one ``tools/list``. Prints what was observed: the server's name and version,
the number of tools and how many declare ``readOnlyHint``, or the HTTP refusal with its ``WWW-Authenticate`` header
(an OAuth server points to its protected-resource metadata there). Nothing is written: the reviewer copies the
figures into the entry's ``verified`` block (docs/STUDIO.md, « Bibliothèque de connecteurs »).

    .venv/bin/python scripts/studio_connectors_check.py                 # the whole catalogue, compared
    .venv/bin/python scripts/studio_connectors_check.py https://mcp.example.org/mcp --json

Same egress rules as the product (https, port 443, public addresses, no redirect). Behind a filtering egress proxy
with no local DNS, set BIRD_PIN_DNS=0: the proxy then resolves the names (the address check of the guard has
nothing to check, the other rules stay).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import guard  # noqa: E402
from birds.web.studio import connectors, mcp  # noqa: E402


def probe(url: str, http: httpx.Client, policy: mcp.Policy, seen: dict) -> dict:
    seen.clear()
    out: dict = {"url": url}
    client = mcp.McpClient(url, policy=policy, http=http)
    try:
        info = client.initialize()
        tools = client.list_tools()
        out.update(result="open", server=info, tools=len(tools),
                   read_only=sum(1 for t in tools if t["read_only"]),
                   unsupported=sum(1 for t in tools if not t["supported"]),
                   names=[t["name"] for t in tools])  # fmt: skip
    except mcp.McpError as e:
        out.update(result=e.code, detail=e.detail, status=seen.get("status"))
        if seen.get("www_authenticate"):
            out["www_authenticate"] = seen["www_authenticate"][:400]
    finally:
        client.close()
    return out


def expected(entry: dict) -> str | None:
    """What the catalogue says the handshake returns, or None for an address not checked yet (nothing to compare)."""
    if (entry.get("verified") or {}).get("result") == "unverified":
        return None
    return "open" if entry["auth"]["kind"] in ("none", "unknown") else "unauthorized"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("urls", nargs="*")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    pin = os.environ.get("BIRD_PIN_DNS", "1") not in ("0", "false", "")
    if not pin:  # a proxy resolves: the guard's address check gets a public placeholder, never used to connect
        guard.resolve = lambda host: ["1.1.1.1"]
    seen: dict = {}

    def note(r: httpx.Response) -> None:
        if "status" not in seen or r.status_code in (401, 403):
            seen["status"] = r.status_code
            seen["www_authenticate"] = r.headers.get("www-authenticate", "")

    http = httpx.Client(trust_env=not pin, follow_redirects=False, event_hooks={"response": [note]})
    policy = mcp.Policy(pin_dns=pin)
    catalogue = [] if a.urls else connectors.load()
    targets = [(None, u, None) for u in a.urls] or [(c["id"], c["url"], expected(c)) for c in catalogue]
    rows, differs = [], 0
    for cid, url, want in targets:
        row = {"id": cid, **probe(url, http, policy, seen)}
        if want is not None:
            row["as_catalogued"] = row["result"] == want
            differs += not row["as_catalogued"]
        rows.append(row)
        if a.json:
            continue
        mark = "" if want is None else ("  ok" if row["as_catalogued"] else "  DIFFERS from the catalogue")
        if row["result"] == "open":
            print(f"{cid or '-':16} open   {row['server']['name']} {row['server']['version']} · {row['tools']} tools "
                  f"({row['read_only']} read-only, {row['unsupported']} too complex) {url}{mark}")  # fmt: skip
        else:
            print(f"{cid or '-':16} {row['result']} HTTP {row.get('status')} {row.get('detail') or ''} "
                  f"{row.get('www_authenticate') or ''} {url}{mark}")  # fmt: skip
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    return 1 if differs else 0


if __name__ == "__main__":
    raise SystemExit(main())
