"""Teacher part of the « answer without a tool » and « follow the format » families (audit §6, families D and F).

    .venv/bin/python scripts/teacher_gen.py --family general --dry-run
    .venv/bin/python scripts/ovh_pipeline.py teacher --family general --n 3000 --dry-run

Failures measured live (docs/measures, 02/12/2026): a web search launched on figures the person gave, a poem of 12
lines for 8, an English answer to a French request, « Objet : » lines and a « Bird » signature in a mail written for
the person, the internal plan leaking (« je dois maintenant… »). Two specs, both with Bird's product tools offered
and NO call in the target (the model learns when not to call):

- ``direct_answer``: the person brings the material (figures, a text to rewrite or summarise); the answer uses only
  that material: every figure of the answer is in the request or is a sum, difference or ratio the checker
  recomputes from it;
- ``format_rules``: an explicit form (N lines, one sentence, N bullets, a mail body without headers or signature, a
  faithful translation); deterministic checkers count lines, sentences and bullets.

Both run ``identity_facts.common_problems`` (language, filler, headers, CJK, plan leak, anglicisms, links, signed
« Bird ») and the contamination gate. Teachers: open weights, Apache 2.0, on OVHcloud AI Endpoints.
"""

from __future__ import annotations

import json
import random
import re
from collections.abc import Callable
from dataclasses import dataclass

from birds.synth import contam_gate
from birds.synth import identity_facts as F

TEACHERS = {
    "gpt-oss-120b": {"licence": "apache-2.0", "endpoint_model": "gpt-oss-120b"},
    "mistral-small-3.2": {"licence": "apache-2.0", "endpoint_model": "Mistral-Small-3.2-24B-Instruct-2506"},
}
DEFAULT_TEACHER = "gpt-oss-120b"
SOURCE = "bird_general_v2"

DIRECT = {  # what the person brings and asks (the teacher writes the request with its material, then the answer)
    "fr": ["un tableau de 4 à 6 chiffres de ventes trimestrielles et la demande du total et de l'évolution",
           "un paragraphe de compte rendu à reformuler plus clairement",
           "un mail reçu à résumer en trois points", "une liste de dépenses à additionner par catégorie",
           "un texte à rendre plus formel", "deux offres chiffrées à comparer", "un extrait de code Python à expliquer",
           "des notes de réunion en vrac à remettre en ordre"],
    "en": ["a table of 4 to 6 quarterly sales figures and a request for the total and the trend",
           "a meeting-notes paragraph to rewrite more clearly", "an email received, to summarise in three points",
           "a list of expenses to add up per category", "a text to make more formal", "two priced offers to compare",
           "a Python snippet to explain", "messy meeting notes to put in order"],
}  # fmt: skip
FORMATS = {  # (form asked, checker key, parameter)
    "fr": [("un poème de {n} vers sur un sujet du quotidien", "lines", (4, 12)),
           ("une réponse en une seule phrase à une question pratique", "sentences", (1, 1)),
           ("une liste de {n} puces d'idées pour un sujet de travail", "bullets", (3, 7)),
           ("le corps d'un mail de relance que la personne enverra elle-même, sans lignes À / Objet et signé "
            "[Votre nom]", "mail", (0, 0)),
           ("la traduction fidèle en français d'un court texte anglais (3 à 5 phrases) fourni dans la demande",
            "translate", (0, 0)),
           ("un haïku (3 vers) en français", "lines", (3, 3))],
    "en": [("a {n}-line poem about an everyday subject", "lines", (4, 12)),
           ("a one-sentence answer to a practical question", "sentences", (1, 1)),
           ("a list of {n} bullet ideas for a work topic", "bullets", (3, 7)),
           ("the body of a follow-up email the person will send themselves, with no To / Subject lines, signed "
            "[Your name]", "mail", (0, 0)),
           ("a faithful English translation of a short French text (3 to 5 sentences) given in the request",
            "translate", (0, 0)),
           ("a haiku (3 lines) in English", "lines", (3, 3))],
}  # fmt: skip


@dataclass
class Spec:
    name: str
    target: int
    make: Callable[[random.Random], tuple[list[dict], dict]]
    accept: Callable[[str, dict], dict | None]
    max_tokens: int = 900
    temperature: float = 0.8


def _runtime(lang: str) -> tuple[str, list]:
    from birds.sources.identity import DEFAULT_SYSTEM
    from birds.tools import BIRD_TOOLS

    return DEFAULT_SYSTEM[lang], BIRD_TOOLS


def _ask(lang: str, scene: str, thinking: bool, extra: str = "") -> str:
    if lang == "fr":
        return (f"Écris un exemple d'échange pour l'assistant Bird. La personne demande : {scene}. {extra}\n"
                "La demande contient tout le matériel utile (chiffres, texte) : Bird répond directement, sans "
                "recherche web ni autre outil, sans rien inventer, en français, sans formule creuse ni conclusion "
                "qui répète. " + ("Ajoute un raisonnement bref (2-3 phrases, première personne). " if thinking else "")
                + 'Rends UNIQUEMENT ce JSON : {"user": "...", ' + ('"reasoning": "...", ' if thinking else "")
                + '"answer": "..."}')  # fmt: skip
    return (f"Write one example exchange for the assistant Bird. The person asks for: {scene}. {extra}\n"
            "The request holds all the material needed (figures, text): Bird answers directly, no web search or "
            "other tool, invents nothing, in English, no filler and no closing summary. "
            + ("Add a short reasoning (2-3 sentences, first person). " if thinking else "")
            + 'Return ONLY this JSON: {"user": "...", ' + ('"reasoning": "...", ' if thinking else "")
            + '"answer": "..."}')  # fmt: skip


def _parse(raw: str) -> dict | None:
    s = re.sub(r"(?s)^<think>.*?</think>\s*", "", raw or "").strip()
    m = re.search(r"(?s)\{.*\}", s)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return None


def _record(data: dict | None, ctx: dict, task: str) -> dict | None:
    if not data:
        return None
    q, ans = str(data.get("user") or "").strip(), str(data.get("answer") or "").strip()
    if not q or not ans:
        return None
    system, tools = _runtime(ctx["lang"])
    msg = {"role": "assistant", "content": ans}
    if ctx["thinking"]:
        r = str(data.get("reasoning") or "").strip()
        if not r:
            return None
        msg["reasoning_content"] = r
    rec = {"id": f"{SOURCE}-tmp", "source": SOURCE, "license": "apache-2.0", "lang": ctx["lang"], "task": task,
           "thinking": ctx["thinking"], "tools": tools, "meta": {"scene": ctx["key"]},
           "messages": [{"role": "system", "content": system}, {"role": "user", "content": q}, msg]}  # fmt: skip
    from birds.schema import errors

    if errors(rec) or contam_gate.record_hit(rec):
        return None
    return rec


# ------------------------------------------------------------------ direct_answer
def _make_direct(rng):
    lang = "fr" if rng.random() < 0.6 else "en"
    thinking = rng.random() < 0.34
    scene = rng.choice(DIRECT[lang])
    return [{"role": "user", "content": _ask(lang, scene, thinking)}], {"lang": lang, "thinking": thinking,
                                                                         "key": scene[:40]}  # fmt: skip


def _derivable(answer: str, asked: str) -> bool:
    """Every figure of the answer is in the request, or a sum / difference / ratio / percentage of its figures."""
    src = [float(x) for x in F.numbers(asked) if len(x) < 15]
    if len(src) > 30:
        return True  # long material: the form checks still run, the arithmetic closure would be too permissive
    ok = set(src)
    for x in src:
        for y in src:
            ok |= {x + y, x - y, y - x}
            if y:
                ok |= {x / y, 100 * x / y, 100 * (x - y) / y}
    ok.add(sum(src))
    if src:
        ok.add(sum(src) / len(src))
    for v in F.numbers(answer):
        f = float(v)
        if not any(abs(f - o) <= max(0.051, abs(o) * 0.006) for o in ok):
            return False
    return True


def _accept_direct(raw, ctx):
    data = _parse(raw)
    rec = _record(data, ctx, "direct_answer")
    if rec is None:
        return None
    ans, q = rec["messages"][-1]["content"], rec["messages"][1]["content"]
    if F.common_problems(ans, ctx["lang"], q, allowed_text=q) or not _derivable(ans, q):
        return None
    return rec


# ------------------------------------------------------------------ format_rules
def _make_format(rng):
    lang = "fr" if rng.random() < 0.6 else "en"
    thinking = rng.random() < 0.3
    form, kind, (lo, hi) = rng.choice(FORMATS[lang])
    n = rng.randint(lo, hi)
    scene = form.format(n=n)
    extra = ("Le nombre demandé doit figurer en toutes lettres ou en chiffres dans la demande." if lang == "fr" else
             "The number asked must appear in the request.") if "{n}" in form else ""  # fmt: skip
    return [{"role": "user", "content": _ask(lang, scene, thinking, extra)}], {"lang": lang, "thinking": thinking,
                                                                               "kind": kind, "n": n,
                                                                               "key": kind}  # fmt: skip


def _lines(text: str) -> list[str]:
    return [x for x in text.strip().splitlines() if x.strip()]


def format_ok(kind: str, n: int, text: str, lang: str) -> bool:
    """Deterministic checks of the form (shared with the tests)."""
    if kind == "lines":
        return len(_lines(text)) == n
    if kind == "sentences":
        return len(re.findall(r"[.!?…](?:\s|$)", text.strip())) <= 1 and "\n" not in text.strip()
    if kind == "bullets":
        return len([x for x in _lines(text) if re.match(r"^\s*(?:[-•*]|\d+[.)])\s", x)]) == n
    if kind == "mail":
        sign = "[Votre nom]" if lang == "fr" else "[Your name]"
        return sign in text and not re.search(r"^\s*(?:à|a|to|objet|subject|de|from)\s*:", text, re.I | re.M)
    if kind == "translate":
        return 1 <= len(re.findall(r"[.!?](?:\s|$)", text)) <= 7
    return False


def _accept_format(raw, ctx):
    rec = _record(_parse(raw), ctx, "format_rules")
    if rec is None:
        return None
    ans, q = rec["messages"][-1]["content"], rec["messages"][1]["content"]
    if not format_ok(ctx["kind"], ctx["n"], ans, ctx["lang"]):
        return None
    if ctx["kind"] in ("lines", "bullets") and str(ctx["n"]) not in q and ctx["n"] != 3:
        return None  # the number must be asked for the model to learn to count it
    probs = [p for p in F.common_problems(ans, ctx["lang"], q, allowed_text=q)
             if not (ctx["kind"] == "translate" and p.startswith("lang:"))]  # fmt: skip
    return None if probs else rec


SPECS = {
    "direct_answer": Spec("direct_answer", 4000, _make_direct, _accept_direct),
    "format_rules": Spec("format_rules", 4000, _make_format, _accept_format, max_tokens=700),
}
