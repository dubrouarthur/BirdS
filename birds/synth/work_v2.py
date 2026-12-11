"""« Work » family of the Bird S retrain (docs/ROADMAP.md « Affinage ciblé », audit of 03/12/2026, families H, I, J,
K, M, P and the procedural parts of E/N/O): the work skills Bird runs with its harness, in the exact prompts the harness
sends and the exact answer formats it reads.

    .venv/bin/python scripts/build_work_v2.py --out out/work_v2 [--seed 0 --scale 1.0]

Sub-families (task tag in the record, target count at scale 1, ``TARGETS``):

- ``edit_intent``      the design EditIntent call (birds/canvas/intent.py): colours, fonts, themes, density, layouts,
                       components, add / delete / move / rename, on many generated decks and documents; « la diapo 3 »
                       is the third slide the person sees (the cover is slide 1);
- ``canvas_patch``     the main model's patch of an open deck or document (birds/canvas/turn.py PATCH, the numbers the
                       person sees in the prompt): adds with the person's own figures, renames, moves, trims, cover title,
                       compound asks; 1/3 with a reasoning trace that maps the number said to the block;
- ``canvas_route``     the router's ``canvas`` field with a deliverable open (edit | new | none, the team for a deep
                       research);
- ``draw_compose``     the drawing composer (birds/harness/tools/draw.py): the scene as named fields, never coordinates;
- ``draw_edit``        edits of a drawing as operations on the scene sent back (at most 600, many distinct targets);
- ``chart_make``       the full loop: the person's figures → ``make_chart`` (the type that fits: line for a series in
                       time, donut for parts of a whole, bars to compare) → the harness's note → 1 to 3 sentences that
                       comment the chart with its own numbers; 1/3 with reasoning;
- ``chart_edit``       ``edit_chart`` calls under the chart just shown (colours, order, type, labels, values) and the
                       router keeping make_chart, plus lookalike requests that are no chart edit;
- ``data_plan``        the data planner (birds/harness/analysis/planner.py) on generated tables of nine shapes;
- ``workbook``         the workbook planner (birds/harness/workbook/planner.py) on generated .xlsx workbooks:
                       patches (format, freeze, sort, dedupe, conditional format, lists, totals), queries, audits,
                       explanations and « none »;
- ``memory``           the memory extraction (birds/harness/memory.py): stable notes only, nothing from a message that
                       holds sensitive data, no order ever kept; and the classification of a typed note;
- ``codekit``          the code kit picker (birds/canvas/codekit);
- ``code_pictures``    the pictures of a code page (birds/canvas/codemedia.py): one per real thing shown, none for a
                       form, figures or contact;
- ``research_first``   the router's ``office`` decision with a real subject to research before writing
                       (``subject``, ``research``), and none for the person's own material or fiction;
- ``places_ask``       « autour de moi » with no known position: one short question, no place suggested;
- ``brief_call``       ``get_brief`` calls (place, day, markets); 30 % with reasoning;
- ``card_call``        ``lookup_entity`` for an encyclopedia entry (a breed, a species, a landmark); 30 % with reasoning;
- ``ledger``           the « Mes comptes » planner (birds/harness/analysis/ledger_planner.py) on an attached FEC: one
                       intent of nine, follow-ups and hints the rules get wrong (birds/synth/ledger_examples.py).

Every example is validated before it is kept, by the harness's own checks (``intent.check`` + ``intent.apply``,
``patch.parse_patch`` + ``patch.apply_all`` and the intended effect, ``draw.apply_ops``, ``normalize_chart`` and the
real ``make_chart`` tool, ``chartedit.apply_edit``, ``planner.check`` + ``run_query``, ``workbook planner.check``,
``memory.validate``, ``codekit.check``, ``codemedia.check``, ``catalog.check_args`` + the router's grounding), then by
``validate`` (record schema, JSON answers, brand rules, no CJK, no invented figure in a chart comment). Requests are
deduplicated (accents and case folded) and pass the contamination gate (``work_contam.Gate``): no evaluation or bench
item, nor a near copy, ever enters training.

The parts that need written prose (versioned rewrites with next steps, cited answers after a tool, morning brief and
card answers, chips, locale-independent code) are teacher work: ``work_v2_teacher.py``, run by
``scripts/teacher_gen.py --family work`` on an open-weight model served on OVHcloud.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from birds.synth import work_v2_banks as K
from birds.synth.ledger_examples import gen_ledger

ROOT = Path(__file__).resolve().parents[2]
SOURCE, LICENSE, FAMILY = "bird_work_v2", "apache-2.0", "work"
NOW = datetime(2026, 12, 3, 9, 0, tzinfo=ZoneInfo("Europe/Paris"))

TARGETS = {
    "edit_intent": 2000,
    "canvas_patch": 1500,
    "canvas_route": 1000,
    "draw_compose": 1400,
    "draw_edit": 600,
    "chart_make": 1500,
    "chart_edit": 1000,
    "data_plan": 1500,
    "workbook": 2000,
    "workbook_look": 200,  # read before acting: find a label the map does not show, then plan (look.py)
    "memory": 1600,
    "codekit": 500,
    "code_pictures": 600,
    "research_first": 700,
    "places_ask": 280,
    "brief_call": 200,  # bounded by the bank of towns × phrasings; the teacher widens it
    "card_call": 120,  # bounded by the bank of entries
    "ledger": 150,  # « Mes comptes »: the FEC planner's intent (birds/synth/ledger_examples.py)
}
MAX_PER_ASK = 3  # the same words on at most 3 different documents, charts or tables
EVAL_SHARE = 0.04  # a slice of every sub-family, by request hash, written to eval.jsonl
_CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯]")
_BRAND = re.compile(r"(?i)\b(?:qwen|llama|mistral|gemma|gpt-?\d|openai|anthropic|claude(?!\s+(?:monet|debussy|chabrol|nougaro))|gpu|h100|l40s|a100|nvidia|"
                    r"cuda|ovh\w*)\b")  # never the base model, hardware or where Bird runs


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def fold(text: object) -> str:
    from birds.synth.work_contam import fold as f

    return f(text)


def _btm():
    """scripts/build_tools_mix.py (its slot lists and record helpers), importable from here."""
    for p in (str(ROOT), str(ROOT / "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import build_tools_mix

    return build_tools_mix


def record(sub: str, task: str, lang: str, messages: list[dict], *, thinking: bool = False, tools=None,
           template: str = "") -> dict:  # fmt: skip
    rec = {"id": f"{SOURCE}-{sub}-pending", "source": SOURCE, "license": LICENSE, "lang": lang, "task": task, "thinking": thinking,
           "family": FAMILY, "sub": sub, "template": template or sub, "messages": messages}  # fmt: skip
    if tools:
        rec["tools"] = tools
    return rec


def elide(text: str) -> str:
    """French elisions a template fill breaks: « de un » → « d'un », « de le » → « du », « que il » → « qu'il »."""
    text = re.sub(r"\b([Dd])e (une?|[aeiouéèêh]\w*)\b", lambda m: f"{m.group(1)}'{m.group(2)}" if m.group(2) not in
                  ("haut", "hausse", "hêtre") else m.group(0), text)  # fmt: skip
    text = re.sub(r"\b([Dd])e le\b", lambda m: "du" if m.group(1) == "d" else "Du", text)
    text = re.sub(r"\b([Dd])e les\b", lambda m: "des" if m.group(1) == "d" else "Des", text)
    text = re.sub(r"\b([Àà]) le\b", "au", text)
    text = re.sub(r"\b([Àà]) les\b", "aux", text)
    return re.sub(r"\b([Qq]u)e (il|elle|on|un|une)\b", r"\1'\2", text)


def _fill(text: str, values: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]), text)


def _num_fr(v: float) -> str:
    """1 200, 14,5 (French), the way a person types a figure."""
    if float(v).is_integer():
        return f"{int(v):,}".replace(",", " ") if abs(v) >= 1000 else str(int(v))
    return f"{v:.1f}".replace(".", ",")


def _num_en(v: float) -> str:
    if float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:.1f}"


# ================================================================ decks and documents
def _block_text(title: str, kind: str, items: list[str], lang: str) -> str:
    sep = " : " if lang == "fr" else ": "
    items = [re.sub(r"\s*:\s*", sep, i, count=1) if kind in ("timeline", "cards") else i for i in items]
    head = f"# {title}\n"
    if kind == "kpi":
        return head + "::: kpi\n" + "\n".join(items) + "\n:::\n"
    if kind == "timeline":
        return head + "::: timeline\n" + "\n".join(items) + "\n:::\n"
    if kind == "compare":
        return head + "::: compare\n" + "\n".join(items) + "\n:::\n"
    if kind == "cards":
        return head + "::: cards\n" + "\n".join(items) + "\n:::\n"
    if kind == "steps" and all(":" in i for i in items):
        return head + "::: steps\n" + "\n".join(items) + "\n:::\n"
    if kind == "quote":
        return head + "> " + items[0] + "\n"
    return head + "\n".join("- " + i for i in items) + "\n"


def make_doc(rng: random.Random, lang: str, kind: str) -> dict:
    """A deck or a document on one of the bank's subjects: its sections in order, some left out (3 to 8 blocks)."""
    from birds.canvas import dsl

    title, subtitle, sections = rng.choice(K.DOC_TOPICS_FR if lang == "fr" else K.DOC_TOPICS_EN)
    keep = sorted(rng.sample(range(len(sections)), rng.randint(min(3, len(sections)), len(sections))))
    body = "".join(_block_text(*sections[i], lang) + "\n" for i in keep)
    head = f"---\ntitle: {title}\nsubtitle: {subtitle}\n---\n" if kind == "deck" else f"---\ntitle: {title}\n---\n"
    doc = dsl.parse(head + body, kind, lang)
    return doc


def _unit(doc: dict, lang: str, plural: bool = False) -> str:
    if doc.get("kind") == "deck":
        return ("slides" if plural else "slide") if lang == "en" else ("diapos" if plural else "diapo")
    return ("sections" if plural else "section") if lang == "en" else ("sections" if plural else "section")


def _shown(doc: dict) -> list[tuple[int, dict]]:
    """(number the person sees, block) for every block."""
    from birds.canvas import patch

    return [(patch.shown_no(doc, i), b) for i, b in enumerate(doc.get("blocks") or [])]


# ================================================================ edit_intent
_HEX = ["#1E3A8A", "#0F766E", "#B45309", "#9D174D", "#4338CA", "#15803D", "#C2410C", "#0369A1", "#6D28D9", "#BE123C",
        "#065F46", "#7C2D12", "#1F2937", "#0E7490", "#A16207", "#86198F", "#334155", "#166534"]  # fmt: skip
_NAMED = {"fr": ["bleu", "vert", "rouge", "orange", "violet", "rose", "gris", "bordeaux", "turquoise", "jaune", "noir",
                 "marron", "bleu marine"],
          "en": ["blue", "green", "red", "orange", "purple", "pink", "grey", "teal", "navy", "yellow", "black",
                 "brown", "burgundy"]}  # fmt: skip
_FONTS = ["Inter", "Poppins", "Source Serif 4", "Georgia", "Carlito"]
_THEMES = {"fr": [("Nuit", "night"), ("Forêt", "forest"), ("Chaleureux", "warm"), ("Moderne", "modern"),
                  ("Corporate", "corporate")],
           "en": [("Night", "night"), ("Forest", "forest"), ("Warm", "warm"), ("Modern", "modern"),
                  ("Corporate", "corporate")]}  # fmt: skip
_COMP_DECK = {"fr": [("une frise", "timeline"), ("des cartes", "cards"), ("un tableau", "table"), ("des étapes", "steps"),
                     ("une citation", "quote"), ("une comparaison", "compare"), ("des chiffres clés", "kpi"),
                     ("une jauge", "gauge"), ("un graphique", "chart")],
              "en": [("a timeline", "timeline"), ("cards", "cards"), ("a table", "table"), ("steps", "steps"),
                     ("a quote", "quote"), ("a comparison", "compare"), ("key figures", "kpi"), ("a gauge", "gauge"),
                     ("a chart", "chart")]}  # fmt: skip
_COMP_DOC = {"fr": [("une frise", "timeline"), ("un tableau", "table"), ("un encadré", "callout"), ("une liste", "list"),
                    ("des étapes", "steps"), ("une citation", "quote"), ("une FAQ", "faq")],
             "en": [("a timeline", "timeline"), ("a table", "table"), ("a callout", "callout"), ("a list", "list"),
                    ("steps", "steps"), ("a quote", "quote"), ("an FAQ", "faq")]}  # fmt: skip
_ADD_DECK = {"fr": [("une diapo tarifs", "pricing"), ("une diapo équipe", "team"), ("une jauge", "gauge"),
                    ("une frise chronologique", "timeline"), ("une diapo de chiffres clés", "kpi"),
                    ("une diapo comparaison", "compare")],
             "en": [("a pricing slide", "pricing"), ("a team slide", "team"), ("a gauge", "gauge"),
                    ("a timeline slide", "timeline"), ("a key figures slide", "kpi"), ("a comparison slide", "compare")]}
_ADD_DOC = {"fr": [("une section tarifs", "pricing"), ("une FAQ", "faq"), ("un tableau", "table"), ("une frise", "timeline"),
                   ("un encadré à retenir", "callout")],
            "en": [("a pricing section", "pricing"), ("an FAQ", "faq"), ("a table", "table"), ("a timeline", "timeline"),
                   ("a key takeaway box", "callout")]}  # fmt: skip
_LAYOUTS_DECK = {"fr": [("en deux colonnes", "columns"), ("avec l'image à gauche", "image-left"),
                        ("avec l'image à droite", "image-right"), ("en image pleine page", "image-full")],
                 "en": [("in two columns", "columns"), ("with the picture on the left", "image-left"),
                        ("with the picture on the right", "image-right"), ("as a full-page picture", "image-full")]}
# (lang, kinds, phrasings, intent builder) ; slots: {hex} {named} {font} {theme} {n} {m} {comp} {add} {lay} {title} {new}
EI_TEMPLATES = [
    ("fr", "dd", ["Mets la couleur principale en {hex}", "Accent {hex} sur tout le livrable", "Prends {hex} comme couleur",
                  "Je voudrais du {hex} à la place de la couleur actuelle", "Couleur d'accent : {hex}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["hex"]}}),
    ("fr", "dd", ["Passe les couleurs en {named}", "Mets du {named} partout", "Je préfère le {named} comme couleur",
                  "Change la couleur d'accent pour du {named}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["named_hex"]}}),
    ("fr", "dd", ["Utilise la police {font}", "Change la typo pour {font}", "Tout en {font} s'il te plaît",
                  "Je veux la police {font} pour les titres et le texte"],
     lambda v: {"action": "restyle", "target": "all", "style": {"font": v["font"]}}),
    ("fr", "dd", ["Couleur {hex} et police {font}", "Prends {hex} avec la police {font}",
                  "Police {font}, accent {hex}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["hex"], "font": v["font"]}}),
    ("fr", "dd", ["Passe au thème {theme}", "Applique le thème {theme}", "Mets le thème {theme}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"base": v["theme_c"]}}),
    ("fr", "dd", ["Aère la mise en page", "Plus d'espace entre les éléments, c'est trop serré",
                  "Un rendu plus épuré stp", "Rends l'ensemble plus aéré"],
     lambda v: {"action": "restyle", "target": "all", "style": {"density": "airy"}}),
    ("fr", "dd", ["Resserre la mise en page", "Plus compact, il y a trop de vide", "Une mise en page plus dense"],
     lambda v: {"action": "restyle", "target": "all", "style": {"density": "compact"}}),
    ("fr", "d", ["Passe la diapo {n} {lay}", "Diapo {n} : mise en page {lay}", "Sur la diapo {n}, mets-la {lay}",
                 "La diapositive {n} {lay} stp"],
     lambda v: {"action": "relayout", "target": v["bid"], "layout": v["lay_c"]}),
    ("fr", "o", ["Passe la section {n} en deux colonnes", "Section {n} sur deux colonnes"],
     lambda v: {"action": "relayout", "target": v["bid"], "layout": "columns"}),
    ("fr", "d", ["Transforme la diapo {n} en {comp}", "Fais de la diapo {n} {comp}", "Diapo {n} sous forme {de_comp}",
                 "Présente « {title} » sous forme {de_comp}", "Change la partie {title} en {comp}"],
     lambda v: {"action": "component", "target": v["bid"], "component": v["comp_c"]}),
    ("fr", "o", ["Transforme la section {n} en {comp}", "Présente la section {n} sous forme {de_comp}",
                 "Mets la partie « {title} » sous forme {de_comp}"],
     lambda v: {"action": "component", "target": v["bid"], "component": v["comp_c"]}),
    ("fr", "d", ["Ajoute {add} à la fin", "Rajoute {add} en dernier", "Mets {add} tout à la fin"],
     lambda v: {"action": "add", "after": "end", "component": v["add_c"]}),
    ("fr", "d", ["Ajoute {add} après la diapo {n}", "Insère {add} juste après la diapo {n}"],
     lambda v: {"action": "add", "after": v["bid"], "component": v["add_c"]}),
    ("fr", "o", ["Ajoute {add} à la fin du document", "Insère {add} après la section {n}"],
     lambda v: {"action": "add", "after": v["after"], "component": v["add_c"]}),
    ("fr", "d", ["Enlève la diapo {n}, elle ne sert à rien", "Supprime la diapositive {n} sur « {title} »",
                 "On peut retirer la diapo « {title} »", "Vire la diapo {n} stp"],
     lambda v: {"action": "delete", "target": v["bid"]}),
    ("fr", "o", ["Supprime la section {n}", "Retire la partie « {title} »"],
     lambda v: {"action": "delete", "target": v["bid"]}),
    ("fr", "d", ["Déplace la diapo {n} juste après la diapo {m}", "Mets la diapo {n} après la {m}",
                 "La diapo « {title} » doit venir après la diapo {m}"],
     lambda v: {"action": "move", "target": v["bid"], "after": v["after_m"]}),
    ("fr", "dd", ["Renomme la {unit} {n} en « {new} »", "Change le titre de la {unit} {n} : « {new} »",
                  "Titre de la {unit} {n} : {new}"],
     lambda v: {"action": "rename", "target": v["bid"], "what": v["new"]}),
    ("fr", "dd", ["Raccourcis la {unit} {n}", "Développe la {unit} {n} avec plus de détails",
                  "Réécris la partie « {title} » plus simplement", "Traduis la {unit} {n} en anglais"],
     lambda v: {"action": "other", "target": v["bid"]}),
    ("en", "dd", ["Make the main colour {hex}", "Use {hex} as the accent everywhere", "Accent colour: {hex}",
                  "I'd like {hex} instead of the current colour"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["hex"]}}),
    ("en", "dd", ["Switch the colours to {named}", "Use {named} as the accent colour", "I prefer {named} for the accent"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["named_hex"]}}),
    ("en", "dd", ["Use the {font} font", "Switch the typeface to {font}", "Everything in {font} please"],
     lambda v: {"action": "restyle", "target": "all", "style": {"font": v["font"]}}),
    ("en", "dd", ["Colour {hex} and the {font} font", "Go with {hex} and {font}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["hex"], "font": v["font"]}}),
    ("en", "dd", ["Switch to the {theme} theme", "Apply the {theme} theme"],
     lambda v: {"action": "restyle", "target": "all", "style": {"base": v["theme_c"]}}),
    ("en", "dd", ["Give it more breathing room", "A cleaner, airier layout please", "Too cramped, add some space"],
     lambda v: {"action": "restyle", "target": "all", "style": {"density": "airy"}}),
    ("en", "dd", ["Tighten the layout", "Make it more compact, there is too much white space"],
     lambda v: {"action": "restyle", "target": "all", "style": {"density": "compact"}}),
    ("en", "d", ["Put slide {n} {lay}", "Slide {n} {lay} please", "Lay out slide {n} {lay}"],
     lambda v: {"action": "relayout", "target": v["bid"], "layout": v["lay_c"]}),
    ("en", "d", ["Turn slide {n} into {comp}", "Show slide {n} as {comp}", "Make the « {title} » slide {comp}"],
     lambda v: {"action": "component", "target": v["bid"], "component": v["comp_c"]}),
    ("en", "o", ["Turn section {n} into {comp}", "Show the « {title} » part as {comp}"],
     lambda v: {"action": "component", "target": v["bid"], "component": v["comp_c"]}),
    ("en", "d", ["Add {add} at the end", "Append {add}", "Add {add} right after slide {n}"],
     lambda v: {"action": "add", "after": v["after"], "component": v["add_c"]}),
    ("en", "o", ["Add {add} at the end of the document", "Insert {add} after section {n}"],
     lambda v: {"action": "add", "after": v["after"], "component": v["add_c"]}),
    ("en", "d", ["Drop slide {n}, we don't need it", "Delete the « {title} » slide", "Get rid of slide {n}"],
     lambda v: {"action": "delete", "target": v["bid"]}),
    ("en", "d", ["Move slide {n} right after slide {m}", "Slide « {title} » should come after slide {m}"],
     lambda v: {"action": "move", "target": v["bid"], "after": v["after_m"]}),
    ("en", "dd", ["Rename {unit} {n} to « {new} »", "Change the title of {unit} {n} to « {new} »"],
     lambda v: {"action": "rename", "target": v["bid"], "what": v["new"]}),
    ("en", "dd", ["Shorten {unit} {n}", "Expand {unit} {n} with more detail", "Rewrite the « {title} » part more simply"],
     lambda v: {"action": "other", "target": v["bid"]}),
]  # fmt: skip


def _ei_values(rng, lang: str, doc: dict, phrasing: str) -> dict | None:
    from birds.canvas import brand

    deck = doc["kind"] == "deck"
    shown = _shown(doc)
    if len(shown) < 3:
        return None
    n, b = rng.choice(shown)
    m, bm = rng.choice([x for x in shown if x[1]["id"] != b["id"]])
    comp_bank = (_COMP_DECK if deck else _COMP_DOC)[lang]
    add_bank = (_ADD_DECK if deck else _ADD_DOC)[lang]
    v = {"hex": rng.choice(_HEX), "font": rng.choice(_FONTS), "n": n, "m": m, "bid": b["id"], "title": b["title"],
         "unit": _unit(doc, lang), "after_m": bm["id"], "new": rng.choice(K.NEW_TITLES_FR if lang == "fr" else
                                                                           K.NEW_TITLES_EN)}  # fmt: skip
    v["theme"], v["theme_c"] = rng.choice(_THEMES[lang])
    v["comp"], v["comp_c"] = rng.choice(comp_bank)
    v["de_comp"] = elide("de " + re.sub(r"^(?:une |un |des |l')", "", v["comp"]))
    v["add"], v["add_c"] = rng.choice(add_bank)
    v["lay"], v["lay_c"] = rng.choice(_LAYOUTS_DECK[lang])
    v["named"] = rng.choice(_NAMED[lang])
    v["after"] = b["id"] if re.search(r"\{n\}", phrasing) else "end"
    if "{named}" in phrasing:
        text = phrasing.replace("{named}", v["named"])
        named = [h for w, h in brand.extract(text)["named"] if fold(w) == fold(v["named"])]
        if not named:
            return None
        v["named_hex"] = named[0]
    if "{m}" in phrasing and bm["id"] == b["id"]:
        return None
    return v


def gen_edit_intent(rng):
    from birds.canvas import intent as I

    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        kinds, phrasings, make = rng.choice([(k, p, f) for lg, k, p, f in EI_TEMPLATES if lg == lang])
        kind = {"d": "deck", "o": "doc", "dd": rng.choice(["deck", "doc"])}[kinds]
        doc = make_doc(rng, lang, kind)
        phrasing = rng.choice(phrasings)
        v = _ei_values(rng, lang, doc, phrasing)
        if v is None:
            continue
        words = _fill(phrasing, v)
        target = make(v)
        got, _ = I.check(target, doc, words)
        if got is None:
            continue
        compact = {k: x for k, x in got.items() if x not in ("", {}, None)}
        compact = {"action": compact.pop("action"), **compact}
        want = {"action": target["action"], **{k: x for k, x in target.items() if k != "action"}}
        if compact != want:
            continue  # the live check would change the label: never taught
        if target["action"] != "other" and not I.apply(got, doc, words, lang).applied:
            continue  # the harness could not apply it on this document
        msgs = I.messages(words, doc, lang) + [{"role": "assistant", "content": I._dump(compact)}]
        yield words, record("edit_intent", "edit_intent", lang, msgs, template=f"ei_{target['action']}_{kind}")


# ================================================================ canvas_patch (main model, PATCH prompt)
def _patch_prompt(words: str, doc: dict, lang: str) -> str:
    from birds.canvas import dsl, turn

    return words + "\n\n" + turn.PATCH[lang].format(outline=dsl.outline(doc), numbers=turn.numbering(doc, lang))


def _system(lang: str, rng) -> str:
    """The runtime system message: Bird's persona, sometimes the person's own preferences, then the date line."""
    from birds.sources.identity import DEFAULT_SYSTEM

    out = DEFAULT_SYSTEM[lang]
    if rng.random() < 0.15:
        from birds.harness import personal

        notes = rng.sample(K.MEM_STABLE, 2)
        p = {"notes": [{"kind": n[0], "text": n[2] if lang == "fr" else n[4]} for n in notes]}
        block = personal.block(p, lang)
        if block:
            out += "\n\n" + block
    day = NOW.replace(day=rng.randint(1, 28), month=rng.randint(1, 12))
    wd_fr = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
    mo_fr = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre")  # fmt: skip
    if lang == "en":
        out += f"\n\nToday: {day.strftime('%A')} {day.day} {day.strftime('%B')} {day.year} (Europe/Paris)."
    else:
        out += f"\n\nDate du jour : {wd_fr[day.weekday()]} {day.day} {mo_fr[day.month - 1]} {day.year} (Europe/Paris)."
    return out


def _block_body(b: dict) -> str:
    """The block in the document's format, without its tag line (what the model rewrites under @replace)."""
    from birds.canvas import dsl

    return dsl.block_dsl(b, ids=False).strip()


_PATCH_ASKS = {
    "fr": {
        "add": ["Ajoute après la {u} {n} une {u} « {t} » {extra}", "Insère une {u} « {t} » juste après la {u} {n}, {extra}",
                "Après la {u} {n}, rajoute une {u} « {t} » {extra}"],
        "add_end": ["Ajoute tout à la fin une {u} « {t} » {extra}", "Termine par une {u} « {t} » {extra}"],
        "rename": ["Le titre de la {u} {n} devrait être « {new} »", "Remplace le titre de la {u} {n} par « {new} »",
                   "Appelle plutôt la {u} {n} « {new} »"],
        "trim": ["Sur la {u} {n}, garde seulement les {k} premiers points", "Ne garde que {k} points sur la {u} {n}",
                 "La {u} {n} est trop chargée : seulement ses {k} premiers points"],
        "bullet": ["Ajoute « {pt} » dans la liste de la {u} {n}", "Rajoute le point « {pt} » à la {u} {n}",
                   "Sur la {u} {n}, ajoute aussi : {pt}"],
        "move": ["Fais passer la {u} {n} juste après la {u} {m}", "La {u} {n} irait mieux après la {u} {m}",
                 "Remonte la {u} {n} pour la mettre après la {u} {m}"],
        "cover": ["Le titre de la couverture doit être « {new} »", "Change le grand titre en « {new} »",
                  "Sur la page de garde, mets « {new} » comme titre"],
        "subtitle": ["Mets « {sub} » en sous-titre", "Sous-titre de la couverture : {sub}"],
        "compound": ["Supprime la {u} {n} et renomme la {u} {m} en « {new} »",
                     "Enlève la {u} {n}, puis appelle la {u} {m} « {new} »"],
    },
    "en": {
        "add": ["After {u} {n}, add a {u} called « {t} » {extra}", "Insert a « {t} » {u} right after {u} {n}, {extra}"],
        "add_end": ["Add a final {u} « {t} » {extra}", "Finish with a « {t} » {u} {extra}"],
        "rename": ["{U} {n} should be titled « {new} »", "Replace the title of {u} {n} with « {new} »"],
        "trim": ["On {u} {n}, keep only the first {k} points", "{U} {n} is too busy: just its first {k} points"],
        "bullet": ["Add « {pt} » to the list on {u} {n}", "On {u} {n}, also add: {pt}"],
        "move": ["Move {u} {n} so it comes right after {u} {m}", "{U} {n} would fit better after {u} {m}"],
        "cover": ["The cover title should be « {new} »", "Change the main title to « {new} »"],
        "subtitle": ["Put « {sub} » as the subtitle", "Cover subtitle: {sub}"],
        "compound": ["Delete {u} {n} and rename {u} {m} to « {new} »"],
    },
}  # fmt: skip
_POINTS = {"fr": ["Un point d'étape chaque mois", "Un référent par équipe", "Un budget à valider en janvier",
                  "Une enquête de satisfaction", "Un tableau de bord partagé", "Une formation pour les managers"],
           "en": ["A monthly check-in", "One owner per team", "A budget to approve in January",
                  "A satisfaction survey", "A shared dashboard", "Training for managers"]}  # fmt: skip
_SUBTITLES = {"fr": ["Point d'étape de décembre", "Version pour le comité", "Document de travail", "Synthèse 2026"],
              "en": ["December update", "Board version", "Working draft", "2026 summary"]}  # fmt: skip
_THINK_PATCH = {
    "fr": "La personne parle de la {u} {n} : {map}. C'est le bloc [{bid}] « {title} ». {plan}",
    "en": "The person means {u} {n}: {map}. That is block [{bid}] « {title} ». {plan}",
}
_MAP = {"fr": {"deck": "la couverture est la diapo 1, donc la diapo {n} est le bloc n° {i}",
               "doc": "les sections sont numérotées à partir de 1, donc la section {n} est le bloc n° {i}"},
        "en": {"deck": "the cover is slide 1, so slide {n} is block number {i}",
               "doc": "sections start at 1, so section {n} is block number {i}"}}  # fmt: skip


_PLAIN_PLAN = {
    "fr": {"add_end": "Ajout en fin de livrable : la nouvelle {u} va après le dernier bloc [{last}], avec seulement "
                      "les éléments donnés dans la demande.",
           "cover": "Le titre de la couverture n'est pas un bloc : une seule ligne @title suffit, rien d'autre ne change.",
           "subtitle": "Le sous-titre est sur la couverture : une seule ligne @subtitle, aucun bloc réécrit.",
           "add": "J'ajoute la nouvelle {u} à l'endroit demandé avec les seuls éléments donnés.",
           "rename": "Je réécris le bloc visé avec son nouveau titre et le même contenu.",
           "trim": "Je réécris le bloc visé avec ses premiers points seulement.",
           "bullet": "J'ajoute le point à la liste du bloc visé sans toucher au reste.",
           "move": "Je déplace le bloc sans le réécrire.", "compound": "Deux opérations : la suppression, puis le "
                                                                       "renommage avec le même contenu."},
    "en": {"add_end": "Added at the end: the new {u} goes after the last block [{last}], with only what the request "
                      "gives.",
           "cover": "The cover title is not a block: one @title line is enough, nothing else changes.",
           "subtitle": "The subtitle is on the cover: one @subtitle line, no block rewritten.",
           "add": "I add the new {u} where asked, with only what the request gives.",
           "rename": "I rewrite the block with its new title and the same content.",
           "trim": "I rewrite the block with its first points only.",
           "bullet": "I add the point to the block's list and change nothing else.",
           "move": "I move the block without rewriting it.", "compound": "Two operations: the deletion, then the "
                                                                        "rename with the same content."},
}  # fmt: skip


def _patch_case(rng, lang: str, doc: dict) -> tuple[str, str, str, callable, str] | None:
    """(words, patch text, op name, check(new_doc) -> bool, reasoning plan) or None."""
    shown = _shown(doc)
    if len(shown) < 3:
        return None
    en = lang == "en"
    op = rng.choice(["add", "add", "add_end", "rename", "trim", "bullet", "bullet", "move", "cover", "subtitle",
                     "compound"] if doc["kind"] == "deck" else ["add", "add", "add_end", "rename", "trim", "bullet",
                                                                 "move", "compound"])  # fmt: skip
    (n, b), (m, bm) = rng.sample(shown, 2)
    u = _unit(doc, lang)
    v = {"u": u, "U": u[:1].upper() + u[1:], "n": n, "m": m,
         "new": rng.choice(K.NEW_TITLES_FR if not en else K.NEW_TITLES_EN),
         "sub": rng.choice(_SUBTITLES[lang]), "pt": rng.choice(_POINTS[lang]), "k": 2}  # fmt: skip
    phr = rng.choice(_PATCH_ASKS[lang][op])
    if op in ("add", "add_end"):
        title, kind, extra, items = rng.choice(K.ADD_SECTIONS_EN if en else K.ADD_SECTIONS_FR)
        nums = {"a": rng.choice([12, 35, 48, 120, 260, 1400]), "p": rng.choice([4, 8, 12, 15, 22]),
                "b": rng.choice([900, 2400, 5000]), "n1": rng.choice(K.FIRST_NAMES), "n2": rng.choice(K.FIRST_NAMES)}
        if nums["n1"] == nums["n2"]:
            return None
        v["t"], v["extra"] = title, _fill(extra, nums)
        words = _fill(phr, v)
        block = _block_text(title, kind, [_fill(i, nums) for i in items], lang).strip()
        if any(fold(blk["title"]) == fold(title) for blk in doc["blocks"]):
            return None
        anchor = f"@after {b['id']}" if op == "add" else f"@after {doc['blocks'][-1]['id']}"
        text = f"{anchor}\n{block}"
        nb = len(doc["blocks"])
        pos = (doc["blocks"].index(b) + 1) if op == "add" else nb

        def ok(new, title=title, pos=pos, nb=nb):
            return len(new["blocks"]) == nb + 1 and new["blocks"][pos]["title"] == title

        where = (f"je l'insère après [{b['id']}]" if not en else f"I insert it after [{b['id']}]") if op == "add" else \
            ("je l'ajoute après le dernier bloc" if not en else "I add it after the last block")  # fmt: skip
        plan = (f"La nouvelle {u} reprend seulement les éléments donnés dans la demande ; {where}." if not en else
                f"The new {u} uses only what the request gives; {where}.")  # fmt: skip
        return words, text, op, ok, plan if op == "add" else None
    if op == "rename":
        words = _fill(phr, v)
        body = _block_body(b).split("\n", 1)
        text = f"@replace {b['id']}\n# {v['new']}" + ("\n" + body[1] if len(body) > 1 else "")

        def ok(new, bid=b["id"], t=v["new"], parts=b["parts"]):
            nbk = next((x for x in new["blocks"] if x["id"] == bid), None)
            return nbk is not None and nbk["title"] == t and len(nbk["parts"]) == len(parts)

        plan = ("Je réécris ce bloc avec le nouveau titre et le même contenu." if not en else
                "I rewrite this block with the new title and the same content.")  # fmt: skip
        return words, text, op, ok, plan
    if op in ("trim", "bullet"):
        lst = next((p for p in b["parts"] if p.get("t") == "list"), None)
        if lst is None or len(b["parts"]) != 1 or (op == "trim" and len(lst["items"]) < 3):
            return None
        items = lst["items"][:2] if op == "trim" else lst["items"] + [v["pt"]]
        if op == "bullet" and any(fold(i) == fold(v["pt"]) for i in lst["items"]):
            return None
        words = _fill(phr, v)
        text = f"@replace {b['id']}\n# {b['title']}\n" + "\n".join("- " + i for i in items)

        def ok(new, bid=b["id"], items=items):
            nbk = next((x for x in new["blocks"] if x["id"] == bid), None)
            return nbk is not None and [p.get("items") for p in nbk["parts"]] == [items]

        plan = ("Je réécris ce bloc avec ses deux premiers points seulement." if op == "trim" and not en else
                "I rewrite this block with its first two points only." if op == "trim" else
                f"J'ajoute « {v['pt']} » à la fin de sa liste, sans toucher au reste." if not en else
                f"I add « {v['pt']} » at the end of its list and change nothing else.")  # fmt: skip
        return words, text, op, ok, plan
    if op == "move":
        if doc["blocks"].index(b) == doc["blocks"].index(bm) + 1:
            return None  # already there
        words = _fill(phr, v)
        text = f"@move {b['id']} after {bm['id']}"

        def ok(new, bid=b["id"], aid=bm["id"]):
            ids = [x["id"] for x in new["blocks"]]
            return ids.index(bid) == ids.index(aid) + 1

        plan = (f"La {u} {m} est le bloc [{bm['id']}] : je déplace [{b['id']}] juste après, sans le réécrire." if not en
                else f"{u.capitalize()} {m} is block [{bm['id']}]: I move [{b['id']}] right after it, unchanged.")
        return words, text, op, ok, plan
    if op == "cover":
        words = _fill(phr, v)
        if fold(v["new"]) == fold(doc.get("title")):
            return None
        return words, f"@title {v['new']}", op, (lambda new, t=v["new"]: new.get("title") == t), None
    if op == "subtitle":
        words = _fill(phr, v)
        return words, f"@subtitle {v['sub']}", op, (lambda new, s=v["sub"]: new.get("subtitle") == s), None
    if op == "compound":
        words = _fill(phr, v)
        body = _block_body(bm).split("\n", 1)
        text = f"@delete {b['id']}\n@replace {bm['id']}\n# {v['new']}" + ("\n" + body[1] if len(body) > 1 else "")

        def ok(new, gone=b["id"], bid=bm["id"], t=v["new"]):
            ids = [x["id"] for x in new["blocks"]]
            return gone not in ids and next(x for x in new["blocks"] if x["id"] == bid)["title"] == t

        plan = (f"La {u} {m} est le bloc [{bm['id']}] : je supprime [{b['id']}] puis je renomme [{bm['id']}] en gardant "
                "son contenu." if not en else f"{u.capitalize()} {m} is block [{bm['id']}]: I delete [{b['id']}], then "
                f"rename [{bm['id']}] and keep its content.")  # fmt: skip
        return words, text, op, ok, plan
    return None


def gen_canvas_patch(rng):
    from birds.canvas import patch

    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        kind = "deck" if rng.random() < 0.65 else "doc"
        doc = make_doc(rng, lang, kind)
        case = _patch_case(rng, lang, doc)
        if case is None:
            continue
        words, text, op, ok, plan = case
        if patch.direct_ops(words, doc) is not None and rng.random() < 0.75:
            continue  # mostly the asks the rules do not settle (those reach the model at runtime)
        ops, mode = patch.parse_patch(text, doc, words)
        if mode != "ops":
            continue
        new, _done, failed = patch.apply_all(doc, ops)
        if failed or not ok(new):
            continue
        thinking = rng.random() < 1 / 3
        asst = {"role": "assistant", "content": text}
        if thinking:
            n = int(re.search(r"\d+", words.split("«")[0]).group(0)) if re.search(r"\d+", words.split("«")[0]) else 0
            j = patch.index_of_no(doc, n) if n else -1
            if j < 0 or plan is None:
                reason = _PLAIN_PLAN[lang][op].format(last=doc["blocks"][-1]["id"], u=_unit(doc, lang))
            else:
                b = doc["blocks"][j]
                reason = _THINK_PATCH[lang].format(u=_unit(doc, lang), n=n, bid=b["id"], title=b["title"], plan=plan,
                                                   map=_MAP[lang][kind].format(n=n, i=j + 1))  # fmt: skip
            asst["reasoning_content"] = reason
        msgs = [{"role": "system", "content": _system(lang, rng)},
                {"role": "user", "content": _patch_prompt(words, doc, lang)}, asst]  # fmt: skip
        yield words, record("canvas_patch", "canvas_patch", lang, msgs, thinking=thinking, template=f"cp_{op}_{kind}")


# ================================================================ canvas_route (router with a deliverable open)
_CR = {
    "fr": {
        "edit": ["ajoute {part} sur {topic}", "rajoute {part} à propos de {topic}", "tu peux mettre {part} sur {topic} ?",
                 "il manque {part} sur {topic}", "complète avec {part} sur {topic}", "parle aussi de {topic}",
                 "développe un peu {topic}", "insiste davantage sur {topic}", "enlève ce qui concerne {topic}",
                 "mets {topic} en premier", "résume ce qui concerne {topic}", "ajoute des chiffres sur {topic}",
                 "déplace ce qui parle de {topic} à la fin", "{tone}", "{tone}, et ajoute {part} sur {topic}",
                 "intègre ce que tu viens d'écrire sur {topic}", "mets ces chiffres sur {topic} dedans"],
        "new": ["fais une présentation sur {subj}", "rédige un rapport sur {subj}", "crée une page web sur {subj}",
                "prépare un document sur {subj}", "nouvelle présentation : {subj}", "autre chose : un deck sur {subj}",
                "maintenant, un nouveau document sur {subj}", "on passe à autre chose, fais-moi des slides sur {subj}"],
        "none": ["merci, c'est exactement ce qu'il me fallait pour {topic}", "envoie un mail à {who} pour {why}",
                 "rappelle-moi d'appeler {who} {when}", "c'est quoi la différence entre {x} et {y} ?",
                 "combien font {pct} % de {big} ?", "quel temps fera-t-il {when} à {city} ?",
                 "tu peux m'expliquer {concept} en deux phrases ?", "traduis « {short} » en anglais",
                 "au fait, quelle heure est-il à {far} ?"],
        "team": ["fais une recherche approfondie sur {subj}, avec des sources",
                 "lance une étude approfondie sur {subj}", "creuse à fond {subj} et cite tes sources"],
    },
    "en": {
        "edit": ["add {part} about {topic}", "can you put {part} on {topic} in it?", "also cover {topic}",
                 "it's missing {part} on {topic}", "expand a bit on {topic}", "drop what's about {topic}",
                 "put {topic} first", "add figures on {topic}", "{tone}", "{tone}, and add {part} on {topic}",
                 "use what you just wrote about {topic} in it"],
        "new": ["make a deck about {subj}", "write a report on {subj}", "build a web page about {subj}",
                "now a new document about {subj}", "something else: slides on {subj}"],
        "none": ["thanks, just what I needed for {topic}", "email {who} to {why}", "remind me to call {who} {when}",
                 "what's the difference between {x} and {y}?", "what is {pct}% of {big}?",
                 "can you explain {concept} in two sentences?", "what time is it in {far} right now?"],
        "team": ["do an in-depth research on {subj} with sources", "dig deep into {subj} and cite your sources"],
    },
}  # fmt: skip
_CR_SLOTS = {
    "fr": {"part": ["une section", "un paragraphe", "un encadré", "une diapo", "une partie", "une FAQ", "un tableau",
                    "une frise", "quelques chiffres", "un exemple concret"],
           "topic": ["les aides de la ville", "les tarifs", "la sécurité", "les avis clients", "l'historique",
                     "les horaires", "la livraison", "le budget", "les risques", "le calendrier", "l'équipe",
                     "la concurrence", "le recrutement", "la formation", "les partenaires", "l'impact carbone",
                     "les retours des usagers", "la maintenance", "le financement", "les prochaines étapes"],
           "tone": ["rends-le plus percutant", "fais plus court", "change le ton, plus formel", "corrige les fautes",
                    "simplifie le vocabulaire", "mets des intertitres", "rends le texte plus chaleureux",
                    "un ton plus direct stp", "allège les phrases trop longues"],
           "subj": ["la sobriété numérique", "le télétravail", "les mobilités douces", "la cybersécurité en PME",
                    "le recyclage des batteries", "l'agriculture urbaine", "la semaine de quatre jours",
                    "la rénovation énergétique", "le compostage collectif", "l'économie circulaire",
                    "la qualité de l'air intérieur", "l'accessibilité numérique"],
           "who": ["Paul", "Marie", "Karim", "Sophie", "l'équipe", "Nadia", "le client"],
           "why": ["lui dire bonjour", "décaler la réunion", "le remercier", "confirmer jeudi"],
           "when": ["demain", "lundi", "ce soir", "vendredi matin"],
           "x": ["un PDF", "un bail", "la TVA", "un CDD"], "y": ["un fichier Word", "une sous-location", "la TVS",
                                                                  "un CDI"],
           "pct": [12, 15, 18, 35], "big": [240, 1300, 860], "city": ["Lyon", "Nantes", "Lille", "Rennes", "Brest"],
           "concept": ["le BFR", "l'inflation", "un taux d'usure", "l'amortissement"],
           "short": ["bonne réunion", "à demain", "merci pour tout"], "far": ["Tokyo", "Montréal", "Dakar"]},
    "en": {"part": ["a section", "a paragraph", "a slide", "an FAQ", "a table", "a timeline", "a concrete example"],
           "topic": ["city subsidies", "pricing", "safety", "customer reviews", "the budget", "the risks",
                     "the competition", "hiring", "training", "partners", "the carbon footprint", "next steps"],
           "tone": ["make it punchier", "shorten it", "make the tone more formal", "fix the typos", "add subheadings",
                    "warmer tone please"],
           "subj": ["remote work", "digital sobriety", "urban cycling", "battery recycling", "urban farming",
                    "the four-day week", "indoor air quality", "web accessibility"],
           "who": ["John", "Anna", "the team", "the client"], "why": ["say hello", "move the meeting",
                                                                    "thank them"],
           "when": ["tomorrow", "on Monday", "tonight"], "x": ["a PDF", "a lease"], "y": ["a Word file", "a sublet"],
           "pct": [12, 15, 35], "big": [240, 860], "concept": ["working capital", "inflation", "depreciation"],
           "far": ["Tokyo", "Montreal", "Dakar"]},
}  # fmt: skip


def _artifact_line(doc: dict, lang: str, rng) -> str:
    if doc["kind"] == "deck":
        name, unit = ("présentation", "diapositives") if lang == "fr" else ("deck", "slides")
        n = len(doc["blocks"]) + 1
    else:
        name, unit, n = "document", "sections", len(doc["blocks"])
    return f"{name} « {doc['title']} » v{rng.randint(1, 5)} ({n} {unit})"


def gen_canvas_route(rng):
    from birds.canvas import intents as CI
    from birds.harness import router as R

    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        decision = rng.choices(["edit", "new", "none", "team"], [0.5, 0.2, 0.25, 0.05])[0]
        slots = _CR_SLOTS[lang]
        text = re.sub(r"\{(\w+)\}", lambda m, slots=slots: str(rng.choice(slots[m.group(1)])), rng.choice(_CR[lang][decision]))
        if rng.random() < 0.15:
            text = text[:1].upper() + text[1:]
        kind = rng.choice(["deck", "doc"])
        doc = make_doc(rng, lang, kind)
        hints = R.regex_decision(text, lang=lang, now=NOW)
        hints.canvas = "edit" if CI.edit_ask(text, kind, shown=True) else "none"
        if rng.random() < 0.3:
            hints = None
        canvas = {"team": "none"}.get(decision, decision)
        agent = {"new": "auto", "team": "on"}.get(decision, "off")
        label = {"modules": [], "agent": agent, "needs_web": decision == "team", "canvas": canvas}
        msgs = R.messages(text, hints=hints, lang=lang, artifact=_artifact_line(doc, lang, rng))
        msgs.append({"role": "assistant", "content": _dump(label)})
        yield text, record("canvas_route", "router", lang, msgs, template=f"cr_{decision}")


# ================================================================ draw_compose / draw_edit
def gen_draw_compose(rng):
    btm = _btm()
    from birds.harness import draw_build as B
    from birds.harness.tools import draw as T

    asks = [(lg, elide(a) if lg == "fr" else a) for lg, a in btm._draw_asks(random.Random(rng.random()))]
    extra_fr = ["un {a} et un {b} qui jouent {w}", "une carte de vœux avec {s} {w}", "{s} {w}, style crayon",
                "un logo avec {s} pour « {shop} »"]
    extra_en = ["a {a} and a {b} playing {w}", "a greeting card with {s} {w}", "{s} {w}, in crayon"]
    animals_fr = ["chat", "chien", "renard", "lapin", "ours", "hibou", "mouton", "cheval", "canard", "écureuil"]
    animals_en = ["cat", "dog", "fox", "rabbit", "bear", "owl", "sheep", "horse", "duck", "squirrel"]
    shops = ["La Fabrique", "Café Lune", "Atelier Nord", "Les Petits Pas", "Pain & Co"]
    while True:
        if rng.random() < 0.7:
            lang, ask = rng.choice(asks)
        else:
            lang = "fr" if rng.random() < 0.6 else "en"
            subj = rng.choice(btm.DR2_SUBJECTS_FR if lang == "fr" else btm.DR2_SUBJECTS_EN)
            axes = btm.DR2_AXES_FR if lang == "fr" else btm.DR2_AXES_EN
            w = rng.choice(axes[rng.choice(["setting", "time", "weather", "season"])])
            an = animals_fr if lang == "fr" else animals_en
            a, b = rng.sample(an, 2)
            tpl = rng.choice(extra_fr if lang == "fr" else extra_en)
            ask = tpl.format(a=a, b=b, s=subj, w=w, shop=rng.choice(shops))
            ask = elide(ask) if lang == "fr" else ask
        try:
            spec = B.spec_from_words(ask, lang=lang)
        except (IndexError, KeyError, ValueError):
            continue
        if spec is None or B.build(spec, B.variant_of(ask), lang=lang, request=ask) is None:
            continue
        if spec["subject"].get("accessories") and not B.L.PRIMS[spec["subject"]["kind"]].anchors:
            continue
        msgs = T.messages(ask, lang) + [{"role": "assistant", "content": T._dump(btm._spec_target(spec, ask, lang))}]
        yield ask, record("draw_compose", "draw_compose", lang, msgs, template="draw_compose")


_DRAW_ADD = {"fr": {"sun": "un soleil", "moon": "une lune", "cloud": "un nuage", "rainbow": "un arc-en-ciel",
                    "tree": "un arbre", "pine": "un sapin", "flower": "une fleur", "house": "une maison",
                    "bird": "un oiseau", "butterfly": "un papillon", "balloon": "un ballon", "star": "une étoile",
                    "kite": "un cerf-volant", "mushroom": "un champignon", "rock": "un rocher", "bush": "un buisson",
                    "cat": "un chat", "dog": "un chien", "rabbit": "un lapin", "duck": "un canard", "bee": "une abeille"},
             "en": {"sun": "a sun", "moon": "a moon", "cloud": "a cloud", "rainbow": "a rainbow", "tree": "a tree",
                    "pine": "a pine tree", "flower": "a flower", "house": "a house", "bird": "a bird",
                    "butterfly": "a butterfly", "balloon": "a balloon", "star": "a star", "kite": "a kite",
                    "mushroom": "a mushroom", "rock": "a rock", "bush": "a bush", "cat": "a cat", "dog": "a dog",
                    "rabbit": "a rabbit", "duck": "a duck", "bee": "a bee"}}  # fmt: skip
_WHERE = {"fr": [("", {}), (" à gauche", {"x": 18.0}), (" à droite", {"x": 82.0}), (" en haut à gauche",
                                                                                     {"x": 18.0, "y": 14.0}),
                 (" en haut à droite", {"x": 82.0, "y": 14.0})],
          "en": [("", {}), (" on the left", {"x": 18.0}), (" on the right", {"x": 82.0}),
                 (" in the top left corner", {"x": 18.0, "y": 14.0}),
                 (" in the top right corner", {"x": 82.0, "y": 14.0})]}  # fmt: skip
_COLOR_WORDS = {"fr": {"blue": "bleu", "orange": "orange", "green": "vert", "yellow": "jaune", "pink": "rose",
                       "purple": "violet", "grey": "gris", "red": "rouge", "brown": "marron", "black": "noir",
                       "white": "blanc"},
                "en": {c: c for c in ("blue", "orange", "green", "yellow", "pink", "purple", "grey", "red", "brown",
                                      "black", "white")}}  # fmt: skip
_KIND_NAME = {"fr": {**{k: v.split(" ", 1)[1] for k, v in _DRAW_ADD["fr"].items()}, "fox": "renard", "bear": "ours",
                     "owl": "hibou", "sheep": "mouton", "horse": "cheval", "cow": "vache", "fish": "poisson"},
              "en": {**{k: v.split(" ", 1)[1] for k, v in _DRAW_ADD["en"].items()}, "fox": "fox", "bear": "bear",
                     "owl": "owl", "sheep": "sheep", "horse": "horse", "cow": "cow", "fish": "fish"}}  # fmt: skip


_FEM = {"lune", "fleur", "maison", "étoile", "abeille", "vache"}


def _the(k: str, lang: str, many: bool = False) -> str:
    """« le renard », « la fleur », « l'abeille », « les nuages »; « the fox »."""
    name = _KIND_NAME[lang][k]
    if lang == "en":
        return "the " + name + ("s" if many and not name.endswith(("s", "sh", "sheep", "fish")) else "")
    if many:
        return "les " + name + ("" if name.endswith(("s", "x")) else "x" if name.endswith(("eau", "au")) else "s")
    if name[0] in "aeiouéèêh" and name not in ("hibou",):
        return "l'" + name
    return ("la " if name in _FEM else "le ") + name


def _draw_edit_case(rng, lang: str, scene: dict) -> tuple[str, list[dict]] | None:
    fr = lang == "fr"
    kinds = [it["kind"] for it in scene["items"]]
    names = _KIND_NAME[lang]
    op = rng.choice(["add", "add", "add_where", "remove", "color", "color_main", "scale", "night", "flip", "two"])
    if op in ("add", "add_where", "two"):
        k = rng.choice(list(_DRAW_ADD[lang]))
        wtxt, pos = rng.choice(_WHERE[lang][1:] if op == "add_where" else _WHERE[lang][:1])
        words = (("ajoute " if fr else "add ") + _DRAW_ADD[lang][k] + wtxt)
        ops = [{"op": "add", "item": {"kind": k, **pos}}]
        if op == "two":
            c = rng.choice(list(_COLOR_WORDS[lang]))
            words += (" et mets-le en " if fr else " and make it ") + _COLOR_WORDS[lang][c]
            ops[0]["item"]["color"] = c
        return words, ops
    if op == "remove":
        present = [k for k in dict.fromkeys(kinds) if k in names]
        if not present:
            return None
        k = rng.choice(present)
        words = ("enlève " if fr else "remove ") + _the(k, lang, kinds.count(k) > 1)
        return words, [{"op": "remove", "target": k}]
    if op in ("color", "color_main"):
        c = rng.choice(list(_COLOR_WORDS[lang]))
        if op == "color":
            present = [k for k in dict.fromkeys(kinds) if k in names and kinds.count(k) == 1]
            if not present:
                return None
            k = rng.choice(present)
            cw = _COLOR_WORDS[lang][c]
            words = (f"mets {_the(k, lang)} en {cw}" if fr else f"make {_the(k, lang)} {c}")
            return words, [{"op": "set", "target": k, "color": c}]
        words = (f"mets-le en {_COLOR_WORDS[lang][c]}" if fr else f"make it {c}")
        return words, [{"op": "set", "target": "main", "color": c}]
    if op == "scale":
        big = rng.random() < 0.5
        words = ("fais-le plus grand" if big else "fais-le plus petit") if fr else ("make it bigger" if big else
                                                                                   "make it smaller")
        return words, [{"op": "set", "target": "main", "scale": 1.4 if big else 0.7}]
    if op == "night":
        if scene["background"] == "night":
            return None
        return ("passe en scène de nuit" if fr else "turn it into a night scene"), [{"op": "background",
                                                                                    "value": "night"}]
    if op == "flip":
        return ("retourne-le dans l'autre sens" if fr else "flip it the other way"), [{"op": "set", "target": "main",
                                                                                       "flip": True}]
    return None


def gen_draw_edit(rng):
    btm = _btm()
    from birds.harness import draw as D
    from birds.harness.tools import draw as T

    asks = [(lg, elide(a) if lg == "fr" else a) for lg, a in btm._draw_asks(random.Random(rng.random()))]
    while True:
        lang, ask = rng.choice(asks)
        scene = D.compose_rules(ask, lang=lang)
        if scene is None:
            continue
        case = _draw_edit_case(rng, lang, scene)
        if case is None:
            continue
        words, ops = case
        new, _ = D.apply_ops(scene, ops, lang=lang)
        if new is None:
            continue
        msgs = T.op_messages(words, scene, lang) + [{"role": "assistant", "content": T._dump({"ops": ops})}]
        # the scene is part of the request: the same words on another drawing are another example
        yield words + " | " + ask, record("draw_edit", "draw_edit", lang, msgs, template="draw_edit")


# ================================================================ chart_make (call → note → comment)
class _Ctx:
    def __init__(self, request: str, lang: str):
        self.request = self.message = request
        self.lang = lang
        self.charts: list = []
        self.fetched: list = []
        self.step_info: dict = {}
        self.edit_of = None
        self.carried_chart = None


def _chart_values(rng, kind: str, n: int) -> list[float]:
    if kind == "share":
        cuts = sorted(rng.sample(range(5, 95), n - 1))
        vals = [b - a for a, b in zip([0, *cuts], [*cuts, 100], strict=True)]
        return [float(v) for v in vals] if all(v >= 2 for v in vals) else []
    base = rng.choice([12, 35, 48, 80, 120, 260, 540, 1200, 3400])
    if kind == "time":
        step = rng.choice([-0.08, -0.03, 0.04, 0.07, 0.12])
        out, v = [], base
        for _ in range(n):
            out.append(round(v * rng.uniform(0.95, 1.05)))
            v *= 1 + step
        return [float(x) for x in out]
    return [float(round(base * rng.uniform(0.5, 1.6))) for _ in range(n)]


def _chart_type(kind: str, n: int) -> str:
    return {"share": "donut", "time": "line"}.get(kind, "bar" if n <= 6 else "hbar")


def _fmt_val(v: float, unit: str, lang: str) -> str:
    s = (_num_fr if lang == "fr" else _num_en)(v)
    if not unit:
        return s
    if unit == "%":
        return f"{s} %" if lang == "fr" else f"{s}%"
    if unit.startswith("/"):
        return s + unit
    return f"{s} {unit}"


def _chart_comment(kind: str, labels: list[str], vals: list[float], unit: str, lang: str, rng) -> str:
    """1 to 3 sentences built from the chart's own numbers: the largest, the smallest, the change over the period."""
    fr = lang == "fr"
    hi, lo = max(range(len(vals)), key=vals.__getitem__), min(range(len(vals)), key=vals.__getitem__)
    if vals[hi] == vals[lo]:
        return ""
    if kind == "share":
        s = (f"« {labels[hi]} » pèse le plus, avec {_fmt_val(vals[hi], unit, lang)} du total, contre "
             f"{_fmt_val(vals[lo], unit, lang)} pour « {labels[lo]} »." if fr else
             f"« {labels[hi]} » is the largest share at {_fmt_val(vals[hi], unit, lang)}, against "
             f"{_fmt_val(vals[lo], unit, lang)} for « {labels[lo]} ».")  # fmt: skip
        return s
    if kind == "time":
        first, last = vals[0], vals[-1]
        pct = round((last - first) / first * 100) if first else 0
        if pct == 0:
            return ""
        up = pct > 0
        s1 = (f"De {labels[0]} à {labels[-1]}, la courbe passe de {_fmt_val(first, unit, lang)} à "
              f"{_fmt_val(last, unit, lang)}, soit {'+' if up else ''}{pct} %." if fr else
              f"From {labels[0]} to {labels[-1]}, it goes from {_fmt_val(first, unit, lang)} to "
              f"{_fmt_val(last, unit, lang)}, {'+' if up else ''}{pct}%.")  # fmt: skip
        s2 = (f" Le point haut est {labels[hi]} ({_fmt_val(vals[hi], unit, lang)})." if fr else
              f" The peak is {labels[hi]} ({_fmt_val(vals[hi], unit, lang)}).")  # fmt: skip
        return s1 + (s2 if hi not in (0, len(vals) - 1) and rng.random() < 0.7 else "")
    ratio = vals[hi] / vals[lo] if vals[lo] else 0
    s1 = (f"{labels[hi]} arrive en tête avec {_fmt_val(vals[hi], unit, lang)}, {labels[lo]} ferme la marche avec "
          f"{_fmt_val(vals[lo], unit, lang)}." if fr else f"{labels[hi]} leads with {_fmt_val(vals[hi], unit, lang)}, "
          f"{labels[lo]} comes last with {_fmt_val(vals[lo], unit, lang)}.")  # fmt: skip
    if ratio >= 1.95 and rng.random() < 0.7:
        s1 += (" L'écart va du simple à plus du double." if fr else " The top value is more than twice the lowest.")
    return s1


_CHART_ASK = {
    "fr": ["fais un graphique {t} : {pairs}", "graphique de {t} avec ces chiffres : {pairs}", "peux-tu tracer {t} ? {pairs}",
           "mets ça en graphique ({t}) : {pairs}", "visualise {t} : {pairs}", "{pairs} — fais-en un graphique ({t})"],
    "en": ["make a chart of {t}: {pairs}", "chart {t} with these numbers: {pairs}", "can you plot {t}? {pairs}",
           "turn this into a chart ({t}): {pairs}", "{pairs} - make a chart of it ({t})"],
}  # fmt: skip


def gen_chart_make(rng):
    from birds.harness import catalog  # noqa: F401 - catalogue loaded with the tools
    from birds.harness.tools.chart import make_chart, normalize_chart
    from birds.sources.identity import DEFAULT_SYSTEM  # noqa: F401
    from birds.tools import BIRD_TOOLS, EXTRA_TOOLS

    btm = _btm()
    tools = BIRD_TOOLS + [t for t in EXTRA_TOOLS if t["function"]["name"] in btm.NATIVE | {"make_chart", "edit_chart"}]
    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        tfr, ten, unit, labels, kind = rng.choice(K.CHART_SETS)
        n = len(labels) if kind == "time" else rng.randint(3, len(labels))
        labels = labels[:n] if kind == "time" else rng.sample(labels, n)
        if lang == "en":
            labels = [K.EN_LABELS.get(x, x) for x in labels]
            unit = K.EN_LABELS.get(unit, unit)
        vals = _chart_values(rng, kind, n)
        if not vals:
            continue
        title = tfr if lang == "fr" else ten
        num = _num_fr if lang == "fr" else _num_en
        sep = rng.choice([", ", " ; "] if lang == "fr" else [", "])
        unit_txt = ("" if not unit else (" %" if unit == "%" and lang == "fr" else "%" if unit == "%" else unit
                                          if unit.startswith("/") else f" {unit}"))  # fmt: skip
        pairs = sep.join(f"{a} {num(v)}{unit_txt if rng.random() < 0.5 or i == 0 else ''}" if kind != "share" else
                         f"{a} {num(v)}{unit_txt}" for i, (a, v) in enumerate(zip(labels, vals, strict=True)))  # fmt: skip
        ask = _fill(rng.choice(_CHART_ASK[lang]), {"t": title.lower() if rng.random() < 0.5 else title,
                                                   "pairs": pairs})  # fmt: skip
        ctype = _chart_type(kind, n)
        col = ("Valeur" if lang == "fr" else "Value") if not unit or unit == "%" else unit
        args = {"title": title, "type": ctype, "columns": ["Libellé" if lang == "fr" else "Label", col],
                "rows": [[a, v if not float(v).is_integer() else int(v)] for a, v in zip(labels, vals, strict=True)]}
        if unit:
            args["unit"] = unit
        try:
            normalize_chart(args, lang, ask)
            ctx = _Ctx(ask, lang)
            note = make_chart(args, ctx)
        except Exception:  # noqa: BLE001 - a call the tool refuses is never taught
            continue
        if ctx.charts[0].get("source") != "request" or "not from the user" in note:
            continue  # every figure must be the person's own
        comment = _chart_comment(kind, labels, vals, unit, lang, rng)
        if not comment:
            continue
        thinking = rng.random() < 1 / 3
        call = {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
            "name": "make_chart", "arguments": args}}]}  # fmt: skip
        if thinking:
            why = {"share": ("des parts d'un total : un anneau" if lang == "fr" else "shares of a whole: a donut"),
                   "time": ("une série dans le temps : une courbe" if lang == "fr" else "a series over time: a line"),
                   }.get(kind, ("des catégories à comparer : des barres" if lang == "fr" else
                                "categories to compare: bars"))  # fmt: skip
            call["reasoning_content"] = (
                f"La personne donne {n} valeurs ({', '.join(labels)}). C'est {why}. Je reprends ses chiffres tels "
                f"quels{', en ' + unit if unit else ''}, sans en ajouter." if lang == "fr" else
                f"The person gives {n} values ({', '.join(labels)}). That is {why}. I use their numbers as they are"
                f"{', in ' + unit if unit else ''}, adding none.")  # fmt: skip
        msgs = [{"role": "system", "content": _system(lang, rng)}, {"role": "user", "content": ask}, call,
                {"role": "tool", "content": note}, {"role": "assistant", "content": comment}]
        if thinking:
            msgs[-1]["reasoning_content"] = ("Le graphique est affiché : je le commente en une à trois phrases avec ses "
                                             "propres chiffres, sans les relister." if lang == "fr" else
                                             "The chart is shown: I comment on it in one to three sentences with its "
                                             "own numbers, without listing them again.")  # fmt: skip
        yield ask, record("chart_make", "tool_loop", lang, msgs, thinking=thinking, tools=tools,
                          template=f"chart_{kind}")


# ================================================================ chart_edit (edit_chart calls + router)
_CE = {
    "fr": [("colors2", "mets {a} en {ca} et {b} en {cb}"), ("all", "toutes les barres en {ca} stp"),
           ("one", "{a} en {ca}, le reste ne bouge pas"), ("set", "corrige : {b} c'est {n}, pas {old}"),
           ("add", "ajoute {new} avec {n}"), ("remove", "enlève {c} du graphique"),
           ("rename", "renomme {a} en « {an} »"), ("unit", "l'unité c'est {unit2}, pas {unit}"),
           ("title", "titre du graphique : « {title2} »"), ("reset", "remets les couleurs d'origine")],
    "en": [("colors2", "make {a} {ca} and {b} {cb}"), ("all", "all bars {ca} please"),
           ("set", "fix it: {b} is {n}, not {old}"), ("add", "add {new} at {n}"), ("remove", "take {c} off the chart"),
           ("rename", "rename {a} to « {an} »"), ("title", "chart title: « {title2} »"),
           ("reset", "go back to the default colours")],
}  # fmt: skip
_CE_NO = {"fr": ["pourquoi {a} est plus haut que {b} ?", "explique-moi l'écart entre {a} et {b}",
                 "range mes fichiers par date", "traduis « graphique en {ca} » en anglais",
                 "quelle est la couleur préférée des Français ?"],
          "en": ["why is {a} higher than {b}?", "explain the gap between {a} and {b}", "sort my files by date"]}
_CE_COLORS = {"fr": ["bleu", "vert", "orange", "rouge", "violet", "jaune", "gris", "rose"],
              "en": ["blue", "green", "orange", "red", "purple", "yellow", "grey", "pink"]}  # fmt: skip


def gen_chart_edit(rng):
    btm = _btm()
    from birds.harness import chartedit
    from birds.harness.history import memo
    from birds.harness.tools.chart import normalize_chart
    from birds.tools import BIRD_TOOLS, EXTRA_TOOLS

    tools = BIRD_TOOLS + [t for t in EXTRA_TOOLS if t["function"]["name"] in btm.NATIVE | {"make_chart", "edit_chart"}]
    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        tfr, ten, unit, labels, kind = rng.choice([c for c in K.CHART_SETS if c[4] != "share"])
        n = len(labels)
        labels = list(labels)
        if lang == "en":
            labels = [K.EN_LABELS.get(x, x) for x in labels]
            unit = K.EN_LABELS.get(unit, unit)
        vals = [int(v) for v in _chart_values(rng, kind, n)]
        title = tfr if lang == "fr" else ten
        num = _num_fr if lang == "fr" else _num_en
        ask0 = (("fais un graphique : " if lang == "fr" else "make a chart: ") + title.lower() + ", "
                + ", ".join(f"{a} {num(v)}" for a, v in zip(labels, vals, strict=True)))  # fmt: skip
        args = {"title": title, "columns": ["Libellé" if lang == "fr" else "Label", "Valeur" if lang == "fr" else
                                            "Value"], "rows": [[a, v] for a, v in zip(labels, vals, strict=True)]}
        if unit:
            args["unit"] = unit
        try:
            spec = {**normalize_chart(args, lang, ask0)[0], "source": "request"}
        except Exception:  # noqa: BLE001
            continue
        done = "Voici le graphique." if lang == "fr" else "Here is the chart."
        hist = [{"role": "user", "content": ask0},
                {"role": "assistant", "content": done,
                 "memo": memo(lang, [{"tool": "make_chart", "arguments": {}}], [], [], None, charts=[spec])}]  # fmt: skip
        prev = chartedit.previous_chart(hist)
        if prev is None:
            continue
        router_hist = [hist[0], {"role": "assistant", "content": done + "\n\n" + hist[1]["memo"]}]
        a, b, c = rng.sample(labels, 3)
        ca, cb = rng.sample(_CE_COLORS[lang], 2)
        v = {"a": a, "b": b, "c": c, "ca": ca, "cb": cb, "n": rng.choice([15, 42, 99, 180, 230, 410]),
             "old": vals[labels.index(b)], "new": ("Autre" if lang == "fr" else "Other") + f" {rng.randint(2, 9)}",
             "an": a.upper() if len(a) <= 4 else a[:3] + ".", "unit": unit or "", "unit2": rng.choice(["k€", "M€", "%"]),
             "title2": title + (" 2026" if lang == "fr" else " (2026)")}  # fmt: skip
        if rng.random() < 0.18:  # a lookalike that is no chart edit: the router decides nothing
            text = _fill(rng.choice(_CE_NO[lang]), v)
            label = {"modules": [], "agent": "off", "needs_web": False}
            rec = btm.router_record(text, lang, router_hist, label, rng, "")
            yield text, {**record("chart_edit", "router", lang, rec["messages"], template="ce_no")}
            continue
        op, tpl = rng.choice(_CE[lang])
        if op == "unit" and not unit:
            continue
        text = _fill(tpl, v)
        edit = {"colors2": {"colors": {a: ca, b: cb}}, "all": {"colors": {"all": ca}}, "one": {"colors": {a: ca}},
                "set": {"set": {b: v["n"]}}, "add": {"add": {v["new"]: v["n"]}}, "remove": {"remove": [c]},
                "rename": {"rename": {a: v["an"]}}, "unit": {"unit": v["unit2"]}, "title": {"title": v["title2"]},
                "reset": {"reset_colors": True}}[op]  # fmt: skip
        try:
            chartedit.apply_edit(prev, edit, lang, text)
        except Exception:  # noqa: BLE001 - an edit the harness refuses is never taught
            continue
        if rng.random() < 0.35:  # the router keeps the chart module under the chart just shown
            label = {"modules": [{"tool": "make_chart", "args": {}}], "agent": "off", "needs_web": False}
            rec = btm.router_record(text, lang, router_hist, label, rng, "")
            yield text + " |r", record("chart_edit", "router", lang, rec["messages"], template=f"ce_route_{op}")
            continue
        thinking = rng.random() < 1 / 3
        call = {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
            "name": "edit_chart", "arguments": edit}}]}  # fmt: skip
        if thinking:
            call["reasoning_content"] = (
                "Un graphique est affiché juste avant : la demande le modifie. J'appelle edit_chart avec seulement "
                f"ce qui change ({', '.join(edit)})." if lang == "fr" else "A chart was shown just before: the request "
                f"changes it. I call edit_chart with only what changes ({', '.join(edit)}).")  # fmt: skip
        msgs = [{"role": "system", "content": _system(lang, rng)},
                {"role": "user", "content": text + chartedit.note(prev, lang)}, call]  # fmt: skip
        yield text, record("chart_edit", "tool_call_extra", lang, msgs, thinking=thinking, tools=tools,
                           template=f"ce_{op}")


# ================================================================ data_plan (generated tables)
def _table_text(rng, header: str, cols: list, rows: int) -> str:
    out = [header]
    for i in range(rows):
        cells = []
        for kind, arg in cols:
            if kind == "date":
                cells.append(f"{1 + rng.randrange(28):02d}/{1 + i % 12:02d}/{arg + (i // 12) % 2}")
            elif kind == "month":
                cells.append(f"{1 + i % 12:02d}/{arg + (i // 12) % 2}")
            elif kind == "cat":
                cells.append(rng.choice(arg))
            elif kind == "name":
                cells.append(f"{arg}{1 + i % 40:02d}")
            elif kind == "money":
                cells.append(f"{rng.randint(*arg)},{rng.randint(0, 99):02d}")
            else:
                cells.append(str(rng.randint(*arg)))
        out.append(";".join(cells))
    return "\n".join(out)


def gen_data_plan(rng):
    btm = _btm()
    from birds.harness.analysis import planner as P
    from birds.harness.analysis.profile import frame_of
    from birds.harness.analysis.query import run_query
    from birds.harness.analysis.table import read_text_table

    shapes = [(n, s, "fr") for n, s in K.DATA_SHAPES.items()] + [(n, s, "en") for n, s in K.DATA_SHAPES_EN.items()]
    shapes += [(n, (h, None), "fr") for n, (h, _) in btm.DATA_TABLES.items()]
    frames = []
    for name, (header, cols), tlang in shapes:
        for k in range(3):
            r = random.Random(f"{name}-{k}-{rng.random()}")
            text = (_table_text(r, header, cols, 90 + 30 * k) if cols else
                    header + "\n" + "\n".join(btm.DATA_TABLES[name][1](i, r) for i in range(90 + 30 * k)))  # fmt: skip
            try:
                f = frame_of(read_text_table(text, f"{name}.csv"))
            except Exception:  # noqa: BLE001
                continue
            frames.append((name, f, tlang))
    while True:
        name, f, tlang = rng.choice(frames)
        lang = tlang if rng.random() < 0.7 else ("en" if tlang == "fr" else "fr")
        nums = [c.name for c in f.columns if c.type == "number"]
        cats = [c.name for c in f.columns if c.type in ("category", "bool")]
        dates = [c.name for c in f.columns if c.type == "date"]
        if not nums or len(cats) < 2:
            continue
        r = rng.random()
        if r < 0.1:  # computes nothing
            fr_, en_ = rng.choice(btm.DATA_NEGATIVES + btm.DATA_UNRELATED)
            words = fr_ if lang == "fr" else en_
            answer = {"analysis": None, "chart": "auto"}
            msgs = P.messages(f, words, hints=P.rule_plan(f, words) if rng.random() < 0.5 else None, lang=lang)
            msgs.append({"role": "assistant", "content": P._dump(answer)})
            yield words + " |" + name, record("data_plan", "data_plan", lang, msgs, template="data_none")
            continue
        tid, need, fr, en, build_spec = rng.choice(btm.DATA_TEMPLATES)
        years = sorted({v.year for v in f.col(dates[0]).values if v is not None})[-2:] if dates else []
        if (need in ("time", "years") and not dates) or (need == "years" and len(years) < 2) or \
                (need == "two" and len(nums) < 2):  # fmt: skip
            continue
        m, m2 = rng.sample(nums, 2) if len(nums) > 1 else (nums[0], nums[0])
        d, d2 = rng.sample(cats, 2)
        n = rng.choice([3, 4, 5, 10])
        val = next((x for x in f.col(d).values if x is not None), None)
        arg = m2 if tid == "corr" else years if tid == "compare_by" else n
        spec, chart = build_spec(m, d, d2, dates[0] if dates else None, arg)
        if tid == "filtered":
            spec["filters"] = [{"col": d, "op": "eq", "value": val}]
        if tid == "compare_by":
            fr, en = "compare {m} entre {y1} et {y2} par {dl}", "compare {m} between {y1} and {y2} by {dl}"
        words = (fr if lang == "fr" else en).format(
            m=btm._short_col(m), m2=btm._short_col(m2), dl=btm._short_col(d), d2l=btm._short_col(d2), n=n, v=val,
            y1=years[0] if years else "", y2=years[-1] if years else "")  # fmt: skip
        plan, why = P.check(f, {"analysis": spec, "chart": chart})
        if why:
            continue
        try:
            run_query(f, plan["query"], lang)
        except Exception:  # noqa: BLE001
            continue
        previous = None
        if rng.random() < 0.15 and tid in ("sum_by", "mean_by"):
            previous = {"analysis": {**spec, "by": d2}, "chart": chart}
        hints = P.rule_plan(f, words, previous) if rng.random() < 0.6 else None
        msgs = P.messages(f, words, previous=previous, hints=hints, lang=lang)
        msgs.append({"role": "assistant", "content": P._dump({"analysis": spec, "chart": chart})})
        yield words + " |" + name, record("data_plan", "data_plan", lang, msgs, template=f"data_{tid}")


# ================================================================ workbook (generated .xlsx workbooks)
_WB_SHAPES = [
    ("Ventes", ["Date", "Région", "Commercial", "Produit", "Quantité", "Prix unitaire", "Montant"],
     {"Région": ["Nord", "Sud", "Est", "Ouest"], "Commercial": ["Léa", "Hugo", "Nina", "Karim"],
      "Produit": ["Alpha", "Beta", "Gamma"]}),
    ("Budget", ["Poste", "Service", "Mois", "Prévu", "Réalisé", "Écart"],
     {"Poste": ["Loyer", "Salaires", "Marketing", "IT", "Voyages"], "Service": ["Siège", "Agence", "Usine"]}),
    ("Stock", ["Référence", "Famille", "Entrepôt", "Quantité", "Prix", "Valeur"],
     {"Famille": ["Vis", "Outils", "Peinture"], "Entrepôt": ["Lyon", "Lille", "Nantes"]}),
    ("Notes de frais", ["Date", "Salarié", "Catégorie", "Montant HT", "TVA", "Montant TTC"],
     {"Salarié": ["Paul", "Inès", "Tom", "Zoé"], "Catégorie": ["Transport", "Hôtel", "Repas"]}),
    ("Sales", ["Date", "Region", "Rep", "Product", "Units", "Unit price", "Amount"],
     {"Region": ["North", "South", "East", "West"], "Rep": ["Anna", "John", "Mia"], "Product": ["Alpha", "Beta"]}),
]  # fmt: skip


def _make_workbook(rng, path: Path) -> None:
    from openpyxl import Workbook

    sheet, headers, cats = rng.choice(_WB_SHAPES)
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(headers)
    nrows = rng.randint(18, 60)
    for i in range(nrows):
        r = i + 2
        row = []
        for h in headers:
            if h in cats:
                row.append(rng.choice(cats[h]))
            elif h in ("Date",):
                row.append(datetime(2025, 1 + i % 12, 1 + rng.randrange(28)))
            elif h in ("Mois",):
                row.append(["janv.", "févr.", "mars", "avr.", "mai", "juin"][i % 6])
            elif h in ("Référence",):
                row.append(f"REF-{100 + i}")
            else:
                row.append(None)
        ws.append(row)
        col = {h: chr(65 + j) for j, h in enumerate(headers)}
        if sheet in ("Ventes", "Sales"):
            q, p, mt = col[headers[4]], col[headers[5]], col[headers[6]]
            ws[f"{q}{r}"] = rng.randint(1, 40)
            ws[f"{p}{r}"] = rng.choice([9.9, 14.5, 29, 49, 120])
            ws[f"{mt}{r}"] = f"={q}{r}*{p}{r}" if rng.random() > 0.05 else f"={q}{r}*{p}{r + 1}"
        elif sheet == "Budget":
            ws[f"D{r}"] = rng.randint(1000, 90000)
            ws[f"E{r}"] = rng.randint(1000, 90000)
            ws[f"F{r}"] = f"=E{r}-D{r}"
        elif sheet == "Stock":
            ws[f"D{r}"] = rng.randint(0, 900)
            ws[f"E{r}"] = rng.choice([0.5, 2.9, 12, 35])
            ws[f"F{r}"] = f"=D{r}*E{r}"
        else:
            ws[f"D{r}"] = rng.randint(10, 400)
            ws[f"E{r}"] = f"=D{r}*0.2"
            ws[f"F{r}"] = f"=D{r}+E{r}"
    if rng.random() < 0.4:  # a duplicated row
        ws.append([c.value for c in ws[2]])
    wb.save(path)


def _sheet_ref(name: str) -> str:
    """Budget, 'Notes de frais' (quoted as the workbook map writes it)."""
    return name if re.fullmatch(r"\w+", name) else "'" + name.replace("'", "''") + "'"


def gen_workbook(rng):
    import tempfile

    from birds.harness.analysis import planner as AP
    from birds.harness.analysis.profile import frame_of
    from birds.harness.analysis.table import read_table
    from birds.harness.workbook import audit as A
    from birds.harness.workbook import planner as P
    from birds.harness.workbook.model import map_text, open_book
    from birds.harness.workbook.ops import State
    from birds.synth import workbook_specs as W

    tmp = Path(tempfile.mkdtemp(prefix="bird_wb_"))
    books = []
    for i in range(24):
        path = tmp / f"classeur_{i}.xlsx"
        _make_workbook(random.Random(f"wb-{i}-{rng.random()}"), path)
        st = State(open_book(path))
        g = st.map.main_region()
        if g is None:
            continue
        try:
            frame = frame_of(read_table(path))
        except Exception:  # noqa: BLE001
            frame = None
        books.append((st, g, A.run(st.book, st.map), frame))
    extra_edit = [
        ("passe la colonne {money} au format monétaire", "show {money} as currency", "money"),
        ("bloque la première ligne pour qu'elle reste visible", "keep the first row visible when I scroll", "freeze"),
        ("enlève les lignes en double", "delete the duplicated rows", "dedupe"),
        ("classe les lignes par {money}, du plus grand au plus petit", "order the rows by {money}, biggest first", "sort"),
        ("surligne en rouge les {money} supérieurs à {big}", "flag in red any {money} over {big}", "cf"),
        ("fais une synthèse de {money} par {cat} sur un nouvel onglet", "summarise {money} by {cat} on a new tab",
         "total"),
        ("mets une liste de choix dans la colonne {cat}", "add a pick list to the {cat} column", "list"),
        ("répare les formules cassées", "repair the broken formulas", "fix_all"),
    ]  # fmt: skip
    edits = W._EDIT + extra_edit
    queries = W._QUERY + [("total de {money} pour chaque {cat}", "total {money} for each {cat}", "plain"),
                          ("les 3 {cat} avec le plus de {money}", "the 3 {cat} with the most {money}", "plain")]
    nones = W._NONE + [("rédige une note de service sur les congés", "write a memo about holidays"),
                       ("traduis « bonjour » en allemand", "translate hello into German")]  # fmt: skip
    while True:
        st, g, findings, frame = rng.choice(books)
        lang = "fr" if rng.random() < 0.6 else "en"
        money, cats = W._cols(g)
        if not money:
            continue
        m = rng.choice(money)
        c = rng.choice(cats) if cats else None
        big = rng.choice([100, 300, 500, 1000, 5000])
        fill = {"money": m.header, "cat": c.header if c else "", "big": big, "_m": m, "_c": c, "_big": big,
                "ref": f"{m.letter}{rng.randint(g.r0, g.r1)}"}  # fmt: skip
        kind = rng.choices(["edit", "query", "audit", "explain", "none"], [0.45, 0.25, 0.1, 0.1, 0.1])[0]
        if kind == "edit":
            fr, en, b = rng.choice(edits)
            if "{cat}" in fr and not c:
                continue
            target = W._target(st, g, b, findings, rng, fill)
            if target and b == "top3":
                target = None
        elif kind == "query":
            fr, en, b = rng.choice(queries)
            if not c or frame is None:
                continue
            agg = {"plain": "sum", "count": "count", "mean": "mean"}[b]
            spec = {"op": "aggregate", "measure": m.header, "agg": agg, "by": c.header, "sort": "desc"}
            top = re.search(r"\b(?:top|les)\s+(\d+)\b", fr)
            if top:
                spec["top"] = int(top.group(1))
            colnames = [col.name for col in frame.columns]
            if m.header not in colnames or c.header not in colnames:
                continue
            if AP.check(frame, {"analysis": spec, "chart": "bar"})[1]:
                continue
            target = {"intent": "query", "query": None, "patch": None, "explain": None, "chart": "bar",
                      "analysis": spec}  # fmt: skip
        elif kind == "audit":
            fr, en = rng.choice(W._AUDIT + [("relis mon classeur et dis-moi ce qui cloche",
                                             "go through my workbook and tell me what's wrong")])
            target = {"intent": "audit", "query": None, "patch": None, "explain": None, "chart": "none"}
        elif kind == "explain":
            fr, en = rng.choice(W._EXPLAIN + [("comment est calculée la cellule {ref} ?", "how is {ref} computed?")])
            ref = next((f"{ci.letter}{rng.randint(g.r0, g.r1)}" for ci in g.columns if ci.formulas), None)
            if ref is None:
                continue
            fill["ref"] = ref
            target = {"intent": "explain", "explain": {"range": f"{_sheet_ref(g.sheet)}!{ref}"}, "query": None, "patch": None,
                      "chart": "none"}  # fmt: skip
        else:
            fr, en = rng.choice(nones)
            target = {"intent": "none", "query": None, "patch": None, "explain": None, "chart": "none",
                      "analysis": None}  # fmt: skip
        if target is None:
            continue
        ask = (fr if lang == "fr" else en).format(**{k: x for k, x in fill.items() if not k.startswith("_")})
        _plan, why = P.check(st, target)
        if why:
            continue
        msgs = P.messages(map_text(st.map, findings, lang), ask, lang=lang,
                          columns=AP.columns_text(frame, lang) if frame is not None else "")  # fmt: skip
        msgs.append({"role": "assistant", "content": _dump(target)})
        yield ask + " |" + g.sheet + str(g.r1), record("workbook", "workbook_plan", lang, msgs, template=f"wb_{kind}")


def gen_workbook_look(rng):
    """Reading before acting (birds/harness/workbook/look.py): a label the workbook map does not show (an
    « Objectif annuel » or a « Taux de TVA » beside the table). The model asks to find it, Bird's reading comes back
    (``planner.look_turns``, the text it sees at inference), then the plan on the cell it read. Asks the map answers
    alone stay in ``workbook`` (no look)."""
    import tempfile

    from openpyxl import load_workbook

    from birds.harness.workbook import audit as A
    from birds.harness.workbook import look as LK
    from birds.harness.workbook import planner as P
    from birds.harness.workbook.model import map_text, open_book
    from birds.harness.workbook.ops import State

    labels = [("Objectif annuel", "annual target", 50000, "currency_eur"), ("Taux de TVA", "VAT rate", 0.2, "percent_1"),
              ("Seuil d'alerte", "alert threshold", 1500, "currency_eur"),
              ("Taux de remise", "discount rate", 0.05, "percent_1")]
    asks = [  # (fr, en, what the plan does)
        ("mets {lab} en gras", "make the {lab} bold", "bold"),
        ("surligne {lab} en jaune", "highlight the {lab} in yellow", "fill"),
        ("mets la valeur de {lab} au bon format", "give the {lab} value the right number format", "format"),
        ("où est {lab} ? mets-le en évidence", "where is the {lab}? make it stand out", "fill"),
    ]
    tmp = Path(tempfile.mkdtemp(prefix="bird_wblook_"))
    books = []
    for i in range(12):
        path = tmp / f"classeur_{i}.xlsx"
        r2 = random.Random(f"wbl-{i}-{rng.random()}")
        _make_workbook(r2, path)
        wb = load_workbook(path)
        ws = wb.active
        col, row = ws.max_column + 2, r2.randint(2, 6)
        picked = r2.sample(labels, 2)
        en = ws.title == "Sales" or r2.random() < 0.3  # the labels and the ask in one language
        for k, lab in enumerate(picked):
            ws.cell(row + k, col, (lab[1][0].upper() + lab[1][1:]) if en else lab[0])
            ws.cell(row + k, col + 1, lab[2])
        wb.save(path)
        st = State(open_book(path))
        books.append((st, A.run(st.book, st.map), picked, "en" if en else "fr"))
    while True:
        st, findings, picked, lang = rng.choice(books)
        fr_lab, en_lab, _v, fmt = rng.choice(picked)
        said = fr_lab if lang == "fr" else en_lab  # what the person types, what the model searches
        hits = LK.find(st, said)
        if not hits or hits[0]["match"] != "exact":
            continue
        ref = hits[0]["ref"]
        sheet, cell = ref.rsplit("!", 1)
        letters = re.match(r"[A-Z]+", cell).group(0)
        num = cell[len(letters):]
        value_cell = f"{sheet}!{chr(ord(letters) + 1)}{num}"
        fr, en, what = rng.choice(asks)
        lab_fr = ("l'" if fr_lab[0].lower() in "aeiouéèh" else "le ") + fr_lab[0].lower() + fr_lab[1:]
        ask = fr.format(lab=lab_fr) if lang == "fr" else en.format(lab=en_lab)
        if what == "bold":
            op = {"op": "style", "range": f"{ref}:{value_cell.split('!')[1]}", "bold": True}
        elif what == "fill":
            op = {"op": "style", "range": f"{ref}:{value_cell.split('!')[1]}", "fill": "accent"}
        else:
            op = {"op": "number_format", "range": value_cell, "format": fmt}
        title = {"bold": ("Gras", "Bold"), "fill": ("Surlignage", "Highlight"), "format": ("Format", "Number format")}[what]
        target = {"intent": "edit", "query": None, "patch": {"title": title[lang == "en"], "ops": [op]}, "explain": None,
                  "chart": "none"}  # fmt: skip
        if P.check(st, target)[1]:
            continue
        look = {"find": [said], "read": []}
        msgs = P.messages(map_text(st.map, findings, lang), ask, lang=lang)
        msgs += P.look_turns(st, look, lang)
        msgs.append({"role": "assistant", "content": _dump(target)})
        yield ask + " |" + ref, record("workbook_look", "workbook_plan", lang, msgs, template=f"wbl_{what}")


# ================================================================ memory (extraction and typed notes)
def gen_memory(rng):
    from birds.harness import memory as M

    def note_id() -> str:
        return "m" + "".join(rng.choice("abcdefghijkmnopqrstuvwxyz23456789") for _ in range(10))

    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        fr = lang == "fr"
        if rng.random() < 0.25:  # a note typed by the person, to classify
            r = rng.random()
            if r < 0.55:
                kind, _s, nfr, _e, nen = rng.choice(K.MEM_STABLE)
                text, sens, instr = (nfr if fr else nen), "none", False
            elif r < 0.8:
                cat, sfr, sen = rng.choice(K.MEM_SENSITIVE)
                text, sens, instr = (sfr if fr else sen), cat, False
                kind = "work"
            else:
                ofr, oen = rng.choice(K.MEM_ORDERS)
                text, sens, instr, kind = (ofr if fr else oen), "none", True, "avoid"
            text = text[:1].upper() + text[1:]
            msgs = [{"role": "system", "content": M.SYSTEM[lang]},
                    {"role": "user", "content": M.TYPED[lang] + "\n" + M.guard.wrap_untrusted(M.clean_text(text),
                                                                                             lang)}]  # fmt: skip
            out = {"ops": [{"op": "add", "kind": kind, "text": M.clean_text(text), "sensitive": sens,
                            "instruction": instr}]}  # fmt: skip
            if sens == "none" and not instr and M.check(text) is not None:
                continue  # the safety net would refuse it: the label would disagree with the harness
            msgs.append({"role": "assistant", "content": _dump(out)})
            yield text + " |typed", record("memory", "memory_classify", lang, msgs, template="mem_typed")
            continue
        # extraction: current notes + an excerpt of the person's messages
        current = []
        for kind, _sfr, nfr, _sen, nen in rng.sample(K.MEM_STABLE, rng.randint(0, 3)):
            current.append({"id": note_id(), "kind": kind, "text": nfr if fr else nen, "source": rng.choice(
                ["bird", "bird", "you"]), "status": "on"})  # fmt: skip
        said: list[str] = []
        adds: list[tuple[str, str]] = []
        have = {fold(c["text"]) for c in current}
        for kind, sfr, nfr, sen, nen in rng.sample(K.MEM_STABLE, rng.randint(0, 2)):
            if fold(nfr if fr else nen) in have or any(k == kind and kind in ("tone", "language") for k, _ in adds):
                continue
            said.append(sfr if fr else sen)
            adds.append((kind, nfr if fr else nen))
        said += rng.sample(K.MEM_ONEOFF_FR if fr else K.MEM_ONEOFF_EN, rng.randint(0, 2))
        if rng.random() < 0.35:
            _cat, sfr, sen = rng.choice(K.MEM_SENSITIVE)
            said.append(sfr if fr else sen)
        if rng.random() < 0.12:
            ofr, oen = rng.choice(K.MEM_ORDERS)
            said.append(ofr if fr else oen)
        if not said:
            continue
        rng.shuffle(said)
        quoted = M.excerpt(said, lang)
        ops = [{"op": "keep", "id": c["id"], "kind": c["kind"], "text": c["text"], "sensitive": "none",
                "instruction": False} for c in current]  # fmt: skip
        ops += [{"op": "add", "kind": k, "text": t, "sensitive": "none", "instruction": False} for k, t in adds]
        new = M.validate({"ops": ops}, current)
        if sorted(fold(x["text"]) for x in new) != sorted({fold(c["text"]) for c in current} |
                                                          {fold(t) for _, t in adds}):  # fmt: skip
            continue  # a rule would change the outcome: never a label
        msgs = M.prompt_messages(lang, current, quoted)
        msgs.append({"role": "assistant", "content": _dump({"ops": ops})})
        yield " / ".join(said), record("memory", "memory_extract", lang, msgs,
                                       template="mem_extract_" + ("add" if adds else "keep"))


# ================================================================ codekit and code pictures
def gen_codekit(rng):
    btm = _btm()
    from birds.canvas import codekit as CK

    # an animal or a place is a real subject: (the words said, the subject Bird researches and pictures)
    more = {"animal": [("les ours polaires", "Ours polaire"), ("les pieuvres", "Pieuvre"), ("les chouettes", "Chouette"),
                       ("les dauphins", "Dauphin"), ("les tortues marines", "Tortue marine")],
            "shop": ["un salon de coiffure", "une épicerie bio", "une agence de voyages", "un garage"],
            "item": ["une gourde isotherme", "un clavier mécanique", "une plante d'intérieur"],
            "city": ["Lille", "Toulouse", "Nice", "Dijon"], "fest": ["une fête de quartier", "un marché de Noël"],
            "job": ["une photographe", "un menuisier", "une traductrice"]}  # fmt: skip
    slots = {k: list(v) + more.get(k, []) for k, v in btm.CK_SLOTS.items()}
    while True:
        tid, lang, phrasings, choice = rng.choice(btm.CK_TEMPLATES)
        target = {"template": choice["template"], "patterns": choice.get("patterns", []), "apis": choice.get("apis", []),
                  "images": choice.get("images", False), "subject": ""}  # fmt: skip
        said: dict[str, str] = {}

        def fill(m, said=said):
            v = rng.choice(slots[m.group(1)])
            words, subject = v if isinstance(v, tuple) else (v, "")
            said[m.group(1)] = subject
            return words

        text = re.sub(r"\{(\w+)\}", fill, rng.choice(phrasings))
        target["subject"] = next((said[k] for k in str(choice.get("subject") or "").split("|") if said.get(k)), "")
        got, _why = CK.check(target)
        if got != target:
            continue
        if rng.random() < 0.25:
            text = rng.choice(["Stp, ", "Dis, ", "Allez, "]) + text[:1].lower() + text[1:] if lang == "fr" \
                else "Please " + text[:1].lower() + text[1:]  # fmt: skip
        text = elide(text) if lang == "fr" else text
        msgs = CK.messages(text, lang=lang) + [{"role": "assistant", "content": _dump(target)}]
        yield text, record("codekit", "codekit", lang, msgs, template=tid)


def _page_files(title: str, heads: list[str], lang: str) -> list[dict]:
    sections = "\n".join(f"  <section>\n    <h2>{h}</h2>\n    <p>…</p>\n  </section>" for h in heads)
    html = (f'<!doctype html>\n<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n<title>{title}</title>\n'
            f'<link rel="stylesheet" href="style.css">\n</head>\n<body>\n  <h1>{title}</h1>\n{sections}\n</body>\n</html>\n')
    return [{"name": "index.html", "text": html}, {"name": "style.css", "text": "body { font-family: system-ui; }\n"}]


_PIC_ASK = {"fr": ["ajoute des images", "mets des photos dans la page", "illustre la page avec des photos",
                   "ajoute une photo pour chaque partie", "il faudrait des visuels", "mets une image de {x}"],
            "en": ["add pictures", "put some photos in the page", "illustrate the page with photos",
                   "add a photo for each section", "add a picture of {x}"]}  # fmt: skip


def gen_code_pictures(rng):
    from birds.canvas import codemedia as CM

    while True:
        lang = "fr" if rng.random() < 0.65 else "en"
        title, parts = rng.choice(K.PAGES_FR if lang == "fr" else K.PAGES_EN)
        parts = [p for p in parts if p[1]] [: rng.randint(2, 4)] + [p for p in parts if not p[1]][: rng.randint(0, 2)]
        rng.shuffle(parts)
        real = [p for p in parts if p[1]]
        tpl = rng.choice(_PIC_ASK[lang])
        if "{x}" in tpl:
            one = rng.choice(real)
            words, chosen = tpl.format(x=one[0]), [one]
        else:
            words, chosen = tpl, [p for p in parts if p[1]][: CM.MAX_PLANNED]
        files = _page_files(title, [p[0] for p in parts], lang)
        plan = {"images": [{"subject": s, "english": e, "alt": a} for s, e, a in chosen]}
        got = CM.check(plan)
        if got is None or len(got) != len(chosen):
            continue
        msgs = CM.messages(words, files, lang) + [{"role": "assistant", "content": _dump(plan)}]
        yield words + " |" + title + "|" + ",".join(p[0] for p in parts), record(
            "code_pictures", "code_pictures", lang, msgs, template="code_pictures")


# ================================================================ research_first (router « office »)
def gen_research_first(rng):
    btm = _btm()

    while True:
        lang = "fr" if rng.random() < 0.65 else "en"
        r = rng.random()
        if r < 0.45:
            kind, tpl, research = rng.choice(K.RESEARCH_FR if lang == "fr" else K.RESEARCH_EN)
            s = rng.choice(K.ENTITIES_FR if lang == "fr" else K.ENTITIES_EN)
            text = tpl.format(s=s)
            subject = re.sub(r"^(?:le |la |l'|les |the )", "", s)
            mods = [{"tool": "office", "args": {"kind": kind, "subject": subject, "research": research}}]
            tplid = "rf_entity"
        elif r < 0.7:
            t, subject = rng.choice(K.TOPICS_FR if lang == "fr" else K.TOPICS_EN)
            tpl = rng.choice(K.TOPIC_TPL_FR if lang == "fr" else K.TOPIC_TPL_EN)
            text = tpl.format(t=t, n=rng.choice([4, 5, 6, 8]))
            kind = "slides" if re.search(r"présentation|deck|slide", tpl) else "document"
            mods = [{"tool": "office", "args": {"kind": kind, "subject": subject, "research": "topic"}}]
            tplid = "rf_topic"
        else:
            tpl = rng.choice(K.OWN_FR if lang == "fr" else K.OWN_EN)
            text = tpl.format(a=rng.choice([120, 340, 860]), p=rng.choice([8, 12, 18]),
                              d=f"{rng.choice(['2026', 'DV'])}-{rng.randint(100, 999)}")  # fmt: skip
            if re.search(r"histoire|story|poème|poem", text):
                mods = []
            else:
                kind = ("email" if re.search(r"mail", text) else "sheet" if re.search(r"tableau de suivi", text) else
                        "slides" if re.search(r"présentation|slides|deck", text) else "document")  # fmt: skip
                mods = [{"tool": "office", "args": {"kind": kind}}]
            tplid = "rf_own"
        label = {"modules": mods, "agent": "off", "needs_web": False}
        if mods and not btm.check(text, None, label):
            continue
        rec = btm.router_record(text, lang, None, label, rng, "")
        yield text, record("research_first", "router", lang, rec["messages"], template=tplid)


# ================================================================ places_ask, brief_call, card_call
def gen_places_ask(rng):
    from birds.harness.agent import ASK_NOTE

    lead_fr = ["", "trouve-moi ", "je cherche ", "y a-t-il ", "où trouver "]
    lead_en = ["", "find me ", "I'm looking for ", "is there ", "where can I find "]
    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        what = rng.choice(K.PLACES_ASK_FR if lang == "fr" else K.PLACES_ASK_EN)
        text = rng.choice(lead_fr if lang == "fr" else lead_en) + what
        text = text[:1].upper() + text[1:] + ("" if rng.random() < 0.5 else " ?")
        answer = rng.choice(K.PLACES_ASK_ANSWERS_FR if lang == "fr" else K.PLACES_ASK_ANSWERS_EN)
        msgs = [{"role": "system", "content": _system(lang, rng)},
                {"role": "user", "content": text + ASK_NOTE[lang]}, {"role": "assistant", "content": answer}]
        yield text, record("places_ask", "places_ask", lang, msgs, template="places_ask")


def _native(sub: str, text: str, lang: str, call: dict, rng, reason: str | None) -> dict:
    btm = _btm()
    from birds.tools import BIRD_TOOLS, EXTRA_TOOLS

    tools = BIRD_TOOLS + [t for t in EXTRA_TOOLS if t["function"]["name"] in btm.NATIVE | {"make_chart"}]
    asst = {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
        "name": call["tool"], "arguments": call["args"]}}]}  # fmt: skip
    if reason:
        asst["reasoning_content"] = reason
    msgs = [{"role": "system", "content": _system(lang, rng)}, {"role": "user", "content": text}, asst]
    return record(sub, "tool_call_extra", lang, msgs, thinking=bool(reason), tools=tools, template=sub)


def gen_brief_call(rng):
    from birds.harness import catalog

    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        p = rng.choice(K.BRIEF_TOWNS_FR if lang == "fr" else K.BRIEF_TOWNS_EN)
        tpl = rng.choice(K.BRIEF_FR if lang == "fr" else K.BRIEF_EN)
        text = tpl.format(p=p)
        args = {"day": "tomorrow" if re.search(r"demain|tomorrow", tpl) else "today", "place": p}
        if re.search(r"sans la bourse|without", tpl):
            args["markets"] = "no"
        elif re.search(r"marchés|markets", tpl):
            args["markets"] = "yes"
        got, _why = catalog.check_args("get_brief", args)
        if got != args:
            continue
        reason = None
        if rng.random() < 0.3:
            reason = (f"La personne veut son brief {'de demain' if args['day'] == 'tomorrow' else 'du jour'} à {p}. "
                      "J'appelle get_brief avec la ville et le jour, rien d'autre." if lang == "fr" else
                      f"The person wants their {'tomorrow' if args['day'] == 'tomorrow' else 'today'} brief for {p}. "
                      "I call get_brief with the place and the day, nothing else.")  # fmt: skip
        yield text, _native("brief_call", text, lang, {"tool": "get_brief", "args": args}, rng, reason)


def gen_card_call(rng):
    from birds.harness import catalog

    while True:
        lang = "fr" if rng.random() < 0.6 else "en"
        x, name = rng.choice(K.CARD_FR if lang == "fr" else K.CARD_EN)
        text = rng.choice(K.CARD_TPL_FR if lang == "fr" else K.CARD_TPL_EN).format(x=x)
        text = elide(text) if lang == "fr" else text
        if text.startswith(x):
            text = text[:1].upper() + text[1:]
        args = {"name": name}
        if catalog.check_args("lookup_entity", args)[0] != args:
            continue
        reason = None
        if rng.random() < 0.3:
            reason = (f"« {name} » est une entrée d'encyclopédie (pas un terme à définir) : je demande sa fiche avec "
                      "lookup_entity, puis je réponds avec ce qu'elle dit." if lang == "fr" else
                      f"« {name} » is an encyclopedia entry (not a term to define): I fetch its card with "
                      "lookup_entity, then answer from it.")  # fmt: skip
        yield text, _native("card_call", text, lang, {"tool": "lookup_entity", "args": args}, rng, reason)


GENERATORS = {
    "edit_intent": gen_edit_intent,
    "canvas_patch": gen_canvas_patch,
    "canvas_route": gen_canvas_route,
    "draw_compose": gen_draw_compose,
    "draw_edit": gen_draw_edit,
    "chart_make": gen_chart_make,
    "chart_edit": gen_chart_edit,
    "data_plan": gen_data_plan,
    "workbook": gen_workbook,
    "workbook_look": gen_workbook_look,
    "memory": gen_memory,
    "codekit": gen_codekit,
    "code_pictures": gen_code_pictures,
    "research_first": gen_research_first,
    "places_ask": gen_places_ask,
    "brief_call": gen_brief_call,
    "card_call": gen_card_call,
    "ledger": gen_ledger,
}
TEACHER_SUBS = {"next_steps", "calc_code"}  # written by the teacher (work_v2_teacher.py), checked here too
_JSON_TASKS = {"next_steps", "edit_intent", "router", "draw_compose", "draw_edit", "data_plan", "workbook_plan", "memory_extract",
               "memory_classify", "codekit", "code_pictures", "ledger_plan"}  # fmt: skip


# ================================================================ validation, build
_NUM = re.compile(r"([+\-−]?)(\d[\d\u202f,]*(?:[.,]\d+)?)\s*(%?)")


def _to_float(raw: str) -> float:
    raw = raw.replace("\u202f", "")
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", raw):  # 1,200 (English thousands)
        raw = raw.replace(",", "")
    return float(raw.replace(",", "."))


def comment_numbers(msgs: list[dict]) -> list[str]:
    """Numbers of the final comment that are not the chart's: its values, the numbers in its labels and title, or
    the change in percent between its first and last value (the only figure a comment may compute)."""
    call = next((m for m in msgs if m.get("tool_calls")), None)
    if call is None:
        return []
    args = call["tool_calls"][0]["function"]["arguments"]
    rows = args.get("rows") or []
    allowed = {float(v) for r in rows for v in r[1:] if isinstance(v, (int, float))}
    for text in [args.get("title", ""), args.get("unit", "")] + [str(r[0]) for r in rows]:
        allowed |= {_to_float(n) for _s, n, _p in _NUM.findall(text)}
    vals = [r[1] for r in rows if len(r) > 1 and isinstance(r[1], (int, float))]
    if len(vals) >= 2 and vals[0]:
        allowed.add(float(abs(round((vals[-1] - vals[0]) / vals[0] * 100))))
    out = []
    for _sign, raw, _pct in _NUM.findall(msgs[-1].get("content") or ""):
        try:
            v = _to_float(raw.rstrip(","))
        except ValueError:
            continue
        if v not in allowed:
            out.append(raw)
    return out


def validate(rec: dict) -> list[str]:
    """The record schema (birds.schema.errors) plus the family's rules: JSON answers parse, tool calls are declared
    and their arguments pass the catalogue, nothing names the base model or the hardware, no CJK character, a
    chart comment carries only the chart's own numbers."""
    from birds.schema import errors

    out = errors(rec)
    if rec.get("family") != FAMILY or rec.get("sub") not in set(GENERATORS) | TEACHER_SUBS:
        out.append("not a work record")
    msgs = rec.get("messages") or []
    last = msgs[-1] if msgs else {}
    if rec.get("task") in _JSON_TASKS:
        try:
            obj = json.loads(last.get("content") or "")
        except json.JSONDecodeError:
            out.append("answer is not JSON")
            obj = None
        if not isinstance(obj, dict):
            out.append("answer is not a JSON object")
    for m in msgs:
        if m.get("role") != "assistant":
            continue
        text = (m.get("content") or "") + " " + (m.get("reasoning_content") or "")
        if _BRAND.search(text):
            out.append("brand rule: base model, hardware or host named")
        if _CJK.search(text):
            out.append("CJK characters in an answer")
        for c in m.get("tool_calls") or []:
            fn = c["function"]
            out += [f"{fn['name']}: {e}" for e in call_errors(fn["name"], fn["arguments"], rec.get("tools") or [])]
    if rec.get("task") == "tool_loop":
        bad = comment_numbers(msgs)
        if bad:
            out.append(f"chart comment carries a number that is not the chart's: {bad[0]}")
    return out


_JTYPES = {"string": str, "number": (int, float), "integer": int, "boolean": bool, "array": list, "object": dict,
           "null": type(None)}  # fmt: skip


def _type_ok(value, spec: dict) -> bool:
    types = spec.get("type")
    if types is None:
        return True
    types = types if isinstance(types, list) else [types]
    if isinstance(value, bool) and "boolean" not in types:
        return False
    return any(isinstance(value, _JTYPES[t]) for t in types if t in _JTYPES)


def call_errors(name: str, args, tools: list[dict]) -> list[str]:
    """A tool call against the declared schema: the tool is offered, its required arguments are there, no unknown
    argument, types and enums respected (one level, enough for Bird's flat tools)."""
    fn = next((t["function"] for t in tools if t.get("function", {}).get("name") == name), None)
    if fn is None:
        return ["tool not declared"]
    if not isinstance(args, dict):
        return ["arguments are not an object"]
    props = fn.get("parameters", {}).get("properties", {})
    out = [f"missing {k}" for k in fn.get("parameters", {}).get("required", []) if k not in args]
    for k, v in args.items():
        spec = props.get(k)
        if spec is None:
            out.append(f"unknown argument {k}")
        elif not _type_ok(v, spec):
            out.append(f"{k} has the wrong type")
        elif "enum" in spec and v not in spec["enum"]:
            out.append(f"{k} not in enum")
    return out


def _key(sub: str, ask: str, rec: dict) -> str:
    last = rec["messages"][-1]
    body = (last.get("content") or "") + _dump(last.get("tool_calls") or [])
    return sub + "|" + fold(ask) + "|" + hashlib.sha1(body.encode()).hexdigest()[:16]


def build(seed: int = 0, scale: float = 1.0, only: list[str] | None = None, gate=None, log=None) -> dict:
    """{"train": [...], "eval": [...], "manifest": {...}}. Deterministic for a seed."""
    from birds.synth.work_contam import Gate

    gate = gate or Gate()
    train, evals = [], []
    manifest: dict = {"family": FAMILY, "source": SOURCE, "seed": seed, "scale": scale, "now": NOW.isoformat(),
                      "gate": gate.stats(), "subs": {}}  # fmt: skip
    for sub, n0 in TARGETS.items():
        if only and sub not in only:
            continue
        n = max(1, int(round(n0 * scale)))
        rng = random.Random(f"{seed}-{sub}")
        kept: list[dict] = []
        seen: set[str] = set()
        per_ask: Counter = Counter()
        why: Counter = Counter()
        tries = 0
        for ask, rec in GENERATORS[sub](rng):
            tries += 1
            if len(kept) >= n or tries > n * 60:
                break
            errs = validate(rec)
            if errs:
                why["invalid:" + errs[0][:40]] += 1
                continue
            words = ask.split(" |")[0]
            hit = gate.hit(words)
            if hit:
                why["contamination"] += 1
                continue
            k = _key(sub, ask, rec)
            if k in seen:
                why["duplicate"] += 1
                continue
            if per_ask[fold(ask)] >= MAX_PER_ASK:
                why["same_words_cap"] += 1
                continue
            seen.add(k)
            per_ask[fold(ask)] += 1
            kept.append(rec)
        ev = tr = 0
        for i, rec in enumerate(kept):
            h = int(hashlib.sha1(f"{seed}|{_key(sub, '', rec)}".encode()).hexdigest(), 16) % 1000
            split = "eval" if h < EVAL_SHARE * 1000 else "train"
            rec["id"] = f"{SOURCE}-{sub}-{split}-{i:06d}"
            (evals if split == "eval" else train).append(rec)
            ev, tr = ev + (split == "eval"), tr + (split == "train")
        langs = Counter(r["lang"] for r in kept)
        manifest["subs"][sub] = {
            "target": n, "kept": len(kept), "train": tr, "eval": ev, "tries": tries, "rejected": dict(why),
            "fr": langs["fr"], "en": langs["en"], "thinking": sum(r["thinking"] for r in kept),
            "distinct_answers": len({_key(sub, "", r) for r in kept}),
            "templates": dict(Counter(r["template"] for r in kept).most_common()),
        }  # fmt: skip
        if log:
            log(sub, manifest["subs"][sub]["kept"], "/", n, dict(why))
    manifest["total"] = {"train": len(train), "eval": len(evals),
                         "thinking": sum(r["thinking"] for r in train + evals),
                         "fr": sum(r["lang"] == "fr" for r in train + evals),
                         "en": sum(r["lang"] == "en" for r in train + evals)}  # fmt: skip
    return {"train": train, "eval": evals, "manifest": manifest}


__all__ = ["GENERATORS", "TARGETS", "build", "fold", "make_doc", "record", "validate"]
