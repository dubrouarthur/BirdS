"""Rich result widgets of an answer: ``build_widgets`` (places, company, fx, weather, world clock, event) and
``enrich_sources`` (link previews). Widget data come from tool results (``Step.info["widget"]``), from the harness
(the world clock) or from the user's own words, never from the model's text: a hallucination cannot become a map
pin, a SIREN, a rate, a temperature or a time.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from birds.harness import cachepolicy, geo, when

from . import (
    mapimg,
    opendata_widgets,  # open data
)

# cards the harness computes itself (birds.harness.calc, birds.harness.research), kept from ``extra`` as they are;
# « projectspace »: the numbers of a full project space, read from the store (birds/web/project_space.py)
HARNESS_CARDS = ("calc", "research", "graph", "timeline", "matrix", "checklist", "report", "figures", "proscons",
                 "glossary", "sourcecards", "pagecheck", "officeedit", "workbook", "projectspace")
MAX_WIDGET_BYTES = 8_000
MAX_LIST_BYTES = 16_000  # a map of up to 25 places (« montre sur une carte : a ; b ; c … »)
MAX_REPORT_BYTES = 16_000  # the full deep research report (birds.harness.research_report.REPORT_BYTES)
MAX_PLOT_BYTES = 16_000  # the scientific graph: its sampled curves (birds/harness/plotmath.py, at most ~11 kB)
# an « Exécution » card (Bird Runner): its text (8 kB, actions.terminal_card) and its pictures (actions.
# TERMINAL_IMAGE_BYTES in all, base64); pictures leave one by one before the card is ever dropped
MAX_TERMINAL_BYTES = 46_000
MAX_DRAW_BYTES = 40_000  # a drawing: its SVG nodes, its scene and its earlier versions (birds/harness/draw.py)
MAX_DIAGRAM_BYTES = 40_000  # a diagram: its SVG nodes, its code and earlier versions (birds/harness/diagram.py)
MAX_QR_BYTES = 34_000  # a QR code: its modules as one path (600 characters of text: version 19, about 32 kB)
# the « Inspiration » card of a site Bird looked at (tools/site.py): its facts and two small screenshots (base64), the
# phone's view given up first, then the desktop's, before the card is ever dropped
MAX_SITE_BYTES = 40_000
MAX_TOTAL_BYTES = 48_000  # a deep research: its card, graph, timeline, matrix and report
DEFAULT_TZ = "Europe/Paris"

_TITLE = re.compile(
    r"\b(?P<noun>r[ée]union|rdv|rendez-vous|call|point|d[ée]jeuner|d[îi]ner|meeting|visio|entretien|atelier|lunch|"
    r"dinner)\s+(?:avec|with)\s+(?P<who>[^,.;:!?\n]{2,40}?)(?=\s+(?:le|la|les|demain|aujourd|apr[eè]s(?:-demain)?|"
    r"lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|next|this|on|at|à|a|au|(?:de|du)\s+(?=\d)|dans|in|pour|for|et|"
    r"and|to|chez|sur|via|en|tomorrow|today|\d)\b|[,.;:!?\n]|$)",
    re.I,
)
_NOUN = re.compile(
    r"\b(r[ée]union|rendez-vous|rdv|meeting|call|visio|entretien|d[ée]jeuner|d[îi]ner|webinaire|webinar|"
    r"s[ée]minaire|formation|atelier|lunch|dinner)\b",
    re.I,
)
_LOC = re.compile(
    r"\b(?:r[ée]union|rdv|d[ée]jeuner|d[îi]ner|meeting|lunch|dinner|point|atelier|formation|s[ée]minaire)\b[^.;\n]{0,60}?"
    r"\b(?:chez|at|au|à la|à l')\s+(?P<loc>[A-ZÀ-Ý][^,.;:!?\n]{2,50}?)(?=\s+(?:le|à|a|de|à\s+\d|demain|lundi|mardi|"
    r"mercredi|jeudi|vendredi|et|and|on|at)\b|[,.;:!?\n]|$)"
)
_VISIO = re.compile(r"\b(?:visio\w*|teams|zoom|google meet|meet|call|webinaire|webinar)\b", re.I)
_TITLES_FR = {"rdv": "Rendez-vous", "rendez-vous": "Rendez-vous", "call": "Appel", "visio": "Visio",
              "lunch": "Déjeuner", "dinner": "Dîner", "meeting": "Réunion"}  # fmt: skip


def _size(w: dict) -> int:
    return len(json.dumps(w, ensure_ascii=False, separators=(",", ":")))


def tz_or_default(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name) if name and len(name) <= 64 and re.fullmatch(r"[A-Za-z0-9_+\-/]+", name) else ZoneInfo(
            DEFAULT_TZ)  # fmt: skip
    except (ValueError, KeyError, OSError):
        return ZoneInfo(DEFAULT_TZ)


def _title(text: str, lang: str) -> str:
    m = _TITLE.search(text)
    if m:
        noun = m["noun"].lower()
        label = (_TITLES_FR.get(noun) or noun.capitalize()) if lang == "fr" else {
            "réunion": "Meeting", "reunion": "Meeting", "rdv": "Appointment", "rendez-vous": "Appointment",
            "déjeuner": "Lunch", "dejeuner": "Lunch", "dîner": "Dinner", "diner": "Dinner"}.get(noun, noun.capitalize())  # fmt: skip
        who = m["who"].strip()
        return f"{label} {'avec' if lang == 'fr' else 'with'} {who}"[:80]
    m = _NOUN.search(text)
    if m:
        noun = m.group(1).lower()
        return (_TITLES_FR.get(noun) or noun.capitalize()) if lang == "fr" else noun.capitalize()
    return "Réunion" if lang == "fr" else "Meeting"


def event_widget(text: str, now: datetime, lang: str, *, draft: dict | None = None, place: dict | None = None,
                 holidays=None) -> dict | None:  # fmt: skip
    """The event card for an ask such as « réunion avec Paul jeudi à 14h », or None (no day written: no card)."""
    words = " ".join((text or "").split())
    if not when.event_words(words):
        return None
    got = when.event_ask(words, now, lang)
    if got is None and draft and when.parse(words, now, lang) is None:
        # the draft's subject and body as a second source; the user's words win
        got = when.parse(f"{draft.get('subject', '')} {draft.get('body', '')}", now, lang)
    if got is None:
        return None
    location = ""
    if place:
        location = ", ".join(x for x in (place.get("name"), place.get("address")) if x)[:120]
    else:
        m = _LOC.search(words)
        if m:
            location = m["loc"].strip()[:80]
        elif _VISIO.search(words):
            location = "Visio" if lang == "fr" else "Video call"
    desc = ""
    if draft and draft.get("to"):
        to = draft["to"] if isinstance(draft["to"], str) else ", ".join(map(str, draft["to"]))
        desc = (("Participants : " if lang == "fr" else "Participants: ") + to)[:300]
    day = got["start"].date()
    warnings = []
    if day.weekday() >= 5:
        warnings.append({"kind": "weekend", "label": "samedi" if day.weekday() == 5 else "dimanche"}
                        if lang == "fr" else {"kind": "weekend", "label": day.strftime("%A")})  # fmt: skip
    table: dict[str, str] = {}
    if holidays:
        for year in sorted({day.year, day.year + 1 if day.month == 12 else day.year}):
            try:
                names = holidays(year) or {}
            except Exception:  # noqa: BLE001 - a missing holiday list only removes a warning
                names = {}
            table.update({str(k): str(v)[:60] for k, v in names.items() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(k))})
        if day.isoformat() in table:
            warnings.append({"kind": "holiday", "label": table[day.isoformat()], "date": day.isoformat()})
    for w in warnings:
        w.setdefault("date", day.isoformat())
    return {
        "type": "event",
        "v": 1,
        "title": _title(words, lang),
        "start": got["start"].isoformat(),
        "end": got["end"].isoformat(),
        "all_day": got["all_day"],
        "tz": str(now.tzinfo),
        "location": location,
        "description": desc,
        "assumptions": got["assumptions"],
        "warnings": warnings,
        "holidays": table,  # the card re-checks the day when the user changes it
        "matched": got["matched"][:120],
    }


def weather_hint(widgets: list[dict], ev: dict) -> dict | None:
    """One line for the event card when a forecast of the same day is on the answer: {place, icon, label, min,
    max, rain}. Only MET's figures for that very day; nothing otherwise."""
    day = str(ev.get("start", ""))[:10]
    for w in widgets:
        if w.get("type") != "weather":
            continue
        t = next((t for t in w.get("days", []) if t.get("d") == day), None)
        if t:
            return {"place": w["place"]["name"], "icon": t.get("icon", ""), "label": t.get("label", ""),
                    "min": t.get("min"), "max": t.get("max"), "rain": t.get("rain")}  # fmt: skip
    return None


def _map_for(points: list[tuple[float, float]], secret: bytes, single_kind: str = "", layer: str = "osm") -> dict:
    center, z = geo.fit(points, w=mapimg.MAP_W, h=mapimg.MAP_H, single=geo.single_zoom(single_kind))
    return mapimg.map_src(secret, center, z, layer)


def _same_card(w: dict) -> str:
    """What a card shows, without how it was asked: a places card is its mode and its places (name, position);
    any other card is its content less the signed map picture."""
    if w.get("type") == "places":
        pts = [(p.get("name"), p.get("lat"), p.get("lon")) for p in w.get("places") or []]
        return json.dumps(["places", w.get("mode"), pts], ensure_ascii=False)
    return json.dumps({k: v for k, v in w.items() if k not in ("map", "auto", "run")}, sort_keys=True, ensure_ascii=False)


def unavailable_card(steps, request_text: str, shown: set, lang: str) -> dict | None:
    """A data tool's provider failed (timeout, 429, 5xx, garbage: ``harness/toolerrors.py``) and no card of that tool
    came back: one calm card says what is unavailable and offers « Réessayer » (the person's own words sent again).
    Built from the step's code and sentence (the harness's), never from the model's text. At most one per answer."""
    from birds.harness import toolerrors

    ask = " ".join(str(request_text or "").split())[:400]
    search = search_down_card(steps, ask, lang)
    if search:
        return search
    for i, s in enumerate(steps):
        info = getattr(s, "info", None) or {}
        code = str(info.get("code") or "")
        tool = getattr(s, "tool", "")
        if not getattr(s, "error", None) or not code.startswith("tool_") or tool in shown:
            continue
        if code[5:] not in toolerrors.CODES or not info.get("summary"):
            continue
        if tool == "read_page" and _researched(steps, i):
            continue  # a page that failed during a research that went on is part of it, not an outage
        return {"type": "unavailable", "tool": tool, "code": code[5:], "what": toolerrors.what(tool, lang),
                "summary": str(info["summary"])[:300], "retry": bool(info.get("retry")) and bool(ask), "ask": ask}  # fmt: skip
    return None


def _researched(steps, at: int) -> bool:
    """Another page was read after this one, or a search of the run gave results: the answer has sources."""
    for j, s in enumerate(steps):
        if getattr(s, "error", None):
            continue
        tool = getattr(s, "tool", "")
        if tool == "read_page" and j > at:
            return True
        if tool == "web_search" and (getattr(s, "info", None) or {}).get("results"):
            return True
    return False


_SEARCH_DOWN = {"search_unavailable", "circuit_open", "timeout", "search_failed",
                "search_rate_limited"}  # fmt: skip


def search_down_card(steps, ask: str, lang: str) -> dict | None:
    """The last web search of the answer failed because every engine was down (not « nothing found »): one calm
    card, « Réessayer » with the person's words, and when the engines are set aside, about when to try again."""
    last = next((s for s in reversed(list(steps)) if getattr(s, "tool", "") == "web_search"), None)
    info = getattr(last, "info", None) or {}
    if last is None or not getattr(last, "error", None) or str(info.get("code") or "") not in _SEARCH_DOWN:
        return None
    wait = int(info.get("retry_in") or 0)
    minutes = max(1, round(wait / 60)) if wait else 0
    if lang == "en":
        summary = "Web search is temporarily unavailable: " + (
            f"try again in about {minutes} min." if minutes else "try again in a moment.")
        what = "Web search"
    else:
        summary = "La recherche web est momentanément indisponible : " + (
            f"réessayez dans ~{minutes} min." if minutes else "réessayez dans un instant.")
        what = "La recherche web"
    return {"type": "unavailable", "tool": "web_search", "code": "unreachable", "what": what, "summary": summary,
            "retry": bool(ask), "ask": ask, **({"retry_in": wait} if wait else {})}  # fmt: skip


def place_alternatives_card(steps, shown: set) -> dict | None:
    """« pizzeria à Boulogne », nothing found around Boulogne-Billancourt: the other towns of that name as ready asks
    (« Vous pensiez à Boulogne-sur-Mer ? »), from the tool's own lookup, in the run's language. Never a dead end."""
    if "find_places" in shown:
        return None
    for s in steps:
        info = getattr(s, "info", None) or {}
        alts = info.get("alternatives")
        if getattr(s, "tool", "") == "find_places" and not getattr(s, "error", None) and alts:
            clean = [{"name": str(a.get("name", ""))[:120], "ask": str(a.get("ask", ""))[:120]}
                     for a in alts[:2] if isinstance(a, dict) and a.get("ask")]  # fmt: skip
            if clean:
                return {"type": "place_alts", "text": str(info.get("none_text") or "")[:200],
                        "lead": str(info.get("alt_lead") or "")[:80], "alternatives": clean}  # fmt: skip
    return None


def ask_place_card(w: dict, lang: str) -> dict | None:
    """« Où chercher ? » (a kind of place with no centre, birds/harness/tools/places.py ask_widget): the kind as an
    OSM key the harness knows, its plural in the run's language, nothing else (no free text from the model)."""
    from birds.harness.tools.places import _KIND_KEYS, KIND_WORDS_EN, KIND_WORDS_FR

    kind = str(w.get("kind") or "")
    if kind and kind not in _KIND_KEYS:
        return None
    lang = "en" if (w.get("lang") or lang) == "en" else "fr"
    kinds = dict(KIND_WORDS_EN if lang == "en" else KIND_WORDS_FR).get(kind, "")
    ask = " ".join(str(w.get("ask") or "").split())[:160]  # the person's own words of this turn
    return {"type": "ask_place", "v": 1, "kind": kind, "kinds": kinds, "lang": lang, "ask": ask}


def ask_user_card(w: dict, lang: str) -> dict | None:
    """« Question de Bird » (birds/harness/clarify.py): the question the model asked, as the harness checked it, its
    2-4 options and the fixed « skip » sentence; rebuilt from its shape, never passed on as it came."""
    from birds.harness import clarify

    return clarify.card(w, w.get("lang") or lang, str(w.get("ask") or ""))


DELIVERABLE_TOOLS = frozenset({"make_slides", "make_document", "make_sheet", "create_in_canvas",
                               "make_deck", "make_word", "make_excel"})


def requested_entity_card(text: str) -> bool:
    """Let an explicitly requested card accompany a file. Product sheets remain files."""
    query = text.casefold()
    if re.search(r"\b(?:sans|pas de|aucune?|n.affiche pas|without|no|do not|don.t|hide|masque)\b"
                 r"[^.!?]{0,40}\b(?:fiches?|cards?|sheets?)\b", query):
        return False
    return bool(re.search(r"\bfiches?\b(?!\s+(?:produit|technique|de (?:synth[eè]se|lecture|paie|r[ée]vision)|pdf|word))"
                          r"|\b(?:(?:wikipedia|encyclopedia|entity|info|fact|profile) )+cards?\b"
                          r"|\bfact sheets?\b", query))


def build_widgets(steps, request_text: str, lang: str, now: datetime, secret: bytes, *, draft: dict | None = None,
                  holidays=None, layer: str = "osm", geo_on: bool = True, extra=None) -> list[dict]:  # fmt: skip
    """``extra``: cards the harness computed itself without a tool (the world clock), kept as they are."""
    out: list[dict] = []
    seen: set[str] = set()
    runs = 0  # the runs on Bird Runner that ended, in order: the page finds each card's step by this rank
    # the turn made a deliverable (a deck, a document, a sheet): the encyclopedia card it read on the way is its
    # material, cited in the sources, not a second answer in the chat (owner's report, 11/12/2026)
    made = any(getattr(s, "tool", "") in DELIVERABLE_TOOLS and not getattr(s, "error", None) for s in steps)
    for s in steps:
        info = getattr(s, "info", None) or {}
        w = info.get("widget")
        if getattr(s, "error", None) or not isinstance(w, dict):
            continue
        if made and w.get("type") == "entity" and not requested_entity_card(request_text):
            continue
        w = json.loads(json.dumps(w))  # a copy, plain JSON
        if info.get("auto"):
            w["auto"] = True
        if w.get("type") == "terminal" and info.get("runner") and not getattr(s, "agent", None):
            w["run"], runs = runs, runs + 1
        if w.get("type") == "places" and geo_on:
            pts = [(p["lat"], p["lon"]) for p in w.get("places", [])]
            if w.get("center") and w.get("mode") in ("near", "route"):
                pts.append((w["center"]["lat"], w["center"]["lon"]))
            w["map"] = _map_for(pts, secret, w.get("single_kind", ""), layer) if pts else None
        elif w.get("type") == "company":
            ok = geo_on and w.get("lat") is not None and not w.get("natural_person")
            w["map"] = _map_for([(w["lat"], w["lon"])], secret, "", layer) if ok else None
        elif w.get("type") in opendata_widgets.TYPES:  # --- open data: signed picture and map (opendata_widgets.py)
            w = opendata_widgets.prepare(w, secret, layer, geo_on)
        elif w.get("type") == "image":  # a picture made by generate_image (birds/web/images_web.py checks its shape)
            from . import images_web

            w = images_web.card(w)
            if w is None:
                continue
        elif w.get("type") not in ("fx", "weather", "terminal", "knowledge", "sitelook"):  # terminal: a run on Bird Runner;
            # knowledge: the passages of the person's documents (tools/knowledge.py)
            continue
        key = _same_card(w)
        if key in seen:  # two calls that found the same thing (« Saint-Cloud », « Saint-Cloud, France »): one card
            continue
        seen.add(key)
        out.append(w)
    done = {getattr(s, "tool", "") for s in steps
            if not getattr(s, "error", None) and isinstance((getattr(s, "info", None) or {}).get("widget"), dict)}
    down = unavailable_card(steps, request_text, done, lang)
    if down:
        out.append(down)
    alts = place_alternatives_card(steps, done)
    if alts:
        out.append(alts)
    page_images = {}
    for w in extra or []:
        if isinstance(w, dict) and (w.get("type") == "clock" or w.get("type") in HARNESS_CARDS):
            card = json.loads(json.dumps(w))
            if card["type"] == "pagecheck":
                page_images[id(card)] = card.pop("previews", None)
            out.append(card)
        elif isinstance(w, dict) and w.get("type") == "ask_place" and "find_places" not in done:
            if card := ask_place_card(w, lang):
                out.append(card)
        elif isinstance(w, dict) and w.get("type") == "ask_user":
            if card := ask_user_card(w, lang):
                out.append(card)
    place = next((p for w in out if w["type"] == "places" for p in w.get("places", [])[:1]), None)
    ev = event_widget(request_text, now, lang, draft=draft, place=place, holidays=holidays)
    if ev:
        hint = weather_hint(out, ev)
        if hint:
            ev["weather"] = hint
        out.append(ev)
    # the small modules of the user's own data are built by the agent (« card », decided by the router):
    # they arrive in ``extra`` like the calculator
    # several runs with pictures in one answer: the last run keeps its pictures (the result the person asked for),
    # the earlier ones give theirs up first, one by one; a run's card is never left out to make room for pictures
    terminals = [w for w in out if w.get("type") == "terminal"]
    while sum(map(_size, out)) > MAX_TOTAL_BYTES:
        first = next((w for w in terminals if w.get("images")), None)
        if first is None:
            break
        first["images"] = first["images"][:-1]
    kept, total = [], 0
    for w in out:  # caps of the history: each widget <= 8 KB (a list of places 16 KB), all <= 32 KB
        cap = MAX_LIST_BYTES if w.get("type") == "places" and w.get("mode") == "list" else MAX_WIDGET_BYTES
        cap = MAX_REPORT_BYTES if w.get("type") == "report" else MAX_PLOT_BYTES if w.get("type") == "plot" else cap
        cap = MAX_PLOT_BYTES if w.get("type") == "brief" else cap  # the morning brief: five sections (≈ 4 kB)
        # a Service-Public fiche: its situations and sections, fitted to 15 kB by the tool (opendata/demarches.py fit)
        cap = MAX_PLOT_BYTES if w.get("type") == "demarche" else cap
        cap = MAX_PLOT_BYTES if w.get("type") == "recipe" else cap  # a recipe: fitted to 15 kB by recipes.fit
        cap = MAX_DRAW_BYTES if w.get("type") == "draw" else cap  # a drawing (draw.py: trimmed to fit already)
        cap = MAX_DIAGRAM_BYTES if w.get("type") == "diagram" else cap  # a diagram (diagram.py: trimmed to fit)
        cap = MAX_QR_BYTES if w.get("type") == "qr" else cap  # a QR code (qrmake.py: at most 600 characters)
        cap = MAX_TERMINAL_BYTES if w.get("type") == "terminal" else cap
        cap = MAX_SITE_BYTES if w.get("type") == "sitelook" else cap
        cap = MAX_PLOT_BYTES if w.get("type") == "image" else cap  # a generated picture's card: prompt and versions
        # the workbook card of a change the agent applied (workbook/agenttool.py): its patch is what the page appends
        # to the file's history, so it is never cut (the same card is uncapped on a workbook turn, backends.py)
        cap = MAX_DRAW_BYTES if w.get("type") == "workbook" else cap
        n = _size(w)
        while w.get("type") == "sitelook" and w.get("shots") and (n > cap or total + n > MAX_TOTAL_BYTES):
            w["shots"].pop("mobile" if "mobile" in w["shots"] else "desktop")  # the facts stay, the pictures go
            if not w["shots"]:
                w.pop("shots")
            n = _size(w)
        while w.get("type") == "terminal" and w.get("images") and (n > cap or total + n > MAX_TOTAL_BYTES):
            w["images"] = w["images"][:-1]  # the card stays (what ran, what it printed); the files are downloads
            n = _size(w)
        if n > cap and cap == MAX_LIST_BYTES:
            from birds.harness.tools.places import fit_list

            # the order, legs, total and route are computed again on the places kept; the others are named
            if fit_list(w, cap) and w.get("map"):
                w["map"] = _map_for([(p["lat"], p["lon"]) for p in w["places"]], secret, "", layer)
            n = _size(w)
        while n > cap and w.get("places") and len(w["places"]) > 1:
            w["places"] = w["places"][:-1]
            n = _size(w)
        if n <= cap and total + n <= MAX_TOTAL_BYTES:
            kept.append(w)
            total += n
    # Allocate optional pixels last: never displace a later card or discard a check's measured facts.
    for card in kept:
        previews = page_images.get(id(card))
        if not isinstance(previews, list) or card.get("status") not in ("verified", "issues"):
            continue
        from birds.canvas.pagecheck import PREVIEW_CHARS, PREVIEW_VIEWS
        from birds.harness.toolresult import is_data_image

        before = _size(card)
        limited = []
        for p in previews[:4]:
            if not isinstance(p, dict):
                continue
            fields = {"width", "scheme", "jpeg"}
            if "phase" in p:
                if (p["phase"] != "after" or p.get("width") != 1280 or p.get("scheme") != "light"
                        or any("phase" in frame for frame in limited)):
                    continue
                fields.add("phase")
            if (set(p) != fields
                    or (p["width"], p["scheme"]) not in PREVIEW_VIEWS or not isinstance(p["jpeg"], str)
                    or len(p["jpeg"]) > PREVIEW_CHARS or not is_data_image("data:image/jpeg;base64," + p["jpeg"])):
                continue
            candidate = [*limited, p]
            length = _size({**card, "previews": candidate})
            if (len(json.dumps(candidate)) <= PREVIEW_CHARS and length <= MAX_SITE_BYTES
                    and total + length - before <= MAX_TOTAL_BYTES):
                limited = candidate
        if limited:
            card["previews"] = limited
            total += _size(card) - before
    return kept


# ---------------------------------------------------------------- link previews

_GOV = re.compile(r"(?:^|\.)(?:gouv\.fr|gouv|europa\.eu|service-public\.fr|data\.gouv\.fr|insee\.fr)$")


def source_kind(host: str) -> str:
    if _GOV.search(host):
        return "gov"
    if host.endswith("wikipedia.org"):
        return "wiki"
    if host.endswith("openstreetmap.org"):
        return "osm"
    return "web"


def enrich_sources(sources: list[dict], steps, secret: bytes, icons: bool = True) -> list[dict]:
    """Add ``domain``, ``kind``, ``icon`` (signed same-origin favicon URL), and for URLs that came from
    web_search the result's ``date`` and short ``snippet`` (never page text). The date read on the page itself
    (read_page: its own metadata) comes first, then the engine's; a page reached through a redirect finds its search
    result by the address that was asked."""
    found, pages, kb = {}, {}, {}
    for s in steps:
        info = getattr(s, "info", None) or {}
        if getattr(s, "tool", "") == "search_knowledge":  # the person's documents: opened in the page's own viewer
            for p in info.get("passages") or []:
                kb.setdefault(str(p.get("url") or ""), p)
            continue
        if getattr(s, "tool", "") == "read_page" and isinstance(info.get("page"), dict) and not getattr(s, "error", None):
            pages.setdefault(str(info["page"].get("url") or ""), info["page"])
        if getattr(s, "tool", "") != "web_search":
            continue
        for r in list(info.get("results", []) or []) + list(info.get("seen", []) or []):
            if r.get("url"):
                found.setdefault(str(r["url"]), r)
    out = []
    for src in sources:
        src = dict(src)
        p = kb.get(str(src.get("url") or ""))
        if p is not None:
            src["kind"] = "kb"
            src["kb"] = {k: p.get(k) for k in ("base", "doc", "id", "part", "label", "at")}
            src["snippet"] = " ".join(str(p.get("text") or "").split())[:161]
            out.append(src)
            continue
        try:
            host = (urlsplit(str(src.get("url"))).hostname or "").lower()
        except ValueError:
            host = ""
        if host and str(src.get("url", "")).startswith(("http://", "https://")):
            domain = host[4:] if host.startswith("www.") else host
            src["domain"] = domain
            src["kind"] = source_kind(host)
            if icons and mapimg._HOST.match(host):
                src["icon"] = mapimg.icon_src(secret, host)
            page = pages.get(str(src.get("url"))) or {}
            r = found.get(str(src.get("url"))) or found.get(str(page.get("asked") or ""))
            if r:
                if r.get("snippet"):
                    src["snippet"] = str(r["snippet"])[:161]
                if r.get("date"):
                    src["date"] = str(r["date"])[:32]
            if page.get("date"):
                src["date"] = str(page["date"])[:32]
        out.append(src)
    return out


# ---------------------------------------------------------------- holidays (calendrier.api.gouv.fr)


def holiday_lookup(ctx_factory, url_template: str, zone: str):
    """A function year -> {iso date: name}, cached 30 days, through the egress guard; failures give {}."""

    def lookup(year: int) -> dict:
        from birds.harness.guard import Blocked, ToolError

        if not re.fullmatch(r"[a-z-]{3,40}", zone or "") or not 2000 <= year <= 2100:
            return {}
        try:
            data = geo.get_json(ctx_factory(), url_template.format(zone=zone, year=year), cache_ttl=cachepolicy.ttl("holidays", 30 * 86400),
                                count=False)  # fmt: skip
        except (Blocked, ToolError):
            return {}
        return data if isinstance(data, dict) else {}

    return lookup
