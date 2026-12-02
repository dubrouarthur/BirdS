"""The language Bird answers in, measured on a FIXED set of conversations (tests/fixtures/reply_lang_cases.json).

Owner's report of 02/12/2026: the interface in English, the person wrote « Fais une présentation sur Gérard
Larcher… » then « ajoute des images », and Bird's harness sentences and cards came out in English.

Each conversation is replayed message by message under both interface languages, through the server's own
functions, and the language of each run (``rl``: the model's answer, the harness sentences, the cards, the deck's
language) is compared to the expected one:

- ``before``: the app pinned ``conv_lang`` to the interface's language at the first message (no reading of the text);
  the run language was ``run_lang(message, conv)``;
- ``after``: the server decides the conversation's language from the person's words (``decided_lang``), the app
  stores what the ``lang`` event says and sends it back; the run language is ``run_lang(message, conv)``.

Also counted: ``persona_changes``, the turns where the conversation's language (the persona, the cached prompt
prefix) changes after it was first sent with a decided value (must stay 0).

    .venv/bin/python scripts/bench_reply_lang.py [--mode before|after|both] [--out file.json] [-v]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from types import SimpleNamespace  # noqa: E402

from birds.harness.agent import _EN, _FR  # noqa: E402
from birds.web.backends import conv_lang, decided_lang, turn_lang  # noqa: E402

CASES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "reply_lang_cases.json"


def run_lang_before(raw_last: str, conv: str) -> str:
    """``birds.web.backends.run_lang`` as it was before 02/12/2026 (the « before » column)."""
    raw_last = re.sub(r"«[^»]{0,2000}»", " ", raw_last or "")
    n_fr, n_en = len(_FR.findall(raw_last)), len(_EN.findall(raw_last))
    if max(n_fr, n_en) >= 3:
        if n_fr >= 2 * n_en and n_fr > n_en:
            return "fr"
        if n_en >= 2 * n_fr and n_en > n_fr:
            return "en"
    return conv


def replay(msgs: list[str], ui: str, mode: str) -> tuple[list[str], int]:
    """The run language of each message, and how many times the persona changed after a decided turn."""
    stored = None  # the app's conv.lang
    history: list[dict] = []
    out, changes, sent_decided = [], 0, None
    for text in msgs:
        history = [*history, {"role": "user", "content": text}]
        if mode == "before":
            stored = stored or ui  # app.js: pinned from the interface at the first send
            conv = decided = stored
            rl = run_lang_before(text, conv)
        else:
            request = SimpleNamespace(conv_lang=stored, messages=history, lang=ui)  # what /api/chat receives
            conv = conv_lang(request)
            rl = turn_lang(request, conv)
            decided = decided_lang(stored, history, ui)
            if decided:
                stored = decided  # conv_lang of the « user » event
        if sent_decided is not None and conv != sent_decided:
            changes += 1
        if decided and sent_decided is None:
            sent_decided = conv
        out.append(rl)
        history.append({"role": "assistant", "content": "…"})
    return out, changes


def measure(mode: str, verbose: bool = False) -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    res: dict = {"mode": mode, "by_ui": {}, "by_set": {}, "failures": []}
    for ui in ("fr", "en"):
        ok = total = first_ok = first_total = follow_ok = follow_total = changes = 0
        for case in cases:
            got, ch = replay(case["msgs"], ui, mode)
            changes += ch
            for i, (g, e) in enumerate(zip(got, case["expect"], strict=True)):
                want = ui if e == "ui" else e
                hit = g == want
                ok += hit
                total += 1
                bucket = res["by_set"].setdefault(case.get("set", "dev"), [0, 0])
                bucket[0], bucket[1] = bucket[0] + hit, bucket[1] + 1
                if i == 0:
                    first_ok, first_total = first_ok + hit, first_total + 1
                else:
                    follow_ok, follow_total = follow_ok + hit, follow_total + 1
                if not hit:
                    res["failures"].append({"ui": ui, "case": case["id"], "turn": i + 1, "want": want, "got": g})
                    if verbose:
                        print(
                            f"  [{mode} ui={ui}] {case['id']} #{i + 1}: want {want}, got {g}: {case['msgs'][i][:70]!r}"
                        )
        res["by_ui"][ui] = {"ok": ok, "total": total, "first": [first_ok, first_total],
                            "followups": [follow_ok, follow_total], "persona_changes": changes}  # fmt: skip
    res["ok"] = sum(v["ok"] for v in res["by_ui"].values())
    res["total"] = sum(v["total"] for v in res["by_ui"].values())
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("before", "after", "both"), default="both")
    ap.add_argument("--out")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    modes = ("before", "after") if a.mode == "both" else (a.mode,)
    results = [measure(m, a.verbose) for m in modes]
    n_msgs = sum(len(c["msgs"]) for c in json.loads(CASES.read_text(encoding="utf-8"))["cases"])
    print(f"{n_msgs} messages, {len(json.loads(CASES.read_text(encoding='utf-8'))['cases'])} conversations, x 2 UI")
    for r in results:
        line = f"{r['mode']:6}  {r['ok']}/{r['total']}"
        for ui, v in r["by_ui"].items():
            line += (f"  | ui={ui}: {v['ok']}/{v['total']} (first {v['first'][0]}/{v['first'][1]}, follow-ups "
                     f"{v['followups'][0]}/{v['followups'][1]}, persona changes {v['persona_changes']})")  # fmt: skip
        line += "  | " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in r["by_set"].items())
        print(line)
    if a.out:
        Path(a.out).write_text(json.dumps(results if len(results) > 1 else results[0], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
