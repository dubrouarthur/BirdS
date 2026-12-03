"""Excel function names, English (as stored in the file) ↔ French (as a French Excel shows them), and the functions
Excel stores with the ``_xlfn.`` prefix. Exported as JSON for the browser (``names_json``) so the formula bar and
the mini-sheet use the very same table."""

from __future__ import annotations

import json

EN_FR = {
    "SUM": "SOMME", "AVERAGE": "MOYENNE", "MIN": "MIN", "MAX": "MAX", "COUNT": "NB", "COUNTA": "NBVAL",
    "COUNTBLANK": "NB.VIDE", "PRODUCT": "PRODUIT", "SUMPRODUCT": "SOMMEPROD", "MEDIAN": "MEDIANE",
    "ROUND": "ARRONDI", "ROUNDUP": "ARRONDI.SUP", "ROUNDDOWN": "ARRONDI.INF", "INT": "ENT", "MOD": "MOD",
    "ABS": "ABS", "POWER": "PUISSANCE", "SQRT": "RACINE", "SUMIF": "SOMME.SI", "SUMIFS": "SOMME.SI.ENS",
    "COUNTIF": "NB.SI", "COUNTIFS": "NB.SI.ENS", "AVERAGEIF": "MOYENNE.SI", "AVERAGEIFS": "MOYENNE.SI.ENS",
    "MAXIFS": "MAX.SI.ENS", "MINIFS": "MIN.SI.ENS", "IF": "SI", "IFS": "SI.CONDITIONS", "IFERROR": "SIERREUR",
    "IFNA": "SI.NON.DISP", "AND": "ET", "OR": "OU", "NOT": "NON", "XOR": "OUX", "SWITCH": "SI.MULTIPLE",
    "ISBLANK": "ESTVIDE", "ISERROR": "ESTERREUR", "ISNA": "ESTNA", "ISNUMBER": "ESTNUM", "ISTEXT": "ESTTEXTE",
    "VLOOKUP": "RECHERCHEV", "HLOOKUP": "RECHERCHEH", "XLOOKUP": "RECHERCHEX", "INDEX": "INDEX", "MATCH": "EQUIV",
    "XMATCH": "EQUIVX", "CHOOSE": "CHOISIR", "LEFT": "GAUCHE", "RIGHT": "DROITE", "MID": "STXT", "LEN": "NBCAR",
    "TRIM": "SUPPRESPACE", "UPPER": "MAJUSCULE", "LOWER": "MINUSCULE", "PROPER": "NOMPROPRE", "CONCAT": "CONCAT",
    "CONCATENATE": "CONCATENER", "TEXTJOIN": "JOINDRE.TEXTE", "SUBSTITUTE": "SUBSTITUE", "REPLACE": "REMPLACER",
    "FIND": "TROUVE", "SEARCH": "CHERCHE", "VALUE": "CNUM", "TEXT": "TEXTE", "DATE": "DATE", "YEAR": "ANNEE",
    "MONTH": "MOIS", "DAY": "JOUR", "TODAY": "AUJOURDHUI", "NOW": "MAINTENANT", "EDATE": "MOIS.DECALER",
    "EOMONTH": "FIN.MOIS", "DATEDIF": "DATEDIF", "WEEKDAY": "JOURSEM", "WEEKNUM": "NO.SEMAINE",
    "NETWORKDAYS": "NB.JOURS.OUVRES", "WORKDAY": "SERIE.JOUR.OUVRE", "RANK.EQ": "EQUATION.RANG", "RANK": "RANG",
    "LARGE": "GRANDE.VALEUR", "SMALL": "PETITE.VALEUR", "NA": "NA", "TRUE": "VRAI", "FALSE": "FAUX",
    "SUBTOTAL": "SOUS.TOTAL", "ISERR": "ESTERR", "ISLOGICAL": "ESTLOGIQUE", "N": "N", "EXACT": "EXACT",
    "REPT": "REPT", "CEILING": "PLAFOND", "FLOOR": "PLANCHER", "SIGN": "SIGNE", "AVERAGEA": "AVERAGEA",
    "COUNTUNIQUE": "COUNTUNIQUE", "ROWS": "LIGNES", "COLUMNS": "COLONNES", "ROW": "LIGNE", "COLUMN": "COLONNE",
    "TRUNC": "TRONQUE", "STDEV": "ECARTYPE", "VAR": "VAR", "HOUR": "HEURE", "MINUTE": "MINUTE",
    "SECOND": "SECONDE", "DAYS": "JOURS", "FILTER": "FILTRE", "UNIQUE": "UNIQUE", "SORT": "TRIER",
    "OFFSET": "DECALER", "INDIRECT": "INDIRECT", "SEQUENCE": "SEQUENCE", "LET": "LET", "LAMBDA": "LAMBDA",
}  # fmt: skip
FR_EN = {v: k for k, v in EN_FR.items()}
FR_EN["ANNÉE"] = "YEAR"
FR_EN["MÉDIANE"] = "MEDIAN"

# stored as « _xlfn.NAME( » in the file (functions newer than Excel 2007)
XLFN = frozenset({"XLOOKUP", "XMATCH", "IFS", "MAXIFS", "MINIFS", "CONCAT", "TEXTJOIN", "SWITCH", "IFNA", "XOR",
                  "RANK.EQ", "DAYS", "FILTER", "UNIQUE", "SORT", "SEQUENCE", "LET", "LAMBDA"})  # fmt: skip
# dynamic-array functions: never written by Bird in v1 (they need the file's « cm » metadata)
DYNAMIC = frozenset({"FILTER", "UNIQUE", "SORT", "SEQUENCE", "LET", "LAMBDA"})


def fr_name(en: str) -> str:
    return EN_FR.get(en.upper(), en.upper())


def en_name(name: str) -> str:
    n = name.upper()
    if n.startswith("_XLFN."):
        n = n[6:]
    if n.startswith("_XLWS."):
        n = n[6:]
    return FR_EN.get(n, n)


def names_json() -> str:
    """The table for the browser (« workbook-core.js »): {"en_fr": {...}}."""
    return json.dumps({"en_fr": EN_FR}, ensure_ascii=False, sort_keys=True)


__all__ = ["DYNAMIC", "EN_FR", "FR_EN", "XLFN", "en_name", "fr_name", "names_json"]
