"""find_medicine: the official reference card of a medicine sold in France, from the public medicines database
(« Base de données publique des médicaments », BDPM: ANSM, HAS, UNCAM; Licence Ouverte), with its card.

« Fiche du Doliprane 1000 mg comprimé », « le Spasfon est-il remboursé ? », « générique du Clamoxyl 1 g »: the
harness reads the local index (``birds/harness/medicines_index.py``, imported by ``scripts/medicines_import.py``:
**no network at question time**, so the name of a medicine never leaves Bird). One speciality when the words name
exactly one (its whole name, a CIS or CIP code, or words only one speciality holds); otherwise the list of the
specialities that match, for the person to choose: Bird never picks a dose or a form for someone.

The card repeats the database, nothing more: name, form and route, active substances and doses, holder, marketing
authorisation and whether it is marketed, prescription and dispensing conditions, the packs with their reimbursement
rate and price, the generic group, the HAS opinions (SMR, ASMR) in the HAS's own words, the ANSM's current safety
information and supply notices as links, and the link to the official page (where the leaflet is). It always says what
it is: official reference information, **not medical advice** (« demandez à votre médecin ou à votre pharmacien »).
The tool's text tells the model the same: no dose, no « you can take », no interaction, nothing beyond the card.
"""

from __future__ import annotations

import json
from datetime import date

from birds.harness import medicines_index as M
from birds.harness.guard import ToolError

from . import http

PAGE = M.SITE + "/"
SOURCE = {"label": M.SOURCE_LABEL, "url": PAGE}
MAX_CARD_BYTES = 7600  # under the 8 kB every card is held to (birds/web/widgets.py)
MAX_LIST = 12
MAX_PACKS = 6


def index_for(ctx):
    """The index this run reads: the recording of the demo and of the tests when the run is a recorded one, else the
    imported one (None when it was never imported: the module is then not offered at all)."""
    if getattr(ctx, "recorded", None) is not None:
        return M.load(M.DEMO_PATH)
    return M.load()


def _current(rows: list[dict], today: date) -> list[dict]:
    """Safety information whose dates hold today (« from » passed, « to » not yet)."""
    t = today.isoformat()
    return [r for r in rows if r.get("from", "") <= t and (not r.get("to") or r["to"] >= t)]


def _substances(m: dict) -> list[dict]:
    """The active substances (« SA »); a therapeutic fraction (« FT ») is the same dose said otherwise: left out when
    its substance is there."""
    sa = [s for s in m["substances"] if s["part"] == "SA"] or m["substances"]
    out, seen = [], set()
    for s in sa:
        key = (s["name"], s["dose"], s["per"])
        if key not in seen:
            seen.add(key)
            out.append({"name": s["name"], "dose": s["dose"], "per": s["per"]})
    return out[:8]


def card(m: dict, idx, today: date, query: str = "", recorded: bool = False) -> dict:
    """One speciality's card from its index entry (pure: the tests call it on the recorded sample)."""
    packs = [{k: p[k] for k in ("label", "state", "date", "rate", "price", "fee", "agreed", "note")} for p in m["packs"]]
    w = {
        "type": "medicine", "v": 1, "mode": "medicine", "query": http.clean(query, 120),
        "med": {
            "cis": m["cis"], "name": m["name"], "form": m["form"], "routes": m["routes"], "holders": m["holders"],
            "amm": m["amm"], "marketed": m["marketed"], "flag": m["flag"], "watch": bool(m["watch"]), "atc": m["atc"],
            "substances": _substances(m), "rx": m["rx"], "packs": packs[:MAX_PACKS], "more_packs": max(0, len(packs) - MAX_PACKS),
            "generic": m["generic"], "smr": m["smr"], "asmr": m["asmr"], "info": _current(m["info"], today)[:4],
            "supply": m["supply"][:2], "page": M.page_url(m["cis"]),
        },
        **_stamp(idx, today, recorded),
    }  # fmt: skip
    return fit(w)


def _stamp(idx, today: date, recorded: bool) -> dict:
    built = idx.built
    try:
        old = (today - date.fromisoformat(built)).days > M.STALE_DAYS
    except ValueError:
        old = False
    return {"updated": idx.updated, "built": built, "stale": bool(old and not recorded), "asof": today.isoformat(),
            "source": SOURCE, "license": M.LICENSE}  # fmt: skip


def _size(w: dict) -> int:
    return len(json.dumps(w, ensure_ascii=False).encode())


def fit(w: dict) -> dict:
    """The card under its size cap: the oldest opinion of each kind goes first, then the packs' notes, the packs
    beyond three, the oldest information; the link to the official page holds everything that was left out."""
    med = w["med"]
    steps = (
        lambda: med["asmr"].__delitem__(slice(1, None)), lambda: med["smr"].__delitem__(slice(1, None)),
        lambda: [p.__setitem__("note", "") for p in med["packs"]],
        lambda: (med.__setitem__("more_packs", med["more_packs"] + max(0, len(med["packs"]) - 3)),
                 med["packs"].__delitem__(slice(3, None))),
        lambda: med["info"].__delitem__(slice(2, None)), lambda: med["rx"].__delitem__(slice(4, None)),
        lambda: med["asmr"].clear(), lambda: med["info"].clear(), lambda: med["substances"].__delitem__(slice(4, None)),
    )  # fmt: skip
    for step in steps:
        if _size(w) <= MAX_CARD_BYTES:
            break
        step()
    return w


def listing(hits: list[str], how: str, idx, today: date, query: str, recorded: bool = False) -> dict:
    items = [{"cis": c, "name": idx.docs[c][0], "substances": idx.docs[c][1], "marketed": bool(idx.docs[c][2])}
             for c in hits[:MAX_LIST]]  # fmt: skip
    return {"type": "medicine", "v": 1, "mode": "list", "query": http.clean(query, 120), "how": how, "total": len(hits),
            "items": items, "page": PAGE, **_stamp(idx, today, recorded)}  # fmt: skip


_GENERIC_FR = {"princeps": "princeps (médicament de référence)", "generic": "générique",
               "generic_dose": "générique par complémentarité posologique", "generic_sub": "générique substituable"}  # fmt: skip
_GENERIC_EN = {"princeps": "originator (reference medicine)", "generic": "generic",
               "generic_dose": "generic by dose complementarity", "generic_sub": "substitutable generic"}  # fmt: skip
RULES_FR = ("C'est une information officielle de référence, pas un avis médical. Reprends seulement ce que dit la fiche, "
            "dans ses mots ; ne donne aucune posologie, aucun conseil de prise, aucune association ni interaction, aucune "
            "indication pour une personne, et n'ajoute aucune affirmation médicale qui n'est pas sur la fiche. Termine par : "
            "« Pour tout usage, demandez à votre médecin ou à votre pharmacien. »")  # fmt: skip
RULES_EN = ("This is official reference information, not medical advice. Repeat only what the card says, in its words; "
            "give no dosage, no advice on taking it, no combination or interaction, no indication for a person, and add "
            "no medical claim that is not on the card. End with: 'For any use, ask your doctor or pharmacist.'")  # fmt: skip


def _fr_date(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) == 10 else "?"


def find_medicine(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = " ".join(str(args.get("name") or args.get("query") or args.get("medicine") or "").split())[:160]
    if len(q) < 2:
        raise ToolError("name is empty: ask the user which medicine (its name as written on the box)")
    idx = index_for(ctx)
    if idx is None:
        raise ToolError("the medicines database is not imported on this server (scripts/medicines_import.py)")
    if getattr(ctx, "attached", False):
        from birds.harness.tools.places import own_words

        if not own_words(q, ctx.request):  # a name read in someone's prescription or report is never looked up
            raise ToolError("a medicine read in an attached file is never looked up; ask the user to type its name")
    today = getattr(ctx, "today", None) or date.today()
    recorded = getattr(ctx, "recorded", None) is not None
    hits, how = idx.search(q)
    rules = RULES_FR if lang == "fr" else RULES_EN
    upd = _fr_date(idx.updated) if lang == "fr" else idx.updated
    if not hits:
        ctx.step_info = {"found": 0}
        return (f"Aucune spécialité nommée « {q} » dans la base de données publique des médicaments (mise à jour du "
                f"{upd}). Dis-le simplement, demande le nom exact écrit sur la boîte et donne le site officiel {PAGE} ; "
                "n'invente aucune information sur ce médicament et ne donne aucun conseil médical." if lang == "fr" else
                f"No medicine named '{q}' in the French public medicines database (updated {upd}). Say so, ask for the "
                f"exact name written on the box and give the official site {PAGE}; invent nothing about this medicine "
                "and give no medical advice.")  # fmt: skip
    n = http.cite(ctx, PAGE)
    m = idx.get(hits[0]) if len(hits) == 1 or how in ("exact", "code") else None
    if m is None:
        w = listing(hits, how, idx, today, q, recorded)
        ctx.step_info = {"widget": w, "label": "BDPM", "found": len(hits)}
        names = " ; ".join(f"{x['name']} ({x['substances']})" if x["substances"] else x["name"] for x in w["items"][:8])
        if lang == "fr":
            return (f"{len(hits)} spécialités correspondent à « {q} » dans la base de données publique des médicaments "
                    f"(mise à jour du {upd}) : {names}{'…' if len(hits) > 8 else ''}. Une liste est affichée sous ta "
                    "réponse : dis en une ou deux phrases qu'il existe plusieurs spécialités (dosages, formes) et demande "
                    f"laquelle, sans en choisir une à la place de la personne. {rules} Source à citer : [{n}].")  # fmt: skip
        return (f"{len(hits)} medicines match '{q}' in the French public medicines database (updated {upd}): {names}"
                f"{'…' if len(hits) > 8 else ''}. A list is shown under your answer: say in one or two sentences that "
                f"several medicines exist (strengths, forms) and ask which one, without choosing for the person. {rules} "
                f"Source to cite: [{n}].")  # fmt: skip
    w = card(m, idx, today, q, recorded)
    ctx.step_info = {"widget": w, "label": "BDPM", "found": 1}
    return summary(w, lang, n, rules, upd)


def summary(w: dict, lang: str, n: int, rules: str, upd: str) -> str:
    """The tool's text for one speciality: the card's facts in a line, the source's words kept in French."""
    med = w["med"]
    fr = lang == "fr"
    subs = ", ".join(f"{s['name']} {s['dose']}".strip() + (f" ({s['per']})" if s["per"] else "") for s in med["substances"])
    packs = []
    for p in med["packs"][:3]:
        bits = [p["label"], p["state"]]
        if p["rate"]:
            bits.append(("remboursement " if fr else "reimbursement ") + p["rate"])
        if p["price"]:
            bits.append((f"prix {p['price']} €" if fr else f"price €{p['price'].replace(',', '.')}")
                        + ((f" dont {p['fee']} € d'honoraire de dispensation" if fr else
                            f" incl. €{p['fee'].replace(',', '.')} dispensing fee") if p["fee"] else ""))  # fmt: skip
        packs.append(", ".join(b for b in bits if b))
    g = med["generic"]
    smr, asmr = (med["smr"] or [None])[0], (med["asmr"] or [None])[0]
    rx = "; ".join(med["rx"])
    if fr:
        parts = [
            f"Fiche officielle (base de données publique des médicaments, mise à jour du {upd}) : {med['name']}",
            f"forme : {med['form']}, voie : {', '.join(med['routes']) or '—'}",
            f"substance(s) active(s) : {subs or '—'}", f"titulaire : {', '.join(med['holders']) or '—'}",
            f"{med['amm']['status']} (AMM du {_fr_date(med['amm']['date'])}), {med['marketed'].lower()}",
            f"conditions de prescription et de délivrance : {rx or 'aucune indiquée dans la base'}",
            f"présentations : {' | '.join(packs) or '—'}",
        ]
        if g:
            parts.append(f"groupe générique : {g['label']} ({_GENERIC_FR.get(g['type'], g['type'])})")
        if smr:
            parts.append(f"avis HAS, service médical rendu (SMR) du {_fr_date(smr['date'])} : {smr['value']} — « {smr['text']} »")
        if asmr:
            parts.append(f"amélioration du SMR (ASMR) du {_fr_date(asmr['date'])} : {asmr['value']} — « {asmr['text']} »")
        if med["info"]:
            parts.append("informations de sécurité de l'ANSM en cours : " + " ; ".join(i["title"] for i in med["info"]))
        if med["supply"]:
            parts.append("disponibilité (ANSM) : " + " ; ".join(s["status"] for s in med["supply"]))
        return (" ; ".join(parts) + f". Page officielle (notice, RCP) : {med['page']} . Une fiche est affichée sous ta "
                f"réponse : réponds en 2 ou 3 phrases à la question posée avec ces informations exactes. {rules} Source à "
                f"citer : [{n}].")  # fmt: skip
    parts = [
        f"Official record (French public medicines database, updated {upd}; the source is in French): {med['name']}",
        f"form: {med['form']}, route: {', '.join(med['routes']) or '—'}", f"active substance(s): {subs or '—'}",
        f"marketing authorisation holder: {', '.join(med['holders']) or '—'}",
        f"{med['amm']['status']} (authorised {med['amm']['date'] or '?'}), {med['marketed']}",
        f"prescription and dispensing conditions: {rx or 'none listed in the database'}",
        f"packs: {' | '.join(packs) or '—'}",
    ]
    if g:
        parts.append(f"generic group: {g['label']} ({_GENERIC_EN.get(g['type'], g['type'])})")
    if smr:
        parts.append(f"HAS opinion, clinical benefit (SMR) of {smr['date']}: {smr['value']} — « {smr['text']} »")
    if asmr:
        parts.append(f"clinical added value (ASMR) of {asmr['date']}: {asmr['value']} — « {asmr['text']} »")
    if med["info"]:
        parts.append("current ANSM safety information: " + "; ".join(i["title"] for i in med["info"]))
    if med["supply"]:
        parts.append("supply (ANSM): " + "; ".join(s["status"] for s in med["supply"]))
    return ("; ".join(parts) + f". Official page (leaflet, SmPC, in French): {med['page']} . A card is shown under your "
            f"answer: answer the question in 2 or 3 sentences with these exact facts; keep the French wording of the "
            f"statuses and opinions, you may gloss it. {rules} Source to cite: [{n}].")  # fmt: skip
