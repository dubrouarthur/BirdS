"""Fresh site requests must write, test and resume in the same project."""

import base64
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from birds.canvas import acceptance, codekit, intents
from birds.envs import public_web
from birds.harness import models, runner
from birds.web import atelier_sources, canvas_web, codegit_web
from tests.test_code_path import result, script_accept, store  # noqa: F401
from tests.test_project_runner import HEALTH
from tests.test_web import harness_app, post_chat
from tests.test_work_loop import RCfg, call, fake_runner  # noqa: F401
from tests.test_work_new_project import checked, script_checks

ASK = ("Val de Loire — Crée un mini-site élégant en un seul fichier HTML sur Chambord, Amboise et Blois. "
       "Cartes illustrées avec des silhouettes SVG simples, recherche et bouton Tout afficher. "
       "Sans réseau ni recherche externe. Vérifie le résultat dans le navigateur, filtre Blois "
       "puis réinitialise. Reste concis.")
RETRY = ("Crée un mini-site sur le Val de Loire en reprenant ma demande de Chambord, Amboise et Blois. "
         "En un seul index.html complet avec CSS et JS intégrés. Sans réseau ni recherche externe. "
         "Vérifie le filtre Blois puis Tout afficher dans le navigateur. Livre le site fonctionnel. Maximum 100 lignes.")
HTML = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Val de Loire</title>
<style>body{font:18px system-ui;color:#234}ul{padding:1em}</style></head>
<body><h1>Val de Loire</h1><label>Recherche <input id="q"></label><button>Tout afficher</button>
<ul><li>Amboise</li><li>Blois</li><li>Chambord</li></ul>
<script>
const q=document.querySelector('#q');
q.oninput=()=>document.querySelectorAll('li').forEach(li=>li.hidden=!li.textContent.includes(q.value));
document.querySelector('button').onclick=()=>{q.value='';q.oninput()};
</script></body></html>"""
CHECKS = [{"name": "Filtrer", "steps": [{"do": "type", "target": "#q", "text": "Blois"}],
           "expect": {"text": "Blois", "gone": "Chambord"}},
          {"name": "Réinitialiser", "steps": [{"do": "type", "target": "#q", "text": "Blois"},
                                              {"do": "click", "target": "Tout afficher"}],
           "expect": {"text": "Chambord"}}]


@pytest.mark.parametrize("text", [
    ASK, "Crée un mini-site sur les châteaux de la Loire", "Please build a small website for my café",
    "Atlas: Make a responsive web page. No web access.", "Peux-tu me créer un site vitrine pour un garage ?",
    "Écris une page HTML en un fichier", "Build a single HTML file with inline CSS",
    "Build a responsive single-file website for a bookshop", "Développe un site en HTML",
])
def test_explicit_web_build(text):
    assert intents.new_web_page(text)


@pytest.mark.parametrize("text", [
    "Analyse ce mini-site et rédige un rapport", "Fais une présentation sur un site web",
    "Peux-tu analyser le site de la mairie ?", "Traduis : crée un mini-site pour nous",
    "Crée un mini-site et une présentation des résultats", "Build a website and a slide deck",
    "Crée un mini-site dans WordPress", "Propose un site pour des vacances", "Comment créer une page web ?",
    "Résume « Crée une page HTML »", "Build an HTML page in a Word document", "Corrige ce site web",
    "Analyse cette demande : Crée un site web pour Paris", "Analyze this prompt: Build a website",
])
def test_leave_other_requests_to_the_agent(text):
    assert not intents.new_web_page(text)


@pytest.mark.parametrize("text", [ASK, RETRY, "Sans\naucune recherche externe.", "Build a website offline."])
def test_offline_also_closes_private_project_readers_even_in_auto(text):
    request = SimpleNamespace(messages=[{"role": "user", "content": text}])
    assert not atelier_sources.unscoped_lookup(None, text)
    assert atelier_sources.web_access(request, {"web_search", "read_page"}, public_web.Policy("auto")) == ("", set())


@pytest.mark.parametrize("text", [ASK, RETRY])
@pytest.mark.usefixtures("fake_runner", "store")
def test_offline_site_uses_project_and_browser_without_a_canvas_or_general_chat_tools(monkeypatch, text):
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.setattr(runner, "health", lambda *_: HEALTH)
    monkeypatch.setattr(runner, "background_offered", lambda *a, **k: None)
    monkeypatch.setattr(codekit, "decide", lambda *a, **k: codekit.Picked(images=True, subject="Chambord"))
    monkeypatch.setattr(canvas_web, "loop_brief", lambda *a: pytest.fail("No photo or subject lookups offline"))
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(True, True, names=("Filtrer", "Réinitialiser"))])
    app, llm = harness_app([
        call("project_write", path="index.html", content=HTML, message="Crée le mini-site"),
        call("check_page", checks=CHECKS),
        "Le mini-site est prêt.",
    ], config={"agent_first": True, "work_loop": True, "free_code": True,
               "runner_url": RCfg.runner_url, "runner_token": RCfg.runner_token})
    llm.model_spec = models.BIRD_35B
    request = {"messages": []}
    if text == RETRY:
        stale = "<html><title>Supprimé</title>"
        request["messages"] = [{"role": "user", "content": ASK},
                               {"role": "assistant", "content": "Le fichier chateaux_loire.html a été supprimé."}]
        request["made"] = [{"name": "chateaux_loire.html", "content": base64.b64encode(stale.encode()).decode(),
                            "turn": 1}]
        request["attachments"] = [{"name": "chateaux_loire.html", "content": stale, "fresh": False}]
    request["messages"].append({"role": "user", "content": text})
    with TestClient(app) as client:
        events = post_chat(client, request)
    assert len(seen) == 1 and played == [acceptance.clean(CHECKS)]
    for prompt in llm.prompts:
        tools = set(json.loads(prompt)["tools"])
        assert {"project_write", "check_page"} <= tools
        assert not tools.intersection({"lookup_entity", "get_statistics", "web_search", "read_page",
                                       "write_file", "create_in_canvas"})
    assert text in llm.prompts[0]
    answer = next(e for e in events if e["type"] == "answer")
    project = next(e for e in events if e["type"] == "project")
    assert project["head"] == codegit_web.STORE.open(project["id"]).ref()
    assert [f["name"] for f in seen[0]["code"]["files"]] == ["index.html"]
    assert seen[0]["code"]["files"][0]["text"].strip() == HTML
    assert answer["plan"]["done"] == 2 and not answer["plan"]["partial"]
