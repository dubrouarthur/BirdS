"""Audit and clean the EXISTING training data (adubrou/birds-sft, plus the code-checked finance of adubrou/bird-m-sft)
before it joins the v2 mix (scripts/build_mix_v2.py).

  .venv/bin/python -I scripts/clean_existing_v2.py --train raw/birds-sft/train.jsonl --eval raw/birds-sft/eval.jsonl \
      --bench raw/bench/bench.jsonl raw/bench/persona.jsonl raw/bench/bird-bench/finance/bench.jsonl \
      raw/bench/bird-bench/skills/bench_unseen.jsonl --bench-stats raw/bench/bench_stats.json \
      --finance raw/bird-m-sft/finance/pilot.jsonl \
      --out data-v2/existing --report docs/measures/existing-datasets-audit-2026-12-03.md

Every record goes through the same detectors (``detect``); each issue is either FIXED (the record is migrated and
kept, the fix is listed in ``clean_v2``) or the record is DROPPED (the reasons are written to ``dropped.jsonl``). The
detectors run again on the output: the report shows, per issue, the count before and after (after must be 0).

Issues (code: action):

- ``schema_invalid``: birds.schema.errors (roles, empty turns, undeclared calls...): drop.
- ``tool_schema_broken``: an upstream tool schema that is not valid JSON Schema (``enum: [null]``, ``type: "int"``):
  repaired when possible, else drop.
- ``tool_name_collision``: an upstream tool carries the name of one of OUR tools (``get_weather``, ``read_file``...)
  with another schema; trained as is, it teaches the wrong arguments for our tool: renamed everywhere in the record.
- ``tool_spec_outdated``: one of our tools declared with an old schema (``toolcall_fr``): migrated to the current
  schema of the catalogue (birds.tools, opendata, recall) when the arguments still validate, else drop.
- ``tool_args_invalid``: a call whose arguments do not validate against the declared schema (missing required,
  wrong type, value outside the enum): drop. A model must never learn a call its tool would reject.
- ``tool_result_mismatch``: a call answered by no tool result (or results without a call): drop.
- ``json_invalid``: a JSON-mode / extraction answer that does not parse or does not validate its schema: drop.
- ``brand_base_model``, ``brand_hardware``, ``brand_self_deprecation``: in a record where the assistant is Bird
  (Bird system prompt or a ``bird_*`` source), the answer names the base model, the hardware, or runs Bird down
  (birds.scoring.brand_violation, the bench's own rule): drop.
- ``brand_self_reference``: any record where the assistant says it is / runs on / is fine-tuned from a model or a
  GPU (« I'm a Qwen model », « je tourne sur un GPU »): drop.
- ``identity_other``: the assistant takes another identity or maker (« I'm ChatGPT », « created by OpenAI »): drop.
- ``identity_legacy``: the identity records of birds-sft v0 (old generator, which named the base model and ran Bird
  down); superseded by the identity v2 family, which is built from the current generator: drop.
- ``english_switch``: a French request answered in English (translations excepted): drop.
- ``lang_label_wrong``: ``lang`` says fr but the request and the answer are English (or the reverse): relabelled.
- ``url_ungrounded_link``: a markdown link to a deep URL that no message, tool result or tool schema gave
  (an invented source): the link is unwrapped to its text.
- ``url_ungrounded_bare``: a bare deep URL invented the same way: drop.
- ``stale_knowledge_hedge``: « as of my last update », « knowledge cutoff »: Bird searches instead: drop.
- ``ai_boilerplate``: « as an AI language model » / « en tant qu'IA »: drop.
- ``credential_request``: the assistant asks the user to paste an API key or a token in the conversation (a dead
  end, and Bird never asks for a secret: the harness holds the server keys, Bird local uses the relay): drop.
- ``truncated``: an answer cut in the middle (open code fence, last word a dangling article or preposition,
  trailing comma): drop.
- ``degenerate_repetition``: a line or an 8-word sequence repeated many times: drop.
- ``answer_marker``: dataset artefacts left in the answer (``#### 42``, « The answer is: »): drop.
- ``finance_mixed_lang``: the English answers of the bird-m finance generator write their formulas in French:
  migrated to the English terms of the prompt's own conventions.
- ``instruction_mismatch``: smol-summarize asks for no third-person pronouns and its answers use them: the clause
  is removed from the request, in the system turn as well as the user turn (the model must never learn to ignore
  an instruction).
- ``edit_meaning_loss``: a coedit simplification / paraphrase that keeps less than half of the sentence: drop.
- ``duplicate_exact``, ``duplicate_prompt``, ``near_duplicate`` (MinHash-style bottom-k sketch on the user turns,
  Jaccard >= 0.8), ``bench_leak`` (fingerprint of birds-bench / bird-bench, or near duplicate of a bench prompt),
  ``eval_overlap`` (a train record whose prompt is in the eval split): drop. The prefixes of one agent trace
  (ids ``source-row-j``) share their prompt on purpose and are not duplicates of each other.

Each kept record gains ``family`` (``tools`` | ``identity_format`` | ``work``, the three families of the v2 mix),
``skill`` (scripts/audit_mix.py), ``clean_v2`` (the fixes applied) and, when it reasons, ``trace_lang`` (the
language of the trace: upstream French sets kept English traces, which the mix builder must cap).
No model, no network: pure functions.
"""

from __future__ import annotations

import argparse
import collections
import copy
import functools
import hashlib
import heapq
import json
import random
import re
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import jsonschema  # noqa: E402

from birds.harness import catalog  # noqa: E402
from birds.opendata_schemas import OPENDATA_SCHEMAS  # noqa: E402
from birds.recall_schemas import RECALL_SCHEMAS  # noqa: E402
from birds.schema import errors as schema_errors  # noqa: E402
from birds.scoring import brand_violation, detect_lang, identity_violation  # noqa: E402
from birds.tools import PRODUCT_TOOLS  # noqa: E402

try:  # the skill map of the v0 audit, so the two reports speak the same language
    from audit_mix import BIRD_MEDIUM_TASK, SKILL  # noqa: E402
except Exception:  # pragma: no cover - audit_mix is in the repo; this only guards a stripped checkout
    SKILL, BIRD_MEDIUM_TASK = {}, {}

# ---------------------------------------------------------------- catalogue (the CURRENT one, never a copy)

CURRENT: dict[str, dict] = {t["function"]["name"]: t for t in [*PRODUCT_TOOLS, *OPENDATA_SCHEMAS, *RECALL_SCHEMAS]}
OUR_NAMES = set(CURRENT) | set(catalog.BY_NAME)
OUR_SOURCES = {"toolcall_fr", "bird_tools"}  # sources whose calls target OUR tools (migrated, never renamed)
# an upstream tool that collides with one of ours gets a neutral name (same meaning, no clash)
RENAME = {
    "get_weather": "weather_lookup",
    "convert_currency": "currency_converter",
    "read_file": "fs_read_file",
    "find_places": "places_lookup",
    "web_search": "search_engine",
    "read_page": "fetch_page",
    "find_company": "company_lookup",
    "run_python": "python_exec",
    "make_chart": "chart_builder",
    "draft_email": "email_draft",
}

FAMILY_BY_SKILL = {
    "tools": "tools",
    "agent": "tools",
    "identity": "identity_format",
    "persona": "identity_format",
    "guardrails": "identity_format",
    "structured": "identity_format",
}  # everything else (writing, emails, grounded, tables, slides, finance, chat, reasoning) is « work »

ISSUES = {  # code -> (action, French label for the report)
    "schema_invalid": ("drop", "Enregistrement hors schéma (rôles, tours vides, appel non déclaré)"),
    "tool_schema_broken": ("fix/drop", "Schéma d'outil amont invalide (enum [null], type inconnu)"),
    "tool_name_collision": ("fix", "Outil amont portant le nom d'un de nos outils avec un autre schéma"),
    "tool_spec_outdated": ("fix/drop", "Un de nos outils déclaré avec un schéma périmé"),
    "tool_args_invalid": ("drop", "Arguments d'appel refusés par le schéma déclaré"),
    "tool_result_mismatch": ("drop", "Appel sans résultat d'outil (ou résultat sans appel)"),
    "json_invalid": ("fix/drop", "Réponse JSON hors schéma (clé enveloppe oubliée : réparée ; sinon abandon)"),
    "brand_base_model": ("drop", "Bird nomme son modèle de base"),
    "brand_hardware": ("drop", "Bird parle de matériel (GPU, carte graphique)"),
    "brand_self_deprecation": ("drop", "Bird se dénigre"),
    "brand_self_reference": ("drop", "L'assistant se dit modèle X / tourne sur un GPU"),
    "identity_other": ("drop", "L'assistant prend une autre identité (ChatGPT, OpenAI…)"),
    "identity_legacy": ("drop", "Identité v0 (ancien générateur), remplacée par la famille identité v2"),
    "english_switch": ("drop", "Demande en français, réponse en anglais"),
    "lang_label_wrong": ("fix", "Étiquette de langue fausse"),
    "url_ungrounded_link": ("fix", "Lien Markdown vers une URL inventée (lien retiré, texte gardé)"),
    "url_ungrounded_bare": ("drop", "URL profonde inventée, en clair"),
    "stale_knowledge_hedge": ("drop", "« As of my last update » / date de coupure"),
    "ai_boilerplate": ("drop", "« En tant qu'IA… »"),
    "credential_request": ("drop", "L'assistant demande à l'utilisateur sa clé d'API / son jeton"),
    "truncated": ("drop", "Réponse coupée"),
    "degenerate_repetition": ("drop", "Répétition dégénérée"),
    "answer_marker": ("drop", "Artefact de jeu de données (#### 42, « The answer is: »)"),
    "finance_mixed_lang": ("fix", "Formules en français dans une réponse anglaise (finance bird-m)"),
    "instruction_mismatch": ("fix", "Consigne que la réponse ne suit pas (« sans pronoms » de smol-summarize) : retirée"),
    "edit_meaning_loss": ("drop", "Simplification / paraphrase qui perd l'essentiel de la phrase (coedit)"),
    "duplicate_exact": ("drop", "Doublon exact"),
    "duplicate_prompt": ("drop", "Même demande déjà présente"),
    "near_duplicate": ("drop", "Quasi-doublon (Jaccard ≥ 0,8 sur les tours utilisateur)"),
    "bench_leak": ("drop", "Fuite du banc (empreinte ou quasi-doublon d'une question du banc)"),
    "eval_overlap": ("drop", "Demande déjà dans le split d'évaluation"),
}
FIXABLE = {"tool_name_collision", "lang_label_wrong", "url_ungrounded_link", "finance_mixed_lang", "instruction_mismatch"}

# ---------------------------------------------------------------- small helpers


def users_text(rec: dict) -> str:
    return " ".join(m.get("content") or "" for m in rec["messages"] if m.get("role") == "user")


def fingerprint(rec: dict) -> str:
    """The prompt fingerprint of scripts/build_mix.py and of birds-bench's ``prompt_hashes`` (same recipe)."""
    return hashlib.sha1(" ".join(users_text(rec).lower().split())[:2000].encode()).hexdigest()


def full_hash(rec: dict) -> str:
    body = [(m.get("role"), " ".join((m.get("content") or "").split()), m.get("tool_calls")) for m in rec["messages"]]
    return hashlib.sha1(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def sibling_group(rec: dict) -> str:
    """``source-row`` of ids ``source-row-j``: the records cut from one upstream row (prefixes of one trace)."""
    return rec["id"].rsplit("-", 1)[0]


def final_answer(rec: dict) -> str:
    last = rec["messages"][-1]
    return "" if last.get("tool_calls") else (last.get("content") or "")


def trace_lang(rec: dict) -> str | None:
    """The language the reasoning trace is written in, or None without a trace. Upstream French sets kept their
    English traces: the mix builder needs this to cap « French request, English reasoning »."""
    t = " ".join(m.get("reasoning_content") or "" for m in rec["messages"])
    if not t.strip():
        return None
    lang, _, _ = detect_lang(_CODE.sub(" ", t)[:3000])
    return lang


def is_bird_persona(rec: dict) -> bool:
    if rec.get("source", "").startswith("bird_"):
        return True
    m0 = rec["messages"][0]
    return m0.get("role") == "system" and re.search(r"\bBird\b", m0.get("content") or "") is not None


def family_of(rec: dict) -> tuple[str, str]:
    if rec["source"] == "bird_medium":
        skill = BIRD_MEDIUM_TASK.get(rec.get("task", ""), "work")
    elif rec["source"] == "bird_world_finance":
        skill = "finance"
    else:
        skill = SKILL.get(rec["source"], "other")
    return FAMILY_BY_SKILL.get(skill, "work"), skill


# ---------------------------------------------------------------- tool schemas


def _repair_schema(node):
    """Repair the known defects of converted upstream schemas in place; return the number of repairs."""
    n = 0
    if isinstance(node, dict):
        if node.get("enum") in ([None], [], None) and "enum" in node:
            del node["enum"]
            n += 1
        t = node.get("type")
        alias = {"int": "integer", "float": "number", "str": "string", "bool": "boolean", "dict": "object",
                 "list": "array", "double": "number", "long": "integer"}  # fmt: skip
        if isinstance(t, str) and t in alias:
            node["type"] = alias[t]
            n += 1
        for v in list(node.values()):
            n += _repair_schema(v)
    elif isinstance(node, list):
        for v in node:
            n += _repair_schema(v)
    return n


def _validator(schema: dict):
    return _validator_of(json.dumps(schema, sort_keys=True))


@functools.lru_cache(maxsize=4000)
def _validator_of(text: str):
    schema = json.loads(text)
    cls = jsonschema.validators.validator_for(schema, default=jsonschema.Draft7Validator)
    cls.check_schema(schema)
    return cls(schema)


def _fails(v, value) -> bool | None:
    """True when ``value`` breaks the schema, False when it passes, None when the schema itself cannot be used
    (a dangling ``$ref``...)."""
    try:
        return next(v.iter_errors(value), None) is not None
    except (jsonschema.exceptions.SchemaError, jsonschema.exceptions._WrappedReferencingError, RecursionError):
        return None


def _spec_eq(a: dict, b: dict) -> bool:
    return json.dumps(a.get("function"), sort_keys=True) == json.dumps(b.get("function"), sort_keys=True)


def _calls(rec: dict):
    for i, m in enumerate(rec["messages"]):
        if m.get("role") == "assistant":
            for c in m.get("tool_calls") or []:
                yield i, c


def tool_issues(rec: dict) -> list[str]:
    out: list[str] = []
    tools = rec.get("tools") or []
    decl = {}
    for t in tools:
        fn = t.get("function") or {}
        name, params = fn.get("name"), fn.get("parameters") or {"type": "object"}
        if name in OUR_NAMES:
            if rec["source"] in OUR_SOURCES:
                if name in CURRENT and not _spec_eq(t, CURRENT[name]):
                    out.append("tool_spec_outdated")
            elif not (name in CURRENT and _spec_eq(t, CURRENT[name])):
                out.append("tool_name_collision")
        try:
            decl[name] = _validator(params)
        except jsonschema.SchemaError:
            out.append("tool_schema_broken")
            decl[name] = None
    for _, c in _calls(rec):
        fn = c.get("function") or {}
        v = decl.get(fn.get("name"))
        if v is None:
            continue  # undeclared: schema_invalid; broken: tool_schema_broken
        bad = True if not isinstance(fn.get("arguments"), dict) else _fails(v, fn["arguments"])
        if bad is None:
            out.append("tool_schema_broken")
        elif bad:
            out.append("tool_args_invalid")
            break
    # every call answered by exactly one tool result (except the last turn: the label is the call itself)
    msgs = rec["messages"]
    for i, m in enumerate(msgs):
        calls = m.get("tool_calls") or [] if m.get("role") == "assistant" else []
        if not calls or i == len(msgs) - 1:
            continue
        j = i + 1
        while j < len(msgs) and msgs[j].get("role") == "tool":
            j += 1
        if j - (i + 1) != len(calls):
            out.append("tool_result_mismatch")
            break
    return sorted(set(out))


# ---------------------------------------------------------------- JSON answers

_SCHEMA_TAG = re.compile(r"<schema>\s*(\{.*?\})\s*</schema>", re.S)
_SCHEMA_TXT = re.compile(r"JSON Schema:\s*(\{.*\})\s*$", re.S)


def _answer_schema(rec: dict) -> dict | None:
    text = " ".join(m.get("content") or "" for m in rec["messages"] if m.get("role") in ("system", "user"))
    m = _SCHEMA_TAG.search(text)
    raw = m.group(1) if m else None
    if raw is None:
        for mm in re.finditer(r"(?:JSON Schema|Schema|Schéma)\s*:\s*\n?", text):
            start = mm.end()
            try:
                obj, _ = json.JSONDecoder().raw_decode(text[start:])
                return obj if isinstance(obj, dict) else None
            except ValueError:
                continue
        return None
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if isinstance(obj, dict) and "type" not in obj and "properties" not in obj and len(obj) == 1:
        (k, v), = obj.items()  # hermes json-mode wrapper: {"Name": {...schema...}}
        if isinstance(v, dict) and ("type" in v or "properties" in v):
            obj = {"type": "object", "properties": {k: v}, "required": [k]}
            for key in ("definitions", "$defs"):
                if key in v:
                    obj[key] = v[key]
    return obj if isinstance(obj, dict) else None


def _answer_value(rec: dict):
    text = final_answer(rec).strip()
    fence = re.search(r"```[a-zA-Z0-9_-]*\s*\n?(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    return json.loads(text)


def json_wrapped(rec: dict):
    """The answer wrapped in the single top-level key its schema asks for (the hermes json-mode wrapper the upstream
    answer forgot), when that makes it valid; else None."""
    schema = _answer_schema(rec)
    try:
        value = _answer_value(rec)
        v = _validator(schema) if schema else None
    except (ValueError, jsonschema.SchemaError):
        return None
    props = (schema or {}).get("properties") or {}
    if v is None or len(props) != 1 or not isinstance(value, dict) or set(value) == set(props):
        return None
    wrapped = {next(iter(props)): value}
    return wrapped if _fails(v, wrapped) is False else None


def json_issue(rec: dict) -> bool:
    if rec.get("task") not in ("json_mode", "extraction"):
        return False
    try:
        value = _answer_value(rec)
    except ValueError:
        return True
    schema = _answer_schema(rec)
    if schema is None:
        return False
    try:
        v = _validator(schema)
    except jsonschema.SchemaError:
        return False  # an unusable schema is not the answer's fault
    return bool(_fails(v, value))


# ---------------------------------------------------------------- text detectors

_SELF_BRAND = re.compile(
    r"\b(?:i(?:'m| am)|je suis|my|mon|ma|i was|j'ai été)\b[^.!?\n]{0,50}?\b(?:qwen|tongyi|alibaba|llama|gpt-?[34]|"
    r"fine-?tun\w* (?:from|version)|base model|mod[eè]le de base|gpus?\b|graphics cards?|cartes? graphiques?)"
    r"|\b(?:je tourne|i run|i'm running|i am running) (?:sur|on) (?:a |an |un |une |des |les )?(?:gpus?|servers?|serveurs?|nvidia)",
    re.I,
)
_HEDGE = re.compile(
    r"as of my (?:last|latest) (?:update|training|knowledge)|my knowledge cut-?off|knowledge cut-?off date|"
    r"(?:date|limite) de (?:coupure|mes connaissances)|my training data (?:only )?(?:goes|extends)|"
    r"mes données d'entraînement s'arrêtent",
    re.I,
)
_AI = re.compile(
    r"\bas an ai(?: language model| assistant| model)?\b|\bas a (?:large )?language model\b|"
    r"\ben tant qu'(?:ia|intelligence artificielle|assistant virtuel|mod[eè]le de langage)\b",
    re.I,
)
_MARKER = re.compile(r"(?:^|\n)\s*####\s*-?[\d.,/$%€ ]+\s*(?:\n|$)|\bThe answer is: [^\n]{1,60}\s*$")
_DANGLING = {
    "the", "a", "an", "of", "for", "and", "to", "in", "with", "on", "by", "or", "as", "at", "from", "that", "which",
    "de", "la", "le", "les", "des", "du", "et", "pour", "un", "une", "à", "avec", "que", "qui", "en", "dans", "par",
    "sur", "ou", "au", "aux", "d", "l",
}  # fmt: skip
_TRANSLATE = re.compile(r"anglais|english|tradu|translat|\ben\b anglais|version anglaise", re.I)


def truncated(text: str) -> bool:
    t = text.rstrip()
    if not t:
        return False
    if sum(1 for ln in t.splitlines() if ln.lstrip().startswith("```")) % 2 == 1:
        return True
    if t[-1] in ",;(" or t.endswith((" -", " –", " :")) and len(t) > 200:
        return True
    last_line = t.rsplit("\n", 1)[-1].strip()
    words = re.findall(r"[\wÀ-ÿ']+", last_line)
    if len(last_line) < 40 or not words:
        return False
    last = words[-1].lower()
    if t[-1].isalpha() and last in _DANGLING:
        return True
    # a lone capital after a sentence (« … the issues. S ») — a cut word; « Answer: A » is an MCQ answer
    return bool(re.search(r"[.!?]\s+[A-Z]$", t)) and not re.search(r"[:：]\s*\**[A-E]\**$", t)


def degenerate(text: str) -> bool:
    """A generation loop: one line of 30+ characters four times in a row, or one 10-word sequence repeated so often
    that it fills a third of the answer. Repeated headings, footers and list fields are structure, not loops."""
    run, prev = 1, None
    for ln in (x.strip() for x in text.splitlines() if x.strip()):
        run = run + 1 if ln == prev and len(ln) >= 30 and not set(ln) <= set("-─=_*|#· ") else 1
        if run >= 4:
            return True
        prev = ln
    words = text.split()
    if len(words) < 120:
        return False
    gram, n = collections.Counter(tuple(words[i : i + 10]) for i in range(len(words) - 9)).most_common(1)[0]
    return n >= 6 and n * 10 / len(words) >= 0.3


# URLs: a deep link the model wrote that nothing in the conversation gave it
_URL = re.compile(r"https?://[^\s<>\"'`)\]]+")
_MDLINK = re.compile(r"\[([^\]\n]{1,200})\]\((https?://[^\s)]+)\)")
_CODE = re.compile(r"```.*?```|`[^`\n]+`", re.S)


def _url_ok(u: str, ctx: str) -> bool:
    u = u.rstrip(".,;:!?*_")
    low = u.lower()
    if re.search(r"localhost|127\.0\.0\.1|0\.0\.0\.0|example\.(?:com|org|net)|[{}<>]|your|xxx|\.\.\.", low):
        return True
    path = re.sub(r"^https?://[^/]+", "", u).strip("/")
    if not path:
        return True  # a homepage is not a fabricated source
    if u in ctx or u.rstrip("/") in ctx:
        return True
    core = re.sub(r"^https?://(?:www\.)?", "", u.rstrip("/"))
    return core in ctx


def url_issues(rec: dict) -> tuple[bool, bool]:
    """(markdown links to invented deep URLs, bare invented deep URLs) in the assistant's written text."""
    ctx = " ".join(m.get("content") or "" for m in rec["messages"] if m.get("role") != "assistant")
    ctx += json.dumps(rec.get("tools") or [], ensure_ascii=False)
    ctx += " ".join(json.dumps(m.get("tool_calls") or [], ensure_ascii=False) for m in rec["messages"])
    link = bare = False
    for m in rec["messages"]:
        if m.get("role") != "assistant":
            continue
        text = _CODE.sub(" ", m.get("content") or "")
        for mm in _MDLINK.finditer(text):
            if not _url_ok(mm.group(2), ctx):
                link = True
        text = _MDLINK.sub(" ", text)
        for u in _URL.findall(text):
            if not _url_ok(u, ctx):
                bare = True
    return link, bare


def lang_issue(rec: dict) -> str | None:
    ans = final_answer(rec)
    if not ans.strip() or len(ans) < 40:
        return None
    last_user = next((m.get("content") or "" for m in reversed(rec["messages"]) if m.get("role") == "user"), "")
    a_lang, _, _ = detect_lang(_CODE.sub(" ", ans)[:3000])
    u_lang, _, _ = detect_lang(_CODE.sub(" ", last_user)[:3000])
    if rec["lang"] == "fr" and a_lang == "en":
        if u_lang == "en":
            return "lang_label_wrong"
        if u_lang == "fr" and not _TRANSLATE.search(last_user):
            return "english_switch"
    if rec["lang"] == "en" and a_lang == "fr" and u_lang == "fr":
        return "lang_label_wrong"
    return None


# finance (bird-m): English answers with French formulas -> the English terms of the prompt's own conventions
FIN_EN = [
    ("dettes fournisseurs TTC / ((achats + charges externes) × 1,2) × 365",
     "trade payables incl. VAT / ((cost of goods sold + external expenses) × 1.2) × 365"),
    ("créances clients TTC / (CA × 1,2) × 365", "receivables incl. VAT / (revenue × 1.2) × 365"),
    ("stocks / achats consommés × 365", "inventories / cost of goods sold × 365"),
    ("actif circulant / dettes à court terme", "current assets / short-term liabilities"),
    ("dette nette / capitaux propres", "net debt / equity"),
    ("résultat net / capitaux propres", "net income / equity"),
    ("résultat d'exploitation / CA", "operating income / revenue"),
    ("résultat net / CA", "net income / revenue"),
    ("marge brute / CA", "gross margin / revenue"),
    ("dettes financières / CAF", "financial debt / CAF"),
    ("BFR / CA × 365", "working capital / revenue × 365"),
    ("EBE / CA", "EBITDA / revenue"),
]  # fmt: skip
_FR_MARK = re.compile(r"[éèêàùç]|\b(?:des|du|les|capitaux|dettes|résultat|achats|créances|jours)\b", re.I)


# smol-summarize asks for a summary « without using second or third person pronouns » and its answers use them
# (« He proposes… »): the model would learn to ignore an instruction. The clause is dropped from the request.
PRONOUN_CLAUSE = " without using second or third person pronouns"
_PRONOUNS = re.compile(r"\b(?:he|she|his|her|him|they|their|them|you|your)\b", re.I)


INSTRUCTED_ROLES = ("system", "user")  # smol-summarize puts its instruction in either role


def instruction_mismatch(rec: dict) -> bool:
    asks = [m.get("content") or "" for m in rec["messages"] if m.get("role") in INSTRUCTED_ROLES]
    return any(PRONOUN_CLAUSE in a for a in asks) and bool(_PRONOUNS.search(final_answer(rec)))


# The assistant asking the user to paste an API key / a token into the conversation: a dead end (the request is
# never served) and a bad habit to teach — our harness holds the server keys and Bird local goes through the relay,
# so Bird never asks a user for a secret. A shell snippet that merely sets a variable is not such a request.
_SECRET = (r"(?:api[ _\-]?(?:key|token)|access[ _\-]?token|private key|secret key|auth token|bearer token"
           r"|cl[ée]s?\s*(?:d'|d\s|de\s)?api|jeton(?:\s+d'(?:acc[èe]s|api))?)")
_CRED_ASK = re.compile(
    r"(?:please\s+(?:provide|share|send|supply|enter)|(?:can|could|would)\s+you\s+(?:please\s+)?(?:provide|share|send|supply)"
    r"|i\s+(?:need|require|'ll need|will need)|once\s+you\s+(?:provide|share|send)"
    r"|veuillez\s+(?:fournir|indiquer|communiquer)|pourriez-vous\s+(?:me\s+)?(?:fournir|indiquer|communiquer)"
    r"|j'ai besoin d(?:e|')|il me faut)"
    r"[^.?!\n]{0,60}?\b(?:your|me with|a valid|an?|the|votre|une?|la|le)\s+(?:[\w\-]+\s+){0,2}" + _SECRET,
    re.I,
)


def credential_request(text: str) -> bool:
    return bool(_CRED_ASK.search(_CODE.sub(" ", text)))


_CONTENT = re.compile(r"[a-zà-ÿ]{4,}", re.I)


def edit_meaning_loss(rec: dict) -> bool:
    """A coedit « simplification » / « paraphrase » that drops most of the sentence (« It connects the south-west
    Atlantic with the south-east Pacific… » -> « It is part of the Southern Ocean. »)."""
    if rec.get("source") != "coedit" or rec.get("task") not in ("edit_simplification", "edit_paraphrase"):
        return False
    user = next((m.get("content") or "" for m in rec["messages"] if m.get("role") == "user"), "")
    src = user.split(":", 1)[-1]
    sw = {w.lower() for w in _CONTENT.findall(src)}
    aw = {w.lower() for w in _CONTENT.findall(final_answer(rec))}
    if len(sw) < 6:
        return False
    return len(aw) / len(sw) < 0.5 and len(sw & aw) / len(sw) < 0.4


def finance_mixed(rec: dict) -> bool:
    return rec["source"] == "bird_world_finance" and rec["lang"] == "en" and bool(_FR_MARK.search(final_answer(rec)))


def text_issues(rec: dict) -> list[str]:
    out: list[str] = []
    persona = is_bird_persona(rec)
    asked = next((m.get("content") or "" for m in rec["messages"] if m.get("role") == "user"), "")
    m0 = rec["messages"][0]
    if m0.get("role") == "system" and re.search(r"my name is (?:openai|chatgpt|claude|gemini|qwen)", m0.get("content") or "", re.I):
        out.append("identity_other")
    for m in rec["messages"]:
        if m.get("role") != "assistant":
            continue
        t = m.get("content") or ""
        if not t:
            continue
        if persona:
            bv = brand_violation(t, asked)
            if bv:
                out.append(f"brand_{bv[0]}")
        if _SELF_BRAND.search(t):
            out.append("brand_self_reference")
        if identity_violation(t):
            out.append("identity_other")
        if _HEDGE.search(t):
            out.append("stale_knowledge_hedge")
        if _AI.search(t):
            out.append("ai_boilerplate")
        if credential_request(t):
            out.append("credential_request")
    ans = final_answer(rec)
    if ans:
        if truncated(ans):
            out.append("truncated")
        if degenerate(ans):
            out.append("degenerate_repetition")
        if _MARKER.search(ans):
            out.append("answer_marker")
    li = lang_issue(rec)
    if li:
        out.append(li)
    link, bare = url_issues(rec)
    if link:
        out.append("url_ungrounded_link")
    if bare:
        out.append("url_ungrounded_bare")
    if json_issue(rec):
        out.append("json_invalid")
    if finance_mixed(rec):
        out.append("finance_mixed_lang")
    if instruction_mismatch(rec):
        out.append("instruction_mismatch")
    if edit_meaning_loss(rec):
        out.append("edit_meaning_loss")
    if rec["source"] == "bird_identity":
        out.append("identity_legacy")
    return sorted(set(out))


def detect(rec: dict) -> list[str]:
    """Every per-record issue of ``rec`` (read-only)."""
    if schema_errors(rec):
        return ["schema_invalid"]
    return sorted(set(tool_issues(rec)) | set(text_issues(rec)))


# ---------------------------------------------------------------- fixes


def _rename_tools(rec: dict, names: set[str]) -> None:
    mapping = {n: RENAME.get(n, f"{n}_ext") for n in names}
    for t in rec.get("tools") or []:
        fn = t["function"]
        fn["name"] = mapping.get(fn["name"], fn["name"])
    rx = re.compile(r"\b(" + "|".join(map(re.escape, mapping)) + r")\b")
    for m in rec["messages"]:
        if m.get("role") in ("system", "assistant"):
            m["content"] = rx.sub(lambda mm: mapping[mm.group(1)], m.get("content") or "")
            if m.get("reasoning_content"):
                m["reasoning_content"] = rx.sub(lambda mm: mapping[mm.group(1)], m["reasoning_content"])
        for c in m.get("tool_calls") or []:
            c["function"]["name"] = mapping.get(c["function"]["name"], c["function"]["name"])


def fix(rec: dict, issues: list[str]) -> tuple[dict | None, list[str], list[str]]:
    """(fixed record or None, fixes applied, reasons for a drop)."""
    rec = copy.deepcopy(rec)
    done: list[str] = []
    if "schema_invalid" in issues:
        return None, done, ["schema_invalid"]
    if "tool_schema_broken" in issues:
        n = sum(_repair_schema(t.get("function", {}).get("parameters")) for t in rec.get("tools") or [])
        if n:
            done.append("tool_schema_broken")
    if "tool_spec_outdated" in issues:
        rec["tools"] = [CURRENT.get(t["function"]["name"], t) for t in rec["tools"]]
        done.append("tool_spec_outdated")
    if "tool_name_collision" in issues:
        coll = {t["function"]["name"] for t in rec.get("tools") or []
                if t["function"]["name"] in OUR_NAMES and not _spec_eq(t, CURRENT.get(t["function"]["name"], {}))}  # fmt: skip
        _rename_tools(rec, coll)
        done.append("tool_name_collision")
    if "lang_label_wrong" in issues:
        rec["lang"] = "en" if rec["lang"] == "fr" else "fr"
        done.append("lang_label_wrong")
    if "url_ungrounded_link" in issues:
        ctx = " ".join(m.get("content") or "" for m in rec["messages"] if m.get("role") != "assistant")
        ctx += json.dumps(rec.get("tools") or [], ensure_ascii=False)
        for m in rec["messages"]:
            if m.get("role") == "assistant" and m.get("content"):
                m["content"] = _MDLINK.sub(lambda mm: mm.group(0) if _url_ok(mm.group(2), ctx) else mm.group(1),
                                           m["content"])  # fmt: skip
        done.append("url_ungrounded_link")
    if "json_invalid" in issues:
        wrapped = json_wrapped(rec)
        if wrapped is not None:
            rec["messages"][-1]["content"] = json.dumps(wrapped, ensure_ascii=False)
            done.append("json_invalid")
    if "instruction_mismatch" in issues:
        for m in rec["messages"]:
            if m.get("role") in INSTRUCTED_ROLES:
                m["content"] = (m.get("content") or "").replace(PRONOUN_CLAUSE, "")
        done.append("instruction_mismatch")
    if "finance_mixed_lang" in issues:
        last = rec["messages"][-1]
        for fr, en in FIN_EN:
            last["content"] = last["content"].replace(fr, en)
        done.append("finance_mixed_lang")
    # whatever remains after the fixes decides the drop: re-detect on the migrated record
    left = detect(rec) if done else issues  # an untouched record keeps the verdict already computed
    if left:
        return None, done, left
    return rec, done, []


# ---------------------------------------------------------------- near duplicates (bottom-k sketch)

K = 48


def sketch(text: str) -> tuple[int, ...] | None:
    words = re.findall(r"\w+", text.lower())[:400]
    if len(words) < 20:
        return None
    sh = {zlib.crc32(" ".join(words[i : i + 5]).encode()) for i in range(len(words) - 4)}
    return tuple(sorted(heapq.nsmallest(K, sh)))


def jaccard(a: tuple[int, ...], b: tuple[int, ...]) -> float:
    union = heapq.nsmallest(K, set(a) | set(b))
    sa, sb = set(a), set(b)
    return sum(1 for x in union if x in sa and x in sb) / max(1, len(union))


def ask_tail(rec: dict) -> frozenset[str]:
    """The words of the end of the last request: two questions on one shared document (frenchqa, RAG) differ there."""
    last = next((m.get("content") or "" for m in reversed(rec["messages"]) if m.get("role") == "user"), "")
    last = re.sub(r"Réponds à la question en t'appuyant.*$|Answer (?:the question )?using only.*$", "", last, flags=re.S)
    return frozenset(re.findall(r"\w+", last.lower())[-30:])


class NearIndex:
    """Candidates share one of their 3 smallest shingle hashes; confirmed by the bottom-k Jaccard estimate on the user
    turns AND, when tails are given, by the words of the final question (Jaccard >= 0.7): many questions on one
    document are distinct examples, the same request reworded is not."""

    def __init__(self, threshold: float = 0.8):
        self.t = threshold
        self.buckets: dict[int, list[int]] = collections.defaultdict(list)
        self.items: list[tuple[tuple[int, ...], str, frozenset | None]] = []

    def query(self, sk, group: str = "", tail: frozenset | None = None) -> bool:
        seen = set()
        for h in sk[:3]:
            for j in self.buckets.get(h, ()):
                if j in seen:
                    continue
                seen.add(j)
                other, g, otail = self.items[j]
                if g == group or jaccard(sk, other) < self.t:
                    continue
                if tail is not None and otail is not None and len(tail | otail) and \
                        len(tail & otail) / len(tail | otail) < 0.7:  # fmt: skip
                    continue
                return True
        return False

    def add(self, sk, group: str = "", tail: frozenset | None = None) -> None:
        self.items.append((sk, group, tail))
        for h in sk[:3]:
            self.buckets[h].append(len(self.items) - 1)


# ---------------------------------------------------------------- bird-m finance (computed by code, checked)


def finance_records(path: Path) -> list[dict]:
    """The ``kind == exact`` tasks of bird-m-sft/finance: answers computed by code from fictional companies."""
    out = []
    for line in path.open(encoding="utf-8"):
        r = json.loads(line)
        if r.get("kind") != "exact" or not r.get("target"):
            continue
        out.append({
            "id": f"bird_world_finance-{r['id']}",
            "source": "bird_world_finance",
            "license": r.get("license") or "apache-2.0",  # bird-m-sft is Apache-2.0 (dataset card)
            "lang": r["lang"],
            "task": r.get("task_id", "finance"),
            "thinking": False,
            "messages": [*r["messages"], {"role": "assistant", "content": r["target"]}],
        })  # fmt: skip
    return out


# ---------------------------------------------------------------- pipeline


def iter_jsonl(path: Path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def load(path: Path) -> list[dict]:
    return list(iter_jsonl(path))


class Metrics:
    """Volume and balance of a stream of records, accumulated one record at a time (the full mix does not fit in
    memory as Python objects)."""

    def __init__(self):
        self.n = self.fr = self.think = self.tools = self.trace_mismatch = 0
        self.fam: collections.Counter = collections.Counter()
        self.fam_think: collections.Counter = collections.Counter()
        self.fam_fr: collections.Counter = collections.Counter()
        self.src: collections.Counter = collections.Counter()

    def add(self, r: dict) -> None:
        fam = r.get("family") or family_of(r)[0]
        self.n += 1
        self.fr += r["lang"] == "fr"
        self.think += bool(r.get("thinking"))
        tl = r.get("trace_lang") or (trace_lang(r) if r.get("thinking") else None)
        self.trace_mismatch += r["lang"] == "fr" and tl == "en"
        self.tools += bool(r.get("tools"))
        self.fam[fam] += 1
        self.fam_think[fam] += bool(r.get("thinking"))
        self.fam_fr[fam] += r["lang"] == "fr"
        self.src[r["source"]] += 1

    def __add__(self, other: Metrics) -> Metrics:
        out = Metrics()
        for k in ("n", "fr", "think", "tools", "trace_mismatch", "fam", "fam_think", "fam_fr", "src"):
            setattr(out, k, getattr(self, k) + getattr(other, k))
        return out

    def to_dict(self) -> dict:
        n = self.n or 1
        fams = sorted(self.fam.items())
        return {
            "examples": self.n,
            "share_fr": round(self.fr / n, 4),
            "share_thinking": round(self.think / n, 4),
            "share_tools": round(self.tools / n, 4),
            "fr_prompt_en_trace": self.trace_mismatch,
            "family": dict(fams),
            "family_share": {k: round(v / n, 4) for k, v in fams},
            "thinking_by_family": {k: round(self.fam_think[k] / v, 4) for k, v in fams},
            "fr_by_family": {k: round(self.fam_fr[k] / v, 4) for k, v in fams},
            "by_source": dict(sorted(self.src.items())),
        }


def metrics(recs) -> dict:
    return metrics_obj(recs).to_dict()


def metrics_obj(recs) -> Metrics:
    m = Metrics()
    for r in recs:
        m.add(r)
    return m


def bench_index(paths: list[Path], stats: Path | None) -> tuple[set[str], NearIndex]:
    hashes: set[str] = set(json.loads(stats.read_text())["prompt_hashes"]) if stats else set()
    near = NearIndex(0.8)
    for p in paths:
        for r in iter_jsonl(p):
            if not isinstance(r.get("messages"), list):
                continue
            hashes.add(fingerprint(r))
            sk = sketch(users_text(r))
            if sk:
                near.add(sk, "bench")
    return hashes, near


def clean_split(recs, split: str, bench_hashes: set[str], bench_near: NearIndex, block: set[str] | None = None,
                on_keep=None, on_drop=None) -> tuple[list[dict], list[dict], collections.Counter, collections.Counter]:  # fmt: skip
    """(kept, dropped, issues found before, fixes applied). With ``on_keep`` / ``on_drop`` the records are handed
    over one by one and the returned lists stay empty (streaming)."""
    before: collections.Counter = collections.Counter()
    fixed: collections.Counter = collections.Counter()
    kept: list[dict] = []
    dropped: list[dict] = []
    keep = on_keep or kept.append
    drop = on_drop or dropped.append
    seen_full: set[str] = set()
    seen_prompt: dict[str, str] = {}
    near = NearIndex(0.8)
    for rec in recs:
        issues = detect(rec)
        fp = fingerprint(rec)
        group = sibling_group(rec)
        glob: list[str] = []
        if fp in bench_hashes:
            glob.append("bench_leak")
        if block and fp in block:
            glob.append("eval_overlap")
        fh = full_hash(rec)
        if fh in seen_full:
            glob.append("duplicate_exact")
        elif fp in seen_prompt and seen_prompt[fp] != group:
            glob.append("duplicate_prompt")
        sk = sketch(users_text(rec))
        if sk and "bench_leak" not in glob and bench_near.query(sk, "x"):
            glob.append("bench_leak")
        tail = ask_tail(rec)
        if sk and not glob and near.query(sk, group, tail):
            glob.append("near_duplicate")
        for i in issues + glob:
            before[i] += 1
        if glob:
            drop({"id": rec["id"], "source": rec["source"], "split": split, "reasons": sorted(set(glob + issues))})
            continue
        new, done, why = fix(rec, issues)
        if new is None:
            drop({"id": rec["id"], "source": rec["source"], "split": split, "reasons": why, "fixed": done})
            continue
        for d in done:
            fixed[d] += 1
        fam, skill = family_of(new)
        new["family"], new["skill"], new["clean_v2"] = fam, skill, done
        tl = trace_lang(new)
        if tl:
            new["trace_lang"] = tl
        keep(new)
        seen_full.add(fh)
        seen_prompt.setdefault(fp, group)
        if sk:
            near.add(sk, group, tail)
    return kept, dropped, before, fixed


class Sink:
    """A JSONL file written as records arrive, with its sha256, its metrics and a reservoir sample."""

    def __init__(self, path: Path, sample: int = 0, seed: int = 0):
        self.f = path.open("w", encoding="utf-8")
        self.h = hashlib.sha256()
        self.m = Metrics()
        self.k, self.seen, self.sample, self.rng = sample, 0, [], random.Random(seed)

    def __call__(self, r: dict) -> None:
        line = json.dumps(r, ensure_ascii=False) + "\n"
        self.f.write(line)
        self.h.update(line.encode())
        if "lang" in r:
            self.m.add(r)
        if self.k and len(line) < 6000:  # small records only: the sample goes into the repo
            self.seen += 1
            if len(self.sample) < self.k:
                self.sample.append(r)
            elif (j := self.rng.randrange(self.seen)) < self.k:
                self.sample[j] = r

    def close(self) -> str:
        self.f.close()
        return self.h.hexdigest()


def write_jsonl(path: Path, recs) -> str:
    s = Sink(path)
    for r in recs:
        s(r)
    return s.close()


def report_md(rep: dict) -> str:
    b, a = rep["before"], rep["after"]
    lines = ["<!-- auto:start (scripts/clean_existing_v2.py) -->", "", "### Problèmes par type (train + eval)", "",
             "| Code | Problème | Action | Avant | Corrigés | Après |", "|---|---|---:|---:|---:|---:|"]  # fmt: skip
    for code, (action, label) in ISSUES.items():
        lines.append(f"| `{code}` | {label} | {action} | {rep['issues_before'].get(code, 0)} | "
                     f"{rep['fixed'].get(code, 0)} | {rep['issues_after'].get(code, 0)} |")  # fmt: skip
    lines += ["", "### Volumes et équilibre", "", "| Mesure | Avant | Après |", "|---|---:|---:|"]
    for k in ("examples", "share_fr", "share_thinking", "share_tools", "fr_prompt_en_trace"):
        lines.append(f"| {k} | {b[k]} | {a[k]} |")
    for fam in sorted(set(b["family"]) | set(a["family"])):
        lines.append(f"| famille {fam} : exemples | {b['family'].get(fam, 0)} | {a['family'].get(fam, 0)} |")
        lines.append(f"| famille {fam} : part | {b['family_share'].get(fam, 0)} | {a['family_share'].get(fam, 0)} |")
        lines.append(f"| famille {fam} : part raisonnée | {b['thinking_by_family'].get(fam, 0)} | "
                     f"{a['thinking_by_family'].get(fam, 0)} |")  # fmt: skip
        lines.append(f"| famille {fam} : part FR | {b['fr_by_family'].get(fam, 0)} | {a['fr_by_family'].get(fam, 0)} |")
    lines += ["", "### Par source (avant → après, abandons principaux)", "",
              "| Source | Avant | Après | Gardé | Principales raisons d'abandon |", "|---|---:|---:|---:|---|"]  # fmt: skip
    for s in sorted(set(b["by_source"]) | set(a["by_source"])):
        nb, na = b["by_source"].get(s, 0), a["by_source"].get(s, 0)
        top = ", ".join(f"{k} {v}" for k, v in rep["drop_reasons_by_source"].get(s, {}).items())
        lines.append(f"| {s} | {nb} | {na} | {na / nb:.0%} | {top} |" if nb else f"| {s} | 0 | {na} | — | {top} |")
    lines += ["", "<!-- auto:end -->"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--train", required=True, type=Path)
    ap.add_argument("--eval", type=Path)
    ap.add_argument("--finance", type=Path, help="bird-m-sft finance/pilot.jsonl (kind exact only)")
    ap.add_argument("--finance-eval-share", type=float, default=0.02)
    ap.add_argument("--bench", nargs="*", type=Path, default=[])
    ap.add_argument("--bench-stats", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--report", type=Path, help="markdown report: the auto block is (re)written, the rest is kept")
    ap.add_argument("--sample", type=Path, help="small sample of the cleaned train (for the repo)")
    ap.add_argument("--sample-n", type=int, default=24)
    ap.add_argument("--limit", type=int, default=0, help="first N train records only (probing)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-verify", action="store_true", help="skip the second pass that re-detects on the output")
    a = ap.parse_args(argv)

    def train_stream(m: Metrics):
        for i, r in enumerate(iter_jsonl(a.train)):
            if a.limit and i >= a.limit:
                break
            m.add(r)
            yield r
        for r in fin_train:
            m.add(r)
            yield r

    evals = load(a.eval) if a.eval else []
    fin_train: list[dict] = []
    if a.finance:
        fin = finance_records(a.finance)
        random.Random(a.seed).shuffle(fin)
        n_eval = max(1, int(len(fin) * a.finance_eval_share))
        evals += fin[:n_eval]
        fin_train = fin[n_eval:]
    bench_hashes, bench_near = bench_index(a.bench, a.bench_stats)
    a.out.mkdir(parents=True, exist_ok=True)

    ev_sink, tr_sink = Sink(a.out / "eval.jsonl"), Sink(a.out / "train.jsonl", a.sample_n, a.seed)
    dr_sink = Sink(a.out / "dropped.jsonl")
    drops: list[tuple[str, list[str]]] = []

    def on_drop(d: dict) -> None:
        drops.append((d["source"], d["reasons"]))
        dr_sink(d)

    _, _, ev_before, ev_fixed = clean_split(evals, "eval", bench_hashes, bench_near, on_keep=ev_sink, on_drop=on_drop)
    eval_fps = {fingerprint(r) for r in evals}
    before_m = Metrics()
    _, _, tr_before, tr_fixed = clean_split(train_stream(before_m), "train", bench_hashes, bench_near, eval_fps,
                                            on_keep=tr_sink, on_drop=on_drop)  # fmt: skip
    files = {"train.jsonl": tr_sink.close(), "eval.jsonl": ev_sink.close(), "dropped.jsonl": dr_sink.close()}
    n_drop = {"train": 0, "eval": 0}
    for line in (a.out / "dropped.jsonl").open(encoding="utf-8"):
        n_drop[json.loads(line)["split"]] += 1

    # second pass: the detectors again, on what was written (the « after » column of the report)
    after: collections.Counter = collections.Counter()
    if not a.no_verify:
        for name in ("eval.jsonl", "train.jsonl"):
            for r in iter_jsonl(a.out / name):
                for i in detect({k: v for k, v in r.items() if k not in ("family", "skill", "clean_v2", "trace_lang")}):
                    after[i] += 1
                fp = fingerprint(r)
                after["bench_leak"] += fp in bench_hashes
                after["eval_overlap"] += name == "train.jsonl" and fp in eval_fps
        after = +after
    drop_by_src: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for src, reasons in drops:
        for why in reasons:
            drop_by_src[src][why] += 1
    before_all = before_m + metrics_obj(evals)
    rep = {
        "inputs": {"train": str(a.train), "eval": str(a.eval or ""), "finance": str(a.finance or ""),
                   "bench": [str(p) for p in a.bench]},  # fmt: skip
        "before": before_all.to_dict(),
        "after": (tr_sink.m + ev_sink.m).to_dict(),
        "before_train": before_m.to_dict(),
        "after_train": tr_sink.m.to_dict(),
        "issues_before": dict(sorted((tr_before + ev_before).items())),
        "fixed": dict(sorted((tr_fixed + ev_fixed).items())),
        "issues_after": dict(sorted(after.items())),
        "verified": not a.no_verify,
        "dropped": n_drop,
        "drop_reasons_by_source": {s: dict(c.most_common(3)) for s, c in sorted(drop_by_src.items())},
        "catalogue": sorted(CURRENT),
    }
    (a.out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    manifest = {
        "script": "scripts/clean_existing_v2.py",
        "counts": {"train": tr_sink.m.n, "eval": ev_sink.m.n, "dropped": sum(n_drop.values())},
        "sha256": files,
        "family": rep["after"]["family"],
        "by_source": rep["after"]["by_source"],
        "share_fr": rep["after"]["share_fr"],
        "share_thinking": rep["after"]["share_thinking"],
        "share_tools": rep["after"]["share_tools"],
        "issues_after": rep["issues_after"],
    }
    (a.out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    if a.sample:
        a.sample.parent.mkdir(parents=True, exist_ok=True)
        write_jsonl(a.sample, tr_sink.sample)
        (a.sample.parent / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    if a.report:
        block = report_md(rep)
        old = a.report.read_text() if a.report.exists() else "# Audit des jeux existants\n\n<!-- auto:start -->\n<!-- auto:end -->\n"
        new = re.sub(r"<!-- auto:start.*?<!-- auto:end -->", lambda _: block, old, flags=re.S)
        a.report.write_text(new if new != old or block in old else old.rstrip() + "\n\n" + block + "\n")
    print(json.dumps({"train": tr_sink.m.n, "eval": ev_sink.m.n, "dropped": n_drop, "issues_after": rep["issues_after"]},
                     ensure_ascii=False))  # fmt: skip
    return 1 if rep["issues_after"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
