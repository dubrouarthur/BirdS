"""find_demarche: « Vos droits et démarches », the official fiche of Service-Public.gouv.fr (DILA, Licence Ouverte
2.0) that answers an administrative need, with its card.

« Congé paternité salarié », « refaire ma carte d'identité », « déclarer un accident du travail »: the harness reads
the local index (``birds/harness/demarches_index.py``, imported weekly by ``scripts/demarches_import.py``: no network
at question time, so it also works offline in the secure mode), keeps the best BM25 candidates, and **the model picks
the fiche and the situation** in one structured call ``{"fiche_id": …, "situation": …}`` whose values can only be
the candidates' (schema enum; the BM25 order is the fallback when no model can be asked). The card is then built by
the harness from the fiche alone: situations as tabs, numbered sections, cases, CERFA forms with their links, online
services, competent body, the delays the fiche writes, the date it was updated, source and licence. Nothing is
written from the model's text.
"""

from __future__ import annotations

import copy
import json
import math
import re
from datetime import date, timedelta

from birds.harness import demarches_index as D
from birds.harness.guard import ToolError

from . import http

K = 6  # candidates shown to the model
MIN_SCORE = 4.0  # BM25 below this: no fiche is a match (the fallback's threshold; the model may also say « none »)
MIN_COVER = 0.5  # the fallback's fiche must name more than half of the request (idf-weighted): see cover()
BUDGET_S = 4.0
MAX_TOKENS = 60
_FID = re.compile(r"^F\d{1,7}$")

_HEAD = {
    "fr": ("Tu choisis la fiche officielle de Service-Public.gouv.fr qui répond à la demande, et la situation de la "
           "personne si la fiche en a plusieurs. Réponds par UNE ligne JSON "
           '{"fiche_id":"F…","situation":"…"} : fiche_id parmi les candidates, ou "none" si aucune ne répond à la '
           'demande ; situation : un des titres de situation de CETTE fiche, ou "" si la demande ne la dit pas. '
           "Préfère la fiche de démarche (comment faire) à la simple définition quand on demande comment faire."),
    "en": ("You pick the official Service-Public.gouv.fr fiche that answers the request, and the person's situation "
           "when the fiche has several. Answer with ONE JSON line "
           '{"fiche_id":"F…","situation":"…"}: fiche_id among the candidates, or "none" when none answers the '
           'request; situation: one of THIS fiche\'s situation titles, or "" when the request does not say it. '
           "Prefer the how-to fiche over a mere definition when asked how to do something."),
}  # fmt: skip


def schema(ids: list[str], situations: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"fiche_id": {"type": "string", "enum": [*ids, "none"]},
                       "situation": {"type": "string", "enum": ["", *situations]}},
        "required": ["fiche_id", "situation"],
        "additionalProperties": False,
    }  # fmt: skip


def messages(query: str, situation: str, cands: list[tuple[str, dict]], lang: str = "fr") -> list[dict]:
    lg = "en" if lang == "en" else "fr"
    rows = []
    for fid, d in cands:
        sits = " | ".join(d.get("situations") or [])
        rows.append(f"- {fid} · {d['title']} ({d.get('audience') or '?'}; {d.get('kind') or ''})"
                    + (f" — situations : {sits}" if sits else "") + (f" — {d['intro'][:140]}" if d.get("intro") else ""))  # fmt: skip
    ask = " ".join(f"{query} {situation}".split())[:300]
    return [{"role": "system", "content": _HEAD[lg] + "\nCandidates :\n" + "\n".join(rows)},
            {"role": "user", "content": ("Demande : " if lg == "fr" else "Request: ") + ask}]  # fmt: skip


# the fiches are in French: an English ask is searched with the French words of the same need (EN parity); the
# model still picks among the candidates, so a word missing here costs recall, never a wrong card
EN_FR = (
    (r"paternity", "paternité"), (r"maternity", "maternité"), (r"parental\s+leave", "congé parental"),
    (r"\bleave\b", "congé"), (r"sick\s+leave|sick\s+pay", "arrêt maladie indemnités journalières"),
    (r"(?:id|identity)\s+card", "carte d'identité"), (r"passport", "passeport"),
    (r"driving\s+licen[cs]e|driver'?s\s+licen[cs]e", "permis de conduire"),
    (r"criminal\s+record", "casier judiciaire extrait"), (r"birth\s+certificate", "acte de naissance"),
    (r"register\s+(?:a\s+)?birth|declare\s+(?:a\s+)?birth", "déclaration de naissance"),
    (r"unemployment", "allocation chômage"), (r"resign\w*", "démission"),
    (r"mutual\s+(?:agreement|termination)", "rupture conventionnelle"),
    (r"housing\s+(?:benefit|allowance|aid)", "aide personnalisée au logement"), (r"social\s+housing", "logement social"),
    (r"tax\s+return|income\s+tax", "déclaration de revenus impôt"), (r"register\s+to\s+vote|electoral", "listes électorales"),
    (r"proxy", "procuration"), (r"work(?:place)?\s+accident|injury\s+at\s+work", "accident du travail"),
    (r"marr(?:y|iage)|wedding", "mariage"), (r"civil\s+(?:union|partnership)", "pacs"),
    (r"car\s+registration|vehicle\s+registration", "carte grise immatriculer"), (r"residence\s+permit", "titre de séjour"),
    (r"paid\s+(?:leave|holidays)", "congés payés"), (r"withdraw\w*|cooling[- ]off", "droit de rétractation"),
    (r"moving\s+house|change\s+of\s+address|\bmove\b", "déménagement"), (r"\brenew\w*", "renouvellement"),
    (r"\blost\b|\bstolen\b", "perte vol"), (r"used\s+car|second[- ]hand\s+car", "véhicule d'occasion"),
)  # fmt: skip


def search_words(text: str) -> str:
    """The words BM25 reads: the user's, plus the French words of an English ask."""
    extra = [fr for pat, fr in EN_FR if re.search(pat, text or "", re.I)]
    return " ".join([text, *extra])


def _overlap(a: str, b: str) -> int:
    return len(set(D.tokens(a)) & set(D.tokens(b)))


def situation_of(titles: list[str], words: str) -> int:
    """The tab the user's words name (« né à l'étranger », « en CDD »), by shared content words; 0 when none."""
    best, at = 0, 0
    for i, t in enumerate(titles):
        n = _overlap(t, words)
        if n > best:
            best, at = n, i
    return at


def cover(idx, words: str, brief: dict, lang: str = "fr") -> float:
    """How much of the request the fiche names, 0..1: each content word weighs its idf (a word of the request that no
    fiche holds weighs the most: « passeport », « décès » when no fiche is about them), counted whole when it is in the
    fiche's title or situations, half when only in its summary or section titles. In English, the words no fiche
    holds are the untranslated English ones and are left out. Calibrated on the bench asks (docs/measures/
    demarches-2026-12-04.md): the BM25 fallback alone gave « comment faire un passeport ? » the identity card."""
    n = max(1, len(idx.docs))
    toks = [t for t in dict.fromkeys(D.tokens(words)) if idx.df(t) or lang != "en"]
    if not toks:
        return 0.0
    own = set(D.tokens(" ".join([brief.get("title", ""), *(brief.get("situations") or [])])))
    full = set(D.tokens(D._doc_text(brief)))
    w = {t: math.log(1 + (n - idx.df(t) + 0.5) / (idx.df(t) + 0.5)) for t in toks}
    return sum(v * (1.0 if t in own else 0.5 if t in full else 0.0) for t, v in w.items()) / sum(w.values())


def choose(drawer, query: str, situation: str, cands: list[tuple[str, dict, float]], lang: str = "fr",
           idx=None) -> tuple[str, str, dict]:
    """(fiche id or '', situation title or '', meta). The model's structured choice; the BM25 order when no model
    answers (router off, endpoint down, invalid JSON), and then only a fiche that scores ``MIN_SCORE`` and names
    more than ``MIN_COVER`` of the request (« none » otherwise: no card beats a wrong one)."""
    ids = [c[0] for c in cands]
    sits = list(dict.fromkeys(s for _, d, _ in cands for s in d.get("situations") or []))
    meta: dict = {"candidates": len(cands)}
    if drawer:
        from birds.harness.tools.draw import _call  # the same structured call as the drawings' composer

        obj, m = _call({**drawer, "budget": BUDGET_S}, messages(query, situation, [(c[0], c[1]) for c in cands], lang),
                       schema(ids, sits), MAX_TOKENS)  # fmt: skip
        meta.update(m)
        if isinstance(obj, dict) and obj.get("fiche_id") in [*ids, "none"]:
            fid = "" if obj["fiche_id"] == "none" else obj["fiche_id"]
            d = dict((c[0], c[1]) for c in cands).get(fid) or {}
            sit = obj.get("situation") if obj.get("situation") in (d.get("situations") or []) else ""
            meta["by"] = "model"
            return fid, sit, meta
        meta["invalid"] = True
    meta["by"] = "bm25"
    fid, d, score = cands[0]
    if score < MIN_SCORE:
        return "", "", meta
    if idx is not None:
        meta["cover"] = round(cover(idx, search_words(f"{query} {situation}"), d, lang), 2)
        if meta["cover"] <= MIN_COVER:
            return "", "", meta
    titles = d.get("situations") or []
    sit = titles[situation_of(titles, f"{situation} {query}")] if titles and _overlap(" ".join(titles), f"{situation} {query}") else ""
    return fid, sit, meta


# ---------------------------------------------------------------- the card

_UNIT_FR = {"days": "jours", "weeks": "semaines", "months": "mois", "years": "ans", "hours": "heures",
            "workdays": "jours ouvrés", "workable": "jours ouvrables"}  # fmt: skip


def _from_today(n: int, unit: str, today: date) -> str:
    if unit == "days":
        return (today + timedelta(days=n)).isoformat()
    if unit == "weeks":
        return (today + timedelta(weeks=n)).isoformat()
    if unit == "months":
        return D.add_months(today, n).isoformat()
    return ""  # hours, years: no date to show; working days: work_calendar (holidays), offered as a next ask


def _say_situation(t: str) -> str:
    """« Vous êtes né à l'étranger » as the user would say it: « je suis né à l'étranger »."""
    s = re.sub(r"^Vous\s+êtes\b", "je suis", t)
    s = re.sub(r"^Vous\s+avez\b", "j'ai", s)
    s = re.sub(r"^Vous\s+", "je ", s)
    return s[:1].lower() + s[1:] if s != t else t


def asks(f: dict, sel: int, dls: list[dict], today: date, lang: str) -> list[dict]:
    """2-3 next asks from the fiche itself: another situation (a new version of the card on that tab), the date of
    a delay in working days (work_calendar, holidays counted), a related question of the same fiche. In English, the
    prompts are English (the fiche's own titles stay quoted in French) and the French-only labels (related questions,
    section titles) give way to « Steps in English »."""
    fr = lang != "en"
    title = f["title"]
    pre = f"Démarche « {title} » : " if fr else f"Procedure “{title}”: "
    out: list[dict] = []
    titles = [s["title"] for s in f["situations"] if s.get("title")]
    for i, t in enumerate(titles):
        if i != sel and len(out) < 1:
            short = t if len(t) <= 34 else t[:33].rsplit(" ", 1)[0] + "…"
            out.append({"label": ("Cas : " if fr else "Case: ") + short,
                        "prompt": pre + (_say_situation(t) if fr else f"my situation is “{t}”")})  # fmt: skip
    work = next((d for d in dls if d["unit"] in ("workdays", "workable") and d.get("from_now")), None)
    if work and work["unit"] == "workdays":
        out.append({"label": (f"Date à J+{work['n']} ouvrés" if fr else f"Date {work['n']} working days on"),
                    "prompt": (f"J+{work['n']} ouvrés à partir du {today.isoformat()}" if fr else
                               f"{work['n']} working days from {today.isoformat()}")})  # fmt: skip
    if fr:
        for r in f.get("related") or []:
            if len(out) >= 3:
                break
            t = r["title"].rstrip(" ?")
            if 8 <= len(t) <= 38:
                out.append({"label": t, "prompt": f"Démarche : {r['title']}"})
        # then the fiche's own questions (its section titles): « Quelle est la durée du préavis de démission ? »
        steps = f["situations"][sel]["steps"] if f.get("situations") else []
        for st in steps[1:] + steps[:1]:
            if len(out) >= 3:
                break
            t = st.get("title", "").strip()
            label = t if len(t) <= 48 else t[:47].rsplit(" ", 1)[0] + "…"
            if t.endswith("?") and len(t) >= 12 and not any(a["label"] == label for a in out):
                out.append({"label": label, "prompt": pre + t})
    else:
        out.append({"label": "Steps in English", "prompt": pre + "explain each step in English"})
    # a fiche with few sections: its form and its competent body, both written in the fiche
    form = next((c for c in f.get("cerfa") or [] if c.get("num")), None)
    if form and len(out) < 2:
        out.append({"label": (f"Remplir le cerfa n° {form['num']}" if fr else f"Filling in form {form['num']}"),
                    "prompt": pre + (f"comment remplir le formulaire cerfa n° {form['num']} ?" if fr else
                                     f"how do I fill in form cerfa no. {form['num']}?")})  # fmt: skip
    body = (f.get("helpers") or f.get("bodies") or [None])[0]
    if body and len(out) < 2:
        out.append({"label": ("Qui contacter ?" if fr else "Who to contact?"),
                    "prompt": pre + ("quel organisme contacter ?" if fr else "which body should I contact?")})
    if len(out) < 2 and dls:  # no question, no form: the delays the fiche writes
        out.append({"label": ("Les délais" if fr else "The delays"),
                    "prompt": pre + ("quels délais respecter ?" if fr else "which delays apply?")})
    return out[:3]


def card(f: dict, situation: str, today: date, lang: str = "fr") -> dict:
    sits = copy.deepcopy(f["situations"])  # the index caches the fiche: the card trims its own copy
    sel = next((i for i, s in enumerate(sits) if s["title"] and s["title"] == situation), 0)
    dls = D.deadlines(sits[sel]["steps"])
    for d in dls:  # a date only where the fiche says the delay runs from the person's own act (« Rien n'est inventé »)
        d["date"] = _from_today(d["n"], d["unit"], today) if d.get("from_now") else ""
    body = (f.get("helpers") or f.get("bodies") or [None])[0]
    return fit({
        "type": "demarche", "id": f["id"], "title": f["title"], "intro": f.get("intro", ""),
        "kind": f.get("kind", ""), "audience": f.get("audience", ""), "folder": f.get("folder", ""),
        "url": http.link(f["url"]), "updated": f.get("updated", ""), "asof": today.isoformat(),
        "situations": sits, "selected": sel, "partial": bool(f.get("partial")),
        "cerfa": [{**c, "url": http.link(c["url"])} for c in f.get("cerfa") or [] if http.link(c["url"])][:4],
        "services": [{**s, "url": http.link(s["url"])} for s in f.get("services") or []
                     if http.link(s["url"]) and s.get("kind") in ("Téléservice", "Simulateur", "Modèle de document")][:3],
        "body": body, "bodies": (f.get("bodies") or [])[:3],
        "deadlines": dls,
        "source": {"label": D.SOURCE_LABEL, "url": http.link(f["url"])}, "license": D.LICENSE,
        "asks": asks(f, sel, dls, today, lang),
    })  # fmt: skip


CARD_BYTES = 15_000  # the history keeps a card of at most 16 kB (birds/web/widgets.py, MAX_PLOT_BYTES)


def _size(w: dict) -> int:
    return len(json.dumps(w, ensure_ascii=False, separators=(",", ":")))


def fit(w: dict, cap: int = CARD_BYTES) -> dict:
    """The card within ``cap`` characters, the fiche's order kept: fewer paragraphs per section first (« Lire la
    suite » then says the rest is on the full fiche), then the other situations' sections by title only, then fewer
    sections. Nothing is rewritten, only left for the full fiche one click away."""
    if _size(w) <= cap:
        return w
    sel = w["selected"]

    def trim(steps, n):
        for st in steps:
            if len(st["lines"]) > n:
                st["lines"], st["more"] = D.cut(st["lines"], n), True
            for c in st["cases"]:
                if len(c["lines"]) > max(1, n - 1):
                    c["lines"], c["more"] = D.cut(c["lines"], max(1, n - 1)), True

    for n in (6, 4, 3, 2):
        for s in w["situations"]:
            trim(s["steps"], n)
        if _size(w) <= cap:
            return w
    for i, s in enumerate(w["situations"]):
        if i != sel:
            trim(s["steps"], 0)
            for st in s["steps"]:
                st["cases"] = [{**c, "lines": []} for c in st["cases"][:3]]
    for n in (8, 6, 4, 3):
        if _size(w) <= cap:
            return w
        for s in w["situations"]:
            if len(s["steps"]) > n:
                s["steps"] = s["steps"][:n]
    for s in w["situations"]:
        trim(s["steps"], 1)
        for st in s["steps"]:
            st["cases"] = st["cases"][:3]
    if _size(w) <= cap:
        return w
    # last resort (a real fiche with many long situations): the person's situation alone, its first sections; the
    # other tabs stay one click away on the full fiche
    w["situations"], w["selected"] = [w["situations"][sel]], 0
    for n in (3, 2, 1):
        if _size(w) <= cap:
            return w
        w["situations"][0]["steps"] = w["situations"][0]["steps"][:n]
        for st in w["situations"][0]["steps"]:
            st["more"] = True
    if _size(w) > cap:  # never a card the history would refuse: the intro and the side blocks give way last
        w["intro"], w["bodies"], w["services"] = D.clean(w["intro"], 200), [], []
        for st in w["situations"][0]["steps"]:
            st["lines"] = [{**ln, "x": D.clean(ln.get("x", ""), 200)} for ln in st["lines"][:1]]
            st["cases"] = []
    return w


def _facts(w: dict, lang: str) -> str:
    s = w["situations"][w["selected"]]
    steps = []
    for i, st in enumerate(s["steps"][:8], 1):
        first = next((ln["x"] for ln in st["lines"] if ln["t"] in ("p", "li")), "")
        if not first and st["cases"]:
            first = "; ".join(f"{c['title']} : {next((ln['x'] for ln in c['lines'] if ln['t'] in ('p', 'li')), '')}"
                              for c in st["cases"][:2])  # fmt: skip
        steps.append(f"{i}. {st['title']} — {first[:220]}")
    cerfa = "; ".join(f"cerfa n° {c['num']} ({c['title']})" if c.get("num") else c["title"] for c in w["cerfa"])
    dls = "; ".join(d["text"] for d in w["deadlines"])
    return "\n".join(x for x in (
        ("Sections : " if lang == "fr" else "Sections: ") + "\n" + "\n".join(steps),
        ("Formulaires : " + cerfa) if cerfa else "",
        ("Organisme : " + w["body"]["title"]) if w.get("body") else "",
        ("Délais écrits dans la fiche : " + dls) if dls else "",
    ) if x)  # fmt: skip


def find_demarche(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = " ".join(str(args.get("query") or args.get("need") or "").split())[:160]
    sit_words = " ".join(str(args.get("situation") or "").split())[:80]
    if len(q) < 3:
        raise ToolError("query is empty: ask the user which administrative procedure")
    idx = D.load()
    if idx is None:
        ctx.step_info = {"found": 0}
        return ("Les fiches « Vos droits et démarches » ne sont pas encore importées sur ce serveur. Dis-le simplement "
                "et renvoie vers service-public.fr ; n'invente aucune règle ni aucun délai." if lang == "fr" else
                "The « Vos droits et démarches » fiches are not imported on this server yet. Say so and point to "
                "service-public.fr; invent no rule and no delay.")  # fmt: skip
    hits = idx.search(search_words(f"{q} {sit_words}"), K)
    cands = [(fid, idx.brief(fid), s) for fid, s in hits if idx.brief(fid)]
    if not cands:
        ctx.step_info = {"found": 0}
        return (f"Aucune fiche officielle ne correspond à « {q} ». Dis-le ; n'invente ni démarche ni formulaire."
                if lang == "fr" else f"No official fiche matches '{q}'. Say so; invent no procedure and no form.")  # fmt: skip
    drawer = getattr(ctx, "drawer", None)
    if drawer is None and callable(getattr(ctx, "drawer_of", None)):
        try:
            drawer = ctx.drawer_of()  # a native call: the model picks too, not only the prefilled one
        except Exception:  # noqa: BLE001 - the BM25 fallback then
            drawer = None
    fid, sit, meta = choose(drawer, q, sit_words, cands, lang, idx)
    f = idx.get(fid) if fid else None
    if f is None:
        ctx.step_info = {"found": 0, "pick": meta.get("by")}
        return (f"Aucune des fiches de Service-Public.gouv.fr ne répond à « {q} ». Dis-le en une phrase et propose de "
                "préciser la démarche ; n'invente aucune règle." if lang == "fr" else
                f"None of the Service-Public.gouv.fr fiches answers '{q}'. Say so and ask which procedure; invent "
                "no rule.")  # fmt: skip
    today = getattr(ctx, "today", None) or date.today()
    w = card(f, sit, today, lang)
    n = http.cite(ctx, w["url"])
    ctx.step_info = {"widget": w, "label": "Service-Public.gouv.fr", "found": 1, "pick": meta.get("by")}
    s_title = w["situations"][w["selected"]]["title"]
    head = (f"Fiche officielle Service-Public.gouv.fr (DILA) « {w['title']} », mise à jour le {w['updated'] or '?'}"
            + (f", situation « {s_title} »" if s_title else "") + ".")  # fmt: skip
    if lang == "fr":
        return (f"{head}\n{_facts(w, lang)}\nUne fiche est affichée sous ta réponse (étapes, formulaires, organisme). "
                f"Réponds en 3 à 5 phrases avec ces faits seulement, sans règle, montant ni délai ajouté ; dis que la "
                f"fiche détaille chaque étape. Source à citer : [{n}].")  # fmt: skip
    return (f"{head}\n{_facts(w, lang)}\nA card is shown under your answer (steps, forms, competent body). Answer in "
            f"English in 3 to 5 sentences with these facts only (the fiche is in French), no added rule, amount or "
            f"delay; say the card details each step. Source to cite: [{n}].")  # fmt: skip
