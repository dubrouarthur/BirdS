"""The agent loop the Qwen Code way (docs/measures/agent-vs-qwencode-2026-12-11.md): the harness never pushes the
model to produce after an honest give-up, one failure contract, outcomes reported faithfully, tools that say what
they do. A scripted model plays Bird 35B; the tools that would go online are stubbed."""

from __future__ import annotations

import json

import pytest

from birds.harness import agentfirst, guard
from birds.harness.agent import TOOLS, Agent, Hooks, Step
from birds.harness.config import Config
from birds.harness.tools.web import UNAVAILABLE


def call(tool: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={tool}>\n{params}</function>\n</tool_call>"


class Scripted:
    def __init__(self, texts):
        self.texts, self.prompts = list(texts), []

    def generate(self, prompt, max_tokens, stop=None, **kw):
        self.prompts.append(json.JSONDecoder().raw_decode(prompt)[0])  # a thinking level appends its opening
        text = self.texts.pop(0) if self.texts else "Fini."
        return {"text": text, "completion_tokens": 20, "prompt_tokens": 100, "finish_reason": "stop"}


class Tok:
    def __init__(self):
        self.offered = []

    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        self.offered.append(tools or [])
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []],
                           "messages": [{"role": m["role"], "content": m.get("content")} for m in msgs]},
                          ensure_ascii=False)  # fmt: skip


@pytest.fixture(autouse=True)
def _arm(monkeypatch):
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.delenv("BIRD_AGENT_DEFER", raising=False)


@pytest.fixture
def offline(monkeypatch):
    """The measuring session of 11/12/2026: every source of facts is unreachable."""

    def unreachable(args, ctx):
        raise guard.ToolError("the service could not be reached (ConnectError)")

    def search_down(args, ctx):
        ctx.step_info = {"backend": "chain", "label": "X", "code": "search_unavailable"}
        raise guard.ToolError(UNAVAILABLE)

    for name in ("lookup_entity", "get_statistics", "read_page", "find_commune"):
        monkeypatch.setitem(TOOLS, name, unreachable)
    monkeypatch.setitem(TOOLS, "web_search", search_down)


def agent_for(texts, tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None, agent_first=True)
    llm, tok = Scripted(texts), Tok()
    agent = Agent(llm, tok, cfg, confirm=lambda tool, args: True, search=object(), hooks=Hooks())
    return agent, llm, tok


HONEST = ("Aucune de mes sources n'a répondu (Wikipédia, la recherche web, la statistique officielle) : je ne peux "
          "pas donner de chiffres vérifiés sur Saint-Cloud.")


def test_an_honest_give_up_after_every_source_is_down_stands(offline, tmp_path):
    """J3 bis, before: the give-up was sent back with « make_document » listed as « not tried yet », and the model
    then wrote « 47 221 habitants (2022, INSEE) » into a document. After: three sources down, the honest answer
    stands, no note is sent, no document is made."""
    texts = [call("lookup_entity", name="Saint-Cloud"),
             call("web_search", query="Saint-Cloud population"),
             call("get_statistics", indicator="population", places="Saint-Cloud"),
             HONEST, call("make_document", title="Saint-Cloud", sections=[{"heading": "Population",
                                                                          "content": "47 221 habitants"}])]  # fmt: skip
    agent, llm, _ = agent_for(texts, tmp_path)
    run = agent.run("Crée un document sur Saint-Cloud avec un graphique de population.", lang="fr")
    assert run.stop_reason == "answer" and run.answer.startswith("Aucune de mes sources")
    assert not [n for n in run.notes if n.startswith("agentfirst:giveup")]
    assert len(llm.prompts) == 4 and not run.files
    assert agentfirst.outages(run.steps) == {"lookup_entity", "web_search", "get_statistics"}


def test_the_self_review_never_sends_back_an_honest_stop(offline, tmp_path, monkeypatch):
    """J3, after 1: the self-review sent the honest answer back twice (« document, graphique missing ») and got a
    document of seven sections each saying that no source answered. Three sources down: no review round."""
    from birds.harness import selfcheck

    judged = []
    monkeypatch.setattr(selfcheck, "judge", lambda *a, **kw: judged.append(a) or pytest.fail("judged"))
    texts = [call("lookup_entity", name="Saint-Cloud"), call("web_search", query="Saint-Cloud population"),
             call("get_statistics", indicator="population", places="Saint-Cloud"),
             "Rien n'a répondu.</think>\n\n" + HONEST]  # fmt: skip  (faucon thinks: the answer follows </think>)
    agent, llm, _ = agent_for(texts, tmp_path)
    run = agent.run("Crée un document sur Saint-Cloud avec un graphique de population.", lang="fr",
                    reflexion="faucon")  # fmt: skip
    assert run.answer.startswith("Aucune de mes sources") and not judged and not run.files
    assert agentfirst.honest_stop(HONEST, "document sur Saint-Cloud", run.steps)
    assert not agentfirst.honest_stop(HONEST, "document sur Saint-Cloud", run.steps[:1])


def test_the_give_up_guard_never_offers_a_deliverable_tool():
    """make_document, make_slides, make_sheet, create_in_canvas… write what the model holds: never « not tried »."""
    steps = [Step(0, "web_search", {}, error="HTTP 429")]
    available = {"make_document", "make_sheet", "create_in_canvas", "get_statistics", "lookup_entity", "write_file"}
    names = agentfirst.untried(steps, available, ["make_document", "make_sheet", "get_statistics"])
    assert names == ["get_statistics", "lookup_entity"]
    assert not set(names) & agentfirst.PRODUCERS


def test_one_source_down_is_still_sent_back_with_the_others():
    """The production case of 10/12/2026 (a web search refused, the statistics one call away) keeps its guard."""
    steps = [Step(0, "web_search", {}, error=UNAVAILABLE, info={"code": "search_unavailable"})]
    assert agentfirst.should_send_back("Je ne peux pas remplir le tableau.", "tableau PIB", steps)
    steps += [Step(1, "lookup_entity", {}, error="x", info={"code": "tool_unreachable"}),
              Step(2, "get_statistics", {}, error="x", info={"code": "tool_timeout"})]  # fmt: skip
    assert not agentfirst.should_send_back("Je ne peux pas remplir le tableau.", "tableau PIB", steps)


def test_the_give_up_note_keeps_the_honest_answer():
    note = agentfirst.giveup_note(["get_statistics"], "fr")
    assert "pas encore été essayés" in note and "réponse honnête" in note and "source" in note
    assert "honest answer stands" in agentfirst.giveup_note(["get_statistics"], "en")


def test_the_web_search_failure_is_the_one_contract_in_agent_mode(offline, tmp_path):
    """Before: « Answer without searching from what you know » (the 4B's text) reached the 35B, next to « N'invente
    aucune donnée » from the other tools. After: one contract, factual, nothing from memory."""
    agent, llm, _ = agent_for([call("web_search", query="prix timbre lettre verte"), "Je n'ai pas pu vérifier."],
                              tmp_path)  # fmt: skip
    agent.run("Quel est le prix du timbre lettre verte ?", lang="fr")
    seen = llm.prompts[1]["messages"][-1]["content"]
    assert "from what you know" not in seen and "La recherche web" in seen and "N'invente aucune donnée" in seen


def test_the_4b_keeps_its_trained_search_failure(offline, tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None, agent_first=False)
    llm = Scripted([call("web_search", query="prix timbre"), "Je n'ai pas pu vérifier."])
    Agent(llm, Tok(), cfg, confirm=lambda t, a: True, search=object(), hooks=Hooks()).run("prix du timbre ?",
                                                                                           lang="fr")  # fmt: skip
    assert UNAVAILABLE in llm.prompts[1]["messages"][-1]["content"]


def test_the_method_says_verify_then_report_faithfully():
    for lg in ("fr", "en"):
        assert agentfirst.REPORT[lg] in agentfirst.METHOD[lg]
    fr = agentfirst.METHOD["fr"]
    assert "Rapporte fidèlement" in fr and "aucune promesse d'action après ta réponse" in fr
    assert "=SUM(B2:B6)" in fr and "Report outcomes faithfully" in agentfirst.METHOD["en"]


def test_make_sheet_says_a_formula_cell_is_a_real_formula(tmp_path):
    """J5, before: « avec des formules pour les totaux » for a sheet of values only. The agent's make_sheet now says
    how a formula is written and that its result counts them."""
    agent, llm, tok = agent_for(["Voici."], tmp_path)
    agent.run("Crée un tableau de budget mensuel avec des formules pour les totaux.", lang="fr")
    sheet = next(t for t in tok.offered[0] if t["function"]["name"] == "make_sheet")
    assert "=SUM(B2:B6)" in sheet["function"]["description"] and "row 2" in sheet["function"]["description"]


def test_a_sheet_of_values_says_nothing_is_computed(tmp_path):
    """J5, after 1: values only, and the answer still claimed « totaux calculés par des formules ». The result now says
    what is not in the file (agent mode only: the 4B keeps its trained result)."""
    from birds.harness.config import Context
    from birds.harness.tools.files import make_sheet

    plain = {"title": "Budget", "columns": ["Libellé", "Montant"], "rows": [["Loyer", 800], ["Courses", 400]]}
    ctx = Context(config=Config(workspace=tmp_path), http=None)
    ctx.agent_first = True
    assert "no formula: values only" in make_sheet(dict(plain), ctx)
    summed = {**plain, "rows": [*plain["rows"], ["Total", "=SUM(B2:B3)"]]}
    out = make_sheet(dict(summed, title="Budget 2"), ctx)
    assert "1 formula(s)" in out and "no formula" not in out
    ctx4 = Context(config=Config(workspace=tmp_path), http=None)
    assert "no formula" not in make_sheet(dict(plain, title="Budget 3"), ctx4)


def test_a_total_that_counts_itself_is_refused_with_the_rows(tmp_path):
    """J5, after 2: the rows the model sent, totals in B9/B10 and « =B10+B11 » in B11 (circular), then « totaux et
    solde calculés par des formules ». The error names the cells and gives each row's number."""
    from birds.harness.config import Context
    from birds.harness.tools.files import circular_formulas, make_sheet

    rows = [["Salaire", "2 500"], ["Freelance", "800"], ["Logement", "-900"], ["Alimentation", "-450"],
            ["Transport", "-120"], ["Loisirs", "-200"], ["Épargne", "-300"],
            ["Total des revenus", '=SUMIF(B2:B9,">0")'], ["Total des dépenses", '=SUMIF(B2:B9,"<0")'],
            ["Solde", "=B10+B11"]]  # fmt: skip
    args = {"title": "Budget mensuel", "columns": ["Catégorie", "Montant (€)"], "rows": rows}
    ctx = Context(config=Config(workspace=tmp_path), http=None)
    with pytest.raises(guard.ToolError) as e:
        make_sheet(dict(args), ctx)
    msg = str(e.value)
    assert msg.startswith("No file made: B9 =SUMIF(B2:B9") and "B11 =B10+B11 contains its own cell B11" in msg
    assert "« Salaire » row 2" in msg and "« Total des revenus » row 9" in msg and "« Solde » row 11" in msg
    assert "B10 " not in msg.split("(a circular")[0]  # B10 sums B2:B9 under « <0 »: no cycle
    fixed = [*rows[:7], ["Total des revenus", '=SUMIF(B2:B8,">0")'], ["Total des dépenses", '=SUMIF(B2:B8,"<0")'],
             ["Solde", "=B9+B10"]]  # fmt: skip
    assert circular_formulas({**args, "rows": fixed}) == ""
    assert "3 formula(s)" in make_sheet({**args, "rows": fixed}, ctx)
    assert circular_formulas({"rows": [["x", "=LOG10(A2)"], ["Feuil", "=SHEET1!B3"]]}) == ""


def test_edit_file_matches_like_qwen_code_and_shows_the_change(tmp_path):
    """The deterministic cascade of the work loop (exactedit): an `old` quoted with a typographic apostrophe and
    without its indentation still lands, the file keeps its indentation, the result shows the lines changed; a miss
    shows the nearest lines and changes nothing."""
    texts = [call("write_file", name="app.py", content="def f():\n    msg = 'l\\'été'\n    return msg\n"),
             call("edit_file", path="bird_out/app.py", old="msg = 'l\\’été'", new="msg = 'l\\'hiver'"),
             call("edit_file", path="bird_out/app.py", old="return msgs", new="return msg.upper()"),
             "Fait."]  # fmt: skip
    agent, llm, _ = agent_for(texts, tmp_path)
    run = agent.run("écris app.py puis remplace été par hiver", lang="fr")
    assert (tmp_path / "bird_out" / "app.py").read_text(encoding="utf-8") == \
        "def f():\n    msg = 'l\\'hiver'\n    return msg\n"  # fmt: skip
    seen = llm.prompts[2]["messages"][-1]["content"]
    assert "1 replacement(s)" in seen and "typographic quotes" in seen and "msg = 'l\\'hiver'" in seen
    miss = run.steps[2].error
    assert "not found" in miss and "return msg" in miss and "No edit made" in miss and "project_" not in miss


def test_the_self_review_is_told_of_figures_no_tool_gave():
    """J3 bis: a figure in the answer or in the document made this turn, after every source failed, is said to the
    judge as a harness finding; a figure the tools gave, or a turn that looked nothing up, is not."""
    from birds.harness import selfcheck

    down = [Step(0, "get_statistics", {}, error="x", info={"code": "tool_unreachable"}),
            Step(1, "make_document", {"title": "Saint-Cloud", "sections": [
                {"heading": "Population", "content": "La commune compte 47 221 habitants."}]})]  # fmt: skip
    figs, in_doc = selfcheck.unsourced("Voici le document : 47 221 habitants (2022, INSEE).", down, "Saint-Cloud")
    assert figs == ["47 221"] and in_doc
    note = selfcheck.unsourced_note("47 221 habitants", down, "", "fr")
    assert "Constat du harnais" in note and "47 221" in note and "et du livrable" in note
    ok = [Step(0, "get_statistics", {}, result="Saint-Cloud : 29 855 habitants en 2023 (Insee).")]
    assert selfcheck.unsourced("Saint-Cloud compte 29 855 habitants (Insee, 2023).", ok)[0] == []
    assert selfcheck.unsourced("Une récursion de 47 221 appels.", [])[0] == []  # nothing looked up: not audited
    template = [Step(0, "make_sheet", {"rows": [["Loyer", 850]]})]
    assert selfcheck.unsourced("Budget d'exemple : loyer 850 €.", template)[0] == []


def test_the_self_review_never_asks_again_for_the_impossible():
    from birds.harness import selfcheck

    c = selfcheck.Critique(ok=False, issues=["Le graphique de population manque."])
    text = selfcheck.nudge(c, "fr")
    assert "is not made up" in text and "no tool result gave" in text
    assert "outils de ce tour qui pouvaient la donner ont tous échoué" in selfcheck._GUIDE["fr"]
    assert "INSEE 2022" in selfcheck._GUIDE["fr"] and "INSEE 2022" in selfcheck._GUIDE["en"]


def test_a_month_series_is_read_as_time_never_as_a_ranking():
    """J8: « Total ventes par mois » in the file's order was summed up « janvier arrive en tête » (décembre is the
    highest month). A series of months is a time series; any other breakdown names its real maximum."""
    from birds.harness.analysis.card import explain

    months = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre"]  # fmt: skip
    vals = [12400, 11800, 14100, 15350, 16900, 18200, 17650, 13900, 16100, 17400, 19800, 23500]
    res = {"title": "Total ventes par mois", "kind": "category", "unit": "", "total": 197100,
           "query": {"op": "aggregate", "sort": "natural"}, "rows": [list(r) for r in zip(months, vals, strict=True)]}  # fmt: skip
    text = explain(res, "fr").replace(" ", " ")
    assert "décembre (23 500)" in text and "février (11 800)" in text and "arrive en tête" not in text
    regions = {**res, "title": "Par région", "rows": [["Sud", 5], ["Nord", 9], ["Est", 7]]}
    assert explain(regions, "fr").startswith("**Par région** : Nord arrive en tête avec 9, devant Est (7)")
    low = {**regions, "query": {"sort": "asc", "top": 3}}
    assert explain(low, "en") == "**Par région** : the lowest is Sud (5), then Est (7)."


def test_a_line_over_months_keeps_the_months_order(tmp_path):
    """J8, after 1: the planner chose « line » with « sort asc »: a line through février, janvier, août… A line over
    a sequence follows the sequence; a ranking of regions keeps its sort."""
    import sys

    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
    from test_analysis_planner import TOK, Scripted

    from birds.harness.analysis.hooks import prepare

    months = ["janvier", "février", "mars", "avril", "mai", "juin"]
    rows = zip(months, [12400, 11800, 14100, 15350, 16900, 18200], ["Nord", "Sud"] * 3, strict=True)
    (tmp_path / "ventes.csv").write_text("mois;ventes;region\n" + "".join(f"{m};{v};{r}\n" for m, v, r in rows))
    asked = {"analysis": {"op": "aggregate", "measure": "ventes", "agg": "sum", "by": "mois", "sort": "asc"},
             "chart": "line"}  # fmt: skip
    prep = prepare(tmp_path, ["ventes.csv"], "graphique de l'évolution des ventes", llm=Scripted(asked), tok=TOK,
                   mode="model", structured="x")  # fmt: skip
    assert prep.chart["labels"] == months and prep.card["answer"]["query"]["sort"] == "natural"
    ranked = {"analysis": {**asked["analysis"], "by": "region"}, "chart": "hbar"}
    prep = prepare(tmp_path, ["ventes.csv"], "les régions du plus bas au plus haut", llm=Scripted(ranked), tok=TOK,
                   mode="model", structured="x")  # fmt: skip
    assert prep.card["answer"]["query"]["sort"] == "asc"


def test_the_checklist_ticks_the_chart_the_analysis_drew():
    """J8, after 1: « graphique – non disponible » in the checklist beside the chart of the analysis card."""
    from birds.harness import plan
    from birds.harness.analysis.hooks import NOTE

    req = "Analyse ce fichier de ventes et fais un graphique de l'évolution des ventes."
    drawn = NOTE["fr"].format(name="ventes.csv", rows=12, cols=3, title="Total", table="…", method="Somme.")
    assert drawn.endswith(plan.CHART_SHOWN["fr"]) and NOTE["en"].endswith(plan.CHART_SHOWN["en"])
    message = f"{req}\n\n[Fichier joint : ventes.csv]{drawn}"
    items = plan.extract(req, "fr", message, True)
    statuses = {s["kind"]: s["status"] for s in plan.status(items, [], "Voici.", set())}
    assert statuses == {"read": "done", "chart": "done"}
    bare = plan.extract(req, "fr", f"{req}\n\n[Fichier joint : ventes.csv]", True)
    assert {s["kind"]: s["status"] for s in plan.status(bare, [], "Voici.", set())}["chart"] == "unavailable"


def test_the_deck_check_never_asks_to_turn_a_caveat_into_a_fact():
    """J4: « write the real fact, or drop it » made the model drop « à confirmer » and keep « 100 % »."""
    from birds.canvas.birddeck import Deck

    d = Deck("fr")
    d.bullets("Le solaire en France", ["Part du solaire : à confirmer", "Parcs au sol et toitures"])
    msg = next(p for p in d.problems if "placeholder" in p)
    assert "only if a tool result" in msg and "Never turn an unchecked figure into a certain one" in msg
    assert "replace the whole slide by one that needs no figure" in msg  # after 1: the way out, said in full


def test_a_numbered_citation_in_a_slide_is_no_placeholder():
    """J4, after 2: « trois filières [1] » refused three times as a placeholder (« cite its source »), no deck. The
    error says where a citation goes; a real placeholder in brackets is still one."""
    from birds.canvas.birddeck import Deck

    d = Deck("fr")
    d.bullets("Trois filières solaires", ["Photovoltaïque", "Solaire thermique"],
              message="L'énergie solaire en France repose sur trois filières [1]")  # fmt: skip
    assert not [p for p in d.problems if "placeholder" in p]
    assert any("cites [1] inside the text" in p and "source=1" in p for p in d.problems)
    d = Deck("fr")
    d.bullets("Le solaire", ["Capacité installée : [chiffre]", "Parcs au sol et toitures"])
    assert any("placeholder" in p for p in d.problems)


def test_a_long_program_output_keeps_its_end(tmp_path, monkeypatch):
    """Qwen Code keeps the head and the tail of a long output: the error of a run is at its end. Agent-first only
    (the 4B keeps its trained « [truncated] »)."""
    out = "début\n" + "ligne de log\n" * 4000 + "Traceback: ZeroDivisionError à la ligne 12"
    cut = guard.truncate_both(out, 2000)
    assert len(cut) <= 2000 and cut.startswith("début") and cut.endswith("ZeroDivisionError à la ligne 12")
    assert "characters cut from the middle" in cut and guard.truncate_both("court", 2000) == "court"

    def run_command(args, ctx):
        return out

    monkeypatch.setitem(TOOLS, "run_command", run_command)
    agent, llm, _ = agent_for([call("run_command", command="python app.py"), "Erreur à la ligne 12."], tmp_path)
    agent.cfg.max_result_chars = 3000
    agent._allowed = lambda: {"run_command"}
    agent.run("lance app.py", lang="fr")
    seen = llm.prompts[1]["messages"][-1]["content"]
    assert "ZeroDivisionError" in seen and "cut from the middle" in seen


def test_todo_write_never_ticks_what_failed():
    t = next(x for x in agentfirst.schemas([], False) if x["function"]["name"] == "todo_write")
    assert "never mark done an item that failed" in t["function"]["description"]
