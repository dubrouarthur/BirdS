"""Corporate v2: the work Bird does for a company, an administration or an association, on our exact tool schemas.

    PYTHONPATH=. .venv/bin/python scripts/build_corporate_v2.py --out out/corporate_v2 [--n 6000 --seed 0]

Families (``task`` = ``corporate_<family>``, share in ``FAMILIES``):

- ``mail``       reminders, follow-ups, refusals, negotiations, replies, announcements (corporate_v2_mail.py): the
                 email inline (subject first) or a ``draft_email`` call with the harness's own result; a second turn
                 sometimes asks for a shorter version and the whole email is shown again;
- ``minutes``    raw meeting notes pasted → minutes (participants, decisions, actions table), inline or
                 ``make_document``;
- ``deck``       a project status with the user's figures → ``make_slides`` → the deck described from the harness's
                 slide list only, and two next steps;
- ``chart``      the user's figures → ``make_chart`` (line over time, bars to compare, pie for shares) run by the
                 REAL harness tool → 1 to 3 sentences with figures computed from the user's;
- ``sheet``      an action plan or a budget, the user's own rows → ``make_sheet`` (a spreadsheet asked for);
- ``table``      a table of knowledge (« un tableau des métriques et de leur intérêt », a comparison): answered
                 inline as a filled Markdown table, the tools offered and none called (live 04/12/2026: an empty
                 ``make_sheet`` in its place);
- ``translate``  an email translated FR → EN or EN → FR: both sides are the same scenario rendered from one seed, so
                 every name, amount and date matches;
- ``clarify``    nothing to work from (« fais le compte rendu » with no notes, a results deck with no figure): ask for
                 the material instead of inventing it; a reminder with no detail: placeholders in brackets;
- ``bird``       Bird Models' own communication (about, LinkedIn post, press contact): the ``about_bird`` call and
                 the REAL harness card, the answer from its facts only, cited [1].

Every record passes ``check`` before it is kept: record schema, tool arguments against the catalogue's JSON schema
(``birds.tools``), every number written by Bird present in the user's message, a tool result or computed by the
generator, no address in ``draft_email`` that the user did not give, ``scoring.brand_violation``, French
typography (space before « : ; ? ! »), the answer's language, no CJK. Then ``contaminated`` (8-gram overlap with
evals/, bench/ and scripts/bench_*.py) and deduplication. Procedural: no teacher, no third-party text, apache-2.0.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import jsonschema

from birds.checks import extract_numbers
from birds.schema import errors as schema_errors
from birds.scoring import brand_violation, detect_lang
from birds.synth import corporate_v2_mail as M
from birds.synth.corporate_v2_base import (
    BIRD_TOOLS,
    LICENSE,
    MONTHS,
    SOURCE,
    TOOLS_BY_NAME,
    TU,
    Ctx,
    Ex,
    call,
    de,
    deck_result,
    doc_result,
    eur,
    make_ctx,
    num,
    pct,
    role_of,
    sheet_result,
    style_prompt,
    system_msg,
    tools_for,
)  # fmt: skip

ROOT = Path(__file__).resolve().parents[2]
FAMILIES = (("mail", 0.27), ("minutes", 0.13), ("deck", 0.12), ("chart", 0.13), ("sheet", 0.09), ("translate", 0.08),
            ("clarify", 0.08), ("bird", 0.10), ("table", 0.05))  # fmt: skip
# share of records with a reasoning trace (docs/CADRAGE.md § 3.2: none for a short mail, a short one for the steps)
THINK = {"mail": 0.2, "minutes": 0.35, "deck": 0.55, "chart": 0.55, "sheet": 0.4, "translate": 0.0, "clarify": 0.4,
         "bird": 0.3, "table": 0.3}  # fmt: skip


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ---------------------------------------------------------------- minutes

MEETINGS = [("comité de direction", "management committee"), ("point projet", "project meeting"),
            ("réunion d'équipe", "team meeting"), ("réunion commerciale", "sales meeting"),
            ("comité de pilotage", "steering committee"), ("réunion de service", "department meeting")]  # fmt: skip
TASKS = [("envoyer le compte rendu aux absents", "send the minutes to those absent"),
         ("mettre à jour le planning", "update the schedule"), ("préparer la fiche de poste", "draft the job description"),
         ("relancer le fournisseur", "chase the supplier"), ("réserver le stand", "book the stand"),
         ("présenter le budget détaillé", "present the detailed budget"),
         ("contacter les clients pour l'enquête", "contact the clients for the survey"),
         ("comparer les deux devis", "compare the two quotes"), ("informer les équipes", "inform the teams"),
         ("rédiger la note de cadrage", "write the scoping note")]  # fmt: skip
JOBS = [("comptable", "accountant"), ("technicien de maintenance", "maintenance technician"),
        ("chargé de clientèle", "account manager"), ("acheteur", "buyer"), ("développeur", "developer")]  # fmt: skip


def _topic(c: Ctx, k: str, d_meet) -> dict:
    rng, fr = c.rng, c.fr
    month = MONTHS[rng.randrange(12)][0 if fr else 1]
    if k == "fair":
        a = eur(rng.randrange(3000, 25000, 500), c.lang)
        return {"raw": c.t(f"salon de {month} : budget ok {a}", f"{month} trade fair: budget ok {a}"),
                "dec": c.t(f"Budget du salon de {month} validé : {a}.", f"Budget for the {month} trade fair approved: {a}.")}
    if k == "hire":
        job = rng.choice(JOBS)[0 if fr else 1]
        return {"raw": c.t(f"recrutement {job} : go, arrivée visée en {month}", f"{job} hire: go, start targeted in {month}"),
                "dec": c.t(f"Ouverture du poste de {job} validée, arrivée visée en {month}.",
                           f"{cap(job)} position approved, start targeted in {month}.")}  # fmt: skip
    if k == "prices":
        p = rng.choice([2, 3, 4, 5, 6])
        return {"raw": c.t(f"tarifs 2027 : +{p} % au 1er janvier", f"2027 prices: +{p}% on 1 January"),
                "dec": c.t(f"Hausse de {p} % du catalogue au 1er janvier 2027.",
                           f"Catalogue prices up {p}% on 1 January 2027.")}
    if k == "software":
        return {"raw": c.t("logiciel de facturation : on attend un 2e devis, décision à la prochaine réunion",
                           "billing software: waiting for a 2nd quote, decision at the next meeting"),
                "dec": c.t("Choix du logiciel de facturation reporté à la prochaine réunion, dans l'attente d'un second "
                           "devis.", "Choice of billing software postponed to the next meeting, pending a second quote.")}
    if k == "training":
        n = rng.choice([2, 3, 4, 6])
        return {"raw": c.t(f"formation sécurité : {n} sessions au S1", f"safety training: {n} sessions in H1"),
                "dec": c.t(f"Formation à la sécurité : {n} sessions au premier semestre.",
                           f"Safety training: {n} sessions in the first half.")}
    if k == "move":
        d = c.day(c.after(d_meet, 20, 120))
        return {"raw": c.t(f"déménagement : {d} confirmé", f"office move: {d} confirmed"),
                "dec": c.t(f"Déménagement des bureaux confirmé pour le {d}.", f"Office move confirmed for {d}.")}
    if k == "survey":
        n = rng.choice([10, 15, 20, 30, 50])
        return {"raw": c.t(f"enquête satisfaction : lancer auprès des {n} plus gros clients",
                           f"satisfaction survey: launch with the top {n} clients"),
                "dec": c.t(f"Enquête de satisfaction lancée auprès des {n} principaux clients.",
                           f"Satisfaction survey launched with the top {n} clients.")}  # fmt: skip
    sup, d = c.org2(c.rng.choice(["pme", "eti"]))["name"], c.day(c.after(d_meet, 10, 60))
    return {"raw": c.t(f"retard livraison {sup} : nouvelle date {d}, pénalités à négocier",
                       f"{sup} delivery delay: new date {d}, penalties to negotiate"),
            "dec": c.t(f"Retard de livraison {de(sup)} : nouvelle date au {d}, pénalités à négocier.",
                       f"{sup} delivery delay: new date {d}, penalties to be negotiated.")}  # fmt: skip


def _meeting(c: Ctx) -> dict:
    rng = c.rng
    mt = rng.choice(MEETINGS)[0 if c.fr else 1]
    people = [c.me] + [c.person() for _ in range(rng.randint(2, 4))]
    roles = [c.role]
    for p in people[1:]:  # one title per person: no meeting of three logistics managers
        while (r := role_of(c, p)) in roles:
            pass
        roles.append(r)
    d_meet = c.someday(0, 240)
    day = c.day(d_meet)
    topics = [_topic(c, k, d_meet) for k in rng.sample(["fair", "hire", "prices", "software", "training", "move", "survey",
                                                 "delay"], rng.randint(2, 4))]  # fmt: skip
    owners = rng.sample(people, k=min(len(people), rng.randint(2, 4)))
    acts = []
    dues = sorted(c.after(d_meet, 3, 60) for _ in owners)
    for p, (tf, te), d in zip(owners, rng.sample(TASKS, len(owners)), dues, strict=True):
        acts.append({"who": p, "task": tf if c.fr else te, "by": c.day(d)})
    nxt = c.day(c.after(d_meet, 14, 45)) if rng.random() < 0.5 else ""
    return {"type": mt, "day": day, "people": list(zip(people, roles, strict=True)), "topics": topics, "acts": acts,
            "next": nxt}  # fmt: skip


def _raw_notes(c: Ctx, m: dict) -> str:
    who = ", ".join(f"{p.name} ({r})" for p, r in m["people"])
    lines = [c.t(f"{cap(m['type'])} – {m['day']}", f"{cap(m['type'])} – {m['day']}"),
             c.t(f"Présents : {who}", f"Present: {who}"), ""]  # fmt: skip
    lines += [f"- {t['raw']}" for t in m["topics"]]
    lines += ["", c.t("Actions :", "Actions:")]
    lines += [f"- {a['who'].first} : {a['task']} {c.t('pour le', 'by')} {a['by']}" if c.fr else
              f"- {a['who'].first}: {a['task']} by {a['by']}" for a in m["acts"]]  # fmt: skip
    if m["next"]:
        lines.append(c.t(f"Prochaine réunion : {m['next']}", f"Next meeting: {m['next']}"))
    return "\n".join(lines)


def gen_minutes(c: Ctx, think: bool) -> Ex:
    rng = c.rng
    m = _meeting(c)
    as_doc = rng.random() < 0.4
    w = c.t(" en document Word", " as a Word document") if as_doc else ""
    ask = rng.choice([c.t(f"Mets en forme le compte rendu de cette réunion{w}.", f"Turn these notes into proper minutes{w}."),
                      c.t(f"Fais le compte rendu à partir de mes notes{w}.", f"Write up the minutes from my notes{w}."),
                      c.t(f"Peux-tu rédiger le compte rendu{w} ?", f"Can you write the minutes{w}?")])  # fmt: skip
    user = style_prompt(c, ask, _raw_notes(c, m))
    who = ", ".join(f"{p.name} ({r})" for p, r in m["people"])
    decs = [t["dec"] for t in m["topics"]]
    n_dec, n_act = len(decs), len(m["acts"])
    c.derive(str(n_dec), str(n_act))
    reason = c.t(f"Notes en vrac → compte rendu : participants, {n_dec} décisions reformulées, {n_act} actions avec "
                 "responsable (nom complet depuis la liste des présents) et échéance. Rien d'ajouté.",
                 f"Raw notes → minutes: attendees, {n_dec} decisions rewritten, {n_act} actions with owner (full name "
                 "from the attendee list) and due date. Nothing added.") if think else None  # fmt: skip
    title = c.t(f"Compte rendu – {m['type']} du {m['day']}", f"Minutes – {m['type']}, {m['day']}")
    msgs = [*system_msg(c), {"role": "user", "content": user}]
    if as_doc:
        sections = [{"heading": c.t("Participants", "Attendees"), "content": who},
                    {"heading": c.t("Décisions", "Decisions"), "content": "\n".join(f"- {d}" for d in decs)},
                    {"heading": c.t("Actions", "Actions"),
                     "content": "\n".join(f"- {cap(a['task'])} – {a['who'].name}, {c.t('échéance', 'due')} {a['by']}"
                                          for a in m["acts"])}]  # fmt: skip
        if m["next"]:
            sections.append({"heading": c.t("Prochaine réunion", "Next meeting"), "content": m["next"]})
        a = {"role": "assistant", "content": "", "tool_calls": [call("make_document", {"title": title,
                                                                                      "sections": sections})]}
        if reason:
            a["reasoning_content"] = reason
        done = c.r(c.t(f"Le compte rendu est prêt : {n_dec} décisions et {n_act} actions, chacune avec son responsable "
                       "et son échéance. <<Veux-tu|Voulez-vous>> que je prépare le mail d'envoi aux participants ?",
                       f"The minutes are ready: {n_dec} decisions and {n_act} actions, each with its owner and due "
                       "date. Would you like me to draft the email sending them to the attendees?"))  # fmt: skip
        msgs += [a, {"role": "tool", "content": doc_result(title, len(sections))}, {"role": "assistant", "content": done}]
        return Ex("minutes", msgs, tools_for(c, {"make_document"}), think, {"kind": "doc"})
    rows = "\n".join(f"| {cap(a['task'])} | {a['who'].name} | {a['by']} |" for a in m["acts"])
    head = c.t("| Action | Responsable | Échéance |", "| Action | Owner | Due |")
    out = [f"**{title}**", c.t(f"**Participants** : {who}", f"**Attendees:** {who}"),
           c.t("**Décisions**", "**Decisions**") + "\n" + "\n".join(f"- {d}" for d in decs),
           c.t("**Actions**", "**Actions**") + f"\n{head}\n|---|---|---|\n{rows}"]  # fmt: skip
    if m["next"]:
        out.append(c.t(f"**Prochaine réunion** : {m['next']}", f"**Next meeting:** {m['next']}"))
    out.append(c.r(rng.choice([c.t("<<Je peux|Je peux>> en faire un document Word ou préparer le mail d'envoi aux "
                                   "participants.", "I can turn this into a Word document or draft the email to the "
                                   "attendees."), ""])))  # fmt: skip
    a = {"role": "assistant", "content": "\n\n".join(x for x in out if x)}
    if reason:
        a["reasoning_content"] = reason
    msgs.append(a)
    return Ex("minutes", msgs, tools_for(c, set()), think, {"kind": "inline"})


# ---------------------------------------------------------------- deck

PROJECTS = [("le déploiement du nouvel ERP", "the new ERP roll-out", "Déploiement ERP", "ERP roll-out"),
            ("l'ouverture de la nouvelle agence", "the opening of the new branch", "Nouvelle agence", "New branch"),
            ("la refonte du site internet", "the website redesign", "Refonte du site", "Website redesign"),
            ("le plan de réduction des déchets", "the waste reduction plan", "Réduction des déchets",
             "Waste reduction plan"),
            ("la rénovation de l'entrepôt", "the warehouse renovation", "Rénovation de l'entrepôt",
             "Warehouse renovation"),
            ("la dématérialisation des factures", "e-invoicing", "Dématérialisation des factures", "E-invoicing")]  # fmt: skip
AUDIENCES = [("le comité de direction", "the management committee"), ("le conseil d'administration", "the board"),
             ("l'équipe", "the team"), ("les élus", "the councillors"), ("le client", "the client")]  # fmt: skip
DONE = [("cahier des charges validé", "specifications approved"), ("prestataire choisi", "contractor selected"),
        ("équipe projet constituée", "project team set up"), ("première phase livrée", "first phase delivered"),
        ("tests utilisateurs terminés", "user testing completed"), ("financement obtenu", "funding secured")]  # fmt: skip
NEXT = [("formation des utilisateurs", "user training"), ("mise en service", "go-live"),
        ("bilan à mi-parcours", "mid-term review"), ("lancement de la deuxième phase", "start of phase two"),
        ("réception des travaux", "works handover")]  # fmt: skip
RISKS = [("disponibilité des équipes pendant l'été", "team availability over the summer"),
         ("délais de livraison du matériel", "equipment delivery times"),
         ("hausse du coût des matériaux", "rising material costs"),
         ("reprise des données de l'ancien outil", "migrating data from the old tool")]  # fmt: skip


def gen_deck(c: Ctx, think: bool) -> Ex:
    rng = c.rng
    i = 0 if c.fr else 1
    pr = rng.choice(PROJECTS)
    aud = rng.choice(AUDIENCES)[i]
    total = rng.randrange(20000, 900000, 5000)
    spent = round(total * rng.uniform(0.15, 0.95) / 500) * 500
    done = [x[i] for x in rng.sample(DONE, 2)]
    steps = [(x[i], d) for x, d in zip(rng.sample(NEXT, 2), c.dates(2), strict=True)]
    risk = rng.choice(RISKS)[i]
    T, S, R = eur(total, c.lang), eur(spent, c.lang), eur(total - spent, c.lang)
    P = pct(100 * spent / total, c.lang, 0)
    c.derive(R, P)
    ask = c.t(f"Prépare une présentation pour {aud} sur {pr[0]} : budget {T}, {S} consommés à ce jour ; fait : {done[0]}, "
              f"{done[1]} ; à venir : {steps[0][0]} ({steps[0][1]}), {steps[1][0]} ({steps[1][1]}) ; point de vigilance : "
              f"{risk}.",
              f"Prepare a presentation for {aud} on {pr[1]}: budget {T}, {S} spent so far; done: {done[0]}, {done[1]}; "
              f"next: {steps[0][0]} ({steps[0][1]}), {steps[1][0]} ({steps[1][1]}); watch point: {risk}.")  # fmt: skip
    title = c.t(f"{pr[2]} – point d'avancement", f"{pr[3]} – progress update")
    slides = [{"title": c.t("Où en est-on ?", "Where we stand"), "bullets": [cap(d) for d in done]},
              {"title": c.t("Budget", "Budget"),
               "bullets": [c.t(f"Budget total : {T}", f"Total budget: {T}"),
                           c.t(f"Consommé à ce jour : {S} ({P})", f"Spent to date: {S} ({P})"),
                           c.t(f"Reste disponible : {R}", f"Remaining: {R}")]},
              {"title": c.t("Prochaines étapes", "Next steps"),
               "bullets": [c.t(f"{cap(s)} : {d}", f"{cap(s)}: {d}") for s, d in steps]},
              {"title": c.t("Point de vigilance", "Watch point"), "bullets": [cap(risk)]}]  # fmt: skip
    n = len(slides)
    c.derive(str(n))
    reason = c.t(f"Quatre diapositives à partir des faits donnés : avancement, budget ({S} sur {T}, soit {P} ; reste "
                 f"{R}), étapes datées, vigilance. Aucun chiffre ajouté.",
                 f"Four slides from the facts given: progress, budget ({S} of {T}, i.e. {P}; {R} left), dated steps, "
                 "watch point. No figure added.") if think else None  # fmt: skip
    a = {"role": "assistant", "content": "", "tool_calls": [call("make_slides", {"title": title, "slides": slides})]}
    if reason:
        a["reasoning_content"] = reason
    nxt = rng.choice([c.t("ajouter un graphique du budget", "add a budget chart"),
                      c.t("ajouter une diapositive de décisions attendues", "add a slide on the decisions needed"),
                      c.t("en faire une version anglaise", "make an English version") if c.fr else
                      "make a French version"])  # fmt: skip
    user = style_prompt(c, ask)
    done_msg = c.r(c.t(f"La présentation est prête : {n} diapositives après la page de titre (avancement, budget, "
                       f"prochaines étapes et point de vigilance). <<Je peux|Je peux>> {nxt} si "
                       "<<tu veux|vous le souhaitez>>.",
                       f"The deck is ready: {n} slides after the title slide (progress, budget, next steps and the "
                       f"watch point). I can {nxt} if you like."))  # fmt: skip
    msgs = [*system_msg(c), {"role": "user", "content": user}, a,
            {"role": "tool", "content": deck_result(title, slides)}, {"role": "assistant", "content": done_msg}]
    return Ex("deck", msgs, tools_for(c, {"make_slides"}), think, {"kind": "status"})


# ---------------------------------------------------------------- chart

METRICS = [("chiffre d'affaires", "revenue", "k€", 120, 900), ("commandes", "orders", "", 80, 1400),
           ("tickets de support", "support tickets", "", 40, 600), ("visites du site", "website visits", "", 2000, 30000),
           ("heures supplémentaires", "overtime hours", "h", 20, 400)]  # fmt: skip
SITES = ["Lyon", "Lille", "Nantes", "Bordeaux", "Rennes", "Toulouse", "Strasbourg", "Dijon", "Grenoble", "Tours",
         "Reims", "Angers"]  # fmt: skip
POSTS = [("Salaires", "Salaries"), ("Loyers", "Rent"), ("Achats", "Purchasing"), ("Informatique", "IT"),
         ("Communication", "Communications"), ("Déplacements", "Travel"), ("Formation", "Training")]  # fmt: skip


def _n(v: float, c: Ctx) -> str:
    return num(v, c.lang)


def _run_chart(args: dict, c: Ctx, request: str) -> str:
    """The harness's own make_chart (birds/harness/tools/chart.py): its exact note, and the proof it took the figures
    as the user's (source « request », nothing reshaped)."""
    from birds.harness.tools.chart import make_chart

    ctx = SimpleNamespace(charts=[], lang=c.lang, request=request, step_info=None, said=request)
    out = make_chart(json.loads(json.dumps(args)), ctx)
    spec = ctx.charts[0]
    if spec.get("source") != "request" or spec.get("reshaped"):
        raise ValueError(f"chart not taken as the user's figures: {spec.get('source')} {spec.get('reshaped')}")
    return out


def gen_chart(c: Ctx, think: bool) -> Ex:
    rng = c.rng
    i = 0 if c.fr else 1
    kind = rng.choices(["line", "bar", "pie"], weights=[0.45, 0.35, 0.2])[0]
    if kind == "line":
        mf, me, unit, lo, hi = rng.choice(METRICS)
        k, start = rng.randint(6, 12), rng.randrange(0, 6)
        months = [MONTHS[(start + j) % 12][i] for j in range(k)]
        v, vals = rng.randint(lo, hi), []
        for _ in months:
            vals.append(v)
            v = max(lo // 2, round(v * rng.uniform(0.85, 1.18)))
        metric = mf if c.fr else me
        labels = [cap(m) for m in months]
        u = f" ({unit})" if unit else ""
        listing = ", ".join(f"{m} {_n(x, c)}" for m, x in zip(months, vals, strict=True))
        ask = c.t(f"Voici l'évolution de nos {metric}{u} : {listing}. Fais-en un graphique.",
                  f"Here are our monthly {metric}{u}: {listing}. Make a chart of it.")
        if mf == "chiffre d'affaires":  # a singular noun
            ask = c.t(f"Voici notre chiffre d'affaires mensuel{u} : {listing}. Fais-en un graphique.",
                      f"Here is our monthly revenue{u}: {listing}. Make a chart of it.")
        title = c.t(f"{cap(metric)} par mois", f"Monthly {metric}")
        args = {"title": title, "type": "line", "columns": [c.t("Mois", "Month"), cap(metric)],
                "rows": [[lab, x] for lab, x in zip(labels, vals, strict=True)]}  # fmt: skip
        hi_i = max(range(k), key=lambda j: vals[j])
        ch = 100 * (vals[-1] - vals[0]) / vals[0]
        P = pct(ch, c.lang, 0, sign=True)
        uu = f" {unit}" if unit else ""
        c.derive(P)
        say = c.t(f"Le point haut est en {months[hi_i]}, à {_n(vals[hi_i], c)}{uu}. Entre {months[0]} et {months[-1]}, "
                  f"on passe de {_n(vals[0], c)} à {_n(vals[-1], c)}{uu}, soit {P}.",
                  f"The peak is in {months[hi_i]}, at {_n(vals[hi_i], c)}{uu}. From {months[0]} to {months[-1]}, it goes "
                  f"from {_n(vals[0], c)} to {_n(vals[-1], c)}{uu}, i.e. {P}.")  # fmt: skip
        why = c.t(f"Série dans le temps → courbe. Max en {months[hi_i]} ; évolution ({_n(vals[-1], c)} − "
                  f"{_n(vals[0], c)}) / {_n(vals[0], c)} = {P}.",
                  f"Series over time → line. Peak in {months[hi_i]}; change ({_n(vals[-1], c)} − {_n(vals[0], c)}) / "
                  f"{_n(vals[0], c)} = {P}.")  # fmt: skip
    elif kind == "bar":
        sites = rng.sample(SITES, rng.randint(3, 7))
        mf, me, unit, lo, hi = rng.choice(METRICS[:3])
        vals = [rng.randint(lo, hi) for _ in sites]
        metric = mf if c.fr else me
        u = f" ({unit})" if unit else ""
        listing = ", ".join(f"{s} {_n(x, c)}" for s, x in zip(sites, vals, strict=True))
        ask = c.t(f"Compare nos agences sur les {metric} de l'année{u} : {listing}. Un graphique, s'il te plaît.",
                  f"Compare our branches on this year's {metric}{u}: {listing}. A chart, please.")
        if metric == "chiffre d'affaires":
            ask = f"Compare nos agences sur le chiffre d'affaires de l'année{u} : {listing}. Un graphique, s'il te plaît."
        if c.fr and not c.tu:
            ask = ask.replace("s'il te plaît", "s'il vous plaît")
        title = c.t(f"{cap(metric)} par agence", f"{cap(metric)} by branch")
        args = {"title": title, "type": "bar", "columns": [c.t("Agence", "Branch"), cap(metric)],
                "rows": [[s, x] for s, x in zip(sites, vals, strict=True)]}  # fmt: skip
        order = sorted(range(len(sites)), key=lambda j: -vals[j])
        top, low = order[0], order[-1]
        uu = f" {unit}" if unit else ""
        gap = vals[top] - vals[low]
        G = _n(gap, c)
        c.derive(G)
        say = c.t(f"{sites[top]} arrive en tête avec {_n(vals[top], c)}{uu}, {sites[low]} ferme la marche avec "
                  f"{_n(vals[low], c)}{uu} : un écart de {G}{uu}.",
                  f"{sites[top]} leads with {_n(vals[top], c)}{uu} and {sites[low]} is last with {_n(vals[low], c)}{uu}: "
                  f"a gap of {G}{uu}.")  # fmt: skip
        why = c.t(f"Comparaison entre agences → barres. Premier : {sites[top]} ; dernier : {sites[low]} ; écart "
                  f"{_n(vals[top], c)} − {_n(vals[low], c)} = {G}.",
                  f"Comparison across branches → bars. Top: {sites[top]}; last: {sites[low]}; gap "
                  f"{_n(vals[top], c)} − {_n(vals[low], c)} = {G}.")  # fmt: skip
    else:
        posts = rng.sample(POSTS, rng.randint(3, 5))  # 6 distinct multiples of 5 would exceed 100
        while True:  # distinct shares: a « largest item » that is really the largest
            cuts = sorted(rng.sample(range(5, 95, 5), len(posts) - 1))
            shares = [b - a for a, b in zip([0, *cuts], [*cuts, 100], strict=True)]
            if len(set(shares)) == len(shares):
                break
        names = [p[i] for p in posts]
        listing = ", ".join(f"{p} {pct(s, c.lang, 0)}" for p, s in zip(names, shares, strict=True))
        ask = c.t(f"Répartition de notre budget de fonctionnement : {listing}. Mets ça en camembert.",
                  f"Breakdown of our operating budget: {listing}. Put it in a pie chart.")
        title = c.t("Répartition du budget de fonctionnement", "Operating budget breakdown")
        args = {"title": title, "type": "pie", "columns": [c.t("Poste", "Item"), c.t("Part", "Share")],
                "rows": [[p, s] for p, s in zip(names, shares, strict=True)], "unit": "%"}  # fmt: skip
        order = sorted(range(len(names)), key=lambda j: -shares[j])
        a1, a2 = order[0], order[1]
        both = pct(shares[a1] + shares[a2], c.lang, 0)
        c.derive(both)
        say = c.t(f"{names[a1]} pèse le plus lourd ({pct(shares[a1], c.lang, 0)}), devant {names[a2].lower()} "
                  f"({pct(shares[a2], c.lang, 0)}) : à eux deux, {both} du budget.",
                  f"{names[a1]} is the largest item ({pct(shares[a1], c.lang, 0)}), ahead of {names[a2]} "
                  f"({pct(shares[a2], c.lang, 0)}): together, {both} of the budget.")  # fmt: skip
        why = c.t(f"Parts d'un tout → camembert. Deux premiers postes : {names[a1]} et {names[a2].lower()}, {both} "
                  "à eux deux.",
                  f"Parts of a whole → pie. Two largest items: {names[a1]} and {names[a2]}, {both} together.")  # fmt: skip
    if kind != "pie" and unit:
        args["unit"] = unit
    user = style_prompt(c, ask)
    note = _run_chart(args, c, user)
    a = {"role": "assistant", "content": "", "tool_calls": [call("make_chart", args)]}
    if think:
        a["reasoning_content"] = why
    msgs = [*system_msg(c), {"role": "user", "content": user}, a, {"role": "tool", "content": note},
            {"role": "assistant", "content": say}]
    return Ex("chart", msgs, tools_for(c, {"make_chart"}), think, {"kind": kind})


# ---------------------------------------------------------------- sheet

SHEET_TASKS = [("relancer les fournisseurs en retard", "chase late suppliers"),
               ("mettre à jour la grille tarifaire", "update the price list"),
               ("organiser la formation des nouveaux arrivants", "organise onboarding training"),
               ("préparer le rapport annuel", "prepare the annual report"),
               ("renouveler le contrat de maintenance", "renew the maintenance contract"),
               ("lancer l'enquête de satisfaction", "launch the satisfaction survey"),
               ("réviser le plan de prévention", "review the prevention plan"),
               ("planifier les entretiens annuels", "schedule the annual reviews")]  # fmt: skip


def gen_sheet(c: Ctx, think: bool) -> Ex:
    rng = c.rng
    i = 0 if c.fr else 1
    if rng.random() < 0.55:
        k = rng.randint(3, 6)
        people = [c.person() for _ in range(k)]
        tasks = [t[i] for t in rng.sample(SHEET_TASKS, k)]
        dates = c.dates(k)
        items = [c.t(f"{p.first} doit {t} avant le {d}", f"{p.first} to {t} by {d}") for p, t, d
                 in zip(people, tasks, dates, strict=True)]  # fmt: skip
        who = ", ".join(p.name for p in people)
        ask = c.t(f"Mets notre plan d'action dans un tableur de suivi. Équipe : {who}. Actions : {' ; '.join(items)}.",
                  f"Put our action plan in a tracking spreadsheet. Team: {who}. Actions: {'; '.join(items)}.")
        title = c.t("Plan d'action – suivi", "Action plan – tracking")
        cols = [c.t("Action", "Action"), c.t("Responsable", "Owner"), c.t("Échéance", "Due"), c.t("Statut", "Status")]
        rows = [[cap(t), p.name, d, c.t("À faire", "To do")] for p, t, d in zip(people, tasks, dates, strict=True)]
        c.derive(str(k))
        say = c.r(c.t(f"Le tableur de suivi est prêt : {k} actions, avec responsable, échéance et un statut « À faire » "
                      "à mettre à jour au fil de l'eau.",
                      f"The tracking sheet is ready: {k} actions with owner, due date and a « To do » status to update "
                      "as you go."))  # fmt: skip
        why = c.t(f"{k} actions → une ligne chacune ; le nom complet depuis la liste de l'équipe ; statut initial « À "
                  "faire ».", f"{k} actions → one row each; full name from the team list; initial status « To do ».")
        kind = "plan"
    else:
        posts = rng.sample(POSTS, rng.randint(3, 6))
        amounts = [rng.randrange(1000, 90000, 500) for _ in posts]
        names = [p[i] for p in posts]
        year = rng.choice([2027, 2027, 2026])
        listing = ", ".join(f"{p.lower() if c.fr else p} {eur(a, c.lang)}" for p, a in zip(names, amounts, strict=True))
        ask = c.t(f"Mets notre budget prévisionnel {year} dans un tableur, avec le total : {listing}.",
                  f"Put our {year} budget forecast in a spreadsheet, with the total: {listing}.")
        title = c.t(f"Budget prévisionnel {year}", f"Budget forecast {year}")
        cols = [c.t("Poste", "Item"), c.t("Montant (€)", "Amount (€)")]
        total = sum(amounts)
        rows = [[p, a] for p, a in zip(names, amounts, strict=True)] + [["Total", total]]
        T = eur(total, c.lang)
        c.derive(T, str(len(names)))
        say = c.t(f"Le tableur est prêt : {len(names)} postes pour un total de {T}.",
                  f"The spreadsheet is ready: {len(names)} items for a total of {T}.")
        why = c.t(f"Une ligne par poste, puis le total : {' + '.join(num(a, 'fr') for a in amounts)} = {num(total, 'fr')}.",
                  f"One row per item, then the total: {' + '.join(num(a, 'en') for a in amounts)} = {num(total, 'en')}.")
        c.derive(num(total, c.lang))
        kind = "budget"
    a = {"role": "assistant", "content": "", "tool_calls": [call("make_sheet", {"title": title, "columns": cols,
                                                                               "rows": rows})]}  # fmt: skip
    if think:
        a["reasoning_content"] = why
    msgs = [*system_msg(c), {"role": "user", "content": style_prompt(c, ask)}, a,
            {"role": "tool", "content": sheet_result(title, cols, rows)}, {"role": "assistant", "content": say}]
    return Ex("sheet", msgs, tools_for(c, {"make_sheet"}), think, {"kind": kind})


# ---------------------------------------------------------------- table (knowledge, inline)

# (subject FR, subject EN, columns FR, columns EN, rows FR, rows EN): general knowledge, stable, no figure
KNOWLEDGE_TABLES = [
    ("métriques d'entraînement d'un modèle", "training metrics of a model",
     ["Métrique", "Intérêt"], ["Metric", "What it tells you"],
     [["Loss d'entraînement", "Mesure l'écart entre les prédictions et les cibles sur les données vues"],
      ["Loss de validation", "Révèle le surapprentissage quand elle remonte alors que la loss d'entraînement baisse"],
      ["Perplexité", "Exponentielle de la loss moyenne par token, plus lisible pour un modèle de langage"],
      ["Exactitude (accuracy)", "Part des prédictions justes, simple mais trompeuse si les classes sont déséquilibrées"],
      ["Score F1", "Équilibre précision et rappel, utile quand une classe est rare"],
      ["Norme du gradient", "Repère une explosion ou une disparition du gradient"],
      ["Taux d'apprentissage", "Vérifie que le planning (montée puis décroissance) se déroule comme prévu"]],
     [["Training loss", "Measures the gap between predictions and targets on the data seen"],
      ["Validation loss", "Reveals overfitting when it rises while the training loss keeps falling"],
      ["Perplexity", "The exponential of the mean loss per token, easier to read for a language model"],
      ["Accuracy", "Share of correct predictions, simple but misleading when classes are imbalanced"],
      ["F1 score", "Balances precision and recall, useful when one class is rare"],
      ["Gradient norm", "Spots exploding or vanishing gradients"],
      ["Learning rate", "Checks that the schedule (warmup then decay) runs as planned"]]),
    ("méthodes de gestion de projet", "project management methods",
     ["Méthode", "Principe", "Quand l'utiliser"], ["Method", "Principle", "When to use it"],
     [["Cycle en V", "Phases successives, chaque étape de conception a son étape de test", "Besoin stable et "
       "exigences de conformité"],
      ["Scrum", "Sprints courts, revue et rétrospective à chaque fin de sprint", "Produit qui évolue avec les "
       "retours des utilisateurs"],
      ["Kanban", "Flux continu, travail en cours limité par colonne", "Demandes au fil de l'eau (support, maintenance)"],
      ["Gantt", "Planning des tâches et de leurs dépendances dans le temps", "Projet aux jalons fixes et aux "
       "équipes multiples"]],
     [["V-model", "Successive phases, each design step has its matching test step", "Stable needs and "
       "compliance requirements"],
      ["Scrum", "Short sprints, a review and a retrospective at the end of each", "A product that evolves with "
       "user feedback"],
      ["Kanban", "Continuous flow, work in progress limited per column", "Requests arriving over time (support, "
       "maintenance)"],
      ["Gantt", "Tasks and their dependencies laid out over time", "Fixed milestones and several teams"]]),
    ("formats de fichiers de données", "data file formats",
     ["Format", "Atout", "Limite"], ["Format", "Strength", "Limit"],
     [["CSV", "Lisible partout, léger", "Pas de types ni de formules, encodage parfois ambigu"],
      ["XLSX", "Formules, mise en forme, plusieurs feuilles", "Lourd à traiter en masse"],
      ["JSON", "Données imbriquées, standard des API", "Verbeux pour de grands tableaux"],
      ["Parquet", "Colonnes compressées, lecture rapide pour l'analyse", "Illisible sans outil dédié"]],
     [["CSV", "Readable everywhere, lightweight", "No types or formulas, encoding sometimes ambiguous"],
      ["XLSX", "Formulas, formatting, several sheets", "Heavy to process in bulk"],
      ["JSON", "Nested data, the standard of APIs", "Verbose for large tables"],
      ["Parquet", "Compressed columns, fast reads for analytics", "Unreadable without a dedicated tool"]]),
    ("sources d'électricité", "electricity sources",
     ["Source", "Atout", "Limite"], ["Source", "Strength", "Limit"],
     [["Solaire", "Production en journée, installation modulable", "Intermittente, nulle la nuit"],
      ["Éolien", "Bas carbone, production aussi en hiver", "Dépend du vent"],
      ["Hydraulique", "Pilotable, stockage possible par pompage", "Sites limités"],
      ["Nucléaire", "Bas carbone, production stable", "Peu flexible à court terme, déchets à gérer"]],
     [["Solar", "Daytime output, scalable installations", "Intermittent, none at night"],
      ["Wind", "Low carbon, produces in winter too", "Depends on the wind"],
      ["Hydro", "Dispatchable, storage through pumping", "Few suitable sites"],
      ["Nuclear", "Low carbon, steady output", "Little short-term flexibility, waste to manage"]]),
]
TABLE_ASKS = [
    ("Fais un tableau des {s} et de leur intérêt.", "Make a table of the {s} and what each one is for."),
    ("Tu peux me faire un tableau qui résume les {s} ?", "Can you put the {s} in a table?"),
    ("Tableau comparatif des {s}, s'il te plaît.", "A comparison table of the {s}, please."),
    ("Présente les {s} sous forme de tableau.", "Show the {s} as a table."),
]


def md_table(cols: list[str], rows: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
                     + ["| " + " | ".join(r) + " |" for r in rows])  # fmt: skip


def gen_table(c: Ctx, think: bool) -> Ex:
    """A table of knowledge asked in the chat: the answer is the filled Markdown table itself (sortable in the chat),
    never an empty spreadsheet; the tools are offered and none is called."""
    rng = c.rng
    sf, se, cf, ce, rf, re_ = rng.choice(KNOWLEDGE_TABLES)
    subject, cols, rows = c.t(sf, se), c.t(cf, ce), c.t(rf, re_)
    k = rng.randint(min(4, len(rows)), len(rows))
    rows = rows[:k]
    c.derive(*re.findall(r"\d+", " ".join(x for r in rows for x in r)))  # « Score F1 »: a name, not a figure
    fr_ask, en_ask = rng.choice(TABLE_ASKS)
    ask = c.t(fr_ask, en_ask).format(s=subject)
    if c.fr and c.tu is False:
        ask = ask.replace("Tu peux me", "Pouvez-vous me").replace("s'il te plaît", "s'il vous plaît")
    lead = c.t(f"Voici les {subject} en un tableau :", f"Here are the {subject} in one table:")
    user = style_prompt(c, ask)
    tu = c.fr and (bool(TU.search(user)) or user.startswith("Salut"))  # Bird mirrors the register the user wrote
    tail = c.t("Dis-moi si tu veux ce tableau en tableur, ou une ligne de plus." if tu else
               "Dites-moi si vous voulez ce tableau en tableur, ou une ligne de plus.",
               "Tell me if you want this table as a spreadsheet, or one more row.")  # fmt: skip
    say = lead + "\n\n" + md_table(cols, rows) + "\n\n" + tail
    why = c.t("Un tableau de connaissances, pas de données à mettre en fichier : je l'écris rempli dans la réponse.",
              "A table of knowledge, no data to put in a file: write it filled in the answer.")
    a = {"role": "assistant", "content": say}
    if think:
        a["reasoning_content"] = why
    msgs = [*system_msg(c), {"role": "user", "content": user}, a]
    return Ex("table", msgs, tools_for(c, set(), always=True), think, {"kind": "knowledge"})


# ---------------------------------------------------------------- translate


def gen_translate(rng: random.Random, lang: str) -> Ex:
    """One scenario rendered twice from one seed (FR names on both sides): the source pasted, the target answered."""
    seed = rng.randrange(2**31)
    dst = "en" if lang == "fr" else "fr"
    src_c, dst_c = make_ctx(random.Random(seed), lang, names="fr"), make_ctx(random.Random(seed), dst, names="fr")
    src_c.tu = dst_c.tu = False
    named = rng.random() < 0.6
    sides = []
    for cc in (src_c, dst_c):
        sc = M.scenario(cc)
        sides.append(f"{cc.t('Objet', 'Subject')} : {sc['subject']}\n\n" if cc.fr else f"Subject: {sc['subject']}\n\n")
        sides[-1] += M.email_text(cc, sc, sc["paras"], named)
    c = src_c
    c.rng = rng  # the user's styling draws from the outer stream, never from the shared seed
    ask = rng.choice([c.t("Traduis ce mail en anglais :", "Translate this email into French:"),
                      c.t("Tu peux me mettre ça en anglais ?", "Can you put this into French?"),
                      c.t("Version anglaise de ce message, s'il te plaît :", "French version of this message, please:")])
    if c.fr and rng.random() < 0.5:
        ask = ask.replace("Tu peux me", "Pouvez-vous me").replace("s'il te plaît", "s'il vous plaît")
    user = style_prompt(c, ask, sides[0], sep="\n\n")
    msgs = [*system_msg(c), {"role": "user", "content": user}, {"role": "assistant", "content": sides[1]}]
    tools = tools_for(c, set()) if rng.random() < 0.5 else None
    return Ex("translate", msgs, tools, False, {"kind": f"{lang}>{dst}", "answer_lang": dst, "ctx": c})


# ---------------------------------------------------------------- clarify


def gen_clarify(c: Ctx, think: bool) -> Ex:
    rng = c.rng
    k = rng.choice(["minutes", "deck", "reminder", "subject"])
    if k == "subject":
        # a vague subject (« la directive »): ONE short question and its likely answers, never a guess. With the
        # router on, the harness asks this itself (birds/harness/clarify.py, the « Question de Bird » card); this
        # is the model's own way when it answers alone (router off, Bird local without the router)
        vague = rng.choice([
            (("la directive", "Sur quelle directive <<veux-tu|voulez-vous>> travailler : NIS2 (cybersécurité), CSRD (durabilité), "
              "la directive Machines, ou une autre ?"),
             ("the directive", "Which directive should it cover: NIS2 (cybersecurity), CSRD "
              "(sustainability), the Machinery Directive, or another one?")),
            (("la norme", "De quelle norme s'agit-il : ISO 27001, ISO 9001, ISO 14001, ou une autre ?"),
             ("the standard", "Which standard do you mean: ISO 27001, ISO 9001, ISO 14001, or another one?")),
            (("le règlement européen", "Quel règlement européen <<veux-tu|voulez-vous>> couvrir : le RGPD, l'AI Act, DORA, ou un "
              "autre ?"),
             ("the EU regulation", "Which EU regulation should it cover: the GDPR, the AI Act, DORA, or another one?")),
        ])  # fmt: skip
        what = rng.choice([("un document", "a document"), ("une note", "a briefing note"),
                           ("une présentation", "a presentation")])  # fmt: skip
        ask = c.t(f"Fais {what[0]} sur {vague[0][0]}.", f"Make {what[1]} on {vague[1][0]}.")
        say = c.t(vague[0][1] + " <<Dis-le-moi|Dites-le-moi>> et je m'y mets ; sinon, je pars sur l'option la plus courante.",
                  vague[1][1] + " Tell me and I'll get going; otherwise I will go with the most common option.")
        why = c.t("Le sujet est une catégorie : deviner donnerait un document faux. Une seule question, avec les "
                  "réponses probables.", "The subject is a category: a guess would give a wrong document. One "
                  "question, with the likely answers.")  # fmt: skip
    elif k == "minutes":
        mt = rng.choice(MEETINGS)[0 if c.fr else 1]
        ask = c.t(f"Fais le compte rendu de la réunion ({mt}) de ce matin.", f"Write up the minutes of this morning's "
                                                                              f"{mt}.")  # fmt: skip
        say = (c.t(rng.choice([
            "Je n'ai pas les notes de cette réunion : sans elles, je devrais inventer. <<Colle-les|Collez-les>> ici, même "
            "en vrac (présents, points abordés, décisions, actions), et je les mets en forme.",
            "Pour le compte rendu, il me faut la matière : <<envoie-moi tes|envoyez-moi vos>> notes, même brutes "
            "(participants, décisions, qui fait quoi et pour quand), et je m'occupe de la mise en forme."]),
            rng.choice(["I don't have the notes from this meeting, and I won't make them up. Paste them here, even "
                        "rough (attendees, topics, decisions, actions), and I'll turn them into proper minutes.",
                        "To write the minutes I need the material: send me your notes, even raw (attendees, decisions, "
                        "who does what by when), and I'll format them."])))  # fmt: skip
        why = c.t("Aucune note fournie : je ne peux pas inventer les décisions ; je demande la matière.",
                  "No notes given: I cannot invent decisions; ask for the material.")
    elif k == "deck":
        per = rng.choice([("du trimestre", "quarterly"), ("de l'année", "annual"), ("du semestre", "half-year")])
        aud = rng.choice(AUDIENCES)[0 if c.fr else 1]
        ask = c.t(f"Fais une présentation sur nos résultats {per[0]} pour {aud}.",
                  f"Make a presentation of our {per[1]} results for {aud}.")
        say = (c.t("Avec plaisir. Pour ne rien inventer, il me faut <<tes|vos>> chiffres : chiffre d'affaires, résultat ou "
                      "marge, et la comparaison avec la période précédente si <<tu l'as|vous l'avez>>, plus les faits "
                      "marquants à mettre en avant. <<Colle-les|Collez-les>> ici ou <<joins|joignez>> le fichier, et je "
                      "prépare les diapositives.",
                      "Happy to. So that nothing is made up, I need your figures: revenue, profit or margin, the "
                      "comparison with the previous period if you have it, and the highlights to feature. Paste them "
                      "here or attach the file, and I'll build the slides."))  # fmt: skip
        why = c.t("Des résultats sans aucun chiffre : demander les données avant de faire le deck.",
                  "Results with no figure at all: ask for the data before building the deck.")
    else:
        client = c.org2()
        ask = c.t(f"Rédige une relance pour une facture impayée de {client['name']}.",
                  f"Write a reminder for an unpaid invoice from {client['name']}.")
        ph = c.t(("[numéro de facture]", "[montant]", "[date d'échéance]", "[Votre nom]"),
                 ("[invoice number]", "[amount]", "[due date]", "[Your name]"))
        body = c.t(f"Objet : Facture {ph[0]} – rappel d'échéance\n\nBonjour,\n\nSauf erreur de notre part, la facture "
                   f"{ph[0]} d'un montant de {ph[1]}, arrivée à échéance le {ph[2]}, n'a pas encore été réglée.\n\n"
                   "Pourriez-vous vérifier de votre côté et nous indiquer la date de règlement prévue ? Si le paiement a "
                   "été effectué entre-temps, merci de ne pas tenir compte de ce message.\n\nBien cordialement,\n"
                   f"{ph[3]}",
                   f"Subject: Invoice {ph[0]} – payment reminder\n\nHello,\n\nUnless I am mistaken, invoice {ph[0]} for "
                   f"{ph[1]}, which fell due on {ph[2]}, has not yet been paid.\n\nCould you check on your side and let "
                   "me know the expected payment date? If payment has been made in the meantime, please disregard this "
                   f"message.\n\nKind regards,\n{ph[3]}")  # fmt: skip
        say = body + "\n\n" + (c.t("<<Complète|Complétez>> les éléments entre crochets avant l'envoi.",
                                      "Fill in the items in brackets before sending."))
        why = c.t("Ni référence, ni montant, ni date : je laisse des crochets plutôt que d'inventer.",
                  "No reference, amount or date: brackets rather than made-up details.")
    user = style_prompt(c, ask)  # sets the register Bird answers in
    a = {"role": "assistant", "content": c.r(say)}
    if think:
        a["reasoning_content"] = why
    msgs = [*system_msg(c), {"role": "user", "content": user}, a]
    return Ex("clarify", msgs, tools_for(c, set(), always=True), think, {"kind": k})


# ---------------------------------------------------------------- Bird Models' own communication

BIRD_ASKS = {
    "company": (["C'est quoi, Bird Models ?", "Présente Bird Models en quelques phrases pour un partenaire.",
                 "Écris le paragraphe « À propos de Bird Models » pour un communiqué.",
                 "Rédige un court post LinkedIn pour présenter Bird Models."],
                ["What is Bird Models?", "Introduce Bird Models in a few sentences for a partner.",
                 "Write the « About Bird Models » paragraph for a press release.",
                 "Write a short LinkedIn post introducing Bird Models."]),
    "bird": (["Présente Bird à mes collègues en trois phrases.", "Pourquoi choisir Bird pour notre entreprise ?",
              "Qui es-tu, en deux mots ?"],
             ["Introduce Bird to my colleagues in three sentences.", "Why choose Bird for our company?",
              "Who are you, in a nutshell?"]),
    "founder": (["Qui a fondé Bird Models ?", "Qui est derrière Bird ?"],
                ["Who founded Bird Models?", "Who is behind Bird?"]),
    "contact": (["Qui contacter pour la presse chez Bird Models ?", "J'écris un article sur Bird : quel contact presse ?"],
                ["Who is the press contact at Bird Models?", "I'm writing a piece on Bird: who's the press contact?"]),
}  # fmt: skip


def _bird_answer(about: str, ask_i: int, c: Ctx) -> str:
    if about == "company" and ask_i == 3:
        return c.t("Bird Models, c'est une équipe française qui conçoit des petits modèles de langage pour de vrais "
                   "usages.\n\nSon premier modèle, Bird S 4B, est conçu en France et léger : environ 100 fois plus "
                   "petit qu'un grand modèle, en français et en anglais. Surtout, il s'installe là où ses utilisateurs "
                   "le décident (chez eux, dans le centre de leur choix ou sur un ordinateur), sur des sources "
                   "d'énergie variées.\n\nÀ découvrir sur askbird.io [1]",
                   "Bird Models is a French team building small language models for real work.\n\nIts first model, "
                   "Bird S 4B, is designed in France and light: about 100 times smaller than a large model, in French "
                   "and English. Above all, it installs wherever its users decide (on their premises, in the data "
                   "centre of their choice or on a computer), on varied energy sources.\n\nFind out more at askbird.io "
                   "[1]")  # fmt: skip
    if about == "company" and ask_i == 2:
        return c.t("**À propos de Bird Models**\n\nCofondée par Arthur Dubrou, Bird Models est une équipe française qui "
                   "conçoit des petits modèles de langage pour de vrais usages. Son premier modèle, Bird S 4B, est conçu "
                   "en France, léger, et peut être installé là où ses utilisateurs le décident, sur des sources "
                   "d'énergie variées. Siège : Paris. [1]",
                   "**About Bird Models**\n\nCo-founded by Arthur Dubrou, Bird Models is a French team building small "
                   "language models for real work. Its first model, Bird S 4B, is designed in France, light, and can be "
                   "installed wherever its users decide, on varied energy sources. Headquarters: Paris. [1]")  # fmt: skip
    if about == "company":
        return c.t("Bird Models est une équipe française, cofondée par Arthur Dubrou et basée à Paris, qui conçoit des "
                   "petits modèles de langage pour de vrais usages [1]. Son premier modèle, Bird S 4B, est conçu en "
                   "France et léger (environ 100 fois plus petit qu'un grand modèle) : on l'installe là où l'on veut, "
                   "sur des sources d'énergie variées.",
                   "Bird Models is a French team, co-founded by Arthur Dubrou and based in Paris, that builds small "
                   "language models for real work [1]. Its first model, Bird S 4B, is designed in France and light "
                   "(about 100 times smaller than a large model): you install it wherever you want, on varied energy "
                   "sources.")  # fmt: skip
    if about == "bird" and ask_i == 2:
        return c.t("Je suis Bird, l'assistant conçu en France par Bird Models [1]. Léger, je travaille en français et "
                   "en anglais, et je m'installe là où vous le décidez, sur des sources d'énergie variées.",
                   "I'm Bird, the assistant designed in France by Bird Models [1]. I'm light, I work in French and "
                   "English, and I install wherever you decide, on varied energy sources.")  # fmt: skip
    if about == "bird" and ask_i == 1:
        return c.t("Trois raisons, tirées de notre fiche officielle [1] :\n- **La légèreté** : Bird S 4B est environ "
                   "100 fois plus petit qu'un grand modèle.\n- **La liberté d'installation** : chez vous, dans le centre "
                   "de votre choix ou sur un ordinateur, sur des sources d'énergie variées.\n- **Conçu en France**, "
                   "par Bird Models, et à l'aise en français comme en anglais.",
                   "Three reasons, from our official fact sheet [1]:\n- **Lightness**: Bird S 4B is about 100 times "
                   "smaller than a large model.\n- **Freedom to install it**: on your premises, in the data centre of "
                   "your choice or on a computer, on varied energy sources.\n- **Designed in France** by Bird Models, "
                   "and fluent in French and English.")  # fmt: skip
    if about == "bird":
        return c.t("Bird est l'assistant d'intelligence artificielle conçu en France par Bird Models [1]. Son modèle, "
                   "Bird S 4B, est léger (environ 100 fois plus petit qu'un grand modèle) et travaille en français et "
                   "en anglais. On l'installe là où on le décide : chez soi, dans le centre de son choix ou sur un "
                   "ordinateur, sur des sources d'énergie variées.",
                   "Bird is the AI assistant designed in France by Bird Models [1]. Its model, Bird S 4B, is light "
                   "(about 100 times smaller than a large model) and works in French and English. You install it "
                   "wherever you decide: on your premises, in the data centre of your choice or on a computer, on "
                   "varied energy sources.")  # fmt: skip
    if about == "founder":
        return c.t("Bird Models a été cofondée par Arthur Dubrou [1]. C'est une équipe française, basée à Paris, qui "
                   "conçoit des petits modèles de langage pour de vrais usages, à commencer par Bird S 4B.",
                   "Bird Models was co-founded by Arthur Dubrou [1]. It is a French team, based in Paris, building "
                   "small language models for real work, starting with Bird S 4B.")  # fmt: skip
    return c.t("Le contact presse de Bird Models est Arthur Dubrou, son cofondateur : dubrou.arthur@gmail.com [1]. "
               "Le dossier de presse est sur askbird.io.",
               "Bird Models' press contact is Arthur Dubrou, its co-founder: dubrou.arthur@gmail.com [1]. The press kit "
               "is on askbird.io.")  # fmt: skip


def gen_bird(c: Ctx, think: bool) -> Ex:
    from birds.harness.tools.opendata.about import result

    rng = c.rng
    about = rng.choices(list(BIRD_ASKS), weights=[0.45, 0.3, 0.12, 0.13])[0]
    asks = BIRD_ASKS[about][0 if c.fr else 1]
    k = rng.randrange(len(asks))
    ask = asks[k]
    if c.fr and not c.tu:
        ask = ask.replace("Qui es-tu", "Qui êtes-vous")
    ctx = SimpleNamespace(lang=c.lang, sources=[], step_info=None)
    note = result(about, c.lang, ctx)
    a = {"role": "assistant", "content": "", "tool_calls": [call("about_bird", {"about": about})]}
    if think:
        a["reasoning_content"] = c.t("Une question sur Bird Models : la fiche officielle d'abord, puis seulement ses "
                                     "faits.", "A question about Bird Models: the official card first, then its "
                                     "facts only.")  # fmt: skip
    say = _bird_answer(about, k, c)
    msgs = [*system_msg(c), {"role": "user", "content": style_prompt(c, ask)}, a, {"role": "tool", "content": note},
            {"role": "assistant", "content": say}]
    return Ex("bird", msgs, tools_for(c, {"about_bird"}), think, {"kind": about})


# ---------------------------------------------------------------- validation

_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URLISH = re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+")
# French typography: a space (or no-break space) before « : ; ? ! »; never inside a URL, a time or a ratio
_TYPO = re.compile(r"[^\s\d/(\[]([:;?!])(?=\s|$)")


def _numbers(text: str) -> set[float]:
    return {abs(round(x, 2)) for x in extract_numbers(_URLISH.sub(" ", text))}


def _leaf_text(obj) -> str:
    if isinstance(obj, dict):
        return " ;\n".join(_leaf_text(v) for v in obj.values())
    if isinstance(obj, list):
        return " ;\n".join(_leaf_text(v) for v in obj)
    return "" if obj is None or isinstance(obj, bool) else str(obj)


def check(rec: dict) -> list[str]:
    """Problems of one record (empty = keep). Needs ``rec["meta"]`` (derived figures, answer language)."""
    out = list(schema_errors(rec))
    if out:
        return out
    meta = rec.get("meta") or {}
    msgs = rec["messages"]
    offered = {t["function"]["name"] for t in rec.get("tools") or []}
    for t in rec.get("tools") or []:
        name = t["function"]["name"]
        if name not in TOOLS_BY_NAME or t != TOOLS_BY_NAME[name]:
            out.append(f"tool {name}: not the catalogue's schema")
    given = " ;\n".join(m["content"] for m in msgs if m["role"] in ("user", "tool"))
    said = " ;\n".join(m["content"] for m in msgs if m["role"] == "user")
    allowed = _numbers(given) | _numbers(" ; ".join(meta.get("derived") or []))
    asked = next((m["content"] for m in msgs if m["role"] == "user"), "")
    for i, m in enumerate(msgs):
        if m["role"] != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            name, args = tc["function"]["name"], tc["function"]["arguments"]
            if name not in offered:
                out.append(f"msg {i}: {name} not offered")
                continue
            try:
                jsonschema.validate(args, TOOLS_BY_NAME[name]["function"]["parameters"])
            except jsonschema.ValidationError as e:
                out.append(f"msg {i}: {name} args: {e.message[:120]}")
            extra = _numbers(_leaf_text(args)) - allowed
            if extra:
                out.append(f"msg {i}: {name} args carry numbers not given or computed: {sorted(extra)[:5]}")
            if name == "draft_email":
                for addr in args.get("to") or []:
                    if addr not in said:
                        out.append(f"msg {i}: address {addr} not given by the user")
                if _EMAIL.search(str(args.get("body"))):
                    out.append(f"msg {i}: an address in the email body")
            if (b := brand_violation(_leaf_text(args), asked)) is not None:
                out.append(f"msg {i}: brand {b}")
        text = m["content"]
        for part in (text, m.get("reasoning_content") or ""):
            if _CJK.search(part):
                out.append(f"msg {i}: CJK")
        if (b := brand_violation(text, asked)) is not None:
            out.append(f"msg {i}: brand {b}")
        extra = _numbers(text) - allowed
        if extra:
            out.append(f"msg {i}: numbers not given or computed: {sorted(extra)[:5]}")
        if "bird" in text.lower() and re.search(r"\n(?:Bird|L'équipe Bird)\s*$", text):
            out.append(f"msg {i}: an email signed Bird")
        lang = meta.get("answer_lang", rec["lang"]) if i == len(msgs) - 1 else rec["lang"]
        if lang == "fr":
            for line in text.splitlines():
                if (t := _TYPO.search(_URLISH.sub(" ", line))) is not None:
                    out.append(f"msg {i}: French typography « {line[max(0, t.start() - 12): t.end() + 2]} »")
                    break
        if i == len(msgs) - 1 and len(text.split()) >= 12:
            got = detect_lang(text)[0]
            if got and got != lang:
                out.append(f"msg {i}: answer in {got}, expected {lang}")
    return out


# ---------------------------------------------------------------- contamination (evals, bench, bench scripts)


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text).replace("’", "'")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", t))


def _grams(text: str, n: int = 8) -> set[str]:
    w = fold(text).split()
    return {" ".join(w[j: j + n]) for j in range(len(w) - n + 1)}


@lru_cache(maxsize=1)
def eval_grams() -> frozenset[str]:
    """8-grams of every evaluation and benchmark text in the repository (string literals included)."""
    files = [*(ROOT / "evals").rglob("*"), *(ROOT / "bench").rglob("*"), *(ROOT / "scripts").glob("bench_*.py")]
    grams: set[str] = set()
    for f in files:
        if f.is_file() and f.suffix in (".json", ".jsonl", ".py", ".md", ".txt", ".yaml", ".yml", ".csv"):
            grams |= _grams(f.read_text(encoding="utf-8", errors="ignore"))
    return frozenset(grams)


def contaminated(rec: dict) -> bool:
    ev = eval_grams()
    return any(_grams(m["content"]) & ev for m in rec["messages"] if m["role"] == "user")


# ---------------------------------------------------------------- generation

GEN = {"mail": M.build, "minutes": gen_minutes, "deck": gen_deck, "chart": gen_chart, "sheet": gen_sheet,
       "clarify": gen_clarify, "bird": gen_bird, "table": gen_table}  # fmt: skip


def one(rng: random.Random, family: str, lang: str) -> tuple[Ex, Ctx]:
    if family == "translate":
        ex = gen_translate(rng, lang)
        return ex, ex.meta.pop("ctx")
    c = make_ctx(rng, lang)
    return GEN[family](c, rng.random() < THINK[family]), c


def to_record(ex: Ex, c: Ctx, n: int) -> dict:
    thinking = any((m.get("reasoning_content") or "").strip() for m in ex.messages)
    rec = {"id": f"{SOURCE}-{n:06d}", "source": SOURCE, "license": LICENSE, "lang": c.lang,
           "task": f"corporate_{ex.family}", "thinking": thinking, "messages": ex.messages}  # fmt: skip
    if ex.tools:
        rec["tools"] = ex.tools
    rec["meta"] = {"family": ex.family, **{k: v for k, v in ex.meta.items() if k != "ctx"},
                   "derived": sorted(c.derived), "answer_lang": ex.meta.get("answer_lang", c.lang)}  # fmt: skip
    return rec


def key(rec: dict) -> str:
    users = " | ".join(fold(m["content"]) for m in rec["messages"] if m["role"] == "user")
    return hashlib.sha1(f"{users} || {fold(rec['messages'][-1]['content'])}".encode()).hexdigest()


def generate(n: int, seed: int = 0, fr_share: float = 0.6) -> tuple[list[dict], dict]:
    """``n`` checked, deduplicated, uncontaminated records and the stats of what was dropped."""
    rng = random.Random(seed)
    fams, ws = zip(*FAMILIES, strict=True)
    seen, firsts, out = set(), Counter(), []
    stats = Counter()
    tries = 0
    while len(out) < n and tries < n * 4:
        tries += 1
        family = rng.choices(fams, weights=ws)[0]
        lang = "fr" if rng.random() < fr_share else "en"
        try:
            ex, c = one(random.Random(rng.randrange(2**63)), family, lang)
        except ValueError as e:  # the harness refused the chart: never kept
            stats[f"harness:{e}"[:60]] += 1
            continue
        rec = to_record(ex, c, len(out))
        problems = check(rec)
        if problems:
            stats["check: " + re.sub(r"^msg \d+: ", "", problems[0])[:50]] += 1
            continue
        k = key(rec)
        first = fold(next(m["content"] for m in rec["messages"] if m["role"] == "user"))
        if k in seen or firsts[first] >= 2:
            stats["duplicate"] += 1
            continue
        if contaminated(rec):
            stats["contaminated"] += 1
            continue
        seen.add(k)
        firsts[first] += 1
        out.append(rec)
    stats["tries"] = tries
    return out, dict(stats)


def train_view(rec: dict) -> dict:
    """The record as it goes into the mix (birds/schema.py), without the generator's metadata."""
    return {k: v for k, v in rec.items() if k != "meta"}


__all__ = ["BIRD_TOOLS", "FAMILIES", "check", "contaminated", "generate", "train_view"]
