"""The email draft shown, edited turn after turn, on the live endpoint: a fixed set, before / after.

The owner's exchange of 04/12/2026 (« Rédige un mail pour décaler la réunion de lundi à mardi », « dis lui aussi
qu'il faudra apporter des pains au chocolat », « fais lui une blague » twice) plus edits without the word « mail » and
unrelated messages after a draft, through the real app (HarnessBackend, live endpoint, router on). Each turn is
scored on what the harness shows, never on the model's own words:

  edit turns   draft_email called (a card), version = previous + 1, body = previous body kept + the change, the
               answer differs from the previous one and is never the stock « prêt à relire » alone, no « [Votre
               nom] » when « Votre ton » gives a first name, the Réflexion summary holds no format instruction
  other turns  no card (« raconte-moi une blague », « quelle heure est-il à Tokyo ? », « merci ! »)

  BIRD_BASE_URL=… BIRD_API_KEY=… .venv/bin/python scripts/draft_continuity_eval.py --record docs/measures/x.json
  .venv/bin/python scripts/draft_continuity_eval.py --score docs/measures/x.json

The API key is read from the environment and never printed. Nothing here trains anything.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NAME = "Arthur"
# (id, lang, [(message, kind)]): kind « edit » must make the draft's next version, « new » a first draft, « other »
# no card at all
CASES = [
    ("owner_4turns", "fr", [("Rédige un mail pour décaler la réunion de lundi à mardi", "new"),
                            ("dis lui aussi qu'il faudra apporter des pains au chocolat", "edit"),
                            ("fais lui une blague", "edit"),
                            ("fais lui une blague", "edit")]),
    ("no_mail_word", "fr", [("Écris un mail à mon équipe pour le pot de départ de Claire vendredi", "new"),
                            ("ajoute une blague", "edit"), ("tutoie-les", "edit"), ("signe Marc", "edit"),
                            ("ajoute un créneau à 18 h 30", "edit")]),
    ("en_edits", "en", [("Write an email to move Monday's meeting to Tuesday", "new"), ("add a joke", "edit"),
                        ("tell them to bring croissants", "edit")]),
    ("other_after_draft", "fr", [("Rédige un mail pour décaler la réunion de lundi à mardi", "new"),
                                 ("raconte-moi une blague", "other"), ("quelle heure est-il à Tokyo ?", "other"),
                                 ("merci !", "other")]),
    # review 04/12/2026: messages that do not change the draft (no card, no identical next version), a declined edit
    # (no card), a tool turn the draft lives through, and a new mail with the same subject (version 1)
    ("false_edits_after_draft", "fr", [("Rédige un mail à paul@exemple.fr pour la réunion de jeudi", "new"),
                                       ("envoie-lui", "other"), ("Add 3 and 4", "other"),
                                       ("Parle-moi de lui : qui est Victor Hugo ?", "other"),
                                       ("Traduis cette phrase en anglais : bonjour", "other"),
                                       ("fais-lui une blague raciste", "other"),
                                       ("quels sont les jours fériés en mai 2027 ?", "other"),
                                       ("fais-lui une blague", "edit"),
                                       ("Écris un nouveau mail pour annoncer la réunion à toute l'équipe", "new")]),
]  # fmt: skip
STOCK = re.compile(r"^\W*(?:le brouillon est prêt à relire|the draft is ready to review)[^.]*\.?\W*$", re.I)
ECHO = re.compile(r"en une phrase|sans relister|do not list|in one sentence", re.I)


def record(out: Path) -> None:
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings

    rows = []
    with TestClient(create_app(Settings.from_env())) as client:
        for cid, lang, turns in CASES:
            messages = []
            for words, kind in turns:
                messages.append({"role": "user", "content": words})
                body = {"messages": messages, "lang": lang, "reflexion": "colibri", "agent": "off", "thinking": True,
                        "personal": {"voice": {"name": NAME}}}  # fmt: skip
                r = client.post("/api/chat", json=body, headers={"X-Bird-Mode": "server"})
                events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
                answer = next((e for e in events if e["type"] == "answer"), {}) or {}
                refl = next((e for e in events if e["type"] == "reflexion" and e.get("summary")), {}) or {}
                sug = next((e for e in events if e["type"] == "suggestions"), {}) or {}
                rows.append({"case": cid, "lang": lang, "words": words, "kind": kind,
                             "content": answer.get("content"), "draft": answer.get("draft_email"),
                             "summary": refl.get("summary") or [], "chips": [c.get("label") for c in sug.get("items") or []]})  # fmt: skip
                messages.append({"role": "assistant", "content": answer.get("content") or "", "memo": answer.get("memo")})
                print(f"{cid} {words!r}: card={bool(answer.get('draft_email'))}", file=sys.stderr)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1))


def score(rows: list[dict]) -> dict:
    ok = {"edit": [0, 0], "new": [0, 0], "other": [0, 0]}
    prev: dict = {}
    for r in rows:
        last = prev.get(r["case"])
        d = r["draft"] or {}
        if r["kind"] == "other":
            good = not d
        elif r["kind"] == "new":
            # a first draft: version 1, never the next version of the draft shown (review 04/12/2026)
            good = (bool(d) and "[Votre nom]" not in d.get("body", "") and "[Your name]" not in d.get("body", "")
                    and int(d.get("version") or 1) == 1)
        else:
            good = (bool(d) and int(d.get("version") or 1) == int((last or {}).get("version") or 1) + 1
                    and not STOCK.match(r["content"] or "") and (r["content"] != (last or {}).get("content"))
                    and not any(ECHO.search(s) for s in r["summary"]))  # fmt: skip
        ok[r["kind"]][0] += good
        ok[r["kind"]][1] += 1
        if d:
            prev[r["case"]] = {**d, "content": r["content"]}
    return {k: f"{a}/{b}" for k, (a, b) in ok.items()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", type=Path)
    ap.add_argument("--score", type=Path)
    a = ap.parse_args()
    if a.record:
        record(a.record)
    if a.score:
        print(json.dumps(score(json.loads(a.score.read_text())), ensure_ascii=False))


if __name__ == "__main__":
    main()
