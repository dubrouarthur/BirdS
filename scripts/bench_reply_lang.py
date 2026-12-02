"""The language Bird answers in, measured on a FIXED set of conversations (tests/fixtures/reply_lang_cases.json).

Owner's report of 02/12/2026: the interface in English, the person wrote « Fais une présentation sur Gérard
Larcher… » then « ajoute des images », and Bird's harness sentences and cards came out in English.

Each conversation is replayed message by message under both interface languages, through the server's own
functions, and the language of each run (``rl``: the model's answer, the harness sentences, the cards, the deck's
language) is compared to the expected one:

- ``before``: the app pinned ``conv_lang`` to the interface's language at the first message (no reading of the text);
  the run language was ``run_lang(message, conv)``;
- ``after``: the server decides the conversation's language from the person's words (``decided_lang``), the app
  stores ``conv_lang`` / ``conv_lang_src`` of the ``user`` event and sends them back; the run language is
  ``turn_lang`` (the deciding turn takes it, later turns ``run_lang(message, conv)``);
- ``oldapp``: the new server with a tab still running the app of before 02/12/2026 across the deploy (it sends the
  interface's language as ``conv_lang`` every turn, with no ``conv_lang_src``, and ignores the user event).

Also counted:

- ``persona_changes``: the turns where the conversation's language (the persona, the cached prompt prefix) changes
  after it was first sent with a value read in the text (must stay 0);
- ``persona_changes_all``: every change from the first turn on, including the conversations that open with nothing
  decidable (« ok », « Gérard Larcher ») and switch once, at the first message that says the language.

The bench replays the person's raw text; the app sends back past turns as ``turn.sent`` (notes and image
transcriptions appended), which ``decided_lang`` reads through ``own_words`` (the notes removed; tested in
tests/test_reply_lang.py).

    .venv/bin/python scripts/bench_reply_lang.py [--mode before|after|oldapp|both|all] [--out file.json] [-v]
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


def replay(msgs: list[str], ui: str, mode: str) -> tuple[list[str], int, int]:
    """The run language of each message, the persona changes after a decision read in the text, and all of them."""
    stored, src = None, None  # the app's conv.lang, conv.langFrom
    history: list[dict] = []
    out, changes, changes_all, sent_decided, prev = [], 0, 0, None, None
    for text in msgs:
        history = [*history, {"role": "user", "content": text}]
        if mode == "before":
            stored = stored or ui  # app.js: pinned from the interface at the first send
            conv = stored
            decided = True
            rl = run_lang_before(text, conv)
        else:
            if mode == "oldapp":
                stored, src = ui, None  # the old app: the interface's language every turn, the user event ignored
            request = SimpleNamespace(conv_lang=stored, conv_lang_src=src, messages=history, lang=ui)
            conv = conv_lang(request)
            rl = turn_lang(request, conv)
            decided = decided_lang(stored, history, ui, src)
            if mode == "after":
                stored, src = conv, ("text" if decided else "ui")  # conv_lang, conv_lang_src of the « user » event
        if sent_decided is not None and conv != sent_decided:
            changes += 1
        if prev is not None and conv != prev:
            changes_all += 1
        prev = conv
        if decided and sent_decided is None:
            sent_decided = conv
        out.append(rl)
        history.append({"role": "assistant", "content": "…"})
    return out, changes, changes_all


def measure(mode: str, verbose: bool = False) -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    res: dict = {"mode": mode, "by_ui": {}, "by_set": {}, "failures": []}
    for ui in ("fr", "en"):
        ok = total = first_ok = first_total = follow_ok = follow_total = changes = changes_all = 0
        for case in cases:
            got, ch, ch_all = replay(case["msgs"], ui, mode)
            changes += ch
            changes_all += ch_all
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
                            "followups": [follow_ok, follow_total], "persona_changes": changes,
                            "persona_changes_all": changes_all}  # fmt: skip
    res["ok"] = sum(v["ok"] for v in res["by_ui"].values())
    res["total"] = sum(v["total"] for v in res["by_ui"].values())
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("before", "after", "oldapp", "both", "all"), default="all")
    ap.add_argument("--out")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    modes = {"both": ("before", "after"), "all": ("before", "after", "oldapp")}.get(a.mode, (a.mode,))
    results = [measure(m, a.verbose) for m in modes]
    n_msgs = sum(len(c["msgs"]) for c in json.loads(CASES.read_text(encoding="utf-8"))["cases"])
    print(f"{n_msgs} messages, {len(json.loads(CASES.read_text(encoding='utf-8'))['cases'])} conversations, x 2 UI")
    for r in results:
        line = f"{r['mode']:6}  {r['ok']}/{r['total']}"
        for ui, v in r["by_ui"].items():
            line += (f"  | ui={ui}: {v['ok']}/{v['total']} (first {v['first'][0]}/{v['first'][1]}, follow-ups "
                     f"{v['followups'][0]}/{v['followups'][1]}, persona changes {v['persona_changes']}"
                     f" / all {v['persona_changes_all']})")  # fmt: skip
        line += "  | " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in r["by_set"].items())
        print(line)
    if a.out:
        Path(a.out).write_text(json.dumps(results if len(results) > 1 else results[0], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
