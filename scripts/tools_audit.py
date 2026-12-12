"""Tools audit: how every networked tool behaves when its provider fails, measured, without any network.

Run: .venv/bin/python -I scripts/tools_audit.py [--json out.json] [--lang fr|en]

Each live tool is called with realistic arguments (the ones the router writes, see ``catalog.py``) through an
``httpx.MockTransport`` that injects one failure on EVERY upstream request: a timeout, a reset connection, a DNS
failure, HTTP 500 / 503 / 429 / 404, an empty JSON answer, invalid JSON, an HTML page (a captive portal). No real
service is contacted and no answer is invented: the transport only ever returns the injected failure.

For each (tool, failure) the audit records what the person and the model would get:

- ``outcome``: ``text`` (the tool answered with a sentence for the model), ``error`` (a ToolError: the step shows
  its message), ``blocked`` (a guard refusal), ``crash`` (any other exception: a bug);
- ``code``: the calm error code the harness gives the step (``birds.harness.toolerrors``), when it exists;
- ``raw``: the step would show a raw provider/transport message (English, HTTP codes) instead of a sentence for people;
- ``grounded``: the text handed to the model forbids inventing the missing data (« n'invente », « invent no »);
- ``attempts``: upstream requests made (a retry shows as 2), and the wall time.

Pure measurement: prints a table and a summary, optionally writes JSON (docs/measures/tools-audit-*.json).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

from birds.harness import Config, Context, geo, guard  # noqa: E402
from birds.harness.tools import TOOLS, web  # noqa: E402

# realistic arguments, as the router writes them (catalogue examples and recorded router outputs)
CASES: dict[str, dict] = {
    "get_weather": {"place": "Lyon", "day": "demain"},
    "find_places": {"query": "pharmacie", "near": "gare de Lyon"},
    "find_company": {"name": "Michelin"},
    "convert_currency": {"amount": 1200, "from": "USD", "to": "EUR"},
    "work_calendar": {"period": "2027-05", "zone": "DE"},
    "lookup_entity": {"name": "Marie Curie"},
    "get_statistics": {"indicator": "unemployment", "places": "France", "since": "2010"},
    "find_tenders": {"query": "nettoyage de locaux", "where": "Nord"},
    "find_papers": {"query": "batteries sodium-ion"},
    "find_commune": {"name": "Roubaix"},
    "get_quote": {"symbols": "bitcoin"},
    "route_travel": {"from": "Paris", "to": "Lyon", "mode": "car"},
    "check_identifier": {"value": "FR89383474814", "kind": "vat"},
    "water_quality": {"commune": "Lille"},
    "air_quality": {"place": "Lille"},
    "natural_risks": {"place": "Roubaix"},
    "energy_label": {"place": "75011"},
    "fuel_prices": {"place": "59100", "fuel": "gazole"},
    "find_school": {"place": "59100", "kind": "college"},
    "energy_now": {"when": "tonight"},
    "connect_mcp": {"action": "add", "name": "Acme Notes"},  # the official MCP registry (Bird's own list has no Acme)
    "find_recipe": {"query": "crêpes"},  # the search answers one page (below); the page fetch gets the failure
    "read_page": {"url": "https://www.service-public.fr/particuliers/vosdroits/F1234"},
    "look_at_site": {"url": "https://design.example.org/"},
    # the image endpoint (birds/harness/imagegen.py): the built-in entry, a placeholder key (run_case sets it)
    "generate_image": {"prompt": "a lighthouse on a rocky coast at dusk, soft watercolour", "title": "Phare"},
}

FAULTS = ("timeout", "reset", "dns", "http500", "http503", "http429", "http404", "empty", "badjson", "html")

_NO_INVENT = ("format seule", "format only",  # check_identifier: VIES down, the exact local check is still given
              "n'invente", "invente aucun", "invent no", "do not invent", "don't invent", "never invent",
              "sans rien inventer", "invent nothing", "n’invente", "do not guess", "ne devine")  # fmt: skip
_RAW = ("HTTP ", "could not be reached", "invalid JSON", "content type", "took too long", "the service",
        "cannot resolve", "lookup limit", "Error", "Exception", "Traceback", "the map service")  # fmt: skip


class Transport(httpx.BaseTransport):
    def __init__(self, fault: str):
        self.fault, self.calls = fault, 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        f = self.fault
        if f == "timeout":
            raise httpx.ReadTimeout("timed out", request=request)
        if f == "reset":
            raise httpx.ConnectError("connection reset by peer", request=request)
        if f.startswith("http"):
            code = int(f[4:])
            hdrs = {"retry-after": "1"} if code in (429, 503) else {}
            return httpx.Response(code, headers={"content-type": "text/plain", **hdrs}, content=b"error",
                                  request=request)  # fmt: skip
        if f == "empty":
            xml = "xml" in request.headers.get("accept", "")
            body = b"<x/>" if xml else b"{}"
            ctype = "application/xml" if xml else "application/json"
            return httpx.Response(200, headers={"content-type": ctype}, content=body, request=request)
        if f == "badjson":
            return httpx.Response(200, headers={"content-type": "application/json"}, content=b'{"data": [1, 2',
                                  request=request)  # fmt: skip
        if f == "html":
            return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>login</html>",
                                  request=request)  # fmt: skip
        raise AssertionError(f)


def _ctx(transport: Transport, lang: str) -> Context:
    cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, pin_dns=False)
    client = httpx.Client(transport=transport, follow_redirects=False)
    ctx = Context(config=cfg, http=client, lang=lang)
    from birds.harness.tools import StaticBackend

    ctx.search = StaticBackend([])
    ctx.request = ctx.message = ""
    return ctx


def run_case(tool: str, fault: str, lang: str) -> dict:
    try:
        from birds.harness import toolerrors
    except ImportError:  # before the calm error codes existed (the « before » column of the audit)
        toolerrors = None
    geo.POLICY.reset()
    t = Transport(fault)
    ctx = _ctx(t, lang)
    if tool == "find_recipe":
        from birds.harness.tools import StaticBackend

        ctx.search = StaticBackend([{"title": "Crêpes", "url": "https://recettes.example.org/crepes", "snippet": ""}])
    if tool == "generate_image":  # the built-in image endpoint with a placeholder key; no pause before its one retry
        import os

        import birds.harness.tools.image  # noqa: F401 - registers generate_image in TOOLS
        from birds.harness import imagegen

        held_key, held_sleep = os.environ.get("HF_TOKEN"), imagegen.sleep
        os.environ["HF_TOKEN"], imagegen.sleep = "hf_audit_placeholder", (lambda s: None)
    real_resolve = guard.resolve
    guard.resolve = (lambda h: (_ for _ in ()).throw(OSError("no dns"))) if fault == "dns" else (
        lambda h: ["93.184.216.34"])  # fmt: skip
    t0 = time.monotonic()
    out: dict = {"tool": tool, "fault": fault}
    try:
        # A previous simulated refusal must not mask this case (or persist outside the audit).
        with patch.object(web, "BLOCKED", web.SiteMemo()):
            text = str(TOOLS[tool](dict(CASES[tool]), ctx))
        out.update(outcome="text", message=text[:300])
        info = ctx.step_info or {}
        out["widget"] = bool(info.get("widget") or info.get("chart"))
        low = text.lower()
        out["grounded"] = any(k in low for k in _NO_INVENT)
        out["raw"] = False
        out["code"] = info.get("code") or ""
    except guard.Blocked as e:
        out.update(outcome="blocked", message=str(e)[:300])
    except guard.ToolError as e:
        out.update(outcome="error", message=str(e)[:300])
    except Exception as e:  # noqa: BLE001 - a bug: counted
        out.update(outcome="crash", message=f"{type(e).__name__}: {e}"[:300])
    finally:
        guard.resolve = real_resolve
        if tool == "generate_image":  # the placeholder key never outlives the case
            imagegen.sleep = held_sleep
            os.environ.pop("HF_TOKEN", None) if held_key is None else os.environ.__setitem__("HF_TOKEN", held_key)
    if out["outcome"] in ("error", "blocked", "crash"):
        # what the step would show and what the model would read, through the harness's own mapping
        step = toolerrors.describe(tool, out["outcome"], out["message"], lang) if toolerrors else None
        out["code"] = (step or {}).get("code", "")
        shown = (step or {}).get("summary") or out["message"]
        model = (step or {}).get("model") or f"Error: {out['message']}"
        out["shown"] = shown
        out["raw"] = step is None and any(k in shown for k in _RAW)  # no calm sentence: the transport's text
        out["grounded"] = any(k in model.lower() for k in _NO_INVENT)
        out["widget"] = False
    out["attempts"] = t.calls
    out["seconds"] = round(time.monotonic() - t0, 3)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--lang", default="fr")
    ap.add_argument("--tools", default="")
    a = ap.parse_args(argv)
    geo.POLICY.sleep = lambda s: None  # polite spacing and Retry-After waits are counted, not slept
    tools = [x for x in (a.tools.split(",") if a.tools else CASES) if x]
    rows = [run_case(tool, f, a.lang) for tool in tools for f in FAULTS]
    w = max(len(t) for t in tools)
    print(f"{'tool':<{w}} " + " ".join(f"{f:>8}" for f in FAULTS))
    for tool in tools:
        cells = []
        for f in FAULTS:
            r = next(x for x in rows if x["tool"] == tool and x["fault"] == f)
            mark = {"text": "T", "error": "E", "blocked": "B", "crash": "X"}[r["outcome"]]
            mark += "r" if r["raw"] else "."
            mark += "g" if r["grounded"] else "-"
            mark += str(r["attempts"])
            cells.append(f"{mark:>8}")
        print(f"{tool:<{w}} " + " ".join(cells))
    n = len(rows)
    summary = {
        "cases": n,
        "crash": sum(r["outcome"] == "crash" for r in rows),
        "blocked": sum(r["outcome"] == "blocked" for r in rows),
        "raw_shown": sum(bool(r["raw"]) for r in rows),
        "grounded": sum(bool(r["grounded"]) for r in rows),
        "coded": sum(bool(r.get("code")) for r in rows),
        "retried_transient": sum(
            r["attempts"] >= 2 for r in rows if r["fault"] in ("timeout", "reset", "http500", "http503")
        ),
        "transient_cases": sum(r["fault"] in ("timeout", "reset", "http500", "http503") for r in rows),
        "max_seconds": max(r["seconds"] for r in rows),
    }
    print(
        "legend: T text, E ToolError, B Blocked, X crash; r raw message shown; g no-invent rule; digit upstream requests"
    )
    print(json.dumps(summary))
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                                encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
