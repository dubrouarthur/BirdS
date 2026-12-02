"""The scripted demo of the morning brief (« Fais-moi mon brief du matin »): the REAL get_brief tool on recorded
answers — MET Norway's forecasts of 23 November 2026 (Lyon, Lille, Nantes, London), the public holidays and school
holidays tables, the ECB's rates — at the instant the forecasts were recorded. No news source could be recorded, so the
headlines of the demo are fictional, on example.org, and the card says so (« Titres de démonstration »). The answer
under the card is written from the card's own fields, as a live model is asked to (never a figure of its own).
"""

from __future__ import annotations

import json
import time
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "demo_data" / "brief_news.json"
TOWN = "Lyon"  # the demo's town when the request names none: a recorded forecast


@lru_cache(maxsize=1)
def _news() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


class DemoNews:
    """A search chain with only a news search, answering from the demo's fixed headlines."""

    name, label = "demo", "Démo"

    def __init__(self, lang: str = "fr"):
        self.lang = "en" if lang == "en" else "fr"
        if self.lang == "en":
            self.label = "Demo"

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        return []

    def news(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        rows = _news()[self.lang]
        q = " ".join(str(query or "").lower().split())
        scope = "national" if q in ("actualité", "news") else "local" if q == TOWN.lower() else ""
        return [{**r, "outlet": self.label} for r in rows.get(scope, [])][:n]


def demo_args(words: str, lang: str) -> dict:
    from birds.harness import intents, opendata_intents

    found = opendata_intents.merge(intents.detect(words, False, lang), words, False, lang)
    got = next((i for i in found if i.tool == "get_brief" and i.args), None)
    return dict(got.args) if got else {"day": "today"}


def run(r) -> None:
    """``r``: the demo turn (backends._DemoRun)."""
    from datetime import datetime

    from birds.harness import Config, Context, guard
    from birds.harness.tools.opendata.brief import get_brief

    from .backends import step_event
    from .demo_widgets import MET_RECORDED, recorded
    from .widgets import build_widgets

    words = r._last()
    args = demo_args(words, r.lang)
    home = getattr(r.req, "home", None) or None
    position = bool(home and home.get("lat") is not None)
    forced = not args.get("place") and (not home or position)
    if forced:
        args["place"] = TOWN  # a position is not used in the demo (no recorded commune): its town, said below
        home = None
    index = r.steps
    r.steps += 1
    start = time.monotonic()
    r.ctx.emit(step_event(index, "get_brief", args, "running", info={"auto": True}))
    r.pause(0.8)
    import tempfile

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=r.lang)
    ctx.recorded = recorded
    ctx.now = datetime.fromisoformat(MET_RECORDED)
    ctx.search = DemoNews(r.lang)
    ctx.home = home if not args.get("place") else None
    try:
        text, error = get_brief(args, ctx), None
    except (guard.ToolError, guard.Blocked) as e:
        text, error = f"Error: {e}", str(e)
    info = dict(ctx.step_info or {}) | {"auto": True}
    w = info.get("widget")
    if isinstance(w, dict):
        w["demo"] = {"recorded": MET_RECORDED[:10], "position": position}
        if forced:
            w["place"]["via"] = "demo"  # not the user's words: the demo's recorded town, said as such
    r.ctx.emit(step_event(index, "get_brief", args, "error" if error else "done",
                          error or r.t(f"{len(text)} caractères rendus au modèle", f"{len(text)} characters returned to "
                                       "the model"),
                          time.monotonic() - start, preview=" ".join(text.split())[:200], info=info))  # fmt: skip
    from types import SimpleNamespace

    step = SimpleNamespace(tool="get_brief", info=info, error=error)
    widgets = build_widgets([step], words, r.lang, ctx.now, r.ctx.secret or b"demo", geo_on=True)
    widgets = [x for x in widgets if x.get("type") == "brief"]
    if widgets:
        r.ctx.emit({"type": "widget", "index": index, "widgets": widgets})
    if error or not widgets:
        return r.finish(r.t("Je n'ai pas pu préparer le brief en mode démo. Réessayez : « Fais-moi mon brief du matin ».",
                            "I could not prepare the brief in demo mode. Try again: 'Give me my morning brief'."))  # fmt: skip
    answer, sources = _answer(widgets[0], r.lang, ctx.sources)
    r.finish(answer, sources=[{"n": i, "title": t, "url": u} for i, (u, t) in enumerate(sources, 1)], widgets=widgets)


def _answer(w: dict, lang: str, urls: list[str]) -> tuple[str, list[tuple[str, str]]]:
    """1 or 2 sentences from the card's fields, cited, then the demo note."""
    fr = lang != "en"
    titles = {"https://api.met.no/weatherapi/locationforecast/2.0/documentation": "MET Norway — Locationforecast",
              "https://calendrier.api.gouv.fr/jours-feries/": "calendrier.api.gouv.fr — jours fériés",
              "https://data.education.gouv.fr/explore/dataset/fr-en-calendrier-scolaire/":
                  "data.education.gouv.fr — calendrier scolaire",
              "https://data.ecb.europa.eu/data/datasets/EXR": "BCE — taux de référence" if fr else "ECB — reference rates"}  # fmt: skip
    n = {u: i for i, u in enumerate(urls, 1)}
    wx, c, p = w["weather"], w["calendar"], w["place"]
    out = []
    if wx.get("ok"):
        rain = wx.get("rain_mm") or 0
        cite = f" [{n[wx['source']['url']]}]" if wx["source"]["url"] in n else ""
        if fr:
            tip = " Prévoyez un parapluie." if rain >= 1 else ""
            out.append(f"Bonjour ! À {p['name']}, **{wx['label'].lower()}**, de {wx['min']} à {wx['max']} °C"
                       + (f" avec {str(rain).replace('.', ',')} mm de pluie prévus" if rain else ", sans pluie prévue")
                       + f"{cite}.{tip}")  # fmt: skip
        else:
            tip = " Take an umbrella." if rain >= 1 else ""
            out.append(
                f"Good morning! In {p['name']}, **{wx['label'].lower()}**, {wx['min']} to {wx['max']} °C"
                + (f" with {rain} mm of rain expected" if rain else ", no rain expected")
                + f"{cite}.{tip}"
            )
    if c.get("ok"):
        cite = f" [{n[c['source']['url']]}]" if c["source"]["url"] in n else ""
        nh = c.get("next_holiday")
        day = ("jour férié" if c.get("holiday") else "jour ouvré" if c["workday"] else "jour non ouvré") if fr else (
            "a public holiday" if c.get("holiday") else "a working day" if c["workday"] else "not a working day")  # fmt: skip
        if fr:
            out.append(f"C'est un {day}" + (f" ; prochain jour férié : {nh['name']}, dans {nh['in_days']} jours" if nh
                                              else "") + f"{cite}.")  # fmt: skip
        else:
            out.append(
                f"It is {day}"
                + (f"; next public holiday: {nh['name']}, in {nh['in_days']} days" if nh else "")
                + f"{cite}."
            )
    note = (f"\n\n*Démo : prévisions et calendriers enregistrés le {w['demo']['recorded'][8:10]}/"
            f"{w['demo']['recorded'][5:7]}/{w['demo']['recorded'][:4]} ; titres de presse de démonstration (fictifs)"
            + (" ; en démo, la position n'est pas utilisée : brief de Lyon" if w["demo"].get("position") else "")
            + ".*") if fr else (f"\n\n*Demo: forecasts and calendars recorded on {w['demo']['recorded']}; demo headlines"
                                 " (fictional)" + ("; in the demo the position is not used: Lyon's brief"
                                                   if w["demo"].get("position") else "") + ".*")  # fmt: skip
    return " ".join(out) + note, [(u, titles.get(u, u)) for u in urls]
