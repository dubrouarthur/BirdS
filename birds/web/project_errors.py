"""Why a tool of Bird's own code project failed, for the page: a stable code, small numbers and one calm sentence.

Owner's report, 11/12/2026: four failed ``project_edit`` in a row read « L'outil a répondu par une erreur : rien
d'autre n'a été fait. » on a card titled « serveur MCP ». The project's tools are Bird's own (``codegit_tools``), but
they travel as extra tools, so their failure got the sentence written for a remote MCP server and the reason (the
text to replace is not in the file, it appears three times, the file changed since it was read) stayed hidden.

What is read here is the harness's own refusal (``gitrepo.GitError``: « code: detail », and ``exactedit.EditError``
inside « edit_failed »), never the model's text; what leaves is a code, a count, a few line numbers and a sentence in
the person's language. The English detail written for the model does not reach the page.
"""

from __future__ import annotations

import re

_CODE = re.compile(r"^([a-z][a-z_]{1,39})(?:: |$)")
_COUNT = re.compile(r"matches (\d+) (?:times|places)")
_LINES = re.compile(r"\(lines ([\d, …]+)\)")
_LIMIT = re.compile(r"more than (\d+) at once")
MAX_LINES = 8

# code -> (français, English). {file}: the file's name; {n}: a count; both are filled from the harness's own data.
MESSAGES: dict[str, tuple[str, str]] = {
    "edit_not_found": (
        "Le texte à remplacer n'a pas été trouvé dans {file}.",
        "The text to replace was not found in {file}.",
    ),
    "edit_many": (
        "Le texte à remplacer apparaît {n} fois dans {file} : Bird ne sait pas lequel changer.",
        "The text to replace appears {n} times in {file}: Bird cannot tell which one to change.",
    ),
    "edit_several": (
        "Le texte à remplacer apparaît plusieurs fois dans {file} : Bird ne sait pas lequel changer.",
        "The text to replace appears several times in {file}: Bird cannot tell which one to change.",
    ),
    # the text to replace is missing and the replacement stands somewhere in the file: the change may be made
    # already, or the text to replace was misquoted (exactedit._done); the page says what is known, never « done »
    "edit_done": (
        "Le texte à remplacer n'est pas dans {file}, mais le texte de remplacement s'y trouve déjà.",
        "The text to replace is not in {file}, but the replacement text is already there.",
    ),
    "edit_empty": (
        "Aucun texte à remplacer n'a été indiqué pour {file}.",
        "No text to replace was given for {file}.",
    ),
    "edit_same": (
        "Le texte de remplacement est identique à l'original : rien ne changerait dans {file}.",
        "The replacement is the same as the original: nothing would change in {file}.",
    ),
    "edit_overlap": (
        "Deux remplacements touchent le même passage de {file}.",
        "Two replacements touch the same passage of {file}.",
    ),
    "edit_too_many": (
        "Trop de remplacements en une seule fois dans {file}.",
        "Too many replacements at once in {file}.",
    ),
    "edit_failed": (
        "La modification n'a pas pu être appliquée à {file}.",
        "The change could not be applied to {file}.",
    ),
    "not_read": (
        "Bird doit relire {file} avant de le modifier.",
        "Bird has to read {file} before changing it.",
    ),
    "changed_since_read": (
        "{file} a changé depuis sa lecture.",
        "{file} has changed since it was read.",
    ),
    "not_found": ("{file} n'existe pas dans le projet.", "{file} does not exist in the project."),
    "binary": ("{file} n'est pas un fichier texte.", "{file} is not a text file."),
    "omission": (
        "Le nouveau contenu de {file} était incomplet (un passage remplacé par un raccourci) : rien n'a été enregistré.",
        "The new content of {file} was incomplete (a passage replaced by a placeholder): nothing was saved.",
    ),
    "too_large": ("{file} serait trop volumineux.", "{file} would be too large."),
    "exists": ("Un fichier porte déjà ce nom.", "A file already has this name."),
    "bad_path": ("Ce chemin de fichier n'est pas accepté.", "This file path is not accepted."),
    "bad_rev": ("Cette version ne peut pas être rétablie.", "This version cannot be brought back."),
    "conflict": (
        "Le projet a changé pendant l'enregistrement : rien n'a été écrasé.",
        "The project changed while saving: nothing was overwritten.",
    ),
    "empty_message": ("La description du changement manquait.", "The description of the change was missing."),
    "bad_search": ("La recherche était trop courte ou mal formée.", "The search was too short or malformed."),
    "bad_command": ("Cette commande n'est pas acceptée.", "This command is not accepted."),
    "runner_down": (
        "L'ordinateur distant de Bird ne répond pas pour le moment.",
        "Bird's remote computer is not answering for now.",
    ),
    "runner": ("La commande n'a pas pu être lancée.", "The command could not be started."),
    "bg_full": ("Trop de tâches tournent déjà en arrière-plan.", "Too many tasks already run in the background."),
    "bad_arguments": ("La demande était mal formée.", "The request was malformed."),
    "blocked": ("Action refusée par la politique de sécurité.", "Action refused by the security policy."),
    "failed": ("L'action n'a pas abouti dans le projet.", "The action did not go through in the project."),
}
# the codes whose sentence names a file: without one (a search, an output id), the plain sentence is used
_NEEDS_FILE = {c for c, (fr, _) in MESSAGES.items() if "{file}" in fr}
_PLAIN = {"not_found": "failed", "binary": "failed", "too_large": "failed", "omission": "failed"}
_FILE_WORD = ("le fichier", "the file")


def _edit_reason(detail: str) -> tuple[str, dict]:
    """The reason inside « edit_failed » / « bad_edit » (birds/canvas/exactedit.py, codegit_tools.run_edit)."""
    data: dict = {}
    if "already is" in detail:
        return "edit_done", data
    m = _COUNT.search(detail)
    if m:
        data["n"] = int(m.group(1))
        lines = _LINES.search(detail)
        if lines:
            data["lines"] = [int(x) for x in re.findall(r"\d+", lines.group(1))][:MAX_LINES]
        return "edit_many", data
    if "appears several times" in detail:
        return "edit_several", data
    if "not in the file" in detail:
        return "edit_not_found", data
    if "is empty" in detail or "at least one edit" in detail:
        return "edit_empty", data
    if "are the same" in detail:
        return "edit_same", data
    if "touch the same text" in detail or "overlap" in detail:
        return "edit_overlap", data
    if _LIMIT.search(detail) or "at most" in detail or "replacements in one call" in detail:
        return "edit_too_many", data
    return "edit_failed", data


def explain(error: object, failed: dict | None = None, *, path: str = "", decision: str = "", lang: str = "fr") -> dict:
    """``{"code", "summary", "n"?, "lines"?}`` for a failed step of a project tool.

    ``error``: the step's error as the harness wrote it (« edit_failed: edit 1: `old` matches 3 times … »).
    ``failed``: what the harness recorded on the step (``info.studio.failed``: its ``code`` wins when it is one of
    ours, so a tool that raises with a code needs nothing parsed). ``path``: the file the call named.
    """
    text = str(error or "")
    code = str((failed or {}).get("code") or "")
    detail = str((failed or {}).get("detail") or "")
    if code in ("", "tool_error") or (code not in MESSAGES and code != "bad_edit"):
        m = _CODE.match(text)
        code = m.group(1) if m else ""
        detail = text[m.end():] if m else text
    elif not detail:
        detail = text
    data: dict = {}
    if decision == "blocked":
        code = "blocked"
    elif code in ("edit_failed", "bad_edit"):
        code, data = _edit_reason(detail)
    elif text.startswith("invalid arguments"):
        code = "bad_arguments"
    elif code not in MESSAGES:
        code = "failed"
    name = str(path or "").replace("\\", "/").rstrip("/").split("/")[-1][:80]
    if not name and code in _PLAIN:
        code = _PLAIN[code]
    en = lang == "en"
    summary = MESSAGES[code][1 if en else 0].format(file=name or _FILE_WORD[1 if en else 0], n=data.get("n", 0))
    if not name and code in _NEEDS_FILE:  # « Le fichier a changé depuis sa lecture. »
        summary = summary[0].upper() + summary[1:]
    return {"code": code, "summary": summary, **data}
