"""Skills of Bird AI Studio: a named instruction pack in the SKILL.md style (Anthropic Agent Skills).

    ---
    name: compte-rendu-reunion
    description: Rédige un compte rendu de réunion structuré (décisions, actions, responsables, échéances).
    ---
    # Compte rendu
    1. …

Validation is done here, on the server, for every save and every run (the page runs the same rules for instant
feedback, ``static/studio-data.js``). At run time only the index (name + description) is shown to the model, in one
short structured call (``runner.pick_skills``); the body of a chosen skill is loaded for that turn only (progressive
disclosure): a 4B model keeps its context for the conversation.
"""

from __future__ import annotations

import re
import unicodedata

MAX_BYTES = 20_000  # the whole file, frontmatter included
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_SKILLS_PER_AGENT = 6
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_FRONT = re.compile(r"\A﻿?---[ \t]*\r?\n(?P<head>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(?P<body>.*)\Z", re.S)
_KEY = re.compile(r"^(?P<key>[A-Za-z][\w-]{0,40})\s*:\s*(?P<value>.*)$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# chat-template markers have nothing to do in a skill: refused, not silently defanged (the author sees why)
_TEMPLATE = re.compile(r"<\|[^|<>\n]{1,40}\|>|</?(?:tool_call|tool_response|think)>", re.I)


class SkillError(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


MESSAGES = {
    "too_large": ("Le fichier dépasse 20 ko.", "The file is larger than 20 kB."),
    "no_frontmatter": (
        "Il manque l'en-tête entre deux lignes « --- » (name et description).",
        "The header between two « --- » lines (name and description) is missing.",
    ),
    "no_name": ("Le champ « name » est obligatoire.", "The « name » field is required."),
    "bad_name": (
        "« name » : lettres minuscules, chiffres et tirets, 64 caractères au plus.",
        "« name »: lowercase letters, digits and hyphens, 64 characters at most.",
    ),
    "no_description": ("Le champ « description » est obligatoire.", "The « description » field is required."),
    "long_description": ("La description dépasse 1 024 caractères.", "The description is longer than 1,024 characters."),
    "empty_body": ("Le corps de la compétence est vide.", "The skill's body is empty."),
    "control": ("Le fichier contient des caractères de contrôle.", "The file holds control characters."),
    "template": (
        "Le fichier contient des balises réservées au modèle (<|…|>, <tool_call>…).",
        "The file holds markers reserved for the model (<|…|>, <tool_call>…).",
    ),
    "bad_yaml": ("L'en-tête n'est pas lisible.", "The header cannot be read."),
}


def message(code: str, lang: str = "fr") -> str:
    fr, en = MESSAGES.get(code, ("Compétence invalide.", "Invalid skill."))
    return en if lang == "en" else fr


def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        inner = v[1:-1]
        return inner.replace('\\"', '"').replace("\\n", "\n") if v[0] == '"' else inner.replace("''", "'")
    return v


def parse_front(head: str) -> dict[str, str]:
    """A small YAML subset: ``key: value`` lines, quoted values, and ``>`` / ``|`` blocks (indented lines)."""
    out: dict[str, str] = {}
    lines = head.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        m = _KEY.match(line)
        if not m or line[:1].isspace():
            raise SkillError("bad_yaml")
        key, value = m.group("key").lower(), m.group("value").strip()
        i += 1
        if value in (">", "|", ">-", "|-", ">+", "|+") or value == "":
            block = []
            while i < len(lines) and (not lines[i].strip() or lines[i][:1].isspace()):
                block.append(lines[i].strip())
                i += 1
            joined = ("\n" if value.startswith("|") else " ").join(b for b in block if b or value.startswith("|"))
            out[key] = joined.strip()
        else:
            out[key] = _unquote(value)
    return out


def parse(text: str) -> dict:
    """{name, description, body, size, license?} or SkillError(code)."""
    if not isinstance(text, str):
        raise SkillError("no_frontmatter")
    size = len(text.encode("utf-8"))
    if size > MAX_BYTES:
        raise SkillError("too_large", str(size))
    text = unicodedata.normalize("NFC", text)
    if _CONTROL.search(text):
        raise SkillError("control")
    if _TEMPLATE.search(text):
        raise SkillError("template")
    m = _FRONT.match(text)
    if not m:
        raise SkillError("no_frontmatter")
    front = parse_front(m.group("head"))
    name = front.get("name", "").strip()
    desc = " ".join(front.get("description", "").split())
    body = m.group("body").strip()
    if not name:
        raise SkillError("no_name")
    if len(name) > MAX_NAME or not NAME.match(name):
        raise SkillError("bad_name")
    if not desc:
        raise SkillError("no_description")
    if len(desc) > MAX_DESCRIPTION:
        raise SkillError("long_description")
    if not body:
        raise SkillError("empty_body")
    out = {"name": name, "description": desc, "body": body, "size": size}
    if front.get("license"):
        out["license"] = front["license"][:120]
    return out


def render(skill: dict) -> str:
    """The SKILL.md text of a stored skill (export, edit)."""
    desc = str(skill.get("description") or "").replace("\n", " ")
    head = f"---\nname: {skill.get('name', '')}\ndescription: {desc}\n"
    if skill.get("license"):
        head += f"license: {skill['license']}\n"
    return head + "---\n\n" + str(skill.get("body") or "").strip() + "\n"


def from_record(rec: object) -> dict:
    """A stored or sent skill ({id, name, description, body} or {id, text}): re-validated as a SKILL.md file."""
    if not isinstance(rec, dict):
        raise SkillError("no_frontmatter")
    text = rec.get("text") if isinstance(rec.get("text"), str) else render(rec)
    out = parse(text)
    sid = str(rec.get("id") or "")
    if sid and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid):
        raise SkillError("bad_name")
    return {"id": sid, **out}
