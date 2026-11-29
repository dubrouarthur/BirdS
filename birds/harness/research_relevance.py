"""Deep research: is a page, a claim, a sentence about the question? Pure functions, no model, no I/O.

Owner's report of 29/11/2026 (« pourquoi des vélos cargo à Paris »): a bank's login page, a password help page and
an adult site were read as sources, their lines « verified » as claims (a quote found in its page says nothing about
the subject), and the five report sections repeated the same paragraph. The model plans the research (sub-questions,
queries, the subject itself: ``plan_search.topic``); these checks only keep what it found honest:

* ``terms``: the subject's vocabulary (the subject and the planned queries, long words folded and cut to a stem),
  the request's own verbs and the plan's generic words out (« ajoute », « section », « chiffres clés »…);
* ``page_verdict``: before any extraction, a page is kept only when it touches at least two distinct terms; a
  login or account page, a technical help page, a site's generic home page are set aside unless the subject is
  about them (« sécurité des mots de passe »);
* ``on_topic``: a claim counts as verified only when it is about the subject: it names a term, or an actor (an
  entity) of a claim that does (« Air Liquide détient Hysetco » next to « Hysetco exploite des taxis à
  hydrogène »);
* ``repeated``: a sentence already said in an earlier section (same words, or most of them) is not said again.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from birds.harness import crew_checks as cc

# words of a request or of a plan that never name its subject
_STOP = set(
    """
    ajoute ajouter ajoutez rajoute rajouter insere inserer integre integrer ecris ecrire redige rediger fais faire
    mets mettre cree creer code coder lance mene realise prepare donne montre peux pourrais pouvez
    section sections partie parties paragraphe chapitre texte contenu page site rapport document
    pourquoi comment quoi quel quelle quels quelles qui quand combien est-ce
    recherche recherches approfondie approfondies etude etudes complete detaillee sujet propos concernant
    avec dans pour sans sous entre chez vers depuis selon plus moins tres bien tout tous toute toutes leur leurs
    notre votre cette ceux celle elles nous vous sont etre avoir fait faut
    chiffres chiffre cles cle principaux principales acteurs acteur evolution evolutions recentes recents enjeux
    risques donnees statistiques statistique liste exemples exemple
    add write make create insert section part paragraph about what which why how when who where
    research deep study topic with from into that this their there these those have been
    key figures figure players player recent changes trends stakes risks data list examples
    """.split()
)
_WORD = re.compile(r"[a-z][a-z'-]{3,}")


def stem(word: str) -> str:
    """A folded word cut to its stem: no plural ending, 7 letters at most (« vélos » and « vélo » meet)."""
    w = cc.fold(word).strip("'-")
    if len(w) > 4 and w[-1] in "sx":
        w = w[:-1]
    return w[:7]


def terms(*texts: str, limit: int = 14) -> list[str]:
    """The subject's vocabulary, in order: stems of its long words (4 letters or more) and its acronyms."""
    out: list[str] = []
    for text in texts:
        for m in re.finditer(r"\b[A-Z][A-Z0-9]{1,6}\b", text or ""):
            if m.group(0).lower() not in out:
                out.append(m.group(0).lower())
        for w in _WORD.findall(cc.fold(text or "")):
            w = w.split("'")[-1]
            if len(w) < 4 or w in _STOP:
                continue
            s = stem(w)
            if s not in out and s not in _STOP:
                out.append(s)
    return out[:limit]


def hits(vocab: list[str], text: str) -> set[str]:
    """The terms a text names (a term starts a word: « pari » is in « Paris », « parisien »)."""
    low = cc.fold(text or "")
    # a short term (an acronym: « ai », « pme ») is a word of its own, never the start of « aide »
    return {t for t in vocab if re.search(rf"\b{re.escape(t)}" + (r"\b" if len(t) <= 3 else ""), low)}


_LOGIN = re.compile(
    r"\b(?:connexion|se connecter|connectez-vous|identifiez-vous|identifiant|mots? de passe|espace (?:client|perso)|"
    r"mon compte|creer un compte|s'inscrire|inscription|sign in|sign up|log in|login|logon|password|my account|"
    r"create an account|authentification|authentication)\b"
)
_HELP_URL = re.compile(r"(?:^|[./-])(?:support|help|helpdesk|aide|assistance|faq|kb|knowledge|helpcenter)(?:$|[./-])")
_HOME_PATH = {
    "",
    "index.html",
    "index.htm",
    "index.php",
    "fr",
    "en",
    "fr-fr",
    "en-us",
    "accueil",
    "home",
    "default.aspx",
}


def page_verdict(url: str, title: str, body: str, vocab: list[str], topic: str = "") -> str | None:
    """Why a page read is not a source for this subject (``login``, ``help``, ``home``, ``off_topic``), or None
    when it is one. ``topic``: the subject as written, so a research about passwords keeps its pages."""
    t, u = cc.fold(title), cc.fold(unquote_path(url))
    about = cc.fold(topic)
    head = cc.fold((body or "")[:800])
    if not _LOGIN.search(about):
        if _LOGIN.search(t) or _LOGIN.search(u) or (len(_LOGIN.findall(head)) >= 2 and len(body or "") < 2500):
            return "login"
    parts = urlsplit(url or "")
    path = parts.path.strip("/").lower()
    named = hits(vocab, title)
    if _HELP_URL.search(parts.netloc.lower() + "/" + path) and not _HELP_URL.search(about) and not named:
        return "help"
    if path in _HOME_PATH and len(named) < min(2, len(vocab)):
        return "home"
    if len(hits(vocab, (title or "") + "\n" + (body or ""))) < min(2, len(vocab)):
        return "off_topic"
    return None


def unquote_path(url: str) -> str:
    from urllib.parse import unquote

    p = urlsplit(url or "")
    return unquote(p.netloc + p.path)


def on_topic(claims: list[dict], vocab: list[str]) -> tuple[list[dict], int]:
    """The claims about the subject: those that name a term, then those that share a named actor with one of
    them (one step, never a chain). Returns (kept in their order, number set aside)."""
    if not vocab:
        return list(claims), 0
    core = [c for c in claims if hits(vocab, c.get("claim", "") + " " + c.get("quote", ""))]
    actors = {cc.fold(e["name"]) for c in core for e in c.get("entities") or [] if e.get("name")}
    ok = {id(c) for c in core}
    for c in claims:
        if id(c) not in ok and any(cc.fold(e.get("name", "")) in actors for e in c.get("entities") or []):
            ok.add(id(c))
    kept = [c for c in claims if id(c) in ok]
    return kept, len(claims) - len(kept)


def _key(sentence: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", cc.fold(cc._CITE.sub(" ", sentence))))


def repeated(sentence: str, said: list[str], ratio: float = 0.6) -> bool:
    """The sentence was already said: the same words, or most of its long words (``ratio`` of the shorter)."""
    from birds.harness import research_report as rr

    k = _key(sentence)
    if not k:
        return False
    return any(k == _key(s) or rr.similarity(sentence, s) >= ratio for s in said)
