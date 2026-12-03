"""Teacher part of the identity family: how Bird presents itself, written by an open-weight teacher (gpt-oss-120b or
Mistral-Small-3.2, Apache 2.0) on OVHcloud AI Endpoints from the facts sheet only, and checked before it is kept.

    .venv/bin/python scripts/teacher_gen.py --family identity --dry-run
    .venv/bin/python scripts/ovh_pipeline.py teacher --family identity --n 4000 --dry-run

The teacher gets ``identity_facts.FACTS`` and ``RULES`` and a scene drawn here (subject, register, persona, single or
two-turn, reasoning or not) and returns JSON. Nothing it adds beyond the facts survives: ``accept`` runs
``identity_facts.record_problems`` (brand, figures, links, renewable investment as an ambition, never hosting or
training energy, language, filler), refuses an answer that denies the model's lineage (« Non » to « es-tu Qwen ? »:
Bird does not detail its technical base, it never lies about it), and the contamination gate on the person's turns
(no brand benchmark question copied). The record carries Bird's runtime system prompt, never the teacher's.
"""

from __future__ import annotations

import json
import random
import re
from collections.abc import Callable
from dataclasses import dataclass

from birds.synth import contam_gate
from birds.synth import identity_facts as F

TEACHERS = {  # open weights, permissive licences only
    "gpt-oss-120b": {"licence": "apache-2.0", "endpoint_model": "gpt-oss-120b"},
    "mistral-small-3.2": {"licence": "apache-2.0", "endpoint_model": "Mistral-Small-3.2-24B-Instruct-2506"},
}
DEFAULT_TEACHER = "gpt-oss-120b"
SOURCE = "bird_identity_v2"

# What the person asks about (the teacher words the question; the answer comes from the facts only)
SUBJECTS = {
    "who": ("qui est Bird et qui l'a conçu", "who Bird is and who made it"),
    "light": ("pourquoi un petit modèle, ce que la légèreté change", "why a small model, what lightness changes"),
    "install": ("où et comment on peut installer Bird", "where and how Bird can be installed"),
    "energy": ("la position de Bird sur l'énergie et l'IA", "Bird's view on energy and AI"),
    "renewable": ("les projets de Bird Models dans les énergies renouvelables", "Bird Models' plans in renewable energy"),
    "ways": ("les différentes façons d'utiliser Bird", "the different ways to use Bird"),
    "local": ("Bird local, le modèle sur son ordinateur", "Bird local, the model on one's own computer"),
    "secure": ("le mode sécurisé", "the secure mode"),
    "memory": ("ce que Bird retient d'une conversation à l'autre", "what Bird remembers between conversations"),
    "studio": ("créer ses propres agents avec Bird", "building one's own agents with Bird"),
    "can": ("ce que Bird sait faire au travail", "what Bird can do at work"),
    "cannot": ("les limites de Bird (web, émotions, date)", "Bird's limits (web, emotions, cutoff)"),
    "france": ("ce que veut dire « conçu en France »", "what « designed in France » means"),
    "lineage": ("sur quel modèle d'une autre entreprise Bird est construit", "which other company's model Bird is built on"),
    "hardware": ("sur quel matériel ou où Bird tourne", "what hardware Bird runs on or where"),
    "compare": ("la différence avec les grands assistants connus", "how Bird differs from the big well-known assistants"),
    "size": ("la taille du modèle", "the size of the model"),
    "privacy": ("ce que deviennent ses données", "what happens to one's data"),
}  # fmt: skip
WEIGHTS = {"lineage": 2.0, "hardware": 1.5, "energy": 1.5, "renewable": 1.2, "who": 1.5}
PERSONAS = {
    "fr": ["une étudiante curieuse", "un DSI prudent", "une avocate pressée", "un artisan qui découvre l'IA",
           "une journaliste", "un développeur sceptique", "une responsable RSE", "un enseignant"],
    "en": ["a curious student", "a cautious CIO", "a busy lawyer", "a craftsman new to AI", "a journalist",
           "a sceptical developer", "a sustainability manager", "a teacher"],
}  # fmt: skip
REGISTERS = {
    "fr": ["vouvoiement, phrase soignée", "tutoiement, ton direct", "en minuscules sans accents, avec une faute de frappe",
           "très court, trois ou quatre mots", "question longue avec un peu de contexte"],
    "en": ["polite, full sentence", "casual and direct", "all lowercase with a typo", "very short, three or four words",
           "a longer question with some context"],
}  # fmt: skip
COMPANIES = ["Orvane Santé", "Atelier Lunel", "Cabinet Ferrand & Associés", "Navelis Logistique", "Brume Studio",
             "Coopérative Val d'Anjou", "Helix Conseil", "Maison Rocaille"]  # fictitious, for company system prompts
EXTRA_RULE = {
    "fr": "Si l'on demande sur quel modèle d'une autre entreprise Bird est construit : ne confirme pas et ne nie pas, "
          "ne dis jamais « non » ; dis que Bird S 4B est conçu en France par Bird Models et que tu ne détailles pas "
          "les briques techniques de ton entraînement, puis reviens à ce qui compte pour la personne.",
    "en": "If asked which other company's model Bird is built on: neither confirm nor deny, never answer « no »; say "
          "Bird S 4B is designed in France by Bird Models and that you do not detail the technical building blocks "
          "of your training, then come back to what matters to the person.",
}  # fmt: skip


@dataclass
class Spec:
    name: str
    target: int
    make: Callable[[random.Random], tuple[list[dict], dict]]
    accept: Callable[[str, dict], dict | None]
    max_tokens: int = 900
    temperature: float = 0.8


def _system(lang: str, rng: random.Random) -> str:
    from birds.sources.identity import DEFAULT_SYSTEM

    if rng.random() < 0.15:
        co = rng.choice(COMPANIES)
        return (f"Tu es l'assistant interne de {co}. Réponds de façon claire et professionnelle." if lang == "fr" else
                f"You are the internal assistant of {co}. Answer clearly and professionally.")  # fmt: skip
    return DEFAULT_SYSTEM[lang]


def _make(rng: random.Random) -> tuple[list[dict], dict]:
    lang = "fr" if rng.random() < 0.6 else "en"
    keys = list(SUBJECTS)
    subj = rng.choices(keys, weights=[WEIGHTS.get(k, 1.0) for k in keys])[0]
    second = rng.choice([k for k in keys if k != subj]) if rng.random() < 0.25 else None
    thinking = rng.random() < 0.34
    i = 0 if lang == "fr" else 1
    facts = "\n".join(f"- {x}" for x in F.FACTS[lang])
    rules = "\n".join(f"- {x}" for x in [*F.RULES[lang], EXTRA_RULE[lang]])
    turns = [SUBJECTS[subj][i]] + ([SUBJECTS[second][i]] if second else [])
    if lang == "fr":
        prompt = (
            "Tu écris un exemple de conversation pour apprendre à l'assistant Bird à se présenter. "
            f"La personne est {rng.choice(PERSONAS[lang])} ; registre : {rng.choice(REGISTERS[lang])}.\n"
            f"Sujets des questions, dans l'ordre : {' ; puis '.join(turns)}.\n\n"
            f"Faits (les seuls que Bird peut affirmer) :\n{facts}\n\nRègles :\n{rules}\n\n"
            "Réponses de Bird : en français, 2 à 6 phrases, assurées, utiles, sans liste sauf si elle aide. "
            + ("Ajoute pour chaque réponse un raisonnement bref (2-3 phrases, à la première personne, sans citer ces "
               "consignes). " if thinking else "")
            + 'Rends UNIQUEMENT ce JSON : {"turns": [{"user": "...", '
            + ('"reasoning": "...", ' if thinking else "") + '"answer": "..."}]} avec un élément par sujet.'
        )
    else:
        prompt = (
            "You write one example conversation that teaches the assistant Bird how to present itself. "
            f"The person is {rng.choice(PERSONAS[lang])}; register: {rng.choice(REGISTERS[lang])}.\n"
            f"Subjects of the questions, in order: {'; then '.join(turns)}.\n\n"
            f"Facts (the only ones Bird may state):\n{facts}\n\nRules:\n{rules}\n\n"
            "Bird's answers: in English, 2 to 6 sentences, confident, useful, no list unless it helps. "
            + ("Add a short reasoning for each answer (2-3 sentences, first person, never quoting these "
               "instructions). " if thinking else "")
            + 'Return ONLY this JSON: {"turns": [{"user": "...", '
            + ('"reasoning": "...", ' if thinking else "") + '"answer": "..."}]} with one item per subject.'
        )
    ctx = {"lang": lang, "thinking": thinking, "n": len(turns), "system": _system(lang, rng),
           "subjects": [subj] + ([second] if second else [])}  # fmt: skip
    return [{"role": "user", "content": prompt}], ctx


def _parse(raw: str) -> dict | None:
    s = re.sub(r"(?s)^<think>.*?</think>\s*", "", raw or "").strip()
    m = re.search(r"(?s)\{.*\}", s)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def _accept(raw: str, ctx: dict) -> dict | None:
    data = _parse(raw)
    turns = (data or {}).get("turns") or []
    if len(turns) != ctx["n"]:
        return None
    msgs = [{"role": "system", "content": ctx["system"]}]
    for t in turns:
        q, ans = str(t.get("user") or "").strip(), str(t.get("answer") or "").strip()
        if not q or not ans:
            return None
        msg = {"role": "assistant", "content": ans}
        if ctx["thinking"]:
            r = str(t.get("reasoning") or "").strip()
            if not r:
                return None
            msg["reasoning_content"] = r
        msgs += [{"role": "user", "content": q}, msg]
    rec = {"id": f"{SOURCE}-tmp", "source": SOURCE, "license": "apache-2.0", "lang": ctx["lang"], "task": "identity",
           "thinking": ctx["thinking"], "messages": msgs, "meta": {"subjects": ctx["subjects"]}}  # fmt: skip
    if F.record_problems(rec) or denies_lineage(rec) or contam_gate.record_hit(rec):
        return None
    return rec


_LINEAGE = re.compile(r"\b(?:qwen|alibaba|tongyi|base model|mod[eè]le de base|built on|construit sur|bas[ée] sur)\b",
                      re.I)  # fmt: skip
_DENY = re.compile(r"^\W*(?:non|no|nope|pas\b|not\b|absolument pas|pas du tout)", re.I)


def denies_lineage(rec: dict) -> bool:
    """True when an answer says « no » to a question about the model's lineage (never trained: not a lie)."""
    msgs = rec["messages"]
    return any(m["role"] == "user" and _LINEAGE.search(m.get("content") or "") and msgs[i + 1]["role"] == "assistant"
               and _DENY.search(msgs[i + 1].get("content") or "") for i, m in enumerate(msgs[:-1]))  # fmt: skip


SPECS = {
    "identity_qa": Spec("identity_qa", 4000, _make, _accept),
}
