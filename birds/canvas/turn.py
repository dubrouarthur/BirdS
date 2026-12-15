"""A canvas turn: the model writes content, the harness builds, patches, illustrates and shows it.

Create (« fais une présentation sur … »): the trained make_slides / make_document tools are left out of the tool
block for this turn only, the user message carries the short format spec (``SPEC``), and the answer is parsed as
it streams: every new block appears in the canvas while the model writes. If the model still calls a trained
file tool (its training is strong), the call is captured (``canvas_sink``) and its arguments become the document.

Patch (« ajoute une slide sur les risques »): the words alone may say the change (``patch.direct_ops``, no model
call); else the model is given the outline with block ids and writes operations (``patch.parse_patch``).

Every result is a new VERSION of the same artifact; the browser keeps the versions.
"""

from __future__ import annotations

import dataclasses
import re
import secrets
import time
from collections.abc import Callable

from . import code as codefiles
from . import convert, dsl, intents, patch

FILE_TOOLS = ("make_slides", "make_document", "make_sheet")
STREAM_EVERY = 0.35  # seconds between two snapshots sent while the model writes
CANVAS_MAX_TOKENS = 2200  # a 8-slide deck in the text format is about 900 tokens; a web page up to ~2000
# a new page: its own data comes from the page (sample + API), never from a chart, a weather or a currency card
# made beside it (live 28/11/2026: « tableau de bord des ventes » → make_chart, « page météo » → get_weather, and the
# model answered in the chat instead of writing the page)
CODE_TOOLS = frozenset({"web_search", "read_page", "read_file", "look_at_site"})  # look_at_site: docs/LOOK_AT_SITE.md
RESEARCH_TOOLS = frozenset({"lookup_entity", "web_search", "read_page"})  # agent._ground's lookups
CODE_MAX_TOKENS = 3200  # a page adapted from a kit template (index.html, style.css, script.js): up to ~2800
IMAGE_SECONDS = 20.0
IMAGE_LIMIT = 8  # a deck: the cover and up to seven slides (searches are cached, the time is capped)

SPEC = {
    "deck": {
        "fr": (
            "[Canevas] Écris la présentation directement dans ta réponse, dans ce format (pas d'outil, pas de JSON) :\n"
            "---\ntitle: <titre>\nsubtitle: <sous-titre court>\nimage: <2 à 4 mots en anglais pour la photo de couverture>\n---\n"
            "# <titre de la diapositive>\n- point court\n- autre point\n\n"
            "# <titre d'une diapositive illustrée>\n- point court\n- autre point\n"
            '::: image query="<2 à 4 mots en anglais : ce que la photo montre>"\n:::\n\n'
            "Varie les diapositives : un bloc au plus par diapositive, choisi selon le contenu :\n"
            "::: kpi\n<chiffre> | <ce qu'il mesure>\n:::\n"
            '::: chart type=bar unit="<unité>"\n<libellé>: <nombre donné dans la demande>\n:::\n<message clé en une phrase>\n'
            "Les blocs suivants sont des exemples sur d'autres sujets : garde leur forme, écris tes propres mots.\n"
            "::: timeline\nJanvier : lancement du pilote\nJuin : premier bilan\n:::\n"
            "::: steps\nCadrer : objectifs, équipe, calendrier\nTester : un pilote de six semaines\n:::\n"
            "::: compare\nTélétravail | Bureau\nPas de trajet quotidien | Échanges spontanés\nHoraires plus souples | Matériel sur place\n:::\n"
            "::: cards\nAccueil : un référent pour chaque arrivée\nSuivi : un point d'étape à trois mois\n:::\n"
            '::: image query="<2 à 4 mots en anglais pour chercher une photo>"\n:::\n'
            "> « citation » — auteur\n\n"
            "Une diapositive avec un titre seul ouvre une partie. "
            "Règles : 5 à 8 diapositives, 3 à 5 points courts par diapositive, une image sur 2 ou 3 diapositives "
            "quand une photo aide. N'invente aucun chiffre : seulement ceux de la demande ou des sources lues ; s'il en "
            "manque, écris quand même la présentation, avec « à compléter » à la place du chiffre."
        ),
        "en": (
            "[Canvas] Write the deck directly in your answer, in this format (no tool, no JSON):\n"
            "---\ntitle: <title>\nsubtitle: <short subtitle>\nimage: <2 to 4 words for the cover photo>\n---\n"
            "# <slide title>\n- short point\n- another point\n\n"
            "# <title of an illustrated slide>\n- short point\n- another point\n"
            '::: image query="<2 to 4 words: what the photo shows>"\n:::\n\n'
            "Vary the slides: at most one block per slide, chosen from the content:\n"
            "::: kpi\n<figure> | <what it measures>\n:::\n"
            '::: chart type=bar unit="<unit>"\n<label>: <number given in the request>\n:::\n<key message in one sentence>\n'
            "The next blocks are examples on other subjects: keep their shape, write your own words.\n"
            "::: timeline\nJanuary: pilot launched\nJune: first review\n:::\n"
            "::: steps\nFrame: goals, team, schedule\nTest: a six-week pilot\n:::\n"
            "::: compare\nRemote work | Office\nNo daily commute | Spontaneous exchanges\nMore flexible hours | Equipment on site\n:::\n"
            "::: cards\nWelcome: a buddy for every newcomer\nFollow-up: a check-in after three months\n:::\n"
            '::: image query="<2 to 4 words to search a photo>"\n:::\n'
            '> "quotation" — author\n\n'
            "A slide with a title only opens a part. "
            "Rules: 5 to 8 slides, 3 to 5 short points per slide, a picture on 2 or 3 slides when a photo helps. "
            "Invent no figure: only those of the request or of the sources read; if some are missing, still write "
            "the deck, with \"to be completed\" in place of the figure."
        ),
    },
    "doc": {
        "fr": (
            "[Canevas] Écris le document directement dans ta réponse, dans ce format (pas d'outil, pas de JSON) :\n"
            "---\ntitle: <titre>\nsubtitle: <sous-titre court>\n"
            "template: <cadrage | compte-rendu | rapport | proposition | procedure | lettre>\n---\n"
            "# <titre de section>\nParagraphes, listes (- point), tableaux (| a | b |), sous-titres (## …).\n\n"
            "Blocs facultatifs :\n"
            "::: cle\n<à retenir>\n:::\n"
            "::: attention\n<un risque ou une mise en garde>\n:::\n"
            "::: note\n<une information utile>\n:::\n"
            '::: image query="<2 à 4 mots pour chercher une photo>" caption="<légende>"\n:::\n'
            "Une source : [^1] dans le texte, puis la ligne « [^1]: <la source> ».\n\n"
            "Règles : choisis le modèle (template) qui convient ; d'abord les sections demandées, 3 à 7 sections ; "
            "une lettre : des paragraphes sans sous-titres, puis la formule de politesse. « author: » seulement si "
            "la demande donne un nom. N'invente aucun chiffre ni aucun nom."
        ),
        "en": (
            "[Canvas] Write the document directly in your answer, in this format (no tool, no JSON):\n"
            "---\ntitle: <title>\nsubtitle: <short subtitle>\n"
            "template: <brief | minutes | report | proposal | procedure | letter>\n---\n"
            "# <section title>\nParagraphs, lists (- point), tables (| a | b |), sub-headings (## …).\n\n"
            "Optional blocks:\n"
            "::: key\n<key takeaway>\n:::\n"
            "::: warning\n<a risk or a caution>\n:::\n"
            "::: note\n<useful information>\n:::\n"
            '::: image query="<2 to 4 words to search a photo>" caption="<caption>"\n:::\n'
            "A source: [^1] in the text, then the line \"[^1]: <the source>\".\n\n"
            "Rules: pick the template that fits; the sections asked for first, 3 to 7 sections; a letter: paragraphs "
            "without sub-headings, then the closing. \"author:\" only if the request gives a name. Invent no figure "
            "and no name."
        ),
    },
    "code": {
        "fr": (
            "[Canevas] Écris le code dans ta réponse, chaque fichier dans son propre bloc, son nom après le "
            "langage :\n```html index.html\n…\n```\nPage ou petite application web : index.html, et si utile "
            "style.css et script.js (reliés par <link rel=\"stylesheet\" href=\"style.css\"> et <script "
            "src=\"script.js\"></script> en fin de body) ; une page simple tient dans index.html. Code complet et "
            "fonctionnel, mise en page responsive, aucune ressource externe (pas de CDN, ni police ni image en "
            "ligne). Autre langage : un seul fichier (```python main.py). Puis une phrase d'explication."
        ),
        "en": (
            "[Canvas] Write the code in your answer, each file in its own block, its name after the language:\n"
            "```html index.html\n…\n```\nWeb page or small web app: index.html, and if useful style.css and "
            "script.js (linked by <link rel=\"stylesheet\" href=\"style.css\"> and <script src=\"script.js\">"
            "</script> at the end of body); a simple page fits in index.html. Complete, working code, responsive "
            "layout, no external resource (no CDN, no online font or image). Another language: one file (```python "
            "main.py). Then one sentence of explanation."
        ),
    },
    "diagram": {
        "fr": (
            "[Canevas] Écris le schéma dans un bloc ```mermaid, au format :\nflowchart TD\n  A[Étape] --> B{Question ?}"
            "\n  B -->|oui| C[Étape]\n  B -->|non| D[Étape]\nDes libellés courts, 4 à 12 nœuds. Puis une phrase "
            "d'explication."
        ),
        "en": (
            "[Canvas] Write the diagram in one ```mermaid block, in this format:\nflowchart TD\n  A[Step] --> "
            "B{Question?}\n  B -->|yes| C[Step]\n  B -->|no| D[Step]\nShort labels, 4 to 12 nodes. Then one sentence "
            "of explanation."
        ),
    },
}
PATCH = {
    "fr": (
        "[Canevas] Le document ouvert (les repères [b1], [b2]… identifient ses blocs) :\n{outline}\n{numbers}"
        "Écris seulement le changement demandé, une ligne d'opération avant chaque bloc (remplace <repère> par "
        "celui du bloc visé) :\n"
        "@after <repère>    puis le nouveau bloc (# Titre, puis son contenu) : pour ajouter\n"
        "@replace <repère>  puis le bloc complet réécrit : pour modifier, raccourcir ou développer\n"
        "@delete <repère>   seulement si la demande dit de supprimer\n"
        "@move <repère> after <repère>   pour déplacer un bloc (sans le réécrire)\n"
        "@title <texte> / @subtitle <texte>   pour le titre ou le sous-titre de la couverture\n"
        "Même format que le document. N'écris aucun bloc qui ne change pas."
    ),
    "en": (
        "[Canvas] The open document (the tags [b1], [b2]… identify its blocks):\n{outline}\n{numbers}"
        "Write only the requested change, one operation line before each block (put the tag of the block in "
        "place of <tag>):\n"
        "@after <tag>    then the new block (# Title, then its content): to add\n"
        "@replace <tag>  then the complete rewritten block: to change, shorten or expand\n"
        "@delete <tag>   only if the request says to delete\n"
        "@move <tag> after <tag>   to move a block (without rewriting it)\n"
        "@title <text> / @subtitle <text>   for the cover's title or subtitle\n"
        "Same format as the document. Write no block that does not change."
    ),
}
# A document's edit (docops): the same lines as a deck's, plus the block operations that leave the rest of a section
# untouched (``@append``: a sentence added never rewrites the section; ``@cell``: one figure of a table), ``@figure``
# for a chart, table or picture the conversation holds, and ``@read`` to see a block's full text first.
DOC_PATCH = {
    "fr": (
        "[Canevas] Le document ouvert (les repères [b1], [b2]… identifient ses sections) :\n{outline}\n{numbers}"
        "Écris seulement le changement demandé, une ligne d'opération avant chaque contenu (remplace <repère> par "
        "celui de la section visée) :\n"
        "@append <repère>   puis seulement le texte à ajouter à la fin de cette section (une phrase, un paragraphe, "
        "une liste) : pour ajouter une information sans toucher au reste\n"
        "@after <repère>    puis la nouvelle section (# Titre, puis son contenu) : pour ajouter une section\n"
        "@replace <repère>  puis la section COMPLÈTE réécrite, chaque phrase gardée sauf ce qui change : pour "
        "modifier, raccourcir ou développer\n"
        "@cell <repère> <libellé de la ligne> | <colonne> = <valeur>   pour une cellule d'un tableau (la colonne "
        "nommée comme dans l'en-tête ; sans « | <colonne> » sur un tableau de deux colonnes)\n"
        "@figure after <repère> <source>   pour insérer un graphique, un tableau ou une image de la conversation "
        "(source : chart, table ou le nom du fichier)\n"
        "@delete <repère>   seulement si la demande dit de supprimer\n"
        "@move <repère> after <repère>   pour déplacer une section (sans la réécrire)\n"
        "@read <repère>     seul, pour lire d'abord le texte complet d'une section\n"
        "@title <texte> / @subtitle <texte>   pour le titre ou le sous-titre\n"
        "Même format que le document. N'écris aucune section qui ne change pas ; n'invente aucun chiffre."
    ),
    "en": (
        "[Canvas] The open document (the tags [b1], [b2]… identify its sections):\n{outline}\n{numbers}"
        "Write only the requested change, one operation line before each content (put the tag of the section in "
        "place of <tag>):\n"
        "@append <tag>   then only the text to add at the end of that section (a sentence, a paragraph, a list): "
        "to add information without touching the rest\n"
        "@after <tag>    then the new section (# Title, then its content): to add a section\n"
        "@replace <tag>  then the COMPLETE rewritten section, every sentence kept except what changes: to change, "
        "shorten or expand\n"
        "@cell <tag> <row label> | <column> = <value>   for one table cell (the column named as in the header; "
        "without \"| <column>\" in a two-column table)\n"
        "@figure after <tag> <source>   to insert a chart, a table or a picture of the conversation (source: chart, "
        "table or the file name)\n"
        "@delete <tag>   only if the request says to delete\n"
        "@move <tag> after <tag>   to move a section (without rewriting it)\n"
        "@read <tag>     alone, to read a section's full text first\n"
        "@title <text> / @subtitle <text>   for the title or subtitle\n"
        "Same format as the document. Write no section that does not change; never invent a figure."
    ),
}
SHEET_PATCH = {
    "fr": "[Canevas] Le tableau ouvert ({n} lignes, {m} colonnes) :\n{table}\nÉcris le tableau complet mis à jour, en "
          "un seul tableau Markdown : la ligne des colonnes, puis toutes les lignes (les anciennes gardées, les "
          "nouvelles remplies, aucune cellule laissée vide sans raison). Une phrase courte avant, rien d'autre.",
    "en": "[Canvas] The open sheet ({n} rows, {m} columns):\n{table}\nWrite the complete updated sheet as one Markdown "
          "table: the column row, then every row (the old ones kept, the new ones filled, no cell left empty "
          "without reason). One short sentence before it, nothing else.",
}  # fmt: skip
# a free model (birds/canvas/free.py) edits a sheet on its Excel grid: column letters, row numbers, the titles in row
# 1, so that a computed cell is a formula with the addresses it knows (live 10/12/2026, Bird 35B: with the plain table
# it wrote constants, 0,138 / -0,18, and turned the totals into 1930; with the grid, =C2/B2-1 … =C7/B7-1 exactly).
# Bird S 4B keeps SHEET_PATCH byte for byte.
FREE_SHEET_PATCH = {
    "fr": "[Canevas] Le tableau ouvert ({n} lignes, {m} colonnes), avec ses adresses Excel (lettres des colonnes, "
          "numéros des lignes ; la ligne 1 est celle des titres) :\n{table}\nÉcris le tableau complet mis à jour, en "
          "un seul tableau Markdown, sans la ligne des lettres ni la colonne des numéros : la ligne des colonnes, puis "
          "toutes les lignes (les anciennes gardées, les nouvelles remplies). Toute cellule calculée (total, écart, "
          "ratio, pourcentage) est une formule Excel avec ces adresses (=SUM(B2:B7), =C2/B2-1), jamais une valeur "
          "recopiée ; une formule existante reste une formule. Une phrase courte avant, rien d'autre.",
    "en": "[Canvas] The open sheet ({n} rows, {m} columns), with its Excel addresses (column letters, row numbers; row "
          "1 holds the titles):\n{table}\nWrite the complete updated sheet as one Markdown table, without the letters "
          "row or the numbers column: the column row, then every row (the old ones kept, the new ones filled). Every "
          "computed cell (total, gap, ratio, percentage) is an Excel formula with these addresses (=SUM(B2:B7), "
          "=C2/B2-1), never a copied value; an existing formula stays a formula. One short sentence before it, "
          "nothing else.",
}  # fmt: skip


def grid_table(doc: dict) -> str:
    """The sheet as Excel shows it: a letters row, a row-number column, the titles in row 1, formulas in Excel's own
    addresses (sheetfx.to_ooxml)."""
    from openpyxl.utils import get_column_letter

    from . import sheetfx

    cols, rows = _sheet(doc)
    esc = lambda v: str(v).replace("|", "\\|")  # noqa: E731
    out = ["|   | " + " | ".join(get_column_letter(i + 1) for i in range(len(cols))) + " |",
           "|---|" + "---|" * len(cols), "| 1 | " + " | ".join(esc(c) for c in cols) + " |"]  # fmt: skip
    for k, r in enumerate(rows, start=2):
        out.append(f"| {k} | " + " | ".join(esc(sheetfx.to_ooxml(v)) for v in (r + [""] * len(cols))[: len(cols)])
                   + " |")  # fmt: skip
    return "\n".join(out)


_LETTERS = re.compile(r"^[A-Z]{1,2}$")


def _column(n: int) -> str:
    """0 → A, 25 → Z, 26 → AA."""
    return (_column(n // 26 - 1) if n >= 26 else "") + chr(65 + n % 26)


def _letters_row(row: list[str]) -> bool:
    """Excel's column letters, A, B, C… in order (trailing cells may be empty): never a real header row of short
    capitals (« | | FR | DE | », « HT », « CA »)."""
    said = [c.strip() for c in row]
    while said and not said[-1]:
        said.pop()
    return bool(said) and said == [_column(k) for k in range(len(said))]


def _from_grid(cells: list[list[str]]) -> list[list[str]]:
    """The answer to FREE_SHEET_PATCH as the panel stores it: a letters row and a row-number column the model kept
    anyway are dropped, and formulas come back from Excel's addresses (titles in row 1) to the panel's (first data
    row = 1)."""
    from . import sheetfx

    if cells and len(cells[0]) > 1 and not cells[0][0].strip() and _letters_row(cells[0][1:]):
        cells = cells[1:]
    if len(cells) > 1 and all(re.fullmatch(r"\d{1,4}", (r[0] if r else "").strip() or "x") for r in cells):
        cells = [r[1:] for r in cells]
    return [[sheetfx.from_ooxml(c) if c.startswith("=") else c for c in r] for r in cells]


TARGET = {
    "fr": "[Canevas] Le bloc à modifier :\n{block}\nRéécris uniquement ce bloc, complet, dans le même format.",
    "en": "[Canvas] The block to change:\n{block}\nRewrite only this block, complete, in the same format.",
}
QUOTE = {
    "fr": "Le passage sélectionné par la personne : « {quote} ». Change ce passage comme demandé ; le reste du bloc "
          "reste mot pour mot.",
    "en": "The passage the person selected: \"{quote}\". Change this passage as asked; the rest of the block stays "
          "word for word.",
}  # fmt: skip
VARIANTS = {
    "fr": "[Canevas] La section à retravailler :\n{block}\nÉcris deux variantes complètes de cette section, dans le "
          "même format, chacune précédée de sa ligne : « @variante 1 », puis « @variante 2 ». Rien d'autre.",
    "en": "[Canvas] The section to rework:\n{block}\nWrite two complete variants of this section, in the same format, "
          "each after its own line: \"@variant 1\", then \"@variant 2\". Nothing else.",
}  # fmt: skip
_VARIANT_LINE = re.compile(r"(?im)^[ \t>*_#@]*(?:variante|variant|version|option|proposition)\s*(?:n°\s*)?([12ab])\b"
                           r"[^\n]*$")  # fmt: skip


def parse_variants(text: str, base_block: dict, lang: str = "fr", repairs: list[str] | None = None) -> list[dict]:
    """The rewrites of one section the model wrote (« @variante 1 » … « @variante 2 » …), as blocks with the
    section's id: 0, 1 or 2 of them. Lenient: a missing heading takes the section's title, and a variant marker
    written as a heading, in bold or with « Version B » is read the same."""
    repairs = repairs if repairs is not None else []
    src = str(text or "")
    marks = list(_VARIANT_LINE.finditer(src))
    chunks = [src[m.end() : (marks[i + 1].start() if i + 1 < len(marks) else len(src))] for i, m in enumerate(marks)]
    if not chunks:
        chunks = [src]
    out = []
    for chunk in chunks[:2]:
        body = chunk.strip("\n")
        if not re.search(r"(?m)^\s{0,3}#\s", body):
            body = f"# {base_block.get('title') or ''}\n" + body
        parsed = dsl.parse(body, "doc", lang, repairs)
        parts = [p for b in parsed["blocks"] for p in b["parts"]][: dsl.MAX_PARTS]
        if not parts:
            continue
        title = (parsed["blocks"][0].get("title") if parsed["blocks"] else "") or base_block.get("title") or ""
        out.append({"id": base_block["id"], "title": title, "parts": parts, "notes": base_block.get("notes") or ""})
    if len(marks) < 2:
        repairs.append(f"variants: {len(marks)} marker(s), {len(out)} variant(s) read")
    return out


# the creation of a page by a model that codes freely (codekit kit ``free`` / ``open``: Bird 35B): the same file format
# as SPEC["code"] (parse_files unchanged), a production bar and a real explanation (owner 10/12/2026: « la partie code
# marche toujours très mal »: one-sentence answers on minimal pages). Bird S 4B keeps SPEC["code"], byte for byte
CODE_FREE_SPEC = {
    "fr": "[Canevas] Écris le code dans ta réponse, chaque fichier dans son propre bloc, son nom après le langage :\n"
          "```html index.html\n…\n```\nPour un site ou une application, crée index.html, style.css "
          "et script.js (reliés par <link rel=\"stylesheet\" href=\"style.css\"> et <script src=\"script.js\">"
          "</script> en fin de body). Un seul fichier pour un exemple court ou sur demande. Un rendu de qualité "
          "production : chaque fonction demandée qui marche, états vides et erreurs gérés, de 360 px au grand écran, thème clair et "
          "sombre ; aucune ressource externe (pas de CDN, ni police ni image en ligne). Autre langage : un seul "
          "fichier (```python main.py). Puis 2 ou 3 phrases : ce que fait la page et comment s'en servir.",
    "en": "[Canvas] Write the code in your answer, each file in its own block, its name after the language:\n"
          "```html index.html\n…\n```\nFor a website or app, write index.html, style.css and "
          "script.js (linked by <link rel=\"stylesheet\" href=\"style.css\"> and <script src=\"script.js\"></script> "
          "at the end of body). Use one file for short examples or on request. Production quality: every requested "
          "feature works, empty states and errors handled, from 360 px to a large screen, light and dark theme; "
          "no external resource (no "
          "CDN, no online font or image). Another language: one file (```python main.py). Then 2 or 3 sentences: what "
          "the page does and how to use it.",
}  # fmt: skip
CODE_PATCH = {
    "fr": "[Canevas] Les fichiers ouverts :\n{files}\nÉcris seulement le ou les fichiers à changer, dans un bloc "
          "```<langage> <nom du fichier>. Un fichier court (moins de 80 lignes) : réécris-le en entier. Un fichier "
          "plus long : écris seulement les changements, chacun ainsi :\n<<<<<<< SEARCH\n<lignes exactes du "
          "fichier>\n=======\n<nouvelles lignes>\n>>>>>>> REPLACE\nNe réécris pas les autres fichiers. Si la demande "
          "renvoie à un tour précédent (« ajoute-le », « le résultat », « ça »), mets son contenu (dans la "
          "conversation) dans la page. Conserve les liens vers les fichiers CSS et JS. Modifie ces fichiers "
          "directement au lieu de recopier leur contenu dans le HTML. Aucune ressource externe.",
    "en": "[Canvas] The open files:\n{files}\nWrite only the file or files to change, in a ```<language> <file name> "
          "block. A short file (under 80 lines): rewrite it whole. A longer file: write only the changes, each one "
          "as:\n<<<<<<< SEARCH\n<exact lines of the file>\n=======\n<new lines>\n>>>>>>> REPLACE\nDo not rewrite the "
          "other files. When the request points to an earlier turn (\"add it\", \"the result\", \"that\"), put its "
          "content (in the conversation) into the page. Keep existing CSS and JS links. Edit their files directly "
          "without copying them into the HTML. No external resource.",
}  # fmt: skip
CODE_CONTINUE = {
    "fr": "[Suite] Ta réponse précédente a été coupée par la limite de longueur pendant que tu écrivais {file}. Ce "
          "qui était complet est déjà appliqué : les fichiers ci-dessus sont à jour, {file} {state}. Écris "
          "maintenant seulement ce qu'il reste à changer dans {file} pour finir la demande, en blocs SEARCH/REPLACE "
          "courts (quelques lignes chacun). Ne réécris aucun fichier en entier.",
    "en": "[Continue] Your previous answer was cut by the length limit while you were writing {file}. What was "
          "complete is already applied: the files above are up to date, {file} {state}. Now write only what is left "
          "to change in {file} to finish the request, as short SEARCH/REPLACE blocks (a few lines each). Do not "
          "rewrite any file whole.",
}  # fmt: skip
CODE_CONTINUE_STATE = {
    "fr": ("est resté tel qu'avant", "a reçu tes changements complets"),
    "en": ("is as it was before", "got your complete changes"),
}
CODE_LEFT = {
    "fr": "Je n'ai pas fini {file} en une fois : {state}. Dites « continue » et je termine.",
    "en": "I did not finish {file} in one go: {state}. Say \"continue\" and I finish it.",
}
CODE_LEFT_STATE = {
    "fr": ("il est resté tel quel, rien n'y est cassé", "ses changements complets sont appliqués, le reste attend"),
    "en": ("it is as it was, nothing in it is broken", "its complete changes are applied, the rest waits"),
}
CODE_PATCH_MAX_TOKENS = 6000  # a patch of a long page: its files rewritten (or SEARCH/REPLACE blocks), never cut


def _budget(p) -> int:
    return int(getattr(p, "files_budget", 0) or 0) or codefiles.PROMPT_BUDGET


def answer_tokens(p, cfg=None) -> int:
    """The answer budget of a canvas turn. A code patch gets room for the files it was shown (each one may be
    rewritten whole, ~3.2 characters a token, +30 %): live 29/11/2026, « améliore le design » rewrote index.html and
    style.css in 2200 tokens and was cut (« la fin peut manquer »). ``cfg``: the model's own budgets
    (models.Autonomy.code_tokens / code_patch_tokens: Bird 35B writes a whole 600-1200 line page in one turn)."""
    new = max(CODE_MAX_TOKENS, int(getattr(cfg, "code_tokens", 0) or 0))
    patch = max(CODE_PATCH_MAX_TOKENS, int(getattr(cfg, "code_patch_tokens", 0) or 0))
    if p.kit is not None:
        return new
    if p.free and p.free_tokens and (p.kind in ("deck", "doc") or (p.base or {}).get("kind") in ("deck", "doc")):
        return p.free_tokens  # the larger model: a whole deck or a long document in one pass (free.answer_tokens)
    base = p.base or {}
    if p.mode == "patch" and base.get("kind") == "code":
        files = codefiles.files_of(base)
        shown = codefiles.prompt_files(files, _budget(p))[1]
        chars = sum(len(f["text"]) for f in files if f["name"] in shown)
        return min(patch, max(new, int(chars / 3.2 * 1.3) + 400))
    if p.mode == "create" and p.kind == "code":
        return max(CANVAS_MAX_TOKENS, new if new > CODE_MAX_TOKENS else CANVAS_MAX_TOKENS)
    return CANVAS_MAX_TOKENS
NAMES = {
    "deck": {"fr": "la présentation", "en": "the deck"},
    "doc": {"fr": "le document", "en": "the document"},
    "code": {"fr": "le code", "en": "the code"},
    "sheet": {"fr": "le tableau", "en": "the sheet"},
}
OF = {
    "deck": {"fr": "de la présentation", "en": "of the deck"},
    "doc": {"fr": "du document", "en": "of the document"},
    "code": {"fr": "du code", "en": "of the code"},
    "sheet": {"fr": "du tableau", "en": "of the sheet"},
}
DIRECT_SAID = {
    "theme": ("Thème appliqué : {theme}.", "Theme applied: {theme}."),
    "delete": ("C'est supprimé.", "Removed."),
    "duplicate": ("C'est dupliqué, juste après l'original.", "Duplicated, right after the original."),
    "move": ("C'est déplacé.", "Moved."),
    "swap": ("Les deux sont inversées.", "Swapped."),
    "image": ("Je cherche une autre image.", "Looking for another picture."),
    "unimage": ("Image retirée.", "Picture removed."),
    "unimage_all": ("Images retirées : la présentation est sans photo.", "Pictures removed: no photo left."),
    "illustrate": ("Je cherche des images libres de droits pour les diapositives qui s'y prêtent.",
                   "Looking for free-licence pictures for the slides that suit one."),
    "retitle": ("Titre modifié.", "Title changed."),
    "chart": ("Graphique tracé avec vos chiffres, tels que vous les avez donnés.",
              "Chart drawn from your figures, exactly as you gave them."),
    "table": ("Tableau complété avec vos chiffres.", "Table completed with your figures."),
}


def _span(nums: list[int], lang: str) -> str:
    """« 2 à 4 » for a run, « 1, 3 et 5 » otherwise (« 2 to 4 », « 1, 3 and 5 »)."""
    nums = sorted(nums)
    if len(nums) > 2 and nums == list(range(nums[0], nums[-1] + 1)):
        return f"{nums[0]} {'to' if lang == 'en' else 'à'} {nums[-1]}"
    words = [str(n) for n in nums]
    last = " and " if lang == "en" else " et "
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + last + words[-1]


def deleted_said(ops: list[dict], doc: dict, lang: str) -> str:
    """What a deletion did, named: « Diapositives 2 à 4 supprimées : la présentation compte maintenant 2
    diapositives. », never a bare « C'est supprimé. » that leaves the person counting. Numbered and counted as
    shown (``patch.first_no``: a deck's cover is slide 1 and counts)."""
    blocks = doc.get("blocks") or []
    ids = [b.get("id") for b in blocks]
    idx = sorted({ids.index(o["id"]) for o in ops if o.get("id") in ids})
    nums = [patch.shown_no(doc, i) for i in idx]
    if not nums:
        return DIRECT_SAID["delete"][1 if lang == "en" else 0]
    left = patch.shown_count(doc) - len(nums)
    deck = doc.get("kind") == "deck"
    one = len(nums) == 1
    name = blocks[idx[0]].get("title") if one else ""
    if lang == "en":
        unit = ("Slide" if one else "Slides") if deck else ("Section" if one else "Sections")
        title = f" (“{name}”)" if name else ""
        rest = (f"the deck now has {left} slide{'s' if left != 1 else ''}" if deck
                else f"the document now has {left} section{'s' if left != 1 else ''}")  # fmt: skip
        return f"{unit} {_span(nums, lang)}{title} removed: {rest}."
    unit = ("Diapositive" if one else "Diapositives") if deck else ("Section" if one else "Sections")
    title = f" (« {name} »)" if name else ""
    done = ("supprimée" if one else "supprimées")
    rest = (f"la présentation compte maintenant {left} diapositive{'s' if left > 1 else ''}" if deck
            else f"le document compte maintenant {left} section{'s' if left > 1 else ''}")  # fmt: skip
    return f"{unit} {_span(nums, lang)}{title} {done} : {rest}."


def _ordinal(n: int, lang: str) -> str:
    if lang == "en":
        return f"{n}{'st' if n % 10 == 1 and n != 11 else 'nd' if n % 10 == 2 and n != 12 else 'rd' if n % 10 == 3 and n != 13 else 'th'}"
    return "1re" if n == 1 else f"{n}e"


def _content(b: dict) -> str:
    """A block's content for comparing two versions (a picture found later, or excluded, is not a change)."""
    import json

    parts = [{k: v for k, v in p.items() if k not in ("media", "exclude")} for p in b.get("parts") or []]
    return json.dumps([b.get("title") or "", parts, b.get("notes") or "", b.get("layout") or ""], sort_keys=True,
                      ensure_ascii=False)  # fmt: skip


def same_doc(a: dict | None, b: dict | None) -> bool:
    """Two versions that show the same thing (blocks in the same order, same theme and design tokens, title,
    subtitle, cover, lang):
    a « new version » of it would be a version identical to its base."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    keys = ("title", "subtitle", "theme", "lang", "template", "author", "recipient")
    if any((a.get(k) or "") != (b.get(k) or "") for k in keys):
        return False
    ca, cb = a.get("cover") or {}, b.get("cover") or {}
    if (ca.get("query"), bool(ca.get("off")), ca.get("media")) != (cb.get("query"), bool(cb.get("off")), cb.get("media")):
        return False
    if (a.get("tokens") or {}) != (b.get("tokens") or {}):  # a restyle (colours, fonts) changes no word
        return False
    ba, bb = a.get("blocks") or [], b.get("blocks") or []
    return [(x.get("id"), _content(x)) for x in ba] == [(x.get("id"), _content(x)) for x in bb]


def sheet_from_answer(text: str, base: dict | None, grid: bool = False) -> dict | None:
    """The sheet's next version from the model's answer: its first Markdown table (the column row, then the rows),
    under the base's title and language. None when the answer holds no table with a row. ``grid``: the answer to
    FREE_SHEET_PATCH (Excel addresses, ``_from_grid``)."""
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.strip().startswith("|") or ln.count("|") >= 2), None)
    if start is None:
        return None
    block = []
    for ln in lines[start:]:
        if "|" not in ln:
            break
        block.append(ln.strip())
    cells = [[dsl._cut(dsl._clean_inline(c), 300) for c in re.split(r"(?<!\\)\|", ln.strip().strip("|"))]
             for ln in block if not dsl._SEP_ROW.match(ln)] if grid else \
        [[dsl._cut(dsl._clean_inline(c), 300) for c in ln.strip("|").split("|")]
         for ln in block if not dsl._SEP_ROW.match(ln)]  # fmt: skip
    if grid:
        cells = _from_grid([[c.replace("\\|", "|") for c in r] for r in cells])
    if len(cells) < 2:
        return None
    cols = cells[0][: dsl.MAX_SHEET_COLS]
    rows = [(r + [""] * len(cols))[: len(cols)] for r in cells[1:]][: dsl.MAX_SHEET_ROWS]
    doc = dsl.clone(base) if isinstance(base, dict) and base.get("kind") == "sheet" else dsl.empty("sheet", "fr")
    doc.pop("blocks", None)
    doc["sheet"] = {"columns": cols, "rows": rows}
    return doc


def _sheet(doc: dict | None) -> tuple[list, list]:
    sh = (doc or {}).get("sheet") or {}
    return [str(c) for c in sh.get("columns") or []], [[str(c) for c in r] for r in sh.get("rows") or []]


def same_sheet(a: dict | None, b: dict | None) -> bool:
    return isinstance(a, dict) and isinstance(b, dict) and _sheet(a) == _sheet(b) and \
        (a.get("title") or "") == (b.get("title") or "")  # fmt: skip


def sheet_what(doc: dict, fr: bool) -> str:
    """« 5 lignes, 2 colonnes »: a sheet counted as its card shows it."""
    cols, rows = _sheet(doc)
    n, m = len(rows), len(cols)
    if fr:
        return f"{n} ligne{'s' if n > 1 else ''}, {m} colonne{'s' if m > 1 else ''}"
    return f"{n} row{'s' if n != 1 else ''}, {m} column{'s' if m != 1 else ''}"


def describe_sheet_change(base: dict | None, new: dict | None, lang: str) -> tuple[str, str]:
    """(sentence, label) naming what a sheet's new version changed (rows added or removed, columns added or removed,
    cells changed), built from the two sheets, never from the model's text; ('', '') when they are equal."""
    fr = lang != "en"
    c0, r0 = _sheet(base)
    c1, r1 = _sheet(new)
    q = (lambda t: f"« {t} »") if fr else (lambda t: f"“{t}”")
    bits: list[str] = []
    for cols, fr_verb, en_verb in ((([c for c in c1 if c not in c0]), "ajoutée", "added"),
                                   (([c for c in c0 if c not in c1]), "supprimée", "removed")):  # fmt: skip
        if cols:
            s_ = "s" if len(cols) > 1 else ""
            names = ", ".join(q(c) for c in cols[:3])
            bits.append(f"Colonne{s_} {names} {fr_verb}{s_}" if fr else f"Column{s_} {names} {en_verb}")
    key0 = [r[0] if r else "" for r in r0]
    key1 = [r[0] if r else "" for r in r1]
    plus = len([k for k in key1 if k not in key0])
    minus = len([k for k in key0 if k not in key1])
    if plus == minus == 0 and len(r1) != len(r0):  # rows of the same label (« », « Total ») counted by number
        plus, minus = max(0, len(r1) - len(r0)), max(0, len(r0) - len(r1))
    for k, fr_verb, en_verb in ((plus, "ajoutée", "added"), (minus, "supprimée", "removed")):
        if k:
            s_ = "s" if k > 1 else ""
            bits.append(f"{k} ligne{s_} {fr_verb}{s_}" if fr else f"{k} row{s_} {en_verb}")
    if not bits and (c0, r0) != (c1, r1):
        bits.append("Cellules modifiées" if fr else "Cells changed")
    title = (new or {}).get("title") or ""
    if title and title != ((base or {}).get("title") or ""):
        bits.append(f"Titre : {q(title)}" if fr else f"Title: {q(title)}")
    if not bits:
        return "", ""
    sent = ", ".join([bits[0]] + [b[:1].lower() + b[1:] for b in bits[1:]])
    return sent + ".", bits[0]


_NUM = re.compile(r"^\s*[-+]?\d[\d\s.,]*\s*(?:%|€|\$|k€|m€)?\s*$|^=", re.I)


def sheet_chips(doc: dict, lang: str) -> list[dict]:
    """Two or three next steps of a sheet, built from its own columns and rows (never a deck's « Ajoute une
    section » or « Change la couleur », live 04/12/2026): fill it when it is empty, a Total row and a chart when a
    column holds figures, a sort by its first column, one more row of the same kind."""
    fr = lang != "en"
    cols, rows = _sheet(doc)
    title = str(doc.get("title") or "")[:60]
    q = (lambda t: f"« {t} »") if fr else (lambda t: f"“{t}”")
    the = (f"au tableau {q(title)}" if title else "au tableau") if fr else (f"to the {q(title)} sheet" if title
                                                                          else "to the sheet")  # fmt: skip
    chips: list[dict] = []
    if not rows:
        chips.append({"label": "Remplis le tableau" if fr else "Fill the sheet",
                      "prompt": (f"Remplis le tableau {q(title)} : une ligne par élément, chaque colonne remplie."
                                 if fr else f"Fill the {q(title)} sheet: one row per item, every column filled.")})
    numeric = [i for i in range(len(cols)) if rows and sum(1 for r in rows if i < len(r) and _NUM.match(r[i] or ""))
               >= max(1, len(rows) // 2)]  # fmt: skip
    if numeric and not any((r[0] if r else "").strip().lower() in ("total", "totaux", "somme") for r in rows):
        chips.append({"label": "Ajoute une ligne Total" if fr else "Add a Total row",
                      "prompt": f"Ajoute une ligne Total {the}." if fr else f"Add a Total row {the}."})
    if numeric and cols:
        c = cols[numeric[0]][:40]
        chips.append({"label": "Fais-en un graphique" if fr else "Make it a chart",
                      "prompt": f"Fais un graphique de la colonne {q(c)} du tableau." if fr
                      else f"Make a chart of the {q(c)} column of the sheet."})  # fmt: skip
    if rows:
        chips.append({"label": "Ajoute trois lignes" if fr else "Add three rows",
                      "prompt": f"Ajoute trois lignes du même type {the}, chaque colonne remplie." if fr
                      else f"Add three rows of the same kind {the}, every column filled."})  # fmt: skip
    if len(rows) > 2 and cols:
        c = cols[numeric[0] if numeric else 0][:40]
        chips.append({"label": (f"Trie par {c}" if fr else f"Sort by {c}")[:48],
                      "prompt": f"Trie le tableau par {q(c)}." if fr else f"Sort the sheet by {q(c)}."})
    if rows and len(cols) < 6 and not any(c.lower().startswith(("exemple", "example")) for c in cols):
        chips.append({"label": "Ajoute une colonne Exemple" if fr else "Add an Example column",
                      "prompt": f"Ajoute une colonne « Exemple » {the}, remplie pour chaque ligne." if fr
                      else f"Add an “Example” column {the}, filled for every row."})  # fmt: skip
    return chips[:3]


_LANG_NAME = {"fr": ("français", "French"), "en": ("anglais", "English")}


def _size(b: dict) -> int:
    return len(dsl.block_dsl(b, ids=False))


def describe_change(base: dict | None, new: dict | None, lang: str) -> tuple[str, str]:
    """(sentence, short label) naming what changed between two versions of a deck or a document: « Diapositive 8
    « Le financement » ajoutée après « Ce qu'on attend » », « Section 2 « Objectifs » raccourcie (3 → 2 points) »,
    « Diapositives 2 et 3 inversées : … ». Built from the documents, never from the model's text; ('', '') when
    nothing changed. Numbered as shown (``patch.shown_no``: a deck's cover is slide 1)."""
    if not isinstance(base, dict) or not isinstance(new, dict):
        return "", ""
    en = lang == "en"
    deck = (new.get("kind") or base.get("kind")) == "deck"
    one = ("Slide" if deck else "Section") if en else ("Diapositive" if deck else "Section")
    many = ("Slides" if deck else "Sections") if en else ("Diapositives" if deck else "Sections")
    lower = one.lower()
    fem = "e" if not en else ""  # diapositive and section are feminine
    q = (lambda t: f"“{t}”") if en else (lambda t: f"« {t} »")
    old_ids = [b.get("id") for b in base.get("blocks") or []]
    new_ids = [b.get("id") for b in new.get("blocks") or []]
    old_by = {b.get("id"): b for b in base.get("blocks") or []}
    new_by = {b.get("id"): b for b in new.get("blocks") or []}
    if (new.get("lang") or "fr") != (base.get("lang") or "fr"):
        name = _LANG_NAME.get(new.get("lang") or "fr", ("", ""))[1 if en else 0]
        # the count follows in chat_text (« (7 diapositives) »); the cover is named only when it was translated too
        cover = any((new.get(k) or "") != (base.get(k) or "") for k in ("title", "subtitle"))
        what = (("Deck" if deck else "Document") + f" translated into {name}" + (", cover included" if cover else "")
                if en else ("Présentation traduite" if deck else "Document traduit") + f" en {name}"
                + (", couverture comprise" if cover else ""))  # fmt: skip
        return what + ".", (f"Translated into {name}" if en else f"Traduction en {name}")
    bits: list[str] = []
    if (new.get("theme") or "") != (base.get("theme") or ""):
        from birds.harness.office import THEME_NAMES

        tn = THEME_NAMES.get(new.get("theme") or "", {}).get("en" if en else "fr", new.get("theme") or "")
        bits.append(f"{tn} theme applied" if en else f"Thème {tn} appliqué")
    for key, fr_word, en_word in (("title", "Titre", "Title"), ("subtitle", "Sous-titre", "Subtitle")):
        if (new.get(key) or "") != (base.get(key) or ""):
            bits.append(f"{en_word if en else fr_word}: {q(base.get(key) or '…')} → {q(new.get(key) or '…')}"
                        if en else f"{fr_word} : {q(base.get(key) or '…')} → {q(new.get(key) or '…')}")  # fmt: skip
    deleted = [i for i in old_ids if i not in new_by]
    if deleted:
        nums = [patch.shown_no(base, old_ids.index(i)) for i in deleted]
        if len(nums) == 1:
            t = old_by[deleted[0]].get("title") or ""
            bits.append(f"{one} {nums[0]}{' ' + q(t) if t else ''} " + ("removed" if en else f"supprimé{fem}"))
        else:
            bits.append(f"{many} {_span(nums, lang)} " + ("removed" if en else f"supprimé{fem}s"))
    for i in [x for x in new_ids if x not in old_by]:
        k = new_ids.index(i)
        nb = new_by[i]
        src = next((o for o in old_ids if o in new_by and _content(old_by[o]) == _content(nb)), None)
        if src is not None:
            n0 = patch.shown_no(base, old_ids.index(src))
            t = old_by[src].get("title") or ""
            bits.append(f"{one} {n0}{' ' + q(t) if t else ''} duplicated (new {lower} {patch.shown_no(new, k)})" if en else
                        f"{one} {n0}{' ' + q(t) if t else ''} dupliqué{fem} (nouvelle {lower} {patch.shown_no(new, k)})")  # fmt: skip
            continue
        t = nb.get("title") or ""
        prev = new_by[new_ids[k - 1]].get("title") if k else ""
        where = (f" after {q(prev)}" if prev else " at the start" if not k else "") if en else (
            f" après {q(prev)}" if prev else " en tête" if not k else "")  # fmt: skip
        bits.append(f"{one} {patch.shown_no(new, k)}{' ' + q(t) if t else ''} " + ("added" if en else f"ajouté{fem}")
                    + where)
    oc = [i for i in old_ids if i in new_by]
    nc = [i for i in new_ids if i in old_by]
    if oc != nc:
        diff = [k for k in range(len(oc)) if oc[k] != nc[k]]
        moved = next((x for x in oc if [y for y in oc if y != x] == [y for y in nc if y != x]), None)
        if len(diff) == 2 and oc[diff[0]] == nc[diff[1]] and oc[diff[1]] == nc[diff[0]]:
            a, b = new_by[nc[diff[0]]].get("title") or "", new_by[nc[diff[1]]].get("title") or ""
            n1, n2 = patch.shown_no(new, new_ids.index(nc[diff[0]])), patch.shown_no(new, new_ids.index(nc[diff[1]]))
            bits.append(f"{many} {n1} and {n2} swapped: {q(a)} now comes before {q(b)}" if en else
                        f"{many} {n1} et {n2} inversées : {q(a)} passe avant {q(b)}")  # fmt: skip
        elif moved is not None:
            t = new_by[moved].get("title") or ""
            pos = patch.shown_no(new, new_ids.index(moved))
            bits.append(f"{one} {q(t)} moved to {_ordinal(pos, lang)} position" if en else
                        f"{one} {q(t)} déplacé{fem} en {_ordinal(pos, lang)} position")  # fmt: skip
        else:
            bits.append(f"Order of the {lower}s changed" if en else f"Ordre des {lower}s modifié")
    layout_names = {"columns": ("deux colonnes", "two columns"), "section": ("intercalaire", "section divider"),
                    "image-left": ("image à gauche", "picture on the left"),
                    "image-right": ("image à droite", "picture on the right")}  # fmt: skip
    for i in [x for x in new_ids if x in old_by]:
        ob, nb = old_by[i], new_by[i]
        if _content(ob) == _content(nb):
            continue
        n = patch.shown_no(new, new_ids.index(i))
        t = nb.get("title") or ob.get("title") or ""
        if (ob.get("title") or "") != (nb.get("title") or "") and \
                _content({**ob, "title": ""}) == _content({**nb, "title": ""}):  # fmt: skip
            bits.append(f"Title of {lower} {n}: {q(ob.get('title') or '…')} → {q(t)}" if en else
                        f"Titre de la {lower} {n} : {q(ob.get('title') or '…')} → {q(t)}")  # fmt: skip
            continue
        if (ob.get("layout") or "") != (nb.get("layout") or "") and \
                _content({**ob, "layout": ""}) == _content({**nb, "layout": ""}):  # fmt: skip
            ln = layout_names.get(nb.get("layout") or "", (nb.get("layout") or "auto",) * 2)[1 if en else 0]
            bits.append(f"{one} {n} {q(t)}: layout {ln}" if en else f"{one} {n} {q(t)} : mise en page {ln}")
            continue
        so, sn = _size(ob), _size(nb)
        verb = ("shortened" if en else f"raccourci{fem}") if sn < so * 0.85 else (
            ("expanded" if en else f"développé{fem}") if sn > so * 1.15 else ("rewritten" if en else f"réécrit{fem}"))
        old_parts, new_parts = ob.get("parts") or [], nb.get("parts") or []
        if len(new_parts) > len(old_parts) and new_parts[: len(old_parts)] == old_parts:
            # « ajoute que… » appended to the section, every part of it kept (live 10/12/2026: « réécrite »)
            verb = "completed" if en else f"complété{fem}"
        lists_o = [p for p in old_parts if p.get("t") == "list"]
        lists_n = [p for p in new_parts if p.get("t") == "list"]
        lo = sum(len(p.get("items") or []) for p in lists_o)
        ln_ = sum(len(p.get("items") or []) for p in lists_n)
        # one list of the section changed (« ajoute à la liste à puces … »): its own count, never the section's lists
        # added together (live 10/12/2026: « 5 → 6 points » under a list of 4)
        changed = [(a, b) for a, b in zip(lists_o, lists_n, strict=False) if a != b] \
            if len(lists_o) == len(lists_n) else []  # fmt: skip
        if len(changed) == 1:
            lo, ln_ = len(changed[0][0].get("items") or []), len(changed[0][1].get("items") or [])
        unit = ("bullet" if en else "point") + ("s" if ln_ > 1 else "")
        extra = f" ({lo} → {ln_} {unit})" if lo and ln_ and lo != ln_ else ""
        if extra and (ln_ > lo) == (sn < so * 0.85) and (sn < so * 0.85 or sn > so * 1.15):
            verb = "rewritten" if en else f"réécrit{fem}"  # never « raccourcie (5 → 6 points) »
        if len(changed) == 1 and ln_ > lo and (changed[0][1].get("items") or [])[:lo] == (changed[0][0].get("items") or []) \
                and [p for p in old_parts if p is not changed[0][0]] == [p for p in new_parts if p is not changed[0][1]]:
            k = ln_ - lo  # only items added at the end of one list, the rest of the section as it was
            verb = "completed" if en else f"complété{fem}"
            extra = (f": {k} bullet{'s' if k > 1 else ''} added ({lo} → {ln_})" if en else
                     f" : {k} point{'s' if k > 1 else ''} ajouté{'s' if k > 1 else ''} ({lo} → {ln_})")  # fmt: skip
        types_o = [p.get("t") for p in ob.get("parts") or []]
        types_n = [p.get("t") for p in nb.get("parts") or []]
        if "cards" in types_n and "cards" not in types_o:
            k = len(next(p for p in nb["parts"] if p.get("t") == "cards").get("items") or [])
            extra = f" in {k} cards" if en else f" en {k} blocs"
            verb = "laid out" if en else f"mis{fem}"
        elif "image" in types_n and "image" not in types_o:
            extra, verb = "", ("illustrated" if en else f"illustré{fem}")
        bits.append(f"{one} {n}{' ' + q(t) if t else ''} {verb}{extra}")
    if not bits:
        return "", ""
    shown = bits[:3]
    more = len(bits) - len(shown)
    tail = (f"; and {more} more change{'s' if more > 1 else ''}" if en else
            f" ; et {more} autre{'s' if more > 1 else ''} changement{'s' if more > 1 else ''}") if more else ""  # fmt: skip
    sentence = ("; " if en else " ; ").join(shown) + tail + "."
    label = bits[0] if len(bits) == 1 else ((f"{len(bits)} changes" if en else f"{len(bits)} changements") + " · "
                                            + bits[0])  # fmt: skip
    if len(label) > 80:
        label = label[:79].rsplit(" ", 1)[0].rstrip(" :;,") + "…"
    return sentence, label


_CHART_WORD = re.compile(r"\b(?:graphi\w*|chart|diagramme|courbe|camembert|histogramme|barres?|bar chart|pie)\b", re.I)


def new_aid() -> str:
    return "a" + secrets.token_hex(6)


def _lang2(lang: str) -> str:
    return "en" if lang == "en" else "fr"


def code_doc(found: dict | None, lang: str, title: str = "", base: dict | None = None) -> dict | None:
    """The code document of a parsed answer (``code.parse_files``); on a patch turn (``base``), the files written
    replace those of the same name and the others are kept."""
    if not found or not found.get("files"):
        return None
    doc = dsl.empty("code", lang)
    doc.pop("blocks", None)
    doc["title"] = title
    files = found["files"]
    if base is not None:
        files, _ = codefiles.merge(codefiles.files_of(base), files, found.get("shown"))
    doc["code"] = codefiles.make_code(files, found.get("open"))
    return doc


def code_change(base: dict | None, doc: dict | None, lang: str) -> str:
    """What a page's new version added, named from the files (« Section « Tarifs » ajoutée à la page »), or ''."""
    added = codefiles.added_sections(base, doc)
    fr = lang != "en"
    q = (lambda x: f"« {x} »") if fr else (lambda x: f"“{x}”")
    if not added:
        links = codefiles.added_links(base, doc)  # « Ajoute le lien « Tarifs » au menu »
        if not links:
            return ""
        names = ", ".join(q(x) for x in links)
        if len(links) == 1:
            return f"Lien {names} ajouté au menu" if fr else f"{names} link added to the menu"
        return f"Liens {names} ajoutés au menu" if fr else f"{names} links added to the menu"
    if len(added) == 1:
        return f"Section {q(added[0])} ajoutée à la page" if fr else f"{q(added[0])} section added to the page"
    names = ", ".join(q(x) for x in added)
    return f"Sections {names} ajoutées à la page" if fr else f"Sections {names} added to the page"


def code_what(doc: dict, fr: bool) -> str:
    """« page web en 3 fichiers (index.html, style.css, script.js) », « script Python », « schéma »."""
    files = codefiles.files_of(doc)
    lang_ = files[codefiles.entry_index(files)]["lang"] if files else ""
    what = {"html": "page web" if fr else "web page", "svg": "image SVG" if fr else "SVG image",
            "mermaid": "schéma" if fr else "diagram", "python": "script Python" if fr else "Python script",
            "css": "feuille de style" if fr else "style sheet", "js": "script JavaScript" if fr else "JavaScript",
            }.get(lang_, "code")  # fmt: skip
    if len(files) > 1:
        names = ", ".join(f["name"] for f in files[:6])
        what += (f" en {len(files)} fichiers ({names})" if fr else f" in {len(files)} files ({names})")
    return what


class Stream:
    """Turns the text the model is writing into document snapshots for the canvas, at most every STREAM_EVERY s."""

    def __init__(self, compute: Callable[[str], dict | None], emit: Callable[[dict], None]):
        self.compute, self.emit = compute, emit
        self.text, self.last_t, self.last_sig = "", 0.0, None
        self.doc: dict | None = None

    def feed(self, piece: str) -> None:
        self.text += piece
        now = time.monotonic()
        if now - self.last_t < STREAM_EVERY and "\n" not in piece:
            return
        self.flush(now)

    def flush(self, now: float | None = None) -> None:
        try:
            doc = self.compute(self.text)
        except Exception:  # noqa: BLE001 - a snapshot that fails is skipped; the final parse decides
            return
        if doc is None:
            return
        sig = (len(doc.get("blocks") or []), len(dsl.to_dsl(doc, ids=False)))
        if sig == self.last_sig:
            return
        self.last_sig, self.last_t, self.doc = sig, now or time.monotonic(), doc
        self.emit(doc)

    def reset(self) -> None:
        self.text, self.last_sig = "", None


def chat_text(kind: str, doc: dict, lang: str, before: str = "", after: str = "", cut: bool = False,
              verb: str = "create", repairs: list[str] | None = None, version: int = 1,
              changes: list[dict] | None = None, change: str = "") -> str:  # fmt: skip
    """What the chat says about the artifact (the content itself is in the canvas, never pasted twice). ``change``:
    what a patch did, named (``describe_change``), in place of a bare « Nouvelle version »."""
    fr = lang != "en"
    if kind == "code":  # the files are in the canvas: no fence around them in the chat, not even an empty one
        before, after = codefiles.prose(before), codefiles.prose(after)
    n = len(doc.get("blocks") or [])
    title = doc.get("title") or ""
    if kind == "deck":
        n += 1  # the cover is a slide too: the same count as the canvas card and the .pptx (« 2 / 7 »)
        what = f"{n} diapositive{'s' if n > 1 else ''}" if fr else f"{n} slide{'s' if n != 1 else ''}"
    elif kind == "doc":
        what = f"{n} section{'s' if n > 1 else ''}" if fr else f"{n} section{'s' if n != 1 else ''}"
    elif kind == "sheet":
        what = sheet_what(doc, fr)  # never « (code) »: a sheet is counted in rows and columns
    else:
        what = code_what(doc, fr)
    name = NAMES.get(kind, NAMES["doc"])["fr" if fr else "en"]
    if kind == "code" and verb == "create":
        files = codefiles.files_of(doc)
        if files and files[codefiles.entry_index(files)]["lang"] == "html":
            name = "la page" if fr else "the page"
            names = ", ".join(f["name"] for f in files[:6])
            what = (f"{len(files)} fichiers ({names})" if fr else f"{len(files)} files ({names})") if len(files) > 1 \
                else (f"un fichier ({names})" if fr else f"one file ({names})")  # fmt: skip
    if kind == "doc":
        from . import templates

        tpl = templates.TEMPLATES.get(doc.get("template") or "")
        what = ", ".join(x for x in [(tpl.fr.lower() if fr else tpl.en.lower()) if tpl else "", what] if x)
        if tpl and tpl.letter:
            what = tpl.fr.lower() if fr else tpl.en.lower()
        if verb == "create":
            head = (f"Le document « {title} » est prêt dans le canevas : {what}." if fr and title
                    else f"Le document est prêt dans le canevas : {what}." if fr
                    else f"The document \"{title}\" is ready in the canvas: {what}." if title
                    else f"The document is ready in the canvas: {what}.")  # fmt: skip
            tip = ("Cliquez sur un texte pour le modifier ; « Retravailler », au-dessus de chaque section, propose deux "
                   "variantes au choix. Téléchargez-le en .docx ou en PDF depuis la carte." if fr else
                   "Click any text to edit it; \"Rework\", above each section, offers two variants to choose from. Download "
                   "it as .docx or PDF from the card.")  # fmt: skip
            parts = [head, tip]
        else:
            parts = [f"Version {version} du document ({what})." if fr else f"Version {version} of the document ({what})."]
            if change:
                parts = [f"{change.rstrip('.')} (version {version}, {what})."]
    elif verb == "create":
        head = (f"{name[:1].upper() + name[1:]} « {title} » est dans le canevas : {what}." if fr and title
                else f"{name[:1].upper() + name[1:]} est dans le canevas : {what}." if fr
                else f"{name[:1].upper() + name[1:]} \"{title}\" is in the canvas: {what}." if title
                else f"{name[:1].upper() + name[1:]} is in the canvas: {what}.")  # fmt: skip
        unit = ("une diapositive" if fr else "a slide") if kind == "deck" else ("une section" if fr else "a section")
        tip = (f"Cliquez sur un bloc pour le modifier, ou demandez-moi un changement (« ajoute {unit} sur… », "
               "« plus court »)." if fr else
               f"Click a block to edit it, or ask me for a change (\"add {unit} on…\", \"shorter\").")  # fmt: skip
        if kind == "sheet":
            tip = ("Cliquez sur une cellule pour la modifier, ou demandez-moi un changement (« ajoute une ligne Total », "
                   "« trie par … »). Téléchargez-le en .xlsx ou en CSV depuis la carte." if fr else
                   "Click a cell to edit it, or ask me for a change (\"add a Total row\", \"sort by…\"). Download it "
                   "as .xlsx or CSV from the card.")  # fmt: skip
        if kind == "code":
            tip = ("L'aperçu l'exécute à part, sans réseau ; la console et « Corriger avec Bird » sont dans le canevas."
                   if fr else "The preview runs it apart, with no network; the console and \"Fix with Bird\" are "
                   "in the canvas.")  # fmt: skip
            files = codefiles.files_of(doc)
            entry_lang = files[codefiles.entry_index(files)]["lang"] if files else ""
            if entry_lang == "mermaid":
                tip = "L'onglet Aperçu dessine le schéma." if fr else "The Preview tab draws the diagram."
            elif entry_lang not in ("html", "svg", "js", "css", "markdown"):
                tip = ("Le code est affiché et vérifié, jamais exécuté : Bird n'a pas de bac à sable d'exécution."
                       if fr else "The code is shown and checked, never run: Bird has no execution sandbox.")  # fmt: skip
        parts = [head, tip]
    else:
        of = OF.get(kind, OF["doc"])["fr" if fr else "en"]
        if kind == "code" and changes is not None and change:
            # « Section « Tarifs » ajoutée à la page (index.html +7 −0). »: what the page gained, named
            parts = [f"{change.rstrip('.')} ({codefiles.diff_text(changes, fr)})."]
        elif kind == "code" and changes is not None:
            sep = " : " if fr else ": "
            parts = [("Nouvelle version " if fr else "New version ") + of + sep + codefiles.diff_text(changes, fr) + "."]
        elif change:
            parts = [f"{change.rstrip('.')} ({what})."]
        else:
            parts = [("Nouvelle version " if fr else "New version ") + of + f" ({what})."]
    if cut:
        parts.append("La réponse a été coupée par la limite de longueur : la fin peut manquer." if fr
                     else "The answer was cut by the length limit: the end may be missing.")  # fmt: skip
    lead = before if before and len(before) <= 300 and not re.match(r"(?i)^\s*(voici|voil[àa]|here is|here's|bien s[uû]r|"
                                                                     r"d'accord|ok)\b", before) else ""  # fmt: skip
    if _EXCUSE.search(lead):
        lead = ""  # « je n'ai pas accès à vos données… » before a deck that is right there: the content speaks
    tail = after if after and len(after) <= 300 else ""
    return "\n\n".join(x for x in [lead, " ".join(parts), tail] if x)


# the answer says the artifact was changed (« je l'ai intégré dans index.html », « j'ai ajouté la section »,
# « I've updated the page »): on a turn that changed nothing, the harness never lets it stand (nothing is invented).
# Only a claim made by Bird or about the deliverable counts: a factual answer given while a deck is open (« la loi
# Climat a été modifiée en 2023 », « le sel est ajouté en fin de cuisson », « once that is done ») is not a claim.
_DONE_FR = (r"(?:ajout[ée]|int[ée]gr[ée]|modifi[ée]|mise?\s+[àa]\s+jour|remplac[ée]|r[ée][ée]crite?|corrig[ée]|"
            r"am[ée]lior[ée]|chang[ée]|raccourcie?|allong[ée]|traduite?|supprim[ée]|retir[ée]|refaite?|"
            r"r[ée]organis[ée]|restructur[ée]|enrichie?|compl[ée]t[ée])(?:e?s)?")
_DONE_EN = (r"(?:added|integrated|modified|updated|rewritten|rewrote|replaced|fixed|improved|changed|shortened|"
            r"translated|removed|deleted|reorgani[sz]ed|restructured|completed|expanded|edited)")
_DELIVERABLE = (r"(?:la\s+pr[ée]sentation|le\s+(?:document|code|site|fichier|tableau|deck)|la\s+(?:page|diapo(?:sitive)?|"
                r"section|feuille)(?:\s+\d+)?|les\s+(?:diapos?|diapositives|sections)|the\s+(?:deck|presentation|"
                r"document|page|site|file|code|slides?|sheet|section)(?:\s+\d+)?|[\w-]{1,60}\.(?:html?|css|js|py|md))")
CHANGE_CLAIM = re.compile(
    # Bird says it did it: « j'ai ajouté », « je l'ai intégré », « I've updated », « I rewrote »
    r"(?i)\b(?:j['’]ai|je\s+l['’]ai|je\s+les\s+ai|nous\s+avons)\s+(?:\w+\s+){0,2}?" + _DONE_FR + r"\b|"
    r"\b(?:i['’]ve|i\s+have)\s+(?:\w+\s+){0,2}?" + _DONE_EN + r"\b|"
    r"\bi\s+(?:just\s+|also\s+)?" + _DONE_EN + r"\b|"
    # the deliverable is said changed: « la présentation a été mise à jour », « index.html is now updated »
    r"\b" + _DELIVERABLE + r"\s+(?:a\s+été|ont\s+été|est|sont|has\s+been|have\s+been|is|are|was|were)\s+"
    r"(?:(?:maintenant|d[ée]sormais|bien|now|then)\s+)?(?:" + _DONE_FR + r"|" + _DONE_EN + r")\b|"
    # an answer that opens on « C'est fait », « Voilà, c'est corrigé », « Done! »
    r"(?m:^)\W{0,3}(?:c['’]est\s+fait|done)\b|"
    r"(?m:^)\W{0,3}(?:voil[àa],?\s+)?c['’]est\s+(?:\w+\s+)?" + _DONE_FR + r"\b|"
    r"\bvoici\s+(?:la|une)\s+(?:nouvelle\s+)?version\b|"
    r"\bvoici\s+(?:le|la)\s+(?:nouveau\s+|nouvelle\s+)?(?:code|page|site|pr[ée]sentation|document)\s+"
    r"(?:corrig|modifi|mis|mise|am[ée]lior|r[ée][ée]crit)\w*|"
    r"\bhere\s+(?:is|['’]s)\s+(?:the|a|an|your)\s+(?:new|updated|corrected|fixed|revised|improved)\b"
)
_CLAIM_SENT = re.compile(r"(?<=[.!?…])\s+|\n+")


def without_claim(text: str, lang: str, name: str) -> str:
    """``text`` with each sentence that claims a change replaced: the first by « Je n'ai pas modifié … », the next
    ones removed. The rest of the answer (a fact, a suggestion, the content written inline) is kept."""
    text = text or ""
    out, pos, said = [], 0, False
    for sep in [*_CLAIM_SENT.finditer(text), None]:
        end = sep.start() if sep else len(text)
        sent = text[pos:end]
        if CHANGE_CLAIM.search(sent):
            sent = "" if said else UNCHANGED[_lang2(lang)].format(name=name)
            said = True
        out.append(sent + (sep.group(0) if sep and sent else ""))
        pos = sep.end() if sep else end
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()


NOTHING_TO_DO = {
    "fr": "{name} est déjà ainsi : rien à changer, aucune nouvelle version.",
    "en": "{name} is already that way: nothing to change, no new version.",
}
UNCHANGED = {
    "fr": "Je n'ai pas modifié {name} cette fois : aucune nouvelle version n'a été produite. Précisez le changement "
          "(la section, le fichier ou l'élément à modifier) et je l'applique.",
    "en": "I did not change {name} this time: no new version came out. Say what to change (the section, the file "
          "or the element) and I will apply it.",
}  # fmt: skip

_EXCUSE = re.compile(r"(?i)\b(?:je n['’]ai pas (?:acc[èe]s|les donn[ée]es)|je ne (?:peux|suis) pas|"
                     r"je ne dispose pas|i (?:don['’]t|do not) have access|i cannot|i can['’]t)\b")


def memo_line(info: dict | None, lang: str = "fr") -> str:
    """One line for the turn memo (the history the model sees next): what is in the canvas, by block id."""
    if not info:
        return ""
    doc = info.get("doc") or {}
    if doc.get("kind") in ("deck", "doc"):
        heads = "; ".join(f"{b['id']} {b.get('title') or ''}"[:50] for b in (doc.get("blocks") or [])[:14])
        return f"[canvas {doc.get('kind')} v{info.get('version', '?')} « {doc.get('title', '')[:80]} »: {heads}]"
    if doc.get("kind") == "code":
        names = ", ".join(f["name"] for f in codefiles.files_of(doc))[:160]
        return f"[canvas code v{info.get('version', '?')} « {doc.get('title', '')[:80]} »: {names}]"
    if doc.get("kind") == "sheet":
        cols, rows = _sheet(doc)
        return (f"[canvas sheet v{info.get('version', '?')} « {doc.get('title', '')[:80]} »: {len(rows)} rows; "
                f"columns {', '.join(c[:30] for c in cols[:8])}]")  # fmt: skip
    return f"[canvas {doc.get('kind')} « {doc.get('title', '')[:80]} »]"


def describe(canvas: dict | None, lang: str = "fr") -> str:
    """The open deliverable in a few words, for the router (``router.decide(artifact=…)``): its kind, title, version
    and parts (« code « Vélos cargo » v4 (index.html, style.css) », « document « Rapport » v1 (3 sections : …) »).
    Built by the server from the document, never from the model's text; '' when no document is open."""
    doc = (canvas or {}).get("doc") if isinstance(canvas, dict) else None
    if not isinstance(doc, dict):
        return ""
    fr = lang != "en"
    kind = doc.get("kind") or "doc"
    name = {"code": "code", "doc": "document", "deck": "présentation" if fr else "deck",
            "sheet": "tableau" if fr else "sheet"}.get(kind, kind)  # fmt: skip
    head = f"{name} « {str(doc.get('title') or '')[:60]} » v{canvas.get('version') or 1}"
    if kind == "code":
        files = codefiles.files_of(doc)
        names = ", ".join(f["name"] for f in files)[:120]
        h = codefiles.hints(files)
        if not h.get("web"):
            return f"{head} ({names})"
        # a web page: said so (its next steps are a page's: a gallery, a section, a palette — never a mail)
        n = int(h.get("pictures") or 0)
        pics = (f", {n} image{'s' if n > 1 else ''}" if fr else f", {n} picture{'s' if n > 1 else ''}") if n else ""
        return f"{head} ({names}) — {'page web' if fr else 'web page'}{pics}"
    if kind == "sheet":
        # its columns, rows and first labels, so that the next steps are a sheet's (fill it, a column, a chart)
        cols, rows = _sheet(doc)
        firsts = "; ".join(r[0][:30] for r in rows[:5] if r and r[0])
        out = f"{head} ({sheet_what(doc, fr)}"
        if cols:
            out += (" : " if fr else ": ") + ", ".join(c[:30] for c in cols[:8])
        if firsts:
            out += (" ; lignes : " if fr else "; rows: ") + firsts
        if not rows:
            out += " ; vide, à remplir" if fr else "; empty, to fill"
        return out + ")"
    blocks = doc.get("blocks") or []
    unit = ("diapositives" if fr else "slides") if kind == "deck" else "sections"
    titles = "; ".join(str(b.get("title") or "")[:30] for b in blocks[:6] if b.get("title"))
    # counted as shown (the card, the slide footer: a deck's cover is slide 1), so an answer says the same count
    n = patch.shown_count(doc)
    cov = (", couverture comprise" if fr else ", cover included") if kind == "deck" else ""
    out = f"{head} ({n} {unit}{cov}{' : ' + titles if titles and fr else ': ' + titles if titles else ''})"
    # its own charts, so that the next steps name the one shown (« Passe « Chômage » en barres »)
    own = [p for b in blocks for p in b.get("parts") or [] if p.get("t") == "chart"]
    if own:
        c = own[-1]
        what = {"bar": ("barres", "bars"), "line": ("courbe", "line"), "pie": ("anneau", "doughnut")}.get(
            c.get("type") or "bar", ("", ""))[0 if fr else 1]  # fmt: skip
        out += (f" ; graphique « {str(c.get('title') or '')[:50]} » ({what}, {len(c.get('rows') or [])} points)" if fr
                else f"; chart \"{str(c.get('title') or '')[:50]}\" ({what}, {len(c.get('rows') or [])} points)")  # fmt: skip
    # what the conversation holds that could go into it (« insère cette courbe dans le document »)
    charts, table = canvas.get("charts") or [], canvas.get("table")
    if charts:
        t = str(charts[-1].get("title") or "")[:50]
        out += (f" ; dernier graphique de la conversation : « {t} »" if fr else f"; last chart of the conversation: \"{t}\"")
    if table:
        out += " ; un tableau vient d'être écrit dans la conversation" if fr else "; a table was just written in the conversation"
    return out


def photo_queries(doc: dict, repairs: list[str]) -> None:
    """A picture's search is the words of a real thing: the model's notation removed (« [Paris bike cargo 1] »), and
    a photo « of statistics » or « of a chart » dropped (a statistic is a chart from real data, never a photo)."""
    from . import images

    for b in doc.get("blocks") or []:
        keep = []
        for p in b.get("parts") or []:
            if p.get("t") == "image" and not p.get("media"):
                q = images.clean_query(p.get("query") or "")
                if not images.variants(q):
                    repairs.append(f"picture of a chart or a statistic dropped: {b.get('title', '')[:30]}")
                    continue
                p["query"] = q
                p["alt"] = images.clean_query(p.get("alt") or "") or q
            keep.append(p)
        b["parts"] = keep


def finish_doc(doc: dict, kind: str, words: str, lang: str, repairs: list[str] | None = None,
               free: bool = False) -> dict:  # fmt: skip
    """Defaults the model left out: a title from the request, a theme from the subject, rich blocks from bullets.
    A document also gets its template (the model's choice when it is a known one, else a hint from the words), its
    date, and keeps an author or a recipient only when the user's words name them (never an invented name)."""
    from birds.harness import office

    repairs = repairs if repairs is not None else []
    from . import placeholders

    default = convert.subject(words) or ("Présentation" if kind == "deck" and lang != "en" else
                                         "Presentation" if kind == "deck" else "Document")  # fmt: skip
    # first the format's slots, empty cards, repeated points, dead « [n] » (never shown), so a title that was only a
    # slot (« # <Titre> ») takes the default below and never stays blank
    placeholders.clean(doc, repairs, title=default)
    if not doc.get("title"):
        doc["title"] = default
    if kind in ("deck", "doc") and not doc.get("theme"):
        doc["theme"] = office.pick_theme(words + " " + doc["title"])
    from . import free as freecanvas

    # the larger model's free composition (birds/canvas/free.py): its style, pages and grid slides checked; for every
    # model, a deck's sidebar or exercise becomes what a slide draws (``free`` off: style and grid left out)
    freecanvas.settle(doc, repairs, allow=free)
    photo_queries(doc, repairs)
    if kind == "deck":
        from . import layouts

        convert.enrich(doc)
        dsl.settle_kpis(doc)  # a key figure is a real number, never a citation or a bare year
        layouts.split(doc)  # a list and a cards / steps / comparison block on one slide: two slides, nothing lost
    if kind == "doc":
        from . import templates

        dsl.merge_untitled(doc, repairs)
        from . import docops

        repairs.extend(docops.dedupe_headings(doc, new=True))  # a heading written twice (its own title, a copy)
        dsl.settle_kpis(doc)
        wrote = doc.get("template")
        doc["template"], how = templates.pick(wrote, words, doc.get("title") or "")
        doc["template_by"] = how
        if how != "model":
            repairs.append(f"template {'unknown' if wrote else 'missing'}: {doc['template']} ({how})")
        said = templates.fold(words)
        for key in ("author", "recipient"):
            name = str(doc.get(key) or "")
            tokens = [t for t in re.findall(r"\w{3,}", templates.fold(name))]
            if name and not (tokens and (all(t in said for t in tokens) if key == "author"
                                         else any(t in said for t in tokens if len(t) >= 4))):  # fmt: skip
                doc.pop(key, None)
                repairs.append(f"{key} not in the request dropped")
        doc["date"] = office._long_date(lang)
    return doc


@dataclasses.dataclass
class Plan:
    """What this turn does with the canvas, decided before any generation."""

    mode: str  # "create" | "patch" | "direct" | "reopen" (an edit asked while the panel is closed) | "restore"
    kind: str  # deck | doc | code | diagram | sheet
    aid: str
    base: dict | None = None  # the current document (patch, direct)
    version: int = 0  # its version number in the browser
    target: str | None = None  # « Demander à Bird » on one block
    ops: list[dict] | None = None  # direct operations
    said: str = ""
    variants: int = 0  # ✦ on a section: this many rewrites to choose from (2), none applied yet
    storage_full: bool = dataclasses.field(default=False, init=False)  # confirmed project quota at creation
    # the model writes freely (birds/canvas/free.py: its capabilities allow it): the free format, a larger budget
    free: bool = False
    free_tokens: int = 0
    kit: dict | None = None  # a new page: what the code kit gives it (codekit.Picked.as_dict()), set before writing
    offer: str = ""  # the chart or table the conversation holds, in the document's format (a patch about it)
    label: str = ""  # the new version's name in the version list (« Thème Nuit »), when ``said`` is a sentence
    # « make slide 2 shorter » with nothing open: the earlier request the new version is made from (its subject), so
    # a deck is never started from an empty subject (live 02/12/2026: « The Future of Work », asked by nobody)
    prior: str = ""
    chips: list | None = None  # 2-3 next steps of a design edit (intent.Edit.chips), shown under the answer
    hint: str = ""  # a design edit the model writes (a component's block, a kit pattern): one line for its prompt
    design: dict | None = None  # the EditIntent(s) of this turn and their source (model | rules), for the logs
    # « pas du tout, c'est X » on an open deck or document (router canvas « redo », review 04/12/2026): the same
    # deliverable rebuilt as its next version (``base``/``version`` kept), researched on ``research`` (the router's
    # new subject and query, the rejected sources in its ``avoid``), never on the version being replaced
    redo: bool = False
    research: object = None  # grounding.Choice of a redo
    # a new deliverable asked beside the open one (the router's « new »: « la lettre de motivation qui va avec » the
    # CV): the open one's text, given with the request so the new one is written from it, never from placeholders
    beside: str = ""
    ask: dict | None = None  # mode « ask » from the model's clarifying question (harness/clarify.py): its card
    # the pictures the conversation holds ([{name, turn, b64}], birds/web/made.pictures): an image part that names
    # one is given it (canvas/files.place)
    pictures: list | None = None
    # the charts and the last table the conversation showed (sent with the open document): a figure the model may
    # place with ``@figure`` / insert_figure (docops), never one it draws from memory
    charts: list | None = None
    table: dict | None = None
    # the words selected in the editor with « Demander à Bird » (canvas_web.canvas_of: found in the target block's
    # text): the change is aimed at them, the rest of the block kept
    quote: str = ""
    # characters of code files shown whole on a patch turn (0: code.PROMPT_BUDGET); a model with a larger answer
    # budget sees, and may rewrite, a whole long page (files_budget_for)
    files_budget: int = 0
    grid: bool = False  # a sheet's edit on its Excel grid (FREE_SHEET_PATCH): a free model only
    fmt: str = ""  # mode « deliver »: the file format the open deliverable is handed over in (deliver.format_of)


def files_budget_for(cfg) -> int:
    """The characters of files a patch turn shows the model: what its answer budget could rewrite (~3.2 characters a
    token), never less than code.PROMPT_BUDGET."""
    return max(codefiles.PROMPT_BUDGET, int(int(getattr(cfg, "code_patch_tokens", 0) or 0) * 3.2))


def design_plan(words: str, doc: dict, kind: str, aid: str, ver: int, target: str | None, lang: str,
                decide=None, *, project: bool = False) -> Plan | None:
    """A design edit (colours, fonts, layout, a component: ``intents.design_hint``): EditIntent says what, code does
    it (birds/canvas/intent.py). A direct plan when code could change the document; a question with chips when the
    words name no colour to apply; a patch with a one-line hint when the model must write the block; else None."""
    from . import intent

    e = intent.plan(words, doc, lang, target, decide, project=project)
    if e is None:
        return None
    info = {"intents": e.intents, "source": e.source}
    if e.ops:
        p = Plan("direct", kind, aid, doc, ver, None, e.ops, e.said, label=e.label or e.said[:80])
        p.chips, p.design = e.chips, info
        return p
    if e.said:  # nothing to apply: one question, its chips (never a version identical to the one shown)
        p = Plan("ask", kind, aid, doc, ver, said=e.said)
        p.chips, p.design = e.chips, info
        return p
    if e.hint:
        p = Plan("patch", kind, aid, doc, ver, target if kind in ("deck", "doc") else None)
        if e.site_restyle:
            info["site_restyle"] = True
        p.hint, p.design = e.hint, info
        return p
    return None


def plan(words: str, canvas: dict | None, lang: str, enabled: bool = True, attached: bool = False,
         decide=None) -> Plan | None:  # fmt: skip
    """The canvas plan for this turn, or None for an ordinary turn. ``canvas`` is what the browser sent of the
    artifact it shows ({'aid', 'version', 'doc', 'target'}), already validated. ``attached``: files came with the
    message (a question about them is never a creation). ``decide``: the EditIntent call of a design edit
    (``intent.decide`` bound to the model, see canvas_web.plan_for); None: the rules read it from the words."""
    if not enabled:
        return None
    if canvas and canvas.get("ref"):  # the panel is closed: only an explicit edit of a part of it reopens it
        kind = canvas.get("kind") or "deck"
        if intents.edit_ask(words, kind, shown=False):
            name = NAMES.get(kind, NAMES["doc"])[_lang2(lang)]
            said = (f"J'ai rouvert {name} dans le canevas : redemandez la modification et je l'applique." if lang != "en"
                    else f"I opened {name} again in the canvas: ask for the change again and I will make it.")  # fmt: skip
            return Plan("reopen", kind, canvas["aid"], None, int(canvas.get("version") or 1), said=said)
        canvas = None
    if canvas and isinstance(canvas.get("doc"), dict):
        doc = canvas["doc"]
        kind = doc.get("kind")
        target = canvas.get("target") if isinstance(canvas.get("target"), str) else None
        if target and patch._index(doc, target) < 0:
            target = None
        # a short unnamed edit (« plus court ») counts while the panel is shown, or on the turn right after the
        # artifact was made or changed (a phone closes its full-screen sheet to type)
        shown = canvas.get("open") is not False or bool(canvas.get("fresh"))
        if shown:
            from . import figures

            # the figures of a chart that waits for them (« nous 34 %, Alpha 28 % … »): drawn as typed, no model
            ops = figures.fill_ops(words, doc, chart=bool(_CHART_WORD.search(words)))
            if ops:
                drew = any(x.get("t") == "chart" for x in ops[0]["block"].get("parts") or [])
                said = DIRECT_SAID["chart" if drew else "table"][0 if lang != "en" else 1]
                return Plan("direct", kind, canvas.get("aid") or new_aid(), doc, int(canvas.get("version") or 1),
                            None, ops, said)  # fmt: skip
            # « insère cette courbe dans le document »: the chart (or the table) the conversation already holds is
            # placed by the harness, row for row; nothing to insert, or more than an insertion: the model's turn
            from . import inserts

            # (« ajoute cette figure au document » after a run drew one: the conversation's own picture, the same way)
            put = inserts.plan(words, doc, canvas.get("charts"), canvas.get("table"), lang,
                               pictures=canvas.get("pictures"), chart_turn=canvas.get("chart_turn", -1))  # fmt: skip
            if put:
                label = {"picture": ("Image insérée", "Picture inserted"), "chart": ("Graphique inséré", "Chart inserted"),
                         "table": ("Tableau inséré", "Table inserted")}[put[1]][0 if lang != "en" else 1]  # fmt: skip
                made = Plan("direct", kind, canvas.get("aid") or new_aid(), doc, int(canvas.get("version") or 1),
                            None, put[0], put[2], label=label)  # fmt: skip
                made.chips = insert_chips(put[1], kind, lang)
                return made
            data = data_chart_plan(words, canvas, doc, kind, lang)
            if data is not None:
                return data
            mine = own_chart_plan(words, canvas, doc, kind, lang)
            if mine is not None:
                return mine
            if kind in ("deck", "doc") and len(figures.pairs(words)) >= 2 and _CHART_WORD.search(words):
                # « voici les chiffres du graphique : pain 45 %, … » with no chart waiting: an edit of the open
                # deck (the model places the chart), not a chat answer that comments the figures
                return Plan("patch", kind, canvas.get("aid") or new_aid(), doc, int(canvas.get("version") or 1),
                            target)  # fmt: skip
        versions = canvas.get("versions") or []
        to = intents.restore_ask(words, versions, int(canvas.get("version") or 1)) if not target else None
        if to is not None and canvas.get("aid"):
            label = next((lb for n, lb in versions if n == to), "")
            en = _lang2(lang) == "en"
            said = (f"Version {to} restored" + (f" (“{label}”)" if label else "") + ": it is now the newest version; "
                    "the later ones stay in the history." if en else f"Version {to} restaurée" +
                    (f" (« {label} »)" if label else "") + " : elle devient la version la plus récente ; les suivantes "
                    "restent dans l'historique.")  # fmt: skip
            return Plan("restore", kind, canvas["aid"], doc, int(canvas.get("version") or 1),
                        ops=[{"op": "restore", "to": to, "next": max(n for n, _ in versions) + 1}], said=said,
                        label=(f"Version {to} restored" if en else f"Version {to} restaurée"))  # fmt: skip
        design = kind in ("deck", "doc", "code") and intents.design_hint(words, kind, shown=shown)
        if kind == "code" and shown:
            from . import intent

            if not attached and not target and intents.interactive_edit(words, doc):
                # Keep the existing project, its camera code and its tests. A gameplay adjustment
                # does not need a new site, a restyle or a second classifier call to infer the subject.
                return Plan("patch", kind, canvas.get("aid") or new_aid(), doc, int(canvas.get("version") or 1))
            if intent.NEW_SITE.search(words):
                design = False  # a colour in a new site's brief must not restyle the open one
            elif not design and intent.site_request(words):
                design = any(f.get("lang") == "html" for f in codefiles.files_of(doc))
        if design or intents.edit_ask(words, kind or "deck", targeted=bool(target), shown=shown) or (
                kind == "code" and shown and not target and _picture_ask(words)):  # fmt: skip
            # (« ajoute une vignette à chaque château » on an open page: its pictures, searched by the harness)
            aid = canvas.get("aid") or new_aid()
            ver = int(canvas.get("version") or 1)
            # the words alone say the change (on the block pointed at too: « supprime cette diapo », « passe au
            # thème Nuit », « ajoute une image » from ✦ are applied, never sent as a rewrite of that block)
            if not target and kind == "deck":
                cover = cover_plan(words, doc, aid, ver, lang)
                if cover is not None:
                    return cover
            found = patch.direct_ops(words, doc, target)
            if not found and not target and kind == "doc":
                from . import docops

                found = docops.title_ops(words, doc)  # « supprime la section objectifs »: by its title
            if found and found[1] in ("illustrate", "image") and kind in ("deck", "doc") and canvas.get("pictures"):
                from . import inserts

                # « ajoute cette image et commente-la » with a picture in the conversation: the model places that
                # one (it is told its name, ``offer_of``), never a search for the words « cette image »
                found = None if inserts.points_at_picture(words) else found
                own = [x for x in canvas.get("pictures") or [] if x.get("own")]
                if found and own and not patch._image_query(words) and found[1] == "illustrate":
                    # « ajoute une image au document » with a photo sent with this very message: that photo, placed
                    # (owner report: the picture asked was not inserted, a search was planned instead)
                    part = inserts.picture_part(own)
                    if part is not None:
                        after = patch._default_after(doc, words)
                        ops = [{"op": "insert", "after": after, "block": {"title": inserts.picture_title(part),
                                                                         "parts": [part], "notes": ""}}]  # fmt: skip
                        said = (f"J'ai inséré votre image « {part['file']} » dans le document." if lang != "en" else
                                f"I put your picture \"{part['file']}\" into the document.")  # fmt: skip
                        made = Plan("direct", kind, aid, doc, ver, None, ops, said,
                                    label="Image insérée" if lang != "en" else "Picture inserted")  # fmt: skip
                        made.chips = insert_chips("picture", kind, lang)
                        return made
            if found and design:
                from . import intent

                # « use purple #6D28D9 and swap slides 1 and 2 »: a compound ask is planned step by step (each
                # step's direct operation kept), never cut down to the one the words alone show
                found = found if len(intent.steps(words)) < 2 else None
            if found:
                ops, what = found
                return direct_plan(kind, aid, doc, ver, ops, what, lang)
            made = None
            if design:  # colours, fonts, layout, a component: EditIntent says what, code does it
                made = design_plan(words, doc, kind, aid, ver, target, lang, decide, project=bool(canvas.get("project")))
                if made is not None and made.mode != "patch":
                    return made
            variants = 2 if target and canvas.get("variants") and kind == "doc" else 0
            treat = kind in ("deck", "doc") and intents.picture_treatment(words)
            if not target and kind in ("deck", "doc") and not treat:
                # « améliore la section 2 », « développe la partie sur le marché »: the edit is aimed at that block
                target = patch.named_target(words, doc)
            p = Plan("patch", kind, aid, doc, ver, target, variants=variants)
            if target and not variants and isinstance(canvas.get("quote"), str):
                p.quote = canvas["quote"]
            p.offer = offer_of(canvas, words, lang)
            p.charts, p.table = canvas.get("charts"), canvas.get("table")
            if treat:  # « l'image de la diapo 1 en noir et blanc »: no picture filter; never a rewrite of the slide
                p.hint = TREAT_HINT[_lang2(lang)]
            if made is not None:  # the block the model writes, in the component EditIntent named
                p.hint, p.design = made.hint, made.design
            if kind == "code" and design and not (p.design or {}).get("site_restyle"):
                from . import intent

                p.hint = intent.site_hint(words, doc, lang) or p.hint  # « ajoute une section tarifs »: the kit's pattern
            return p
    kind = intents.ask(words, attached=attached)
    if kind is None:
        return None
    return Plan("create", kind, new_aid())


_OWN_CHART = re.compile(r"^\W*(?:(?:ok|oui|et|alors|stp|svp|please|and)[\s,!.]+){0,2}(?:peux-tu\s+|can you\s+)?"
                        r"(?:ajoute[rz]?|rajoute[rz]?|ins[èe]re[rz]?|mets?|int[èe]gre[rz]?|trace[rz]?|add|insert|put|"
                        r"draw)\s+(?:moi\s+)?(?:un|une|le|la|a|an|the)\s+(?:graphique|courbe|histogramme|diagramme|"
                        r"camembert|chart|graph|plot)\b(?P<rest>[^:]*):", re.I)  # fmt: skip
_OWN_TITLE = re.compile(r"^\s*(?:en\s+\w+\s+)?(?:de la\s+|de l['’]\s*|des\s+|du\s+|d['’]\s*|de\s+|of the\s+|of\s+|"
                        r"sur\s+|about\s+|on\s+)(?P<t>.{2,80}?)\s*$", re.I)  # fmt: skip


def own_chart_plan(words: str, canvas: dict, doc: dict, kind: str, lang: str) -> Plan | None:
    """« ajoute un graphique de la consommation : 2022 215, 2023 210, 2024 205 » on an open document: the person's
    own figures, drawn as typed (figures.pairs, « Source : vos chiffres ») in a new section, no model call (live
    09/12/2026: the router made a chart in the chat and the document said « no section to place it »)."""
    if kind != "doc":
        return None
    from . import figures, inserts

    m = _OWN_CHART.match(words or "")
    got = figures.pairs(words[m.end():]) if m else []
    if not m or len(got) < 2:
        return None
    rest = m.group("rest")
    cut = inserts.title_place(rest, doc)
    if cut:
        rest = rest[: cut[2].start()]
    # « dans le document », « à la fin » say where, not what (live 10/12/2026: « Consommation dans le document »)
    rest = re.sub(r"\s+", " ", inserts._WHERE.sub(" ", rest))
    t = _OWN_TITLE.match(rest)
    en = lang == "en"
    title = (t.group("t").strip(" ,.") if t else "") or ("Chart" if en else "Graphique")
    title = title[:1].upper() + title[1:]
    part = figures._chart_of(got, title, "en" if en else "fr")
    if cut and cut[0] == "inside":
        op = {"op": "append", "id": cut[1], "part": part}
    else:
        after = cut[1] if cut and cut[0] == "after" else patch._default_after(doc, words)
        op = {"op": "insert", "after": after, "block": {"title": title, "parts": [part], "notes": ""}}
    said = (f"J'ai tracé le graphique « {title} » avec vos chiffres et l'ai inséré dans le document." if not en else
            f"I drew the chart “{title}” from your figures and put it into the document.")  # fmt: skip
    p = Plan("direct", kind, canvas.get("aid") or new_aid(), doc, int(canvas.get("version") or 1), None, [op], said,
             label="Graphique inséré" if not en else "Chart inserted")  # fmt: skip
    p.chips = insert_chips("chart", kind, lang)
    return p


def data_chart_plan(words: str, canvas: dict, doc: dict, kind: str, lang: str) -> Plan | None:
    """« insère une courbe du bitcoin dans ce document » (owner report: an unrelated lookup, then a refusal): a chart
    of PUBLIC data asked into the open deck or document. The data tools' parsers read what the chart shows
    (``intents.chart_insertion``: « courbe du bitcoin ») and name the tool and its arguments — a hint, like every
    parser: a subject they do not know (« un graphique de nos ventes ») gives None and the turn is the model's. The
    harness then calls the tool and places ITS series (canvas_web.run_direct, op ``data_chart``): no figure written
    by the model."""
    if kind not in ("deck", "doc"):
        return None
    from birds.harness.intents import chart_insertion

    subject = chart_insertion(words, shown=True)
    if not subject:
        return None
    from . import inserts

    cut = inserts.title_place(subject, doc)
    if cut:  # « … après le calendrier »: where it goes, not what it shows
        subject = subject[: cut[2].start()].strip(" ,;")
    from birds.harness import finance_intents, opendata_intents

    try:
        hit = finance_intents.quote(subject, lang) or opendata_intents.statistics(subject, lang)
    except Exception:  # noqa: BLE001 - a parser never breaks the plan
        hit = None
    if hit is None or not getattr(hit, "tool", None) or not getattr(hit, "args", None):
        return None
    after = patch._default_after(doc, words)
    placed = inserts.title_place(words, doc)
    op = {"op": "data_chart", "tool": hit.tool, "args": dict(hit.args), "subject": subject, "after": after}
    if placed and placed[0] == "inside" and kind == "doc":
        op = {**op, "into": placed[1]}
    elif placed and placed[0] == "after":
        op["after"] = placed[1]
    said = (f"J'ai inséré le graphique « {subject} » dans le document, à partir des données de la source." if lang != "en"
            else f"I put the chart “{subject}” into the document, from the source's data.")  # fmt: skip
    p = Plan("direct", kind, canvas.get("aid") or new_aid(), doc, int(canvas.get("version") or 1), None, [op], said,
             label="Graphique inséré" if lang != "en" else "Chart inserted")  # fmt: skip
    p.chips = insert_chips("chart", kind, lang)
    return p


def numbering(doc: dict, lang: str) -> str:
    """The numbers the person sees, mapped to the tags, for the patch prompt: « Numéros vus par la personne : diapo 1 =
    la couverture (@title, @subtitle), diapo 2 = [b1], diapo 3 = [b2]… » (``patch.first_no``). A person says « la
    diapo 3 » of what is on screen; the tags alone would read as « the third block »."""
    en = lang == "en"
    deck = doc.get("kind") == "deck"
    unit = ("slide" if en else "diapo") if deck else "section"
    bits = [f"{unit} 1 = " + ("the cover (@title, @subtitle)" if en else "la couverture (@title, @subtitle)")] if deck \
        else []  # fmt: skip
    blocks = doc.get("blocks") or []
    bits += [f"{unit} {patch.shown_no(doc, i)} = [{b.get('id')}]" for i, b in enumerate(blocks[:30])]
    if not bits:
        return ""
    return ("Numbers the person sees: " if en else "Numéros vus par la personne : ") + ", ".join(bits) + "\n"


# a structural ask about the cover (« supprime la diapo 1 », « déplace la couverture à la fin »): the cover is no
# block, it stays first; said, with the next steps, never an edit of the second slide
_COVER_STRUCT = re.compile(r"\b(?:supprime[rz]?|enl[eè]ve[rz]?|retire[rz]?|efface[rz]?|vire[rz]?|delete|remove|drop|"
                           r"d[ée]place[rz]?|move|inverse[rz]?|[ée]change[rz]?|permute[rz]?|swap|duplique[rz]?|"
                           r"duplicate)\b", re.I)  # fmt: skip
# « mets la diapo 1 à la fin », « passe la couverture en position 3 »: a move said with an everyday verb
_COVER_PLACE = re.compile(r"\b(?:mets?|mettre|passe[rz]?|put)\b.*\b(?:[àa] la fin|au d[ée]but|en (?:dernier|premier|"
                          r"t[êe]te|position)|apr[èe]s|avant|(?:at|to) the (?:end|start)|after|before)\b", re.I)  # fmt: skip


def cover_plan(words: str, doc: dict, aid: str, ver: int, lang: str) -> Plan | None:
    """« Supprime la diapo 1 » on a deck: slide 1 is the cover (``patch.first_no``), never deleted, moved or
    duplicated. A short answer that says so and offers what can be done: the other slides named (« supprime les
    diapositives 1 à 4 »: « Supprimer les diapos 2 à 4 », never a partial change said done), its title, its picture.
    None when the words are not such an ask (a picture of the cover, its title: the operations or the model)."""
    if not patch.cover_said(words, doc) or not (
            _COVER_STRUCT.search(words or "") or _COVER_PLACE.search(words or "")) or \
            patch._IMAGE_WORD.search(words or ""):  # fmt: skip
        return None
    en = _lang2(lang) == "en"
    said = ("Slide 1 is the cover: it stays first and cannot be deleted, moved or duplicated. I can change its "
            "title or its picture." if en else "La diapositive 1 est la couverture : elle reste en tête et ne se "
            "supprime, ne se déplace ni ne se duplique. Je peux changer son titre ou sa photo.")  # fmt: skip
    chips = []
    blocks = doc.get("blocks") or []
    ids = [b.get("id") for b in blocks]
    others = sorted(patch.shown_no(doc, ids.index(i)) for i in dict.fromkeys(patch.refs(words, doc)))
    if blocks and patch._DELETE.search(words or ""):
        if others:  # « supprime les diapositives 1 à 4 »: the ones that can go, one click away
            span = _span(others, lang)
            many = len(others) > 1
            chips.append({"label": (f"Delete slide{'s' if many else ''} {span}" if en else
                                    f"Supprimer {'les diapos' if many else 'la diapo'} {span}"),
                          "prompt": (f"Delete slide{'s' if many else ''} {span}" if en else
                                     f"Supprime {'les diapos' if many else 'la diapo'} {span}")})  # fmt: skip
        else:  # « supprime la diapo 1 »: maybe the first slide after the cover was meant
            t = str(blocks[0].get("title") or "").strip()[:28]
            chips.append({"label": (f"Delete slide 2 “{t}”" if en else f"Supprimer la diapo 2 « {t} »") if t else
                          ("Delete slide 2" if en else "Supprimer la diapo 2"),
                          "prompt": "Delete slide 2" if en else "Supprime la diapo 2"})  # fmt: skip
    chips.append({"label": "Change the title" if en else "Changer le titre",
                  "prompt": "Change the deck's title to " if en else "Change le titre de la présentation en ",
                  "kind": "fill"})  # fmt: skip
    cover = doc.get("cover") or {}
    if cover.get("media") and not cover.get("off"):
        chips.append({"label": "Remove the cover picture" if en else "Retirer la photo de couverture",
                      "prompt": "Remove the cover picture" if en else "Retire la photo de couverture"})  # fmt: skip
    return Plan("ask", "deck", aid, doc, ver, said=said, chips=chips[:3])


def _picture_ask(words: str) -> bool:
    """The words speak of the open page's pictures: more of them, another one, or none (« pas d'images », « je ne
    veux pas d'images »: review 04/12/2026, they went to the chat as a plain answer)."""
    from . import codemedia

    return codemedia.wants(words) or bool(codemedia.edit_hint(words))


def direct_plan(kind: str, aid: str, doc: dict, ver: int, ops: list[dict], what: str, lang: str) -> Plan:
    """The plan of a change the words alone describe, with what the chat and the version list will say: the
    slide or section moved, duplicated, swapped or renamed is named (« Diapositive « Méthode » déplacée en 1re
    position »), never a bare « C'est déplacé. »."""
    en = _lang2(lang) == "en"
    said = DIRECT_SAID.get(what, ("C'est fait.", "Done."))[1 if en else 0]
    label = ""
    if what in ("move", "swap"):
        same = noop_move_plan(kind, aid, doc, ver, ops, lang)
        if same is not None:
            return same
    if what == "copy_image":
        return copy_plan(kind, aid, doc, ver, ops, lang)
    if what == "delete":
        said = deleted_said(ops, doc, lang)
        label = describe_change(doc, patch.apply_all(doc, ops)[0], lang)[1]
    elif what == "theme":
        from birds.harness.office import THEME_NAMES

        name = THEME_NAMES.get(ops[0]["theme"], {}).get(_lang2(lang), ops[0]["theme"])
        said = said.format(theme=name)
        # the version list names it like a theme picked by hand (« v2 · Thème Nuit »), not by the answer
        label = f"{name} theme" if en else f"Thème {name}"
    elif what == "illustrate":
        deck = doc.get("kind") == "deck"
        said = (("Looking for free-licence pictures for the slides that suit one." if deck else
                 "Looking for free-licence pictures for the sections that suit one.") if en else
                ("Je cherche des images libres de droits pour les diapositives qui s'y prêtent." if deck else
                 "Je cherche des images libres de droits pour les sections qui s'y prêtent."))  # fmt: skip
        label = "Pictures added" if en else "Images ajoutées"
    elif what in ("image", "cover_image"):
        said, label = image_said(ops, doc, lang)
    elif what in ("unimage", "unimage_all"):
        label = {"unimage": ("Image retirée", "Picture removed"),
                 "unimage_all": ("Images retirées", "Pictures removed")}[what][1 if en else 0]  # fmt: skip
    else:
        sentence, label = describe_change(doc, patch.apply_all(doc, ops)[0], lang)
        said = sentence or said
    return Plan("direct", kind, aid, doc, ver, None, ops, said, label=label)


def _where(doc: dict, where: str, lang: str, cap: bool = False) -> str:
    """« la couverture » / « la diapositive 3 » / « la section 2 » (``where``: « cover » or a block id), as shown."""
    en = _lang2(lang) == "en"
    if where == "cover":
        s = "the cover" if en else "la couverture"
    else:
        ids = [b.get("id") for b in doc.get("blocks") or []]
        n = patch.shown_no(doc, ids.index(where)) if where in ids else 0
        deck = doc.get("kind") == "deck"
        s = (f"slide {n}" if deck else f"section {n}") if en else (f"la diapositive {n}" if deck else f"la section {n}")
    return s[:1].upper() + s[1:] if cap else s


def copy_plan(kind: str, aid: str, doc: dict, ver: int, ops: list[dict], lang: str) -> Plan:
    """« Remplace l'image de la diapo 1 par celle de la diapo 3 »: that picture copied, said (« Image de la
    diapositive 3 reprise sur la couverture. »); when the slide named has no picture, said with the next steps,
    never a search for the words « celle de la diapo 3 » (contre-revue 03/12/2026)."""
    en = _lang2(lang) == "en"
    op = ops[0]
    src = op.get("from") or ""
    dst = "cover" if op.get("op") == "cover_image" else op.get("id") or ""
    deck = doc.get("kind") == "deck"
    if patch.picture_of(doc, src) is None:
        said = (f"{_where(doc, src, lang, True)} has no picture: nothing to copy." if en
                else f"{_where(doc, src, lang, True)} n'a pas d'image : rien à reprendre.")  # fmt: skip
        u = ("slide" if deck else "section") if en else ("diapo" if deck else "section")
        ids = [b.get("id") for b in doc.get("blocks") or []]
        no = {i: patch.shown_no(doc, ids.index(i)) for i in (src, dst) if i in ids}
        chips = []
        if dst == "cover":
            chips.append({"label": "Another cover picture" if en else "Une autre photo de couverture",
                          "prompt": "Replace the cover picture" if en else "Change la photo de couverture"})  # fmt: skip
        elif dst in no:
            chips.append({"label": f"Another picture for {u} {no[dst]}" if en else
                          f"Une autre image pour la {u} {no[dst]}",
                          "prompt": f"Replace the picture on {u} {no[dst]}" if en else
                          f"Remplace l'image de la {u} {no[dst]}"})  # fmt: skip
        if src in no:
            chips.append({"label": f"Add a picture to {u} {no[src]}" if en else f"Ajouter une image à la {u} {no[src]}",
                          "prompt": f"Add a picture to {u} {no[src]}" if en else
                          f"Ajoute une image à la {u} {no[src]}"})  # fmt: skip
        return Plan("ask", kind, aid, doc, ver, said=said, chips=chips[:3])
    said = (f"Picture of {_where(doc, src, lang)} copied to {_where(doc, dst, lang)}." if en
            else f"Image de {_where(doc, src, lang)} reprise sur {_where(doc, dst, lang)}.")  # fmt: skip
    label = (f"Picture of {_where(doc, src, lang)} copied" if en else f"Image de {_where(doc, src, lang)} reprise")
    return Plan("direct", kind, aid, doc, ver, None, ops, said, label=label)


TREAT_HINT = {
    "fr": "[Canevas] Les images du canevas n'ont pas de filtre (noir et blanc, sépia, flou) : ne change ni les couleurs, "
          "ni le thème, ni le texte ; n'écris aucune opération si rien d'autre n'est demandé.",
    "en": "[Canvas] The canvas pictures have no filter (black and white, sepia, blur): change neither the colours, the "
          "theme nor the text; write no operation if nothing else is asked.",
}  # fmt: skip


def _de(subject: str) -> str:
    """« de » before a subject, elided as French says it: « du vélo en ville » (« Le vélo en ville »), « de la ville »,
    « des vélos », « de l'été », « d'Annecy », « de piste cyclable »."""
    s = subject.strip()
    for art, to in (("le ", "du "), ("la ", "de la "), ("les ", "des ")):
        if s.lower().startswith(art):
            return to + s[len(art):]
    if re.match(r"l['’]", s, re.I):
        return "de l'" + s[2:]
    return ("d'" if re.match(r"[aeiouyàâéèêîôû]", s, re.I) else "de ") + s


def _bare_the(subject: str) -> str:
    return re.sub(r"^(?:the|an?)\s+", "", subject.strip(), flags=re.I)


def treatment_said(words: str, doc: dict, lang: str) -> tuple[str, list[dict]]:
    """The answer to a picture treatment the canvas cannot apply (« passe l'image de la diapo 1 en noir et blanc »),
    with its next steps: a picture that already is in black and white, searched; the picture removed. Never the
    accent colour (contre-revue 03/12/2026: it turned the accent black)."""
    en = _lang2(lang) == "en"
    ids = patch.refs(words, doc)
    if patch.cover_said(words, doc) and not ids:
        where = "cover"
    else:
        where = next((i for i in ids if patch.picture_of(doc, i)), None) or next(
            (b.get("id") for b in doc.get("blocks") or [] if patch.picture_of(doc, b.get("id"))), None)  # fmt: skip
        if where is None and doc.get("kind") == "deck":
            where = "cover"
    bw = bool(re.search(r"\b(?:noir (?:et|&) blanc|n\s?&\s?b|black (?:and|&) white|b\s?&\s?w|monochrome|gr[ae]y\s?scale|"
                        r"niveaux de gris)\b", words or "", re.I))  # fmt: skip
    pic = patch.picture_of(doc, where) if where else None
    subject = str((pic or {}).get("query") or (pic or {}).get("alt") or doc.get("title") or "").strip()[:60]
    said = ("The canvas pictures keep their own colours: no filter is applied, and the deck stays as it is. "
            + ("For black and white, I can look for a photo that already is." if bw else
               "I can look for another photo.") if en else
            "Les images du canevas gardent leurs couleurs d'origine : aucun filtre n'est appliqué, et la présentation "
            "reste telle quelle. " + ("Pour du noir et blanc, je peux chercher une photo qui l'est déjà." if bw else
                                     "Je peux chercher une autre photo."))  # fmt: skip
    if doc.get("kind") != "deck":
        said = said.replace("the deck", "the document").replace("la présentation", "le document")
    chips: list[dict] = []
    if where:
        ids_all = [b.get("id") for b in doc.get("blocks") or []]
        deck = doc.get("kind") == "deck"
        u = ("slide" if deck else "section") if en else ("diapo" if deck else "section")
        n = patch.shown_no(doc, ids_all.index(where)) if where in ids_all else 1
        place_en = "the cover picture" if where == "cover" else f"the picture on {u} {n}"
        place_fr = "la photo de couverture" if where == "cover" else f"l'image de la {u} {n}"
        tone_en, tone_fr = (" in black and white", " en noir et blanc") if bw else ("", "")
        if subject:
            chips.append({"label": ("A black-and-white photo" if en else "Une photo en noir et blanc") if bw else
                          ("Another photo" if en else "Une autre photo"),
                          "prompt": f"Replace {place_en} with a photo of {_bare_the(subject)}{tone_en}" if en else
                          f"Remplace {place_fr} par une photo {_de(subject)}{tone_fr}"})  # fmt: skip
        if pic:
            chips.append({"label": "Remove the picture" if en else "Retirer l'image",
                          "prompt": f"Remove {place_en}" if en else f"Retire {place_fr}"})  # fmt: skip
    return said, chips[:3]


def noop_move_plan(kind: str, aid: str, doc: dict, ver: int, ops: list[dict], lang: str) -> Plan | None:
    """A move that leaves the order as it is (« déplace la 2 en position 1 »: slide 1 is the cover, slide 2 already
    follows it; « mets la dernière diapo à la fin »): said, with 2-3 next steps, never « C'est déplacé. » over an
    unchanged deck (contre-revue 03/12/2026). None when the move changes something."""
    blocks = doc.get("blocks") or []
    ids = [b.get("id") for b in blocks]
    new = patch.apply_all(doc, ops)[0]
    if [b.get("id") for b in new.get("blocks") or []] != ids or not ops or ops[0].get("id") not in ids:
        return None
    en = _lang2(lang) == "en"
    deck = doc.get("kind") == "deck"
    i = ids.index(ops[0]["id"])
    n = patch.shown_no(doc, i)
    title = str(blocks[i].get("title") or "").strip()[:40]
    if en:
        unit = "Slide" if deck else "Section"
        name = f"{unit} {n}" + (f" “{title}”" if title else "")
        if i == 0 and deck:
            said = f"Slide 1 is the cover: it stays first. {name} is already the first one after it: nothing to change."
        elif i == 0:
            said = f"{name} is already the first one: nothing to change."
        elif i == len(ids) - 1:
            said = f"{name} is already the last one: nothing to change."
        else:
            said = f"{name} is already in {_ordinal(n, 'en')} position: nothing to change."
    else:
        unit = "La diapositive" if deck else "La section"
        name = f"{unit} {n}" + (f" « {title} »" if title else "")
        if i == 0 and deck:
            said = (f"La diapositive 1 est la couverture : elle reste en tête. {name} est déjà la première après "
                    "elle : rien à changer.")  # fmt: skip
        elif i == 0:
            said = f"{name} est déjà la première : rien à changer."
        elif i == len(ids) - 1:
            said = f"{name} est déjà la dernière : rien à changer."
        else:
            said = f"{name} est déjà en {_ordinal(n, 'fr')} position : rien à changer."
    u = ("slide" if deck else "section") if en else ("diapo" if deck else "section")
    us = u + "s"
    chips = []
    if i < len(ids) - 1:
        chips.append({"label": f"Move {u} {n} to the end" if en else f"Mettre la {u} {n} à la fin",
                      "prompt": f"Move {u} {n} to the end" if en else f"Déplace la {u} {n} à la fin"})  # fmt: skip
    if i > 0:
        chips.append({"label": f"Move {u} {n} to the start" if en else f"Mettre la {u} {n} au début",
                      "prompt": f"Move {u} {n} to the start" if en else f"Déplace la {u} {n} au début"})  # fmt: skip
    if len(ids) > 1:
        a, b = (n, n + 1) if i < len(ids) - 1 else (n - 1, n)
        chips.append({"label": f"Swap {us} {a} and {b}" if en else f"Inverser les {us} {a} et {b}",
                      "prompt": f"Swap {us} {a} and {b}" if en else f"Inverse les {us} {a} et {b}"})  # fmt: skip
    if deck and i == 0:
        chips.append({"label": "Change the title" if en else "Changer le titre",
                      "prompt": "Change the deck's title to " if en else "Change le titre de la présentation en ",
                      "kind": "fill"})  # fmt: skip
    return Plan("ask", kind, aid, doc, ver, said=said, chips=chips[:3])


def image_said(ops: list[dict], doc: dict, lang: str) -> tuple[str, str]:
    """(the answer, the version's label) of a picture searched for a slide, a section or the cover: « Je cherche une
    autre image pour la diapositive 2. » when it had one, « Je cherche une image pour la diapositive 4. » when it had
    none (revue 03/12/2026: « Je cherche une autre image » on a slide without any), « Je cherche une autre photo de
    couverture. » for the cover; numbered as shown (``patch.shown_no``)."""
    en = _lang2(lang) == "en"
    if ops and ops[0].get("op") == "cover_image":
        cover = doc.get("cover") or {}
        had = bool(cover.get("media")) and not cover.get("off")
        if en:
            return ("Looking for another cover picture." if had else "Looking for a cover picture."), \
                ("Cover picture replaced" if had else "Cover picture added")  # fmt: skip
        return ("Je cherche une autre photo de couverture." if had else "Je cherche une photo de couverture."), \
            ("Photo de couverture remplacée" if had else "Photo de couverture ajoutée")  # fmt: skip
    blocks = doc.get("blocks") or []
    ids = [b.get("id") for b in blocks]
    idx = [ids.index(o["id"]) for o in ops if o.get("id") in ids]
    had = bool(idx) and all(any(p.get("t") == "image" and (p.get("media") or p.get("query"))
                                for p in blocks[i].get("parts") or []) for i in idx)  # fmt: skip
    deck = doc.get("kind") == "deck"
    nums = sorted(patch.shown_no(doc, i) for i in idx)
    one = len(nums) == 1
    if en:
        unit = ("slide" if one else "slides") if deck else ("section" if one else "sections")
        where = f" for {unit} {_span(nums, lang)}" if nums else ""
        what = ("another picture" if had else "a picture") if one else ("other pictures" if had else "pictures")
        return f"Looking for {what}{where}.", ("Picture replaced" if had else "Picture added")
    unit = ("la diapositive" if one else "les diapositives") if deck else ("la section" if one else "les sections")
    where = f" pour {unit} {_span(nums, lang)}" if nums else ""
    what = ("une autre image" if had else "une image") if one else ("d'autres images" if had else "des images")
    return f"Je cherche {what}{where}.", ("Image remplacée" if had else "Image ajoutée")


def offer_of(canvas: dict, words: str, lang: str) -> str:
    """What the conversation holds for a patch that speaks of a chart, a table or a picture (``inserts.offer_text``,
    ``files.offer_text``), else ''."""
    from . import files as convfiles
    from . import inserts

    bits = []
    if re.search(rf"\b(?:{inserts._CHART}|{inserts._TABLE})\b", words or "", re.I):
        bits.append(inserts.offer_text(canvas.get("charts"), canvas.get("table"), lang))
    if re.search(rf"\b(?:{inserts._CHART}|{inserts._PICTURE})\b|\.(?:png|jpe?g|webp|gif)\b", words or "", re.I):
        bits.append(convfiles.offer_text(canvas.get("pictures"), lang))
    return "\n\n".join(b for b in bits if b)


def insert_chips(what: str, kind: str, lang: str) -> list[dict]:
    """The 2-3 next steps after the harness placed a chart, a table or a picture in the open deliverable."""
    fr = lang != "en"
    thing = {"picture": ("l'image", "the picture"), "chart": ("le graphique", "the chart"),
             "table": ("le tableau", "the table")}[what][0 if fr else 1]  # fmt: skip
    if fr:
        steps = [("Ajouter un commentaire", f"Ajoute deux phrases qui commentent {thing}")]
        if what == "picture":
            steps.append(("Ajouter une légende", "Ajoute une légende à l'image"))
        steps.append(("Exporter en PDF", "Exporte en PDF"))
    else:
        steps = [("Add a comment", f"Add two sentences that comment on {thing}")]
        if what == "picture":
            steps.append(("Add a caption", "Add a caption to the picture"))
        steps.append(("Export as PDF", "Export as PDF"))
    return [{"label": a, "prompt": b} for a, b in steps]


def turn_message(p: Plan, user_sent: str, lang: str, *, attached: bool = False) -> str:
    """The user message the model gets on a canvas turn: the user's words, then the format or the outline."""
    lg = _lang2(lang)
    direction = ""
    if p.mode == "create" and p.kind == "deck" and not (p.base or p.redo or attached):
        from . import deck_directions

        direction = deck_directions.suggest(user_sent, lg)
    if p.mode == "create" and p.free and p.kind in ("deck", "doc"):
        from . import free

        return user_sent + "\n\n" + free.spec_text(p.kind, lg) + direction
    if p.mode == "create":
        free_code = p.kind == "code" and p.kit is not None and bool(p.kit.get("free") or p.kit.get("open"))
        spec = CODE_FREE_SPEC if free_code else SPEC["diagram" if p.kind == "diagram" else p.kind]
        out = user_sent + "\n\n" + spec[lg] + direction
        if p.kind == "code" and p.kit is not None:
            from . import codekit

            more = codekit.context(p.kit, lg, words=user_sent)
            if more:
                out += "\n\n" + more
        return out
    doc = p.base or {}
    if doc.get("kind") == "code":
        from . import codekit

        files = codefiles.files_of(doc)
        shown, _ = codefiles.prompt_files(files, _budget(p))
        # a page a model wrote freely keeps the preview's facts on its edits and fixes, and a page that reads an API
        # its entry and the rule on data (never a guess when « Corriger » meets a blocked fetch)
        more = codekit.edit_context((doc.get("code") or {}).get("kit"), lg)
        return (user_sent + "\n\n" + CODE_PATCH[lg].format(files=shown) + ("\n\n" + more if more else "")
                + ("\n\n" + p.hint if p.hint else ""))
    more = ("\n\n" + p.offer if p.offer else "") + ("\n\n" + p.hint if p.hint else "")
    if p.free and doc.get("kind") in ("deck", "doc"):
        from . import free

        more += "\n\n" + free.patch_note(doc["kind"], lg)
    if doc.get("kind") == "sheet" and p.grid:
        sh = doc.get("sheet") or {}
        return user_sent + "\n\n" + FREE_SHEET_PATCH[lg].format(n=len(sh.get("rows") or []),
                                                               m=len(sh.get("columns") or []),
                                                               table=grid_table(doc)) + more  # fmt: skip
    if doc.get("kind") == "sheet":
        sh = doc.get("sheet") or {}
        return user_sent + "\n\n" + SHEET_PATCH[lg].format(n=len(sh.get("rows") or []), m=len(sh.get("columns") or []),
                                                          table=dsl.to_dsl(doc).strip()) + more  # fmt: skip
    if p.target:
        b = next(x for x in doc.get("blocks") or [] if x.get("id") == p.target)
        if p.variants:
            return user_sent + "\n\n" + VARIANTS[lg].format(block=dsl.block_dsl(b, ids=False))
        short = length_hint(b, user_sent, lg)
        if short:  # « raccourcis … »: a shorter block is the task, not « réécris-le complet » (which it copied)
            return user_sent + "\n\n" + short.format(block=dsl.block_dsl(b, ids=True)) + more
        aim = ("\n" + QUOTE[lg].format(quote=p.quote)) if p.quote else ""
        return user_sent + "\n\n" + TARGET[lg].format(block=dsl.block_dsl(b, ids=True)) + aim + more
    if doc.get("kind") == "doc":
        from . import docops

        return user_sent + "\n\n" + DOC_PATCH[lg].format(outline=docops.outline_for(doc, user_sent),
                                                         numbers=numbering(doc, lg)) + more  # fmt: skip
    return user_sent + "\n\n" + PATCH[lg].format(outline=dsl.outline(doc), numbers=numbering(doc, lg)) + more


def length_hint(block: dict, words: str, lg: str) -> str:
    """« raccourcis la section contexte »: the block's prompt with the length asked, counted by the harness (live
    10/12/2026: told « réécris uniquement ce bloc, complet », the 4B wrote it back word for word, twice); ``{block}``
    is left to fill. '' when the words do not ask to shorten."""
    if not patch._SHORT_ASK.search(words or ""):
        return ""
    n = len(dsl.block_dsl(block, ids=False).split())
    k = max(5, round(n * 0.6))
    if lg == "en":
        return (f"[Canvas] The block to shorten ({n} words):\n{{block}}\nWrite a shorter version of it, at most {k} "
                "words, in the same format (# Title, then its content), the essential facts and figures kept. Never "
                "copy it as it is.")  # fmt: skip
    return (f"[Canevas] Le bloc à raccourcir ({n} mots) :\n{{block}}\nÉcris-en une version plus courte, au plus {k} "
            "mots, dans le même format (# Titre, puis son contenu), l'essentiel et les chiffres gardés. Ne le recopie "
            "jamais tel quel.")  # fmt: skip


def compute_for(p: Plan, words: str, lang: str, settle: bool = False) -> Callable[[str], dict | None]:
    """The function that turns the model's text (partial or final) into the document it describes. ``settle`` (code,
    for an answer the length limit cut): only what the model finished counts — a file it was still rewriting is
    left as it was (never replaced by its truncated copy), the complete SEARCH/REPLACE blocks of an unfinished
    answer are applied; the function's ``unfinished`` then names that file ('' when the answer ended by itself)."""
    if p.kind in ("code", "diagram") or (p.base or {}).get("kind") == "code":
        want = "mermaid" if p.kind == "diagram" else None

        base = p.base if (p.base or {}).get("kind") == "code" else None
        shown = codefiles.prompt_files(codefiles.files_of(base), _budget(p))[1] if base else None

        def code(text: str) -> dict | None:
            found = codefiles.parse_files(text, want)
            code.unfinished = ""
            if settle and found is not None and found.get("open"):
                code.unfinished = name = found["open"]
                found["files"] = [f for f in found["files"] if f["name"] != name or codefiles.is_edit(f["text"])]
                found["open"] = None
            if found is not None:
                found["shown"] = shown
                if p.mode == "create" and p.kit is not None and not p.kit.get("free") and not want:
                    from . import codekit

                    # Bird's design system, never the model's; a page entirely the model's own gets none (a full-screen
                    # WebGL game must not get the kit's paddings and backgrounds)
                    # and a model allowed free creation that wrote its own design anyway (« open »: Bird 35B) has it
                    # run as written: the kit is offered, never imposed
                    if not codekit.is_free(p.kit) and not (p.kit.get("open") and codekit.own_design(found["files"])):
                        found["files"] = codekit.apply_kit(found["files"])
                elif base is not None and not want:
                    from . import codekit

                    found["files"] = codekit.guard_patch(found["files"], codefiles.files_of(base))
            title = (p.base or {}).get("title") or (found and codefiles.page_title(found["files"])) or \
                convert.subject(words)
            doc = code_doc(found, lang, title, base)
            if doc is not None and p.mode == "create" and p.kit is not None and not want:
                doc["code"]["kit"] = dict(p.kit)
            return doc

        code.unfinished = ""
        return code
    if p.mode == "create":
        kind = p.kind

        def create(text: str) -> dict | None:
            _, content, _ = dsl.split_answer(text)
            doc = dsl.parse(content, kind, lang)
            if doc["blocks"]:
                from . import placeholders

                placeholders.clean(doc, calls=False)  # the preview never shows « <option A> », even while it is written
            return doc if doc["blocks"] else None

        return create

    if (p.base or {}).get("kind") == "sheet":
        return lambda text: sheet_from_answer(text, p.base, p.grid)

    def patched(text: str) -> dict | None:
        ops, how = patch.parse_patch(text, p.base, words, p.target, sources=sources_of(p))
        if not ops or how == "read":
            return None
        doc = patch.apply_all(p.base, ops)[0]
        if (p.base or {}).get("kind") == "doc":
            from . import docops

            doc = docops.guard(p.base, doc, words, p.target).doc  # the preview never shows a damaged section
        return doc

    return patched


def sources_of(p: Plan) -> dict:
    """What the conversation holds that an ``insert_figure`` / ``@figure`` may place (docops.figure_part): the
    charts and the table the browser sent with the open document, the pictures (uploads, a run's figures)."""
    return {"charts": list(p.charts or []), "table": p.table,
            "pictures": [{k: v for k, v in x.items() if k in ("name", "turn", "own")} for x in p.pictures or []]}


def sink_for(captured: list[dict]):
    """The ``canvas_sink`` set on the turn's config: a trained file tool called anyway is captured here (its
    arguments become the document) instead of writing a file."""

    def sink(tool: str, args: dict, ctx) -> str:
        captured.append({"tool": tool, "args": dict(args)})
        n = len(args.get("slides") or args.get("sections") or args.get("rows") or [])
        return (f"The content ({n} items) is now shown to the user in the canvas beside the chat, where they can "
                "edit and download it. Do not repeat it: answer in one or two sentences.")  # fmt: skip

    return sink


def derive_agent(agent, hooks, sink, hide: tuple[str, ...] = (), max_tokens: int = CANVAS_MAX_TOKENS,
                 keep_only: set[str] | None = None, kind: str = "", mode: str = "create", base=None,
                 redo=None, research=None):  # fmt: skip
    """A copy of the turn's agent for a canvas turn: same model, network and limits, a larger answer budget,
    the file tools captured by ``sink`` and the ``hide`` tools left out of the tool block. ``mode`` and ``base``
    (the version being edited): research before writing reuses its subject and never re-audits what it held."""
    from birds.harness import Agent

    cfg = dataclasses.replace(agent.cfg, max_tokens=max(agent.cfg.max_tokens, max_tokens))
    if keep_only is not None:  # nor pre-called by the harness (a widget prefill checks the allowlist)
        cfg.allowed_tools = tuple(t for t in cfg.allowed_tools if t in keep_only)
    if research is not None and mode == "create":
        # a new web page about a real subject (codekit's ``subject``): researched before writing by the harness
        # (agent._ground), with the deployment's research tools, never offered to the model writing the page
        cfg.canvas_research = research
        cfg.canvas_research_tools = tuple(t for t in agent.cfg.allowed_tools if t in RESEARCH_TOOLS)
    cfg.canvas_sink = sink  # read by the file tools (tools/files.py) and by the agent's file reminders
    cfg.canvas_kind = kind  # read by the task plan (plan.for_canvas): the canvas is the deliverable
    # a page's code (created or edited): the model's coding sampling for the reasoning, the answer and its continuation
    # (models.ModelSpec.sampling_for; {} for Bird S 4B: its requests unchanged)
    cfg.sampling_task = "code" if kind == "code" else ""
    cfg.canvas_mode = mode  # create | patch | …: an edit never researches a new subject (agent._ground)
    # a redo (the user said the deliverable is about the wrong thing): the router's new subject, the rejected
    # version's sources set aside; nothing of that version is kept from the audit (canvas_keep stays unset)
    cfg.canvas_redo = redo if redo is not None and getattr(redo, "subject", "") else None
    if mode != "create" and isinstance(base, dict):
        from birds.harness import crew_checks as cc
        from birds.harness import grounding

        cfg.canvas_research = grounding.subject_of(base)  # the subject the first version was researched on
        cfg.canvas_keep = cc.flat_text(base)  # what it already holds: never removed by the audit (files._ground)
    a = Agent(agent.llm, agent.tok, cfg, confirm=agent.confirm, http=agent.http, search=agent.search, hooks=hooks)
    from birds.harness import router as _router

    # the canvas branch is chosen: a plan kept aside because the endpoint was waking becomes the turn's plan
    _router.keep_transient(agent)
    for key in ("_router_memo", "_open_artifact"):  # the router's answer of this turn is not asked twice
        if getattr(agent, key, None) is not None:
            setattr(a, key, getattr(agent, key))
    a.tools = [t for t in a.tools if t["function"]["name"] not in hide
               and (keep_only is None or t["function"]["name"] in keep_only)]  # fmt: skip
    return a


def _whole(base: dict | None, doc: dict) -> bool:
    """The patch rewrote the whole document (a translation of it, not of one slide or of its title): at least 80 %
    of its blocks changed. « Réécris la conclusion en anglais » or ✦ « traduis » on one slide never flips the language
    of the whole deck (its exports, its dates), nor says « Présentation traduite »."""
    if not isinstance(base, dict):
        return False
    old = {b.get("id"): _content(b) for b in base.get("blocks") or []}
    blocks = doc.get("blocks") or []
    if not blocks:
        return False
    changed = sum(1 for b in blocks if old.get(b.get("id")) != _content(b))
    return changed >= 0.8 * len(blocks)


def settle_patch(p: Plan, doc: dict, words: str, lang: str) -> tuple[str, str] | None:
    """After a deck or document patch: the language a translation asked for is set on the new version (its exports
    follow it), then what changed is named — (sentence, label) for the chat and the version list. None when the new
    version is identical to its base: no version, and the answer says so (never « Nouvelle version »)."""
    if (p.base or {}).get("kind") == "sheet" or doc.get("kind") == "sheet":
        return None if same_sheet(p.base, doc) else describe_sheet_change(p.base, doc, lang)
    to = intents.translate_to(words)
    if to and to != (doc.get("lang") or "fr") and not p.target and _whole(p.base, doc):
        doc["lang"] = to
    if same_doc(p.base, doc):
        return None
    return describe_change(p.base, doc, lang)
