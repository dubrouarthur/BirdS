"""Bird decides what a turn wants of an attached FEC, as one validated JSON line (structured output).

The engine (``ledger_fec`` → ``ledger_report``) always computes everything; the model only chooses the turn's
focus, from a closed list, constrained by a JSON schema:

    {"intent": "sig"}

overview (the whole card), sig (margins, value added, EBE, results), cash (the bank month by month), tiers (top
customers and suppliers, DSO / DPO), balance (debit = credit per journal), compare (against the previous year's FEC),
export (an .xlsx with formulas), slides (a short deck for the board), none (the message is about something else).
The fixed rules (``rule_intent``) are hints in the prompt and the fallback when the endpoint is unavailable, slow or
answers something unusable; an explicit « none » from the model is its decision. The same examples are the training
records (birds/synth/ledger_examples.py, sub-family ``ledger`` of the work family) and the catalogue entry ``ledger``'s cases.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from birds.harness.analysis.cells import plain

INTENTS = ("overview", "sig", "cash", "tiers", "balance", "compare", "export", "slides", "none")
MAX_TOKENS = 24
BUDGET_S = 3.0
MAX_QUESTION_CHARS = 400
STOP = ["<|im_end|>", "<|endoftext|>", "\n"]
PREFIX = '{"intent":"'
MEMO_RE = re.compile(r"\[(?:Comptes de|Accounts of) « [^»\n]{0,120} » — (\{.*?\})\]")

_HEAD = {
    "fr": (
        "Tu es le planificateur du module « Mes comptes » de Bird. Un FEC (Fichier des Écritures Comptables) est "
        "joint ; Bird calcule lui-même tous les chiffres, tu choisis seulement ce que le message demande. Réponds par "
        'UNE ligne JSON : {"intent":"overview|sig|cash|tiers|balance|compare|export|slides|none"}.\n'
        "overview : le bilan express entier (fichier seul, « analyse mes comptes »). sig : marges, valeur ajoutée, "
        "EBE, résultats. cash : trésorerie, banque mois par mois. tiers : clients, fournisseurs, DSO, DPO, délais de "
        "paiement. balance : débit = crédit, équilibre des journaux, écritures déséquilibrées. compare : comparer à "
        "l'exercice précédent (N-1). export : un fichier Excel ou .xlsx. slides : des diapos, une présentation. "
        "none : le message parle d'autre chose (un mail, une traduction, une question générale, un autre fichier joint "
        "avec ce message, un graphique que la carte ne trace pas). Tour précédent : un message court le prolonge. Les "
        "indices (règles fixes) peuvent se tromper."
    ),
    "en": (
        "You are the planner of Bird's « My accounts » module. A FEC (French general-ledger export) is attached; Bird "
        "computes every figure by itself, you only choose what the message asks for. Answer with ONE JSON line: "
        '{"intent":"overview|sig|cash|tiers|balance|compare|export|slides|none"}.\n'
        "overview: the whole express review (the file alone, \"analyse my accounts\"). sig: margins, value added, "
        "EBITDA, results. cash: cash, the bank month by month. tiers: customers, suppliers, DSO, DPO, payment terms. "
        "balance: debit = credit, journals in balance, unbalanced entries. compare: against the previous year (N-1). "
        "export: an Excel or .xlsx file. slides: slides, a presentation. none: the message is about something else "
        "(an email, a translation, a general question, another file attached with this message, a chart the card does "
        "not draw). Previous turn: a short message continues it. Hints (fixed rules) can be wrong."
    ),
}

# (previous intent or "", message, intent): the prompt's fixed examples, the training records' seed and eval cases
EXAMPLES: tuple[tuple[str, str, str], ...] = (
    ("", "analyse mes comptes", "overview"),
    ("", "quel est mon EBE ?", "sig"),
    ("", "comment évolue ma trésorerie ?", "cash"),
    ("", "qui sont mes plus gros clients ?", "tiers"),
    ("", "est-ce que mon FEC est équilibré ?", "balance"),
    ("", "exporte en Excel avec les formules", "export"),
    ("", "écris un mail à mon expert-comptable pour fixer un rendez-vous", "none"),
    ("sig", "et par rapport à l'an dernier ?", "compare"),
    ("overview", "fais-en 3 diapos pour le conseil", "slides"),
    ("", "fais un graphique du CA par mois", "none"),
)


@dataclass
class Planned:
    intent: str | None  # None: no ledger turn
    source: str = "rules"  # model | rules | fallback
    meta: dict = field(default_factory=dict)


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def file_line(rep: dict, lang: str = "fr") -> str:
    """What the planner knows of the file (never its figures): name, period, size, a second year attached. A FEC of
    an earlier message is not read before the planner chooses: its name alone."""
    if "counts" not in rep:
        return f"{rep['name']} · " + ("attached earlier in the conversation" if lang == "en" else
                                      "joint plus tôt dans la conversation")  # fmt: skip
    c = rep["counts"]
    return (f"{rep['name']} · {rep['period']['label']} · {c['entries']} " + ("écritures" if lang != "en" else "entries")
            + f", {c['lines']} " + ("lignes" if lang != "en" else "lines"))  # fmt: skip


def messages(file: str, question: str, *, previous: str | None = None, hint: str | None = None,
             lang: str = "fr", previous_year: bool = False, others: list[str] | None = None) -> list[dict]:  # fmt: skip
    lg = "en" if lang == "en" else "fr"
    sep = ": " if lg == "en" else " : "
    prev_l = "Previous turn" if lg == "en" else "Tour précédent"
    shots = [(f"{prev_l}{sep}{p} | " if p else "") + f"« {q} » → {_dump({'intent': i})}" for p, q, i in EXAMPLES]
    system = _HEAD[lg] + "\n" + ("Examples:" if lg == "en" else "Exemples :") + "\n" + "\n".join(shots)
    turn = [("File" if lg == "en" else "Fichier") + sep + file]
    if previous_year:
        turn.append("Previous year's FEC attached too" if lg == "en" else "FEC de l'exercice précédent joint aussi")
    if others:  # the other files this message brings: the message may well be about them
        names = ", ".join(str(n)[:80] for n in others[:5])
        turn.append(("Other files attached with this message" if lg == "en" else "Autres fichiers joints à ce message")
                    + sep + names)  # fmt: skip
    if previous:
        turn.append(prev_l + sep + previous)
    turn.append(("Hints" if lg == "en" else "Indices") + sep + (_dump({"intent": hint}) if hint else "null"))
    turn.append("Message" + sep + " ".join((question or "").split())[:MAX_QUESTION_CHARS])
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(turn)}]


def schema() -> dict:
    return {"type": "object", "properties": {"intent": {"type": "string", "enum": list(INTENTS)}},
            "required": ["intent"], "additionalProperties": False}  # fmt: skip


def check(obj) -> tuple[str | None, str]:
    """(intent, '') for a usable answer, or (None, why)."""
    if not isinstance(obj, dict) or set(obj) - {"intent"}:
        return None, "invalid: keys"
    got = obj.get("intent")
    if got not in INTENTS:
        return None, f"invalid: intent {got!r}"
    return got, ""


# ---------------------------------------------------------------- the rules (hints and fallback, never the decision)

_RULES = (
    ("export", r"\b(?:excel|xlsx|tableur|classeur|spreadsheet|export)"),
    ("slides", r"\b(?:diapos?|slides?|powerpoint|pptx|presentation|deck)\b"),
    ("compare", r"\bn ?- ?1\b|an(?:nee)? (?:derniere?|precedente?)|exercice precedent|previous year|last year|"
                r"\bcompar|evolution par rapport|year on year|vs 20\d\d"),
    ("balance", r"equilibr|debit ?= ?credit|desequilibr|balance check|in balance|unbalanced|ecart.*journal|"
                r"controle.*(?:fec|journaux)|journaux"),
    ("tiers", r"\bclients?\b|fournisseurs?|\bdso\b|\bdpo\b|delais? de paiement|payment terms|customers?|suppliers?|"
              r"tiers|creances|impayes|qui me doit|who owes"),
    ("cash", r"tresorerie|\bbanque\b|\bcash\b|\b512\b|solde bancaire|bank balance|liquidit"),
    ("sig", r"\bsig\b|soldes? intermediaires?|\bebe\b|ebitda|marge|valeur ajoutee|resultat|benefice|rentab|"
            r"chiffre d'affaires|turnover|revenue|margin|profit|value added"),
    ("overview", r"analys|\bbilan\b|synthese|resume|fais le point|mes comptes|my accounts|overview|"
                 r"comptes en 2 minutes|que dit|what does .* say|regarde|look at|review"),
)  # fmt: skip
# the accounts named as such: needed when another file comes with the message, or the FEC came earlier
_EXPLICIT = re.compile(r"\bfec\b|mes comptes|nos comptes|ces comptes|my accounts|our accounts|these accounts|comptab|"
                       r"grand[- ]livre|ledger|ecritures?|exercice|liasse|bookkeeping|accounting")
_SPECIFIC = ("sig", "cash", "tiers", "balance")  # the accounts' own words, enough for a FEC of an earlier message
# a chart of a series the card does not draw: the data chart's or the model's turn, never a card that would not answer
_CHART = re.compile(r"\b(?:graphiques?|graphes?|courbes?|histogrammes?|camemberts?|charts?|graphs?|plots?|"
                    r"diagrammes?)\b")
_UNRELATED = re.compile(r"\b(?:mail|e-mail|email|courriel|tradui\w*|translat\w*|poeme|poem|blague|joke|meteo|weather|"
                        r"recette|recipe|merci|thanks?|thank you|bravo)\b")  # fmt: skip


def explicit(question: str, name: str = "") -> bool:
    """Whether the message names the accounts (or the FEC's file) as such, not only a word a table also has."""
    t = plain(question or "")
    stem = plain(Path(name).stem) if name else ""
    return bool(_EXPLICIT.search(t) or (len(stem) >= 4 and stem in t))


def rule_intent(question: str, previous: str | None = None, fresh: bool = True, others: bool = False,
                name: str = "") -> str | None:  # fmt: skip
    """The fixed rules' intent: a hint, and the fallback. ``fresh``: the FEC comes with this message (the file alone
    is the whole review). ``others``: another file comes with this message (the words « analyse », « résume », « le
    CA » are then about it, unless the accounts are named). None: nothing about the accounts."""
    raw = question or ""
    t = plain(raw)
    if re.search(r"\bCA\b", raw):  # « le CA » written in capitals: the turnover (never « ça », folded to « ca »)
        t += " chiffre d'affaires"
    if _UNRELATED.search(t) and not re.search(r"\b(?:excel|xlsx|diapo|slide)", t):
        return None
    named = explicit(raw, name)
    if others and not named:
        return None
    if _CHART.search(t) and not re.search(dict(_RULES)["cash"], t):  # a chart of the bank is the card's sparkline
        return None
    for intent, pat in _RULES:
        if re.search(pat, t):
            if fresh or named or previous or intent in _SPECIFIC:
                return intent
            return None  # « analyse ce fichier », « 3 diapos », « en Excel » on a later turn: about something else
    if not t.strip():
        return "overview" if fresh else None
    if previous and len(t.split()) <= 6 and re.search(r"\b(?:et|and|plutot|rather|aussi|also|maintenant|now)\b", t):
        return previous
    return "overview" if fresh and len(t.split()) <= 3 else None


def previous_intent(history: list[dict] | None) -> tuple[str | None, str | None]:
    """(intent, FEC name) of the ledger turn just before, from the memo line the server writes, or (None, None)."""
    for m in reversed(history or []):
        if m.get("role") != "assistant":
            continue
        found = MEMO_RE.findall(str(m.get("content") or "") + "\n" + str(m.get("memo") or ""))
        if found:
            try:
                obj = json.loads(found[-1])
            except ValueError:
                return None, None
            return (obj.get("intent") if obj.get("intent") in INTENTS else None), obj.get("file")
        return None, None
    return None, None


def memo_line(name: str, intent: str, lang: str = "fr") -> str:
    head = "Accounts of" if lang == "en" else "Comptes de"
    return f"[{head} « {name[:120]} » — {_dump({'intent': intent, 'file': name[:120]})}]"


# ---------------------------------------------------------------- the decision


def decide(llm, tok, rep: dict, question: str, *, history=None, lang: str = "fr", mode: str = "hybrid",
           structured: str = "", budget: float = BUDGET_S, cache_salt: str | None = None, fresh: bool = True,
           previous_year: bool = False, others: list[str] | None = None) -> Planned:  # fmt: skip
    """One planner call. Never raises: a failure gives the rules' intent with ``source == "fallback"``."""
    from birds.harness.router import parse_raw, structured_extra

    previous, _ = previous_intent(history)
    base = rule_intent(question, previous, fresh, bool(others), rep.get("name", ""))
    meta: dict = {"mode": mode, "structured": structured or "prompt", "hint": base, "followup": bool(previous),
                  "others": len(others or [])}  # fmt: skip
    if mode == "rules" or llm is None:
        return Planned(base, "rules", meta)
    from birds.render import prompt as render_prompt

    msgs = messages(file_line(rep, lang), question, previous=previous, hint=base, lang=lang,
                    previous_year=previous_year, others=others)  # fmt: skip
    prompt = render_prompt(tok, msgs, [], False)
    if not structured:
        prompt += PREFIX
    extra = {"temperature": 0, **structured_extra(structured, schema())}
    if cache_salt:
        extra["cache_salt"] = cache_salt
    t0 = time.monotonic()
    try:
        out = llm.generate(prompt, MAX_TOKENS, STOP, deadline=t0 + budget, extra=extra)
    except Exception as e:  # noqa: BLE001 - an endpoint error: the rules
        meta.update({"fallback": getattr(e, "kind", type(e).__name__), "seconds": round(time.monotonic() - t0, 3)})
        return Planned(base, "fallback", meta)
    meta["seconds"] = round(time.monotonic() - t0, 3)
    try:
        obj = parse_raw(out.get("text") or "", "" if structured else PREFIX)
    except ValueError:
        meta.update({"fallback": "invalid_json", "invalid": True})
        return Planned(base, "fallback", meta)
    intent, why = check(obj)
    if why:
        meta.update({"fallback": why, "invalid": True})
        return Planned(base, "fallback", meta)
    meta["model"] = intent
    return Planned(None if intent == "none" else intent, "model", meta)


__all__ = ["EXAMPLES", "INTENTS", "Planned", "check", "decide", "explicit", "file_line", "memo_line", "messages",
           "previous_intent", "rule_intent", "schema"]  # fmt: skip
