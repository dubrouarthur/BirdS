"""« Espace de projets plein » (birds/web/project_space.py, docs/CODE_PROJECTS.md « Espace plein »): before a new code
request of a signed-in account is built in a NEW project, the harness reads the account's usage once; a full space is
said by the harness itself (no model call, no project made) with the « projectspace » card and one relaunch chip.
Unknown never blocks (disk store, an RPC down, a visitor, an attached repository); a refusal that only shows at
creation keeps the page written at once and gets the same card for an account, a first version refused for its bytes
gets the check's own answer, card and chip; a task list is taken down, never closed as « Partiellement fait ». The
store is Bird's Supabase faked in memory (tests/test_codegit_store.py), the model is scripted: no network."""

from __future__ import annotations

import json

import pytest

from birds.canvas import turn
from birds.harness.agent import Run
from birds.web import canvas_web, canvas_work, codegit_web, project_space, widgets
from birds.web.codegit_store import RemoteError
from tests.test_codegit_store import ALICE, OWNER, SECRET, FakeSupabase, instance, make
from tests.test_work_new_project import Ctx, Req, agent_for, plan

ACCOUNT = "user:" + ALICE
ASK = "Crée un site pour ma boulangerie à Nantes"
MB = 1_000_000


def account(repo=None, owner=ACCOUNT, ask=ASK):
    req = Req(repo)
    req.code_owner = lambda: owner
    req.messages = [{"role": "user", "content": ask}]
    return req


def remote(tmp_path, monkeypatch, **kw):
    db = FakeSupabase()
    store = instance(db, tmp_path, **kw)
    monkeypatch.setattr(codegit_web, "STORE", store)
    monkeypatch.setenv("BIRD_WORK_LOOP", "1")
    return db, store


def new_turn(agent, request, words=ASK, lang="fr"):
    return canvas_web.run_canvas(agent, plan(), request, Ctx(), user_sent=words, words=words, system=None,
                                 history=[], lang=lang, mode="server")  # fmt: skip


def went_on(monkeypatch):
    """The turn went on as before: the kit is chosen and the loop asked for its project (both recorded)."""
    seen = []
    monkeypatch.setattr(canvas_web, "pick_kit", lambda *a, **k: seen.append("kit") or {"template": "none"})

    def run_new(agent, p, request, ctx, **kw):
        seen.append("run_new")
        return Run(lang="fr", answer="Projet créé.", stop_reason="answer")

    monkeypatch.setattr(canvas_work, "run_new", run_new)
    return seen


# ------------------------------------------------------------------ the rules, the numbers, the words


class Usage:
    def __init__(self, got):
        self.got = got

    def usage(self, owner):
        if isinstance(self.got, Exception):
            raise self.got
        return self.got


GOOD = {"projects": 500, "bytes": 12 * MB, "max_projects": 500, "max_bytes": 200 * MB}


@pytest.mark.parametrize("store, owner", [
    (object(), ACCOUNT),  # a store without per-account quotas
    (Usage(None), ACCOUNT),  # on disk: codegit_web.Store.usage
    (Usage(RuntimeError("down")), ACCOUNT),
    (Usage([1, 2]), ACCOUNT),
    (Usage({**GOOD, "projects": "500"}), ACCOUNT),
    (Usage({**GOOD, "bytes": -1}), ACCOUNT),
    (Usage({**GOOD, "max_bytes": None}), ACCOUNT),
    (Usage({**GOOD, "max_projects": True}), ACCOUNT),
    (Usage(GOOD), ""),
])
def test_an_unknown_usage_is_none_and_never_full(store, owner):
    assert project_space.read(store, owner) is None
    assert project_space.full(None) == ""


def test_full_by_count_by_bytes_with_a_reserve_for_a_first_version():
    assert project_space.read(Usage({**GOOD, "extra": 1}), ACCOUNT) == GOOD
    assert project_space.full(GOOD) == "projects"
    room = {**GOOD, "projects": 499}
    assert project_space.full(room) == ""
    assert project_space.full({**room, "bytes": 198 * MB}) == ""  # exactly the reserve left: a first version fits
    assert project_space.full({**room, "bytes": 198 * MB + 1}) == "bytes"
    assert project_space.full({**room, "bytes": 250 * MB}) == "bytes"
    # a small quota (BIRD_CODE_QUOTA_MB=1) keeps a tenth for the first version, never the whole quota
    small = {"projects": 0, "bytes": 0, "max_projects": 5, "max_bytes": MB}
    assert project_space.reserve(small) == 100_000 and project_space.full(small) == ""
    assert project_space.full({**small, "bytes": 900_001}) == "bytes"
    assert project_space.RESERVE_BYTES == 2_000_000


def test_sizes_are_written_as_the_page_writes_them():
    # core.js fmtBytes: decimal units, one decimal at most, French spaces and commas (checked against Intl)
    cases = {0: ("0 ko", "0 kB"), 999: ("999 octets", "999 bytes"), 1050: ("1,1 ko", "1.1 kB"),
             999_999: ("1\u202f000 ko", "1,000 kB"), 1_150_000: ("1,2 Mo", "1.2 MB"),
             198_500_000: ("198,5 Mo", "198.5 MB"), 200 * MB: ("200 Mo", "200 MB"),
             1_234_567_890: ("1\u202f234,6 Mo", "1,234.6 MB")}  # fmt: skip
    for n, (fr, en) in cases.items():
        assert (project_space.size(n, "fr"), project_space.size(n, "en")) == (fr, en), n


def test_the_answer_says_what_is_full_and_what_to_do_in_both_languages():
    fr = project_space.answer(GOOD, "projects", "fr")
    assert fr == ("Votre espace de projets est plein (500 projets sur 500). Supprimez les projets dont vous n’avez "
                  "plus besoin dans « Gérer mes dépôts Bird » (exportez-les d’abord pour en garder une copie), puis "
                  "relancez la demande.")  # fmt: skip
    en = project_space.answer(GOOD, "projects", "en")
    assert en == ("Your project space is full (500 of 500 projects). Delete the projects you no longer need in "
                  "“Manage Bird repositories” (export them first to keep a copy), then send the request again.")
    heavy = {**GOOD, "projects": 37, "bytes": 198_500_000}
    assert "(198,5 Mo utilisés sur 200 Mo) : il ne reste plus la place d’un nouveau projet." in \
        project_space.answer(heavy, "bytes", "fr")  # fmt: skip
    assert "(198.5 MB of 200 MB used): there is no room left for a new project." in \
        project_space.answer(heavy, "bytes", "en")  # fmt: skip
    one = {"projects": 1, "bytes": 0, "max_projects": 1, "max_bytes": MB}
    assert "(1 projet sur 1)" in project_space.answer(one, "projects", "fr")
    assert "(1 of 1 project)" in project_space.answer(one, "projects", "en")
    assert "(1\u202f200 projets sur 1\u202f200)" in project_space.answer(
        {**GOOD, "projects": 1200, "max_projects": 1200}, "projects", "fr")


def test_the_card_holds_the_store_numbers_only():
    card = project_space.card(GOOD, "projects", "fr")
    assert card == {"type": "projectspace", "v": 1, "lang": "fr", "projects": 500, "max_projects": 500,
                    "bytes": 12 * MB, "max_bytes": 200 * MB, "full": "projects"}  # fmt: skip
    assert project_space.card(GOOD, "bytes", "de")["lang"] == "fr"
    assert "projectspace" in widgets.HARNESS_CARDS
    kept = widgets.build_widgets([], "", "fr", None, b"x", extra=[card])
    assert kept == [card] and len(json.dumps(card)) < widgets.MAX_WIDGET_BYTES
    # its own ask (the relaunch chip): a copy, kept as it is through the widgets
    chip = project_space.relaunch(ASK, "fr")
    asked = project_space.card(GOOD, "projects", "fr", asks=[chip])
    assert asked == {**card, "asks": [chip]} and asked["asks"][0] is not chip
    assert widgets.build_widgets([], "", "fr", None, b"x", extra=[asked]) == [asked]
    # the room a new project needs, from which the page says after a deletion whether a new project fits
    # (projectspace.js freedNote); left out when unknown, never a guess
    needed = project_space.card(GOOD, "projects", "fr", need=project_space.reserve(GOOD))
    assert needed == {**card, "need": 2 * MB}
    assert widgets.build_widgets([], "", "fr", None, b"x", extra=[needed]) == [needed]
    for unknown in (None, -1, True, "2000000", 2.5):
        assert "need" not in project_space.card(GOOD, "projects", "fr", need=unknown)


def test_the_relaunch_chip_sends_the_request_whole_or_points_to_it():
    assert project_space.relaunch("  Crée un site\n pour ma   boulangerie ", "fr") == {
        "label": "Relancer la demande", "prompt": "Crée un site pour ma boulangerie"}
    assert project_space.relaunch(ASK, "en")["label"] == "Send the request again"
    long = "Crée un site " + "très détaillé " * 30
    assert project_space.relaunch(long, "fr")["prompt"] == canvas_web.RETRY_CHIP_FALLBACK["fr"]
    assert project_space.relaunch("", "en")["prompt"] == canvas_web.RETRY_CHIP_FALLBACK["en"]
    assert project_space.CHIP_FALLBACK == canvas_web.RETRY_CHIP_FALLBACK
    # the request in the person's own words, never the model's paraphrase (an agent's create_in_canvas brief)
    assert project_space.asked(account(ask=ASK), "Site vitrine de boulangerie, ton chaleureux", "fr") == ASK
    noted = account(ask=ASK + "\n\n[Fichier joint : menu.pdf] …")
    assert project_space.asked(noted, "x", "fr") == ASK
    assert project_space.asked(Req(), "les mots du tour", "fr") == "les mots du tour"


# ------------------------------------------------------------------ before the first model call


def test_full_by_count_answers_before_any_model_call_and_makes_nothing(tmp_path, monkeypatch, capsys):
    db, store = remote(tmp_path, monkeypatch, max_projects=1)
    make(store, owner=ACCOUNT)
    db.calls.clear()
    agent = agent_for(tmp_path, ["```html index.html\n<h1>Pain</h1>\n```"] * 4)
    run = new_turn(agent, account())
    assert agent.llm.prompts == []  # not the kit call, not the brief, not the loop, not a page
    assert db.calls == ["usage"] and len(db.rows) == 1  # read once, nothing created
    assert run.stop_reason == "answer" and run.harness_answer and run.lang == "fr"
    assert run.answer.startswith("Votre espace de projets est plein (1 projet sur 1).")
    assert "« Gérer mes dépôts Bird »" in run.answer and "relancez la demande" in run.answer
    usage = store.usage(ACCOUNT)
    chip = {"label": "Relancer la demande", "prompt": ASK}
    # the chip is the card's own ask too: the page draws a chip that resends its own request only from a card
    assert run.widgets == [{"type": "projectspace", "v": 1, "lang": "fr", "projects": 1, "max_projects": 1,
                            "bytes": usage["bytes"], "max_bytes": store.max_owner_bytes, "full": "projects",
                            "need": project_space.reserve(usage), "asks": [chip]}]  # fmt: skip
    assert run.chips == [chip]
    assert run.report == {"project_space": "projects"}
    assert getattr(run, "canvas", None) is None
    # only fixed labels in the log: no prompt, owner nor number
    logged = [json.loads(line) for line in capsys.readouterr().out.splitlines() if '"code_path"' in line]
    assert logged == [{"event": "code_path", "path": "answer", "stage": "precheck", "reason": "space_full"}]


def test_full_by_bytes_in_english(tmp_path, monkeypatch):
    db, store = remote(tmp_path, monkeypatch, max_projects=500, max_owner_bytes=200 * MB)
    token = make(store, owner=ACCOUNT)
    db.rows[store._dir(token).name]["size"] = 198_500_000  # a big project: 1.5 MB left, under the reserve
    agent = agent_for(tmp_path, [])
    run = new_turn(agent, account(ask="Build me a bakery website"), lang="en")
    assert agent.llm.prompts == [] and len(db.rows) == 1
    assert run.answer.startswith("Your project space is full (198.5 MB of 200 MB used): there is no room left")
    assert run.widgets[0]["full"] == "bytes" and run.widgets[0]["bytes"] == 198_500_000
    assert run.widgets[0]["lang"] == "en" and run.widgets[0]["need"] == 2 * MB  # 0.5 MB still to free
    assert run.chips == [{"label": "Send the request again", "prompt": "Build me a bakery website"}]


def test_room_left_the_path_is_unchanged(tmp_path, monkeypatch):
    db, store = remote(tmp_path, monkeypatch, max_projects=5)
    make(store, owner=ACCOUNT)
    db.calls.clear()
    seen = went_on(monkeypatch)
    run = new_turn(agent_for(tmp_path, []), account())
    assert seen == ["kit", "run_new"] and run.answer == "Projet créé."
    assert db.calls == ["usage"]  # read once, before the kit call


@pytest.mark.parametrize("case", ["visitor", "disk", "rpc_down", "attached", "no_loop"])
def test_unknown_or_not_new_never_blocks(tmp_path, monkeypatch, case):
    db, store = remote(tmp_path, monkeypatch, max_projects=1)
    mine = make(store, owner=OWNER if case == "visitor" else ACCOUNT)  # the space is full in every case
    request = account(owner=OWNER) if case == "visitor" else account()
    tried = []
    if case == "disk":
        monkeypatch.setattr(codegit_web, "STORE", codegit_web.Store(tmp_path / "disk", SECRET))
    if case == "rpc_down":
        call = store.remote.call

        def down(op, args):
            if op == "usage":
                tried.append(op)
                raise RemoteError("timeout")
            return call(op, args)

        monkeypatch.setattr(store.remote, "call", down)
    if case == "attached":
        request = account(repo={"id": mine})
    db.calls.clear()
    if case == "no_loop":
        # no new project in the loop (a small model): the page is written at once, the space is not even read
        monkeypatch.setenv("BIRD_WORK_LOOP", "0")

        class KitCall(Exception):
            pass

        monkeypatch.setattr(canvas_web, "pick_kit", lambda *a, **k: (_ for _ in ()).throw(KitCall()))
        with pytest.raises(KitCall):
            new_turn(agent_for(tmp_path, []), request)
        assert "usage" not in db.calls
        return
    seen = went_on(monkeypatch)
    run = new_turn(agent_for(tmp_path, []), request)
    assert seen == ["kit", "run_new"] and run.answer == "Projet créé."
    assert "usage" not in db.calls  # a visitor, an attached repository: not even read; on disk: no quota RPC
    assert tried == (["usage"] if case == "rpc_down" else [])  # asked once, failed: the turn goes on


# ------------------------------------------------------------------ a refusal that only shows later


def account_patch(owner=ACCOUNT):
    request = account(owner=owner)
    doc = {"kind": "code", "code": {"files": [{"name": "index.html", "text": "<h1>Carte</h1>"}]}}
    return request, turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base=doc, version=1)


@pytest.mark.parametrize("owner", [ACCOUNT, OWNER])
def test_a_refused_seed_still_edits_the_page_and_an_account_gets_the_card(tmp_path, monkeypatch, owner):
    db, store = remote(tmp_path, monkeypatch, max_projects=2)
    make(store, owner=owner)
    store.max_owner_bytes = store.usage(owner)["bytes"] + 1  # the page's first commit no longer fits
    request, p = account_patch(owner)

    def edited_at_once(agent, plan_, request_, ctx, **kw):
        # the real seed, refused as quota (canvas_work.run_work), then the page edited at once as before
        assert canvas_work.run_work(None, plan_, request_, ctx, user_sent="A", words="A", system=[], history=[],
                                    lang="fr") is None  # fmt: skip
        run = Run(lang="fr", answer="Le titre est changé.", stop_reason="answer")
        run.canvas = {"aid": plan_.aid, "version": 2}
        return run

    monkeypatch.setattr(canvas_web, "_run_canvas", edited_at_once)
    run = canvas_web.run_canvas(None, p, request, Ctx(), user_sent="A", words="A", system=None, history=[],
                                lang="fr", mode="server")  # fmt: skip
    assert p.storage_full and run.canvas == {"aid": p.aid, "version": 2}
    assert run.answer.startswith("Le titre est changé.\n\nL’espace de projets est plein. Aucun nouveau dépôt n’a été créé.")
    cards = [w for w in run.widgets if w.get("type") == "projectspace"]
    if owner == OWNER:  # a visitor: today's notice alone
        assert cards == [] and "Gérer mes dépôts Bird" not in run.answer
        return
    assert run.answer.endswith("Libérez de la place dans « Gérer mes dépôts Bird » pour enregistrer vos prochains "
                               "projets.")  # fmt: skip
    usage = store.usage(ACCOUNT)
    assert cards == [project_space.card(usage, "bytes", "fr", need=project_space.reserve(usage))]


def test_a_creation_refused_after_the_check_keeps_the_page_and_adds_the_card(tmp_path, monkeypatch):
    """A race: another tab made the last project between the check and the creation. The page is written at once in
    the canvas (as before), the answer says no repository was made, and the account sees its space."""
    from fastapi.testclient import TestClient

    from birds.harness import models
    from tests.test_canvas import _app, _chat
    from tests.test_pagecheck import _script, checked

    db, store = remote(tmp_path, monkeypatch, max_projects=1)
    real_new = store.new

    def race(name, source, owner=""):
        assert db.rpc("create", {"id": "e" * 40, "owner": owner, "max_projects": 1})["ok"]  # the other tab
        return real_new(name, source, owner=owner)

    monkeypatch.setattr(store, "new", race)
    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    _script(monkeypatch, [checked()])
    page = '<!doctype html><html lang="fr"><title>Jeu</title><h1>Jeu</h1></html>'
    app, llm = _app([f"```html index.html\n{page}\n```"])
    llm.model_spec = models.BIRD_35B
    with TestClient(app) as client:
        monkeypatch.setattr(codegit_web, "STORE", store)  # after create_app: register() sets its own
        monkeypatch.setattr(codegit_web, "WHO", lambda request: ACCOUNT)
        events = _chat(client, "crée un petit jeu en html")
    final = [e for e in events if e["type"] == "canvas"][-1]
    assert "<h1>Jeu</h1>" in final["doc"]["code"]["files"][0]["text"] and not final.get("project")
    answer = next(e for e in events if e["type"] == "answer")
    assert "Aucun nouveau dépôt n’a été créé" in answer["content"]
    assert "Libérez de la place dans « Gérer mes dépôts Bird »" in answer["content"]
    cards = [w for w in answer["widgets"] if w["type"] == "projectspace"]
    assert cards == [{"type": "projectspace", "v": 1, "lang": "fr", "projects": 1, "max_projects": 1, "bytes": 0,
                      "max_bytes": store.max_owner_bytes, "full": "projects",
                      "need": project_space.reserve(store.usage(ACCOUNT))}]  # fmt: skip
    assert len(db.rows) == 1  # only the other tab's project


@pytest.mark.parametrize("owner", [ACCOUNT, OWNER])
def test_a_first_version_past_the_margin_gets_the_check_s_answer_for_an_account(tmp_path, monkeypatch, capsys, owner):
    """The check saw room (870 kB used of 1 MB, a reserve of 100 kB: BIRD_CODE_QUOTA_MB=1), the new page's first
    version does not fit: nothing is saved, the reservation is released (canvas_work.run_new). A signed-in account gets
    the check's own answer, the card (its need: what that version weighed, larger than the reserve) and the relaunch
    chip, the model's task list taken down; a visitor keeps the store's message, as before."""
    import base64
    import os

    from tests.test_code_project_reservations import scripted
    from tests.test_work_new_project import call

    db, store = remote(tmp_path, monkeypatch, max_projects=5)
    make(store, files={"photo.bin": os.urandom(870_000)}, owner=owner)  # an older project
    store.max_owner_bytes = MB
    before = store.usage(owner)
    assert project_space.full(before) == ""  # the check sees room for a first version
    sizes = []
    rpc = store.remote.call

    def commit(op, args):
        if op in ("commit", "account_commit"):
            sizes.append(args["size"])  # what the store counts for this version
        return rpc(op, args)

    monkeypatch.setattr(store.remote, "call", commit)
    noise = base64.b64encode(os.urandom(140_000)).decode()  # about 187 000 characters, hardly compressible
    page = f'<!doctype html><html lang="fr"><title>Pain</title><body><h1>Pain</h1><p>{noise}</p></body></html>'
    todos = [{"text": "Écrire la page", "status": "in_progress"}, {"text": "Vérifier la page", "status": "pending"}]
    agent = scripted(tmp_path, [call("todo_write", todos=todos),
                                call("project_write", path="index.html", content=page, message="Création"),
                                "</think>Enregistré."])  # fmt: skip
    p = plan()
    monkeypatch.setattr(canvas_web, "pick_kit", lambda *a, **k: dict(p.kit))
    monkeypatch.setattr(canvas_web, "loop_brief", lambda *a, **k: None)
    ctx = Ctx()
    agent.hooks.on_plan = lambda shown: ctx.emit({"type": "plan", **shown})  # as backends.py wires it
    capsys.readouterr()
    run = canvas_web.run_canvas(agent, p, account(owner=owner), ctx, user_sent=ASK, words=ASK, system=None,
                                history=[], lang="fr", mode="server")  # fmt: skip
    after = store.usage(owner)
    assert after == before and len(db.rows) == 1  # nothing saved, the reservation released
    assert getattr(run, "canvas", None) is None and run.report["project_error"] == "quota" and not p.storage_full
    assert len(sizes) == 1 and sizes[0] > project_space.reserve(after)
    plans = [e for e in ctx.events if e.get("type") == "plan"]
    assert plans and plans[0]["source"] == "model" and plans[0]["items"][0]["label"] == "Écrire la page"
    logged = [json.loads(line) for line in capsys.readouterr().out.splitlines() if '"code_path"' in line]
    first = {"event": "code_path", "path": "answer", "stage": "first_version", "reason": "space_full"}
    if owner == OWNER:  # a visitor: no account space to show, the store's message stays
        assert "project_space" not in run.report and run.chips == [] and run.widgets == []
        assert not run.answer.startswith("Votre espace de projets est plein")
        assert project_space.PLAN_DOWN not in plans and first not in logged
        return
    chip = {"label": "Relancer la demande", "prompt": ASK}
    assert run.answer == project_space.answer(after, "bytes", "fr")
    assert run.answer.startswith("Votre espace de projets est plein (") and "utilisés sur 1 Mo)" in run.answer
    assert run.widgets == [project_space.card(after, "bytes", "fr", asks=[chip], need=sizes[0])]
    assert run.chips == [chip] and run.plan is None and run.harness_answer
    assert run.report["project_space"] == "bytes"  # backends.py: no next-steps call, the chip is the next step
    assert plans[-1] == project_space.PLAN_DOWN  # never closed as « Partiellement fait »: nothing was made
    assert first in logged


def test_the_agent_s_task_list_is_taken_down_when_the_space_is_full(tmp_path, monkeypatch):
    """Agent-first (Bird 35B decides with create_in_canvas): the model wrote its task list, then asked the canvas for
    the page; the space is full, so nothing is made. The list is taken down (plan.js: no list under two items), never
    closed as « Partiellement fait » under an answer that says nothing was created."""
    from fastapi.testclient import TestClient

    from birds.canvas import codekit
    from birds.harness import models
    from tests.test_agent_first import call
    from tests.test_canvas import _chat
    from tests.test_web import harness_app

    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.setattr(codekit, "decide", lambda *a, **k: codekit.Picked())
    db, store = remote(tmp_path, monkeypatch, max_projects=1)
    make(store, owner=ACCOUNT)
    db.calls.clear()
    ask = "Fais-moi un jeu du serpent"
    todos = [{"text": "Dessiner la grille", "status": "in_progress"},
             {"text": "Coder les commandes clavier", "status": "pending"},
             {"text": "Tester dans le navigateur", "status": "pending"}]  # fmt: skip
    app, llm = harness_app([call("todo_write", todos=todos), call("create_in_canvas", kind="code", request=ask),
                            "```html\n<h1>x</h1>\n```"], config={"agent_first": True, "work_loop": True})  # fmt: skip
    llm.model_spec = models.BIRD_35B
    with TestClient(app) as client:
        monkeypatch.setattr(codegit_web, "STORE", store)
        monkeypatch.setattr(codegit_web, "WHO", lambda request: ACCOUNT)
        events = _chat(client, ask)
    assert len(llm.prompts) == 2  # the task list, the canvas's request: no page written
    assert "create" not in db.calls and len(db.rows) == 1 and not [e for e in events if e["type"] == "canvas"]
    plans = [e for e in events if e["type"] == "plan"]
    assert plans[0]["source"] == "model" and plans[0]["items"][0]["label"] == "Dessiner la grille"
    assert plans[-1] == project_space.PLAN_DOWN and not any(e.get("partial") for e in plans)
    answer = next(e for e in events if e["type"] == "answer")
    assert answer["content"].startswith("Votre espace de projets est plein (1 projet sur 1).")
    assert answer.get("plan") is None
    assert [w["type"] for w in answer["widgets"]] == ["projectspace"]
    assert answer["widgets"][0]["need"] == project_space.reserve(store.usage(ACCOUNT))
    chip = {"label": "Relancer la demande", "prompt": ask}
    assert [e for e in events if e["type"] == "suggestions"] == [
        {"type": "suggestions", "items": [chip], "source": "harness"}]


# ------------------------------------------------------------------ the whole turn, through the chat


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_chat_turn_shows_the_answer_the_card_and_the_chip_without_the_model(tmp_path, monkeypatch, lang):
    from fastapi.testclient import TestClient

    from birds.harness import models
    from tests.test_canvas import _app
    from tests.test_web import post_chat

    db, store = remote(tmp_path, monkeypatch, max_projects=1)
    make(store, owner=ACCOUNT)
    db.calls.clear()
    app, llm = _app([])
    llm.model_spec = models.BIRD_35B
    ask = "crée un petit jeu en html" if lang == "fr" else "make a small html game"
    with TestClient(app) as client:
        monkeypatch.setattr(codegit_web, "STORE", store)
        monkeypatch.setattr(codegit_web, "WHO", lambda request: ACCOUNT)
        events = post_chat(client, {"messages": [{"role": "user", "content": ask}], "lang": lang})
    assert llm.prompts == []  # no routing, kit, page nor next-steps call
    assert "create" not in db.calls and len(db.rows) == 1
    answer = next(e for e in events if e["type"] == "answer")
    full = "Votre espace de projets est plein" if lang == "fr" else "Your project space is full"
    assert answer["content"].startswith(full)
    assert [w["type"] for w in answer["widgets"]] == ["projectspace"]
    assert answer["widgets"][0]["projects"] == answer["widgets"][0]["max_projects"] == 1
    chips = [e for e in events if e["type"] == "suggestions"]
    label = "Relancer la demande" if lang == "fr" else "Send the request again"
    assert chips == [{"type": "suggestions", "items": [{"label": label, "prompt": ask}], "source": "harness"}]
    assert answer["widgets"][0]["asks"] == [{"label": label, "prompt": ask}]  # the page's chip (widgets.js)
    assert not [e for e in events if e["type"] == "canvas"]
