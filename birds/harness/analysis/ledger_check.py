"""Every figure of a commentary is found in the engine's output, or its sentence goes (generic, reusable).

``reconcile_figures(text, allowed)`` splits a model's commentary into sentences and list lines, keeps those whose
every number is found among ``allowed`` (with the rounding a reader writes: « 8 500 € » → « 8,5 k€ », « 63 jours »
for 63.5, a share in %), and drops the others. It returns the kept text with the counts, so a card can say « 6
chiffres sur 6 retrouvés ». Built on ``analysis.verify`` (the same tolerance as the data card); it knows nothing of
accounting: any module with a deterministic result can call it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from birds.harness.analysis.verify import check_numbers, numbers_in

_SENTENCE = re.compile(r"(?<=[.!?])[ \t]+(?=[A-ZÀ-ÖØ-Þ«*\d])")


@dataclass
class Reconciled:
    text: str  # the commentary without the sentences that carried an unmatched figure
    figures: int = 0  # figures written in the kept text that count (not « 3 premiers », not a bare year)
    matched: int = 0  # figures of the whole commentary found in ``allowed``
    unmatched: list[str] = field(default_factory=list)  # as written
    dropped: int = 0  # sentences or lines taken out

    @property
    def clean(self) -> bool:
        return not self.unmatched


def counted(text: str, extra_ok: int = 12) -> int:
    """How many figures of ``text`` a check counts (small bare counts and years are not figures)."""
    n = 0
    for v, raw in numbers_in(text):
        bare = not re.search(r"[%€$£]|\d\s?(?:k|M|Md)\b|[.,]\d", raw)
        if bare and float(v).is_integer() and (0 <= v <= extra_ok or 1900 <= v <= 2100):
            continue
        n += 1
    return n


def reconcile_figures(text: str, allowed, request: str = "") -> Reconciled:
    """(see the module). ``request``: the user's own words, whose figures may be quoted back. The text keeps its
    lines (a list stays a list); a line whose every sentence went is taken out."""
    lines_out, unmatched, matched, dropped = [], [], 0, 0
    for line in (text or "").split("\n"):
        if not line.strip():
            lines_out.append("")
            continue
        kept = []
        for p in _SENTENCE.split(line):
            bad = check_numbers(p, allowed, request)
            total = counted(p)
            if bad:
                unmatched += bad
                matched += max(0, total - len(bad))
                dropped += 1
            else:
                matched += total
                kept.append(p)
        if kept:
            lines_out.append(" ".join(kept))
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines_out)).strip()
    return Reconciled(out, counted(out), matched, unmatched, dropped)


__all__ = ["Reconciled", "counted", "reconcile_figures"]
