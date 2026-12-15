"""Mode Réflexion: how long Bird thinks before answering, as five birds, and what it checks before it answers.

    Colibri · Instantané   no reasoning, immediate answer (greetings, simple questions, rewording)
    Hirondelle · Rapide    short reasoning, then one self-check round (emails, summaries, most tasks)
    Faucon · Précis        reasoning on a method, two self-check rounds (calculations, comparisons, code)
    Chouette · Approfondi  long reasoning on a method, three self-check rounds (analyses, hard problems)
    Albatros · Endurance   long tasks: the Mode Agent team when the request is one, else Chouette with more time

« Auto » lets Bird choose: ONE short call (≤ 16 output tokens, temperature 0, schema-enforced when the endpoint
supports it, the same detection as the router) whose answer is ``{"level": "faucon"}``. It runs at the same time as
the router call, so it costs no extra wall time on a remote endpoint. The hand-written ``hint_level`` is only the
fallback (in-process client, endpoint too slow, unreadable answer), never the primary decider.

What each level really changes, measured on Bird S 4B (vLLM, 28/11/2026, docs/HARNESS.md § 16):

- the reasoning budget: ``think_chars`` characters of reasoning (≈ 2.4 characters per token on this model), the
  generation's ``max_tokens`` raised by as much; past the budget the reasoning is CLOSED, not thrown away: the
  harness keeps what was reasoned, writes « budget reached, answering now » in the reasoning and the model answers
  from there (budget forcing). A reasoning that loops is cut at the loop and closed the same way;
- the self-check (``checks`` rounds): every « a × b = c » written in the answer is recomputed by the harness, and a
  request with several questions or a list of points is checked point by point; anything wrong or missing goes
  back to the model in ONE reminder that names it (« 14,90 × 24 = 357,60, not 375,60 »), and the model rewrites;
- the model's own self-check (``critic`` rounds, Hirondelle and above, selfcheck.py): one short structured call in
  which the model re-reads its draft against the request and names what is wrong (a part not answered, an answer
  cut or promised, a give-up while another search could still find it); the draft then goes back with the issues,
  and the web tools when a search is asked. After reasoning was cut, every level first gets one direct, non-streamed
  rewrite: a forced placeholder is never judged as an answer, and a failed rewrite keeps the direct answer;
- the method (Faucon and above, ``SCAFFOLD``): the reasoning opens on « what is asked, point by point » and the
  model continues, instead of the 150 to 500 characters it reasons when left to itself;
- an answer cut by the length limit is continued from its last word (agent._continue_cut), never shipped as cut
  while a continuation can still be generated.

``summary`` turns the reasoning into three or four readable lines for the interface (extractive: the model's own
sentences, never invented). Nothing here sends anything to the browser: the server builds the ``reflexion`` field
of the answer event from ``Run.reflexion``.
"""

from __future__ import annotations

import ast
import json
import logging
import math
import operator
import re
import time
import unicodedata
from dataclasses import dataclass, field

log = logging.getLogger("bird.reflexion")

CHARS_PER_TOKEN = 2.4  # measured on Bird S 4B (349 characters for 144 tokens, French arithmetic, 28/11/2026)


@dataclass(frozen=True)
class Level:
    key: str
    bird: dict
    label: dict
    thinking: bool
    think_chars: int  # reasoning budget, in characters
    checks: int  # self-check rounds before the answer is accepted
    review: bool = False  # shown as « relue » in the interface (the model re-read its draft)
    critic: int = 0  # self-check rounds by the model itself (selfcheck.py): the draft goes back with what is wrong
    scaffold: bool = False  # the reasoning opens on a method (« what is asked, what I know, what to verify »)
    endurance: bool = False  # Albatros: the Mode Agent team, longer run

    @property
    def think_tokens(self) -> int:
        """Extra output tokens for the reasoning: the answer keeps the configured ``max_tokens`` on top."""
        return int(math.ceil(self.think_chars / CHARS_PER_TOKEN)) + 64 if self.thinking else 0

    def name(self, lang: str) -> str:
        lg = "en" if lang == "en" else "fr"
        return f"{self.bird[lg]} · {self.label[lg]}"


LEVELS: dict[str, Level] = {
    "colibri": Level("colibri", {"fr": "Colibri", "en": "Hummingbird"}, {"fr": "Instantané", "en": "Instant"},
                     thinking=False, think_chars=0, checks=0),
    "hirondelle": Level("hirondelle", {"fr": "Hirondelle", "en": "Swallow"}, {"fr": "Rapide", "en": "Quick"},
                        thinking=True, think_chars=2400, checks=1, critic=2),
    "faucon": Level("faucon", {"fr": "Faucon", "en": "Falcon"}, {"fr": "Précis", "en": "Precise"},
                    thinking=True, think_chars=5000, checks=2, critic=2, scaffold=True),
    "chouette": Level("chouette", {"fr": "Chouette", "en": "Owl"}, {"fr": "Approfondi", "en": "Deep"},
                      thinking=True, think_chars=9600, checks=2, review=True, critic=3, scaffold=True),
    "albatros": Level("albatros", {"fr": "Albatros", "en": "Albatross"}, {"fr": "Endurance", "en": "Endurance"},
                      thinking=True, think_chars=14000, checks=3, review=True, critic=3, scaffold=True,
                      endurance=True),
}  # fmt: skip
KEYS = tuple(LEVELS)
CHOICES = ("auto", *KEYS)
AUTO_LEVELS = ("colibri", "hirondelle", "faucon", "chouette")  # Albatros is the team's (crew.decide), never guessed
# « Auto » never answers a real request without reasoning: Colibri is kept for small talk (a greeting, a thanks:
# turnchecks.small_talk, decided before any call). A « simple question » the level call sent to Colibri was answered
# with no reasoning and no check at all (owner report 06/12/2026: « il s'arrête bien trop tôt »).
AUTO_FLOOR = "hirondelle"

MAX_TOKENS = 16
BUDGET_S = 2.5
MAX_MESSAGE_CHARS = 600
STOP = ["<|im_end|>", "<|endoftext|>", "\n\n"]
PREFIX = '{"level":"'


def normalize(value, default: str = "auto") -> str:
    """A level key or « auto » from what a client sent (``thinking: true`` from an older client → Hirondelle)."""
    if isinstance(value, bool):
        return "hirondelle" if value else "colibri"
    v = str(value or "").strip().lower()
    v = {"on": "hirondelle", "off": "colibri", "true": "hirondelle", "false": "colibri"}.get(v, v)
    return v if v in CHOICES else default


def lean(levels) -> bool:
    """A Bird local whose model server holds Hirondelle but not Faucon (capacity.py): there is no room in its
    context to send a draft back, so Hirondelle runs there without its checks, as it always did."""
    return levels is not None and "faucon" not in levels


def level(key: str) -> Level:
    return LEVELS.get(key) or LEVELS["hirondelle"]


# ---------------------------------------------------------------- Auto: the model decides


def auto_levels(levels=None) -> tuple[str, ...]:
    """The levels « Auto » may choose: all four, or those a Bird local's model server can hold (capacity.py)."""
    return tuple(k for k in AUTO_LEVELS if levels is None or k in levels) or ("colibri",)


def auto_within(key: str, levels=None) -> str:
    """``key`` if allowed, else the nearest allowed level below it (the order of the birds)."""
    allowed = auto_levels(levels) if levels is not None else AUTO_LEVELS
    if key in allowed:
        return key
    below = [k for k in allowed if KEYS.index(k) <= KEYS.index(key)] if key in KEYS else []
    return below[-1] if below else allowed[0]


def schema(levels=None) -> dict:
    return {
        "type": "object",
        "properties": {"level": {"type": "string", "enum": list(auto_levels(levels))}},
        "required": ["level"],
        "additionalProperties": False,
    }


_GUIDE = {
    "fr": (
        'Tu choisis combien Bird réfléchit avant de répondre à ce message. Réponds en JSON : {"level": …}.\n'
        "colibri : réponse immédiate, sans réflexion (salutation, merci, question simple, reformulation, traduction "
        "courte, fait connu).\n"
        "hirondelle : réflexion courte (mail, résumé, explication, conseil, idées, la plupart des tâches).\n"
        "faucon : réflexion avec vérification (calcul, chiffres, pourcentages, comparaison chiffrée, code, logique, "
        "dates).\n"
        "chouette : longue réflexion et relecture (analyse en plusieurs étapes, stratégie, problème difficile, "
        "démonstration, décision à arguments multiples).\n"
        "Exemples :"
    ),
    "en": (
        'You choose how long Bird thinks before answering this message. Answer in JSON: {"level": …}.\n'
        "colibri: immediate answer, no reasoning (greeting, thanks, simple question, rewording, short translation, "
        "known fact).\n"
        "hirondelle: short reasoning (email, summary, explanation, advice, ideas, most tasks).\n"
        "faucon: reasoning with a check (calculation, figures, percentages, numeric comparison, code, logic, dates).\n"
        "chouette: long reasoning and review (multi-step analysis, strategy, hard problem, proof, decision with many "
        "arguments).\n"
        "Examples:"
    ),
}
_SHOTS = {
    "fr": (
        ("bonjour !", "colibri"),
        ("traduis « bonne journée » en anglais", "colibri"),
        ("rédige un mail pour décaler la réunion de jeudi à vendredi", "hirondelle"),
        ("résume ce compte rendu en cinq points", "hirondelle"),
        ("3 devis : 1 250 €, 980 € et 1 410 € HT, lequel est le moins cher TTC à 20 % ?", "faucon"),
        ("écris une fonction Python qui calcule la moyenne pondérée", "faucon"),
        ("analyse les risques et les bénéfices de passer l'équipe à la semaine de quatre jours", "chouette"),
    ),
    "en": (
        ("hi there", "colibri"),
        ("what is the capital of Canada?", "colibri"),
        ("draft an email to move Thursday's meeting to Friday", "hirondelle"),
        ("summarize these notes in five bullet points", "hirondelle"),
        ("a plan costs $14.90 a month or $149 a year: which is cheaper over two years, and by how much?", "faucon"),
        ("write a SQL query for the top 5 customers by revenue", "faucon"),
        ("analyze the trade-offs of moving our whole team to a four-day week", "chouette"),
    ),
}


def messages(text: str, lang: str = "fr") -> list[dict]:
    """[system, user]: the guide and fixed examples (static prefix, reused by the endpoint's cache), then the turn.
    The examples sit in the system message so a training record built from these messages has one assistant turn
    to learn (scripts/build_tools_mix.py, task « reflexion »)."""
    lg = "en" if lang == "en" else "fr"
    sep = ": " if lg == "en" else " : "
    shots = "\n".join(f"Message{sep}{q} → " + json.dumps({"level": a}) for q, a in _SHOTS[lg])
    msg = " ".join((text or "").split())[:MAX_MESSAGE_CHARS]
    return [{"role": "system", "content": _GUIDE[lg] + "\n" + shots}, {"role": "user", "content": f"Message{sep}{msg}"}]


def decision_json(key: str) -> str:
    return json.dumps({"level": key}, separators=(",", ":"))


# The FALLBACK only (no model to ask, or it failed): a few cues, never the primary decider when the model answered.
_CALC = re.compile(
    r"\d\s*(?:[+×*/÷=]|\bx\s*\d|%)|\d[\d  .,]*\s*(?:€|\$|£|euros?|dollars?|k€|HT|TTC)\b|"
    r"\b(?:combien|calcul\w*|total\w*|moyenne|pourcentage|compar\w*|lequel|laquelle|rentab\w*|moins cher|plus cher|"
    r"how much|how many|calculat\w*|average|percent\w*|cheaper|which (?:is|one))\b",
    re.I,
)
_CODE = re.compile(r"```|\b(?:code|fonction|function|python|javascript|typescript|sql|regex|bug|script)\b", re.I)
_DEEP = re.compile(
    r"\b(?:analys\w*|analy[sz]e|strat[ée]gi\w*|strategy|d[ée]montr\w*|prove|risques?|risks?|trade-?offs?|"
    r"avantages et (?:les )?inconv[ée]nients|pros and cons|plan d'action|diagnostic|impacts?|sc[ée]narios?)\b",
    re.I,
)
_SMALL = re.compile(
    r"^\s*(?:bonjour|salut|coucou|merci|hello|hi|hey|thanks?|thank you|ok|d'accord|super|parfait|bonne (?:journée|soirée)|"
    r"qui es-tu|who are you)\b",
    re.I,
)


def hint_level(text: str) -> str:
    t = " ".join((text or "").split())
    words = len(t.split())
    if _SMALL.match(t) and words <= 8:
        return "colibri"
    deep = bool(_DEEP.search(t)) and words >= 8
    if _CALC.search(t) or _CODE.search(t):
        return "chouette" if deep and words >= 30 else "faucon"
    if deep:
        return "chouette"
    return "colibri" if words <= 4 and "?" not in t else "hirondelle"


@dataclass
class Choice:
    level: str
    source: str  # user | model | hint (fallback) | crew (the team ran: Albatros) | resume | local (one level left)
    seconds: float = 0.0
    usage: dict | None = None
    why: str = ""  # fallback reason

    def meta(self) -> dict:
        return {"level": self.level, "source": self.source, "seconds": round(self.seconds, 3), "why": self.why}


def parse(raw: str, prefix: str = "") -> str:
    """The level the model wrote, or '' (any of the five names, a JSON object, or the prefix completed)."""
    s = (raw or "").strip()
    s = re.sub(r"^<think>.*?</think>\s*", "", s, flags=re.S)
    if prefix and not s.startswith("{"):
        s = prefix + s
    try:
        obj = json.loads(s[s.find("{") : s.rfind("}") + 1]) if "{" in s and "}" in s else None
    except ValueError:
        obj = None
    if isinstance(obj, dict) and str(obj.get("level", "")).strip().lower() in AUTO_LEVELS:
        return str(obj["level"]).strip().lower()
    m = re.search(r"\b(colibri|hirondelle|faucon|chouette)\b", s.lower())
    return m.group(1) if m else ""


def decide(llm, tok, text: str, *, lang: str = "fr", budget: float = BUDGET_S, cache_salt: str | None = None,
           structured: str | None = None, levels=None) -> Choice:  # fmt: skip
    """One short call: the level for this message. Never raises; falls back on ``hint_level``. ``levels``: Bird
    local's model server holds only these (capacity.py): the schema offers only them, any answer is kept within
    them, and with a single one there is nothing to ask."""
    from birds.harness import router
    from birds.harness.llm import EndpointError
    from birds.render import prompt as render_prompt

    t0 = time.monotonic()
    allowed = auto_levels(levels)
    if len(allowed) == 1:
        return Choice(allowed[0], "local", 0.0, None, "one_level")
    hint = auto_within(hint_level(text), levels)
    if not router.probeable(llm):
        return Choice(hint, "hint", 0.0, None, "no_endpoint")
    try:
        kind = router.structured_kind(llm, deadline=t0 + budget) if structured is None else structured
        p = render_prompt(tok, messages(text, lang), [], False) + ("" if kind else PREFIX)
        extra = {"temperature": 0, **router.structured_extra(kind, schema(levels))}
        if cache_salt:
            extra["cache_salt"] = cache_salt
        out = llm.generate(p, MAX_TOKENS, STOP, deadline=t0 + budget, extra=extra)
    except EndpointError as e:
        return Choice(hint, "hint", time.monotonic() - t0, None, e.kind)
    except Exception as e:  # a client bug must never break the turn
        return Choice(hint, "hint", time.monotonic() - t0, None, type(e).__name__)
    seconds = time.monotonic() - t0
    usage = {k: out.get(k) for k in ("prompt_tokens", "completion_tokens", "seconds", "busy_seconds",
                                      "cached_tokens", "finish_reason") if k in out}  # fmt: skip
    got = parse(out.get("text") or "", "" if kind else PREFIX)
    if not got:
        return Choice(hint, "hint", seconds, usage, "invalid")
    if seconds > budget * 1.5:
        return Choice(hint, "hint", seconds, usage, "over_budget")
    # no schema on this server: a level it cannot hold comes down to the nearest one it can (never above)
    return Choice(auto_within(got, levels), "model", seconds, usage, "" if got in allowed else "local_limit")


# ---------------------------------------------------------------- reasoning: method, budget forcing, loops, summary

# How the reasoning OPENS at Faucon and above: the harness writes the first words of the reasoning block and the
# model continues from there. Left to itself Bird S reasons for 150 to 500 characters whatever the budget (measured
# 28/11/2026, § 16): the budget was a ceiling that never bit, and the reasoning stopped before the request had been
# read point by point. The opening is a method, never content: what is asked, what is known, what must be checked.
# BIRD_THINK_SCAFFOLD=off removes it (the reasoning then opens empty, as before).
SCAFFOLD = {
    "first": {
        "fr": "Je prends le temps de raisonner avant de répondre, étape par étape.\n"
              "1. Ce qui est demandé exactement, point par point : ",
        "en": "I take the time to reason before answering, step by step.\n"
              "1. What exactly is asked, point by point: ",
    },
    "after": {
        "fr": "Je fais le point avant de continuer.\n"
              "1. Ce que les résultats obtenus établissent, et ce qui manque encore pour répondre à toute la demande : ",
        "en": "I take stock before going on.\n"
              "1. What the results obtained establish, and what is still missing to answer the whole request: ",
    },
    "redo": {
        "fr": "Je reprends mon brouillon point par point.\n1. Ce qui n'allait pas, et comment je le corrige : ",
        "en": "I go through my draft again point by point.\n1. What was wrong, and how I fix it: ",
    },
}  # fmt: skip


def scaffold_on() -> bool:
    import os

    return os.environ.get("BIRD_THINK_SCAFFOLD", "").strip().lower() not in ("off", "0", "false", "no")


def scaffold(lvl: Level | None, lang: str = "fr", stage: str = "first") -> str:
    """The first words of the reasoning block for this generation ('' below Faucon, or when switched off).
    ``stage``: « first » (nothing done yet), « after » (tool results came back), « redo » (a draft was sent back)."""
    if lvl is None or not lvl.scaffold or not lvl.thinking or not scaffold_on():
        return ""
    return SCAFFOLD.get(stage, SCAFFOLD["first"])["en" if lang == "en" else "fr"]


CLOSE = {
    "think_budget": {
        "fr": "(Budget de réflexion atteint : je m'arrête là et je réponds avec ce que j'ai établi.)",
        "en": "(Reasoning budget reached: I stop here and answer with what I have established.)",
    },
    "repetition": {
        "fr": "(Je tourne en rond : je m'arrête et je réponds avec ce que j'ai établi.)",
        "en": "(I am going round in circles: I stop and answer with what I have established.)",
    },
}


EMPTY_RESULT = {
    "fr": "La génération s’est interrompue sans réponse exploitable.",
    "en": "Generation ended without a usable response.",
}


def resume_note(lang: str, *, page: bool) -> str:
    """An empty length stop has no visible text to continue or tool call to execute."""
    if lang == "en":
        return ("Write the complete page now, starting with index.html in a named code block. Include all local "
                "styles and scripts. Keep the implementation compact, without an introduction." if page else
                "Resume the current step using existing results. Return the next necessary tool call or a concise, "
                "complete answer. Do not repeat successful actions.")
    return ("Écris directement la page complète en commençant par index.html dans un bloc de code nommé. "
            "Inclus tous les styles et scripts locaux. Reste concis, sans introduction." if page else
            "Reprends l’étape en cours avec les résultats disponibles. Donne le prochain appel d’outil nécessaire "
            "ou une réponse complète et concise. Ne répète aucune action réussie.")


# While a reasoning block streams, a file can begin long before its fence is closed.
_DRAFT_START = re.compile(
    r"```|<!doctype\s+html|</?(?:html|head|body|meta|script|style|svg|polygon|path|img|section|h[1-6])\b"
    r"|(?:^|\n)\s*(?:from bird(?:deck|sheet|doc) import|import bird(?:deck|sheet|doc))\b",
    re.I,
)


def trace_text(text: str) -> str:
    """Keep the prose before a file draft, both live and in the completed trace and summary."""
    start = _DRAFT_START.search(text)
    return text[:start.start()] if start else text


def kept_reasoning(text: str) -> str:
    """The reasoning worth keeping from a cut generation: without the opening tag and the unfinished sentence."""
    s = (text or "").replace("<think>", "").rstrip()
    end = max(s.rfind(". "), s.rfind(".\n"), s.rfind("\n"), s.rfind(" ; "), s.rfind("? "), s.rfind("! "))
    if end > len(s) * 0.5:
        s = s[: end + 1]
    return s.rstrip()


# A code turn whose reasoning already held a draft of the files (a ```html index.html fence) when it was cut: the
# answer goes on from that draft, never rewrites the page from memory (code review 10/12/2026: the 35B wrote a whole
# game in its reasoning, cut at 19 200 characters mid-script; the answer, from scratch, came out at half its length).
# The model still writes the final files in its answer: the harness never takes code out of hidden reasoning.
CLOSE_DRAFT = {
    "fr": "(Budget de réflexion atteint. Mon brouillon ci-dessus est la base : j'écris maintenant la version finale "
          "complète des fichiers, en reprenant ce brouillon, en finissant ce qui manque et en corrigeant ce que j'ai "
          "relevé.)",
    "en": "(Reasoning budget reached. My draft above is the base: I now write the complete final version of the "
          "files, taking up this draft, finishing what is missing and fixing what I noted.)",
}  # fmt: skip


def has_code_draft(text: str) -> bool:
    """The reasoning holds a draft of a file: a fence that names a file or a web language, with code in it."""
    from birds.canvas import code as codefiles

    return any((f.get("name") or f.get("lang") in ("html", "css", "js", "javascript")) and len(f["text"].strip()) >= 80
               for f in codefiles.scan(text))  # fmt: skip


def close_text(text: str, reason: str, lang: str, code: bool = False) -> str:
    """What follows the rendered prompt when the reasoning is closed: the kept reasoning, the note, the end tag.
    ``code`` (a canvas code turn): a cut reasoning that holds a draft of the files is closed on CLOSE_DRAFT."""
    lg = "en" if lang == "en" else "fr"
    kept = kept_reasoning(text)
    if code and reason == "think_budget" and has_code_draft(kept):
        from birds.canvas import code as codefiles

        fences = codefiles.scan(kept)
        if fences and not fences[-1]["closed"]:
            kept += "\n```"  # the draft cut mid-file: its fence closed, so the note is not read as code
        note = CLOSE_DRAFT[lg]
    else:
        note = CLOSE.get(reason, CLOSE["think_budget"])[lg]
    return (kept + "\n" if kept else "") + note + "\n</think>\n\n"


_SENT = re.compile(r"(?<=[.!?:])\s+(?=[A-ZÀ-ÖØ-Ý0-9«(\"])|\n+")
_FILLER = re.compile(
    r"^(?:ok(?:ay)?|bon|alors|donc|hmm+|euh|voyons|let me|let's|alright|so|well|first|d'abord|je dois|i need to|"
    r"the user|l'utilisateur)\b",
    re.I,
)


# A sentence of the reasoning that restates how the answer must be written (the tool result's or a note's guidance,
# paraphrased): « je confirme son état en une phrase, sans relister les champs » (owner's report 04/12/2026, after a
# draft_email result). Instructions to the model, never a step of its thinking worth showing in the Réflexion panel.
# Two levels (review 04/12/2026: « Les champs de blé couvrent 4,5 millions d'hectares », "In one line, the loop sums
# 1 to 10" were dropped on every turn): the note and the tool result named, always left out; the format words
# (« en une phrase », « sans répéter », « les champs »), only on a turn that made an email draft.
_FORMAT_META = re.compile(
    r"\b(?:(?:la|une)\s+note\s+de\s+bird|bird's\s+note|le\s+r[ée]sultat\s+de\s+l'outil\s+(?:dit|demande)|"
    r"the\s+tool\s+result\s+(?:says|asks))\b|"
    r"\b(?:to\s*/\s*subject\s*/\s*body|objet\s*/\s*corps|[àa]\s*/\s*objet\s*/\s*corps)\b",
    re.I,
)
_FORMAT_ECHO = re.compile(
    r"\b(?:en|in)\s+(?:une|one|deux|two|1|2)\s+(?:seule\s+|single\s+|courte\s+|short\s+)?(?:phrases?|sentences?|lignes?|lines?)\b|"
    r"\bsans\s+(?:re)?(?:lister|r[ée]p[ée]ter|recopier|citer|[ée]num[ée]rer|redonner|mentionner)\b|"
    r"\b(?:ne\s+(?:pas|jamais)\s+(?:re)?(?:lister|r[ée]p[ée]ter|recopier)|do\s+not\s+(?:list|repeat|quote|restate)|"
    r"don't\s+(?:list|repeat|quote|restate)|without\s+(?:listing|repeating|restating|quoting))\b|"
    r"\b(?:les\s+champs|the\s+fields)\b",
    re.I,
)


def format_echo(sentence: str, drafted: bool = False) -> bool:
    """A reasoning sentence that only restates the answer's format instructions: the note or the tool result named
    (always), or the format words of a draft_email result (``drafted``: on a turn that made a draft only)."""
    sentence = sentence or ""
    return bool(_FORMAT_META.search(sentence) or (drafted and _FORMAT_ECHO.search(sentence)))


def summary(reasoning: str, lang: str = "fr", n: int = 4, drafted: bool = False) -> list[str]:
    """Up to ``n`` short lines of the model's own reasoning: the sentences that carry figures or conclusions first,
    in their original order. Extractive only: nothing is rewritten, so nothing is invented. A sentence that restates
    the answer's format instructions is left out (« en une phrase, sans relister les champs »: on a turn that made an
    email draft, ``drafted``, only)."""
    from birds.harness import guard

    text = guard.redact(trace_text(re.sub(r"</?think>", "", reasoning or "")))
    for opener in SCAFFOLD_TEXTS:  # the method's openers are the harness's words, never the model's reasoning
        text = text.replace(opener, " ")
    parts = [" ".join(p.split()).strip(" -•*") for p in _SENT.split(text)]
    parts = [p for p in parts if 12 <= len(p) and not p.startswith(tuple(CLOSE_NOTES)) and not format_echo(p, drafted)
             and not p.startswith(SCAFFOLD_OPENERS)]
    parts = [p for p in parts if not (_FILLER.match(p) and not re.search(r"\d", p))]  # « Bon, voyons. »
    if not parts:
        return []

    def score(i: int, p: str) -> float:
        s = 0.0
        s += 2.0 if re.search(r"\d", p) else 0.0
        s += 1.5 if re.search(r"=|→|donc|so |therefore|conclu|au total|in total|soit |reste|le moins|the cheapest", p,
                              re.I) else 0.0  # fmt: skip
        s -= 1.5 if _FILLER.match(p) else 0.0
        s += 0.8 if i == 0 else 0.0
        s += 0.6 if i == len(parts) - 1 else 0.0
        return s

    ranked = sorted(range(len(parts)), key=lambda i: (-score(i, parts[i]), i))[:n]
    out = []
    for i in sorted(ranked):
        p = parts[i]
        out.append(p if len(p) <= 180 else p[:177].rsplit(" ", 1)[0] + "…")
    return out


CLOSE_NOTES = tuple(v for d in CLOSE.values() for v in d.values())
# the method's own first sentence is the harness's, never a line of the model's reasoning worth showing
SCAFFOLD_TEXTS = tuple(v.strip() for d in SCAFFOLD.values() for v in d.values())
SCAFFOLD_OPENERS = tuple(v.split("\n", 1)[0] for d in SCAFFOLD.values() for v in d.values())

# ---------------------------------------------------------------- self-check: calculations and asked points

_NUM = r"(?:\d{1,3}(?:[ \u00a0\u202f\u2009]\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
_UNIT = r"(?:\s?(?:%|€|\$|£|k€|M€|EUR|USD|euros?|h|min|km|kg|m²|m2|ans?|mois|jours?|days?|months?|years?))?"
_OP = r"\s*(?:[+×*/÷]|(?<=\s)[x−–-](?=\s))\s*"
_EQ = re.compile(
    rf"(?<![\w.,])(?P<expr>\(?{_NUM}{_UNIT}(?:{_OP}\(?{_NUM}{_UNIT}\)?){{1,6}})\s*=\s*(?P<res>-?{_NUM})(?P<runit>{_UNIT})(?![\d])"
)
_UNITS_IN = re.compile(rf"\d({_UNIT})")
_PCT_OF = re.compile(rf"(?<![\w.,])(?P<p>{_NUM})\s?%\s+(?:de|du|des|of)\s+(?P<b>{_NUM}){_UNIT}\s*=\s*(?P<res>{_NUM})")
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _num(s: str, lang: str = "fr") -> float | None:
    from birds.harness import intents

    s = re.sub(r"[\u00a0\u202f\u2009]", " ", s.strip())  # no-break and thin spaces group thousands
    if re.fullmatch(r"\d+\.\d{1,2}", s):  # « 14.90 »: a decimal point, never thousands, in a calculation
        return float(s)
    if re.fullmatch(r"0,\d+", s) or (lang != "en" and re.fullmatch(r"\d{1,3}(?: \d{3})*,\d+|\d+,\d+", s)):
        return float(s.replace(" ", "").replace(",", "."))  # « 0,225 », « 423,136 »: a French decimal comma, never thousands
    return intents.parse_amount(s)


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval(node.operand)
    raise ValueError("unsupported")


def _decimals(s: str) -> int:
    m = re.search(r"[.,](\d+)$", s.strip())
    return len(m.group(1)) if m and not re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s.strip()) else 0


def fmt(value: float, lang: str = "fr", decimals: int | None = None) -> str:
    d = decimals if decimals is not None else (0 if abs(value - round(value)) < 1e-9 else 2)
    s = f"{value:,.{d}f}"
    return s.replace(",", " ").replace(".", ",") if lang != "en" else s


_TOKEN = re.compile(rf"(?P<num>{_NUM})(?P<unit>{_UNIT})|(?P<op>[+×*/÷x\-])|(?P<par>[()])|\s+")


def _python(expr: str, lang: str = "fr") -> str | None:
    """« 14,90 € × 24 » -> "14.9 * 24.0"; a percentage operand of × or ÷ is divided by 100; None when the expression
    holds something else (a percentage added to an amount is a raise, never judged)."""
    out, pos, toks = [], 0, []
    for m in _TOKEN.finditer(expr):
        if m.start() != pos:
            return None
        pos = m.end()
        if m.group("num"):
            toks.append(("num", m.group("num"), "%" in (m.group("unit") or "")))
        elif m.group("op"):
            toks.append(("op", {"×": "*", "x": "*", "÷": "/"}.get(m.group("op"), m.group("op")), False))
        elif m.group("par"):
            toks.append(("par", m.group("par"), False))
    if pos != len(expr):
        return None
    for i, (kind, val, pct) in enumerate(toks):
        if kind != "num":
            out.append(val)
            continue
        v = _num(val, lang)
        if v is None:
            return None
        if pct:
            near = [toks[j][1] for j in (i - 1, i + 1) if 0 <= j < len(toks) and toks[j][0] == "op"]
            if any(o in "+-" for o in near):
                return None
            v /= 100
        out.append(repr(v))
    return " ".join(out)


def _left_to_right(py: str) -> str:
    """The same operations, read in writing order: « 3 + 4 * 2 » -> « ((3 + 4) * 2) »."""
    parts = py.split()
    acc = parts[0]
    for i in range(1, len(parts) - 1, 2):
        acc = f"({acc} {parts[i]} {parts[i + 1]})"
    return acc


def calc_errors(text: str, lang: str = "fr") -> tuple[int, list[dict]]:
    """(calculations checked, wrong ones [{expr, shown, right}]) in ``text``. Only « a op b … = c » with explicit
    numbers is read; « ≈ » and words are never judged. A result off by less than its own rounding is right."""
    checked, wrong = 0, []
    plain = text.replace("−", "-").replace("–", "-")
    plain = re.sub(r"```.*?(?:```|$)|`[^`\n]*`", " ", plain, flags=re.S)  # code is never read as arithmetic
    # « = **357,60 €** »: Markdown emphasis around a result, only when it wraps text (« 3 ** 2 » is a power)
    plain = re.sub(r"\*\*(\S(?:[^*\n]*?\S)?)\*\*|__(\S(?:[^_\n]*?\S)?)__", lambda g: g.group(1) or g.group(2), plain)
    for m in _EQ.finditer(plain):
        expr, res = m.group("expr"), m.group("res")
        if expr.count("(") != expr.count(")"):
            continue
        if re.search(r"(?:[*^/×÷+]|\d\s*-|\d\s+x)\s*$", plain[: m.start()]):
            continue  # « 3 ** 2 + 1 = 10 »: the expression starts with an operation it cannot read
        if re.match(rf"{_OP}\(?\d", plain[m.end() :]):
            continue  # « 1 200 + 15 × 60 = 1 200 + 900 = 2 100 »: an intermediate step, not a result
        py = _python(expr, lang)
        shown = _num(res.lstrip("-"), lang)
        if py is None or shown is None:
            continue
        try:
            right = _eval(ast.parse(py, mode="eval"))
            # « 3 + 4 × 2 = 14 » written left to right without brackets: not judged as an error either way
            flat = _eval(ast.parse(_left_to_right(py), mode="eval")) if "(" not in py else right
        except (ValueError, SyntaxError, ZeroDivisionError, TypeError, RecursionError):
            continue
        shown = -shown if res.startswith("-") else shown
        if re.fullmatch(rf"\(?{_NUM}{_UNIT}\s*-\s*{_NUM}{_UNIT}\)?", expr.strip()) and abs(shown + right) < 1e-9:
            continue  # « 9 h - 17 h = 8 h », « 2020 - 2026 = 6 ans »: a range and its length, not a subtraction
        runit, units = (m.group("runit") or "").strip(), {u.strip() for u in _UNITS_IN.findall(expr)} - {"", "%"}
        if runit and runit != "%" and runit not in units and (units or runit in ("k€", "M€")):
            continue  # « 4 × 15 min = 1 h », « 2 010 000 × 0,293 = 589 k€ »: a change of unit, not judged
        if "%" in runit and re.search(r"[×*]\s*100\s*\)?\s*$", expr):
            pass  # « 520 / 9 180 × 100 = 5,66 % »: the × 100 already made it a percentage
        elif "%" in runit:
            # a result in % is compared in percent points: « 69 ÷ 2 300 = 3 % » (a ratio written as a percentage)
            # and « 2 × 5 % = 10 % » (a % operand was divided by 100 above, so the result goes back the same way)
            right, flat = right * 100, flat * 100
        checked += 1
        tol = max(0.5 * 10 ** (-_decimals(res)) + 1e-9, abs(right) * 0.001)
        if abs(right - shown) > tol and abs(flat - shown) > tol:
            exact = abs(right - round(right)) < 1e-9
            wrong.append({"expr": " ".join(expr.split()), "shown": res,
                          "right": fmt(right, lang, _decimals(res) if _decimals(res) or exact else 2)})  # fmt: skip
    for m in _PCT_OF.finditer(plain):
        if re.match(rf"\s*{_UNIT}{_OP}\(?\d", plain[m.end() :]):
            continue  # « 8 % de 320 = 0,08 × 320 = 25,6 »: an intermediate step, not a result
        p, b, shown = _num(m.group("p"), lang), _num(m.group("b"), lang), _num(m.group("res"), lang)
        if None in (p, b, shown):
            continue
        right, checked = p * b / 100, checked + 1
        if abs(right - shown) > max(0.5 * 10 ** (-_decimals(m.group("res"))) + 1e-9, abs(right) * 0.001):
            wrong.append({"expr": f"{m.group('p')} % de {m.group('b')}" if lang != "en" else
                          f"{m.group('p')}% of {m.group('b')}", "shown": m.group("res"),
                          "right": fmt(right, lang, _decimals(m.group("res")) or None)})  # fmt: skip
    return checked, wrong


_STOP = frozenset(
    """le la les un une des du de d l et ou en au aux a à ce cet cette ces mon ma mes ton ta tes son sa ses notre nos
    votre vos leur leurs je tu il elle on nous vous ils elles me te se y est sont sera être avoir fait faire pour par
    sur dans avec sans plus moins tres très bien aussi quel quelle quels quelles quoi comment combien pourquoi quand
    est-ce qu que qui dont donne donner dis dire peux peut pouvez veux voudrais merci stp svp the a an of to in on for
    and or is are be with what which how why when who does do can could would should please me my your our their it
    this that these those tell give make also then""".split()
)
_ASK_LINE = re.compile(r"^\s*(?:\d{1,2}[.)]|[-•*]|[a-h]\))\s+(.+)$", re.M)


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").replace("’", "'").casefold())
    return "".join(c for c in t if not unicodedata.combining(c))


def asked_points(request: str) -> list[str]:
    """The points of a request that asks several things: numbered or bulleted lines, else two questions or more.
    [] for a request that asks one thing (nothing to check point by point). Only the user's own words count: the
    text handed over to reply to, summarize or translate (« réponds à ce mail : « … ? … ? » », « résume : - a - b »)
    and anything quoted are content to work on, never points asked (the router's own reading, ``own_words``)."""
    from birds.harness import router

    req = request or ""
    own = router.own_words(req)
    req = router._QUOTED.sub(" ", req if own is None else own)
    lines = [m.group(1).strip() for m in _ASK_LINE.finditer(req)]
    if len(lines) >= 2:
        return lines[:8]
    qs = [q.strip() for q in re.findall(r"[^?.!\n]{6,}\?", req)]
    return qs[:8] if len(qs) >= 2 else []


def _keys(point: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9'-]*", _fold(point))
    return {w for w in words if (len(w) >= 4 or w.isdigit()) and w not in _STOP}


def missing_points(request: str, answer: str) -> tuple[int, list[str]]:
    """(points asked, points the answer never touches). A point is touched when one of its own words (or a word of
    the same stem, or one of its numbers) is in the answer. Words every point shares say nothing and are ignored."""
    points = asked_points(request)
    if not points:
        return 0, []
    keys = [_keys(p) for p in points]
    common = set.intersection(*keys) if keys else set()
    body = _fold(answer)
    words = set(re.findall(r"[a-z0-9][a-z0-9'-]*", body))
    stems = {w[:5] for w in words if len(w) >= 5}
    out = []
    for p, k in zip(points, keys, strict=True):
        own = k - common
        if not own:
            continue
        if not any(w in words or (len(w) >= 5 and w[:5] in stems) for w in own):
            out.append(p)
    return len(points), out


@dataclass
class Verdict:
    calcs: int = 0
    calc_wrong: list[dict] = field(default_factory=list)
    points: int = 0
    missing: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.calc_wrong and not self.missing

    def as_dict(self) -> dict:
        return {"calcs": self.calcs, "calc_wrong": len(self.calc_wrong), "points": self.points,
                "missing": len(self.missing)}  # fmt: skip


def verify(request: str, answer: str, reasoning: str = "", lang: str = "fr") -> Verdict:
    """The harness's own checks of an answer. A wrong calculation in the reasoning counts only when its wrong result
    reached the answer (« 14,90 × 24 = 375,60 » thought, « 375,60 € » written)."""
    n, wrong = calc_errors(answer, lang)
    rn, rwrong = calc_errors(reasoning, lang) if reasoning else (0, [])
    seen = {w["expr"] for w in wrong}
    for w in rwrong:
        if w["expr"] not in seen and re.search(rf"(?<![\d,.]){re.escape(w['shown'])}(?![\d])", answer):
            wrong.append(w)
            seen.add(w["expr"])
    points, missing = missing_points(request, answer)
    return Verdict(n + (rn if rwrong else 0), wrong, points, missing)


def nudge(v: Verdict, lang: str = "fr") -> str:
    """ONE reminder naming everything to fix. English, like the harness's other reminders; the answer stays in the
    user's language."""
    parts = ["Self-check before you answer."]
    if v.calc_wrong:
        parts.append(
            "These calculations are wrong, recomputed by the harness: "
            + "; ".join(f"{w['expr']} = {w['right']} (not {w['shown']})" for w in v.calc_wrong[:4])
            + ". Correct them and every figure that depends on them."
        )
    if v.missing:
        parts.append("The request also asks, and your answer does not address: "
                     + "; ".join(f"« {p[:120]} »" for p in v.missing[:4]) + ".")  # fmt: skip
    parts.append(
        "Write your full answer again, corrected, in the user's language"
        + (" (French)" if lang != "en" else "")
        + ". Do not mention this check."
    )
    return " ".join(parts)


# Budget forcing guarantees an answer, not a sufficient one. After a cut, do not let « OK » validate a placeholder:
# ask for one complete rewrite, without another reasoning generation that could hit the same budget again.
CUT_REVIEW = (
    "Your reasoning was interrupted before this answer was written, so the draft may be incomplete or unsupported. "
    "Write the best complete answer to the original request now. Answer every point asked directly, redo each "
    "calculation, remove repetition and do not invent missing facts. If essential information is missing, say so "
    "briefly instead. Return only the full answer in the user's language; do not reply OK and do not mention the "
    "interruption or this instruction."
)


def review_kept(draft: str, reply: str) -> tuple[str, bool]:
    """(answer, changed) after the model's review: « OK » keeps the draft; a full rewrite replaces it; a short or
    empty reply keeps the draft (a review never shortens an answer to a stub)."""
    r = (reply or "").strip()
    if not r or re.fullmatch(r"(?i)\W*ok\W*(?:[.!]|\s.{0,40})?", r) or r.upper().startswith("OK\n") and len(r) < 60:
        return draft, False
    if len(r) < 0.4 * len(draft or ""):
        return draft, False
    return r, r.strip() != (draft or "").strip()


def label_line(key: str, lang: str = "fr") -> str:
    """« Bird a pris son vol en Faucon » / « Bird took flight as a Falcon », « … as an Owl »."""
    lv = level(key)
    if lang != "en":
        return f"Bird a pris son vol en {lv.bird['fr']}"
    name = lv.bird["en"]
    return f"Bird took flight as {'an' if name[0] in 'AEIOU' else 'a'} {name}"


def public(info: dict | None, lang: str = "fr") -> dict | None:
    """The ``reflexion`` field of the answer event: plain data for the interface (no prompt text, no hidden
    reasoning beyond the extractive summary, which the user's own reasoning panel shows anyway)."""
    if not info or info.get("level") not in LEVELS:
        return None
    lv = LEVELS[info["level"]]
    checks = info.get("checks") or {}
    return {
        "level": lv.key,
        "bird": lv.bird["en" if lang == "en" else "fr"],
        "label": lv.label["en" if lang == "en" else "fr"],
        "auto": bool(info.get("auto")),
        "source": str(info.get("source") or ""),
        "line": label_line(lv.key, lang),
        "think_chars": int(info.get("think_chars") or 0),
        "budget_chars": 0 if info.get("agent_managed") else lv.think_chars,
        "cut": info.get("cut"),  # None | "think_budget" | "repetition"
        "summary": [str(s) for s in (info.get("summary") or [])][:4],
        "checks": {
            "calcs": int(checks.get("calcs") or 0),
            "calc_wrong": int(checks.get("calc_wrong") or 0),
            "points": int(checks.get("points") or 0),
            "missing": int(checks.get("missing") or 0),
        },
        "corrected": bool(info.get("corrected")),
        "calc_fixed": bool(info.get("calc_fixed")),  # a wrong calculation was sent back to the model
        "points_fixed": bool(info.get("points_fixed")),  # a point left unanswered was sent back to the model
        # the model's own self-check (selfcheck.py): rounds that sent the draft back, issues named, another search
        "critic": {k: (bool(v) if isinstance(v, bool) else int(v or 0)) for k, v in (info.get("critic") or {}).items()
                   if k in ("rounds", "asked", "issues", "searched", "kept")},
        "continued": int(info.get("continued") or 0),  # an answer cut by the length limit was continued, not shipped
        "reviewed": bool(info.get("reviewed")),
        "review_changed": bool(info.get("review_changed")),
        "seconds": round(float(info.get("seconds") or 0.0), 2),
    }
