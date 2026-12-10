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


DAYS_FR = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
DAYS_EN = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()


def _day(iso: str, lang: str, year: bool = True, weekday: bool = False) -> str:
    """« 1er mai 2027 », « samedi 1er mai » (weekday, no year) / "May 1, 2027", "Saturday, May 1"."""
    import datetime as dt

    y, m, d = (int(x) for x in str(iso)[:10].split("-"))
    wd = dt.date(y, m, d).weekday()
    if lang == "fr":
        out = f"{'1er' if d == 1 else d} {MONTHS_FR[m - 1]}" + (f" {y}" if year else "")
        return f"{DAYS_FR[wd]} {out}" if weekday else out
    out = f"{MONTHS_EN[m - 1]} {d}" + (f", {y}" if year else "")
    return f"{DAYS_EN[wd]}, {out}" if weekday else out


def day_text(iso: str, lang: str) -> str:
    """A day as the cards write it (« 1er mai 2027 », "May 1, 2027"), for the demo's prose: never an ISO date."""
    return _day(iso, lang)


def date_of(iso: str):
    """The date of an ISO day (« 2026-01-01 »)."""
    import datetime as dt

    return dt.date.fromisoformat(str(iso)[:10])


def _named_by_date(name: str, iso: str) -> bool:
    """A holiday whose name is its date (« 1er mai », « 8 mai », « 14 juillet »): no « (1er mai 2027) » after it."""
    import re

    return bool(re.match(rf"^{int(str(iso)[8:10])}(?:er)?\s", str(name or "").strip(), re.I))


def answer(tool: str, widgets: list[dict], charts: list[dict], info: dict, lang: str) -> tuple[str, dict]:
    """(answer text with its [1] citation, {source url: title})."""
    q = next((x for x in widgets if x.get("type") == "quote"), None)
    if tool == "get_quote" and q is not None:  # markets (tools/opendata/finance.py)
        return _quote(q, lang), {s["url"]: s["label"] for s in q.get("sources") or [] if s.get("url")}
    d = next((x for x in widgets if x.get("type") == "draw"), None)
    if tool == "draw_scene" and d is not None:  # Bird's drawings: drawn by the harness, so the same as live
        return _draw(d, lang), {}
    dg = next((x for x in widgets if x.get("type") == "diagram"), None)
    if tool == "make_diagram" and dg is not None:  # diagrams: laid out by the harness, so the same as live
        return _diagram(dg, lang), {}
    cn = next((x for x in widgets if x.get("type") == "connector"), None)
    if tool == "connect_mcp" and cn is not None:  # MCP connectors: the real lookup (catalogue, address), as live
        return _connector(cn, lang), {}
    qr = next((x for x in widgets if x.get("type") == "qr"), None)
    if tool == "make_qr" and qr is not None:  # QR codes: computed here (segno), so the same as live
        return _qr(qr, lang), {}
    g = next((x for x in widgets if x.get("type") == "plot"), None)
    if tool == "plot_function" and g is not None:  # the scientific grapher: computed, so the same as live
        return _plot(g, lang), {}
    i = next((x for x in widgets if x.get("type") == "identifier"), None)
    if tool == "check_identifier" and i is not None:  # identifiers (tools/opendata/identifier.py)
        return _identifier(i, lang), {s["url"]: s["label"] for s in i.get("sources") or [] if s.get("url")}
    wq = next((x for x in widgets if x.get("type") == "water"), None)
    if tool == "water_quality" and wq is not None:  # tap water (tools/opendata/water.py)
        return _water(wq, lang), {wq["source"]["url"]: wq["source"]["label"]}
    en = next((x for x in widgets if x.get("type") == "energy"), None)
    if tool == "energy_now" and en is not None:  # the electricity mix now (tools/opendata/energy.py)
        return _energy(en, lang), {en["source"]["url"]: en["source"]["label"]}
    aq = next((x for x in widgets if x.get("type") == "air"), None)
    if tool == "air_quality" and aq is not None:  # the air and the pollens (tools/opendata/air.py)
        from birds.harness.tools.opendata.air import PAGE as AIR_PAGE

        return _air(aq, lang), {AIR_PAGE: aq["source"]["label"]}
    rk = next((x for x in widgets if x.get("type") == "risks"), None)
    if tool == "natural_risks" and rk is not None:  # known risks of a French place (tools/opendata/risks.py)
        return _risks(rk, lang), {rk["source"]["url"]: rk["source"]["label"]}
    dp = next((x for x in widgets if x.get("type") == "dpe"), None)
    if tool == "energy_label" and dp is not None:  # energy labels of a commune or postcode (tools/opendata/dpe.py)
        return _dpe(dp, lang), {dp["source"]["url"]: dp["source"]["label"]}
    md = next((x for x in widgets if x.get("type") == "medicine"), None)
    if tool == "find_medicine":  # a medicine's official record (tools/opendata/medicine.py): the packaged sample
        if md is None:
            return (_t(lang, "Ce médicament ne fait pas partie de l'échantillon de démonstration. Avec le vrai modèle, "
                       "Bird lit la base de données publique des médicaments et affiche la fiche officielle. Ce n'est "
                       "jamais un avis médical : pour tout usage, demandez à votre médecin ou à votre pharmacien.",
                       "This medicine is not part of the demo sample. With the real model, Bird reads the French "
                       "public medicines database and shows the official record. It is never medical advice: for any "
                       "use, ask your doctor or pharmacist."), {})  # fmt: skip
        return _medicine(md, lang), {md["source"]["url"]: md["source"]["label"]}
    fu = next((x for x in widgets if x.get("type") == "fuel"), None)
    if tool == "fuel_prices" and fu is not None:  # the cheapest stations for a fuel (tools/opendata/fuel.py)
        return _fuel(fu, lang), {fu["source"]["url"]: fu["source"]["label"]}
    sc = next((x for x in widgets if x.get("type") == "schools"), None)
    if tool == "find_school" and sc is not None:  # the schools of a commune (tools/opendata/schools.py)
        return _schools(sc, lang), {sc["source"]["url"]: sc["source"]["label"]}
    dm = next((x for x in widgets if x.get("type") == "demarche"), None)
    if tool == "find_demarche" and dm is not None:  # « Vos droits et démarches » (tools/opendata/demarches.py)
        return _demarche(dm, lang), {dm["source"]["url"]: dm["source"]["label"]}
    rc = next((x for x in widgets if x.get("type") == "recipe"), None)
    if tool == "find_recipe":  # recipes (tools/opendata/recipe.py): the page's own recipe, or a calm « not recorded »
        if rc is None:
            return (_t(lang, "Cette recette ne fait pas partie de l'enregistrement de démonstration. Avec le vrai "
                       "modèle, Bird cherche la recette sur le web et affiche sa fiche : ingrédients à cocher, étapes, "
                       "quantités recalculées, source citée.",
                       "This recipe is not part of the demo recording. With the real model, Bird searches the web "
                       "for the recipe and shows its card: checkable ingredients, steps, rescaled quantities, the "
                       "source cited."), {})  # fmt: skip
        return _recipe(rc, info, lang), {rc["source"]["url"]: rc["source"]["label"]}
    r = next((x for x in widgets if x.get("type") == "route"), None)
    if tool == "route_travel" and r is not None:  # road routes (tools/opendata/route.py)
        return _route(r, lang), {r["source"]["url"]: r["source"]["label"]}
    own = next((x for x in widgets if x.get("type") == "entity" and x.get("first_party")), None)
    if own is not None:  # Bird's own card (tools/opendata/about.py): written from the card's facts only
        return _about(own, lang), {own["source"]["url"]: own["source"]["label"]}
    w = next((x for x in widgets if x.get("type") in ("calendar", "entity", "tenders", "papers", "commune")), None)
    if tool == "get_statistics" and charts:
        return _stats(charts[0], lang)
    if w is None:
        if tool == "lookup_entity":  # Wikipedia is an encyclopedia, not an official source: say which one is asked
            return (_t(lang, "Cette fiche ne fait pas partie de l'enregistrement de démonstration. Avec le vrai "
                       "modèle, Bird interroge Wikipédia et Wikidata en direct et affiche la fiche : résumé, image, "
                       "faits clés, source et licence.",
                       "This entry is not part of the demo recording. With the real model, Bird queries Wikipedia "
                       "and Wikidata live and shows the card: summary, picture, key facts, source and licence."), {})  # fmt: skip
        return (_t(lang, "Ces données ne font pas partie de l'enregistrement de démonstration. Avec le vrai modèle, "
                   "Bird interroge la source officielle en direct et affiche sa fiche, source et licence comprises.",
                   "This data is not part of the demo recording. With the real model, Bird queries the official "
                   "source live and shows its card, with source and licence."), {})  # fmt: skip
    src = w.get("source") or {}
    titles = {src.get("url", ""): src.get("label", "")} if src.get("url") else {}
    return {"calendar": _calendar, "entity": _entity, "tenders": _tenders, "papers": _papers,
            "commune": _commune}[w["type"]](w, lang), titles  # fmt: skip


# (label, prompt) per tool, FR then EN: cards of the SAME tool the recording holds (scripts/route_live.py,
# scripts/opendata_live.py --demo), so the chip under « not in the demo » is the same kind of answer
_SAME_TOOL = {
    "route_travel": (
        [("Paris → Lyon en voiture", "Combien de temps Paris-Lyon en voiture ?"),
         ("Nantes → Saint-Nazaire à vélo", "Temps de trajet à vélo de Nantes à Saint-Nazaire")],
        [("Paris → Lyon by car", "How long is Paris to Lyon by car?")],
    ),
    "find_commune": (
        [("Code postal de Roubaix", "Code postal de Roubaix")],
        [("Postcode of Roubaix", "What is the postcode of Roubaix?")],
    ),
    "get_statistics": (
        [("PIB France et Japon", "Graphique du PIB de la France et du Japon depuis 2010")],
        [("GDP of France and Japan", "Chart the GDP of France and Japan since 2010")],
    ),
    "work_calendar": ([("Jours fériés 2027", "Jours fériés 2027")], [("Holidays in Germany", "Public holidays in Germany in 2027")]),
    "lookup_entity": ([("Fiche de l'Unesco", "C'est quoi l'Unesco ?")], []),  # no English entry recorded
    "find_recipe": ([("Recette des crêpes", "Recette des crêpes")], [("Pancake recipe", "A recipe for pancakes")]),
    # recorded live on 2026-12-09 (air.json, risks.json)
    "air_quality": ([("Qualité de l'air à Lille", "Qualité de l'air à Lille")],
                    [("Air quality in Lille", "Air quality in Lille")]),
    "natural_risks": (
        [("Risques à Roubaix", "Risques naturels à Roubaix"),
         ("Risques au 20 avenue de Ségur", "Risques naturels au 20 avenue de Ségur 75007 Paris")],
        [("Risks in Roubaix", "Natural risks in Roubaix")],
    ),
    # dpe.json: ADEME's answers recorded live on 2026-12-09; medicines.zip: a sample of the public medicines database
    "energy_label": (
        [("Étiquettes énergie à Roubaix", "Répartition des étiquettes énergie à Roubaix"),
         ("Passoires dans le 75011", "Combien de passoires thermiques dans le 75011 ?")],
        [("Energy labels in Roubaix", "Energy labels in Roubaix")],
    ),
    "find_medicine": (
        [("Doliprane 1000 mg comprimé", "Le Doliprane 1000 mg comprimé est-il remboursé ?"),
         ("Médicament Spasfon", "Fiche du médicament Spasfon")],
        [("Clamoxyl 1 g", "Is Clamoxyl 1 g prescription-only?")],
    ),
    # fuel.json, schools.json: hand-written samples for Roubaix, marked as such on the cards (scripts/opendata_samples.py)
    "fuel_prices": (
        [("Prix du gazole à Roubaix", "Prix du gazole à Roubaix"),
         ("SP95-E10 à Roubaix", "Station la moins chère à Roubaix pour du SP95-E10")],
        [("Diesel price in Roubaix", "Cheapest diesel in Roubaix")],
    ),
    "find_school": (
        [("Collèges de Roubaix", "Les collèges de Roubaix"),
         ("Écoles maternelles à Roubaix", "Écoles maternelles à Roubaix")],
        [("High schools in Roubaix", "High schools in Roubaix")],
    ),
}  # fmt: skip
_OTHER = (
    [("Fiche de l'Unesco", "C'est quoi l'Unesco ?"),
     ("PIB France et Japon", "Graphique du PIB de la France et du Japon depuis 2010"),
     ("Jours fériés 2027", "Jours fériés 2027")],
    [("GDP of France and Japan", "Chart the GDP of France and Japan since 2010"),
     ("Holidays in Germany", "Public holidays in Germany in 2027")],
)  # fmt: skip


def recorded_asks(tool: str, lang: str) -> list[tuple[str, str]]:
    """(label, prompt) of cards the demo recording holds, offered when the one asked is not in it: never a dead end.
    The same tool first (a route for a route, the recorded tap water for a tap water), then one other card."""
    k = 1 if lang == "en" else 0
    same = list(_SAME_TOOL.get(tool, ([], []))[k])
    if tool == "water_quality":
        from .demo_widgets import DATA

        # the recorded commune's own tap water once water.json is recorded live (never hand-made); until then the
        # same town's card, which the recording holds
        same = ([("Eau du robinet à Roubaix", "L'eau du robinet est-elle potable à Roubaix ?")] if not k else
                [("Tap water in Roubaix", "Is the tap water safe to drink in Roubaix?")]) if (DATA / "water.json").is_file() \
            else list(_SAME_TOOL["find_commune"][k])  # fmt: skip
    out = same[:2]
    for item in _OTHER[k]:
        if len(out) >= 3 or (len(out) >= 2 and same):
            break
        if item not in out and item[1] not in {p for _, p in out}:
            out.append(item)
    return out[:3]


def _recipe(w: dict, info: dict, lang: str) -> str:
    """Written from the card's own fields (the page's schema.org/Recipe): the dish, its publisher, the times and the
    yield it gives; the shopping list is the recipe's ingredient lines as they are."""
    from birds.harness.recipes import duration_text

    t, y = w.get("times") or {}, w.get("yield") or {}
    names = (("prep", "préparation", "prep"), ("cook", "cuisson", "cooking"), ("total", "en tout", "in all"))
    times = ", ".join(f"{_t(lang, f, e)} {duration_text(t[k], lang)}" for k, f, e in names if t.get(k))
    site = w.get("site") or w.get("host") or ""
    if (info or {}).get("mode") == "shopping":
        head = _t(lang, f"Liste de courses pour « {w['title']} » ({y.get('text') or 'la recette'}), d'après {site} [1] :",
                  f"Shopping list for “{w['title']}” ({y.get('text') or 'the recipe'}), from {site} [1]:")  # fmt: skip
        return head + "\n\n" + "\n".join(f"- {x}" for x in w["ingredients"])
    out = _t(lang, f"Voici la recette « {w['title']} », publiée par {site} [1]",
             f"Here is the recipe “{w['title']}”, published by {site} [1]")  # fmt: skip
    out += (f" : {times}" if lang != "en" else f": {times}") if times else ""
    out += "."
    n = w.get("servings")
    if n and y.get("n") and n != y["n"]:
        out += _t(lang, f" La recette est écrite pour {y['text']} ; la fiche est réglée sur {n} et recalcule les quantités.",
                  f" The recipe is written for {y['text']}; the card is set to {n} and rescales the quantities.")  # fmt: skip
    elif y.get("text"):
        out += _t(lang, f" Elle est écrite pour {y['text']}.", f" It is written for {y['text']}.")
    return out + _t(lang, " La fiche ci-dessous donne les ingrédients à cocher et les étapes.",
                    " The card below gives the checkable ingredients and the steps.")  # fmt: skip


def _diagram(w: dict, lang: str) -> str:
    """The diagram card's own description (birds/harness/diagram.py describe), never more than it shows."""
    v = int(w.get("version") or 1)
    if lang == "en":
        head = f"Here is version {v} of the diagram." if v > 1 else "Here is the diagram."
        return f"{head} {w['alt']} You can download it as SVG or PNG, copy its Mermaid code, or ask for a change."
    head = f"Voici la version {v} du schéma." if v > 1 else "Voici le schéma."
    return f"{head} {w['alt']} Vous pouvez le télécharger en SVG ou en PNG, copier son code Mermaid ou me demander un changement."


def _connector(w: dict, lang: str) -> str:
    """The connector card in one or two sentences: what it found, and that nothing is connected before the click."""
    en = lang == "en"
    mode = w.get("mode")
    if mode == "list":
        names = ", ".join(c["label"] for c in w.get("mine") or [])
        if not names:
            return ("You have no connector yet. Ask me for one by name (« add the Notion connector ») or give its https "
                    "address." if en else "Vous n'avez pas encore de connecteur. Demandez-en un par son nom (« ajoute le "
                    "connecteur Notion ») ou donnez son adresse https.")  # fmt: skip
        return f"Your connectors: {names}." if en else f"Vos connecteurs : {names}."
    if mode == "remove":
        m = (w.get("match") or [None])[0]
        if not m:
            return ("None of your connectors has that name: here are the ones you have." if en else
                    "Aucun de vos connecteurs ne porte ce nom : voici ceux que vous avez.")  # fmt: skip
        return (f"Confirm on the card to remove {m['label']}: its tools will no longer be offered." if en else
                f"Confirmez sur la carte pour retirer {m['label']} : ses outils ne seront plus proposés.")  # fmt: skip
    cands = w.get("candidates") or []
    if not cands:
        return ("I found no MCP connector by that name, neither in Bird's checked catalogue nor in the official registry. "
                "Give me its https address and I will check it." if en else "Je n'ai trouvé aucun connecteur MCP de ce "
                "nom, ni dans le catalogue vérifié de Bird ni dans le registre officiel. Donnez-moi son adresse https et "
                "je la vérifie.")  # fmt: skip
    c = cands[0]
    if c.get("refused"):
        return (f"I cannot connect this address: {c['why']} Nothing was contacted." if en else
                f"Je ne peux pas connecter cette adresse : {c['why']} Rien n'a été contacté.")  # fmt: skip
    if w.get("suggest"):
        return ("Here are connectors Bird has checked. Click « Connect » on the one you want: nothing is connected "
                "before." if en else "Voici des connecteurs vérifiés par Bird. Cliquez sur « Connecter » pour celui "
                "que vous voulez : rien n'est connecté avant.")  # fmt: skip
    return (f"Here is {c['name']} ({c['host']}). Check what it does and what leaves Bird, then click « Connect »: "
            "nothing is connected before your click." if en else f"Voici {c['name']} ({c['host']}). Vérifiez ce qu'il "
            "fait et ce qui sort de Bird, puis cliquez sur « Connecter » : rien n'est connecté avant votre clic.")  # fmt: skip


def _qr(w: dict, lang: str) -> str:
    """The QR card in two sentences: what it holds (never a password, an IBAN masked), test it before printing."""
    if lang == "en":
        return f"Here is your QR code: {w['alt']} Download it as SVG or PNG and test it with your phone before printing."
    return (f"Voici votre QR code : {w['alt']} Téléchargez-le en SVG ou en PNG et testez-le avec votre téléphone avant "
            "de l'imprimer.")


def _draw(w: dict, lang: str) -> str:
    """Two sentences from the drawing's own scene (birds/harness/draw.py), never more than what it shows."""
    from birds.harness import draw as D

    what = D.describe(w["scene"], lang).split(": ", 1)[-1].split(" : ", 1)[-1].rstrip(".")
    v = int(w.get("version") or 1)
    if lang == "en":
        head = f"Here is version {v} of your drawing" if v > 1 else "Here is your drawing"
        return f"{head}: {what}. You can download it as SVG or PNG, or ask for a change."
    head = f"Voici la version {v} de votre dessin" if v > 1 else "Voici votre dessin"
    return f"{head} : {what}. Vous pouvez le télécharger en SVG ou en PNG, ou me demander un changement."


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
        # « samedi 1er mai, Ascension (jeudi 6 mai) »: the weekday is the useful fact (a holiday on a Saturday
        # costs no working day), the date is not repeated after a name that already is a date
        names = ", ".join(
            f"**{_day(h['d'], lang, year=False, weekday=True)}**" if lang == "fr" and _named_by_date(h["name"], h["d"])
            else f"**{(lang == 'en' and h.get('alt')) or h['name']}** ({_day(h['d'], lang, year=False, weekday=True)})"
            for h in hol
        )
        return _t(
            lang,
            f"En {month} ({zone}), on compte **{c.get('workdays')} jours ouvrés** et {c.get('workable')} jours "
            f"ouvrables [1]. Jours fériés du mois : {names or 'aucun'}.",
            f"{month} ({zone}) has **{c.get('workdays')} working days** [1]. Public holidays this month: "
            f"{names or 'none'}.",
        )
    if w.get("mode") == "year":
        # as in month mode: « vendredi 1er janvier », never « 1er janvier (1er janvier 2027) » (audit 4); the year is
        # said once, in the sentence
        firsts = ", ".join(
            _day(h["d"], lang, year=False, weekday=True) if lang == "fr" and _named_by_date(h["name"], h["d"])
            else f"{(lang == 'en' and h.get('alt')) or h['name']} ({_day(h['d'], lang, year=False, weekday=True)})"
            for h in hol[:3]
        )
        return _t(
            lang,
            f"**{len(hol)} jours fériés** en {w['year']} ({zone}), pour {c.get('workdays')} jours ouvrés dans l'année "
            f"[1]. Les premiers : {firsts}. La liste complète est dans la fiche.",
            f"**{len(hol)} public holidays** in {w['year']} ({zone}), for {c.get('workdays')} working days in the "
            f"year [1]. The first ones: {firsts}. The full list is in the card.",
        )
    if w.get("mode") == "range" and w.get("range"):
        r = w["range"]
        off = [h for h in hol if not h.get("regional") and h.get("wd", 0) < 5]
        names = ", ".join(f"{h['name']} ({_day(h['d'], lang)})" for h in off)
        return _t(
            lang,
            f"Du {_day(r['start'], lang)} au {_day(r['end'], lang)} inclus ({zone}), on compte **{c.get('workdays')} "
            f"jours ouvrés** et {c.get('workable')} jours ouvrables, sur {c.get('days')} jours calendaires [1]. "
            + (f"Jours fériés retirés : {names}." if names else "Aucun jour férié en semaine sur la période."),
            f"From {_day(r['start'], lang)} to {_day(r['end'], lang)}, both included ({zone}), there are "
            f"**{c.get('workdays')} working days** out of {c.get('days')} calendar days [1]. "
            + (f"Holidays taken out: {names}." if names else "No weekday holiday in the period."),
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


def _about(w: dict, lang: str) -> str:
    """Bird's own card (about_bird): two sentences from the press kit's facts shown on the card, nothing else."""
    lead = {
        "founder": _t(lang, "**Arthur Dubrou** est le cofondateur de **Bird Models**, l'équipe française qui me conçoit, "
                            "avec son siège à Paris [1].",
                      "**Arthur Dubrou** is the co-founder of **Bird Models**, the French team that builds me, "
                      "headquartered in Paris [1]."),
        "company": _t(lang, "**Bird Models** est l'équipe française qui me conçoit : cofondée par Arthur Dubrou, siège à "
                            "Paris [1].",
                      "**Bird Models** is the French team that builds me: co-founded by Arthur Dubrou, headquartered in "
                      "Paris [1]."),
        "contact": _t(lang, "Le contact presse de **Bird Models** est **Arthur Dubrou**, son cofondateur : "
                            "dubrou.arthur@gmail.com [1].",
                      "**Bird Models**'s press contact is **Arthur Dubrou**, its co-founder: dubrou.arthur@gmail.com [1]."),
    }.get(w.get("about"), _t(lang, "Je suis **Bird**, conçu en France par **Bird Models**, cofondée par Arthur Dubrou, "
                                   "siège à Paris [1].",
                             "I am **Bird**, designed in France by **Bird Models**, co-founded by Arthur Dubrou, "
                             "headquartered in Paris [1]."))  # fmt: skip
    return lead + " " + _t(
        lang,
        "Son premier modèle, **Bird S 4B** (4 milliards de paramètres, environ 100 fois plus petit qu'un grand "
        "modèle), est léger et s'installe là où ses utilisateurs le décident, sur des sources d'énergie variées.",
        "Its first model, **Bird S 4B** (4 billion parameters, about 100 times smaller than a large model), is light "
        "and can be installed wherever its users decide, on varied energy sources.",
    )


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


def _water(w: dict, lang: str) -> str:
    """The health agency's verdict as the card says it, the latest sample's date, the year's count."""
    s, y, name = w["sample"], w["year"], w["commune"]["name"]
    verdict = {
        "ok": _t(lang, "**conforme** aux limites et aux références de qualité", "**compliant** with the quality limits "
                 "and references"),
        "refs": _t(lang, "**conforme aux limites** de qualité, avec une référence de qualité dépassée",
                   "**within the quality limits**, with one quality reference exceeded"),
        "bad": _t(lang, "**non conforme** : une limite de qualité est dépassée", "**not compliant**: a quality limit "
                  "is exceeded"),
        "unknown": _t(lang, "sans conformité précisée", "with no stated compliance"),
    }[s["verdict"] if s["verdict"] in ("ok", "refs", "bad") else "unknown"]
    good = y["ok"] + y["refs"]
    return _t(
        lang,
        f"À **{name}**, le dernier contrôle sanitaire de l'eau du robinet ({_day(s['date'], lang)}) est {verdict} [1]. "
        f"Sur douze mois, {good} prélèvement(s) sur {y['samples']} respectent les limites de qualité.",
        f"In **{name}**, the latest sanitary check of the tap water ({_day(s['date'], lang)}) is {verdict} [1]. Over "
        f"twelve months, {good} of {y['samples']} sample(s) met the quality limits.",
    )


def _air(w: dict, lang: str) -> str:
    """The index's band as the card says it, the pollutant that drives it, the four days' range, the pollens."""
    from birds.harness.tools.opendata import air as A

    n, days, pl = w["now"], w.get("days") or [], w.get("pollen") or {}
    bands, names = (A.BAND_EN, A.NAME_EN) if lang == "en" else (A.BAND_FR, A.NAME_FR)
    out = _t(lang,
             f"À **{w['place']['name']}**, l'indice de qualité de l'air est **{bands[n['band']]}** en ce moment (indice européen "
             f"{_num(n['aqi'], lang)}, à {w['at'][11:16]}, heure locale) [1]",
             f"In **{w['place']['name']}**, the air quality is **{bands[n['band']]}** right now (European index "
             f"{_num(n['aqi'], lang)}, at {w['at'][11:16]} local time) [1]")  # fmt: skip
    if n.get("lead"):
        out += _t(lang, f" ; polluant dominant : {names[n['lead']]}", f"; main pollutant: {names[n['lead']]}")
    out += "."
    if days:
        lo, hi = min(d["min"] for d in days), max(d["max"] for d in days)
        out += _t(lang, f" Sur les {len(days)} jours de la prévision, l'indice va de {_num(lo, lang)} à {_num(hi, lang)}.",
                  f" Over the forecast's {len(days)} days, the index ranges from {_num(lo, lang)} to {_num(hi, lang)}.")
    if not pl.get("covered"):
        out += _t(lang, " Les pollens ne sont disponibles qu'en Europe.", " Pollens are available in Europe only.")
    elif not pl.get("items"):
        out += _t(lang, " Aucun pollen n'est modélisé sur ces jours.", " No pollen is modelled over these days.")
    else:
        top = pl["items"][0]
        out += _t(lang, f" Pollen le plus présent : {names[top['key']]}.", f" Most present pollen: {names[top['key']]}.")
    return out + _t(lang, " C'est un repère modélisé, pas un avis médical.", " It is a modelled landmark, not medical advice.")


def _risks(w: dict, lang: str) -> str:
    """Géorisques' own statuses as the card lists them: what is identified at the address, or in the commune."""
    p, c, addr = w["place"], w["counts"], w["mode"] == "address"
    shown = [r for r in w["risks"] if ((r["here"] if addr else r["commune"]) or {}).get("state") in ("present", "concerned")]
    names = ", ".join(r["label"].lower() if lang != "en" else f"« {r['label']} »" for r in shown[:5])
    more = len(shown) - 5
    if more > 0:
        names += _t(lang, f" et {more} autre{'s' if more > 1 else ''}", f" and {more} more")
    if addr:
        head = _t(lang,
                  f"Au **{p['label']}**, Géorisques identifie {c['here']} risque{'s' if c['here'] > 1 else ''} à l'adresse même"
                  f"{' : ' + names if names else ''}, et en recense {c['commune']} dans la commune de {p['commune']} [1].",
                  f"At **{p['label']}**, Géorisques identifies {c['here']} risk{'s' if c['here'] > 1 else ''} at the address itself"
                  f"{': ' + names if names else ''}, and records {c['commune']} in the commune of {p['commune']} [1].")  # fmt: skip
    else:
        head = _t(lang,
                  f"À **{p['commune']}**, Géorisques recense {c['commune']} risque{'s' if c['commune'] > 1 else ''} dans la commune"
                  f"{' : ' + names if names else ''} [1].",
                  f"In **{p['commune']}**, Géorisques records {c['commune']} risk{'s' if c['commune'] > 1 else ''} in the commune"
                  f"{': ' + names if names else ''} [1].")  # fmt: skip
    return head + _t(lang, " C'est une information, pas l'état des risques réglementaire ; le rapport officiel complet est "
                     "en lien sur la fiche.", " It is information, not the regulatory risk statement; the full official "
                     "report is linked on the card.")  # fmt: skip


def _dpe(w: dict, lang: str) -> str:
    """The card's own figures: the most frequent label, the share of F and G, the medians; and what is counted."""
    p = w["place"]
    where = _t(lang, f"le code postal **{p['postcode']}**", f"postcode **{p['postcode']}**") if p["kind"] == "postcode" else f"**{p['label']}**"
    if w.get("small"):
        return _t(lang,
                  f"Il y a moins de {w['min_total']} diagnostics pour {where} dans les données de l'ADEME [1] : Bird n'affiche "
                  "pas de répartition, pour ne jamais laisser deviner le DPE d'un logement.",
                  f"There are fewer than {w['min_total']} diagnostics for {where} in ADEME's data [1]: Bird shows no spread, "
                  "so that no dwelling's label can be guessed.")  # fmt: skip
    def n(v, d=0):
        out = f"{v:,.{d}f}"
        return out if lang == "en" else out.replace(",", " ").replace(".", ",")

    sv, med = w["sieves"], w["median"]
    out = _t(lang,
             f"Pour {where}, l'ADEME recense {n(w['total'])} diagnostics de performance énergétique depuis juillet 2021 [1]. "
             f"L'étiquette la plus fréquente est **{w['top']}** ; les passoires énergétiques (F et G) représentent "
             f"{n(sv['pct'], 1)} % des diagnostics.",
             f"For {where}, ADEME records {n(w['total'])} energy performance diagnostics since July 2021 [1]. The most "
             f"frequent label is **{w['top']}**; energy sieves (F and G) are {n(sv['pct'], 1)}% of the diagnostics.")  # fmt: skip
    if med.get("conso") is not None:
        out += _t(lang, f" Consommation médiane : {n(med['conso'])} kWh/m²/an en énergie primaire.",
                  f" Median consumption: {n(med['conso'])} kWh/m²/yr of primary energy.")  # fmt: skip
    return out + _t(lang, " Seuls les logements diagnostiqués sont comptés : ce n'est pas tout le parc.",
                    " Only diagnosed dwellings are counted: this is not the whole housing stock.")  # fmt: skip


def _medicine(w: dict, lang: str) -> str:
    """Only what the record says, in its words, then the mandatory sentence: never advice."""
    ask = _t(lang, " C'est une information officielle de référence, pas un avis médical. Pour tout usage, demandez à votre "
             "médecin ou à votre pharmacien.", " This is official reference information, not medical advice. For any use, "
             "ask your doctor or pharmacist.")  # fmt: skip
    if w["mode"] == "list":
        n = w["total"]
        return _t(lang,
                  f"La base de données publique des médicaments compte {n} spécialité{'s' if n > 1 else ''} pour « {w['query']} » [1]. "
                  "Le dosage et la forme changent la fiche : choisissez la spécialité exacte dans la liste.",
                  f"The French public medicines database holds {n} product{'s' if n > 1 else ''} for “{w['query']}” [1]. The "
                  "strength and the form change the record: pick the exact product in the list.") + ask  # fmt: skip
    m = w["med"]
    subs = ", ".join(" ".join(x for x in (s["name"].lower(), s["dose"]) if x) for s in m["substances"][:3])
    out = _t(lang, f"**{m['name']}** [1] : {m['form']}", f"**{m['name']}** [1]: « {m['form']} »")
    if subs:
        out += _t(lang, f", substance active : {subs}", f", active substance: {subs}")
    out += _t(lang, f". Statut : {m['marketed'].lower()}.", f". Status in the database: « {m['marketed']} ».")
    if m["rx"]:
        out += _t(lang, f" Prescription et délivrance : {' ; '.join(m['rx'][:3])}.", f" Prescription and supply: « {' ; '.join(m['rx'][:3])} ».")
    pack = next((p for p in m["packs"] if p["rate"]), None)
    if pack:
        price = _t(lang, f", prix {pack['price']} €", f", price €{pack['price']}") if pack["price"] else ""
        out += _t(lang, f" Remboursement : {pack['rate']}{price} ({pack['label']}).", f" Reimbursement: {pack['rate']}{price} ({pack['label']}).")
    return out + ask


def _fuel(w: dict, lang: str) -> str:
    """The cheapest station of the card, its price and the day it was declared; what the prices are; and, for the
    demo's hand-written sample, that it is one."""
    from birds.harness.tools.opendata.fuel import LABELS_EN, where_text

    s, label = w["stations"][0], w["fuel"]["label"]
    if lang == "en":
        label = LABELS_EN.get(w["fuel"]["key"], label)
    price = f"{s['price']:.3f}".replace(".", ",") + " €/L" if lang == "fr" else f"€{s['price']:.3f}/L"
    spot = ", ".join(x for x in (s["address"], f"{s['postcode']} {s['city']}".strip()) if x)
    out = _t(lang,
             f"{label} le moins cher dans {where_text(w, 'fr')} : **{price}**, {spot}, prix déclaré le "
             f"{_day(s['updated'], 'fr')} [1].",
             f"Cheapest {label} within {where_text(w, 'en')}: **{price}**, {spot}, price declared on "
             f"{_day(s['updated'], 'en')} [1].")  # fmt: skip
    if w.get("assumed"):
        out += _t(lang, f" Vous n'avez pas précisé de carburant : c'est le {label}.", f" You named no fuel: this is {label}.")
    if any(x["old"] for x in w["stations"]):
        out += _t(lang, " Un des prix de la fiche est ancien : il est signalé.", " One price on the card is old: it is flagged.")
    out += _t(lang, " Ce sont les prix déclarés par les stations ; ils ont pu changer depuis.",
              " These are the prices the stations declared; they may have changed since.")  # fmt: skip
    if w.get("sample"):
        out += _t(lang, " **Démonstration : ces stations et ces prix sont un exemple fictif**, pas les données réelles ; "
                  "avec le vrai modèle, Bird interroge les données ouvertes du gouvernement en direct.",
                  " **Demo: these stations and prices are a made-up sample**, not the real data; with the real model, "
                  "Bird queries the French government's open data live.")  # fmt: skip
    return out


def _schools(w: dict, lang: str) -> str:
    """The counts of the card and what was asked, in the card's own figures; a directory, not a ranking."""
    from birds.harness.tools.opendata.schools import what_text

    p, f = w["place"], w["filter"]
    where = _t(lang, f"le code postal **{p['postcode']}**", f"postcode **{p['postcode']}**") if p["kind"] == "postcode" else f"**{p['label']}**"
    asked = what_text(f["kind"], f["sector"], w["total"], lang)
    out = _t(lang, f"L'Annuaire de l'éducation liste {asked} pour {where} [1]",
             f"The French education directory lists {asked} for {where} [1]")  # fmt: skip
    if f["kind"] or f["sector"]:
        out += _t(lang, f", sur {w['all']} établissements en tout.", f", out of {w['all']} establishments in all.")
    else:
        out += "."
    out += _t(lang, " C'est un annuaire officiel, pas un classement ; il n'indique pas la carte scolaire.",
              " It is an official directory, not a ranking; it does not give catchment areas.")  # fmt: skip
    if w.get("sample"):
        out += _t(lang, " **Démonstration : ces établissements sont un exemple fictif**, pas l'annuaire réel ; avec le "
                  "vrai modèle, Bird interroge l'annuaire du ministère en direct.",
                  " **Demo: these schools are a made-up sample**, not the real directory; with the real model, Bird "
                  "queries the Ministry's directory live.")  # fmt: skip
    return out


def _energy(w: dict, lang: str) -> str:
    """The intensity and the verdict as the card says them, then the estimated greener slot."""
    from birds.harness.tools.opendata.energy import hm

    n, s = w["now"], w.get("slot")
    verdict = {"green": _t(lang, "parmi les heures les plus décarbonées de la semaine", "among the greenest hours of "
                           "the week"),
               "usual": _t(lang, "dans la moyenne de la semaine", "around the week's average"),
               "higher": _t(lang, "plus carbonée que d'habitude", "more carbon than usual")}.get(n["verdict"], "")
    v = f", {verdict}" if verdict else ""
    head = _t(lang, f"En ce moment, l'électricité produite en France émet **{n['co2']} g de CO₂ par kWh**{v} [1].",
              f"Right now, electricity produced in France emits **{n['co2']} g of CO₂ per kWh**{v} [1].")
    if s and s.get("better"):
        return head + _t(lang, f" Créneau plus vert estimé : de {hm(s['start'], 'fr')} à {hm(s['end'], 'fr')} "
                               f"(environ {s['co2']} g).",
                         f" Estimated greener slot: {hm(s['start'], 'en')} to {hm(s['end'], 'en')} (about {s['co2']} g).")
    if s and n["verdict"] in ("green", "usual"):  # « a good time » only when the verdict says so
        return head + _t(lang, " C'est déjà un bon moment pour vos usages lourds.",
                         " It is already a good time for heavy uses.")
    if s:
        return head + _t(lang, " Aucune heure nettement plus verte n'est estimée sur cette période.",
                         " No clearly greener hour is estimated over this period.")
    return head


def _demarche(w: dict, lang: str) -> str:
    """The fiche as the card shows it: its title, the situation picked, how many sections, its form, its date."""
    sits = w.get("situations") or [{}]
    s = sits[w.get("selected") or 0] if (w.get("selected") or 0) < len(sits) else sits[0]
    n = len(s.get("steps") or [])
    form = next((c["num"] for c in w.get("cerfa") or [] if c.get("num")), "")
    case = f" ({s['title']})" if s.get("title") else ""
    upd = _day(w["updated"], lang) if w.get("updated") else ""
    return _t(
        lang,
        f"Voici la fiche officielle de Service-Public.gouv.fr « **{w['title']}** »{case} [1] : {n} étape(s) détaillée(s)"
        + (f", le formulaire cerfa n° {form}" if form else "") + (f", mise à jour le {upd}" if upd else "") + ".",
        f"Here is the official Service-Public.gouv.fr fiche « **{w['title']}** »{case} [1]: {n} section(s) in detail"
        + (f", form cerfa no. {form}" if form else "") + (f", updated on {upd}" if upd else "") + ".",
    )


def _identifier(w: dict, lang: str) -> str:
    """The verdict as the card says it: valid or not, why, and whose number it is when a register says so."""
    kind = {"iban": "IBAN", "siren": "SIREN", "siret": "SIRET", "vat": _t(lang, "numéro de TVA", "VAT number")}[w["kind"]]
    art = _t(lang, "Le " if w["kind"] != "iban" else "L'", "The ")
    bad = [c["id"] for c in w.get("checks") or [] if c.get("ok") is False]
    names = {"country": _t(lang, "le code pays", "the country code"), "length": _t(lang, "la longueur", "the length"),
             "mod97": _t(lang, "la clé de contrôle (mod 97)", "the check digits (mod 97)"),
             "rib": _t(lang, "la clé RIB", "the RIB key"), "digits": _t(lang, "le nombre de chiffres", "the digit count"),
             "luhn": _t(lang, "la clé de Luhn", "the Luhn key"), "siren": _t(lang, "le SIREN", "the SIREN"),
             "format": _t(lang, "le format du pays", "the country format"), "key": _t(lang, "la clé française", "the French key"),
             "vies": _t(lang, "le registre VIES", "the VIES register"),
             "register": _t(lang, "l'annuaire des entreprises", "the company register")}  # fmt: skip
    head = f"{art}{kind} **{w['value']}**"
    if w["status"] == "invalid":
        why = ", ".join(names[b] for b in bad if b in names)
        return _t(lang, f"{head} n'est **pas valide** : contrôle en échec sur {why}. Vérifiez la saisie auprès de "
                        "votre interlocuteur.",
                  f"{head} is **not valid**: failed check on {why}. Check it with the person who gave it to you.")  # fmt: skip
    if w["status"] == "format_only":
        return _t(lang, f"{head} a un **format correct**, mais VIES n'a pas répondu : la validité n'est pas "
                        "confirmée. Réessayez dans quelques minutes.",
                  f"{head} has the **right format**, but VIES did not answer: its validity is not confirmed. Try "
                  "again in a few minutes.")  # fmt: skip
    extra = ""
    co, vies = w.get("company") or {}, w.get("vies") or {}
    n = len(w.get("sources") or []) - 1
    cite = f" [{n}]" if n >= 1 else ""
    if co.get("found"):
        extra = _t(lang, f" Il correspond à **{co['name']}** dans l'annuaire des entreprises{cite}.",
                   f" It is **{co['name']}** in the French company register{cite}.")  # fmt: skip
    elif vies.get("state") == "registered":
        who = f" ({vies['name']})" if vies.get("name") else ""
        extra = _t(lang, f" Il est enregistré dans VIES{who}{cite}.", f" It is registered in VIES{who}{cite}.")
    elif w["kind"] == "iban":
        where = (w.get("country") or {}).get("name") or ""
        bank = f", {w['bank']}" if w.get("bank") else ""
        extra = _t(lang, f" Pays : {where}{bank}. Un IBAN valide est bien formé ; cela ne prouve pas que le compte "
                         "existe.",
                   f" Country: {where}{bank}. A valid IBAN is well formed; it does not prove the account exists.")  # fmt: skip
    return _t(lang, f"{head} est **valide**.{extra}", f"{head} is **valid**.{extra}")
