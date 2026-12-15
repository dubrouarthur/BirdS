"""Long conversations: the facts of the turns that leave the context, kept by the model and checked in code.

``history.window`` drops the oldest whole turns of a long conversation (coarse cuts, for the prefix cache) and stands
in for them with an extractive note: the first sentences of each request and answer, the files, sources and figures
of the memo. A fact said later in a message (« … et notre budget ne doit pas dépasser 1 450 € ») was lost with its
turn. Here the model reads each block of turns as it is cut and lists the facts the rest of the conversation may need
(what the person said of themselves and their project: constraints, figures, dates, names, decisions), in one short
structured call. Nothing it writes is trusted as such:

* every figure of a fact must be in the turn it cites (same digits, thousands separators aside);
* most of its words must be in that turn (accent- and inflection-tolerant; a third when its figures are all
  there): a fact is a restatement, never an idea;
* no link, no markup, no line break, a bounded length; at most ``MAX_FACTS`` per block; a fact citing a turn outside
  the block is dropped.

The facts of a block depend only on that block: the call is made once, when the cut moves, and its result is kept
(``_CACHE``, per cache salt), so the note, and so the prompt's prefix, stays byte for byte the same until the next
cut. Anything unusable (no endpoint, timeout, invalid JSON, every fact rejected) gives ``[]``: the extractive note
alone, as before. Measures: docs/measures/compaction-2026-12-10.md (scripts/compaction_eval.py).
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from contextlib import contextmanager

MAX_FACTS = 5  # per block of dropped turns
FACT_MIN, FACT_MAX = 12, 170  # characters of one fact
MAX_TOKENS = 420
BUDGET_S = 8.0  # one block's call, at most
MAX_CALLS = 2  # blocks summarised in one turn (more only after a restart with a long conversation: next turn)
USER_CHARS, ANSWER_CHARS, BLOCK_CHARS = 900, 500, 9000  # what the model reads of each turn, and of a block
WORD_SHARE = 0.6  # share of a fact's words that must be in its turn
FIGURE_WORD_SHARE = 0.3  # the same, for a fact whose figures are all in its turn
STOP = ["<|im_end|>", "<|endoftext|>"]
PREFIX = '{"facts":['
CACHE_SIZE = 512

_GUIDE = {
    "fr": (
        "Tu relis le début d'une longue conversation entre une personne et Bird. Ces tours vont sortir du contexte : "
        "note les faits que la suite pourrait demander. Ce que la personne a dit d'elle et de son projet : "
        "contraintes, chiffres, dates, noms, préférences, décisions prises. Pas les conseils généraux de Bird. "
        "Privilégie les dernières corrections de la personne. Recopie exactement les chiffres, noms de fichiers "
        "et versions. Au plus 5 faits, chacun en une phrase courte "
        "(moins de 150 caractères), avec le numéro du tour où il est dit. Aucun fait inventé ; s'il n'y a rien à "
        'garder, une liste vide. Réponds en JSON : {"facts": [{"turn": 1, "fact": "…"}]}.\n'
        "Exemple :\n"
        "Tour 1 — Personne : Je cherche un appartement à Lille. Mon budget est de 900 € par mois et j'ai un chat.\n"
        'Bird : Voici les quartiers à regarder… → {"facts": [{"turn": 1, "fact": "La personne cherche un '
        'appartement à Lille, budget 900 € par mois."}, {"turn": 1, "fact": "La personne a un chat."}]}'
    ),
    "en": (
        "You reread the start of a long conversation between a person and Bird. These turns are leaving the "
        "context: note the facts the rest of the conversation may need. What the person said about themselves and "
        "their project: constraints, figures, dates, names, preferences, decisions made. Not Bird's general advice. "
        "Prioritise the person's latest corrections. Copy figures, file names and versions exactly as written. "
        "At most 5 facts, each one short sentence (under 150 "
        "characters), with the number of the turn where it is said. No invented fact; if there is nothing to keep, "
        'an empty list. Answer in JSON: {"facts": [{"turn": 1, "fact": "…"}]}.\n'
        "Example:\n"
        "Turn 1 — Person: I'm looking for a flat in Leeds. My budget is £900 a month and I have a cat.\n"
        'Bird: Here are the areas to look at… → {"facts": [{"turn": 1, "fact": "The person is looking for a flat '
        'in Leeds, budget £900 a month."}, {"turn": 1, "fact": "The person has a cat."}]}'
    ),
}
_LABELS = {"fr": ("Tour", "Personne", "Bird"), "en": ("Turn", "Person", "Bird")}

_cache: OrderedDict[str, list[dict]] = OrderedDict()
_lock = threading.Lock()


def schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "facts": {
                "type": "array",
                "maxItems": MAX_FACTS,
                "items": {
                    "type": "object",
                    "properties": {
                        "turn": {"type": "integer", "minimum": 1},
                        "fact": {"type": "string", "minLength": FACT_MIN, "maxLength": FACT_MAX},
                    },
                    "required": ["turn", "fact"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["facts"],
        "additionalProperties": False,
    }


# ------------------------------------------------------------------ what the model reads


def _flat(text: str, limit: int, *, keep_end: bool = False) -> str:
    s = " ".join(str(text or "").replace("<", "‹").replace(">", "›").split())
    if keep_end and len(s) > limit:
        # A long brief often ends with a corrected target, limit or file name.
        tail = limit // 3
        return s[: limit - tail - 3].rstrip() + " … " + s[-tail:].lstrip()
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _strip_memo(text: str) -> str:
    """An answer without its memo (« [Mémo de ce tour — … ] »): the memo's files and sources are already in the note."""
    for head in ("[Mémo de ce tour — ", "[Memo of this turn — "):
        i = str(text or "").find(head)
        if i >= 0:
            text = text[:i]
    return str(text or "")


def turn_texts(turns: list[list[dict]]) -> list[tuple[str, str]]:
    """The person's words (without appended transcriptions) and Bird's answer, for checking a fact."""
    from birds.harness.history import before_transcript

    out = []
    for turn in turns:
        user = "\n".join(before_transcript(str(m.get("content") or "")) for m in turn if m.get("role") == "user")
        answer = "\n".join(_strip_memo(m.get("content") or "") for m in turn if m.get("role") == "assistant")
        out.append((user, answer))
    return out


def block_text(turns: list[list[dict]], first: int, lang: str) -> str:
    """The block as the model reads it: « Tour 3 — Personne : … / Bird : … », the person's words first and longer
    (the facts are mostly theirs), the whole block within BLOCK_CHARS."""
    lab = _LABELS["en" if lang == "en" else "fr"]
    texts = turn_texts(turns)
    per = max(240, min(USER_CHARS + ANSWER_CHARS, BLOCK_CHARS // max(1, len(texts))))
    u_cap, a_cap = int(per * 0.64), per - int(per * 0.64)
    lines = []
    for k, (user, answer) in enumerate(texts, first):
        request = _flat(user, u_cap, keep_end=True)
        lines.append(f"{lab[0]} {k} — {lab[1]} : {request}\n{lab[2]} : {_flat(answer, a_cap)}")
    return "\n\n".join(lines)


def messages(turns: list[list[dict]], first: int, lang: str = "fr") -> list[dict]:
    lg = "en" if lang == "en" else "fr"
    return [{"role": "system", "content": _GUIDE[lg]}, {"role": "user", "content": block_text(turns, first, lg)}]


# ------------------------------------------------------------------ checks


def _fold(text: str) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return s.replace("’", "'")


_GROUP = re.compile(r"(?<=\d)[   .,'](?=\d{3}(?!\d))")  # « 1 450 », « 25,000 », « 1.450 »: one number


def numbers(text: str) -> set[str]:
    """The numbers of ``text``, thousands separators removed, decimal comma read as a point."""
    s = _GROUP.sub("", str(text or ""))
    return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", s)}


_STOPWORDS = set(
    "avec dans pour mais plus tres tout tous toute toutes cette cela elle elles nous vous leur leurs sont etre avoir "
    "fait faire veut doit peut entre apres avant aussi comme sans sous chez dont quand quel quelle personne "
    "with from that this have will would they them their there what when which into about should could been "
    "were your than then also only over person bird".split()
)


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{4,}", _fold(text)) if w not in _STOPWORDS]


def grounded(fact: str, source: str) -> bool:
    """Every figure of ``fact`` is in ``source`` and most of its words too (first five letters: « allergique » is
    grounded by « allergie », « végétarien » by « végétarienne »)."""
    figures = numbers(fact)
    if not figures <= numbers(source):
        return False
    words = _words(fact)
    if not words:
        return False
    stems = {w[:5] for w in _words(source)}
    # a fact whose figures are all in the turn may name them in its own words (« budget maximum » for « ne pas
    # dépasser 2 300 € »); without a figure, most of its words must be the turn's
    share = FIGURE_WORD_SHARE if figures else WORD_SHARE
    return sum(w[:5] in stems for w in words) >= share * len(words)


def clean(fact: object) -> str:
    """One line, none of the note's separators or markup; '' when unusable."""
    # Strip emphasis without splitting identifiers like budget_annuel_v2.xlsx.
    s = re.sub(r"[*`#>|\[\]{}<]+|(?<!\w)_+|(?<!_)_+(?!\w)", " ", str(fact or ""))
    s = " ".join(s.split()).strip(" -–—•")
    s = s.replace("«", '"').replace("»", '"')
    if not FACT_MIN <= len(s) <= FACT_MAX or re.search(r"https?:|www\.|\.(?:com|fr|org)\b", s, re.I):
        return ""
    return s


def check(obj: object, turns: list[list[dict]], first: int) -> list[dict]:
    """The facts of the model's answer that pass every check: [{"turn": absolute number, "fact": str}]."""
    if not isinstance(obj, dict) or not isinstance(obj.get("facts"), list):
        return []
    texts = turn_texts(turns)
    latest: dict[str, dict] = {}
    for item in obj["facts"][: MAX_FACTS * 2]:
        if not isinstance(item, dict) or isinstance(item.get("turn"), bool) or not isinstance(item.get("turn"), int):
            continue
        k, fact = item["turn"], clean(item.get("fact"))
        if not fact or not first <= k < first + len(texts):
            continue
        user, answer = texts[k - first]
        if not grounded(fact, user + "\n" + answer):
            continue
        # _words is deliberately lossy for grounding. Never use it to identify duplicates:
        # numbers, negations, case and version suffixes can be the entire correction.
        key = fact.rstrip(" .!?…")
        if key not in latest or k > latest[key]["turn"]:
            latest[key] = {"turn": k, "fact": fact}
    return sorted(latest.values(), key=lambda entry: entry["turn"])[-MAX_FACTS:]


def parse(raw: str, prefix: str = "") -> object:
    """The model's JSON; ``prefix``: the start of the object was in the prompt (no structured outputs), the text
    continues it."""
    s = re.sub(r"^<think>.*?</think>\s*", "", (raw or "").strip(), flags=re.S)
    for text in (s, prefix + s) if prefix else (s,):
        i, j = text.find("{"), text.rfind("}")
        if i < 0 or j < i:
            continue
        try:
            obj = json.loads(text[i : j + 1])
        except ValueError:
            continue
        if not prefix or (isinstance(obj, dict) and "facts" in obj):
            return obj
    return None


# ------------------------------------------------------------------ the call


def key(turns: list[list[dict]], first: int, lang: str, salt: str | None = None) -> str:
    raw = json.dumps([salt or "", lang, first, turn_texts(turns)], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cached(k: str) -> list[dict] | None:
    with _lock:
        got = _cache.get(k)
        if got is not None:
            _cache.move_to_end(k)
        return got


def _keep(k: str, facts: list[dict]) -> None:
    with _lock:
        _cache[k] = facts
        _cache.move_to_end(k)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)


@contextmanager
def progress(on_status):
    """Report one transient phase per real reduction, never the material being summarised."""
    active = False

    def mark(running=True):
        nonlocal active
        if on_status and active != running:
            active = running
            on_status("compacting" if active else "compacted", {})

    try:
        yield mark
    finally:
        mark(False)


def propose(llm, tok, turns: list[list[dict]], *, first: int = 1, lang: str = "fr",
            cache_salt: str | None = None, deadline: float | None = None, on_start=None) -> dict:  # fmt: skip
    """{"facts": [{"turn", "fact"}], "source": "cache" | "model" | "none", "reason"?, "usage"?}. Never raises.
    A result from the model is kept (even an empty one: that block has nothing more to say); a failure is not, so
    the next turn tries again."""
    from birds.harness import router
    from birds.harness.llm import EndpointError
    from birds.render import prompt as render_prompt

    k = key(turns, first, lang, cache_salt)
    hit = cached(k)
    if hit is not None:
        return {"facts": hit, "source": "cache"}
    t0 = time.monotonic()
    end = min(t0 + BUDGET_S, deadline) if deadline else t0 + BUDGET_S
    if llm is None or tok is None or not router.probeable(llm):
        return {"facts": [], "source": "none", "reason": "no_endpoint"}
    if end - t0 < 1.0:
        return {"facts": [], "source": "none", "reason": "no_time"}
    if on_start:
        on_start()
    try:
        kind = router.structured_kind(llm, deadline=end)
        p = render_prompt(tok, messages(turns, first, lang), [], False) + ("" if kind else PREFIX)
        extra = {"temperature": 0, **router.structured_extra(kind, schema())}
        if cache_salt:
            extra["cache_salt"] = cache_salt
        out = llm.generate(p, MAX_TOKENS, STOP, deadline=end, extra=extra)
    except EndpointError as e:
        return {"facts": [], "source": "none", "reason": e.kind}
    except Exception as e:  # noqa: BLE001 - the extractive note stands in, never an error for the turn
        return {"facts": [], "source": "none", "reason": type(e).__name__}
    usage = {x: out[x] for x in ("prompt_tokens", "completion_tokens", "cached_tokens", "seconds") if x in out}
    obj = parse(out.get("text") or "", "" if kind else PREFIX)
    if not isinstance(obj, dict):
        return {"facts": [], "source": "none", "reason": "invalid", "usage": usage}
    facts = check(obj, turns, first)
    _keep(k, facts)
    return {"facts": facts, "source": "model", "usage": usage}


def facts_for(llm, tok, *, cache_salt: str | None = None, deadline: float | None = None, max_calls: int = MAX_CALLS,
              on_start=None):
    """The ``facts_for`` callable ``history.window`` takes: the facts of each block of dropped turns, at most
    ``max_calls`` model calls per turn (the blocks already summarised come from the cache). ``.log`` records what
    happened, for the turn's stats."""
    log: list[dict] = []

    def run(blocks: list[dict], lang: str) -> list[list[dict]]:
        calls = 0
        out = []
        for b in blocks:
            k = key(b["turns"], b["first"], lang, cache_salt)
            hit = cached(k)
            if hit is not None:
                out.append(hit)
                log.append({"source": "cache", "facts": len(hit)})
                continue
            if calls >= max_calls:
                out.append([])
                log.append({"source": "none", "reason": "later"})
                continue
            calls += 1
            got = propose(llm, tok, b["turns"], first=b["first"], lang=lang, cache_salt=cache_salt,
                          deadline=deadline, on_start=on_start)
            out.append(got["facts"])
            log.append(
                {k2: got[k2] for k2 in ("source", "reason", "usage") if k2 in got} | {"facts": len(got["facts"])}
            )
        return out

    run.log = log  # type: ignore[attr-defined]
    return run
