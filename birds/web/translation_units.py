"""Validate physical quantities without converting them. The spelling of an SI symbol matters (mW ≠ MW)."""

from __future__ import annotations

import re
from dataclasses import replace

# Accept natural translations. Use short symbols for repairs, and keep a correctly translated unit.
_NAMES = {
    "m": "meter metre mètre", "km": "kilometer kilometre kilomètre", "cm": "centimeter centimetre centimètre",
    "mm": "millimeter millimetre millimètre", "mi": "mile", "mg": "milligram milligramme", "g": "gram gramme",
    "µg": "microgram microgramme",
    "kg": "kilogram kilogramme kilo", "t": "tonne", "lb": "pound lb", "L": "liter litre", "mL": "milliliter millilitre",
    "W": "watt", "kW": "kilowatt", "MW": "megawatt mégawatt", "GW": "gigawatt", "TW": "terawatt térawatt",
}  # fmt: skip
_ALIAS = {name + s: unit for unit, names in _NAMES.items() for name in names.split() for s in ("", "s")}
_ALIAS.update({"l": "L", "ml": "mL", "μg": "µg", "tons": "ton"})
_PERIOD = {
    "s": "s", "second": "s", "seconde": "s", "h": "h", "hour": "h", "heure": "h",
    "day": "day", "jour": "day", "j": "day", "month": "month", "mois": "month", "year": "year", "an": "year", "année": "year",
    "annuel": "year", "annuels": "year", "annuelle": "year", "annuelles": "year", "chaque année": "year", "annually": "year",
}  # fmt: skip
_POWER = r"(?:k|M|G|T|m|µ|μ)?W(?:[ ·-]?h|c|p)?"
_POWER_WORD = r"(?i:(?:m[eé]ga|giga|kilo|t[eé]ra)?watts?(?:[ -]?(?:heure|hour)s?)?)"
_CARBON = r"(kg|g|t|tonnes?|kilogrammes?|kilograms?|grammes?|grams?)\s*(?:de |of |équivalent )?CO[2₂]e?"
_SYMBOL = (rf"{_CARBON}|{_POWER}|[°º](?:\s?(?i:celsius|fahrenheit|[cf]))?|[kcm]?m (?:carrés?|cubes?)|"
           r"[kcmM]?m[²³]?|mg|(?i:kgs?)|[μµ]g|g|Mt|t|m?[Ll]|"
           r"lb|mi|mph|ha|[kMG]?(?:Pa|Hz)")
_LENGTH = r"(?:kilo|centi|milli)?m(?:[eè]tre|eter)s?"
_NAME = (
    rf"(?i:{_POWER_WORD}|"
    rf"(?:square|cubic) {_LENGTH}|{_LENGTH} (?:carrés?|cubes?)|"
    r"(?:degrees?|degrés?)(?: (?:celsius|fahrenheit|centigrades?|[cf]))?|[kmgt]wh?[cp]?|metric tons?|ton|"
    + "|".join(sorted(_ALIAS, key=len, reverse=True)) + ")"
)
_ATOM = rf"(?:{_SYMBOL}|{_NAME})"
_PER = r"(?:\s*/\s*|\s+(?:per|par)\s+)"
_ANNUAL = r"(?:annuel(?:le)?s?|annually|chaque année)"
_COMPOUND = rf"{_ATOM}(?:{_PER}(?:{_ATOM}|{'|'.join(sorted(_PERIOD, key=len, reverse=True))}))?"
LABEL = rf"(?-i:{_COMPOUND})"
BARE_POWER = rf"(?<=[^\W\d_]|[–—,-])\s+(?=(?-i:{_POWER}|{_POWER_WORD}|[kcm]?m[²³]|(?:USD|EUR|GBP)/{_POWER})\b)"
_MEASURE = rf"(?P<unit>{_COMPOUND}(?:\s+{_ANNUAL})?)(?![\w'’])"
_SUFFIX = re.compile(rf"\s*{_MEASURE}")
_SCALED = re.compile(rf"\s*(?:de\s+)?{_MEASURE}")
PRICE_LABEL = rf"(?-i:{_PER}(?P<per>{_ATOM}))"
PRICE_UNIT = re.compile(rf"(?:{_PER}|\s+le\s+)(?P<per>{_ATOM})(?![\w'’])")
_RANGE = re.compile(r"\s*(?:to|à|[–—-])\s*", re.I)


def _symbol(part):
    word = part.lower()
    if carbon := re.fullmatch(_CARBON, part):
        suffix = "e" if part.endswith("e") or "équivalent" in part else ""
        return _symbol(carbon[1]) + "CO₂" + suffix
    if word.startswith(("°", "º")):
        return "°" + word[1:].strip()[:1].upper()
    if word in ("kg", "kgs"):
        return "kg"
    if re.fullmatch(_POWER, part):
        return re.sub(r"Wp$", "Wc", re.sub(r"[ ·-]", "", part))
    if word.startswith("metric ton"):
        return "t"
    if hours := re.fullmatch(r"(.+?)[ -]?(?:heure|hour)s?", word):
        return _ALIAS.get(hours[1], hours[1]) + "h"
    if word.startswith(("degree", "degré")):
        return "°" + (word.split()[-1][0].upper() if " " in word else "")
    if " " in word:
        base = re.sub(r"^(?:square|cubic) | (?:carrés?|cubes?)$", "", word)
        if base != word:
            return _ALIAS.get(base, base) + ("³" if "cub" in word else "²")
    return _ALIAS.get(word, part)


def canonical(unit):
    first, *rest = re.split(rf"{_PER}|\s+(?={_ANNUAL}$)", unit)
    if not rest:
        return _symbol(first)
    return _symbol(first) + "/" + _PERIOD.get(rest[0], _symbol(rest[0]))


def local_unit(original, language):
    if original in ("tonne", "tonnes") or ("CO" in original and "/" not in original and "équivalent" not in original):
        return original
    if language == "French" and original in ("liter", "liters"):
        return original.replace("liter", "litre")
    symbol = canonical(original)
    if language == "French":
        symbol = symbol.replace("/year", "/an").replace("/month", "/mois").replace("/day", "/jour")
    return symbol


def measurement(figure, text):
    """Complete a parsed number, including French 'millions de tonnes' and compound units."""
    if figure.kind not in ("quantity", "number"):
        return figure
    offset = figure.end - len(figure.unit)
    match = (_SCALED if figure.scale > 1 else _SUFFIX).match(text, offset)
    if not match:
        return figure
    return replace(figure, kind="measure", unit=match["unit"], raw=text[figure.start:match.end()], end=match.end())


def complete_range(first, last, text):
    """Allow both '12 to 20 kW' and '12 kW to 20 kW' without inserting text in a correct translation."""
    if (first.kind == "number" and first.scale == last.scale == 1 and last.kind == "measure"
            and _RANGE.fullmatch(text[first.end:last.start])):
        return replace(first, kind="measure", unit=last.unit, raw=first.raw + " " + last.unit)
    return first


def repaired(item, other, language):
    """Keep valid local decimal marks, translated unit names and spacing. Never convert quantities."""
    same_value = (item.value == other.value and item.scale == other.scale
                  and item.raw.startswith("+") == other.raw.startswith("+"))
    same_unit = other.unit and canonical(item.unit) == canonical(other.unit)
    typo = other.unit in ("Kg", "KG", "kgs", "°c", "°f")
    if same_value and same_unit and not typo and not (language == "French" and "billion" in other.raw.lower()):
        return other.raw
    chosen = other if same_value else item
    number = chosen.raw.removesuffix(chosen.unit).rstrip()
    if language and item.scale in (1e6, 1e9):
        if numeric := re.match(r"[+−–-]?\s*\d(?:[\d.,\s]*\d)?", number):
            scale = "million" if item.scale == 1e6 else "billion"
            if language == "French":
                scale = ("million" if item.scale == 1e6 else "milliard") + ("s" if abs(item.value) >= 2 else "") + " de"
            number = numeric[0] + " " + scale
    unit = other.unit if same_unit and not typo else local_unit(item.unit, language)
    return f"{number} {unit}"


def repair_end(item, other, text):
    """A bare C or F is only a temperature when the original explicitly says so."""
    if other.kind == "number" and canonical(item.unit) in ("°C", "°F"):
        if suffix := re.match(r"\s*[CF](?![\w'’])", text[other.end:]):
            return other.end + suffix.end()
    return other.end
