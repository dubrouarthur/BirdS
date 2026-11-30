"""The scripted demo's answer under an open-data card (birds/web/backends.py, scenario_opendata).

Written from the card's own fields (tool results recorded by scripts/opendata_live.py --demo), never invented: the
live model writes its own sentence from the same tool result. A card the recording does not hold gets a calm
« not in the demo data » answer, never a made-up figure.
"""

from __future__ import annotations

MONTHS_FR = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
MONTHS_EN = "January February March April May June July August September October November December".split()


def _t(lang: str, fr: str, en: str) -> str:
    return en if lang == "en" else fr


def _num(x, lang: str, digits: int = 1) -> str:
    if x is None:
        return "—"
    s = f"{x:,.{digits}f}" if isinstance(x, float) and not float(x).is_integer() else f"{int(x):,}"
    return s.replace(",", " ").replace(".", ",") if lang == "fr" else s


def _day(iso: str, lang: str) -> str:
    y, m, d = (int(x) for x in str(iso)[:10].split("-"))
    return f"{d} {MONTHS_FR[m - 1]} {y}" if lang == "fr" else f"{MONTHS_EN[m - 1]} {d}, {y}"


def answer(tool: str, widgets: list[dict], charts: list[dict], info: dict, lang: str) -> tuple[str, dict]:
    """(answer text with its [1] citation, {source url: title})."""
    q = next((x for x in widgets if x.get("type") == "quote"), None)
    if tool == "get_quote" and q is not None:  # markets (tools/opendata/finance.py)
        return _quote(q, lang), {s["url"]: s["label"] for s in q.get("sources") or [] if s.get("url")}
    g = next((x for x in widgets if x.get("type") == "plot"), None)
    if tool == "plot_function" and g is not None:  # the scientific grapher: computed, so the same as live
        return _plot(g, lang), {}
    r = next((x for x in widgets if x.get("type") == "route"), None)
    if tool == "route_travel" and r is not None:  # road routes (tools/opendata/route.py)
        return _route(r, lang), {r["source"]["url"]: r["source"]["label"]}
    w = next((x for x in widgets if x.get("type") in ("calendar", "entity", "tenders", "papers", "commune")), None)
    if tool == "get_statistics" and charts:
        return _stats(charts[0], lang)
    if w is None:
        return (_t(lang, "Ces données ne font pas partie de l'enregistrement de démonstration. Avec le vrai modèle, "
                   "Bird interroge la source officielle en direct et affiche sa fiche, source et licence comprises.",
                   "This data is not part of the demo recording. With the real model, Bird queries the official "
                   "source live and shows its card, with source and licence."), {})  # fmt: skip
    src = w.get("source") or {}
    titles = {src.get("url", ""): src.get("label", "")} if src.get("url") else {}
    return {"calendar": _calendar, "entity": _entity, "tenders": _tenders, "papers": _papers,
            "commune": _commune}[w["type"]](w, lang), titles  # fmt: skip


def _plot(w: dict, lang: str) -> str:
    """One or two sentences from the graph's own points (computed by the harness, birds/harness/plotmath.py)."""
    names = [c["label"] for c in w.get("curves") or [] if c.get("role") != "derivative"]
    pts = w.get("points") or []
    sep = " ; " if lang == "fr" else ", "
    roots = [p["xt"] for p in pts if p["kind"] == "root"]
    turns = [f"({p['xt']}{sep}{p['yt']})" for p in pts if p["kind"] in ("min", "max")]
    cross = [f"({p['xt']}{sep}{p['yt']})" for p in pts if p["kind"] == "cross"]
    joined = " et ".join(f"**{n}**" for n in names) if lang == "fr" else " and ".join(f"**{n}**" for n in names)
    out = [_t(lang, f"Voici {joined} sur {w.get('range_text', '')}.", f"Here is {joined} on {w.get('range_text', '')}.")]
    if roots and len(names) == 1:
        out.append(_t(lang, f"Elle s'annule en x = {', '.join(roots[:6])}.", f"It is zero at x = {', '.join(roots[:6])}."))
    if turns and len(names) == 1:
        out.append(_t(lang, f"Extremums locaux : {', '.join(turns[:4])}.", f"Local extrema: {', '.join(turns[:4])}."))
    if cross:
        out.append(_t(lang, f"Les courbes se coupent en {', '.join(cross[:4])}.", f"The curves cross at {', '.join(cross[:4])}."))
    return " ".join(out)


def _span(p: dict, lang: str) -> str:
    if p.get("open"):
        return _t(lang, f"à partir du {_day(p['start'], lang)}", f"from {_day(p['start'], lang)}")
    if p["start"] == p["last"]:
        return _t(lang, f"le {_day(p['start'], lang)}", f"on {_day(p['start'], lang)}")
    return _t(lang, f"du {_day(p['start'], lang)} au {_day(p['last'], lang)}",
              f"from {_day(p['start'], lang)} to {_day(p['last'], lang)}")  # fmt: skip


def _school(w: dict, lang: str) -> str:
    """The first period to come (or the one of the date asked), its resume day and the leave that covers it."""
    s = w["school"]
    ps = s.get("periods") or []
    multi = len(s.get("zones") or []) > 1
    if w.get("mode") == "day" and w.get("day"):
        d = w["day"]
        inside = d.get("school") or []
        if inside:
            names = ", ".join(f"{x['name']}" + (f" ({x['zone']})" if multi else "") for x in inside)
            return _t(lang, f"Oui : le {_day(d['d'], lang)} tombe pendant les vacances scolaires ({s['label']}) : "
                            f"**{names}** [1].",
                      f"Yes: {_day(d['d'], lang)} falls in the school holidays ({s['label']}): **{names}** [1].")  # fmt: skip
        return _t(lang, f"Non : le {_day(d['d'], lang)} n'est pas pendant les vacances scolaires ({s['label']}) [1].",
                  f"No: {_day(d['d'], lang)} is not in the school holidays ({s['label']}) [1].")  # fmt: skip
    first = next((p for p in ps if p.get("status") != "past"), ps[0] if ps else None)
    if first is None:
        return _t(lang, "Aucune période de vacances sur cette période [1].", "No school holidays in this period [1].")
    zs = ", ".join(first.get("zones") or [first["zone"]]) if multi else ""
    resume = (_t(lang, f", reprise des cours le {_day(first['resume'], lang)}",
                 f", classes resume on {_day(first['resume'], lang)}") if first.get("resume") else "")  # fmt: skip
    leave = (_t(lang, f" ; {first['leave']} jours ouvrés à poser pour couvrir la période",
                f"; {first['leave']} working days of leave cover it") if first.get("leave") else "")  # fmt: skip
    more = len(ps) - 1
    tail = (_t(lang, f" La fiche détaille les {more} autres périodes.", f" The card lists the {more} other periods.")
            if more > 0 else "")  # fmt: skip
    who = f" ({_t(lang, 'zone', 'zone')}{'s' if zs.count(',') else ''} {zs})" if zs else f" ({s['label']})"
    return (f"**{first['name']}**{who} : {_span(first, lang)}{resume}{leave} [1].{tail}" if lang == "fr" else
            f"**{first['name']}**{who}: {_span(first, lang)}{resume}{leave} [1].{tail}")  # fmt: skip


def _calendar(w: dict, lang: str) -> str:
    if w.get("school"):
        return _school(w, lang)
    zone = (w.get("zone") or {}).get("label", "")
    hol = w.get("holidays") or []
    c = w.get("counts") or {}
    if w.get("mode") == "month":
        m = int(w["month"])
        month = f"{MONTHS_FR[m - 1]} {w['year']}" if lang == "fr" else f"{MONTHS_EN[m - 1]} {w['year']}"
        names = ", ".join(f"**{h['name']}** ({_day(h['d'], lang)})" for h in hol)
        return _t(
            lang,
            f"En {month} ({zone}), on compte **{c.get('workdays')} jours ouvrés** et {c.get('workable')} jours "
            f"ouvrables [1]. Jours fériés du mois : {names or 'aucun'}.",
            f"{month} ({zone}) has **{c.get('workdays')} working days** [1]. Public holidays this month: "
            f"{names or 'none'}.",
        )
    if w.get("mode") == "year":
        firsts = ", ".join(f"{h['name']} ({_day(h['d'], lang)})" for h in hol[:3])
        return _t(
            lang,
            f"**{len(hol)} jours fériés** en {w['year']} ({zone}), pour {c.get('workdays')} jours ouvrés dans l'année "
            f"[1]. Les premiers : {firsts}. La liste complète est dans la fiche.",
            f"**{len(hol)} public holidays** in {w['year']} ({zone}), for {c.get('workdays')} working days in the "
            f"year [1]. The first ones: {firsts}. The full list is in the card.",
        )
    if w.get("mode") == "deadline" and w.get("deadline"):
        d = w["deadline"]
        return _t(lang, f"{d['days']} jours ouvrés après le {_day(d['start'], lang)} : **{_day(d['end'], lang)}** [1].",
                  f"{d['days']} working days after {_day(d['start'], lang)}: **{_day(d['end'], lang)}** [1].")  # fmt: skip
    d = w.get("day") or {}
    return _t(lang, f"Le {_day(d.get('d', ''), lang)} : {('férié, ' + d['holiday']) if d.get('holiday') else 'pas un jour férié'} [1].",
              f"{_day(d.get('d', ''), lang)}: {('a public holiday, ' + d['holiday']) if d.get('holiday') else 'not a public holiday'} [1].")  # fmt: skip


def _entity(w: dict, lang: str) -> str:
    lead = f"**{w.get('title')}**" + (f", {w['description']}" if w.get("description") else "")
    return _t(lang, f"{lead} [1]. La fiche reprend l'extrait de Wikipédia et les données clés de Wikidata.",
              f"{lead} [1]. The card shows the Wikipedia extract and the key facts from Wikidata.")  # fmt: skip


def _tenders(w: dict, lang: str) -> str:
    items = w.get("items") or []
    if not items:
        return _t(lang, f"Aucun avis « {w.get('query')} » publié sur le BOAMP sur la période [1].",
                  f"No notice for “{w.get('query')}” published on the BOAMP in this period [1].")  # fmt: skip
    first = items[0]
    dl = f", réponse avant le {_day(first['deadline'], lang)}" if first.get("deadline") and lang == "fr" else (
        f", answers due {_day(first['deadline'], lang)}" if first.get("deadline") else "")  # fmt: skip
    return _t(
        lang,
        f"**{w.get('total')} avis** « {w.get('query')} » publiés sur le BOAMP depuis le {_day(w['since'], lang)} [1]. "
        f"Le plus récent : {first['title']} ({first.get('buyer') or 'acheteur non précisé'}{dl}).",
        f"**{w.get('total')} notices** for “{w.get('query')}” on the BOAMP since {_day(w['since'], lang)} [1]. "
        f"The latest: {first['title']} ({first.get('buyer') or 'buyer not given'}{dl}).",
    )


def _papers(w: dict, lang: str) -> str:
    items = w.get("items") or []
    if w.get("mode") == "doi":
        if not items:
            return _t(lang, f"Crossref ne connaît pas le DOI {w.get('query')} [1].",
                      f"Crossref does not know the DOI {w.get('query')} [1].")  # fmt: skip
        i = items[0]
        return _t(lang, f"DOI vérifié : **{i['title']}** ({', '.join(i.get('authors') or [])}, {i.get('venue')}, "
                        f"{i.get('year')}) [1].",
                  f"DOI checked: **{i['title']}** ({', '.join(i.get('authors') or [])}, {i.get('venue')}, "
                  f"{i.get('year')}) [1].")  # fmt: skip
    if not items:
        return _t(lang, "Aucune publication trouvée [1].", "No work found [1].")
    top = items[0]
    return _t(
        lang,
        f"{len(items)} publications sur « {w.get('query')} » [1]. En tête : **{top['title']}** ({top.get('year')}, "
        f"{_num(top.get('cites', 0), lang)} citations).",
        f"{len(items)} works on “{w.get('query')}” [1]. First: **{top['title']}** ({top.get('year')}, "
        f"{_num(top.get('cites', 0), lang)} citations).",
    )


def _commune(w: dict, lang: str) -> str:
    if w.get("mode") == "address" and w.get("address"):
        a = w["address"]
        return _t(lang, f"Adresse normalisée : **{a['line1']}, {a['line2']}** [1].",
                  f"Normalised address: **{a['line1']}, {a['line2']}** [1].")  # fmt: skip
    rows = w.get("communes") or []
    if not rows:
        return _t(lang, "Aucune commune de ce nom [1].", "No commune by that name [1].")
    c = rows[0]
    pc = ", ".join(c.get("postcodes") or [])
    return _t(
        lang,
        f"**{c['name']}** ({(c.get('dept') or {}).get('name', '')}) : code postal {pc}, code Insee {c['code']}, "
        f"{_num(c.get('population'), lang)} habitants [1].",
        f"**{c['name']}** ({(c.get('dept') or {}).get('name', '')}): postcode {pc}, INSEE code {c['code']}, "
        f"population {_num(c.get('population'), lang)} [1].",
    )


def _stats(spec: dict, lang: str) -> tuple[str, dict]:
    src = spec.get("data_source") or {}
    rows, cols = spec.get("rows") or [], spec.get("columns") or []
    parts = []
    for j, name in enumerate(cols[1:], 1):
        vals = [(r[0], r[j]) for r in rows if j < len(r) and r[j] is not None]
        if vals:
            parts.append(_t(lang, f"{name} : {_num(vals[0][1], lang)} en {vals[0][0]}, {_num(vals[-1][1], lang)} en {vals[-1][0]}",
                            f"{name}: {_num(vals[0][1], lang)} in {vals[0][0]}, {_num(vals[-1][1], lang)} in {vals[-1][0]}"))  # fmt: skip
    unit = f" ({spec['unit']})" if spec.get("unit") else ""
    text = _t(lang, f"**{spec.get('title')}**{unit}, d'après {src.get('label', 'la source officielle')} [1]. "
                    + " ; ".join(parts) + ".",
              f"**{spec.get('title')}**{unit}, from {src.get('label', 'the official source')} [1]. "
              + "; ".join(parts) + ".")  # fmt: skip
    return text, ({src["url"]: src.get("label", "")} if src.get("url") else {})


def _quote(w: dict, lang: str) -> str:
    """One sentence per line of the quote card, its figures and its date (the live model writes its own)."""
    from birds.harness.tools.opendata.finance import RANGE_WORDS, asof_text, fmt

    parts = []
    for i in w.get("items") or []:
        cur = f" {i['currency']}" if i.get("kind") != "fx" else ""
        pct = i.get("change_pct") or 0
        sign = "+" if pct > 0 else ""
        pp = i.get("period_pct") or 0
        rw = RANGE_WORDS["en" if lang == "en" else "fr"].get(w.get("range"), "")
        parts.append(_t(
            lang,
            f"**{i['name']}** : {fmt(i['last'], lang)}{cur} ({asof_text(i, lang)}), {sign}{fmt(pct, lang, 2)} % "
            f"{_base(i, 'fr')}, "
            f"{'+' if pp > 0 else ''}{fmt(pp, lang, 2)} % sur {rw} [1].",
            f"**{i['name']}**: {fmt(i['last'], lang)}{cur} ({asof_text(i, lang)}), {sign}{fmt(pct, lang, 2)} % "
            f"{_base(i, 'en')}, "
            f"{'+' if pp > 0 else ''}{fmt(pp, lang, 2)} % over {rw} [1].",
        ))  # fmt: skip
    if w.get("compare"):
        parts.append(_t(lang, "Le graphique compare les lignes en base 100.", "The chart compares the lines rebased "
                        "to 100."))  # fmt: skip
    return " ".join(parts)


def _base(i: dict, lang: str) -> str:
    fr, en = {"24h": ("sur 24 h", "over 24 h"), "prev_ref": ("depuis le taux précédent", "from the previous rate")}.get(
        i.get("change_base"), ("depuis la clôture précédente", "from the previous close"))
    return en if lang == "en" else fr


def _route(w: dict, lang: str) -> str:
    """The trip, its time and its road distance, as the card says them (the bike time said as an estimate)."""
    from birds.harness.tools.opendata.route import fmt_duration, fmt_km

    a, b = w["from"]["name"], w["to"]["name"]
    t, d = fmt_duration(w["duration_s"], lang), fmt_km(w["distance_m"], lang)
    crow = fmt_km(w["straight_m"], lang)
    by = {"fr": {"car": "en voiture", "pedestrian": "à pied", "bike": "à vélo"},
          "en": {"car": "by car", "pedestrian": "on foot", "bike": "by bike"}}[_t(lang, "fr", "en")][w["mode"]]  # fmt: skip
    if w.get("estimated"):
        return _t(
            lang,
            f"De **{a}** à **{b}** {by}, comptez environ **{t}** pour **{d}** [1]. C'est une estimation : le service "
            f"de l'IGN ne calcule pas d'itinéraire cyclable, Bird prend l'itinéraire piéton à "
            f"{w.get('speed_kmh') or 15:.0f} km/h.",
            f"From **{a}** to **{b}** {by}, allow about **{t}** for **{d}** [1]. This is an estimate: the IGN service "
            f"computes no cycle route, so Bird takes the walking route at {w.get('speed_kmh') or 15:.0f} km/h.",
        )
    extra = _t(lang, " hors trafic et pauses", " without traffic or breaks") if w["mode"] == "car" else ""
    return _t(
        lang,
        f"De **{a}** à **{b}** {by}, il faut **{t}**{extra}, pour **{d}** par la route (à vol d'oiseau : {crow}) [1]. "
        "Le tracé est sur la carte ci-dessous.",
        f"From **{a}** to **{b}** {by}, it takes **{t}**{extra}, for **{d}** by road (straight line: {crow}) [1]. "
        "The route is drawn on the map below.",
    )
