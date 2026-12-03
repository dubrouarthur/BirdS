"""Bird's drawings on the live model (BIRD_BASE_URL, BIRD_MODEL, BIRD_API_KEY): the router and the composer, scored.

- ``router``: the router prompt (birds/harness/router.py messages, the catalogue with draw_scene) on the drawing
  family's asks and look-alikes (scripts/bench_draw.py DRAW_YES, DRAW_NO), schema enforced, thinking off; then the
  harness's own checks (validate: grounding and veto). Scores: drawing chosen on the yes, never kept on the no.
- ``compose``: the composer (birds/harness/tools/draw.py messages, draw.SCHEMA) on DRAW_YES: valid (checked), the
  named kinds present before the anchoring guard, a sensible layout (sky things above the horizon, ground things on
  it), seconds; each scene saved for a look (``--shots DIR`` writes the SVG files).
- ``edit``: the A/B of the spec: the same change asked as an ops patch (draw.OP_SCHEMA) and as a whole new scene.

Chat completions with ``chat_template_kwargs.enable_thinking = false`` and ``structured_outputs.json`` (vLLM), so the
model's chat template is applied by the server. Results in bench/draw_live.json; the numbers go to docs/HARNESS.md.

    BIRD_BASE_URL=… BIRD_MODEL=adubrou/Bird-S-4B .venv/bin/python scripts/bench_draw_live.py [router|compose|edit]
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_draw as B  # noqa: E402

from birds.harness import catalog  # noqa: E402
from birds.harness import draw as D  # noqa: E402
from birds.harness import router as R  # noqa: E402
from birds.harness.tools import draw as T  # noqa: E402

URL = os.environ.get("BIRD_BASE_URL", "").rstrip("/") + "/chat/completions"
MODEL = os.environ.get("BIRD_MODEL", "adubrou/Bird-S-4B")


def chat(messages: list[dict], schema: dict | None, max_tokens: int) -> tuple[str, float, dict]:
    body = {"model": MODEL, "messages": messages, "temperature": 0, "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False}}  # fmt: skip
    if schema:
        body["structured_outputs"] = {"json": schema}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {
        "Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("BIRD_API_KEY", "x")})
    t = time.monotonic()
    for attempt in range(3):
        try:
            r = json.load(urllib.request.urlopen(req, timeout=120))
            return r["choices"][0]["message"]["content"] or "", time.monotonic() - t, r.get("usage") or {}
        except Exception as e:  # noqa: BLE001 - a waking endpoint: retried twice
            if attempt == 2:
                return f"ERROR {type(e).__name__}: {e}", time.monotonic() - t, {}
            time.sleep(5)
    return "", 0.0, {}


def router(lang_of=B._lang) -> dict:
    rows = []
    names = {m.name for m in catalog.MODULES if m.available}
    for label, items in (("yes", [q for q, _ in B.DRAW_YES] + [q for q, _ in B.DRAW_ROUTER_YES]), ("no", B.DRAW_NO)):
        for q in items:
            lang = lang_of(q)
            hints = R.regex_decision(q, lang=lang)
            msgs = R.messages(q, hints=hints, lang=lang, names=names)
            raw, secs, usage = chat(msgs, catalog.decision_schema(names), 120)
            try:
                obj = R.parse_raw(raw)
                d, dropped, vetoed = R.validate(obj, q, names=names, lang=lang)
                model = [m.get("tool") for m in obj.get("modules", []) if isinstance(m, dict)]
            except ValueError:
                d, dropped, vetoed, model = None, [], [], []
            final = d.tools() if d else []
            ok = ("draw_scene" in final) if label == "yes" else ("draw_scene" not in final)
            rows.append({"q": q, "label": label, "model": model, "final": final, "ok": ok, "vetoed": vetoed,
                         "dropped": dropped, "seconds": round(secs, 2), "raw": raw[:300]})  # fmt: skip
            print(f"{'ok  ' if ok else 'FAIL'} [{label}] model={model} final={final} {secs:.1f}s  {q}")
    yes = [r for r in rows if r["label"] == "yes"]
    no = [r for r in rows if r["label"] == "no"]
    out = {"yes": f"{sum(r['ok'] for r in yes)}/{len(yes)}", "no": f"{sum(r['ok'] for r in no)}/{len(no)}",
           "model_picked_on_no": sum("draw_scene" in r["model"] for r in no),
           "median_s": sorted(r["seconds"] for r in rows)[len(rows) // 2]}  # fmt: skip
    print(json.dumps(out))
    return {**out, "rows": rows}


def compose(shots: str = "") -> dict:
    rows = []
    for q, kinds in B.DRAW_YES:
        lang = B._lang(q)
        raw, secs, usage = chat(T.messages(q, lang), D.SCHEMA, T.MAX_TOKENS)
        try:
            obj = R.parse_raw(raw)
            scene, dropped = D.normalize(obj, subject=q, lang=lang)
        except ValueError:
            scene, dropped = None, []
        ok = scene is not None
        have = {i["kind"] for i in scene["items"]} if ok else set()
        named = ok and all(k in have or D._covered(k, have) for k in kinds)
        raw_items = obj.get("items", []) if ok and isinstance(obj, dict) else []
        # the layout as the model wrote it (before the harness's ground snap and sun lift)
        sane = ok and all(not (D.kind_of(i.get("kind")) in D.L.SKY_KINDS and float(i.get("y", 0)) > D.HORIZON + 2)
                          and not (D.kind_of(i.get("kind")) in D.L.GROUND_KINDS and float(i.get("y", 99)) < D.HORIZON - 2)
                          for i in raw_items if isinstance(i, dict) and D.kind_of(i.get("kind")))  # fmt: skip
        final, added = (D.anchor(scene, q, lang) if ok else (None, []))
        rows.append({"q": q, "valid": ok, "named": named, "layout": sane, "added_by_guard": added, "dropped": dropped,
                     "seconds": round(secs, 2), "tokens": usage.get("completion_tokens"), "scene": final,
                     "raw": raw[:1200]})  # fmt: skip
        print(f"{'ok ' if ok else 'BAD'} {'named' if named else 'MISS '} {'layout' if sane else 'LAYOUT?'} "
              f"{secs:.1f}s {usage.get('completion_tokens')}t  {q}  {added or ''}")
        if shots and final is not None:
            Path(shots).mkdir(parents=True, exist_ok=True)
            name = "".join(c if c.isalnum() else "-" for c in q)[:50]
            Path(shots, f"{len(rows):02d}-{name}.svg").write_text(
                D.to_svg(D.render(final, title=final["title"], alt=D.describe(final, lang)), standalone=True))
    k = len(rows)
    out = {"valid": f"{sum(r['valid'] for r in rows)}/{k}", "named_present": f"{sum(r['named'] for r in rows)}/{k}",
           "layout_as_written": f"{sum(r['layout'] for r in rows)}/{k}",
           "named_after_guard": f"{sum(bool(r['scene']) for r in rows)}/{k}",
           "median_s": sorted(r["seconds"] for r in rows)[k // 2],
           "median_tokens": sorted(r["tokens"] or 0 for r in rows)[k // 2]}  # fmt: skip
    print(json.dumps(out))
    return {**out, "rows": rows}


EDIT_AB = [
    ("dessine une maison avec un jardin, un arbre et un soleil", "ajoute un arbre à gauche et mets le soleil en jaune"),
    ("dessine-moi un mouton", "donne-lui un ami : un chien à droite"),
    ("draw a red car on a road", "make the car blue and add a tree"),
]


def edit() -> dict:
    rows = []
    for first, words in EDIT_AB:
        lang = B._lang(first)
        scene = D.compose_rules(first, lang=lang)
        raw, secs, _ = chat(T.op_messages(words, scene, lang), D.OP_SCHEMA, T.MAX_OPS_TOKENS)
        try:
            ops = R.parse_raw(raw).get("ops")
            patched, _ = D.apply_ops(scene, ops)
        except (ValueError, AttributeError):
            patched = None
        whole_msgs = T.messages(f"{first}. Puis : {words}" if lang == "fr" else f"{first}. Then: {words}", lang)
        raw2, secs2, _ = chat(whole_msgs, D.SCHEMA, T.MAX_TOKENS)
        try:
            whole, _ = D.normalize(R.parse_raw(raw2), lang=lang)
        except ValueError:
            whole = None
        rows.append({"first": first, "words": words, "ops": raw[:400], "ops_ok": patched is not None,
                     "ops_s": round(secs, 2), "whole_ok": whole is not None, "whole_s": round(secs2, 2),
                     "ops_scene": patched, "whole_scene": whole})  # fmt: skip
        print(f"ops {'ok' if patched else 'BAD'} {secs:.1f}s | whole {'ok' if whole else 'BAD'} {secs2:.1f}s  {words}")
    return {"rows": rows}


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "compose"
    shots = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--shots=")), "")
    res = {"router": router, "compose": lambda: compose(shots), "edit": edit}[what]()
    Path("bench").mkdir(exist_ok=True)
    Path(f"bench/draw_live_{what}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
