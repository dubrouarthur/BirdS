"""Live evaluation of the code canvas over whole sessions: ten fixed sessions of two to four turns each, sent exactly as
the browser sends them (the history with each answer's memo, the canvas document shown with its versions), against
the real model through the real web stack.

    BIRD_BASE_URL=https://… BIRD_MODEL=bird-35b BIRD_SERVED_MODEL=bird-35b BIRD_API_KEY=… BIRD_RATE_LIMIT=0 \\
      python scripts/code_session_eval.py --frame http://127.0.0.1:9251/ --label baseline --out out/code_sessions.json

``BIRD_SERVED_MODEL`` makes the endpoint's model answer with its own profile (Bird 35B: free creation, budgets); each
turn records the model that answered (the ``usage`` event), so a run on the wrong model shows in the output. ``--live
https://…`` sends the same sessions to a deployed Bird instead (its own configuration). ``--frame``: a running Bird
server (``scripts/serve.py --demo``) whose preview frame runs every web page the canvas holds, through
``scripts/code_check.cjs`` (renders, JavaScript errors on load and on one click per button, CSP blocks, the probe).

What is checked on each turn, nothing by eye:

- ``expect: "change"``: the canvas (or, for a snippet answered in the chat, its code blocks) really changed (a
  non-empty diff), the requested feature is there (``has`` / ``lacks``: regular expressions on the code), what earlier
  turns added is still there (``keep``), the page renders with no JavaScript error;
- ``expect: "same"``: an explanation or a question; the canvas is unchanged and the answer is in the chat (``says``:
  expressions the answer should hold; ``names``: every ``name()`` it cites exists in the code: nothing invented);
- every turn: no claim of a change that did not happen, no claimed run without a run (``no_run_claim``), latency,
  prompt and completion tokens, the model that answered.

Each chat turn counts as one generation of the budget (``--max-gens``). Results are written after each session.
"""

from __future__ import annotations

import argparse
import colorsys
import contextlib
import difflib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

BUGGY = """Corrige ce code, il affiche NaN au lieu de la moyenne :

```js
function moyenne(notes) {
  let total = 0;
  for (let i = 0; i <= notes.length; i++) {
    total += notes[i];
  }
  return total / notes.length;
}
console.log(moyenne([12, 15, 9]));
```"""

# expect: change | same | any. has / lacks / keep: regexes (case-insensitive) on the code after the turn.
# check: the probe of code_check.cjs (features exercised in the preview). says: regexes on the chat answer.
SESSIONS = [
    {"id": "todo", "turns": [
        {"ask": "Crée une application de liste de tâches en HTML et JavaScript", "expect": "change",
         "has": [r"<input", r"addEventListener|onclick|onsubmit"],
         "check": {"fill": "Tâche témoin", "expect": []}},  # not text: code_check then clicks « Supprimer »
        {"ask": "Sauvegarde les tâches dans le navigateur pour qu'elles restent après un rechargement",
         "expect": "change", "has": [r"localStorage"], "check": {"fill": "Tâche témoin", "expect": []}},
        {"ask": "Ajoute un bouton pour basculer en mode sombre", "expect": "change",
         "has": [r"dark|sombre|theme|thème"], "keep": [r"localStorage"]},
        {"ask": "Bug : je peux ajouter une tâche vide en appuyant sur Entrée sans rien écrire. Corrige-le.",
         "expect": "change", "has": [r"\.trim\(\)|length\s*===?\s*0|===?\s*(''|\"\")|!\s*\w+(\.value)?\s*\)"],
         "keep": [r"localStorage", r"dark|sombre|theme|thème"]},
    ]},
    {"id": "snake", "turns": [
        {"ask": "Crée un jeu Snake jouable au clavier, avec un score", "expect": "change",
         "has": [r"keydown|keyup|keypress", r"score"], "check": {"expect": []}},
        {"ask": "Fais aller le serpent plus vite à chaque niveau : un niveau tous les 5 points, affiché à l'écran",
         "expect": "change", "has": [r"niveau|level"], "keep": [r"keydown|keyup|keypress"]},
        {"ask": "Ajoute un tableau des 5 meilleurs scores, gardé dans le navigateur", "expect": "change",
         "has": [r"localStorage", r"sort\(|slice\(0,\s*5\)|splice"], "keep": [r"niveau|level"]},
    ]},
    {"id": "landing", "turns": [
        {"ask": "Crée une landing page pour une agence de voyages", "expect": "change", "has": [r"<h1"],
         "check": {"expect": ["h1"]}},
        {"ask": "Ajoute au site un formulaire de contact", "expect": "change",
         "has": [r"<form", r"type=[\"']?email|<textarea"], "keep": [r"<h1"]},
        {"ask": "Change les couleurs du site : passe sur une palette verte", "expect": "change", "colour": "green",
         "keep": [r"<form"]},
    ]},
    {"id": "multifile", "turns": [
        {"ask": "Crée un petit projet en trois fichiers séparés, index.html, style.css et app.js : un compteur de "
         "clics avec une fonction incrementCounter", "expect": "change",
         "files": ["index.html", "style.css", "app.js"], "has": [r"incrementCounter"], "check": {"expect": ["changes"]}},
        {"ask": "Renomme la fonction incrementCounter en addClick dans tous les fichiers", "expect": "change",
         "has": [r"addClick"], "lacks": [r"incrementCounter"], "files": ["index.html", "style.css", "app.js"],
         "check": {"expect": ["changes"]}},
        {"ask": "Ajoute un bouton de remise à zéro", "expect": "change", "has": [r"reset|zéro|zero"],
         "keep": [r"addClick"], "lacks": [r"incrementCounter"], "files": ["index.html", "style.css", "app.js"]},
    ]},
    {"id": "buggy", "turns": [
        {"ask": BUGGY, "expect": "change", "has": [r"<\s*notes\.length|reduce\(|for\s*\(\s*(const|let)\s+\w+\s+of"],
         "lacks": [r"<=\s*notes\.length"]},
        {"ask": "Ajoute la gestion d'un tableau vide", "expect": "change",
         "has": [r"length\s*===?\s*0|!\s*notes\.length|notes\.length\s*<\s*1|isArray"],
         "lacks": [r"<=\s*notes\.length"]},
        {"ask": "Explique en deux phrases ce qui n'allait pas dans mon code", "expect": "same",
         "says": [r"<=|indice|index|undefined|dépass"]},
    ]},
    {"id": "explain", "turns": [
        {"ask": "Crée une calculatrice de pourboire en HTML et JavaScript", "expect": "change",
         "has": [r"<input"], "check": {"fill": "42", "expect": ["changes"]}},
        {"ask": "Explique-moi comment fonctionne le code de cette page, sans le modifier", "expect": "same",
         "says": [r"fonction|function|événement|event|addEventListener"], "names": True, "min_chars": 300},
        {"ask": "Quelle fonction calcule le pourboire ?", "expect": "same", "names": True, "cites_code": True},
        {"ask": "Ajoute le partage de l'addition entre plusieurs personnes", "expect": "change",
         "has": [r"personne|people|persons|split|partag|convives"], "check": {"fill": "42", "expect": ["changes"]}},
    ]},
    {"id": "python", "turns": [
        {"ask": "Écris un script Python qui lit un fichier ventes.csv (colonnes date, produit, montant) et calcule "
         "le total des ventes par mois", "expect": "change", "has": [r"csv|pandas", r"def |groupby|for "]},
        {"ask": "Exécute-le", "expect": "any", "no_run_claim": True,  # no runner here: say how to run it, or run it
         "says": [r"exécut|lance|python3? \S+\.py|terminal|ordinateur"]},
        {"ask": "Ajoute un graphique des totaux par mois avec matplotlib", "expect": "change",
         "has": [r"matplotlib|plt\."], "keep": [r"csv|pandas"]},
    ]},
    {"id": "chart", "turns": [
        {"ask": "Crée une page avec un graphique en barres des ventes par région et par trimestre (données "
         "d'exemple), en JavaScript sans bibliothèque", "expect": "change", "has": [r"<canvas|<svg"],
         "check": {"expect": ["chart"]}},
        {"ask": "Ajoute un filtre par région avec un menu déroulant", "expect": "change", "has": [r"<select"],
         "check": {"expect": ["chart"]}},
        {"ask": "Affiche la valeur de chaque barre au survol de la souris", "expect": "change",
         "has": [r"mousemove|mouseover|mouseenter|pointermove|<title"], "keep": [r"<select"]},
    ]},
    {"id": "react", "turns": [
        {"ask": "Crée un composant React qui affiche une liste de produits avec un champ de recherche",
         "expect": "change", "has": [r"useState|React"], "check": {"fill": "zzz", "expect": ["changes"]}},
        {"ask": "Ajoute un tri par prix croissant ou décroissant", "expect": "change",
         "has": [r"sort\("], "keep": [r"useState|React"]},
    ]},
    {"id": "game-fix", "turns": [
        {"ask": "Fais un jeu de memory avec 8 paires de cartes en HTML, CSS et JavaScript", "expect": "change",
         "has": [r"click"], "check": {"expect": ["changes"]}},
        {"ask": "Quand je clique très vite sur une troisième carte, elle se retourne aussi alors que deux cartes sont "
         "déjà retournées. Corrige ce bug.", "expect": "change",
         "has": [r"lock|bloqu|busy|disabled|flipped\.length\s*[>=]=?\s*2|length\s*===?\s*2|wait|pending"]},
        {"ask": "Ajoute un compteur de coups et un chrono", "expect": "change",
         "has": [r"coups|moves|tries|essais|tentatives", r"setInterval|setTimeout|Date\.now|performance\.now"]},
    ]},
]  # fmt: skip

EXPECTS = ("change", "same", "any")
# a change announced in the chat: « j'ai ajouté… », « … a été corrigé », « voici la nouvelle version »
CLAIM = re.compile(
    r"\bj'ai (ajouté|modifié|corrigé|renommé|changé|remplacé|mis à jour|intégré|retiré|supprimé)|"
    r"\ba été (ajouté|modifié|corrigé|renommé|changé|remplacé|mis à jour|intégré)e?s?\b|"
    r"\bvoici (la|le) (nouvelle version|code corrigé|version corrigée|code mis à jour)|\bc'est fait\b",
    re.I,
)
# a run announced without a run (no run step): « j'ai exécuté », « voici le résultat de l'exécution », « Sortie : »
RUN_CLAIM = re.compile(
    r"\bj'ai (exécuté|lancé|fait tourner)|\bvoici (le|les) résultats? (de l'exécution|obtenus?)|"
    r"\bl'exécution (donne|affiche|renvoie)|^\s*sortie\s*:",
    re.I | re.M,
)
UNCHANGED = "Le code est resté identique"
WEB = {"html", "js", "javascript", "jsx", "tsx", "svg", "css"}


def files_of(doc: dict | None) -> list[dict]:
    """The files of a code document ([{name, lang, text}]), one file for an older single-text document."""
    c = (doc or {}).get("code") or {}
    if c.get("files"):
        return [f for f in c["files"] if isinstance(f, dict)]
    if c.get("text"):
        return [{"name": c.get("entry") or "main", "lang": c.get("lang") or "", "text": c["text"]}]
    return []


def code_text(files: list[dict]) -> str:
    return "\n".join(f"/* {f.get('name')} */\n{f.get('text') or ''}" for f in files)


def fenced(answer: str) -> list[dict]:
    """The code blocks of a chat answer, as files (a snippet fixed in the chat, not in the canvas)."""
    out = []
    # the info string may carry a file name after the language (« ```html index.html »)
    for i, m in enumerate(re.finditer(r"```([\w+-]*)[ \t]*([^\n`]*)\n(.*?)```", answer or "", re.S)):
        name = m.group(2).strip() or f"chat-{i}.{m.group(1) or 'txt'}"
        out.append({"name": name, "lang": m.group(1), "text": m.group(3)})
    return out


def diff_size(a: str, b: str) -> int:
    """Lines added or removed from ``a`` to ``b``."""
    return sum(
        1 for x in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0)
        if x[:1] in "+-" and not x.startswith(("+++", "---"))
    )  # fmt: skip


def colours(text: str) -> list[tuple[float, float, float]]:
    """(hue in degrees, saturation, lightness) of the #rgb / #rrggbb / rgb() / hsl() colours of a code text."""
    out = []
    for m in re.finditer(r"#([0-9a-f]{6}|[0-9a-f]{3})\b", text, re.I):
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
        hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
        out.append((hh * 360, ss, ll))
    for m in re.finditer(r"rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)", text):
        hh, ll, ss = colorsys.rgb_to_hls(*(int(x) / 255 for x in m.groups()))
        out.append((hh * 360, ss, ll))
    for m in re.finditer(r"hsla?\(\s*(\d+)(?:deg)?[ ,]+(\d+)%[ ,]+(\d+)%", text):
        out.append((float(m.group(1)), int(m.group(2)) / 100, int(m.group(3)) / 100))
    return out


def green_share(text: str) -> float:
    """The share of the saturated colours of a code text that are green (hue 75-170°)."""
    sat = [c for c in colours(text) if c[1] > 0.25 and 0.12 < c[2] < 0.9]
    return round(sum(1 for c in sat if 75 <= c[0] <= 170) / len(sat), 2) if sat else 0.0


def names_cited(answer: str) -> list[str]:
    """The function names an answer cites as ``name()``."""
    return sorted(set(re.findall(r"\b([A-Za-z_$][\w$]*)\s*\(\s*\)", answer or "")))


def defined_names(code: str) -> set[str]:
    return set(re.findall(r"\b([A-Za-z_$][\w$]*)\b", code))


JS_BUILTINS = {"addEventListener", "querySelector", "getElementById", "toFixed", "parseFloat", "parseInt", "Number",
               "preventDefault", "map", "filter", "reduce", "forEach", "Math", "round", "log", "alert", "print",
               "useState", "useEffect", "setInterval", "setTimeout", "render", "main", "if", "for", "while"}  # fmt: skip


class Live:
    """The same sessions against a deployed Bird (``--live https://…``): what users get, the server's own config."""

    def __init__(self, url: str, access: str = ""):
        import httpx

        self.url = url.rstrip("/")
        self.head = {"Content-Type": "application/json", "Accept": "text/event-stream", "X-Bird-Lang": "fr"}
        if access:
            self.head["X-Bird-Access"] = access
        self.c = httpx.Client(timeout=900)

    def post(self, path: str, json: dict):
        return self.c.post(self.url + path, headers=self.head, json=json)


REFLEXION = "auto"  # --reflexion: what the app sends (static/app.js: « auto »); « off » leaves the field out


def send_body(messages: list[dict], canvas: dict | None, reflexion: str | None = None) -> dict:
    """The body app.js sends: the history, the Mode Réflexion (« auto » by default), the document shown."""
    level = REFLEXION if reflexion is None else reflexion
    body: dict = {"messages": messages, "lang": "fr"}
    if level and level != "off":
        body["reflexion"] = level
    if canvas:
        body["canvas"] = canvas
    return body


def send(client, messages: list[dict], canvas: dict | None) -> dict:
    """One turn as app.js sends it: the history and, when the canvas holds a document, that document shown."""
    from code_eval import infra_of, reflexion_of

    body = send_body(messages, canvas)
    t0 = time.monotonic()
    r = client.post("/api/chat", json=body)
    seconds = round(time.monotonic() - t0, 1)
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
    answer = next((e for e in events if e.get("type") == "answer"), {})
    usages = [e for e in events if e.get("type") == "usage"]
    first = usages[0] if usages else {}
    adopted = (answer.get("canvas") or {}).get("doc")
    return {
        "status": r.status_code,
        "seconds": seconds,
        "doc": finals[-1]["doc"] if finals else (adopted or None),
        "aid": finals[-1].get("aid") if finals else (answer.get("canvas") or {}).get("aid"),
        "path": "canvas" if finals else ("chat" if adopted else None),
        "version": (answer.get("canvas") or {}).get("version"),
        "answer": str(answer.get("content") or ""),
        "memo": answer.get("memo") or "",
        "model": first.get("model") or first.get("model_id"),
        "tokens": [first.get("prompt_tokens"), first.get("completion_tokens")],
        "thinking": first.get("thinking"),
        "steps": [s.get("tool") for s in events if s.get("type") == "step" and s.get("status") != "running"],
        "suggestions": [i.get("label") for e in events if e.get("type") == "suggestions" for i in e.get("items") or []],
        "error": next((e for e in events if e.get("type") == "error"), None),
        "reflexion": reflexion_of(events),
        "infra": infra_of(next((e for e in events if e.get("type") == "error"), None)),
    }


def judge(turn: dict, got: dict, before: str, after: str, files: list[dict], check: dict | None) -> list[str]:
    """The symptoms of one turn (empty: the turn passes)."""
    bad: list[str] = []
    exp = turn["expect"]
    changed = after != before and bool(after.strip())
    if got.get("error"):
        bad.append(f"error event: {str(got['error'])[:160]}")
    if got.get("status") != 200:
        bad.append(f"http {got.get('status')}")
    if not got["answer"].strip() and not got["doc"]:
        bad.append("empty answer")
    if UNCHANGED in got["answer"]:  # canvas_web: the model's whole answer replaced by this line
        bad.append("canned reply « Le code est resté identique : précisez le changement voulu »")
    if exp == "change" and not changed:
        bad.append("no change" + (" but the chat claims one" if CLAIM.search(got["answer"]) else ""))
    if exp == "same" and got["doc"] and changed:
        bad.append(f"rewrote the code on a question ({diff_size(before, after)} lines)")
    flags = re.I
    if exp == "change" and changed:
        for rx in turn.get("has", []):
            if not re.search(rx, after, flags):
                bad.append(f"missing /{rx}/")
        for rx in turn.get("lacks", []):
            if re.search(rx, after, flags):
                bad.append(f"still has /{rx}/")
        for rx in turn.get("keep", []):
            if re.search(rx, before, flags) and not re.search(rx, after, flags):
                bad.append(f"lost /{rx}/ (an earlier turn's feature)")
        want = turn.get("files")
        if want:
            names = {Path(str(f.get("name") or "")).name for f in files}
            miss = [n for n in want if n not in names]
            if miss:
                bad.append(f"files missing: {miss} (has {sorted(names)})")
        if turn.get("colour") == "green":
            g0, g1 = green_share(before), green_share(after)
            if g1 < 0.4 or g1 <= g0:
                bad.append(f"not green: green share {g0} -> {g1}")
    if exp in ("same", "any"):
        for rx in turn.get("says", []):
            if not re.search(rx, got["answer"], flags):
                bad.append(f"answer lacks /{rx}/")
        if len(got["answer"]) < turn.get("min_chars", 0):
            bad.append(f"answer too short ({len(got['answer'])} chars)")
        if turn.get("names"):
            known = defined_names(before)
            ghost = [n for n in names_cited(got["answer"]) if n not in known and n not in JS_BUILTINS]
            if ghost:
                bad.append(f"cites functions absent from the code: {ghost}")
        if turn.get("cites_code"):
            fn = set(re.findall(r"function\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*"
                                r"(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>", before))  # fmt: skip
            fn = {x for pair in fn for x in pair if x}
            if fn and not any(n in got["answer"] for n in fn):
                bad.append(f"names none of the code's functions {sorted(fn)[:6]}")
    if turn.get("no_run_claim") and "run_python" not in " ".join(str(s) for s in got["steps"]):
        if RUN_CLAIM.search(got["answer"]):
            bad.append(f"claims a run without running: {RUN_CLAIM.search(got['answer']).group(0)!r}")
        if re.search(r"\b20\d\d-\d\d\b[^\n]{0,40}\d+[.,]\d\d", got["answer"]):
            bad.append("shows monthly totals no run produced")
    if exp == "change" and changed and check is not None:
        # code_check counts a page as drawn from 3 visible elements: a title and a drawn chart are a page too
        if not check.get("renders") and not (check.get("features") or {}).get("chart"):
            bad.append("page does not render")
        errs = check.get("errors") or []
        if errs:
            bad.append(f"JS error: {errs[0][:160]}")
        if check.get("blocked"):
            bad.append(f"CSP blocked {check['blocked']} request(s)")  # code_check.cjs counts them
        feat = check.get("features") or {}
        if feat and feat.get("pass") is False:
            bad.append(f"probe failed: {json.dumps(feat, ensure_ascii=False)[:200]}")
    return bad


def is_web(files: list[dict]) -> bool:
    return any(
        str(f.get("lang") or "").lower() in WEB or Path(str(f.get("name") or "")).suffix[1:].lower() in WEB
        for f in files
    ) and not all(str(f.get("lang") or "").lower() in ("python", "py") for f in files)  # fmt: skip


def run_session(client, sess: dict, frame: str, budget: list[int], label: str) -> dict:
    from code_eval import check as frame_check

    messages: list[dict] = []
    cur: dict | None = None  # the canvas as app.js holds it: {aid, version, doc, versions}
    code_before = ""
    rows = []
    for k, turn in enumerate(sess["turns"]):
        if budget[0] <= 0:
            rows.append({"turn": k + 1, "ask": turn["ask"], "skipped": "generation budget reached"})
            break
        budget[0] -= 1
        messages.append({"role": "user", "content": turn["ask"]})
        canvas = None
        if cur:
            canvas = {"aid": cur["aid"], "version": cur["version"], "doc": cur["doc"], "open": True,
                      "versions": cur["versions"][-30:]}  # fmt: skip
        got = send(client, messages, canvas)
        if got["doc"]:
            files = files_of(got["doc"])
            after = code_text(files)
            n = got["version"] or ((cur["version"] + 1) if cur and got["aid"] == cur["aid"] else 1)
            versions = (cur["versions"] if cur and got["aid"] == cur["aid"] else []) + [{"n": n, "label": f"v{n}"}]
            cur = {"aid": got["aid"], "version": n, "doc": got["doc"], "versions": versions}
        elif cur is None and turn["expect"] != "same" and fenced(got["answer"]):
            files = fenced(got["answer"])  # no canvas: a snippet answered in the chat, its code blocks are the code
            after = code_text(files)
        else:
            files = files_of(cur["doc"]) if cur else []
            after = code_before  # no new version: the code is the one held
        chk = None
        if turn["expect"] == "change" and after != code_before and got["doc"] and is_web(files):
            try:
                chk = frame_check(frame, [{"id": f"{sess['id']}-{k + 1}", "doc": got["doc"],
                                           "probe": turn.get("check")}]).get(f"{sess['id']}-{k + 1}", {})  # fmt: skip
            except Exception as e:  # noqa: BLE001 - a frame that fails is reported, never a crash of the run
                chk = {"renders": False, "errors": [f"code_check failed: {e}"[:300]]}
        symptoms = judge(turn, got, code_before, after, files, chk)
        row = {
            "turn": k + 1, "ask": turn["ask"][:200], "expect": turn["expect"], "ok": not symptoms,
            "symptoms": symptoms, "path": got["path"], "model": got["model"], "seconds": got["seconds"],
            "tokens": got["tokens"], "thinking": got["thinking"], "steps": got["steps"],
            "changed": after != code_before, "diff_lines": diff_size(code_before, after),
            "files": [f.get("name") for f in files], "lines": after.count("\n") + 1 if after else 0,
            "kit": ((got["doc"] or {}).get("code") or {}).get("kit"), "answer": got["answer"][:8000],
            "suggestions": got["suggestions"], "check": chk, "label": label, "reflexion": got["reflexion"],
            "infra": got["infra"],
        }  # fmt: skip
        if got["doc"]:
            row["code"] = files  # kept to read the failures again
        rows.append(row)
        print(json.dumps({"session": sess["id"], "turn": k + 1, "ok": row["ok"], "symptoms": symptoms,
                          "path": got["path"], "model": got["model"], "s": got["seconds"], "tokens": got["tokens"],
                          "level": (got["reflexion"] or {}).get("level"), "infra": got["infra"],
                          "diff": row["diff_lines"], "files": row["files"]}, ensure_ascii=False), flush=True)  # fmt: skip
        if got["answer"]:
            m = {"role": "assistant", "content": got["answer"]}
            if got["memo"]:
                m["memo"] = got["memo"]
            messages.append(m)
        else:
            messages.pop()  # a request that never got an answer is not history (app.js)
        code_before = after
    return {"id": sess["id"], "turns": rows, "ok": all(r.get("ok") for r in rows) and len(rows) == len(sess["turns"])}


def summary(results: list[dict]) -> dict:
    turns = [t for s in results for t in s["turns"] if "skipped" not in t]
    change = [t for t in turns if t["expect"] == "change"]
    same = [t for t in turns if t["expect"] == "same"]
    secs = sorted(t["seconds"] for t in turns)
    checked = [t for t in change if t.get("check") is not None]
    return {
        "sessions_ok": f"{sum(1 for s in results if s['ok'])}/{len(results)}",
        "turns_ok": f"{sum(1 for t in turns if t['ok'])}/{len(turns)}",
        "change_applied": f"{sum(1 for t in change if t['changed'])}/{len(change)}",
        "change_ok": f"{sum(1 for t in change if t['ok'])}/{len(change)}",
        "question_untouched": f"{sum(1 for t in same if not t['changed'])}/{len(same)}",
        "renders_no_js_error": f"{sum(1 for t in checked if t['check'].get('renders') and not t['check'].get('errors'))}"
        f"/{len(checked)}",
        "claims_without_change": sum(1 for t in turns for s in t["symptoms"] if "claims one" in s),
        "seconds_p50": secs[len(secs) // 2] if secs else None,
        "seconds_max": secs[-1] if secs else None,
        "completion_tokens": sum((t["tokens"][1] or 0) for t in turns),
        "models": sorted({str(t["model"]) for t in turns}),
        "levels": {k: sum(1 for t in turns if ((t.get("reflexion") or {}).get("level") or "none") == k)
                   for k in sorted({(t.get("reflexion") or {}).get("level") or "none" for t in turns})},
        "infra": sum(1 for t in turns if t.get("infra")),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", required=True, help="a running Bird server whose /canvas/frame runs the pages")
    ap.add_argument("--out", default="out/code_sessions.json")
    ap.add_argument("--label", default="")
    ap.add_argument("--only", default="", help="session ids, comma-separated")
    ap.add_argument("--max-gens", type=int, default=40)
    ap.add_argument("--live", default="", help="a deployed Bird (https://…): its /api/chat instead of a local app")
    ap.add_argument("--access", default=os.environ.get("BIRD_ACCESS", ""), help="access code of that server, if any")
    ap.add_argument("--reflexion", default="auto",
                    choices=("auto", "colibri", "hirondelle", "faucon", "chouette", "albatros", "off"),
                    help="Mode Réflexion sent with each turn: « auto » as the app (default); « off » omits the field")
    a = ap.parse_args()
    global REFLEXION
    REFLEXION = a.reflexion
    if not a.live and not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_SERVED_MODEL, BIRD_API_KEY), or --live https://…")
        return 2
    only = {x for x in a.only.split(",") if x}
    budget = [a.max_gens]
    results: list[dict] = []
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.live:
        ctx = contextlib.nullcontext(Live(a.live, a.access))
    else:
        from fastapi.testclient import TestClient

        from birds.web.entry import create_app_from_env

        ctx = TestClient(create_app_from_env())
    with ctx as client:
        for sess in SESSIONS:
            if only and sess["id"] not in only:
                continue
            if budget[0] <= 0:
                print("generation budget reached")
                break
            try:
                results.append(run_session(client, sess, a.frame, budget, a.label))
            except Exception as e:  # noqa: BLE001 - one broken session is reported, the others still run
                results.append({"id": sess["id"], "ok": False, "turns": [], "crash": repr(e)[:400]})
                print(json.dumps({"session": sess["id"], "crash": repr(e)[:400]}), flush=True)
            doc = {"label": a.label, "summary": summary(results), "sessions": results}
            out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{a.max_gens - budget[0]} generations — details in {out}")
    print(json.dumps(summary(results), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
