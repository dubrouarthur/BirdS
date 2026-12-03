"""Excel number formats rendered as text (« #,##0.00 € » → « 1 204,50 € » in French, « 1,204.50 € » in English).

Used for the grid's display text (the server is the one source of truth: the browser draws what it gets), the
``TEXT`` function of the formula engine and the diff of a patch. Bounded and deterministic: sections (positive;
negative;zero;text), percent, thousands, decimals, literal text and currency tokens (« [$€-40C] »), scientific, and
dates / times from Excel serial numbers (1900 system).
"""

from __future__ import annotations

import datetime as dt
import math
import re

EPOCH = dt.datetime(1899, 12, 30)
NBSP = " "
MONTHS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
           "décembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
}  # fmt: skip
SHORT_MONTHS = {
    "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}
DAYS = {
    "fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
BOOL = {"fr": ("VRAI", "FAUX"), "en": ("TRUE", "FALSE")}
_DATE_CODE = re.compile(r"(?<![\\\"])[dyhs]|(?<![\\\"#0])m", re.I)

# the named formats of the patch op ``number_format`` (Excel's own codes, as stored in the file)
PRESETS = {
    "currency_eur": '#,##0.00 "€"',
    "number_2": "#,##0.00",
    "integer": "0",
    "thousands": "#,##0",
    "percent_1": "0.0%",
    "percent": "0%",
    "date_fr": "dd/mm/yyyy",
    "date_iso": "yyyy-mm-dd",
    "text": "@",
}


def to_serial(d: dt.datetime | dt.date) -> float:
    if isinstance(d, dt.date) and not isinstance(d, dt.datetime):
        d = dt.datetime(d.year, d.month, d.day)
    delta = d - EPOCH
    s = delta.days + delta.seconds / 86400 + delta.microseconds / 86400e6
    return float(s if s >= 61 else s - 1 if s >= 1 else s)  # Excel's 29/02/1900 that never was


def from_serial(x: float) -> dt.datetime:
    x = float(x)
    if x < 61:
        x += 1
    return EPOCH + dt.timedelta(days=x)


def is_date_format(fmt: str | None) -> bool:
    if not fmt or fmt in ("General", "@"):
        return False
    body = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", fmt.split(";")[0])
    return bool(_DATE_CODE.search(body)) and not re.search(r"[0#]", body)


def _group(int_text: str, sep: str) -> str:
    out = ""
    while len(int_text) > 3:
        out = sep + int_text[-3:] + out
        int_text = int_text[:-3]
    return int_text + out


def general(x: float, lang: str = "fr") -> str:
    """Excel's « Standard »: up to 11 characters, no thousands separator."""
    if x == 0:
        return "0"
    if math.isinf(x) or math.isnan(x):
        return "#NUM!" if lang == "en" else "#NOMBRE!"
    a = abs(x)
    if a >= 1e11 or a < 1e-9:
        s = f"{x:.5E}".replace("E+", "E+").replace(".00000", "")
    else:
        digits = max(0, 10 - len(str(int(a))))
        s = f"{x:.{digits}f}".rstrip("0").rstrip(".")
    return s.replace(".", ",") if lang != "en" else s


def _literal(sec: str) -> list[tuple[str, str]]:
    """A section split into (kind, text): kind « lit » (literal text) or « code »."""
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(sec):
        ch = sec[i]
        if ch == '"':
            j = sec.find('"', i + 1)
            j = len(sec) if j < 0 else j
            out.append(("lit", sec[i + 1 : j]))
            i = j + 1
        elif ch == "\\" and i + 1 < len(sec):
            out.append(("lit", sec[i + 1]))
            i += 2
        elif ch == "[":
            j = sec.find("]", i)
            j = len(sec) if j < 0 else j
            tag = sec[i + 1 : j]
            if tag.startswith("$"):
                out.append(("lit", tag[1:].split("-")[0]))
            i = j + 1
        elif ch == "_" and i + 1 < len(sec):
            out.append(("lit", " "))
            i += 2
        elif ch == "*" and i + 1 < len(sec):
            i += 2
        else:
            out.append(("code", ch))
            i += 1
    return out


def _number(x: float, sec: str, lang: str) -> str:
    parts = _literal(sec)
    code = "".join(t for k, t in parts if k == "code")
    if "%" in code:
        x *= 100 * code.count("%")
    m = re.search(r"[0#?.,]+(?:[eE][+-][0#]+)?", code)
    if not m:  # text only (« "N/A" »)
        return "".join(t if k == "lit" else (t if t not in "0#?" else "") for k, t in parts)
    num_code = m.group(0)
    dec_sep, grp_sep = (".", ",") if lang == "en" else (",", NBSP)
    if re.search(r"[eE][+-]", num_code):
        mant = num_code.split("e")[0].split("E")[0]
        decimals = len(mant.split(".")[1]) if "." in mant else 0
        s = f"{abs(x):.{decimals}E}"
        s = s.replace(".", dec_sep)
        num_text = s
    else:
        scale = 0
        while num_code.endswith(","):  # « #,##0, » : thousands
            num_code = num_code[:-1]
            scale += 1
        x = x / (1000**scale)
        int_code, _, dec_code = num_code.partition(".")
        decimals = len(re.sub(r"[^0#?]", "", dec_code))
        r = round(abs(x) + 0.0, decimals)
        s = f"{r:.{decimals}f}"
        ip, _, dp = s.partition(".")
        if dec_code and "#" in dec_code:
            min_dec = dec_code.count("0")
            dp = dp.rstrip("0")
            dp = dp + "0" * max(0, min_dec - len(dp))
        min_int = int_code.replace(",", "").count("0")
        if ip == "0" and min_int == 0:
            ip = ""
        ip = ip.rjust(min_int, "0") if min_int else ip
        if "," in int_code:
            ip = _group(ip, grp_sep)
        num_text = ip + (dec_sep + dp if dp else "")
    # the number back in place of its code, among the literals and the other code characters (« % », « € »)
    out: list[str] = []
    state = 0  # 0 before the numeric code, 1 inside it, 2 after it
    for k, t in parts:
        numeric = k == "code" and (t in "0#?.," or (state == 1 and t in "eE+-"))
        if numeric and state < 2:
            if state == 0:
                out.append(num_text)
                state = 1
            continue
        if state == 1:
            state = 2
        if k == "code" and t in "0#?":
            continue
        out.append(t)
    return "".join(out).strip()


def _date(serial: float, fmt: str, lang: str) -> str:
    lg = "en" if lang == "en" else "fr"
    try:
        d = from_serial(serial)
    except (OverflowError, ValueError):
        return "#####"
    parts = _literal(fmt)
    code = "".join(t if k == "code" else "\x00" for k, t in parts)
    lits = [t for k, t in parts if k == "lit"]
    ampm = bool(re.search(r"AM/PM|A/P", code, re.I))
    tokens = re.findall(r"yyyy|yy|mmmmm|mmmm|mmm|mm|m|dddd|ddd|dd|d|hh|h|ss|s|AM/PM|A/P|\x00|.", code, re.I)
    out: list[str] = []
    lit_i = 0
    for i, tk in enumerate(tokens):
        low = tk.lower()
        prev = next((t.lower() for t in reversed(tokens[:i]) if t.strip() and t not in "\x00:/.- "), "")
        nxt = next((t.lower() for t in tokens[i + 1 :] if t.strip() and t not in "\x00:/.- "), "")
        minute = low in ("m", "mm") and (prev.startswith("h") or nxt.startswith("s"))
        if tk == "\x00":
            out.append(lits[lit_i] if lit_i < len(lits) else "")
            lit_i += 1
        elif low == "yyyy":
            out.append(f"{d.year:04d}")
        elif low == "yy":
            out.append(f"{d.year % 100:02d}")
        elif minute:
            out.append(f"{d.minute:02d}" if low == "mm" else str(d.minute))
        elif low == "mmmmm":
            out.append(MONTHS[lg][d.month - 1][0].upper())
        elif low == "mmmm":
            out.append(MONTHS[lg][d.month - 1])
        elif low == "mmm":
            out.append(SHORT_MONTHS[lg][d.month - 1])
        elif low == "mm":
            out.append(f"{d.month:02d}")
        elif low == "m":
            out.append(str(d.month))
        elif low == "dddd":
            out.append(DAYS[lg][d.weekday()])
        elif low == "ddd":
            out.append(DAYS[lg][d.weekday()][:3])
        elif low == "dd":
            out.append(f"{d.day:02d}")
        elif low == "d":
            out.append(str(d.day))
        elif low in ("hh", "h"):
            hr = d.hour % 12 or 12 if ampm else d.hour
            out.append(f"{hr:02d}" if low == "hh" else str(hr))
        elif low in ("ss", "s"):
            out.append(f"{d.second:02d}" if low == "ss" else str(d.second))
        elif low in ("am/pm", "a/p"):
            out.append(("AM" if d.hour < 12 else "PM") if low == "am/pm" else ("A" if d.hour < 12 else "P"))
        else:
            out.append(tk)
    return "".join(out)


def render(value, fmt: str | None = "General", lang: str = "fr") -> str:
    """The text Excel would show for ``value`` under the number format ``fmt``."""
    from birds.harness.workbook.values import XLError

    lg = "en" if lang == "en" else "fr"
    if value is None:
        return ""
    if isinstance(value, XLError):
        return value.display(lg)
    if isinstance(value, bool):
        return BOOL[lg][0 if value else 1]
    if isinstance(value, dt.datetime | dt.date):
        if not is_date_format(fmt):
            fmt = "dd/mm/yyyy" if lg == "fr" else "yyyy-mm-dd"
            if isinstance(value, dt.datetime) and (value.hour or value.minute):
                fmt += " hh:mm"
        value = to_serial(value)
    if isinstance(value, str):
        secs = (fmt or "").split(";")
        if len(secs) >= 4 and "@" in secs[3]:
            return secs[3].replace("@", value).replace('"', "")
        return value
    if not isinstance(value, int | float):
        return str(value)
    x = float(value)
    if math.isnan(x) or math.isinf(x):
        return "#NOMBRE!" if lg == "fr" else "#NUM!"
    fmt = fmt or "General"
    if fmt in ("General", "@") or fmt.lower() == "general":
        return general(x, lg)
    secs = fmt.split(";")
    if is_date_format(secs[0]):
        if x < 0:
            return "#" * 8
        return _date(x, secs[0], lg)
    sec = secs[0]
    neg_sign = x < 0
    if x < 0 and len(secs) >= 2 and secs[1].strip():
        sec, neg_sign = secs[1], False
        x = -x
    elif x == 0 and len(secs) >= 3 and secs[2].strip():
        sec = secs[2]
    sec = re.sub(r"\[(?:Red|Rouge|Black|Noir|Blue|Bleu|Green|Vert|Color\d+|[<>=][^\]]*)\]", "", sec, flags=re.I)
    if sec.strip().lower() == "general":
        return ("-" if neg_sign else "") + general(abs(x), lg)
    text = _number(abs(x) if neg_sign else x, sec, lg)
    if neg_sign and re.search(r"[1-9]", text):
        text = "-" + text
    return text


__all__ = ["PRESETS", "from_serial", "general", "is_date_format", "render", "to_serial"]
