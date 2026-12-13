"""Keep matching text in its original OOXML runs, including hyperlinks and local formatting."""

from bisect import bisect_right
from difflib import SequenceMatcher
from itertools import accumulate


def _nearby(old, text):
    """Bounded Myers diff for small corrections far apart in long or repetitive paragraphs.

    Track the furthest reachable position on each diagonal i-j, and the matching stretches
    along that path. Limit both the number of inserted/deleted characters and the scan work.
    A large paste still goes through the bounded fallback below.
    """
    limit = 128
    if abs(len(old) - len(text)) > limit:
        return None
    remaining = 1_000_000
    paths = {1: (0, ())}
    for edits in range(limit + 1):
        for k in range(-edits, edits + 1, 2):
            if k == -edits or (k < edits and paths[k - 1][0] < paths[k + 1][0]):
                i, spans = paths[k + 1]  # insertion
            else:
                i, spans = paths[k - 1]
                i += 1  # deletion
            start = i
            while i < len(old) and i - k < len(text) and old[i] == text[i - k]:
                i += 1
            if i > start:
                remaining -= i - start
                if remaining < 0:
                    return None
                spans = (*spans, (start, start - k, i - start))
            if i == len(old) and i - k == len(text):
                return spans
            paths[k] = i, spans
    return None


def matches(old: str, text: str) -> list[tuple[int, int, int]]:
    """(old offset, new offset, length) including the final zero-length sentinel."""
    end = (len(old), len(text), 0)
    if len(text) >= 200 and (spans := _nearby(old, text)) is not None:
        # SequenceMatcher's default "autojunk" heuristic discards frequent characters
        # at 200 characters, which can empty an unchanged link between two edits.
        return [*spans, end]
    if len(old) * len(text) <= 1_000_000:
        return SequenceMatcher(None, old, text).get_matching_blocks()
    start = tail = 0
    size = min(len(old), len(text))
    while start < size and old[start] == text[start]:
        start += 1
    while tail < size - start and old[-1 - tail] == text[-1 - tail]:
        tail += 1
    spans = [(0, 0, start)] if start else []
    if tail:
        spans.append((len(old) - tail, len(text) - tail, tail))
    return [*spans, end]


def rewrite(parts: list[str], text: str) -> list[str]:
    """Return one string per source run. Keep one boundary per run, not an owner for each character."""
    old = "".join(parts)
    if not old or len(parts) == 1:
        return [text, *parts[1:]]
    ends = list(accumulate(map(len, parts)))
    pieces = [[] for _ in parts]
    i = j = 0
    for start, at, length in matches(old, text):
        if at > j:
            pieces[bisect_right(ends, min(i, len(old) - 1))].append(text[j:at])
        pos = start
        while pos < start + length:
            owner = bisect_right(ends, pos)
            stop = min(ends[owner], start + length)
            pieces[owner].append(old[pos:stop])
            pos = stop
        i, j = start + length, at + length
    return ["".join(chunks) for chunks in pieces]
