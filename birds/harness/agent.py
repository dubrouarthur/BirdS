"""The agent loop: render -> generate -> parse -> run tools -> repeat, with every limit enforced in code."""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from birds.harness import (
    agentfirst,
    brandguard,
    calc,
    chartedit,
    codearms,
    compaction,
    correction,
    deliveries,
    facts,
    followup,
    giveup,
    guard,
    inline_edit,
    intents,
    meter,
    outbound,
    persist,
    refusal,
    repair,
    repeats,
    router,
    selfcheck,
    toolresult,
    turnchecks,
)
from birds.harness import figures as figcheck
from birds.harness import plan as taskplan
from birds.harness import reflexion as reflex
from birds.harness.config import Config, Context, python_on
from birds.harness.lang import guess as lang_guess
from birds.harness.llm import STOP, Cancelled, EndpointError, accepts
from birds.harness.models import ModelTemplate, close_reasoning, label_of, reasoning_off_of, sampling_of, spec_of
from birds.harness.tools import TOOLS, make_search
from birds.harness.tools import places as places_tool
from birds.parse import dangling_call, multiple_calls, parse_output, parse_step
from birds.recall_schemas import RECALL_NAMES
from birds.render import prompt as render_prompt
from birds.sources.identity import DEFAULT_SYSTEM  # same text as docs/PERSONA.md
from birds.tools import EXTRA_TOOL_NAMES, PRODUCT_TOOLS

# calm, actionable endings (birds/harness/giveup.py): never harness jargon, never « reformulez »
FALLBACK = giveup.GIVE_UP
OUT_OF_TIME = giveup.OUT_OF_TIME
# The same writer may have several distinct deliverables or a corrected call. Keep
# the schema visible. The exact call stays marked, and the action budget still applies.
_DOCUMENT_WRITERS = frozenset({"make_document", "make_slides", "make_sheet", "make_deck", "make_word",
                               "make_excel", "edit_office_file", "run_office_script", "edit_workbook"})
# The repeat guard decides call by call (unsloth2 lot A, 10/12/2026). A call counts as done only once it ran without a
# passing failure (toolerrors.transient). The same test, command or file read is new work again after anything that
# may have changed files or results since (« pytest » → fix → « pytest »): CHANGING_TOOLS clear the keys of
# RERUN_AFTER_WORK, never their own. Before: 9 legitimate calls of 10 scripted scenarios refused, now 0.
RERUN_AFTER_WORK = frozenset({"run_command", "run_python", "read_file", "project_run", "project_read",
                              "project_files", "project_search"})  # fmt: skip
CHANGING_TOOLS = frozenset({"run_command", "run_python", "project_edit", "project_run", "file_job"}) | frozenset(
    guard.SIDE_EFFECT_TOOLS)
SAME_CALL = ("Error: {name} was already called with these exact arguments and its result is above.{recall} Do not "
             "repeat it: use that result now, either to answer the user or to call the next tool the request needs.")
# calls written past cfg.max_calls_per_step: never run, never silent (the model must not describe a result it did not
# get); the same short shape as any tool result, in the conversation's language
OVER_CAP = {
    "fr": "Pas encore exécuté, limite de {n} appels par étape. Rappelle {name} avec les mêmes arguments à ta prochaine"
          " étape, puis sers-toi de son résultat ; d'ici là, ne donne aucun résultat pour cet appel.",
    "en": "Not run yet, limit of {n} calls per step. Call {name} again with the same arguments in your next step, then"
          " use its result; until then, give no result for this call.",
}  # fmt: skip
NO_FILE = {
    "fr": "Le fichier n'est pas encore créé : « Créer le fichier » le génère maintenant.",
    "en": "The file is not created yet: “Create the file” makes it now.",
}
# the content written inline is kept; only the false claim goes, and one line says how to get the file
FILE_PENDING = {
    "fr": "Le fichier n'est pas encore créé : « Créer le fichier » le génère avec ce contenu.",
    "en": "The file is not created yet: “Create the file” makes it with this content.",
}
_FILE_KINDS = (
    (r"pr[ée]sentation|diapo\w*|slides?|deck|pptx|powerpoint",
     ("la présentation", "Crée la présentation avec ce contenu.", "Crée la présentation : "),
     ("the deck", "Create the deck with this content.", "Create the deck: ")),
    (r"tableur|tableau excel|feuille de calcul|excel|xlsx|spreadsheet|sheet",
     ("le tableur", "Crée le tableur avec ce contenu.", "Crée le tableur : "),
     ("the spreadsheet", "Create the spreadsheet with this content.", "Create the spreadsheet: ")),
    (r".",
     ("le document", "Crée le document Word avec ce contenu.", "Crée le document : "),
     ("the document", "Create the Word document with this content.", "Create the document: ")),
)  # fmt: skip


def drop_sentences(content: str, claim: re.Pattern) -> str:
    """The answer without the sentences (or lines) ``claim`` matches; table rows and code are never touched."""
    out, pos, text = [], 0, content or ""
    for sep in [*_SENTENCE.finditer(text), None]:
        end = sep.start() if sep else len(text)
        sent = text[pos:end]
        if not (claim.search(sent) and "|" not in sent and "```" not in sent):
            out.append(sent + (sep.group(0) if sep else ""))
        pos = sep.end() if sep else end
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()


def file_chips(request: str, lang: str, kept: bool) -> list[dict]:
    """The one-click way to the file the answer claimed: the make_* tool on the content already written (``kept``),
    else on the request itself."""
    en = lang == "en"
    for rx, fr_words, en_words in _FILE_KINDS:
        if re.search(rf"\b(?:{rx})", request or "", re.I) or rx == r".":
            words = en_words if en else fr_words
            prompt = words[1] if kept else (words[2] + str(request or "").strip())[:190]
            return [{"label": "Create the file" if en else "Créer le fichier", "prompt": prompt}]
    return []
# The answer says a file exists ("diapositive 6, intégrée à votre présentation") while no make_* tool ran.
_EDIT_ASK = re.compile(
    r"\b(?:ajoute[rz]?|modifie[rz]?|met[sz]? à jour|mettre à jour|add (?:a|an|one) (?:slide|section|sheet)|update)\b",
    re.I,
)
# Only a claim that something was done to a file counts: "prête", "disponible" or "ready" also describe an inline
# answer ("pour que votre présentation soit prête"), so they are not claims.
_FILE_CLAIM = re.compile(
    r"\b(?:fichier|pr[ée]sentation|diapositive|diapo|document|tableur|file|deck|presentation|slide|spreadsheet)\b"
    r".{0,40}\b(?:int[ée]gr[ée]e?s?|mise? à jour|ajout[ée]e?s?|enregistr[ée]e?s?|integrated|updated|saved|added)\b|"
    # the other order: « la section a été ajoutée au document », « added to the deck »
    r"\b(?:int[ée]gr[ée]e?s?|ajout[ée]e?s?|enregistr[ée]e?s?|integrated|added|saved)\s+(?:au|à la|à votre|dans (?:le|la|"
    r"votre)|to (?:the|your)|in(?:to)? (?:the|your))\s+(?:fichier|pr[ée]sentation|document|tableur|file|deck|"
    r"presentation|spreadsheet)\b",
    re.I | re.S,
)
# A file named in the answer as changed (« Je l'ai intégré dans le fichier index.html existant », « I've updated
# style.css »), either order. Checked against the files really written in the turn (live 29/11/2026: the claim stood,
# read_file had failed and nothing was written).
_NAMED_FILE = re.compile(r"\b[\w-]{1,60}\.(?:html?|css|js|py|docx|pptx|xlsx|md|txt|csv|json)\b", re.I)
_CLAIM_VERB = re.compile(r"\b(?:int[ée]gr[ée]e?s?|ajout[ée]e?s?|modifi[ée]e?s?|mise? à jour|enregistr[ée]e?s?|"
                         r"remplac[ée]e?s?|r[ée][ée]crite?s?|integrated|updated|added|saved|modified|rewritten|"
                         r"replaced)\b", re.I)  # fmt: skip
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
# Only Bird's own claim of a change counts (« je l'ai intégré », « I've updated », « style.css est maintenant à jour »):
# a how-to answer describes files in the passive (« package.json est mis à jour par npm install », « settings.py is
# updated whenever you add an app ») and is never rewritten.
_OWN_CLAIM = re.compile(
    r"\b(?:j['’]ai|je\s+l['’]ai|je\s+les\s+ai|nous\s+avons)\s+(?:\w+\s+){0,3}?" + _CLAIM_VERB.pattern[2:-2] + r"\b|"
    r"\b(?:i['’]ve|i\s+have)\s+(?:\w+\s+){0,3}?" + _CLAIM_VERB.pattern[2:-2] + r"\b|"
    r"\bi\s+(?:just\s+|also\s+)?(?:integrated|updated|added|saved|modified|rewrote|replaced)\b|"
    r"\b(?:est|sont|is|are)\s+(?:maintenant|d[ée]sormais|now)\s+(?:\w+\s+)?"
    r"(?:[àa]\s+jour|up\s+to\s+date|" + _CLAIM_VERB.pattern[2:-2] + r")",
    re.I,
)
NO_EDIT = {
    "fr": "Je n'ai pas modifié {name} : aucun fichier n'a changé dans ce tour.",
    "en": "I did not change {name}: no file changed in this turn.",
}


def unmade_claims(content: str, made: list[str], lang: str = "fr") -> str:
    """The answer with each sentence where Bird claims it changed a named file, while no tool wrote that file in
    this turn, replaced by a plain statement in the turn's language (the harness checks, nothing is invented).
    ``made``: the files written."""
    text = content or ""
    if not _OWN_CLAIM.search(text) or not _NAMED_FILE.search(text):
        return text
    names = {str(m).replace("\\", "/").rsplit("/", 1)[-1].lower() for m in made or []}
    out, pos = [], 0
    for sep in [*_SENTENCE.finditer(text), None]:
        end = sep.start() if sep else len(text)
        sent = text[pos:end]
        claimed = [f.group(0) for f in _NAMED_FILE.finditer(sent) if f.group(0).lower() not in names]
        if claimed and _OWN_CLAIM.search(sent) and not sent.rstrip().endswith("?"):
            sent = NO_EDIT["en" if lang == "en" else "fr"].format(name=claimed[0])
        out.append(sent + (sep.group(0) if sep else ""))
        pos = sep.end() if sep else end
    return "".join(out)


# « Voici la version en noir et blanc : photo-converti-nb.jpg. » while no tool ran (live 09/12/2026, after two real
# conversions of the same picture): a file handed over by name that nobody made. Checked against the files of the
# conversation; only a sentence that presents the file as delivered, never advice (« enregistrez-le sous x.jpg »).
_DELIVERED_FILE = re.compile(r"\b[\w-]{1,80}\.(?:jpe?g|png|webp|gif|pdf|zip|xlsx|docx|pptx|csv)\b", re.I)
_HANDS_OVER = re.compile(
    r"\b(?:voici|voil[àa]|here\s+is|here['’]s|here\s+are)\b|\b(?:est|sont|is|are)\s+(?:pr[êe]te?s?|ready|disponibles?|"
    r"available)\b|\b(?:j['’]ai|i['’]ve|i\s+have)\s+(?:\w+\s+){0,2}?(?:cr[ée]{2}|g[ée]n[ée]r[ée]|converti|produit|"
    r"created|generated|converted|made)\b", re.I)  # fmt: skip
NO_SUCH_FILE = {
    "fr": "Je n'ai pas créé {name} : aucun fichier n'a été produit dans ce tour.",
    "en": "I did not make {name}: no file was produced in this turn.",
}


def phantom_files(content: str, known, lang: str = "fr") -> str:
    """The answer with each sentence that hands over a named file nobody has (not among ``known``: the files of the
    conversation, those made in this turn, the names the user wrote) replaced by a plain statement."""
    text = content or ""
    if not _DELIVERED_FILE.search(text):
        return text
    have = {str(n).replace("\\", "/").rsplit("/", 1)[-1].lower() for n in known or []}
    out, pos = [], 0
    for sep in [*_SENTENCE.finditer(text), None]:
        end = sep.start() if sep else len(text)
        sent = text[pos:end]
        ghost = [f.group(0) for f in _DELIVERED_FILE.finditer(sent) if f.group(0).lower() not in have]
        if ghost and _HANDS_OVER.search(sent) and not sent.rstrip().endswith("?"):
            sent = NO_SUCH_FILE["en" if lang == "en" else "fr"].format(name=ghost[0])
        out.append(sent + (sep.group(0) if sep else ""))
        pos = sep.end() if sep else end
    return "".join(out)


def file_turn(request: str, attached: bool, steps=()) -> bool:
    """A turn about the user's files, where a claim that one was changed can be checked: a file-edit ask, a file
    attached, a file named in a request that is not a question, or a file read in the run. A how-to question with no
    file (« À quoi sert package.json ? ») is not one."""
    req = request or ""
    if attached or _file_edit_ask(req, attached) or any(getattr(s, "tool", "") == "read_file" for s in steps or ()):
        return True
    return bool(_NAMED_FILE.search(req) and _EDIT_ASK_ANY.search(req) and not _HOWTO.search(req)
                and not req.rstrip().endswith("?"))  # fmt: skip


# an edit verb, for a request that names its file (« corrige index.html », « intègre-le dans style.css »)
_EDIT_ASK_ANY = re.compile(
    r"\b(?:ajoute[rz]?|modifie[rz]?|met[sz]?\s+à\s+jour|mettre\s+à\s+jour|corrige[rz]?|r[ée]pare[rz]?|int[èée]gre[rz]?|"
    r"change[rz]?|remplace[rz]?|r[ée][ée]cri[st]|add|update|fix|change|replace|rewrite|edit|integrate)\b",
    re.I,
)


# A how-to question ("Comment ajouter une diapo dans PowerPoint ?") asks for steps, not for a file.
_HOWTO = re.compile(
    r"^\s*(?:comment|how|pourquoi|why|o[uù]|where|quand|when|est-ce qu)\b|\b(?:how (?:do|can|to|should)|"
    r"comment (?:faire|on|je|puis|peut))\b",
    re.I,
)
NO_FILE_NUDGE = (
    "No file exists: nothing was created or updated, because no make_* tool ran. Call the make_* tool now with the "
    "full content, or tell the user plainly that no file was produced."
)
NO_CHART_NUDGE = (
    "No chart was shown: call make_chart now with the figures, or say plainly that you have no figures to chart."
)
# Words that are not about a chart: « charte graphique », « identité graphique », « courbe en J »,
# « courbe d'apprentissage ». They are removed before any chart test (live model: « Rédige une charte graphique »
# made a correct document, was then reminded to call make_chart and answered « pas de chiffres à chartier »).
_NOT_CHART = re.compile(
    r"\b(?:chartes?|identit[ée]s?|lignes?|cr[ée]ations?|conceptions?|design|arts?|interfaces?|univers|rep[èe]res?|"
    r"cartes?|signal[ée]tiques?|moteurs?|logiciels?|suites?|cartes?)\s+graphiques?\b|"
    r"\bcourbes?\s+(?:en\s+[a-z]\b|d['’]apprentissage|de\s+gauss|de\s+niveau|de\s+bézier|de\s+bezier)|"
    # diagrams with no figures: a Gantt, a flowchart, UML, Venn or PERT is written in text, never by make_chart
    r"\bdiagrammes?\s+(?:de\s+|d['’]\s*)?(?:gantt|flux|s[ée]quence|classes?|uml|pert|ishikawa|cas d['’]utilisation|"
    r"activit[ée]s?|architecture|venn|d[ée]ploiement|[ée]tats?)\b|"
    r"\b(?:gantt|flow|org|organi[sz]ation(?:al)?|sequence)\s*(?:charts?|diagrams?)\b",
    re.I,
)
# A chart noun in the user's own words: make_chart is offered (an extra tool, nothing else). « secteurs » and
# « barres » alone are not chart nouns (« les secteurs qui recrutent », « barres de céréales »).
_CHART_ASK = re.compile(
    r"\b(?:graphiques?|graphes?|graphs?|courbes?|diagrammes?|camemberts?|histogrammes?|histograms?|charts?|plots?|"
    r"plotting|visualis\w*|visualiz\w*|repr[ée]sent\w* graphiquement|en barres|sous forme de (?:barres|b[âa]tons|"
    r"camembert|courbe|graphique)|bar charts?|line charts?|pie charts?)\b",
    re.I,
)
# A clear request for one: an action verb shortly before a chart noun (« fais un graphique », « trace la courbe »,
# « refais-le en courbe », « make a bar chart »), or a bare verb « plot / visualise »; or figures in the message.
_CHART_VERB = re.compile(
    r"\b(?:re)?(?:mett\w*|met|pass\w*|fai[st]e?s?|faites|faire|fasse|trac\w*|montr\w*|cr[ée]\w*|g[ée]n[èée]r\w*|dessin\w*|affich\w*|produi\w*|"
    r"pr[ée]par\w*|sort\w*|mets|mettez|transform\w*|convert\w*|make|draw|show|create|generate|build|render|"
    r"turn|redo|do|give|want|veux|voudrais|aimerais)\b[^.?!\n]{0,40}?\b(?:en\s+|in\s+|as\s+(?:an?\s+)?)?"
    r"(?:graphiques?|graphes?|graphs?|courbes?|diagrammes?|camemberts?|histogrammes?|histograms?|charts?|plots?|"
    r"barres|b[âa]tons|secteurs|lines?|bars?|pies?)\b|"
    r"(?:^|[.!?\n]\s*)(?:plot|chart|graph|visualis\w*|visualiz\w*|repr[ée]sente\w*)\b|"
    r"\b(?:you|tu|vous)\s+(?:please\s+)?(?:graph|plot|chart|visuali[sz]e)\b",  # « can you graph this for me »
    re.I,
)
_NUMBER = re.compile(r"(?<![\w])\d+(?:[.,]\d+)?")
EDIT_NUDGE = (
    "The user asked to change the chart shown in your previous answer, and no new version was made. Call edit_chart "
    "now with only the change asked (for example {\"colors\": {\"T1\": \"blue\"}}, {\"type\": \"line\"} or "
    "{\"sort\": \"desc\"}). Never write the chart or its data as text."
)
# what the answer says when the chart it wrote as text was made into the chart, and nothing else was left
LEAK_DONE = {"fr": "Voici le graphique mis à jour.", "en": "Here is the updated chart."}
NO_CHART = {
    "fr": "Je n'ai pas encore de chiffres sûrs pour tracer ce graphique. Donnez-moi les valeurs à tracer "
    "(« 2022 : 120 ; 2023 : 135 »), ou je les cherche pour vous.",
    "en": "I have no reliable figures to chart yet. Give me the values to plot (“2022: 120; 2023: 135”), or I "
    "can look them up for you.",
}

# the same, for a change to the chart shown that made no new version: its figures are there, the change was not read
NO_CHART_EDIT = {
    "fr": "Je n'ai pas pu modifier le graphique cette fois. Dites-moi le changement voulu : une couleur par barre, le "
    "type, le tri, le titre, une valeur à ajouter ou retirer.",
    "en": "I could not change the chart this time. Tell me the change you want: a colour per bar, the type, the "
    "order, the title, a value to add or remove.",
}


def chart_chips(request: str, lang: str) -> list[dict]:
    """The next step of NO_CHART: look the figures up, then draw them (a request the user could have typed)."""
    ask = str(request or "").strip()[:150]
    if lang == "en":
        return [{"label": "Look up the figures", "prompt": f"Look up the figures on the web, then chart them: {ask}"}]
    return [{"label": "Chercher les chiffres", "prompt": f"Cherche les chiffres sur le web, puis trace le graphique : "
                                                          f"{ask}"}]  # fmt: skip
# An answer that presents a chart ("Voici la courbe du CA :") although none was shown. Tested on the answer
# without _NOT_CHART words (« Voici une proposition de charte graphique », « Voici l'idée de la courbe en J »).
_CHART_CLAIM = re.compile(
    r"\b(?:voici|voil[àa]|ci-dessous|here(?: is|'s)|below)\b.{0,30}\b(?:graphique|graphe|courbe|camembert|diagramme|"
    r"histogramme|chart|graph|plot)",
    re.I | re.S,
)


# BirdImage pictures one turn may make for a presentation or a document it illustrates (owner, 17/12/2026)
ILLUSTRATED_MAX = 4

class _ClaimLine:
    """A sentence that presents a chart (« Voici le graphique de l'évolution : »), on its own words."""

    @staticmethod
    def search(sent: str):
        return _CHART_CLAIM.search(_chart_words(sent))


_CHART_CLAIM_LINE = _ClaimLine()


def _chart_words(text: str) -> str:
    return _NOT_CHART.sub(" ", text or "")


def chart_claim(answer: str) -> bool:
    """The answer presents a chart (« Voici le graphique : »)."""
    return bool(_CHART_CLAIM.search(_chart_words(answer)))


_TYPE_WORDS = (("line", r"courbe|line|évolution|evolution"), ("pie", r"camembert|secteurs|pie|donut"),
               ("bar", r"barres?|bâtons|histogramme|bar"))  # fmt: skip


def chart_nudge(request: str, messages: list[dict]) -> str:
    """NO_CHART_NUDGE, plus what a follow-up ("refais-le en courbe") needs: where the data is, and the type asked.
    Live model, « refais-le en courbe » after a bar chart: reminded with the bare nudge, it wrote "Voici la courbe :"
    again without calling the tool."""
    out = NO_CHART_NUDGE
    if any(
        "graphique affiché :" in str(m.get("content")) or "chart shown :" in str(m.get("content")) for m in messages
    ):
        out += " The earlier chart's columns and rows are in the memo of your previous answer: reuse them."
    kind = next((k for k, rx in _TYPE_WORDS if re.search(rf"\b(?:{rx})\b", request or "", re.I)), None)
    if kind:
        out += f' Use "type": "{kind}".'
    return out


# "Explique ce qu'est un histogramme": a question about charts, not a request for one (no nudge).
_ABOUT_CHARTS = re.compile(
    r"^\s*(?:explique|expliquez|explain|d[ée]finis|define|qu['’]est[- ]ce|what (?:is|are)|c['’]est quoi)\b", re.I
)
# How-to, advice or definition about charts: steps in a sheet tool, which chart to pick, what a chart is. No chart
# is drawn and make_chart is not offered (« comment faire un graphique dans Excel ? », « tuto pour faire une courbe
# sur Excel », « quel graphique choisir pour une répartition ? », « différence entre histogramme et barres »).
_CHART_HOWTO = re.compile(
    r"\b(?:comment|how\s+(?:do|can|to|should|would)|tuto\w*|tutorial|[ée]tapes?\s+pour|steps?\s+to|proc[ée]dure\s+pour|"
    r"m[ée]thode\s+pour|astuces?\s+pour|explique\w*|expliquer|explain\w*|d[ée]finition|define|diff[ée]rences?\s+entre|"
    r"difference\s+between|(?:quel|quelle|which|what)\s+(?:type\s+de\s+|sorte\s+de\s+|kind\s+of\s+|type\s+of\s+)?"
    r"(?:graphique|graphe|diagramme|chart|graph|visuali[sz]ation)s?\s+(?:choisir|utiliser|privil[ée]gier|"
    r"pour|to\s+(?:use|choose|pick)|should|is\s+best|est\s+le\s+(?:plus|mieux))|"
    r"(?:quand|when)\s+(?:utiliser|use|choisir)|dans\s+quels?\s+cas|in\s+which\s+cases?|c['’]est\s+quoi|"
    r"qu['’]est[- ]ce\s+qu)\b|"
    r"\b(?P<tool>dans|sous|avec|sur|on|in|with|using)\s+(?:excel|word|powerpoint|power\s?point|google\s+sheets|sheets|"
    r"libreoffice|calc|numbers|power\s?bi|tableau|looker|matplotlib|python|r)\b[^.?!\n]{0,40}"
    r"(?:\?|$)|\b(?:crois[ée]s?\s+dynamiques?|pivot\s+charts?|tableaux?\s+crois[ée]s?)\b",
    re.I,
)
# A sheet tool named with a how-to verb (« insérer un graphique dans Word », « ajouter une courbe de tendance »)
_SHEET_HOWTO = re.compile(
    r"\b(?:ins[ée]rer|ajouter|modifier|changer|mettre\s+en\s+forme|formater|insert|add|format|customi[sz]e|"
    r"courbe\s+de\s+tendance|trendline|axe\s+secondaire|secondary\s+axis|l[ée]gende|legend)\b",
    re.I,
)


_DO_CHART = re.compile(
    r"^\s*(?:(?:peux-tu|pourrais-tu|tu peux|tu pourrais|pouvez-vous|can you|could you|please)\s+)?(?:me\s+)?"
    r"(?:fais|fait|faites|refais|trace|tracez|dessine|montre|affiche|g[ée]n[èe]re|cr[ée]e|mets|make|draw|plot|show|"
    r"create|generate|build|chart|graph|visualise|visualize|represent[ez]?)\b",
    re.I,
)


def chart_howto(text: str) -> bool:
    """A question ABOUT making or choosing a chart, not a request for one. The user's own figures (two numbers or
    more) always make it a request: « comment représenter ça : T1 120, T2 135 ? » is drawn."""
    words = _chart_words(text)
    if len(_NUMBER.findall(re.sub(r"\b(?:19|20)\d\d\b", " ", words))) >= 2:
        return False
    if _DO_CHART.match(words) and not re.match(r"^\s*\S+(?:[\s-]+(?:moi|me|nous|us))?\s+(?:comment|how)\b", words, re.I):
        return False  # « fais un graphique des ventes et explique la tendance »: a request that also asks for words
    if _HOWTO.search(words) or _ABOUT_CHARTS.search(words):
        return True
    m = _CHART_HOWTO.search(words)
    if not m:
        return False
    if m.group("tool"):
        return bool(_SHEET_HOWTO.search(words) or _HOWTO.search(words) or re.search(r"\bcomment\b|\bhow\b", words, re.I))
    return True


# an answer that only announces work the model could do now (« je reviens sur l'image », « je vais vérifier »)
_PROMISE = re.compile(
    r"\b(?:je (?:reviens|vais (?:relire|reprendre|vérifier|verifier|chercher|rechercher|récupérer|recuperer|compléter|"
    r"completer|regarder|lire|analyser|créer|creer|préparer|preparer|refaire|corriger|ajouter|calculer)|m'en occupe|"
    r"m'y (?:mets|remets))|let me (?:check|look|read|search|fix|add|redo|create)|i(?:'ll| will) (?:check|look|go back|"
    r"read|search|fix|add|redo|create|re-?read))\b",
    re.I,
)
MAKE_RETRY = (
    "Your {tool} call was refused because its arguments were invalid: {error}. The tool works: call {tool} again now "
    "with the arguments fixed (arrays and objects as JSON values, never as a string), then answer with one sentence. "
    "Never say the tool is unavailable."
)
OFFICE_RETRY = (
    "Your {tool} call on the person's file changed nothing, so no new version exists: {error}. The tool works: call "
    "{tool} again now with only the corrected operations (or the corrected script), then answer from its report. "
    "Never answer that it is done, and never promise a correction for later."
)
DO_IT_NUDGE = (
    "Do it now, in this turn: call the tool you need (for example read_file on the attached file or image) and then "
    "answer with the result. Do not wait for the user to confirm."
)
LANG_NUDGE = {  # « Noté. Je vais donc répondre en français. » (live 02/12, haiku): the answer itself, rewritten
    # « Here is the same answer, now entirely in English: » (production, 02/12/2026): the first words are the answer's
    "fr": "The user writes in French and your answer is not in French: write your whole answer again now, entirely in "
    "French (a poem, a quote or an example too). Start directly with its first sentence: no line about the "
    "language, this note or the rewriting.",
    "en": "The user writes in English and your answer is not in English: write your whole answer again now, entirely "
    "in English (a poem, a quote or an example too). Start directly with its first sentence: no line about the "
    "language, this note or the rewriting.",
}
# a lead-in about the rewrite itself, never part of the answer: « Here is the same answer, now entirely in English: »,
# « Voici la même réponse, entièrement en français : », « (Réponse réécrite en français) »
_REWRITE_LEAD = re.compile(
    r"\A\W*(?:(?:here(?:'s|\s+is)|below\s+is|this\s+is)\s+(?:the\s+same|my|the|your|an?)\s+(?:\w+\s+){0,2}?"
    r"(?:answer|response|reply|text|version)\b[^\n]{0,80}?\b(?:same|again|rewritten|re-?written|now|entirely|fully|"
    r"in\s+(?:english|french))\b"
    r"|voici\s+(?:la\s+m[êe]me|ma|la|une?|votre)\s+(?:\w+\s+){0,2}?(?:r[ée]ponse|version|texte)\b[^\n]{0,80}?"
    r"(?:m[êe]me|[àa]\s+nouveau|de\s+nouveau|r[ée][ée]crite?|reformul[ée]e?|enti[èe]rement|int[ée]gralement|"
    r"maintenant|en\s+(?:fran[çc]ais|anglais))"
    r"|\(?\s*(?:r[ée]ponse|answer|response)\s+(?:r[ée][ée]crite|rewritten|traduite|translated)\b)"
    r"[^\n]*?[:.)]?[ \t]*\n+",
    re.I,
)


def strip_rewrite_lead(text: str) -> str:
    """The answer without a first line that only talks about its own rewrite (after the harness's language note)."""
    out = _REWRITE_LEAD.sub("", text or "", count=1)
    return out if out.strip() else text
# the model answered the reminder instead of rewriting its answer: « Noté. Je vais donc répondre en français. »
_META_ACK = re.compile(
    r"^\W*(?:(?:not[ée]|ok(?:ay)?|d'accord|entendu|compris|bien re[çc]u|understood|noted|got it|sure)\b[\s,.!:]*)?"
    r"(?:je vais (?:donc |maintenant )?(?:r[ée]pondre|[ée]crire|r[ée]diger|reformuler)|j'[ée]cris (?:donc )?en|"
    r"i will (?:now )?(?:answer|write|reply|rewrite)|i'll (?:now )?(?:answer|write|reply|rewrite))\b[^\n]{0,80}$|"
    r"^\W*(?:not[ée]|understood|noted|compris|entendu)\W*$",
    re.I,
)
SCRIPT_NUDGE = {
    "fr": "Your answer contains Chinese, Japanese or Korean characters: write it again entirely in French, in the Latin "
    "alphabet, with names and email addresses exactly as in the results.",
    "en": "Your answer contains Chinese, Japanese or Korean characters: write it again entirely in English, in the "
    "Latin alphabet, with names and email addresses exactly as in the results.",
}
TRANSLATE_NUDGE = {
    "en": "The user asked for a translation into English, and your answer is still in French: write the whole "
    "translation in English now.",
    "fr": "The user asked for a translation into French, and your answer is still in English: write the whole "
    "translation in French now.",
}
# stop reasons after which a last answer is attempted before the generic fallback
_SALVAGE = {"max_steps", "invalid_tool_calls", "loop", "empty_output", "malformed_output"}
LAST_CHANCE = {
    "fr": "[Consigne interne] Réponds maintenant à ma demande, sans appeler d'outil, avec ce que tu sais déjà et ce que "
    "les étapes précédentes ont trouvé. Si une information manque, dis-le simplement en une phrase.",
    "en": "[Internal instruction] Answer my request now, without calling any tool, using what you already know and "
    "what the previous steps found. If something is missing, say so plainly in one sentence.",
}
CODE_LAST_CHANCE = {
    "fr": "Livre maintenant la page complète, sans outil ni introduction. Écris chaque fichier dans un bloc "
    "```langage nom.ext, y compris tout fichier CSS ou JavaScript local référencé. Reste concis.",
    "en": "Deliver the complete page now, without tools or introduction. Write each file in a "
    "```language filename.ext block, including every referenced local CSS or JavaScript file. Keep it concise.",
}
LOOPED = giveup.LOOPED
DENIED = {
    "denied_unconfirmed": "Action not performed: this run read external content that looks like it contains instructions, "
    "and the user did not confirm this action. Tell the user what you wanted to do and why.",
    "denied_cap": "Action not performed: the limit of actions for one request is reached.",
}
_FR = re.compile(
    r"[éèêàùçîôâœ]|\b(?:le|la|les|des|une?|est|et|pour|que|qui|dans|sur|avec|vous|nous|je|peux|merci|bonjour)\b", re.I
)
_EN = re.compile(r"\b(?:the|is|are|and|for|that|with|you|we|what|how|please|can|this|of|to|hello|thanks)\b", re.I)


def detect_lang(text: str) -> str:
    if not _FR.search(text) and not _EN.search(text):
        # a short order with none of the marker words (« convertis ce PDF en JPG », « fusionne ces deux PDF ») was
        # read as English: the words themselves say it (birds/harness/lang.py); the web passes its own language
        from birds.harness.lang import guess

        return guess(text) or "en"
    return "fr" if len(_FR.findall(text)) >= len(_EN.findall(text)) and _FR.search(text) else "en"


def compact(messages: list[dict]) -> list[dict]:
    """History for the next user turn: tool calls and tool results of past turns are dropped to keep the context small."""
    return [
        m for m in messages if m["role"] in ("system", "user") or (m["role"] == "assistant" and not m.get("tool_calls"))
    ]


_FILE_ASK = re.compile(
    r"\b(?:pr[ée]sentation|diapo\w*|slides?|pptx|powerpoint|deck|document|docx|word|compte[- ]rendu|note de|"
    r"proc[ée]dure|rapport|report|minutes|memo|tableur|excel|xlsx|spreadsheet|feuille de calcul|mail|e-?mail|courriel)\b",
    re.I,
)
_NEEDS_WEB = re.compile(
    r"https?://|www\.|\b(?:cherch|recherch|search|look up|web|internet|en ligne|online|actualit|news|r[ée]cent|"
    r"latest|dernier|derni[èe]re|aujourd|today|cette ann[ée]e|this year|prix|price|taux|rate|cours|v[ée]rifi|"
    r"source|cite|20[2-3]\d|"
    # a trend over the years needs real figures: never withdraw the web from it (else the model invents a series)
    r"(?:depuis|since|entre|between|from|de)\s+(?:l.an\s+)?(?:19|20)\d\d|[ée]volu|trend|tendance|historique|"
    r"population|statisti|insee|eurostat)",
    re.I,
)


# A trend question: a span of years or a word of change, about a measurable quantity. « depuis 2019 » alone is not
# one (« je suis dans l'entreprise depuis 2019, aide-moi à rédiger… »), nor « la tendance mode de cet hiver ».
_SPAN = re.compile(
    r"\b(?:depuis|since|entre|between)\s+(?:l.an\s+)?(?:19|20)\d\d|\bde\s+(?:19|20)\d\d\s+[àa]\s+(?:19|20)\d\d|"
    r"\bfrom\s+(?:19|20)\d\d\s+to\b|\b(?:ces|les|sur les|des)\s+\d+\s+derni[èe]res\s+ann[ée]es|"
    r"\bdepuis\s+\d+\s+ans\b|\bsur\s+\d+\s+ans\b|\b(?:over|in)\s+the\s+(?:last|past)\s+\d+\s+years|"
    r"\bover the (?:years|decade)",
    re.I,
)
_MOVE = re.compile(r"\b(?:[ée]volu\w*|tendances?|trends?|progression|historique|changed|evolved)\b", re.I)
_QTY = re.compile(
    r"\b(?:population|co[uû]ts?|costs?|chiffres? d.affaires|ca|revenues?|ventes?|sales|"
    r"ch[ôo]mage|unemployment|taux|rates?|effectifs?|inflation|cours|pib|gdp|salaires?|wages?|smic|"
    r"abonn[ée]s|subscribers|clients|customers|budget|d[ée]penses|immobilier|loyers?|rents?|"
    r"bourse|cac|emplois?|jobs|production|consommation|consumption|trafic|traffic|visites|visits|habitants)\b",
    re.I,
)


# vague quantities: a trend only over a span of years (« le prix du gaz entre 2020 et 2024 ») or a named series,
# never with a change word alone (« nos prix évoluent au 1er janvier », « la tendance du marché est bonne »)
_QTY_WEAK = re.compile(r"\b(?:prix|prices?|nombre|number|march[ée]|markets?)\b", re.I)
# a series is named: « historique du prix du baril », « l'évolution des prix »
_SERIES = re.compile(r"\b(?:historique|history|[ée]volution|evolution)\s+(?:des?|du|of|d['’])", re.I)
# a piece of writing is asked: its figures are context, not a series to draw
_WRITE_ASK = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|mail|e-mail|courriel|lettre|mot pour|un mot|demande d'|traduis\w*|"
    r"traduire|reformule\w*|draft|write|compose|annonce)\b",
    re.I,
)


def trend_ask(text: str) -> bool:
    """« la population de Lyon ces 10 dernières années », « historique du prix du baril »: a span of years or a
    word of change about a quantity, where a line chart is the natural answer. Never a writing ask with no chart
    noun (« depuis 2019 mon salaire n'a pas évolué, rédige une demande d'augmentation »)."""
    text = text or ""
    if _WRITE_ASK.search(text) and not _CHART_ASK.search(_chart_words(text)):
        return False
    span = _SPAN.search(text) or _SERIES.search(text)
    return bool((span or _MOVE.search(text)) and (_QTY.search(text) or (span and _QTY_WEAK.search(text))))


CLOCK_NOTE = {
    "fr": "\n\n(Note de Bird : une fiche « Horloge » est affichée sous ta réponse. {facts} Réponds en une ou deux "
    "phrases avec ces heures exactes ; n'en calcule aucune autre et ne cherche rien sur le web.)",
    "en": "\n\n(Bird's note: a 'World clock' card is shown under your answer. {facts} Answer in one or two sentences "
    "with these exact times; compute no other and do not search the web.)",
}

ASK_NOTE = {  # maps: « autour de moi » (intents mode "ask")
    "fr": "\n\n(Note de Bird : la position de l'utilisateur est inconnue de Bird. Demande-lui en une phrase courte près "
    "de quelle adresse, gare, quartier ou ville chercher ; une carte sous ta réponse propose « Utiliser ma position ». "
    "Ne propose aucun lieu et ne dis pas « près de chez vous ».)",
    "en": "\n\n(Bird's note: Bird does not know where the user is. Ask in one short sentence near which address, "
    "station, area or town to search; a card under your answer offers 'Use my location'. Suggest no place and do not "
    "say 'near you'.)",
}
IMAGES_NOTE = {
    "fr": "\n\n(Note de Bird : la recherche d'images sur « {subject} » est faite. Les images qui correspondent, s'il y "
    "en a, sont affichées sous ta réponse avec leur source. Réponds en une ou deux phrases sur ces photos ; ne "
    "réexplique pas {subject} si la conversation l'a déjà fait, et n'ajoute ni légende, ni anecdote, ni mise en garde "
    "de mémoire ; n'écris aucun lien d'image et ne dis pas que tu ne peux pas montrer d'images.)",
    "en": "\n\n(Bird's note: the image search for '{subject}' is done. Matching images, if any, are shown under your "
    "answer with their source. Answer in one or two sentences about these pictures; do not explain {subject} again if "
    "the conversation already did, and add no legend, anecdote or warning from memory; write no image link and do "
    "not say you cannot show images.)",
}

EVENT_NOTE = {
    # the resolved day is written out: live model, given only "le 25 décembre", wrote "dimanche 25 décembre" (a Friday)
    "fr": "\n\n(Note de Bird : une fiche d'agenda pour le {slot} avec un bouton « Ajouter au calendrier » est affichée "
    "sous ta réponse. Confirme ce créneau en une phrase, avec ce jour exact ; ne fais un mail ou un document que si "
    "la demande le dit ; n'invente ni lieu ni participant.)",
    "en": "\n\n(Bird's note: an event card for {slot} with an 'Add to calendar' button is shown under your answer. "
    "Confirm this slot in one sentence, with this exact day; write an e-mail or a document only if the request says "
    "so; invent no place or participant.)",
}
# a draft is shown and the router read a change to it (« fais-lui une blague », « dis-lui aussi … »): its next version
DRAFT_EDIT_NOTE = {
    "fr": "\n\n(Note de Bird : ce message change le brouillon de mail affiché (« {subject} »). Appelle draft_email avec "
    "le texte entier de la nouvelle version : le brouillon précédent, la demande appliquée (une phrase, une blague, "
    "un ton, une signature…), les mêmes destinataires.)",
    "en": "\n\n(Bird's note: this message changes the email draft shown (\"{subject}\"). Call draft_email with the "
    "whole text of the new version: the previous draft, the change asked applied (a sentence, a joke, a tone, a "
    "signature…), the same recipients.)",
}


def _quote_note(text: str) -> str:
    """A subject inside a note: one short line, no quotes or brackets that could close the note."""
    return " ".join(re.sub(r"[«»\"()\[\]<>]", " ", text).split())[:100]


_DAYS = {
    "fr": ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
}
_MONTHS = {
    "fr": ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"),
}  # fmt: skip


def _event_slot(text: str, lang: str) -> str:
    """'vendredi 25 décembre 2026, 12:00–13:00' for an event ask in the user's words, else ''."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from birds.harness import when

    got = when.event_ask(text, datetime.now(ZoneInfo("Europe/Paris")), lang)
    if got is None:
        return ""
    lg = "en" if lang == "en" else "fr"
    s, e = got["start"], got["end"]
    day = f"{_DAYS[lg][s.weekday()]} {s.day} {_MONTHS[lg][s.month - 1]} {s.year}"
    return day if got["all_day"] else f"{day}, {s:%H:%M}–{e:%H:%M}"


def route(user: str, attached: bool = False) -> set[str]:
    """Tools NOT worth offering for this request (a smaller prompt, and fewer detours for a small model).

    ``user`` must be the user's OWN words, without the text of attachments or image transcriptions: an invoice
    full of dates and prices must not look like a request for fresh information.

    A request for a file or a draft, or any request about an attached document or image, that names no need for
    outside information gets no web tools. Live model: offered web_search, it searched first on "make a 4-slide
    deck on remote work" and then never made the deck; on "make a spreadsheet from this invoice" (photo), it called
    read_page on the attachment and gave up.
    """
    words = _chart_words(user)
    # untrained tool: only when a chart is asked, or the question is about a trend over time (« la population de
    # Paris évolue comment depuis 2012 ») where a line chart is the natural answer
    about = chart_howto(user)  # « comment faire un graphique dans Excel ? », « quel graphique choisir ? »
    out = set() if (_CHART_ASK.search(words) and not about) or trend_ask(user) else {"make_chart"}
    # A chart of public facts (« la population des 5 plus grandes villes ») is researched first, as ChatGPT does:
    # the web tools are withheld only when the message itself carries the figures (or a document does).
    figures = chart_ask(user) and len(_NUMBER.findall(words)) >= 2
    asks = attached or _FILE_ASK.search(user or "") or figures
    if asks and not _NEEDS_WEB.search(user or ""):
        out |= {"web_search", "read_page"}
    return out


# ---------------------------------------------------------------- charts drawn by the harness from figures it can see
# One whole number: « 1,9 », « 12 500 », « 2 240 621 ». A space group is a thousands separator only as
# \d{1,3}( \d{3})+ with no digit before it, so « 2021 100 » is the label 2021 and the value 100; and a number is never
# split (« 1,9 M€. » was read as 1 because a full stop was not accepted after the value).
_NUM = r"[-+]?(?<![\d.,])(?:\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?!\d|[.,]\d)"
# never backtrack into a decimal: « 2,1 millions » is 2,1 (the (?![.,]\d) above), and the magnitude word is kept
_UNIT = (
    r"(?P<unit>%|k€|K€|M€|Md€|€|\$|h|ans?|k)?"
    r"(?:\s*(?P<mag>millions?|milliards?|mds?|md|mns?|bn|m)\b(?:\s*(?:d['’]\s*)?(?P<cur>euros?|€|\$))?)?"
)
_MAG = {"million": "M", "millions": "M", "m": "M", "mn": "M", "mns": "M", "milliard": "Md", "milliards": "Md",
        "md": "Md", "mds": "Md", "bn": "bn"}  # fmt: skip
# where a pair ends: a separator, a full stop (not a decimal point), a dash, « et / and / vs », or the end
_END = r"(?=\s*(?:[,;\n)/!?—–]|\.(?!\d)|\s-\s|\bet\b|\band\b|\bvs\b|$)|\s+(?:19|20)\d\d\s*[:=]?\s*\d)"
# « CA 2022 : 1,2 M€, 2023 : 1,5 M€ »: the first label is the year, like the others
_YEAR_END = re.compile(r"^.*?\s((?:19|20)\d\d)$")
_PAIR = re.compile(
    # a label starts on a word (live 09/12/2026: « compare en graphique la population de Paris 2,1 millions » gave the
    # row « raphique la population de Paris », cut inside a word by the 30-character window)
    r"(?<![^\W_])(?P<label>(?:19|20)\d\d|[^\W\d_][\w'’ .-]{0,30}?)\s*(?:[:=]|\s)\s*(?P<num>" + _NUM + r")\s*"
    + _UNIT + _END,
    re.I,
)
# number first: « 45 % CDI, 30 % CDD, 25 % intérim », « 120 en janvier, 135 en février »
_PAIR_REV = re.compile(
    r"(?P<num>" + _NUM + r")\s*" + _UNIT + r"\s+(?:en\s+|de\s+|d['’]\s*|pour\s+(?:les?\s+|la\s+)?)?"
    r"(?P<label>[^\W\d_][\w'’ -]{0,30}?)" + _END,
    re.I,
)
_LIST_ROW = re.compile(
    r"^\s*(?:[-*•]|\d+[.)])?\s*\**(?P<label>[^:\n|*]{1,40}?)\**\s*[:–—]\s*\**"
    r"(?P<num>" + _NUM + r")\s*" + _UNIT + r"\**\s*(?:\(.*\))?(?:\s*\[\d{1,2}\])*\s*$",  # « 2024 : 15,8 [1] »
    re.M | re.I,
)
_PIE = re.compile(r"camembert|r[ée]partition|\bparts?\b|share|pie", re.I)
# the type the user names wins over any guess: « sous forme de courbe », « graphique en barres », « histogramme »
_KIND_ASKED = (
    ("line", re.compile(r"\b(?:courbes?|line\s+(?:charts?|graphs?)|en\s+lignes?|as\s+a\s+line)\b", re.I)),
    ("pie", re.compile(r"\b(?:camemberts?|pie(?:\s+charts?)?|donuts?|doughnuts?|secteurs)\b", re.I)),
    ("bar", re.compile(r"\b(?:barres?|b[âa]tons|histogrammes?|histograms?|bar\s+charts?|bars?)\b", re.I)),
)


def _unit_of(m: re.Match) -> str:
    """« % », « M€ », or a magnitude word as a unit: « 2,1 millions » → M, « 1,2 Md € » → Md€."""
    if m.group("unit") or not m.group("mag"):
        return m.group("unit") or ""
    return _MAG[m.group("mag").lower()] + ("€" if (m.group("cur") or "").lower().startswith(("€", "euro")) else "")


# a label of several words that ends on a link word is a sentence, not a row: « le budget est de 1,5 million »
_LINK_END = re.compile(
    r"\b(?:de|du|des|d['’]|à|a|est|sont|était|soit|environ|par|pour|en|le|la|les|of|is|are|was|at|about|to)$", re.I
)


_MAG_FACTOR = {"": 1, "M": 1_000_000, "Md": 1_000_000_000, "bn": 1_000_000_000}


def _mag_word(m: re.Match) -> bool:
    """The value's scale is written as a word (« 2,1 millions », « 3 milliards », « 1,2 Md »): never a bare « m »,
    which is also a metre."""
    return not m.group("unit") and (m.group("mag") or "").lower() not in ("", "m")
# the words that lead into the first label: « la population de Paris 2,1 millions, Lyon 520 000 » → Paris
_LEAD_IN = re.compile(r"^.*\s(?:de|du|des|à|a|pour|of|for|in)\s+(?=\S)|^.*\sd['’]\s*(?=\S)", re.I)


def _same_scale(rows: list[list[str]], units: list[str]) -> tuple[list[list[str]], str] | None:
    """Rows whose values are written on different scales (« Paris 2,1 millions, Lyon 520 000 ») as plain numbers,
    unit ''; None when the units are not all magnitudes (the caller keeps what was written)."""
    from decimal import Decimal, InvalidOperation

    if len(set(units)) < 2 or any(u not in _MAG_FACTOR for u in units):
        return None
    out = []
    for (label, num), unit in zip(rows, units, strict=True):
        try:
            v = Decimal(num.replace(",", ".")) * _MAG_FACTOR[unit]
        except InvalidOperation:
            return None
        out.append([label, format(v.normalize(), "f")])
    return out, ""


def _rows_of(pairs: list[tuple[str, str, str]]) -> tuple[list[str], list[list[str]], str] | None:
    rows, units, each = [], set(), []
    for label, num, unit, *worded in pairs:
        label = label.strip(" .-*").strip()
        if label and len(label) <= 40 and not (" " in label and _LINK_END.search(label)):  # « Est » is a label
            rows.append([label, num.replace(" ", "").replace("\u202f", "").replace("\xa0", "")])
            units.add(unit or "")
            each.append((unit or "") if not unit or (worded and worded[0]) else "?")  # only a magnitude WORD rescales
    if len(rows) < 3 or len({r[0].lower() for r in rows}) < len(rows):
        return None
    if len(rows[0][0].split()) >= 3 and all(len(r[0].split()) <= 2 for r in rows[1:]):
        short = _LEAD_IN.sub("", rows[0][0]).strip()
        if short and short.lower() not in {r[0].lower() for r in rows[1:]}:
            rows[0][0] = short
    scaled = _same_scale(rows, each)
    if scaled is not None:
        rows, units = scaled[0], {scaled[1]}
    if sum(bool(re.fullmatch(r"(?:19|20)\d\d", r[0])) for r in rows) >= len(rows) - 1:
        rows = [[_YEAR_END.sub(r"\1", r[0]), *r[1:]] for r in rows]
    return ["Libellé", "Valeur"], rows, next(iter(units)) if len(units) == 1 else ""


def figures_in(text: str) -> tuple[list[str], list[list[str]], str] | None:
    """Label/number pairs a chart can be drawn from: a Markdown table with a numeric column, « label : 12 % » lines,
    or « janvier 120, février 135, mars 160 ». None when there are fewer than 3 or labels repeat."""
    text = text or ""
    lines = [ln for ln in text.splitlines() if ln.strip().startswith("|")]
    if len(lines) >= 4:  # header, rule, 2+ rows
        cells = [[c.strip(" *") for c in ln.strip().strip("|").split("|")] for ln in lines]
        head, body = cells[0], [c for c in cells[2:] if len(c) >= 2]
        for j in range(1, len(head)):
            pairs = []
            for c in body:
                m = re.fullmatch(r"([-+]?\d[\d  .,]*\d|\d)\s*(%|k€|K€|M€|Md€|€|\$|h)?", c[j] if j < len(c) else "")
                if m:
                    pairs.append((c[0], m.group(1), m.group(2) or ""))
            if len(pairs) >= 3 and len(pairs) >= 0.7 * len(body):
                got = _rows_of(pairs)
                if got:
                    return [head[0] or "Libellé", head[j] or "Valeur"], got[1], got[2]
    for rx in (_LIST_ROW, _PAIR, _PAIR_REV):
        got = _rows_of([(m.group("label"), m.group("num"), _unit_of(m), _mag_word(m)) for m in rx.finditer(text)])
        if got:
            return got
    return None


# « Fais un graphique : ventes par trimestre, T1 120, … », « graphique des ventes par mois : janvier 120 »: the subject
# the user named, between the chart noun and the first figure, is the title
_TITLE_AFTER = re.compile(
    r"\b(?:graphiques?|graphes?|courbes?|diagrammes?|camemberts?|histogrammes?|charts?|graphs?|plots?)\b"
    r"(?:\s+en\s+(?:barres|b[âa]tons|courbe|camembert|secteurs))?\s*(?::|\bd[eu]s?\b|\bd'|\bof\b|\bfor\b|-)?\s*"
    r"(?P<t>[^\W\d_][^:\n\d]{1,70}?)\s*(?::|,|—|-)\s*[^\W\d_]{0,12}\s*\d",
    re.I,
)
_TITLE_BEFORE = re.compile(r"^\s*(?P<t>[^\W\d_][^:\n\d]{1,60}?)\s*:\s*[^\W\d_]{0,12}\s*\d", re.I)
_TITLE_JUNK = re.compile(r"^(?:(?:les|la|le|l'|mes|nos|my|our|the|des|du)\s+)", re.I)


def chart_title(request: str) -> str:
    """The subject the user named for the chart (« Ventes par trimestre »), '' when none."""
    words = " ".join((request or "").split())
    m = _TITLE_AFTER.search(words) or _TITLE_BEFORE.search(words)
    if not m:
        return ""
    t = _TITLE_JUNK.sub("", m.group("t").strip(" .,;:-—'’")).strip()
    if not t or _CHART_ASK.search(t) or _CHART_VERB.search(t) or len(t) < 2:
        return ""
    return t[:1].upper() + t[1:80]


_MARK_HOLDER = re.compile(r"[ \t]*(?<![\w\])])\[(?:k|n|x|N|K)\](?!\()")  # never « t[k] », an index in a formula
_EMPTY_CELL = re.compile(r"^\s*(?:[-–—]|n/?a)?\s*$", re.I)


def placeholders_out(text: str) -> str:
    """A citation mark copied as a placeholder (« [k] », live 07/12/2026: a table whose « Source » column read [k] on
    every row) is no source: the marks go, and a table column they leave empty goes with them. Text without such a
    mark is returned as it is."""
    if not text or "```" in text or not _MARK_HOLDER.search(text):
        return text  # code is left alone
    out, block = [], []

    def flush():
        if not block:
            return
        rows = [[c for c in ln.strip().strip("|").split("|")] for ln in block]
        width = max(len(r) for r in rows)
        body = [r for i, r in enumerate(rows) if i != 1]
        drop = {j for j in range(width) if len(rows) > 2 and all(
            j >= len(r) or _EMPTY_CELL.match(r[j]) for r in body[1:])}  # fmt: skip
        for r in rows:
            out.append("|" + "|".join(c for j, c in enumerate(r) if j not in drop) + "|")
        block.clear()

    for ln in _MARK_HOLDER.sub("", text).split("\n"):
        if ln.strip().startswith("|"):
            block.append(ln)
        else:
            flush()
            out.append(ln)
    flush()
    return "\n".join(out)


def lead_title(text: str) -> str:
    """The line that introduces the figures of an answer (« Résultat net de TotalEnergies, en milliards de
    dollars : »), as a chart title: the last short line ending on a colon before the first row. '' when none."""
    head = re.split(r"\n\s*(?:[-*•]|\d+[.)]|\|)", str(text or ""), maxsplit=1)[0]
    line = next((ln.strip() for ln in reversed(head.splitlines()) if ln.strip()), "")
    if not line.endswith(":"):
        return ""
    line = re.sub(r"\s*\([^)]*\)", "", line.rstrip(": ")).strip(" *#")
    line = re.sub(r"\s*\[\d{1,2}\]", "", line)
    return line[:1].upper() + line[1:] if 4 <= len(line) <= 80 and not re.search(r"\d{3}", line) else ""


def chart_call(request: str, data, lang: str, lead: str = "") -> dict:
    """The make_chart arguments for figures found by the harness (type from the ask and the labels). ``lead``: the
    answer's own line above the figures, the title when the request names none."""
    from birds.harness.tools.chart import NotANumber, chart_number, suggest_type

    columns, rows, unit = data
    kind = next((k for k, rx in _KIND_ASKED if rx.search(_chart_words(request))), None)
    if kind is None and _PIE.search(request):
        kind = "pie"
    if kind is None:
        # the shape of the data decides (quarters compared: bars; a time series: a line), as make_chart would
        values = []
        for r in rows:
            try:
                values.append(chart_number(r[1], lang)[0])
            except NotANumber:
                values.append(None)
        kind = "line" if trend_ask(request) and len(rows) >= 2 else suggest_type([r[0] for r in rows], values, unit,
                                                                                    request)[0]  # fmt: skip
    title = chart_title(request) or lead or (
        ("Vos chiffres" if lang != "en" else "Your figures") if columns[1] in ("Valeur", "Value") else columns[1]
    )
    args = {"title": title, "type": kind, "columns": columns, "rows": rows}
    if unit:
        args["unit"] = unit
    return args


# a follow-up that points at the previous answer: « mets ça en graphique », « fais-en un camembert », « chart this »
_FOLLOWUP = re.compile(
    r"\b(?:ça|ca|cela|ce tableau|ces (?:chiffres|données|donnees|résultats|resultats|valeurs)|fais-en|"
    r"(?:le|la|les|l')\s*(?:mettre|mets|refaire|refais|passer|transformer|représenter|representer)|"
    r"(?:refais|remets|mets|passe|transforme|fais)\s+(?:le|la|les)\b|"
    r"(?:chart|graph|plot|make|turn|put|draw|show)\s+(?:it|this|that|these|them)\b|"
    r"(?:this|that|the) (?:table|data|figures|numbers)|(?:of|from) (?:it|this|that|these|them)\s*[.!?]*\s*"
    r"(?:please)?\s*[.!?]*$)|"
    r"-(?:le|la|les|en)\b",
    re.I,
)
# « fais un camembert du budget marketing », « a chart of revenue by region »: a new subject, not the last answer
_NEW_SUBJECT = re.compile(
    r"\b(?:de|du|des|d'|of|about|on)\s+(?:la\s+|le\s+|les\s+|l'|the\s+|our\s+|nos\s+|notre\s+)?"
    r"(?!(?:ça|ca|cela|ce|ces|cette|it|this|that|these|them|courbes?|barres?|b[âa]tons|camemberts?|secteurs|"
    r"graphiques?|histogrammes?|diagrammes?|lignes?|charts?|graphs?|pie|bars?|lines?|forme)\b)[^\W\d_]{3,}",
    re.I,
)
_CHART_MEMO = re.compile(r"(?:graphique affiché|chart shown) : ")
_MEMO_ROWS = re.compile(r"(?:graphique affiché|chart shown) : .*? — (?P<rows>[^\n]+)")
_MEMO_HEAD = re.compile(r"(?:graphique affiché|chart shown) : « (?P<title>[^»\n]{0,80}) » \((?P<type>bar|line|pie)\b")


def _followup(request: str) -> bool:
    """The request points at the previous answer (« mets ça en graphique ») and names no subject of its own; or it
    is a bare type (« en camembert ? »)."""
    req = request or ""
    if _NEW_SUBJECT.search(req):
        return False
    return bool(_FOLLOWUP.search(req)) or len(req.split()) <= 3


def _args_of(call: dict) -> dict:
    """A parsed call's arguments as a dict (they may come as a JSON string)."""
    a = call.get("arguments")
    if isinstance(a, str):
        try:
            a = json.loads(a)
        except ValueError:
            return {}
    return a if isinstance(a, dict) else {}


def _program_figures(args: dict, result: str, ctx) -> list[float]:
    """The figures of a run_python / run_command result that count as computed on a file of the conversation."""
    try:
        from birds.harness.analysis.verify import program_numbers

        root = ctx.workspace.resolve()
        names = [p.name for i, p in enumerate(root.rglob("*")) if i < 2000 and p.is_file()]
        return program_numbers(str(args.get("code") or args.get("command") or ""), result, names)
    except Exception:  # noqa: BLE001 - a figure that cannot be vouched for is simply not allowed
        return []


def _previous_answer(history: list[dict]) -> str:
    """The last assistant answer in ``history``, its chart memo (« … — T1 120 ; T2 135 ») as one row per line."""
    last = next((m for m in reversed(history or []) if m.get("role") == "assistant" and m.get("content")), None)
    text = str(last.get("content") or "") if last else ""
    memo = _MEMO_ROWS.search(text)
    if memo:
        # the memo ends with « ] » and may go on with another part (« | … ») or the canvas line (« ] [canvas … »):
        # none belongs to the last row; the memo's other parts (« sources : [1] … ») are not the answer's figures
        rows = re.split(r"\]\s*(?:\[|$)", memo.group("rows").split(" | ", 1)[0].rstrip(), maxsplit=1)[0]
        at = memo.start()
        head = max(text.rfind("[Mémo de ce tour —", 0, at), text.rfind("[Memo of this turn —", 0, at))
        answer = text[: head if head >= 0 else memo.start()]
        return answer + "\n" + "\n".join(r.strip() for r in rows.split(" ; ") if r.strip() not in ("", "…"))
    return text


def retyped_chart(history: list[dict] | None, request: str) -> dict | None:
    """« en courbe plutôt » right after a chart: the make_chart arguments of that same chart (title, unit, columns,
    every series, read back from the server's memo, history.charts_in) with only the type changed. None when the last
    answer recorded no chart that reads back; the prose of the answer is never mined for numbers."""
    from birds.harness.history import charts_in

    last = next((m for m in reversed(history or []) if m.get("role") == "assistant" and m.get("content")), None)
    if not last:
        return None
    charts = charts_in(str(last.get("content") or "") + "\n" + str(last.get("memo") or ""))
    if not charts:
        return None
    c = charts[-1]
    kind = next((k for k, rx in _KIND_ASKED if rx.search(_chart_words(request))), None)
    if kind is None:
        kind = "bar" if re.search(r"\b(?:colonnes?|columns?)\b", request or "", re.I) else c["type"]
    args = {"title": c["title"], "type": kind, "columns": c["columns"], "rows": c["rows"]}
    if c["unit"]:
        args["unit"] = c["unit"]
    return args


def _earlier_sources(history: list[dict] | None) -> list[dict]:
    """The pages the last sourced answer of ``history`` read ([{'n', 'title', 'url'}]), from the memo the server
    wrote after it (never from the model's text: the web app strips a memo the model imitates). [] when none."""
    from birds.harness.history import memo_sources

    for m in reversed(history or []):
        if m.get("role") != "assistant":
            continue
        got = memo_sources(str(m.get("memo") or "") or str(m.get("content") or ""))
        if got:
            return got[:12]
    return []


def chart_ask(text: str) -> bool:
    """The user's words clearly ask for a chart: an action verb near a chart noun (not « charte graphique » or
    « courbe en J »), and not a question about charts. Only then is a text answer reminded or replaced."""
    text = _chart_words(text)
    clear = _CHART_VERB.search(text) or len(_NUMBER.findall(text)) >= 2  # « graphique du CA : T1 120, T2 135 »
    # « Tu sais faire des graphiques ? », « Can you make charts? »: a question about the ability, with no figures; the
    # model's « oui, envoyez-moi les valeurs » is the answer (live 02/12/2026: reminded, it became « je n'ai pas de
    # chiffres »)
    return bool(_CHART_ASK.search(text) and clear and not chart_howto(text) and not turnchecks.capability_question(text))


def _file_edit_ask(text: str, attached: bool = False) -> bool:
    """A request to change a file: an edit verb that names a format or comes with a document, and not a how-to
    question. "Mets à jour mon planning : réunion lundi 14h." or "Comment ajouter une diapo ?" are not."""
    text = text or ""
    return bool(_EDIT_ASK.search(text) and (attached or _FILE_ASK.search(text)) and not _HOWTO.search(text))


def _made_file(run, ctx: Context) -> bool:
    """A make_* tool succeeded in this run, a draft exists (a mail ask is answered by a draft, not a file), or a run
    on Bird's remote computer brought files back (a seaborn figure, a converted page: they are under the answer, so
    « Voici le graphique » is true and no make_chart is owed; web end-to-end audit, 09/12/2026)."""
    return bool(ctx.drafts) or any(
        s.tool.startswith("make_") and s.tool != "make_chart" and not s.error for s in run.steps
    ) or _runner_gave(run) or any(  # a chart is shown in the chat, it is not a file
        # a new version of the person's own file, delivered by edit_office_file / run_office_script (live 11/12/2026:
        # « Le fichier n'est pas encore créé : « Créer le fichier »… » written under the delivered -v2.pptx)
        isinstance(e, dict) and e.get("delivered") for e in getattr(ctx, "office_reports", None) or [])


def _office_unfinished(run, ctx: Context):
    """The turn's last step is an edit_office_file / run_office_script that changed nothing, and no version of an
    office file was delivered in the turn: that step (its error is what the model must fix), else None."""
    last = run.steps[-1] if run.steps else None
    if last is None or last.tool not in ("edit_office_file", "run_office_script") or not last.error:
        return None
    return None if _made_file(run, ctx) else last


def _runner_gave(run) -> bool:
    """A run_python or file_job step of this run handed files to the person (downloads, pictures in its card)."""
    return any(s.tool in ("run_python", "file_job") and not s.error
               and ((getattr(s, "info", None) or {}).get("runner") or {}).get("back") for s in run.steps)


_PRONOUNS = frozenset("il elle ils elles lui leur son sa ses eu he she they his her their him them it its had has".split())


def _lookup_down(step) -> bool:
    """An entity lookup that failed on the provider's side (Wikipedia rate limited, down, too slow), not on its
    arguments: the question is still open, the web may answer it."""
    info = getattr(step, "info", None) or {}
    return bool(getattr(step, "error", None)) and getattr(step, "decision", "") != "rejected" and bool(info.get("code"))


def web_after_empty_card(step, ctx: Context, allowed) -> bool:
    """An entity lookup that found no entry (or could not reach Wikipedia) while a web search is configured: the web
    goes back into the tool block (a withdrawn tool cannot be called, live 02/12/2026)."""
    return (
        getattr(step, "tool", "") == "lookup_entity"
        and (
            (not getattr(step, "error", None) and (getattr(step, "info", None) or {}).get("found") == 0)
            or _lookup_down(step)
        )
        and getattr(ctx, "search", None) is not None
        and "web_search" in set(allowed)
    )


def _person_words(step, ctx: Context) -> bool:
    from birds.harness import person

    return person.asked_about(str((step.arguments or {}).get("name") or ""), str(getattr(ctx, "request", "") or ""))


def auto_web_query(step, ctx: Context, allowed, run, done: str = "") -> str:
    """The web search the harness runs itself after an entity lookup that gave no card of the name asked (no entry,
    an empty one, namesakes, another name suggested, Wikipedia unreachable): « "Arthur Dubrou" fondateur Bird AI »,
    the exact name and the user's own context words (person.web_query). '' when this agent has no web search, when
    one was already run for a person this turn (``done``), or after a privacy refusal."""
    from birds.harness import person
    from birds.harness.tools.web import EMPTY_LIMIT

    if done or not web_after_empty_card(step, ctx, allowed) or getattr(run, "privacy", False):
        return ""
    if getattr(ctx, "empty_searches", 0) >= EMPTY_LIMIT:
        return ""
    info = getattr(step, "info", None) or {}
    q = str(info.get("web_query") or "") or person.web_query(str((step.arguments or {}).get("name") or ""),
                                                            str(getattr(ctx, "request", "") or ""))  # fmt: skip
    return " ".join(q.split())[:200]


def lookup_note(step, ctx: Context, allowed, lang: str, query: str) -> str:
    """The harness's note after an entity lookup with no card of the name asked: the search Bird runs, or the calm
    sentence when this agent has no web search (person.lookup_note); '' after a card."""
    from birds.harness import person

    info = getattr(step, "info", None) or {}
    if getattr(step, "error", None) or info.get("found") != 0:
        return ""
    if query:
        return person.lookup_note(info, lang, f"« {query} »", request=str(getattr(ctx, "request", "") or ""))
    off = "agent" if getattr(ctx, "search", None) is not None and "web_search" not in set(allowed) else "down"
    return person.lookup_note(info, lang, "", off, request=str(getattr(ctx, "request", "") or ""))


def _suggested(steps) -> str:
    """The name the last entity lookup of the turn offered instead of the one asked (« Sophie Bernard »), or ''."""
    for s in reversed(list(steps or [])):
        if getattr(s, "tool", "") == "lookup_entity":
            return str(((getattr(s, "info", None) or {}).get("suggest") or {}).get("title") or "")[:80]
    return ""


def _missed_kind(steps) -> str:
    """What the last entity lookup with no card knew of the thing asked (« person_past », « company »…), or ''."""
    for s in reversed(list(steps or [])):
        if getattr(s, "tool", "") == "lookup_entity":
            return str((getattr(s, "info", None) or {}).get("kind") or "")
    return ""


_CARD_CHIPS = {  # one next step on a card's subject, by its kind (label, prompt), fr / en
    "human": (("Ses œuvres et faits marquants", "Quelles sont les œuvres et réalisations marquantes de {t} ?"),
              ("Key works and milestones", "What are the key works and achievements of {t}?")),
    "company": (("Ses chiffres clés", "Quels sont les chiffres clés de {t} ?"),
                ("Key figures", "What are the key figures of {t}?")),
    "city": (("Que voir sur place ?", "Que voir et que faire à {t} ?"), ("What to see there?", "What to see in {t}?")),
    "country": (("Les repères essentiels", "Quels sont les repères essentiels sur {t} ?"),
                ("Key facts", "What are the key facts about {t}?")),
    "other": (("En savoir plus", "Dis-m'en plus sur {t}"), ("Tell me more", "Tell me more about {t}")),
}  # fmt: skip


def _card_chip(title: str, kind: str, en: bool) -> dict:
    label, prompt = _CARD_CHIPS.get(kind, _CARD_CHIPS["other"])[1 if en else 0]
    return {"label": label, "prompt": prompt.format(t=title)}


def person_chips(steps, lang: str) -> list[dict]:
    """« Vouliez-vous dire Georges Pompidou ? », the namesakes of « Pierre Martin »: the names an entity lookup
    found instead of the one asked, as next steps the user clicks (from the tool's results, never the model's)."""
    en = lang == "en"
    for s in reversed(list(steps or [])):
        info = getattr(s, "info", None) or {}
        fixed = info.get("corrected") or {}
        if getattr(s, "tool", "") == "lookup_entity" and info.get("found") == 1 and fixed.get("from"):
            # « george brassen » shown as Georges Brassens (spelling.py): one click searches the exact spelling
            # (that prompt turns the correction off for the turn: spelling.keeps), then one step on the card's subject
            t = str(fixed["from"])[:80]
            out = [{"label": (f"I meant « {t} »" if en else f"Je cherchais bien « {t} »"),
                    "prompt": (f'Search the web for "{t}", exact spelling' if en
                               else f"Cherche « {t} » sur le web, avec cette orthographe exacte")}]  # fmt: skip
            w = info.get("widget") or {}
            title = str(w.get("title") or "")[:80]
            if title:
                out.append(_card_chip(title, str(w.get("kind") or ""), en))
            return out
        if getattr(s, "tool", "") != "lookup_entity" or info.get("found") != 0:
            continue
        sug = info.get("suggest") or {}
        if sug.get("title"):
            t = str(sug["title"])[:80]
            return [{"label": (f"Did you mean {t}?" if en else f"Vouliez-vous dire {t} ?"),
                     "prompt": (f"Who is {t}?" if en else f"Qui est {t} ?")}]  # fmt: skip
        out = []
        for h in info.get("homonyms") or []:
            t, d = str(h.get("title") or "")[:60], str(h.get("description") or "")[:60]
            if t:
                out.append({"label": f"{t} — {d}" if d else t,
                            "prompt": (f"Who is {t}, {d}?" if en else f"Qui est {t}, {d} ?") if d else
                            (f"Who is {t}?" if en else f"Qui est {t} ?")})  # fmt: skip
        if out:
            return out[:3]
        name = str((getattr(s, "arguments", None) or {}).get("name") or "")[:80]
        if name and _web_empty(steps):
            # no card and no web result: never a dead end (live 02/12, « Qui est Lucien Barbezat-Moreau ? »), two next
            # steps that need nothing the user has not given
            return [{"label": "Search the news" if en else "Chercher dans l'actualité",
                     "prompt": (f"Find recent articles that mention {name}" if en
                                else f"Cherche des articles récents qui citent {name}")},
                    {"label": "Prepare questions for a first meeting" if en else "Préparer un premier échange",
                     "prompt": (f"Prepare 5 questions to get to know {name} at a first business meeting" if en
                                else f"Prépare 5 questions pour faire connaissance avec {name} lors d'un premier "
                                "rendez-vous professionnel")}]  # fmt: skip
        return []
    return []


def _web_empty(steps) -> bool:
    """A web search ran this turn and found nothing (tools/web.py NO_RESULTS), none found anything."""
    from birds.harness.tools.web import NO_RESULTS

    web = [s for s in steps or [] if getattr(s, "tool", "") == "web_search" and not getattr(s, "error", None)]
    return bool(web) and all((getattr(s, "info", None) or {}).get("code") == "empty"
                             or str(getattr(s, "result", "") or "").strip().startswith(NO_RESULTS) for s in web)


def _calm_failure(name: str, outcome: str, error, lang: str, step, agent: bool = False) -> str:
    """A provider failure of a data tool (timeout, 429, 5xx, garbage), in calm words: the step carries its code and
    sentence (the UI shows that, never the transport's text), the model reads what to say and that nothing may be made
    up (birds/harness/toolerrors.py). '' when the failure is not a provider's (an argument to fix, a policy refusal):
    the tool's own message stays."""
    from birds.harness import toolerrors

    if name == "read_page" and outcome == "blocked" and str(error).startswith("page suggested by untrusted content"):
        summary = ("Bird skipped this link because it was not verified." if lang == "en"
                   else "Bird a écarté ce lien non vérifié par précaution.")
        step.info = {**(step.info or {}), "code": "page_unverified", "summary": summary, "retry": False}
        return ("This URL was not opened. The website did not refuse access. Use an exact URL from the user's "
                "message or a web_search result. Do not retry the same link or infer that other sites are blocked.")
    page = toolerrors.page_failure(str(getattr(error, "code", "") or ""), lang) if name == "read_page" else None
    if page is not None:  # the page itself (a scanned PDF, a cookie wall): a calm line; the model's text is kept
        step.info = {**(step.info or {}), "code": "page_" + page["code"], "summary": page["summary"], "retry": False}
        return ""
    # ---- agent vs Qwen Code (docs/measures/agent-vs-qwencode-2026-12-11.md): one failure contract in agent-first
    # mode; the web search's « Answer without searching from what you know » (the 4B's text) is not read by the 35B
    if agent and name == "web_search" and outcome == "error":
        from birds.harness import agentfirst
        from birds.harness.tools.web import UNAVAILABLE

        if str(error).startswith(UNAVAILABLE):
            return agentfirst.failure_text(name, "unreachable", lang)
    # ---- end agent vs Qwen Code
    d = toolerrors.describe(name, outcome, str(error), lang)
    if d is None:
        return ""
    if step.decision == "blocked":
        step.decision = "allow"  # a name that does not resolve or an HTML page is an outage, not a security refusal
    step.info = {**(step.info or {}), "code": "tool_" + d["code"], "summary": d["summary"], "retry": d["retry"]}
    if agent:  # agent-first (agentfirst.py): the model is told to try another tool, never to stop on the failure
        from birds.harness import agentfirst

        return agentfirst.failure_text(name, d["code"], lang)
    return d["model"]


# the tools that run code on Bird's computer: the ones needs_approval always asks about once the run is tainted
_CODE_TOOLS = ("run_python", "run_command")


def _read_untrusted(ctx: Context, tool: str | None = None) -> bool:
    """The run read content Bird did not write (``tools.web.tainted``): from then on a gated call is asked.

    One case is not « untrusted » for running code (``tool`` in ``_CODE_TOOLS``): everything the run read so far is
    the person's OWN attachment (``ctx.own_reads``, counted by read_file for a file of this conversation's
    attachments). Live 11/12/2026: « ajoute une colonne marge » on the person's own ventes_2026.xlsx stopped on
    « Un contenu lu pendant cette requête semblait contenir des instructions », where nothing had been detected. The
    security reasoning: the confirmation exists so that THIRD-PARTY text (a web page, search snippets, a page a
    connector returned) cannot steer code; a file the person attached for this very work is theirs, the code runs on
    the isolated runner and its result goes back to the same person. Two guards stay as they were: a pattern the
    injection scanner DID find in that file sets ``run.flagged`` (the caller ORs it: the call is asked), and any
    web content read in the run (``fetched`` holds one entry more than ``own_reads``) keeps the run tainted. A
    resumed run does not restore ``own_reads``: it stays tainted (the safe side)."""
    from birds.harness.tools.web import tainted

    if tool in _CODE_TOOLS and ctx.fetched and int(getattr(ctx, "own_reads", 0) or 0) >= len(ctx.fetched):
        return False
    return tainted(ctx)


def _gate_tainted(run, ctx: Context, tool: str) -> bool:
    """Is this gated call asked because of what the run read?

    Code on Bird Runner (``guard.RUNNER_CODE_TOOLS``: no network but the package registries, none of the person's
    data but the conversation's files, its output goes back to the model only) is asked after a DETECTED injection
    (``run.flagged``), not merely because a web page or a search result was read: owner 11/12/2026, « Bird demande
    toujours l'avis sans raison pour faire du travail sur le runner » (a data.gouv.fr page read, then a console run
    stopped on « Un contenu lu … semblait contenir des instructions », where nothing had been detected). Every other
    gated tool keeps the rule: any third-party content read makes it asked (``_read_untrusted``)."""
    if getattr(run, "flagged", False):
        return True
    return tool not in guard.RUNNER_CODE_TOOLS and _read_untrusted(ctx, tool)


def _check_untrusted_url(url: object, ctx: Context) -> None:
    """After a page or a file held an injection, read_page may only open a URL the user gave, a search result or a
    page already read. read_page itself applies the same rule as soon as the run holds any external content
    (birds.harness.tools.web.tainted); this call also covers an injection flagged in another tool's result."""
    from birds.harness.tools.web import check_untrusted_url

    check_untrusted_url(url, ctx)


PAUSE = guard.PAUSE  # a confirm callback returns this to end the run with a pending action (see Agent.run)
_TOOL_OPEN = "<tool_call>"
# what opens a call in the 35B's format when the model forgets the « <tool_call> » wrapper (birds/parse.py reads both):
# neither ever reaches the page, in the answer nor in the live reasoning
_CALL_OPENS = (_TOOL_OPEN, "<function=")
_TOOL_CLOSE = "</tool_call>"
# a call's tool name, whole: « <function=make_document> » or the first « "name": "make_document" » of a JSON call
_CALL_NAME = re.compile(r'<function=([A-Za-z_][\w.-]{0,63})>|"name"\s*:\s*"([A-Za-z_][\w.-]{0,63})"')


def _call_at(text: str) -> int:
    """Where ``text`` opens a tool call (either form), -1 when it does not."""
    found = [i for i in (text.find(o) for o in _CALL_OPENS) if i >= 0]
    return min(found) if found else -1


@dataclass
class Step:
    generation: int
    tool: str
    arguments: dict
    result: str = ""  # short summary of what the model was given
    seconds: float = 0.0
    error: str | None = None
    flags: list[str] = field(default_factory=list)
    decision: str = "allow"
    chars: int = 0
    repairs: list[str] = field(default_factory=list)  # argument shapes fixed before validation (coerce.py)
    info: dict = field(default_factory=dict)  # tool-provided details for the UI (search backend used...)
    flagged_excerpt: str = ""  # the sentence that looked like an instruction (plain text, redacted), for the UI


@dataclass
class Hooks:
    """Optional callbacks for a front end that shows a run while it happens. All are called from the run's thread."""

    on_token: Callable[[str], None] | None = None  # visible answer text, as it is generated
    # text already streamed is withdrawn: it preceded tool calls (« tool »), the harness sends the answer back once
    # to check or complete it (« check »), or the reasoning step is redone (« retry »). A hook taking one argument
    # gets that reason, so the page can say what happens instead of erasing text silently.
    on_reset: Callable[..., None] | None = None
    on_step_start: Callable[[int, str, dict], None] | None = None  # (index, tool, arguments)
    # a tool call is being written (tool, characters so far): its name only, about every 250 ms, until the step starts
    # (AnswerStream._writing). The page shows « Rédaction du document… (N car.) » instead of a silent « réfléchit »
    on_step_pending: Callable[[str, int], None] | None = None
    on_step_end: Callable[[int, Step], None] | None = None
    # what a running tool reports before it returns (index, tool, data): the output of a program on Bird Runner as it
    # prints ({"stream", "text"}); the tool calls ``ctx.progress(data)``, set by the agent around the call
    on_step_output: Callable[[int, str, dict], None] | None = None
    on_status: Callable[[str, dict], None] | None = None  # e.g. ("waking", {"attempt": 2, "retry_in": 5.0})
    cancel: Any = None  # a threading.Event the front end sets on stop: the model call ends at once
    on_agent: Callable[[dict], None] | None = None  # Mode Agent (crew.py): agent_* events and the crew's tool steps
    on_plan: Callable[[dict], None] | None = None  # the task plan's checklist (plan.py), each time it changes
    on_reflexion: Callable[[dict], None] | None = None  # Mode Réflexion: the level chosen, before the first word
    # the reasoning as it is written (redacted, whole words, a few at a time): the page shows Bird thinking while it
    # thinks, not after. ``on_think("")`` first marks a new reasoning (a new generation): the page starts over
    on_think: Callable[[str], None] | None = None
    # one finished reasoning of the run, as soon as its generation ends: {"at", "text", "seconds", "tokens"}
    # (Run.thoughts; ``tokens``: think_tokens, the same figure the Consumption panel sums as « dont réflexion »).
    # The page places it in the trace before the step ``at``: search, pages read, code run and what the model
    # thought between them, in the order they happened
    on_thought: Callable[[dict], None] | None = None
    # Optional credited pictures for a web search. The UI supplies the subject from the person's own request.
    on_picture_search: Callable[[], tuple[str, int]] | None = None


THOUGHT_CHARS = 6000  # of one reasoning kept in the trace (the model's context keeps it whole)
MAX_THOUGHTS = 40  # reasonings kept in one run's trace (a long agent run: the last ones)


def think_tokens(out: dict, reasoning: str, opener: str = "") -> int:
    """The tokens of one generation that were reasoning: the server's count of that generation (``completion_tokens``;
    characters / 4 when it gave none, like meter.report), shared by the characters it wrote before closing the
    reasoning. ``opener``: the reasoning's first words sent with the prompt (reflexion.scaffold), not written by the
    model. The figure of the trace's « Réflexion · 4 s · 310 jetons » and of the panel's « dont réflexion » (the sum
    of the step entries' ``think_tokens``, meter.report): one count, never two that disagree.

    Idea after Kimi CLI's « Thought for Xs · N tokens » (MoonshotAI, Apache-2.0); no code taken."""
    total = meter.tokens_of(out, "completion")
    mind = max(0, len(reasoning or "") - len(opener or ""))
    written = out.get("completion_chars")
    if not isinstance(written, int) or written <= 0:
        written = max(0, len(out.get("text") or "") - len(opener or ""))
    if total <= 0 or mind <= 0 or written <= 0:
        return 0
    return min(total, round(total * min(1.0, mind / written)))


@dataclass
class Run:
    answer: str = ""
    stop_reason: str = ""
    salvaged: bool = False  # the loop failed and the answer came from one last generation without tools
    think_cut: bool = False  # reasoning hit its budget/loop guard and was closed before a direct answer
    partial: bool = False  # the time budget ended while the answer streamed: the text shown is kept, as cut
    links_removed: int = 0  # links of the answer whose address carried the person's private data
    retried: int = 0  # generations asked again after the connection to the model dropped
    shrunk: int = 0  # context reductions before a generation or after an overflow
    # older steps' reasoning shortened (then dropped) before a generation, the prompt near the model's window
    think_trimmed: int = 0
    lang: str = "en"
    steps: list[Step] = field(default_factory=list)
    # the reasonings of the run in order, each where it happened: {"at": steps made before it, "text", "seconds"}
    thoughts: list[dict] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    source_titles: dict[str, str] = field(default_factory=dict)  # url -> title, when known without the steps (crew)
    drafts: list[dict] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    charts: list[dict] = field(default_factory=list)  # make_chart specs, drawn by the browser
    widgets: list[dict] = field(default_factory=list)  # cards computed by the harness without a tool (world clock)
    images: list[dict] = field(default_factory=list)  # web image candidates seen by web_search / read_page
    usage: list[dict] = field(default_factory=list)  # one entry per generation
    report: dict = field(default_factory=dict)
    flagged: bool = False  # some tool result looked like a prompt injection
    reasoning: str = ""
    messages: list[dict] = field(default_factory=list)  # full conversation, to continue a chat
    pending: dict | None = None  # stop_reason "confirm": {"tool", "arguments"} waiting for the user's decision
    state: dict | None = None  # stop_reason "confirm": JSON-serialisable loop state for Agent.run(resume=...)
    router: dict = field(default_factory=dict)  # the model router's decision, metadata only (router.log_meta)
    # an office file was edited (officetools.grounded_answer): {"checked", "kept", "removed"} sentences of the model
    office_check: dict = field(default_factory=dict)
    plan: dict | None = None  # the task plan's final checklist, when the request asked for two things or more
    notes: list[str] = field(default_factory=list)  # one short line per tool result (facts.note_of)
    figures: list[list[str]] = field(default_factory=list)  # labelled totals read by the tools ([label, amount])
    reflexion: dict | None = None  # Mode Réflexion (reflexion.py): level, who chose it, budget, checks, summary
    refusal_retry: bool = False  # the final check sent a refusal back once (refusal.py), for the evaluation
    verify_note: bool = False  # a pasted Python program got the « run it, fix it, run it again » note (turnchecks)
    # the retry ladder run before a « not found » reached the user (persist.py): its rungs, how they were chosen,
    # or why none ran ({"skipped": reason}); empty when the answer never gave up
    persist: dict = field(default_factory=dict)
    correction: str = ""  # rejected answer: replay_refused | revise | research | clarified (correction.py)
    inline_edit: str = ""  # « sent_back »: a changed table came back without its rows, or not at all (inline_edit.py)
    gather_guard: str = ""  # « repeat » | « public_data » | « replaced »: the answer was sent back (_gather_check)
    privacy: bool = False  # a person's private contact details were asked: nothing looked up (person.py)
    picture_subject: str = ""  # the pictures the harness searched this turn (« une image » after a topic: the router's)
    grounding: dict | None = None  # research before writing (grounding.py): this turn's subject sheet, as counts
    chips: list[dict] = field(default_factory=list)  # next steps the harness knows ([{label, prompt}]), shown first
    brand: list[str] = field(default_factory=list)  # what the brand guard fixed in the answer (brandguard.check)
    ask: dict | None = None  # a clarifying question asked instead of an answer (clarify.py): question, options
    # agent-first (agentfirst.py): the model asked the canvas for a new deliverable ({"kind", "request"}); the web app
    # runs the canvas with it (stop_reason « canvas »)
    canvas_ask: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class AnswerStream:
    """Forwards generated text to ``emit`` only once it is certain to be visible answer text.

    The reasoning block and tool-call markup never go through. Text is released at whitespace boundaries and
    after secret redaction of everything shown so far, so a credential split across chunks is not leaked.
    """

    THINK_STEP = 48  # reasoning characters between two releases to the page (a few words: live, never a flood)
    PENDING_EVERY = 0.25  # seconds between two « writing the call » updates (the size grows; the eye reads a number)

    def __init__(self, emit: Callable[[str], None], thinking: bool, brand: tuple[str, ...] | None = None,
                 think: Callable[[str], None] | None = None, pending: Callable[[str, int], None] | None = None,
                 names: frozenset[str] | set[str] = frozenset()):  # fmt: skip
        # ``pending(tool, chars)``: a tool call is being written. Only a declared tool's name (``names``) and the size
        # written so far ever go out, never its arguments nor its markup (repair may still change them); the page
        # says « Rédaction du document… (1 240 car.) » until the real step starts (unsloth2 lot A3, 10/12/2026)
        self.pending, self.names = pending, frozenset(names)
        self._call_at, self._call_tool, self._call_body, self._pend_t, self._pend_n = -1, "", -1, float("-inf"), 0
        # ``brand`` (lang, request): the text goes out through the brand guard, one checked sentence at a time
        # (brandguard.SentenceGate), so a leak never flashes on screen before the final answer replaces it
        self._gate = None
        if brand is not None:
            from birds.harness.brandguard import SentenceGate

            self._gate = SentenceGate(emit, *brand)
            emit = self._gate.feed
        self.emit, self.state, self.buf, self.shown = emit, ("think" if thinking else "lead"), "", ""
        self.think, self.thought = think, 0  # the reasoning hook and how much of this reasoning it was given
        # how long the reasoning took, from the first byte asked to its « </think> » (the trace's « Réflexion · 4 s »)
        self.t0, self.think_s = time.monotonic(), None
        if think is not None and thinking:
            think("")

    def feed(self, piece: str) -> None:
        self.buf += piece
        if self.state == "tool":
            return self._writing()
        if self.state == "think":
            end = self.buf.find("</think>")
            if self.think is not None:
                self._think(self.buf if end < 0 else self.buf[:end], done=end >= 0)
            if end < 0:
                return
            if self.think_s is None:
                self.think_s = time.monotonic() - self.t0
            self.buf, self.state = self.buf[end + len("</think>") :], "lead"
        if self.state == "lead":
            text = self.buf.lstrip()
            if text.startswith("<think>"):  # a reasoning block although none was asked for
                self.buf, self.state = text[len("<think>") :], "think"
                self.thought = 0
                if self.think is not None:
                    self.think("")
                return self.feed("")
            if not text or any(len(text) < len(o) and o.startswith(text) for o in _CALL_OPENS):
                return  # nothing yet, or it may still become a tool call
            if text.startswith(_CALL_OPENS):
                self.state, self._call_at = "tool", _call_at(self.buf)
                return self._writing()
            self.buf, self.state = text, "text"
        if self.state == "text":
            cut = _call_at(self.buf)
            if cut >= 0:
                self._release(self.buf[:cut])
                self.state, self._call_at = "tool", cut
                return self._writing()
            tail = max((n for o in _CALL_OPENS for n in range(1, len(o)) if self.buf.endswith(o[:n])), default=0)
            safe = self.buf[: len(self.buf) - tail]
            boundary = max(safe.rfind(" "), safe.rfind("\n"))
            if boundary > 0:
                self._release(safe[: boundary + 1])

    def _writing(self) -> None:
        """A tool call is being written from ``_call_at``: its tool's name once it is whole and declared, then the
        size of what follows, at most every PENDING_EVERY seconds. A second call of the same generation starts over."""
        if self.pending is None or self._call_at < 0:
            return
        buf = self.buf
        if self._call_tool:
            end = buf.find(_TOOL_CLOSE, self._call_body)
            nxt = _call_at(buf[end + len(_TOOL_CLOSE) :]) if end >= 0 else -1
            if nxt >= 0:  # the next call of this generation
                self._call_at, self._call_tool = end + len(_TOOL_CLOSE) + nxt, ""
        if not self._call_tool:
            m = _CALL_NAME.search(buf, self._call_at)
            if m is None or (m.group(1) or m.group(2)) not in self.names:
                return  # not whole yet, or not a tool of this turn: nothing said
            self._call_tool, self._call_body = m.group(1) or m.group(2), m.end()
            self._pend_t, self._pend_n = float("-inf"), 0
        now = time.monotonic()
        if now - self._pend_t < self.PENDING_EVERY:
            return
        self._pend_t = now
        end = buf.find(_TOOL_CLOSE, self._call_body)
        self._pend_n = max(self._pend_n, (end if end >= 0 else len(buf)) - self._call_body)  # never goes back
        self.pending(self._call_tool, self._pend_n)

    def finish(self, whole: bool = False) -> None:
        """``whole``: the output turned out to be an answer although it names « <tool_call> » (a sentence about the
        format): what was held back at the tag is released too."""
        if self.state == "text" or (whole and self.state == "tool"):
            self._release(self.buf)
        if self._gate is not None:
            self._gate.finish()

    def _think(self, text: str, done: bool = False) -> None:
        """The reasoning so far, given to the page a few whole words at a time, redacted like the answer (the last
        word waits for its end: a secret split across chunks is never shown). Tool markup never goes through."""
        if (cut := _call_at(text)) >= 0:
            text = text[:cut]
        if not done:
            text = text[: max(text.rfind(" "), text.rfind("\n")) + 1]
        clean = guard.redact(reflex.trace_text(text))
        if len(clean) - self.thought >= (1 if done else self.THINK_STEP) and len(clean) > self.thought:
            piece, self.thought = clean[self.thought :], len(clean)
            self.think(piece)

    def _release(self, text: str) -> None:
        clean = guard.redact(text)
        if clean.startswith(self.shown) and len(clean) > len(self.shown):
            self.emit(clean[len(self.shown) :])
            self.shown = clean

    @property
    def streamed(self) -> bool:
        return bool(self.shown)


READ_TOOLS = ("web_search", "read_page", "read_file")
SHRUNK_RESULT = 1500  # characters kept of an old tool result when the context overflows
SHRUNK_TURN = 400  # and of an earlier turn of the conversation
# the last tier of Agent._fit_window: what an older step's program and result keep when a long run of steps (30 sandbox
# commands) still leaves no room for the next step's output (production 17/12/2026); at least 200, so both ends stay
# (guard.truncate_both keeps only the head below that)
SHRUNK_TIGHT = 240
_SHRUNK_MARK = "\n[truncated: context full]"
MAX_CONTEXT_RETRIES = 3  # consecutive refusals of one step, never a budget across successful steps


# The reasoning of a turn's tool steps is replayed after the request (chat_template.jinja: every step's
# « <think> » since the last question). Near the model's window it is the first thing given up, before any tool
# result or anything the person wrote: the last THINK_KEEP steps keep theirs whole, older ones keep their last
# THINK_TAIL characters, then none. Same order as Kimi CLI's compaction (it drops reasoning first and keeps the last
# two messages: kimi-cli/src/kimi_cli/soul/compaction.py, Apache-2.0; an idea, no code taken). Checked BEFORE each
# generation (Agent._fit_window), not only after a refusal: at FULL_AT of the window, or when the step's own output
# budget (at most RESERVE_AT of the window) would no longer fit; trimmed down to LOW_AT (a margin, so the cached
# prefix moves once, not at every step).
THINK_KEEP = 2
THINK_TAIL = 600
_THINK_MARK = "[…] "  # an older step's reasoning kept by its end only
FULL_AT, LOW_AT = 0.85, 0.70
# the room a step keeps for its own output (reasoning + answer or call), at most this share of the window (Kimi keeps
# 50k of 256k; a Bird step reasons more: Faucon on Bird S 4B ≈ 2 150 + 700 tokens of 8 192)
RESERVE_AT = 0.35


def trim_reasoning(messages: list[dict], turn_at: int = 0, *, keep: int = THINK_KEEP, whole: bool = False) -> bool:
    """Shorten the reasoning of the current turn's older tool steps, in place; False when there is none left to
    give up. Oldest first: a step's ``reasoning_content`` is cut to its last THINK_TAIL characters (marked), and
    only once every older step is cut, emptied (an empty reasoning stays a string: « reasoned », not « did not »).
    The last ``keep`` assistant messages of the turn are never touched. ``whole``: the whole tier at once (after a
    refusal: one request fewer); else one message per call (before a generation: as little as needed)."""
    steps = [m for m in messages[turn_at + 1 :] if m.get("role") == "assistant"]
    older = steps[: max(0, len(steps) - keep)]
    longer = [m for m in older if isinstance(m.get("reasoning_content"), str)
              and len(m["reasoning_content"]) > THINK_TAIL + len(_THINK_MARK)
              and not m["reasoning_content"].startswith(_THINK_MARK)]  # fmt: skip
    if not longer:
        longer = [m for m in older if isinstance(m.get("reasoning_content"), str) and m["reasoning_content"]]
        for m in longer if whole else longer[:1]:
            m["reasoning_content"] = ""
        return bool(longer)
    for m in longer if whole else longer[:1]:
        m["reasoning_content"] = _THINK_MARK + m["reasoning_content"][-THINK_TAIL:].lstrip()
    return True


def context_gap(error: EndpointError, prompt: str, output: int) -> int:
    """Characters to recover from this rejected prompt. Zero means no reliable measurement."""
    used, window = error.input_tokens, error.context
    if not all(type(n) is int and 0 < n <= 10**9 for n in (used, window)) or not prompt:
        return 0
    # Leave the same output reserve as _fit_window and the endpoint client's 32-token allowance.
    # The removed block can be less dense than the full prompt, so allow a small bounded margin.
    gap = used + min(output, int(RESERVE_AT * window)) + 32 - window
    if gap <= 0:
        return 0
    return int((gap + min(256, 32 + gap // 20)) * min(6.0, max(1.0, len(prompt) / used)))


def _result_groups(messages, turn_at):
    """Only pair complete batches. A steer or a reminder is not the result of a tool."""
    for i in range(turn_at + 1, len(messages)):
        step = messages[i]
        calls = step.get("tool_calls")
        if step.get("role") != "assistant" or not calls:
            continue
        results = messages[i + 1:i + 1 + len(calls)]
        if len(results) == len(calls) and all(m.get("role") == "tool" for m in results):
            yield i, calls, results


# run_command: the sandbox's shell, where the model writes its Python as a heredoc (production 17/12/2026: 26 commands of
# 1-2.5k characters each, never shortened, filled the window)
_PROGRAM_FIELDS = {"run_python": "code", "make_deck": "code", "make_word": "code", "make_excel": "code",
                   "run_office_script": "code", "write_file": "content", "run_command": "command"}


def _compact_programs(messages, turn_at, gap, keep=SHRUNK_RESULT):
    """Elide old tool inputs in the conversation, never in the executed steps or a queued action.

    A long write can add 20k characters to every prompt while its result is just a path.
    Protect the newest complete batch for repairs and leave all tool results, paths, IDs,
    user messages, plans and calls still awaiting a result intact. Return characters freed.
    ``keep``: the characters an elided program keeps (both ends).
    """
    freed = 0
    for i, calls, _ in list(_result_groups(messages, turn_at))[:-1]:
        for pos, call in enumerate(calls):
            fn = call.get("function", {})
            field = _PROGRAM_FIELDS.get(fn.get("name"))
            args = fn.get("arguments")
            program = args.get(field) if field and isinstance(args, dict) else None
            if not isinstance(program, str) or len(program) <= keep:
                continue
            shorter = guard.truncate_both(program, keep)
            # Original arguments are shared with Step, its receipt and the duplicate guard.
            rendered = list(messages[i]["tool_calls"])
            rendered[pos] = {**call, "function": {**fn, "arguments": {**args, field: shorter}}}
            messages[i] = {**messages[i], "tool_calls": rendered}
            freed += len(program) - len(shorter)
            if gap and freed >= gap:
                return freed
    return freed


def _office_reads(messages, turn_at, seen, memory):
    """Index the last successful, still-current native reads before compacting this turn."""
    latest = {}
    for _, calls, results in _result_groups(messages, turn_at):
        for call, result in zip(calls, results, strict=True):
            fn = call.get("function", {})
            args = fn.get("arguments")
            if fn.get("name") != "read_file" or not isinstance(args, dict):
                continue
            text = result.get("content")
            if (isinstance(text, str) and "\nbase_revision=v" in text[:512]
                    and str(args.get("path", "")).lower().endswith((".docx", ".pptx", ".xlsx"))):
                key = repair.canonical("read_file", args)
                if key in seen and key in memory:
                    latest[key] = (result, len(text))
    return latest


def _excerpt(text, limit):
    # A native map starts with the untrusted-data warning, file name, version and
    # fingerprint. The cursor for the next page (or an error) is at the other end.
    if "\nbase_revision=v" in text[:512]:
        return guard.truncate_both(text, max(limit, 800), head_share=0.65)
    return guard.truncate_both(text, limit)


def _shrink_gap(messages: list[dict], turn_at: int, gap: int, thinking: bool, floor: int = SHRUNK_TURN) -> bool:
    """Recover the measured deficit in one pass. Keep indexes, call/result pairing, the latest
    parallel batch, all user instructions (including steers) and the most recent reply. ``floor``: the characters
    an older result keeps at least (both ends)."""
    from birds.harness.history import reply_excerpt

    steps = [(i, m) for i, m in enumerate(messages) if i > turn_at and m.get("role") == "assistant"]
    left = gap
    if thinking:  # no reasoning is replayed in a non-thinking prompt
        # A steer may have moved the start of the replay past some older calls.
        last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=turn_at)
        for i, step in steps[:-THINK_KEEP]:
            text = step.get("reasoning_content")
            if i > last_user and isinstance(text, str) and text:
                step["reasoning_content"] = ""
                left -= len(text)
                if left <= 0:
                    return True
    # The work loop records file reads by message index. Elide payloads, never the messages
    # themselves. Both ends matter: the untrusted-data notice and the failure at the bottom.
    for _, _, results in list(_result_groups(messages, turn_at))[:-1]:
        for result in results:
            text = result.get("content")
            if isinstance(text, str) and len(text) > floor:
                result["content"] = _excerpt(text, max(floor, len(text) - left))
                left -= len(text) - len(result["content"])
                if left <= 0:
                    return True
    # At resumption or after the first read there may be no old result to give up.
    # Preserve the last answer the user saw and elide only older prose, oldest first.
    # History dictionaries can be shared with the caller and the follow-up checks.
    replies = []
    ask = -1
    for i, message in enumerate(messages[:turn_at]):
        if message.get("role") == "user":
            ask = i
        elif (message.get("role") == "assistant" and not message.get("tool_calls")
              and isinstance(message.get("content"), str) and message["content"].strip()):
            replies.append((ask, i, message))
    for turn, i, reply in replies:
        if turn == replies[-1][0]:  # the last answer can span several messages
            break
        text = reply["content"]
        shorter = reply_excerpt(text, left, SHRUNK_TURN)
        if len(shorter) < len(text):
            messages[i] = {**reply, "content": shorter}
            left -= len(text) - len(shorter)
            if left <= 0:
                return True
    return left < gap


def shrink_messages(messages: list[dict], turn_at: int = 0, *, gap_chars: int = 0, thinking: bool = True) -> bool:
    """Make a conversation that overflowed the model's context smaller, in place. If measured, recover
    the gap from older steps and earlier replies. Otherwise use the existing tiers, returning False when exhausted:
    the reasoning of the turn's older tool steps (all but the last THINK_KEEP) is cut to its end,
    then dropped (``trim_reasoning``); shorten older results before the last parallel batch, keeping both ends;
    then the earlier turns (before ``turn_at``, the current request) retain their opening and closing lines.
    The system message, the request and the order of the messages never change (indexes stay valid)."""
    from birds.harness.history import before_transcript, cap, reply_excerpt

    if gap_chars > 0:
        return _shrink_gap(messages, turn_at, gap_chars, thinking)
    if trim_reasoning(messages, turn_at, whole=True):
        return True
    groups = [results for _, _, results in _result_groups(messages, turn_at)]
    if not groups:  # Older transcripts may contain only individual tool messages.
        groups = [[m] for m in messages[turn_at + 1:] if m.get("role") == "tool"]
    for batches, limit in ((groups[:-1], SHRUNK_RESULT), (groups[-1:], 2 * SHRUNK_RESULT)):
        changed = False
        for batch in batches:
            for result in batch:
                text = result.get("content")
                if isinstance(text, str) and len(text) > limit:
                    result["content"] = _excerpt(text, limit)
                    changed = True
        if changed:
            return True
    changed = False
    for i, m in enumerate(messages[:turn_at]):
        text = m.get("content")
        if not isinstance(text, str) or len(text) <= SHRUNK_TURN + len(_SHRUNK_MARK):
            continue
        if m.get("role") == "assistant" and not m.get("tool_calls"):
            shorter = reply_excerpt(text, len(text), SHRUNK_TURN)
        elif m.get("role") == "user":
            # A correction often comes last. Do not detach OCR from its warning.
            shorter = text[:SHRUNK_TURN] + _SHRUNK_MARK if before_transcript(text) != text else cap(text, SHRUNK_TURN)
        else:
            continue
        if len(shorter) < len(text):
            messages[i] = {**m, "content": shorter}
            changed = True
    return changed


class Agent:
    def __init__(
        self,
        llm,
        tok,
        config: Config,
        *,
        confirm: Callable[[str, dict], bool | str] | None = None,
        search=None,
        http: httpx.Client | None = None,
        hooks: Hooks | None = None,
        extras: list | None = None,
    ):
        self.llm, self.tok, self.cfg, self.confirm = llm, tok, config, confirm
        # Bird AI Studio: the enabled tools of the agent's MCP servers (birds/harness/extras.py), after the product
        # tools in the tool block; none for an ordinary chat (the prompt stays byte for byte the same)
        self.extras = {t.name: t for t in (extras or [])}
        self.hooks = hooks or Hooks()
        # trust_env=False: the fetch client ignores proxy variables unless the operator passes its own client
        self.http = http or httpx.Client(trust_env=False, follow_redirects=False)
        if http is None:  # the agent's own fetch client: closed with the agent (one per turn: no descriptor leak)
            import weakref

            weakref.finalize(self, self.http.close)
        # The search backend is called at a fixed, operator-chosen address: it gets its own client, which may use
        # the host's proxy settings (unlike read_page, whose target the model chooses); shared by every turn of the
        # process (keep-alive to the engines, tools/search.py shared_client).
        if search is None:
            from birds.harness.tools.search import shared_client

            search = make_search(config, http or shared_client())
        self.search = search
        self.audit = guard.Audit(config.workspace / config.audit_file if config.audit_file else None)
        # the 8 trained tools first, in their trained order; make_chart (EXTRA_TOOLS) last, when it is offered at all
        self.tools = [t for t in PRODUCT_TOOLS if t["function"]["name"] in self._allowed()]
        # Bird 35B: run_python's own description (« compute, don't guess »), same name, place and parameters
        from birds.harness import pytool

        self.tools = pytool.tools_for(self.cfg, self.tools)
        # Bird Browser configured and a profile that asks for it (the 35B): read_page's « render » (browser.py)
        from birds.harness import browser

        self.tools = browser.tools_for(self.cfg, self.tools)
        self.tools +=[t.schema for t in self.extras.values()]
        params = inspect.signature(llm.generate).parameters
        self._llm_kwargs = any(p.kind is p.VAR_KEYWORD for p in params.values()) or "on_token" in params

    @staticmethod
    def _clock(req: str, lang: str, tz: str | None, ctx: Context) -> str:
        """World clock / common slot in the user's own words: the card goes to ``ctx.widgets``, the facts for the
        model are returned ('' when there is none). A town missing from the table is geocoded for its COUNTRY only
        (its zone always comes from the table)."""
        from datetime import datetime

        from birds.harness import clock

        found = clock.detect(req)
        if not found:
            return ""
        if not found["cities"] and found["unknown"]:
            try:
                city = clock.lookup(found["unknown"], ctx, lang)
            except (guard.Blocked, guard.ToolError):
                city = None
            found["cities"] = [city] if city else []
        zone = clock.valid_zone(tz)
        now = datetime.now(clock.ZoneInfo(zone))
        day = clock.asked_day(req, found, now, lang)  # « créneau commun mardi prochain »: that day's board
        w = clock.card(found, now, lang, zone, day) if found["cities"] else None
        if not w:
            return ""
        ctx.widgets.append(w)
        return clock.summary(w, lang)

    def _needless(self, call: dict, ctx: Context, run: Run) -> str:
        """The short result given instead of running a call the turn does not need, or ''."""
        name = call.get("name")
        if name == "generate_image" and getattr(ctx, "office_illustration", False) and ctx.generated_pictures:
            return "The requested illustration is already available as image='generated'. Finish the file without another call."
        if name in turnchecks.PDF_REBUILDERS and getattr(self, "_pdf_copy_only", False):
            return turnchecks.PDF_COPY_ONLY  # a PDF to translate is never rebuilt as a deck or a Word file
        if getattr(ctx, "agent_first", False) and name != "read_file":
            return ""  # agent-first: the model's call runs; only « no file to read » (a fact) is answered for it
        if name == "web_search" and getattr(ctx, "web_needless", False):
            return turnchecks.WEB_NOT_NEEDED
        if name == "draft_email" and getattr(ctx, "translate_only", False):
            return turnchecks.no_draft_translation(facts.translation_target(ctx.request))
        if name != "read_file" or ctx.attached or ctx.files or getattr(self.cfg, "canvas_sink", None) is not None:
            return ""
        from birds.harness.tools import files as _files

        try:  # an earlier attachment or a file of the workspace (Studio agents, API) is read as asked
            if _files._workspace_names(ctx, limit=1):
                return ""
            # A plain text file name with a sandbox configured can be what an earlier command left in the console's
            # working folder: read_file looks there, and says where such files are when it is not found.
            if _files.console_candidate(ctx, (call.get("arguments") or {}).get("path")):
                return ""
            # In a resumed workspace the sole source can be a prior local Office delivery.
            # Admit only that exact version through the Office map. It is still untrusted.
            if getattr(ctx, "agent_first", False) and (getattr(ctx, "office", None) or {}).get("files"):
                from birds.harness import officetools

                args = call.get("arguments") or {}
                if not args.get("pages") and (doc := officetools.resolve_for(ctx, args.get("path"))):
                    out = ctx.workspace.resolve() / _files.OUT_DIR
                    if doc[0].parent == out and not out.is_symlink():
                        return ""
        except Exception:  # noqa: BLE001 - no workspace to list: nothing to read either
            pass
        return turnchecks.NO_FILE["en" if run.lang == "en" else "fr"]

    @staticmethod
    def _draft_gap(content: str, ctx: Context, history) -> str:
        """The reminder for a mail turn answered without a draft, or ''."""
        recent = " ".join(str(m.get("content") or "") + " " + str(m.get("memo") or "") for m in (history or [])[-2:])
        mail_turn = bool(re.search(r"\b(?:brouillon|mail|e-?mail|courriel|draft|lettre|letter)\b",
                                   f"{ctx.request} {recent}", re.I))  # fmt: skip
        if mail_turn and turnchecks.draft_claim(content):
            return turnchecks.DRAFT_NUDGE
        if getattr(ctx, "email_ask", False) and turnchecks.asks_details(content):
            return turnchecks.DRAFT_ASK_NUDGE
        if getattr(ctx, "active_draft", None) and not getattr(ctx, "agent_first", False):
            # (agent-first: the model sees the draft in its context and decides; no reminder pushes a new version)
            # a draft is shown and this turn made none (owner's report 04/12/2026: « fais-lui une blague » answered
            # « Le brouillon est prêt à relire » alone, twice): the router read a change to the draft and the answer
            # is no question back, or the answer only repeats the draft's status
            def last(role: str) -> str:
                return next((str(m.get("content") or "") for m in reversed(history or []) if m.get("role") == role), "")

            # a decline (« je préfère ne pas ajouter ce genre de blague ») is the answer: never pushed to comply
            if refusal.declines(content):
                return ""
            if getattr(ctx, "draft_edit", False) and not content.rstrip().endswith("?"):
                ctx.draft_edit_nudged = True  # a draft_email after this reminder is the draft's next version
                return turnchecks.DRAFT_EDIT_NUDGE
            # the status alone, given again word for word, or to the same request asked again (« fais-lui une
            # blague » twice): the router's « none » is sent back once, the model decides again
            if turnchecks.draft_status(content) and (turnchecks.same_answer(content, last("assistant"))
                                                     or turnchecks.same_answer(ctx.request, last("user"))):
                ctx.draft_edit_nudged = True
                return turnchecks.DRAFT_EDIT_NUDGE
        return ""

    @staticmethod
    def _calc(req: str, lang: str, ctx: Context, tz: str | None = None) -> str:
        """Exact calculator card in the user's own words (VAT, margin, loan, percent, units, sums on dates): the
        card goes to ``ctx.widgets``, the results for the model are returned, or ''. Dates count from the user's
        own day (their time zone), not the server's."""
        from datetime import datetime

        from birds.harness import clock

        today = datetime.now(clock.ZoneInfo(clock.valid_zone(tz))).date()
        w, facts = calc.facts_for(req, lang, today)
        if w:
            ctx.widgets.append(w)
        return facts

    def _allowed(self) -> set[str]:
        """Tools shown to the model: the deployment allowlist, minus what is switched off or not configured."""
        off = set() if python_on(self.cfg) else {"run_python"}
        off |= set() if self.search else {"web_search", "find_recipe"}  # recipes are read from the web's pages
        off |= set() if getattr(self.cfg, "widgets", True) else set(EXTRA_TOOL_NAMES)
        # the personal recall tools: only with this person's own recall, bound by the server for this turn
        off |= set() if getattr(self, "_recall", None) is not None else set(RECALL_NAMES)
        # the knowledge-base tool: only on a turn that carries a base (birds/harness/tools/knowledge.py)
        off |= set() if getattr(self, "_knowledge", None) is not None else {"search_knowledge"}
        if "find_demarche" in self.cfg.allowed_tools:
            from birds.harness import demarches_index

            # « Vos droits et démarches »: only once the DILA index is imported (scripts/demarches_import.py)
            off |= set() if demarches_index.ready() else {"find_demarche"}
        if "find_medicine" in self.cfg.allowed_tools:
            from birds.harness import medicines_index

            # the medicines' reference card: only once the public database is imported (scripts/medicines_import.py)
            off |= set() if medicines_index.ready() else {"find_medicine"}
        # vetted file jobs (tools/actions.file_job): only with Bird Runner, and on a run whose conversation holds a
        # file a job can take (``_job_names``, set by run(); None before any run: the schema is kept for later runs)
        from birds.harness import runner as _runner

        if not _runner.configured(self.cfg) or getattr(self, "_job_names", None) == []:
            off.add("file_job")
        if not _runner.configured(self.cfg) or "run_python" not in self.cfg.allowed_tools:
            off.add("run_command")  # the console of the remote computer: never the application's own machine
        return (set(self.cfg.allowed_tools) - off) | set(getattr(self, "extras", None) or ())

    def _holds_computer_file(self) -> bool:
        """The conversation's folder holds a file only the remote computer opens (an archive, a database…)."""
        from birds.harness import runner as _runner

        try:
            return any(_runner.computer_only(p.name) for p in self.cfg.workspace.iterdir() if p.is_file())
        except OSError:
            return False

    def _runner_ready(self) -> bool:
        from birds.harness import runner as _runner

        return bool(_runner.configured(self.cfg)) and getattr(self.cfg, "widgets", True)

    def _job_files(self, ctx: Context) -> list[str]:
        """The files of the conversation a vetted job may work on, or [] (no remote computer, tool not allowed)."""
        from birds.harness import runner as _runner
        from birds.harness.tools import actions as _actions

        self._job_tiers = []
        if not _runner.configured(self.cfg) or "file_job" not in self.cfg.allowed_tools \
                or not getattr(self.cfg, "widgets", True):
            return []
        try:
            # the same names as the groups a request can mean, the likeliest first (what Bird delivered last, the
            # files the message brings…): the hint reads them in that order (intents.file_job_hint)
            self._job_tiers = _actions.job_tiers(ctx)
            return _actions.job_files(ctx)
        except OSError:  # a workspace that cannot be listed: no job, the turn goes on
            self._job_tiers = []
            return []

    def _handed_back(self, content: str, run: Run, plan, history) -> str:
        """'' | 'public' | 'ask': the answer hands the work back (« Colle-les ici … et je te prépare le tableau », a
        table of « à compléter ») without reading like a give-up. 'public': the router said the web is needed, or
        the turn or the conversation searched; 'ask': nothing says so, the model alone chooses on the ladder."""
        if persist.gives_up(content) or not persist.hands_back(content):
            return ""
        public = (bool(plan is not None and plan.active and plan.decision.needs_web)
                  or any(s.tool in ("web_search", "read_page") for s in run.steps)
                  or turnchecks.searched_before(history))  # fmt: skip
        return "public" if public else "ask"

    def _ladder(self, ladder, run: Run, ctx, content: str, attached: bool, deadline: float,
                fallback_ok: bool = True) -> list[tuple[dict, dict]]:  # fmt: skip
        """The next rungs of the retry ladder after an answer that gives up (persist.py), as (call, step tag) pairs;
        [] when the give-up is legitimate or nothing is left to try (``run.persist`` says why)."""
        tools = self._allowed() & {"web_search", "read_page", "lookup_entity"}
        if ctx.search is None:
            tools.discard("web_search")
        # the engines themselves failed this turn (not « nothing found »): that is said, never retried
        if any(s.tool == "web_search" and s.error and (s.info or {}).get("code") not in ("empty", "search_exhausted")
               for s in run.steps):  # fmt: skip
            tools -= {"web_search", "read_page"}
        retrieved = sum(s.tool in ("web_search", "lookup_entity", "read_page") and not s.error for s in run.steps)
        cards = bool(ctx.widgets) or any(s.tool in ("find_places", "get_weather", "find_company") and not s.error
                                         for s in run.steps)  # fmt: skip
        why = persist.exempt(ctx.request, content, attached=bool(attached or ctx.attached),
                             privacy=bool(getattr(run, "privacy", False)), widgets=cards,
                             left=deadline - time.monotonic(), tools=tools)  # fmt: skip
        if not why and content.rstrip().endswith("?") and retrieved >= 2 and not ladder.rounds:
            why = "asked"  # two lookups already, and the answer asks its one precise question (« Vouliez-vous dire »)
        if why:
            run.persist = {"skipped": why} if not ladder.rounds else {**run.persist, "stopped": why}
            return []
        for t, kind in persist.tried_from(run.steps):
            ladder.mark(t, kind)
        ladder.start()  # its own clock starts here, never at the start of the turn
        rungs = persist.choose(self.llm, self.tok, ctx.request, content, ladder, steps=run.steps,
                               found=list(ctx.found), allowed=tools, lang=run.lang,
                               said=str(getattr(ctx, "said", "") or ""), deadline=deadline,
                               fallback_ok=fallback_ok)  # fmt: skip
        if ladder.choice.get("usage"):
            run.usage.append({**ladder.choice["usage"], "kind": "persist"})
        pairs = persist.calls(rungs, tools)
        if not pairs:
            # the model chose to ask its one question or to answer as it is (``ask_user`` / ``answer``): kept
            chose = next((r.action for r in rungs if r.action in ("ask_user", "answer")), "")
            why = f"model_{chose}" if chose else "nothing_left"
            run.persist = ({"skipped": why, "choice": dict(ladder.choice)} if not ladder.rounds
                           else {**run.persist, "stopped": why})  # fmt: skip
            return []
        persist.record(ladder, rungs)
        ladder.rounds += 1
        run.persist = ladder.as_dict()
        if ladder.choice.get("source") == "fallback":
            logging.getLogger("bird.persist").info(json.dumps({"event": "persist_fallback", "why": ladder.choice.get("why"),
                                 "actions": [r.action for r in rungs]}))  # fmt: skip
        return pairs

    def _critic_search(self, c, ladder, run: Run, ctx, content: str, attached: bool, deadline: float):
        """The searches of a self-check round, run by the harness itself (never left to the model's goodwill): the
        queries the model wrote for the items its draft does not answer, validated like the ladder's rungs (a word
        of the request, not tried yet, no instruction in them) and bounded by the ladder's own limits; when none is
        usable, the ladder's planner chooses from the missing items. [] when nothing can run."""
        tools = self._allowed() & {"web_search", "read_page", "lookup_entity"}
        if ctx.search is None or "web_search" not in tools or self._ladder_stopped(ladder, run):
            return []
        if any(s.tool == "web_search" and s.error and (s.info or {}).get("code") not in ("empty", "search_exhausted")
               for s in run.steps):  # fmt: skip
            return []  # the engines themselves failed this turn: said, never retried
        if deadline - time.monotonic() < persist.MIN_LEFT_S + 10:
            return []
        for t, kind in persist.tried_from(run.steps):
            ladder.mark(t, kind)
        said = str(getattr(ctx, "said", "") or "")
        rungs = []
        for q in c.queries:
            if (persist._safe(q) and not ladder.seen(q)
                    and (persist._shares_word(q, ctx.request, said) or persist._near_words(q, ctx.request))):  # fmt: skip
                rungs.append(persist.Rung("narrow", query=q, why="; ".join(c.missing)[:120], source="model"))
                ladder.mark(q)
        rungs = rungs[: max(0, min(selfcheck.MAX_QUERIES, ladder.room()))]
        if not rungs:
            gap = ("Missing: " + " ; ".join(c.missing) + ". ") if c.missing else ""
            return self._ladder(ladder, run, ctx, gap + content, attached, deadline)
        ladder.start()
        pairs = persist.calls(rungs, tools)
        if pairs:
            persist.record(ladder, rungs)
            ladder.rounds += 1
            run.persist = ladder.as_dict()
        return pairs

    @staticmethod
    def _standing_lines(history, request: str, lang: str) -> list[str]:
        """The person's standing instructions over the whole conversation (« tutoie-moi », « 3 points maximum »,
        said twenty turns ago), as fixed sentences for the self-check: a long conversation is judged on them too."""
        from birds.harness import standing

        try:
            return standing.over_window(history, request, lang)
        except Exception:  # noqa: BLE001 - a reading aid never costs the turn
            return []

    def _stuck_query(self, run: Run, ctx, messages: list[dict]) -> str:
        """The web search of a turn stuck on refused calls: the subject the model itself put in those calls (a name, a
        query, a place), when the conversation holds it, with the words of the request. '' when this agent has no web
        search, on a private ask, or when the calls name nothing usable."""
        if ctx.search is None or "web_search" not in self._allowed() or getattr(run, "privacy", False):
            return ""
        if any(s.tool == "web_search" for s in run.steps):
            return ""  # the web was tried already this turn: its own nets (ladder, self-check) take it from there
        said = " ".join(str(m.get("content") or "") for m in messages if m.get("role") in ("user", "assistant"))
        subject = ""
        for s in reversed(run.steps[-3:]):
            if s.decision != "rejected":
                continue
            for k in ("name", "query", "place", "topic", "title"):
                v = " ".join(str((s.arguments or {}).get(k) or "").split())
                if 2 <= len(v) <= 80 and persist._safe(v) and persist._shares_word(v, said):
                    subject = v
                    break
            if subject:
                break
        if not subject:
            return ""
        have = set(persist.terms(subject))
        extra = [w for w in persist.subject_query(ctx.request).split()
                 if persist.terms(w) and not set(persist.terms(w)) & have and persist.fold(w) not in _PRONOUNS]
        return " ".join([subject, *extra])[:120]

    @staticmethod
    def _ladder_stopped(ladder, run: Run) -> bool:
        """The ladder's bounds are reached (rounds, rungs, its own time): the give-up is delivered as it is, and
        ``run.persist`` says why (never a silent stop)."""
        why = ladder.stop_reason()
        if why:
            run.persist = {**(run.persist or {}), "stopped": why}
        return bool(why)

    @staticmethod
    def _no_file(content: str, run: Run, ctx) -> str:
        """An answer that claims a file no make_* tool made: the content written inline stays (« ajoute une section
        budget » answered in full), only the claim goes; one chip makes the file. Nothing written: NO_FILE."""
        kept = drop_sentences(content, _FILE_CLAIM)
        substantial = len(re.sub(r"\s+", " ", kept)) >= 120
        run.chips = file_chips(ctx.request, run.lang, kept=substantial)
        if not substantial:
            return NO_FILE[run.lang]
        return kept + "\n\n" + FILE_PENDING[run.lang]

    def _new_code_page(self) -> bool:
        return (getattr(self.cfg, "canvas_mode", "") == "create" and getattr(self.cfg, "canvas_kind", "") == "code"
                and (getattr(self.cfg, "free_code", False) or codearms.free_model(self.llm)))

    @staticmethod
    def _page_complete(text: str) -> bool:
        """A continuation that ends in prose may still owe the page its local CSS or JavaScript."""
        from birds.canvas import code, webfiles

        result = code.parse_files(text)
        if not result or result["open"]:
            return False
        names = webfiles.supplied_files(result["files"])
        return all(path.rsplit("/", 1)[-1] in names for f in result["files"] if f["lang"] == "html"
                   for path in webfiles.local_assets(f["text"]))

    def _last_answer(
        self, messages: list[dict], lang: str, deadline: float, notes: list[str] | None = None, *,
        turn_at: int | None = None, run: Run | None = None,
    ) -> tuple[str, dict | None]:  # fmt: skip
        """One generation with no tools and no reasoning, asked to answer from what is already in the conversation.
        The instruction is a temporary last message: it is never kept in the history. ``notes`` (the run's result
        memory) is repeated in it, so a result pushed out of view by later errors is not lost. With ``turn_at`` and
        ``run``, the prompt is fitted to the window like a step's (``_fit_window``): a loop that ended because the
        window was full must not ask its last answer in that same full window."""
        # The existing tool-free, non-thinking final attempt must still produce the promised files.
        prompt = CODE_LAST_CHANCE if self._new_code_page() else LAST_CHANCE
        text = prompt[lang if lang in prompt else "en"]
        if notes:
            text += ("\nRésultats obtenus : " if lang == "fr" else "\nResults so far: ") + " | ".join(notes[-6:])
        note = {"role": "user", "content": text}
        asked = [*messages, note]
        try:
            rendered = (self._fit_window(asked, [], False, turn_at, run) if turn_at is not None and run is not None
                        else render_prompt(self.tok, asked, [], False))
            out, stream = self._generate(rendered, False, deadline)
        except EndpointError:
            return "", None
        parsed = parse_output(out.get("text") or "")
        text = guard.redact(parsed["content"]).strip()
        if _TOOL_OPEN in text:
            text = text.split(_TOOL_OPEN, 1)[0].strip()
        if text and stream is not None:
            stream.finish()
        return text, out

    # ---------------------------------------------------------------- between actions (plan.py, repair.py, facts.py)

    _base = ""  # the user's messages and the history of this run, where the figures a follow-up refers to are

    @staticmethod
    def _base_text(messages: list[dict], turn_at: int) -> str:
        return "\n".join(
            str(m.get("content") or "") for m in messages[: turn_at + 1] if m.get("role") in ("user", "assistant")
        )

    def _leaked_chart(self, content: str, history, gen: int, run, ctx: Context) -> str:
        """A chart the model wrote as text (its memo syntax, « Type: bar Colonnes: … Lignes: … », the tool's JSON):
        never shown raw. With no chart made this turn it becomes the chart, through the same tool and checks as a
        call (edit_chart when it is the previous chart changed, make_chart otherwise: an invented number is tagged
        or refused there); the text around it is kept. Live, 02/12/2026 (owner): « [Chart: « Ventes par
        trimestre »] Type: bar Colonnes: Libellé, Valeur Lignes: T1, 120, bleu … » shown as the answer."""
        leak = chartedit.leaked_chart(content)
        if leak is None:
            return content
        args, rest = leak
        if not ctx.charts:
            prev = ctx.prev_chart or (chartedit.previous_chart(history) if history else None)
            edit = chartedit.leak_as_edit(args, prev) if prev else None
            name, call = None, None
            if edit and "edit_chart" in self._allowed():
                ctx.prev_chart, name, call = prev, "edit_chart", edit
            elif "make_chart" in self._allowed():
                name, call = "make_chart", {k: args[k] for k in ("title", "type", "columns", "rows", "unit") if k in args}
            if name:
                step, _ = self._call(name, call, gen, run, ctx, 0, None)
                step.info = {**(step.info or {}), "auto": True, "repaired": "chart written as text"}
                step.repairs.append("a chart written in the answer became the chart")
                run.steps.append(step)
                if self.hooks.on_step_end:
                    self.hooks.on_step_end(len(run.steps) - 1, step)
        if ctx.charts:
            last = ctx.charts[-1]
            done = chartedit.describe(last, run.lang) if last.get("edits") else LEAK_DONE["en" if run.lang == "en" else "fr"]
            return rest.strip() or done
        lg = "en" if run.lang == "en" else "fr"
        return rest.strip() or (NO_CHART_EDIT[lg] if ctx.prev_chart is not None else NO_CHART[lg])

    def _chart_edit(self, req: str, history, plan, attached: bool) -> tuple[dict, dict | None] | None:
        """(the previous chart, the edit read in the user's words or None) when this request changes the chart of
        the previous answer: the router decided a chart for it (« make_chart » with a chart shown), or, router off,
        the words are a chart edit (chartedit.edit_ask); in both cases no new set of figures of its own. The edit
        is prefilled when every part of the words is understood (chartedit.parse_edit), otherwise edit_chart is
        offered and the model fills it."""
        if attached or not history or "edit_chart" not in self._allowed():
            return None
        if getattr(self.cfg, "canvas_sink", None) is not None:
            return None
        prev = chartedit.previous_chart(history)
        if prev is None:
            return None
        hint = chartedit.parse_edit(req, prev)
        if (followup.chart_retype(req) or followup.chart_edit(req) is not None) and (
            hint is None or set(hint) <= {"sort", "title", "type"}
        ):
            # « en camembert plutôt », « Trie par valeur », « Ajoute une série : … », « renomme-le … »: the harness
            # edits the chart's own rows itself (followup.apply_chart_edit, below); edit_chart is for what that path
            # does not make (colours, horizontal bars, values added, removed or renamed)
            return None
        if plan.active:
            # the router decides: an edit only when it chose a chart for this turn (never the parsers alone: « Pourquoi
            # le ciel est bleu ? » after a chart is a question). Its hint then prefills the call when fully understood.
            decided = any(plan.decision.get(t) is not None for t in ("make_chart", "edit_chart"))
            if not decided or (hint is None and not chartedit.edit_ask(req, prev)):
                return None
        elif not chartedit.edit_ask(req, prev):
            return None
        return prev, hint

    def _draw_edit(self, req: str, history, plan, attached: bool):
        """The drawing call when this request changes the drawing of the previous answer (« ajoute un soleil »,
        « mets-le en bleu », « plus grand », « reviens à la version 2 »), else None. Router on: the router decides
        (draw_scene chosen), or, when it chose nothing, every word of the request reads as a change to the drawing
        (draw.parse_edit: the hint prefills, as for a chart). Router off: the parser alone."""
        if attached or not history or "draw_scene" not in self._allowed():
            return None
        from birds.harness import draw as D
        from birds.harness import draw_intents as DI
        from birds.harness.tools.draw import _restore

        prev = D.previous_drawing(history)
        if prev is None:
            return None
        ops = DI.edit(req, prev["scene"])
        back = _restore(req, prev)
        subject = DI.subject_of(req) or req[:80]
        if plan.active:
            c = plan.decision.get("draw_scene")
            if c is not None:
                return intents.Intent("draw_scene", dict(c.args))
            if plan.decision.modules or (ops is None and back is None):
                return None
        elif ops is None and back is None:
            return None
        return intents.Intent("draw_scene", {"subject": subject, "edit": "change"})

    def _diagram_edit(self, req: str, history, plan, attached: bool):
        """The diagram call when this request changes the diagram of the previous answer (« ajoute une étape »,
        « passe à l'horizontale », « reviens à la version 2 »), else None; the router decides when it is on (as for
        a drawing, its hint prefills when it chose nothing and every word reads as a change)."""
        if attached or not history or "make_diagram" not in self._allowed():
            return None
        from birds.harness import diagram as G
        from birds.harness import diagram_intents as GI

        prev = G.previous_diagram(history)
        if prev is None:
            return None
        hit = GI.edit(req, prev) and not GI.veto(req, "make_diagram")
        if plan.active:
            c = plan.decision.get("make_diagram")
            if c is not None:
                return intents.Intent("make_diagram", dict(c.args))
            if plan.decision.modules or not hit:
                return None
        elif not hit:
            return None
        return intents.Intent("make_diagram", {"subject": " ".join(req.split())[:80], "edit": "change"})

    def _drawer(self, cfg) -> dict | None:
        """The composer's model for a drawing (birds/harness/tools/draw.py): the router's structured-output form;
        None when the router is off for this endpoint (the scene is then made from the user's words alone)."""
        from birds.harness import router

        try:
            mode, kind = router.resolve_mode(cfg, self.llm, deadline=time.monotonic() + 3.0)
        except Exception:  # noqa: BLE001 - the rules then
            return None
        if mode == "regex":
            return None
        return {"llm": self.llm, "tok": self.tok, "structured": kind, "cache_salt": getattr(cfg, "cache_salt", None)}

    def _offered(self, withdrawn: set[str]) -> set[str]:
        return {t["function"]["name"] for t in self.tools if t["function"]["name"] not in withdrawn}

    def _repair_calls(self, calls: list[dict], offered: set[str], ctx: Context, salvage: str = ""):
        """(calls with tool names and arguments repaired, the repair notes of each call). Runs before the repeat
        guard, so « Taux livret A » and « taux livret a » are the same call."""
        out, notes = [], []
        for c in calls:
            n = [salvage] if salvage else []
            name, fixed = repair.resolve_tool(c.get("name"), offered)
            if fixed:
                n.append(fixed)
            try:
                args, more = repair.repair_args(name, c.get("arguments"), request=ctx.request, workspace=ctx.workspace)
            except Exception:  # a shape no repair foresaw: validated as written (guard.validate_args), never a crash
                args, more = c.get("arguments"), []
            out.append({"name": name, "arguments": args})
            notes.append(n + more)
        return out, notes

    @staticmethod
    def _mark(seen: set[str], key: str, step: Step, writes: bool = False) -> None:
        """The repeat guard, once a call ran: done unless it met a passing failure (an outage, a timeout: the same
        call may succeed now); and a call that may have changed files or results makes the tests, commands and file
        reads done before it new work again (never its own key: the same command twice in a row is a repeat)."""
        from birds.harness import toolerrors

        if not toolerrors.transient(step.error, step.info):
            seen.add(key)
        if (writes or step.tool in CHANGING_TOOLS) and not step.error and step.decision in ("allow", "confirmed"):
            seen.difference_update([k for k in seen if k != key and k.split(" ", 1)[0] in RERUN_AFTER_WORK])
        elif step.tool in ("edit_office_file", "run_office_script") and not step.error and step.decision == "allow":
            repair.invalidate_latest_reads(seen, step.arguments.get("path", ""))

    @staticmethod
    def _remember(step: Step, result: str, run: Run, memory: dict, key: str) -> None:
        """The result memory: one note per result (Run.notes), the note of each successful call by its key (recalled
        on a repeat), and the labelled totals read in files and pages (Run.figures, kept in the turn's memo)."""
        note = facts.note_of(step.tool, step.arguments, result, step.error)
        run.notes.append(note)
        if step.error:
            return
        memory[key] = note
        if step.tool in ("read_file", "read_page"):
            for label, num in facts.key_figures(result, 6):
                if [label, num] not in run.figures and len(run.figures) < 8:
                    run.figures.append([label, num])

    @staticmethod
    def _delivered(run: Run, ctx: Context, content: str) -> str:
        """The answer and what the run made: draft subjects and bodies, the arguments of files and charts."""
        parts = [content or ""]
        for d in ctx.drafts:
            parts += [str(d.get("subject") or ""), str(d.get("body") or "")]
        for s in run.steps:
            if (s.tool.startswith("make_") or s.tool == "draft_email") and not s.error:
                parts.append(json.dumps(s.arguments, ensure_ascii=False, default=str))
        return "\n".join(parts)

    def _figure_gap(self, ctx: Context, text: str) -> list[tuple[str, str]]:
        """Labelled totals of the results (and of the user's messages) that the request is about, missing from
        ``text``. Only when the request asks about totals, amounts or VAT."""
        if not facts.FIGURE_ASK.search(ctx.request or ""):
            return []
        src = self._base + "\n" + "\n".join(t for _, t in ctx.fetched)
        return facts.missing_figures(facts.wanted(facts.key_figures(src), ctx.request), text)[:5]

    def _ground(self, req: str, attached: bool, plan, run: Run, ctx: Context, deadline: float, history=None) -> str:
        """The subject sheet of a deck or a document about something real (birds/harness/grounding.py), as a note
        for the turn message ('' when there is nothing to research). The model decides the subject (the router's
        ``office.subject``); with the router off or silent on it, the words' hint is kept only on a real Wikipedia
        card. On a canvas edit, only the subject of the version being edited is researched (its Wikipedia source),
        and only what this turn adds is audited (files._ground)."""
        import copy

        from birds.harness import grounding
        from birds.harness.tools.opendata import http as od_http

        allowed = self._allowed()
        if not ({"make_slides", "make_document"} & allowed) and getattr(self.cfg, "canvas_sink", None) is None:
            return ""
        mode = getattr(self.cfg, "canvas_mode", "") or "create"
        if mode != "create":  # an edit of an open deck: never a new subject, never the user's material re-audited
            choice = getattr(self.cfg, "canvas_research", None)
            if choice is None or not choice.subject:
                return ""
        elif getattr(self.cfg, "canvas_redo", None) is not None:
            choice = self.cfg.canvas_redo  # a redo: the subject the correction names, the rejected sources avoided
        elif getattr(self.cfg, "canvas_kind", "") == "code":
            # a new web page about a real subject (« un mini-site sur Biarritz »): the code kit's decision names it
            # (codekit.decide, the model's; the words' hint only on a real card), never the router's office module
            choice = getattr(self.cfg, "canvas_research", None)
            if choice is None or not choice.subject:
                return ""
            allowed = allowed | set(getattr(self.cfg, "canvas_research_tools", ()) or ())
        else:
            office = plan.decision.get("office") if plan.active else None
            if office is not None and office.args.get("kind") not in ("slides", "document"):
                return ""
            if office is None and not grounding.wants_file(req):
                return ""
            choice = grounding.decide(req, attached, plan, history)
        if not choice.subject:
            return ""
        sub = copy.copy(ctx)  # what the lookup adds to the run (sources, pages) is kept only if the sheet is
        sub.sources, sub.fetched, sub.used, sub.found, sub.images = [], [], [], [], []
        clone = copy.copy(self)
        clone.hooks = Hooks()
        if not allowed <= set(self.cfg.allowed_tools):  # a page's research tools, for the harness's lookup only
            clone.cfg = copy.copy(self.cfg)
            clone.cfg.allowed_tools = tuple(sorted(set(self.cfg.allowed_tools) | allowed))
        steps: list[Step] = []

        def tool(name: str, args: dict, ctx=None):
            step, text = clone._call(name, args, 0, Run(lang=run.lang), ctx or sub, 0, None, frozenset())
            steps.append(step)
            return step, text, ctx or sub

        left = deadline - time.monotonic() - 30.0
        sheet = grounding.build(tool if left > 2 else None, choice, run.lang, full=False,
                                budget_s=max(0.0, min(grounding.BUDGET_FAST_S, left)),
                                unavailable="" if ("about_bird" if choice.own else "lookup_entity") in allowed else
                                "no_egress", words=req)  # fmt: skip
        run.grounding = sheet.as_dict()
        steps = list(steps)  # a call still running past the budget adds nothing after this point
        if sheet.flagged or any(s.flags for s in steps):  # an injection in a result taints the run (guard.gate)
            run.flagged = True
        if choice.hint_only and not sheet.found:  # a guess with no real card: no research at all, nothing shown
            return ""
        for step in steps:  # the research is shown: the entity card (a failed call is not a step to show)
            if step.error or step.flags or not (step.info or {}).get("widget") and step.tool == "lookup_entity":
                continue
            if step.tool != "lookup_entity" and not sheet.found:
                continue
            step.info = {**(step.info or {}), "auto": True}
            if self.hooks.on_step_start:
                self.hooks.on_step_start(len(run.steps), step.tool, step.arguments)
            run.steps.append(step)
            if self.hooks.on_step_end:
                self.hooks.on_step_end(len(run.steps) - 1, step)
        ctx.grounding = sheet  # found or not: make_slides / make_document audit their claims against it
        if not sheet.found:
            return "\n\n" + grounding.note(sheet, run.lang)
        ctx.used += [s.tool for s in steps if not s.error]
        ctx.fetched += [x for x in sub.fetched]
        numbers = {i: od_http.cite(ctx, s["url"]) for i, s in enumerate(sheet.sources, 1)}
        # what a web page written on this sheet is checked against, and its « Sources » footer (canvas_web): kept
        # off the run's fields (never serialized with it)
        run.research = {"found": True, "subject": sheet.subject, "corpus": sheet.corpus,
                        "sources": [{"n": numbers.get(i, i), "url": s.get("url"), "title": s.get("title"),
                                     "licence": s.get("licence")} for i, s in enumerate(sheet.sources, 1)]}  # fmt: skip
        return "\n\n" + grounding.note(sheet, run.lang, numbers)

    def _plan_event(self, tplan, run: Run, ctx: Context, content: str, *, offered_names: set[str], final=False):
        """The checklist ticked from what really happened; sent to the UI when the plan is active."""
        if not tplan:
            return None
        text = self._delivered(run, ctx, content)
        statuses = taskplan.status(tplan, run.steps, text, offered_names, figures_ok=not self._figure_gap(ctx, text),
                                   answer=content, files=ctx.files)
        if taskplan.active(tplan) and self.hooks.on_plan:
            self.hooks.on_plan(taskplan.to_dict(statuses, run.lang, final=final))
        return statuses

    def _final_check(self, tplan, run: Run, ctx: Context, content: str, messages, turn_at, offered: set[str]):
        """(reminder, reasons) for an answer that lacks something the request asked for, or ('', set())."""
        text = self._delivered(run, ctx, content)
        gap = self._figure_gap(ctx, text)
        statuses = taskplan.status(tplan, run.steps, text, offered, figures_ok=not gap, answer=content,
                                   files=ctx.files) if tplan else []
        todo = taskplan.missing(statuses, enforced_only=not taskplan.active(tplan), answered=bool(text.strip()))
        if _made_file(run, ctx):  # « un document avec un graphique »: no chart reminder after a file (see chart_ask)
            todo = [s for s in todo if s["kind"] != "chart"]
        parts, reasons = [], set()
        if todo:
            read = next((i.path for i in tplan if i.kind == "read"), "")
            parts.append(taskplan.nudge(todo, facts.figures_line(gap), read))
            reasons |= {s["kind"] for s in todo}
        if gap and "totals" not in reasons:
            parts.append(
                "Some figures of the results are missing or changed in your answer. Write them exactly as in the "
                f"results: {facts.figures_line(gap)}."
            )
            reasons.add("figures")
        if (
            facts.wrong_language(content, run.lang)
            and not facts.other_language_asked(ctx.request, run.lang)
            and lang_guess(ctx.request) in (None, run.lang)
        ):
            # never toward a language the person's own words contradict: « il me faut une pizza » under a run
            # language left on the interface's English (production, 02/12/2026) was rewritten in English
            parts.append(LANG_NUDGE["en" if run.lang == "en" else "fr"])
            reasons.add("lang")
        if "lang" not in reasons and facts.foreign_script(content, run.lang, ctx.request):
            # « Le mail est prêt : à马丁@exemple.com » (live, followups 28/11/2026): one regeneration in the script
            parts.append(SCRIPT_NUDGE["en" if run.lang == "en" else "fr"])
            reasons.add("script")
        target = facts.translation_target(ctx.request)
        refused_task = refusal.refuses_task(content, ctx.request) or (
            target and refusal.refuses(content, ctx.request) and not refusal.about_web(content))
        if refused_task and not ctx.attached:
            # a refused translation is never translated itself (live 02/12/2026: « I'm sorry, I can't do that » in a
            # French conversation): the model is told the task is its own, in the language asked
            parts = [p for p in parts if p not in LANG_NUDGE.values()]
            reasons.discard("lang")
            parts.append(refusal.task_nudge(ctx.request))
            reasons.add("refusal")
        elif target and "lang" not in reasons and facts.wrong_language(content, target):
            # « Traduis ce mail en anglais »: live model, it read the mail and wrote it back in French
            parts.append(TRANSLATE_NUDGE[target])
            reasons.add("lang")
        return " ".join(parts), reasons

    def _gather_check(self, content: str, ctx: Context, plan, history: list[dict], run: Run, st: dict) -> str:
        """'' | the one reminder | « replace ». Owner report 04/12/2026: an answer that repeats the previous one
        almost word for word (turnchecks.repeat_of), or that asks the user for data the web holds (« Ce que je vous
        demande : dates, épisodes, scores » after a sourced answer, turnchecks.asks_public_data). The words are hints:
        the reminder sends the model back once with the web tools offered, and the model decides; a second
        near-identical answer is replaced by one short question (``_no_repeat``), never sent again."""
        # the loop of the report only: an answer asking the user for data, sent again (never a recipe the user
        # asked to have repeated, a greeting, a definition asked twice: turnchecks.stuck_repeat)
        repeated = turnchecks.stuck_repeat(content, _previous_answer(history), ctx.request)
        if st.get("sent"):
            if repeated:
                run.gather_guard = "replaced"
                return "replace"
            return ""
        needs_web = bool(plan is not None and plan.active and plan.decision.needs_web)
        can_web = ctx.search is not None and "web_search" in self._allowed()
        subject = self._conversation_subject(plan, history, run)
        if repeated:
            st["sent"] = True
            run.gather_guard = "repeat"
            public = can_web and (needs_web or turnchecks.searched_before(history)) and not getattr(run, "privacy", False)
            act = turnchecks.REPEAT_ACT.format(subject=subject or "the subject of the previous turns") if public else ""
            return turnchecks.REPEAT_NUDGE.format(act=act)
        if can_web and not getattr(run, "privacy", False) and turnchecks.asks_public_data(
                content, ctx.request, history, needs_web):  # fmt: skip
            st["sent"] = True
            run.gather_guard = "public_data"
            return turnchecks.PUBLIC_DATA_NUDGE.format(subject=subject or "the subject of the conversation")
        return ""

    @staticmethod
    def _conversation_subject(plan, history, run: Run) -> str:
        """The subject to search: the router's compile_table subject (grounded in the user's words or the previous
        turn's server memo), else the one the server reads in the conversation (turnchecks.conversation_subject)."""
        call = plan.decision.get("compile_table") if plan is not None and plan.active and plan.decision else None
        if call is not None and call.args.get("subject"):
            return str(call.args["subject"])
        return turnchecks.conversation_subject(history, run.lang)

    def _no_repeat(self, ctx: Context, history: list[dict], run: Run) -> str:
        """One short precise question instead of the same answer again, and the chips Bird can do itself."""
        lang = "en" if run.lang == "en" else "fr"
        subject = router.compile_subject(history, lang) or turnchecks.conversation_subject(history, lang)
        about = ((f" about « {subject[:80]} »" if lang == "en" else f" sur « {subject[:80]} »") if subject else "")
        can_web = ctx.search is not None and "web_search" in self._allowed()
        if subject and can_web:
            run.chips = [{"label": "Search the web" if lang == "en" else "Chercher sur le web",
                          "prompt": (f"Search the web for {subject[:80]} and build the table with its sources" if lang == "en"
                                     else f"Cherche sur le web {subject[:80]} et fais le tableau avec ses sources")}]  # fmt: skip
        # web off or secure mode: the question never speaks of searching
        return (turnchecks.NO_REPEAT if can_web else turnchecks.NO_REPEAT_OFFLINE)[lang].format(about=about)

    def _review(self, messages, parsed, content: str, run: Run, rinfo: dict, deadline: float) -> str:
        """One non-streamed direct rewrite of an answer forced out of a cut reasoning, so budget forcing cannot make
        a placeholder the final answer. It adds no turn to the history, and a failed or empty rewrite keeps the
        draft. (The review of a complete draft is the model's self-check: selfcheck.py.)"""
        rinfo["reviewed"] = rinfo["cut_reviewed"] = True
        cut = True
        draft = [{"role": "assistant", "content": parsed["content"], "reasoning_content": parsed["reasoning"]},
                 {"role": "tool", "content": reflex.CUT_REVIEW}]  # fmt: skip
        try:
            out, _ = self._generate(
                render_prompt(self.tok, [*messages, *draft], [], not cut), not cut, deadline, quiet=True
            )
        except EndpointError:
            return content
        run.usage.append({**{k: out.get(k) for k in ("prompt_tokens", "completion_tokens", "cached_tokens", "seconds", "busy_seconds",
                                                    "finish_reason") if k in out}, "kind": "review"})  # fmt: skip
        if out.get("finish_reason") in ("think_budget", "repetition", "length"):
            return content  # never replace a complete draft with another cut or degenerate generation
        text = out.get("text") or ""
        if not cut and "</think>" not in text:
            text = "<think>" + text + "</think>"  # an unfinished review is reasoning, never answer text
        got = parse_output(text)
        if got["tool_calls"] or _TOOL_OPEN in got["content"]:
            return content
        new, changed = reflex.review_kept(content, guard.redact(got["content"]))
        rinfo["review_changed"] = changed
        if changed and self.hooks.on_reset and self.hooks.on_token:
            self._reset("check")
            self.hooks.on_token(brandguard.check(new, *(self._brand or (run.lang, "")))[0])
        return new

    CONTINUE_MAX = 3  # times an answer cut by the length limit is continued before it is delivered as cut

    def _continue_cut(self, messages, offered, parsed, out, run: Run, deadline: float) -> tuple[dict, dict, int]:
        """(parsed, last output, continuations made) for an answer ``max_tokens`` cut: the prompt is rendered again
        with the reasoning closed and the text written so far, and the model goes on from the last word. Stops when
        a generation ends by itself, adds nothing, opens a tool call or loops, or when time runs short."""
        from birds.harness.models import EXTERNAL_KEYS

        text, n = parsed["content"], 0
        page = self._new_code_page()
        if page:
            # parse_step strips the whitespace between two fences (or two JS tokens).
            raw = out.get("text") or ""
            text += raw[len(raw.rstrip()):]
        spec = spec_of(self.llm)
        chat_only = spec is not None and spec.key in EXTERNAL_KEYS
        if chat_only:
            # Appending raw text to a Rendered prompt drops its chat payload. A hosted provider
            # would then receive the whole template, system instructions included, as one user turn.
            tok = self.tok if isinstance(self.tok, ModelTemplate) else ModelTemplate(self.tok, spec)
            note = ("Continue ta réponse au caractère exact où elle a été coupée, sans introduction ni répétition."
                    if run.lang == "fr" else "Continue from the exact cut, without introduction or repetition.")
            if page:
                note += (" Termine le fichier en cours et les fichiers CSS et JavaScript référencés. "
                         "Ne rouvre pas un bloc de code déjà ouvert." if run.lang == "fr" else
                         " Finish the current file and all referenced CSS and JavaScript files. "
                         "Do not reopen an already open code block.")
        else:
            head = render_prompt(self.tok, messages, offered, True)
            think = (parsed["reasoning"] or "").strip()
        while n < self.CONTINUE_MAX and out.get("finish_reason") == "length" and deadline - time.monotonic() > 20:
            try:
                if chat_only:
                    rows = [*messages, {"role": "assistant", "content": text}, {"role": "user", "content": note}]
                    prompt = render_prompt(tok, rows, [], False)
                    if not getattr(prompt, "chat", None):
                        break  # never fall back to the flattened prompt
                else:
                    prompt = head + close_reasoning(self.tok, think) + text
                nxt, stream = self._generate(prompt, not chat_only, deadline, lead=True, cont=True)
            except EndpointError:
                break
            run.usage.append({**{k: nxt.get(k) for k in ("prompt_tokens", "completion_tokens", "cached_tokens", "seconds",
                                                         "busy_seconds", "finish_reason") if k in nxt},
                              "kind": "continue"})  # fmt: skip
            more = (nxt.get("text") or "").split(_TOOL_OPEN, 1)[0]
            if stream is not None:
                stream.finish()
            if not more.strip() or nxt.get("finish_reason") == "repetition" or text.rstrip().endswith(more.strip()):
                break  # nothing new, a loop, or the same words again: what was written stays as it is
            if page and (_TOOL_OPEN in (nxt.get("text") or "") or "<think>" in more):
                break
            if chat_only and page and text.endswith("\n```") and more.startswith("```"):
                # A separate chat reply often drops the newline between an HTML fence and its CSS.
                more = "\n" + more
            if (chat_only and page and text.rstrip().lower().endswith("</html>")
                    and re.match(r"\s*```(?:css|js|javascript)\b", more, re.I)):
                # The provider stopped exactly at </html> and started the next file directly.
                # Preserve a raw page too: parse_files otherwise selects only its fenced sibling.
                from birds.canvas import code

                fences = code.scan(text)
                if not fences and re.match(r"\s*(?:<!doctype html|<html)\b", text, re.I):
                    text = "```html index.html\n" + text
                    more = "\n```\n" + more
                elif fences and not fences[-1]["closed"] and fences[-1]["lang"] == "html":
                    more = "\n```\n" + more
            text, out, n = text + more, nxt, n + 1
        return {**parsed, "content": text}, out, n

    def _claim_generation_retry(self, run: Run, deadline: float) -> bool:
        """A single replay across normal steps and tool continuations, subject to the client's billing policy."""
        if run.retried or not getattr(self.llm, "RETRIES", 1) or deadline - time.monotonic() <= 20:
            return False
        run.retried += 1
        return True

    def _continue_call(self, messages, offered, text: str, out: dict, run: Run, deadline: float) -> tuple[str, dict]:
        """(text, last output) for an output ``max_tokens`` cut inside a tool call (a long document, a deck): the
        model goes on from the last character, unseen (nothing of a call is ever streamed), up to CONTINUE_MAX
        times, until the call is whole. Before: the call was dropped and the file never made."""
        head = render_prompt(self.tok, messages, offered, True)
        think, _, body = text.rpartition("</think>") if "</think>" in text else ("", "", text)
        think = think.replace("<think>", "").strip()
        n = 0
        while n < self.CONTINUE_MAX and out.get("finish_reason") == "length" and deadline - time.monotonic() > 20:
            try:
                nxt, _ = self._generate(head + close_reasoning(self.tok, think) + body, True, deadline,
                                        lead=True, cont=True, quiet=True)  # fmt: skip
            except EndpointError as e:
                if self.hooks.cancel is not None and self.hooks.cancel.is_set():
                    raise Cancelled from None
                # No call has run yet. Preserve the exact prefix and ask only for the missing tail.
                if e.kind == "timeout" and e.status is None and self._claim_generation_retry(run, deadline):
                    continue
                break
            run.usage.append({**{k: nxt.get(k) for k in ("prompt_tokens", "completion_tokens", "cached_tokens", "seconds",
                                                         "busy_seconds", "finish_reason") if k in nxt},
                              "kind": "continue_call"})  # fmt: skip
            more = nxt.get("text") or ""
            if not more.strip() or nxt.get("finish_reason") == "repetition":
                break
            body, out, n = body + more, nxt, n + 1
        return ("<think>" + think + "</think>" if think else "") + body, out

    _live: AnswerStream | None = None  # the stream of the generation in progress
    _brand: tuple[str, str] | None = None  # (lang, request) of the run: the brand guard of the streamed text

    def _reset(self, why: str, detail: dict | None = None) -> None:
        """Withdraw the text streamed so far, saying why when the hook takes a reason (Hooks.on_reset), and what the
        check found when it takes that too (``detail``: the page says what Bird is completing, never a greyed text
        with no word)."""
        fn = self.hooks.on_reset
        if fn is None:
            return
        try:
            ps = [p for p in inspect.signature(fn).parameters.values()
                  if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.VAR_POSITIONAL)]  # fmt: skip
            takes = len(ps) if not any(p.kind == p.VAR_POSITIONAL for p in ps) else 2
        except (TypeError, ValueError):
            takes = 0
        fn(why, detail) if takes >= 2 and detail else fn(why) if takes else fn()

    _think_chars: int | None = None  # this run's reasoning budget (Mode Réflexion), else cfg.think_chars
    _extra_tokens = 0  # output tokens added for the reasoning (reflexion.Level.think_tokens)

    def _window(self) -> int:
        """The model's context in tokens: what the engine serves (probed, or learnt from a refusal: llm.py), else the
        model's profile (Config.context_tokens); 0 when unknown (no check before generating)."""
        for v in (getattr(self.llm, "context_limit", None), getattr(self.cfg, "context_tokens", 0)):
            if isinstance(v, int) and not isinstance(v, bool) and v > 0:
                return v
        return 0

    def _fit_window(self, messages: list[dict], offered: list, thinking: bool, turn_at: int, run: Run) -> str:
        """The step's prompt, made to fit the model's window BEFORE it is sent (Kimi compacts before the call, not on
        the refusal). Estimated from its characters with the endpoint's measured characters per token (llm.py; 3
        until one came back, the client's own figure). When the prompt passes FULL_AT of the window, or leaves less
        than this step's output budget, the older steps' reasoning gives way (``trim_reasoning``) until it is under
        LOW_AT and the budget fits again. Large programs of earlier completed steps come next, even without
        thinking. When the room left for the output is still under half the step's budget, the older steps' results give
        way too, then their programs and results down to a short excerpt (SHRUNK_TIGHT), always both ends, until the
        whole budget fits: an engine that serves
        exactly the window never refuses such a prompt, the client lowers ``max_tokens`` to the room left (llm.py)
        and the output stops at its edge, a call cut or nothing at all (production 17/12/2026: 26 sandbox commands,
        then three empty generations and « La génération s'est interrompue sans réponse exploitable »). The newest
        batch, the person's words and the request are never touched here."""
        prompt = render_prompt(self.tok, messages, offered, thinking)
        window = self._window()
        if not window:
            return prompt
        cpt = getattr(self.llm, "chars_per_token", None)
        cpt = cpt if isinstance(cpt, int | float) and not isinstance(cpt, bool) and cpt > 0 else 3.0
        need = min(self.cfg.max_tokens + (self._extra_tokens or 0), int(RESERVE_AT * window))

        def over(p: str, at: float) -> bool:
            est = len(p) / cpt
            return est > at * window or est + need > window

        if not over(prompt, FULL_AT):
            return prompt
        with compaction.progress(self.hooks.on_status) as mark:
            while thinking and trim_reasoning(messages, turn_at):
                mark()
                run.think_trimmed += 1
                prompt = render_prompt(self.tok, messages, offered, thinking)
                if not over(prompt, LOW_AT):
                    return prompt
            target = min(LOW_AT * window, window - need - 32)
            if _compact_programs(messages, turn_at, len(prompt) - int(target * cpt)):
                mark()
                run.shrunk += 1
                prompt = render_prompt(self.tok, messages, offered, thinking)
            # an older program first (the model can write it again), then an older result, at each tier. Only once the
            # room left for the output is under half the step's budget: above it the client's lower max_tokens still
            # holds a step (Bird S 4B: 2 200 tokens of room for a 1 300-token step, tests/test_reasoning_trim.py), and
            # the results stay whole. Then back to the whole budget, so the next steps do not shrink again at once
            tiers = ((_compact_programs, SHRUNK_TURN), (_shrink_gap, SHRUNK_TURN),
                     (_compact_programs, SHRUNK_TIGHT), (_shrink_gap, SHRUNK_TIGHT))
            for shrink, keep in tiers if len(prompt) / cpt + need // 2 + 64 > window else ():
                if len(prompt) / cpt + need + 64 <= window:
                    break
                gap = len(prompt) - int(target * cpt)
                if shrink is _shrink_gap:
                    freed = _shrink_gap(messages, turn_at, gap, thinking, floor=keep)
                else:
                    freed = _compact_programs(messages, turn_at, gap, keep=keep) > 0
                if freed:
                    mark()
                    run.shrunk += 1
                    prompt = render_prompt(self.tok, messages, offered, thinking)
        return prompt

    def _agent_reasoning(self) -> bool:
        """Canvas handoffs run their own loop but retain the originating model's autonomy."""
        cfg = self.cfg
        return (cfg.work is not None or agentfirst.enabled(cfg)
                or (getattr(cfg, "canvas_sink", None) is not None and (cfg.agent_first or cfg.free_code)))

    def _generate(
        self, prompt: str, thinking: bool, deadline: float, *, quiet: bool = False, lead: bool = False,
        cont: bool = False, recovering: bool = False,
    ) -> tuple[dict, AnswerStream | None]:  # fmt: skip
        """One generation. ``quiet``: nothing is streamed (the review of a draft); ``lead``: the prompt already
        closed the reasoning (budget forcing), the output is answer text from its first character; ``cont``: the
        prompt ends inside the answer (a cut answer continued), the output goes on from its last word."""
        hooks = self.hooks
        budget = self._think_chars or self.cfg.think_chars
        # Agent, project and canvas steps share the real generation, window and deadline limits.
        # A character count is not a stop signal. The endpoint's loop detector stays enabled.
        managed = self._agent_reasoning()
        can_cut = thinking and not lead and not managed and accepts(self.llm.generate, "think_limit")
        max_tokens = self.cfg.max_tokens + (self._extra_tokens if thinking and not lead else 0)
        # the measured arms of the 35B's code turns (birds/harness/codearms.py; none on by default, never the 4B)
        arms = codearms.active() if codearms.code_turn(self.cfg, self.llm) else frozenset()
        if can_cut and "nocut" in arms:
            # no budget cut: the window (the room the prompt and the page leave) and the time budget bound it
            room = codearms.think_room(self.llm, prompt, self.cfg.max_tokens)
            budget = budget if room == 0 else room
            can_cut = room is not None
            max_tokens = max(max_tokens, self.cfg.max_tokens + codearms.NOCUT_THINK_TOKENS)
        limit = {"think_limit": budget} if can_cut else {}
        if managed and thinking and not lead and getattr(self.llm, "AGENT_OUTPUT", None):
            limit["agent_output"] = True
        if (recovering or (cont and self._new_code_page())) and getattr(self.llm, "AGENT_OUTPUT", None):
            limit["resume_output"] = True
        self._live = None
        if not self._llm_kwargs:
            return self.llm.generate(prompt, max_tokens, STOP, **limit), None
        pending = getattr(hooks, "on_step_pending", None)
        stream = AnswerStream(hooks.on_token, thinking and not lead, self._brand, hooks.on_think, pending,
                              {t["function"]["name"] for t in self.tools} if pending else frozenset()) \
            if hooks.on_token and not quiet else None  # fmt: skip
        if stream is not None and cont:
            stream.state = "text"  # the middle of an answer: its leading space is text, never trimmed
        self._live = stream  # what was shown so far survives an endpoint timeout mid-stream (Run.partial)
        # the model's own sampling for this mode (birds/harness/models.py; {} for Bird S 4B: its client's, unchanged)
        # « sampling » arm: the code is written with the mode's own sampling, also once the harness closed the
        # reasoning (``lead``), no presence penalty, min_p 0 and repetition_penalty 1.0 said explicitly
        own = sampling_of(self.llm, thinking if "sampling" in arms else thinking and not lead,
                          getattr(self.cfg, "sampling_task", "") or "")
        extra = {**(codearms.sampling(own) if "sampling" in arms else own),
                 **({"cache_salt": self.cfg.cache_salt} if self.cfg.cache_salt else {})}  # fmt: skip
        if managed and not thinking and self.cfg.work is not None:
            # a work-loop step asked without reasoning really gets none, also where the provider ignores the template's
            # switch (models.ModelSpec.reasoning_off): there an unbounded reasoning filled the whole output budget.
            # Only the loop's steps: a chat answer keeps the provider's own behaviour (measured for the loop only)
            extra.update(reasoning_off_of(self.llm))
        out = self.llm.generate(
            prompt,
            max_tokens,
            STOP,
            on_token=stream.feed if stream else None,
            on_status=hooks.on_status,
            deadline=deadline,
            **({"extra": extra} if extra else {}),
            **({"cancel": hooks.cancel} if hooks.cancel is not None and accepts(self.llm.generate, "cancel") else {}),
            **limit,
        )
        return out, stream

    def reflexion_early(self, req: str, lang: str) -> None:
        """Mode Réflexion « Auto » started ahead of ``run``, next to a router call made before it (the canvas's
        ``router_create``): the level and the router's call are asked at the same time again, so the first token
        never waits for one after the other. ``run`` takes the thread over when the message and language match."""
        cfg = self.cfg
        box: dict = {}
        t = threading.Thread(
            target=lambda: box.update(c=reflex.decide(self.llm, self.tok, req, lang=lang, cache_salt=cfg.cache_salt,
                                                      levels=getattr(cfg, "reflexion_levels", None))),
            daemon=True,
        )  # fmt: skip
        t.start()
        self._reflex_early = ((req, lang), t, box)

    def run(self, user: str = "", **kw) -> Run:
        """Run one user request (``_run``). The step budget an agent-first turn raises (agentfirst.AGENT_STEPS) is
        put back in a ``finally``: an exception, a pause or a canvas hand-off never leaves the shared config raised
        for the next turn (a canvas run, an API call on the same backend)."""
        steps = self.cfg.max_steps
        try:
            return self._run(user, **kw)
        finally:
            self.cfg.max_steps = steps
            self._af_steps = None

    def _run(
        self,
        user: str = "",
        *,
        history: list[dict] | None = None,
        system: str | None = None,
        thinking: bool = False,
        lang: str | None = None,
        resume: dict | None = None,
        decision: bool | None = None,
        request_text: str | None = None,
        attached: bool = False,
        tz: str | None = None,
        reflexion: str | None = None,
    ) -> Run:
        """Run one user request, or continue one that stopped on a pending confirmation.

        When the ``confirm`` callback returns ``PAUSE``, the run ends with ``stop_reason == "confirm"``,
        ``run.pending`` (the action) and ``run.state``. Calling ``run(resume=state, decision=True|False)`` later,
        possibly in another process, performs or refuses that action and carries on: nothing is generated twice.
        The caller is responsible for the integrity of ``state`` between the two calls (the web app signs it).
        ``request_text`` is the user's own words when ``user`` also carries attachment text (used to choose the
        tools); ``attached`` says the request comes with a document or an image.
        ``reflexion`` (Mode Réflexion, ``reflexion.py``): a level key, or « auto » for the model to choose; it sets
        ``thinking``, the reasoning budget, the self-check rounds and the review. None keeps ``thinking`` as given.
        """
        cfg, t0, hooks = self.cfg, time.monotonic(), self.hooks
        deadline = t0 + cfg.timeout_s
        self._think_chars, self._extra_tokens = None, 0
        choice: reflex.Choice | None = None
        plan = None  # the router's plan of this turn (a resumed run has none: its checks read no decision)
        # « l'agent a la main » (agentfirst.py, Bird 35B): one agent loop, no rule routing before the model
        af = resume is None and agentfirst.enabled(cfg)
        # A faithful file conversion has no authoring step. Reuse the normal file_job
        # prefill, confirmation and download path only for one matching input.
        instruction = user if request_text is None else request_text
        export = False
        if af and (job := intents.deck_conversion(instruction)):
            probe = Context(config=cfg, http=self.http, search=self.search, attached=attached)
            self._job_names = self._job_files(probe)
            if self._job_tiers and "file_job" in self._allowed():
                hit = intents.file_job(instruction, files=self._job_tiers[0])
                if hit and hit.args == {"job": job}:
                    af, export = False, True
        af_hinted: list[str] = []
        brief_opening = False
        edit_focus = False
        review_focus = ""
        picture_task = ""
        af_rounds, af_empty = 0, False
        self._meta = []
        if resume is not None:
            st = copy.deepcopy(resume)
            thinking = bool(st["thinking"])
            if st.get("reflexion") in reflex.LEVELS:
                choice = reflex.Choice(str(st["reflexion"]), "resume")
            run = Run(lang=st["lang"], flagged=bool(st["flagged"]), reasoning=st.get("reasoning", ""))
            run.steps = [Step(**s) for s in st["steps"]]
            run.usage = list(st["usage"])
            ctx = Context(
                config=cfg,
                http=self.http,
                search=self.search,
                sources=list(st["sources"]),
                drafts=list(st["drafts"]),
                files=list(st["files"]),
                generated_pictures=list(st.get("generated_pictures", ())),
                bytes_fetched=int(st["bytes_fetched"]),
                lang=st["lang"],
                request=str(st.get("request", "")),
                message=str(st.get("message", "")),
                attached=bool(st.get("attached", False)),
                found=[str(u) for u in st.get("found", [])],
                used=[str(u) for u in st.get("used", [])],
                fetched=[[str(k), str(v)] for k, v in st.get("fetched", []) if k in ("web", "file")],
                charts=[c for c in st.get("charts", []) if isinstance(c, dict)],
                images=[i for i in st.get("images", []) if isinstance(i, dict)],
                widgets=[w for w in st.get("widgets", []) if isinstance(w, dict)],
            )
            messages, seen, queue = st["messages"], set(st["seen"]), list(st["queue"])
            budget, side_effects, bad_streak = st["budget"], st["side_effects"], st["bad_streak"]
            nudged = bool(st.get("nudged", False))
            promise_nudged = True  # a resumed run never re-nudges
            chose_code = False  # the router's choice of this turn was made before the pause
            follow_ctx = None
            stuck_searched = True  # a resumed run: no new search of its own
            correcting, before_calls, correction_nudged = False, set(), True  # a resumed run is no new correction
            ladder, ladder_tags, gather_state = persist.Ladder(), [], {"sent": True}  # no new retry after a resume
            make_retried = True
            refusal_nudged, spare = True, 0
            blind_nudged = True
            inline_nudged = True
            run_nudged = True
            chartable = False
            file_nudged = bool(st.get("file_nudged", False))
            withdrawn = set(st.get("withdrawn", []))
            reps = repeats.Ladder(repeats.enabled(cfg), st.get("repeats"))
            routed = set(st.get("routed", []))
            gen, ok, content = st["gen"], st["ok"], st.get("content", "")
            forced = "confirmed" if decision is True else "denied_unconfirmed"
            auto_calls = 0
            tplan = [taskplan.Item(**i) for i in st.get("plan", []) if isinstance(i, dict)]
            checked, earlier = bool(st.get("checked", True)), None
            run.notes = [str(n) for n in st.get("notes", [])]
            memory = {str(k): str(v) for k, v in (st.get("memory") or {}).items()}
            turn_at = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=0)
            self._base = self._base_text(messages, turn_at)
            self._brand = (run.lang, ctx.request, label_of(self.llm))  # the brand guard of what this run streams
            if st.get("af"):  # an agent-first turn (agentfirst.py) paused on a confirmation: its own tools come back
                af = True
                picture_task = st.get("picture_task", "")
                self._deferred_all = [str(n) for n in st.get("deferred_all") or []]
                ctx.agent_first, ctx.deferred = True, set(st.get("deferred") or [])
                ctx.todos = [t for t in st.get("todos") or [] if isinstance(t, dict)]
                ctx.office = agentfirst.office_on(ctx, cfg)
                ctx._slide_renders = int(st.get("slide_renders", 0))
                self._meta = agentfirst.schemas([t for t in self.tools if t["function"]["name"] in
                                                 set(st.get("deferred_all") or [])],
                                                bool(getattr(self, "_canvas_ok", False)),
                                                ctx.office, deck=agentfirst.deck_on(ctx, cfg),
                                                docs=agentfirst.docs_on(ctx, cfg),
                                                compact_office=cfg.compact_office)  # fmt: skip
                ctx.office_reports = [e for e in st.get("af_office") or [] if isinstance(e, dict)]
                af_hinted, af_rounds = [str(x) for x in st.get("af_hinted") or []], int(st.get("af_rounds") or 0)
                # the agent's step budget comes back with it (a long turn paused on a confirmation must not end
                # with no answer on the profile's short budget); put back by ``run``'s finally
                cfg.max_steps = max(int(cfg.max_steps), agentfirst.AGENT_STEPS)
                agentfirst.facts_restore(ctx, st.get("af_facts"))
                self._af_tz = tz
                ctx.drawer_of = lambda: self._drawer(cfg)
        elif af:
            # ---- « l'agent a la main » (birds/harness/agentfirst.py): one agent loop, the model decides. No router
            # call, no prefilled module, no tool withdrawn by a word of the request; the parsers give one hint line
            run = Run(lang=lang or detect_lang(user))
            req = user if request_text is None else request_text
            ctx = Context(config=cfg, http=self.http, search=self.search, lang=run.lang, request=req, message=user,
                          attached=attached)  # fmt: skip
            ctx.home = getattr(self, "_home", None)
            ctx.search_scope = getattr(self, "_search_scope", None)
            ctx.recall = getattr(self, "_recall", None)
            ctx.knowledge = getattr(self, "_knowledge", None)
            ctx.connectors = list(getattr(self, "_connectors", None) or [])
            if ctx.knowledge is not None and "search_knowledge" in self._allowed() and not any(
                    t["function"]["name"] == "search_knowledge" for t in self.tools):  # fmt: skip
                self.tools.append(next(t for t in PRODUCT_TOOLS if t["function"]["name"] == "search_knowledge"))
            ctx.active_draft = getattr(self, "_active_draft", None)
            ctx.user_name = str(getattr(self, "_user_name", "") or "")
            # a draft shown: the model says whether its draft_email is that draft's next version (``revise``,
            # agentfirst.adapt); no word of the request decides it, and no reminder pushes a draft on every message
            ctx.draft_edit, ctx.draft_said_by = False, "model"
            # what the previous answer showed, as the app sends it back: data about the conversation, not routing.
            # edit_chart, draw_scene and make_diagram change it when the model calls them (chartedit.py, draw.py,
            # diagram.py); the model reads it in the turn's context line and in list_environment
            if history and not attached:
                from birds.harness import diagram as _diagram
                from birds.harness import draw as _draw

                ctx.prev_chart = chartedit.previous_chart(history) if "edit_chart" in self._allowed() else None
                ctx.prev_drawing = _draw.previous_drawing(history) if "draw_scene" in self._allowed() else None
                ctx.prev_diagram = _diagram.previous_diagram(history) if "make_diagram" in self._allowed() else None
            # the composer's model (drawings, diagrams, the pick of a démarche or a recipe), resolved only if one of
            # those tools runs
            ctx.drawer_of = lambda: self._drawer(cfg)
            self._af_tz = tz
            self._job_names = self._job_files(ctx)
            self._brand = (run.lang, ctx.request, label_of(self.llm))
            ctx.agent_first = True
            lg = "en" if run.lang == "en" else "fr"
            messages = [{k: v for k, v in m.items() if k not in ("chart", "drawing", "diagram")}
                        if "chart" in m or "drawing" in m or "diagram" in m else m for m in history or []]  # fmt: skip
            base_system = (messages[0]["content"] if messages and messages[0]["role"] == "system"
                           else system or DEFAULT_SYSTEM[run.lang])  # fmt: skip
            if messages and messages[0]["role"] == "system":
                messages = messages[1:]
            deck_native = agentfirst.deck_on(ctx, cfg)
            docs_native = agentfirst.docs_on(ctx, cfg)
            method = agentfirst.method(lg, deck=deck_native, docs=docs_native, compact_office=cfg.compact_office)
            messages.insert(0, {"role": "system", "content": f"{base_system}\n\n{method}"})
            messages.append({"role": "user", "content": guard.defang(user)})
            seen, queue = set(), []
            budget, side_effects, bad_streak, content = cfg.max_context_chars, 0, 0, ""
            # a safety budget, the model decides (put back at the end: a canvas run of the same request keeps its own)
            self._af_steps, cfg.max_steps = cfg.max_steps, max(int(cfg.max_steps), agentfirst.AGENT_STEPS)
            # guards kept as hard rules: a rejected answer is never replayed (correction.py), a person's private
            # contact details are never looked up (person.py)
            correcting = bool(history) and correction.correction_turn(req, history)
            before_calls = correction.previous_calls(history) if correcting else set()
            correction_nudged = False
            routed: set[str] = set()
            from birds.harness import person as _person

            prev = followup.previous(history) if history else None
            if _person.private_ask(req, bool(prev and prev.get("tool") == "lookup_entity")):
                run.privacy = True
                routed |= {"lookup_entity", "web_search", "read_page", "find_places", "find_company"}
                messages[-1]["content"] += _person.PRIVACY_NOTE[lg]
            # the catalogue: everything the deployment offers; past DEFER_CHARS, the core tools are shown and the
            # rest are loaded by search_tools (deferred tools, never refused: a direct call loads its tool)
            _shown, deferred = agentfirst.split([t for t in self.tools if t["function"]["name"] not in routed],
                                                deck=deck_native, docs=docs_native)  # fmt: skip
            if cfg.compact_office:
                deferred = []  # This restricted catalogue has no search_tools discovery step.
            # Only the HTTP caller authorizes photo transfer. A tool argument,
            # prior conversation or OCR result cannot opt a user into editing.
            from birds.harness import imagegen as image_service

            who = image_service.caller()
            editing = bool(who and who.edit_requested and "generate_image" in self._allowed() - routed)
            picture_task = agentfirst.illustration_route(req) if (docs_native or deck_native) and not editing else ""
            asked_files = agentfirst.file_asked(req) if (docs_native or deck_native) and not editing else set()
            if picture_task == "" and deck_native and "slides" in asked_files:
                picture_task = "illustrated"  # a new presentation is illustrated (owner, 17/12/2026)
            if ((asked_files & {"slides", "document"} or picture_task in ("new", "pictures", "illustrated"))
                    and not agentfirst.DRAWING.search(req)):
                # never Bird's drawing tool in place of a picture in a file (owner, 17/12/2026: « ça dit
                # generate_image mais ça utilise l'outil dessin ») — only when the person asks for a drawing
                routed.add("draw_scene")
                deferred = [t for t in deferred if t["function"]["name"] != "draw_scene"]
            if picture_task == "new" and not agentfirst.office_made(req):
                # pictures asked for a file of the person's (« trois photos pour ma présentation »): BirdImage is shown
                # and nothing forces an Office file or a single picture; the model decides how many it makes
                picture_task = "pictures" if ("generate_image" in self._allowed() - routed
                                              and not (who and who.closed)) else ""  # fmt: skip
            if picture_task == "new" and agentfirst.several_pictures(req):
                # « une présentation sur Monaco, génère des images pour chaque diapo »: several pictures, not ONCE
                picture_task = "illustrated"
            if picture_task == "new" and ("generate_image" not in self._allowed() - routed or (who and who.closed)):
                picture_task = "unavailable"
                routed.add("generate_image")
            elif picture_task == "reuse":
                routed.add("generate_image")
            can_generate = "generate_image" in self._allowed() - routed and not (who and who.closed)
            if editing or picture_task in ("new", "pictures") or (picture_task == "illustrated" and can_generate):
                deferred = [t for t in deferred if t["function"]["name"] != "generate_image"]
            if picture_task == "illustrated":
                messages[-1]["content"] += (
                    "\n(Pictures for this file: the person's own pictures first; a credited free photo (lookup_entity "
                    "article=true, or images) for a real place, person, landmark or artwork; "
                    + (f"{image_service.IMAGE_BRAND} (generate_image, one call per picture, {ILLUSTRATED_MAX} at most) "
                       "for anything else; " if can_generate else
                       f"{image_service.IMAGE_BRAND} is not available for this account: free credited photos only; ")
                    + ("draw_scene only for the drawings the person asked for. " if agentfirst.DRAWING.search(req)
                       else "never draw_scene for a picture. ")
                    + "Place each picture by its exact filename. Deliver the file in this turn.)")
            if picture_task == "unavailable":
                messages[-1]["content"] += (
                    "\n(BirdImage is unavailable for this request. Explain the missing illustration. "
                    "Make the requested Office file without it. Never claim a generated picture or substitute a web photo.)")
            elif picture_task in ("new", "reuse"):
                first = ("First call generate_image ONCE. Wait for its result before writing the document. "
                         "If the service cannot deliver a picture, report this and never retry generation. "
                         if picture_task == "new" else
                         "Reuse an existing picture only if requested. Do not generate or search for a replacement. ")
                messages[-1]["content"] += (
                    f"\n({image_service.IMAGE_BRAND}: " + first + "For the latest Bird picture use the literal 'generated' in "
                    "d.cover(image='generated') or the picture method. For a specific image use the exact filename. "
                    "Finish and deliver the requested Office file in this turn.)")
            ctx.deferred = {t["function"]["name"] for t in deferred}
            self._deferred_all = sorted(ctx.deferred)
            ctx.todos = []
            # the conversation holds a Word, PowerPoint or Excel file: its editing tools are offered (officetools.py)
            ctx.office = agentfirst.office_on(ctx, cfg)
            if not editing and picture_task in ("", "illustrated") and not self.extras:
                review_focus = agentfirst.review_focus(ctx)
            edit_focus = (editing and not ctx.active_draft and not ctx.knowledge
                          and not ctx.connectors and not ctx.office and not self.extras)
            if editing and not who.references:
                messages[-1]["content"] += (
                    "\n(Bird : modifie la version sélectionnée avec generate_image, edit='change'.)"
                    if lg == "fr" else "\n(Bird: edit the selected version with generate_image, edit='change'.)")
            self._meta = agentfirst.schemas(deferred, bool(getattr(self, "_canvas_ok", False)), ctx.office,
                                            deck=deck_native, docs=docs_native, compact_office=cfg.compact_office)
            # The web chat attaches its built-in notebook even when empty. It is not a custom integration.
            # Keep all instructions, tools and context available if the user steers this first turn.
            brief_opening = (not attached and not history and not ctx.active_draft and not ctx.knowledge
                             and not ctx.connectors and not ctx.office
                             and all(name == "notes" and tool.origin == "notes" for name, tool in self.extras.items())
                             and turnchecks.small_talk(req) and turnchecks.small_talk(user))
            hint_line, af_hinted = agentfirst.hint(req, attached, run.lang, self._allowed() - routed,
                                                   office=bool(ctx.office), deck=deck_native, docs=docs_native)
            if hint_line:
                messages[-1]["content"] += hint_line
            # Only a fresh Office request can reuse the public article's credited photograph.
            # Attachments, prior versions and explicit image requests keep their chosen sources.
            # (an illustrated file keeps this path: its free pictures come from the public article first)
            if not (picture_task not in ("", "illustrated") or editing or review_focus or run.privacy or attached
                    or ctx.office):
                ctx.office_subject = next((name for name in af_hinted if name in ("make_deck", "make_word")), "")
                if (ctx.office_subject and ctx.search is not None
                        and {"web_search", "lookup_entity"} <= self._allowed()
                        and agentfirst.public_research_allowed(req)):
                    messages[-1]["content"] += (
                        "\n(For a public subject use lookup_entity(article=true) for evidence and a credited picture. "
                        "Respect the user's source constraints. Cite source numbers in source=.)")
                if ctx.office_subject == "make_word":
                    from birds.harness import docrender

                    if docrender.pages_asked(req) == 1:
                        messages[-1]["content"] += (
                            "\n(One page including references. Use make_word, kind='memo', no front matter. "
                            "Address the precise question first, 120-180 words, d.lead and a short d.timeline. "
                            "Do not repeat the same fact in the text, a table and a callout.)")
            if deck_native and not editing and not review_focus:
                from birds.harness import deckrender

                messages[-1]["content"] += deckrender.draft_hint(req)
            if hooks.on_picture_search and not run.privacy:
                messages[-1]["content"] += (
                    "\n(Bird : web_search recherche aussi des photos avec leurs crédits. Vérifie son résultat.)"
                    if lg == "fr" else
                    "\n(Bird: web_search also searches for credited photos. Check its result.)")
            messages[-1]["content"] += agentfirst.context_note(ctx, run.lang)
            af_rounds = 0
            # Bird's computer is never withdrawn by the words of the request (turnchecks.native_first): the owner's
            # rule « l'ordinateur de Bird seulement pour ce qu'aucun autre outil ne fait » is in the catalogue
            # itself (agentfirst.adapt: run_python names calculate, make_chart, make_* first), the model decides
            chose_code = True
            follow_ctx, stuck_searched = prev, True  # no web search made by the harness on its own
            nudged, withdrawn, file_nudged = False, set(routed), False
            reps = repeats.Ladder(repeats.enabled(cfg))
            refusal_nudged = blind_nudged = run_nudged = inline_nudged = False
            ladder, ladder_tags, gather_state = persist.Ladder(), [], {}
            spare, promise_nudged, make_retried = 0, False, False
            gen, ok, forced, auto_calls = 0, 0, None, 0
            chartable = False
            prefill, found = None, []
            plan = router.Plan(None)
            turn_at, checked, earlier, memory = len(messages) - 1, True, None, {}
            tplan = []  # the model keeps its own plan (todo_write)
            self._base = self._base_text(messages, turn_at)
            if reflexion == "auto":
                if not attached and turnchecks.small_talk(req, history):
                    choice = reflex.Choice(reflex.auto_within("colibri", getattr(cfg, "reflexion_levels", None)),
                                           "hint", 0.0, None, "small_talk")  # fmt: skip
                elif review_focus and agentfirst.simple_review(req):
                    level = reflex.auto_within(reflex.AUTO_FLOOR, getattr(cfg, "reflexion_levels", None))
                    choice = reflex.Choice(level, "local", 0.0, None, "office_review")
                else:
                    early, self._reflex_early = getattr(self, "_reflex_early", None), None
                    if early is not None and early[0] == (req, run.lang):
                        _, picker, box = early
                        picker.join(timeout=reflex.BUDGET_S * 1.5 + 0.5)
                        choice = box.get("c")
                    else:
                        choice = reflex.decide(self.llm, self.tok, req, lang=run.lang, cache_salt=cfg.cache_salt,
                                               levels=getattr(cfg, "reflexion_levels", None))  # fmt: skip
                    choice = choice or reflex.Choice(reflex.auto_within(reflex.hint_level(req),
                                                                        getattr(cfg, "reflexion_levels", None)),
                                                     "hint", reflex.BUDGET_S, None, "join_timeout")  # fmt: skip
                    if choice.usage:
                        run.usage.append({**choice.usage, "kind": "reflexion"})
                    if (choice.source in ("model", "hint")
                            and reflex.KEYS.index(choice.level) < reflex.KEYS.index(reflex.AUTO_FLOOR)):  # fmt: skip
                        lifted = reflex.auto_within(reflex.AUTO_FLOOR, getattr(cfg, "reflexion_levels", None))
                        if lifted != choice.level:
                            choice = reflex.Choice(lifted, choice.source, choice.seconds, choice.usage,
                                                   f"floor:{choice.level}")  # fmt: skip
            elif reflexion in reflex.LEVELS:
                choice = reflex.Choice(reflexion, "user")
        else:
            run = Run(lang=lang or detect_lang(user))
            ctx = Context(
                config=cfg,
                http=self.http,
                search=self.search,
                lang=run.lang,
                request=user if request_text is None else request_text,
                message=user,
                attached=attached,
            )
            # a model that reads pictures gets the ones a tool adds (look_at_site's screenshot: Context.seen)
            ctx.vision = bool(getattr(getattr(self.tok, "model", None), "vision", False)) and hasattr(self.tok, "with_images") \
                and not getattr(self.tok, "fallen_back", False)  # fmt: skip
            ctx.home = getattr(self, "_home", None)  # the morning brief's place, from the browser (tools/opendata/brief.py)
            ctx.search_scope = getattr(self, "_search_scope", None)  # « + Outils » › Recherche (tools/scope.py)
            ctx.recall = getattr(self, "_recall", None)  # the person's own recall (birds/web/workspace/recall.py)
            ctx.knowledge = getattr(self, "_knowledge", None)  # the turn's knowledge bases (tools/knowledge.Library)
            # the person's MCP connectors as connect_mcp may see them: label, host, auth kind (tools/connectors.py)
            ctx.connectors = list(getattr(self, "_connectors", None) or [])
            if ctx.knowledge is not None and "search_knowledge" in self._allowed() and not any(
                    t["function"]["name"] == "search_knowledge" for t in self.tools):  # fmt: skip
                # bound after the agent was made (backends): its schema joins this turn's tools, at the end, so the
                # block of an ordinary turn stays byte for byte the trained one
                self.tools.append(next(t for t in PRODUCT_TOOLS if t["function"]["name"] == "search_knowledge"))
            # the email draft still shown (history.active_draft) and the person's first name (« Votre ton »), set by
            # the web app: draft_email makes the draft's next version and signs it (tools/actions.py)
            ctx.active_draft = getattr(self, "_active_draft", None)
            ctx.user_name = str(getattr(self, "_user_name", "") or "")
            self._job_names = self._job_files(ctx)  # file_job is offered only with a file at hand (_allowed)
            self._brand = (run.lang, ctx.request, label_of(self.llm))  # the brand guard of what this run streams
            # the structured chart the app sends back with a message (followup.previous_chart) is data for the
            # harness, never shown to the model as is
            messages = [{k: v for k, v in m.items() if k not in ("chart", "drawing", "diagram")}
                        if "chart" in m or "drawing" in m or "diagram" in m else m for m in history or []]  # fmt: skip
            if not messages or messages[0]["role"] != "system":
                messages.insert(0, {"role": "system", "content": system or DEFAULT_SYSTEM[run.lang]})
            messages.append({"role": "user", "content": guard.defang(user)})
            seen, queue = set(), []
            budget, side_effects, bad_streak, content = cfg.max_context_chars, 0, 0, ""
            words = req = user if request_text is None else request_text
            # the user rejects the previous answer (« pas du tout, c'est … », « non »: birds/harness/correction.py,
            # review 04/12/2026): its calls are never replayed and its answer never delivered again
            correcting = bool(history) and correction.correction_turn(req, history)
            before_calls = correction.previous_calls(history) if correcting else set()
            correction_nudged = False
            routed = route(words, attached) if cfg.route_tools else (route(words) & {"make_chart"})
            # widget tools (find_places, find_company, convert_currency) are offered only when the user's own words
            # ask for them: an ordinary turn keeps the trained tool block byte for byte (see intents.py)
            found = intents.detect(req, attached, run.lang) if getattr(cfg, "widgets", True) else []
            # --- open data (birds/harness/opendata_intents.py): holidays, entity cards, statistics, tenders...
            from birds.harness import opendata_intents

            found = opendata_intents.merge(found, req, attached, run.lang) if getattr(cfg, "widgets", True) else found
            if getattr(self, "_recall", None) is not None and not attached and not any(i.args for i in found):
                # the personal recall's words: a hint and the fallback when the router is off (recall_intents.py)
                from birds.harness import intents as _intents
                from birds.harness import recall_intents

                if (rc := recall_intents.detect(req, run.lang)) is not None:
                    found = [_intents.Intent(rc.tool, dict(rc.args)), *found]
            if self._job_names and not any(i.args for i in found):
                # « convertis ce PDF en JPG » with a file at hand and Bird Runner configured: a vetted job
                # (filejobs.py). A hint for the router and the fallback when it is off; a job the files at hand
                # cannot feed is not hinted (intents.file_job)
                tiers = getattr(self, "_job_tiers", None) or [self._job_names]
                if (fj := intents.file_job_hint(req, run.lang, tiers)) is not None:
                    found = [fj, *(i for i in found if i.tool != "file_job")]
            elif (
                not self._job_names and not attached and "file_job" in self.cfg.allowed_tools
                and getattr(cfg, "canvas_sink", None) is None
                and not any(isinstance(m.get(k), dict) for m in (history or [])[-1:] for k in ("chart", "drawing", "diagram"))
                and intents.file_job_without_file(req, run.lang)
                and self._runner_ready()
            ):  # fmt: skip
                # « convertis en png » with no file anywhere: the model asks for the file instead of refusing
                messages[-1]["content"] += intents.FILE_JOB_NO_FILE["en" if run.lang == "en" else "fr"]
            # --- end open data
            # « et à Lyon ? », « et en livres ? »: a short follow-up re-asks the previous turn's rich result, read from
            # the memo the server wrote after it (never from the model's text, see followup.py)
            prev = followup.previous(history) if history and getattr(cfg, "widgets", True) and not attached else None
            again = None if any(i.args for i in found) else followup.resolve(req, prev, run.lang)
            follow_ctx = prev
            stuck_searched = False
            clock_words = req
            if again is not None and again.tool == "clock":
                clock_words = again.args["text"]
            elif again is not None:
                found = [again]
            # ---- model router (birds/harness/router.py) -------------------------------------------------------
            # Bird decides the modules in one short call; the parsers above become its hints, its fallback (router
            # off, too slow, unusable answer: plan.active is False and nothing below changes) and a veto.
            # ---- Mode Réflexion « Auto » (reflexion.py): the model chooses its level in one short call, at the same
            # time as the router's (no extra wall time); a chosen level needs no call
            box: dict = {}
            picker = None
            if (reflexion == "auto" and not attached and not getattr(self, "_open_artifact", None)
                    and turnchecks.small_talk(req, history)):  # fmt: skip
                # « Bonjour », « merci ! »: the router is skipped (router.plan_turn) and the level is known (Colibri):
                # no call, no wait of up to 4.25 s before the first token (audit of the chat systems, P1)
                choice = reflex.Choice(reflex.auto_within("colibri", getattr(cfg, "reflexion_levels", None)), "hint",
                                       0.0, None, "small_talk")  # fmt: skip
            elif reflexion == "auto":
                early, self._reflex_early = getattr(self, "_reflex_early", None), None
                if early is not None and early[0] == (req, run.lang):
                    _, picker, box = early  # started next to the canvas's router call (reflexion_early)
                else:
                    picker = threading.Thread(
                        target=lambda: box.update(c=reflex.decide(self.llm, self.tok, req, lang=run.lang,
                                                              cache_salt=cfg.cache_salt,
                                                              levels=getattr(cfg, "reflexion_levels", None))),
                        daemon=True,
                    )  # fmt: skip
                    picker.start()
            elif reflexion in reflex.LEVELS:
                choice = reflex.Choice(reflexion, "user")
            plan = router.Plan() if export else router.plan_turn(
                self, req, history, attached=attached, lang=run.lang, deadline=deadline)
            if picker is not None:
                picker.join(timeout=reflex.BUDGET_S * 1.5 + 0.5)
                choice = box.get("c") or reflex.Choice(
                    reflex.auto_within(reflex.hint_level(req), getattr(cfg, "reflexion_levels", None)), "hint",
                    reflex.BUDGET_S, None, "join_timeout")  # fmt: skip
                if choice.usage:
                    run.usage.append({**choice.usage, "kind": "reflexion"})
            if (reflexion == "auto" and choice is not None and choice.source in ("model", "hint")
                    and choice.why != "small_talk"
                    and reflex.KEYS.index(choice.level) < reflex.KEYS.index(reflex.AUTO_FLOOR)):
                # a real request is never answered without reasoning nor self-check: Colibri is small talk's level
                lifted = reflex.auto_within(reflex.AUTO_FLOOR, getattr(cfg, "reflexion_levels", None))
                if lifted != choice.level:
                    choice = reflex.Choice(lifted, choice.source, choice.seconds, choice.usage, f"floor:{choice.level}")
            floor = getattr(cfg, "reflexion_floor", None)
            if (reflexion == "auto" and choice is not None and floor in reflex.LEVELS
                    and reflex.KEYS.index(choice.level) < reflex.KEYS.index(floor)):
                # a canvas edit that needs several steps (pictures to search, files to touch: canvas_web.
                # reasoning_floor): Bird's « Auto » choice never goes below this level; a bird the person chose stays
                floor = reflex.auto_within(floor, getattr(cfg, "reflexion_levels", None))
                choice = reflex.Choice(floor, "canvas", choice.seconds, choice.usage, f"floor:{choice.level}")
            if plan.decision is not None:
                run.router = router.log_meta(plan.decision)
                if plan.decision.meta.get("usage"):
                    run.usage.append({**plan.decision.meta["usage"], "kind": "router"})
            # ---- a clarifying question (birds/harness/clarify.py): the model said ONE thing the work needs is
            # missing; the harness checked it. Bird asks instead of guessing: no generation, the question is the
            # answer and the card under it carries the options (the reply is read with this request next turn)
            asked = plan.ask() if getattr(cfg, "widgets", True) and not attached else None
            if asked is not None:
                return self._ask_user(run, ctx, messages, asked, t0)
            found, clock_words = plan.found(found), plan.clock_words(clock_words)
            routed = plan.routed(routed)
            chose_console = plan.active and plan.decision.get("console") is not None  # the router's own choice
            # the router chose to run code (catalog « run_code »): the computer stays on this turn even where a
            # module or a card also answers (turnchecks.native_first), and a pasted program gets the check note
            chose_code = plan.active and plan.decision.get("run_code") is not None
            if "run_command" in self._allowed() and (
                    chose_console or turnchecks.console_wanted(req) or turnchecks.console_file(user)
                    or (turnchecks.console_followup(req) and self._holds_computer_file())):  # fmt: skip
                # « dézippe cette archive et montre-moi ce qu'elle contient », « lance `wc -l` sur ce fichier »: the
                # console of Bird's remote computer is offered (never called by the harness: the model decides); so
                # it is when the message brings a file only that computer opens (a zip, a database)
                found = [*found, intents.Intent("run_command", None)]
            if plan.active and getattr(self, "_recall", None) is not None and not attached and not any(i.args for i in found):
                # the personal recall's safety net until the router is fine-tuned on it (docs/PERSONALIZATION.md:
                # router alone 0.59 on its cases): the router chose no module and the words clearly ask for the
                # person's own past (recall_intents: hint, known false triggers vetoed); measured, never silent
                from birds.harness import recall_intents

                if (rc := recall_intents.detect(req, run.lang)) is not None:
                    found = [intents.Intent(rc.tool, dict(rc.args)), *found]
            if getattr(self, "_knowledge", None) is not None and getattr(cfg, "widgets", True):
                # knowledge bases: offered to the model on every turn that carries one; searched with the person's
                # words only when a base was attached to this message and nothing else was chosen (knowledge_intents)
                from birds.harness import knowledge_intents

                found = knowledge_intents.offer(found, req, self._knowledge, plan.active, any(i.args for i in found))
            # ---- end of the model router hook ------------------------------------------------------------------
            # ---- a change to the chart of the previous answer (birds/harness/chartedit.py): a new version of it
            edit_prev = self._chart_edit(req, history, plan, attached)
            if edit_prev is not None:
                prev_chart, edit_args = edit_prev
                ctx.prev_chart = prev_chart
                found = [intents.Intent("edit_chart", edit_args or {})] + [
                    i for i in found if i.tool not in ("make_chart", "edit_chart")]  # fmt: skip
                if edit_args or not chart_ask(req):
                    routed.add("make_chart")  # the chart shown is changed, not drawn again from scratch
                # else « mets ça en graphique » after a chart: both tools offered, the model decides
                messages[-1]["content"] += chartedit.note(prev_chart, run.lang)
            # ---- a change to the drawing of the previous answer (birds/harness/draw.py): its next version
            draw_edit = None if edit_prev is not None else self._draw_edit(req, history, plan, attached)
            if draw_edit is not None:
                found = [draw_edit] + [i for i in found if i.tool != "draw_scene"]
            # ---- a change to the diagram of the previous answer (birds/harness/diagram.py): its next version
            dg_edit = None if edit_prev is not None or draw_edit is not None else \
                self._diagram_edit(req, history, plan, attached)  # fmt: skip
            if dg_edit is not None:
                found = [dg_edit] + [i for i in found if i.tool != "make_diagram"]
            routed |= set(EXTRA_TOOL_NAMES) - {"make_chart"} - {i.tool for i in found}
            prefill = next((i for i in found if i.args), None)
            if not opendata_intents.usable(prefill, cfg):  # markets: shares need the licensed feed's key
                routed.add(prefill.tool)
                prefill = None
            # a second module the ROUTER decided with its arguments (« météo à Lyon demain et les jours fériés de
            # mai »): made too, after the first, on the same path; never from the parsers alone (the model decides)
            second = next((i for i in found if i.args and prefill and i.tool != prefill.tool), None) if plan.active else None
            if second is not None and (not opendata_intents.usable(second, cfg) or second.tool not in self._allowed()):
                second = None
            # ---- a person's home address, phone number or personal email (birds/harness/person.py): never looked
            # up, neither in the encyclopedia nor on the web nor on a map; the model answers with a calm decline and
            # a useful next step (a professional channel). Bird's own press contact stays its card (about_bird)
            from birds.harness import person as _person

            before = bool(prev and prev.get("tool") == "lookup_entity")
            if _person.private_ask(req, before) and not (prefill and prefill.tool == "about_bird"):
                run.privacy = True
                prefill = second = None
                routed |= {"lookup_entity", "web_search", "read_page", "find_places", "find_company"}
                messages[-1]["content"] += _person.PRIVACY_NOTE["en" if run.lang == "en" else "fr"]
                if getattr(cfg, "redo_web", False) and messages and messages[0].get("role") == "system":
                    # « Avec recherche web » (redo.py): no search on this run, so the note asks for no source either
                    from birds.harness import redo as _redo

                    lg = "en" if run.lang == "en" else "fr"
                    messages[0] = {**messages[0], "content": str(messages[0]["content"]).replace(
                        _redo.note("web", lg), _redo.note("web", lg, search=False))}  # fmt: skip
            if correcting:  # the rejected turn's card or search, prefilled again: not run (the model rewrites)
                if prefill is not None and correction.replays(prefill.tool, prefill.args, before_calls):
                    prefill = None
                if second is not None and correction.replays(second.tool, second.args, before_calls):
                    second = None
            # « et son âge ? », « où travaille-t-il ? » after a person: a current job is a fact of today, the web
            # stays offered with the card (followup.resolve gives the person's own title back)
            if prefill and prefill.tool == "lookup_entity" and again is not None and _person.current(req):
                prefill = intents.Intent("lookup_entity", prefill.args, keep_web=True)
            # « météo aujourd'hui », « taux du jour »: words that usually call for the web, but the tool has the answer
            own_answer = prefill and prefill.tool in ("convert_currency", "get_weather")
            # --- open data: the card answers by itself; a statistics chart is drawn once (no second make_chart)
            own_answer = own_answer or opendata_intents.own(prefill)
            routed |= opendata_intents.withdraw(prefill)
            if prefill and prefill.tool in RECALL_NAMES:  # the person's own past: never the web for it
                own_answer = True
                routed |= {"web_search", "read_page"}
            if prefill and prefill.tool == "search_knowledge":  # the person's documents answer, not the web
                routed |= {"web_search", "read_page"}
            if prefill and prefill.tool == "file_job":
                # the job works on the file itself: nothing to look up, and nothing to read first unless the words
                # also ask about the content (« résume ce PDF et convertis-le »). Live bug of 09/12/2026: Bird read
                # the PDF with read_file, then said it could not convert it
                own_answer = True
                routed |= {"web_search", "read_page"}
                if intents.file_job_only(req):
                    routed.add("read_file")
            if second is not None:
                own_answer = own_answer and (second.tool in ("convert_currency", "get_weather") or opendata_intents.own(second))
                routed |= opendata_intents.withdraw(second)
            # --- end open data
            if prefill and not prefill.keep_web and (own_answer or not _NEEDS_WEB.search(req)):
                routed |= {"web_search", "read_page"}
            if correcting and not run.privacy:
                routed -= {"web_search", "read_page"}  # a correction is researched again, on a rewritten query
            # ---- maps: « une pharmacie autour de moi »: Bird does not know where the user is; nothing is looked up,
            # the model asks for a place and the memo keeps the kind for the reply (« gare de Lyon »)
            # A kind of place with no centre (« il me faut une pizza », the router's find_places {"query": "pizza"}):
            # never a name search across the world (production, 02/12/2026: a village called Pizza, a cemetery); the
            # same question as « autour de moi ». With a position or « Ma ville » the person gave Bird, the tool uses it.
            ask_kind = ""
            if prefill and prefill.tool == "find_places" and (k := places_tool.needs_centre(prefill.args, ctx)):
                ask_kind, prefill = k, None
                second = second if second is None or second.tool != "find_places" else None
            elif not prefill and any(i.mode == "ask" for i in found):
                ask_kind = intents.ask_kind(req) or "?"
                if ask_kind != "?" and places_tool.home_centre(ctx, run.lang) != (None, ""):
                    # « Pizzerias autour de ma position » after a tap on « Utiliser ma position »: the shared place
                    prefill, ask_kind = intents.Intent("find_places", {"query": ask_kind}, keep_web=False), ""
            if ask_kind:
                kind = "" if ask_kind == "?" else ask_kind
                routed |= {"find_places", "web_search", "read_page"}
                messages[-1]["content"] += ASK_NOTE["en" if run.lang == "en" else "fr"]
                ctx.widgets.append(places_tool.ask_widget(kind, "en" if run.lang == "en" else "fr", req))
            facts = "" if prefill or not getattr(cfg, "widgets", True) else self._clock(clock_words, run.lang, tz, ctx)
            if facts:
                # « décalage horaire avec Tokyo »: the harness computes the times and the slot itself (no tool, no
                # network); the model only puts them in a sentence
                routed |= {"web_search", "read_page"}
                messages[-1]["content"] += CLOCK_NOTE["en" if run.lang == "en" else "fr"].format(facts=facts)
            # the small modules (« card »): the kinds the router decided, or the parsers' guess when it is off; each
            # card is built from the user's own data only (birds.harness.modules), none when the data is missing
            kinds = plan.cards()
            cards_on = getattr(cfg, "widgets", True) and not attached and not prefill
            sums = (
                ""
                if not cards_on or facts or (kinds is not None and "calc" not in kinds)
                else self._calc(req, run.lang, ctx, tz)
            )
            if not sums and cards_on and not facts and history:
                # « non, plutôt sur 25 ans » right after a loan calculation: the previous request's inputs with the
                # one value changed, computed again exactly (calc.refine); never figures the model works out itself
                merged = calc.refine_chain(req, [str(m.get("content") or "") for m in history
                                                 if m.get("role") == "user"], run.lang)  # fmt: skip
                if merged:
                    sums = self._calc(merged, run.lang, ctx, tz)
                elif stats := calc.chart_facts(req, followup.previous_chart(history), run.lang):
                    # « c'est quoi la moyenne ? » under a chart: its rows' total, mean, lowest and highest, exact
                    routed |= {"web_search", "read_page"}
                    messages[-1]["content"] += stats
            if cards_on:
                from birds.harness import modules as small

                have = {w.get("type") for w in ctx.widgets}
                ctx.widgets += [w for w in small.cards(req, run.lang, [k for k in kinds if k not in ("calc", "sources")]
                                                       if kinds is not None else None) if w["type"] not in have]  # fmt: skip
                ctx.want_sources = "sources" in (kinds if kinds is not None else small.asked_kinds(req))
            if sums:
                # « mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 % »: the harness computes exactly (calc.py);
                # the model only puts the results in a sentence (a 4B model gets compound interest wrong)
                routed |= {"web_search", "read_page"}
                messages[-1]["content"] += calc.NOTE["en" if run.lang == "en" else "fr"].format(facts=sums)
                facts = sums
            no_slot = prefill or facts or _NEEDS_WEB.search(req) or not plan.allows("event")
            slot = "" if no_slot else _event_slot(req, run.lang)
            if slot:
                # "cale un déjeuner le 25 décembre à midi": the UI shows an event card (.ics) built from these
                # words; live model, offered the web, searched "restaurants ouverts le 25 décembre" and refused
                routed |= {"web_search", "read_page"}
                messages[-1]["content"] += EVENT_NOTE["en" if run.lang == "en" else "fr"].format(slot=slot)
            pictures = None if prefill or facts or slot or attached else plan.images(req, run.lang)
            # Recording a subject also triggers a lookup in external image banks after the answer,
            # even if the prefilled call below is skipped by a Studio agent's allowlist.
            if pictures is not None and "web_search" in self._allowed():
                # « montre-moi une photo de la tour Eiffel »: the harness searches the subject itself; the images
                # shown are the ones whose page title names it (birds.web.backends.pick_web_images)
                prefill = pictures
                routed -= {"web_search", "read_page"}
                run.picture_subject = str(pictures.args["query"])
                messages[-1]["content"] += IMAGES_NOTE["en" if run.lang == "en" else "fr"].format(
                    subject=pictures.args["query"]
                )
            # the router said no web is needed and the message holds everything (a haïku, a recipe, a bio, a
            # summary of a pasted text): a web_search the model still calls gets a short « not needed » result
            # instead of running (live 02/12/2026: 16 needless searches in 52 turns). The tool block stays as it is
            # (prefix cache); a real lookup (a name, a date, a price) is never stopped
            # « fais pour tous les episodes » after a sourced answer (owner report 04/12/2026): the message names
            # nothing, the conversation does; a follow-up that leans on a turn that searched is never « self-contained »
            leans = bool(history) and turnchecks.follows_search(req, history)
            ctx.web_needless = bool(plan.active and not plan.decision.needs_web and not prefill
                                    and not getattr(cfg, "redo_web", False)  # the person asked for the web (redo.py)
                                    and not getattr(run, "privacy", False) and not leans
                                    and turnchecks.self_contained(req, attached))
            office = plan.decision.get("office") if plan.active else None
            ctx.email_ask = bool(office is not None and office.args.get("kind") == "email")
            # « Traduis en anglais : « Je serai en retard » » with no mail in sight: a draft_email call would show a card
            # holding the untranslated sentence (live 02/12/2026); it gets a short result instead (the tool stays
            # offered: withheld, the model refused the translation three times in a row)
            ctx.translate_only = turnchecks.translate_only(req, history)
            if turnchecks.reword_inline(req):
                # « Reformule plus poliment : « envoie-moi le rapport ce soir » »: reworded inline, never a draft card
                routed.add("draft_email")
                ctx.email_ask = False
            elif ctx.active_draft and not ctx.translate_only and any(
                    t["function"]["name"] == "draft_email" for t in self.tools):
                # a draft is shown (history.active_draft): the router says whether this message changes it (its
                # « edit » of the open element; the parsers' guess when it is off). « fais-lui une blague »,
                # « dis-lui aussi … », « signe Marc »: the draft's next version, made by draft_email
                hint = (getattr(self, "_open_artifact", None) or ("", ""))[1]
                by_router = bool(plan.active and plan.decision.canvas)
                said = plan.decision.canvas if by_router else hint
                ctx.draft_edit = said == "edit"
                ctx.draft_said_by = "router" if by_router else "hint"
                if ctx.draft_edit:
                    routed.discard("draft_email")
                    messages[-1]["content"] += DRAFT_EDIT_NOTE["en" if run.lang == "en" else "fr"].format(
                        subject=_quote_note(str(ctx.active_draft.get("subject") or "")))
            nudged, withdrawn, file_nudged = False, set(routed), False
            reps = repeats.Ladder(repeats.enabled(cfg))  # stateful runner repeats escalate (repeats.py), 35B only
            refusal_nudged = False  # one retry after an answer that refuses what a tool could do (refusal.py)
            blind_nudged = False  # one retry after « I cannot see the image » when its text is in the message
            run_nudged = False  # one reminder to run the code on Bird's computer when a result was asked
            inline_nudged = False  # one reminder to show the whole table again after a change (inline_edit.py)
            ladder = persist.Ladder()  # the retry ladder before a « not found » (persist.py)
            ladder_tags: list[dict] = []  # the tag of each queued ladder call (its step shows the action)
            gather_state: dict = {}  # the repeat / public-data check (_gather_check): sent once per turn
            spare = 0  # generations granted past max_steps: the refusal retry's own (and a last answer after it)
            promise_nudged = False
            make_retried = False  # one retry after a make_* call refused by validation, answered in words
            gen, ok, forced = 0, 0, None
            auto_calls = 0
            # « en camembert plutôt » right after a chart: only a type, the data is the chart just shown
            last = next((m for m in reversed(history or []) if m.get("role") in ("user", "assistant")), None) or {}
            retype = (
                last.get("role") == "assistant"
                and bool(_CHART_MEMO.search(str(last.get("content") or "") + str(last.get("memo") or "")))
                and followup.chart_retype(req)
                and plan.allows("make_chart")
                and edit_prev is None  # the chart edit above already makes the new version (colours kept)
            )
            # « Trie par valeur », « Ajoute une série : … », « garde les 5 premiers », « renomme-le … » under a chart:
            # an edit of the chart just shown, made on its structured rows (followup.chart_edit / apply_chart_edit)
            edited = None
            shown_chart = followup.previous_chart(history) if last.get("role") == "assistant" else None
            if edit_prev is None and (shown_chart is not None or _CHART_MEMO.search(str(last.get("content") or "")
                    + str(last.get("memo") or ""))) and plan.allows("make_chart") and (edit := followup.chart_edit(
                    req)) is not None:  # fmt: skip
                base = shown_chart
                if base is None:  # an app that does not send the chart back: the memo line, as for a retype
                    rows_memo = _MEMO_ROWS.search(str(last.get("content") or "") + str(last.get("memo") or ""))
                    cut = rows_memo is not None and "…" in rows_memo.group("rows")  # capped: a partial chart, never
                    data = None if cut else figures_in(_previous_answer(history))
                    head = _MEMO_HEAD.search(str(last.get("content") or "") + str(last.get("memo") or ""))
                    base = {**chart_call("", data, run.lang), **({"title": head.group("title"), "type": head.group(
                        "type")} if head else {})} if data else None  # fmt: skip
                edited = followup.apply_chart_edit(base, edit, run.lang) if base is not None else None
            if retype or edited:
                routed.discard("make_chart")
                ctx.carried_chart = followup.chart_source(history)  # its rows keep their source (tools/chart.py)
                # a new version of the chart shown: its number, and the colours and orientation the user chose
                ctx.edit_of = chartedit.previous_chart(history)
            chartable = "make_chart" not in routed and plan.chart(chart_ask(req) or trend_ask(req) or retype
                                                                  or bool(edited))  # fmt: skip
            mine = figures_in(req) if chartable and not prefill and not edited else None
            if chartable and not prefill and edited:
                prefill = intents.Intent("make_chart", edited, keep_web=True)
            elif chartable and not prefill and retype and shown_chart is not None:
                # « en camembert plutôt »: the whole chart just shown, never the memo line capped at CHART_CAP
                kind = chart_call(req, (shown_chart["columns"], shown_chart["rows"], ""), run.lang)["type"]
                prefill = intents.Intent("make_chart", {**shown_chart, "type": kind}, keep_web=True)
            elif chartable and not prefill and retype and (same := retyped_chart(history, req)):
                # an app that does not send the chart back: the memo's chart, same title, unit and series
                prefill = intents.Intent("make_chart", same, keep_web=True)
            elif chartable and not prefill and mine is None and history and (_followup(req) or retype):
                # « mets ça en graphique », « refais-le en courbe »: the figures are in the previous answer (its
                # table, or the memo of the chart it showed); the harness draws them, with the type now asked
                mine = figures_in(_previous_answer(history))
            if mine and not prefill and getattr(cfg, "prefill_chart", True):
                # « graphique des ventes : janvier 120, février 135, mars 160 »: the figures are the user's own, so
                # the harness draws the chart itself instead of hoping the small model calls make_chart
                args = chart_call(req, mine, run.lang)
                head = _MEMO_HEAD.search(str(last.get("content") or "") + str(last.get("memo") or "")) if retype else None
                if head and head.group("title").strip():
                    args["title"] = head.group("title").strip()  # « en courbe plutôt »: the chart keeps its title
                prefill = intents.Intent("make_chart", args, keep_web=True)
            # ---- task plan (plan.py): the deliverables of this request, from the user's own words only
            turn_at, checked, earlier, memory = len(messages) - 1, False, None, {}
            # a file attached in an earlier turn (the app sends it with every request) is not « to read first »
            told = "\n".join(str(m.get("content") or "") for m in history or [] if m.get("role") == "user")
            fresh = re.sub(r"\[(?:Fichier joint|Attached file)\s*:\s*([^\]\n]+)\]",
                           lambda m: "" if m.group(0) in told else m.group(0), user)  # fmt: skip
            tplan = taskplan.extract(req, run.lang, fresh, chart_ask(req)) if getattr(cfg, "task_plan", True) else []
            if getattr(cfg, "canvas_sink", None) is not None:  # the canvas is the file: never « présentation manque »
                tplan = taskplan.for_canvas(tplan, getattr(cfg, "canvas_kind", "") or "deck")
            elif (
                getattr(cfg, "task_plan", True)
                and not attached
                and "web_search" in self._allowed()
                and "web_search" not in routed
                and ctx.search is not None
                and (
                    getattr(cfg, "redo_web", False)  # the person asked this version checked on the web (redo.py)
                    or (
                        (router.owes_search(plan.decision) and not plan.decision.get("office"))
                        if plan.active  # the router decides: its needs_web, never a hint over it (« mes ventes »)
                        # router off: « tous les épisodes » after a sourced answer, a set of rows on the subject
                        # searched (04/12/2026; never the user's own matter nor a rewording, turnchecks.compile_ask)
                        else (taskplan.asks_now(req) or (bool(history) and turnchecks.compile_ask(req, history)))
                    )
                )
            ):
                # the router says the answer needs the web (« qui est le Premier ministre en ce moment ? »): a
                # search item, so the final check reminds the model once to search instead of answering from memory
                tplan = taskplan.with_search(tplan, run.lang, len(req))
            if prefill and prefill.tool == "file_job" and intents.file_job_only(req):
                # On an exact conversion the file job is the entire task. « PowerPoint » is the source
                # or target format, never a second request for make_slides after delivery.
                if (job := intents.deck_conversion(req)) and prefill.args == {"job": job}:
                    tplan = []
                else:
                    for item in tplan:  # no separate read_file is owed for a job on the file itself
                        if item.kind == "read":
                            item.done = True
            if taskplan.active(tplan):
                messages[-1]["content"] += taskplan.note(tplan, run.lang)
            # ---- a table compiled from public sources, answered by the single agent (no team: API, router off…):
            # the turn names the conversation's subject and the order to search it (compile_table.NOTE, 04/12/2026)
            comp = plan.decision.get("compile_table") if plan.active else (
                router.compile_call(req, history, run.lang) if history and not attached else None)
            if comp is not None and not prefill and ctx.search is not None and "web_search" in self._allowed():
                from birds.harness import compile_table

                messages[-1]["content"] += compile_table.note(str(comp.args.get("subject") or ""),
                                                              str(comp.args.get("rows") or "item"), run.lang)
            # ---- research before writing (grounding.py): a deck or a document about something real gets its
            # subject sheet first (Wikipedia / Wikidata, else one web search), numbered in the turn message; the web
            # tools stay withheld from the model (HARNESS.md: offered them, it searched and never made the file)
            if not prefill and getattr(cfg, "widgets", True):
                messages[-1]["content"] += self._ground(req, attached, plan, run, ctx, deadline, history)
            self._base = self._base_text(messages, turn_at)
            if prefill and "draw_scene" in (prefill.tool, getattr(second, "tool", None)):
                # Bird's drawings: the drawing shown in the previous answer (the app sends its scene back) and the
                # composer's model (birds/harness/tools/draw.py)
                from birds.harness import draw as _draw

                ctx.prev_drawing = _draw.previous_drawing(history) if history and not attached else None
                ctx.drawer = self._drawer(cfg)
            if prefill and "make_diagram" in (prefill.tool, getattr(second, "tool", None)):
                # Bird's diagrams: the diagram shown in the previous answer (the app sends its code back) and the
                # composer's model, the drawings' one (birds/harness/tools/diagram.py)
                from birds.harness import diagram as _diagram

                ctx.prev_diagram = _diagram.previous_diagram(history) if history and not attached else None
                ctx.drawer = self._drawer(cfg)
            elif "make_diagram" in self._allowed() and not ctx.drawer_of:
                # the model may call make_diagram itself: the composer's model is resolved only if the tool runs
                from birds.harness import diagram as _diagram

                ctx.prev_diagram = _diagram.previous_diagram(history) if history and not attached else None
                ctx.drawer_of = lambda: self._drawer(cfg)
            if prefill and "find_demarche" in (prefill.tool, getattr(second, "tool", None)):
                # « Vos droits et démarches »: the model picks the fiche and the situation among the BM25 candidates
                # in one structured call (birds/harness/tools/opendata/demarches.py), with the composer's model
                ctx.drawer = self._drawer(cfg)
            elif {"find_demarche", "find_recipe"} & set(self._allowed()):
                # the model may call find_demarche itself: its pick among the candidates then uses the same model,
                # resolved only if the tool runs (no router probe on turns that never call it)
                ctx.drawer_of = lambda: self._drawer(cfg)
            if prefill and prefill.tool in self._allowed():
                # "prefill": the harness makes the call the parser is sure of, before the first generation, on the
                # same path as a model call (validation, gate, injection scan); the step is tagged auto for the UI
                call = {"name": prefill.tool, "arguments": dict(prefill.args)}
                calls = [call]
                if second is not None and prefill.tool != "web_search":
                    calls.append({"name": second.tool, "arguments": dict(second.args)})
                # « la meilleure pizzeria de Boulogne »: a rank is an opinion OpenStreetMap cannot give; the web is
                # read first (reviews, guides: cited [n]) and the map marks the places those pages name. Decided by
                # the router's needs_web on a kind of place, with the rank words as the guard (places.wants_sources)
                if prefill.tool == "find_places" and "web_search" in self._allowed() and ctx.search is not None:
                    from birds.harness.tools.places import wants_sources

                    if wants_sources(prefill.args, bool(plan.active and plan.decision.needs_web)):
                        calls.insert(0, {"name": "web_search", "arguments": {"query": " ".join(req.split())[:200]}})
                        routed -= {"web_search", "read_page"}
                messages.append(
                    {"role": "assistant", "content": "",
                     "tool_calls": [{"type": "function", "function": dict(c)} for c in calls]}
                )  # fmt: skip
                queue, gen, auto_calls = calls, 1, len(calls)  # each counts as done once it ran (Agent._mark)
        if af:
            ctx.slide_deadline = deadline
        # an empty entity lookup is followed by Bird's own web search only where this agent may search the web
        ctx.web_ok = ctx.search is not None and "web_search" in self._allowed()
        person_auto: list[dict] = []  # the web search the harness queues after an empty person lookup (person.py)
        person_key = ""  # its canonical call: its result gets the person note
        # every word the user wrote in this conversation: draft_email keeps an address only if it is in there
        ctx.said = "\n".join(str(m.get("content")) for m in messages if m.get("role") == "user" and m.get("content"))
        # the answer the user just read: « mets ça en graphique » charts its figures, credited to it (tools/chart.py)
        ctx.prior = _previous_answer(history or [])
        lvl = reflex.LEVELS.get(choice.level) if choice is not None else None
        rinfo: dict = dict((resume or {}).get("rx") or {}) if resume is not None else {}
        if lvl is not None:
            thinking = lvl.thinking
            self._think_chars, self._extra_tokens = (lvl.think_chars or None), lvl.think_tokens
            scale = float(getattr(cfg, "think_scale", 1.0) or 1.0)
            if scale != 1.0 and lvl.thinking:  # the model's profile (birds/harness/models.py): more room to reason
                self._think_chars = int(lvl.think_chars * scale)
                self._extra_tokens = int(lvl.think_tokens * scale)
            if hasattr(self.tok, "with_level"):  # the model's effort for this level (models.ModelTemplate)
                self.tok = self.tok.with_level(lvl.key)
            if not rinfo:
                if hooks.on_reflexion:
                    hooks.on_reflexion({"level": lvl.key, "auto": choice.source in ("model", "hint", "local", "canvas")})
                rinfo = {"level": lvl.key, "auto": choice.source in ("model", "hint", "local", "canvas"), "source": choice.source,
                         "decide": choice.meta(), "think_chars": 0, "cut": None, "rounds": 0, "corrected": False,
                         "reviewed": False, "review_changed": False, "checks": {}}  # fmt: skip
                if codearms.code_turn(cfg, self.llm) and codearms.active():
                    rinfo["arms"] = sorted(codearms.active())  # the measured arms this code turn ran with
            if self._agent_reasoning():
                rinfo["agent_managed"] = True
        if hasattr(self.tok, "with_lean") and codearms.applies("lean", cfg, self.llm):
            self.tok = self.tok.with_lean()  # « lean » arm: short tool block, a prefix stable across days
        # the model's own self-check before the answer leaves (selfcheck.py): rounds from the level
        lean = lvl is not None and lvl.key == "hirondelle" and reflex.lean(getattr(cfg, "reflexion_levels", None))
        critic = selfcheck.Critic(rounds=lvl.critic if lvl is not None and not lean else 0)
        critic_steps = 0  # tool steps made when the draft was last sent back (a rewrite after new work is new)
        redo = False  # the next generation rewrites a draft the checks sent back
        reasonings: list[str] = []
        gpu = meter.GpuMeter(enabled=cfg.measure_gpu or getattr(self.llm, "local", False))
        pre_notes: list[list[str]] = []  # argument repairs made before validation, one list per queued call
        if resume is None and not chose_code and turnchecks.native_first(
                prefill.tool if prefill is not None else "", bool(ctx.widgets),
                bool(plan.active and plan.decision.get("office")), chartable, ctx.request,
                planned=[i.kind for i in tplan]):  # fmt: skip
            # Bird's computer is for what no other tool does (owner's rule, 09/12/2026): a turn a module, a card,
            # a chart or an office file answers does not get run_python on top, unless the person's own words ask
            # for Python. A file manipulation the turn also asks (« fais le document et exporte-le en PDF ») keeps
            # its file job: there the computer IS the right tool
            withdrawn |= {"run_python", "run_command"} | (set() if any(i.tool == "file_job" for i in found) else {"file_job"})
            if turnchecks.console_file(user):
                withdrawn.discard("run_command")  # the message brings a file only the console opens
        if resume is None and getattr(self, "_summing_up", False):
            # the harness already did what is asked (the workbook's patch is applied and its card ends the turn): the
            # model writes the summary, with no tool to do the work a second time (live 11/12/2026, « ajoute une
            # ligne avec le prix moyen »: after the patch, the loop appended the line again with run_command and a
            # second file was delivered beside the workbook)
            withdrawn |= self._offered(set())
        if (resume is None and "run_python" in self._offered(withdrawn) and getattr(cfg, "canvas_sink", None) is None
                and messages and messages[-1].get("role") == "user" and turnchecks.verify_wanted(ctx.request)):  # fmt: skip
            # « mon script plante, corrige-le : ```…``` »: the fix can be checked on Bird's computer (run, read the
            # real error, fix, run again: birds/harness/pyfix.py). A note, never a call: the model decides
            run.verify_note = True
            messages[-1]["content"] += turnchecks.VERIFY_NOTE["en" if run.lang == "en" else "fr"]
        self._plan_event(tplan, run, ctx, "", offered_names=self._offered(withdrawn))

        # A model's own checklist can omit a whole file. Check only unambiguous creation lists,
        # after at least one requested file actually arrives. A later instruction cancels this check.
        expected = ()
        if af and not correcting and not run.privacy and not run.flagged and getattr(cfg, "canvas_sink", None) is None:
            expected = deliveries.requested_formats(ctx.request)
            if resume is not None:
                expected = tuple(k for k in expected if k in st.get("expected_formats", ()))
        completing = bool(expected and resume is not None and st.get("completing_files"))

        available_writers = (self._offered(withdrawn) | {t["function"]["name"] for t in self._meta}) - routed

        def remaining_writers():
            gaps = deliveries.Batch(run.steps).evidence(ctx.files, expected).omitted
            return set(deliveries.missing_writers(gaps, agentfirst.native_writers(ctx), available_writers))

        steer_box = getattr(self, "_steer_box", None) if af else None  # « Envoyer maintenant à l'agent »
        context_retries = 0
        # A checkpoint keeps the text but never the pixels. Track actual visual
        # reads as they complete, including reads in a partly executed batch.
        visual_reads = set()
        reopened_reads = set(st.get("reopened_reads", [])) if resume is not None else set()
        writer_reminders = set(st.get("writer_reminders", [])) if resume is not None else set()
        batch_retry = bool(st.get("batch_retry")) if resume is not None else False
        awaiting_batch = False
        # At most one extra generation after a confirmed, empty length stop in this turn, including resumes.
        retry_empty = False
        reasoning_prefix = ""  # local thought prefix, never used for public events or retained in history
        retried_empty = any(u.get("empty_length") for u in run.usage)
        # One explicit document illustration uses one attempt across batches, repairs and signed resumes.
        # A tool call still has to pass the normal validation, consent, quota and billing gates.
        ctx.office_illustration = picture_task in ("new", "unavailable")
        ctx.await_illustration = (picture_task == "new" and "generate_image" not in routed
                                  and "generate_image" in self._allowed() and not ctx.generated_pictures)
        while True:
            if not queue:  # ---- ask the model
                if steer_box is not None:
                    # the person's messages sent while Bird works, read between two steps as their own words
                    # (Kimi CLI's steer); the work goes on with them
                    for said in agentfirst.steered(steer_box, getattr(self, "_steer_emit", None)):
                        expected, completing = (), False
                        edit_focus = False
                        review_focus = ""
                        if picture_task and agentfirst.illustration_route("document " + said) == "reuse":
                            ctx.await_illustration = ctx.office_illustration = False
                            picture_task = "reuse"
                            routed.add("generate_image")
                            withdrawn.add("generate_image")
                        messages.append({"role": "user", "content": said})
                if gen >= cfg.max_steps + spare:
                    run.stop_reason = "max_steps"
                    break
                if time.monotonic() > deadline:
                    run.stop_reason, content = "timeout", ""  # text before a tool call was withdrawn: not an answer
                    break
                step_thinking = thinking
                t_gen = time.monotonic()
                opener, cut_tokens = "", None  # cut_tokens: the reasoning's tokens when its budget closed it
                try:
                    with gpu:
                        offered = [t for t in self.tools if t["function"]["name"] not in withdrawn]
                        if af:  # the core tools and those loaded by search_tools, then the agent's own (agentfirst)
                            later = getattr(ctx, "deferred", None) or set()
                            if brief_opening and not gen and len(messages) == turn_at + 1:
                                offered = []
                            else:
                                offered = agentfirst.adapt(
                                    [t for t in offered if t["function"]["name"] not in later], ctx
                                ) + list(self._meta)
                                ctx.review_hidden = None
                                if review_focus and not af_rounds and (run.steps or not gen):
                                    offered = agentfirst.review_tools(offered, review_focus, run.steps, ctx)
                                elif (attached and resume is None and not history and not af_rounds
                                      and not editing and picture_task in ("", "illustrated") and (run.steps or not gen)
                                      and sum(m.get("role") == "user" for m in messages) == 1):
                                    offered = agentfirst.reading_tools(offered, self._job_names, run.steps, ctx)
                                # Keep the same short prefix for the result. A search, a failed edit,
                                # a second instruction or another tool restores the full catalogue.
                                if edit_focus and (
                                    (not gen and len(messages) == turn_at + 1)
                                    or (len(run.steps) == 1 and run.steps[0].tool == "generate_image"
                                        and not run.steps[0].error and run.steps[0].decision == "allow")
                                ):
                                    focus = {"generate_image", "search_tools"}
                                    direct = [t for t in offered if t["function"]["name"] in focus]
                                    if {t["function"]["name"] for t in direct} == focus:
                                        offered = direct
                                if completing:
                                    focus = remaining_writers() | ({"todo_write"} if ctx.todos else set())
                                    offered = [t for t in offered if t["function"]["name"] in focus]
                        # Faucon and above: the reasoning opens on a method the model continues (reflexion.SCAFFOLD)
                        # (Config.scaffold, per model: off, the model reasons in its own way)
                        opener = reflex.scaffold(lvl, run.lang, "redo" if redo else "after" if run.steps else "first") \
                            if step_thinking and getattr(cfg, "scaffold", True) else ""  # fmt: skip
                        redo = False
                        step_messages = messages
                        opening = brief_opening and not gen and not offered and len(messages) == turn_at + 1
                        if opening:
                            # Render a separate view. The tool manual is irrelevant without tools;
                            # identity, account preferences, user language and thinking level still apply.
                            step_messages = [{"role": "system", "content": base_system},
                                             {"role": "user", "content": guard.defang(user)}]
                        if awaiting_batch:
                            # No call was executed, so a strict chat server would reject an orphan tool result.
                            # Keep this reminder on just the retry and out of the user's saved conversation.
                            note = ("Incomplete tool batch. These calls were not executed. Send complete, corrected "
                                    "calls for this step only. You may send one at a time. Do not repeat earlier "
                                    "successful steps.")
                            last = messages[-1]
                            step_messages = [*messages[:-1], {**last, "content": last["content"] + "\n\n" + note}]
                        if retry_empty:
                            # Keep the real chat template, tools, images and prior results. Never put the
                            # recovery instruction into the person's history or pretend it is a tool result.
                            note = reflex.resume_note(run.lang, page=self._new_code_page())
                            step_messages = [*step_messages, {"role": "user", "content": note}]
                            opener = ""
                        if opening and isinstance(self.tok, ModelTemplate):
                            # No history or tool results to compress on this path.
                            prompt = render_prompt(self.tok.without_code_env(), step_messages, [], step_thinking)
                        else:
                            prompt = self._fit_window(step_messages, offered, step_thinking, turn_at, run)
                        if retry_empty and reasoning_prefix:
                            # A raw engine can reuse its work privately, if it fits next to the answer.
                            # A chat-only provider still receives the structured step and tools.
                            room = codearms.think_room(self.llm, prompt, cfg.max_tokens)
                            keep = reasoning_prefix if room is None or room >= len(reasoning_prefix) else ""
                            prompt = prompt + close_reasoning(self.tok, keep)
                            out, stream = self._generate(prompt, step_thinking, deadline, lead=True)
                            out = {**out, "text": "</think>" + (out.get("text") or "").removeprefix("</think>")}
                        else:
                            out, stream = self._generate(prompt + opener, step_thinking, deadline, recovering=retry_empty)
                        # Some providers use the entire generation on hidden reasoning. A local
                        # </think> boundary or whitespace isn't an answer. Don't synthesize a thought.
                        raw = out.get("text") or ""
                        in_thought = step_thinking and "</think>" not in raw and self._agent_reasoning()
                        empty_limit = (out.get("finish_reason") == "length" and not out.get("incomplete_tool_batch")
                                       and (in_thought or not raw.split("</think>", 1)[-1].strip()))
                        if opener and not empty_limit:
                            got = out.get("text") or ""
                            got = got.lstrip()[len("<think>"):].lstrip("\n") if got.lstrip().startswith("<think>") else got
                            out = {**out, "text": opener + got}
                        # « length »: max_tokens ran out inside the reasoning. Closed like a spent budget, so the
                        # step still answers (before: an empty answer, « empty_output »)
                        stuck = out.get("finish_reason") in ("think_budget", "repetition", "length")
                        if (step_thinking and stuck and not empty_limit and not out.get("incomplete_tool_batch")
                                and "</think>" not in (out.get("text") or "")):
                            # the reasoning ran on, or looped, with no answer in sight: count it, then answer this
                            # step directly instead of showing nothing
                            run.usage.append(
                                {
                                    k: out.get(k)
                                    for k in (
                                        "prompt_tokens",
                                        "completion_tokens",
                                        "seconds",
                                        "busy_seconds",
                                        "finish_reason",
                                    )
                                    if k in out
                                }
                            )
                            # this generation was nothing but reasoning: all its tokens are the reasoning's
                            cut_tokens = meter.tokens_of(out, "completion")
                            run.usage[-1]["think_tokens"] = cut_tokens
                            # budget forcing: what was reasoned is kept, the reasoning is closed with a short note
                            # and the model answers from there (a loop is cut at its start by the client)
                            run.think_cut = True
                            reason = out.get("finish_reason") or "think_budget"
                            thought = out.get("text") or ""
                            if reason == "length" and codearms.applies("nocut", cfg, self.llm):
                                # « nocut »: the window cut the reasoning all the same; the answer is asked once
                                # with its last part only, so the page has room in the context
                                thought = codearms.window_tail(thought)
                                if rinfo:
                                    rinfo["window_cut"] = True
                            reason = "think_budget" if reason == "length" else reason
                            if rinfo:
                                rinfo["cut"] = reason
                            if stream is not None and hooks.on_reset:
                                self._reset("retry")
                            # the draft note only for a model that writes its pages freely (Bird 35B): the
                            # small model's code turns close on the usual note, as before
                            mspec = spec_of(self.llm)
                            free_draft = bool(getattr(cfg, "free_code", False) or (mspec is not None and mspec.free_code))
                            closed = reflex.close_text(thought, reason, run.lang,
                                                       code=getattr(cfg, "sampling_task", "") == "code" and free_draft)
                            # in the shape of the model's own template (Bird S 4B: unchanged)
                            closed = close_reasoning(self.tok, closed[: -len("\n</think>\n\n")])
                            head = render_prompt(self.tok, messages, offered, True)
                            out, stream = self._generate(head + closed, True, deadline, lead=True)
                            # The internal note belongs only in the prompt. Never count it as model
                            # reasoning, expose it as an event or retain it in a later tool step.
                            kept = reflex.trace_text(reflex.kept_reasoning(thought)).strip()
                            out = {**out, "text": kept + "</think>" + (out.get("text") or "")}
                except EndpointError as e:
                    if hooks.cancel is not None and hooks.cancel.is_set():
                        raise Cancelled from None
                    if e.kind != "timeout" and critic.draft:
                        # the generation the self-check asked for failed (a longer prompt the endpoint refuses, a
                        # server error): the finished draft is the answer, never an error card in its place
                        content, run.stop_reason = critic.draft, "answer"
                        critic.kept = True
                        if rinfo is not None:
                            rinfo.setdefault("issues", []).append({"kind": "selfcheck", "detail": f"endpoint:{e.kind}"})
                        break
                    if e.kind in ("context_full", "context_too_long") and context_retries < MAX_CONTEXT_RETRIES:
                        gap = context_gap(e, prompt, cfg.max_tokens + (self._extra_tokens if step_thinking else 0))
                        old_reads = _office_reads(messages, turn_at, seen, memory) if af else {}
                        with compaction.progress(hooks.on_status) as mark:
                            freed = _compact_programs(messages, turn_at, gap)
                            reduced = freed > 0
                            if not reduced or freed < gap:
                                reduced = shrink_messages(messages, turn_at, gap_chars=gap - freed,
                                                          thinking=step_thinking) or reduced
                            if reduced:
                                mark()
                                # The old result is no longer available in full. Let the model
                                # request it once, subject to the same permissions and read budget.
                                for key, (result, size) in old_reads.items():
                                    if len(result["content"]) < size and key not in reopened_reads:
                                        seen.discard(key)
                                        reopened_reads.add(key)
                                context_retries += 1
                                run.shrunk += 1
                                if self._live is not None and self._live.streamed and hooks.on_reset:
                                    self._reset("retry")
                                continue
                    live = self._live
                    cut_mid = e.kind in ("unreachable", "server") and e.status != 429
                    # A stalled stream can time out well before the turn deadline. Once tools have
                    # run, preserve their results and the ability to finish the remaining work.
                    stalled = e.kind == "timeout" and e.status is None and run.steps and not critic.draft
                    reading = live is not None and live.state == "text" and bool(live.shown.strip())
                    if (cut_mid or stalled) and not reading and self._claim_generation_retry(run, deadline):
                        if live is not None and live.streamed and hooks.on_reset:
                            self._reset("retry")
                        continue
                    if e.kind != "timeout" and not (cut_mid and reading):
                        raise
                    # the endpoint was still answering when the budget ran out, or the stream broke mid-answer
                    run.stop_reason = "timeout"
                    if live is not None and live.state == "text" and live.shown.strip():
                        # the person already reads this text: it is kept, marked as cut (« Continuer »), never
                        # replaced by a generic line
                        content, run.partial = live.shown.strip(), True
                    else:
                        content = ""
                    break
                context_retries = 0
                run.usage.append(
                    {
                        k: out.get(k)
                        for k in (
                            "prompt_tokens",
                            "completion_tokens",
                            "seconds",
                            "busy_seconds",
                            "first_token_seconds",
                            "inference",
                            "wake_attempts",
                            "transient_retries",
                            "finish_reason",
                            "cached_tokens",
                            "prompt_chars",
                            "completion_chars",
                        )
                        if k in out
                    }
                )
                step_usage, step_out = run.usage[-1], out  # this step's generation (a continued call adds its own)
                # The server's native tool parser reported a broken call. Don't salvage a second
                # representation from the accompanying prose or try to continue it on the raw route.
                broken_native = out.get("incomplete_tool_batch")
                text = "" if broken_native else out.get("text") or ""
                if empty_limit or (retry_empty and not broken_native and not text.split("</think>", 1)[-1].strip()):
                    if empty_limit:
                        step_usage["empty_length"] = True
                        if in_thought and raw.strip():
                            step_usage["think_tokens"] = meter.tokens_of(out, "completion")
                            reasoning_prefix = reflex.kept_reasoning(codearms.window_tail(raw))
                    if hooks.cancel is not None and hooks.cancel.is_set():
                        raise Cancelled
                    if not retried_empty and gen + 1 < cfg.max_steps + spare and deadline - time.monotonic() > 20:
                        # Unlike a transport error, a confirmed length stop has a known cost and no action.
                        # Account for it, then ask for the next concrete step under the original deadline.
                        retried_empty = retry_empty = True
                        gen += 1
                        continue
                    run.stop_reason = "empty_output"
                    # after steps that ran, the last answer below writes from their results (as after the step
                    # budget), then the give-up line naming them: never « La génération s'est interrompue » alone
                    # after 26 sandbox commands (production 17/12/2026). With nothing gathered, a last generation
                    # would only repeat the empty one
                    content = "" if run.steps else reflex.EMPTY_RESULT["fr" if run.lang == "fr" else "en"]
                    break
                retry_empty = False
                if step_thinking and "</think>" not in text:
                    # ran out of budget while reasoning: there is no answer. A call written before the reasoning
                    # was closed is still the model's decision: only what precedes it is reasoning
                    cut = dangling_call(text) if ("<function" in text or _TOOL_OPEN in text) else None
                    text = "<think>" + text + "</think>" if cut is None else "<think>" + text[:cut] + "</think>" + text[cut:]
                parsed, incomplete = parse_step(text, truncated=out.get("finish_reason") == "length")
                if (out.get("finish_reason") == "length" and not parsed["tool_calls"]
                        and (incomplete or dangling_call(parsed["content"]) is not None)):
                    text, out = self._continue_call(messages, offered, text, out, run, deadline)
                    parsed, incomplete = parse_step(text, truncated=out.get("finish_reason") == "length")
                content, run.reasoning = guard.redact(parsed["content"]), parsed["reasoning"]
                if parsed["reasoning"]:
                    reasonings.append(parsed["reasoning"])
                    if cut_tokens is None:  # a closed budget: counted on the reasoning's own generation above
                        step_usage["think_tokens"] = think_tokens(step_out, parsed["reasoning"], opener)
                    mind = cut_tokens if cut_tokens is not None else step_usage["think_tokens"]
                    self._thought(run, parsed["reasoning"], stream, t_gen, mind)
                calls = parsed["tool_calls"][: cfg.max_calls_per_step]
                over = parsed["tool_calls"][cfg.max_calls_per_step :]  # never run: each gets a short result (OVER_CAP)
                offered_names = {t["function"]["name"] for t in offered}
                salvage_note = ""
                if not incomplete and not calls and parsed["content"]:
                    # « <tool_call>{"name": …, "arguments": …}</tool_call> », a bare JSON call or « read_file(path=…) »
                    # in the text: the trained parser reads none of them (repair.salvage_calls)
                    got, before, salvage_note = repair.salvage_calls(
                        parsed["content"],
                        offered_names,
                        code_ask=bool(repair.CODE_ASK.search(ctx.request or "")),
                        flagged=run.flagged,
                    )
                    if got:
                        calls, over = got[: cfg.max_calls_per_step], got[cfg.max_calls_per_step :]
                        parsed = {**parsed, "content": before}
                        content = guard.redact(before)
                calls, pre_notes = self._repair_calls(calls, offered_names, ctx, salvage_note)
                # a call opened and never finished (cut, or unreadable), or tool markup no parser could read: never
                # shown as the answer. « <tool_call> » named in a sentence or shown between backticks is text
                broken = None if calls else dangling_call(content)
                bad_batch = broken_native or salvage_note == repair.INCOMPLETE_BATCH or (
                    (incomplete or broken is not None) and multiple_calls(parsed["content"]))
                if broken is None and not calls and (bad_batch or incomplete or repair.RAW_CALL.match(content)):
                    broken = 0
                if stream is not None:
                    if calls or broken is not None or awaiting_batch:
                        if stream.streamed and hooks.on_reset:
                            self._reset("tool")  # some text was shown before the model called a tool
                    else:
                        stream.finish(whole=True)
                # The parser rejected the batch before *any* tool ran. Ask for a
                # clean generation once. Never send the broken arguments back or
                # let a text-only salvage claim those operations succeeded.
                if not calls and (awaiting_batch or bad_batch):
                    if not batch_retry and gen + 2 < cfg.max_steps + spare and deadline - time.monotonic() > 20:
                        batch_retry = awaiting_batch = True
                        gen += 1
                        continue
                    run.stop_reason = "malformed_output"
                    content = ("Cette étape était incomplète. Aucune de ses actions n’a été exécutée."
                               if run.lang == "fr" else "This step was incomplete. None of its actions ran.")
                    break
                awaiting_batch = False
                if not calls:
                    if broken is not None:
                        content, run.stop_reason = content[:broken].strip(), "malformed_output"
                    else:
                        run.stop_reason = "answer" if content else "empty_output"
                        if content and out.get("finish_reason") == "length":
                            run.stop_reason = "length"  # cut by max_tokens: kept, but marked as interrupted
                            # Only edits use canvas_web's settlement against the previous version. A new
                            # page can continue at the cut, with the same deadline and cap as a text answer.
                            if getattr(cfg, "canvas_kind", None) != "code" or self._new_code_page():
                                # never shipped half-written: the model goes on from the last word, in the same
                                # answer (up to CONTINUE_MAX times), before any check reads it
                                parsed, out, more = self._continue_cut(messages, offered, parsed, out, run, deadline)
                                if more:
                                    content = guard.redact(parsed["content"])
                                    if rinfo:
                                        rinfo["continued"] = rinfo.get("continued", 0) + more
                                    if out.get("finish_reason") != "length" and (
                                            not self._new_code_page() or self._page_complete(content)):
                                        run.stop_reason = "answer"
                    if out.get("finish_reason") == "repetition":
                        run.stop_reason = "repetition"  # the model looped: stopped early, one copy kept
                    canvas = getattr(cfg, "canvas_sink", None) is not None  # the canvas shows the content
                    if (af and run.stop_reason == "empty_output" and not af_empty and run.steps
                            and time.monotonic() < deadline - 15):  # fmt: skip
                        # agent-first: the generation after a result ended with neither text nor call (live
                        # 10/12/2026: the turn then fell to the tool-less salvage); the model is asked once to go on
                        af_empty = True
                        spare = max(spare, gen + 2 - cfg.max_steps)
                        messages.append({"role": "assistant", "content": "", "reasoning_content": parsed["reasoning"]})
                        messages.append({"role": "tool", "content": agentfirst.GO_ON["en" if run.lang == "en" else "fr"]})
                        gen += 1
                        continue
                    if af and run.stop_reason == "answer" and steer_box is not None and steer_box.waiting() \
                            and time.monotonic() < deadline - 10:  # fmt: skip
                        # the person wrote while Bird worked: never « done » before reading it
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        spare = max(spare, gen + 1 - cfg.max_steps)
                        continue
                    # The model decides whether to repair a partial delivery. Never replay a successful
                    # action or enlarge the action or generation budget to correct a contradictory verdict.
                    batch = deliveries.Batch(run.steps)
                    evidence = batch.evidence(ctx.files, expected)
                    if (evidence.omitted and run.stop_reason == "answer" and not completing and not make_retried
                            and not run.flagged and not evidence.failed and not content.rstrip().endswith("?")
                            and not any(s.decision.startswith("denied") for s in run.steps)
                            and side_effects < cfg.max_side_effects and gen + 2 < cfg.max_steps + spare
                            and time.monotonic() < deadline - 25 and (writers := remaining_writers() - withdrawn)):
                        completing = True
                        run.notes.append("delivery:missing:" + ",".join(sorted(writers)))
                        ctx.deferred = (getattr(ctx, "deferred", None) or set()) - writers
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})
                        messages.append({"role": "tool", "content": deliveries.completion_note(sorted(writers))})
                        gen += 1
                        continue
                    partial_batch = bool(evidence.total and evidence.failed)
                    if (partial_batch and run.stop_reason == "answer" and not canvas and not correcting
                            and not run.privacy and not batch.denied and not make_retried
                            and side_effects < cfg.max_side_effects and gen + 2 < cfg.max_steps + spare
                            and all(s.tool in offered_names for s in evidence.failed.values())
                            and time.monotonic() < deadline - 15 and batch.conflicts(content, ctx.files)):  # fmt: skip
                        make_retried = True
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        messages.append({"role": "tool", "content": evidence.reminder()})
                        gen += 1
                        continue
                    if (af and run.stop_reason == "answer" and not completing and not partial_batch and af_rounds < agentfirst.GIVEUP_ROUNDS
                            and not run.privacy and not correcting and not canvas
                            and not turnchecks.small_talk(ctx.request, history)
                            and agentfirst.should_send_back(content, ctx.request, run.steps)
                            and _office_unfinished(run, ctx) is None
                            and time.monotonic() < deadline - 15):  # fmt: skip
                        # a give-up while relevant tools were never tried (the production failure of 10/12/2026: a
                        # web search refused with 429, then « je ne peux pas remplir le tableau » with the official
                        # statistics one call away): sent back with those tools named; the model decides
                        available = (self._allowed() - routed - set(agentfirst.native_writers(ctx))) | {
                            t["function"]["name"] for t in self._meta}
                        names = agentfirst.untried(run.steps, available, af_hinted)
                        if names:
                            af_rounds += 1
                            ctx.deferred = (getattr(ctx, "deferred", None) or set()) - set(names)
                            withdrawn -= set(names)
                            spare = max(spare, gen + 2 - cfg.max_steps)
                            run.notes.append(f"agentfirst:giveup:{','.join(names)}")
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check")
                            messages.append({"role": "assistant", "content": parsed["content"],
                                             "reasoning_content": parsed["reasoning"]})  # fmt: skip
                            messages.append({"role": "tool", "content": agentfirst.giveup_note(names, run.lang)})
                            gen += 1
                            continue
                    # ---- a document asked and not made (docturn.py; owner's report 11/12/2026: « un document sur
                    # l'évolution du chômage » answered by one sentence): sent back once, the model decides how
                    if (af and run.stop_reason == "answer" and not canvas and not correcting and not run.privacy
                            and "docturn:missing" not in run.notes and time.monotonic() < deadline - 25):  # fmt: skip
                        from birds.harness import docturn

                        missing_illustrated = (picture_task == "new" and ctx.generated_pictures and not attached
                                               and not any(s.tool in docturn.MAKERS for s in run.steps)
                                               and any(n in af_hinted for n in ("make_word", "make_deck")))
                        if missing_illustrated or docturn.missing(ctx.request, run.steps, bool(attached), run.lang):
                            run.notes.append("docturn:missing")
                            spare = max(spare, gen + 3 - cfg.max_steps)
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check")
                            messages.append({"role": "assistant", "content": parsed["content"],
                                             "reasoning_content": parsed["reasoning"]})  # fmt: skip
                            note = docturn.missing_note(run.lang)
                            if missing_illustrated:
                                note = ("Only the illustration exists. Now make the requested Office file with "
                                        + " and ".join(n for n in af_hinted if n in ("make_word", "make_deck"))
                                        + " using image='generated'. Never generate this picture again.")
                            if getattr(ctx, "docs_native", False):  # a new document is make_word (doccode.py)
                                note = note.replace("make_document", "make_word")
                            messages.append({"role": "tool", "content": note})
                            gen += 1
                            continue
                    # ---- end docturn
                    # A failed native write is not a delivery. Give the model one chance to repair the script.
                    if (af and run.stop_reason == "answer" and not batch.done and not make_retried
                            and agentfirst.native_writers(ctx)
                            and "doccode:unfinished" not in run.notes and time.monotonic() < deadline - 25):  # fmt: skip
                        from birds.harness import doccode

                        unfinished = doccode.unfinished(run.steps, ctx)
                        if (not unfinished and getattr(ctx, "office_subject", "") == "make_deck"
                                and not run.files and not ctx.files and not run.privacy and not correcting
                                and not any(s.tool == "make_deck" or s.decision.startswith("denied") for s in run.steps)
                                and any(s.tool in ("lookup_entity", "read_page", "web_search", "get_statistics")
                                        and not s.error for s in run.steps)):
                            # A research card alone is not the requested PowerPoint.
                            unfinished = "make_deck"
                        if unfinished:
                            run.notes.append("doccode:unfinished")
                            spare = max(spare, gen + 3 - cfg.max_steps)
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check")
                            messages.append({"role": "assistant", "content": parsed["content"],
                                             "reasoning_content": parsed["reasoning"]})  # fmt: skip
                            note = doccode.unfinished_note(unfinished, run.lang)
                            if unfinished == "make_deck" and not any(s.tool == unfinished for s in run.steps):
                                note = "The research is ready but the requested presentation is missing. " + agentfirst.writer_help(unfinished)
                            messages.append({"role": "tool", "content": note})
                            gen += 1
                            continue
                    # ---- end doccode
                    if (critic.draft and run.stop_reason == "answer" and not critic.searching
                            and len((content or "").strip()) >= max(60, len(critic.draft) // 2)
                            and not persist.gives_up(content) and not content.rstrip().endswith("?")):  # fmt: skip
                        # the rewrite the self-check asked for is the best answer so far: a later nudge that comes
                        # back empty (« no chart was shown ») falls back to it, never to the draft that was sent back
                        critic.draft, critic_steps = content, len(run.steps)
                    if run.stop_reason == "answer" and not _made_file(run, ctx) and not canvas:
                        claims = bool(_FILE_CLAIM.search(content))
                        if not file_nudged and claims and _file_edit_ask(ctx.request, attached):
                            if gen < cfg.max_steps - 1 and time.monotonic() < deadline:
                                # it claims a file that does not exist: tell it once, and let it make the file
                                file_nudged = True
                                if stream is not None and stream.streamed and hooks.on_reset:
                                    self._reset("check")
                                messages.append(
                                    {
                                        "role": "assistant",
                                        "content": parsed["content"],
                                        "reasoning_content": parsed["reasoning"],
                                    }
                                )
                                messages.append({"role": "tool", "content": NO_FILE_NUDGE})
                                gen += 1
                                continue
                            content = self._no_file(content, run, ctx)
                        elif file_nudged and claims:
                            # reminded once, and still claims a file: the content stays, the claim goes
                            content = self._no_file(content, run, ctx)
                        # reminded once and now answering inline without a claim: that answer is kept
                    if run.stop_reason == "answer" and not canvas and file_turn(ctx.request, attached, run.steps):
                        # « intégré dans index.html », nothing written; never a how-to answer about a config file
                        content = unmade_claims(content, ctx.files, run.lang)
                    if (run.stop_reason == "answer" and not canvas and getattr(self, "_job_names", None) and not ctx.files
                            and not any(s.tool in ("file_job", "run_python", "run_command") for s in run.steps)):
                        # a file handed over by name while no tool ran in this turn: checked against the files the
                        # conversation holds and every name already written in it (phantom_files)
                        said = " ".join(str(m.get("content") or "") for m in messages if m.get("role") != "system")
                        content = phantom_files(
                            content, [*self._job_names, *(f.group(0) for f in _DELIVERED_FILE.finditer(said))], run.lang)
                    if (
                        run.stop_reason == "answer"
                        and not af  # agent-first: the model decides when it is done (no wording rule sends it back)
                        and not promise_nudged
                        and turnchecks.promise(content, ctx.request, _PROMISE, attached=ctx.attached,
                                               worked=bool(run.steps))
                        and len(content) < 500
                        and not content.rstrip().endswith("?")
                        and gen < cfg.max_steps - 1
                        and time.monotonic() < deadline
                    ):
                        # « Je reviens sur l'image pour récupérer les totaux. » and then nothing until the user says
                        # « vas-y »: the model announced work it can do now. Tell it once to do it in this turn.
                        promise_nudged = True
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append(
                            {
                                "role": "assistant",
                                "content": parsed["content"],
                                "reasoning_content": parsed["reasoning"],
                            }
                        )
                        messages.append({"role": "tool", "content": DO_IT_NUDGE})
                        gen += 1
                        continue
                    bad_make = next((s for s in reversed(run.steps) if s.tool.startswith("make_") and s.tool != "make_chart"
                                     and s.decision == "rejected" and s.error), None)  # fmt: skip
                    if bad_make is None:
                        # live 11/12/2026 (excel-charts r2X): a formula refused the whole edit, the answer said so and
                        # promised a fix it never made. The reason goes back once, like a refused make_*
                        bad_make = _office_unfinished(run, ctx)
                    if (bad_make is not None and not make_retried and not canvas and not _made_file(run, ctx)
                            and bad_make.tool in offered_names and gen < cfg.max_steps + spare
                            and time.monotonic() < deadline):  # fmt: skip
                        # live 02/12/2026: make_slides with « slides » as a string, refused, then « The tool is
                        # unavailable: I cannot complete this request ». The error and its example go back once, with
                        # a generation of its own; the model never ends on a validation error
                        make_retried = True
                        spare = max(spare, gen + 2 - cfg.max_steps)
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        retry = OFFICE_RETRY if bad_make.tool in ("edit_office_file", "run_office_script") else MAKE_RETRY
                        messages.append({"role": "tool", "content": retry.format(
                            tool=bad_make.tool, error=str(bad_make.error)[:600 if retry is OFFICE_RETRY else 400])})  # fmt: skip
                        gen += 1
                        continue
                    draft_why = "" if file_nudged or canvas or ctx.drafts or "draft_email" not in offered_names else (
                        self._draft_gap(content, ctx, history))
                    if draft_why and gen < cfg.max_steps - 1 and time.monotonic() < deadline:
                        # « Le brouillon est mis à jour » with no draft made, or « quelle adresse, quel objet ? »
                        # when a mail was asked: one reminder to make the draft (the card asks for the recipient)
                        file_nudged = True
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        messages.append({"role": "tool", "content": draft_why})
                        gen += 1
                        continue
                    inline_why = "" if inline_nudged or canvas or not history else inline_edit.gap(
                        _previous_answer(history), ctx.request, content)
                    if inline_why and gen < cfg.max_steps + spare and time.monotonic() < deadline - 10:
                        # « ajoute une colonne Statut » → « C'est fait » with no table, or the table with 4 of its 12
                        # rows: every change of an element shows the whole element again (continuity rule), once
                        inline_nudged = True
                        run.inline_edit = "sent_back"
                        spare = max(spare, gen + 2 - cfg.max_steps)
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        messages.append({"role": "tool", "content": inline_why})
                        gen += 1
                        continue
                    if (not run_nudged and not canvas and not af and "run_python" in offered_names
                            and not any(st.tool == "run_python" for st in run.steps)
                            and turnchecks.code_not_run(content, ctx.request)
                            and gen < cfg.max_steps + spare and time.monotonic() < deadline - 10):  # fmt: skip
                        # « génère en Python un QR code » answered with a program to copy (live 09/12/2026) while
                        # the remote computer is there: sent back once to run it; the model decides
                        run_nudged = True
                        spare = max(spare, gen + 3 - cfg.max_steps)
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        messages.append({"role": "tool", "content": turnchecks.RUN_IT_NUDGE})
                        gen += 1
                        continue
                    if (not blind_nudged and not canvas and turnchecks.blind_to_image(content, user)
                            and gen < cfg.max_steps + spare and time.monotonic() < deadline - 10):  # fmt: skip
                        # « Je ne peux pas voir le contenu de l'image … j'ai besoin du chemin du fichier » (live
                        # 07/12/2026) while the image's text is in the message: sent back once to work from it
                        blind_nudged = True
                        spare = max(spare, gen + 2 - cfg.max_steps)
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        messages.append({"role": "tool", "content": turnchecks.IMAGE_SEEN_NUDGE})
                        gen += 1
                        continue
                    # a plain give-up the retry ladder can take (persist.py: the model picks the rungs) goes to the
                    # ladder below; this path keeps the user's rejection, and the give-ups the ladder cannot take
                    handed = "" if attached or canvas else self._handed_back(content, run, plan, history)
                    laddered = not correcting and not refusal_nudged and (persist.gives_up(content) or handed) and \
                        not ladder.stop_reason()  # fmt: skip
                    gave_up = run.stop_reason == "answer" and not canvas and (
                        (refusal.insufficient(content) and not attached and not laddered and not af)
                        or (correcting and turnchecks.correction_replayed(
                            content, correction.previous_answer(history), req)))
                    # A correction to text in the conversation needs no new sources. Retry it even offline,
                    # without forcing a lookup or overriding the privacy guard.
                    revise = gave_up and correcting and (
                        run.privacy or attached or "web_search" not in self._allowed()
                        or not (any(name in correction.RESEARCH for name, _ in before_calls)
                                or any(s.tool in correction.RESEARCH for s in run.steps)))
                    if (gave_up and not correction_nudged and (revise or "web_search" in self._allowed())
                            and gen < cfg.max_steps + spare and time.monotonic() < deadline - 10):  # fmt: skip
                        correction_nudged = True
                        spare = max(spare, gen + 2 - cfg.max_steps)
                        if revise:
                            note = turnchecks.REVISE_NUDGE[run.lang]
                        else:
                            withdrawn.discard("web_search")
                            routed.discard("web_search")
                            note = correction.nudge(run.lang, correcting)
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        messages.append({"role": "tool", "content": note})
                        run.correction = "revise" if revise else "research"
                        gen += 1
                        continue
                    if gave_up:
                        # still nothing new after the retry: one short question with the user's own words as chips,
                        # never the internal sentence, never the rejected answer word for word
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        if revise:
                            content, run.chips = turnchecks.REVISE_QUESTION[run.lang], []
                        else:
                            content, run.chips = correction.clarify(req, history, run.lang, rejected=correcting)
                        run.correction = "clarified"
                    elif run.stop_reason == "answer" and not attached and refusal.LEAK.search(content or ""):
                        # a file attached: « les éléments fournis » are the user's own, the sentence stays (review 2)
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        content = refusal.strip_leak(content)
                    gather = "" if af or gave_up or canvas or run.stop_reason != "answer" or not history else (
                        self._gather_check(content, ctx, plan, history, run, gather_state))
                    if gather and gather != "replace" and run.gather_guard == "repeat" and not (
                            gen < cfg.max_steps + spare and time.monotonic() < deadline - 10):  # fmt: skip
                        gather = "replace"  # no budget left for a retry: the same text is still never sent twice
                    if gather == "replace":
                        # the second near-identical answer in a row: never sent again; one short precise question
                        content = self._no_repeat(ctx, history, run)
                    elif gather and gen < cfg.max_steps + spare and time.monotonic() < deadline - 10:
                        # owner report 04/12/2026: « fais pour tous les episodes » answered four times with the same
                        # « Ce que je vous demande : dates, épisodes, scores » block. The web tools are offered again
                        # (a false « no web » block is lifted) and the model is sent back once; it still decides
                        web = {"web_search", "read_page"} & self._allowed()
                        if ctx.search is not None and web:
                            withdrawn -= web
                            routed -= web
                            ctx.web_needless = False
                        spare = max(spare, gen + 2 - cfg.max_steps)
                        refusal_nudged = True  # one retry for the turn: the refusal check does not send it back again
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        messages.append({"role": "tool", "content": gather})
                        gen += 1
                        continue
                    if (
                        run.stop_reason == "answer"
                        and not refusal_nudged
                        and not canvas
                        and (persist.gives_up(content) or handed)
                        and not af  # agent-first: the give-up guard above sent the model back, no harness calls
                        and not self._ladder_stopped(ladder, run)
                    ):
                        # « je n'ai rien trouvé », « je ne peux pas produire le tableau sans les données » (live
                        # 04/12/2026, after one weak search or none): before it reaches the user, the harness tries
                        # again, on rungs the model chooses (persist.py), then sends it back once to answer with what
                        # was found. Legitimate refusals (safety, private data, the attached file) are left as they are
                        pairs = self._ladder(ladder, run, ctx, content, attached, deadline,
                                             fallback_ok=handed != "ask")  # fmt: skip
                        if pairs:
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check")
                            todo = [c for c, _ in pairs]
                            # the give-up is not kept: the next answer starts from the new results
                            messages.append({"role": "assistant", "content": "",
                                             "tool_calls": [{"type": "function", "function": dict(c)} for c in todo]})
                            queue, ok = [dict(c) for c in todo], 0
                            ladder_tags = [t for _, t in pairs]
                            auto_calls += len(queue)
                            names = {c["name"] for c in todo}
                            withdrawn -= names
                            routed -= names
                            ctx.ladder = True
                            gen += 1
                            spare = max(spare, gen + 1 - cfg.max_steps)  # the answer after the ladder
                            continue
                    if (
                        run.stop_reason == "answer"
                        and not refusal_nudged
                        and not ladder.rounds  # one sending-back mechanism per turn
                        and not canvas
                        and not af  # agent-first: only the give-up guard (agentfirst.gives_up) sends it back
                        and refusal.refuses(content, ctx.request)
                        and time.monotonic() < deadline - 10
                    ):
                        # « je ne peux pas générer de graphique », « je n'ai pas accès à votre bureau / à Internet »
                        # while Bird has the tool: the tools able to do it are offered again (even if this turn's
                        # routing had set them aside) and the model is sent back once; it still decides the call
                        capable = refusal.capable(self._allowed(), attached)
                        searched_down = any(s.tool == "web_search" and s.error for s in run.steps)
                        # the search itself failed this turn (« Search unavailable »): « je ne peux pas faire de
                        # recherche en ligne pour le moment » is then the truth it was asked to say, never a refusal
                        # to send back to the same failing engines (nor to the other tools)
                        hint = None if searched_down and refusal.about_web(content) else refusal.nudge(capable)
                        # an empty lookup in an agent without the web: its note already said what to say (« pas de
                        # fiche publique, et cet agent n'a pas la recherche web activée »); the other tools (a chart,
                        # statistics) cannot answer « qui est X », so no retry (audit 02/12/2026, F6)
                        if hint and "web_search" not in capable and any(
                                s.tool == "lookup_entity" and ((s.info or {}).get("found") == 0 or _lookup_down(s))
                                for s in run.steps):  # fmt: skip
                            hint = None
                        if refusal.refuses_task(content, ctx.request) and not ctx.attached:
                            # « Traduis en anglais : « … » » refused (« pas d'outil de traduction »): no tool does this,
                            # the ability is the model's own (live 02/12/2026, 2/2 runs)
                            hint, capable = refusal.task_nudge(ctx.request), set()
                        if hint:
                            refusal_nudged = file_nudged = True
                            # live 28/11/2026: « fais un graphe de la natalité » spent its steps on searches, then
                            # refused; the retry gets its own generations (a tool call and the answer after it)
                            spare = max(0, gen + 2 - cfg.max_steps)
                            withdrawn -= capable
                            routed -= capable
                            run.refusal_retry = True
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check")
                            messages.append(
                                {"role": "assistant", "content": parsed["content"],
                                 "reasoning_content": parsed["reasoning"]}
                            )  # fmt: skip
                            messages.append({"role": "tool", "content": hint})
                            gen += 1
                            continue
                    if (
                        run.stop_reason == "answer"
                        and not file_nudged
                        and not canvas
                        and not af  # agent-first: the chart shown is context; « pourquoi ? » after it is no edit
                        and ctx.prev_chart is not None
                        and "edit_chart" not in withdrawn
                        and not ctx.charts
                        and chartedit.leaked_chart(content) is None  # written as text: made into the chart below
                        and not content.rstrip().endswith("?")
                        and gen < cfg.max_steps - 1
                        and time.monotonic() < deadline
                    ):
                        # a change to the chart just shown, answered in words only (« c'est fait »): remind once
                        file_nudged = True
                        if stream is not None and stream.streamed and hooks.on_reset:
                            hooks.on_reset()
                        messages.append(
                            {"role": "assistant", "content": parsed["content"],
                             "reasoning_content": parsed["reasoning"]}
                        )  # fmt: skip
                        messages.append({"role": "tool", "content": EDIT_NUDGE})
                        gen += 1
                        continue
                    if (
                        run.stop_reason == "answer"
                        and not file_nudged
                        and not canvas
                        and "make_chart" not in withdrawn
                        and not af  # agent-first: no word of the request sends the model back for a chart
                        and chart_ask(ctx.request)
                        and not ctx.charts
                        and not _made_file(run, ctx)
                        and not content.rstrip().endswith("?")
                        # figures to draw: in the request, a result of this turn or the previous answer; with none,
                        # « envoyez-moi les valeurs » is the right answer (live 02/12/2026: reminded, it became « je
                        # n'ai pas de chiffres »)
                        and turnchecks.chart_data(
                            ctx.request, [str(m.get("content") or "") for m in messages[turn_at + 1:]
                                          if m.get("role") == "tool"],
                            " ".join(str(m.get("content") or "") + " " + str(m.get("memo") or "")
                                     for m in (history or [])[-1:]) if _followup(ctx.request) else "")
                        and gen < cfg.max_steps - 1
                        and time.monotonic() < deadline
                    ):
                        # a chart was asked and the model answered in text only: remind it once (same budget and
                        # flag as the file reminder, so at most one reminder per run)
                        file_nudged = True
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append(
                            {
                                "role": "assistant",
                                "content": parsed["content"],
                                "reasoning_content": parsed["reasoning"],
                            }
                        )
                        messages.append({"role": "tool", "content": chart_nudge(ctx.request, messages)})
                        gen += 1
                        continue
                    if (
                        run.stop_reason == "answer"
                        and (chart_ask(ctx.request) or ctx.prev_chart is not None)
                        and not ctx.charts
                        and not _made_file(run, ctx)
                        and not canvas
                        and chart_claim(content)
                        and chartedit.leaked_chart(content) is None
                    ):
                        if chartable and "make_chart" in self._allowed() and figures_in(content):
                            # « Voici le graphique : » over a correct table: the table stays (the harness draws it
                            # below), only the false lead-in goes
                            content = drop_sentences(content, _CHART_CLAIM_LINE) or content
                        elif ctx.prev_chart is not None:
                            content = NO_CHART_EDIT[run.lang]  # a change to the chart shown, with no new version of it
                            run.chips = []
                        else:
                            content = NO_CHART[run.lang]  # "Voici la courbe :" with no figures: say so, plainly
                            # a subject to look up (never a follow-up such as « refais-le en courbe »)
                            run.chips = [] if _followup(ctx.request) else chart_chips(ctx.request, run.lang)
                    if (
                        run.stop_reason == "answer"
                        and not checked
                        and not content.rstrip().endswith("?")
                        and gen < cfg.max_steps - 1
                        and time.monotonic() < deadline
                    ):
                        # one reminder for everything the answer still lacks: a requested deliverable, the reading
                        # of an attached file, the figures of the results, the user's language (no extra
                        # generation when all is in order)
                        why, reasons = self._final_check(tplan, run, ctx, content, messages, turn_at, offered_names)
                        if why:
                            checked, earlier = True, (content, reasons)
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check")
                            messages.append(
                                {"role": "assistant", "content": parsed["content"],
                                 "reasoning_content": parsed["reasoning"]}
                            )  # fmt: skip
                            messages.append({"role": "tool", "content": why})
                            gen += 1
                            continue
                    if (
                        lvl is not None
                        and run.stop_reason == "answer"
                        and getattr(cfg, "canvas_sink", None) is None  # files: the harness checks them (coderepair)
                        and rinfo.get("rounds", 0) < lvl.checks
                        and not lean
                        and not content.rstrip().endswith("?")
                        and gen < cfg.max_steps - 1
                        and deadline - time.monotonic() > 10
                    ):
                        # Mode Réflexion: the harness recomputes the answer's calculations and checks every point
                        # asked; anything wrong goes back to the model in one reminder that names it
                        verdict = reflex.verify(ctx.request, content, parsed["reasoning"], run.lang)
                        if not rinfo.get("checks"):
                            rinfo["checks"] = verdict.as_dict()
                        if not verdict.ok:
                            # what was found, for the evaluation (scripts/reflexion_eval.py); never sent to the page
                            rinfo.setdefault("issues", []).append(
                                {"calc": verdict.calc_wrong[:4], "missing": [p[:80] for p in verdict.missing[:4]]})
                            rinfo["rounds"] = rinfo.get("rounds", 0) + 1
                            rinfo["corrected"] = True
                            # what was sent back, each on its own: a missing point is never shown as a wrong calc
                            rinfo["calc_fixed"] = rinfo.get("calc_fixed", False) or bool(verdict.calc_wrong)
                            rinfo["points_fixed"] = rinfo.get("points_fixed", False) or bool(verdict.missing)
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check")
                            messages.append(
                                {"role": "assistant", "content": parsed["content"],
                                 "reasoning_content": parsed["reasoning"]}
                            )  # fmt: skip
                            messages.append({"role": "tool", "content": reflex.nudge(verdict, run.lang)})
                            gen += 1
                            continue
                        rinfo["rounds"] = lvl.checks  # all right: no more rounds
                    if (
                        lvl is not None
                        and lvl.key in figcheck.REPAIR_LEVELS
                        and figcheck.repair_enabled()
                        and run.stop_reason == "answer"
                        and getattr(cfg, "canvas_sink", None) is None
                        and "figures" not in rinfo
                        and not rinfo.get("corrected")  # one corrective round per turn: never a second one after it
                        and not content.rstrip().endswith("?")
                        and gen < cfg.max_steps - 1
                        and deadline - time.monotonic() > 15
                    ):
                        # « Zéro chiffre inventé » (figures.py), Faucon and above, behind its own flag
                        # (BIRD_FIGURES_REPAIR, off until measured live): a figure of the answer found in no tool
                        # result, file, card or calculation of this turn goes back to the model once, to be written
                        # as in its result, computed with a tool, or taken out; what is still unmatched after that is
                        # marked « non vérifié » on the page, never shown as verified. A check never costs the turn.
                        why = ""
                        try:
                            evidence = figcheck.evidence_of(messages, run.steps, ctx.widgets, (), run.lang)
                            report = figcheck.reconcile(content, evidence, run.lang) \
                                if figcheck.repair_evidence(evidence) else {"checked": 0, "unverified": 0, "items": []}
                            rinfo["figures"] = {"checked": report["checked"], "unverified": report["unverified"]}
                            why = figcheck.repair_nudge(report, run.lang)
                        except Exception:  # noqa: BLE001
                            logging.getLogger("bird.figures").exception("figure repair check failed")
                            rinfo["figures"] = {"checked": 0, "unverified": 0, "error": True}
                        if why:
                            rinfo["figures"]["sent_back"] = figcheck.unmatched(report)
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check")
                            messages.append(
                                {"role": "assistant", "content": parsed["content"],
                                 "reasoning_content": parsed["reasoning"]}
                            )  # fmt: skip
                            messages.append({"role": "tool", "content": why})
                            gen += 1
                            continue
                    unticked = [str(t.get("text") or "") for t in getattr(ctx, "todos", None) or []
                                if t.get("status") != "done"]
                    if (af and unticked and run.stop_reason == "answer" and "todo:unticked" not in run.notes
                            and getattr(cfg, "canvas_sink", None) is None and not content.rstrip().endswith("?")
                            and not deliveries.Batch(run.steps).evidence(ctx.files, expected).missing
                            and time.monotonic() < deadline - 20):  # fmt: skip
                        # the model's checklist still unticked beside its answer (production 18/12/2026: « Partiellement
                        # fait : Construire la présentation PowerPoint manque » under the delivered deck); a missing
                        # file has its own reminder above. Said once: the model ticks its list or says what is left
                        run.notes.append("todo:unticked")
                        spare = max(spare, gen + 3 - cfg.max_steps)
                        if stream is not None and stream.streamed and hooks.on_reset:
                            self._reset("check")
                        messages.append({"role": "assistant", "content": parsed["content"],
                                         "reasoning_content": parsed["reasoning"]})  # fmt: skip
                        messages.append({"role": "tool", "content": agentfirst.todo_left_note(unticked, run.lang)})
                        gen += 1
                        continue
                    if (
                        (rinfo.get("cut") or run.think_cut)
                        and run.stop_reason == "answer"
                        and getattr(cfg, "canvas_sink", None) is None
                        and not rinfo.get("cut_reviewed")  # once a turn, whichever generation was cut
                        and not content.rstrip().endswith("?")
                        and gen < cfg.max_steps + spare
                        and deadline - time.monotonic() > 20
                    ):
                        # the answer was forced out of a cut reasoning: one direct rewrite (never « OK »)
                        content = self._review(messages, parsed, content, run, rinfo, deadline)
                        parsed = {**parsed, "content": content}
                    if (
                        critic.draft
                        and run.stop_reason == "answer"
                        and selfcheck.keeps(critic.draft, content, worked=len(run.steps) > critic_steps)
                    ):
                        # the rewrite asked by the self-check came back empty or as a stub: the draft is the answer
                        content, critic.kept, critic.closed = critic.draft, True, True
                        parsed = {**parsed, "content": content}
                        if stream is not None and hooks.on_reset and hooks.on_token:
                            self._reset("check")
                            hooks.on_token(brandguard.check(content, *(self._brand or (run.lang, "")))[0])
                    if (
                        critic.open()
                        and run.stop_reason == "answer"
                        and getattr(cfg, "canvas_sink", None) is None  # a canvas turn is judged on its document
                        # the harness did the work and its card shows it: the summary is not judged against the bare
                        # request (live 11/12/2026: « prix moyen » found missing, a web search, then « je n'ai pas
                        # de prix moyen à donner » under the card that held it)
                        and not getattr(self, "_summing_up", False)
                        and not run.chips
                        # a draft that ends on a question is judged too when the turn worked or the request is a
                        # task: « peux-tu préciser la période ? » after « les 5 dernières années » is no answer (live
                        # 07/12/2026). A bare question to a bare message stays the model's
                        and (not turnchecks.bare_question(content) or bool(run.steps) or len(ctx.request.split()) >= 8)
                        and deadline - time.monotonic() > selfcheck.MIN_LEFT_S
                        # agent vs Qwen Code (live 11/12/2026, J3): an honest « je ne peux pas » after three sources
                        # were down is the answer; the review never sends it back for the deliverable it cannot fill
                        and not (af and agentfirst.honest_stop(content, ctx.request, run.steps))
                    ):
                        # Auto-vérification (selfcheck.py): the model re-reads its draft against the request in one
                        # short structured call and names what is wrong; the draft then goes back once per round,
                        # with the web tools offered again when it says another search could still find the answer
                        can_web = (ctx.search is not None and "web_search" in self._allowed()
                                   and not getattr(run, "privacy", False))  # fmt: skip
                        critic.asked += 1
                        verdict_c = selfcheck.judge(self.llm, self.tok, ctx.request, content, steps=run.steps,
                                                    lang=run.lang, can_search=can_web, deadline=deadline,
                                                    cache_salt=cfg.cache_salt,
                                                    seen=selfcheck.context(
                                                        history, bool(attached or ctx.attached), run.lang,
                                                        selfcheck.echo(content, user.replace(ctx.request, " ", 1)
                                                                       if ctx.request != user else ""),
                                                        standing=self._standing_lines(history, ctx.request,
                                                                                      run.lang)))  # fmt: skip
                        if verdict_c.usage:
                            run.usage.append({**verdict_c.usage, "kind": "selfcheck"})
                        critic.skipped = verdict_c.why if verdict_c.source != "model" else ""
                        if verdict_c.source == "model":
                            rinfo["reviewed"] = True
                        if not verdict_c.ok and not critic.stalled(verdict_c):
                            critic.note(verdict_c, content)
                            critic_steps, redo = len(run.steps), True
                            rinfo["review_changed"] = True
                            if verdict_c.action == "search":
                                web = {"web_search", "read_page"} & self._allowed()
                                withdrawn -= web
                                routed -= web
                                ctx.web_needless = False
                            # the round has its own generations: a search and the answer after it, or the rewrite
                            spare = max(spare, gen + (3 if verdict_c.action == "search" else 2) - cfg.max_steps)
                            if stream is not None and stream.streamed and hooks.on_reset:
                                self._reset("check", {"action": verdict_c.action,
                                                      "missing": [m[:60] for m in verdict_c.missing[:4]]})  # fmt: skip
                            pairs = (self._critic_search(verdict_c, ladder, run, ctx, content, attached, deadline)
                                     if verdict_c.action == "search" else [])  # fmt: skip
                            if pairs:
                                # « cherche encore » is not left to the model: the harness runs the searches for
                                # the missing items now, and the model answers from all the results (live
                                # 06/12/2026: one search, one year out of five, « relance la recherche »)
                                todo = [c for c, _ in pairs]
                                messages.append({"role": "assistant", "content": "",
                                                 "tool_calls": [{"type": "function", "function": dict(c)}
                                                                for c in todo]})  # fmt: skip
                                queue, ok = [dict(c) for c in todo], 0
                                ladder_tags = [t for _, t in pairs]
                                auto_calls += len(queue)
                                names = {c["name"] for c in todo}
                                withdrawn -= names
                                routed -= names
                                ctx.ladder, critic.searching, critic.last = True, True, verdict_c
                                gen += 1
                                continue
                            messages.append(
                                {"role": "assistant", "content": parsed["content"],
                                 "reasoning_content": parsed["reasoning"]}
                            )  # fmt: skip
                            messages.append({"role": "tool", "content": selfcheck.nudge(verdict_c, run.lang)})
                            gen += 1
                            continue
                        critic.closed = True  # good to send (or the same issues again): no more rounds
                    break
                if gen >= cfg.max_steps + spare - 1:
                    # the last allowed generation still asks for tools: they are not run. Generations granted past
                    # max_steps (``spare``: a retry, a program to fix) are allowed ones: their calls run
                    run.stop_reason = "max_steps"
                    break
                replay = [c for c in calls if correcting and correction.replays(c["name"], _args_of(c), before_calls)]
                if replay and not correction_nudged and gen < cfg.max_steps - 1 and time.monotonic() < deadline:
                    # the very call the rejected answer came from (« directive pay gap » searched again after « pas du
                    # tout, c'est … »): told once, the model rewrites its query or asks one short question
                    correction_nudged = True
                    spare = max(spare, gen + 2 - cfg.max_steps)
                    messages.append(
                        {"role": "assistant", "content": parsed["content"], "reasoning_content": parsed["reasoning"],
                         "tool_calls": [{"type": "function", "function": dict(c)} for c in calls]}
                    )  # fmt: skip
                    for c in calls:
                        messages.append({"role": "tool", "content": correction.replayed(c["name"], run.lang) if c in replay
                                         else "Not run: rewrite the rejected call first."})  # fmt: skip
                    run.correction = "replay_refused"
                    gen += 1
                    continue
                if replay:  # told already, the same call again: never run, never the rejected answer replayed
                    run.stop_reason = "answer"
                    content, run.chips = correction.clarify(req, history, run.lang)
                    run.correction = "clarified"
                    break
                keys = [repair.canonical(c["name"], c["arguments"]) for c in calls]
                if len(set(keys)) < len(keys):  # the same call written twice in one generation: it runs once
                    uniq = dict(zip(keys, calls, strict=True))
                    keys, calls = list(uniq), list(uniq.values())
                reps.step(keys)
                if reps.stop():  # the same program or command written STOP_AT times in a row (repeats.py)
                    run.stop_reason = "loop"
                    break
                ladder_owns = reps.exempt(keys)  # a stateful runner call repeated: the ladder decides, not one strike
                # the very call already done: only that call is refused
                again = [k in seen and k not in ladder_owns for k in keys]
                # One reminder per distinct document call. Never store another
                # copy of the document in the checkpoint or replay a write.
                duplicates = [(c["name"], k) for c, k, a in zip(calls, keys, again, strict=True) if a]
                repeated_writes = {hashlib.sha256(k.encode("utf-8", "surrogatepass")).hexdigest() for name, k in duplicates
                                   if name in _DOCUMENT_WRITERS}
                other_repeat = any(name not in _DOCUMENT_WRITERS for name, _ in duplicates)
                if all(again):
                    if (not other_repeat or nudged) and repeated_writes <= writer_reminders:
                        run.stop_reason = "loop"  # the same call with the same arguments again, after a reminder
                        break
                    # A small model sometimes repeats a call it already made. Tell it once, withdraw that tool for
                    # the rest of the run (so the next generation must use the result), then go on. A test, a command
                    # or a file read stays offered: after a change it is new work again (RERUN_AFTER_WORK)
                    writer_reminders.update(repeated_writes)
                    nudged |= other_repeat
                    withdrawn.update(c["name"] for c in calls if c["name"] not in RERUN_AFTER_WORK | _DOCUMENT_WRITERS)
                    messages.append(
                        {
                            "role": "assistant",
                            "content": parsed["content"],
                            "reasoning_content": parsed["reasoning"],
                            "tool_calls": [{"type": "function", "function": dict(c)} for c in calls],
                        }
                    )
                    for c, k in zip(calls, keys, strict=True):
                        recall = f" Its result: {memory[k]}." if k in memory else ""
                        messages.append({"role": "tool", "content": SAME_CALL.format(name=c["name"], recall=recall)})
                    gen += 1
                    continue
                if any(again):  # new calls and a repeat in one generation: the new ones run, the repeat is refused
                    writer_reminders.update(repeated_writes)
                    nudged |= other_repeat
                    withdrawn.update(c["name"] for c, a in zip(calls, again, strict=True)
                                     if a and c["name"] not in RERUN_AFTER_WORK | _DOCUMENT_WRITERS)  # fmt: skip
                written = [*calls, *({"name": str(x.get("name") or ""), "arguments": x.get("arguments")
                                      if isinstance(x.get("arguments"), dict) else {}} for x in over)]  # fmt: skip
                messages.append(
                    {
                        "role": "assistant",
                        "content": parsed["content"],
                        "reasoning_content": parsed["reasoning"],
                        "tool_calls": [{"type": "function", "function": dict(c)} for c in written],
                    }
                )
                queue, ok = [dict(c, _again=True) if a else dict(c) for c, a in zip(calls, again, strict=True)], 0
                queue += [dict(x, _over=True) for x in written[len(calls) :]]
                gen += 1
            # ---- run the tool calls of generation gen-1
            paused = False
            while queue:
                c = queue[0]
                fixes = pre_notes.pop(0) if pre_notes else []
                if c.get("_again") or c.get("_over"):
                    # the repeated call of a generation that also made new ones, or a call past the per-step cap:
                    # never run, never silent; its own short result, in the order the calls were written
                    queue.pop(0)
                    key = repair.canonical(c["name"], c["arguments"])
                    recall = f" Its result: {memory[key]}." if key in memory else ""
                    messages.append({"role": "tool", "content": SAME_CALL.format(name=c["name"], recall=recall)
                                     if c.get("_again") else OVER_CAP["en" if run.lang == "en" else "fr"].format(
                                         n=cfg.max_calls_per_step, name=c["name"])})  # fmt: skip
                    continue
                skip = "" if auto_calls else self._needless(c, ctx, run)
                if (completing and not forced and c["name"] not in remaining_writers()
                        and not (c["name"] == "todo_write" and ctx.todos)):
                    # A second writer in the same response can already have been satisfied. Do not
                    # execute an unrelated action even when a model ignores the reduced catalogue.
                    skip = "Not run. Only make the remaining requested files. Keep everything already delivered."
                if not skip:
                    # Check when executing, not when planning: an earlier write in this batch may have failed.
                    skip = deliveries.retitled_copy(c, ctx, run.steps)
                if skip:
                    # A needless action gets a short result, no step and no error card.
                    queue.pop(0)
                    ok += 1
                    seen.add(repair.canonical(c["name"], c["arguments"]))  # the same short result every time
                    messages.append({"role": "tool", "content": skip})
                    ctx.skipped = [*getattr(ctx, "skipped", []), str(c["name"])]
                    continue
                rkey = repair.canonical(c["name"], c["arguments"]) if reps.on and c["name"] in repeats.STATEFUL else ""
                if rkey and reps.held(rkey):  # HOLD_AT or more in a row: not run, the model is told to answer now
                    queue.pop(0)
                    ok += 1
                    messages.append({"role": "tool", "content": reps.hold_text(rkey)})
                    continue
                if (c["name"] in routed and not auto_calls and not correcting and not getattr(run, "privacy", False)
                        and followup.same_subject(follow_ctx, c["name"], c["arguments"])):  # fmt: skip
                    # the model re-asks the previous turn's card on its own subject (« elle a eu des enfants ? »
                    # after Marie Curie, live 07/12/2026: refused twice as « not offered », then a give-up): the
                    # follow-up is its decision, grounded in the turn's memo; the route was only a hint
                    routed.discard(c["name"])
                    routed -= {"web_search", "read_page"}  # what the card does not say, the web may
                step, result = self._call(c["name"], c["arguments"], gen - 1, run, ctx, side_effects, forced, routed,
                                          pre_notes=fixes)  # fmt: skip
                forced = None
                if auto_calls:
                    step.info["auto"], auto_calls = True, auto_calls - 1  # each prefilled call (up to two)
                    if ladder_tags:  # a rung of the retry ladder: « Ce que Bird a fait » names its action
                        step.info.update(ladder_tags.pop(0))
                if step.decision == "pause":
                    paused = True
                    break
                if picture_task in ("new", "reuse", "unavailable") and step.tool == "generate_image" and step.decision != "rejected":
                    ctx.await_illustration = False
                    routed.add("generate_image")
                    withdrawn.add("generate_image")
                elif (picture_task == "illustrated" and step.tool == "generate_image" and step.decision != "rejected"
                      and 1 + sum(s.tool == "generate_image" and s.decision != "rejected" for s in run.steps)
                      >= ILLUSTRATED_MAX):  # this step joins run.steps below
                    routed.add("generate_image")  # a file's pictures: a few, never a gallery billed by accident
                    withdrawn.add("generate_image")
                queue.pop(0)
                if af and step.tool == "create_in_canvas" and not step.error:
                    queue = []  # the canvas writes the deliverable: nothing else of this generation runs
                # a command of the console is a small step of one piece of work: the first ones are not counted as
                # actions (Config.max_console_commands), so Bird can look, act and check without using the turn up
                free = step.tool == "run_command" and \
                    sum(st.tool == "run_command" for st in run.steps) < getattr(cfg, "max_console_commands", 0)
                side_effects += step.decision in ("allow", "confirmed") and not free and (
                    step.tool in guard.SIDE_EFFECT_TOOLS or (step.tool in self.extras and not self.extras[step.tool].read_only))
                ok += step.decision != "rejected"
                # a result that carries pictures (toolresult.ToolResult: a screenshot, a render), kept before the
                # text is cut to the budget; the chat route sends them to a model that sees, under its image budget
                shots = toolresult.images_of(result) if step.decision != "rejected" else []
                if budget < 200 and step.tool in READ_TOOLS and step.decision != "rejected":
                    # nothing more can be given to the model: it is told so, once, instead of « [truncated] » alone,
                    # and the reading tools leave (before: pages fetched and generations spent for nothing)
                    shots = []  # do not forward untrusted images stripped of their source and warning
                    result = "Reading budget spent: nothing more can be read. Answer now from the results above."
                    withdrawn.update(READ_TOOLS)
                elif (af and budget < 200 and len(result) > budget
                      and step.tool in _DOCUMENT_WRITERS | {"write_file", "edit_file"}):
                    # An exhausted reading budget used to return the same "[truncated]" for a
                    # rejected write and a successful one. Report status only, no output or image.
                    shots = []
                    if step.error or step.decision not in ("allow", "confirmed"):
                        result = "This action failed or was refused. Do not claim success or repeat the same call."
                    else:
                        result = ("This action completed. Do not repeat it. Output details are unavailable. "
                                  "Do not claim the result was verified.")
                else:
                    # agent vs Qwen Code: a program's output keeps its head AND its tail (the error is at the end)
                    cut = guard.truncate_both if (step.tool in _CODE_TOOLS and getattr(ctx, "agent_first", False)) \
                        else guard.truncate  # fmt: skip
                    limit = min(cfg.max_result_chars, budget)
                    if af and step.tool in _CODE_TOOLS and step.decision != "rejected":
                        # the window fitting makes room by shortening the older steps (_fit_window): the newest
                        # command's output always keeps its two ends. Before, once the run's results had used
                        # max_context_chars, every command answered « [truncated] » alone and the model, blind, ran
                        # more commands until the turn ended with nothing (test_agent_window_overflow.py)
                        limit = max(limit, min(cfg.max_result_chars, 2 * SHRUNK_RESULT))
                    result = cut(result, limit)
                if (af and step.tool == "lookup_entity" and not step.error and getattr(ctx, "office_subject", "")
                        and (step.info.get("widget") or {}).get("type") == "entity"):
                    # Append trusted directions after the wrapped external article. No article text enters this note.
                    image = step.info["widget"].get("image")
                    page = image.get("page") if isinstance(image, dict) else None
                    photos = getattr(ctx, "office_photos", None) or []
                    photo = next((f"img{i}" for i, m in enumerate(photos, 1)
                                  if page and getattr(m, "source", "") == page), "")
                    if ctx.office_subject == "make_deck":
                        result += ("\n(Bird: check which requested points this source actually supports. "
                                   "If evidence is missing, consult permitted sources before calling make_deck. "
                                   + (f'Use d.cover(image="{photo}") only if this entry is the cover subject. '
                                      if photo else "")
                                   + "Match the requested depth. Show evidence under each finding, such as a "
                                   "documented example or figures in context, and explain its significance. "
                                   "Do not invent missing facts. Include source= on factual slides, "
                                   "notes= for extra context. Finish with d.save(sources_slide=False) to keep "
                                   "references in notes unless a separate sources slide is requested.)")
                    else:
                        from birds.harness import docrender

                        short = docrender.pages_asked(req) == 1
                        result += ("\n(Bird: make_word. Answer the requested question. "
                                   + ("One page with sources, kind='memo', 120–180 words. " if short else "")
                                   + (f'Use d.lead(text, image="{photo}") if this entry fits the introduction. '
                                      if photo else "")
                                   + "Use source= for references. Avoid copying or repeating facts. End with d.save().)")
                if rkey and reps.note(rkey):  # 3-7 identical calls in a row: it ran, the ladder's reminder follows
                    result += "\n\n" + reps.note(rkey)
                budget = max(0, budget - len(result))
                step.chars, step.result = len(result), result[:200]
                run.steps.append(step)
                if hooks.on_step_end:
                    hooks.on_step_end(len(run.steps) - 1, step)
                messages.append({"role": "tool", "content": str(result), **({"images": shots} if shots else {})})
                key = repair.canonical(c["name"], c["arguments"])
                self._remember(step, result, run, memory, key)
                self._mark(seen, key, step, step.tool in self.extras and not self.extras[step.tool].read_only)
                if af and step.tool == "read_file":
                    if shots and not step.error:
                        visual_reads.add(key)
                    else:
                        visual_reads.discard(key)
                if step.tool == "generate_image" and (step.info.get("widget") or {}).get("state") == "ok":
                    # The exact same script can now resolve a previously missing image. Only failed
                    # builds may run again. A successful build, a refusal or a quota card changes nothing.
                    for failed_build in run.steps:
                        if failed_build.tool in ("make_word", "make_deck") and failed_build.error and failed_build.decision == "allow":
                            seen.discard(repair.canonical(failed_build.tool, failed_build.arguments))
                if step.tool == "run_python" and step.decision != "rejected":
                    from birds.harness import pyfix

                    if 0 < int(getattr(ctx, "_py_failures", 0) or 0) < pyfix.MAX_FAILURES:
                        # the program failed and the result says where and why (pyfix): one more generation to fix
                        # it and run it again, then one to answer; bounded by pyfix.MAX_FAILURES failed runs
                        spare = max(spare, gen + 2 - cfg.max_steps)
                if step.tool == "run_python" and step.decision != "rejected" and "run_command" in self._allowed():
                    # Bird ran a program on its remote computer: it may go on working there in the console (look at
                    # what was written, check a result, fix and run again) for the rest of the turn
                    withdrawn.discard("run_command")
                    routed.discard("run_command")
                if web_after_empty_card(step, ctx, self._allowed()):
                    # « qui est Arthur Dubrou » (live 02/12/2026): no encyclopedia entry, and the routing had set the
                    # web aside; the search is offered again for the next generation (else the model wrote « je n'ai
                    # pas accès à un moteur de recherche »)
                    withdrawn -= {"web_search", "read_page"}
                    routed -= {"web_search", "read_page"}
                if step.tool == "lookup_entity":
                    # no card of the name asked (none, a namesake, another name, Wikipedia down): the harness runs
                    # the web search itself, the exact name in quotes (person.py); its note follows the wrapped data
                    query = "" if af else auto_web_query(step, ctx, self._allowed(), run, person_key)
                    if query:
                        person_auto = [{"name": "web_search", "arguments": {"query": query}}]
                        person_key = repair.canonical("web_search", person_auto[0]["arguments"])
                        if (step.info or {}).get("person") or (step.error and _person_words(step, ctx)):
                            ctx.person_web = str((step.info or {}).get("asked") or step.arguments.get("name") or "")
                    messages[-1]["content"] += lookup_note(step, ctx, self._allowed(), run.lang, query)
                elif person_key and ctx.person_web and step.tool == "web_search" and step.info.get("auto") and \
                        repair.canonical(c["name"], c["arguments"]) == person_key:  # fmt: skip
                    from birds.harness import person

                    if step.error:  # the search failed: never « answer from what you know » about a person
                        messages[-1]["content"] += person.web_down_note(ctx.person_web, run.lang, ctx.request,
                                                                        _missed_kind(run.steps))
                    else:
                        messages[-1]["content"] = person.defang(messages[-1]["content"]) + person.web_note(
                            ctx.person_web, list(step.info.get("seen") or []), str(step.info.get("backend") or ""),
                            run.lang, ctx.request, _suggested(run.steps), _missed_kind(run.steps))  # fmt: skip
                if not queue and person_auto:
                    # the search runs in this same step, as a call of its own the UI shows tagged « auto »
                    messages.append({"role": "assistant", "content": "",
                                     "tool_calls": [{"type": "function", "function": dict(x)} for x in person_auto]})
                    queue, person_auto = list(person_auto), []
                    auto_calls += len(queue)
                    withdrawn -= {"web_search", "read_page"}
                    routed -= {"web_search", "read_page"}
            if af and getattr(run, "canvas_ask", None) and not paused:
                run.stop_reason, content = "canvas", ""  # birds/web/backends.py runs the canvas with it
                break
            if not paused and ctx.ladder and not queue and messages and messages[-1]["role"] == "tool":
                # the ladder's results are in: the model answers with its best effort (persist.NOTE)
                ctx.ladder, ladder_tags = False, []
                if critic.searching:  # a self-check round: the complete answer, item by item, from all the results
                    critic.searching = False
                    messages[-1]["content"] += selfcheck.after_search(critic.last, persist.summary(ladder, "en"))
                else:
                    messages[-1]["content"] += persist.note(ladder, run.lang)
                run.persist = ladder.as_dict()
            if not paused and taskplan.active(tplan) and messages and messages[-1]["role"] == "tool":
                # the checklist, ticked from what really happened, after the last result of the step
                shown = self._plan_event(tplan, run, ctx, "", offered_names=self._offered(withdrawn))
                messages[-1]["content"] += taskplan.progress(shown)
            if paused:
                run.stop_reason = "confirm"
                run.pending = {"tool": step.tool, "arguments": step.arguments}
                run.state = {
                    "v": 1,
                    "lang": run.lang,
                    "thinking": thinking,
                    "messages": toolresult.without_images(messages),  # pictures are never kept in a state
                    # Let the model explicitly request lost previews again under
                    # the original conversion budget. Never replay a writer.
                    "seen": sorted(seen - visual_reads),
                    "reopened_reads": sorted(reopened_reads),
                    "writer_reminders": sorted(writer_reminders),
                    "batch_retry": batch_retry,
                    "queue": queue,
                    "budget": budget,
                    "side_effects": side_effects,
                    "bad_streak": bad_streak,
                    "nudged": nudged,
                    "file_nudged": file_nudged,
                    "withdrawn": sorted(withdrawn),
                    "repeats": reps.state(),
                    "routed": sorted(routed),
                    "found": ctx.found,
                    "request": ctx.request,
                    "message": ctx.message,
                    "used": ctx.used,
                    "fetched": ctx.fetched,
                    "charts": ctx.charts,
                    "images": ctx.images,
                    "widgets": ctx.widgets,
                    "attached": ctx.attached,
                    "gen": gen,
                    "ok": ok,
                    "content": content,
                    "flagged": run.flagged,
                    "reasoning": run.reasoning,
                    "steps": [asdict(s) for s in run.steps],
                    "usage": run.usage,
                    "sources": ctx.sources,
                    "drafts": ctx.drafts,
                    "files": ctx.files,
                    "generated_pictures": ctx.generated_pictures,
                    "picture_task": picture_task,
                    "bytes_fetched": ctx.bytes_fetched,
                    "plan": taskplan.item_dicts(tplan),
                    "checked": checked,
                    "notes": run.notes,
                    "memory": memory,
                    "reflexion": lvl.key if lvl is not None else None,
                    "rx": rinfo,
                    **({"af": True, "deferred": sorted(getattr(ctx, "deferred", None) or set()),
                        "deferred_all": list(getattr(self, "_deferred_all", None) or []),
                        "todos": list(getattr(ctx, "todos", None) or []), "af_hinted": af_hinted,
                        "af_rounds": af_rounds, "expected_formats": list(expected), "completing_files": completing,
                        "slide_renders": getattr(ctx, "_slide_renders", 0),
                        "af_facts": agentfirst.facts_state(ctx),
                        "af_office": list(getattr(ctx, "office_reports", None) or [])} if af else {}),
                }
                break
            bad_streak = 0 if ok else bad_streak + 1
            if (af and bad_streak == 2 and "office:redirect" not in run.notes and run.steps
                    and run.steps[-1].decision == "rejected" and any(
                        run.steps[-1].error == agentfirst.writer_help(name) for name in agentfirst.native_writers(ctx).values())):
                # The model can ask for both old routes before switching to the native writer.
                # Grant exactly one more generation, never a successful step or a fabricated deliverable.
                run.notes.append("office:redirect")
                bad_streak = 1
            if (bad_streak >= 2 and not stuck_searched and getattr(cfg, "canvas_sink", None) is None
                    and time.monotonic() < deadline - 15):
                # two refused calls in a row (a tool not offered, arguments it could not fix): the model said what it
                # is after, so before the turn ends on « invalid calls » the harness looks that subject up on the web
                # itself, once, and the model answers from the results (live 07/12/2026: « Je ne dispose pas de cette
                # information » after two refused lookups, with the web one call away)
                stuck_searched = True
                q = self._stuck_query(run, ctx, messages)
                if q:
                    todo = {"name": "web_search", "arguments": {"query": q}}
                    messages.append({"role": "assistant", "content": "",
                                     "tool_calls": [{"type": "function", "function": dict(todo)}]})  # fmt: skip
                    queue, ok, bad_streak = [todo], 0, 0
                    auto_calls += 1
                    withdrawn -= {"web_search", "read_page"}
                    routed -= {"web_search", "read_page"}
                    gen += 1
                    spare = max(spare, gen + 1 - cfg.max_steps)
                    continue
            if bad_streak >= 2:
                run.stop_reason = "invalid_tool_calls"  # one retry after a malformed step, not more
                break

        # the self-check sent Bird back to search and new results came in before the loop ran out: they are worth one
        # last answer written from them (the salvage below), the draft only if that fails
        found_more = (critic.draft and len(run.steps) > critic_steps and run.stop_reason in _SALVAGE
                      and deadline - time.monotonic() > 8)  # fmt: skip
        if found_more:
            content = ""
        elif critic.draft and run.stop_reason not in ("answer", "confirm"):
            # the rewrite asked by the self-check never arrived whole (cut, timed out, lost in tool calls): the
            # complete draft is delivered, never a fragment nor a generic line
            content, run.stop_reason, run.partial, critic.kept = critic.draft, "answer", False, True
        # a timeout too, when the endpoint's own per-call limit ended a generation and the turn still has time
        salvage = (
            (run.stop_reason in _SALVAGE or run.stop_reason == "timeout")
            and not (content or "").strip()
            and deadline - time.monotonic() > 8
        )
        if salvage:
            # The loop ended without a usable answer (tool calls that kept failing, the step budget, an empty or
            # broken output). Before giving up, one last generation with no tools and no reasoning: answer with what
            # was gathered. Cheap, and far better than a generic "could not answer".
            last, used = self._last_answer(messages, run.lang, deadline, run.notes, turn_at=turn_at, run=run)
            if used:  # the last generation counts in the receipt like any other
                run.usage.append(
                    {
                        k: used.get(k)
                        for k in ("prompt_tokens", "completion_tokens", "cached_tokens", "seconds", "busy_seconds", "finish_reason")
                        if k in used
                    }
                )
            if last:
                content, run.stop_reason, run.salvaged = last, "answer", True
                if self._new_code_page() and (used or {}).get("finish_reason") == "length":
                    # The final tool-free attempt has the same file contract. It can be cut too.
                    part = {"content": last, "reasoning": ""}
                    part, end, more = self._continue_cut(messages, [], part, used, run, deadline)
                    content = guard.redact(part["content"])
                    if rinfo and more:
                        rinfo["continued"] = rinfo.get("continued", 0) + more
                    if end.get("finish_reason") == "length" or not self._page_complete(content):
                        run.stop_reason = "length"
        if found_more and not (content or "").strip():
            content, run.stop_reason, run.partial, critic.kept = critic.draft, "answer", False, True
        if run.stop_reason == "answer":
            content = placeholders_out(content)
        if (run.stop_reason == "answer" and chartable and not ctx.charts and "make_chart" in self._allowed()
                and getattr(cfg, "canvas_sink", None) is None):
            # a chart was asked and the model answered with a table or a list of figures instead of drawing it:
            # the harness draws that table (make_chart checks where the numbers come from and tags them)
            found = figures_in(content)
            if found:
                step, _ = self._call("make_chart", chart_call(ctx.request, found, run.lang, lead_title(content)),
                                     gen, run, ctx, 0, None)  # fmt: skip
                step.info = {**(step.info or {}), "auto": True}
                run.steps.append(step)
                if hooks.on_step_end:
                    hooks.on_step_end(len(run.steps) - 1, step)
        if run.stop_reason == "answer" and earlier is not None:
            content = strip_rewrite_lead(content)  # « Here is the same answer, now entirely in English: »
            if _META_ACK.match(content.strip()):
                content = earlier[0]  # a comment on the reminder is no answer: the earlier one stays
            content = (
                taskplan.merged(earlier[0], content, earlier[1]) if detect_lang(earlier[0]) == run.lang else content
            )
        if tplan and run.stop_reason != "confirm":
            final = self._plan_event(tplan, run, ctx, content, offered_names=self._offered(withdrawn), final=True)
            if not taskplan.active(tplan):
                run.plan = None
            elif final is not None:
                run.plan = taskplan.to_dict(final, run.lang, final=True)
        if rinfo:
            if run.stop_reason == "answer" and rinfo.get("checks") and rinfo.get("corrected"):
                rinfo["checks"] = {**rinfo["checks"], **{k: v for k, v in reflex.verify(
                    ctx.request, content, "", run.lang).as_dict().items() if k in ("calc_wrong", "missing")}}  # fmt: skip
                rinfo["checks"]["fixed"] = True
            if critic.asked:
                rinfo["critic"] = critic.public()
                if critic.issues:  # what was named, for the evaluation (scripts/reasoning_scenarios.py); never shown
                    rinfo.setdefault("issues", []).extend({"selfcheck": i[:4]} for i in critic.issues)
            all_reasoning = "\n".join(reasonings)
            rinfo["think_chars"] = rinfo.get("think_chars", 0) + len(all_reasoning)
            rinfo["summary"] = (reflex.summary(all_reasoning, run.lang, drafted=bool(ctx.drafts)) if all_reasoning
                                else rinfo.get("summary", []))
            # The canvas contains the actual files. Never pass its discarded HTML/CSS draft off as a recap.
            if self._new_code_page() and (run.think_cut or reflex.has_code_draft(all_reasoning)):
                rinfo["summary"] = []
            run.reflexion = rinfo
        if (run.stop_reason == "answer" and content and getattr(cfg, "canvas_sink", None) is None
                and chartedit.chart_turn(ctx.request, content, ctx.prev_chart, bool(ctx.charts))):
            # last, after any merge with an earlier draft: a chart written as text is never what is shown. Only on a
            # turn about a chart (asked, the chart shown being changed, or the memo syntax itself): a code answer
            # with « {"labels": …, "values": …} » is the user's code, never a chart
            content = self._leaked_chart(content, history, gen, run, ctx)
        if run.stop_reason == "answer" and content and getattr(ctx, "web_needless", False) and not any(
                s.tool == "web_search" and not s.error for s in run.steps):  # fmt: skip
            content = turnchecks.drop_web_disclaimers(content)  # « Un haïku simple, sans recherche : » → the haïku
        if run.stop_reason == "answer" and content:
            # « cest quoi un maine coon » → « Attention au piège : … n'est pas un animal sauvage »: a premise nobody
            # stated, corrected with invented filler (owner report 02/12/2026); only on a plain question or lookup
            content = turnchecks.drop_invented_caveats(content, ctx.request)
        if (run.stop_reason == "answer" and content and ctx.search is not None and "web_search" in self._allowed()
                and turnchecks.asks_public_data(content, ctx.request, history,
                                                bool(plan is not None and plan.active and plan.decision.needs_web))):  # fmt: skip
            # « Je peux préparer un tableau … si vous me donnez les dates. » (live 04/12/2026): an offer Bird cannot
            # keep as worded when it can look the data up itself; the next-step chips offer the search instead
            content = turnchecks.drop_data_offer(content)
        if af and getattr(ctx, "todos", None) and run.stop_reason != "confirm":
            run.plan = agentfirst.todo_plan(ctx.todos, run.lang, final=True)  # the model's own checklist, as it left it
            evidence = deliveries.Batch(run.steps).evidence(ctx.files, expected)
            if (not getattr(cfg, "canvas_sink", None) and evidence.missing
                    and run.plan["done"] == run.plan["total"]):
                # The model owns its tasks. Keep them intact, but do not display a clean bill of
                # health beside a failed delivery. Only use the static, translated format labels.
                run.plan["partial"] = True
                run.plan["missing"] = [taskplan.KINDS[k][2 + (run.lang == "en")] for k in evidence.missing]
                if hooks.on_plan:
                    hooks.on_plan(run.plan)
        if run.stop_reason == "answer":
            if ctx.person_web and content:
                # an answer about a person with no encyclopedia entry, from the web: no phone number, street address
                # or email the user did not write (person.scrub; the note asked for public professional facts only)
                from birds.harness import person

                content, _cut = person.scrub(content, ctx.said)
            # a citation template's token the model copied (« [n] », « [ ] », « [source] »: live 04/12/2026, « Je
            # n'ai rien trouvé de fiable sur « george brassen » [n] ») names no source: it never reaches the user
            from birds.web.citations import strip_placeholders

            # (a whole JSON answer is data and is left alone there; « [Brassens](url) est né [n]. » is prose)
            content, _tokens = strip_placeholders(content)
            # last: the brand guard (brandguard.py): no base model, hardware or self-deprecation said as Bird's own,
            # no mail signed « Bird »; a third-party topic (« compare Qwen et Llama ») stays word for word
            if getattr(ctx, "office_reports", None):
                # an office file was edited in this turn: the answer is built from the harness's own reports (what
                # was applied, refused, preserved), and a sentence of the model that claims a change they do not
                # show is removed (officetools.grounded_answer; live 11/12/2026: « un thème bleu », « la 2e ligne
                # du tableau est complétée » said of files that held neither)
                from birds.harness import officetools

                content, run.office_check = officetools.grounded_answer(self, content, ctx, run.lang, deadline)
        # A partial stream, a repeated answer or a restored draft can contain the same false receipt.
        # Keep the interruption status and the rest of the text. Never start a new generation here.
        if (content and run.stop_reason not in ("confirm", "canvas") and getattr(cfg, "canvas_sink", None) is None):
            content = deliveries.Batch(run.steps).settle(content, ctx.files, run.lang, expected)
        if run.stop_reason in ("confirm", "canvas"):
            run.answer = ""
        elif run.stop_reason == "answer":
            content, run.brand = brandguard.check(content, run.lang, ctx.request, label_of(self.llm))
            if "http" in content:
                # no link of the answer carries the person's IBAN, card or e-mail address in its address
                from birds.harness.tools.web import strip_private_links

                content, run.links_removed = strip_private_links(content, ctx)
            run.answer = content
            messages.append({"role": "assistant", "content": content})
            if not run.chips:
                run.chips = person_chips(run.steps, run.lang)  # « Vouliez-vous dire … ? », a namesake to choose
            sheet = getattr(ctx, "grounding", None)
            if sheet is not None and not sheet.found and _made_file(run, ctx) and \
                    getattr(cfg, "canvas_sink", None) is None:  # fmt: skip
                # written without research: the harness says so, never left to the model (the canvas says it too)
                from birds.harness import grounding

                run.answer = (run.answer.rstrip() + "\n\n" + grounding.notice(sheet, run.lang)).strip()
        elif run.stop_reason == "timeout" and run.partial:
            # cut while it streamed: what was shown, kept (the page offers « Continuer »), through the brand guard
            run.answer, run.brand = brandguard.check(content, run.lang, ctx.request, label_of(self.llm))
        else:
            # no usable text: a calm line naming what was done; the page adds the next steps (giveup.chips)
            run.answer = (content if run.stop_reason != "timeout" else "") or giveup.answer(
                run.stop_reason, run.steps, run.lang
            )
        if getattr(ctx, "office_reports", None) and run.stop_reason not in ("answer", "confirm", "canvas"):
            # the turn ended without an answer of the model (time, steps) after an office file was edited: what was
            # really done is still said, from the harness's reports
            from birds.harness import officetools

            run.answer = officetools.ensure_statement(run.answer, ctx, run.lang)
        run.messages, run.sources, run.drafts, run.files = messages, ctx.sources, ctx.drafts, ctx.files
        run.charts, run.images, run.widgets = ctx.charts, ctx.images, ctx.widgets
        if getattr(ctx, "want_sources", False):  # « donne-moi tes sources »: the pages read, as cards
            from birds.harness import modules as small

            earlier = [] if run.sources else _earlier_sources(history)
            if earlier:  # « tes sources ? » right after a sourced answer: that answer's pages, read back from its memo
                run.sources = [s["url"] for s in earlier]
                run.source_titles = {**(run.source_titles or {}), **{s["url"]: s["title"] for s in earlier}}
            got = small.source_cards(run.sources, run.lang)
            if got:
                if earlier:
                    got["title"] = (
                        "Sources de la réponse précédente" if run.lang != "en" else "Sources of the previous answer"
                    )
                    got["previous"] = True
                run.widgets.append(got)
        run.report = meter.report(
            run.usage,
            wall_seconds=time.monotonic() - t0,
            tool_calls=len(run.steps),
            bytes_fetched=ctx.bytes_fetched,
            measured_wh=gpu.wh,
            **meter.energy_options(cfg),
        )
        self.audit.log(
            "run",
            stop_reason=run.stop_reason,
            lang=run.lang,
            flagged=run.flagged,
            sources=run.sources,
            files=run.files,
            drafts=len(run.drafts),
            **meter.inference_metrics(run.usage),
            **run.report,
        )
        return run

    def _ask_user(self, run: Run, ctx, messages: list[dict], asked: dict, t0: float) -> Run:
        """The turn of a clarifying question: the checked question as the answer and the « ask_user » card (its
        options, « Passer, fais au mieux », a field). Nothing generated, nothing looked up."""
        from birds.harness import clarify

        card = clarify.card(asked, run.lang, ctx.request)
        run.answer, run.stop_reason, run.ask = asked["question"], "answer", dict(asked)
        messages.append({"role": "assistant", "content": run.answer})
        run.messages, run.widgets = messages, [card] if card else []
        run.report = meter.report(run.usage, wall_seconds=time.monotonic() - t0, tool_calls=0, bytes_fetched=0,
                                  measured_wh=None, **meter.energy_options(self.cfg))  # fmt: skip
        self.audit.log("run", stop_reason=run.stop_reason, lang=run.lang, flagged=False, sources=[], files=[],
                       drafts=0, asked=asked.get("missing"), **run.report)  # fmt: skip
        return run

    def _thought(self, run: Run, reasoning: str, stream: AnswerStream | None, t_gen: float, tokens: int = 0) -> None:
        """Keep one finished reasoning in the run's trace, where it happened, and give it to the page. Redacted like
        the answer; tool markup never goes through (a call written inside the reasoning is the step that follows)."""
        text = reasoning
        if (cut := _call_at(text)) >= 0:
            text = text[:cut]
        text = guard.redact(reflex.trace_text(text).strip())
        if not text:
            return
        if len(text) > THOUGHT_CHARS:
            text = text[: THOUGHT_CHARS - 1].rstrip() + "…"
        seconds = stream.think_s if stream is not None and stream.think_s is not None else time.monotonic() - t_gen
        item = {"at": len(run.steps), "text": text, "seconds": round(max(0.0, seconds), 1), "tokens": max(0, int(tokens))}
        run.thoughts = (run.thoughts + [item])[-MAX_THOUGHTS:]
        if self.hooks.on_thought:
            self.hooks.on_thought(dict(item))

    def _call(
        self,
        name: str,
        raw_args,
        gen: int,
        run: Run,
        ctx: Context,
        side_effects: int,
        forced: str | None = None,
        routed: set[str] | frozenset[str] = frozenset(),
        pre_notes: list[str] | None = None,
    ) -> tuple[Step, str]:
        """Validate, gate and execute one tool call. Returns the step record and the text given back to the model.

        ``forced`` is the user's answer to a confirmation asked in an earlier call of ``run`` (resume).
        ``pre_notes`` are the repairs already made to the name and arguments (``Agent._repair_calls``).
        """
        if getattr(ctx, "agent_first", False):
            # The Office CLI already knows its visual capability from the sealed session.
            # Only direct Office calls should inspect this agent's tokenizer and provider route.
            if not getattr(ctx, "office_cli", False) and name in (
                "read_file", "make_deck", "make_word", "make_excel", "edit_office_file"
            ):
                ctx.vision = (
                    getattr(getattr(self.tok, "model", None), "vision", False) is True
                    and hasattr(self.tok, "with_images") and not getattr(self.tok, "fallen_back", False)
                    and getattr(self.llm, "route", None) in ("chat", "auto") and getattr(self.llm, "chat_ok", True)
                )
            if name in agentfirst.META and any(t["function"]["name"] == name for t in self._meta):
                return agentfirst.call(self, name, raw_args, gen, run, ctx)
            later = getattr(ctx, "deferred", None)
            if later and name in later:
                later.discard(name)  # deferred, never refused: called by name, it is loaded (agentfirst.split)
            raw_args = agentfirst.take_extra(name, raw_args, ctx)
        if name in self.extras and name not in routed:  # an MCP tool of the Studio agent (birds/harness/extras.py)
            from birds.harness import extras

            return extras.call(self, self.extras[name], raw_args, gen, run, ctx, forced, pre_notes)
        t0 = time.monotonic()
        pictures: list[str] = []
        step = Step(generation=gen, tool=name, arguments=raw_args if isinstance(raw_args, dict) else {})
        step.repairs.extend(pre_notes or [])
        args, err = guard.validate_args(name, raw_args, self.cfg.allowed_tools, step.repairs)
        if getattr(ctx, "agent_first", False) and name in self.cfg.allowed_tools:
            if writer := agentfirst.native_writers(ctx).get(name):
                err = agentfirst.writer_help(writer)
        if name in routed and name in self.cfg.allowed_tools:
            # not offered for this request (route): calling it anyway is not allowed, and the error names what IS
            # offered (never « call it again » for a tool the next call would refuse too)
            offered = sorted(t for t in self._allowed() - set(routed) if t in ("web_search", "read_page")) or \
                sorted(self._allowed() - set(routed))[:6]
            err = (f"unknown tool '{name}': it is not available for this request."
                   + (f" Available now: {', '.join(offered)}." if offered else ""))
        if self.hooks.on_step_start and forced is None:
            self.hooks.on_step_start(len(run.steps), str(name), step.arguments if err else args)
        if err:
            tail = "" if err.startswith("invalid arguments") else " Correct the call or answer without it."
            step.decision, step.error, result = "rejected", err, f"Error: {err}{tail}"
        else:
            step.arguments = args
            if name != "run_python" or python_on(self.cfg):  # a switched-off tool only returns "not enabled"
                if forced is not None and name in guard.SIDE_EFFECT_TOOLS:
                    capped = side_effects >= self.cfg.max_side_effects
                    step.decision = "denied_cap" if capped else forced
                else:
                    step.decision = guard.gate(
                        # the approval follows what the run read, not what the injection regex caught: a draft
                        # addressed to someone the person never named is asked as soon as a page or a file was read
                        name, args, tainted=_gate_tainted(run, ctx, name), side_effects=side_effects,
                        cfg=self.cfg, confirm=self.confirm,
                        user_text=None
                        if getattr(self.cfg, "confirm_deliverables", False)
                        else f"{ctx.message or ''}\n{ctx.request or ''}",
                    )
            if step.decision == "pause":
                return step, ""
            if step.decision in DENIED:
                step.error = step.decision
                result = DENIED[step.decision]
            else:
                ctx.step_info = None
                said = self.hooks.on_step_output if forced is None else None
                # what the tool reports while it runs (a program printing on Bird Runner), under this step's number
                at = len(run.steps)
                ctx.progress = (lambda data: said(at, str(name), data)) if said else None
                try:
                    if name == "read_page" and run.flagged:
                        _check_untrusted_url(args.get("url"), ctx)
                    raw = TOOLS[name](args, ctx)
                    result = guard.defang(guard.redact(str(raw)))
                    pictures = toolresult.images_of(raw)  # a screenshot or a render the tool made (ToolResult)
                    ctx.used.append(name)
                    if ctx.seen and ctx.vision:  # a picture the tool added: read by the model's next generations
                        from birds.harness import vision

                        limits = self.tok.model.image_limits
                        seen, _left = vision.prepare([{"url": u} for u in ctx.seen], limits)
                        keep = int(limits.get("count") or 0)
                        self.tok = self.tok.with_images([*getattr(self.tok, "images", []), *seen][-keep:] if keep else [])
                    ctx.seen.clear()
                    if name in ("web_search", "read_page", "read_file"):
                        ctx.fetched.append(["file" if name == "read_file" else "web", result[:40_000]])
                        if name == "read_file" and getattr(ctx, "read_own", False):
                            # the person's own attachment (tools/files.read_file says so): see _read_untrusted
                            ctx.own_reads = int(getattr(ctx, "own_reads", 0) or 0) + 1
                        ctx.read_own = False
                    elif name in ("run_python", "run_command"):
                        # what a program computed on a file of the conversation this turn: figures a chart may plot
                        # (make_chart), never the literals of the program itself (analysis/verify.program_numbers)
                        got = _program_figures(args, result, ctx)
                        if got:
                            ctx.computed = [*(getattr(ctx, "computed", None) or []), *got][-4000:]
                    if guard.scan_injection(result):
                        step.flags.append("possible_injection")
                        step.flagged_excerpt = guard.injection_excerpt(result)
                        run.flagged = True
                    if name in guard.EXTERNAL_TOOLS:
                        result = guard.wrap_untrusted(result, run.lang)
                except guard.Blocked as e:
                    step.decision, step.error, result = (
                        "blocked",
                        str(e),
                        f"Error: blocked by the security policy ({e}).",
                    )
                    if name == "read_page" and str(e).startswith(("scheme not allowed: none", "invalid URL")):
                        # « Ecart > 10% » given as a URL (live 10/12/2026): not an address, never a security refusal
                        from birds.harness import toolerrors

                        result = toolerrors.not_an_address(run.lang)
                    result = _calm_failure(name, "blocked", e, run.lang, step, getattr(ctx, "agent_first", False)) or result
                except guard.ToolError as e:
                    step.error, result = str(e), f"Error: {e}"
                    if name == "read_file" and "not found" in str(e):
                        # name the files that exist, so the next call can be right (a 4B model otherwise retries
                        # the same wrong name)
                        names = repair.workspace_files(ctx.workspace)[:8]
                        if names:
                            result += " Files in the workspace: " + ", ".join(f'"{n}"' for n in names) + "."
                    result = _calm_failure(name, "error", e, run.lang, step, getattr(ctx, "agent_first", False)) or result
                except Exception as e:  # a tool bug must never crash the run, nor leak a stack trace to the model
                    step.error = f"{type(e).__name__}: {guard.redact(str(e))[:200]}"
                    result = f"Error: the tool failed ({type(e).__name__})."
                    result = _calm_failure(name, "crash", step.error, run.lang, step, getattr(ctx, "agent_first", False)) or result
                ctx.progress = None
        if ctx.step_info:
            # a calm failure's code and sentence (_calm_failure) win over what the tool noted before it failed
            step.info, ctx.step_info = {**dict(ctx.step_info), **(step.info or {})}, None
            if isinstance(step.info.get("chart"), str):
                # the chart this step drew (public statistics...): kept on the step (not a field: never serialized)
                # so a front end can show it even if the model then fails
                step.chart_spec = next((c for c in ctx.charts if c.get("id") == step.info["chart"]), None)
        if (name == "web_search" and self.hooks.on_picture_search and not run.privacy and not run.picture_subject
                and step.decision == "allow" and (not step.error or str(step.error).startswith("Search unavailable"))):
            run.picture_subject, count = self.hooks.on_picture_search()
            step.info["credited_images"] = count
            if count:
                result += (f"\nBird found {count} credited photos for the requested subject. They are displayed below "
                           "your answer with sources. Respond briefly. No more tools are needed to display them. "
                           "Do not invent captions, visual details or image links.")
            else:
                result += ("\nNo verified photo from the image libraries. This does not imply access was refused. "
                           "Use the exact links returned by search for alternative pages.")
        step.seconds = round(time.monotonic() - t0, 3)
        self.audit.log(
            "tool_call",
            tool=name,
            arguments=guard.short_args(guard.private_args(name, step.arguments)),
            repairs=step.repairs,
            seconds=step.seconds,
            chars=len(result),
            flags=step.flags,
            decision=step.decision,
            error=step.error,
        )
        outbound.count_tool(name, bool(step.error))  # calls and errors per tool, for the owner's console
        if pictures and not step.error:
            step.info = {**(step.info or {}), "images": len(pictures)}
            return step, toolresult.ToolResult(result, pictures)
        return step, result
