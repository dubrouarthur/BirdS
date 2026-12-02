"""A whole web page written in the chat goes to the code canvas; a memo echo or a change claimed but not made is
never shown (live, 29/11/2026: « Crée un chronomètre online pour le web » answered with 60 lines of HTML in the
chat; « il marche pas » answered « Voici une version corrigée » + « [canvas code v2 « Chronomètre »: …] » with no
new version)."""

from types import SimpleNamespace as N

from birds.web import canvas_web
from birds.web.backends import claims_unmade_change, strip_memo

PAGE = "\n".join(["<!DOCTYPE html>", '<html lang="fr">', "<head>", '<meta charset="UTF-8" />',
                  "<title>Chronomètre web</title>", "<style>", "body { text-align: center; }", "</style>", "</head>",
                  "<body>", "<h1>Chronomètre</h1>", '<div id="display">00:00:00</div>',
                  '<button id="start">Démarrer</button>', '<button id="pause">Pause</button>', "<script>",
                  "let t = 0;", "</script>", "</body>", "</html>"])  # fmt: skip
ANSWER = f"Voici un chronomètre web simple, prêt à copier-coller :\n\n```html\n{PAGE}\n```\n\nOuvrez-le."


def _run(answer):
    return N(canvas=None, steps=[], answer=answer, files=[])


def test_a_whole_page_in_the_chat_opens_in_the_code_canvas():
    run = _run(ANSWER)
    canvas_web._adopt(run, None, "fr", "crée un chronomètre online pour le web")
    assert run.canvas and run.canvas["doc"]["kind"] == "code" and run.canvas["version"] == 1
    assert run.canvas["doc"]["title"] == "Chronomètre web"
    assert "<!DOCTYPE" not in run.answer and "```" not in run.answer  # the page is in the canvas, not pasted twice


def test_a_snippet_stays_in_the_chat():
    run = _run("Ajoutez ce bouton :\n```html\n<button>OK</button>\n```")
    canvas_web._adopt(run, None, "fr")
    assert run.canvas is None


def test_a_page_rewritten_on_an_open_site_is_its_next_version_and_keeps_its_other_files():
    base = {"kind": "code", "title": "Chronomètre", "code": {"lang": "html", "text": "<p>old</p>", "entry": "index.html",
            "files": [{"name": "index.html", "lang": "html", "text": "<p>old</p>"},
                      {"name": "kit.css", "lang": "css", "text": "body{margin:0}"}]}}  # fmt: skip
    run = _run(ANSWER)
    canvas_web._adopt(run, None, "fr", "il marche pas", {"aid": "a1b2", "version": 2, "doc": base})
    assert run.canvas["aid"] == "a1b2" and run.canvas["version"] == 3
    names = [f["name"] for f in run.canvas["doc"]["code"]["files"]]
    assert "kit.css" in names and "index.html" in names and run.canvas["doc"]["title"] == "Chronomètre"


def test_the_canvas_memo_line_is_never_shown():
    s = "Voici une version corrigée et complète.\n[canvas code v2 « Chronomètre »: index.html, kit.css, style.css]"
    assert strip_memo(s) == "Voici une version corrigée et complète."
    assert strip_memo("Un lien [ici](https://x.fr) reste.") == "Un lien [ici](https://x.fr) reste."


def test_a_change_claimed_but_not_made_is_not_passed_on():
    open_code = {"doc": {"kind": "code"}}
    edit = {"edit_turn": True}  # « il marche pas »: the canvas planned a patch of the open code
    assert claims_unmade_change("Voici une version corrigée et complète.", open_code, _run(""), **edit)
    assert claims_unmade_change("Here is a corrected version.", open_code, _run(""), **edit)
    assert not claims_unmade_change("Le chronomètre compte les secondes.", open_code, _run(""), **edit)
    assert not claims_unmade_change("Voici une version corrigée.", None, _run(""), **edit)  # nothing open: no claim
    made = N(canvas={"aid": "x"}, steps=[], answer="")
    assert not claims_unmade_change("Voici une version corrigée.", open_code, made, **edit)  # a version did come out
    # an ordinary question asked while the code is open: never a claim to check (audit 02/12/2026)
    assert not claims_unmade_change("Voici une version corrigée.", open_code, _run(""), words="c'est quoi un DOM ?")
