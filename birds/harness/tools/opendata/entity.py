"""lookup_entity: an entity card from Wikipedia (REST page summary, CC BY-SA 4.0) and Wikidata (facts, CC0).

« C'est quoi Airbus ? », « fiche sur le Portugal (capitale, population, monnaie) »: the article's opening lines,
its picture and a few facts read from Wikidata claims (inception, headquarters, chief executive, employees,
revenue for a company; capital, population, currency, languages, head of state for a country). Every value comes
from Wikidata with its date when it has one; the model only frames them. The picture is shown only when Wikimedia
Commons gives its licence and author (credited on the card); it is served through the same-origin image proxy.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from birds.harness import cachepolicy, geo, wikimedia
from birds.harness.guard import Blocked, ToolError

from . import http

SUMMARY = "https://{lang}.wikipedia.org/api/rest_v1/page/summary/{title}"
WD_API = "https://www.wikidata.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
WP_LICENSE = {"label": "CC BY-SA 4.0", "url": "https://creativecommons.org/licenses/by-sa/4.0/deed.fr"}
WD_LICENSE = {"label": "CC0", "url": "https://creativecommons.org/publicdomain/zero/1.0/deed.fr"}
_IMAGE_HOSTS = ("upload.wikimedia.org",)

http.HOSTS.setdefault("commons.wikimedia.org", (0.2, 7 * http.DAY))

KIND_COUNTRY = {"Q6256", "Q3624078", "Q7275", "Q3024240", "Q1763527", "Q51576574"}
KIND_COMPANY = {"Q4830453", "Q783794", "Q891723", "Q6881511", "Q167037", "Q658255", "Q2085381", "Q1058914",
                "Q210167", "Q18388277", "Q1589009", "Q15711870", "Q1616075", "Q219577"}  # fmt: skip
KIND_HUMAN = {"Q5"}
KIND_CITY = {"Q515", "Q1549591", "Q484170", "Q1637706", "Q200250", "Q5119", "Q22865", "Q15284", "Q3957", "Q532"}
# (property, fr label, en label, value kind) per entity kind
FACTS = {
    "country": [("P36", "Capitale", "Capital", "item"), ("P1082", "Population", "Population", "qty"),
                ("P38", "Monnaie", "Currency", "item"), ("P37", "Langue officielle", "Official language", "items"),
                ("P2046", "Superficie", "Area", "qty"), ("P35", "Chef de l'État", "Head of state", "item"),
                ("P6", "Chef du gouvernement", "Head of government", "item")],
    "company": [("P571", "Création", "Founded", "time"), ("P159", "Siège", "Headquarters", "item"),
                ("P169", "Directeur général", "Chief executive", "item"),
                ("P488", "Président", "Chairperson", "item"), ("P1128", "Effectif", "Employees", "qty"),
                ("P2139", "Chiffre d'affaires", "Revenue", "qty"), ("P452", "Secteur", "Industry", "items"),
                ("P17", "Pays", "Country", "item"), ("P856", "Site officiel", "Website", "url")],
    "human": [("P569", "Naissance", "Born", "time"), ("P570", "Décès", "Died", "time"),
              ("P106", "Activité", "Occupation", "items"), ("P27", "Nationalité", "Citizenship", "items")],
    "city": [("P1082", "Population", "Population", "qty"), ("P17", "Pays", "Country", "item"),
             ("P131", "Division", "Located in", "item"), ("P2046", "Superficie", "Area", "qty")],
    "other": [("P571", "Création", "Inception", "time"), ("P17", "Pays", "Country", "item"),
              ("P159", "Siège", "Headquarters", "item"), ("P856", "Site officiel", "Website", "url")],
}  # fmt: skip
UNITS = {"Q4916": "€", "Q4917": "$", "Q25224": "£", "Q712226": "km²", "Q11573": "m", "Q828224": "km", "Q25344": "CHF",
         "Q8146": "¥", "Q11570": "kg", "Q122922": "SEK"}  # fmt: skip
MONEY = {"P2139"}  # a sum of money without a known currency is never shown (it would read as euros)
UNITLESS = {"", "1"}  # Wikidata's unit « 1 »: a count (population, employees)
MONTHS_FR = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
MONTHS_EN = "January February March April May June July August September October November December".split()


def _rest_summary(ctx, title: str, lang: str) -> dict | None:
    t = quote(title.strip().replace(" ", "_"), safe="")
    data = http.get(ctx, SUMMARY.format(lang=lang, title=t) + "?redirect=true", retry=False)
    return data if isinstance(data, dict) else None


def _action_summary(ctx, title: str, lang: str) -> dict | None:
    """The REST page summary rebuilt from the Action API (its twin, limited independently): same keys."""
    data = http.get(ctx, http.url(WP_API.format(lang=lang), {
        "action": "query", "format": "json", "formatversion": "2", "titles": title.strip(), "redirects": 1,
        "prop": "extracts|pageimages|pageprops|info|description", "exintro": 1, "explaintext": 1, "exsentences": 5,
        "piprop": "thumbnail|original", "pithumbsize": 320, "ppprop": "wikibase_item|disambiguation",
        "inprop": "url"}), retry=False)  # fmt: skip
    pages = ((data or {}).get("query") or {}).get("pages") if isinstance(data, dict) else None
    page = next((p for p in pages or [] if isinstance(p, dict) and not p.get("missing") and not p.get("invalid")), None)
    if page is None:
        return None
    props = page.get("pageprops") or {}
    th, orig = page.get("thumbnail") or {}, page.get("original") or {}
    return {
        "title": page.get("title") or title, "description": page.get("description") or "",
        "extract": page.get("extract") or "", "wikibase_item": props.get("wikibase_item") or "",
        "type": "disambiguation" if "disambiguation" in props else "standard",
        "content_urls": {"desktop": {"page": page.get("fullurl") or wikimedia.wiki_url(lang, page.get("title") or title)}},
        **({"thumbnail": {"source": th.get("source"), "width": th.get("width"), "height": th.get("height")}}
           if th.get("source") else {}),
        **({"originalimage": {"source": orig.get("source")}} if orig.get("source") else {}),
    }  # fmt: skip


def _enterprise_summary(ctx, title: str, lang: str) -> dict | None:
    """The summary from Wikimedia Enterprise (only when the server holds its credentials), cached like the rest."""
    ent = wikimedia.enterprise()
    if ent is None:
        return None
    key = geo.Policy.key("opendata", "enterprise", lang, title.strip())
    disk = getattr(ctx.config, "geo_cache_dir", None)
    hit = geo.POLICY.get(key, disk)
    if hit is None:
        row = ent.article(ctx.http, title, lang, cfg=ctx.config)
        if row is None:
            return None
        image = row.get("image") if isinstance(row.get("image"), dict) else {}
        hit = {
            "title": row.get("name") or title, "description": "", "extract": row.get("abstract") or "",
            "wikibase_item": str((row.get("main_entity") or {}).get("identifier") or ""), "type": "standard",
            "content_urls": {"desktop": {"page": row.get("url") or wikimedia.wiki_url(lang, row.get("name") or title)}},
            "_via": "enterprise",  # the card says so: classic Wikipedia is the default, Enterprise only the fallback
            **({"thumbnail": {"source": image.get("content_url"), "width": image.get("width"),
                              "height": image.get("height")}} if image.get("content_url") else {}),
        }  # fmt: skip
        geo.POLICY.put(key, hit, cachepolicy.ttl("encyclopedia", http.DAY), disk)
    return hit


def _summary(ctx, title: str, lang: str) -> dict | None:
    """The page summary of ``title``: the REST API, else the Action API (they are rate limited independently),
    else Wikimedia Enterprise when configured; a short Retry-After (≤ 3 s) is waited for once. None when the page
    does not exist; a WikimediaError (stable code) when Wikipedia could not be reached by any route."""
    host = f"{lang}.wikipedia.org"
    statuses, waits = [], []

    def attempt(kind, fetch):
        try:
            return True, fetch(ctx, title, lang)
        except ToolError as e:
            status = getattr(e, "status", None) or (404 if str(e) == "HTTP 404" else None)
            if status == 404:
                return True, None
            if status not in wikimedia.FAILOVER:
                raise
            statuses.append(status)
            waits.append(getattr(e, "retry_after", None))
            wikimedia.COOL.mark((host, kind), waits[-1])
            return False, None

    # an API that asked for a long pause (Retry-After) is skipped until then: its twin is asked straight away
    order = [r for r in (("rest", _rest_summary), ("action", _action_summary)) if not wikimedia.COOL.hot((host, r[0]))]
    for kind, fetch in order:
        ok, data = attempt(kind, fetch)
        if ok:
            return data
    try:
        found = _enterprise_summary(ctx, title, lang)
    except ToolError:
        found = None
    if found is not None:
        return found
    wait = wikimedia.short_wait(waits)
    if wait is not None and order:
        geo.POLICY.sleep(wait)
        ok, data = attempt(*order[0])
        if ok:
            return data
    raise wikimedia.error_for(statuses[-1] if statuses else 429, next((w for w in waits if w), None))


def _search(ctx, name: str, lang: str) -> list[dict]:
    data = http.get(ctx, http.url(WD_API, {"action": "wbsearchentities", "search": name, "language": lang,
                                           "uselang": lang, "type": "item", "limit": 5, "format": "json"}))  # fmt: skip
    return [x for x in (data.get("search") or []) if isinstance(x, dict)] if isinstance(data, dict) else []


def _entities(ctx, ids: list[str], props: str, lang: str, all_sites: bool = False) -> dict:
    """The Wikidata items ``ids``. ``all_sites``: every sitelink (how many Wikipedias read the item: spelling.famous),
    else the two the card links to."""
    if not ids:
        return {}
    params = {"action": "wbgetentities", "ids": "|".join(ids[:50]), "props": props, "languages": f"{lang}|en",
              "sitefilter": f"{lang}wiki|enwiki", "format": "json"}  # fmt: skip
    if all_sites:
        del params["sitefilter"]
    data = http.get(ctx, http.url(WD_API, params))
    return (data.get("entities") or {}) if isinstance(data, dict) else {}


def _label(ent: dict, lang: str) -> str:
    labels = ent.get("labels") or {}
    return http.clean((labels.get(lang) or labels.get("en") or {}).get("value", ""), 80)


def _best(claims: list) -> list[dict]:
    """Preferred statements, else normal ones (deprecated never); a dated quantity: the most recent first."""
    ok = [c for c in claims or [] if c.get("rank") != "deprecated" and (c.get("mainsnak") or {}).get("datavalue")]
    pref = [c for c in ok if c.get("rank") == "preferred"] or ok

    def when(c):
        q = ((c.get("qualifiers") or {}).get("P585") or [{}])[0]
        return str(((q.get("datavalue") or {}).get("value") or {}).get("time", ""))

    return sorted(pref, key=when, reverse=True)


def _time(v: dict, lang: str) -> str:
    m = re.match(r"^\+?(-?\d{1,6})-(\d{2})-(\d{2})", str(v.get("time", "")))
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    p = int(v.get("precision") or 9)
    if p >= 11 and mo and d:
        return f"{d}{'er' if d == 1 and lang == 'fr' else ''} {(MONTHS_FR if lang == 'fr' else MONTHS_EN)[mo - 1]} {y}"
    if p == 10 and mo:
        return f"{(MONTHS_FR if lang == 'fr' else MONTHS_EN)[mo - 1]} {y}"
    return str(y)


def _num(x: float, lang: str) -> str:
    if abs(x) >= 1e9:
        s, suf = x / 1e9, (" Md" if lang == "fr" else " bn")
    elif abs(x) >= 1e6:
        s, suf = x / 1e6, (" M" if lang == "fr" else " M")
    else:
        s, suf = x, ""
    if not suf and 0 < abs(x) < 10:  # « 0,44 km² » (Vatican City), never « 0 »: two significant digits
        txt = f"{x:.2g}" if abs(x) >= 1e-4 else f"{x:.2e}"
        return txt.replace(".", ",") if lang == "fr" else txt
    txt = f"{s:,.1f}" if suf and s < 100 else f"{s:,.0f}"
    txt = txt.removesuffix(".0")
    return (txt.replace(",", " ").replace(".", ",") if lang == "fr" else txt) + suf


def facts_of(ent: dict, kind: str, lang: str, labels: dict) -> list[dict]:
    out = []
    claims = ent.get("claims") or {}
    for prop, fr, en, vk in FACTS[kind]:
        best = _best(claims.get(prop) or [])
        if not best:
            continue
        values, date = [], ""
        for c in best[: 3 if vk == "items" else 1]:
            dv = (c.get("mainsnak") or {}).get("datavalue") or {}
            v = dv.get("value")
            if vk in ("item", "items") and isinstance(v, dict) and v.get("id"):
                lab = labels.get(v["id"], "")
                if lab:
                    values.append(lab)
            elif vk == "time" and isinstance(v, dict):
                t = _time(v, lang)
                if t:
                    values.append(t)
            elif vk == "qty" and isinstance(v, dict):
                try:
                    amount = float(str(v.get("amount", "")).lstrip("+"))
                except ValueError:
                    continue
                qid = str(v.get("unit", "")).rsplit("/", 1)[-1]
                unit = UNITS.get(qid, "")
                if not unit and (prop in MONEY or qid not in UNITLESS):
                    continue  # « 233 Md » in Swedish kronor, an area in acres: a figure without its unit misleads
                values.append(_num(amount, lang) + (f" {unit}" if unit else ""))
            elif vk == "url" and isinstance(v, str) and re.match(r"https?://", v):
                values.append(v[:200])
            q = ((c.get("qualifiers") or {}).get("P585") or [{}])[0]
            qv = (q.get("datavalue") or {}).get("value")
            if isinstance(qv, dict) and not date:
                date = _time({**qv, "precision": min(9, int(qv.get("precision") or 9))}, lang)
        if values:
            out.append({"p": prop, "label": fr if lang == "fr" else en, "value": ", ".join(values)[:160],
                        "date": date, "url": http.link(values[0]) if vk == "url" else ""})  # fmt: skip
    return out[:8]


def _kind(ent: dict) -> str:
    p31 = {((c.get("mainsnak") or {}).get("datavalue") or {}).get("value", {}).get("id")
           for c in (ent.get("claims") or {}).get("P31") or []}  # fmt: skip
    if p31 & KIND_COUNTRY:
        return "country"
    if p31 & KIND_HUMAN:
        return "human"
    if p31 & KIND_COMPANY or "P1128" in (ent.get("claims") or {}) or "P169" in (ent.get("claims") or {}):
        return "company"
    if p31 & KIND_CITY:
        return "city"
    return "other"


def _image(ctx, summary: dict) -> dict | None:
    """The article's thumbnail with its Commons author and licence, or None (no licence known: no picture)."""
    th = summary.get("thumbnail") or {}
    src = str(th.get("source") or "")
    orig = str((summary.get("originalimage") or {}).get("source") or src)
    if http.host_of(src) not in _IMAGE_HOSTS + ("thumb.wikimedia.org",):
        return None
    m = re.search(r"/(?:commons|[a-z]{2})/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/?]+)", orig) or re.search(
        r"/(?:commons|[a-z]{2})/thumb/[0-9a-f]/[0-9a-f]{2}/([^/?]+)/", src)  # fmt: skip
    if not m:
        return None
    from urllib.parse import unquote

    fname = unquote(m.group(1))
    q = {"action": "query", "titles": f"File:{fname}", "prop": "imageinfo", "iiprop": "extmetadata", "format": "json"}
    meta = {}
    # Commons first; when it is rate limited, the article's own wiki answers the same question (shared file
    # repository, limited separately): without a known licence there is no picture, so this twin matters
    for api in (COMMONS_API, WP_API.format(lang=http.lang_of(ctx) if http.lang_of(ctx) in ("fr", "en") else "fr")):
        try:
            data = http.get(ctx, http.url(api, q))
        except ToolError:
            continue
        pages = ((data or {}).get("query") or {}).get("pages") or {}
        for p in pages.values() if isinstance(pages, dict) else []:
            meta = ((p.get("imageinfo") or [{}])[0] or {}).get("extmetadata") or {}
        if meta:
            break
    lic = http.clean((meta.get("LicenseShortName") or {}).get("value"), 40)
    if not lic:
        return None
    artist = http.clean((meta.get("Artist") or {}).get("value"), 80)
    # a Wikimedia thumbnail URL: the proxy fetches it from upload.wikimedia.org (thumb.wikimedia.org redirects there)
    src = src.replace("://thumb.wikimedia.org/", "://upload.wikimedia.org/").split("?", 1)[0]
    if getattr(ctx, "office_subject", ""):
        # A licence sufficient to *display* a thumbnail may not permit reuse in an editable document.
        from birds.harness import office_media

        if office_media.commons_file(src) == fname and (rights := office_media.commons_licence({"extmetadata": meta})):
            ctx.office_rights = (src, rights)
    return {"src": src, "w": int(th.get("width") or 0), "h": int(th.get("height") or 0), "license": lic,
            "artist": artist, "page": "https://commons.wikimedia.org/wiki/File:" + quote(fname.replace(" ", "_"))}  # fmt: skip


WP_API = "https://{lang}.wikipedia.org/w/api.php"


def _fold(s: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _close(asked: str, title: str) -> bool:
    """« georges pompidoo » and « Georges Pompidou »: one or two letters apart (a typo), never another name.
    The disambiguating tail of a title (« Victor Hugo (écrivain) ») is not compared."""
    from difflib import SequenceMatcher

    a, b = _fold(asked), _fold(re.sub(r"\s*\([^)]*\)\s*$", "", title or ""))
    if not a or not b or a == b:
        return bool(a) and a == b
    return SequenceMatcher(None, a, b).ratio() >= 0.8 and abs(len(a) - len(b)) <= 3


def _spelled(ctx, name: str, lang: str) -> str:
    """The article a misspelt name means (Wikipedia's own « Essayez avec cette orthographe » suggestion, then its
    best results, then the titles a final « s » added or taken away makes), or ''. Live 28/11/2026: « qui est georges
    pompidoo » found no card, the model then searched the web and answered with a wrong term of office; the user's
    spelling is only corrected when the title is a near twin. The « s » variants (« george brassen » → « Georges
    Brassens ») ride on the same request (the Action API answers a search and a list of titles at once): no extra
    round trip on a miss, a private person's included (review of 04/12/2026)."""
    from birds.harness import spelling

    ctx.respelt_by = ""
    cands = spelling.variants(name)
    params = {"action": "query", "list": "search", "srsearch": name, "srinfo": "suggestion", "srprop": "",
              "srlimit": 3, "format": "json"}  # fmt: skip
    if cands:
        params.update({"titles": "|".join(cands), "redirects": 1, "formatversion": "2"})
    try:
        data = http.get(ctx, http.url(WP_API.format(lang=lang), params))
    except (ToolError, Blocked):
        return ""
    q = data.get("query") if isinstance(data, dict) else None
    if not isinstance(q, dict):
        return ""
    found = [str(h.get("title") or "") for h in q.get("search") or [] if isinstance(h, dict)]
    suggestion = str((q.get("searchinfo") or {}).get("suggestion") or "")
    for cand in ([suggestion] if suggestion else []) + found:
        if cand and _close(name, cand):
            # the suggestion is lowercase (« sophie bernard »): the article's own title when a result is that page
            return next((f for f in found if _fold(f) == _fold(cand)), cand)
    found_variant = _variant(q, cands, name)
    if found_variant:
        ctx.respelt_by = "variant"
    return found_variant


def _variant(q: dict, cands: list[str], name: str) -> str:
    """Wikipedia's search had no suggestion: the first « s » variant of ``name`` that is a page (or a redirect to
    one), read from the same answer (``_spelled``), or ''."""
    pages = q.get("pages") or []
    if isinstance(pages, dict):  # formatversion 1
        pages = list(pages.values())
    there = {str(p.get("title") or "") for p in pages if isinstance(p, dict)
             and "missing" not in p and "invalid" not in p}  # fmt: skip
    moved = {str(r.get("from") or ""): str(r.get("to") or "") for r in q.get("redirects") or [] if isinstance(r, dict)}
    norm = {str(r.get("from") or ""): str(r.get("to") or "") for r in q.get("normalized") or [] if isinstance(r, dict)}
    for c in cands:
        t = norm.get(c, c)
        t = moved.get(t, t)
        if t in there and _close(name, c):
            return c
    return ""


def _famous(ctx, qid: str) -> bool:
    """The item is read in many Wikipedia editions (spelling.FAMOUS): a celebrity's name is what a near typo means.
    Its sitelinks, every wiki (the card's own request keeps two); unknown (Wikidata busy) is not famous."""
    from birds.harness import spelling

    if not re.fullmatch(r"Q\d{1,12}", qid or ""):
        return False
    try:
        data = http.get(ctx, http.url(WD_API, {"action": "wbgetentities", "ids": qid, "props": "sitelinks",
                                               "format": "json"}))  # fmt: skip
    except (ToolError, Blocked):  # unknown (Wikidata busy, egress refused) is not famous
        return False
    ent = ((data.get("entities") or {}) if isinstance(data, dict) else {}).get(qid) or {}
    return spelling.famous(ent)


def _typo_of_famous(ctx, asked: str, via: str, title: str, qid: str, summary: dict, words: list[str],
                    ent: dict | None = None) -> bool:
    """« george brassen » for Georges Brassens: the user's words are a near typo of the name Wikipedia (or the model)
    gave (spelling.typo_of), the page is read in many languages (a celebrity, not a namesake), and the user's own
    context words, if any, are on the page (« george brassen, plombier à Lyon » is someone else). Never when the user
    asked for this exact spelling (the correction chip)."""
    from birds.harness import spelling

    if spelling.keeps(str(getattr(ctx, "request", "") or ""), asked):
        return False
    if not (spelling.typo_of(asked, via) or spelling.typo_of(asked, title)):
        return False
    page = _fold(" ".join(str(summary.get(k) or "") for k in ("title", "description", "extract"))).split()
    if words and not any(_fold(w) in page for w in words) and (
            len(words) >= 2 or any(w[:1].isupper() for w in words)):  # fmt: skip
        # « plombier à Lyon », « de Bird AI »: who the user means is not on the page (« et ses chansons ? » is a
        # question about the page, not a description of someone else)
        return False
    if (ent or {}).get("sitelinks"):  # every sitelink came with the card's own request (_lookup)
        return spelling.famous(ent)
    return _famous(ctx, qid)


def _fits(words: list[str], summary: dict) -> bool:
    """One of the user's own context words (four letters or more) is on the page: « Lydias, la banque en ligne »."""
    page = set(_fold(" ".join(str(summary.get(k) or "") for k in ("title", "description", "extract"))).split())
    return any(len(w) >= 4 and w in page for w in _fold(" ".join(words)).split())


def _usable(summary: dict | None) -> bool:
    return bool(summary) and summary.get("type") != "disambiguation" and bool(summary.get("wikibase_item"))


_BUSINESS = re.compile(r"\b(?:marques?|entreprises?|maroquinerie|luxe|brands?|compan(?:y|ies)|luxury|corporations?)\b")
_MYTH = re.compile(r"\b(?:dieux?|deesses?|divinites?|gods?|goddess(?:es)?|deit(?:y|ies)|mytholog\w*)\b")
_EXPLICIT = re.compile(r"\b(?:fiche (?:wikipedia|encyclopedique)|wikipedia (?:entry|card)|"
                       r"origine du nom|etymolog\w*|namesake)\b")


def _document_namesake(ctx, name, request, summary):
    """Wikipedia's default page can be valid yet about a different subject. Only flag a clear conflict
    in Office research. A comparison, an explicit card or a qualified lookup can need that very page."""
    if getattr(ctx, "office_subject", "") not in ("make_deck", "make_word"):
        return False
    prompt = _fold(request)
    if not _BUSINESS.search(prompt) or _EXPLICIT.search(prompt) or _MYTH.search(prompt + " " + _fold(name)):
        return False
    topic = _fold(str(summary.get("description") or summary.get("extract") or "")[:180])
    return bool(_MYTH.search(topic) and not _BUSINESS.search(topic))


def lookup_entity(args: dict, ctx) -> str:
    try:
        return _lookup(args, ctx)
    except wikimedia.WikimediaError as e:  # the step says why, in the UI's words (a stable, translated code)
        ctx.step_info = {"code": e.code, "label": "Wikipédia" if http.lang_of(ctx) == "fr" else "Wikipedia"}
        raise


# a Wikidata item that is a name, not a person or a thing (« Dubrou (nom de famille) », « Arthur (prénom) »)
_NOT_AN_ENTRY = re.compile(r"homonymie|disambiguation|Wikimedia|nom de famille|family name|patronyme|surname|"
                           r"pr[ée]nom|given name|first name|anthroponym", re.I)  # fmt: skip


def _word(w: str) -> str:
    return w.split("'")[-1].split("’")[-1]


def _asked(name: str, ctx) -> str:
    """The user's own spelling of ``name`` (« georges pompidoo » when the model wrote « Georges Pompidou »): each
    word of the name read back from the request, else the name itself."""
    from birds.harness.opendata_route import near_twin

    words = [_word(w) for w in re.findall(r"[\w'’-]+", str(getattr(ctx, "request", "") or "")) if len(_word(w)) >= 2]
    out = []
    for nw in name.split():
        f = _fold(nw)
        hit = next((w for w in words if _fold(w) == f), None) or next(
            (w for w in words if near_twin(f, _fold(w))), None)  # fmt: skip
        if hit is None:
            return name
        out.append(hit)
    return " ".join(out) or name


def _desc(h: dict) -> str:
    return http.clean(str(h.get("description") or ""), 120)


def _office_photo(ctx, w: dict) -> str:
    """Reuse the exact Commons file just identified. Never send the user's text to an image provider."""
    from birds.harness import agentfirst
    from birds.harness import office_media as om

    writer = getattr(ctx, "office_subject", "")
    src, rights = getattr(ctx, "office_rights", ("", None))
    if not (writer and rights and getattr(ctx, "web_ok", False) and src == (w.get("image") or {}).get("src")):
        return ""
    if (getattr(ctx, "search_scope", None) or {}).get("sources", "web") != "web":
        return ""
    request = str(ctx.request)
    if not agentfirst.public_research_allowed(request):
        return ""
    if re.search(r"\b(?:sans|pas d[e’']|aucune?|no|without|avoid|exclude|ne .*pas)\s*(?:d['’]|aucune? |any )?"
                 r"(?:images?|photos?|illustrations?|visuels?|pictures?|photographs?)\b|\b(?:text[ -]only|texte seul)\b",
                 request, re.I):
        return ""
    if writer == "make_word" and not re.search(r"\b(?:illustr\w+|photos?|images?|pictures?)\b", request, re.I):
        return ""
    subject = om.words(w["title"])
    if not subject or not subject <= om.words(request) or not re.fullmatch(
            r"https://upload\.wikimedia\.org/wikipedia/commons/thumb/[a-f0-9]/[a-f0-9]{2}/[^/?#]+/\d+px-[^/?#]+\.(?:png|jpe?g)",
            src, re.I):
        return ""
    photos = getattr(ctx, "office_photos", None) or []
    if len(photos) >= 2 or any(m.source == w["image"]["page"] for m in photos):
        return ""
    # Standard Commons thumbnail sizes. Use the same host, path and filename that the licence was checked for.
    url = re.sub(r"/\d+px-", "/960px-", src, count=1)
    try:
        raw = om.Fetcher(ctx.http, ctx.config).image(url)
        media = om.prepare(raw, f"entity{len(photos) + 1}", "web", title=w["title"], alt=w["title"],
                           credit=f"{rights['author']} — {rights['licence']} — Wikimedia Commons",
                           licence=rights["licence"], source=w["image"]["page"])
    except Exception:  # noqa: BLE001 - optional media never costs the research result
        return ""
    if media.w < 400 or media.h < 260:
        return ""
    ctx.office_photos = [*photos, media]
    ref = f"img{len(ctx.office_photos)}"
    use = (f'd.cover(image="{ref}") or d.image_text(title, "{ref}", text=...)' if writer == "make_deck"
           else f'd.lead(text, image="{ref}") on a brief or d.image("{ref}") in a report')
    return f"\nVerified photo of this entry available in {writer}: {use}. Credit is automatic."


def _agent_text(ctx, w: dict, extract: str, lines: str, fixed: str, lang: str, n_src: int) -> str:
    """What the agent reads (agent-first, Bird 35B): the card's facts, and how long to be in a chat answer (2 or 3
    sentences) or that every fact serves a deliverable. With ``article`` (its own argument, agentfirst.take_extra)
    the article's main sections come too (article.py): material for a document, cited with the same number. Owner's
    production report 11/12/2026: « réponds en 2 ou 3 phrases » read on a document turn gave a 93-word document."""
    from . import article

    fr = lang == "fr"
    body, asked = "", bool(getattr(ctx, "entity_article", False) and w.get("url"))
    if asked:
        try:
            raw = article.fetch(ctx, w["title"], lang)
            if getattr(ctx, "office_subject", "") in ("make_deck", "make_word"):
                from birds.harness import docrender

                brief = ctx.office_subject == "make_word" and docrender.pages_asked(ctx.request) == 1
                body = article.for_document(raw, w["title"], ctx.request, brief=brief)
            else:
                body = article.digest(raw)
        except (ToolError, Blocked):
            body = ""
        ctx.entity_article = False
        ctx.step_info = {**(ctx.step_info or {}), "article": len(body)}
    head = (f"Fiche « {w['title']} »" if fr else f"Entry '{w['title']}'") + (
        f" — {w['description']}" if w["description"] else "") + "." + fixed  # fmt: skip
    head += (f" Résumé Wikipédia : {extract}" if fr else f" Wikipedia summary: {extract}") if extract else ""
    head += (f"\nFaits Wikidata : {lines}." if fr else f"\nWikidata facts: {lines}.") if lines else ""
    if body:
        head += ("\nArticle Wikipédia, par sections (matière pour un document ; même source) :\n" if fr else
                 "\nWikipedia article, by sections (material for a document; same source):\n") + body  # fmt: skip
    if getattr(ctx, "office_subject", "") in ("make_deck", "make_word"):
        # A document needs selected evidence, not the chat card's short-answer or exhaustive-copy prompt.
        return head + f"\nSource [{n_src}] (source={n_src})."
    if fr:
        return head + ("\nUne fiche est affichée sous ta réponse (résumé, image, faits, sources). Dans une réponse de "
                       "chat : 2 ou 3 phrases à partir de ces éléments seulement, sans tout recopier. Pour un "
                       "document, un rapport ou des diapos : sers-toi de tous ces faits, sans rien ajouter de ta "
                       "mémoire" + ("" if body else " ; l'article Wikipédia n'a pas pu être lu pour le moment : "
                       "un document plus court, de ces seuls faits" if asked else " ; pour sa matière (histoire, "
                       "géographie, économie, patrimoine…), appelle lookup_entity avec article: true")
                       + f". Source à citer : [{n_src}].")  # fmt: skip
    return head + ("\nA card is shown under your answer (summary, picture, facts, sources). In a chat answer: 2 or 3 "
                   "sentences from these facts only, without copying everything. For a document, a report or slides: "
                   "use all these facts, adding nothing from memory" + ("" if body else "; the Wikipedia article "
                   "could not be read for now: a shorter document, from these facts only" if asked else "; for its "
                   "material (history, geography, economy, heritage…), call lookup_entity with article: true")
                   + f". Source to cite: [{n_src}].")  # fmt: skip


def _miss(ctx, lang: str, name: str, asked: str, *, suggest: dict | None = None, homonyms: list | None = None,
          person_like: bool = False, empty: bool = False, kind: str = "") -> str:
    """No card of the name asked: the step says why (for the harness's own web search, the chips and the UI), the
    text says what was found, as data. What to do next is the harness's note, never written here when the web is on
    (this text is wrapped as external data: an instruction in it is one « not to follow »)."""
    from birds.harness import person

    request = str(getattr(ctx, "request", "") or "")
    who = bool(person_like or person.asked_about(asked, request))
    info: dict = {"found": 0, "name": name, "asked": asked, "person": who,
                  "web_query": person.web_query(asked, request, quoted=who)}  # fmt: skip
    from . import about

    own = about.near(asked) if not homonyms else ""
    if own:  # « Arthur Dubroux »: Bird's own founder is the likelier one; Wikipedia's look-alike is not offered
        title, desc = about.SUBJECTS[own]["en" if lang == "en" else "fr"]
        suggest = {"title": title, "description": desc, "first_party": True}
    if suggest:
        info["suggest"] = suggest
    if homonyms:
        info["homonyms"] = homonyms[:4]
    if not kind and not who and (suggest or homonyms) and not own:
        # what the near entry is (« entreprise française », « commune du Var »): the question asked fits it (for a
        # person, the past is read on Wikidata by the caller: a namesake's dates say nothing of the one asked)
        near = " ".join(str(h.get("description") or "") for h in ([suggest] if suggest else []) + (homonyms or []))
        kind = person.kind_hint(near)
    # what to ask fits what was asked about (person.clarify): « son époque ou son domaine » for « qui était … ? »,
    # never « son entreprise » for a singer of the 1950s; the business register only for a living person
    info["kind"] = kind = person.clarify_kind(request, who, kind)
    ctx.step_info = info
    flag = getattr(ctx, "web_ok", None)
    web_ok = getattr(ctx, "search", None) is not None if flag is None else bool(flag)
    en = lang == "en"
    if homonyms:
        listed = "; ".join(f"{h['title']}" + (f" ({h['description']})" if h.get("description") else "")
                           for h in homonyms[:4])  # fmt: skip
        head = (f"Several entries bear the name '{asked}': {listed}." if en else
                f"Plusieurs fiches portent le nom « {asked} » : {listed}.")  # fmt: skip
    elif suggest:
        d = f" ({suggest['description']})" if suggest.get("description") else ""
        head = (f"No Wikipedia or Wikidata entry for '{asked}'. The closest entry is a different name, "
                f"'{suggest['title']}'{d}: not necessarily the same person." if en else
                f"Aucune fiche Wikipédia ou Wikidata pour « {asked} ». L'entrée la plus proche porte un autre nom, "
                f"« {suggest['title']} »{d} : ce n'est pas forcément la même personne.")  # fmt: skip
    elif empty:
        head = f"The entry for '{asked}' is empty." if en else f"La fiche de « {asked} » est vide."
    else:
        head = (f"No Wikipedia or Wikidata entry for '{asked}'." if en else
                f"Aucune fiche Wikipédia ou Wikidata pour « {asked} ».")  # fmt: skip
    if web_ok:
        return head
    # no web search for this turn: say so calmly and accurately (never « je n'ai pas accès à un moteur de
    # recherche », a self-deprecation), and offer what Bird can do with more context
    agent_off = flag is False and getattr(ctx, "search", None) is not None  # configured, not for this agent
    ask = person.clarify(request, lang, who, kind)
    if en:
        why = "web search is not turned on for this agent" if agent_off else "web search is not available right now"
        then = (f"with some context ({ask}) you can look up their company in the business register or help write a "
                "message" if kind == "person" else f"ask for {ask}")  # fmt: skip
        return (f"{head} Say so calmly in one sentence (\"I found no public entry for {asked}, and {why}.\"), "
                f"without saying you have no access to a search engine; then offer a useful next step: {then}; cite "
                "nothing; invent nothing.")  # fmt: skip
    why = "cet agent n'a pas la recherche web activée" if agent_off else \
        "la recherche web n'est pas disponible pour le moment"  # fmt: skip
    then = (f"avec un contexte ({ask}), tu peux chercher sa société dans le registre des entreprises ou l'aider à "
            "rédiger un message" if kind == "person" else f"demande de préciser {ask}")  # fmt: skip
    return (f"{head} Dis-le simplement et calmement, en une phrase (« Je n'ai pas trouvé de fiche publique sur "
            f"{asked}, et {why}. »), sans dire que tu n'as pas accès à un moteur de recherche ; puis propose une "
            f"suite utile : {then} ; ne cite aucune source ; n'invente rien.")  # fmt: skip


def _lookup(args: dict, ctx) -> str:
    from birds.harness import person, spelling

    lang = http.lang_of(ctx)
    name = " ".join(str(args.get("name") or "").split())[:80]
    if len(name) < 2:
        raise ToolError("name is empty: ask the user what to look up")
    from . import about  # Bird's own names (« Arthur Dubrou », « Bird AI »): its official facts, never Wikipedia's

    own = about.match(name)
    if own:
        return about.result(own, lang, ctx)
    # the user's own spelling: for a person, a name the model or Wikipedia corrected is a suggestion, never her card
    asked = _asked(name, ctx)
    request = str(getattr(ctx, "request", "") or "")
    shaped = person.person_shaped(name) or person.asked_about(asked, request)
    words = person.context_words(request, asked)
    summary = _summary(ctx, name, lang)
    hits: list[dict] = []
    corrected = False  # the title came from a spelling suggestion or from a hit that is not the name asked
    fixed = ""
    if not _usable(summary):
        disamb = bool(summary) and summary.get("type") == "disambiguation"
        if disamb and person.first_name_only(name):  # « Arthur » alone: whose? never the legendary king's card
            return _miss(ctx, lang, name, asked, person_like=True)
        hits = [h for h in _search(ctx, name, lang) if not _NOT_AN_ENTRY.search(str(h.get("description", "")))]
        said = [str((h.get("match") or {}).get("text") or h.get("label") or "") for h in hits]
        exact = [h for h, s in zip(hits, said, strict=True)
                 if _fold(s) == _fold(name) or _fold(str(h.get("label") or "")) == _fold(name)]  # fmt: skip
        if len(exact) >= 2 and (shaped or disamb):
            # namesakes (« Pierre Martin »): the user's own context words pick one (« le footballeur »), else the
            # user is asked which; never the first hit taken silently
            want = set(_fold(" ".join(words)).split())
            fit = [h for h in exact if want & set(_fold(_desc(h)).split())]
            if len(fit) == 1:
                exact = fit
            else:
                return _miss(ctx, lang, name, asked, person_like=True, homonyms=[
                    {"title": str(h.get("label") or name), "description": _desc(h)} for h in exact])  # fmt: skip
        if exact:
            hits = exact[:1]
        else:
            near = next((h for h, s in zip(hits, said, strict=True) if _close(name, s)), None)
            if shaped:
                hits = []  # « Jean Dupontel » for « Jean Dupont » (a prefix match): another person, never her card
            # no hit, or a hit that is not the name asked (« victor hugot » matched a surname item): Wikipedia's
            # spelling suggestion
            # « Cherche « george brassen » … avec cette orthographe exacte » (the correction chip): never corrected again
            fixed = "" if spelling.keeps(request, asked) else _spelled(ctx, name, lang)
            if shaped and near and not fixed and not person.same_name(asked, str(near.get("label") or "")):
                return _miss(ctx, lang, name, asked, person_like=True,
                             suggest={"title": str(near.get("label") or ""), "description": _desc(near)})  # fmt: skip
            if fixed:
                # a typo (« airbuss », « Louis Vuiton »): the page Wikipedia suggests; whether it is a person is read
                # on Wikidata below (a person's card under another name is a suggestion; a company keeps its card)
                summary, corrected = _summary(ctx, fixed, lang), True
                if shaped and not _usable(summary):  # no page behind the suggestion: no dead-end chip either
                    return _miss(ctx, lang, name, asked, person_like=True)
    if not _usable(summary):
        if not hits:
            return _miss(ctx, lang, name, asked)
        top = hits[0]
        said_top = str((top.get("match") or {}).get("text") or top.get("label") or "")
        if not (corrected or _fold(said_top) == _fold(name) or _fold(str(top.get("label") or "")) == _fold(name)
                or _close(name, said_top) or _close(name, str(top.get("label") or ""))):  # fmt: skip
            # Wikidata's first hit for a vague name (« directive européenne pay gap ») is not the name asked: no card
            # rather than another subject's (review 04/12/2026: the copyright directive's card on a pay-gap request)
            return _miss(ctx, lang, name, asked)
        qid = str(top["id"])
        reach = corrected or not person.same_name(asked, name)  # a correction: its fame is read on the same answer
        ent = _entities(ctx, [qid], "claims|labels|descriptions|sitelinks", lang, all_sites=reach).get(qid) or {}
        site = (ent.get("sitelinks") or {}).get(f"{lang}wiki") or {}
        summary = _summary(ctx, site["title"], lang) if site.get("title") else None
        summary = summary or {"title": _label(ent, lang) or name,
                              "description": http.clean(((ent.get("descriptions") or {}).get(lang) or {}).get("value"))}  # fmt: skip
    else:
        qid = str(summary["wikibase_item"])
        # a name changed on the way (a correction) also asks how many Wikipedias read the item (spelling.famous), on
        # the same request: no second Wikidata round trip (review of 04/12/2026)
        reach = corrected or not person.same_name(asked, name)
        try:
            ent = _entities(ctx, [qid], "claims|labels|descriptions" + ("|sitelinks" if reach else ""), lang,
                            all_sites=reach).get(qid) or {}  # fmt: skip
        except ToolError:  # Wikidata busy (429) or down: the Wikipedia summary alone still makes a card
            ent = {}
    if _document_namesake(ctx, name, request, summary):
        # No article, citation or licensed photo from the namesake. The agent may qualify the
        # next lookup, never send more of the user's brief to a public service automatically.
        ctx.entity_article = False
        ctx.step_info = {"found": 0, "name": name}
        return ("Cette fiche concerne une divinité. Une recherche avec le nom complet de l’entreprise "
                "permet de distinguer les homonymes." if lang == "fr" else
                "This entry is about a deity. The company's full name distinguishes it from this namesake.")
    title = str(summary.get("title") or name)
    human = _kind(ent) == "human" if ent else shaped
    # the name asked reached this page by itself (Wikipedia's own redirect: « Einstein » → « Albert Einstein »), or
    # it was changed on the way (a spelling suggestion, the model's correction of the user's words)
    changed = corrected or not person.same_name(asked, name)
    respelt = changed and not person.same_name(asked, title)  # the card bears another spelling than the user's
    if human and respelt and not _typo_of_famous(ctx, asked, fixed or name, title, qid, summary, words, ent):
        # a person: a different name (Wikipedia's suggestion, the model's correction, a near hit) is a suggestion,
        # never the card of the answer (live 02/12/2026: « Arthur Dubrou » became « arthur du roi »); a near typo
        # of a famous name is the exception (live 04/12/2026: « george brassen » is Georges Brassens)
        # the person the name is near to died (Wikidata's date of death, else the summary's dates): « son époque »;
        # not when the user's own words describe someone else (« plombier à Lyon »)
        gone = not words and ("P570" in (ent.get("claims") or {}) if ent else bool(person.kind_hint(
            " ".join(str(summary.get(k) or "") for k in ("description", "extract")), True)))  # fmt: skip
        return _miss(ctx, lang, name, asked, person_like=True, kind="person_past" if gone else "",
                     suggest={"title": title, "description": http.clean(summary.get("description"), 120)})  # fmt: skip
    if not human and corrected and getattr(ctx, "respelt_by", "") == "variant" and not _fits(words, summary):
        # a thing, not a person, found only by adding or taking away a final « s » (« Lydias » → « Lydia »): no
        # word from Wikipedia and no fame check, so the card is shown only when the user's own context words are on
        # the page; else it is a « Vouliez-vous dire … ? » question (review of 04/12/2026)
        return _miss(ctx, lang, name, asked,
                     suggest={"title": title, "description": http.clean(summary.get("description"), 120)})  # fmt: skip
    kind = _kind(ent) if ent else "other"
    ids = []
    for prop, *_rest in FACTS[kind]:
        for c in _best((ent.get("claims") or {}).get(prop) or [])[:3]:
            v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            if isinstance(v, dict) and v.get("id"):
                ids.append(v["id"])
    try:
        labels = {k: _label(v, lang) for k, v in _entities(ctx, list(dict.fromkeys(ids)), "labels", lang).items()}
    except ToolError:
        labels, ent = {}, {}
    facts = facts_of(ent, kind, lang, labels) if ent else []
    page = http.link(((summary.get("content_urls") or {}).get("desktop") or {}).get("page"))
    if not page.startswith(f"https://{lang}.wikipedia.org/"):
        page = ""
    extract = http.clean(summary.get("extract"), 700)
    image = _image(ctx, summary) if summary.get("thumbnail") else None
    wd_url = f"https://www.wikidata.org/wiki/{qid}" if re.fullmatch(r"Q\d{1,12}", qid or "") else ""
    w = {
        "type": "entity", "v": 1, "title": http.clean(summary.get("title") or name, 100), "name": name,
        "description": http.clean(summary.get("description"), 160), "extract": extract, "kind": kind,
        "facts": facts, "image": image, "url": page, "qid": qid if wd_url else "", "wikidata": wd_url,
        # the English label too: a picture of « Grande Muraille » is titled « Great Wall of China » (images.on_subject)
        "label_en": _label(ent, "en") if ent and ((ent.get("labels") or {}).get("en") or {}).get("value") else "",
        "source": {"label": ("Wikipédia" if lang == "fr" else "Wikipedia")
                   + (" · via Wikimedia Enterprise" if summary.get("_via") == "enterprise" else ""),
                   "url": page or wd_url},
        "license": WP_LICENSE, "data_license": WD_LICENSE,
    }  # fmt: skip
    if not (extract or facts):  # an empty entry answers nothing: the same way as no entry (the web)
        return _miss(ctx, lang, name, _asked(name, ctx), person_like=kind == "human", empty=True,
                     kind="" if kind in ("human", "other") else kind)
    if respelt:  # « george brassen » → « Georges Brassens »: the card and the answer say it, lightly
        w["corrected"] = {"from": http.clean(asked, 80)}
    ctx.step_info = {"widget": w, "label": "Wikipédia / Wikidata", "found": 1}
    if respelt:
        ctx.step_info["corrected"] = {"from": asked, "to": w["title"]}
        ctx.spelling = {"from": asked, "to": w["title"]}  # a later web search this turn tries the corrected form
    n_src = http.cite(ctx, page or wd_url)
    lines = "; ".join(f"{f['label']} : {f['value']}" + (f" ({f['date']})" if f["date"] else "") for f in facts)
    fixed_fr = (f"\nOrthographe corrigée : l'utilisateur a écrit « {asked} ». Nomme « {w['title']} » en le disant "
                f"en passant, une seule fois (« {w['title']} (orthographe corrigée) »), sans insister."
                if respelt else "")  # fmt: skip
    fixed_en = (f"\nSpelling corrected: the user wrote '{asked}'. Name '{w['title']}' and say it in passing, once "
                f"('{w['title']} (spelling corrected)'), without dwelling on it." if respelt else "")  # fmt: skip
    if getattr(ctx, "agent_first", False):  # the 35B's agent loop: a chat answer or a deliverable, its choice
        # A long article may be truncated for the model. Keep the usable image reference near the front.
        photo = _office_photo(ctx, w)
        return (photo.strip() + "\n" if photo else "") + _agent_text(
            ctx, w, extract, lines, fixed_fr if lang == "fr" else fixed_en, lang, n_src)
    if lang == "fr":
        return (f"Fiche « {w['title']} »" + (f" — {w['description']}" if w["description"] else "") + "." + fixed_fr
                + (f" Résumé Wikipédia : {extract}" if extract else "")
                + (f"\nFaits Wikidata : {lines}." if lines else "") + "\nUne fiche est "
                "affichée sous ta réponse (résumé, image, faits, sources) : réponds en 2 ou 3 phrases à partir de ces "
                f"éléments seulement, sans tout recopier. Source à citer : [{n_src}].")  # fmt: skip
    return (f"Entry '{w['title']}'" + (f" — {w['description']}" if w["description"] else "") + "." + fixed_en
            + (f" Wikipedia summary: {extract}" if extract else "")
            + (f"\nWikidata facts: {lines}." if lines else "") + "\nA card is shown under your "
            "answer (summary, picture, facts, sources): answer in 2 or 3 sentences from these facts only, without "
            f"copying everything. Source to cite: [{n_src}].")  # fmt: skip
