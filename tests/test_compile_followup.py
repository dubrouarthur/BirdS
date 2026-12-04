"""« fais pour tous les episodes » (owner report 04/12/2026, « on a un gros souci »): a table compiled from public
sources, never four times the same « Ce que je vous demande » block.

The four turns of the report are replayed with fake search and page backends (no network, no model): the web is no
longer refused to a follow-up on a turn that searched, the parsers' hint names the conversation's subject (never
« fais pour tous les episodes »), an answer that repeats the previous one or asks the user for public data is sent
back once with the web offered, a second repeat is replaced by one short question, and the team compiles the table
from the pages: each row with its quote and source, « non trouvé » for a missing cell, the count found against the
count a source writes. The user's own data (« mes ventes ») is still asked for."""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import httpx
import pytest

from birds.harness import Agent, Config, FakeClient, refusal, turnchecks
from birds.harness import compile_table as ct
from birds.harness import router as R
from birds.harness.crew import Decision, team
from birds.harness.tools import StaticBackend

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

import bench_compile as BC  # noqa: E402
from test_chart import Tok, call  # noqa: E402

# test pages: fictional figures on .test hosts (never a real source's numbers)
PAGES = {
    "/primes-1-3": "<html><head><title>Star Academy 2026 : les audiences des primes</title></head><body><article>"
    "<p>Le premier prime de la Star Academy 2026, diffusé le samedi 17 octobre 2026, a réuni 4,1 millions de "
    "téléspectateurs, soit 21,3 % de part d'audience sur TF1.</p>"
    "<p>Le deuxième prime de la Star Academy 2026, diffusé le samedi 24 octobre 2026, a réuni 3,8 millions de "
    "téléspectateurs.</p>"
    "<p>Cette saison de la Star Academy compte 12 primes au total, jusqu'à la finale de janvier.</p>"
    "</article></body></html>",
    "/prime-3": "<html><head><title>Audiences : le troisième prime de la Star Academy</title></head><body><article>"
    "<p>Le troisième prime de la Star Academy 2026, le samedi 31 octobre 2026, a attiré 3,9 millions de "
    "téléspectateurs, soit 20,1 % de part d'audience.</p>"
    "<p>La Star Academy reste en tête des audiences du samedi soir sur TF1 face à la concurrence.</p>"
    "</article></body></html>",
    "/quotidienne": "<html><head><title>Star Academy 2026 : la quotidienne</title></head><body><article>"
    "<p>La quotidienne de la Star Academy 2026 rassemble chaque jour un public fidèle à 17h30 sur TF1, selon les "
    "chiffres de Médiamétrie publiés chaque matin par la chaîne.</p>"
    "<p>Les audiences de la Star Academy progressent chez les moins de 50 ans depuis la rentrée de la saison.</p>"
    "</article></body></html>",
}
SEARCH = StaticBackend(
    [{"title": t, "url": f"https://{d}{p}", "snippet": "audiences Star Academy 2026"} for t, d, p in
     (("Primes 1 à 3", "puremedias.test", "/primes-1-3"), ("Prime 3", "ecran-total.test", "/prime-3"),
      ("Quotidienne", "tele-loisirs.test", "/quotidienne"))]
)  # fmt: skip
STAR_Q = "audiences Star Academy 2026"


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    from birds.harness import guard

    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])


def web():
    def handler(req):
        page = PAGES.get(req.url.path, "<html><body><p>rien</p></body></html>")
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=page.encode())

    return httpx.Client(transport=httpx.MockTransport(handler))


def make(tmp_path, outputs):
    llm = FakeClient(outputs)
    return Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None), search=SEARCH, http=web()), llm


def tools_said(llm, i):
    return [m for m in json.loads(llm.prompts[i])["messages"] if m.get("role") == "tool"]


def routed_as_live(monkeypatch, needs_web=False, modules=()):
    """The router's decision seen live on the report's turns: no module, no web (it saw no subject)."""
    d = R.Decision(modules=list(modules), needs_web=needs_web, source="model")
    monkeypatch.setattr(R, "plan_turn", lambda *a, **k: R.Plan(d))


# ---------------------------------------------------------------- the hints


@pytest.mark.parametrize("key,q", [(h, q) for h, q, _ in BC.COMPILE_YES])
def test_a_set_of_rows_after_a_search_is_a_table_to_compile(key, q):
    h = BC.history(key)
    assert turnchecks.compile_ask(q, h) and turnchecks.leans_on_history(q, h)


@pytest.mark.parametrize("key,q", BC.COMPILE_NO)
def test_the_same_words_after_the_users_own_data_compile_nothing(key, q):
    assert not turnchecks.compile_ask(q, BC.history(key))
    assert R.regex_decision(q, history=BC.history(key)).get("compile_table") is None


def test_the_subject_is_the_conversations_never_the_offer_pasted_back():
    h = BC.history("star_repeat")
    assert turnchecks.conversation_subject(h) == "Quelles sont les audiences de la Star Academy 2026 ?"
    assert "puremedias.test" in turnchecks.web_memo(h) and STAR_Q in turnchecks.web_memo(h)
    summary = R.previous_summary(h)
    assert "sujet de la conversation : Quelles sont les audiences de la Star Academy 2026" in summary
    assert len(R.subject_line(h)) <= 240
    # no search in the conversation: no subject line (an ordinary follow-up's router prompt is unchanged)
    assert R.subject_line(BC.history("mail")) == "" and "sujet" not in R.previous_summary(BC.history("pasted"))


def test_the_parsers_hint_names_the_subject_and_the_web():
    for q in ("fais pour tous les episodes", "tous les episodes", "fais le pour tous les episodes"):
        d = R.regex_decision(q, history=BC.history("star_repeat"))
        c = d.get("compile_table")
        assert c is not None and c.args == {"subject": "audiences de la Star Academy 2026", "rows": "episode"}
        assert d.needs_web and d.agent == "on"


def test_the_models_compile_table_is_grounded_in_the_conversation():
    h = BC.history("star_offer")
    ctx = R.previous_summary(h)
    ok = {"modules": [{"tool": "compile_table", "args": {"subject": "audiences Star Academy 2026", "rows": "episode"}}],
          "agent": "on", "needs_web": True}  # fmt: skip
    d, dropped, _ = R.validate(ok, "fais pour tous les episodes", context=ctx)
    assert d.get("compile_table") is not None and d.needs_web and not dropped
    # a subject from the model's memory, named nowhere in the conversation: dropped
    bad = {"modules": [{"tool": "compile_table", "args": {"subject": "audiences Koh-Lanta 2026"}}], "agent": "on",
           "needs_web": True}  # fmt: skip
    d, dropped, _ = R.validate(bad, "fais pour tous les episodes", context=ctx)
    assert d.get("compile_table") is None and dropped == [("compile_table", "subject not in the user's words")]


@pytest.mark.parametrize("pair", BC.REPEAT_YES)
def test_the_same_answer_twice_is_seen(pair):
    assert turnchecks.repeat_of(*pair[:2]) and BC.repeat(pair)


@pytest.mark.parametrize("pair", BC.REPEAT_NO)
def test_a_different_answer_is_not_a_repeat(pair):
    assert not BC.repeat(pair)


@pytest.mark.parametrize("item", BC.ASKS_PUBLIC_YES)
def test_an_answer_asking_for_public_data_is_seen(item):
    assert BC.asks_public(item)


@pytest.mark.parametrize("item", BC.ASKS_PUBLIC_NO)
def test_a_clarifying_question_or_the_users_own_data_is_not(item):
    assert not BC.asks_public(item)


def test_an_offer_bird_cannot_keep_is_dropped_the_rest_kept():
    a = BC.STAR[1]["content"]
    out = turnchecks.drop_data_offer(a)
    assert "si vous me donnez" not in out and out.startswith("Selon les sites spécialisés")
    assert turnchecks.drop_data_offer("Si vous me donnez les dates, je fais le tableau.") == (
        "Si vous me donnez les dates, je fais le tableau.")  # nothing left: kept as it was


def test_a_table_refused_for_want_of_data_is_a_refusal_unless_the_data_is_the_users():
    assert refusal.refuses(BC.REFUSED, "fais pour tous les episodes")
    assert not refusal.refuses(BC.REFUSED, "fais un tableau de mes ventes")
    assert not refusal.refuses("Je peux faire un tableau si vous voulez.", "fais pour tous les episodes")


# ---------------------------------------------------------------- the single agent, replayed


def test_the_web_is_no_longer_refused_to_the_follow_up(tmp_path, monkeypatch):
    routed_as_live(monkeypatch)  # live: no module, needs_web false
    outs = [call("web_search", query="audiences Star Academy 2026 prime 1"), "Voici ce que j'ai trouvé [1]."]
    agent, llm = make(tmp_path, outs)
    run = agent.run("fais pour tous les episodes", history=BC.history("star_offer"), lang="fr")
    assert tools_said(llm, 1)[-1]["content"] != turnchecks.WEB_NOT_NEEDED
    assert [s.tool for s in run.steps] == ["web_search"] and not run.steps[0].error
    # a haïku is still answered without a search (the guard of 02/12/2026 stays)
    agent, llm = make(tmp_path, [call("web_search", query="haïku"), "Le vent d'automne…"])
    agent.run("écris un haïku sur l'automne", history=BC.history("star"), lang="fr")
    assert tools_said(llm, 1)[-1]["content"] == turnchecks.WEB_NOT_NEEDED


def test_turn_two_the_same_block_is_sent_back_and_the_search_runs(tmp_path, monkeypatch):
    routed_as_live(monkeypatch)
    outs = [BC.REFUSED, call("web_search", query="audiences Star Academy 2026 prime"),
            "| Épisode | Téléspectateurs | Source |\n|---|---|---|\n| Prime 1 | 4,1 millions | [1] |\n\n"
            "1 épisode trouvé ; nombre total non trouvé."]  # fmt: skip
    agent, llm = make(tmp_path, outs)
    run = agent.run("fais pour tous les episodes", history=BC.history("star_offer"), lang="fr")
    reminder = tools_said(llm, 1)[-1]["content"]
    assert "repeats your previous answer" in reminder and "audiences de la Star Academy 2026" in reminder
    assert run.gather_guard == "repeat"
    assert [s.tool for s in run.steps] == ["web_search"]
    assert run.answer != BC.REFUSED and "Ce que je vous demande" not in run.answer
    assert "[compile_table" not in llm.prompts[0]  # the router said nothing: no compile note on its decision


def test_a_second_identical_answer_is_never_sent(tmp_path, monkeypatch):
    routed_as_live(monkeypatch)
    agent, llm = make(tmp_path, [BC.REFUSED, BC.REFUSED])
    run = agent.run("tous les episodes", history=BC.history("star_repeat"), lang="fr")
    assert run.gather_guard == "replaced"
    assert run.answer.startswith("Je ne vais pas vous renvoyer la même réponse") and run.answer.endswith("?")
    assert "audiences de la Star Academy 2026" in run.answer
    assert run.chips and run.chips[0]["label"] == "Chercher sur le web"
    assert not turnchecks.repeat_of(run.answer, BC.REFUSED)


def test_an_answer_asking_for_public_data_is_sent_back_once(tmp_path, monkeypatch):
    routed_as_live(monkeypatch)
    outs = [BC.TEMPLATE, call("web_search", query="audiences Star Academy 2026 par prime"), "Voici le tableau [1]."]
    agent, llm = make(tmp_path, outs)
    run = agent.run(BC.OFFER, history=BC.history("star"), lang="fr")
    assert run.gather_guard == "public_data"
    assert "Do not ask for it" in tools_said(llm, 1)[-1]["content"]
    assert [s.tool for s in run.steps] == ["web_search"]


def test_the_users_own_data_is_still_asked_for(tmp_path, monkeypatch):
    routed_as_live(monkeypatch)
    ask = "Envoyez-moi vos chiffres d'avril à juin et je fais le tableau."
    agent, llm = make(tmp_path, [ask])
    run = agent.run("fais un tableau de mes ventes par mois", history=BC.history("pasted"), lang="fr")
    assert run.answer == ask and run.gather_guard == "" and len(llm.prompts) == 1


def test_the_router_compile_decision_reaches_the_single_agent(tmp_path, monkeypatch):
    comp = R.Call("compile_table", {"subject": "audiences Star Academy 2026", "rows": "episode"})
    routed_as_live(monkeypatch, needs_web=True, modules=[comp])
    agent, llm = make(tmp_path, ["Je cherche."])
    agent.run("fais pour tous les episodes", history=BC.history("star_offer"), lang="fr")
    turn = json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "[Tableau à compiler — audiences Star Academy 2026]" in turn and "non trouvé" in turn


# ---------------------------------------------------------------- the team: the table compiled from the pages

ROWS_1 = [  # the extractor of page 1: two good rows, one figure invented, one quote paraphrased
    {"key": "Prime 1", "date": "17 octobre 2026", "values": ["4,1 millions", "21,3 %"], "source": 1,
     "quote": "Le premier prime de la Star Academy 2026, diffusé le samedi 17 octobre 2026, a réuni 4,1 millions de "
     "téléspectateurs, soit 21,3 % de part d'audience"},
    {"key": "Prime 2", "date": "24 octobre 2026", "values": ["3,8 millions", "19,9 %"], "source": 1,  # 19,9: invented
     "quote": "Le deuxième prime de la Star Academy 2026, diffusé le samedi 24 octobre 2026, a réuni 3,8 millions de "
     "téléspectateurs"},
    {"key": "Prime 4", "date": "", "values": ["4,5 millions", ""], "source": 1,  # a quote no page holds: dropped
     "quote": "Le quatrième prime a réuni 4,5 millions de téléspectateurs, un record"},
]  # fmt: skip
ROWS_2 = [
    {"key": "Prime 3", "date": "31 octobre 2026", "values": ["3,9 millions", "20,1 %"], "source": 2,
     "quote": "Le troisième prime de la Star Academy 2026, le samedi 31 octobre 2026, a attiré 3,9 millions de "
     "téléspectateurs, soit 20,1 % de part d'audience"},
    {"key": "Prime 1", "date": "", "values": ["", "21,3 %"], "source": 2,  # a duplicate key: merged, not repeated
     "quote": "Le troisième prime de la Star Academy 2026, le samedi 31 octobre 2026, a attiré 3,9 millions"},
]  # fmt: skip
TOTAL = {"count": 12, "source": 1, "quote": "Cette saison de la Star Academy compte 12 primes au total"}


def respond(tools, user, deadline):
    from test_crew import call as ccall

    if tools == ["plan_search"]:
        return ccall("plan_search", topic="audiences Star Academy 2026", sub_questions=[
            {"question": "Audiences des primes d'octobre", "query": "audiences Star Academy 2026 primes octobre"},
            {"question": "Audience du troisième prime", "query": "audience Star Academy 2026 troisième prime"},
            {"question": "Nombre de primes de la saison", "query": "Star Academy 2026 nombre de primes"}])  # fmt: skip
    if tools == ["record_rows"]:
        if "[1] " in user:
            return ccall("record_rows", columns=["Téléspectateurs", "Part d'audience"], rows=ROWS_1, total=TOTAL)
        if "[2] " in user:
            return ccall("record_rows", columns=["Téléspectateurs", "Part d'audience"], rows=ROWS_2)
        return ccall("record_rows", rows=[])
    return "Réponse simple."


def compile_run(tmp_path, events=None):
    from test_crew import Script
    from test_crew import Tok as CTok

    from birds.harness.agent import Hooks

    hooks = Hooks(on_agent=(events.append if events is not None else None), on_token=lambda t: None)
    a = Agent(Script(respond), CTok(), Config(workspace=tmp_path, audit_file=None), search=SEARCH, http=web(),
              hooks=hooks)  # fmt: skip
    d = Decision("compile_table", ct.REASON["fr"], "auto", False, None,
                 {"subject": "audiences de la Star Academy 2026", "rows": "episode"})  # fmt: skip
    words = "fais pour tous les episodes"
    return team(a, d, lang="fr").run(words, words, history=BC.history("star_repeat"))


def test_the_team_compiles_the_table_from_the_pages(tmp_path):
    events = []
    run = compile_run(tmp_path, events)
    a = run.answer
    assert run.stop_reason == "answer"
    assert "| Épisode | Date | Téléspectateurs | Part d'audience | Source |" in a
    assert "| Prime 1 | 17 octobre 2026 | 4,1 millions | 21,3 % | [1] |" in a
    assert "| Prime 2 | 24 octobre 2026 | 3,8 millions | non trouvé | [1] |" in a  # 19,9 %: not in its quote
    assert "| Prime 3 | 31 octobre 2026 | 3,9 millions | 20,1 % | [2] |" in a
    assert "Prime 4" not in a and "19,9" not in a and a.count("| Prime 1 |") == 1
    assert "**3 épisodes trouvés sur 12 au total** [1]" in a
    assert "### Sources" in a and "### Ce que Bird a fait" in a
    assert "10/10/2026" not in a and "Ce que je vous demande" not in a  # never the example row
    types_ = [w["type"] for w in run.widgets]
    assert types_ == ["research", "matrix"]
    table = run.widgets[1]
    assert table["columns"][-1] == "Source" and table["origin"] == "sources" and len(table["rows"]) == 3
    assert [c["label"] for c in run.chips] == ["Complète les cases manquantes", "Trace la courbe", "Exporte en tableur"]
    assert [s.tool for s in run.steps].count("web_search") == 3 and "read_page" in [s.tool for s in run.steps]
    boards = [e for e in events if e.get("type") == "agent_research"]
    assert boards and boards[-1]["phase"] == "done"
    assert [e for e in events if e.get("type") == "agent_done"][-1]["recipe"] == "compile_table"


def test_rows_are_checked_in_code():
    pages = {1: {"text": "Le premier prime a réuni 4,1 millions de téléspectateurs le 17 octobre 2026."}}
    got, stats = ct.check_rows([
        {"key": "Prime 1", "values": ["4,1 millions", "22 %"], "source": 1,
         "quote": "Le premier prime a réuni 4,1 millions de téléspectateurs"},
        {"key": "Prime 7", "values": ["4,1 millions"], "source": 1,  # 7 is in no page: not a row
         "quote": "Le premier prime a réuni 4,1 millions de téléspectateurs"},
        {"key": "Prime 1", "values": ["5 millions"], "source": 1, "quote": "Le premier prime a réuni 4,1 millions"},
    ], pages)  # fmt: skip
    assert [r["values"] for r in got] == [["4,1 millions", ""]]
    assert stats == {"seen": 3, "no_quote": 1, "blanked": 2, "empty": 1}
    assert ct.check_total({"count": 13, "source": 1, "quote": "Le premier prime a réuni 4,1 millions"}, pages) is None


def test_the_count_line_says_what_was_not_found():
    assert ct.count_line(3, None, "episode", "fr") == "**3 épisodes trouvés** ; nombre total non trouvé dans les sources"
    assert ct.count_line(1, {"count": 12, "n": 2}, "episode", "fr") == "**1 épisode trouvé sur 12 au total** [2]"
    assert ct.count_line(2, None, "date", "en") == "**2 dates found**; total count not found in the sources"


def test_the_web_app_starts_the_team_only_after_a_search(monkeypatch):
    from birds.web import crew_web

    req = types.SimpleNamespace(agent="auto")
    agent = types.SimpleNamespace()
    monkeypatch.setattr(R, "plan_turn", lambda *a, **k: R.Plan(None))  # router unavailable: the parsers' hint
    d = crew_web.compile_decision(agent, req, "fais pour tous les episodes", 0, 0, "fr", history=BC.history("star_offer"))
    assert d.recipe == "compile_table" and d.signals["subject"] == "audiences de la Star Academy 2026"
    assert crew_web.compile_decision(agent, req, "fais pour toutes les lignes", 0, 0, "fr",
                                     history=BC.history("csv")) is None  # fmt: skip
    # the model saw the conversation and chose no table: no team
    monkeypatch.setattr(R, "plan_turn", lambda *a, **k: R.Plan(R.Decision(source="model")))
    assert crew_web.compile_decision(agent, req, "tous les episodes", 0, 0, "fr", history=BC.history("star")) is None
    assert crew_web.compile_decision(agent, types.SimpleNamespace(agent="off"), "tous les episodes", 0, 0, "fr",
                                     history=BC.history("star")) is None  # fmt: skip


def test_the_demo_compiles_the_table_after_a_sourced_answer():
    """The demo flow of the capture (scripts/compile_ui_smoke.js): a sourced answer on a fictional programme, then
    « fais pour tous les episodes » runs the real Compile team on two fictional pages: table with a Source column, the
    figure in no page blanked (« non trouvé »), the count against the source's total, the matrix card."""
    from fastapi.testclient import TestClient

    from birds.web.backends import DemoBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    def answer(c, msgs):
        r = c.post("/api/chat", headers={"X-Bird-Mode": "demo"}, json={"messages": msgs, "lang": "fr"})
        evs = [json.loads(ln[5:]) for ln in r.text.splitlines() if ln.startswith("data:") and ln[5:].strip()[:1] == "{"]
        return next((e for e in reversed(evs) if e.get("type") == "answer"), {}), evs

    with TestClient(create_app(Settings(rate_limit=0), demo=DemoBackend(delay=0))) as c:
        msgs = [{"role": "user", "content": "Quelles sont les audiences de La Grande Académie ?"}]
        first, _ = answer(c, msgs)
        assert "[1]" in first["content"] and "Grande Académie" in first["content"]
        msgs += [{"role": "assistant", "content": first["content"]},
                 {"role": "user", "content": "fais pour tous les episodes"}]  # fmt: skip
        got, evs = answer(c, msgs)
    text = got["content"]
    assert "| Prime 1 | 10 octobre 2026 | 4,1 millions | 21,3 % | [1] |" in text, text
    assert "| Prime 2 | 17 octobre 2026 | 3,8 millions | non trouvé | [1] |" in text  # 20,1 % is in no page
    assert "**4 épisodes trouvés sur 12 au total** [1]" in text and "Ce que je vous demande" not in text
    assert [w.get("type") for w in got.get("widgets") or []][-1] == "matrix"
    assert {"agent_start", "agent_research", "agent_done"} <= {e.get("type") for e in evs}  # the live board


def test_the_v4_examples_hold_the_harness_checks():
    """birds/synth/compile_v4.py: every taught row passes check_rows on its own page; the pairs reject the real
    template answer and its repeat; a « si vous me donnez » answer on a public subject is down-weighted."""
    from birds.synth import compile_v4 as V

    traj, prefs = V.build()
    assert len(traj) >= 6 and len(prefs) >= 8
    for r in traj:
        msgs = r["messages"]
        page = next(m["content"] for m in msgs if m["role"] == "tool" and m["tool_call_id"] == "c2")
        rec = next(m["tool_calls"][0]["function"]["arguments"] for m in msgs
                   if m.get("tool_calls") and m["tool_calls"][0]["function"]["name"] == "record_rows")  # fmt: skip
        kept, _stats = ct.check_rows(rec["rows"], {1: {"text": page}})
        assert len(kept) == len(rec["rows"]), r["id"]
        assert "| Source |" in msgs[-1]["content"] and ("Ce que Bird a fait" in msgs[-1]["content"]
                                                        or "What Bird did" in msgs[-1]["content"])  # fmt: skip
        json.dumps(r, ensure_ascii=False)
    assert {p["failure"] for p in prefs} == {"asks_public_data", "repeat"}
    assert all(p["rejected"][0]["content"] == BC.TEMPLATE for p in prefs)
    assert V.downweight({"messages": [{"role": "user", "content": "audiences de la Star Academy"},
                                      {"role": "assistant", "content": "… si vous me donnez les dates."}]}) == 0.2
    assert V.downweight({"messages": [{"role": "user", "content": "mes ventes de mars"},
                                      {"role": "assistant", "content": "… si vous me donnez les chiffres."}]}) == 1.0


# ---------------------------------------------------------------- review 04/12/2026: the hints stay hints

REVIEW_NO = [q for k, q in BC.COMPILE_NO if k == "star"]


@pytest.mark.parametrize("q", REVIEW_NO)
def test_a_rewording_or_the_users_own_matter_after_a_search_compiles_nothing(q):
    d = R.regex_decision(q, history=BC.history("star"))
    assert d.get("compile_table") is None and not turnchecks.compile_ask(q, BC.history("star"))


@pytest.mark.parametrize("q", ["fais un tableau de mes ventes par mois", "fais un tableau de nos dépenses par mois"])
def test_the_users_own_data_after_a_search_is_never_searched(tmp_path, monkeypatch, q):
    """The router said no web: no « recherche web » item, no compile note, no reminder, no search of « mes ventes »."""
    routed_as_live(monkeypatch)
    ask = "Envoyez-moi vos chiffres de ventes et je fais le tableau."
    agent, llm = make(tmp_path, [ask, "x"])
    run = agent.run(q, history=BC.history("star"), lang="fr")
    turn = json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "recherche web" not in turn and "Tableau à compiler" not in turn
    assert run.answer == ask and run.gather_guard == "" and len(llm.prompts) == 1 and not run.steps


def test_the_router_off_still_forces_the_search_on_a_set_of_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "plan_turn", lambda *a, **k: R.Plan(None))
    agent, llm = make(tmp_path, ["Je cherche."])
    agent.run("fais pour tous les episodes", history=BC.history("star"), lang="fr")
    turn = json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "Tableau à compiler" in turn


def test_an_answer_the_user_asked_to_repeat_is_repeated(tmp_path, monkeypatch):
    routed_as_live(monkeypatch)
    h = [{"role": "user", "content": "donne-moi une recette de crêpes"}, {"role": "assistant", "content": BC.RECIPE}]
    agent, llm = make(tmp_path, [BC.RECIPE, BC.RECIPE])
    run = agent.run("tu peux me la répéter s'il te plaît ?", history=h, lang="fr")
    assert run.answer == BC.RECIPE and run.gather_guard == "" and len(llm.prompts) == 1
    agent, llm = make(tmp_path, [BC.GREETING, BC.GREETING])
    run = agent.run("bonjour", history=[{"role": "user", "content": "salut"},
                                        {"role": "assistant", "content": BC.GREETING}], lang="fr")  # fmt: skip
    assert run.answer == BC.GREETING and run.gather_guard == ""


def test_the_no_repeat_question_never_promises_a_search_without_the_web(tmp_path, monkeypatch):
    routed_as_live(monkeypatch)
    agent = Agent(FakeClient([BC.REFUSED, BC.REFUSED]), Tok(), Config(workspace=tmp_path, audit_file=None))
    agent.search = None  # no web this turn (web off, secure mode)
    run = agent.run("tous les episodes", history=BC.history("star_repeat"), lang="fr")
    assert run.gather_guard == "replaced" and "chercher" not in run.answer and not run.chips
    assert run.answer.startswith("Je ne vais pas vous renvoyer la même réponse")


def test_a_date_or_the_key_is_never_a_cells_value():
    q = ("Le deuxième prime, diffusé le samedi 24 octobre 2026, a réuni 3,8 millions de téléspectateurs, soit 14 % de "
         "part d'audience.")
    pages = {1: {"text": "Audiences. " + q}}
    got, stats = ct.check_rows([
        {"key": "Prime 2", "values": ["24", "2026"], "source": 1, "quote": q},  # the day and the year: no values
        {"key": "Prime 24", "values": ["3,8", "14"], "source": 1, "quote": q},  # an episode keyed on the date
        {"key": "Prime 2", "date": "24 octobre 2026", "values": ["3,8 millions", "14 %"], "source": 1, "quote": q},
    ], pages)  # fmt: skip
    assert [(r["key"], r["values"], r["date"]) for r in got] == [("Prime 2", ["3,8 millions", "14 %"],
                                                                  "24 octobre 2026")]
    assert stats == {"seen": 3, "no_quote": 1, "blanked": 2, "empty": 1}
    q3 = "Le prime 3 a réuni 3,9 millions de téléspectateurs le 31 octobre 2026."
    got, _ = ct.check_rows([{"key": "Prime 3", "values": ["3", "3,9 millions"], "source": 1, "quote": q3},
                            {"key": "31 octobre 2026", "values": ["3,9 millions"], "source": 1, "quote": q3}],
                           {1: {"text": q3}})  # fmt: skip
    assert [r["values"] for r in got] == [["", "3,9 millions"], ["3,9 millions", ""]]


def test_the_count_line_never_says_aired():
    assert "diffus" not in ct.count_line(3, {"count": 12, "n": 1}, "episode", "fr")
    assert ct.count_line(3, {"count": 12, "n": 1}, "episode", "en") == "**3 episodes found out of 12 in all** [1]"


def test_the_routers_subject_line_speaks_english_in_english():
    line = R.subject_line(BC.history("series_en"), "en")
    assert "searches: " in line and "recherches" not in line


def test_the_v4_router_negatives_compile_nothing_after_a_search():
    """birds/synth/compile_v4.router_negatives: after a sourced answer, a rewording or the user's own matter routes to
    no module and no web; the parsers' compile hint never fires on them, and the phrasings stay apart from the bench."""
    from birds.synth import compile_v4 as V

    recs = V.router_negatives()
    assert len(recs) >= len(V.AFTER_SEARCH_NO) and {r["lang"] for r in recs} == {"fr", "en"}
    assert all(json.loads(r["messages"][-1]["content"]) == {"modules": [], "agent": "off", "needs_web": False}
               for r in recs)  # fmt: skip
    bench = {q for _k, q in BC.COMPILE_NO}
    for i, (lang, text) in enumerate(V.AFTER_SEARCH_NO):
        h = V._searched(V.SUBJECTS[i % len(V.SUBJECTS)], lang)
        assert text not in bench and turnchecks.searched_before(h) and not turnchecks.compile_ask(text, h)
        assert R.regex_decision(text, history=h, lang=lang).get("compile_table") is None
