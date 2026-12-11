"""make_diagram: Bird's diagrams (flowchart, org chart, sequence, Gantt, mind map) as a card under the answer.

The router decides THAT a diagram is wanted (catalog.py); one more short structured call (the composer, the same model
as the drawings' composer) writes it in Mermaid, {"title", "code"}. The harness reads the code with its own closed
grammar (birds/harness/diagram.py), lays it out and draws it as whitelisted SVG; code that does not read is sent back
once with the reader's error, then given up (never drawn half-read). Mermaid code the user pasted is drawn as written,
with no model call. A change (« ajoute une étape de validation », « passe à l'horizontale », « décale d'une semaine »)
starts from the code of the diagram shown, which the app sends back; direction, a shift of a Gantt and « reviens à la
version 2 » are made by the harness itself. No model, no endpoint: the diagram is read from the user's words when they
list the steps (« étapes : a, b, c », « a → b → c »), else one calm question.

The card comes from the validated model, never from the answer's text; the result tells the model what was drawn so it
presents the diagram instead of writing Mermaid or ASCII in the answer.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from birds.harness import diagram as G
from birds.harness import diagram_intents as DI
from birds.harness.guard import ToolError

from .opendata import http

MAX_TOKENS = 700
BUDGET_S = 14.0
SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string", "maxLength": 80}, "code": {"type": "string", "maxLength": 3000}},
    "required": ["title", "code"],
    "additionalProperties": False,
}

_HEAD = {
    "fr": (
        "Tu écris un schéma pour Bird en syntaxe Mermaid. Réponds par UN objet JSON {\"title\", \"code\"}. Types "
        "permis, première ligne du code : « flowchart TD » ou « flowchart LR » (logigramme, processus, arbre de "
        "décision ; organigramme = flowchart TD, une case par poste, flèches du supérieur vers l'équipe), "
        "« sequenceDiagram » (participants, messages A->>B: texte, réponses A-->>B: texte, alt/else/end, loop/end, "
        "Note over A,B: texte), « gantt » (dateFormat YYYY-MM-DD, section, tâche :id, AAAA-MM-JJ, 5d ; after id ; "
        "done, active, crit, milestone), « mindmap » (root((sujet)) puis idées indentées de deux espaces). Règles : "
        "libellés courts dans la langue de la demande ; seulement ce que la demande dit ou ce que son sujet appelle "
        "évidemment, jamais de noms de personnes inventés ; au plus 20 cases ; ni style, ni classDef, ni click, ni "
        "lien, ni HTML, ni %%{init}%%. Gantt : les dates et durées de la demande ; sans date de départ, la date du "
        "jour. Pour une modification, renvoie le code complet modifié, le reste inchangé."
    ),
    "en": (
        "You write a diagram for Bird in Mermaid syntax. Answer with ONE JSON object {\"title\", \"code\"}. Allowed "
        "types, the code's first line: \"flowchart TD\" or \"flowchart LR\" (flowchart, process, decision tree; an "
        "org chart is flowchart TD, one box per position, arrows from the manager to the team), \"sequenceDiagram\" "
        "(participants, messages A->>B: text, replies A-->>B: text, alt/else/end, loop/end, Note over A,B: text), "
        "\"gantt\" (dateFormat YYYY-MM-DD, section, task :id, YYYY-MM-DD, 5d; after id; done, active, crit, "
        "milestone), \"mindmap\" (root((subject)) then ideas indented by two spaces). Rules: short labels in the "
        "request's language; only what the request says or what its subject obviously calls for, never invented "
        "people's names; at most 20 boxes; no style, classDef, click, link, HTML or %%{init}%%. Gantt: the "
        "request's dates and durations; with no start date, today's date. For a change, send back the whole changed "
        "code, the rest unchanged."
    ),
}  # fmt: skip
_SHOTS = (
    ("fais le logigramme de validation d'une note de frais", {
        "title": "Validation d'une note de frais",
        "code": "flowchart TD\n  A[Saisie de la note] --> B{Justificatifs complets ?}\n  B -->|non| A\n  "
                "B -->|oui| C[Validation du manager]\n  C --> D[Contrôle comptable]\n  D --> E([Remboursement])"}),
    ("diagramme de séquence : le client paie en ligne", {
        "title": "Paiement en ligne",
        "code": "sequenceDiagram\n  actor C as Client\n  participant S as Site\n  participant B as Banque\n  "
                "C->>S: Valide le panier\n  S->>B: Demande d'autorisation\n  B-->>S: Autorisation\n  "
                "S-->>C: Confirmation de commande"}),
    ("mind map about remote work", {
        "title": "Remote work",
        "code": "mindmap\n  root((Remote work))\n    Tools\n      Video calls\n      Shared docs\n    Team\n      "
                "Rituals\n      Trust\n    Wellbeing\n      Breaks\n      Workspace"}),
)  # fmt: skip


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def messages(request: str, lang: str = "fr", prev_code: str = "", error: str = "", today: date | None = None,
             kind: str = "") -> list[dict]:  # fmt: skip
    lg = "en" if lang == "en" else "fr"
    sep = " : " if lg == "fr" else ": "
    day = (today or date.today()).isoformat()
    shots = "\n".join(f"« {q} » → {_dump(a)}" for q, a in _SHOTS)
    system = (_HEAD[lg] + ("\nDate du jour" if lg == "fr" else "\nToday") + sep + day + "\n"
              + ("Exemples :" if lg == "fr" else "Examples:") + "\n" + shots)  # fmt: skip
    user = ""
    if prev_code:
        user += ("Schéma affiché" if lg == "fr" else "Diagram shown") + sep + "\n" + prev_code[:2500] + "\n"
    if kind and not prev_code:
        name = G.KIND_NAMES[lg].get(kind, "")
        user += ("Type demandé" if lg == "fr" else "Kind asked") + sep + name + "\n"
    user += "Message" + sep + " ".join(str(request).split())[:600]
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if error:
        msgs.append({"role": "user", "content": ("Ce code ne se lit pas" if lg == "fr" else "This code does not read")
                     + sep + error[:200] + (". Corrige-le et renvoie le JSON complet." if lg == "fr" else
                                            ". Fix it and send the whole JSON again.")})  # fmt: skip
    return msgs


def compose(drawer: dict | None, request: str, lang: str = "fr", prev_code: str = "", kind: str = "",
            today: date | None = None) -> tuple[dict | None, str, list[str], dict]:  # fmt: skip
    """(model, title, notes, meta) written by the composer and read by the harness; (None, '', [], meta) when there
    is no model or its code does not read after one repair."""
    from .draw import _call

    if not drawer:
        return None, "", [], {"skipped": "router off"}
    d = {**drawer, "budget": drawer.get("budget") or BUDGET_S}
    error = ""
    meta: dict = {}
    for attempt in (0, 1):
        obj, meta = _call(d, messages(request, lang, prev_code, error, today, kind), SCHEMA, MAX_TOKENS)
        if not isinstance(obj, dict) or not isinstance(obj.get("code"), str):
            return None, "", [], {**meta, "invalid": True, "attempts": attempt + 1}
        code = obj["code"].replace("\\n", "\n") if "\n" not in obj["code"] else obj["code"]
        try:
            model, notes = G.parse(code)
        except G.DiagramError as e:
            error = str(e)
            continue
        meta["attempts"] = attempt + 1
        return model, G.clean_label(str(obj.get("title") or "")), notes, meta
    return None, "", [], {**meta, "invalid": True, "error": error[:120], "attempts": 2}


# ---------------------------------------------------------------- the words alone (no model)

_ARROWS = re.compile(r"\s*(?:->|→|=>|⇒|-->)\s*")
_LIST = re.compile(r":\s*(.+)$", re.S)


def _items(text: str) -> list[str]:
    """« étapes : réception, vérification, validation et paiement » → the four steps; numbered lines too."""
    t = G._FENCE.sub("", text or "")
    lines = [re.sub(r"^\s*(?:\d{1,2}[.)]|[-*•])\s*", "", ln).strip() for ln in t.splitlines()]
    numbered = [ln for ln, raw in zip(lines, t.splitlines(), strict=True)
                if re.match(r"^\s*(?:\d{1,2}[.)]|[-*•])\s+\S", raw)]  # fmt: skip
    if len(numbered) >= 2:
        return [G.clean_label(x, 60) for x in numbered][:20]
    m = _LIST.search(" ".join(t.split()))
    if not m:
        return []
    body = m.group(1).rstrip(" .!?")
    parts = [p.strip() for p in re.split(r"\s*[,;]\s*|\s+(?:et|puis|ensuite|then|and)\s+", body) if p.strip()]
    return [G.clean_label(p, 60) for p in parts if len(p) <= 60][:20] if len(parts) >= 2 else []


def from_words(request: str, kind: str = "", lang: str = "fr") -> tuple[dict | None, str]:
    """A diagram the words spell out themselves, or (None, '')."""
    t = " ".join(str(request or "").split())
    # « Direction -> Marketing, Direction -> Technique »: pairs separated by commas, one link each (a tree)
    pairs = [[p.strip(" .") for p in _ARROWS.split(seg)] for seg in re.split(r"\s*[,;]\s*|\s+et\s+|\s+and\s+",
                                                                             re.sub(r"^[^:]*:\s*", "", t))]  # fmt: skip
    if len(pairs) >= 2 and all(len(p) == 2 and all(1 <= len(x) <= 60 for x in p) for p in pairs):
        ids: dict[str, str] = {}
        for a, b in pairs:
            for x in (a, b):
                ids.setdefault(G.fold(x), f"N{len(ids)}")
        lines = [f'  {ids[G.fold(a)]}["{G.clean_label(a)}"] --> {ids[G.fold(b)]}["{G.clean_label(b)}"]' for a, b in pairs]
        return G.parse(("flowchart TD\n" if kind in ("orgchart", "flowchart", "") else "flowchart LR\n")
                       + "\n".join(lines))[0], ""  # fmt: skip
    chain = [p.strip(" .") for p in _ARROWS.split(t)]
    if len(chain) >= 3 or (len(chain) == 2 and all(chain)):
        head = re.sub(r"^.*:\s*", "", chain[0])
        chain = [head] + chain[1:]
        if all(1 <= len(c) <= 60 for c in chain):
            code = "flowchart LR\n" + "\n".join(f'  N{i}["{G.clean_label(c)}"] --> N{i + 1}["{G.clean_label(chain[i + 1])}"]'
                                                for i, c in enumerate(chain[:-1]))  # fmt: skip
            return G.parse(code)[0], ""
    items = _items(request)
    if len(items) < 2:
        return None, ""
    subject = DI.subject_of(re.sub(r":.*$", "", t, flags=re.S)) or (G.KIND_NAMES[lang if lang == "en" else "fr"]
                                                                     .get(kind or "flowchart"))  # fmt: skip
    subject = re.sub(r"\s*(?:avec|with)\s+(?:les|the)?\s*(?:[ée]tapes|steps|postes|branches)\s*$", "", subject, flags=re.I)
    if kind == "mindmap":
        code = "mindmap\n  root((" + G.clean_label(subject, 60).replace("(", "").replace(")", "") + "))\n" + "\n".join(
            "    " + i.replace("(", "").replace(")", "") for i in items)
    elif kind == "orgchart":
        code = "flowchart TD\n" + "\n".join(f'  N0["{items[0]}"] --> N{k}["{i}"]' for k, i in enumerate(items[1:], 1))
    elif kind in ("sequence", "gantt"):
        return None, ""
    else:
        code = "flowchart TD\n" + "\n".join(f'  N{k}["{i}"] --> N{k + 1}["{items[k + 1]}"]' for k, i in enumerate(items[:-1]))
    return G.parse(code)[0], G.clean_label(subject[:1].upper() + subject[1:], 80)


# ---------------------------------------------------------------- changes the harness makes itself

_HORIZ = re.compile(r"\b(?:horizonta\w*|de\s+gauche\s+[àa]\s+droite|left\s+to\s+right|en\s+ligne|sideways)\b", re.I)
_VERT = re.compile(r"\b(?:vertica\w*|de\s+haut\s+en\s+bas|top\s+(?:to|down)\s+(?:bottom)?|top-down)\b", re.I)
_SHIFT = re.compile(r"\b(?:d[ée]cal\w*|repouss\w*|retarde\w*|avance\w*|shift\w*|push\w*|delay\w*|move\w*)\b.{0,40}?"
                    r"(?:d'|de\s+|by\s+)?(?P<n>une?|one|deux|two|trois|three|\d{1,3})\s+(?P<u>semaines?|weeks?|jours?|"
                    r"days?|mois|months?)", re.I)  # fmt: skip
_NUM = {"un": 1, "une": 1, "one": 1, "deux": 2, "two": 2, "trois": 3, "three": 3}


def restore(text: str, prev: dict) -> dict | None:
    """« reviens à la version 2 »: that earlier version's code, read again."""
    f = G.fold(text)
    m = re.search(r"\b(?:version|v)\s*(\d{1,2})\b", f)
    if not m or not re.search(r"\b(?:reviens|revenir|retour|restaure\w*|remets?|restore|go\s+back|revert|back)\b", f):
        return None
    hist = prev.get("history") or []
    first = max(1, int(prev.get("version") or 1) - len(hist))
    i = int(m.group(1)) - first
    if not 0 <= i < len(hist):
        return None
    try:
        return {"model": G.parse(hist[i]["code"])[0], "title": hist[i].get("title") or ""}
    except G.DiagramError:
        return None


def direct_edit(text: str, model: dict) -> tuple[dict | None, str]:
    """(changed model, label) for a change the harness reads itself: a flowchart's direction, a Gantt's shift."""
    t = " ".join(str(text or "").split())
    if model["kind"] == "flowchart" and len(t) <= 120:
        if _HORIZ.search(t) and model.get("dir") not in ("LR", "RL"):
            return {**model, "dir": "LR"}, "horizontal"
        if _VERT.search(t) and model.get("dir") not in ("TD", "BT"):
            return {**model, "dir": "TD"}, "vertical"
    if model["kind"] == "gantt":
        m = _SHIFT.search(t)
        if m and re.search(r"\b(?:tout|toutes?|l'ensemble|le\s+planning|everything|all|the\s+(?:whole\s+)?plan)\b", t,
                           re.I):  # fmt: skip
            n = int(m.group("n")) if m.group("n").isdigit() else _NUM.get(m.group("n").lower(), 1)
            u = m.group("u").lower()
            if u.startswith(("mois", "month")):
                return None, ""
            days = n * 7 if u.startswith(("sem", "week")) else n
            if re.search(r"\b(?:avance\w*|earlier|bring\s+forward)\b", t, re.I):
                days = -days
            secs = []
            for sec in model["sections"]:
                tasks = []
                for task in sec["tasks"]:
                    s = date.fromisoformat(task["start"]) + timedelta(days=days)
                    e = date.fromisoformat(task["end"]) + timedelta(days=days)
                    tasks.append({**task, "start": s.isoformat(), "end": e.isoformat()})
                secs.append({**sec, "tasks": tasks})
            return {**model, "sections": secs}, "shift"
    return None, ""


# ---------------------------------------------------------------- the tool


def make_diagram(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    lg = "en" if lang == "en" else "fr"
    request = " ".join(str(getattr(ctx, "request", "") or args.get("subject") or "").split())
    raw = str(getattr(ctx, "request", "") or "") or request
    asked = str(args.get("kind") or "")
    asked = asked if asked in G.SHOWN_KINDS else DI.kind_of(request)
    drawer = getattr(ctx, "drawer", None)
    if drawer is None and callable(getattr(ctx, "drawer_of", None)):
        try:
            drawer = ctx.drawer_of()  # a native call: the composer's model resolved now
        except Exception:  # noqa: BLE001 - the words alone then
            drawer = None
    prev = getattr(ctx, "prev_diagram", None)
    meta: dict = {}
    origin = "model"
    notes: list[str] = []
    title = ""
    version, history = 1, []
    model = None
    pasted = G.extract_code(raw)
    editing = prev is not None and not pasted and args.get("edit") != "new" and (
        args.get("edit") == "change" or DI.edit(request, prev) or restore(request, prev) is not None)
    if editing:
        back = restore(request, prev)
        if back is not None:
            model, title, origin = back["model"], back["title"] or prev["title"], "restore"
        else:
            model, how = direct_edit(request, prev["model"])
            if model is not None:
                origin, title = "harness", prev["title"]
            else:
                model, title, notes, meta = compose(drawer, request, lang, prev_code=prev["code"])
                title = title or prev["title"]
        if model is None:
            raise ToolError(
                "this change could not be made to the diagram shown. Ask in one sentence what to change (a step to "
                "add, a box to rename, the direction); never write Mermaid, ASCII or a diagram in text"
            )
        version = prev["version"] + 1
        history = [*prev.get("history", []), {"code": prev["code"], "title": prev["title"]}]
        if not asked or asked not in ("orgchart", "flowchart") or model["kind"] != "flowchart":
            asked = prev["kind"] if model["kind"] == prev["model"]["kind"] else ""
    elif pasted:
        try:
            model, notes = G.parse(pasted)
        except G.DiagramError as e:
            raise ToolError(
                f"the Mermaid code the user pasted does not read ({e}). Say so in one sentence, name the line to fix "
                "and offer to rewrite it; never draw it in text"
            ) from None
        origin = "user"
        title = model.get("title") or ""
    else:
        model, title, notes, meta = compose(drawer, request, lang, kind=asked)
        if model is None:
            model, title = from_words(raw, asked, lang)
            origin = "rules"
        if model is None:
            raise ToolError(
                "Bird could not draw this diagram now. Ask in one sentence for its steps or boxes (e.g. « étapes : "
                "a, b, c »), or offer to try again; never write Mermaid, ASCII or a diagram in text"
            )
    if asked and G.KIND_NAMES["fr"].get(asked) and model["kind"] != ("flowchart" if asked == "orgchart" else asked):
        asked = ""  # the model drew another kind than the words named: the card names what it drew
    try:
        w = G.widget(model, lang=lang, title=title, asked=asked, version=version, history=history, origin=origin,
                     notes=notes)  # fmt: skip
    except ValueError:
        raise ToolError("the diagram is too large for a card; say so and offer a simpler one (fewer boxes)") from None
    ctx.step_info = {"widget": w, "origin": origin, "version": version, "kind": w["kind"],
                     "counts": w["counts"], "composer": meta}  # fmt: skip
    return result(w, lg)


def result(w: dict, lang: str) -> str:
    fr = lang != "en"
    lines = "\n".join("- " + x for x in w["outline"][:30])
    v = w["version"]
    if fr:
        out = (f"Schéma affiché à l'utilisateur sous ta réponse (ne cite pas cette note) : {w['alt']}"
               + (f" Version {v}." if v > 1 else "") + f"\nContenu :\n{lines}\n")  # fmt: skip
        if w["notes"]:
            out += "Bird a retiré du code ce qu'il ne dessine pas (liens, styles) ; dis-le en une phrase. "
        out += ("Présente le schéma en une à trois phrases (ce qu'il montre, un point d'attention), sans le recopier, "
                "sans code Mermaid, sans ASCII ni lien ; ne dis jamais que tu ne peux pas dessiner.")
    else:
        out = (f"Diagram shown to the user under your answer (do not quote this note): {w['alt']}"
               + (f" Version {v}." if v > 1 else "") + f"\nContent:\n{lines}\n")  # fmt: skip
        if w["notes"]:
            out += "Bird removed from the code what it does not draw (links, styles); say so in one sentence. "
        out += ("Present the diagram in one to three sentences (what it shows, one point to watch), without copying "
                "it, without Mermaid code, ASCII or links; never say you cannot draw.")
    return out
