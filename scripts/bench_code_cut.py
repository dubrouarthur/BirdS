"""Code edits cut by the length limit, measured on a FIXED set through the real web stack (scripted model).

Owner's report of 29/11/2026 (turn 2 of the « vélos cargo » conversation): « améliore le design » rewrote
index.html and style.css, the answer was cut, the truncated file was merged and the chat said « La réponse a été
coupée par la limite de longueur : la fin peut manquer ».

Each case scripts what the model writes on an edit of a fixed two-file page (index.html + a 140-rule style.css)
and where the length limit falls. Counted from the events, the same way before and after:

- ``cut_said``: the answer says the generic « coupée / la fin peut manquer »;
- ``broken``: a file of the result is a truncated copy (shorter than before, the model's rewrite unfinished);
- ``finished``: every change the script holds is in the result;
- ``honest``: when something is left undone, the answer names the file (never silent, never generic).

    .venv/bin/python scripts/bench_code_cut.py [--out docs/measures/code-cut-<date>-<before|after>.json]

The live counterpart (the real model on a 10 kB page) is scripts/canvas_eval.py --only bigpage_design,…
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CSS = "\n".join(f".rule-{i} {{ margin: {i}px; padding: {i}px; color: #23{i % 10}; }}" for i in range(140))
PAGE = ('<!doctype html><html><head><title>Vélos cargo à Paris</title><link rel="stylesheet" href="style.css">'
        "</head><body>\n<h1>Vélos cargo</h1>\n<main>\n<p>Roulez léger.</p>\n</main>\n<footer>Paris</footer>\n</body></html>")  # fmt: skip
HERO = PAGE.replace("<h1>Vélos cargo</h1>", '<header class="hero"><h1>Vélos cargo</h1></header>')
NEW_CSS = ".hero { padding: 4rem 1rem }\n" + CSS
LINES = CSS.split("\n")


def _block(old: str, new: str) -> str:
    return f"<<<<<<< SEARCH\n{old}\n=======\n{new}\n>>>>>>> REPLACE\n"


REST = "```css style.css\n" + _block(LINES[0], ".hero { padding: 4rem 1rem }\n" + LINES[0]) + "```"
# (id, the model's answers in order, which of them the limit cuts, what the result must hold)
CASES = [
    ("whole rewrite of both files, cut in style.css",
     [f"```html index.html\n{HERO}\n```\n```css style.css\n" + "\n".join(NEW_CSS.split("\n")[:60]), REST],
     {0}, {"index.html": ['class="hero"'], "style.css": [".hero { padding", LINES[-1]]}),
    ("whole rewrite of index.html, cut before </html>",
     ["```html index.html\n" + HERO[: HERO.index("<footer>")],
      "```html index.html\n" + _block("<h1>Vélos cargo</h1>", '<header class="hero"><h1>Vélos cargo</h1></header>')
      + "```"],
     {0}, {"index.html": ['class="hero"', "</html>"], "style.css": [LINES[-1]]}),
    ("SEARCH/REPLACE blocks, cut in the third block",
     ["```css style.css\n" + _block(LINES[0], ".hero { padding: 4rem 1rem }\n" + LINES[0])
      + _block(LINES[10], LINES[10] + "\n.card { border-radius: 12px }") + "<<<<<<< SEARCH\n" + LINES[20][:14],
      "```css style.css\n" + _block(LINES[20], LINES[20] + "\n.btn { font-weight: 600 }") + "```"],
     {0}, {"style.css": [".hero { padding", ".card { border-radius", ".btn { font-weight", LINES[-1]]}),
    ("cut twice (the model rewrites the file whole again)",
     [f"```html index.html\n{HERO}\n```\n```css style.css\n" + "\n".join(NEW_CSS.split("\n")[:60]),
      "```css style.css\n" + "\n".join(NEW_CSS.split("\n")[:40])],
     {0, 1}, {"index.html": ['class="hero"'], "style.css": [LINES[-1]], "left": "style.css"}),
    ("cut after the last file was closed (a trailing sentence)",
     [f"```html index.html\n{HERO}\n```\n```css style.css\n{NEW_CSS}\n```\nJ'ai ajouté un en-tête et"],
     {0}, {"index.html": ['class="hero"'], "style.css": [".hero { padding", LINES[-1]]}),
    ("not cut (an ordinary edit)",
     [REST], set(), {"style.css": [".hero { padding", LINES[-1]]}),
]


class _Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"think": enable_thinking, "tools": [t["function"]["name"] for t in tools or []],
                           "messages": messages}, ensure_ascii=False)  # fmt: skip


def run_case(name: str, outputs: list[str], cut: set[int], want: dict) -> dict:
    from fastapi.testclient import TestClient

    from birds.canvas import code
    from birds.harness import FakeClient
    from birds.web import canvas_web
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    class Cut(FakeClient):
        n = 0

        def generate(self, prompt, max_tokens, stop, **kw):
            out = super().generate(prompt, max_tokens, stop, **kw)
            if self.n in cut:
                out["finish_reason"] = "length"
            self.n += 1
            return out

    canvas_web.pick_kit = lambda *a, **k: None
    base = {"v": 1, "kind": "code", "title": "Vélos cargo à Paris", "lang": "fr",
            "code": code.make_code([{"name": "index.html", "lang": "html", "text": PAGE},
                                    {"name": "style.css", "lang": "css", "text": CSS}])}  # fmt: skip
    llm = Cut(outputs)
    app = create_app(Settings(demo_delay=0.0, signing_secret="s" * 32, signing="configured", rate_limit=0),
                     server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test"))  # fmt: skip
    with TestClient(app) as client:
        r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "améliore le design du site"}],
                                           "lang": "fr", "canvas": {"aid": "a0123456789ab", "version": 2,
                                                                    "doc": base, "open": True}})  # fmt: skip
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    final = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
    answer = str(next((e for e in events if e.get("type") == "answer"), {}).get("content") or "")
    files = {f["name"]: f["text"] for f in (final[-1]["doc"] if final else base)["code"]["files"]}
    before = {"index.html": PAGE, "style.css": CSS}
    broken = [n for n, t in files.items() if len(t) < len(before[n]) * 0.9
              or (n == "index.html" and "</html>" not in t)]  # fmt: skip
    left = want.get("left")
    finished = all(all(x in files[n] for x in xs) for n, xs in want.items() if n != "left")
    return {"case": name, "generations": llm.n, "new_version": bool(final),
            "cut_said": "coupée par la limite" in answer or "la fin peut manquer" in answer,
            "broken": broken, "finished": finished and not broken,
            "honest": (left in answer and "continue" in answer.lower()) if left else True,
            "answer": answer[:240]}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = [run_case(*c) for c in CASES]
    for r in rows:
        print(f"{'ok ' if r['finished'] and not r['cut_said'] and r['honest'] else 'BAD'} gen={r['generations']} "
              f"cut_said={r['cut_said']!s:5} broken={r['broken']} {r['case']}")  # fmt: skip
    cut = [r for r in rows if "not cut" not in r["case"]]
    summary = {"cases": len(rows), "cut_cases": len(cut),
               "answers_saying_cut": sum(r["cut_said"] for r in rows),
               "results_with_a_truncated_file": sum(bool(r["broken"]) for r in rows),
               "edits_finished": sum(r["finished"] for r in rows),
               "honest_when_left_undone": sum(r["honest"] for r in rows),
               "generations": sum(r["generations"] for r in rows)}  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n",
                               encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
