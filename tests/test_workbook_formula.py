"""The workbook module's formula engine (birds/harness/workbook/formula.py, functions.py): a conformance table of
functions × edge cases (errors, blanks, text numbers, dates, criteria, lookups, structured references, cross-sheet
references, cycles), the French ↔ English forms, R1C1 patterns and translation."""

import datetime as dt
import math

import pytest

from birds.harness.workbook import formula as F
from birds.harness.workbook import values as V
from birds.harness.workbook.model import Book, SheetData
from birds.harness.workbook.numfmt import render, to_serial
from birds.harness.workbook.refs import parse_cell


def make_book(sheets: dict, names=None, tables=None) -> Book:
    out = []
    for name, cells in sheets.items():
        s = SheetData(name)
        for ref, v in cells.items():
            r, c = parse_cell(ref)
            s.cells[(r, c)] = v
            s.max_row, s.max_col = max(s.max_row, r), max(s.max_col, c)
        out.append(s)
    return Book("t.xlsx", "xlsx", out, names or {}, tables or {})


DATA = {
    "A1": 10, "A2": 20, "A3": "30", "A4": None, "A5": True, "A6": "x",
    "B1": "Nord", "B2": "Sud", "B3": "Nord", "B4": "Est", "B5": "nord",
    "C1": 1.5, "C2": 2.5, "C3": 3, "C4": 4, "C5": 5,
    "D1": dt.datetime(2025, 1, 31), "D2": dt.datetime(2025, 3, 15), "D3": dt.datetime(2024, 12, 25),
    "E1": "  deux  espaces ", "E2": "Jean Dupont", "E3": 0, "E4": "=1/0", "E5": "=NA()",
    "G1": "Alpha", "G2": "Beta", "G3": "Gamma", "H1": 12, "H2": 30, "H3": 42,
    "J1": 1, "J2": 3, "J3": 5, "J4": 7,
}  # fmt: skip
OTHER = {"A1": "Taux", "B1": 0.2, "A2": "Alpha", "B2": 12}
BOOK = make_book({"S": DATA, "Mes ventes": OTHER}, names={"Taux": "'Mes ventes'!$B$1", "Seuil": "15"},
                 tables={"TPrix": {"sheet": "S", "area": (1, 7, 3, 8), "columns": ["Produit", "Tarif"],
                                   "header": False, "totals": False, "ref": "G1:H3", "style": ""}})  # fmt: skip


def ev(formula: str, at=("S", 20, 20)):
    return F.Engine(BOOK, today=dt.date(2026, 12, 3)).formula(formula, *at)


CASES = [
    # arithmetic, precedence, coercion
    ("=1+2*3", 7), ("=(1+2)*3", 9), ("=-2^2", 4), ("=2^3^2", 64), ("=10/4", 2.5), ("=50%", 0.5), ("=A1+A3", 40),
    ("=A1+A4", 10), ("=A1+A5", 11), ("=A1+A6", "#VALUE!"), ("=1/0", "#DIV/0!"), ("=E4+1", "#DIV/0!"),
    ("=\"a\"&\"b\"", "ab"), ("=A1&\"€\"", "10€"), ("=1=1", True), ("=\"a\"=\"A\"", True), ("=2<\"a\"", True),
    ("=TRUE>1", True), ("=A4=0", True), ("=A4=\"\"", True), ("=3*\"2\"", 6), ("=\"1,5\"*2", 3),
    # aggregates
    ("=SUM(A1:A6)", 30), ("=SUM(A1,A3)", 10), ("=SUM(A1:A6,\"5\")", 35), ("=SUM(E4,1)", "#DIV/0!"),
    ("=AVERAGE(C1:C5)", 3.2), ("=AVERAGE(A4)", "#DIV/0!"), ("=MIN(C1:C5)", 1.5), ("=MAX(C1:C5)", 5),
    ("=MIN(A4)", 0), ("=COUNT(A1:A6)", 2), ("=COUNTA(A1:A6)", 5), ("=COUNTBLANK(A1:A6)", 1),
    ("=PRODUCT(C1:C2)", 3.75), ("=SUMPRODUCT(C1:C3,J1:J3)", 24), ("=SUMPRODUCT((B1:B5=\"Nord\")*C1:C5)", 9.5),
    ("=MEDIAN(C1:C5)", 3), ("=MEDIAN(J1:J4)", 4), ("=ROUND(2.345,2)", 2.35), ("=ROUND(-2.5,0)", -3),
    ("=ROUND(1234.5,-2)", 1200), ("=ROUNDUP(2.341,2)", 2.35), ("=ROUNDDOWN(2.349,2)", 2.34), ("=INT(-2.5)", -3),
    ("=MOD(10,3)", 1), ("=MOD(-10,3)", 2), ("=MOD(1,0)", "#DIV/0!"), ("=ABS(-4)", 4), ("=POWER(2,10)", 1024),
    ("=SQRT(16)", 4), ("=SQRT(-1)", "#NUM!"), ("=TRUNC(2.99)", 2),
    # conditional aggregates
    ("=SUMIF(B1:B5,\"Nord\",C1:C5)", 9.5), ("=SUMIF(C1:C5,\">2\")", 14.5), ("=SUMIF(B1:B5,\"N*\",C1:C5)", 9.5),
    ("=SUMIF(B1:B5,\"<>Nord\",C1:C5)", 6.5), ("=COUNTIF(B1:B5,\"nord\")", 3), ("=COUNTIF(C1:C5,\">=3\")", 3),
    ("=COUNTIF(A1:A6,\"\")", 1), ("=COUNTIF(A1:A6,30)", 1), ("=COUNTIFS(B1:B5,\"Nord\",C1:C5,\">2\")", 2),
    ("=SUMIFS(C1:C5,B1:B5,\"Nord\",C1:C5,\"<3\")", 1.5), ("=AVERAGEIF(B1:B5,\"Nord\",C1:C5)", 9.5 / 3),
    ("=AVERAGEIFS(C1:C5,B1:B5,\"Est\")", 4), ("=AVERAGEIFS(C1:C5,B1:B5,\"Ouest\")", "#DIV/0!"),
    ("=MAXIFS(C1:C5,B1:B5,\"Nord\")", 5), ("=MINIFS(C1:C5,B1:B5,\"Nord\")", 1.5),
    ("=SUMIFS(C1:C5,B1:B3,\"Nord\")", "#VALUE!"), ("=COUNTIF(B1:B5,\"?ud\")", 1),
    # logic
    ("=IF(A1>5,\"oui\",\"non\")", "oui"), ("=IF(A1>50,\"oui\")", False), ("=IF(A1>5,,1)", 0),
    ("=IF(E4,1,2)", "#DIV/0!"), ("=IF(1,1,1/0)", 1), ("=IFERROR(1/0,\"-\")", "-"), ("=IFERROR(5,0)", 5),
    ("=IFNA(E5,\"absent\")", "absent"), ("=IFNA(E4,0)", "#DIV/0!"), ("=IFS(A1>20,1,A1>5,2)", 2),
    ("=IFS(A1>20,1)", "#N/A"), ("=AND(1,TRUE)", True), ("=AND(1,0)", False), ("=OR(0,0,1)", True),
    ("=AND(A1:A2)", True), ("=XOR(1,1)", False), ("=NOT(0)", True), ("=SWITCH(2,1,\"a\",2,\"b\",\"z\")", "b"),
    ("=SWITCH(9,1,\"a\",\"z\")", "z"), ("=SWITCH(9,1,\"a\")", "#N/A"), ("=ISBLANK(A4)", True),
    ("=ISBLANK(A1)", False), ("=ISERROR(E4)", True), ("=ISNA(E5)", True), ("=ISNA(E4)", False),
    ("=ISNUMBER(A3)", False), ("=ISNUMBER(A1)", True), ("=ISTEXT(B1)", True), ("=ISNUMBER(D1)", True),
    # lookups
    ("=VLOOKUP(\"Beta\",G1:H3,2,FALSE)", 30), ("=VLOOKUP(\"beta\",G1:H3,2,0)", 30),
    ("=VLOOKUP(\"Delta\",G1:H3,2,FALSE)", "#N/A"), ("=VLOOKUP(\"Beta\",G1:H3,3,FALSE)", "#REF!"),
    ("=VLOOKUP(\"Beta\",G1:H3,0,FALSE)", "#VALUE!"), ("=VLOOKUP(\"B*\",G1:H3,2,FALSE)", 30),
    ("=VLOOKUP(4,J1:J4,1)", 3), ("=VLOOKUP(0,J1:J4,1)", "#N/A"), ("=VLOOKUP(99,J1:J4,1,TRUE)", 7),
    ("=HLOOKUP(\"Sud\",B1:B2,1,FALSE)", "#N/A"), ("=INDEX(H1:H3,2)", 30), ("=INDEX(G1:H3,3,2)", 42),
    ("=INDEX(G1:H3,4,1)", "#REF!"), ("=MATCH(\"Gamma\",G1:G3,0)", 3), ("=MATCH(6,J1:J4,1)", 3),
    ("=MATCH(6,J1:J4)", 3), ("=MATCH(\"zz\",G1:G3,0)", "#N/A"), ("=INDEX(H1:H3,MATCH(\"Beta\",G1:G3,0))", 30),
    ("=XLOOKUP(\"Gamma\",G1:G3,H1:H3)", 42), ("=XLOOKUP(\"Delta\",G1:G3,H1:H3,\"-\")", "-"),
    ("=XLOOKUP(\"Delta\",G1:G3,H1:H3)", "#N/A"), ("=XLOOKUP(4,J1:J4,J1:J4,,-1)", 3),
    ("=XLOOKUP(4,J1:J4,J1:J4,,1)", 5), ("=XMATCH(\"Beta\",G1:G3)", 2), ("=CHOOSE(2,\"a\",\"b\",\"c\")", "b"),
    ("=CHOOSE(5,\"a\")", "#VALUE!"), ("=ROWS(A1:B5)", 5), ("=COLUMNS(A1:C1)", 3), ("=ROW(C7)", 7),
    ("=COLUMN(C7)", 3),
    # text
    ("=LEFT(\"Bonjour\",3)", "Bon"), ("=LEFT(\"Bonjour\")", "B"), ("=RIGHT(\"Bonjour\",4)", "jour"),
    ("=MID(\"Bonjour\",4,2)", "jo"), ("=MID(\"abc\",0,1)", "#VALUE!"), ("=LEN(E1)", 16),
    ("=TRIM(E1)", "deux espaces"), ("=UPPER(\"été\")", "ÉTÉ"), ("=LOWER(\"ABC\")", "abc"),
    ("=PROPER(\"jean DUPONT\")", "Jean Dupont"), ("=CONCAT(B1:B2,\"!\")", "NordSud!"),
    ("=CONCATENATE(\"a\",1,TRUE)", "a1TRUE"), ("=TEXTJOIN(\", \",TRUE,B1:B4,A4)", "Nord, Sud, Nord, Est"),
    ("=SUBSTITUTE(\"a-b-c\",\"-\",\"+\")", "a+b+c"), ("=SUBSTITUTE(\"a-b-c\",\"-\",\"+\",2)", "a-b+c"),
    ("=REPLACE(\"abcdef\",2,3,\"X\")", "aXef"), ("=FIND(\"o\",\"Bonjour\")", 2), ("=FIND(\"O\",\"Bonjour\")", "#VALUE!"),
    ("=SEARCH(\"O\",\"Bonjour\")", 2), ("=SEARCH(\"j*r\",\"Bonjour\")", 4), ("=VALUE(\"12,5\")", 12.5),
    ("=VALUE(\"abc\")", "#VALUE!"), ("=TEXT(1234.5,\"#,##0.00\")", "1,234.50"), ("=TEXT(0.256,\"0.0%\")", "25.6%"),
    ("=TEXT(D1,\"dd/mm/yyyy\")", "31/01/2025"), ("=TEXT(D1,\"yyyy-mm\")", "2025-01"), ("=EXACT(\"a\",\"A\")", False),
    ("=REPT(\"ab\",3)", "ababab"), ("=LEN(A1)", 2),
    # dates
    ("=DATE(2025,1,31)", to_serial(dt.date(2025, 1, 31))), ("=DATE(2025,13,1)", to_serial(dt.date(2026, 1, 1))),
    ("=DATE(2025,3,0)", to_serial(dt.date(2025, 2, 28))), ("=YEAR(D1)", 2025), ("=MONTH(D2)", 3), ("=DAY(D3)", 25),
    ("=YEAR(\"15/03/2025\")", 2025), ("=TODAY()", to_serial(dt.date(2026, 12, 3))),
    ("=EDATE(D1,1)", to_serial(dt.date(2025, 2, 28))), ("=EOMONTH(D2,0)", to_serial(dt.date(2025, 3, 31))),
    ("=EOMONTH(D2,-1)", to_serial(dt.date(2025, 2, 28))), ("=DATEDIF(D3,D2,\"m\")", 2),
    ("=DATEDIF(D3,D2,\"d\")", 80), ("=DATEDIF(D3,D2,\"y\")", 0), ("=DATEDIF(D2,D3,\"d\")", "#NUM!"),
    ("=WEEKDAY(D1)", 6), ("=WEEKDAY(D1,2)", 5), ("=WEEKNUM(D1,21)", 5), ("=NETWORKDAYS(D3,D1)", 28),
    ("=WORKDAY(D1,1)", to_serial(dt.date(2025, 2, 3))), ("=D2-D1", 43), ("=DAYS(D2,D1)", 43),
    # ranking
    ("=RANK.EQ(3,C1:C5)", 3), ("=RANK(3,C1:C5,1)", 3), ("=RANK.EQ(9,C1:C5)", "#N/A"), ("=LARGE(C1:C5,2)", 4),
    ("=SMALL(C1:C5,1)", 1.5), ("=LARGE(C1:C5,9)", "#NUM!"),
    # names, structured references, cross-sheet, whole columns, errors
    ("=Taux*100", 20), ("=Seuil+1", 16), ("='Mes ventes'!B2*2", 24), ("=SUM(TPrix[Tarif])", 84),
    ("=VLOOKUP(\"Alpha\",TPrix,2,FALSE)", 12), ("=SUM(J:J)", 16), ("=SUM(1:1)", 45712.5), ("=Inconnu+1", "#NAME?"),
    ("=Nope!A1", "#REF!"), ("=#REF!+1", "#REF!"), ("=SUM(TPrix[Absent])", "#REF!"), ("=NA()", "#N/A"),
    ("={1,2;3,4}", 1), ("=SUM({1,2;3,4})", 10), ("=SUBTOTAL(9,C1:C3)", 7),
]  # fmt: skip


@pytest.mark.parametrize("formula,want", CASES, ids=[c[0] for c in CASES])
def test_conformance(formula, want):
    got = ev(formula)
    if isinstance(want, str) and want.startswith("#"):
        assert isinstance(got, V.XLError) and got.code == want, (formula, got)
    elif isinstance(want, bool):
        assert got is want, (formula, got)
    elif isinstance(want, int | float):
        assert isinstance(got, float) and math.isclose(got, want, rel_tol=1e-9, abs_tol=1e-9), (formula, got)
    else:
        assert got == want, (formula, got)


def test_conformance_table_size():
    assert len(CASES) >= 200


def test_unsupported_function_is_labelled_never_guessed():
    b = make_book({"S": {"A1": 5, "A2": "=OFFSET(A1,0,0)", "A3": "=A2+1"}})
    b.cache = {("S", 2, 1): 5}
    eng = b.engine
    assert eng.value("S", 3, 1) == 6  # the cached value of the unsupported cell stands in
    assert eng.unchecked == {("S", 2, 1): "OFFSET"}
    assert F.unsupported_in("=OFFSET(A1,0,0)+SUM(A1)") == {"OFFSET"}


def test_cycle_is_an_error_not_a_hang():
    b = make_book({"S": {"A1": "=A2+1", "A2": "=A1+1", "A3": "=A3"}})
    assert b.value("S", 3, 1) == V.CYCLE
    assert isinstance(b.value("S", 1, 1), V.XLError)


def test_long_running_total_does_not_overflow_the_stack():
    cells = {"A1": 1}
    for r in range(2, 5001):
        cells[f"A{r}"] = f"=A{r - 1}+1"
    b = make_book({"S": cells})
    b.compute_all()
    assert b.value("S", 5000, 1) == 5000


def test_budget_bounds_the_evaluation():
    cells = {f"A{r}": f"=B{r}*2" for r in range(1, 300)}
    b = make_book({"S": cells})
    eng = F.Engine(b, max_cells=50)
    for r in range(1, 300):
        eng.value("S", r, 1)
    assert eng.exhausted and len(eng.unchecked) > 0


@pytest.mark.parametrize("en,fr", [
    ("=SUMIFS(C:C,B:B,\"Nord\")", "=SOMME.SI.ENS(C:C;B:B;\"Nord\")"),
    ("=IFERROR(VLOOKUP(A2,Prix!$A$2:$B$9,2,FALSE),\"\")", "=SIERREUR(RECHERCHEV(A2;Prix!$A$2:$B$9;2;FAUX);\"\")"),
    ("=ROUND(A1*1.5,2)", "=ARRONDI(A1*1,5;2)"),
    ("=_xlfn.XLOOKUP(A1,B:B,C:C)", "=RECHERCHEX(A1;B:B;C:C)"),
    ("=COUNTIF(A:A,\"a,b\")", "=NB.SI(A:A;\"a,b\")"),
    ("=TODAY()-EOMONTH(A1,0)", "=AUJOURDHUI()-FIN.MOIS(A1;0)"),
])  # fmt: skip
def test_french_display_and_back(en, fr):
    assert F.to_display(en, "fr") == fr
    stored = F.to_store(fr)
    assert F.to_display(stored, "fr") == fr
    assert F.to_display(en, "en") == en.replace("_xlfn.", "")


def test_store_adds_xlfn_prefixes_and_keeps_strings():
    assert F.to_store("=RECHERCHEX(A1;B:B;C:C)") == "=_xlfn.XLOOKUP(A1,B:B,C:C)"
    assert F.to_store("=SI.CONDITIONS(A1>1;\"un; deux\";VRAI;0)") == '=_xlfn.IFS(A1>1,"un; deux",TRUE,0)'
    assert F.to_store("=SUM(A1:A3)") == "=SUM(A1:A3)"
    assert F.to_store("=MAXIFS(A:A,B:B,\"x\")") == '=_xlfn.MAXIFS(A:A,B:B,"x")'
    assert F.to_store("='Mes ventes'!A1") == "='Mes ventes'!A1"


@pytest.mark.parametrize("stored", [
    "=9.12E+3", "=SUM(1.23E-4)", "=MAX(7.83E+4,4.2E-2)",
    "=TRUE", "=MAX(FALSE)", "=TRUE+FALSE", "=AND(TRUE)",
    "=MAX(1.25)", "=ABS(1.25)", "=SUM(1.25)", "=SUM(A12*1.25+B12*1.35)",
    "=SUM({1,2;3,4},A12)", "=IF(B12>0.25,MAX(B12*1.25),DATE(2026,12,31))",
    "=IF(B12>0.25,MAX(1.25,2.5),DATE(2026,12,31))", '=SUMIF(A:A,"prix; 1,5 €",B:B)',
])
def test_confirming_the_french_formula_bar_keeps_values_and_array_dimensions(stored):
    assert F.to_store(F.to_display(stored, "fr")) == stored


def test_r1c1_patterns_and_translation():
    assert F.r1c1("=C9*D9", 9, 5) == "=RC[-2]*RC[-1]"
    assert F.r1c1("=C9*D8", 9, 5) == "=RC[-2]*R[-1]C[-1]"
    assert F.r1c1("=VLOOKUP(B4,Prix!$A$2:$B$3,2,FALSE)", 4, 6) == "=VLOOKUP(RC[-4],Prix!R2C1:R3C2,2,FALSE)"
    assert F.translate("=C4*D4", "E4", "E9") == "=C9*D9"
    assert F.translate("=$C$4*D4", "E4", "F5") == "=$C$4*E5"
    assert F.absolute("=F4*Prix!E2") == "=$F$4*Prix!$E$2"


def test_parse_errors_are_formula_errors():
    for bad in ("=SUM(", "=1+", "=)"):
        with pytest.raises(F.FormulaError):
            F.parse(bad)


@pytest.mark.parametrize("value,fmt,lang,want", [
    (1204.5, '#,##0.00 "€"', "fr", "1 204,50 €"), (1204.5, '#,##0.00 "€"', "en", "1,204.50 €"),
    (0.256, "0.0%", "fr", "25,6%"), (0.5, "0%", "en", "50%"), (-3.5, "#,##0.00", "fr", "-3,50"),
    (-3.5, "#,##0.00;(#,##0.00)", "en", "(3.50)"), (45678, "dd/mm/yyyy", "fr", "21/01/2025"),
    (45678, "mmm yyyy", "fr", "janv. 2025"), (45678, "mmmm yyyy", "en", "January 2025"),
    (dt.datetime(2025, 3, 15), "General", "fr", "15/03/2025"), (1234567, "#,##0", "en", "1,234,567"),
    (3.14159, "General", "fr", "3,14159"), (True, "General", "fr", "VRAI"), (V.DIV0, "General", "fr", "#DIV/0!"),
    (V.NAME, "General", "fr", "#NOM?"), (None, "0.00", "fr", ""), (12, "0", "fr", "12"), (0.5, "General", "en", "0.5"),
    (1234.5, "[$€-40C] #,##0.00", "fr", "€ 1 234,50"), (1500, "#,##0,\"k\"", "en", "2k"),
])  # fmt: skip
def test_number_formats(value, fmt, lang, want):
    assert render(value, fmt, lang) == want


# Formulas recalculated by another engine (tests/fixtures/data/formules_lo.xlsx: the cases above, written in a
# workbook and recalculated by LibreOffice). Where LibreOffice departs from Excel's documented behaviour, Bird follows
# Excel; each such case is listed with its reason (never silently skipped).
LO_DIVERGES = {
    "=TRUE()>1": "Excel orders booleans after numbers (TRUE > 1); LibreOffice compares TRUE as 1",
    "=SUM(A1:A6)": "Excel's SUM skips a TRUE stored in a cell; LibreOffice counts it as 1",
    "=COUNT(A1:A6)": "same: COUNT skips logical values in references (Excel)",
    '=SUM(A1:A6,"5")': "Excel counts a number typed as text directly in the arguments",
    '=CONCATENATE("a",1,TRUE())': "Excel writes TRUE, LibreOffice 1",
    "=SQRT(-1)": "Excel: #NUM!",
    "=LARGE(C1:C5,9)": "Excel: #NUM!",
    '=DATEDIF(D2,D3,"d")': "Excel: #NUM! when the start is after the end",
    '=VLOOKUP("Beta",G1:H3,3,FALSE())': "Excel: #REF! when the column index exceeds the table",
    "=COUNTIF(A1:A6,30)": "Excel's criteria match a number stored as text",
    '="1,5"*2': "locale: a French Excel reads « 1,5 » (Bird accepts both decimal marks)",
    '=VALUE("12,5")': "locale, as above",
    '=YEAR("15/03/2025")': "locale: a French Excel reads dd/mm/yyyy",
    "=_xlfn.": "the LibreOffice of the test machine predates XLOOKUP / XMATCH",
}


def test_engine_agrees_with_cached_values_of_another_engine():
    from pathlib import Path

    from birds.harness.workbook.model import open_book

    b = open_book(Path(__file__).parent / "fixtures" / "data" / "formules_lo.xlsx")
    checked, diverged = 0, []
    for (r, c), raw in sorted(b.sheet("S").cells.items()):
        if c != 26:
            continue
        want, got = b.cache.get(("S", r, c)), b.value("S", r, c)
        if hasattr(want, "total_seconds"):  # a date difference cached as a duration
            want = want.total_seconds() / 86400
        if hasattr(want, "year"):
            want = to_serial(want)
        g = got.code if isinstance(got, V.XLError) else got
        same = (isinstance(g, float) and isinstance(want, int | float) and not isinstance(want, bool)
                and math.isclose(g, want, rel_tol=1e-9, abs_tol=1e-9)) or g == want  # fmt: skip
        if same:
            checked += 1
        elif any(raw.lower().startswith(k.lower()) for k in LO_DIVERGES):
            diverged.append(raw)
        else:
            raise AssertionError(f"{raw}: Bird {g!r}, LibreOffice {want!r}")
    assert checked >= 160 and len(diverged) <= 25
