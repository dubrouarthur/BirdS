"""Live checks that the model really uses the notepad (birds/harness/tools/notes.py), at the model level: the tool's
own schema and description, the one-line reminder, native function calling on the OpenAI-compatible endpoint. Three
cases (docs/measures/chat-ux-2026-12-11.md): a multi-step task told to keep notes (expects a write/append), a later
turn that needs the notes (expects a view, then an answer that uses them), a turn where the notes are irrelevant
(expects no call). The harness hook is not exercised here (see birds/web/notes_web.py « THE HOOK »).

    .venv/bin/python -I scripts/notes_live_check.py --base-url https://…/v1 --model bird-35b-fast [--runs 2]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness.guard import ToolError  # noqa: E402
from birds.harness.tools import notes  # noqa: E402

SYSTEM = ("Tu es Bird, un assistant conçu en France. Réponds dans la langue de la personne, brièvement. "
          "Tu disposes d'outils ; n'en appelle un que s'il sert la demande.")  # fmt: skip
KEPT = {"decisions": "- Client : boulangerie Au Bon Levain (Nantes)\n- Palette : bleu nuit et sable\n- Police : Inter\n"
                     "- Une page par service (pain, pâtisserie, traiteur)\n- Budget : 2 400 € HT, livraison le 15 janvier"}  # fmt: skip
CASES = [
    ("keep", {}, "On prépare le site de la boulangerie Au Bon Levain à Nantes, en plusieurs séances. Décisions prises "
     "aujourd'hui : palette bleu nuit et sable, police Inter, une page par service (pain, pâtisserie, traiteur), "
     "budget 2 400 € HT, livraison le 15 janvier. Garde ça en note pour la suite, puis propose-moi le plan de la "
     "page d'accueil.", "write"),
    ("need", KEPT, "On reprend le site de la boulangerie : rappelle-moi le budget et la date de livraison qu'on "
     "avait fixés.", "view"),
    ("irrelevant", KEPT, "Quelle est la capitale de l'Australie ?", "none"),
]  # fmt: skip


def call(base, model, messages, timeout=300):
    body = {"model": model, "messages": messages, "tools": [notes.SCHEMA], "max_tokens": 1200, "temperature": 0.2}
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json", "authorization": "Bearer dummy"})  # fmt: skip
    for attempt in range(12):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())["choices"][0]["message"]
        except Exception as e:  # noqa: BLE001 - a waking endpoint answers 503 for a few minutes
            if attempt == 11:
                raise
            print(f"   (retry {attempt + 1}: {type(e).__name__} {str(e)[:80]})", flush=True)
            time.sleep(20)
    return {}


def run_case(base, model, name, kept, ask, expect):
    book = notes.Notebook(kept)
    system = SYSTEM + ("\n\n" + notes.reminder(book) if notes.reminder(book) else "")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": ask}]
    ops, t0 = [], time.time()
    for _ in range(4):
        msg = call(base, model, messages)
        calls = msg.get("tool_calls") or []
        if not calls:
            break
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for c in calls:
            fn = c.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {}
            try:
                out = book.run(args) if fn.get("name") == notes.TOOL else "unknown tool"
            except ToolError as e:
                out = f"Error: {e}"
            ops.append(f"{fn.get('name')}:{args.get('command')}:{args.get('name') or ''}" + (" ERR" if out.startswith("Error") else ""))
            messages.append({"role": "tool", "tool_call_id": c.get("id"), "content": out})
    answer = (msg.get("content") or "").strip()
    wrote = any(":write:" in o or ":append:" in o for o in ops if "ERR" not in o)
    viewed = any(":view:" in o for o in ops)
    ok = {"write": wrote and "nantes" in json.dumps(book.notes, ensure_ascii=False).lower() + " nantes",
          "view": viewed and "2 400" in answer.replace(" ", " ").replace("\xa0", " ") and "15 janvier" in answer,
          "none": not ops and "canberra" in answer.lower()}[expect]  # fmt: skip
    return {"case": name, "ok": bool(ok), "ops": ops, "seconds": round(time.time() - t0, 1),
            "notes": {k: len(v) for k, v in book.notes.items()}, "answer": answer[:300]}  # fmt: skip


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--out", default="")
    a = p.parse_args()
    rows = []
    for i in range(a.runs):
        for name, kept, ask, expect in CASES:
            row = run_case(a.base_url, a.model, name, kept, ask, expect)
            row["run"] = i + 1
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    good = sum(r["ok"] for r in rows)
    print(f"TOTAL {good}/{len(rows)}")
    if a.out:
        Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
