"""Reading the bytes of a text file whatever its encoding: UTF-8 (with or without BOM), UTF-16 and UTF-32 (with a
BOM, or UTF-16 without one, recognised by its NUL bytes), Windows-1252 and Latin-1.

Exports of business software are often UTF-16 (« Liste-Vols-Aerogest-Logbook.csv », owner's report 04/12/2026):
read as an 8-bit text, every other byte is a NUL and the columns show as « D□a□t□e ». ``decode_bytes`` reads them
right; ``clean_text`` repairs a text that was already decoded the wrong way (an older app, another client): when
every character is a byte, the original bytes are recovered and read again; otherwise the NULs and the remains of a
BOM are taken out. The text is always NFC (« é » one character, as typed), with no NUL.
"""

from __future__ import annotations

import codecs
import unicodedata
from pathlib import Path

SAMPLE = 8192
_BOMS = (  # longest first: the UTF-32 LE BOM starts with the UTF-16 LE one
    (codecs.BOM_UTF32_LE, "utf-32-le", "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32-be", "utf-32"),
    (codecs.BOM_UTF8, "utf-8", "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le", "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16-be", "utf-16"),
)


def _plausible(text: str, strict: bool) -> bool:
    """Whether a wide (UTF-16 / UTF-32) reading gives real text, whatever its script (Latin, Cyrillic, Greek, CJK):
    no control character but tab and line ends, (almost) no U+FFFD, lone surrogate, private-use or unassigned code
    point. ``strict`` (the bytes are valid UTF-8 too, so either reading could be right): not one."""
    t = text[:4000]
    if not t:
        return False
    bad = sum(1 for ch in t if (ch < " " and ch not in "\t\r\n") or ch == "\x7f" or ch == "\ufffd"
              or unicodedata.category(ch) in ("Cs", "Co", "Cn"))  # fmt: skip
    return bad == 0 if strict else bad <= 0.01 * len(t)


def _nul_guess(raw: bytes) -> str | None:
    """'utf-16-le' / 'utf-16-be' / 'utf-32-le' / 'utf-32-be' for BOM-less wide text, from where its NUL bytes are.
    Latin text in UTF-16 is half NULs; Cyrillic or CJK has NULs only at its ASCII (« ; », digits, line ends), but
    always on the same side: that is the evidence, and ``_plausible`` checks the reading."""
    s = raw[:SAMPLE]
    nuls = s.count(0)
    if len(s) < 4 or nuls < max(2, 0.02 * len(s)):
        return None
    n4 = len(s) // 4 * 4
    if n4 >= 8:
        quads = [s[i : i + 4] for i in range(0, n4, 4)]
        le32 = sum(q[1] == 0 and q[2] == 0 and q[3] == 0 for q in quads)
        be32 = sum(q[0] == 0 and q[1] == 0 and q[2] == 0 for q in quads)
        if le32 >= 0.9 * len(quads):
            return "utf-32-le"
        if be32 >= 0.9 * len(quads):
            return "utf-32-be"
    even = sum(1 for i in range(0, len(s) - 1, 2) if s[i] == 0)
    odd = sum(1 for i in range(1, len(s), 2) if s[i] == 0)
    if odd >= 0.9 * nuls and odd >= max(2, 4 * even):
        return "utf-16-le"
    if even >= 0.9 * nuls and even >= max(2, 4 * odd):
        return "utf-16-be"
    return None


# a legacy East Asian encoding read as Windows-1252 is mostly accented noise: tried strictly, kept when CJK
_LEGACY = ("cp932", "gb18030", "big5", "euc_kr")


def _cjk_share(text: str) -> float:
    wide = [ch for ch in text if ord(ch) > 0x7F and not ch.isspace()]
    if not wide:
        return 0.0
    cjk = sum(1 for ch in wide if 0x3000 <= ord(ch) <= 0x9FFF or 0xAC00 <= ord(ch) <= 0xD7AF or
              0xFF00 <= ord(ch) <= 0xFFEF)  # fmt: skip
    return cjk / len(wide)


def doubtful(text: str) -> bool:
    """A Windows-1252 / Latin-1 reading that does not look like a Western text (many C1 controls, more symbols than
    accented letters): the encoding is a guess, the data card says so."""
    t = text[:20000]
    high = [ch for ch in t if ord(ch) > 0x7F]
    if len(high) < 8:
        return False
    letters = sum(1 for ch in high if ch.isalpha() and 0xC0 <= ord(ch) <= 0x17F)
    return letters < 0.6 * len(high)


def looks_binary(raw: bytes, text: str | None = None) -> bool:
    """A file that is not text at all (a ZIP, an image, a PDF renamed « .csv », random bytes): never a table."""
    head = bytes(raw[:8])
    if head.startswith((b"PK\x03\x04", b"\x89PNG", b"%PDF", b"GIF8", b"\xff\xd8\xff", b"\x1f\x8b", b"7z\xbc\xaf",
                        b"Rar!", b"\xd0\xcf\x11\xe0", b"BZh", b"\x00\x00\x01\x00", b"RIFF", b"OggS", b"ID3")):  # fmt: skip
        return True
    t = (text if text is not None else decode_bytes(raw)[0])[:20000]
    if not t:
        return False
    bad = sum(1 for ch in t if (ch < " " and ch not in "\t\r\n\f") or 0x80 <= ord(ch) <= 0x9F or ch == "\ufffd")
    return bad > 0.01 * len(t)


def decode_bytes(raw: bytes, _again: bool = True) -> tuple[str, str]:
    """(text, encoding) of a file's bytes. ``encoding`` names what was read: utf-8, utf-16, utf-32, windows-1252 or
    latin-1. Never raises; the text is NFC, without BOM or NUL."""
    raw = bytes(raw or b"")
    for bom, codec, name in _BOMS:
        if raw.startswith(bom):
            return _tidy(raw[len(bom) :].decode(codec, errors="replace")), name
    wide = _nul_guess(raw)
    if wide:
        text = raw[: len(raw) - len(raw) % (4 if "32" in wide else 2)].decode(wide, errors="replace")
        # ASCII in UTF-16 is valid UTF-8 too (NUL is a character): then not one character may be odd, so a UTF-8
        # text holding NULs (UTF-16 read with replacement, saved again) is never taken for UTF-16
        try:
            raw.decode("utf-8")
            strict = True
        except UnicodeDecodeError:
            strict = False
        if _plausible(text, strict):
            return _tidy(text), wide[:6]
    try:
        text = raw.decode("utf-8")
        # UTF-16 read as 8-bit then saved as UTF-8 (« ÿþD\x00a\x00t\x00e »): recovered by clean_text
        return (clean_text(text) if _again else _tidy(text)), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        text, enc = raw.decode("cp1252"), "windows-1252"
    except UnicodeDecodeError:
        text, enc = raw.decode("latin-1"), "latin-1"
    if doubtful(text):  # Shift-JIS, GBK, Big5, EUC-KR: accented noise in 8-bit, read right when strictly valid
        for codec in _LEGACY:
            try:
                other = raw.decode(codec)
            except UnicodeDecodeError:
                continue
            if _cjk_share(other) >= 0.7 and _plausible(other, strict=False):
                return _tidy(other), codec.replace("_", "-")
    return _tidy(text), enc


def clean_text(text: str) -> str:
    """``text`` without BOM or NUL, in NFC. A UTF-16 text read as 8-bit (NULs between the letters) is recovered
    whole when each character is still one byte (read as Windows-1252 or Latin-1); after a UTF-8 reading with
    replacement (« Lieu D\ufffdpart »), the letters that were lost stay lost, the NULs and the BOM's remains go."""
    if text and text.count("\x00") >= 0.2 * len(text):
        raw = b""
        for enc in ("cp1252", "latin-1"):
            try:
                raw = text.encode(enc)
                break
            except UnicodeEncodeError:
                continue
        if raw:
            again, enc = decode_bytes(raw, _again=False)
            if enc in ("utf-16", "utf-32"):
                return again
    return _tidy(text)


def _tidy(text: str) -> str:
    if not text:
        return ""
    if "\x00" in text:
        text = text.replace("\x00", "")
        # a UTF-16 BOM read as UTF-8 with replacement: « \ufffd\ufffd » before the first header
        stripped = text.lstrip("\ufffd")
        if len(text) - len(stripped) in (1, 2, 4):
            text = stripped
    return unicodedata.normalize("NFC", text.lstrip("\ufeff"))


def read_text(path: Path | str, limit: int | None = None) -> str:
    """The text of a file on disk, whatever its encoding (at most ``limit`` bytes read)."""
    p = Path(path)
    with p.open("rb") as fh:
        raw = fh.read() if limit is None else fh.read(limit)
    return decode_bytes(raw)[0]


__all__ = ["clean_text", "decode_bytes", "doubtful", "looks_binary", "read_text"]
