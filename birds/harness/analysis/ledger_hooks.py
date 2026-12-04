"""« Mes comptes en 2 minutes »: the two hooks around a model turn when a FEC is attached (called first by
``analysis.hooks.prepare`` / ``finish``; a FEC is never profiled as a plain table).

``prepare``: finds the FEC among the attachments (its header, never its name alone), reads it in one streaming pass
(``ledger_fec``), computes everything (``ledger_report``: SIG by the versioned PCG mapping, the bank by month, DSO /
DPO, top tiers, debit = credit per journal) and asks the planner what the turn wants (``ledger_planner``: the model
decides, the rules are hints and the fallback). It returns the « Carte comptes » card (built from the engine's
output only), the note the model gets (the figures it may quote for this focus), the harness's own exact text, and,
for « Exporter en .xlsx », the workbook with its formulas.

``finish``: every figure of the model's commentary is reconciled with the engine's output (``ledger_check``): a
sentence with a figure found nowhere is taken out; when too little is left, the harness's own text answers. The card
then says how many figures were found.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import logging
import re
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from birds.harness.analysis import ledger_planner as P
from birds.harness.analysis import ledger_sig as S
from birds.harness.analysis.ledger_check import reconcile_figures
from birds.harness.analysis.ledger_fec import LedgerError, detect, read_fec
from birds.harness.analysis.ledger_report import merge_pools, numbers, summarize

log = logging.getLogger("bird.ledger")

MARKERS = ("\n\n[Bird a lu le FEC « ", "\n\n[Bird read the FEC '")
FEC_EXT = (".txt", ".csv", ".tsv", ".fec", ".dat")

NOTE = {
    "fr": "\n\n[Bird a lu le FEC « {name} » ({period}, {entries} écritures, {lines} lignes) et calculé lui-même, "
    "au centime :\n{facts}\n{ask}Ne cite que ces chiffres (arrondis si tu veux), n'en calcule et n'en invente aucun "
    "autre ; la Carte comptes est affichée sous ta réponse. C'est une lecture de gestion, pas une liasse fiscale.]",
    "en": "\n\n[Bird read the FEC '{name}' ({period}, {entries} entries, {lines} lines) and computed, to the cent:\n"
    "{facts}\n{ask}Quote these figures only (rounded if you like); do not compute or invent any other; the accounts "
    "card is shown under your answer. This is a management reading, not a tax return.]",
}
ASK = {
    "overview": {"fr": "Écris 3 à 5 phrases qui donnent l'essentiel de ces comptes. ",
                 "en": "Write 3 to 5 sentences giving the gist of these accounts. "},
    "sig": {"fr": "Commente la cascade des soldes en 2 à 4 phrases. ", "en": "Comment on the cascade in 2 to 4 sentences. "},
    "cash": {"fr": "Commente la trésorerie en 2 à 4 phrases. ", "en": "Comment on the cash in 2 to 4 sentences. "},
    "tiers": {"fr": "Commente les clients, les fournisseurs et les délais en 2 à 4 phrases. ",
              "en": "Comment on customers, suppliers and payment terms in 2 to 4 sentences. "},
    "balance": {"fr": "Dis en 1 à 3 phrases si le FEC est équilibré, et où est l'écart s'il y en a un. ",
                "en": "Say in 1 to 3 sentences whether the FEC is in balance, and where the gap is if there is one. "},
    "compare": {"fr": "Commente l'évolution d'un exercice à l'autre en 2 à 4 phrases. ",
                "en": "Comment on the change from one year to the next in 2 to 4 sentences. "},
    "compare_missing": {"fr": "Le FEC de l'exercice précédent n'est pas joint : dis en une phrase de le joindre "
                              "pour comparer, et donne l'essentiel de cet exercice en 2 phrases. ",
                        "en": "The previous year's FEC is not attached: say in one sentence to attach it to compare, "
                              "and give the gist of this year in 2 sentences. "},
    "export": {"fr": "Le classeur « {file} » (formules incluses) est joint à ta réponse : dis-le en une phrase. ",
               "en": "The workbook '{file}' (formulas included) is attached to your answer: say so in one sentence. "},
    "slides": {"fr": "Le message demande des diapos : fais-les avec ces chiffres uniquement. ",
               "en": "The message asks for slides: make them with these figures only. "},
}  # fmt: skip
# notions the engine never computes: a sentence that gives one a figure is taken out, whatever the figure
NOT_COMPUTED = re.compile(r"\bBFR\b|besoin en fonds de roulement|fonds de roulement|working capital|\bCAF\b|"
                          r"capacit[ée] d'autofinancement|seuil de rentabilit[ée]|point mort|break[- ]even|"
                          r"\bROE\b|\bROI\b|\bROCE\b|endettement|gearing|leverage|solvabilit[ée]|"
                          r"capitaux propres|equity|valorisation|valuation|mois de (?:salaires?|charges?|ventes|CA)|"
                          r"months? of (?:salar|wages|costs|sales)", re.I)  # fmt: skip
CHECKED = {"fr": "\n\n_Chiffres calculés par Bird au centime à partir de votre FEC._",
           "en": "\n\n_Figures computed by Bird to the cent from your FEC._"}  # fmt: skip


@dataclass
class LedgerPrep:
    name: str
    card: dict
    note: str
    text: str  # the harness's own exact answer (the demo, and the fallback of finish)
    allowed: dict = field(default_factory=dict)  # the engine's figures by unit (``ledger_report.numbers``)
    lang: str = "fr"
    plan: dict | None = None  # {"intent": …} (the memo line, the next turn's « previous »)
    planned: dict = field(default_factory=dict)
    report: dict | None = None
    export: tuple[str, bytes] | None = None  # (file name, .xlsx bytes)
    workspace: Path | None = None
    about: bool = True
    result: dict | None = None
    ledger: bool = True
    solo: bool = True  # the harness did the work: no team, no new canvas deliverable (except « slides »)


def find_fecs(workspace: Path, names: list[str]) -> list[Path]:
    out = []
    for n in names:
        p = workspace / n
        if p.is_file() and p.suffix.lower() in FEC_EXT and detect(p):
            out.append(p)
    return out


# ---------------------------------------------------------------- text helpers


def money(v: float, lang: str = "fr", cents: bool = False) -> str:
    """« 46 000 € », « 202 900,00 € » (French narrow spaces) or « €46,000 »."""
    d = 2 if cents else 0
    text = f"{abs(v):,.{d}f}"
    sign = "−" if v < 0 and round(abs(v), d) else ""
    if lang == "en":
        return f"{sign}€{text}"
    return f"{sign}{text.replace(',', ' ').replace('.', ',')} €"


def days(v: float, lang: str = "fr") -> str:
    n = round(v)
    return f"{n} jour{'s' if abs(n) > 1 else ''}" if lang != "en" else f"{n} day{'s' if abs(n) != 1 else ''}"


def _pct(v: float, lang: str) -> str:
    s = f"{v:.1f}".rstrip("0").rstrip(".")
    return f"{s.replace('.', ',')} %" if lang != "en" else f"{s}%"


_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f\[\]{}<>`|\\]")


def quoted(text, limit: int = 40) -> str:
    """A label read from the user's FEC, as data in the model's note: no brackets, braces or control characters (the
    note's own delimiters), at most ``limit`` characters, between « »."""
    s = " ".join(_CTRL.sub(" ", str(text or "")).split())
    s = s.replace("«", "\"").replace("»", "\"")
    if len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return f"« {s} »"


def facts(rep: dict, intent: str, lang: str = "fr", prev: dict | None = None) -> str:
    """The lines of the model's note for this focus: the figures it may quote, as the card shows them. Every label
    that comes from the file (customers, suppliers, journals, entry numbers) is quoted as data, cut short."""
    en = lang == "en"
    out = [("Turnover" if en else "Chiffre d'affaires") + f" = {money(rep['turnover'], lang)}",
           f"{S.label('resultat_net', lang)} = {money(rep['net'], lang)}"]  # fmt: skip
    if intent in ("overview", "sig", "slides", "compare", "export"):
        for row in rep["sig"]:
            if row["key"] != "resultat_net":
                out.append(f"{row['label']} = {money(row['value'], lang)}")
        if intent == "sig":
            for row in rep["sig"]:
                for p in row["parts"]:
                    if not p.get("subtotal"):
                        out.append(f"  {p['label']} = {money(p['value'], lang)}")
    if intent in ("overview", "cash", "slides"):
        c = rep["cash"]
        out.append(("Bank at year end" if en else "Trésorerie (512) en fin d'exercice") + f" = {money(c['closing'], lang)}")
        if c.get("low"):
            out.append(f"{'Lowest month-end' if en else 'Point bas'} = {money(c['low']['balance'], lang)} ({c['low']['label']})")
            out.append(f"{'Highest month-end' if en else 'Point haut'} = {money(c['high']['balance'], lang)} ({c['high']['label']})")
        if intent == "cash":
            out.append(("Month-end balances: " if en else "Soldes de fin de mois : ") +
                       "; ".join(f"{m['label']} {money(m['balance'], lang)}" for m in c["months"]))  # fmt: skip
    if intent in ("overview", "tiers", "slides"):
        for k, name in (("dso", "DSO"), ("dpo", "DPO")):
            if rep.get(k):
                out.append(f"{name} = {days(rep[k]['days'], lang)}")
        n = 5 if intent == "tiers" else 1
        for k, title in (("customers", "Customers" if en else "Clients"), ("suppliers", "Suppliers" if en else "Fournisseurs")):
            if rep[k]:
                out.append(f"{title} : " + "; ".join(
                    f"{quoted(t['label'])} {money(t['amount'], lang)}" + (f" ({_pct(t['share'], lang)})" if t.get("share") else "")
                    for t in rep[k][:n]))  # fmt: skip
    b = rep["balance"]
    if b["ok"]:
        out.append(("Balance: debit = credit = " if en else "Équilibre : débit = crédit = ") + money(b["debit"], lang, True))
    else:
        out.append(("NOT in balance: debit " if en else "DÉSÉQUILIBRE : débit ") + money(b["debit"], lang, True) +
                   (", credit " if en else ", crédit ") + money(b["credit"], lang, True) +
                   (", gap " if en else ", écart ") + money(b["gap"], lang, True))  # fmt: skip
        if intent in ("balance", "overview"):
            for j in b["journals"]:
                if j["gap"]:
                    out.append(f"  Journal {quoted(j['code'], 12)} : {'gap' if en else 'écart'} {money(j['gap'], lang, True)}")
            for e in b["unbalanced"][:3]:
                out.append(f"  {'Entry' if en else 'Écriture'} {quoted(e['journal'], 12)} {quoted(e['num'], 20)} "
                           f"({'FEC line' if en else 'ligne'} "
                           f"{e['line']}) : {money(e['gap'], lang, True)}")  # fmt: skip
    out += notices(rep, lang)
    if prev:
        head = ("Previous year " if en else "Exercice précédent ") if adjacent(rep, prev) else (
            "Earlier year " if en else "Exercice antérieur ")  # fmt: skip
        out.append(head + f"({prev['period']['label']}) :")
        for row in compare_rows(rep, prev, lang)[:9]:
            ch = f", {'+' if row['pct'] > 0 else ''}{_pct(row['pct'], lang)}" if row.get("pct") is not None else ""
            out.append(f"  {row['label']} : {money(row['n1'], lang)} → {money(row['n'], lang)}{ch}")
    return "\n".join(out)


def _lignes_fr(n: int) -> str:
    return f"{n} ligne{'s' if n > 1 else ''}"


def _lines_en(n: int) -> str:
    return f"{n} line{'s' if n != 1 else ''}"


def notices(rep: dict, lang: str = "fr") -> list[str]:
    """What the reader must know before any figure: lines skipped, closing entries left out of the SIG."""
    en = lang == "en"
    out = []
    c = rep["counts"]
    if c.get("skipped"):
        first = ", ".join(str(n) for n in c.get("skipped_lines", [])[:5])
        n = c["skipped"]
        out.append(f"WARNING: {_lines_en(n)} of the FEC could not be read (line {first}): every total leaves "
                   f"{'it' if n == 1 else 'them'} out." if en else
                   f"ATTENTION : {_lignes_fr(n)} du FEC illisible{'s' if n > 1 else ''} (ligne {first}) : tous les "
                   f"totaux {'la' if n == 1 else 'les'} laissent de côté.")  # fmt: skip
    cl = rep.get("closing") or {}
    if cl.get("count"):
        n, s_ = cl["count"], "s" if cl["count"] > 1 else ""
        out.append(f"{n} closing entr{'y' if n == 1 else 'ies'} (classes 6 and 7 cleared to 120/129) detected and left "
                   "out of the intermediate balances." if en else
                   f"{n} écriture{s_} de clôture (classes 6 et 7 soldées en 120/129) détectée{s_} et écartée{s_} des "
                   "soldes intermédiaires.")  # fmt: skip
    return out


def adjacent(rep: dict, prev: dict) -> bool:
    """Whether ``prev`` is the year just before ``rep`` (it closes at most ~45 days before ``rep`` opens)."""
    try:
        gap = (dt.date.fromisoformat(rep["period"]["start"]) - dt.date.fromisoformat(prev["period"]["end"])).days
    except (KeyError, ValueError):
        return False
    return 0 < gap <= 45


_SIREN = re.compile(r"^(\d{9})FEC", re.I)


def same_company(a: str, b: str) -> bool:
    """Two FECs named by the legal rule (« SIRENFECAAAAMMJJ ») with two different SIREN are two companies."""
    x, y = _SIREN.match(Path(a).name), _SIREN.match(Path(b).name)
    return not (x and y and x.group(1) != y.group(1))


def compare_rows(rep: dict, prev: dict, lang: str = "fr") -> list[dict]:
    """N vs N-1, the engine's figures only: turnover, every subtotal, the bank, DSO / DPO."""
    keys = [S.TURNOVER[0]] + [k for k, *_ in S.CASCADE]
    rows = []
    for k in keys:
        n, n1 = rep["values"].get(k, 0.0), prev["values"].get(k, 0.0)
        if not n and not n1:
            continue
        pct = round(100 * (n - n1) / n1, 1) if n1 > 0 and n >= 0 else None  # never a % across a loss
        rows.append({"key": k, "label": S.label(k, lang), "n": n, "n1": n1, "delta": round(n - n1, 2), "pct": pct})
    a, b = rep["cash"]["closing"], prev["cash"]["closing"]
    rows.append({"key": "cash", "label": "Bank at year end" if lang == "en" else "Trésorerie de fin d'exercice",
                 "n": a, "n1": b, "delta": round(a - b, 2), "pct": round(100 * (a - b) / b, 1) if b > 0 and a >= 0 else None})  # fmt: skip
    for k in ("dso", "dpo"):
        if rep.get(k) and prev.get(k):
            x, y = rep[k]["days"], prev[k]["days"]
            rows.append({"key": k, "label": k.upper(), "n": x, "n1": y, "delta": round(x - y, 1), "pct": None,
                         "unit": "days"})  # fmt: skip
    return rows


def harness_text(rep: dict, intent: str, lang: str = "fr", prev: dict | None = None, export: str = "",
                 missing_prev: bool = False) -> str:  # fmt: skip
    """The harness's own exact answer, written from the engine's output (no model)."""
    en = lang == "en"
    per = rep["period"]["label"]
    b = rep["balance"]
    out = []
    sk = rep["counts"].get("skipped")
    if sk:
        first = rep["counts"]["skipped_lines"][0]
        out.append(f"**Warning: {_lines_en(sk)} of your FEC could not be read** (line {first}); the figures below "
                   f"leave {'it' if sk == 1 else 'them'} out." if en else
                   f"**Attention : {_lignes_fr(sk)} de votre FEC illisible{'s' if sk > 1 else ''}** (ligne {first}) ; "
                   f"les chiffres ci-dessous ne {'la' if sk == 1 else 'les'} comptent pas.")  # fmt: skip
    if (rep.get("closing") or {}).get("count"):
        out.append("Closing entries were found in the FEC: Bird left them out so the intermediate balances show the "
                   "year's activity." if en else
                   "Le FEC contient des écritures de clôture : Bird les a écartées pour que les soldes intermédiaires "
                   "montrent l'activité de l'exercice.")  # fmt: skip
    lead = len(out)
    if intent == "export" and export:
        out.append(f"Here is **{export}**: the intermediate balances with their formulas, the bank month by month and "
                   "the payment terms, computed from your FEC." if en else
                   f"Voici **{export}** : les soldes intermédiaires avec leurs formules, la trésorerie mois par mois et "
                   "les délais de paiement, calculés à partir de votre FEC.")  # fmt: skip
    elif intent == "compare" and prev:
        if not adjacent(rep, prev):
            out.append(f"Note: {prev['period']['label']} is not the year just before, the comparison spans more than "
                       "one year." if en else
                       f"À noter : l'{prev['period']['label']} n'est pas l'exercice juste avant, la comparaison porte sur "
                       "plus d'un an.")  # fmt: skip
        rows = {r["key"]: r for r in compare_rows(rep, prev, lang)}
        t = rows.get(S.TURNOVER[0])
        r = rows.get("resultat_net")
        if t:
            out.append((f"From {prev['period']['label']} to {per}, turnover goes from {money(t['n1'], lang)} to "
                        f"{money(t['n'], lang)}" if en else
                        f"De l'{prev['period']['label']} à l'{per}, le chiffre d'affaires passe de {money(t['n1'], lang)} "
                        f"à **{money(t['n'], lang)}**") + (f" ({'+' if t['pct'] > 0 else ''}{_pct(t['pct'], lang)})."
                                                           if t.get("pct") is not None else "."))  # fmt: skip
        if r:
            out.append(f"The net result goes from {money(r['n1'], lang)} to **{money(r['n'], lang)}**." if en else
                        f"Le résultat net passe de {money(r['n1'], lang)} à **{money(r['n'], lang)}**.")  # fmt: skip
    elif intent == "compare" and missing_prev:
        out.append("To compare with the previous year, attach its FEC too: Bird computes both the same way." if en else
                   "Pour comparer à l'exercice précédent, joignez aussi son FEC : Bird calcule les deux de la même "
                   "façon.")  # fmt: skip
    if len(out) == lead or intent in ("overview", "sig", "slides") or (intent == "compare" and missing_prev):
        ebe = rep["values"].get("ebe", 0.0)
        out.append(f"Over {per}, turnover reaches **{money(rep['turnover'], lang)}** for a net result of "
                    f"**{money(rep['net'], lang)}**; EBITDA stands at {money(ebe, lang)}." if en else
                    f"Sur l'{per}, votre chiffre d'affaires atteint **{money(rep['turnover'], lang)}** pour un résultat "
                    f"net de **{money(rep['net'], lang)}** ; l'EBE s'établit à {money(ebe, lang)}.")  # fmt: skip
    if intent in ("overview", "cash"):
        c = rep["cash"]
        line = (f"The bank ends the year at **{money(c['closing'], lang)}**" if en else
                f"La trésorerie finit l'exercice à **{money(c['closing'], lang)}**")  # fmt: skip
        if c.get("low") and intent == "cash":
            line += (f", with a low of {money(c['low']['balance'], lang)} in {c['low']['label']}" if en else
                     f", avec un point bas à {money(c['low']['balance'], lang)} en {c['low']['label']}")  # fmt: skip
        out.append(line + ".")
    if intent in ("overview", "tiers") and rep.get("dso"):
        line = (f"Your customers pay in {days(rep['dso']['days'], lang)} on average (DSO)" if en else
                f"Vos clients paient en {days(rep['dso']['days'], lang)} en moyenne (DSO)")  # fmt: skip
        if rep.get("dpo"):
            line += (f", you pay your suppliers in {days(rep['dpo']['days'], lang)} (DPO)" if en else
                     f", vous payez vos fournisseurs en {days(rep['dpo']['days'], lang)} (DPO)")  # fmt: skip
        out.append(line + ".")
    if intent == "tiers" and rep["customers"]:
        t = rep["customers"][0]
        out.append(f"Your largest customer is {t['label']} ({money(t['amount'], lang)} invoiced)." if en else
                    f"Votre premier client est {t['label']} ({money(t['amount'], lang)} facturés).")  # fmt: skip
    if b["ok"]:
        if intent in ("overview", "balance"):
            out.append(f"The FEC is in balance: {money(b['debit'], lang, True)} in debit as in credit, journal by "
                        "journal." if en else
                        f"Le FEC est équilibré : {money(b['debit'], lang, True)} au débit comme au crédit, journal par "
                        "journal.")  # fmt: skip
    else:
        bad = [j for j in b["journals"] if j["gap"]]
        where = ", ".join(f"{j['code']} ({money(j['gap'], lang, True)})" for j in bad[:3])
        out.append(f"**Warning: the FEC is not in balance**: a gap of {money(b['gap'], lang, True)} between debit and "
                    f"credit, in {where}; the card lists the entries concerned." if en else
                    f"**Attention, le FEC n'est pas équilibré** : écart de {money(b['gap'], lang, True)} entre débit et "
                    f"crédit, dans {where} ; la carte liste les écritures en cause.")  # fmt: skip
    return " ".join(out)


# ---------------------------------------------------------------- the card


def _asks(intent: str, rep: dict, lang: str, has_prev: bool) -> list[dict]:
    """2-3 concrete next steps (the continuity rule), from the engine's output: never the model's text."""
    en = lang == "en"
    out = []
    if rep["counts"].get("skipped"):
        out.append(("Which lines were skipped?", "Which lines of my FEC could not be read, and why?") if en else
                   ("Quelles lignes sont illisibles ?", "Quelles lignes de mon FEC sont illisibles, et pourquoi ?"))  # fmt: skip
    if not rep["balance"]["ok"] and intent != "balance":
        out.append(("See the unbalanced entries", "Show the unbalanced entries of my FEC") if en else
                   ("Voir les écritures déséquilibrées", "Montre les écritures déséquilibrées de mon FEC"))  # fmt: skip
    if intent != "compare":
        out.append(("Compare with N-1", "Compare these accounts with the previous year (N-1)") if en else
                   ("Comparer à N-1", "Compare ces comptes à l'exercice précédent (N-1)"))  # fmt: skip
    if intent != "slides":
        out.append(("3 slides for the board", "Make 3 slides for the board of directors from these accounts") if en
                   else ("3 diapos pour le CA", "Fais 3 diapos pour le conseil d'administration à partir de ces comptes"))  # fmt: skip
    if intent != "export":
        out.append(("Export to .xlsx with formulas", "Export these accounts to .xlsx with the formulas") if en else
                   ("Exporter en .xlsx avec formules", "Exporte ces comptes en .xlsx avec les formules"))  # fmt: skip
    if len(out) < 3 and intent != "cash":
        out.append(("Cash month by month", "Show my cash month by month") if en else
                   ("Trésorerie mois par mois", "Montre ma trésorerie mois par mois"))  # fmt: skip
    if len(out) < 3 and intent != "tiers":
        out.append(("Top customers and DSO", "Who are my top customers and what is my DSO?") if en else
                   ("Top clients et DSO", "Qui sont mes plus gros clients et quel est mon DSO ?"))  # fmt: skip
    return [{"label": a, "prompt": b} for a, b in out[:3]]


def build_card(rep: dict, intent: str, lang: str, *, prev: dict | None = None, missing_prev: bool = False,
               export: str = "") -> dict:  # fmt: skip
    en = lang == "en"
    c = rep["counts"]
    card = {
        "type": "ledger",
        "v": 1,
        "id": "lg-" + hashlib.sha256(f"{rep['name']}|{c['lines']}|{rep['period']['end']}|{intent}".encode()).hexdigest()[:10],
        "lang": lang,
        "name": rep["name"],
        "intent": intent,
        "period": rep["period"],
        "counts": c,
        "format": rep["format"],
        "turnover": rep["turnover"],
        "net": rep["net"],
        "sig": rep["sig"],
        "identities": rep["identities"],
        "cash": rep["cash"],
        "dso": rep["dso"],
        "dpo": rep["dpo"],
        "customers": rep["customers"],
        "suppliers": rep["suppliers"],
        "balance": rep["balance"],
        "closing": rep.get("closing") or {"count": 0, "entries": []},
        "method": {"version": rep["mapping"]["version"],
                   "headings": [h for h in rep["mapping"]["headings"] if h["found"]]},  # fmt: skip
        "asks": _asks(intent, rep, lang, prev is not None),
        "source": {"label": "Your FEC" if en else "Votre FEC",
                   "detail": (f"{rep['period']['label']} · {c['entries']} entries, {c['lines']} lines" if en else
                              f"{rep['period']['label']} · {c['entries']} écritures, {c['lines']} lignes")},  # fmt: skip
        "license": {"label": "Your data, computed by Bird" if en else "Vos données, calculées par Bird"},
    }
    if prev is not None:
        card["compare"] = {"name": prev["name"], "label": prev["period"]["label"], "adjacent": adjacent(rep, prev),
                           "rows": compare_rows(rep, prev, lang)}  # fmt: skip
    if missing_prev:
        card["compare_missing"] = True
    if export:
        card["export"] = {"name": export}
    return card


# ---------------------------------------------------------------- the export (.xlsx with formulas)


def export_xlsx(rep: dict, lang: str = "fr", prev: dict | None = None) -> tuple[str, bytes]:
    """The SIG cascade with live formulas (each subtotal is « =B3-B4… » over the lines above it), the bank month by
    month, and DSO / DPO as formulas over their inputs. Written by the office tools' own workbook writer."""
    from birds.harness.office import build_xlsx

    en = lang == "en"
    year = rep["period"]["year"]
    cols = ["Intermediate balances" if en else "Soldes intermédiaires de gestion",
            f"{rep['period']['label']} (€)", "PCG accounts / formula" if en else "Comptes PCG / formule"]  # fmt: skip
    rows: list[list] = []
    where: dict[str, int] = {}  # key → Excel row

    def add(key: str, label: str, value, note: str = "") -> None:
        rows.append([label, value, note])
        where[key] = len(rows) + 1  # the header is row 1

    add("chiffre_affaires_h", S.label("chiffre_affaires", lang), rep["turnover"], S.formula_text("chiffre_affaires", lang))
    for row in rep["sig"]:
        refs = []
        for p in row["parts"]:
            if p.get("subtotal"):
                if p["key"] in where:
                    refs.append(("-" if p["sign"] < 0 else "+") + f"B{where[p['key']]}")
                continue
            acc = ", ".join(p.get("accounts") or [])
            add(p["key"], "   " + p["label"], p["value"], (("Accounts: " if en else "Comptes : ") + acc) if acc else "")
            refs.append(("-" if p["sign"] < 0 else "+") + f"B{where[p['key']]}")
        formula = "=" + "".join(refs).lstrip("+") if refs else 0.0
        add(row["key"], row["label"], formula, row["formula"])
    parts = [f"B{where[k]}" for k in ("ventes_marchandises", "production_vendue") if k in where]
    if parts:  # the turnover row is the sum of its two lines below
        rows[where["chiffre_affaires_h"] - 2][1] = "=" + "+".join(parts)
    rows.append(["", None, ""])
    add("cash_h", "Bank (512), month-end balance" if en else "Trésorerie (512), solde de fin de mois", None, "")
    for m in rep["cash"]["months"]:
        add("m" + m["m"], "   " + m["label"], m["balance"], "")
    rows.append(["", None, ""])
    for k, name, what, flow in (("dso", "DSO", "Customers' balance (411)" if en else "Solde clients (411)",
                                 "Invoiced to customers, incl. VAT" if en else "Facturé aux clients TTC"),
                                ("dpo", "DPO", "Suppliers' balance (401)" if en else "Solde fournisseurs (401)",
                                 "Billed by suppliers, incl. VAT" if en else "Facturé par les fournisseurs TTC")):  # fmt: skip
        d = rep.get(k)
        if not d:
            continue
        add(k + "_bal", what, d["balance"], "")
        add(k + "_flow", flow, d["flow"], "")
        add(k + "_days", "Days in the year" if en else "Jours de l'exercice", d["period_days"], "")
        add(k, f"{name} ({'days' if en else 'jours'})",
            f"=ROUND(B{where[k + '_bal']}/B{where[k + '_flow']}*B{where[k + '_days']},1)",
            f"{what} ÷ {flow} × {'days' if en else 'jours'}")  # fmt: skip
    if prev is not None:
        rows.append(["", None, ""])
        head = ("Previous year" if en else "Exercice précédent") if adjacent(rep, prev) else (
            "Earlier year" if en else "Exercice antérieur")  # fmt: skip
        add("prev_h", head + f" ({prev['period']['label']})", None, "")
        for r in compare_rows(rep, prev, lang):
            if r.get("unit") == "days":
                continue
            add("p" + r["key"], "   " + r["label"], r["n1"], "")
    rows.append(["", None, ""])
    rows.append([("Mapping " if en else "Table de correspondance ") + S.MAPPING_VERSION + (
        " — a management reading of your FEC, not a tax return" if en else
        " — lecture de gestion de votre FEC, pas une liasse fiscale"), None, ""])  # fmt: skip
    title = (f"Accounts {year}" if en else f"Comptes {year}")
    name = (f"accounts-{year}.xlsx" if en else f"comptes-{year}.xlsx")
    with tempfile.TemporaryDirectory(prefix="bird-ledger-") as tmp:
        path = Path(tmp) / name
        build_xlsx(path, title, cols, rows, None, lang)
        return name, path.read_bytes()


# ---------------------------------------------------------------- the hooks


_CACHE: dict[tuple, dict | LedgerError] = {}
_CACHE_LOCK = threading.Lock()
CACHE_SIZE = 8


def report_of(path: Path, lang: str = "fr") -> dict:
    """``summarize(read_fec(path))``, kept by (path, size, mtime, lang): a later turn of the conversation does not
    read the FEC again. Raises ``LedgerError`` like ``read_fec``."""
    st = path.stat()
    key = (str(path.resolve()), st.st_size, st.st_mtime_ns, lang)
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
    if hit is None:
        try:
            hit = summarize(read_fec(path), lang)
        except LedgerError as e:
            hit = e
        with _CACHE_LOCK:
            _CACHE[key] = hit
            while len(_CACHE) > CACHE_SIZE:
                _CACHE.pop(next(iter(_CACHE)))
    if isinstance(hit, LedgerError):
        raise hit
    return copy.deepcopy(hit)


def prepare(workspace: Path, names: list[str], words: str, lang: str = "fr", *, llm=None, tok=None, history=None,
            mode: str = "rules", structured: str = "", budget: float = P.BUDGET_S, cache_salt: str | None = None,
            fresh: list[str] | None = None) -> LedgerPrep | bool | None:  # fmt: skip
    """The ledger turn; ``False`` when a FEC is attached but the turn is about something else (the caller then
    reads the other attachments, never the FEC as a plain table); None when there is no FEC.

    A FEC brought by an earlier message is only read again when the turn is about it: when another file comes with
    this message, the accounts must be named (« mes comptes », « le FEC »…); otherwise the rules or the previous
    ledger turn must point to it. The planner then chooses from the file's name alone, and the FEC is read (or taken
    from the cache) only once a focus is chosen."""
    lang = "en" if lang == "en" else "fr"
    fecs = find_fecs(workspace, names)
    if not fecs:
        return None
    try:
        fresh_names = None if fresh is None else {Path(n).name for n in fresh}
        fec_names = {p.name for p in fecs}
        others = [] if fresh_names is None else sorted(fresh_names - fec_names)
        brought = fresh_names is None or bool(fresh_names & fec_names)
        previous, _ = P.previous_intent(history)
        first = fecs[0]
        if not brought:
            # the safety net against known false triggers: a FEC of an earlier message never takes over a turn
            # about a file this message brings, or a turn nothing points to the accounts
            if others and not P.explicit(words, first.name):
                return False
            if previous is None and P.rule_intent(words, None, False, False, first.name) is None:
                return False
        light = None
        if not brought:  # the planner chooses from the name; the FEC is read once a focus is chosen
            light = {"name": first.name}
        else:
            reps = _reports(fecs, lang)
            if isinstance(reps, LedgerPrep):
                return reps
            if not reps:
                return False
        planned = P.decide(llm if mode != "rules" else None, tok, light or reps[0], words or "", history=history,
                           lang=lang, mode=mode, structured=structured, budget=budget, cache_salt=cache_salt,
                           fresh=brought, previous_year=len(fecs) > 1, others=others)  # fmt: skip
        intent = planned.intent
        if intent is None:
            return False
        if light is not None:
            reps = _reports(fecs, lang)
            if isinstance(reps, LedgerPrep):
                return reps
            if not reps:
                return False
        rep = reps[0]
        prev = None
        if len(reps) > 1 and reps[1]["period"]["end"] < rep["period"]["start"] and same_company(rep["name"],
                                                                                                  reps[1]["name"]):
            prev = reps[1]
        missing_prev = intent == "compare" and prev is None
        export = None
        if intent == "export":
            try:
                export = export_xlsx(rep, lang, prev)
            except Exception:  # noqa: BLE001 - openpyxl missing or a writer error: the card still answers
                log.warning("ledger export failed", exc_info=True)
        card = build_card(rep, intent, lang, prev=prev if intent in ("compare", "export", "slides") else None,
                          missing_prev=missing_prev, export=export[0] if export else "")  # fmt: skip
        focus = intent if not missing_prev else "compare_missing"
        shown_prev = prev if intent in ("compare", "slides") else None
        note = NOTE[lang].format(name=quoted(rep["name"], 80)[2:-2], period=rep["period"]["label"],
                                 entries=rep["counts"]["entries"], lines=rep["counts"]["lines"],
                                 facts=facts(rep, "overview" if missing_prev else intent, lang, shown_prev),
                                 ask=ASK[focus][lang].format(file=export[0] if export else ""))  # fmt: skip
        allowed = merge_pools(numbers(rep), numbers(prev) if prev else {})
        if prev:
            for r in compare_rows(rep, prev, lang):
                if isinstance(r.get("delta"), int | float):
                    allowed.setdefault("days" if r.get("unit") == "days" else "amount", []).append(r["delta"])
                if isinstance(r.get("pct"), int | float):
                    allowed.setdefault("change", []).append(r["pct"])
        text = harness_text(rep, intent, lang, shown_prev, export[0] if export else "", missing_prev)
        meta = {"source": planned.source, **planned.meta, "intent": intent}
        return LedgerPrep(rep["name"], card, note, text, allowed, lang, {"intent": intent}, meta, rep, export,
                          workspace)  # fmt: skip
    except Exception:  # noqa: BLE001 - the module must never lose the turn
        log.warning("ledger prepare failed", exc_info=True)
        return False


def _reports(fecs: list[Path], lang: str) -> list[dict] | LedgerPrep:
    """The reports of the (at most two) FECs, the latest first; the refusal when the first cannot be used."""
    reps = []
    for p in fecs[:2]:
        try:
            reps.append(report_of(p, lang))
        except LedgerError as e:
            if not reps and p == fecs[0]:
                return _refused(p.name, e, lang)
    reps.sort(key=lambda r: r["period"]["end"], reverse=True)
    return reps


def _refused(name: str, e: LedgerError, lang: str) -> LedgerPrep:
    """A FEC the reader cannot use (too long…): the harness says why, no card of figures."""
    text = (e.en if lang == "en" else e.fr)
    shown = quoted(name, 80)[2:-2]
    note = (f"\n\n[Bird read the FEC '{shown}' and could not use it: {e.en} Say so in one sentence.]" if lang == "en"
            else f"\n\n[Bird a lu le FEC « {shown} » sans pouvoir l'exploiter : {e.fr} Dis-le en une phrase.]")  # fmt: skip
    card = {"type": "ledger", "v": 1, "id": "lg-x" + hashlib.sha256(name.encode()).hexdigest()[:8], "lang": lang,
            "name": name, "error": text, "asks": []}  # fmt: skip
    return LedgerPrep(name, card, note, text, {}, lang, None, {"refused": e.code})


def memo_line(prep: LedgerPrep) -> str:
    if not prep.plan:
        return ""
    return P.memo_line(prep.name, prep.plan["intent"], prep.lang)


def finish(run, prep: LedgerPrep, request: str = "") -> None:
    """The figures of the commentary reconciled with the engine's output; the export attached to the answer."""
    lang = prep.lang
    answer = str(getattr(run, "answer", "") or "")
    report = dict(getattr(run, "report", None) or {})
    if prep.report is None:  # a FEC refused: the harness's sentence
        run.answer = answer.strip() or prep.text
        return
    rec = reconcile_figures(answer, prep.allowed, request, forbid=NOT_COMPUTED)
    if not answer.strip():
        run.answer = prep.text + CHECKED[lang]
        prep.card["check"] = {"figures": 0, "matched": 0, "dropped": 0, "harness": True}
    elif rec.unmatched and (len(rec.text.split()) < 12 or len(rec.text) < 0.4 * len(answer)):
        log.info("ledger commentary figures not in the engine's output: %s", rec.unmatched[:5])
        run.answer = prep.text + CHECKED[lang]
        prep.card["check"] = {"figures": len(rec.unmatched) + rec.matched, "matched": rec.matched,
                              "dropped": rec.dropped, "harness": True}  # fmt: skip
    else:
        run.answer = rec.text
        prep.card["check"] = {"figures": rec.matched + len(rec.unmatched), "matched": rec.matched,
                              "dropped": rec.dropped}  # fmt: skip
    report["data_check"] = {"ledger": True, "unverified": rec.unmatched[:10], "stripped": rec.dropped,
                            "matched": rec.matched}  # fmt: skip
    run.report = report
    if prep.export and prep.workspace is not None:
        from birds.harness.tools.files import OUT_DIR

        out = Path(prep.workspace) / OUT_DIR
        out.mkdir(parents=True, exist_ok=True)
        (out / prep.export[0]).write_bytes(prep.export[1])
        files = list(getattr(run, "files", None) or [])
        rel = f"{OUT_DIR}/{prep.export[0]}"
        if rel not in files:
            files.append(rel)
        run.files = files


__all__ = ["MARKERS", "NOT_COMPUTED", "LedgerPrep", "adjacent", "build_card", "compare_rows", "export_xlsx", "facts",
           "find_fecs", "finish", "harness_text", "memo_line", "money", "notices", "prepare", "quoted", "report_of",
           "same_company"]  # fmt: skip
