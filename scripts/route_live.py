"""Live check of the road routes (route_travel): the real tool, a live HTTP client, the egress guard, the IGN route
service and the map's geocoders. ``--record`` keeps every provider answer (URL -> JSON) for the scripted demo
(birds/web/demo_data/route.json), so the demo replays exactly what a live run shows, with no network.

    .venv/bin/python scripts/route_live.py [--record birds/web/demo_data/route.json] [--json out.json]

Behind a filtering egress proxy set BIRD_PIN_DNS=0 (the proxy then resolves names).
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
from birds.harness.tools.opendata.route import route_travel  # noqa: E402

# the scripted demo's asks (read by the route parser), then the asks their cards offer, then the edge cases
DEMO_ASKS = [
    ("combien de temps Paris-Lyon en voiture ?", "fr"),
    ("Trajet Paris → Lyon à vélo", "fr"),
    ("Trajet Lyon → Paris en voiture", "fr"),
    ("trajet à pied de la gare de Lyon au Louvre", "fr"),
    ("Trajet gare de Lyon → Louvre à vélo", "fr"),
    ("Trajet Louvre → gare de Lyon à pied", "fr"),
    ("temps de trajet à vélo de Nantes à Saint-Nazaire", "fr"),
    ("Trajet Nantes → Saint-Nazaire en voiture", "fr"),
    ("Trajet Saint-Nazaire → Nantes à vélo", "fr"),
    ("combien de temps à vélo de la gare à la tour Eiffel", "fr"),
    ("how long to drive from Paris to Lyon", "en"),
    ("Route Paris → Lyon by bike", "en"),
    ("Route Lyon → Paris by car", "en"),
]
EDGE = [  # (label, args, lang): what the tool says when it cannot draw a route
    ("abroad", {"from": "Lille", "to": "Bruxelles"}, "fr"),
    ("island", {"from": "Paris", "to": "Saint-Denis (La Réunion)", "mode": "car"}, "fr"),
]


def cases() -> list:
    from birds.harness import intents, opendata_intents

    out = []
    for q, lang in DEMO_ASKS:
        got = next((i for i in opendata_intents.merge(intents.detect(q, False, lang), q, False, lang) if i.args), None)
        if got is None or got.tool != "route_travel":
            raise SystemExit(f"no route for the demo ask {q!r}")
        out.append((q, dict(got.args), lang))
    return out + [(label, args, lang) for label, args, lang in EDGE]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", help="write provider answers (URL -> JSON) for the scripted demo")
    ap.add_argument("--json", help="write the results table as JSON")
    a = ap.parse_args(argv)
    pin = os.environ.get("BIRD_PIN_DNS", "0") not in ("0", "false", "")
    cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, pin_dns=pin)
    http = httpx.Client(trust_env=not pin, follow_redirects=False, timeout=15.0)
    seen: dict[str, object] = {}
    real = guard.fetch_bytes

    def spy(client, c, url, **kw):
        out = real(client, c, url, **kw)
        try:
            seen[url] = json.loads(out[2])
        except ValueError:
            pass
        return out

    guard.fetch_bytes = spy
    rows = []
    for q, args, lang in cases():
        ctx = Context(config=cfg, http=http, lang=lang)
        t0 = time.monotonic()
        try:
            text = route_travel(dict(args), ctx)
            w = (ctx.step_info or {}).get("widget") or {}
            what = (f"{w['mode']} {w['duration_s'] // 60} min {w['distance_m'] / 1000:.1f} km, {len(w['line'])} points, "
                    f"{w['from']['name']} -> {w['to']['name']}, legs: "
                    + " / ".join(x["road"] for x in w.get("legs") or [])
                    if w else " ".join(text.split())[:110])  # fmt: skip
            ok = bool(w) or q in {e[0] for e in EDGE}
        except Exception as e:  # a provider down is a row of the table, not a crash
            ok, what = False, f"{type(e).__name__}: {e}"[:160]
        rows.append({"ask": q, "args": args, "ok": ok, "seconds": round(time.monotonic() - t0, 2), "result": what})
        print(f"{'OK  ' if ok else 'FAIL'} {q[:46]:<46} {rows[-1]['seconds']:>5}s  {what}")
    guard.fetch_bytes = real
    print(f"{sum(r['ok'] for r in rows)}/{len(rows)} cases right")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    if a.record:
        from birds.web.demo_widgets import opendata_key

        old = json.loads(Path(a.record).read_text()) if Path(a.record).is_file() else {}
        for u, v in seen.items():
            if "/navigation/itineraire" in u and isinstance(v, dict):  # only what the card reads of each step
                v = {**v, "portions": [{"steps": [{"attributes": {"name": (st.get("attributes") or {}).get("name")},
                                                   "distance": st.get("distance"), "duration": st.get("duration")}
                                                  for st in part.get("steps") or []]}
                                       for part in v.get("portions") or []]}  # fmt: skip
            old[opendata_key(u)] = v
        Path(a.record).write_text(json.dumps(old, ensure_ascii=False, sort_keys=True, indent=0))
        print(f"recorded {len(seen)} answers in {a.record}")
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
