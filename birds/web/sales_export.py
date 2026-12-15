"""Build the sales workbook from exactly the aggregates used for the presentation."""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO

from xlsxwriter import Workbook


def dashboard(data, *, lang):
    def tr(fr, en):
        return en if lang == "en" else fr

    out = BytesIO()
    with Workbook(out, {"in_memory": True, "strings_to_urls": False, "strings_to_formulas": False}) as book:
        tab = tr("Synthèse", "Overview")
        sheet = book.add_worksheet(tab)
        sheet.hide_gridlines(2)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 1)
        sheet.freeze_panes(4, 1)
        sheet.set_column("A:A", 40)
        sheet.set_column("B:F", 21)
        ink, accent = "#103E36", "#137963"
        title = book.add_format({"font_color": "#FFFFFF", "bold": True, "font_size": 18,
                                 "bg_color": ink, "valign": "vcenter", "indent": 1})
        note = book.add_format({"font_color": ink, "bg_color": "#EBF5F1", "valign": "vcenter",
                                "indent": 1, "text_wrap": True})
        header = book.add_format({"font_color": ink, "bold": True, "text_wrap": True, "valign": "vcenter",
                                  "bottom": 2, "bottom_color": accent})
        text = book.add_format({"text_wrap": True, "valign": "vcenter", "font_color": ink})
        # The import accepts eight decimal places. Keep the standard display for
        # whole amounts but never show a small nonzero value or variance as zero.
        values = [v for row in data["items"] for k in ("value", "cost", "target")
                  if (v := row.get(k)) is not None]
        precision = min(8, max(-Decimal(str(v)).normalize().as_tuple().exponent for v in values))
        amount_format = "#,##0.00" + "#" * max(0, precision - 2)
        axis_format = amount_format if precision > 0 else "#,##0"
        num = book.add_format({"num_format": amount_format, "valign": "vcenter"})
        rate = book.add_format({"num_format": "0.0%", "valign": "vcenter"})
        spent = data["total_cost"] is not None
        target = data["total_target"] is not None
        labels = [data["group"], data["value"]]
        if spent:
            labels += [data["cost"], tr("Marge brute", "Gross profit"), tr("Taux de marge", "Gross margin")]
        if target:
            labels += [data["target"], tr("Écart à l’objectif", "Variance to target"),
                       tr("Taux d’atteinte", "Target attainment")]
            sheet.set_column("G:H", 19)
        last = "H" if spent and target else "F"
        sheet.merge_range(f"A1:{last}1", tr("Tableau de bord", "Dashboard"), title)
        sheet.set_row(0, 40)
        detail = tr("lignes analysées", "rows analysed")
        sheet.merge_range(f"A2:{last}2", f"{data['rows']} {detail}   /   {data['value']} · {data['group']}", note)
        sheet.set_row(1, 30)
        sheet.set_row(3, 56)
        for i, label in enumerate(labels):
            sheet.write_string(3, i, label, header)
        items = data["items"]
        end = len(items) + 4
        def variance(index, value, goal):
            # Use the same signed variance as the chat, including cached results for viewers
            # that never recalculate. Ratios are only meaningful for a positive target.
            col, letter = (5, "F") if spent else (2, "C")
            ref = f"{letter}{index + 1}"
            actual = f"B{index + 1}"
            gap = float(Decimal(str(value)) - Decimal(str(goal)))
            sheet.write_formula(index, col + 1, f"={actual}-{ref}", num, gap)
            sheet.write_formula(index, col + 2, f'=IF({ref}>0,{actual}/{ref},"")', rate,
                                value / goal if goal > 0 else "")

        for index, row in enumerate(items, 4):
            sheet.set_row(index, 42 if len(row["label"]) > 32 else 23)
            sheet.write_string(index, 0, row["label"], text)
            sheet.write_number(index, 1, row["value"], num)
            if spent:
                n = index + 1
                diff = row["value"] - row["cost"]
                sheet.write_number(index, 2, row["cost"], num)
                sheet.write_formula(index, 3, f"=B{n}-C{n}", num, diff)
                sheet.write_formula(index, 4, f'=IF(B{n}>0,D{n}/B{n},"")', rate,
                                    diff / row["value"] if row["value"] > 0 else "")
            if target:
                sheet.write_number(index, 5 if spent else 2, row["target"], num)
                variance(index, row["value"], row["target"])
        if data.get("trend"):
            # A series of annual prices is not additive. Link the last observation
            # rather than summing it, and preserve the units on the chart.
            sheet.write_string(end, 0, tr("Dernière valeur", "Latest value"), header)
            sheet.write_formula(end, 1, f"=B{end}", num, items[-1]["value"])
            chart = book.add_chart({"type": "line"})
            chart.add_series({"name": [tab, 3, 1], "categories": [tab, 4, 0, end - 1, 0],
                              "values": [tab, 4, 1, end - 1, 1], "line": {"color": accent, "width": 2.5},
                              "marker": {"type": "circle", "size": 5, "fill": {"color": accent}}})
            chart.set_title({"name": [tab, 3, 1]})
            chart.set_legend({"none": True})
            chart.set_y_axis({"num_format": axis_format})
            chart.set_size({"width": 840, "height": 360})
            sheet.insert_chart(end + 2, 0, chart)
        else:
            sheet.write_string(end, 0, "Total", header)
            totals = [("B", data["total"])]
            if spent:
                amount = data["total"] - data["total_cost"]
                totals += [("C", data["total_cost"]), ("D", amount)]
                n = end + 1
                sheet.write_formula(end, 4, f'=IF(B{n}>0,D{n}/B{n},"")', rate,
                                    amount / data["total"] if data["total"] > 0 else "")
            if target:
                totals.append(("F" if spent else "C", data["total_target"]))
                variance(end, data["total"], data["total_target"])
            for column, value in totals:
                sheet.write_formula(column + str(end + 1), f"=SUM({column}5:{column}{end})", num, value)
            sheet.set_row(end, 26)
            chart = book.add_chart({"type": "bar"})
            chart.set_title({"name": [tab, 3, 1]})
            chart.add_series({"name": [tab, 3, 1], "categories": [tab, 4, 0, end - 1, 0],
                              "values": [tab, 4, 1, end - 1, 1],
                              "fill": {"color": accent}, "border": {"none": True}})
            if target:
                col = 5 if spent else 2
                chart.add_series({"name": [tab, 3, col], "categories": [tab, 4, 0, end - 1, 0],
                                  "values": [tab, 4, col, end - 1, col],
                                  "fill": {"color": "#C57732"}, "border": {"none": True}})
                chart.set_legend({"position": "bottom"})
            else:
                chart.set_legend({"none": True})
            chart.set_y_axis({"reverse": True})
            chart.set_x_axis({"num_format": axis_format, "label_position": "low"})
            chart.set_size({"width": 840, "height": max(320, len(items) * (38 if target else 28))})
            sheet.insert_chart(end + 2, 0, chart)
    return out.getvalue()
