"""Current groundwater observations near a named French commune. No address or risk assessment."""

from __future__ import annotations

import re

from birds.harness.intents import Intent

VOCAB = re.compile(
    r"\b(?:niveaux?\s+(?:actuels?\s+)?(?:de la|des|de)\s+nappes?|nappes?\s+(?:phr[ée]atiques?|souterraines?|d'eau)|eaux?\s+souterraines?|"
    r"aquif[èe]res?|pi[ée]zom[èée]tr\w*|ground\s?water|water\s+table|aquifers?)\b", re.I
)
CUE = re.compile(
    r"\b(?:niveaux?|profondeur|cotes?|hauteur|mesures?|relev[ée]s?|pi[ée]zom[èée]tr\w*|"
    r"levels?|depth|deep|readings?|measurements?)\b", re.I
)
_EXCLUDE = re.compile(
    r"\b(?:de table|p[ée]trole|hydrocarbures?|qualit[ée]|pollu\w*|potable|nitrates?|robinet|puits|forage|rivi[èe]re|crue|risques?|"
    r"inond\w*|remont[ée]es?|alerte|pr[ée]visions?|demain|hier|depuis|entre|tendance|historique|"
    r"[ée]volution|graphique|comment|pourquoi|explique\w*|d[ée]finition|moyenne|(?:19|20)\d\d|"
    r"quality|drinking|tap|contamin\w*|wells?|risks?|flood\w*|forecast\w*|tomorrow|yesterday|"
    r"history|historical|trend|since|average|chart|explain|why|how\s+(?:is|do|to))\b", re.I
)


def _place(text: str) -> str:
    from birds.harness.water_intents import commune_in

    text = re.sub(r"\b(?:near|around|close to)\s+", "in ", text, flags=re.I)
    text = re.sub(r"\bd'(?=[A-ZÀ-Ý])", "de ", text)
    text = re.sub(r"\bau (?=[A-ZÀ-Ý])", "à Le ", text)
    text = re.sub(r"\baux (?=[A-ZÀ-Ý])", "à Les ", text)
    return commune_in(text, skip=lambda x: bool(VOCAB.search(x) or CUE.search(x)))


def veto(text: str) -> str:
    from birds.harness.risks_intents import abroad
    from birds.harness.tools.opendata.commune import looks_like_address
    from birds.harness.water_intents import WRITING

    t = " ".join((text or "").replace("’", "'").split())
    if not VOCAB.search(t) or not CUE.search(t):
        return "groundwater: no level or depth requested"
    if _EXCLUDE.search(t) or WRITING.search(t):
        return "groundwater: not a request for a recent measurement"
    if abroad(t) or looks_like_address(t) or re.search(r"\d", t):
        return "groundwater: French communes only"
    return ""


def groundwater(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join((text or "").replace("’", "'").split())
    if not t or len(t) > 240 or veto(t):
        return None
    place = _place(t)
    return Intent("groundwater_level", {"commune": place}, keep_web=False, mode="groundwater") if place else None


def grounded(args: dict, src: str) -> str:
    from birds.harness.opendata_route import _grounded, fold_eq
    from birds.harness.tools.opendata.groundwater import valid_name

    name = str(args.get("commune") or "")
    if valid_name(name) and (_grounded(name, src) or fold_eq(name, _place(src))):
        return ""
    return "French commune not in the user's words"
