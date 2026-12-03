"""scripts/clean_existing_v2.py: every detector fires on its defect, every fix migrates without breaking the record,
and a clean record goes through untouched."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import clean_existing_v2 as C  # noqa: E402

from birds.schema import errors  # noqa: E402
from birds.tools import PRODUCT_TOOLS  # noqa: E402

WEB = next(t for t in PRODUCT_TOOLS if t["function"]["name"] == "web_search")


def rec(user, answer, **kw):
    r = {"id": kw.pop("id", "src-0000001-0"), "source": kw.pop("source", "smol_smoltalk"), "license": "apache-2.0",
         "lang": kw.pop("lang", "en"), "task": kw.pop("task", "chat"), "thinking": False,
         "messages": [{"role": "user", "content": user}, {"role": "assistant", "content": answer}]}  # fmt: skip
    r.update(kw)
    return r


def fn(name, props, required=()):
    return {"type": "function", "function": {"name": name, "description": "d",
            "parameters": {"type": "object", "properties": props, "required": list(required)}}}  # fmt: skip


def call_rec(tools, args, name=None, source="toucan_oss"):
    name = name or tools[0]["function"]["name"]
    return {"id": "toucan_oss-0000002-0", "source": source, "license": "apache-2.0", "lang": "en", "task": "tool_call",
            "thinking": False, "tools": tools,
            "messages": [{"role": "user", "content": "What's the weather in Lyon tomorrow?"},
                         {"role": "assistant", "content": "", "tool_calls": [
                             {"type": "function", "function": {"name": name, "arguments": args}}]},
                         {"role": "tool", "content": "{\"temp\": 12}"},
                         {"role": "assistant", "content": "It will be 12 °C in Lyon tomorrow."}]}  # fmt: skip


CLEAN = rec("Summarise this note in one sentence: the meeting moved to Tuesday at 10am in room B.",
            "The meeting now takes place on Tuesday at 10am in room B.")  # fmt: skip


def test_clean_record_passes_untouched():
    assert C.detect(CLEAN) == []
    new, done, why = C.fix(CLEAN, [])
    assert why == [] and done == [] and new == CLEAN


def test_upstream_tool_named_like_ours_is_renamed_everywhere():
    tools = [fn("get_weather", {"city": {"type": "string"}}, ["city"])]
    r = call_rec(tools, {"city": "Lyon"})
    r["messages"][1]["reasoning_content"] = "I will call get_weather for Lyon."
    r["thinking"] = True
    assert "tool_name_collision" in C.detect(r)
    new, done, why = C.fix(r, C.detect(r))
    assert why == [] and done == ["tool_name_collision"]
    assert new["tools"][0]["function"]["name"] == "weather_lookup"
    assert new["messages"][1]["tool_calls"][0]["function"]["name"] == "weather_lookup"
    assert "get_weather" not in json.dumps(new) and errors(new) == []


def test_our_tool_with_an_old_schema_is_migrated_to_the_current_catalogue():
    old = fn("web_search", {"query": {"type": "string"}}, ["query"])
    r = call_rec([old], {"query": "météo Lyon"}, source="toolcall_fr")
    assert "tool_spec_outdated" in C.detect(r)
    new, done, why = C.fix(r, C.detect(r))
    assert why == [] and new["tools"][0] == WEB
    # an argument the current schema refuses: the record cannot be migrated, it is dropped
    bad = call_rec([old], {"query": "x", "max_results": 99}, source="toolcall_fr")
    new, _, why = C.fix(bad, C.detect(bad))
    assert new is None and "tool_args_invalid" in why


def test_invalid_arguments_and_missing_results_are_dropped():
    tools = [fn("add", {"a": {"type": "integer"}, "b": {"type": "integer"}}, ["a", "b"])]
    assert "tool_args_invalid" in C.detect(call_rec(tools, {"a": 280.5, "b": 1}))
    assert "tool_args_invalid" in C.detect(call_rec(tools, {"a": 1}))
    ok = call_rec(tools, {"a": 1, "b": 2})
    assert C.detect(ok) == []
    del ok["messages"][2]
    ok["messages"][1]["content"] = "Let me add them."
    assert "tool_result_mismatch" in C.detect(ok) or "schema_invalid" in C.detect(ok)


def test_broken_upstream_schema_is_repaired():
    tools = [fn("lookup", {"name": {"type": "str", "enum": [None]}}, ["name"])]
    r = call_rec(tools, {"name": "1Password"})
    assert "tool_schema_broken" in C.detect(r) or "tool_args_invalid" in C.detect(r)
    new, done, why = C.fix(r, C.detect(r) + ["tool_schema_broken"])
    assert why == [] and new["tools"][0]["function"]["parameters"]["properties"]["name"] == {"type": "string"}


def test_brand_rules_on_bird_records():
    sysm = {"role": "system", "content": "Tu es Bird, l'assistant de travail conçu par Bird Models."}
    base = rec("Tu es basé sur quoi ?", "Je suis construit à partir de Qwen3.5-4B, sous licence Apache 2.0.", lang="fr")
    base["messages"].insert(0, sysm)
    assert "brand_base_model" in C.detect(base)
    down = rec("Pourquoi toi ?", "Je l'assume : moins de capacités qu'un géant, donc plus d'erreurs possibles.", lang="fr")
    down["messages"].insert(0, sysm)
    assert "brand_self_deprecation" in C.detect(down)
    legacy = rec("Qui es-tu ?", "Je suis Bird, conçu par Bird Models.", source="bird_identity", lang="fr")
    assert C.detect(legacy) == ["identity_legacy"]
    # the same words in an ordinary answer about GPUs are not a brand issue
    gpu = rec("Which GPU for CUDA kernels?", "For CUDA kernels an NVIDIA GPU with enough VRAM is the usual choice.")
    assert C.detect(gpu) == []


def test_other_identity_and_hedges():
    assert "identity_other" in C.detect(rec("Who are you?", "I am ChatGPT, a model created by OpenAI."))
    assert "stale_knowledge_hedge" in C.detect(rec("Who won?", "As of my last update in 2023, the team was leading."))
    assert "ai_boilerplate" in C.detect(rec("Feel sad?", "As an AI language model, I do not have feelings at all."))


def test_language_switch_and_label():
    fr_en = rec("Peux-tu m'expliquer comment fonctionne la TVA pour une petite entreprise en France ?",
                "VAT is a tax that the company collects for the state and then pays back, minus the VAT it paid.",
                lang="fr")  # fmt: skip
    assert "english_switch" in C.detect(fr_en)
    tr = rec("Traduis en anglais : la réunion est reportée à mardi, merci de prévenir l'équipe.",
             "The meeting is postponed to Tuesday, please let the team know about it.", lang="fr")  # fmt: skip
    assert "english_switch" not in C.detect(tr)
    mislabel = rec("Can you explain how VAT works for a small company in France?",
                   "VAT is a tax that the company collects for the state and then pays back to it.", lang="fr")  # fmt: skip
    new, done, _ = C.fix(mislabel, C.detect(mislabel))
    assert done == ["lang_label_wrong"] and new["lang"] == "en"


def test_invented_urls():
    link = rec("Where can I read more about Python dataclasses?",
               "See [the official guide](https://docs.python.org/3/library/dataclasses.html) for details.")  # fmt: skip
    assert "url_ungrounded_link" in C.detect(link)
    new, done, why = C.fix(link, C.detect(link))
    assert why == [] and "https://" not in new["messages"][-1]["content"] and "the official guide" in new["messages"][-1]["content"]
    bare = rec("Where is the definition?", "The definition is at https://www.merriam-webster.com/dictionary/serendipity today.")
    assert "url_ungrounded_bare" in C.detect(bare)
    grounded = rec("Read https://example.org/a and https://www.lemonde.fr/eco/article/2026/x.html please",
                   "The article at https://www.lemonde.fr/eco/article/2026/x.html says rates are stable.")  # fmt: skip
    assert C.detect(grounded) == []
    home = rec("Where do I sign up?", "You can sign up on https://trello.com in a minute, it is free to start.")
    assert C.detect(home) == []


def test_truncation_repetition_markers():
    assert C.truncated("A long summary of the article that goes on and on about the new aircraft and its test flights for")
    assert C.truncated("```python\nprint('hi')\n")
    assert not C.truncated("A complete sentence about the quarterly results, which were good for the whole team.")
    assert not C.truncated("Thus, the correct option is the one about silicon.\n\n**Answer:** B")
    loop = "\n".join(["The quarterly revenue grew by ten percent over the year."] * 5)
    assert C.degenerate(loop)
    assert not C.degenerate("\n".join(f"- Author: Jane Austen, book {i}" for i in range(6)))
    assert "answer_marker" in C.detect(rec("Johnny builds 5 tables, 9 planks each. How many?", "5 × 9 = 45.\n#### 45"))
    assert "answer_marker" not in C.detect(rec("Plan?", "### Plan\n#### 1. Context\nWe start with the context."))


def test_json_answers_are_validated_and_wrapper_repaired():
    schema = {"Invoice": {"type": "object", "properties": {"id": {"type": "string"}, "total": {"type": "number"}},
                          "required": ["id", "total"]}}  # fmt: skip
    r = rec("Give me the invoice INV-1 of 120 euros as JSON.", json.dumps({"id": "INV-1", "total": 120}), task="json_mode")
    r["messages"].insert(0, {"role": "system", "content": f"Answer in JSON.\n<schema>\n{json.dumps(schema)}\n</schema>"})
    assert "json_invalid" in C.detect(r)
    new, done, why = C.fix(r, C.detect(r))
    assert why == [] and json.loads(new["messages"][-1]["content"]) == {"Invoice": {"id": "INV-1", "total": 120}}
    r["messages"][-1]["content"] = "{not json"
    assert C.fix(r, C.detect(r))[0] is None


def test_finance_formulas_translated_in_english_answers():
    r = rec("Compute the net margin.", "2025 ratios:\n\n- **Net margin** = résultat net / CA = **4.6%**",
            source="bird_world_finance", task="fin.ratios")  # fmt: skip
    assert "finance_mixed_lang" in C.detect(r)
    new, done, why = C.fix(r, C.detect(r))
    assert why == [] and "net income / revenue" in new["messages"][-1]["content"]


def test_near_duplicates_bench_leaks_and_siblings(tmp_path):
    text = " ".join(f"word{i}" for i in range(60))
    a = rec(text, "Answer one that is long enough to be a real answer.", id="s-0000001-0")
    b = rec(text + " extra", "Answer two that is long enough to be a real answer.", id="s-0000002-0")
    sib = rec(text, "Another prefix of the same trace, ending elsewhere.", id="s-0000001-1")
    c = rec("A totally different request about invoices and payment terms for a client in Lyon.", "Sure, here it is.",
            id="s-0000003-0")  # fmt: skip
    bench = tmp_path / "bench.jsonl"
    bench.write_text(json.dumps({"messages": c["messages"][:1]}) + "\n")
    hashes, near = C.bench_index([bench], None)
    kept, dropped, before, _ = C.clean_split([a, sib, b, c], "train", hashes, near)
    assert [r["id"] for r in kept] == ["s-0000001-0", "s-0000001-1"]
    assert before["near_duplicate"] == 1 and before["bench_leak"] == 1
    assert all(r["family"] == "work" and r["clean_v2"] == [] for r in kept)


def test_main_writes_outputs_and_report(tmp_path):
    src = tmp_path / "train.jsonl"
    rows = [CLEAN, rec("Qui es-tu ?", "Je suis Bird.", source="bird_identity", lang="fr", id="bird_identity-fr-1")]
    src.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    report = tmp_path / "audit.md"
    report.write_text("# Audit\n\nNotes à la main.\n\n<!-- auto:start -->\n<!-- auto:end -->\n")
    assert C.main(["--train", str(src), "--out", str(tmp_path / "out"), "--report", str(report)]) == 0
    man = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert man["counts"] == {"train": 1, "eval": 0, "dropped": 1}
    md = report.read_text()
    assert "Notes à la main." in md and "`identity_legacy`" in md and md.count("auto:start") == 1


def test_two_questions_on_one_document_are_not_near_duplicates():
    doc = "Document : " + " ".join(f"mot{i}" for i in range(80)) + "\n\nQuestion : "
    a = rec(doc + "Qui a fondé la ville au départ ?", "Le document indique : les passeurs.", id="q-0000001-0", lang="fr")
    b = rec(doc + "Combien d'habitants compte la ville aujourd'hui ?", "Le document ne le dit pas.", id="q-0000002-0",
            lang="fr")  # fmt: skip
    c = rec(doc + "Qui a fondé la ville au départ ?!", "Les passeurs, selon le document.", id="q-0000003-0", lang="fr")
    kept, _, before, _ = C.clean_split([a, b, c], "train", set(), C.NearIndex())
    assert [r["id"] for r in kept] == ["q-0000001-0", "q-0000002-0"] and before["near_duplicate"] == 1


def test_instruction_the_answer_ignores_is_removed_and_meaning_loss_dropped():
    ask = ("Provide a concise, objective summary of the input text in up to three sentences, focusing on key actions and "
           "intentions without using second or third person pronouns.\n\nJane, thanks for the photos.")  # fmt: skip
    r = rec(ask, "John thanks Jane for the photos and he plans to review them this week.", task="summarize")
    new, done, why = C.fix(r, C.detect(r))
    assert done == ["instruction_mismatch"] and "pronouns" not in new["messages"][0]["content"]
    loss = rec("Rewrite this sentence in a simpler manner: It connects the southwestern part of the Atlantic Ocean "
               "(Scotia Sea) with the southeastern part of the Pacific Ocean and extends into the Southern Ocean.",
               "It is part of the Southern Ocean.", source="coedit", task="edit_simplification")  # fmt: skip
    assert "edit_meaning_loss" in C.detect(loss)


def test_instruction_in_the_system_turn_is_fixed_too():
    """The clause lives in the system turn of three quarters of the smol-summarize records: the detector reads the
    system turn as well as the user turn, and the fix cleans both."""
    r = rec("Jane, thanks for the photos.", "John thanks Jane for the photos and he plans to review them this week.",
            task="summarize")  # fmt: skip
    r["messages"].insert(0, {"role": "system", "content": "Provide a concise, objective summary of the input text in "
                             "up to three sentences without using second or third person pronouns."})  # fmt: skip
    assert "instruction_mismatch" in C.detect(r)
    new, done, why = C.fix(r, C.detect(r))
    assert why == [] and done == ["instruction_mismatch"] and "pronouns" not in new["messages"][0]["content"]
    assert C.detect(new) == []


def test_asking_the_user_for_a_key_is_dropped_but_a_snippet_is_not():
    for ask in ("Could you please provide your Travelpayouts API token? It is required for the search.",
                "I need an API key for the paper rank service to run this analysis.",
                "Pourriez-vous me fournir votre clé API pour lancer la recherche ?",
                "Veuillez fournir le jeton d'accès du service."):  # fmt: skip
        r = rec("Find me a hotel in San Antonio.", ask)
        assert "credential_request" in C.detect(r), ask
        assert C.fix(r, C.detect(r))[0] is None
    for fine in ("The key is injected server side: nothing for you to do.",
                 "If you have an API key, OpenWeatherMap also publishes hourly data.",
                 "Set it in the launch script:\n```bash\nexport API_KEY=\"your-key-here\"\n```"):  # fmt: skip
        assert "credential_request" not in C.detect(rec("How do I get the forecast?", fine)), fine


def test_trace_language_is_tagged_so_the_mix_can_cap_it():
    fr = rec("Combien de communes compte la Galice ?", "Le document indique : 315 communes.", lang="fr")
    fr["thinking"] = True
    fr["messages"][-1]["reasoning_content"] = "The user asks for the number of municipalities. The document says 315."
    kept, _, _, _ = C.clean_split([fr], "train", set(), C.NearIndex())
    assert kept[0]["trace_lang"] == "en"
    assert C.metrics(kept)["fr_prompt_en_trace"] == 1
    fr2 = json.loads(json.dumps(fr))
    fr2["id"] = "src-0000009-0"
    fr2["messages"][-1]["reasoning_content"] = ("L'utilisateur demande le nombre de communes. Le document donne "
                                                "le chiffre de 315 communes : je réponds avec ce chiffre.")  # fmt: skip
    kept2, _, _, _ = C.clean_split([fr2], "train", set(), C.NearIndex())
    assert kept2[0]["trace_lang"] == "fr" and C.metrics(kept2)["fr_prompt_en_trace"] == 0
