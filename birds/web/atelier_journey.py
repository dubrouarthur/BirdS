"""Choose a small, reversible interaction on a saved, offline page when no flow was supplied.

No real inputs, accounts or arbitrary commands. An inferred action only proves its own effect.
"""
from __future__ import annotations

import re
import unicodedata
from html.parser import HTMLParser

from birds.canvas import code
from birds.workshop.preview_stdio import flow_checks

_START = re.compile(r"(?:jouer|demarrer|lancer|commencer|play|start|begin)(?: (?:le jeu|la partie|la course|maintenant|"
                    r"game|the game|race|now|le vol|the flight|flight|la simulation|simulation|the simulation|la demo|demo))?")
_ADD = re.compile(r"(?:ajouter|add|create|creer)(?: (?:une? |a |la |the )?(?:tache|task|todo|item|note|element))?")
_SIMPLE = re.compile(r"suivant|next|incrementer|increment|compter|count|flip|retourner|afficher la reponse|show answer")
_FIELD = re.compile(r"\b(?:tache|task|todo|item|element|note|liste|list|courses)\w*\b")
_SCENE = re.compile(r"""(?:new\s+(?:THREE\.)?WebGLRenderer\s*\(|\bTHREE\.Scene\s*\(|createElement\(\s*['"]canvas['"])""")
_INPUT = re.compile(r"\b(?:on)?(?:keydown|keyup|pointerdown|touchstart|mousedown|gamepadconnected)\b", re.I)


def _fold(text):
    return " ".join(re.sub("[^a-z0-9]+", " ", unicodedata.normalize("NFKD", text.lower())
                           .encode("ascii", "ignore").decode()).split())


class _Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.buttons, self.fields = [], []
        self.canvas = False
        self._text = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "hidden" in a or "disabled" in a or a.get("aria-hidden") == "true":
            return
        if tag == "canvas":
            self.canvas = True
        if tag == "button" or (tag in ("div", "span") and a.get("role") == "button"):
            self._text = (tag, [])
        if tag == "input" and (a.get("type") or "text").lower() in ("text", "submit", "button"):
            if a.get("type") in ("submit", "button"):
                self.buttons.append(a.get("value") or "")
            else:
                self.fields.append(a)
        if tag == "textarea":
            self.fields.append(a)

    def handle_data(self, data):
        if self._text is not None:
            self._text[1].append(data)

    def handle_endtag(self, tag):
        if self._text and tag == self._text[0]:
            self.buttons.append(" ".join("".join(self._text[1]).split()))
            self._text = None


def extend_start(flows, inferred):
    """Only extend the exact launch already chosen by the model on the same page."""
    if len(flows) != 1 or len(inferred) != 1:
        return flows
    entry, pair = inferred[0]
    steps = pair[1]["steps"]
    if len(steps) != 2 or steps[1].get("do") != "press":
        return flows
    launch = [pair[0], {**pair[1], "steps": steps[:1]}]
    return inferred if flows[0] == (entry, launch) else flows


def infer(doc):
    """Return kind and one bounded before/after pair, or an unverified game when controls are unknown."""
    files = code.files_of(doc)
    if not files:
        return "", ()
    controls = _Controls()
    controls.feed(files[0]["text"])
    controls.close()
    scripts = [f["text"] for f in files if f["lang"] in ("js", "html")]
    scene = controls.canvas or any(_SCENE.search(s) for s in scripts)
    game = scene and any(_INPUT.search(s) for s in scripts)
    buttons = [(label, _fold(label)) for label in controls.buttons if 0 < len(label) <= 80]
    start = [label for label, key in buttons if _START.fullmatch(key)]
    add = [label for label, key in buttons if _ADD.fullmatch(key)]
    simple = [label for label, key in buttons if _SIMPLE.fullmatch(key)]
    kind = "game" if game else ""
    flow = None
    key = None
    if game and not controls.fields and any(re.search(r"\b(?:on)?key(?:down|up)\b", s, re.I) for s in scripts):
        key = next((k for k in ("ArrowRight", "ArrowUp", "ArrowLeft", "ArrowDown")
                    if any(re.search(rf"\b{k}\b", script) for script in scripts)), None)
    if len(start) == 1 and (scene or re.search(r"\b(?:jeu|partie|game|course|race)\b", _fold(start[0]))):
        kind = "start"
        flow = {"steps": [{"do": "click", "target": start[0]}], "expect": {"gone": start[0]}}
        if key:
            flow["steps"].append({"do": "press", "key": key})
    elif key and not buttons:
        kind = "change"
        flow = {"steps": [{"do": "press", "key": key}], "expect": {"changed": True}}
    elif len(add) == 1 and len(controls.fields) == 1:
        field = controls.fields[0]
        ident = field.get("id") or ""
        hint = " ".join(field.get(key) or "" for key in ("id", "name", "placeholder", "aria-label"))
        if _FIELD.search(_fold(hint + " " + add[0])):
            selector = "#" + ident if re.fullmatch(r"[a-zA-Z][\w-]{0,40}", ident) else field.get("placeholder")
            if selector:
                kind = "add"
                value = "Bird 4826"
                flow = {"steps": [{"do": "type", "target": selector, "text": value},
                                  {"do": "click", "target": add[0]}], "appears": value}
    elif len(simple) == 1:
        kind = "change"
        flow = {"steps": [{"do": "click", "target": simple[0]}], "expect": {"changed": True}}
    if flow:
        try:
            return kind, ((files[0]["name"], flow_checks(flow)),)
        except ValueError:
            pass
    return kind, ()
