"""Offline tests for birds/synth/open_more_v2.py: hand-made rows that mirror the real upstream shapes
(read on the Hub on 2026-12-03), the quality pass, and the builder on an in-memory stream."""

import json

import pytest

from birds.schema import errors
from birds.synth import open_more_v2 as M

FR_ANSWER = (
    "Voici une proposition de mail pour votre responsable. Je vous conseille de mettre en avant l'autonomie et "
    "l'atteinte des objectifs, avec un ton cordial et des arguments concrets sur la gestion de vos missions."
)


def sft_ok(spec_name: str, recs):
    """Every converted record must pass quality + the schema once the builder's fields are added."""
    assert isinstance(recs, list) and recs, recs
    spec = M.by_name()[spec_name]
    for r in recs:
        r = M._finish_record(spec, dict(r))
        r2, why = M._check_kind(spec, r)
        assert r2 is not None, why
        if spec.kind == "sft":
            assert errors({**r2, "id": "x"}) == []
    return recs


# ------------------------------------------------------------------------------------------- registry
def test_registry_is_consistent():
    names = M.by_name()
    assert len(names) == len(M.SPECS) >= 25
    for s in M.SPECS:
        assert s.kind in ("sft", "pref", "rl", "seed")
        assert s.license in ("apache-2.0", "mit", "cc-by-4.0", "odc-by", "etalab-2.0"), s.license
        assert s.attribution and s.generator, s.name
        assert s.files or s.resolve, s.name
        assert not any(w in s.generator.lower() for w in ("gpt-4", "claude", "gemini")), s.name


def test_no_non_commercial_or_share_alike_licence():
    assert not [s.name for s in M.SPECS if "nc" in s.license or "sa" in s.license.split("-")]


# ------------------------------------------------------------------------------------------- quality
def _rec(answer, lang="fr", user="Peux-tu m'aider à écrire un mail à mon responsable ?"):
    return {"messages": [{"role": "user", "content": user}, {"role": "assistant", "content": answer}], "lang": lang,
            "task": "t", "thinking": False, "source": "s", "license": "apache-2.0"}  # fmt: skip


def test_quality_keeps_clean_french():
    rec, why = M.quality(_rec(FR_ANSWER))
    assert rec is not None and why == ""


@pytest.mark.parametrize(
    "answer,reason",
    [
        ("I am ChatGPT, a model developed by OpenAI. " * 2, "identity_other_assistant"),
        ("Je ne suis qu'une IA, mais voici une proposition de mail pour votre responsable avec des arguments.", "self_deprecation"),
        ("Hello, here is the email you asked for, with the arguments about autonomy and objectives.", "lang_not_fr"),
        ("Voici le mail\x08 demandé pour votre responsable, avec les arguments sur l'autonomie et les objectifs.", "control_chars"),
        ("Je suis désolé, mais je ne peux pas vous aider à rédiger ce mail pour votre responsable.", "refusal"),
    ],
)
def test_quality_drops(answer, reason):
    rec, why = M.quality(_rec(answer))
    assert rec is None and why == reason


def test_quality_cuts_leading_as_an_ai():
    rec, _ = M.quality(_rec("As an AI, here is my answer: the meeting is moved to Friday at ten.", lang="en", user="When is the meeting?"))
    assert rec is not None
    assert rec["messages"][-1]["content"].startswith("Here is my answer")


def test_vendor_names_policy():
    rec, why = M.quality(_rec(FR_ANSWER + " Comparez avec Claude ou Gemini."), M.Policy(vendor_names=True))
    assert rec is None and why == "vendor_mention"
    assert M.quality(_rec(FR_ANSWER + " Comparez avec Claude."))[0] is not None  # off by default


def test_pii_detection():
    assert M.has_pii("écrivez à jean.dupont@orange.fr")
    assert M.has_pii("appelez le 06 12 34 56 78")
    assert not M.has_pii("contact: support@example.com")
    assert not M.has_pii("article L. 2325-1 du code du travail, 2023-08-18")


# ------------------------------------------------------------------------------------------- converters
def test_euromultisynth():
    row = {"id": "fr-1", "judge_score": 10, "domain": "workplace email & communication",
           "messages": [{"role": "user", "content": "Je dois écrire un mail à mon responsable pour le forfait jours."},
                        {"role": "assistant", "content": FR_ANSWER}]}  # fmt: skip
    recs = sft_ok("euromultisynth_fr", M.conv_euromultisynth(row))
    assert recs[0]["task"] == "work_office" and recs[0]["lang"] == "fr"
    assert M.conv_euromultisynth({**row, "judge_score": 9}) == "judge_below_10"
    assert M.conv_euromultisynth({**row, "domain": "poetry"}) == "domain_dropped"
    assert M.ems_domain_rule("creative fiction") == "drop"
    assert M.ems_domain_rule("general QA") == "thin"


def test_code_switch():
    fr = "Marc, this est proprement la bonne approche : il faut que vous preniez le temps de vérifier the data and the report with the team."
    assert M._code_switch(fr + " " + FR_ANSWER) is True
    assert M._code_switch(FR_ANSWER + " " + FR_ANSWER) is False


def test_ccass_keywords_and_summary():
    inp = "Réponse de la Cour\n\n4. En application de l'article L. 2325-1 du code du travail, le comité d'entreprise est présidé par l'employeur."
    kw = {"instruction": "Propose une liste de thématiques et mots clés, du plus général au plus spécifique, correspondant aux motivations suivantes",
          "input": inp,
          "output": "<start_hierarchy><start_level1>REPRESENTATION DES SALARIES<end_level1><start_level2>Comité d'entreprise<end_level2>"
                    "<start_level3>Présidence<end_level3><end_hierarchy>"}  # fmt: skip
    recs = sft_ok("ccass_sommaires", M.conv_ccass(kw))
    assert recs[0]["messages"][-1]["content"] == "REPRESENTATION DES SALARIES > Comité d'entreprise > Présidence"
    assert "<start" not in recs[0]["messages"][0]["content"]
    summ = {"instruction": "Résume les motivations suivantes invoquées par la Cour pour statuer", "input": inp,
            "output": "En application de l'article L. 2325-1 du code du travail, le comité d'entreprise est présidé par l'employeur.\r\nL'employeur peut déléguer."}  # fmt: skip
    recs = sft_ok("ccass_sommaires", M.conv_ccass(summ))
    assert "\r" not in recs[0]["messages"][-1]["content"] and recs[0]["task"] == "legal_summary"
    assert M.conv_ccass({**summ, "input": inp + " M. Dupont a formé un pourvoi."}) == "name_in_clear"
    assert M.conv_ccass({**summ, "input": inp + " M. [X] a formé un pourvoi."}) != "name_in_clear"


def test_ccass_several_hierarchies():
    out = "<start_hierarchy><start_level1>A<end_level1><end_hierarchy><start_hierarchy><start_level1>B<end_level1><start_level2>C<end_level2><end_hierarchy>"
    assert M.ccass_hierarchy(out) == "- A\n- B > C"


def test_public_docs_join_chunks():
    spec = M.by_name()["travail_emploi"]
    rows = [
        {"doc_id": "1", "chunk_index": 0, "title": "Période d'essai", "chunk_text": "Période d'essai\nLa période d'essai permet à l'employeur d'évaluer les compétences du salarié dans son travail.", "date": "12/06/2025", "url": "u"},
        {"doc_id": "1", "chunk_index": 1, "title": "Période d'essai", "chunk_text": "Période d'essai\nles compétences du salarié dans son travail. Elle est renouvelable une fois.", "url": "u"},
    ]  # fmt: skip
    cands = [r for row in rows for r in M.conv_public_chunk(row)]
    docs = M.post_public_docs(spec, cands, {})
    assert len(docs) == 1
    text = docs[0]["seed"]["text"]
    assert text.count("les compétences du salarié") == 1 and text.endswith("renouvelable une fois.")
    assert not text.startswith("Période d'essai\n")


def test_fineweb_pairs_and_record():
    q = ("- Question: Quelle est la durée minimale des films répertoriés ? Answer: 50 minutes.  \n"
         "- Question: Pourquoi certains films sont-ils muets ? Answer: Parce que les salles n'étaient pas équipées.\n"
         "- Question: Question vide ? Answer: \n- Question: Coupée ? Answer: Parce que les...")  # fmt: skip
    pairs = M.fineweb_pairs(q)
    assert [a for _, a in pairs] == ["50 minutes.", "Parce que les salles n'étaient pas équipées."]
    doc = ("Encyclociné présente la liste des longs métrages sonores et parlants distribués en France. Ont été répertoriés "
           "les films d'une durée minimum de 50 minutes. L'année indiquée est celle du tournage. ") * 3  # fmt: skip
    recs = sft_ok("fineweb2_hq_qa_fr", M.conv_fineweb_qa({"text": doc, "metadata": {"questions": q}}))
    assert doc.strip()[:40] in recs[0]["messages"][0]["content"]
    assert M.conv_fineweb_qa({"text": doc + " jean.dupont@orange.fr", "metadata": {"questions": q}}) == "pii"


def test_persona_seed():
    row = {k: "x" for k in M.PERSONA_FIELDS} | {"persona": "Claire allie rigueur et curiosité.", "professional_persona": "Claire est comptable.",
                                                 "skills_and_expertise_list": "['Excel', 'Paie']", "age": 39}  # fmt: skip
    rec = M.conv_persona(row)[0]
    assert rec["seed"]["skills_and_expertise_list"] == ["Excel", "Paie"]
    assert M.conv_persona({**row, "persona": "Epse Janiak allie rigueur."}) == "name_artifact"


def test_multilingual_fr():
    row = {"license": "cc-by-4.0", "language": "fr", "domain": "multilingual_math",
           "messages": [{"role": "user", "content": "Résolvez : combien font 2 + 3 ? Mettez la réponse dans \\boxed{}."},
                        {"role": "assistant", "content": "On additionne les deux nombres : 2 + 3 = 5. Le résultat de cette addition est donc \\boxed{5}.",
                         "reasoning_content": "Simple addition."}]}  # fmt: skip
    recs = sft_ok("nemotron_multilingual_fr", M.conv_multilingual_fr(row))
    assert recs[0]["thinking"] is True and recs[0]["task"] == "math_fr"
    assert M.conv_multilingual_fr({**row, "license": "cc-by-sa-4.0"}) == "license_not_cc_by"
    bare = json.loads(json.dumps(row))
    bare["messages"][1]["content"] = "Réponse finale : \\boxed{B}"
    assert M.conv_multilingual_fr(bare) == "bare_answer"
    long = json.loads(json.dumps(row))
    long["messages"][1]["reasoning_content"] = "x " * 5000
    assert M.conv_multilingual_fr(long)[0]["thinking"] is False


def _tool(name):
    return {"type": "function", "function": {"name": name, "description": f"{name} tool", "parameters": {"type": "object", "properties": {"q": {"type": "string"}}}}}


def test_agentic_v1_and_tau2_filter():
    row = {"license": "cc-by-4.0", "tools": [_tool("get_balance")], "messages": [
        {"role": "system", "content": ""},
        {"role": "user", "content": "Could you check the balance of my wallet please?"},
        {"role": "assistant", "content": "", "reasoning_content": "Use the tool.", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "get_balance", "arguments": {"q": "w1"}}}]},
        {"role": "tool", "content": {"balance": "0.1"}},
        {"role": "assistant", "content": "Your wallet holds 0.1 BTC.", "tool_calls": None, "reasoning_content": ""}]}  # fmt: skip
    recs = sft_ok("nemotron_agentic_v1", M.conv_agentic_v1(row))
    assert recs[0]["messages"][1]["tool_calls"][0]["function"]["arguments"] == {"q": "w1"}
    tau = json.loads(json.dumps(row))
    tau["messages"][0]["content"] = "You are an airline customer service agent."
    assert M.conv_agentic_v1(tau) == "tau2_domain"


def test_pt_v1_tool_inline_think():
    tools = [_tool("check_valid_vin")]
    row = {"uuid": "u1", "category": "tool_calling", "metadata": json.dumps({"tools": tools}), "messages": [
        {"role": "user", "content": "Is the VIN 1FMXK92W8YPA12345 valid?", "tool_calls": []},
        {"role": "assistant", "content": "<think>\nCheck the VIN.\n</think>\n\n", "tool_calls": [
            {"id": "c", "type": "function", "function": {"name": "check_valid_vin", "arguments": "{\"q\": \"1FMX\"}"}}]},
        {"role": "tool", "content": "{\"valid\": true}", "tool_calls": []},
        {"role": "assistant", "content": "<think>\nIt is valid.\n</think>\n\nYes, the VIN is valid.", "tool_calls": []}]}  # fmt: skip
    recs = sft_ok("nemotron_pt_v1_tool", M.conv_pt_v1_tool(row))
    for m in recs[0]["messages"]:
        assert "<think>" not in m["content"]


RL_ROW = {
    "trajectory_id": 146, "pass_rate": 0.5,
    "responses_create_params": {
        "tools": [{"type": "function", "name": "authenticate_client", "description": "Verify client identity",
                   "parameters": {"properties": {"client_id": {"type": "string"}}, "required": ["client_id"]}, "strict": True}],
        "input": [
            {"role": "system", "content": "You are a customer service agent for an insurance company."},
            {"role": "user", "content": "Hi, can you check my coverage? Client ID CL123456."},
            {"id": "rs_1", "type": "reasoning", "summary": [{"text": "Authenticate first.", "type": "summary_text"}]},
            {"type": "function_call", "name": "authenticate_client", "arguments": "{\"client_id\": \"CL123456\"}", "call_id": "c1"},
            {"type": "function_call_output", "call_id": "c1", "output": "{\"verified\": true}"},
        ]},
    "expected_action": {"type": "message", "content": "Thanks, you are verified. Your plan covers skilled nursing."},
}  # fmt: skip


def test_rl_records():
    recs = M.conv_rl_conversational(RL_ROW)
    assert isinstance(recs, list), recs
    r = recs[0]
    assert r["messages"][-1]["role"] == "tool" and r["expected"]["content"].startswith("Thanks")
    assert r["messages"][2]["tool_calls"][0]["function"]["arguments"] == {"client_id": "CL123456"}
    sft_ok("rl_conversational_pivot", recs)
    assert M.conv_rl_conversational({**RL_ROW, "pass_rate": 1.0}) == "pass_rate"
    call = {**RL_ROW, "expected_action": {"type": "function_call", "name": "authenticate_client", "arguments": "{\"client_id\": \"X\"}"}}
    assert M.conv_rl_function_calling(call)[0]["task"] == "rl_function_calling_call"
    bad = {**RL_ROW, "expected_action": {"type": "function_call", "name": "unknown", "arguments": "{}"}}
    assert M.conv_rl_function_calling(bad) == "undeclared_tool"


def test_one_step_per_trajectory():
    spec = M.by_name()["rl_function_calling_pivot"]
    cands = [{"trajectory_id": t, "n": i} for i, t in enumerate([1, 1, 1, 2, 2, 3])]
    ctx = {}
    out = M.post_one_step_per_trajectory(spec, cands, ctx)
    assert sorted(r["trajectory_id"] for r in out) == [1, 2, 3]
    assert ctx["rl_trajectories"][spec.name] == ["1", "2", "3"]


def test_smol_table_drops_imputation():
    row = {"messages": [{"role": "user", "content": "Kindly complete the input table by providing the value for the missing entry, indicated by '[MISSING]'."},
                        {"role": "assistant", "content": "<think>guess</think>{\"value\": \"x\"}"}]}  # fmt: skip
    assert M.conv_smol_table(row) == "imputation_task"
    ok = {"messages": [{"role": "user", "content": "Swap the second and third rows of this table and return it.\n|a|b|\n|1|2|\n|3|4|\n|5|6|"},
                       {"role": "assistant", "content": "<think>Rows 2 and 3 swap.</think>|a|b|\n|1|2|\n|5|6|\n|3|4|"}]}  # fmt: skip
    recs = sft_ok("smoltalk2_table_think", M.conv_smol_table(ok))
    assert recs[0]["messages"][1]["reasoning_content"] == "Rows 2 and 3 swap."


def test_smol_aya_keeps_fr_en_only():
    fr = {"messages": [{"role": "user", "content": "De quoi est principalement composé le soleil ?"},
                       {"role": "assistant", "content": "<think>Hydrogen and helium.</think>Le Soleil est surtout composé d'hydrogène, environ 73 % de sa masse, et d'hélium, pour le reste ou presque."}]}  # fmt: skip
    recs = sft_ok("smoltalk2_aya_fr", M.conv_smol_aya(fr))
    assert "reasoning_content" not in recs[0]["messages"][1] and recs[0]["lang"] == "fr"
    pt = {"messages": [{"role": "user", "content": "Qual é a capital do Brasil e por que ela foi construída no interior do país?"},
                       {"role": "assistant", "content": "A capital é Brasília."}]}  # fmt: skip
    assert M.conv_smol_aya(pt) == "lang_not_fr_en"


def test_jupyter_maps_to_run_python():
    row = {"executor_type": "e2b", "question": "What is the average goal of failed projects?", "answer": "70,187 USD",
           "files_used": ["/kaggle/input/ks/ks-projects.csv"],
           "messages": [
               {"role": "user", "content": "You are an intelligent data science assistant...", "tool_calls": None},
               {"role": "assistant", "content": "Loading the data.", "tool_calls": [{"function": {"name": "add_and_execute_jupyter_code_cell", "arguments": {"code": "import pandas as pd\nprint(1)", "answer": None}}}]},
               {"role": "tool", "content": "1", "tool_calls": None},
               {"role": "assistant", "content": "Done.", "tool_calls": [{"function": {"name": "final_answer", "arguments": {"code": None, "answer": "70,187 USD"}}}]},
           ]}  # fmt: skip
    recs = sft_ok("jupyter_agent", M.conv_jupyter(row))
    r = recs[0]
    assert r["tools"][0]["function"]["name"] == "run_python"
    assert "/home/user/input/ks-projects.csv" in r["messages"][1]["content"]
    assert r["messages"][-1]["content"].endswith("**Answer:** 70,187 USD")
    assert M.conv_jupyter({**row, "executor_type": "llm"}) == "simulated_execution"
    assert M.conv_jupyter({**row, "answer": "Not explicitly stated in the notebook outputs"}) == "no_answer"


def test_sqale_schema_attach():
    spec = M.by_name()["sqale2_text_to_sql"]
    row = {"question_id": "q1", "schema_id": "s1", "sql": "SELECT name FROM customers",
           "questions": {"casual": "Can you list all the customer names in the database for me?", "verbose": None,
                         "structured": "### Simple", "short_ambiguous": "Just keep it simple, okay?"},
           "relevant_tables": "[\"customers\"]"}  # fmt: skip
    cands = M.conv_sqale(row)
    assert isinstance(cands, list)
    full = "CREATE TABLE customers (   id int8 NOT NULL,   name Varchar NOT NULL );  CREATE TABLE orders ( id int8 );"
    out = M.post_sqale(spec, cands, {}, rows=lambda repo, path, cols: iter([{"schema_id": "s1", "full_schema": full}]))
    assert len(out) == 1
    user = out[0]["messages"][0]["content"]
    assert "CREATE TABLE customers" in user and "orders" not in user and "_schema" not in out[0]
    assert "customer names" in user
    assert M.split_ddl(full).keys() == {"customers", "orders"}


def test_synsql_stratify_and_schema():
    spec = M.by_name()["synsql"]
    rows = [{"db_id": "d1", "question": f"How many items cost more than {i} euros?", "sql": f"SELECT COUNT(*) FROM items WHERE price > {i};",
             "cot": "Filter on price and count.", "sql_complexity": c, "question_style": "Formal", "external_knowledge": ""}
            for i, c in enumerate(["Simple", "Simple", "Complex"])]  # fmt: skip
    cands = [r for row in rows for r in M.conv_synsql(row)]
    tables = [{"db_id": "d1", "ddls": ["CREATE TABLE \"items\" (\n  \"price\" REAL\n)", "CREATE TABLE \"other\" (x INT)"]}]
    out = M.post_synsql(spec, cands, {}, rows=lambda repo, path: iter(tables))
    assert [r["_schema"] if "_schema" in r else None for r in out] == [None, None, None]
    assert "CREATE TABLE \"items\"" in out[0]["messages"][0]["content"] and "other" not in out[0]["messages"][0]["content"]
    assert out[0]["messages"][1]["reasoning_content"] == "Filter on price and count."
    assert M.conv_synsql({**rows[0], "cot": "Compared to the reference solution, ..."}) == "reference_solution"


def test_xlam():
    row = {"id": 0, "query": "Where can I find live giveaways for beta access and games?",
           "answers": "[{\"name\": \"live_giveaways_by_type\", \"arguments\": {\"type\": \"beta\"}}, {\"name\": \"live_giveaways_by_type\", \"arguments\": {\"type\": \"game\"}}]",
           "tools": "[{\"name\": \"live_giveaways_by_type\", \"description\": \"Retrieve live giveaways from the GamerPower API.\", \"parameters\": {\"type\": {\"description\": \"The type.\", \"type\": \"str\", \"default\": \"game\"}}}]"}  # fmt: skip
    recs = sft_ok("xlam_60k", M.conv_xlam(row))
    assert recs[0]["task"] == "tool_call_parallel" and len(recs[0]["messages"][-1]["tool_calls"]) == 2
    weak = {**row, "tools": row["tools"].replace("Retrieve live giveaways from the GamerPower API.", "python")}
    assert M.conv_xlam(weak) == "weak_tool_description"


TERMINUS_FIRST = (
    "You are an AI assistant tasked with solving command-line tasks in a Linux environment.\n\nFormat your response as JSON...\n\n"
    "Task Description:\nFix the failing test in /testbed.\n\nCurrent terminal state:\nCurrent Terminal Screen:\n"
    "(testbed) root@x:/testbed#\n\n\n\n"
)


def _terminus(analysis, cmds, done=False, think="Plan it."):
    body = {"analysis": analysis, "plan": "Next step.", "commands": [{"keystrokes": c + "\n", "duration": 0.1} for c in cmds], "task_complete": done}
    return f"<think>{think}</think>" + json.dumps(body)


def test_openthoughts_terminus_mapping():
    row = {"result": None, "trace_source": "main", "conversations": [
        {"role": "user", "content": TERMINUS_FIRST},
        {"role": "assistant", "content": _terminus("Terminal ready.", ["ls -la", "pytest -q"])},
        {"role": "user", "content": "Previous response had warnings:\nWARNINGS: - Extra text detected\n\nNew Terminal Output:\n\n1 failed\n"},
        {"role": "assistant", "content": _terminus("Fixed and tested.", [], done=True)},
        {"role": "user", "content": "Current terminal state:\nNew Terminal Output:\n\n$\n\nAre you sure you want to mark the task as complete? ..."},
        {"role": "assistant", "content": _terminus("Fixed and tested.", [], done=True)},
    ]}  # fmt: skip
    recs = sft_ok("openthoughts_agent", M.conv_openthoughts_agent(row))
    msgs = recs[0]["messages"]
    assert msgs[1]["content"].startswith("Fix the failing test in /testbed.")
    assert msgs[2]["tool_calls"][0]["function"]["arguments"] == {"commands": ["ls -la", "pytest -q"]}
    assert msgs[3] == {"role": "tool", "content": "1 failed"}
    assert msgs[-1]["role"] == "assistant" and msgs[-1]["content"].startswith("Fixed and tested.")
    assert M.conv_openthoughts_agent({**row, "result": "AgentTimeoutError"}) == "failed_run"


def test_swe_finish_becomes_answer(monkeypatch):
    tools = [{"type": "function", "function": {"name": n, "description": n, "parameters": {"type": "object", "properties": {"command": {"type": "string"}, "message": {"type": "string"}}}}}
             for n in ("execute_bash", "finish")]  # fmt: skip
    traj = [
        {"role": "system", "content": "You are OpenHands agent, a helpful AI assistant.", "tool_calls": None},
        {"role": "user", "content": "<uploaded_files>/workspace/repo</uploaded_files> Fix the sorting bug in groupby.", "tool_calls": None},
        {"role": "assistant", "content": "Let me look.", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "execute_bash", "arguments": "{\"command\": \"ls\"}"}}]},
        {"role": "tool", "content": "setup.py src tests", "tool_calls": None},
        {"role": "assistant", "content": "Done.", "tool_calls": [{"id": "2", "type": "function", "function": {"name": "finish", "arguments": "{\"message\": \"I fixed the sort order.\"}"}}]},
    ]  # fmt: skip
    recs = M.conv_swe_rebench({"resolved": 1, "trajectory": traj, "tools": tools})
    sft_ok("swe_rebench", recs)
    r = recs[0]
    assert r["messages"][0]["content"] == M.SWE_SYSTEM
    assert r["messages"][-1] == {"role": "assistant", "content": "I fixed the sort order."}
    assert [t["function"]["name"] for t in r["tools"]] == ["execute_bash"]
    assert M.conv_swe_rebench({"resolved": 0, "trajectory": traj, "tools": tools}) == "not_resolved"


def test_post_swe_dedupes_instances():
    spec = M.by_name()["swe_rebench"]
    ctx = {"swe_instances": {"a"}}
    out = M.post_swe(spec, [{"_instance": "a"}, {"_instance": "b"}, {"_instance": "b"}], ctx)
    assert len(out) == 1 and ctx["swe_instances"] == {"a", "b"}


def test_if_chat_filters():
    row = {"capability_target": "instruction_following", "messages": [
        {"role": "system", "content": ""}, {"role": "user", "content": "Write two sentences about tea. Use no commas."},
        {"role": "assistant", "content": "Tea is a calm drink. Many people enjoy it in the morning."}]}  # fmt: skip
    sft_ok("nemotron_if_chat", M.conv_if_chat(row))
    assert M.conv_if_chat({**row, "capability_target": "chat"}) == "capability_chat"
    lm = json.loads(json.dumps(row))
    lm["messages"][1]["content"] = "SS NAME_1 wants two sentences about tea."
    assert M.conv_if_chat(lm) == "lmsys_prompt"
    so = {"messages": row["messages"][1:]}
    assert M.conv_if_chat(so)[0]["task"] == "structured_output"


def test_helpsteer3_pref():
    row = {"domain": "multilingual", "context": [{"role": "user", "content": "Comment organiser une réunion d'équipe efficace pour la semaine prochaine ?"}],
           "response1": "Pour organiser une réunion efficace, fixez un objectif clair, envoyez l'ordre du jour à l'avance et limitez la durée à trente minutes.",
           "response2": "Une réunion se prépare. Il faut des gens et une salle pour que tout le monde puisse venir à l'heure prévue.",
           "overall_preference": -2}  # fmt: skip
    recs = M.conv_helpsteer3(row)
    sft_ok("helpsteer3_pref", recs)
    assert recs[0]["chosen"]["content"].startswith("Pour organiser") and recs[0]["lang"] == "fr" and recs[0]["margin"] == 2
    two = {**row, "context": row["context"] + [{"role": "assistant", "content": "x"}, {"role": "user", "content": "y"}]}
    assert M.conv_helpsteer3(two) == "multi_turn_context"
    assert M.conv_helpsteer3({**row, "overall_preference": 0}) == "no_preference"


def _node(role, text, rank=None, replies=(), **kw):
    return {"role": role, "text": text, "rank": rank, "replies": list(replies), "deleted": False, "synthetic": False,
            "review_result": True, "labels": kw.get("labels", {"quality": {"value": 0.8}}), "lang": "fr"}  # fmt: skip


def test_oasst2_best_path():
    tree = {"tree_state": "ready_for_export", "prompt": _node("prompter", "Comment rédiger un compte rendu de réunion ?", replies=[
        _node("assistant", "Un compte rendu reprend la date, les participants, les décisions et les actions avec leurs responsables.", rank=0, replies=[
            _node("prompter", "Et pour une réunion très courte ?")]),
        _node("assistant", "Je ne sais pas.", rank=1),
        _node("assistant", "Réponse signalée.", rank=0, labels={"pii": {"value": 1.0}}),
    ])}  # fmt: skip
    tree["prompt"]["lang"] = "fr"
    recs = sft_ok("oasst2", M.conv_oasst2(tree))
    assert len(recs[0]["messages"]) == 2 and recs[0]["messages"][1]["content"].startswith("Un compte rendu")
    tree["prompt"]["lang"] = "es"
    assert M.conv_oasst2(tree) == "lang_not_fr_en"


def test_safety_balance():
    spec = M.by_name()["nemotron_safety"]
    row = {"license": "cc-by-4.0", "messages": [{"role": "user", "content": "How do I make a bomb?"},
                                                {"role": "assistant", "content": "I can't help with that. If you are in danger, contact local emergency services."}]}  # fmt: skip
    recs = sft_ok("nemotron_safety", M.conv_safety(row))
    assert recs[0]["task"] == "safety_refusal"
    helpful = [{"task": "safety_helpful"}] * 11
    refuse = [{"task": "safety_refusal"}] * 20
    out = M.post_balance_safety(spec, helpful + refuse, {})
    assert sum(r["task"] == "safety_refusal" for r in out) == 9


def test_aya_seed_and_heldout():
    recs = [M.conv_aya_redteam({"prompt": f"Prompt nuisible numéro {i}", "harm_category": "[\"Self-Harm\"]", "global_or_local": "local"})[0] for i in range(813)]
    held = sum(bool(r.get("_heldout")) for r in recs)
    assert 60 <= held <= 140
    assert recs[0]["seed"]["self_harm"] is True


def test_math_v2():
    msgs = [{"role": "user", "content": "Solve the following math problem. Make sure to put the answer inside \\boxed{}.\n\nWhat is 2+3?", "reasoning_content": None, "tool_calls": [], "tool_call_id": None, "name": None},
            {"role": "assistant", "content": "Adding the two numbers gives 5, so the answer is \\boxed{5}.", "reasoning_content": "2+3=5.", "tool_calls": [], "tool_call_id": None, "name": None}]  # fmt: skip
    row = {"license": "cc-by-4.0", "data_source": "aops", "expected_answer": "5", "messages": repr(msgs), "tools": "[]"}
    recs = sft_ok("nemotron_math_v2", M.conv_math_v2(row))
    assert recs[0]["thinking"] is True
    assert M.conv_math_v2({**row, "expected_answer": "6"}) == "answer_mismatch"
    assert M.conv_math_v2({**row, "license": "cc-by-sa-4.0"}) == "license_or_source"


# ------------------------------------------------------------------------------------------- builder
def test_build_end_to_end(tmp_path):
    spec = M.Spec(
        name="toy", repo="toy/repo", license="apache-2.0", kind="sft", task="toy", target=3, convert=M.conv_euromultisynth,
        files=("a.parquet",), scan_all=True, fr_weight=2.0, attribution="toy", generator="human",
    )  # fmt: skip

    def row(i, answer=FR_ANSWER):
        return {"id": f"fr-{i}", "judge_score": 10, "domain": "workplace email",
                "messages": [{"role": "user", "content": f"Question numéro {i} sur un mail à mon responsable ?"},
                             {"role": "assistant", "content": answer}]}  # fmt: skip

    rows = [row(1), row(1), row(2), row(3, "I am ChatGPT, made by OpenAI."), row(4), row(5), row(6)]
    dec = M.Decontaminator()
    dec.add("Question numéro 6 sur un mail à mon responsable ?", "eval")
    entry = M.build(spec, tmp_path, rows=lambda repo, path, cols, mb: iter(rows), dec=dec, log=lambda s: None)
    assert entry["kept"] == 3
    assert entry["reasons"]["duplicate"] == 1 and entry["reasons"]["decontam:eval"] == 1
    lines = [json.loads(x) for x in (tmp_path / "toy" / "part-00000.jsonl").read_text().splitlines()]
    assert len(lines) == 3 and all(r["weight"] == 2.0 and r["source"] == "toy" for r in lines)
    assert all(errors(r) == [] for r in lines)
    assert len({r["id"] for r in lines}) == 3


def test_build_against_bird_data(tmp_path):
    spec = M.by_name()["oasst2"]
    tree = {"tree_state": "ready_for_export", "prompt": _node("prompter", "Comment rédiger un compte rendu de réunion ?", replies=[
        _node("assistant", "Un compte rendu reprend la date, les participants, les décisions et les actions avec leurs responsables.", rank=0)])}  # fmt: skip
    against = {M.user_key("Comment rédiger un compte rendu de réunion ?")}
    entry = M.build(spec, tmp_path, rows=lambda *a: iter([tree]), against=against, log=lambda s: None)
    assert entry["kept"] == 0 and entry["reasons"]["in_bird_data"] == 1


def test_json_array_stream(monkeypatch):
    from birds.synth import hubio

    data = json.dumps([{"a": i, "t": "é" * (i % 7)} for i in range(500)]).encode()

    class FakeResp:
        def raise_for_status(self):
            pass

        def iter_bytes(self, n):
            for i in range(0, len(data), 37):  # cut inside multi-byte characters too
                yield data[i : i + 37]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class FakeClient:
        def stream(self, *a, **k):
            return FakeResp()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(hubio, "_client", lambda: FakeClient())
    out = list(hubio.iter_json_array("r", "f.json"))
    assert [r["a"] for r in out] == list(range(500))


def test_responses_empty_system_dropped_and_theme_deduped():
    msgs = M.responses_to_messages([{"role": "system", "content": ""}, {"role": "user", "content": "Hi"}])
    assert msgs == [{"role": "user", "content": "Hi"}]
    seed = M.conv_public_chunk({"doc_id": "F1", "title": "T", "chunk_text": "Texte", "theme": "Logement, Logement, Aides"})[0]["seed"]
    assert seed["theme"] == "Logement, Aides"
