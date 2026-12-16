"""The data card (a widget computed by the harness) and the sentences that state a computed result.

The card carries the profile, the first rows, the totals and the suggested analyses with their results and charts,
so every chip runs at once in the browser; the whole table is fetched on demand (``birds.web.data_api``).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json

from birds.harness.analysis.cells import fmt_value
from birds.harness.analysis.profile import Frame, _r

SAMPLE_ROWS = 60
MAX_CARD_BYTES = 60_000


def cell_out(v):
    """A typed cell for the browser: numbers stay numbers, dates become 'YYYY-MM-DD', the rest text."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, float):
        return _r(v, 6)
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d") if not (v.hour or v.minute) else v.strftime("%Y-%m-%d %H:%M")
    return str(v)


def table_rows(f: Frame, limit: int | None = None) -> list[list]:
    n = f.n if limit is None else min(limit, f.n)
    return [[cell_out(c.values[i]) for c in f.columns] for i in range(n)]


def totals(f: Frame) -> list:
    """The footer of the table: the sum of each measure (not of percentages or prices), the count otherwise."""
    out = []
    for c in f.columns:
        if c.type == "number":
            xs = [v for v in c.values if v is not None]
            additive = c.unit != "%" and not any(w in c.name.lower() for w in ("prix", "price", "taux", "rate", "pu "))
            out.append({"sum": _r(sum(xs))} if additive else {"mean": _r(sum(xs) / len(xs)) if xs else None})
        else:
            out.append({"count": sum(v is not None for v in c.values)})
    return out


def card_id(name: str, f: Frame) -> str:
    h = hashlib.sha256(f"{name}|{f.n}|{[c.name for c in f.columns]}".encode()).hexdigest()
    return "d" + h[:12]


def build_card(f: Frame, profile: dict, suggestions: list[dict], *, name: str, origin: str = "attachment",
               lang: str = "fr", answer: dict | None = None) -> dict:  # fmt: skip
    """The JSON-safe ``datacard`` widget. ``origin``: attachment (fetch the full table by file name) or pasted."""
    card = {
        "type": "datacard",
        "id": card_id(name, f),
        "name": name,
        "origin": origin,
        "rows": f.n,
        "cols": sum(not c.derived for c in f.columns),
        "columns": profile["columns"],
        "complete": profile.get("complete"),
        "meta": profile.get("meta", {}),
        "sample": table_rows(f, SAMPLE_ROWS),
        "totals": totals(f),
        "suggestions": suggestions,
        "lang": lang,
    }
    if answer:
        card["answer"] = answer  # the question's own result: the chip that is shown open
    if f.n <= SAMPLE_ROWS:
        card["complete_rows"] = True
    while len(json.dumps(card, ensure_ascii=False)) > MAX_CARD_BYTES and len(card["sample"]) > 10:
        card["sample"] = card["sample"][: len(card["sample"]) // 2]
        card.pop("complete_rows", None)
    return card


# ---------------------------------------------------------------- stating a result


def _v(v, unit, lang):
    return fmt_value(v, unit, lang) if isinstance(v, int | float) else "—"


# what one row of a file can be, read in its name (« Liste-Vols-…csv »): a known noun only, in the answer's language
# (« mes_heures.csv » is not « 60 heures », « Bordeaux_2025.csv » not « 121 bordeaux », « vols » never in English)
_ROW_NOUNS = {
    "fr": {"vols", "ventes", "commandes", "factures", "clients", "transactions", "achats", "depenses", "operations",
           "mouvements", "ecritures", "paiements", "produits", "articles", "salaries", "employes", "contrats",
           "interventions", "livraisons", "missions", "trajets", "deplacements", "sessions", "inscriptions",
           "reservations", "tickets", "incidents", "projets", "taches", "visites", "appels", "contacts", "prospects",
           "dons", "adherents", "membres", "eleves", "etudiants", "patients", "consultations", "sinistres", "devis",
           "courses", "sorties", "seances", "evenements", "lots", "stocks", "biens", "logements", "vehicules"},
    "en": {"flights", "sales", "orders", "invoices", "customers", "clients", "transactions", "purchases", "expenses",
           "payments", "products", "items", "employees", "contracts", "deliveries", "trips", "sessions", "bookings",
           "reservations", "tickets", "incidents", "projects", "tasks", "visits", "calls", "contacts", "leads",
           "donations", "members", "students", "patients", "claims", "quotes", "runs", "rides", "events", "vehicles",
           "properties", "shipments", "entries"},
}  # fmt: skip


def row_noun(name: str, lang: str = "fr") -> str:
    """What one row of the file is, read in its name (« Liste-Vols-…csv » -> « vols », « ventes.csv » -> « ventes »),
    else « lignes » / « rows ». Only a known noun of the answer's language counts: never guessed beyond the name."""
    import re

    from birds.harness.analysis.cells import plain

    lang = "en" if lang == "en" else "fr"
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", str(name or ""))
    for w in re.split(r"[^a-z]+", plain(stem)):
        if w in _ROW_NOUNS[lang]:
            return w
    return "rows" if lang == "en" else "lignes"


def explain(res: dict, lang: str = "fr", name: str = "") -> str:
    """A short, exact statement of a computed result (used when there is no model, or when the model's numbers do
    not match the result). ``name``: the file's name, for what its rows are (« sur 121 vols »)."""
    en = lang == "en"
    unit = res.get("unit") or ""
    rows = res.get("rows") or []
    title = res.get("title") or ""
    kind = res.get("kind")
    fig = res.get("figures") or {}
    if kind == "scalar" and res.get("share_of") is not None:  # « 45,3 % : 29 sur 64 »
        u = (res.get("share_of") or {}).get("unit") or ""
        return (f"**{title}** : {_v(res.get('scalar'), '%', lang)} ({_v(fig.get('part'), u, lang)} "
                + ("sur" if not en else "out of") + f" {_v(fig.get('whole'), u, lang)}).")  # fmt: skip
    if kind == "outliers":
        k = fig.get("count") or 0
        if "low" not in fig:
            return f"**{title}** : " + ("pas assez de valeurs pour en juger." if not en else "not enough values to tell.")
        span = f"{_v(fig['low'], unit, lang)} " + ("à" if not en else "to") + f" {_v(fig['high'], unit, lang)}"
        if not k:
            return f"**{title}** : " + (f"aucune, toutes les valeurs sont dans l'intervalle attendu ({span})."
                                        if not en else f"none, every value is within the expected range ({span}).")  # fmt: skip
        shown = ", ".join(f"{r[0]} ({_v(r[1], unit, lang)})" for r in rows[:3])
        more = (f" (+{k - 3})" if k > 3 else "")
        return f"**{title}** : {k} " + (f"hors de l'intervalle attendu ({span}) : {shown}{more}." if not en else
                                         f"outside the expected range ({span}): {shown}{more}.")  # fmt: skip
    if kind == "versus":
        if not rows:
            return f"**{title}** : " + ("aucun." if not en else "none.")
        cols = res.get("columns") or ["", "", "", "", ""]
        worst = max((r for r in rows if isinstance(r[3], int | float)), key=lambda r: r[3], default=None)
        tb, ta = (res.get("totals") or [None, None])[:2]
        s = f"**{title}** : {cols[2]} {_v(ta, unit, lang)}, {cols[1]} {_v(tb, unit, lang)}"
        if fig.get("used") is not None:
            s += f" ({fmt_value(fig['used'], '%', lang)})"
        if worst is not None:
            s += ("; plus fort écart" if not en else "; largest gap") + f" : {worst[0]} ({'+' if worst[3] > 0 else ''}" \
                f"{_v(worst[3], unit, lang)})"  # fmt: skip
        return s + "."
    if kind == "grouped":
        per = (res.get("columns") or [""])[0]
        firsts: dict = {}
        for r in rows:
            firsts.setdefault(r[0], r)
        shown = ", ".join(f"{r[0]} : {r[1]} ({_v(r[2], unit, lang)})" for r in list(firsts.values())[:4])
        return f"**{title}** : " + ("en tête de chaque" if not en else "first of each") + f" {per} — {shown}" + (
            f" (+{len(firsts) - 4})" if len(firsts) > 4 else "") + "."  # fmt: skip
    if kind == "scalar":
        noun = row_noun(name, lang)
        if res["query"].get("agg") == "sum" and unit == "h":  # « Temps Total : 177 h 05 sur 121 vols. »
            return f"**{title}** : {_v(res.get('scalar'), unit, lang)}" + (
                f" sur {res.get('n')} {noun}." if not en else f" over {res.get('n')} {noun}.") + \
                "".join(f"\n- {_line(b, lang)}" for b in res.get("breakdowns") or [])  # fmt: skip
        return f"**{title}** : {_v(res.get('scalar'), unit, lang)}" + (
            f" ({res.get('n')} {noun})" if not en else f" ({res.get('n')} {noun})"
        )
    if kind == "scatter":
        r = res.get("r")
        if r is None:
            return f"**{title}** : " + ("pas assez de points." if not en else "not enough points.")
        return (f"**{title}** : r = {fmt_value(r, '', lang)}, " + (
            f"corrélation {res.get('strength')} sur {res.get('n')} lignes." if not en else
            f"{res.get('strength')} correlation over {res.get('n')} rows."))  # fmt: skip
    if kind == "describe":
        st = res.get("stats") or {}
        return (f"**{title}** : " + ("médiane" if not en else "median") + f" {_v(st.get('median'), unit, lang)}, "
                + ("moyenne" if not en else "mean") + f" {_v(st.get('mean'), unit, lang)}, "
                + ("de" if not en else "from") + f" {_v(st.get('min'), unit, lang)} "
                + ("à" if not en else "to") + f" {_v(st.get('max'), unit, lang)}.")  # fmt: skip
    if kind == "compare":
        cols = res.get("columns") or ["", "A", "B"]
        ta, tb = (res.get("totals") or [None, None])[:2]
        ch = res.get("change_pct")
        s = f"**{title}** : {cols[1]} {_v(ta, unit, lang)}, {cols[2]} {_v(tb, unit, lang)}"
        if ch is not None:
            s += f" ({'+' if ch > 0 else ''}{fmt_value(ch, '%', lang)})"
        return s + "."
    if not rows:
        return f"**{title}** : " + ("aucune ligne ne correspond." if not en else "no row matches.")
    if len(rows[0]) > 2 and kind != "share":
        return f"**{title}** : " + (
            f"{len(rows)} lignes × {len(rows[0]) - 1} séries, détail dans le tableau."
            if not en
            else f"{len(rows)} rows × {len(rows[0]) - 1} series, see the table."
        )
    vals = [r for r in rows if isinstance(r[1], int | float)]
    if not vals:
        return f"**{title}**."
    # agent vs Qwen Code (docs/measures/agent-vs-qwencode-2026-12-11.md, J8): « Total ventes par mois » in the file's
    # own order (janvier … décembre) was read as a ranking: « janvier arrive en tête » while décembre is the highest.
    # Months, dates or years that follow each other are a time series; otherwise the leader is the real maximum
    srt = (res.get("query") or {}).get("sort")
    if kind == "category" and srt in (None, "natural") and len(vals) >= 3:
        from birds.harness.analysis.charts import temporal

        if temporal([str(r[0]) for r in rows]):
            kind = "time"
            if res.get("change_pct") is None and vals[0][1]:
                res = {**res, "change_pct": round((vals[-1][1] - vals[0][1]) / abs(vals[0][1]) * 100, 1)}
    if kind == "time":
        hi = max(vals, key=lambda r: r[1])
        lo = min(vals, key=lambda r: r[1])
        ch = res.get("change_pct")
        s = (f"**{title}** : " + ("pic en" if not en else "peak in") + f" {hi[0]} ({_v(hi[1], unit, lang)}), "
             + ("creux en" if not en else "low in") + f" {lo[0]} ({_v(lo[1], unit, lang)})")  # fmt: skip
        if ch is not None and len(vals) >= 2:
            s += ("; de" if not en else "; from") + f" {rows[0][0]} " + ("à" if not en else "to") + \
                f" {rows[-1][0]} : {'+' if ch > 0 else ''}{fmt_value(ch, '%', lang)}"  # fmt: skip
        return s + "."
    if srt == "asc":  # the lowest first (« les 3 plus faibles »): never « arrive en tête »
        low = sorted(vals, key=lambda r: r[1])
        s = f"**{title}** : " + ("le plus bas est" if not en else "the lowest is") + f" {low[0][0]} ({_v(low[0][1], unit, lang)})"
        if len(low) > 1:
            s += (", puis" if not en else ", then") + f" {low[1][0]} ({_v(low[1][1], unit, lang)})"
        return s + "."
    ranked = sorted(vals, key=lambda r: r[1], reverse=True)  # the rows may be in the file's order, not ranked
    first = ranked[0]
    s = (
        f"**{title}** : {first[0]} "
        + ("arrive en tête avec" if not en else "leads with")
        + f" {_v(first[1], unit, lang)}"
    )
    if kind == "share" and len(first) > 2:
        s += f" ({fmt_value(first[2], '%', lang)})"
    if len(vals) > 1:
        second = ranked[1]
        s += (", devant" if not en else ", ahead of") + f" {second[0]} ({_v(second[1], unit, lang)})"
    if res.get("total") is not None and kind in ("share", "category", "ranking") and not res["query"].get("top"):
        s += ("; total" if not en else "; total") + f" {_v(res['total'], unit, lang)}"
    return s + "."


def _exact(v, lang: str) -> str:
    from birds.harness.analysis.cells import fmt_number

    return fmt_number(v, lang, 0 if float(v).is_integer() else 2)


def _line(res: dict, lang: str, top: int = 4) -> str:
    """One breakdown as a line: « Par type appareil : DR400 77 h 15, PA34 47 h 45, C172 28 h 30 (+2) »."""
    rows = [r for r in res.get("rows") or [] if len(r) >= 2 and isinstance(r[1], int | float)]
    if res.get("kind") == "time":
        rows = rows[-top:]  # the latest periods, in order
    shown = ", ".join(f"{r[0]} {_v(r[1], res.get('unit') or '', lang)}" for r in rows[:top])
    more = len(res.get("rows") or []) - top
    return f"{res.get('label') or res.get('title')} : {shown}" + (f" (+{more})" if more > 0 and res.get("kind") != "time"
                                                                  else "")  # fmt: skip


def result_text(res: dict, lang: str = "fr", max_rows: int = 24) -> str:
    """The result as compact text lines for the model (what it may quote). Hours are written « 177 h 05 », as the
    reader expects them (never « 177,08 »)."""
    cols = res.get("columns") or []
    hours = res.get("unit") == "h"
    lines = [" | ".join(str(c) for c in cols)]

    def cell(j: int, v) -> str:
        if v is None:
            return "—"
        if not isinstance(v, int | float) or isinstance(v, bool):
            return str(v)
        if hours and j >= 1 and "%" not in str(cols[j] if j < len(cols) else ""):
            return fmt_value(v, "h", lang)
        return _exact(v, lang)

    for r in (res.get("rows") or [])[:max_rows]:
        lines.append(" | ".join(cell(j, v) for j, v in enumerate(r)))
    more = len(res.get("rows") or []) - max_rows
    if more > 0:
        lines.append(f"… (+{more})")
    extra = []
    for k, label in (("total", "total"), ("change_pct", "évolution %" if lang != "en" else "change %"),
                     ("scalar", "valeur" if lang != "en" else "value"), ("r", "r")):  # fmt: skip
        if isinstance(res.get(k), int | float):
            extra.append(f"{label} = {fmt_value(res[k], 'h' if hours and k in ('total', 'scalar') else '', lang)}")
    if res.get("totals"):
        extra.append(" / ".join(fmt_value(x, "", lang) for x in res["totals"] if isinstance(x, int | float)))
    for b in res.get("breakdowns") or []:
        extra.append(_line(b, lang, top=8))
    return "\n".join(lines + extra)


def profile_text(profile: dict, lang: str = "fr") -> str:
    """What the model may say about a table it was not asked to compute anything on."""
    en = lang == "en"
    parts = [f"{profile['rows']} " + ("lignes" if not en else "rows") + f" × {profile['cols']} " +
             ("colonnes" if not en else "columns")]  # fmt: skip
    for c in profile["columns"][:14]:
        d = f"{c['name']} ({c['type']}{', ' + c['unit'] if c.get('unit') else ''}"
        st = c.get("stats")
        if st:
            u = "h" if c.get("unit") == "h" else ""  # durations: « total 177 h 05 »
            d += f", min {fmt_value(st['min'], u, lang)}, max {fmt_value(st['max'], u, lang)}, " + \
                ("total" if not en else "sum") + f" {fmt_value(st['sum'], u, lang)}"  # fmt: skip
        elif c.get("span"):
            d += f", {c['span']['start']} → {c['span']['end']}"
        elif c.get("top"):
            d += ", " + ", ".join(str(k) for k, _ in c["top"][:3])
        if c.get("missing"):
            d += f", {c['missing']} " + ("vides" if not en else "empty")
        if c.get("derived"):
            d += ", calculé par Bird : pas une colonne du fichier" if not en else \
                ", computed by Bird: not a column of the file"
        parts.append(d + ")")
    return "\n".join(parts)
