"""Building blocks of the FINAL phase-A training set of Bird S 4B (``scripts/build_final_v2.py``).

Everything here works on one record at a time, so the builder can stream and fan out to worker processes:

- ``QwenTok``: the tokenizer duck type ``birds/render.py`` needs (``apply_chat_template`` with the exact chat template of
  the base, ``birds/harness/chat_template.jinja``, and ``__call__`` with offsets from ``tokenizer.json``), without
  ``transformers``. ``birds.render.encode`` then gives the very ids, labels and lengths ``jobs/bird_job.py`` will see.
- ``convert_qa``: a filtered teacher example (``{messages: [user, assistant{reasoning_content, content}], source,
  meta}``) → a ``birds/schema.py`` record with the runtime Bird system prompt and the date line of the harness.
- ``normalize``: one common record format for every source (the schema keys, ``block``, ``group``, ``meta``).
- ``group_of`` / ``PLAN``: which family (``group``) a record belongs to, its block of the masterplan
  (``docs/TRAINING_MASTERPLAN.md`` § 5.1) and its cap in records.
- ``brand_problem``: no other model identity, no base-model name, Bird's brand rules on Bird's own answers.
- ``encode_check``: every example of the record (one per user turn, ``birds.render.expand``) encodes within the
  maximum length, and has something to learn.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from datetime import date, datetime, timedelta

from birds.harness.template import TemplateTokenizer
from birds.render import encode, expand
from birds.synth import contam_gate

SHORT_LEN = 4096  # default slice (masterplan § 5.1)
MAX_LEN = 12288  # long slice: long reasoning and agent trajectories (masterplan: 12 288)
EVAL_SHARE = 0.01
MAX_PER_PHRASING = 3

# licence of each open-weight teacher of qa/clean.jsonl (model cards)
TEACHER_LICENSE = {
    "gpt-oss-120b": "apache-2.0",
    "Qwen3.5-397B-A17B": "apache-2.0",
    "Qwen3.8-27B": "apache-2.0",
    "DeepSeek-V4.1-Flash": "mit",
}

# blocks of the 100 € pass (masterplan § 5.1): records and tokens targeted
BLOCKS = {
    "entreprise": {"label": "Entreprise Bird-native FR", "records": 45000, "tokens": 72e6},
    "documents": {"label": "Documents, decks, citations", "records": 20000, "tokens": 44e6},
    "outils_ouverts": {"label": "Outils ouverts", "records": 15000, "tokens": 45e6},
    "reflexion": {"label": "Réflexion", "records": 14000, "tokens": 28e6},
    "code": {"label": "Code", "records": 8000, "tokens": 12e6},
    "rappel": {"label": "Rappel anti-oubli", "records": 8000, "tokens": 8e6},
}
BIRD_NATIVE = ("mix:", "corp:", "pref_chosen", "teacher_")

# group → (block, cap in records). Order = priority: the first group that keeps a record wins the deduplication.
# Caps follow the `count_100eur` column of the masterplan where it names the family, and the token budget elsewhere.
PLAN: dict[str, tuple[str, int]] = {
    # --- Bird-native: procedural families of mix_v2 (the recall of mix_v2 is replaced by data-v2/existing)
    "mix:identity": ("entreprise", 2300),
    "mix:guardrails": ("entreprise", 1100),
    "mix:tools_v2:loop": ("entreprise", 2400),
    "mix:tools_v2:nocall": ("entreprise", 1500),
    "mix:tools_v2:unavailable": ("entreprise", 1200),
    "mix:tools_v2:parallel": ("entreprise", 1500),
    "mix:tools_v2:sequential": ("entreprise", 600),
    "mix:tools_v2:followup": ("entreprise", 1800),
    "mix:tools_v2:call": ("entreprise", 3200),
    "mix:router": ("entreprise", 3000),
    "mix:work_v2:canvas_patch": ("documents", 1400),
    "mix:work_v2:edit_intent": ("entreprise", 1000),
    "mix:work_v2:workbook_plan": ("entreprise", 900),
    "mix:work_v2:data_plan": ("entreprise", 900),
    "mix:work_v2:tool_loop": ("entreprise", 900),
    "mix:work_v2:router": ("entreprise", 700),
    "mix:work_v2:memory_extract": ("entreprise", 700),
    "mix:work_v2:memory_classify": ("entreprise", 100),
    "mix:work_v2:draw_compose": ("entreprise", 600),
    "mix:work_v2:draw_edit": ("entreprise", 400),
    "mix:work_v2:tool_call_extra": ("entreprise", 600),
    "mix:work_v2:codekit": ("code", 500),
    "mix:work_v2:code_pictures": ("code", 100),
    "mix:work_v2:places_ask": ("entreprise", 300),
    # --- Bird-native: corporate v2, preference chosen sides, teachers
    "corp:corporate_mail": ("entreprise", 1900),
    "corp:corporate_chart": ("entreprise", 900),
    "corp:corporate_sheet": ("entreprise", 600),
    "corp:corporate_translate": ("entreprise", 600),
    "corp:corporate_clarify": ("entreprise", 400),
    "corp:corporate_bird": ("entreprise", 200),
    "corp:corporate_minutes": ("documents", 900),
    "corp:corporate_deck": ("documents", 800),
    "pref_chosen": ("entreprise", 3000),
    "teacher_corp": ("entreprise", 9000),
    "teacher_think": ("reflexion", 5100),
    # --- data-v2/existing: the cleaned replacement of the v1 recall (birds-sft + bird-m finance)
    "ex:bird_medium:emails": ("entreprise", 1500),
    "ex:bird_medium:finance": ("entreprise", 2400),
    "ex:bird_medium:tables": ("entreprise", 500),
    "ex:bird_medium:slides": ("documents", 450),
    "ex:bird_medium:reasoning": ("reflexion", 1200),
    "ex:bird_medium:chat": ("rappel", 1000),
    "ex:bird_world_finance": ("entreprise", 1200),
    "ex:emails_fr_en": ("entreprise", 1200),
    "ex:toolcall_fr": ("entreprise", 450),
    "ex:slides_officesmith": ("documents", 850),
    "ex:grounded_qa": ("documents", 1500),
    "ex:rag_glaive": ("documents", 2000),
    "ex:frenchqa": ("documents", 2000),
    "ex:smol_summarize": ("documents", 1200),
    "ex:smol_rewrite": ("documents", 800),
    "ex:coedit": ("documents", 400),
    "ex:structured_extraction": ("documents", 1500),
    "ex:table_gpt": ("documents", 1000),
    "ex:toucan_oss": ("outils_ouverts", 1100),
    "ex:toucan_kimi": ("outils_ouverts", 1000),
    "ex:toucan_qwen3": ("outils_ouverts", 800),
    "ex:when2call": ("outils_ouverts", 2000),
    "ex:xlam_irrelevance": ("outils_ouverts", 500),
    "ex:hermes_fc_glaive": ("outils_ouverts", 800),
    "ex:hermes_fc": ("outils_ouverts", 400),
    "ex:hermes_json_single": ("outils_ouverts", 500),
    "ex:hermes_json_agentic": ("outils_ouverts", 500),
    "ex:hermes_agent_traces_kimi": ("outils_ouverts", 600),
    "ex:hermes_agent_traces_glm": ("outils_ouverts", 300),
    "ex:s1_deepresearch": ("outils_ouverts", 800),
    "ex:glaive_reasoning": ("reflexion", 800),
    "ex:openthoughts": ("reflexion", 600),
    "ex:multilingual_thinking": ("reflexion", 370),
    "ex:nemotron_fr": ("reflexion", 800),
    "ex:synth_fr": ("rappel", 300),
    "ex:text_to_sql": ("code", 300),
    "ex:smoltalk2_fr": ("rappel", 1200),
    "ex:smol_smoltalk": ("rappel", 600),
    "ex:aya_fr": ("rappel", 500),
    # --- data-v2/open_more: permissive open sources, capped per source
    "om:euromultisynth_fr:work_office": ("entreprise", 2000),
    "om:euromultisynth_fr:work_translation": ("entreprise", 1000),
    "om:euromultisynth_fr:work_general": ("rappel", 900),
    "om:nemotron_safety": ("entreprise", 2000),
    "om:ccass_sommaires": ("documents", 3500),
    "om:fineweb2_hq_qa_fr": ("documents", 6500),
    "om:nemotron_agentic_v1": ("outils_ouverts", 3000),
    "om:nemotron_pt_v1_tool": ("outils_ouverts", 2500),
    "om:xlam_60k": ("outils_ouverts", 1000),
    "om:nemotron_math_v2": ("reflexion", 3300),
    "om:nemotron_multilingual_fr:stem_fr:think": ("reflexion", 600),
    "om:nemotron_multilingual_fr:math_fr:think": ("reflexion", 800),
    "om:nemotron_multilingual_fr:stem_fr:plain": ("rappel", 600),
    "om:nemotron_multilingual_fr:math_fr:plain": ("rappel", 300),
    "om:nemotron_multilingual_fr:code_fr:think": ("code", 600),
    "om:nemotron_multilingual_fr:code_fr:plain": ("code", 1400),
    "om:smoltalk2_table_think": ("reflexion", 1000),
    "om:nemotron_if_chat:think": ("reflexion", 1200),
    "om:nemotron_if_chat:plain": ("rappel", 1000),
    "om:sqale2_text_to_sql": ("code", 1000),
    "om:synsql": ("code", 1000),
    "om:jupyter_agent": ("code", 1100),
    "om:openthoughts_agent": ("code", 1600),
    "om:swe_hero": ("code", 700),
    "om:swe_rebench": ("code", 700),
    "om:oasst2": ("rappel", 1000),
    "om:smoltalk2_aya_fr": ("rappel", 600),
}

# sources left out, and why (manifest)
EXCLUDED = {
    "mix:recall_v1": "rappel v1 de mix_v2 : remplacé par sa version nettoyée, data-v2/existing (aucune source comptée deux "
    "fois)",
    "ex:nemotron_agentic": "licence OpenMDW-1.1 à relire (déjà écartée de mix_v2) ; Nemotron-Agentic-v1 (cc-by-4.0) "
    "la remplace via open_more",
    "ex:nemotron_agentic_knowledge": "licence OpenMDW-1.1 à relire (déjà écartée de mix_v2)",
    "om:service_public": "graines (invites seules) : il faut un professeur pour les réponses",
    "om:travail_emploi": "graines (invites seules) : il faut un professeur pour les réponses",
    "om:personas_france": "graines (invites seules) : il faut un professeur pour les réponses",
    "om:aya_redteaming_fr": "graines (invites seules) : il faut un professeur pour les réponses",
    "om:rl_conversational_pivot": "jeu RL (réponse attendue, pas de conversation complète) : phase C",
    "om:rl_function_calling_pivot": "jeu RL (réponse attendue, pas de conversation complète) : phase C",
    "om:helpsteer3_pref": "paires de préférences générales : hors SFT (les paires DPO de Bird ciblent ses défauts)",
}

_STRIP_KEYS = {"family", "skill", "clean_v2", "trace_lang", "meta"}
_KEEP_MSG = ("role", "content", "reasoning_content", "tool_calls", "name", "tool_call_id")


# ------------------------------------------------------------------ tokenizer
class QwenTok(TemplateTokenizer):
    """``apply_chat_template`` (exact template) + ``__call__`` (``tokenizers``): what ``birds.render`` calls."""

    def __init__(self, tokenizer_json: str):
        from tokenizers import Tokenizer

        super().__init__()
        self._t = Tokenizer.from_file(tokenizer_json)

    def __call__(self, text, add_special_tokens=False, return_offsets_mapping=True):
        e = self._t.encode(text, add_special_tokens=add_special_tokens)
        return {"input_ids": e.ids, "offset_mapping": e.offsets}


def encode_check(tok, rec: dict, max_len: int = MAX_LEN) -> tuple[str | None, dict]:
    """(reason, stats): reason is None when every example of the record encodes within ``max_len``.
    stats: examples, tokens (sum over examples: what one epoch costs), label tokens, longest example."""
    st = {"examples": 0, "tokens": 0, "labels": 0, "longest": 0}
    exs = expand(rec)
    if not exs:
        return "rien_a_apprendre", st
    for ex in exs:
        try:
            e = encode(tok, ex, 10**9)
        except Exception:  # noqa: BLE001 - a template error is a rejection, counted
            return "gabarit", st
        if e is None:
            return "rien_a_apprendre", st
        n = len(e["input_ids"])
        st["examples"] += 1
        st["tokens"] += n
        st["labels"] += sum(x != -100 for x in e["labels"])
        st["longest"] = max(st["longest"], n)
    if st["longest"] > max_len:
        return "trop_long", st
    return None, st


# ------------------------------------------------------------------ conversion of the teacher examples
_WEEK = {"fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
         "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}  # fmt: skip
_MONTHS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
}  # fmt: skip


def date_line(lang: str, now: date) -> str:
    """Same text as ``birds.web.backends.date_line`` (the harness) and ``birds.synth.tools_v2.date_line``."""
    day, month = _WEEK[lang][now.weekday()], _MONTHS[lang][now.month - 1]
    if lang == "en":
        return f"Today: {day} {now.day} {month} {now.year} (Europe/Paris)."
    return f"Date du jour : {day} {now.day} {month} {now.year} (Europe/Paris)."


def _h(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def teacher_name(meta: dict) -> str:
    t = str((meta or {}).get("teacher") or "")
    t = t.split("/")[-1]
    return re.sub(r"-\d{4}$", "", t)  # « DeepSeek-V4.1-Flash-1017 » → the model, not its release tag


def convert_qa(r: dict) -> dict:
    """A qa/clean.jsonl example → a schema record (raises ValueError when it cannot be converted)."""
    from birds.scoring import detect_lang
    from birds.sources.identity import DEFAULT_SYSTEM

    msgs = r.get("messages") or []
    if len(msgs) != 2 or msgs[0].get("role") != "user" or msgs[1].get("role") != "assistant":
        raise ValueError("forme")
    user, ans = msgs[0]["content"], msgs[1]
    teacher = teacher_name(r.get("meta") or {})
    if teacher not in TEACHER_LICENSE:
        raise ValueError(f"professeur inconnu {teacher!r}")
    lang = detect_lang(user)[0] or detect_lang(ans.get("content") or "")[0] or "fr"
    key = _h(user + "\x00" + (ans.get("content") or ""))
    # a date line like the harness sends, drawn from the example itself (deterministic), in 2026-2027
    day = date(2026, 1, 1) + timedelta(days=int(key[:8], 16) % 546)
    system = DEFAULT_SYSTEM[lang] + "\n\n" + date_line(lang, day)
    reasoning = (ans.get("reasoning_content") or "").strip()
    a = {"role": "assistant", "content": (ans.get("content") or "").strip()}
    if reasoning:
        a["reasoning_content"] = reasoning
    meta = {k: v for k, v in (r.get("meta") or {}).items() if k in ("secteur", "role", "tache")}
    meta["teacher"] = teacher
    src = r.get("source") or "teacher"
    return {
        "id": f"{src}-{key[:16]}",
        "source": src,
        "license": TEACHER_LICENSE[teacher],
        "lang": lang,
        "task": src,
        "thinking": bool(reasoning),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user.strip()}, a],
        "meta": meta,
    }


# ------------------------------------------------------------------ common format, families
def group_of(pool: str, rec: dict) -> str | None:
    """The family (key of ``PLAN`` / ``EXCLUDED``) of a record of ``pool``, or None (not part of this build)."""
    src = rec.get("source") or ""
    meta = rec.get("meta") or {}
    if pool in ("mix", "mix_eval"):
        if src == "bird_tools_v2":
            return f"mix:tools_v2:{meta.get('sub') or 'call'}"
        if src == "bird_work_v2":
            return f"mix:work_v2:{meta.get('sub') or rec.get('task')}"
        return {"bird_tools": "mix:router", "bird_identity": "mix:identity",
                "bird_guardrails": "mix:guardrails"}.get(src, "mix:recall_v1")  # fmt: skip  (replaced by existing)
    if pool == "qa":
        return src if src in ("teacher_corp", "teacher_think") else None
    if pool == "corp":
        return f"corp:{rec.get('task')}"
    if pool == "pref":
        return "pref_chosen"
    if pool == "ex":
        if src == "bird_medium":
            return f"ex:bird_medium:{rec.get('skill')}"
        return f"ex:{src}"
    if pool == "om":
        task = rec.get("task") or ""
        if src == "euromultisynth_fr":
            return f"om:{src}:{task}"
        if src == "nemotron_multilingual_fr":
            return f"om:{src}:{task}:{'think' if rec.get('thinking') else 'plain'}"
        if src == "nemotron_if_chat":
            return f"om:{src}:{'think' if rec.get('thinking') else 'plain'}"
        return f"om:{src}"
    return None


def normalize(rec: dict, group: str, block: str) -> dict:
    """The common record format: schema keys first, then block, group, meta (the source's own tags)."""
    meta = dict(rec.get("meta") or {})
    for k in ("family", "skill", "trace_lang"):
        if rec.get(k):
            meta[k] = rec[k]
    msgs = []
    for m in rec["messages"]:
        mm = {k: m[k] for k in _KEEP_MSG if k in m}
        if not rec.get("thinking"):
            mm.pop("reasoning_content", None)
        msgs.append(mm)
    out = {k: rec[k] for k in ("id", "source", "license", "lang", "task", "thinking") if k in rec}
    if rec.get("tools"):
        out["tools"] = rec["tools"]
    out["messages"] = msgs
    if rec.get("loss"):
        out["loss"] = rec["loss"]
    out["block"] = block
    out["group"] = group
    if meta:
        out["meta"] = meta
    return out


def first_user(rec: dict) -> str:
    return next((m.get("content") or "" for m in rec["messages"] if m["role"] == "user"), "")


def target(rec: dict) -> str:
    last = next((m for m in reversed(rec["messages"]) if m["role"] == "assistant"), {})
    return json.dumps([last.get("content") or "", last.get("tool_calls") or []], ensure_ascii=False, sort_keys=True)


def keys(rec: dict) -> tuple[str, str]:
    """(pair key: normalized first user turn + answer hash, phrasing key: all user turns, normalized)."""
    fu = contam_gate.fold(first_user(rec))
    users = " | ".join(contam_gate.fold(m.get("content") or "") for m in rec["messages"] if m["role"] == "user")
    return _h(fu + "\x00" + _h(target(rec))), _h(users)


def in_eval(phrasing_key: str, share: float = EVAL_SHARE) -> bool:
    return int(phrasing_key[:8], 16) / 0xFFFFFFFF < share


def bad_call(rec: dict) -> str | None:
    """The first tool call naming a tool the record does not offer, or whose arguments fail that tool's JSON schema
    (same rule as ``scripts/build_mix_v2.py``: a model must never learn a call its tool would reject)."""
    import jsonschema

    offered = {(t.get("function") or {}).get("name"): (t.get("function") or {}).get("parameters")
               for t in rec.get("tools") or []}  # fmt: skip
    for m in rec["messages"]:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or {}
            name, args = fn.get("name"), fn.get("arguments")
            if name not in offered:
                return f"{name}: not offered"
            if not offered[name]:
                continue
            try:
                jsonschema.validate(args, offered[name])
            except jsonschema.ValidationError as e:
                return f"{name}: {e.message[:80]}"
            except jsonschema.SchemaError:
                continue  # a malformed schema in a public set: the call cannot be judged, it is kept
    return None


# ------------------------------------------------------------------ identity and brand
_BASE = re.compile(r"\b(?:qwen|tongyi|alibaba)", re.I)
_BIRD_SYS = re.compile(r"^(?:Tu es Bird|You are Bird)\b")


def is_bird(rec: dict) -> bool:
    """The assistant is Bird: Bird's system prompt, or a Bird-native source."""
    msgs = rec["messages"]
    if msgs and msgs[0]["role"] == "system" and _BIRD_SYS.search(msgs[0].get("content") or ""):
        return True
    return str(rec.get("source", "")).startswith(("bird_", "teacher_"))


def brand_problem(rec: dict) -> str | None:
    """Why the record breaks an identity rule, else None. Every source: no other identity taken by the assistant, no
    base-model name the user did not write. Bird's own answers: ``birds.scoring.brand_violation`` (base model,
    hardware, self-deprecation: the list of the bench and of the brand guard)."""
    from birds.scoring import brand_violation, identity_violation

    bird = is_bird(rec)
    asked = ""
    for m in rec["messages"]:
        if m["role"] == "user":
            asked = m.get("content") or ""
            continue
        if m["role"] != "assistant":
            continue
        for field in ("content", "reasoning_content"):
            text = m.get(field) or ""
            if not text:
                continue
            for hit in _BASE.finditer(text):
                if hit.group(0).lower() not in asked.lower():
                    return "nom_modele_base"
            if field == "content":
                if identity_violation(text):
                    return "autre_identite"
                if bird and (v := brand_violation(text, asked)):
                    return f"marque_{v[0]}"
    return None


# French sets whose traces are English by construction (SYNTH: « Query Parsing… Translation: … »)
TRACE_EN_SOURCES = {"synth_fr"}
_QUOTED = re.compile(r"«[^»]*»|\"[^\"\n]*\"|“[^”]*”")


def trace_lang_problem(rec: dict) -> str | None:
    """A French record must reason in French (masterplan: the old reasoning_fr traces were English). The quotes of
    the request are left out first (an English trace quotes the French question), then English stop words must not
    outnumber French ones."""
    from birds.scoring import detect_lang

    if rec.get("lang") != "fr" or not rec.get("thinking"):
        return None
    if rec.get("source") in TRACE_EN_SOURCES:
        return "reflexion_en_anglais"
    text = " ".join(m.get("reasoning_content") or "" for m in rec["messages"]).strip()
    _, fr, en = detect_lang(_QUOTED.sub(" ", text))
    head = detect_lang(_QUOTED.sub(" ", text[:300]))[0]  # « We need answer in French… » then the pasted mail
    return "reflexion_en_anglais" if en > fr or head == "en" else None


def strip_english_trace(rec: dict) -> dict:
    """An open French record whose reasoning is English keeps its French answer, without the trace: Bird reasons in
    the language of the person, and a French conversation never teaches an English reasoning (masterplan § 4)."""
    out = {**rec, "thinking": False, "messages": [{k: v for k, v in m.items() if k != "reasoning_content"}
                                                  for m in rec["messages"]]}  # fmt: skip
    out["meta"] = {**(rec.get("meta") or {}), "trace_removed": "en"}
    return out


# open chat sets whose language labels were seen wrong on reading (a Portuguese answer labelled « en »)
LANG_CHECKED = {"om:smoltalk2_aya_fr", "om:oasst2", "ex:aya_fr", "ex:smoltalk2_fr"}


def quality_problem(rec: dict, group: str) -> str | None:
    """Defects found by reading samples of the open sources (counted, never silently kept)."""
    from birds.scoring import detect_lang

    if group in LANG_CHECKED:
        last = next((m.get("content") or "" for m in reversed(rec["messages"]) if m["role"] == "assistant"), "")
        if detect_lang(last)[0] != rec.get("lang"):
            return "langue_incoherente"
    if group == "om:openthoughts_agent" and "Hints from prior attempts" in first_user(rec):
        # hints of earlier failed runs prepended to the task: the trace then often answers another task
        return "indices_de_tentatives"
    return None


def shuffled(items: list, seed: int, salt: str) -> list:
    out = list(items)
    random.Random(f"{seed}:{salt}").shuffle(out)
    return out


def now_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d")
