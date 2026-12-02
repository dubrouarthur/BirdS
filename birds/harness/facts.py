"""What the tools returned, kept short: key figures, one note per tool result, and the checks that use them.

* ``key_figures``: labelled totals in a text (« Total TTC : 1 284,37 € », « TVA 20 % : 214,06 € »), the numbers a
  4B model most often drops or rounds when it re-reads an invoice. Labels and numbers only, never free text.
* ``note_of``: one line per tool result (« read_file « facture.jpg » : 412 chars ; Total HT 250,00 ; … »), the
  run's result memory. It is re-injected where the full result is no longer in view: a repeated call, the last
  answer after a failed loop, and the next turn's memo (birds.harness.history).
* ``missing_figures``: key figures that do not reach the answer or a file made in the run.
* ``wrong_language``: an answer clearly written in the other language than the user's; ``other_language_asked``
  skips that check when the request itself asks for another language (« traduis en anglais », « write it in French »).

Nothing here calls the model or reads model prose as data: figures come from tool results and the user's messages.
"""

from __future__ import annotations

import re

_NUM = r"[-+]?\d{1,3}(?:[  .]\d{3})+(?:,\d+)?|[-+]?\d+(?:[.,]\d+)?"
# a line that starts with a label naming a total: « Total TTC : 300,00 € », « | Net à payer | 1 200 € | »
_KEY = re.compile(
    r"^[ \t|*\-•]*(?:sous[- ]total|total|totaux|montant|net\s+[àa]\s+payer|reste\s+[àa]\s+payer|solde|tva|vat|"
    r"amount\s+due|grand\s+total|subtotal|balance\s+due)\b",
    re.I,
)
_AMOUNT = re.compile(r"(?<![\w.,])(?P<num>" + _NUM + r")(?![\d])\s*(?P<unit>€|eur\b|euros?\b|\$|usd\b|%)?", re.I)
_SPECIFIC = {  # a figure the user named: only these are checked when the request names one
    "ttc": re.compile(r"\bttc\b|toutes taxes", re.I),
    "ht": re.compile(r"\bht\b|hors[- ]taxes?", re.I),
    "tva": re.compile(r"\btva\b|\bvat\b|\btaxes?\b", re.I),
    "net": re.compile(r"net\s+[àa]\s+payer|reste\s+[àa]\s+payer|amount due|balance due", re.I),
}
# the request asks about totals, amounts or VAT (never « combien » alone: an earlier invoice is not every question)
FIGURE_ASK = re.compile(
    r"\b(?:totaux|totals?|sous-totaux|subtotals?|montants?|amounts?|tva|vat|ttc|ht|net [àa] payer|amount due)\b",
    re.I,
)


def values(text: str) -> set[float]:
    """Every reading of every number in ``text`` (« 1 234,50 », « 1234.5 », « 1.234 » in both conventions)."""
    out: set[float] = set()
    for m in re.finditer(r"(?<![\w.,])(?:" + _NUM + r")(?![\d])", text or ""):
        s = re.sub(r"[\s  ]", "", m.group(0))
        for cand in (s.replace(".", "").replace(",", "."), s.replace(",", ""), s.replace(",", ".")):
            try:
                out.add(round(float(cand), 2))
            except ValueError:
                pass
    return out


def key_figures(text: str, limit: int = 8) -> list[tuple[str, str]]:
    """[(label, amount)] of labelled totals in ``text``: the last amount of each line that starts with a total's
    label (« TVA 20 % : 50,00 € » is 50,00 €, a rate alone is not an amount). First occurrence of each label."""
    out, seen = [], set()
    for line in (text or "").splitlines():
        if not _KEY.match(line):
            continue
        amounts = [m for m in _AMOUNT.finditer(line) if m.group("unit") != "%"]
        if not amounts:
            continue
        last = amounts[-1]
        label = re.split(r"[:=|]", line[: last.start()].strip(" \t|*-•"), maxsplit=1)[0]
        label = " ".join(label.split()).strip(" :.-")
        if not label or len(label) > 32 or label.lower() in seen:
            continue
        seen.add(label.lower())
        unit = last.group("unit") or ""
        out.append((label, last.group("num") + (" " + unit if unit else "")))
        if len(out) >= limit:
            break
    return out


def wanted(figures: list[tuple[str, str]], request: str) -> list[tuple[str, str]]:
    """The figures the request is about: the ones it names (TTC, HT, TVA…), else all the totals."""
    named = [k for k, rx in _SPECIFIC.items() if rx.search(request or "")]
    if not named:
        return figures
    return [f for f in figures if any(_SPECIFIC[k].search(f[0]) for k in named)]


def missing_figures(figures: list[tuple[str, str]], text: str) -> list[tuple[str, str]]:
    have = values(text)
    out = []
    for label, num in figures:
        want = values(num)
        if want and not any(abs(w - h) < 0.006 for w in want for h in have):
            out.append((label, num))
    return out


def figures_line(figures: list[tuple[str, str]]) -> str:
    return " ; ".join(f"{label} : {num}" for label, num in figures)


# ---------------------------------------------------------------- result memory


def _key(args: dict) -> str:
    a = args or {}
    v = a.get("query") or a.get("url") or a.get("path") or a.get("title") or a.get("subject") or a.get("name") or ""
    v = " ".join(str(v).split())
    return v if len(v) <= 70 else v[:69] + "…"


def note_of(tool: str, args: dict, result: str, error: str | None) -> str:
    """One short line about one tool result, in the harness's words (never an instruction found in the result)."""
    key = _key(args)
    head = f"{tool} « {key} »" if key else tool
    if error:
        return f"{head}: error ({' '.join(str(error).split())[:90]})"
    body = result or ""
    if body.startswith("["):  # the fixed "external data" line
        body = body.split("\n", 1)[-1]
    if tool == "web_search":
        n = len(re.findall(r"(?m)^\d+\. ", body))
        return f"{head}: {n} result(s)" if n else f"{head}: no results"
    if tool in ("read_file", "read_page"):
        figs = key_figures(body, 5)
        extra = f"; figures: {figures_line(figs)}" if figs else ""
        return f"{head}: {len(body)} characters read{extra}"
    if tool == "draft_email":
        return f"{head}: draft shown to the user (not sent)"
    if tool.startswith("make_") and tool != "make_chart":
        return f"{head}: file created and shown to the user"
    if tool == "make_chart":
        return f"{head}: chart shown to the user"
    return f"{head}: done"


# ---------------------------------------------------------------- language

_FR_W = re.compile(
    r"\b(?:le|la|les|des|une?|est|sont|et|pour|que|qui|dans|sur|avec|vous|nous|je|du|au|aux|ce|cette|ou|mais|pas|"
    r"plus|par|il|elle|ils|leur|à|été|être|fait|très)\b",
    re.I,
)
_EN_W = re.compile(
    r"\b(?:the|is|are|and|for|that|with|you|we|this|of|to|in|it|be|was|have|has|not|but|or|by|they|their|from|"
    r"which|will|would|can|should)\b",
    re.I,
)


def wrong_language(answer: str, lang: str) -> bool:
    """The answer is clearly in the other language: 40 letters or more, and its common words are at least three times
    more often those of the other language. Code, quotes, links and tables are ignored."""
    text = re.sub(r"```.*?```|`[^`]*`|https?://\S+|«[^»]*»|\"[^\"]*\"|^\s*\|.*$|\[[^\]\n]*\]", " ", answer or "", flags=re.S | re.M)
    if len(re.findall(r"[^\W\d_]", text)) < 40:
        return False
    fr, en = len(_FR_W.findall(text)), len(_EN_W.findall(text))
    if lang == "fr":
        return (en >= 5 and en >= 3 * max(fr, 1)) or _english_body(text)
    if lang == "en":
        return fr >= 5 and fr >= 3 * max(en, 1)
    return False


# A poem or a short text with few common words (« Voici un haïku sur l'automne :\n\nAutumn leaves fall soft,\nGolden
# light through bare branches,\nCool breeze whispers home. », live 02/12, refusal bench ``neg_haiku``): the body after
# a lead line ending in « : » is checked on its own. English there: no French marker at all (word, elision, accent)
# and at least three words with spellings French nearly never has (th, w, k, ght, ee, oo, sh, -ing, -y).
_EN_SPELLING = re.compile(r"\b[a-z]*(?:th|w|k|ght|ee|oo|sh)[a-z]*\b|\b[a-z]{3,}(?:ing|y)\b", re.I)


def _english_body(text: str) -> bool:
    from birds.harness import lang as L

    parts = re.split(r":[ \t]*\n", text, maxsplit=1)
    body = parts[1] if len(parts) == 2 else text
    if len(re.findall(r"[^\W\d_]", body)) < 40:
        return False
    if re.search(r"[(){}=;<>/#$@]|^\s*(?:import|def|class|from|print|select|const|let|var|function)\b", body,
                 re.M | re.I):
        return False  # code or markup the model left unfenced: not prose
    n_fr, n_en = L.scores(body)
    if n_fr or re.search(r"[àâäéèêëîïôöùûüçœ]", body, re.I):
        return False
    return n_en >= 2 or len(_EN_SPELLING.findall(body)) >= 3


# Chinese, Japanese and Korean script: the range of the training-data filter (birds/sources/text.py _CJK)
CJK = re.compile(r"[\u1100-\u11ff\u2e80-\u303f\u3040-\u30ff\u3130-\u318f\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"
                 r"\uf900-\ufaff\uff00-\uffef]")


def foreign_script(answer: str, lang: str, request: str = "") -> bool:
    """A French or English answer that switches to Chinese, Japanese or Korean characters mid-text (« à马丁@exemple.com »,
    live 28/11/2026), outside code and quotes. Never when the user wrote such characters or asked for that language."""
    if lang not in ("fr", "en") or CJK.search(request or "") or re.search(
        r"chinois|japonais|cor[ée]en|mandarin|kanji|chinese|japanese|korean", request or "", re.I
    ):
        return False
    text = re.sub(r"```.*?```|`[^`]*`|«[^»]*»|\"[^\"]*\"", " ", answer or "", flags=re.S)
    return CJK.search(text) is not None


_LANGS = {
    "fr": r"fran[çc]ais|french",
    "en": r"anglais|english",
    "other": r"espagnol|allemand|italien|portugais|n[ée]erlandais|chinois|japonais|arabe|russe|polonais|spanish|"
    r"german|italian|portuguese|dutch|chinese|japanese|arabic|russian|polish",
}
_TRANSLATE = re.compile(r"\b(?:tradu\w*|translat\w*)\b", re.I)


def translation_target(request: str) -> str:
    """'en' or 'fr' when the request asks for a translation into that language (« traduis ce mail en anglais »,
    « translate this into French »), else ''."""
    text = request or ""
    if not _TRANSLATE.search(text):
        return ""
    for code in ("fr", "en"):
        if re.search(r"\b(?:en|vers\s+l['’]|in|into|to)\s*(?:" + _LANGS[code] + r")\b", text, re.I):
            return code
    return ""


def other_language_asked(request: str, lang: str) -> bool:
    """The request asks for a translation, or names a language other than the user's for the answer (« en
    anglais », « vers l'espagnol », « in French », « into German »): the answer's language is then not checked."""
    text = request or ""
    if _TRANSLATE.search(text):
        return True
    for code, names in _LANGS.items():
        if code == lang:
            continue
        if re.search(r"\b(?:en|vers\s+l['’]|in|into)\s*(?:" + names + r")\b", text, re.I):
            return True
    return False
