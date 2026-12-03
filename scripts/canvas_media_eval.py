"""Offline evaluation of the pictures of canvas pages and documents (evals/canvas_media.json), before / after.

    .venv/bin/python scripts/canvas_media_eval.py                  # this tree
    .venv/bin/python scripts/canvas_media_eval.py --before BASE    # BASE: a copy of an older tree (git archive)

Measures, with no model and no network (the searches are not run: an invented address with nothing found in its
place must be taken out):

- ``plan``: on an open code page, the share of picture asks (« ajoute des images ») for which the harness plans
  the free-licence search steps (subjects from the page; live, Bird's structured plan chooses them), and the false
  plans on other edits;
- ``code``: picture addresses written by the model (recorded shapes) still in the page after the turn — counted
  with one plain instrument on both trees: every address in the files that the person did not write;
- ``docs``: the same in a document whose pictures are written inside a sentence;
- ``fence``: chat answers of a code turn that still hold a code fence (the empty « HTML · Copier » block);
- ``kit``: ``read_file("canvas/kit.css")`` on an open page (live: « échec » twice).

Prints one JSON line per tree; ``--before`` prints both and the deltas.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals" / "canvas_media.json"
_URL = re.compile(r"""(?:https?:)?//[^\s"'`)<>\\]+""")


def _left(text: str, own: list[str]) -> list[str]:
    """Addresses in ``text`` the person did not write (the instrument, the same for both trees)."""
    return [u for u in _URL.findall(text) if not any(u.rstrip("/") == o.rstrip("/") for o in own)
            and not u.startswith("//www.w3.org")]  # fmt: skip


def measure() -> dict:
    from types import SimpleNamespace

    from birds.canvas import code as codefiles
    from birds.canvas import dsl, turn

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    page = cases["page"]
    doc = {"kind": "code", "title": page["title"], "lang": page["lang"], "code": codefiles.make_code(page["files"])}
    try:
        from birds.canvas import codemedia
    except ImportError:
        codemedia = None
    out: dict = {}
    # ---- plan
    need = [c for c in cases["plan_cases"] if c["needs"]]
    other = [c for c in cases["plan_cases"] if not c["needs"]]

    def plans(c) -> bool:
        if codemedia is None:
            return False  # no picture step existed: the model patched blind
        p = turn.plan(c["words"], {"aid": "a1", "version": 3, "doc": doc}, c["lang"])
        return bool(p and p.mode == "patch" and codemedia.wants(c["words"]) and codemedia.by_rule(page["files"]))

    out["plan"] = {"asks": len(need), "planned": sum(plans(c) for c in need),
                   "others": len(other), "false_plans": sum(plans(c) for c in other)}  # fmt: skip
    # ---- code: the model's answers, through the turn's pipeline
    try:
        from birds.web import canvas_web
    except Exception:  # noqa: BLE001 - an older tree may not import the same way
        canvas_web = None
    left_total, with_left, own_kept, own_total, fences = 0, 0, 0, 0, 0
    for c in cases["outputs"]:
        p = turn.Plan("patch", "code", "a1", json.loads(json.dumps(doc)), 3)
        new = turn.compute_for(p, c["user"], "fr")(c["answer"])
        if new is None:
            continue
        if canvas_web is not None and hasattr(canvas_web, "guard_code_pictures"):
            ctx = SimpleNamespace(seconds_left=lambda: 0.0, emit=lambda ev: None)
            run = SimpleNamespace(sources=[])
            canvas_web.guard_code_pictures(ctx, p, new, run, c["user"], [], "fr", "server", None,
                                           canvas_web.CodePictures(), [])  # fmt: skip
        text = "\n".join(f["text"] for f in codefiles.files_of(new))
        own = c.get("own") or []
        left = _left(text, own)
        left_total += len(left)
        with_left += bool(left)
        own_total += len(own)
        own_kept += sum(o in text for o in own)
        found = codefiles.parse_files(c["answer"])
        said = turn.chat_text("code", new, "fr", found["before"], found["after"], verb="patch", version=4,
                              changes=[])  # fmt: skip
        fences += "```" in said
    n = len(cases["outputs"])
    out["code"] = {"answers": n, "addresses_left": left_total, "answers_with_invented": with_left,
                   "own_kept": f"{own_kept}/{own_total}"}  # fmt: skip
    out["fence"] = {"answers": n, "with_fence": fences}
    # ---- docs
    d_left, d_with, d_pics = 0, 0, 0
    for c in cases["docs"]:
        parsed = dsl.parse(c["text"], "doc", "fr", [])
        flat = json.dumps(parsed, ensure_ascii=False)
        left = _left(flat, [])
        d_left += len(left)
        d_with += bool(left)
        d_pics += sum(1 for b in parsed["blocks"] for x in b["parts"] if x["t"] == "image")
    out["docs"] = {"docs": len(cases["docs"]), "addresses_left": d_left, "docs_with_invented": d_with,
                   "picture_searches": d_pics}  # fmt: skip
    # ---- canvas/kit.css readable
    from birds.harness.tools import files as ftools

    kit = {"name": "kit.css", "lang": "css", "text": "/* kit.css — le kit de Bird */\n:root{--bg:#fff}\n" * 300}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "canvas"
        root.mkdir()
        if canvas_web is not None and hasattr(canvas_web, "materialize"):
            canvas_web.materialize({"aid": "a1", "version": 1, "doc": {**doc, "code": codefiles.make_code(
                [*page["files"], kit])}}, tmp)  # fmt: skip
        ctx = SimpleNamespace(workspace=Path(tmp), config=SimpleNamespace(max_file_bytes=2_000_000), attached=False,
                              files=[])  # fmt: skip
        reads = {}
        for path in ("canvas/kit.css", "canvas/style.css", "canvas/script.js", "canvas/index.html"):
            try:
                reads[path] = len(ftools.read_file({"path": path}, ctx))
            except Exception as e:  # noqa: BLE001
                reads[path] = f"error: {str(e)[:60]}"
    out["kit"] = reads
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", help="a copy of an older tree (its birds/ package)")
    ap.add_argument("--json", action="store_true", help="measure this interpreter's tree, one JSON line")
    a = ap.parse_args()
    if a.json:
        print(json.dumps(measure(), ensure_ascii=False))
        return
    env = dict(os.environ)
    rows = {}
    for name, root in (("before", a.before), ("after", str(ROOT))):
        if not root:
            continue
        env["PYTHONPATH"] = root
        r = subprocess.run([sys.executable, __file__, "--json"], capture_output=True, text=True, env=env, cwd=root,
                           check=False)  # fmt: skip
        if r.returncode:
            print(r.stderr[-2000:], file=sys.stderr)
            raise SystemExit(r.returncode)
        rows[name] = json.loads(r.stdout.strip().splitlines()[-1])
    print(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
