"""Bird's diagrams (make_diagram): the Mermaid reader, the layout and its whitelist, the card, the intents and their
vetoes, the edits and versions (continuity), the tool with a fake composer and without a model."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from birds.harness import diagram as G
from birds.harness import diagram_intents as DI
from birds.harness.tools import diagram as T

FLOW = """flowchart TD
  A[Candidature reçue] --> B{CV retenu ?}
  B -- oui --> C[Entretien RH]
  B -- non --> R[Réponse négative]
  C --> D([Offre])
  D -.-> A"""
SEQ = """sequenceDiagram
  actor C as Client
  participant A as Application
  C->>A: Valide le panier
  alt Carte acceptée
    A-->>C: Confirmation
  else Refus
    A-->>C: Autre moyen
  end
  Note over C,A: 3-D Secure"""
GANTT = """gantt
  title Lancement
  dateFormat YYYY-MM-DD
  section Conception
    Cadrage :done, a1, 2027-01-04, 5d
    Maquettes :active, a2, after a1, 2w
  section Lancement
    Mise en ligne :milestone, after a2, 0d"""
MIND = """mindmap
  root((Déménagement))
    Cartons
      Cuisine
    Adresse
    Internet"""
ORG = "flowchart TD\n  D[Direction] --> M[Marketing]\n  D --> T[Technique]\n  D --> F[Finances]"


# ---------------------------------------------------------------- reading Mermaid


@pytest.mark.parametrize("code,kind", [(FLOW, "flowchart"), (SEQ, "sequence"), (GANTT, "gantt"), (MIND, "mindmap"),
                                       (ORG, "flowchart")])  # fmt: skip
def test_parse_and_round_trip(code, kind):
    model, notes = G.parse(code)
    assert model["kind"] == kind
    again, _ = G.parse(G.to_code(model))
    assert again == model  # the canonical code the app sends back reads as the same diagram


def test_flow_details():
    model, _ = G.parse(FLOW)
    ids = {n["id"]: n for n in model["nodes"]}
    assert ids["B"]["shape"] == "diamond" and ids["D"]["shape"] == "stadium"
    labels = {(e["a"], e["b"]): e.get("label", "") for e in model["edges"]}
    assert labels[("B", "C")] == "oui" and labels[("B", "R")] == "non"
    assert model["dir"] == "TD"


def test_gantt_dates_follow_dependencies():
    model, _ = G.parse(GANTT)
    tasks = [t for s in model["sections"] for t in s["tasks"]]
    cadrage, maquettes, launch = tasks
    assert cadrage["start"] == "2027-01-04" and maquettes["start"] == cadrage["end"]
    assert launch.get("milestone")


def test_links_and_styles_are_dropped_with_a_note():
    model, notes = G.parse(FLOW + '\n  click A "https://evil.example" _blank\n  style A fill:#f00')
    assert notes and "evil" not in json.dumps(model)


@pytest.mark.parametrize("bad", ["", "pie\n  \"a\" : 1", "flowchart TD\n" + "\n".join(f"  N{i} --> N{i + 1}"
                                                                                    for i in range(200))])  # fmt: skip
def test_unreadable_or_too_large_code_is_refused(bad):
    with pytest.raises(G.DiagramError):
        G.parse(bad)


def test_labels_are_plain_text():
    model, _ = G.parse('flowchart TD\n  A["<b>Gras</b> &amp; <script>x</script>"] --> B')
    label = model["nodes"][0]["label"]
    assert "<" not in label and ">" not in label and "&amp;" not in label


def test_extract_code_from_a_fence():
    assert G.extract_code("Dessine ça :\n```mermaid\n" + ORG + "\n```").startswith("flowchart TD")
    assert G.extract_code("fais un organigramme") == ""


# ---------------------------------------------------------------- the card


@pytest.mark.parametrize("code", [FLOW, SEQ, GANTT, MIND, ORG])
def test_widget_is_whitelisted_and_small(code):
    model, _ = G.parse(code)
    w = G.widget(model, lang="fr", title="Essai")
    assert w["type"] == "diagram" and G.check_nodes(w["nodes"])
    assert len(json.dumps(w, ensure_ascii=False, separators=(",", ":"))) <= G.MAX_BYTES
    assert 2 <= len(w["asks"]) <= 3 and all(a["label"] and a["prompt"] for a in w["asks"])
    assert w["source"]["license"] and "Mermaid" in w["source"]["syntax"]
    svg = G.to_svg(w["nodes"])
    assert "<svg xmlns" in svg and "<script" not in svg and "style=" not in svg and "href" not in svg
    assert w["alt"] and w["outline"]


def test_check_nodes_refuses_what_is_outside_the_whitelist():
    ok = ["svg", {"class": "dg"}, ["rect", {"x": "1", "y": "1", "width": "2", "height": "2"}]]
    assert G.check_nodes(ok)
    assert not G.check_nodes(["svg", {}, ["script", {}]])
    assert not G.check_nodes(["svg", {}, ["image", {"href": "https://x"}]])
    assert not G.check_nodes(["svg", {"style": "fill:red"}])
    assert not G.check_nodes(["svg", {"class": "url(javascript:x)"}])


def test_orgchart_is_named_as_such():
    model, _ = G.parse(ORG)
    assert G.is_tree(model) and G.shown_kind(model, "orgchart") == "orgchart"
    assert G.widget(model, asked="orgchart")["kind"] == "orgchart"


def test_versions_keep_the_earlier_code_and_fit():
    model, _ = G.parse(FLOW)
    hist = [{"code": FLOW, "title": f"v{i}"} for i in range(30)]
    w = G.widget(model, version=31, history=hist)
    assert 1 <= len(w["history"]) <= G.MAX_VERSIONS - 1 and w["version"] == 31


def test_layout_has_no_overlapping_boxes():
    model, _ = G.parse(FLOW)
    boxes = []

    def walk(n):
        if isinstance(n, list) and n and n[0] == "g" and "dg-node" in str(n[1].get("class", "")):
            boxes.append(n)
        for c in n[2:] if isinstance(n, list) else []:
            walk(c)

    walk(G.render(model, title="t", alt="a"))
    rects = []
    for b in boxes:
        shape = next((c for c in b[2:] if isinstance(c, list) and c[0] in ("rect", "polygon", "path")), None)
        if shape and shape[0] == "rect":
            a = shape[1]
            rects.append((float(a["x"]), float(a["y"]), float(a["width"]), float(a["height"])))
    for i, (x, y, w, h) in enumerate(rects):
        for x2, y2, w2, h2 in rects[i + 1:]:
            assert x + w <= x2 or x2 + w2 <= x or y + h <= y2 or y2 + h2 <= y


# ---------------------------------------------------------------- intents and vetoes


@pytest.mark.parametrize("text,kind", [
    ("fais un logigramme du processus de recrutement", "flowchart"),
    ("fais un organigramme de l'équipe commerciale", "orgchart"),
    ("fais un diagramme de séquence de la connexion", "sequence"),
    ("fais un diagramme de Gantt du projet", "gantt"),
    ("carte mentale du déménagement : cartons, adresse, internet", "mindmap"),
    ("draw a flowchart of the onboarding process", "flowchart"),
    ("make a mind map about remote work", "mindmap"),
])  # fmt: skip
def test_diagram_intent(text, kind):
    i = DI.diagram(text, "en" if text.startswith(("draw", "make")) else "fr")
    assert i is not None and i.tool == "make_diagram" and i.args["kind"] == kind


@pytest.mark.parametrize("text", [
    "comment faire un organigramme dans Word ?",
    "c'est quoi un diagramme de Gantt ?",
    "fais un diagramme en barres des ventes : janvier 120, février 135",
    "fais une présentation de 5 diapos avec un organigramme de l'équipe",
    "écris un script Python qui trace un organigramme avec graphviz",
    "fais un diagramme de Venn entre chats et chiens",
    "dessine-moi un mouton",
])  # fmt: skip
def test_diagram_near_misses(text):
    assert DI.diagram(text, "fr") is None


def test_canvas_arbitration_keeps_chat_diagrams_inline():
    assert DI.inline("fais un organigramme de l'équipe commerciale")
    assert not DI.inline("fais une page web avec un organigramme interactif")


# ---------------------------------------------------------------- edits and versions


def _prev(code=FLOW, version=1, history=None):
    return G.previous_diagram([{"role": "user", "content": "x"},
                               {"role": "assistant", "content": "y", "diagram": {"code": code, "title": "Recrutement",
                                                                                "version": version,
                                                                                "history": history or []}}])  # fmt: skip


def test_previous_diagram_reads_the_code_again():
    prev = _prev()
    assert prev["model"]["kind"] == "flowchart" and prev["title"] == "Recrutement"
    assert G.previous_diagram([{"role": "assistant", "content": "y", "diagram": {"code": "not mermaid"}}]) is None
    assert G.previous_diagram([{"role": "assistant", "content": "y"}]) is None


def test_edit_words():
    prev = _prev()
    assert DI.edit("ajoute une étape de validation", prev)
    assert DI.edit("renomme « Offre » en « Proposition »", prev)
    assert not DI.edit("merci !", prev) and not DI.edit("ajoute une étape", None)


def _ctx(request, prev=None, drawer=None):
    return SimpleNamespace(request=request, prev_diagram=prev, drawer=drawer, lang="fr", step_info=None)


def test_direction_change_needs_no_model():
    ctx = _ctx("affiche-le de gauche à droite", _prev())
    T.make_diagram({"subject": "x", "edit": "change"}, ctx)
    w = ctx.step_info["widget"]
    assert w["version"] == 2 and "flowchart LR" in w["code"] and w["history"][0]["code"].startswith("flowchart TD")
    assert ctx.step_info["origin"] == "harness"


def test_gantt_shift():
    ctx = _ctx("décale tout le planning d'une semaine", _prev(GANTT))
    T.make_diagram({"subject": "x", "edit": "change"}, ctx)
    assert "2027-01-11" in ctx.step_info["widget"]["code"]


def test_restore_an_earlier_version():
    v1 = "flowchart TD\n  A[Un] --> B[Deux]"
    prev = _prev(FLOW, version=2, history=[{"code": v1, "title": "v1"}])
    ctx = _ctx("reviens à la version 1", prev)
    T.make_diagram({"subject": "x", "edit": "change"}, ctx)
    w = ctx.step_info["widget"]
    assert w["version"] == 3 and "Un" in w["code"] and ctx.step_info["origin"] == "restore"


# ---------------------------------------------------------------- the tool


def test_composer_writes_the_code_the_harness_reads(monkeypatch):
    from birds.harness.tools import draw as D

    calls = []

    def fake(drawer, msgs, schema, max_tokens):
        calls.append(msgs)
        if len(calls) == 1:
            return {"title": "Recrutement", "code": "flowchart TD\n  A[Début --> "}, {}  # unreadable: one repair
        return {"title": "Recrutement", "code": ORG}, {}

    monkeypatch.setattr(D, "_call", fake)
    ctx = _ctx("fais l'organigramme de la direction", drawer={"llm": object(), "tok": object()})
    text = T.make_diagram({"subject": "direction", "kind": "orgchart"}, ctx)
    assert len(calls) == 2 and "ne se lit pas" in calls[1][-1]["content"]
    assert ctx.step_info["widget"]["kind"] == "orgchart"
    assert "Mermaid" in text and "flowchart" not in text  # the model is told never to write the code itself


def test_without_a_model_the_words_make_the_diagram():
    ctx = _ctx("schéma des étapes : réception, vérification, validation, paiement")
    T.make_diagram({"subject": "étapes", "kind": "flowchart"}, ctx)
    w = ctx.step_info["widget"]
    assert w["counts"]["nodes"] == 4 and ctx.step_info["origin"] == "rules"


def test_pasted_code_is_drawn_as_written():
    ctx = _ctx("dessine ce schéma :\n```mermaid\n" + SEQ + "\n```")
    T.make_diagram({"subject": "schéma"}, ctx)
    assert ctx.step_info["widget"]["kind"] == "sequence" and ctx.step_info["origin"] == "user"


def test_nothing_to_draw_is_a_tool_error():
    from birds.harness.guard import ToolError

    with pytest.raises(ToolError):
        T.make_diagram({"subject": "processus"}, _ctx("fais un logigramme du processus"))


def test_router_sends_an_edit_after_a_diagram():
    from birds.harness import router

    hist = [{"role": "user", "content": "fais un logigramme"},
            {"role": "assistant", "content": "Voici", "diagram": {"code": FLOW, "title": "R", "version": 1}}]
    d = router.regex_decision("ajoute une étape de validation", history=hist, lang="fr")
    assert d.tools()[:1] == ["make_diagram"] and d.modules[0].args.get("edit") == "change"
    assert "make_diagram" not in router.regex_decision("merci !", history=hist, lang="fr").tools()


def test_pairs_of_arrows_make_a_tree():
    model, _ = T.from_words("fais l'organigramme : Direction -> Marketing, Direction -> Technique, Direction -> Finances",
                            "orgchart")  # fmt: skip
    assert G.is_tree(model) and len(model["nodes"]) == 4 and model["dir"] == "TD"
