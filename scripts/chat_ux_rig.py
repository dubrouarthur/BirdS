"""Chat UX rig: the real web app on the recorded backend, plus scripted turns that replay the event sequences of a
live turn at their real pace, so the page's states WHILE Bird works can be looked at and measured without a model
(docs/measures/chat-ux-2026-12-11.md; written on 11/12/2026 when the live endpoint was paused).

    BIRD_RATE_LIMIT=0 .venv/bin/python -I scripts/chat_ux_rig.py --port 9733
    then, in the chat:  « rig work »      a code work turn (to-do list, reads, edits, a failing then passing test run,
                                           the page check) — the step events of birds/web/codegit_tools.py work_tools
                        « rig work-fail » the same ending on a failed check
                        « rig edit-fail » the same change refused four times, the file read again between each
                                           (the report of 11/12/2026), with the real refusals and the real step events
                        « rig card »      a card that arrives 6 s before the answer (weather), then the answer
                        « rig notes »     a turn that writes a note (the `notes` event of birds/web/notes_web.py)
    Anything else is the ordinary recorded backend.

The scripted events use the exact shapes the server streams (backends.step_event, the `widget` event, `answer`); the
sequences were copied from the journeys of 11/12/2026 (docs/audit/2026-12-11/parcours-reels.txt), shortened.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SPEED = 1.0


def _step(index, tool, args, status, info=None, summary="", seconds=0.0):
    from birds.web.backends import step_event

    return step_event(index, tool, args, status, summary=summary, seconds=seconds, info=info or {})


PROJECT = {"server": "Projet", "project": True}
TODOS = ["Lire index.html et script.js", "Corriger le calcul du score", "Ajouter le bouton Rejouer",
         "Lancer les tests", "Vérifier la page dans le navigateur"]  # fmt: skip


def _todo(index, done, doing):
    items = [{"id": str(i + 1), "text": t, "status": "done" if i < done else "in_progress" if i == doing else "pending"}
             for i, t in enumerate(TODOS)]  # fmt: skip
    return _step(index, "todo_write", {"todos": items}, "done", {**PROJECT, "tool": "todo_write", "title": "Tâches",
                                                               "work": {"kind": "todo", "todos": items}})  # fmt: skip


def work_turn(emit, sleep, fail=False):
    """A work-loop turn on an existing project, as work_tools streams it."""
    n = 0

    def run(tool, args, secs, info=None, status="done", summary=""):
        nonlocal n
        emit(_step(n, tool, args, "running", {**PROJECT, "tool": tool}))
        sleep(secs)
        emit(_step(n, tool, args, status, {**PROJECT, "tool": tool, **(info or {})}, summary=summary, seconds=secs))
        n += 1

    emit({"type": "reflexion", "level": "faucon", "auto": True})
    sleep(1.2)
    emit(_todo(n, 0, 0))
    n += 1
    run("project_files", {}, 0.4)
    run("project_read", {"path": "index.html"}, 0.6)
    run("project_read", {"path": "script.js"}, 0.6)
    run("project_search", {"text": "score"}, 0.5)
    emit(_todo(n, 1, 1))
    n += 1
    edit = {"work": {"kind": "edit", "sha": "4b22538", "files": [{"path": "script.js", "plus": 12, "minus": 3}]},
            "view": {"kind": "diff", "rows": [["-", "score = score + 1"], ["+", "score += points(level)"]],
                     "files": [{"path": "script.js", "plus": 12, "minus": 3}]}}  # fmt: skip
    run("project_edit", {"path": "script.js", "message": "Corrige le calcul du score"}, 1.4, edit)
    emit(_todo(n, 2, 2))
    n += 1
    run("project_write", {"path": "tests/score.test.js", "message": "Teste le score"}, 1.2,
        {"work": {"kind": "write", "sha": "9ac01d2", "files": [{"path": "tests/score.test.js", "plus": 24, "minus": 0}]}})  # fmt: skip
    run("project_edit", {"path": "index.html", "message": "Ajoute le bouton Rejouer"}, 1.0,
        {"work": {"kind": "edit", "sha": "77e0aa1", "files": [{"path": "index.html", "plus": 6, "minus": 1}]}})
    emit(_todo(n, 3, 3))
    n += 1
    bad = "TAP version 13\nok 1 - points au niveau 1\nnot ok 2 - points au niveau 3\n  AssertionError: 30 !== 20\n# fail 1"
    run("project_run", {"command": "node --test"}, 1.6,
        {"runner": {"remote": True}, "work": {"kind": "run", "ok": False, "exit": 1},
         "widget": {"type": "terminal", "command": "node --test", "stdout": bad, "stderr": "", "exit_code": 1}})  # fmt: skip
    run("project_edit", {"path": "script.js", "message": "Corrige points() au niveau 3"}, 1.0,
        {"work": {"kind": "edit", "sha": "c1d2e3f", "files": [{"path": "script.js", "plus": 2, "minus": 2}]}})
    run("project_run", {"command": "node --test"}, 1.5,
        {"runner": {"remote": True}, "work": {"kind": "run", "ok": True, "exit": 0},
         "widget": {"type": "terminal", "command": "node --test", "stdout": "# pass 2\n# fail 0", "stderr": "",
                    "exit_code": 0}})  # fmt: skip
    emit(_todo(n, 4, 4))
    n += 1
    check = ({"type": "pagecheck", "v": 1, "lang": "fr", "status": "issues", "rendered": True, "errors": 1,
              "fits_360": True, "overflow_360": 0, "csp": 0, "clicks": 3, "click_errors": 1, "timed_out": False,
              "widths": [360, 1280], "rounds": 0, "fixed": 0, "seconds": 3.1, "looked": [], "seen_rounds": 0,
              "items": [{"text": "TypeError: replay is not a function", "file": "script.js", "line": 41}]}
             if fail else
             {"type": "pagecheck", "v": 1, "lang": "fr", "status": "verified", "rendered": True, "errors": 0,
              "fits_360": True, "overflow_360": 0, "csp": 0, "clicks": 3, "click_errors": 0, "timed_out": False,
              "widths": [360, 1280], "rounds": 0, "fixed": 0, "seconds": 2.9, "looked": [], "seen_rounds": 0,
              "items": []})  # fmt: skip
    run("check_page", {}, 2.2, {"title": "Vérification de la page", "pagecheck": check})
    if not fail:
        emit(_todo(n, 5, -1))
        n += 1
    text = ("Le bouton Rejouer est ajouté, mais un clic dessus lève une erreur : `replay` n'est pas encore défini. "
            "Je peux le corriger au prochain tour." if fail else
            "Le score tient maintenant compte du niveau et un bouton **Rejouer** relance la partie. Les deux tests "
            "passent et la page a été vérifiée dans le navigateur.")  # fmt: skip
    for i in range(0, len(text), 14):
        emit({"type": "delta", "content": text[i:i + 14]})
        sleep(0.06)
    emit({"type": "answer", "content": text, "sources": [], "widgets": [], "charts": [], "files": []})


GAME = "\n".join(["function placeCars() {", "  for (let i = 0; i < 6; i++) {", "    addCar(i * 12, 0);", "  }", "}",
                  "function placeTrees() {", "  for (let i = 0; i < 6; i++) {", "    addTree(i * 9, 4);", "  }", "}"]) + "\n"  # fmt: skip


def edit_fail_turn(emit, sleep, lang="fr"):
    """The owner's report of 11/12/2026: the same ``project_edit`` refused four times, the file read again between
    each. The steps are the REAL ones: the refusal is raised by ``exactedit.apply`` on a real text, wrapped as
    ``codegit_tools`` does, recorded as ``harness/extras.call`` does (``info.studio``), and turned into the page's
    event by ``HarnessBackend._step_event`` — nothing about the card is written here."""
    from birds.canvas import exactedit, gitrepo
    from birds.harness.agent import Step
    from birds.web.backends import HarnessBackend, step_event

    server = "Projet · Un mini jeu 3D style GTA où on"

    def studio(tool, title, label, read_only):
        return {"server": server, "tool": tool, "title": title, "project": True, "label": label, "read_only": read_only}

    n = 0

    def call(tool, args, secs, studio_info, error="", extra=None, result=""):
        nonlocal n
        emit(step_event(n, tool, args, "running", info={"studio": dict(studio_info)}))
        sleep(secs)
        step = Step(generation=0, tool=tool, arguments=args)
        step.decision, step.seconds, step.result, step.chars = "allow", secs, result, len(result)
        step.info = {"studio": dict(studio_info), **(extra or {})}
        if error:
            step.error = error
            step.info["studio"]["failed"] = {"code": "tool_error", "detail": ""}  # what extras.call records today
        emit(HarnessBackend._step_event(n, step, lang))
        n += 1

    def refusal(edits):
        try:
            exactedit.apply(GAME, edits)
        except exactedit.EditError as e:
            return str(gitrepo.GitError("edit_failed", str(e)))
        raise AssertionError("the rig's edit was meant to be refused")

    read = studio("project_read", "Lire un fichier", "Lecture d'un fichier", True)
    edit = studio("project_edit", "Modifier (commit)", "Modification", False)
    wrong = [{"old": " for (let i = -2; i < 14; i++) {", "new": " for (let i = 0; i < 6; i++) {"}]
    args = {"path": "index.html", "edits": wrong, "message": "Corriger la boucle de positionnement des voitures"}
    emit({"type": "reflexion", "level": "faucon", "auto": True})
    sleep(0.8)
    call("project_files", {}, 0.3, studio("project_files", "Fichiers du projet", "Fichiers du projet", True))
    for i in range(4):
        call("project_read", {"path": "index.html"}, 0.4, read, result=GAME)
        call("project_edit", args, 0.6, edit, error=refusal(wrong))
    twice = [{"old": "  for (let i = 0; i < 6; i++) {", "new": "  for (let i = 0; i < 4; i++) {"}]
    call("project_edit", {"path": "index.html", "edits": twice, "message": "Moins de voitures au départ"}, 0.6, edit,
         error=refusal(twice))  # fmt: skip
    good = [{"old": "    addCar(i * 12, 0);", "new": "    addCar(i * 12 + 20, 0);"}]
    files = [{"path": "index.html", "plus": 1, "minus": 1}]
    view = {"kind": "diff", "files": files, "rows": [["@", "@@ -2,3 +2,3 @@"], [" ", "  for (let i = 0; i < 6; i++) {"],
                                                     ["-", "    addCar(i * 12, 0);"], ["+", "    addCar(i * 12 + 20, 0);"],
                                                     [" ", "  }"]]}  # fmt: skip
    call("project_edit", {"path": "index.html", "edits": good, "message": "Écarter les voitures du joueur"}, 0.7,
         {**edit, "view": view}, extra={"work": {"kind": "edit", "sha": "5c1e9a2", "files": files}},
         result="Saved as version 5c1e9a2")
    text = ("Les voitures démarraient sur le joueur, d'où la collision dès le départ : elles sont maintenant placées "
            "20 unités plus loin.")  # fmt: skip
    for i in range(0, len(text), 14):
        emit({"type": "delta", "content": text[i:i + 14]})
        sleep(0.05)
    emit({"type": "answer", "content": text, "sources": [], "widgets": [], "charts": [], "files": []})


def card_turn(emit, sleep):
    """A pre-called tool's card arrives long before the answer (the owner's « fiches »)."""
    from birds.web import demo_widgets

    # a real card of the product, from recorded data (never a made-up one): the weather card of the recorded backend
    _, info, _ = demo_widgets.run_tool("get_weather", {"place": "Lyon", "when": "demain"}, "fr")
    card = info["widget"]
    emit(_step(0, "get_weather", {"place": "Lyon"}, "running"))
    sleep(1.5)
    emit(_step(0, "get_weather", {"place": "Lyon"}, "done", seconds=1.5))
    emit({"type": "widget", "index": 0, "widgets": [card]})
    sleep(6.0)
    text = "Demain à Lyon : ciel nuageux, 8 °C au plus chaud, un peu de pluie en soirée. Le détail est dans la fiche."
    for i in range(0, len(text), 12):
        emit({"type": "delta", "content": text[i:i + 12]})
        sleep(0.08)
    emit({"type": "answer", "content": text, "sources": [], "widgets": [card], "charts": [], "files": []})


def notes_turn(emit, sleep):
    notes = {"decisions": "- Palette : bleu nuit et sable\n- Police : Inter\n- Le client veut une page par service"}
    args = {"command": "write", "name": "decisions", "text": notes["decisions"]}
    emit(_step(0, "notes", args, "running", {"tool": "notes"}))
    sleep(0.8)
    emit(_step(0, "notes", args, "done", {"tool": "notes", "notes": {"op": "write", "name": "decisions"}}, seconds=0.1))
    emit({"type": "notes", "scope": "conversation", "notes": notes})
    text = "C'est noté : j'ai gardé les trois décisions dans la note « decisions »."
    emit({"type": "delta", "content": text})
    emit({"type": "answer", "content": text, "sources": [], "widgets": [], "charts": [], "files": []})


def install() -> None:
    from birds.web import backends

    plain = backends.DemoBackend._run

    def _run(self, request, ctx):
        last = next((m.get("content", "") for m in reversed(request.messages) if m.get("role") == "user"), "")
        word = str(last).strip().lower()
        if not word.startswith("rig "):
            return plain(self, request, ctx)

        def sleep(s):
            end = time.monotonic() + s * SPEED
            while time.monotonic() < end and not ctx.cancel.is_set():
                time.sleep(0.05)

        def emit(event):
            if not ctx.cancel.is_set():
                ctx.emit(event)

        emit({"type": "user", "content": last, "conv_lang": "fr", "conv_lang_src": "text"})
        if word.startswith("rig edit-fail"):
            edit_fail_turn(emit, sleep, "en" if getattr(request, "lang", "fr") == "en" else "fr")
        elif word.startswith("rig work"):
            work_turn(emit, sleep, fail="fail" in word)
        elif word.startswith("rig notes"):
            notes_turn(emit, sleep)
        else:
            card_turn(emit, sleep)

    backends.DemoBackend._run = _run


def main() -> None:
    global SPEED
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=9733)
    p.add_argument("--speed", type=float, default=1.0, help="multiplier on the scripted pauses")
    args = p.parse_args()
    SPEED = args.speed
    import uvicorn

    from birds.web.server import create_app
    from birds.web.settings import Settings

    install()
    s = Settings.from_env()
    s.base_url = None
    uvicorn.run(create_app(s), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
