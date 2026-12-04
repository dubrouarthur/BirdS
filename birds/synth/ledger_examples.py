"""Training records of the « Mes comptes » planner (birds/harness/analysis/ledger_planner.py), sub-family ``ledger``
of the work family (birds/synth/work_v2.py): the exact prompt the harness sends (``ledger_planner.messages``: the
file line, the previous turn, the rules' hint, the message) and the one JSON line it reads back.

The hint is the fixed rules' own answer, wrong on purpose where the rules are wrong (« et les fournisseurs ? » after a
cash turn, a slang ask the rules miss, « résultat » inside an email to write): the model learns to decide, the rules
only hint. Asks are FR and EN, in many registers; no eval or bench item ever enters (work_contam gate).

    .venv/bin/python scripts/build_work_v2.py --only ledger --out out/ledger \
        --sample docs/data/ledger/sample.jsonl --sample-size 24 --manifest docs/data/ledger/manifest.json
"""

from __future__ import annotations

# (previous intent or "", ask, intent). Phrasings are distinct from scripts/ledger_eval.py and scripts/bench_ledger.py.
BANK_FR: tuple[tuple[str, str, str], ...] = (
    ("", "fais-moi le bilan express de ce FEC", "overview"),
    ("", "dis-moi ce que racontent ces écritures", "overview"),
    ("", "tu peux jeter un œil à ma compta ?", "overview"),
    ("", "voici mon FEC, qu'en penses-tu ?", "overview"),
    ("", "résume l'année de mon entreprise à partir de ce fichier", "overview"),
    ("", "j'ai exporté mon FEC depuis mon logiciel, tu me fais un point ?", "overview"),
    ("", "lis ce fichier comptable", "overview"),
    ("", "comment s'est passée mon année ?", "overview"),
    ("", "donne-moi les grandes lignes de mes chiffres", "overview"),
    ("", "c'est grave docteur ?", "overview"),
    ("", "combien j'ai gagné cette année ?", "sig"),
    ("", "je suis rentable ou pas ?", "sig"),
    ("", "montre-moi les soldes intermédiaires de gestion", "sig"),
    ("", "ma valeur ajoutée, elle donne quoi ?", "sig"),
    ("", "quel bénéfice net sur l'exercice ?", "sig"),
    ("", "mon excédent brut d'exploitation est-il positif ?", "sig"),
    ("", "à combien s'élève mon chiffre d'affaires ?", "sig"),
    ("", "quelle marge je fais sur les marchandises ?", "sig"),
    ("", "décompose mon résultat", "sig"),
    ("", "il me reste combien une fois tout payé ?", "sig"),
    ("", "combien j'ai sur le compte en banque fin décembre ?", "cash"),
    ("", "à quel moment de l'année ma banque a été la plus basse ?", "cash"),
    ("", "trace-moi le solde bancaire mois par mois", "cash"),
    ("", "est-ce que j'ai été à découvert ?", "cash"),
    ("", "ma tréso tient la route ?", "cash"),
    ("", "comment ont bougé mes liquidités ?", "cash"),
    ("", "le 512 fin de mois, ça donne quoi ?", "cash"),
    ("", "je risque de manquer d'argent à quel mois ?", "cash"),
    ("", "qui me doit encore de l'argent ?", "tiers"),
    ("", "mes clients paient-ils à l'heure ?", "tiers"),
    ("", "combien de jours mettent mes clients à régler ?", "tiers"),
    ("", "je paie mes fournisseurs en combien de temps ?", "tiers"),
    ("", "de quel client je dépends le plus ?", "tiers"),
    ("", "classe mes fournisseurs par montant", "tiers"),
    ("", "top 10 des clients de l'année", "tiers"),
    ("", "quelles créances restent ouvertes ?", "tiers"),
    ("", "vérifie que débit et crédit tombent juste", "balance"),
    ("", "il y a des écritures qui clochent dans mes journaux ?", "balance"),
    ("", "contrôle la cohérence de mon FEC avant envoi au comptable", "balance"),
    ("", "un journal est-il déséquilibré ?", "balance"),
    ("", "mon fichier passerait-il un contrôle de base ?", "balance"),
    ("", "tous mes journaux sont équilibrés ?", "balance"),
    ("", "mets ça face à l'exercice d'avant", "compare"),
    ("", "j'ai joint 2024 et 2025, qu'est-ce qui a changé ?", "compare"),
    ("", "mon CA progresse par rapport à N-1 ?", "compare"),
    ("", "évolution sur deux ans", "compare"),
    ("", "je fais mieux que l'an passé ?", "compare"),
    ("", "sors-moi un fichier Excel de tout ça", "export"),
    ("", "je veux le tableau en .xlsx pour mon banquier", "export"),
    ("", "donne-moi un classeur avec les formules des soldes", "export"),
    ("", "télécharge les SIG dans un tableur", "export"),
    ("", "prépare-moi un export pour Excel", "export"),
    ("", "prépare une petite présentation de mes comptes pour les associés", "slides"),
    ("", "fais 3 slides pour l'assemblée générale", "slides"),
    ("", "j'ai besoin d'un PowerPoint sur l'exercice", "slides"),
    ("", "monte-moi un deck pour le conseil d'administration", "slides"),
    ("", "rédige un mail à mon comptable pour lui envoyer ce fichier", "none"),
    ("", "traduis l'intitulé « fournisseurs » en anglais", "none"),
    ("", "c'est quoi un FEC, en deux mots ?", "none"),
    ("", "quelle est la date limite de dépôt de la liasse ?", "none"),
    ("", "écris un poème sur la comptabilité", "none"),
    ("", "comment créer une SARL ?", "none"),
    ("", "quelle heure est-il à Montréal ?", "none"),
    ("", "rappelle-moi d'appeler la banque demain", "none"),
    ("cash", "et les fournisseurs ?", "tiers"),
    ("cash", "et côté clients ?", "tiers"),
    ("sig", "et ma trésorerie dans tout ça ?", "cash"),
    ("sig", "ok, maintenant en Excel", "export"),
    ("tiers", "et l'EBE ?", "sig"),
    ("tiers", "plutôt la banque", "cash"),
    ("overview", "zoom sur les marges", "sig"),
    ("overview", "et l'an dernier, c'était comment ?", "compare"),
    ("overview", "mets-moi ça en diapos", "slides"),
    ("overview", "les journaux sont bons ?", "balance"),
    ("balance", "d'accord, et le reste ?", "overview"),
    ("compare", "exporte la comparaison", "export"),
    ("sig", "merci, écris maintenant un mot de remerciement à mon équipe", "none"),
)  # fmt: skip

BANK_EN: tuple[tuple[str, str, str], ...] = (
    ("", "give me the quick review of this ledger", "overview"),
    ("", "what do these entries tell you?", "overview"),
    ("", "here is my FEC, what do you think?", "overview"),
    ("", "how did my year go?", "overview"),
    ("", "sum up my business year from this file", "overview"),
    ("", "how much did I make this year?", "sig"),
    ("", "am I profitable?", "sig"),
    ("", "show me the intermediate management balances", "sig"),
    ("", "what's my net profit for the year?", "sig"),
    ("", "break down my result", "sig"),
    ("", "how much was on the bank account at year end?", "cash"),
    ("", "when was my bank balance lowest?", "cash"),
    ("", "was I ever overdrawn?", "cash"),
    ("", "plot my cash month by month", "cash"),
    ("", "who still owes me money?", "tiers"),
    ("", "do my customers pay on time?", "tiers"),
    ("", "how long do I take to pay suppliers?", "tiers"),
    ("", "which client do I depend on most?", "tiers"),
    ("", "do debits equal credits in every journal?", "balance"),
    ("", "check my ledger before I send it to the accountant", "balance"),
    ("", "any unbalanced entries?", "balance"),
    ("", "put it side by side with the year before", "compare"),
    ("", "am I doing better than last year?", "compare"),
    ("", "give me this as an Excel file", "export"),
    ("", "I need the table as .xlsx for my bank", "export"),
    ("", "make a short deck for the board", "slides"),
    ("", "turn my accounts into 3 slides", "slides"),
    ("", "write an email to my accountant to book a meeting", "none"),
    ("", "what is a FEC, in a sentence?", "none"),
    ("", "translate « grand livre » into English", "none"),
    ("cash", "and the suppliers?", "tiers"),
    ("sig", "now as a spreadsheet", "export"),
    ("overview", "zoom in on the margins", "sig"),
    ("overview", "and compared to last year?", "compare"),
    ("tiers", "rather the bank", "cash"),
)  # fmt: skip

# (ask, other files brought by the same message, intent, lang): the message is about them unless the accounts are
# named; a chart the card does not draw, a thank-you, is not the card's turn either (review of 04/12/2026)
BANK_OTHERS: tuple[tuple[str, tuple[str, ...], str, str], ...] = (
    ("analyse-moi ce tableau", ("export_ventes.csv",), "none", "fr"),
    ("fais-moi la synthèse de ce compte rendu", ("compte_rendu.pdf",), "none", "fr"),
    ("quel est le CA par magasin ?", ("ventes_magasins.xlsx",), "none", "fr"),
    ("regarde ce fichier et dis-moi ce que tu en penses", ("devis.pdf",), "none", "fr"),
    ("et dans ma compta, le résultat net ?", ("ventes_magasins.xlsx",), "sig", "fr"),
    ("compare le CA du CSV avec mes comptes", ("export_ventes.csv",), "sig", "fr"),
    ("fais la synthèse du FEC, pas du CSV", ("export_ventes.csv",), "overview", "fr"),
    ("trace un graphique de mes ventes par mois", (), "none", "fr"),
    ("fais une courbe du chiffre d'affaires mensuel", (), "none", "fr"),
    ("merci beaucoup, c'est clair", (), "none", "fr"),
    ("summarise this report", ("board_report.pdf",), "none", "en"),
    ("what is the turnover per shop in this sheet?", ("sales.csv",), "none", "en"),
    ("and in my accounts, the cash at year end?", ("sales.csv",), "cash", "en"),
    ("plot my monthly sales", (), "none", "en"),
    ("thanks, that's great", (), "none", "en"),
)  # fmt: skip

FILES = (
    ("123456789FEC20251231.txt", "exercice 2025", "financial year 2025", (22, 55)),
    ("FEC_2025.txt", "exercice 2025", "financial year 2025", (412, 1280)),
    ("export_compta.txt", "exercice clos le 30/06/2025", "year ended 30/06/2025", (1890, 5402)),
    ("987654321FEC20241231.txt", "exercice 2024", "financial year 2024", (96, 260)),
    ("grand_livre.csv", "exercice 2025", "financial year 2025", (7340, 21980)),
    ("FEC_boulangerie.txt", "exercice clos le 31/03/2025", "year ended 31/03/2025", (2210, 6618)),
)  # fmt: skip


def gen_ledger(rng):
    """(ask key, record) pairs, endlessly (the build caps them)."""
    from birds.harness.analysis import ledger_planner as P
    from birds.synth.work_v2 import _dump, record

    bank = [(p, q, i, "fr") for p, q, i in BANK_FR] + [(p, q, i, "en") for p, q, i in BANK_EN]
    while True:
        name, fr, en, (entries, lines) = rng.choice(FILES)
        if rng.random() < 0.12:  # another file with the message, a chart, a thank-you
            ask, others, intent, lang = rng.choice(BANK_OTHERS)
            file = f"{name} · {fr if lang == 'fr' else en} · {entries} " + ("écritures" if lang == "fr" else "entries") + \
                f", {lines} " + ("lignes" if lang == "fr" else "lines")  # fmt: skip
            hint = P.rule_intent(ask, None, fresh=True, others=bool(others))
            msgs = P.messages(file, ask, hint=hint, lang=lang, others=list(others))
            msgs.append({"role": "assistant", "content": _dump({"intent": intent})})
            kind = "others" if others else "notcard"
            yield ask + " |" + name + "|" + ",".join(others), record("ledger", "ledger_plan", lang, msgs,
                                                                   template=f"ledger_{intent}_{kind}")  # fmt: skip
            continue
        prev, ask, intent, lang = rng.choice(bank)
        file = f"{name} · {fr if lang == 'fr' else en} · {entries} " + ("écritures" if lang == "fr" else "entries") + \
            f", {lines} " + ("lignes" if lang == "fr" else "lines")  # fmt: skip
        previous_year = intent == "compare" and rng.random() < 0.6
        hint = P.rule_intent(ask, prev or None, fresh=not prev)
        msgs = P.messages(file, ask, previous=prev or None, hint=hint, lang=lang, previous_year=previous_year)
        msgs.append({"role": "assistant", "content": _dump({"intent": intent})})
        kind = "followup" if prev else ("hint_wrong" if hint != (None if intent == "none" else intent) else "plain")
        yield ask + " |" + name + str(previous_year), record("ledger", "ledger_plan", lang, msgs,
                                                               template=f"ledger_{intent}_{kind}")  # fmt: skip


__all__ = ["BANK_EN", "BANK_FR", "BANK_OTHERS", "FILES", "gen_ledger"]
