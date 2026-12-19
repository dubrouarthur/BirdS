"""Fingerprint of everything the Bird S 4B canvas path sends to its model: prompts, schemas, budgets.

The free canvas of the larger model (birds/canvas/free.py) must leave the 4B path byte-identical. This script hashes
(1) every module-level constant (str, dict, tuple, list, int, float) of the canvas modules that write prompts or
budgets, and (2) the prompts rendered for a fixed set of requests (single generation, progressive plan, schema and
slide/section writing, budgets, depth profiles) through the 4B entry points (``free`` off). The digest is compared
with the one recorded on the base commit (``--check``), in tests/test_canvas_free.py and scripts/free_canvas_eval.py.

    .venv/bin/python scripts/canvas_4b_fingerprint.py            # print the digest
    .venv/bin/python scripts/canvas_4b_fingerprint.py --items    # and the hash of every item
    .venv/bin/python scripts/canvas_4b_fingerprint.py --check    # exit 1 when it differs from BASELINE
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# recorded on dc86cc9 (claude/hopeful-cray-drzc5i, before the free canvas), with this same script: 305fff1f…;
# recorded again on 20ae707 (claude/hopeful-cray-drzc5i, 10/12/2026) once the chart-of-the-request renders were added
# (same digest on the documents branch: the 4B prompt keeps its chart request)
# Recomputed on the unmodified mobile release 2005e31. Compared to 01b2f3d
# (d596ed5a…), only birds.canvas.turn.CODE_PATCH changed in 5c54b8a, to preserve
# linked styles and scripts when editing a website. All 134 other items match.
PRE_DIRECTION_BASELINE = "9133eaeb4520b339e4d70cf373f1523afab5641e4bade3b257d3cb5def4c8468"
# Production 31b317be, reproduced on df7e3878. The only change in 135 entries is the optional
# investor-deck direction in turn_message. The test verifies both generations of the fingerprint.
BASELINE = "4bb8f05fdc924eff6ee5e0d08afa042cb49e11f4c75a63ea563a6f959cfa3367"

MODULES = ("birds.canvas.turn", "birds.canvas.progressive", "birds.canvas.patch", "birds.canvas.docops",
           "birds.canvas.templates", "birds.canvas.pictures", "birds.canvas.layouts")  # fmt: skip
REQUESTS = (
    ("deck", "fr", "Fais une présentation sur le vélo en ville pour le conseil municipal"),
    ("deck", "en", "Make a 10-slide investor deck for a bike delivery start-up"),
    ("doc", "fr", "Rédige un rapport de 20 pages sur la rénovation énergétique des écoles"),
    ("doc", "en", "Write a one-page product sheet for our solar charger"),
)


def _json(v) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, default=repr)


def items() -> dict[str, str]:
    import importlib

    out: dict[str, str] = {}
    for name in MODULES:
        mod = importlib.import_module(name)
        for k in sorted(vars(mod)):
            v = getattr(mod, k)
            if k.startswith("__") or not isinstance(v, str | dict | tuple | list | int | float) or isinstance(v, bool):
                continue
            if "FREE" in k:
                continue  # the larger model's own prompts and budgets (birds/canvas/free.py), not the 4B's
            out[f"{name}.{k}"] = _json(v)
    from birds.canvas import progressive as pg
    from birds.canvas import turn

    for kind, lang, words in REQUESTS:
        p = turn.Plan(mode="create", kind=kind, aid="a1")
        out[f"render.turn_message.{kind}.{lang}.{words[:12]}"] = turn.turn_message(p, words, lang)
        out[f"render.answer_tokens.{kind}"] = str(turn.answer_tokens(p))
        out[f"render.plan_message.{kind}.{lang}.{words[:12]}"] = pg.plan_message(words, kind, lang)
        out[f"render.schema.{kind}.{words[:12]}"] = _json(pg.schema(kind, words))
        o = pg.Outline(kind=kind, title="T", audience="A", message="M",
                       items=[pg.Item(title="Un", intent="I", visual="kpi"), pg.Item(title="Deux", visual="steps")])
        for deep in (False, True):
            out[f"render.write_message.{kind}.{lang}.{deep}.{words[:12]}"] = pg.write_message(
                o, 0, words, lang, pg.Gathered(), deep=deep)
        # a chart of the request's figures, with and without a figure in the request (12/2026: the free canvas
        # drops it without a figure; the 4B prompt must not change)
        oc = pg.Outline(kind=kind, title="T", audience="A", message="M",
                        items=[pg.Item(title="Trois", intent="I", visual="chart", data="request")])
        for ask in (words, words + " : 120 clients, 40 k€"):
            out[f"render.write_message_chart.{kind}.{lang}.{ask[:12]}.{ask[-3:]}"] = pg.write_message(
                oc, 0, ask, lang, pg.Gathered())
        out[f"render.bounds.{kind}.{words[:12]}"] = str(pg.bounds(kind, words))
        for level in ("hirondelle", "faucon", "chouette", "albatros"):
            out[f"render.depth.{kind}.{level}"] = repr(pg.depth_profile(kind, level))
    return out


def digest(found: dict[str, str] | None = None) -> str:
    found = found if found is not None else items()
    h = hashlib.sha256()
    for k in sorted(found):
        h.update(k.encode() + b"\0" + found[k].encode() + b"\0")
    return h.hexdigest()


def main() -> int:
    found = items()
    d = digest(found)
    if "--check" in sys.argv:
        ok = d == BASELINE
        print(("ok" if ok else "DIFFERS"), d, f"({len(found)} items)")
        return 0 if ok else 1
    if "--items" in sys.argv:
        for k in sorted(found):
            print(hashlib.sha256(found[k].encode()).hexdigest()[:12], k)
    print(d, f"({len(found)} items)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
