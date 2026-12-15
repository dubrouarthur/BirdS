"""Render a validated KPI snapshot as native, editable 16:9 slides. No original file is attached."""
from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from math import ceil, floor

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (
    XL_CHART_TYPE,
    XL_LABEL_POSITION,
    XL_LEGEND_POSITION,
    XL_MARKER_STYLE,
    XL_TICK_LABEL_POSITION,
)
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt
from xlsxwriter import Workbook

from birds.canvas.birddeck import text_width

W, H, M = 40 / 3, 7.5, 0.55
PAPER, PINE, TEAL, SUN, MINT, MUTED = "FBFAF4", "12483E", "17806D", "F8CE71", "C6E8DC", "435F59"
_INVALID = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")


def _clean(value):
    return " ".join(_INVALID.sub(" ", str(value)).split())


def _fit(text, width, pt, bold=False, floor=11):
    """Prefer shrinking over shortening. Full source labels also go in the notes."""
    width *= 0.95
    measured = text_width(text, pt, bold)
    if measured <= width:
        return text, pt
    pt = max(floor, int(pt * width / measured))
    if text_width(text, pt, bold) <= width:
        return text, pt
    lo, hi = 0, len(text)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if text_width(text[:mid] + "…", pt, bold) < width:
            lo = mid
        else:
            hi = mid
    return text[:lo].rstrip() + "…", pt


class _Data(CategoryChartData):
    @property
    def xlsx_blob(self):
        # Preserve Sheet1 references. Never allow user text to become an XLSX formula,
        # array formula or external hyperlink through automatic type detection.
        buffer = BytesIO()
        with Workbook(buffer, {"in_memory": True}) as book:
            sheet = book.add_worksheet("Sheet1")
            sheet.set_column(0, len(self), 24)
            year = book.add_format({"num_format": "yyyy"})
            for row, category in enumerate(self.categories, 1):
                if isinstance(category.label, date):
                    sheet.write_datetime(row, 0, category.label, year)
                else:
                    sheet.write_string(row, 0, category.label)
            for col, series in enumerate(self, 1):
                sheet.write_string(0, col, series.name)
                for row, value in enumerate(series.values, 1):
                    sheet.write_number(row, col, value)
        return buffer.getvalue()


def _line(frame, text, width, size, color, *, bold=False, right=False):
    frame.word_wrap = False
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    text, pt = _fit(text, width, size, bold)
    frame.text = text
    p = frame.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT if right else PP_ALIGN.LEFT
    p.space_before = p.space_after = Pt(0)
    p.font.name, p.font.size, p.font.bold = "Arial", Pt(pt), bold
    p.font.color.rgb = RGBColor.from_string(color)


def _text(slide, x, y, width, height, text, *args, **kwargs):
    frame = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height)).text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
    _line(frame, text, width, *args, **kwargs)


def _rect(slide, x, y, w, h, color):
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = RGBColor.from_string(color)
    box.line.fill.background()
    box.shadow.inherit = False
    # Impress also reads the theme effect even with an empty effect list.
    for effect in box._element.xpath("./p:style/a:effectRef"):
        effect.set("idx", "0")


def _column_scale(chart, series, locale):
    """Keep lengths proportional across all series, leaving nonzero bounds editable and automatic."""
    values = [v for _, points in series for v in points]
    axis = chart.value_axis
    axis.crosses_at = 0
    if min(values) >= 0:
        axis.minimum_scale = 0
        if max(values) == 0:
            axis.maximum_scale = 1
    elif max(values) <= 0:
        axis.maximum_scale = 0

    # Show exact values only where there is room between adjacent columns.
    plot = chart.plots[0]
    digits = max(0, *(-Decimal(str(v)).normalize().as_tuple().exponent for v in values))
    available = 10 / (len(series[0][1]) * (len(series) + plot.gap_width / 100))
    if digits > 4 or any(text_width(f"{v:,.{digits}f}", 12, True) > available for v in values):
        return
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.show_value = True
    labels.position = XL_LABEL_POSITION.OUTSIDE_END
    labels.number_format = locale + "#,##0" + ("." + "0" * digits if digits else "")
    labels.font.size, labels.font.bold = Pt(12), True
    labels.font.color.rgb = RGBColor.from_string(PINE)


def _plot(slide, labels, series, *, trend=False, en=False):
    data = _Data()
    data.categories = labels
    if trend and all(re.fullmatch(r"(?:19|20)\d{2}", label) for label in labels):
        years = [int(label) for label in labels]
        # Preserve elapsed time if the source skipped years, without inventing observations.
        if years[-1] - years[0] != len(years) - 1:
            data.categories = [date(y, 1, 1) for y in years]
            data.categories.number_format = "yyyy"
    for name, values in series:
        data.add_series(name, values)
    kind = XL_CHART_TYPE.LINE_MARKERS if trend else XL_CHART_TYPE.COLUMN_CLUSTERED
    area = (4.24, 1.58, W - 4.24 - M, 5.18) if trend else (M - .1, 2.96, W - 2 * M + .2, 4.12)
    chart = slide.shapes.add_chart(kind, *map(Inches, area), data).chart
    # Office locale codes keep numeric chart labels consistent with the slide text.
    locale = "" if trend else ("[$-409]" if en else "[$-40C]")
    chart.has_title = False
    chart.font.name = "Arial"
    chart.font.size = Pt(12)
    chart.font.color.rgb = RGBColor.from_string(MUTED)
    chart.has_legend = len(series) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.TOP
        chart.legend.include_in_layout = False
    if trend:
        line = chart.series[0]
        line.smooth = False
        line.format.line.width = Pt(3)
        line.format.line.color.rgb = RGBColor.from_string(TEAL)
        for point, color, size in ((line, PAPER, 7), (line.points[len(labels) - 1], SUN, 11)):
            marker = point.marker
            marker.style, marker.size = XL_MARKER_STYLE.CIRCLE, size
            marker.format.fill.solid()
            marker.format.fill.fore_color.rgb = RGBColor.from_string(color)
            marker.format.line.width = Pt(1.75)
            marker.format.line.color.rgb = RGBColor.from_string(TEAL)
        cat = chart.category_axis._element
        if data.categories.are_dates:
            cat.xpath("c:baseTimeUnit")[0].set("val", "years")
            chart.category_axis.tick_labels.number_format = "yyyy"
        elif len(labels) > 15:
            skip = OxmlElement("c:tickLblSkip")
            skip.set("val", "2")
            cat.insert_element_before(skip, "c:tickMarkSkip", "c:noMultiLvlLbl", "c:extLst")
    else:
        chart.plots[0].gap_width = 85 if len(labels) >= 4 else 200
        _column_scale(chart, series, locale)
        for item, color in zip(chart.series, (TEAL, "D6993A"), strict=False):
            item.invert_if_negative = False
            item.format.fill.solid()
            item.format.fill.fore_color.rgb = RGBColor.from_string(color)
            item.format.line.fill.background()
    chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    chart.category_axis.format.line.color.rgb = RGBColor.from_string("BFD4CB")
    axis = chart.value_axis
    axis.has_major_gridlines = True
    axis.major_gridlines.format.line.color.rgb = RGBColor.from_string("DCE5DF")
    peak = max(abs(v) for _, values in series for v in values)
    fmt = "0.0E+00" if peak >= 10**9 or 0 < peak < 0.1 else "#,##0" if peak >= 100 else "0.00"
    if trend:
        values = series[0][1]
        span = max(values) - min(values)
        if span and peak < 1e9:
            # Choose whole, legible ticks around the observed range.
            scale = 10 ** Decimal(str(span / 7)).adjusted()
            step = next(k * scale for k in (1, 2, 5, 10) if k * scale >= span / 7)
            axis.minimum_scale = floor((min(values) - span * .06) / step) * step
            axis.maximum_scale = ceil((max(values) + span * .06) / step) * step
            axis.major_unit = step
            digits = max(0, -Decimal(str(step)).adjusted())
            fmt = "#,##0" + ("." + "0" * digits if digits else "")
    axis.tick_labels.number_format = locale + fmt
    axis.tick_labels.number_format_is_linked = False


def _chunks(count):
    """Split detail pages evenly. Preserve the same order and the eight-row maximum."""
    pages = ceil(count / 8)
    size, extra = divmod(count, pages)
    start = 0
    for page in range(pages):
        end = start + size + int(page < extra)
        yield start, end
        start = end


def _table(slide, rows, *, top=1.56, widths=None):
    n = len(rows)
    width = W - 2 * M
    table = slide.shapes.add_table(n, len(rows[0]), Inches(M), Inches(top),
                                   Inches(width), Inches(min(5.38, H - M - top, 0.72 * n))).table
    table.first_row, table.horz_banding = False, False
    number_width = min(2.25, (width - 3.5) / (len(rows[0]) - 1))
    if widths is None:
        widths = [width - (len(rows[0]) - 1) * number_width] + [number_width] * (len(rows[0]) - 1)
    for col, cell_width in enumerate(widths):
        table.columns[col].width = Inches(cell_width)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor.from_string(PINE if not r else "E7F1EB" if r % 2 else "F5F5EF")
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = cell.margin_right = Inches(.11)
            cell.margin_top = cell.margin_bottom = 0
            _line(cell.text_frame, value, table.columns[c].width.inches - .22, 13 if not r else 14,
                  PAPER if not r else PINE, bold=not r or c == 1, right=bool(c))


def _range_note(slide, items, labels, value, number, percent, en):
    """Highlight one verifiable spread below a short table. No ranking of tied groups."""
    amounts = [Decimal(str(item["value"])) for item in items]
    low, high = min(amounts), max(amounts)
    span = high - low
    if not span:
        text = "All groups have the same value." if en else "Tous les groupes affichent la même valeur."
    else:
        first, last = labels[amounts.index(high)], labels[amounts.index(low)]
        rate = f" (+{percent(span, low)})" if low > 0 else ""
        text = (f"“{first}” exceeds “{last}” by {number(span)}{rate}." if en else
                f"« {first} » dépasse « {last} » de {number(span)}{rate}.")
        if amounts.count(high) > 1 or amounts.count(low) > 1 or text_width(text, 17, True) > W - 2 * M - 1:
            text = (f"The gap between the highest and lowest values is {number(span)}." if en else
                    f"L’écart entre le maximum et le minimum est de {number(span)}.")
    y = (1.56 + .72 * (len(items) + 1) + H - 1.15) / 2
    _rect(slide, M, y, .06, 1.15, TEAL)
    _text(slide, M + .28, y, W - 2 * M - .28, .36, value, 15, MUTED)
    _text(slide, M + .28, y + .42, W - 2 * M - .28, .69, text, 24, PINE, bold=True)


def _metrics(slide, metrics):
    for i, (name, amount, sub) in enumerate(metrics):
        x = M + i * (4.18 if len(metrics) == 3 else 6.27)
        _text(slide, x, 1.23, 3.8, .32, name, 15, MINT)
        _text(slide, x, 1.55, 3.87, .70, amount, 37, SUN if i == 2 else "FFFFFF", bold=True)
        if sub:
            _text(slide, x, 2.30, 3.8, .29, sub, 12, MINT)


def _variances(data):
    """Only compare positive targets. Work per group, not per source row or summed ratios."""
    items = data["items"]
    # The last aggregate can conceal offsetting shortfalls and surpluses.
    if data.get("combined") or data["total_target"] is None or any(item["target"] <= 0 for item in items):
        return []
    return [(Decimal(str(item["value"])) - Decimal(str(item["target"])), item) for item in items]


def _review(slide, data, changes, number, percent, en):
    def signed(v):
        return ("+" if v > 0 else "") + number(v)

    def count(n):
        month = data["group"].casefold() in ("mois", "month")
        if en:
            noun = ("month" if month else "group") + ("s" if len(changes) != 1 else "")
            return f"{n} of {len(changes)} {noun}"
        noun = "mois" if month else "groupe" + ("s" if n != 1 else "")
        return f"{n} {noun} sur {len(changes)}"

    below = [(delta, row) for delta, row in changes if delta < 0]
    above = [(delta, row) for delta, row in changes if delta > 0]
    missing = -sum(d for d, _ in below)
    excess = sum(d for d, _ in above)
    net = Decimal(str(data["total"])) - Decimal(str(data["total_target"]))
    _metrics(slide, [
        ("Total shortfall" if en else "Manque cumulé", number(missing), count(len(below))),
        ("Total excess" if en else "Dépassements cumulés", number(excess), count(len(above))),
        ("Net variance" if en else "Écart net", signed(net),
         number(data["total"]) + " − " + number(data["total_target"])),
    ])
    if below:
        heading = "Largest shortfalls" if en else "Principaux écarts négatifs"
        share = "Share of shortfall" if en else "Part du manque"
    else:
        heading = "Largest amounts above target" if en else "Principaux écarts positifs"
        share = "Share of excess" if en else "Part de l’excédent"
    _text(slide, M, 3.04, W - 2 * M, .44, heading, 20, PINE, bold=True)
    rows = [[_clean(data[k]) for k in ("group", "value", "target")] + ["Variance" if en else "Écart", share]]
    # Ranking is stable on ties. The headline figures and denominators include *all* groups.
    ranked = sorted(below or above, key=lambda pair: abs(pair[0]), reverse=True)
    for delta, item in ranked[:5]:
        rows.append([_clean(item["label"]), number(item["value"]), number(item["target"]),
                     signed(delta), percent(abs(delta), missing if below else excess)])
    _table(slide, rows, top=3.74)


def _trend(new, labels, values, value, group, number, percent, en, sheet):
    """A level is observed at a point in time. Never sum the series or annualise changes."""
    def change(current, previous):
        current, previous = Decimal(str(current)), Decimal(str(previous))
        delta = current - previous
        sign = "+" if delta > 0 else ""
        return sign + number(delta, 8), sign + percent(delta, previous) if previous > 0 else "—"

    period = f"{labels[0]} – {labels[-1]}"
    slide = new(value)
    _rect(slide, M, 1.45, 3.43, 5.54, PINE)
    x, width = M + .3, 2.83
    _text(slide, x, 1.77, width, .32, period, 15, MINT, bold=True)
    _rect(slide, x, 2.35, width, .012, "518477")
    delta, rate = change(values[-1], values[0])
    entries = [
        (("Level in " if en else "Niveau en ") + labels[-1], number(values[-1], 8)),
        (("Change since " if en else "Écart depuis ") + labels[0], delta),
        ("Percentage change" if en else "Variation relative", rate) if values[0] > 0 else
        (("Level in " if en else "Niveau en ") + labels[0], number(values[0], 8)),
    ]
    for i, (label, amount) in enumerate(entries):
        y = 2.64 + 1.42 * i
        _text(slide, x, y, width, .3, label, 15, MINT)
        _text(slide, x, y + .33, width, .75, amount, 41 if i == 0 else 34, SUN if i == 0 else PAPER, bold=True)
    _plot(slide, labels, [(value, values)], trend=True)
    if sheet and not re.fullmatch(r"(sheet|feuil(?:le)?|tableau|table)\s*\d*", sheet, re.I):
        _text(slide, 4.42, 6.85, W - 4.42 - M, .30, sheet, 13, MUTED)

    for start, end in _chunks(len(values)):
        span = f"{labels[start]} – {labels[end - 1]}"
        slide = new(("Observations" if en else "Relevés") + "   ·   " + span)
        # Compare the first line to the last observation on the preceding page too.
        # Never describe an interval with missing years as a one-year change.
        changes = {i: abs(Decimal(str(values[i])) - Decimal(str(values[i - 1])))
                   for i in range(max(1, start), end)}
        strongest = max(changes, key=changes.get)
        if changes[strongest]:
            delta, rate = change(values[strongest], values[strongest - 1])
            caption = "Largest change" if en else "Écart le plus marqué"
            if list(changes.values()).count(changes[strongest]) > 1:
                caption += " (tie)" if en else " (ex æquo)"
            interval = f"{labels[strongest - 1]} → {labels[strongest]}"
            _text(slide, M, 1.31, 5.3, .56, caption, 19, MUTED)
            _text(slide, M + 5.4, 1.31, 2.9, .56, interval, 19, PINE, bold=True)
            _text(slide, W - M - 3.8, 1.27, 3.8, .63, delta + (f"   ({rate})" if rate != "—" else ""),
                  23, TEAL, bold=True, right=True)
        else:
            _text(slide, M, 1.31, W - 2 * M, .56,
                  "No change between observations" if en else "Aucun écart entre les relevés", 19, MUTED)
        rows = [[group, value, "Change" if en else "Écart", "Percentage change" if en else "Variation relative"]]
        for i in range(start, end):
            diff = change(values[i], values[i - 1]) if i else ("—", "—")
            rows.append([labels[i], number(values[i], 8), *diff])
        _table(slide, rows, top=2.14, widths=(1.55, W - 2 * M - 6.85, 2.5, 2.8))
        _text(slide, M, 7.04, W - 2 * M, .3,
              "Changes are relative to the previous observation. Percentages require a positive starting value." if en else
              "Les écarts se lisent par rapport au relevé précédent. Le taux est calculé si la valeur de départ est positive.",
              12, MUTED)


def _comparison(new, data, labels, number, percent, en):
    """Totals cover all groups. The chart compares only groups observed in both files."""
    first, second = data["totals"]
    shared = data["shared"]
    items = data["items"]
    start, end = ("Baseline", "Comparison period") if en else ("Référence", "Période comparée")
    change = "Change" if en else "Écart"

    def signed(v):
        return ("+" if v > 0 else "") + number(v, 8)

    slide = new(_clean(data["value"]) + "   /   " + _clean(data["group"]), overview=True)
    _metrics(slide, [
        (start, number(first, 8), _clean(data["periods"][0])),
        (end, number(second, 8), _clean(data["periods"][1])),
        (("Total change" if en else "Écart total"), signed(second - first), percent(second - first, first)),
    ])
    ids = [f"{i:02}" for i in range(1, len(items) + 1)]
    indexed = any(text_width(label, 12) > 9.5 / shared for label in labels[:shared])
    _plot(slide, (ids if indexed else labels)[:shared], [
        (start, [float(r["before"]) for r in items[:shared]]),
        (end, [float(r["after"]) for r in items[:shared]]),
    ], en=en)
    comparable = signed(data["matched"][1] - data["matched"][0])
    _text(slide, M, 7.04, W - 2 * M, .28,
          f"Matched groups only in chart. Like-for-like change {comparable}. Totals include all groups." if en else
          f"Graphique des groupes communs. Écart à périmètre constant {comparable}. Les totaux incluent tous les groupes.",
          11, MUTED)
    for a, b in _chunks(len(items)):
        slide = new("Breakdown by group" if en else "Détail par groupe")
        rows = [[_clean(data["group"]), start, end, change, "Growth" if en else "Variation"]]
        for i, r in enumerate(items[a:b], a):
            label = f"{ids[i]}   {labels[i]}" if indexed else labels[i]
            delta = r["delta"]
            rows.append([label, *(number(r[k], 8) if r[k] is not None else "—" for k in ("before", "after")),
                         signed(delta) if delta is not None else "—",
                         percent(delta, r["before"]) if delta is not None else "—"])
        _table(slide, rows)
        _text(slide, M, 7.04, W - 2 * M, .28,
              "A dash indicates an absent group or undefined change." if en else
              "Un tiret indique un groupe absent ou une variation non calculable.", 11, MUTED)


def value_label(data):
    """Human-readable label only. The input column name stays intact for reuse."""
    label = data["value"]
    return f"{label} ({data['unit']})" if data.get("trend") and data.get("unit") else label


def deck(data: dict, *, lang: str = "fr") -> bytes:
    """Project the same aggregates as the interactive view. Ratios are weighted, never row means."""
    en = lang == "en"
    items = data["items"]
    if not 1 <= len(items) <= 24:
        raise ValueError("Expected 1–24 groups")
    labels = [_clean(item["label"]) for item in items]
    value, group = _clean(value_label(data)), _clean(data["group"])

    def number(v, places=6):
        v = Decimal(str(v))
        if v and v.adjusted() < -places:
            out = f"{v:.3E}"
        else:
            out = f"{v.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP):,.{places}f}".rstrip("0").rstrip(".")
            if len(out) > 14:
                out = f"{v:.5E}"
        return out if en else out.replace(",", "\u00a0").replace(".", ",")

    def percent(v, base):
        if base <= 0:
            return "—"
        return number(Decimal(str(v)) * 100 / Decimal(str(base)), 1) + ("%" if en else "\u00a0%")

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    prs.core_properties.author = "Bird"
    pages = 1 + (len(items) + 7) // 8

    def new(heading, overview=False):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(PAPER)
        slide.notes_slide.notes_text_frame.text = "\n".join(notes)
        if overview:
            _rect(slide, 0, 0, W, 2.79, PINE)
        _text(slide, M, .24, W - 2 * M - 1.5, .65, heading, 30, PAPER if overview else PINE, bold=True)
        _text(slide, W - M - 1.4, .37, 1.4, .35, f"{len(prs.slides):02}  /  {pages:02}",
              12, MINT if overview else MUTED, right=True)
        _rect(slide, M, 1.07, W - 2 * M, .013, "518477" if overview else "BBCDC5")
        return slide

    def save():
        output = BytesIO()
        prs.save(output)
        return output.getvalue()

    if data.get("periods"):
        notes = [value, *map(_clean, data["periods"])]
        notes.extend(f"{label}   /   " + "   /   ".join(str(row[k]) if row[k] is not None else "—"
                                                        for k in ("before", "after", "delta"))
                     for label, row in zip(labels, items, strict=True))
        notes.extend(_clean(w) for w in data.get("warnings", ()))
        _comparison(new, data, labels, number, percent, en)
        return save()

    if data.get("trend") is True:
        if len(items) < 2:
            raise ValueError("Expected at least two observations")
        values = [item["value"] for item in items]
        notes = [group + "   /   " + value]
        if data.get("sheet"):
            notes.append(("Sheet · " if en else "Feuille · ") + _clean(data["sheet"]))
        notes.extend(f"{label}   /   {number(v, 8)}" for label, v in zip(labels, values, strict=True))
        notes.append("Changing the chart does not update the text or tables." if en else
                     "Modifier le graphique ne met pas à jour le texte ni les tableaux.")
        notes.extend(_clean(w) for w in data.get("warnings", ()))
        _trend(new, labels, values, value, group, number, percent, en, _clean(data.get("sheet") or ""))
        return save()

    total = Decimal(str(data["total"]))
    cost, target = data["total_cost"], data["total_target"]
    combined = data.get("combined", False)
    unit = ("row" if en else "ligne") + ("s" if data["rows"] != 1 else "")
    metrics = [(value, number(total), f"Total   ·   {data['rows']} {unit}")]
    if cost is not None:
        profit = total - Decimal(str(cost))
        label = ("Gross margin" if en else "Taux de marge brute") if total > 0 else ("Gross profit" if en else "Marge brute")
        metrics.append((label, percent(profit, total) if total > 0 else number(profit),
                        _clean(data["cost"]) + "   ·   " + number(cost)))
    elif not combined and len(items) > 1:
        metrics.append(("Group average" if en else "Moyenne par groupe", number(total / len(items)), ""))
    if target is not None:
        label = "Target attainment" if en else "Atteinte de l’objectif"
        goal = _clean(data["target"])
        metrics.append((label, percent(total, target), goal + "   ·   " + number(target)) if target > 0 else
                       (goal, number(target), "Total"))
    elif not combined and len(items) > 1:
        peak = max(items, key=lambda item: item["value"])
        metrics.append(("Maximum", number(peak["value"]), _clean(peak["label"])))
    if combined and len(metrics) < 3:
        metrics.append(("Groups shown individually" if en else "Groupes détaillés", str(len(items) - 1), labels[-1]))
    elif len(metrics) < 3:
        metrics.append((group, labels[0], ""))

    title = value + (" by " if en else " par ") + (group if group.isupper() else group[:1].lower() + group[1:])
    keys = ["value", *(["cost"] if cost is not None else []), *(["target"] if target is not None else [])]
    label_width = 10.9 / len(items)
    indexed = any(text_width(label, 12) > label_width * .87 for label in labels)
    ids = [f"{i:02}" for i in range(1, len(items) + 1)]
    names = [_clean(data[k]) for k in keys]
    notes = [title, "   /   ".join([group, *names])]
    notes.extend("   /   ".join([idx, label, *(str(item[k]) for k in keys)])
                 for idx, label, item in zip(ids, labels, items, strict=True))
    if cost is not None:
        notes.append("Gross margin = (value − costs) / value." if en else "Marge brute en % = (valeur − coûts) / valeur.")
    if target is not None:
        notes.append("Attainment = value / target." if en else "Atteinte = valeur / objectif.")
    if combined:
        notes.append("The final category combines groups. Shortfalls and surpluses can offset each other, "
                     "so individual rankings and variance analysis are omitted." if en else
                     "La dernière catégorie regroupe plusieurs valeurs. Les écarts peuvent se compenser, "
                     "le classement individuel et la revue des écarts seraient donc trompeurs.")
    notes.append("Totals use the imported data. Changing the chart does not update the text or tables." if en else
                 "Les totaux reprennent les données importées. Modifier le graphique ne met pas à jour le texte ni les tableaux.")
    notes.extend(_clean(w) for w in data.get("warnings", ()))
    changes = _variances(data)
    review = any(delta for delta, _ in changes)
    pages += int(review)

    slide = new(title, overview=True)
    _metrics(slide, metrics)
    series = [(_fit(value, 4.6, 12)[0], [item["value"] for item in items])]
    if target is not None:
        series.append((_fit(names[-1], 4.6, 12)[0], [item["target"] for item in items]))
    _plot(slide, ids if indexed else labels, series, en=en)
    if combined:
        _text(slide, M, 7.04, W - 2 * M, .28,
              f"The last bar combines groups under “{labels[-1]}”. See the following slides for the breakdown." if en else
              f"La dernière colonne réunit plusieurs groupes dans « {labels[-1]} ». Voir le détail aux pages suivantes.",
              11, MUTED)
    elif indexed:
        _text(slide, M, 7.04, W - 2 * M, .28,
              "See the next slides for group names." if en else "Les numéros renvoient au détail par groupe.", 11, MUTED)

    for start, end in _chunks(len(items)):
        slide = new("Breakdown by group" if en else "Détail par groupe")
        rows = [[group, *names]]
        if target is not None:
            rows[0].append("Attainment" if en else "Atteinte")
        if cost is not None:
            rows[0].append("Margin rate" if en else "Taux de marge")
        for i, item in enumerate(items[start:end], start):
            row = [f"{ids[i]}   {labels[i]}" if indexed else labels[i], *(number(item[k]) for k in keys)]
            aggregate = combined and i == len(items) - 1
            if target is not None:
                row.append("—" if aggregate else percent(item["value"], item["target"]))
            if cost is not None:
                row.append("—" if aggregate else percent(Decimal(str(item["value"])) - Decimal(str(item["cost"])), item["value"]))
            rows.append(row)
        _table(slide, rows)
        if 2 <= len(items) <= 4 and not combined:
            _range_note(slide, items, labels, value, number, percent, en)
    if review:
        slide = new("Variance review" if en else "Revue des écarts", overview=True)
        _review(slide, data, changes, number, percent, en)
    return save()
