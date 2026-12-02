"""Last checks of the answer text against the cards of the turn: what the card already shows is not copied as a log
line, and what the card holds is never contradicted by a garbled copy. Safety nets only: the model writes the answer
(tool results tell it what to say), these catch the shapes the live model was recorded producing."""

from __future__ import annotations

import re

from birds.harness.facts import CJK, foreign_script

# « To: colleague@example.com. Subject: Thanks… Body: Thanks… » (brand-eval 28/11/2026, 3/3 EN runs): the draft card's
# fields written as a log line. A line that starts with one goes; inside a sentence, everything from the first label.
_FIELD = r"(?:To|Cc|Subject|Body|À|Destinataires?|Objet|Corps(?: du (?:mail|message))?)"
_FIELD_LINE = re.compile(rf"^[ \t>*_-]*\**{_FIELD}\**[ \t]*:[^\n]*\n?", re.M)
_FIELD_TAIL = re.compile(r"(?<=[.!:])[ \t]+\**(?:To|Subject|Destinataire|Objet)\**[ \t]*:[ \t].*$", re.M)


def clean_draft_answer(content: str, draft: dict | None, rejected: list[str] | tuple = ()) -> str:
    """The answer of a turn that made an email draft, without the card's fields copied as « To: / Subject: / Body: »
    lines and without an address the tool removed as made up (the card asks the user for it). Unchanged when no draft
    card was made, or when nothing else would be left."""
    if not draft or not content:
        return content
    out = _FIELD_LINE.sub("", content)
    out = _FIELD_TAIL.sub("", out)
    for address in rejected or ():
        out = re.sub(rf"(?:[ \t]+(?:pour|à|a|vers|to|for))?[ \t]*(?:\(|<)?{re.escape(address)}(?:\)|>)?", "", out,
                     flags=re.I)
    out = re.sub(r"[ \t]+([.,])", r"\1", out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out if re.search(r"[^\W\d_]{3}", out) else content


def fix_foreign_script(content: str, lang: str, request: str = "", draft: dict | None = None) -> tuple[str, bool]:
    """(answer, hit): a French or English answer with Chinese, Japanese or Korean characters left after the one
    regeneration (agent._final_check). Last resort: an address garbled in that script (« à马丁@exemple.com ») takes
    the card's value (the draft's address of that domain); the hit is counted (``tidy`` of the answer event)."""
    if not foreign_script(content, lang, request):
        return content, False
    to = [str(a) for a in (draft or {}).get("to") or [] if "@" in str(a)]

    def address(m: re.Match) -> str:
        domain = m.group(1).lower()
        same = [a for a in to if a.lower().endswith("@" + domain)]
        if len(same) != 1:
            return m.group(0)
        glued = m.start() > 0 and content[m.start() - 1].isalpha()  # « à马丁@… »: « à » is not part of the address
        return (" " if glued else "") + same[0]

    cjk = CJK.pattern[1:-1]
    out = re.sub(rf"[A-Za-z0-9.+_-]*[{cjk}]+[A-Za-z0-9.+_{cjk}-]*@([\w-]+(?:\.[\w-]+)+)", address, content)
    return out, True
