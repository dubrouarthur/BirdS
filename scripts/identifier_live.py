"""Live check of check_identifier: the real tool, a live HTTP client, the egress guard, VIES (European Commission)
and the Annuaire des entreprises. ``--record`` keeps the VIES answers (URL -> JSON) of the demo's own asks for the
scripted demo (birds/web/demo_data/identifier.json); an answer that says the member state is busy is never recorded.

    .venv/bin/python scripts/identifier_live.py [--record birds/web/demo_data/identifier.json] [--json out.json]

Every identifier here is a documentation sample or a company's public number. Behind a filtering egress proxy set
BIRD_PIN_DNS=0 (the proxy then resolves names).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from birds.harness import Config, Context, guard  # noqa: E402
from birds.harness.tools.opendata.identifier import check_identifier  # noqa: E402

# (ask, expected status or statuses): the demo's asks first
CASES = [
    ({"value": "FR76 3000 6000 0112 3456 7890 189", "kind": "iban"}, ("valid",)),
    ({"value": "FR14 2004 1010 0505 0001 3M02 606"}, ("valid",)),
    ({"value": "FR7630006000011234567890188"}, ("invalid",)),
    ({"value": "DE89 3704 0044 0532 0130 00"}, ("valid",)),
    ({"value": "383 474 814 00027", "kind": "siret"}, ("valid",)),
    ({"value": "383474815", "kind": "siren"}, ("invalid",)),
    ({"value": "FR89383474814", "kind": "vat"}, ("valid", "format_only")),  # VIES France is often busy
    ({"value": "DE129273398", "kind": "vat"}, ("valid", "format_only")),
    ({"value": "FR00383474814", "kind": "vat"}, ("invalid",)),
    ({"value": "IT00000000000", "kind": "vat"}, ("invalid", "format_only")),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--record")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    pin = os.environ.get("BIRD_PIN_DNS", "0") not in ("0", "false", "")
    cfg = Config(workspace=Path(tempfile.mkdtemp()), audit_file=None, pin_dns=pin)
    seen: dict[str, object] = {}
    rows, bad = [], 0
    with httpx.Client(trust_env=not pin, follow_redirects=False, timeout=20) as http:
        real = guard.fetch_bytes

        def spy(client, c, u, **kw):  # keep what VIES answered, for the demo
            out = real(client, c, u, **kw)
            if "/vies/" in u:
                try:
                    seen[u] = json.loads(out[2])
                except ValueError:
                    pass
            return out

        guard.fetch_bytes = spy
        for args, want in CASES:
            ctx = Context(config=cfg, http=http, lang="fr", request=args["value"])
            t0 = time.monotonic()
            try:
                text = check_identifier(dict(args), ctx)
                w = (ctx.step_info or {}).get("widget") or {}
                what = f"{w.get('kind')} {w.get('status')} | " + " ".join(text.split())[:150]
                ok = w.get("status") in want
            except Exception as e:  # a provider down is a row of the table, not a crash
                what, ok = f"{type(e).__name__}: {e}"[:150], False
            bad += not ok
            rows.append({"value": args["value"], "ok": ok, "seconds": round(time.monotonic() - t0, 2), "what": what})
            print(f"{'OK  ' if ok else 'FAIL'} {args['value'][:34]:<34} {rows[-1]['seconds']:>5}s  {what}")
    print(f"{len(rows) - bad}/{len(rows)} cases right")
    if a.record:
        from birds.web.demo_widgets import opendata_key

        old = json.loads(Path(a.record).read_text()) if Path(a.record).is_file() else {}
        kept = 0
        for u, v in seen.items():
            if isinstance(v, dict) and v.get("userError") in ("VALID", "INVALID"):  # a real verdict only
                old[opendata_key(u)] = {k: v.get(k) for k in ("isValid", "requestDate", "userError", "name", "address")}
                kept += 1
        Path(a.record).write_text(json.dumps(old, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
        print(f"recorded {kept} VIES answers in {a.record}")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
