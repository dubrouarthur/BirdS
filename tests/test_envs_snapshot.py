"""The snapshot's blocks (birds/envs/snapshot.py): the runner's statement reduced to words, the project's changes
from its git store, etags, and nothing about the infrastructure in any payload."""

from __future__ import annotations

import json

from birds.canvas import gitrepo
from birds.envs import model, route, snapshot

HEALTH = {"ok": True, "version": 10, "network": "isolated", "user": "sandbox", "sessions": "separated",
          "ready": True, "stream": True, "browser": True, "background": {"max_s": 7200, "per_session": 3}}  # fmt: skip


class Cfg:
    runner_url = "https://bird-runner-production-1a2b.up.railway.app"
    runner_token = "tok-very-secret"


def test_the_runners_statement_becomes_words():
    f = snapshot.facts_of(HEALTH)
    assert f == {"state": "ready", "tools": ["python", "commands", "background", "browser"], "network": "none"}
    assert snapshot.facts_of({**HEALTH, "network": "open"})["network"] == "open"
    assert snapshot.facts_of({"ok": True, "version": 4})["tools"] == ["python"]
    assert snapshot.facts_of({**HEALTH, "ready": False})["state"] == "unavailable"
    assert snapshot.facts_of(None)["state"] == "unavailable"


def test_capability_discovery_is_cached_and_honest_without_a_runner():
    snapshot._FACTS.clear()
    calls = []

    def health(cfg, client=None):
        calls.append(cfg.runner_url)
        return HEALTH if len(calls) != 2 else None

    t = route.runner_for(Cfg)
    assert snapshot.runner_facts(t, health=health, now=0.0)["state"] == "ready"
    assert snapshot.runner_facts(t, health=health, now=30.0)["state"] == "ready" and len(calls) == 1
    assert snapshot.runner_facts(t, health=health, now=61.0)["state"] == "unavailable" and len(calls) == 2
    assert snapshot.runner_facts(t, health=health, now=70.0)["state"] == "unavailable" and len(calls) == 2
    assert snapshot.runner_facts(t, health=health, now=77.0)["state"] == "ready" and len(calls) == 3  # asked again sooner

    class Bare:
        runner_url = runner_token = None

    assert snapshot.runner_facts(route.runner_for(Bare), health=health)["state"] == "not_configured" and len(calls) == 3
    assert snapshot.runner_facts(route.runner_for(Cfg, model.BUILTINS["secure"]), health=health)["state"] == "none"


def repo_with(tmp_path, n=3):
    repo = gitrepo.Repo.init(tmp_path / "r")
    shas = []
    files = {"index.html": b"<h1>Bonjour</h1>\n"}
    for i in range(n):
        files = {**files, f"page{i}.html": f"<p>{i}</p>\n<p>fin</p>\n".encode()}
        if i:
            files["index.html"] = b"<h1>Bonjour</h1>\n" + b"<p>ligne</p>\n" * i
        shas.append(repo.commit(files, f"Version {i + 1}")[0])
    return repo, shas


def test_changes_of_a_project_not_linked_to_github(tmp_path):
    repo, shas = repo_with(tmp_path)
    block, ahead = snapshot.changes_block({"name": "Site"}, repo)
    assert ahead is None and block["published"] is None and block["versions"] == 3 and block["head"] == shas[-1][:7]
    kinds = [u["kind"] for u in block["units"]]
    assert kinds == ["last", "project"]
    last = block["units"][0]
    assert (last["subject"], last["files"], last["add"], last["del"]) == ("Version 3", 2, 3, 0)
    assert block["units"][1]["versions"] == 3 and block["units"][1]["add"] == 6
    assert block["etag"] == snapshot.etag(block)


def test_changes_of_a_published_project(tmp_path):
    repo, shas = repo_with(tmp_path)
    gh = {"full_name": "ada/site", "branch": "main", "url": "https://github.com/ada/site/tree/main", "at": 1765400000}
    block, ahead = snapshot.changes_block({"github": {**gh, "head": shas[0]}}, repo)
    assert ahead == 2 and block["units"][0] == {"kind": "unpublished", "versions": 2, "add": 6, "del": 0, "files": 3}
    assert block["published"] == {"repo": "ada/site", "branch": "main", "url": gh["url"], "at": "2025-12-10T20:53:20Z",
                                  "in_sync": False}  # fmt: skip
    block, ahead = snapshot.changes_block({"github": {**gh, "head": shas[-1]}}, repo)
    assert ahead == 0 and block["published"]["in_sync"] and [u["kind"] for u in block["units"]] == ["last", "project"]
    # published from a history this store no longer holds: said as unknown, never a number made up
    block, ahead = snapshot.changes_block({"github": {**gh, "head": "f" * 40}}, repo)
    assert ahead is None and block["units"][0] == {"kind": "unpublished", "versions": None, "add": None, "del": None,
                                                   "files": None}  # fmt: skip
    # a link that is not GitHub's is never sent to the page
    block, _ = snapshot.changes_block({"github": {**gh, "url": "https://evil.example/x", "head": shas[0]}}, repo)
    assert block["published"]["url"] is None
    assert snapshot.changes_block({}, gitrepo.Repo.init(tmp_path / "empty")) == (None, None)
    assert snapshot.project_of({"name": "Site", "github": {**gh, "head": shas[0]}}, repo, shas[-1], 2) == {
        "name": "Site", "github": "ada/site", "branch": "main", "unpublished_versions": 2}  # fmt: skip


FORBIDDEN = ("railway", "up.railway.app", "tok-very-secret", "bird-runner", "https://bird", "vercel", "supabase",
             "us-east", "sandbox", "region", "memory", "vcpu", "gpu", "image")  # fmt: skip


def test_no_host_token_size_or_region_in_any_payload(tmp_path):
    repo, shas = repo_with(tmp_path)
    for env in model.BUILTINS.values():
        for reg in (None, type("R", (), {"target": lambda self, o, p: ("https://sbx-12ab.up.railway.app", "tok-very-secret")})()):
            target = route.runner_for(Cfg, env, owner="user:a", project_key="pk", workspaces=reg)
            facts = snapshot.facts_of(HEALTH)
            for lang in ("fr", "en"):
                changes, ahead = snapshot.changes_block({"name": "Site"}, repo)
                snap = snapshot.build({"environment": snapshot.environment_block(
                    env, target, facts, lang=lang, project=snapshot.project_of({"name": "Site"}, repo, shas[-1], ahead)),
                    "changes": changes}, now=1765400000)  # fmt: skip
                raw = json.dumps(snap, ensure_ascii=False).lower()
                for word in FORBIDDEN:
                    assert word not in raw, (env.id, word)


def test_a_fallback_is_said_and_closes_the_network():
    env = model.apply(model.BUILTINS["atelier"], {"network": {"level": "packages"}})
    target = route.runner_for(Cfg, env, owner="user:a", project_key="pk")
    block = snapshot.environment_block(env, target, snapshot.facts_of(HEALTH), lang="fr")
    assert (block["id"], block["asked"], block["fallback"]) == ("calcul", "atelier", "atelier_off")
    assert block["network"] == {"level": "none", "hosts": [], "declared": "none"} and block["name"] == "Calcul"
    assert block["place"] == "Ordinateur partagé, sans réseau"


def test_terminal_registries_require_an_existing_online_project_and_strict_health():
    from birds.web.atelier_turn import relay_gate, runner_issue

    snapshot._FACTS.clear()
    env = model.BUILTINS["atelier"]
    target = route.Target("atelier", "https://machine.invalid", "private", asked="atelier")
    project = {"name": "Site"}
    health = {**HEALTH, "bird_relay": relay_gate.VERSION, "packages": ["npm"]}

    def read(cfg, client):
        return health

    # A cached general health response must not certify the dedicated gate, even for the same URL.
    plain = snapshot.runner_facts(target, health=read, now=0)
    assert "registries" not in snapshot.environment_block(env, target, plain, project=project)["network"]
    facts = snapshot.runner_facts(target, health=read, now=0, atelier_check=runner_issue)
    block = snapshot.environment_block(env, target, facts, project=project)
    assert block["network"]["registries"] == ["npm"] and block["network"]["level"] == "none"
    assert "registries" not in snapshot.environment_block(env, target, facts)["network"]
    assert "registries" not in snapshot.environment_block(env, target, facts, mode="local", project=project)["network"]
    for fallback in (route.runner_for(Cfg), route.runner_for(Cfg, env), route.runner_for(Cfg, model.BUILTINS["secure"])):
        assert "registries" not in snapshot.environment_block(env, fallback, facts, project=project)["network"]

    # The cache expires and a different set of verified registries changes the Session etag.
    for i, raw in enumerate((["pypi"], [], "npm", {"npm": True}, None, ["private"]), 1):
        health["packages"] = raw
        fresh = snapshot.runner_facts(target, health=read, now=i * 61, atelier_check=runner_issue)
        changed = snapshot.environment_block(env, target, fresh, project=project)
        assert changed["etag"] != block["etag"]
        if raw == ["pypi"]:
            assert changed["network"]["registries"] == ["pypi"]
        else:
            assert "registries" not in changed["network"]


def test_blocks_the_page_already_holds_come_back_as_same():
    env = model.BUILTINS["calcul"]
    block = snapshot.environment_block(env, route.runner_for(Cfg), snapshot.facts_of(HEALTH))
    snap = snapshot.build({"environment": block, "changes": None}, now=1765400000)
    assert snap["v"] == 1 and snap["generated_at"] == "2025-12-10T20:53:20Z" and "changes" not in snap
    again = snapshot.build({"environment": block}, have={"environment": block["etag"]})
    assert again["environment"] == {"etag": block["etag"], "same": True}
    assert snapshot.build({"environment": block}, have={"environment": "autre"})["environment"] is block


def test_shared_health_cache_cannot_certify_a_private_machine():
    from birds.web.atelier_turn import runner_issue

    snapshot._FACTS.clear()
    target = route.runner_for(Cfg)

    def health(cfg, client):
        return {**HEALTH, "version": "bad"}

    assert snapshot.runner_facts(target, health=health)["state"] == "ready"
    strict = snapshot.runner_facts(target, health=health, atelier_check=runner_issue)
    assert strict["state"] == "unavailable" and strict["issue"] == "relay_version" and not strict["tools"]
    assert snapshot.runner_facts(target, health=health)["state"] == "ready"


def test_recycled_vm_address_requires_new_health_attestation():
    from birds.web.atelier_turn import runner_issue
    from birds.workshop import relay_gate

    snapshot._FACTS.clear()
    calls = []

    def health(cfg, client):
        calls.append(cfg.runner_token)
        return {**HEALTH, "bird_relay": 0 if cfg.runner_token == "new-machine" else relay_gate.VERSION}

    def read(token):
        target = route.Target("atelier", "https://machine.invalid", token)
        return snapshot.runner_facts(target, now=100, health=health, atelier_check=runner_issue)

    assert read("old-machine")["state"] == "ready"
    assert read("old-machine")["state"] == "ready"
    assert read("new-machine")["state"] == "unavailable"
    assert calls == ["old-machine", "new-machine"]
    assert all(token not in repr(snapshot._FACTS) for token in calls)
