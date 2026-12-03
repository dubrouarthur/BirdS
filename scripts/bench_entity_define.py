"""« C'est quoi un Maine Coon ? » on the first turn: the encyclopedia card (lookup_entity) for a named thing asked as
people type it, never for a term to define or the conversation itself (owner report, production 02/12/2026:
« cest quoi un maine coon » got an answer from memory with invented filler, « C'est quoi Maine Coon ? » two turns later
got the card).

- ``PARSER_YES``: the question words typed loosely (no apostrophe, « c koi », « kesako », "whats", the name first)
  with a name whose form says it is one (capitalised, no « un / a » before it): the parsers prefill the card themselves (trigger bench family
  ``entity_variants``, router family ``entity_variants``).
- ``ROUTER_YES``: a breed, a species, a landmark typed lowercase or after « un / une / a / an »: only the model knows
  it is an encyclopedia entry (router family ``entity_define``, training examples through ``router_data.items``).
- ``NO``: what must never start the card: the conversation or the moment (« c'est quoi ton nom / la suite / ce
  bruit / le problème »), a term to define (« un KPI », « un glossaire »: docs/HARNESS.md, a definition is written),
  small talk, a calculation.
- ``FIXED_SET``: the ~40 definition questions of the before/after measure (docs/measures/fiche-first-turn-*.md),
  case, apostrophes and typos varied; ``python scripts/bench_entity_define.py`` prints the share that gets the
  card per path (parsers alone, router with the labelled decision through the harness's validation and veto).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PARSER_YES = [  # (ask, name): the parsers prefill these
    ("C'est quoi Maine Coon ?", "Maine Coon"),
    ("cest quoi Airbus", "Airbus"),
    ("c koi l'OCDE", "OCDE"),
    ("ckoi Airbus ?", "Airbus"),
    ("qu'est ce que l'Unesco ?", "Unesco"),
    ("Qu est ce que l'Unesco ?", "Unesco"),
    ("Le Maine Coon, c'est quoi ?", "Maine Coon"),
    ("l'OCDE c koi ?", "OCDE"),
    ("kesako l'Unesco ?", "Unesco"),
    ("whats NATO?", "NATO"),
    ("what is the Eiffel Tower?", "Eiffel Tower"),
    ("et c'est quoi la Banque de France ?", "Banque de France"),
]  # fmt: skip

ROUTER_YES = [  # (ask, name): only the model knows these are encyclopedia entries
    ("cest quoi un maine coon", "Maine Coon"),
    ("c'est quoi un Maine Coon ?", "Maine Coon"),  # the user's capitals after « un »: still the model's call
    ("what is a Maine Coon?", "Maine Coon"),
    ("c'est quoi un maine coon ?", "Maine Coon"),
    ("c koi un maine coon", "Maine Coon"),
    ("C'EST QUOI UN MAINE COON", "Maine Coon"),
    ("c'est quoi un mainecoon", "Maine Coon"),
    ("cest quoi un axolotl", "Axolotl"),
    ("c'est quoi un ornithorynque ?", "Ornithorynque"),
    ("qu'est-ce qu'un okapi ?", "Okapi"),
    ("c'est quoi un berger australien ?", "Berger australien"),
    ("c'est quoi le mont saint michel ?", "Mont-Saint-Michel"),
    ("cest quoi la tour eiffel", "Tour Eiffel"),
    ("c'est quoi michelin", "Michelin"),
    ("what is a maine coon", "Maine Coon"),
    ("whats an axolotl", "Axolotl"),
    ("what's a platypus?", "Platypus"),
    ("what is the eiffel tower", "Eiffel Tower"),
]  # fmt: skip

NO = [
    "c'est quoi ton nom ?",
    "cest quoi ton nom",
    "c'est quoi le problème ?",
    "c'est quoi la suite ?",
    "c'est quoi ce bruit ?",
    "c koi ce truc",
    "c'est quoi le mieux pour moi ?",
    "c'est quoi un KPI ?",
    "cest quoi un CDI",
    "c'est quoi un glossaire ?",
    "c'est quoi une hypothèque ?",
    "qu'est-ce qu'une frise chronologique ?",
    "c'est quoi 15 % de 1 200 ?",
    "salut, ça va ?",
    "what's your name?",
    "what is the problem?",
    "what's next?",
    "what is a KPI?",
    "what is 15% of 1,200?",
    # the review of 02/12/2026: a capital typed by habit (first word of the message, Title Case) or after « un » is
    # no sign of a named thing; the parsers leave these to the model, which keeps them out
    "Bon, c'est quoi ?",
    "Alors, c'est quoi ?",
    "Merci, c'est quoi ?",
    "Ok c'est quoi",
    "Et toi, c'est quoi ?",
    "C'est Quoi Un Chat ?",
    "What Is A Cat?",
    "C'est quoi un Kpi ?",
    "c'est quoi une Hypothèque ?",
    "what is a Business Plan?",
    "What is the Matter?",
]

# the fixed measure: ~40 definition questions with variants (yes: the card; no: none)
FIXED_SET = [(q, "yes", n) for q, n in PARSER_YES + ROUTER_YES] + [(q, "no", None) for q in NO]


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return detect_lang(q)


def _card(decision) -> str | None:
    c = decision.get("lookup_entity")
    return str(c.args.get("name")) if c is not None else None


def measure() -> dict:
    """Share of the fixed set that gets the card (yes) or none (no), per path: the parsers alone (router off or
    failed), and the router given the labelled decision (a model that decides right), through the harness's own
    validation, grounding, veto and hybrid merge: what the harness lets through."""
    from birds.harness import router as R

    class Oracle:  # answers every router prompt with the label of its message
        def __init__(self):
            self.want = {}

        def generate(self, prompt, max_tokens, stop, **kw):
            msg = prompt.rsplit("Message", 1)[-1].split(":", 1)[-1].split("<|im_end|>", 1)[0].strip()
            n = self.want.get(" ".join(msg.split()))
            mods = [{"tool": "lookup_entity", "args": {"name": n}}] if n else []
            return {"text": json.dumps({"modules": mods, "agent": "off", "needs_web": False}), "seconds": 0.01}

    from birds.harness.template import TemplateTokenizer

    oracle, tok = Oracle(), TemplateTokenizer()
    for q, label, n in FIXED_SET:
        if label == "yes":
            oracle.want[" ".join(q.split())] = n
    # a model that wrongly asks for the card on every "no" (the words asked about, written as a name: « KPI »,
    # « Ton nom », « Glossaire »): what the harness's guard still stops
    import re

    wrong = Oracle()
    for q, label, _n in FIXED_SET:
        if label != "no":
            continue
        m = re.search(r"(?i)(?:quoi|koi|qu'une?|is|what's)\s+(?:(?:un|une|a|an)\s+)?(.+?)\s*\??$", q)
        x = (m.group(1) if m else q.rstrip(" ?!").split()[-1]).strip()
        wrong.want[" ".join(q.split())] = x[:1].upper() + x[1:]
    rows = []
    for q, label, _n in FIXED_SET:
        lang = _lang(q)
        base = R.regex_decision(q, lang=lang)
        d = R.decide(oracle, tok, q, lang=lang, mode="hybrid", structured="json_schema", base=base)
        w = R.decide(wrong, tok, q, lang=lang, mode="hybrid", structured="json_schema", base=base)
        rows.append({"q": q, "label": label, "regex": _card(base), "router": _card(d), "vetoed": d.meta.get("vetoed"),
                     "wrong_model": _card(w)})

    def share(path: str, label: str) -> tuple[int, int]:
        sel = [r for r in rows if r["label"] == label]
        ok = sum(bool(r[path]) == (label == "yes") for r in sel)
        return ok, len(sel)

    out = {"n": len(rows)}
    for path in ("regex", "router"):
        y, ny = share(path, "yes")
        no, nn = share(path, "no")
        out[path] = {"card_on_yes": f"{y}/{ny}", "none_on_no": f"{no}/{nn}", "accuracy": round((y + no) / len(rows), 3)}
    no, nn = share("wrong_model", "no")
    out["guard_on_a_wrong_model"] = {"none_on_no": f"{no}/{nn}",
                                     "let_through": [r["q"] for r in rows if r["label"] == "no" and r["wrong_model"]]}
    out["misses"] = [r for r in rows if bool(r["router"]) != (r["label"] == "yes")]
    return out


if __name__ == "__main__":
    print(json.dumps(measure(), ensure_ascii=False, indent=1))
