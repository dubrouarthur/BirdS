"""Write tests/fixtures/canvas_grid.json: grid slides (birds/canvas/grid.py) with what Python decides for each (the
check's reasons, the plan of every cell: rectangle, fill, text colour, sizes). tests/js/canvas-grid.test.mjs runs the
same cases through canvas-grid.js and must find the same: the preview and the .pptx place, size and accept every
grid slide alike.

    .venv/bin/python scripts/grid_fixture.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.canvas import deck_pptx, grid, tokens  # noqa: E402

LONG = "Les centres-villes ferment progressivement aux camionnettes thermiques et les commerçants cherchent " * 2


def _b(*parts, layout="grid"):
    return {"id": "b1", "title": "Titre", "layout": layout, "parts": list(parts)}


def cases() -> list[dict]:
    corp = deck_pptx.PALETTES["corporate"]
    night = deck_pptx.PALETTES["night"]
    yellow = tokens.pptx_palette(tokens.resolve({"base": "corporate", "accent": "#FFD500"})[0])
    grey = {**corp, "accent": "777777", "ink": "777777"}  # neither white, the paper nor near-black reads at 4.5:1
    out = [
        ("two halves", corp, _b({"t": "list", "items": ["Un", "Deux", "Trois"], "ordered": False, "box": [1, 1, 6, 6]},
                                {"t": "image", "query": "bike", "box": [7, 1, 6, 6]})),
        ("heading and list share a soft box", corp,
         _b({"t": "heading", "text": "Pourquoi maintenant", "level": 2, "box": [1, 1, 7, 6], "fill": "soft"},
            {"t": "list", "items": ["Point **gras** [^1]", "  sous-point", "[Lien](https://x.fr) court"],
             "ordered": False, "box": [1, 1, 7, 6], "fill": "soft"},
            {"t": "kpi", "items": [{"value": "1,2 M€", "label": "CA", "delta": "+8 %"}], "box": [8, 1, 5, 3],
             "fill": "accent"},
            {"t": "chart", "type": "bar", "columns": ["", "v"], "rows": [["a", 1], ["b", 2]], "box": [8, 4, 5, 3]})),
        ("night accent fill", night, _b({"t": "text", "text": "Message", "box": [1, 1, 12, 2], "fill": "accent"},
                                        {"t": "quote", "text": "Une citation courte", "by": "Auteur",
                                         "box": [1, 3, 12, 4], "fill": "dark"})),
        ("yellow brand accent", yellow, _b({"t": "callout", "text": "À retenir : trois villes", "box": [1, 1, 4, 3],
                                            "fill": "accent"},
                                           {"t": "table", "rows": [["a", "b"], ["1", "2"], ["3", "4"]],
                                            "box": [5, 1, 8, 6]})),
        ("four kpis", corp, _b({"t": "kpi", "items": [{"value": v, "label": "l", "delta": ""} for v in
                                                      ("12 %", "1 234", "3,5 M€", "x")], "box": [1, 1, 12, 3]},
                               {"t": "text", "text": LONG, "box": [1, 4, 12, 3]})),
        ("overflow", corp, _b({"t": "text", "text": LONG * 3, "box": [1, 1, 3, 1]})),
        ("overlap", corp, _b({"t": "text", "text": "a", "box": [1, 1, 6, 3]}, {"t": "text", "text": "b",
                                                                              "box": [6, 2, 6, 3]})),
        ("unplaced part", corp, _b({"t": "text", "text": "a", "box": [1, 1, 6, 3]}, {"t": "text", "text": "b"})),
        ("chart too small", corp, _b({"t": "chart", "type": "bar", "columns": ["", "v"], "rows": [["a", 1]],
                                      "box": [1, 1, 3, 2]})),
        ("steps cannot sit in a box", corp, _b({"t": "steps", "items": [{"title": "a", "text": "b"}],
                                                "box": [1, 1, 6, 3]})),
        ("image shares its box", corp, _b({"t": "text", "text": "a", "box": [1, 1, 6, 6]},
                                          {"t": "image", "query": "q", "box": [1, 1, 6, 6]})),
        ("unreadable fill", grey, _b({"t": "text", "text": "x", "box": [1, 1, 6, 3], "fill": "accent"})),
        ("no box", corp, _b({"t": "text", "text": "x"})),
        ("full slide heading", corp, _b({"t": "heading", "text": "Un seul message, très grand", "level": 2,
                                         "box": [2, 2, 10, 4]})),
    ]
    rows = []
    for note, pal, b in out:
        why = grid.check(b, pal)
        rows.append({"note": note, "palette": pal, "block": b, "check": why,
                     "plan": grid.plan(b, pal) if not why else []})  # fmt: skip
    return rows


def main() -> int:
    path = ROOT / "tests" / "fixtures" / "canvas_grid.json"
    path.write_text(json.dumps(cases(), ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(path, len(cases()), "cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
