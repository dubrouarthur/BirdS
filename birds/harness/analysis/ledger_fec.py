"""The FEC (Fichier des Écritures Comptables, art. A47 A-1 of the LPF) read in one streaming pass, into exact totals.

A FEC is the legal export of a French ledger: 18 columns (JournalCode … Idevise), tab or pipe separated, one line per
debit or credit, amounts with a decimal comma. Every package writes its own dialect (Sage, Cegid, EBP, Pennylane…):
UTF-8 with or without BOM or Windows-1252, « 1 234,56 », « 1234.56 » or « 1.234,56 », dates as YYYYMMDD or
DD/MM/YYYY, and the « Montant + Sens » variant instead of Debit / Credit. ``detect`` says whether a file is one (its
header, never its name alone); ``read_fec`` aggregates it line by line (never the whole file in memory, at most
``MAX_LINES`` lines) into a ``Ledger``: balances per account, debit / credit per journal and per entry, the bank's
movements per month, the customers' and suppliers' amounts with the FEC line of their largest invoice. Amounts are
integer cents from first to last.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

MAX_LINES = 200_000
MAX_BYTES = 80_000_000
SAMPLE = 1 << 20  # the bytes read to choose the encoding
OPENING = frozenset({"AN", "RAN", "ANO", "AN0", "ANX", "ANOUV", "OUV"})  # « à-nouveaux » journal codes
_COLS = {  # normalised header name → field
    "journalcode": "journal", "journallib": "journal_lib", "ecriturenum": "num", "ecrituredate": "date",
    "comptenum": "account", "comptelib": "account_lib", "compauxnum": "aux", "compauxlib": "aux_lib",
    "pieceref": "piece", "piecedate": "piece_date", "ecriturelib": "label", "debit": "debit", "credit": "credit",
    "montant": "amount", "sens": "sens", "ecriturelet": "let", "datelet": "date_let", "validdate": "valid",
    "montantdevise": "fx_amount", "idevise": "fx",
}  # fmt: skip
REQUIRED = ("journal", "num", "date", "account")


class LedgerError(ValueError):
    """A file that is not a FEC, or one this reader cannot use (``code``: not_fec, too_long, empty, columns)."""

    def __init__(self, code: str, fr: str, en: str):
        super().__init__(en)
        self.code, self.fr, self.en = code, fr, en


def _norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def _decode_choice(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError as e:
        if e.start > len(raw) - 4:  # a multi-byte character cut by the sample's end
            return "utf-8"
        return "cp1252"


def _split_header(line: str) -> tuple[str, list[str]] | None:
    """(separator, field names) when ``line`` is a FEC header, else None."""
    line = line.lstrip("﻿").rstrip("\r\n")
    for sep in ("\t", "|", ";"):
        if line.count(sep) < 8:
            continue
        names = [_COLS.get(_norm(c), "") for c in line.split(sep)]
        have = set(names)
        if all(k in have for k in REQUIRED) and ({"debit", "credit"} <= have or {"amount", "sens"} <= have):
            return sep, names
    return None


def detect(path: Path) -> bool:
    """Whether the file is a FEC (its header line names the FEC columns)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(4096)
    except OSError:
        return False
    text = raw.decode(_decode_choice(raw), errors="replace")
    first = text.splitlines()[0] if text else ""
    return _split_header(first) is not None


def detect_text(text: str) -> bool:
    first = (text or "").lstrip().splitlines()[0] if (text or "").strip() else ""
    return _split_header(first) is not None


def cents(raw: str) -> int:
    """« 1 234,56 », « 1234.56 », « 1.234,56 », « -50,00 », « 12,5 » → integer cents (« » → 0)."""
    s = str(raw or "").strip().replace(" ", "").replace(" ", "").replace(" ", "").replace("'", "")
    if not s:
        return 0
    neg = s.startswith("-") or s.endswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("+-()")
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(dec, ".")
    elif "," in s:  # the FEC's own decimal comma (« 1234,56 »); several commas are thousands marks
        s = s.replace(",", ".") if s.count(",") == 1 else s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    if not re.fullmatch(r"\d+(?:\.\d+)?", s):
        raise ValueError(f"not an amount: {raw!r}")
    value = int((Decimal(s) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -value if neg else value


def parse_date(raw: str) -> dt.date | None:
    s = str(raw or "").strip()
    if not s:
        return None
    for fmt in ("%Y%m%d", "%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return dt.datetime.strptime(s[:10] if "-" in s[:10] and fmt == "%Y-%m-%d" else s, fmt).date()
        except ValueError:
            continue
    return None


@dataclass
class Tier:
    key: str
    label: str
    amount: int = 0  # invoiced (customer: debits of 411) or billed (supplier: credits of 401), opening excluded
    paid: int = 0  # the other side
    balance: int = 0  # debit − credit, opening included
    biggest: int = 0
    biggest_line: int = 0
    lines: int = 0


@dataclass
class Ledger:
    name: str
    encoding: str = "utf-8"
    separator: str = "\t"
    variant: str = "debit_credit"  # or amount_sens
    lines: int = 0
    skipped: list[int] = field(default_factory=list)  # FEC line numbers that could not be read
    start: dt.date | None = None
    end: dt.date | None = None
    balances: dict[str, int] = field(default_factory=dict)  # account → debit − credit (cents)
    account_labels: dict[str, str] = field(default_factory=dict)
    journals: dict[str, dict] = field(default_factory=dict)  # code → {label, debit, credit, lines, entries}
    entries: dict[tuple[str, str], list] = field(default_factory=dict)  # (journal, num) → [debit, credit, first line]
    bank_months: dict[str, int] = field(default_factory=dict)  # "2025-03" → net 512 movement (cents)
    bank_opening: int = 0
    customers: dict[str, Tier] = field(default_factory=dict)
    suppliers: dict[str, Tier] = field(default_factory=dict)
    debit_total: int = 0
    credit_total: int = 0


def _tier(book: dict, key: str, label: str) -> Tier:
    t = book.get(key)
    if t is None:
        t = book[key] = Tier(key, label or key)
    elif label and t.label == t.key:
        t.label = label
    return t


def _lines(path: Path):
    """(encoding, line iterator) without reading the whole file."""
    with open(path, "rb") as fh:
        raw = fh.read(SAMPLE)
    enc = _decode_choice(raw)
    fh = open(path, "rb")  # noqa: SIM115 - closed by the generator below
    text = io.TextIOWrapper(fh, encoding=enc, errors="replace", newline="")

    def gen():
        try:
            yield from text
        finally:
            text.close()

    return enc, gen()


def read_fec(path: Path, name: str | None = None, *, max_lines: int = MAX_LINES) -> Ledger:
    """One streaming pass over the FEC at ``path``. Raises ``LedgerError``."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as e:
        raise LedgerError("empty", "Le fichier est illisible.", "The file cannot be read.") from e
    if size > MAX_BYTES:
        raise LedgerError("too_long", "Ce FEC dépasse 80 Mo : Bird lit jusqu'à 200 000 lignes.",
                          "This FEC is over 80 MB: Bird reads up to 200,000 lines.")  # fmt: skip
    enc, it = _lines(path)
    return read_lines(it, name or path.name, encoding=enc, max_lines=max_lines)


def read_text(text: str, name: str = "fec.txt", *, max_lines: int = MAX_LINES) -> Ledger:
    return read_lines(io.StringIO(text), name, encoding="utf-8", max_lines=max_lines)


def read_lines(it, name: str, *, encoding: str = "utf-8", max_lines: int = MAX_LINES) -> Ledger:
    led = Ledger(name, encoding=encoding)
    header = None
    for raw in it:
        if raw.strip():
            header = _split_header(raw)
            break
    if header is None:
        raise LedgerError("not_fec", "Ce fichier n'a pas l'en-tête d'un FEC (JournalCode, EcritureDate, CompteNum…).",
                          "This file does not have a FEC header (JournalCode, EcritureDate, CompteNum…).")  # fmt: skip
    sep, names = header
    led.separator = sep
    idx = {n: i for i, n in enumerate(names) if n}
    led.variant = "debit_credit" if "debit" in idx and "credit" in idx else "amount_sens"
    width = len(names)
    line_no = 1
    for raw in it:
        line_no += 1
        row = raw.rstrip("\r\n")
        if not row.strip():
            continue
        led.lines += 1
        if led.lines > max_lines:
            raise LedgerError("too_long", f"Ce FEC dépasse {max_lines:,} lignes : Bird en lit {max_lines:,} au plus."
                              .replace(",", " "),
                              f"This FEC has more than {max_lines:,} lines: Bird reads up to {max_lines:,}.")  # fmt: skip
        cells = row.split(sep)
        if len(cells) < width - 2:  # a short line (a label holding the separator is rarer: kept when it fits)
            led.skipped.append(line_no)
            continue
        get = lambda k, cells=cells: cells[idx[k]].strip() if k in idx and idx[k] < len(cells) else ""  # noqa: E731
        try:
            if led.variant == "debit_credit":
                debit, credit = cents(get("debit")), cents(get("credit"))
            else:
                amt, sens = cents(get("amount")), get("sens").upper()[:1]
                debit, credit = (amt, 0) if sens in ("D", "+", "1") else (0, amt)
        except ValueError:
            led.skipped.append(line_no)
            continue
        date = parse_date(get("date"))
        account = get("account").replace(" ", "")
        journal = get("journal") or "?"
        if not account or date is None:
            led.skipped.append(line_no)
            continue
        _add(led, line_no, journal, get("journal_lib"), get("num") or f"L{line_no}", date, account,
             get("account_lib"), get("aux"), get("aux_lib"), debit, credit)  # fmt: skip
    if led.lines == 0 or led.start is None:
        raise LedgerError("empty", "Ce FEC ne contient aucune écriture.", "This FEC holds no entry.")
    return led


def is_opening(journal: str, journal_lib: str) -> bool:
    j = journal.upper().replace(" ", "")
    return j in OPENING or "nouveau" in _norm(journal_lib) or "nouveaux" in _norm(journal_lib)


def _add(led: Ledger, line_no: int, journal: str, journal_lib: str, num: str, date: dt.date, account: str,
         account_lib: str, aux: str, aux_lib: str, debit: int, credit: int) -> None:  # fmt: skip
    net = debit - credit
    led.debit_total += debit
    led.credit_total += credit
    led.start = date if led.start is None or date < led.start else led.start
    led.end = date if led.end is None or date > led.end else led.end
    led.balances[account] = led.balances.get(account, 0) + net
    if account_lib and account not in led.account_labels:
        led.account_labels[account] = account_lib
    j = led.journals.get(journal)
    if j is None:
        j = led.journals[journal] = {"label": journal_lib, "debit": 0, "credit": 0, "lines": 0, "entries": set(),
                                     "opening": is_opening(journal, journal_lib)}  # fmt: skip
    j["debit"] += debit
    j["credit"] += credit
    j["lines"] += 1
    j["entries"].add(num)
    e = led.entries.get((journal, num))
    if e is None:
        led.entries[(journal, num)] = [debit, credit, line_no]
    else:
        e[0] += debit
        e[1] += credit
    opening = j["opening"]
    if account.startswith("512"):
        if opening:
            led.bank_opening += net
        led.bank_months[f"{date.year:04d}-{date.month:02d}"] = led.bank_months.get(f"{date.year:04d}-{date.month:02d}", 0) + net
    for prefix, book, invoiced in (("411", led.customers, debit), ("401", led.suppliers, credit)):
        if account.startswith(prefix):
            key = aux or account
            t = _tier(book, key, aux_lib or account_lib)
            t.balance += net
            t.lines += 1
            if not opening:
                t.amount += invoiced
                t.paid += credit if prefix == "411" else debit
                if invoiced > t.biggest:
                    t.biggest, t.biggest_line = invoiced, line_no


__all__ = ["MAX_LINES", "Ledger", "LedgerError", "Tier", "cents", "detect", "detect_text", "is_opening", "parse_date",
           "read_fec", "read_lines", "read_text"]  # fmt: skip
