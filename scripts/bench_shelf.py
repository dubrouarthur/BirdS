"""Outils à la demande (birds/harness/toolshelf.py): the trigger bench's family of the shelf (scripts/trigger_bench.py).

When the router decides no module for an ask that needs one (a miss), the tool used to be withheld for the turn: the
model could not reach it (Bird 35B's router decides alone: its decision replaces the parsers'). With the shelf (Bird
35B's profile), every module the turn did not route in is named on it and the model may load it. This family scores,
for asks of the module families (weather, places, QR codes, routes, fuel, known risks, air, tap water), whether the
tool the ask needs is REACHABLE on a router miss: on the shelf. The parsers' own path (router off) is unchanged and
reported too. The « no » side: a module the router vetoed is never put on the shelf, the
tools that need their own checks (the console, file jobs, an edit of the chart shown) never are, and the shelf is off
for Bird S 4B (its trained tool block stays byte for byte the same).

No network, no model. Run alone: ``.venv/bin/python scripts/bench_shelf.py`` (reachability with the shelf off / on).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_air  # noqa: E402
import bench_fuel  # noqa: E402
import bench_qr  # noqa: E402
import bench_risks  # noqa: E402
import bench_route  # noqa: E402
import bench_water  # noqa: E402

from birds.harness import intents, models, opendata_intents, toolshelf  # noqa: E402
from birds.tools import BIRD_TOOL_NAMES, EXTRA_TOOL_NAMES, PRODUCT_TOOLS  # noqa: E402

_WEATHER = ["météo à Lyon demain", "il va pleuvoir à Nantes ?", "weather in London tomorrow",
            "va-t-il neiger à Chamonix samedi ?", "do I need an umbrella in Paris tomorrow?"]  # fmt: skip
_PLACES = ["où est la tour Eiffel ?", "restaurants près de la gare de Lyon", "trouve-moi une pharmacie à Nantes",
           "coffee shops near Times Square", "localise le stade de France"]  # fmt: skip


def _asks() -> list[tuple[str, str]]:
    out = [(q, "get_weather") for q in _WEATHER] + [(q, "find_places") for q in _PLACES]
    out += [(q, "make_qr") for q, _ in bench_qr.QR_YES[:6]]
    out += [(q, "route_travel") for q, *_ in bench_route.ROUTE_YES[:6]]
    out += [(q, "fuel_prices") for q, _ in bench_fuel.FUEL_YES[:6]]
    out += [(q, "natural_risks") for q, _ in bench_risks.RISKS_YES[:6]]
    out += [(q, "air_quality") for q, _ in bench_air.AIR_YES[:6]]
    out += [(q, "water_quality") for q, _ in bench_water.WATER_YES[:6]]
    return out


ASKS = _asks()
SHELF_YES = [f"{tool} ← {q}" for q, tool in ASKS]
_BY = {f"{tool} ← {q}": (q, tool) for q, tool in ASKS}


def _routed_in(q: str) -> set[str]:
    lang = "en" if any(w in q.lower().split() for w in ("the", "in", "near", "make", "do", "how")) else "fr"
    found = opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)
    return {i.tool for i in found}


def reachable(item: str, shelf_on: bool = True, miss: bool = True) -> bool:
    """The tool is offered (routed in) or, with the shelf, named on it. ``miss``: the router decided no module (its
    decision replaces the parsers'); else the parsers route (router off)."""
    q, tool = _BY[item]
    routed = set() if miss else _routed_in(q)
    if tool in routed:
        return True
    if not shelf_on:
        return False
    dormant = set(EXTRA_TOOL_NAMES) - {"make_chart"} - routed
    shelf = toolshelf.Shelf.make(PRODUCT_TOOLS, set(BIRD_TOOL_NAMES) | routed, dormant, keep=routed)
    return tool in shelf.waiting()


# the « no » side: (what, check) where check() True means the shelf did something it must never do
SHELF_NO = ["vetoed module announced", "console announced", "file job announced", "chart edit announced",
            "Bird S 4B shelf on", "Bird 35B shelf off"]  # fmt: skip


def touched(item: str) -> bool:
    every = set(EXTRA_TOOL_NAMES)
    if item == "vetoed module announced":  # the agent removes the vetoed ones before it builds the shelf
        shelf = toolshelf.Shelf.make(PRODUCT_TOOLS, set(BIRD_TOOL_NAMES), every - {"find_places"})
        return "find_places" in shelf.waiting()
    if item in ("console announced", "file job announced", "chart edit announced"):
        name = {"console announced": "run_command", "file job announced": "file_job",
                "chart edit announced": "edit_chart"}[item]  # fmt: skip
        return name in toolshelf.Shelf.make(PRODUCT_TOOLS, set(BIRD_TOOL_NAMES), every).waiting()
    if item == "Bird S 4B shelf on":
        return bool(models.BIRD_S_4B.config().get("defer_tools"))
    if item == "Bird 35B shelf off":
        return not models.BIRD_35B_FAST.config().get("defer_tools")
    return True


def main() -> int:
    n = len(SHELF_YES)
    off, on = (sum(reachable(x, s) for x in SHELF_YES) for s in (False, True))
    print(f"reachable on a router miss: shelf off {off}/{n}, shelf on {on}/{n}")
    p_off, p_on = (sum(reachable(x, s, miss=False) for x in SHELF_YES) for s in (False, True))
    print(f"reachable when the parsers route (router off): shelf off {p_off}/{n}, shelf on {p_on}/{n}")
    bad = [x for x in SHELF_NO if touched(x)]
    print(f"never: {len(SHELF_NO) - len(bad)}/{len(SHELF_NO)}" + (f"  FALSE {bad}" if bad else ""))
    return 0 if on == len(SHELF_YES) and not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
