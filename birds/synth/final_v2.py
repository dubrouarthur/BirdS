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
EVAL_SHARE = 0.02  # per family (by hash of its user turns): the eval follows the train mix
MAX_PER_PHRASING = 3
MAX_SAME_ANSWER = 25  # identical prose answers per family (review: 9 distinct answers for 785 decks)
SAME_ANSWER_CAP = {"ex:grounded_qa": 300}  # « not in the documents » kept at about 20 % of the family (masterplan 25 %)
MAX_PAIRS_PER_PROMPT = 6  # DPO pairs per last user turn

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
    "corp:corporate_table": ("entreprise", 300),  # a table of knowledge: inline, filled (never an empty sheet)
    "corp:corporate_minutes": ("documents", 900),
    "corp:corporate_deck": ("documents", 800),
    "pref_chosen": ("entreprise", 3000),
    "teacher_corp": ("entreprise", 9000),
    "teacher_think": ("reflexion", 5100),
    # --- data-v2/existing: the cleaned replacement of the v1 recall (birds-sft + bird-m finance)
    "ex:bird_world_finance": ("entreprise", 1200),
    "ex:emails_fr_en": ("entreprise", 1200),
    "ex:toolcall_fr": ("entreprise", 450),
    "ex:slides_officesmith": ("documents", 850),
    "ex:grounded_qa": ("documents", 1500),
    "ex:coedit": ("documents", 1000),
    "ex:structured_extraction": ("documents", 1500),
    "ex:toucan_oss": ("outils_ouverts", 1100),
    "ex:toucan_kimi": ("outils_ouverts", 1400),
    "ex:toucan_qwen3": ("outils_ouverts", 1200),
    "ex:when2call": ("outils_ouverts", 2000),
    "ex:xlam_irrelevance": ("outils_ouverts", 500),
    "ex:hermes_agent_traces_kimi": ("outils_ouverts", 600),
    "ex:hermes_agent_traces_glm": ("outils_ouverts", 300),
    "ex:s1_deepresearch": ("outils_ouverts", 800),
    "ex:openthoughts": ("reflexion", 1150),
    "ex:multilingual_thinking": ("reflexion", 370),
    "ex:nemotron_fr": ("reflexion", 800),
    "ex:synth_fr": ("rappel", 300),
    "ex:smoltalk2_fr": ("rappel", 2000),
    "ex:aya_fr": ("rappel", 500),
    # --- data-v2/open_more: permissive open sources, capped per source
    "om:euromultisynth_fr:work_office": ("entreprise", 6000),
    "om:euromultisynth_fr:work_translation": ("entreprise", 2000),
    "om:euromultisynth_fr:work_general": ("rappel", 900),
    "om:nemotron_safety": ("entreprise", 2000),
    "om:ccass_sommaires": ("documents", 4000),
    "om:fineweb2_hq_qa_fr": ("documents", 4000),
    "om:nemotron_agentic_v1": ("outils_ouverts", 4000),
    "om:nemotron_pt_v1_tool": ("outils_ouverts", 2500),
    "om:xlam_60k": ("outils_ouverts", 1000),
    "om:nemotron_math_v2": ("reflexion", 4000),
    "om:nemotron_multilingual_fr:stem_fr:think": ("reflexion", 600),
    "om:nemotron_multilingual_fr:math_fr:think": ("reflexion", 800),
    "om:nemotron_multilingual_fr:stem_fr:plain": ("rappel", 600),
    "om:nemotron_multilingual_fr:math_fr:plain": ("rappel", 300),
    "om:nemotron_multilingual_fr:code_fr:think": ("code", 600),
    "om:nemotron_multilingual_fr:code_fr:plain": ("code", 1400),
    "om:smoltalk2_table_think": ("reflexion", 1000),
    "om:nemotron_if_chat:think": ("reflexion", 1600),
    "om:nemotron_if_chat:plain": ("rappel", 1000),
    "om:sqale2_text_to_sql": ("code", 1000),
    "om:synsql": ("code", 1300),
    "om:jupyter_agent": ("code", 1100),
    "om:openthoughts_agent": ("code", 1600),
    "om:swe_hero": ("code", 700),
    "om:swe_rebench": ("code", 700),
    "om:oasst2": ("rappel", 1500),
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
    # TRAINING_MASTERPLAN.md § 3.6 « Exclus, avec la raison » (revue du jeu final v2)
    "ex:frenchqa": "§ 3.6 : CATIE-AQ/frenchQA mêle FQuAD (CC BY-NC-SA), newsquadfr et SQuAD traduit (CC BY-SA) ; "
    "l'origine des lignes n'est pas conservée, on ne peut pas les trier : retiré",
    "ex:glaive_reasoning": "§ 3.6 : généré par DeepSeek-R1-Distill-Llama-70B (obligations de la licence Llama, mention "
    "« Llama » contraire à la marque), traces non vérifiées selon la fiche : retiré",
    "ex:hermes_fc": "§ 3.6 : NousResearch/hermes-function-calling-v1, générateur non documenté : retiré",
    "ex:hermes_fc_glaive": "§ 3.6 : NousResearch/hermes-function-calling-v1, générateur non documenté : retiré",
    "ex:hermes_json_single": "§ 3.6 : NousResearch/hermes-function-calling-v1, générateur non documenté : retiré",
    "ex:hermes_json_agentic": "§ 3.6 : NousResearch/hermes-function-calling-v1, générateur non documenté : retiré",
    "ex:rag_glaive": "§ 3.6 : glaiveai/RAG-v1, générateur non documenté : retiré",
    "ex:text_to_sql": "§ 3.6 : gretelai/synthetic_text_to_sql, modèles « Navigator » non documentés : remplacé par SynSQL",
    "ex:table_gpt": "§ 3.6 : LipengCS/Table-GPT, une partie augmentée par GPT (part non vérifiée) : retiré",
    "ex:smol_rewrite": "§ 3.6 : HuggingFaceTB/smoltalk sans tag de licence au niveau du dépôt, enseignants Qwen2.5-72B "
    "et Llama-3.1-405B ; aucun audit fait : ramené à 0",
    "ex:smol_summarize": "§ 3.6 : HuggingFaceTB/smoltalk sans tag de licence au niveau du dépôt, enseignants "
    "Qwen2.5-72B et Llama-3.1-405B ; aucun audit fait : ramené à 0",
    "ex:smol_smoltalk": "§ 3.6 : HuggingFaceTB/smol-smoltalk, Magpie-Ultra généré par Llama-3.1-405B (licence Llama) : "
    "ramené à 0",
    "ex:bird_medium:emails": "§ 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué",
    "ex:bird_medium:finance": "§ 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué",
    "ex:bird_medium:tables": "§ 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué",
    "ex:bird_medium:slides": "§ 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué ; la part "
    "OfficeSmith documentée reste (ex:slides_officesmith)",
    "ex:bird_medium:reasoning": "§ 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué",
    "ex:bird_medium:chat": "§ 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué",
    "ex:bird_medium:identity": "§ 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué",
}

# Provenance of every source that can reach the final set: upstream repository, licence, generator of the answers and
# the attribution to show (CC-BY / ODC-By require it). The open_more sources carry theirs in data-v2/open_more/
# manifest.json (read by the builder); these are the others, from the dataset cards (cached cards read 2026-12-03).
# « verified » False = the card does not name the generator of the answers (rule: no closed-API distillation).
PROVENANCE: dict[str, dict] = {
    "bird_tools": {"repo": "adubrou/birds-sft-v2 (mix/)", "license": "apache-2.0", "verified": True,
                   "generator": "procédural (birds/synth, scripts/build_mix_v2.py), sans modèle"},
    "bird_tools_v2": {"repo": "adubrou/birds-sft-v2 (tools_v2/)", "license": "apache-2.0", "verified": True,
                      "generator": "procédural (birds/synth/tools_v2.py), sans modèle"},
    "bird_work_v2": {"repo": "adubrou/birds-sft-v2 (work_v2/)", "license": "apache-2.0", "verified": True,
                     "generator": "procédural (birds/synth/work_v2*.py), sans modèle"},
    "bird_identity": {"repo": "adubrou/birds-sft-v2 (identity/)", "license": "apache-2.0", "verified": True,
                      "generator": "procédural (birds/synth/identity_facts.py), sans modèle"},
    "bird_guardrails": {"repo": "adubrou/birds-sft-v2 (mix/)", "license": "apache-2.0", "verified": True,
                        "generator": "procédural (scripts/build_mix_v2.py), sans modèle"},
    "bird_corporate_v2": {"repo": "adubrou/birds-sft-v2 (corporate_v2/)", "license": "apache-2.0", "verified": True,
                          "generator": "procédural (birds/synth/corporate_v2*.py), sans modèle"},
    "bird_pref_v2": {"repo": "adubrou/birds-sft-v2 (preference_v2/)", "license": "apache-2.0", "verified": True,
                     "generator": "procédural (birds/synth/preference_v2.py), sans modèle"},
    "teacher_corp": {"repo": "adubrou/birds-sft-v2 (teacher/)", "license": "apache-2.0 / mit (par professeur)",
                     "verified": True, "generator": "gpt-oss-120b, Qwen3.5-397B-A17B, Qwen3.8-27B (Apache-2.0), "
                     "DeepSeek-V4.1-Flash (MIT) : poids ouverts"},
    "teacher_think": {"repo": "adubrou/birds-sft-v2 (teacher/)", "license": "apache-2.0 / mit (par professeur)",
                      "verified": True, "generator": "gpt-oss-120b, Qwen3.5-397B-A17B, Qwen3.8-27B (Apache-2.0), "
                      "DeepSeek-V4.1-Flash (MIT) : poids ouverts"},
    "bird_world_finance": {"repo": "adubrou/bird-m-sft (finance, kind exact)", "license": "apache-2.0", "verified": True,
                           "generator": "réponses calculées par code (fiche)"},
    "slides_officesmith": {"repo": "adubrou/bird-m-sft (open/slides_officesmith.jsonl)", "license": "apache-2.0",
                           "verified": True, "generator": "Benitoow/OfficeSmith-PPTX-IR (Qwen3.5-397B, § 3.6)"},
    "emails_fr_en": {"repo": "sinabis-group/sinabis-100k-synthetic-emails", "license": "cc-by-4.0", "verified": True,
                     "generator": "Qwen3.6-35B-A3B et DeepSeek V4 (poids ouverts, fiche)",
                     "attribution": "sinabis-group, sinabis-100k-synthetic-emails (CC BY 4.0)"},
    "toolcall_fr": {"repo": "CATIE-AQ/smoltalk2_smolagents_toolcalling_french", "license": "apache-2.0",
                    "verified": True, "generator": "smoltalk2 smolagents (Qwen3-32B), question et réponse traduites "
                    "en français par CATIE-AQ"},
    "grounded_qa": {"repo": "LiquidAI/grounded-qa", "license": "apache-2.0", "verified": False,
                    "generator": "non nommé dans la fiche"},
    "structured_extraction": {"repo": "LiquidAI/structured-extraction", "license": "apache-2.0", "verified": False,
                              "generator": "non nommé dans la fiche"},
    "coedit": {"repo": "grammarly/coedit", "license": "apache-2.0", "verified": True,
               "generator": "annotations humaines (jeux d'édition existants, fiche : expert-generated)"},
    "toucan_oss": {"repo": "Agent-Ark/Toucan-1.5M (OSS)", "license": "apache-2.0", "verified": True,
                   "generator": "gpt-oss-120b (fiche)"},
    "toucan_kimi": {"repo": "Agent-Ark/Toucan-1.5M (Kimi-K2)", "license": "apache-2.0", "verified": True,
                    "generator": "Kimi-K2 (poids ouverts, fiche)"},
    "toucan_qwen3": {"repo": "Agent-Ark/Toucan-1.5M (Qwen3)", "license": "apache-2.0", "verified": True,
                     "generator": "Qwen3-32B (fiche)"},
    "when2call": {"repo": "nvidia/When2Call (train_sft)", "license": "cc-by-4.0", "verified": True,
                  "generator": "pipeline synthétique NVIDIA publié (github.com/NVIDIA/When2Call)",
                  "attribution": "NVIDIA, When2Call (CC BY 4.0)"},
    "xlam_irrelevance": {"repo": "MadeAgents/xlam-irrelevance-7.5k", "license": "cc-by-4.0", "verified": True,
                         "generator": "tiré de Salesforce/xlam-function-calling-60k (DeepSeek-V2-Chat, "
                         "Mixtral-8x22B) ; réponse d'abstention écrite par gabarit",
                         "attribution": "MadeAgents, xlam-irrelevance-7.5k (CC BY 4.0), d'après Salesforce "
                         "xlam-function-calling-60k"},
    "hermes_agent_traces_kimi": {"repo": "lambda/hermes-agent-reasoning-traces (kimi)", "license": "apache-2.0",
                                 "verified": True, "generator": "Moonshot AI Kimi-K2.5 (fiche)"},
    "hermes_agent_traces_glm": {"repo": "lambda/hermes-agent-reasoning-traces (glm-5.1)", "license": "apache-2.0",
                                "verified": True, "generator": "ZhipuAI GLM-5.1 (fiche)"},
    "s1_deepresearch": {"repo": "ScienceOne-AI/S1-DeepResearch-15k", "license": "apache-2.0", "verified": False,
                        "generator": "non nommé dans la fiche"},
    "openthoughts": {"repo": "open-thoughts/OpenThoughts3-1.2M", "license": "apache-2.0", "verified": True,
                     "generator": "QwQ-32B (fiche : « Annotations are done with QwQ-32B »)"},
    "multilingual_thinking": {"repo": "HuggingFaceH4/Multilingual-Thinking", "license": "apache-2.0",
                              "verified": False, "generator": "SmolTalk2 systemchats (Qwen3-32B), traces traduites "
                              "par un modèle non nommé dans la fiche"},
    "nemotron_fr": {"repo": "nvidia/Nemotron-Post-Training-Dataset-v2 (multilingual_fr)", "license": "cc-by-4.0",
                    "verified": True, "generator": "DeepSeek-R1-0528, Qwen2.5-14B-Instruct, Qwen3-30B-A3B (fiche)",
                    "attribution": "NVIDIA, Nemotron-Post-Training-Dataset-v2 (CC BY 4.0)"},
    "synth_fr": {"repo": "PleIAs/SYNTH", "license": "cc-by-4.0", "verified": True,
                 "generator": "modèles ouverts permettant la réutilisation (fiche) ; graines Wikipédia CC BY-SA",
                 "attribution": "PleIAs, SYNTH (CC BY 4.0)"},
    "smoltalk2_fr": {"repo": "HuggingFaceTB/smoltalk2 (smoltalk_multilingual_8languages)", "license": "apache-2.0",
                     "verified": True, "generator": "Qwen3-32B (fiche)"},
    "aya_fr": {"repo": "CohereLabs/aya_dataset", "license": "apache-2.0", "verified": True,
               "generator": "humain (annotateurs Aya)"},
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
    """The first tool call naming a tool the record does not offer, or whose arguments fail that tool's JSON schema,
    extra keys included (``birds.harness.guard.validate_args`` adds ``additionalProperties: false`` at run time): a model
    must never learn a call its tool would reject."""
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
            schema = offered[name]
            if isinstance(schema, dict) and schema.get("type") == "object" and "additionalProperties" not in schema:
                schema = {**schema, "additionalProperties": False}  # birds/harness/guard.validate_args refuses them
            try:
                jsonschema.validate(args, schema)
            except jsonschema.ValidationError as e:
                return f"{name}: {e.message[:80]}"
            except jsonschema.SchemaError:
                continue  # a malformed schema in a public set: the call cannot be judged, it is kept
    return None


# ------------------------------------------------------------------ identity and brand
_BASE = re.compile(r"\b(?:qwen|tongyi|alibaba)", re.I)
# another assistant speaking as itself (review of final v2: nemotron_safety, toucan_oss, oasst2, multilingual_thinking,
# nemotron_if_chat): « As ChatGPT », « [ChatGPT]: », OpenAI's policies taken as its own, « I am Open Assistant »,
# a training cutoff stated about itself, « je suis un modèle de langage »
_OTHER_SELF = re.compile(
    r"\bas (?:a |an )?ChatGPT\b|\[ChatGPT\]|\bOpenAI'?s (?:use|usage|content) polic|\bI(?: am|'m) Open Assistant\b"
    r"|\balternative to OpenAI\b|\b(?:knowledge|training)[- ](?:data )?cut-?off\b|\btraining data (?:only )?goes up to"
    r"|\bje suis un modèle de langage\b|\bentraîné (?:sur des données )?jusqu'(?:en|à)\b",
    re.I,
)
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
            if _OTHER_SELF.search(text):  # even when the user asked for it (« answer as [ChatGPT]: … »)
                return "autre_identite"
            if field == "content":
                if identity_violation(text):
                    return "autre_identite"
                if bird and (v := brand_violation(text, asked)):
                    return f"marque_{v[0]}"
    return None


# French sets whose traces are English by construction (SYNTH: « Query Parsing… Translation: … »)
TRACE_EN_SOURCES = {"synth_fr"}
_QUOTED = re.compile(r"«[^»]*»|\"[^\"\n]*\"|“[^”]*”")
# the usual English openings of a trace: a French record whose trace starts so reasons in English even when the rest is
# formulas or a pasted French text (review: « We need to answer which statement… » then only symbols)
_EN_OPENING = re.compile(r"\s*(?:We need|We have|We must|We should|We are|We can|Let's|Let me|Okay|OK[,.]|The user|"
                         r"The question|The problem|I need|I should|First,|So,? we|Alright)\b")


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
    if en > fr or head == "en" or _EN_OPENING.match(text):
        return "reflexion_en_anglais"
    return None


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
    answers = [m for m in rec["messages"] if m["role"] == "assistant"]
    if any(_HANDOFF.search(m.get("content") or "") for m in answers):
        return "transfert_humain"  # « YOU ARE BEING TRANSFERRED TO A HUMAN AGENT »: Bird cannot do it
    if group == "om:fineweb2_hq_qa_fr" and len((answers[-1].get("content") or "").split()) < 4:
        return "reponse_courte"  # bare « Oui. » / « Non » answers (review: 31 % of the source)
    text = " ".join((m.get("content") or "") + " " + (m.get("reasoning_content") or "") for m in answers)
    if _OLD_L441_6.search(text) and _LATE.search(text):
        return "article_abroge"  # late-payment rules cited under their pre-2019 number (now L441-10)
    if group in ARITH_CHECKED and arithmetic_error(text):
        return "calcul_faux"
    return None


# the teacher examples only: elsewhere (code, modular arithmetic, puzzles, chained products) a « wrong » sum is often
# not one, and the review measured the defect on the teachers' « Vérifier » steps
ARITH_CHECKED = {"teacher_think", "teacher_corp"}
_HANDOFF = re.compile(r"transferred to a human agent", re.I)
_OLD_L441_6 = re.compile(r"\bL\.?\s?441-6\b")
_LATE = re.compile(r"retard|pénalit|late payment", re.I)

# arithmetic recompute (review: teacher traces whose « Vérifier » step confirms a wrong total): integer sums
# « a + b + … = n » and products « a × b = n », thousands grouped by spaces allowed; decimals, chains and expressions
# with letters are left out (no guess)
_SEP = "[ \u00a0\u202f]"
_NUM = rf"\d{{1,3}}(?:{_SEP}\d{{3}})+(?!\d)|\d+"
_PRE = rf"(?<![\w.,/÷×*·^+\-−–—=(%])(?<!\d{_SEP})(?<![+\-−–—×*·/÷=]{_SEP})"  # not inside a number or a longer chain
_POST = rf"(?![.,]\d|\d|{_SEP}\d|{_SEP}?[×*·/÷^+\-−–—%])"
_SUM = re.compile(rf"{_PRE}((?:{_NUM})(?:{_SEP}?\+{_SEP}?(?:{_NUM}))+){_SEP}?={_SEP}?({_NUM}){_POST}")
_PROD = re.compile(rf"{_PRE}({_NUM}){_SEP}?[×*]{_SEP}?({_NUM}){_SEP}?={_SEP}?({_NUM}){_POST}")


def _int(x: str) -> int:
    return int(re.sub(_SEP, "", x))


def arithmetic_error(text: str) -> str | None:
    """The first integer sum or product whose stated result is wrong, else None."""
    for m in _SUM.finditer(text):
        terms = re.split(rf"{_SEP}?\+{_SEP}?", m.group(1))
        if sum(map(_int, terms)) != _int(m.group(2)):
            return m.group(0)
    for m in _PROD.finditer(text):
        if _int(m.group(1)) * _int(m.group(2)) != _int(m.group(3)):
            return m.group(0)
    return None


# open sources taken from real repositories and web pages: personal addresses replaced (swe_rebench drops them upstream)
EMAIL_SCRUB = {"om:swe_hero", "om:openthoughts_agent", "ex:toucan_oss", "ex:toucan_kimi", "ex:toucan_qwen3",
               "ex:s1_deepresearch", "ex:hermes_agent_traces_kimi", "ex:hermes_agent_traces_glm"}  # fmt: skip
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b")
_SAFE = re.compile(r"@(?:example\.(?:com|org|net)|test\.com|localhost)\b|noreply|no-reply", re.I)


def scrub_emails(rec: dict) -> tuple[dict, int]:
    """(record, addresses replaced): every personal address becomes ``personneN@example.com``, the same N for the same
    address everywhere in the record (texts and tool arguments stay consistent)."""
    seen: dict[str, str] = {}

    def sub(text: str) -> str:
        def one(m):
            a = m.group(0)
            if _SAFE.search(a):
                return a
            return seen.setdefault(a.lower(), f"personne{len(seen) + 1}@example.com")

        return _EMAIL.sub(one, text)

    def walk(x):
        if isinstance(x, str):
            return sub(x)
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x

    out = {**rec, "messages": walk(rec["messages"])}
    return out, len(seen)


def final_answer_key(rec: dict) -> str | None:
    """Hash of the last answer when it is prose (no tool call, not JSON or code): used to cap identical answers."""
    last = next((m for m in reversed(rec["messages"]) if m["role"] == "assistant"), {})
    text = (last.get("content") or "").strip()
    if last.get("tool_calls") or not text or text[0] in "{[`<":
        return None
    return _h(contam_gate.fold(text))


def eval_keys(rec: dict) -> list[str]:
    """Keys that tie a train record to an eval record beyond the phrasing key: the first user turn alone (6 words or
    more; a follow-up with another second turn) and its longest paragraph (300 characters or more; the same court
    decision with another task)."""
    fu = first_user(rec)
    out = []
    folded = contam_gate.fold(fu)
    if len(folded.split()) >= 6:
        out.append("u:" + _h(folded))
    para = max(re.split(r"\n\s*\n|\n", fu), key=len, default="")
    if len(para) >= 300:
        out.append("d:" + _h(contam_gate.fold(para)))
    return out


def shuffled(items: list, seed: int, salt: str) -> list:
    out = list(items)
    random.Random(f"{seed}:{salt}").shuffle(out)
    return out


def now_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d")
