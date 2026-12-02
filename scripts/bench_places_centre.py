"""Places quality on a fixed offline set: a kind of place asked with or without a centre (owner's report, 02/12/2026:
« il me faut une pizza » found a village called Pizza in Nigeria and a cemetery in Ecuador).

  .venv/bin/python scripts/bench_places_centre.py [-v] [--module path/to/places.py]

No network: a fake Nominatim (tests/fixtures/places_centre_cases.json), Overpass down. ``--module`` scores another
version of birds/harness/tools/places.py (« before »: ``git show <rev>:birds/harness/tools/places.py > old.py``).
Scores per case: the right outcome (a question when no centre is known, else the expected places around the right
centre), and counts the places shown that are out of context (a town, a cemetery, a road, an area merely named like
the ask, or more than 15 km from the centre) and the lookups made across the world for a kind of place.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from birds.harness import Config, Context, geo, guard  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "places_centre_cases.json"
OUT_OF_CONTEXT_KINDS = {"village", "hamlet", "town", "city", "cemetery", "grave_yard", "street", "bus_stop"}
MAX_KM = 15


def load(path: Path = FIXTURE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _module(path: str | None):
    if not path:
        from birds.harness.tools import places

        return places
    spec = importlib.util.spec_from_file_location("places_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ctx(data: dict, case: dict, tmp: Path, log: list) -> Context:
    lyon = data["towns"]["lyon"]

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url) + " " + req.headers.get("host", "")  # the guard pins the IP: the host is in the header
        if "overpass" in url:
            return httpx.Response(504)
        q = parse_qs(urlsplit(str(req.url)).query)
        text = q.get("q", [""])[0].lower().strip()
        if "photon" in url:
            return httpx.Response(200, json={"features": []})
        if "bounded" in q:
            box = [float(x) for x in q["viewbox"][0].split(",")]
            near_lyon = box[0] <= float(lyon["lon"]) <= box[2] and box[3] <= float(lyon["lat"]) <= box[1]
            got = data["around_lyon"].get(text, []) if near_lyon else []
            log.append(("bounded", text))
            return httpx.Response(200, json=got)
        log.append(("world", text or url))
        if text in data["towns"]:
            return httpx.Response(200, json=[data["towns"][text]])
        key = {"pizzeria": "pizza", "pharmacie": "pharmacy", "boulangerie": "bakery", "une pizza": "pizza",
               "pizza places": "pizza"}.get(text, text)  # fmt: skip
        return httpx.Response(200, json=data["world"].get(key, []))

    cfg = Config(workspace=tmp, audit_file=None, ban_url="https://ban.invalid/search")
    ctx = Context(config=cfg, http=httpx.Client(transport=httpx.MockTransport(handler)), lang=case.get("lang", "fr"))
    ctx.request = case.get("request", "")
    if case.get("home"):
        ctx.home = case["home"]
    return ctx


def run_case(mod, data: dict, case: dict, tmp: Path) -> dict:
    log: list = []
    ctx = _ctx(data, case, tmp, log)
    geo.POLICY.reset()
    try:
        text = mod.find_places(dict(case["args"]), ctx)
        err = ""
    except Exception as e:  # noqa: BLE001 - a tool error is an outcome too
        text, err = "", f"{type(e).__name__}: {e}"
    info = ctx.step_info or {}
    w = info.get("widget") or {}
    shown = w.get("places") or []
    centre = w.get("center") or {}
    asked = bool(info.get("ask_place")) or any(x.get("type") == "ask_place" for x in ctx.widgets)
    out_ctx = [p["name"] for p in shown if (p.get("kind") or "").lower() in OUT_OF_CONTEXT_KINDS
               or (p.get("distance_m") or 0) > MAX_KM * 1000]  # fmt: skip
    world = [t for k, t in log if k == "world" and t not in data["towns"]]
    want = case["expect"]
    if want == "ask":
        ok = asked and not shown and not world
    else:
        names = [p["name"] for p in shown]
        ok = set(names) == set(want) and not out_ctx
        if case.get("centre") == "position":
            ok = ok and bool(centre.get("position"))
        elif case.get("centre"):
            ok = ok and centre.get("name") == case["centre"]
    near_you = "near you" in text.lower() or "près de vous" in text.lower()
    claims_ok = not near_you or bool(centre.get("position")) or "ne dis pas" in text or "do not say" in text
    return {"id": case["id"], "ok": ok, "asked": asked, "shown": [p["name"] for p in shown], "out_of_context": out_ctx,
            "world_lookups": world, "centre": centre.get("name", ""), "error": err, "claims_ok": claims_ok}  # fmt: skip


def run(module: str | None = None, tmp: Path | None = None) -> list[dict]:
    import tempfile

    data = load()
    mod = _module(module)
    guard_resolve = guard.resolve
    guard.resolve = lambda host: ["93.184.216.34"]
    geo.POLICY.sleep = lambda s: None
    try:
        with tempfile.TemporaryDirectory() as d:
            return [run_case(mod, data, c, tmp or Path(d)) for c in data["cases"]]
    finally:
        guard.resolve = guard_resolve
        geo.POLICY.reset()


def summary(rows: list[dict]) -> dict:
    return {
        "cases": len(rows),
        "right": sum(r["ok"] for r in rows),
        "out_of_context_shown": sum(len(r["out_of_context"]) for r in rows),
        "world_lookups_for_a_kind": sum(len(r["world_lookups"]) for r in rows),
        "asked_where": sum(r["asked"] for r in rows),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--module", help="another version of birds/harness/tools/places.py")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    rows = run(a.module)
    if a.v:
        for r in rows:
            print(("OK  " if r["ok"] else "BAD ") + json.dumps(r, ensure_ascii=False))
    print(json.dumps(summary(rows), ensure_ascii=False))


if __name__ == "__main__":
    main()
