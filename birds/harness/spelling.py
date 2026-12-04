"""A misspelt famous name, resolved; any other look-alike stays a question (owner report 04/12/2026).

Live on askbird.io, « Qui était george brassen ? »: Wikipedia suggested « Georges Brassens », but the person rule of
02/12/2026 (« Arthur Dubrou » must never become « arthur du roi ») turned every other name into a chip, the web search
for the exact misspelling found nothing, and the answer said it knew nothing of one of the most famous French
singers. What tells a typo from another person's real name is not the spelling alone (« Bernardi » and « Bernard »
both exist) but the two together:

- ``typo_of``: the same words, each one or two letters away (a dropped « s », a swapped pair, a missing « h »,
  an accent): « george brassen » / « Georges Brassens », « victor ugo » / « Victor Hugo », « einstien » /
  « Einstein », « marseil » / « Marseille ». Never a word split or merged (« Dubrou » / « du Roi »), never a longer
  surname (« Dupont » / « Dupontel »);
- ``famous``: the page Wikipedia proposes is read in at least ``FAMOUS`` language editions (Wikidata sitelinks):
  « Georges Brassens » (~70), never a homonym few people outside a town know. A private individual with a name one
  letter from a celebrity's keeps the question chip (``entity._lookup``).

The card then says it lightly (« Georges Brassens (orthographe corrigée) ») and a chip offers the exact spelling
(``agent.person_chips``); a web search the model runs later this turn tries the corrected form too (``swap``).
Pure functions, no I/O.
"""

from __future__ import annotations

import re
import unicodedata

FAMOUS = 30  # Wikipedia language editions (Wikidata sitelinks) that make a name well known beyond a country
_TAIL = re.compile(r"\s*\([^)]*\)\s*$")
_NOT_WIKIPEDIA = {"commonswiki", "specieswiki", "metawiki", "wikidatawiki", "mediawikiwiki", "sourceswiki",
                  "outreachwiki", "wikimaniawiki", "foundationwiki", "incubatorwiki"}  # fmt: skip


def fold(s: str) -> str:
    t = unicodedata.normalize("NFKD", str(s or "").replace("’", "'")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def edits(a: str, b: str) -> int:
    """Optimal string alignment distance: insertions, deletions, substitutions and swaps of two neighbours."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    prev2: list[int] = []
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[lb]


def _budget(word: str) -> int:
    """Letters a word may be off by: none for 1-2 letters, one up to 6, two from 7 (« marseil » / « marseille »)."""
    n = len(word)
    return 0 if n <= 2 else 1 if n <= 6 else 2


def typo_of(asked: str, title: str) -> bool:
    """« george brassen » for « Georges Brassens »: the same number of words, each within its budget, three letters
    at most in all, and not the same name (that is no correction). A disambiguation tail is not compared."""
    a, b = fold(asked).split(), fold(_TAIL.sub("", str(title or ""))).split()
    if not a or len(a) != len(b) or a == b:
        return False
    total = 0
    for x, y in zip(a, b, strict=True):
        d = edits(x, y)
        if d > _budget(min(x, y, key=len)):
            return False
        silent_h = (x == y[1:] and y[0] == "h") or (y == x[1:] and x[0] == "h")  # « ugo » / « hugo »
        if d and not silent_h and (x[0] != y[0] or min(len(x), len(y)) <= 3):
            return False  # the first letter is right in a typo, and a word of three letters is too short to tell
        total += d
    return 0 < total <= 3


def wiki_reach(entity: dict | None) -> int:
    """How many Wikipedia language editions have a page on a Wikidata item (its sitelinks, other wikis aside)."""
    links = (entity or {}).get("sitelinks") or {}
    return sum(1 for k in links if re.fullmatch(r"[a-z_]{2,20}wiki", k) and k not in _NOT_WIKIPEDIA)


def famous(entity: dict | None) -> bool:
    return wiki_reach(entity) >= FAMOUS


def variants(name: str, limit: int = 6) -> list[str]:
    """Titles a misspelt name may mean when Wikipedia's own suggestion is silent: each word with its final « s »
    added or taken away (« george brassen » → « Georges Brassens »), capitalised as a title. Never the name itself."""
    words = [w for w in str(name or "").split() if w]
    if not words or len(words) > 4:
        return []
    choices = []
    for w in words:
        alt = w[:-1] if len(w) > 3 and w[-1] in "sS" else w + "s" if len(w) > 2 and w.isalpha() else w
        choices.append([w, alt] if alt != w else [w])
    out: list[str] = []

    def walk(i: int, acc: list[str]) -> None:
        if len(out) >= limit:
            return
        if i == len(choices):
            title = " ".join(x[:1].upper() + x[1:] for x in acc)
            if fold(title) != fold(name) and title not in out:
                out.append(title)
            return
        for c in reversed(choices[i]):  # the changed word first: « Georges Brassens » before « George Brassens »
            walk(i + 1, acc + [c])

    walk(0, [])
    return out


def swap(query: str, asked: str, title: str) -> str:
    """``query`` with the misspelt name replaced by the corrected one (« "george brassen" chansons » →
    « "Georges Brassens" chansons »), or '' when the query does not hold the misspelt name."""
    want = fold(asked).split()
    clean = _TAIL.sub("", str(title or "")).strip()
    if not want or not clean:
        return ""
    tokens = re.findall(r"[\w'’-]+|[^\w\s]+|\s+", str(query or ""))
    words = [(i, fold(t)) for i, t in enumerate(tokens) if re.match(r"[\w]", t)]
    for k in range(len(words) - len(want) + 1):
        if [w for _, w in words[k:k + len(want)]] == want:
            first, last = words[k][0], words[k + len(want) - 1][0]
            return "".join(tokens[:first]) + clean + "".join(tokens[last + 1:])
    return ""


# the chip « Je cherchais bien « george brassen » » (agent.person_chips) sends this prompt: that turn, the user's
# spelling is the one searched, never corrected again (review of 04/12/2026)
_EXACT = re.compile(r"[«\"]\s*([^«»\"]{2,80}?)\s*[»\"][^\n]{0,60}?\b(?:avec\s+cette\s+orthographe\s+exacte|"
                    r"exact\s+spelling|orthographe\s+exacte)", re.I)  # fmt: skip


def exact_request(request: str) -> str:
    """The name the user asked to search as written (« Cherche « george brassen » sur le web, avec cette orthographe
    exacte »), or ''."""
    m = _EXACT.search(str(request or ""))
    return m.group(1).strip() if m else ""


def keeps(request: str, name: str) -> bool:
    """The user asked for ``name`` with its exact spelling this turn: no correction of it."""
    exact = exact_request(request)
    return bool(exact) and fold(exact) == fold(name)
